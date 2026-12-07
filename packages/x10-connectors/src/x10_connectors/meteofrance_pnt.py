"""Connecteur vers les paquets de prévision numérique de Météo-France.

Les sorties des modèles AROME et ARPEGE sont republiées par data.gouv.fr sur
un stockage objet **accessible sans authentification**, sous licence ouverte.
Le connecteur n'a donc aucun secret à porter, ce qui le rend symétrique de
celui d'ECMWF.

**Ce que cette voie ne donne pas.** Les paquets et l'API ciblée du producteur
sont deux produits distincts qui ne se recouvrent pas. Prendre les paquets,
c'est renoncer au temps sensible — grêle, foudre, visibilité, type de
précipitation — aux niveaux isothermes et au sommet d'atmosphère, qui
n'existent que dans l'API ciblée. On y gagne en revanche l'absence de secret,
une archive plus profonde, et le géopotentiel aux niveaux hauteur, que l'API
n'expose pas. Le détail figure dans `docs/arome-paquets-et-api-ciblee.md` et
`docs/arpege-paquets-et-api-ciblee.md`.

**Pas de téléchargement sélectif par plage d'octets.** Le producteur ne publie
aucun fichier d'index, contrairement à ECMWF. Le reconstruire coûterait une
requête par message, à refaire à chaque publication, et se heurte à un plafond
mesuré de quelques milliers de requêtes successives. Le levier de sélection est
donc **le choix du paquet** : un paquet de surface pèse quelques dizaines de
mégaoctets, un paquet de niveaux plusieurs gigaoctets.

**Rien n'est codé en dur sur le contenu.** Réseaux, modèles, grilles et paquets
se découvrent par listage. C'est une leçon du relevé des sources : le descriptif
technique du producteur s'écarte du contenu réel sur plusieurs points, et seule
la donnée fait foi.
"""

from __future__ import annotations

import re
import time
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Protocol
from urllib.request import Request, urlopen

from x10_models import Agent, CdmDataType, Retrieval, Rights

from .base import AGENT, BaseConnector, ConnectorResult, atomic_write, safe_target
from .observability import (
    connector_logger,
    failure_fields,
    fetch_finished_fields,
    fetch_started_fields,
)

if TYPE_CHECKING:  # pragma: no cover
    from pathlib import Path

_log = connector_logger(__name__)

# --- Description de la source -------------------------------------------------
# Une source intégrée se nomme explicitement, avec sa licence et sa provenance.

SOURCE_NAME = "meteofrance-pnt-opendata"
#: Producteur au sens `dcterms:creator`.
SOURCE_PRODUCER = "Météo-France"
#: Moissonneur, qui télécharge chez le producteur et republie. Rôle `harvester`
#: de notre codelist — sans équivalent dans DCAT ni dans INSPIRE.
SOURCE_HARVESTER = "data.gouv.fr"
SOURCE_KIND = "forecast"
SOURCE_FORMAT = "grib2"
#: Identifiant SPDX de la Licence Ouverte 2.0.
#: Une grille de modèle : servie par OGC API, jamais en COG.
CDM_DATA_TYPE: CdmDataType = "Grid"
SOURCE_LICENSE = "etalab-2.0"
SOURCE_URL = "https://www.data.gouv.fr/datasets/paquets-arome-resolution-0-025deg"

#: Ce que la Licence Ouverte 2.0 exige, et **rien de plus** : elle demande
#: « la paternité de l'Information : sa source, a minima le nom du
#: Concédant ». Elle n'impose aucune phrase d'attribution, et le concédant
#: ne fournit ni avis de droit d'auteur ni exclusion de garantie — les
#: champs restent donc vides, ce qui est un constat et non une omission.
#:
#: L'adresse du concédant n'est pas portée ici : la page qui renvoie vers
#: l'Information dépend du jeu, donc elle relève de la distribution au
#: catalogue, et non de ce niveau.
_METEO_FRANCE = Agent(name=SOURCE_PRODUCER, roles=("producer", "licensor"))
SOURCE_RIGHTS = Rights(
    producer=_METEO_FRANCE,
    licensor=_METEO_FRANCE,
    license_id=SOURCE_LICENSE,
    # Le texte de la licence, à l'adresse que data.gouv.fr cite. L'ancienne
    # page du concédant renvoie depuis vers l'accueil de data.gouv.fr.
    license_url="https://www.etalab.gouv.fr/wp-content/uploads/2017/04/ETALAB-Licence-Ouverte-v2.0.pdf",
)

BASE_URL = "https://meteofrance-pnt.s3.rbx.io.cloud.ovh.net"
PREFIX = "pnt"

#: Une seule origine : la republication par le moissonneur. Il n'y a pas de
#: miroir, donc pas de bascule — contrairement à ECMWF et ses quatre origines.
ORIGIN = "data.gouv.fr"

#: Plafond de volume par exécution. Dimensionné pour laisser passer n'importe
#: quel paquet de surface avec une marge confortable, et pour **arrêter** les
#: paquets de niveaux, qui vont de 0,5 à 3,6 Go. Les prendre doit être un acte
#: délibéré, pas un effet de bord d'une requête mal bornée.
DEFAULT_MAX_BYTES = 256 * 1024 * 1024

#: Forme admise d'une clé d'objet. Les clés viennent d'un inventaire distant :
#: c'est une entrée, et une entrée se valide. Une liste blanche stricte évite
#: d'avoir à raisonner sur ce qu'un caractère inattendu pourrait produire plus
#: loin dans la chaîne.
VALID_KEY = re.compile(
    r"^pnt/\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z"
    r"/[a-z0-9-]{1,32}/[A-Za-z0-9-]{1,32}/[A-Z0-9-]{1,16}"
    r"/[A-Za-z0-9_.:-]{1,128}\.grib2$"
)

#: Un bloc `<Contents>` du listage, pris entier.
#:
#: **On extrait ensuite champ par champ à l'intérieur du bloc, jamais par
#: une expression qui traverse les éléments.** Une expression traversante
#: non gourmande qui ne trouve pas l'un de ses champs ne rate pas le champ :
#: elle rate **l'objet entier**, et un granule disparaîtrait en silence. Le
#: listage réel porte `LastModified`, `ETag` et `StorageClass` entre la clé
#: et la taille ; leur ordre et leur présence ne nous appartiennent pas.
#: Forme d'un réseau dans le listage, celle des clés (`VALID_KEY`).
RUN = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")

_XML_CONTENTS = re.compile(r"<Contents>(.*?)</Contents>", re.S)
_XML_PREFIX = re.compile(r"<CommonPrefixes><Prefix>(.+?)</Prefix></CommonPrefixes>")


class MeteoFrancePntError(RuntimeError):
    """Échec d'une récupération de paquets Météo-France."""


def _champ(bloc: str, nom: str) -> str | None:
    """La valeur d'un élément dans un bloc, ou `None` s'il n'y est pas."""
    debut, fin = f"<{nom}>", f"</{nom}>"
    i = bloc.find(debut)
    if i < 0:
        return None
    j = bloc.find(fin, i)
    return bloc[i + len(debut) : j] if j > 0 else None


def _horodatage(valeur: str | None) -> datetime | None:
    """La date que l'origine déclare pour l'objet, ramenée en UTC.

    **C'est la date du stockage, pas une déclaration du producteur** — le nom
    du champ qui la porte le dit, et c'est voulu : le dépôt a mesuré ailleurs
    qu'un horodatage d'objet bouge à la recopie sans que la donnée ait changé.

    Une valeur illisible rend `None` plutôt que d'interrompre : l'absence se
    verra dans la sortie, là où une exception ferait perdre l'acquisition
    entière pour un champ accessoire.
    """
    if not valeur:
        return None
    try:
        return datetime.fromisoformat(valeur).astimezone(UTC)
    except ValueError:
        return None


def _instant(run: str) -> datetime:
    """L'instant d'un réseau tel que le listage le nomme."""
    return datetime.fromisoformat(run.replace("Z", "+00:00"))


@dataclass(frozen=True)
class RemoteObject:
    """Un paquet nommé du producteur, disponible sur le stockage objet.

    Le champ s'appelle `package` et non `granule` : il porte le nom que le
    producteur donne à son produit — SP1, HP2 —, là où un granule est le
    fichier que l'on rapporte. Voir la décision sur le vocabulaire dans
    `AGENTS.md`.
    """

    key: str
    package: str
    time_range: str
    size_bytes: int
    #: Date de dernière écriture **déclarée par l'origine** pour cet objet.
    #: La Licence Ouverte 2.0 exige « la date de la dernière mise à jour de
    #: l'Information réutilisée » ; le listage la rend déjà, et nous la
    #: jetions. `None` quand l'origine ne la donne pas.
    last_modified: datetime | None = None

    @property
    def url(self) -> str:
        return f"{BASE_URL}/{self.key}"

    @property
    def local_name(self) -> str:
        """Nom de fichier portable.

        Les noms distants portent l'horodatage du réseau, donc des `:`, que
        Windows refuse dans un nom de fichier. La substitution est faite ici,
        une fois, plutôt que découverte à l'exécution sur un autre système.
        """
        return self.key.rsplit("/", 1)[-1].replace(":", "-")


class Transport(Protocol):
    """Ce que le connecteur attend d'un accès HTTP.

    Un protocole plutôt qu'un client concret : les tests le substituent et
    n'atteignent jamais le réseau.
    """

    def lire(self, url: str) -> bytes: ...

    def telecharger(self, url: str, target: Path, ceiling: int) -> int: ...


class TransportHttp:  # couvert par les tests reseau
    """Accès HTTP par la bibliothèque standard.

    Aucune dépendance ajoutée : le noyau doit rester installable sans pile
    tierce. Le téléchargement est **borné pendant le transfert** et non après
    écriture, ce qui permet d'interrompre avant d'avoir rempli le disque.
    """

    def __init__(self, *, timeout: int = 60, bloc: int = 1024 * 1024) -> None:
        self.timeout = timeout
        self.bloc = bloc

    def lire(self, url: str) -> bytes:
        with urlopen(Request(url), timeout=self.timeout) as response:
            contenu: bytes = response.read()
        return contenu

    def telecharger(self, url: str, target: Path, ceiling: int) -> int:
        received = 0
        with urlopen(Request(url), timeout=self.timeout) as response, target.open("wb") as out:
            while True:
                morceau = response.read(self.bloc)
                if not morceau:
                    break
                received += len(morceau)
                if received > ceiling:
                    out.close()
                    target.unlink(missing_ok=True)
                    raise MeteoFrancePntError(
                        f"Volume above the {ceiling} byte ceiling for {target.name!r}. "
                        "The transfer was interrupted. Raise `max_bytes` if taking a "
                        "level package is deliberate."
                    )
                out.write(morceau)
        return received


def _derniere_mise_a_jour(objets: Sequence[RemoteObject]) -> datetime | None:
    """La plus récente des dates déclarées, ou `None` si aucune ne l'est.

    Une acquisition porte sur plusieurs paquets ; ce qu'on peut dire de
    l'ensemble est la date du plus récemment écrit. Prendre la plus ancienne
    annoncerait une donnée plus vieille qu'elle n'est, et une moyenne ne
    désignerait rien.
    """
    dates = [o.last_modified for o in objets if o.last_modified is not None]
    return max(dates) if dates else None


@dataclass(frozen=True)
class MeteoFrancePntRequest:
    """Sélection à télécharger.

    `run = None` désigne le réseau le plus récent qui porte la sélection.
    `time_ranges = ()` prend toutes les tranches d'échéances disponibles.
    """

    model: str = "arome"
    grid: str = "0025"
    packages: tuple[str, ...] = ("SP1",)
    time_ranges: tuple[str, ...] = ()
    run: str | None = None

    def __post_init__(self) -> None:
        if not self.model or not self.grid:
            raise ValueError("The model and the grid are required.")
        if not self.packages:
            raise ValueError("At least one package is required.")
        if len(set(self.packages)) != len(self.packages):
            raise ValueError("A package cannot appear twice in the selection.")
        if len(set(self.time_ranges)) != len(self.time_ranges):
            raise ValueError("A time range cannot appear twice in the selection.")


class MeteoFrancePntConnector(BaseConnector):
    """Télécharge des paquets GRIB2 depuis la republication open data."""

    def __init__(
        self,
        destination: Path,
        request: MeteoFrancePntRequest | None = None,
        *,
        max_bytes: int = DEFAULT_MAX_BYTES,
        run_id: str | None = None,
        transport: Transport | None = None,
    ) -> None:
        super().__init__(SOURCE_NAME)
        self.destination = destination
        self.request = request or MeteoFrancePntRequest()
        self.max_bytes = max_bytes
        self.run_id = run_id or str(uuid.uuid4())
        self.transport: Transport = transport or TransportHttp()

    # --- Découverte -----------------------------------------------------------

    def _lister(self, prefix: str, *, delimiter: bool = False) -> str:
        url = f"{BASE_URL}/?list-type=2&prefix={prefix}&max-keys=1000"
        if delimiter:
            url += "&delimiter=/"
        return self.transport.lire(url).decode("utf-8", "replace")

    def reseaux(self) -> tuple[str, ...]:
        """Réseaux présents sur le stockage, du plus ancien au plus récent."""
        xml = self._lister(f"{PREFIX}/", delimiter=True)
        trouves = {p.removeprefix(f"{PREFIX}/").rstrip("/") for p in _XML_PREFIX.findall(xml)}
        # Un préfixe qui n'est pas un réseau — un dossier ajouté par le
        # moissonneur — est ignoré : il n'a ni instant ni cycle.
        return tuple(sorted(t for t in trouves if RUN.match(t)))

    def objects(self, run: str) -> tuple[RemoteObject, ...]:
        """Paquets disponibles pour un réseau, un modèle et une grille."""
        prefix = f"{PREFIX}/{run}/{self.request.model}/{self.request.grid}/"
        xml = self._lister(prefix)
        out: list[RemoteObject] = []
        for bloc in _XML_CONTENTS.findall(xml):
            key = _champ(bloc, "Key")
            size = _champ(bloc, "Size")
            if key is None or size is None or not size.isdigit():
                continue
            if not VALID_KEY.match(key):
                continue
            parts = key.split("/")
            name = parts[-1]
            time_range = name.split("__")[-2] if name.count("__") >= 3 else ""
            out.append(
                RemoteObject(
                    key=key,
                    package=parts[-2],
                    time_range=time_range,
                    size_bytes=int(size),
                    last_modified=_horodatage(_champ(bloc, "LastModified")),
                )
            )
        return tuple(sorted(out, key=lambda o: (o.package, o.time_range)))

    def _references(
        self, run: str, runs: Sequence[str], listing: Callable[[str], tuple[RemoteObject, ...]]
    ) -> dict[str, str | None]:
        """Pour chaque paquet, le réseau qui dit **ce qu'un réseau complet porte**.

        **Le même cycle seulement** — la veille, puis l'avant-veille… — qui
        porte le paquet : des réseaux d'heures différentes n'ont pas la même
        portée, et juger l'un contre l'autre déclarerait complet un réseau
        amputé. `None` quand aucun réseau du même cycle ne le porte : rien ne
        permet alors de juger.
        """
        start = _instant(run)
        same_cycle = sorted(
            (r for r in runs if _instant(r) < start and _instant(r).time() == start.time()),
            key=_instant,
            reverse=True,
        )
        return {
            package: next(
                (r for r in same_cycle if any(o.package == package for o in listing(r))),
                None,
            )
            for package in self.request.packages
        }

    def _missing(
        self,
        run: str,
        runs: Sequence[str],
        listing: Callable[[str], tuple[RemoteObject, ...]],
    ) -> tuple[tuple[RemoteObject, ...], list[str], dict[str, str | None]]:
        """Ce qu'un réseau porte de la sélection, ce qui lui en manque, et contre quoi.

        **La tranche est le grain de la complétude** : un objet du compartiment
        est entier ou absent, et chaque tranche porte ses échéances. Nommées,
        les tranches sont exigées telles quelles ; sinon, ce sont celles que
        porte le réseau de référence.
        """
        kept = tuple(
            o
            for o in listing(run)
            if o.package in self.request.packages
            and (not self.request.time_ranges or o.time_range in self.request.time_ranges)
        )
        obtained = {(o.package, o.time_range) for o in kept}
        references: dict[str, str | None] = {}
        if self.request.time_ranges:
            expected = {(p, t) for p in self.request.packages for t in self.request.time_ranges}
        else:
            references = self._references(run, runs, listing)
            expected = {
                (o.package, o.time_range)
                for package, reference in references.items()
                if reference is not None
                for o in listing(reference)
                if o.package == package
            }
        missing = sorted(f"{p}/{t}" for p, t in expected - obtained)
        missing += sorted(set(self.request.packages) - {o.package for o in kept})
        return kept, missing, references

    def _selection(self) -> tuple[str, tuple[RemoteObject, ...], dict[str, str | None]]:
        """Résout le réseau et les objets à prendre.

        Sans réseau imposé, parcourt les réseaux du plus récent au plus ancien
        et retient le premier **jugé complet** : le réseau le plus récent est
        souvent en cours de production. Un réseau imposé et incomplet est
        **refusé**, en nommant ce qui lui manque : sous une adresse stable, un
        réseau amputé remplacerait en silence un réseau entier.

        **Un réseau sans référence du même cycle n'est pas jugé**, donc pas
        complet. Il n'est pris qu'à défaut de tout réseau jugé complet, et le
        lignage le dit (`completeness_reference` à `None`) : l'appelant ne le
        publie pas.

        **Une sélection se juge sur tout ce qui est demandé** : chaque paquet,
        et chaque tranche — nommée, ou portée par le réseau de référence.
        """
        runs = self.reseaux()
        cache: dict[str, tuple[RemoteObject, ...]] = {}

        def listing(run: str) -> tuple[RemoteObject, ...]:
            if run not in cache:
                cache[run] = self.objects(run)
            return cache[run]

        def unjudged(references: dict[str, str | None]) -> bool:
            return not self.request.time_ranges and None in references.values()

        if self.request.run:
            kept, missing, references = self._missing(self.request.run, runs, listing)
            if missing:
                raise MeteoFrancePntError(
                    f"Model run {self.request.run} is incomplete for the requested selection: "
                    f"missing {', '.join(missing)}."
                )
            return self.request.run, kept, references

        if not runs:
            raise MeteoFrancePntError("No model run available on the object store.")
        #: Le manque le plus court parmi les réseaux examinés : le plus récent
        #: est souvent en cours de production, donc vide, et dirait seulement
        #: que tout manque.
        least_missing: list[str] | None = None
        fallback: tuple[str, tuple[RemoteObject, ...], dict[str, str | None]] | None = None
        for run in sorted(runs, key=_instant, reverse=True):
            kept, missing, references = self._missing(run, runs, listing)
            if kept and not missing:
                if not unjudged(references):
                    return run, kept, references
                fallback = fallback or (run, kept, references)
            if least_missing is None or len(missing) < len(least_missing):
                least_missing = missing
        if fallback is not None:
            return fallback

        raise MeteoFrancePntError(
            f"No model run carries the requested selection: model {self.request.model!r}, "
            f"grid {self.request.grid!r}, packages {', '.join(sorted(self.request.packages))}"
            + (
                f", time ranges {', '.join(sorted(self.request.time_ranges))}"
                if self.request.time_ranges
                else ""
            )
            + f". Least missing from any run examined: {', '.join(least_missing or ())}."
        )

    # --- Récupération ---------------------------------------------------------

    def _start_fields(self, run: str) -> dict[str, object]:
        return fetch_started_fields(
            source=SOURCE_NAME,
            run_id=self.run_id,
            origin=ORIGIN,
            details={
                "model": self.request.model,
                "grid": self.request.grid,
                "packages": list(self.request.packages),
                "run": run,
            },
        )

    def fetch(self) -> ConnectorResult:
        racine = self.destination.resolve()
        racine.mkdir(parents=True, exist_ok=True)

        started_at = datetime.now(UTC)
        start = time.perf_counter_ns()

        try:
            run, objects, references = self._selection()
        except Exception as error:
            _log.error(
                "Meteo-France selection impossible",
                extra={
                    **fetch_started_fields(source=SOURCE_NAME, run_id=self.run_id, origin=ORIGIN),
                    **failure_fields(error),
                    "event.duration": time.perf_counter_ns() - start,
                },
            )
            raise

        _log.info("Meteo-France retrieval started", extra=self._start_fields(run))

        artefacts: list[Path] = []
        received = 0
        try:
            for obj in objects:
                target = safe_target(racine, obj.local_name)
                # L'atomicité est posée ici et non dans le transport : un
                # transport injecté en bénéficie sans rien savoir, et c'est
                # l'appelant qui connaît le nom définitif.
                with atomic_write(target) as provisoire:
                    received += self.transport.telecharger(
                        obj.url, provisoire, self.max_bytes - received
                    )
                artefacts.append(target)
        except Exception as error:
            for fait in artefacts:
                fait.unlink(missing_ok=True)
            _log.error(
                "Meteo-France retrieval failed",
                extra={
                    **self._start_fields(run),
                    **failure_fields(error),
                    "event.duration": time.perf_counter_ns() - start,
                },
            )
            raise

        result = ConnectorResult(
            source=SOURCE_NAME,
            outcome="success",
            message=(
                f"{len(artefacts)} GRIB2 package(s) retrieved for model run "
                f"{run}, {received} bytes."
            ),
            run_id=self.run_id,
            origin=ORIGIN,
            started_at=started_at,
            duration_ns=time.perf_counter_ns() - start,
            bytes_downloaded=received,
            retrieval=Retrieval(
                artefacts=tuple(artefacts),
                retrieved_at=datetime.now(UTC),
                dataset=f"{SOURCE_NAME}:{self.request.model}:{self.request.grid}",
                origin=ORIGIN,
                selection={
                    "model": self.request.model,
                    "grid": self.request.grid,
                    "packages": list(self.request.packages),
                    "slices": [o.time_range for o in objects],
                    "run": run,
                    # Contre quel réseau la complétude a été jugée, par
                    # paquet ; `None` : aucun réseau antérieur ne le portait.
                    "completeness_reference": references,
                },
                agent=AGENT,
                license=SOURCE_LICENSE,
                rights=SOURCE_RIGHTS,
                cdm_data_type=CDM_DATA_TYPE,
                origin_last_modified=_derniere_mise_a_jour(objects),
            ),
        )
        _log.info("Meteo-France retrieval finished", extra=fetch_finished_fields(result))
        return result


__all__ = [
    "AGENT",
    "BASE_URL",
    "CDM_DATA_TYPE",
    "DEFAULT_MAX_BYTES",
    "ORIGIN",
    "PREFIX",
    "RUN",
    "SOURCE_FORMAT",
    "SOURCE_HARVESTER",
    "SOURCE_KIND",
    "SOURCE_LICENSE",
    "SOURCE_NAME",
    "SOURCE_PRODUCER",
    "SOURCE_RIGHTS",
    "SOURCE_URL",
    "VALID_KEY",
    "MeteoFrancePntConnector",
    "MeteoFrancePntError",
    "MeteoFrancePntRequest",
    "RemoteObject",
    "Transport",
    "TransportHttp",
]
