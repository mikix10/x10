"""Entrée exécutable : enchaîner la chaîne une fois, et sortir.

**Pas un ordonnanceur.** Pas de planification, pas de file, pas de service
résident : une exécution qu'un ordonnanceur extérieur appelle, et un code de
sortie qu'il sait lire.

| Code | Sens |
|---|---|
| 0 | tout est complet |
| 1 | une acquisition a échoué |
| 2 | la configuration est incomplète, ou la sélection est refusée |
| 3 | **acquis, mais amputé** — la donnée est là, il en manque une partie |

Le code 3 existe parce que 0 et 1 ne suffisent pas : un granule amputé n'est
ni un succès ni un échec, et laisser un ordonnanceur croire à l'un ou à
l'autre serait le silence que ce client existe pour fermer.

**Une source se nomme ; elle ne se devine pas.** `run` prend un
sous-commandement **par source**, et non un jeu d'options plat. Les deux
sélections n'ont aucun champ commun : à plat, `--stream enfo` passé à la
republication Météo-France serait accepté par la ligne de commande et ignoré
par le connecteur, qui rapporterait autre chose que ce qui a été demandé,
sans rien signaler. Sous un sous-commandement, il est **refusé**.

**Et le nom du sous-commandement est celui que le journal porte.** Ce que
`x10 observe` affiche en première colonne se recolle tel quel derrière
`x10 run` : les deux lisent la même constante du connecteur. Deux
vocabulaires auraient demandé une table de correspondance, et une table se
désaccorde.
"""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Callable

from x10_connectors import (
    copernicus_dem,
    copernicus_sentinel2,
    ecmwf_ifs,
    meteofrance_pnt,
    nasa_hls,
    noaa_goes,
)
from x10_connectors.stac import StacRequest, StacSource
from x10_storage import UnsupportedLocation

from . import journal
from .availability import summarise
from .config import MissingConfiguration, Settings
from .credentials import Credentials
from .report import Verdict
from .session import Session, UnknownRequest

#: Les défauts de la commande **sont** ceux de la requête, lus et non
#: recopiés. Les recopier laisserait `x10 run … --help` annoncer autre chose
#: que ce que la bibliothèque fait, et l'écart ne se verrait que dans la
#: donnée produite.
_PNT = meteofrance_pnt.MeteoFrancePntRequest()
_IFS = ecmwf_ifs.EcmwfIfsRequest()


def _add_meteofrance(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--model", default=_PNT.model, help="modèle de prévision")
    parser.add_argument("--grid", default=_PNT.grid, help="pas de grille")
    parser.add_argument("--package", action="append", required=True, help="paquet, répétable")
    parser.add_argument(
        "--time-range", action="append", default=[], help="tranche d'échéances, répétable"
    )
    parser.add_argument("--run", default=_PNT.run, help="réseau ; le plus récent par défaut")


def _meteofrance_request(args: argparse.Namespace) -> object:
    return meteofrance_pnt.MeteoFrancePntRequest(
        model=args.model,
        grid=args.grid,
        packages=tuple(args.package),
        time_ranges=tuple(args.time_range),
        run=args.run,
    )


def _add_ecmwf(parser: argparse.ArgumentParser) -> None:
    # Les vocabulaires fermés sont **lus chez le connecteur**. Une valeur que
    # le producteur ajoute devient acceptable ici sans qu'on y touche, une
    # valeur qu'il retire cesse de l'être, et le message d'erreur d'argparse
    # énumère la liste réelle plutôt qu'une copie vieillie.
    parser.add_argument("--parameter", action="append", default=[], help="paramètre, répétable")
    parser.add_argument("--step", type=int, default=_IFS.step, help="échéance, en heures")
    parser.add_argument(
        "--time",
        type=int,
        default=_IFS.time,
        help="heure du réseau, en UTC ; la plus récente par défaut",
    )
    parser.add_argument(
        "--date",
        type=int,
        default=_IFS.date,
        help="jour du réseau, AAAAMMJJ, avec --time ; le dernier réseau publié par défaut",
    )
    parser.add_argument("--stream", choices=ecmwf_ifs.STREAMS, default=_IFS.stream)
    parser.add_argument("--type", choices=ecmwf_ifs.TYPES, default=_IFS.type)
    parser.add_argument("--levtype", choices=ecmwf_ifs.LEVTYPES, default=_IFS.levtype)
    parser.add_argument(
        "--number", action="append", type=int, default=[], help="membre d'ensemble, répétable"
    )
    # L'ordre donné est l'ordre des tentatives. C'est ce que transmettrait
    # `CatalogEntry.origins()` ; ici c'est l'exploitant qui le pose — le
    # paquet fournit le mécanisme, l'application fournit les valeurs.
    parser.add_argument(
        "--origin",
        action="append",
        default=[],
        choices=ecmwf_ifs.ORIGINS,
        help="origine à tenter, dans l'ordre ; répétable",
    )


def _ecmwf_request(args: argparse.Namespace) -> object:
    return ecmwf_ifs.EcmwfIfsRequest(
        parameters=tuple(args.parameter) or _IFS.parameters,
        step=args.step,
        time=args.time,
        date=args.date,
        stream=args.stream,
        type=args.type,
        levtype=args.levtype,
        numbers=tuple(args.number),
        origins=tuple(args.origin) or _IFS.origins,
    )


def _stac_options(source: StacSource) -> Callable[[argparse.ArgumentParser], None]:
    """Les options d'une source d'imagerie, **lues dans sa description**.

    Une seule forme pour toutes les sources STAC : une zone, une période, des
    bandes. Les bandes et les origines admises sont celles que la source
    déclare, comme le font déjà les vocabulaires fermés de l'IFS.
    """

    def ajouter(parser: argparse.ArgumentParser) -> None:
        parser.add_argument(
            "--bbox",
            nargs=4,
            type=float,
            required=True,
            metavar=("OUEST", "SUD", "EST", "NORD"),
            help="zone d'intérêt en degrés WGS84",
        )
        parser.add_argument("--start", default=None, help="première date, AAAA-MM-JJ")
        parser.add_argument("--end", default=None, help="dernière date, AAAA-MM-JJ")
        parser.add_argument(
            "--band",
            action="append",
            required=True,
            choices=[b.common_name for b in source.bands],
            help="bande, par son nom commun ; répétable",
        )
        parser.add_argument("--max-cloud-cover", type=float, default=None, help="en pour cent")
        parser.add_argument("--max-items", type=int, default=1, help="prises de vue retenues")
        parser.add_argument(
            "--origin",
            action="append",
            default=[],
            choices=[o.name for o in source.origins],
            help="origine à tenter, dans l'ordre ; répétable",
        )

    return ajouter


def _stac_request(
    requete: type[StacRequest],
) -> Callable[[argparse.Namespace], object]:
    def construire(args: argparse.Namespace) -> object:
        return requete(
            bbox=(args.bbox[0], args.bbox[1], args.bbox[2], args.bbox[3]),
            start=args.start,
            end=args.end,
            bands=tuple(args.band),
            max_cloud_cover=args.max_cloud_cover,
            max_items=args.max_items,
            origins=tuple(args.origin),
        )

    return construire


def _add_goes(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--channel", type=int, required=True, help="canal ABI, de 1 à 16")
    parser.add_argument("--day", required=True, help="jour, AAAA-MM-JJ")
    parser.add_argument("--hour", type=int, required=True, help="heure UTC, de 0 à 23")
    parser.add_argument(
        "--origin",
        action="append",
        default=[],
        choices=list(noaa_goes.ORIGINS),
        help="hébergeur à tenter, dans l'ordre ; répétable",
    )


def _goes_request(args: argparse.Namespace) -> object:
    return noaa_goes.GoesAbiRequest(
        channel=args.channel, day=args.day, hour=args.hour, origins=tuple(args.origin)
    )


#: `résumé pour l'aide, options de la commande, constructeur de la requête`.
_Source = tuple[
    str,
    Callable[[argparse.ArgumentParser], None],
    Callable[[argparse.Namespace], object],
]

#: Les sources que la commande sait exprimer, **nommées par le connecteur**.
#: Une table, et rien au-dessus : elle se lit d'un coup d'œil, un cadre
#: d'extension se maintient. Les sources d'imagerie partagent une forme
#: d'options, d'où les deux fabriques ci-dessus.
SOURCES: dict[str, _Source] = {
    meteofrance_pnt.SOURCE_NAME: (
        "paquets GRIB2 republiés — AROME, ARPEGE",
        _add_meteofrance,
        _meteofrance_request,
    ),
    ecmwf_ifs.SOURCE_NAME: (
        "messages GRIB2 de l'IFS, par requête Byte-Range",
        _add_ecmwf,
        _ecmwf_request,
    ),
    copernicus_sentinel2.SOURCE_NAME: (
        "réflectance Sentinel-2 L2A, fenêtre COG par catalogue STAC",
        _stac_options(copernicus_sentinel2.SOURCE),
        _stac_request(copernicus_sentinel2.Sentinel2Request),
    ),
    copernicus_dem.SOURCE_NAME: (
        "altitude Copernicus DEM GLO-30, fenêtre COG par catalogue STAC",
        _stac_options(copernicus_dem.SOURCE),
        _stac_request(copernicus_dem.CopernicusDemRequest),
    ),
    nasa_hls.SOURCE_NAME: (
        "réflectance NASA HLS L30 (Landsat), fenêtre COG, jeton Earthdata",
        _stac_options(nasa_hls.SOURCE),
        _stac_request(nasa_hls.HlsL30Request),
    ),
    noaa_goes.SOURCE_NAME: (
        "imagerie GOES-19 ABI L2 CONUS, un canal, trois hébergeurs sans compte",
        _add_goes,
        _goes_request,
    ),
}


def _journaux_rediges(credentials: Credentials) -> logging.Handler:
    """Pose sur la racine un gestionnaire d'avertissements **rédigé**.

    Sans lui, la commande ne configurait aucun journal, et Python retombait sur
    son gestionnaire de dernier recours : avertissements et erreurs sur la
    sortie d'erreur, **sans filtre**. Un message de GDAL cite l'adresse lue en
    entier — l'URL signée de la NASA porte l'identifiant du compte en
    paramètre — et il y passait en clair. Le filtre retire chaînes de requête
    et valeurs d'identifiants connues ; il s'applique à tout journal qui
    remonte à la racine, celui de `rasterio` compris.
    """
    gestionnaire = logging.StreamHandler(sys.stderr)
    gestionnaire.setLevel(logging.WARNING)
    gestionnaire.addFilter(credentials.redactor())
    logging.getLogger().addHandler(gestionnaire)
    return gestionnaire


def main(argv: list[str] | None = None) -> int:
    # `prog` suit la commande installée, pas le module : c'est `x10` qu'on
    # tape, et une aide qui en nomme un autre envoie chercher ailleurs.
    parser = argparse.ArgumentParser(prog="x10", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command")

    run = sub.add_parser("run", help="acquiert et normalise une sélection")
    sources = run.add_subparsers(dest="source", metavar="SOURCE")
    for name, (summary, add_options, _) in SOURCES.items():
        add_options(sources.add_parser(name, help=summary, description=summary))

    sub.add_parser("observe", help="ce que le trafic passé dit des sources")

    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
        return 2

    try:
        settings = Settings.from_env()
    except MissingConfiguration as exc:
        print(f"Configuration : {exc}", file=sys.stderr)
        return 2

    if args.command == "observe":
        try:
            read = journal.read(settings.open_journal())
        except UnsupportedLocation as exc:
            print(f"Journal : {exc}", file=sys.stderr)
            return 2
        # Dit, et pas ecarte en silence : un enregistrement illisible est une
        # execution absente du constat, et l'ignorer ferait passer un trou
        # pour une absence de trafic.
        if read.unreadable:
            print(
                f"{len(read.unreadable)} enregistrement(s) illisible(s), exclu(s) du "
                f"constat : {', '.join(read.unreadable[:5])}",
                file=sys.stderr,
            )
        observed = summarise(read.entries)
        if not observed:
            print("Aucune exécution enregistrée — rien à constater.")
            return 0
        for c in observed:
            rate = "—" if c.success_rate is None else f"{c.success_rate:.0%}"
            duration = "—" if c.median_duration_ms is None else f"{c.median_duration_ms:.0f} ms"
            print(
                f"{c.source:28} {c.runs:4} exécution(s), succès {rate}, "
                f"médiane {duration}, {c.bytes_total / 1024 / 1024:.0f} Mio"
            )
        return 0

    if args.source is None:
        # Pas `required=True` sur le sous-analyseur : argparse sortirait alors
        # sur un `usage:` d'une ligne, alors que ce qui manque à l'appelant
        # est précisément la **liste** des sources.
        run.print_help()
        return 2

    try:
        request = SOURCES[args.source][2](args)
    except ValueError as exc:
        # Une sélection que le connecteur refuse — un membre demandé sur un
        # flux déterministe, un paquet en double. Sans ce rattrapage elle
        # sortait en trace d'exception : un ordonnanceur n'y lit rien, et la
        # trace nomme nos chemins de fichiers.
        print(f"Sélection : {exc}", file=sys.stderr)
        return 2

    # **Les identifiants de qui exécute**, résolus ici : jusqu'au 03/12/2026 la
    # commande construisait sa session sans eux, et une source authentifiée
    # échouait toujours, jeton posé ou non.
    credentials = Credentials.from_env()
    try:
        journaux = _journaux_rediges(credentials)
    except ValueError as exc:
        # Un identifiant trop court pour être rédigé sans détruire le journal :
        # un défaut de configuration, dit comme tel plutôt qu'en trace.
        print(f"Configuration : {exc}", file=sys.stderr)
        return 2
    try:
        report = Session(settings, credentials=credentials).run(request)
    except UnknownRequest as exc:
        print(f"Requête : {exc}", file=sys.stderr)
        return 2
    finally:
        logging.getLogger().removeHandler(journaux)

    print(report.summary())
    if report.acquisition.outcome != "success":
        return 1
    return 3 if report.verdict is Verdict.PARTIAL else 0


if __name__ == "__main__":
    raise SystemExit(main())
