"""Connecteur vers les prévisions IFS d'ECMWF en open data.

Le service publie, à côté de chaque fichier GRIB2, un index en JSON Lines
donnant le décalage et la longueur de chaque message. Un téléchargement
sélectif par requête HTTP Byte-Range évite donc de transférer le fichier
entier : les quatre paramètres de surface pèsent environ 2,8 Mo là où le
fichier complet en fait 135.

Ce travail est déjà fait par le client officiel `ecmwf-opendata`, que ce
module se contente d'encadrer. Sa valeur propre est ailleurs : provenance,
licence, bornes de sécurité et restitution normalisée.

**La sélection ne porte pas sur la géographie.** L'index adresse le message,
et un message est un champ global dont la section de données est un bloc
unique compressé en CCSDS. Un sous-domaine s'obtient après décodage, ce qui
sort du périmètre de ce connecteur.

Dépendance optionnelle : installer l'extra `ecmwf`.
"""

from __future__ import annotations

import re
import struct
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

from x10_models import Agent, CdmDataType, Retrieval, Rights

from .base import (
    AGENT,
    BaseConnector,
    ConnectorResult,
    UnsafeDestinationError,
    atomic_write,
    run_label,
    safe_target,
)
from .observability import (
    connector_logger,
    failure_fields,
    fetch_finished_fields,
    fetch_started_fields,
)

if TYPE_CHECKING:  # pragma: no cover
    from collections.abc import Callable

_log = connector_logger(__name__)

# --- Description de la source -------------------------------------------------
# Une source intégrée se nomme explicitement, avec sa licence et sa provenance.

SOURCE_NAME = "ecmwf-ifs-opendata"
SOURCE_PROVIDER = "ECMWF"
SOURCE_KIND = "forecast"
SOURCE_FORMAT = "grib2"
#: Une grille de modèle : servie par OGC API, jamais en COG.
CDM_DATA_TYPE: CdmDataType = "Grid"
SOURCE_LICENSE = "CC-BY-4.0"
SOURCE_URL = "https://data.ecmwf.int/forecasts"

#: Ce que l'ECMWF **fournit**, et que CC BY §3(a)(1) oblige donc à conserver.
#: Les trois mentions sont reprises mot pour mot de sa page de licence,
#: relevée le 24/11/2026 ; seule la phrase d'attribution est adaptée, et
#: uniquement dans les termes que le concédant rend lui-même
#: interchangeables — « this document/data/output/Results ».
_ECMWF = Agent(
    name="European Centre for Medium-Range Weather Forecasts (ECMWF)",
    roles=("producer", "licensor"),
    url="https://www.ecmwf.int",
)
SOURCE_RIGHTS = Rights(
    producer=_ECMWF,
    licensor=_ECMWF,
    license_id=SOURCE_LICENSE,
    license_url="https://creativecommons.org/licenses/by/4.0/",
    attribution=(
        "This data is based on data and products of the European Centre "
        "for Medium-Range Weather Forecasts (ECMWF)."
    ),
    copyright_notice=(
        'Copyright "This service is based on data and products of the '
        'European Centre for Medium-Range Weather Forecasts (ECMWF)".'
    ),
    disclaimer=(
        "ECMWF does not accept any liability whatsoever for any error or "
        "omission in the data, their availability, or for any loss or "
        "damage arising from their use."
    ),
    #: Le second instrument. Le taire annoncerait une licence plus
    #: permissive que celle qui s'applique réellement.
    additional_terms=("ECMWF Terms of Use: https://apps.ecmwf.int/datasets/licences/general/",),
)

#: Origines équivalentes exposées par le client officiel. Les trois miroirs
#: infonuagiques servent de repli quand le portail d'ECMWF est saturé.
ORIGINS = ("ecmwf", "aws", "azure", "google")

#: Paramètres de surface du premier périmètre : température et point de rosée
#: à 2 m, composantes du vent à 10 m.
DEFAULT_PARAMETERS = ("2t", "2d", "10u", "10v")

#: Flux servis par les données ouvertes. Vocabulaire **fermé**, relevé dans le
#: client officiel et confirmé par la documentation le 16/10/2026.
#:
#: `scda` et `scwv` portaient les réseaux de 06 et 18 UTC jusqu'au cycle 50r1,
#: opérationnel le 12/05/2026 ; ils sont depuis sous `oper` et `wave`. Les
#: garder permet de lire une archive antérieure sans cas particulier.
STREAMS = ("oper", "wave", "enfo", "waef", "scda", "scwv")

#: Types de produit. `fc` déterministe, `pf` les membres perturbés, `cf` le
#: contrôle, `em` et `es` moyenne et écart-type d'ensemble, `ep` les
#: probabilités.
#:
#: **Depuis le cycle 50r1, le contrôle d'`enfo` a disparu** : il se prend dans
#: `oper`/`fc`, identique à la prévision haute résolution. `cf` reste admis
#: pour `waef` et pour les archives antérieures.
TYPES = ("fc", "pf", "cf", "em", "es", "ep")

#: Types de niveau. `sfc` la surface, `pl` les niveaux de pression, `sol` le
#: sol. Relevé sur l'index d'ensemble du 16/10/2026 : 1 800 messages en `sfc`,
#: 6 300 en `pl`, 400 en `sol`.
LEVTYPES = ("sfc", "pl", "sol", "hl")
#: `hl` — niveaux hauteur — est ajouté le 22/10/2026 **avant d'en avoir
#: besoin**, et c'est délibéré. La migration MTG2 déplace `100u`, `100v`,
#: `200u` et `200v` vers `u` et `v` sur `levtype=hl` ; le jour de la bascule,
#: toute requête de vent à 100 m serait refusée par **notre propre
#: validation**, avec un message qui accuserait l'appelant. Mesuré au même
#: moment : à `tablesVersion 35`, 44 `paramId` cessent d'être encodables sous
#: le centre 98 — le flux open data en déclare 32, donc trois crans sous la
#: bascule.

#: Flux qui portent des membres, et pour lesquels un numéro a un sens.
ENSEMBLE_STREAMS = ("enfo", "waef")

#: Nombre de membres perturbés servis. Mesuré le 16/10/2026 sur l'index réel :
#: numéros 1 à 50. Avant le cycle 50r1 le fichier en portait 51, contrôle
#: compris.
MEMBERS = 50

#: Modèle et grille demandés au client officiel. Ils figurent aussi dans le
#: nom des granules : un nom doit dire ce qu'il porte.
MODEL = "ifs"
RESOLUTION = "0p25"

#: Forme admise d'un paramètre. **Liste blanche, et c'est une défense** : le
#: paramètre entre dans le nom du granule, et `../evade` au milieu d'un nom ne
#: sort plus de la racine — il s'y résout, et le garde-fou de chemin le
#: laisse passer.
PARAMETER = re.compile(r"^[A-Za-z0-9_]{1,32}$")

#: Plafond de volume par exécution. Généreux au regard des 2,8 Mo attendus,
#: mais borné bien en deçà des 135 Mo du fichier complet.
DEFAULT_MAX_BYTES = 64 * 1024 * 1024


@dataclass(frozen=True)
class _Attempt:
    """Ce qu'une tentative réussie a rapporté. Interne au processus."""

    artefacts: list[Path]
    downloaded: int
    run: datetime
    sent: dict[str, Any]


def _members(numbers: tuple[int, ...]) -> str:
    """Les membres, en suites contiguës : `1to7_9`. **Jamais `1-7`**, qui se
    lirait aussi bien (1, 7) que 1 à 7."""
    ordered = sorted(numbers)
    runs_of: list[list[int]] = []
    for number in ordered:
        if runs_of and number == runs_of[-1][-1] + 1:
            runs_of[-1].append(number)
        else:
            runs_of.append([number])
    return "_".join(str(run[0]) if len(run) == 1 else f"{run[0]}to{run[-1]}" for run in runs_of)


def reference_times(content: bytes) -> tuple[datetime, ...]:
    """La date de référence de chaque message GRIB2 d'un fichier, lue en section 1.

    **Bibliothèque standard seule** : l'extra `ecmwf` n'inclut pas la pile de
    décodage, et cette lecture ne demande que treize octets par message.
    Section 0 : seize octets, la longueur totale du message aux octets 9 à 16.
    Section 1 : l'année aux octets 13 et 14, puis mois, jour, heure, minute,
    seconde (WMO GRIB2, tableau de la section 1).
    """
    times: list[datetime] = []
    offset = 0
    while offset < len(content):
        if content[offset : offset + 4] != b"GRIB" or len(content) < offset + 35:
            raise EcmwfIfsError(f"Not a GRIB message at byte {offset}.")
        if content[offset + 7] != 2:
            raise EcmwfIfsError(f"GRIB edition {content[offset + 7]} at byte {offset}.")
        (length,) = struct.unpack(">Q", content[offset + 8 : offset + 16])
        if length < 35 or offset + length > len(content):
            raise EcmwfIfsError(f"Truncated GRIB message at byte {offset}.")
        section1 = offset + 16
        if content[section1 + 4] != 1:
            raise EcmwfIfsError(f"No section 1 after section 0 at byte {offset}.")
        year, month, day, hour, minute, second = struct.unpack(
            ">HBBBBB", content[section1 + 12 : section1 + 19]
        )
        times.append(datetime(year, month, day, hour, minute, second, tzinfo=UTC))
        offset += length
    return tuple(times)


class OpenDataClient(Protocol):
    """Ce que le connecteur attend d'un client ECMWF open data.

    Un protocole plutôt qu'un type concret : le client officiel le satisfait
    structurellement, et les tests peuvent le substituer sans réseau.
    """

    def retrieve(self, request: dict[str, Any], target: str) -> object: ...

    def latest(self, request: dict[str, Any]) -> datetime:
        """Le réseau le plus récent dont **toutes** les URL demandées répondent."""
        ...


class EcmwfIfsError(RuntimeError):
    """Échec d'une récupération ECMWF IFS."""


class RunNotFoundError(RuntimeError):
    """Aucun réseau ne porte la sélection sur cette origine.

    **Réessayable**, à la différence d'`EcmwfIfsError` : un miroir en retard
    sur le portail ne porte pas encore le dernier réseau, et l'origine
    suivante peut le porter. Le client officiel lève `ValueError` dans ce
    cas, que la table des erreurs non réessayables arrêtait.
    """


#: Erreurs qui **n'entraînent pas** de repli sur une autre origine : elles
#: viennent de la requête ou de nous, pas du diffuseur. Une autre origine
#: servirait la même donnée et échouerait de la même manière. Tout le reste —
#: réseau, HTTP, erreurs propres au client — déclenche une bascule.
#:
#: `UnsafeDestinationError` dérive de `ValueError` et y figure donc déjà.
NOT_RETRYABLE = (EcmwfIfsError, ValueError, TypeError)


@dataclass(frozen=True)
class EcmwfIfsRequest:
    """Sélection à télécharger.

    **Sans `date`, le réseau le plus récent qui porte la sélection**, résolu
    une fois par origine ; sans `time` non plus, quelle que soit son heure.
    `time` seul retient la dernière occurrence de cette heure. Une `date`
    s'écrit `AAAAMMJJ` et demande son heure : la convention relative du client
    officiel (`-1`) désignait la veille à 00 UTC, et non le dernier réseau.
    `step` est une échéance en heures.
    """

    parameters: tuple[str, ...] = DEFAULT_PARAMETERS
    step: int = 0
    #: Heure du réseau, en UTC. `None` : la plus récente publiée.
    time: int | None = None
    #: Jour du réseau, `AAAAMMJJ`. `None` : le dernier réseau publié.
    date: int | None = None
    #: Flux demandé. `oper` est la prévision déterministe atmosphérique,
    #: `wave` son équivalent pour les vagues, `enfo` et `waef` les ensembles.
    stream: str = "oper"
    #: Type de produit. `fc` pour un déterministe, `pf` pour des membres.
    type: str = "fc"
    #: Type de niveau. Le défaut reste la surface, de loin le plus demandé.
    levtype: str = "sfc"
    #: Membres voulus, **et c'est une borne de volume autant qu'une
    #: sélection**. Un fichier d'échéance d'ensemble porte 8 500 messages ;
    #: ne pas pouvoir se restreindre rendrait le flux inexploitable sous le
    #: plafond. Vide prend ce que le fichier contient.
    numbers: tuple[int, ...] = ()
    #: Origines à tenter, **dans l'ordre**. Le connecteur passe à la suivante
    #: quand une origine est inaccessible. L'ordre vient en général de
    #: `CatalogEntry.origins()`, que l'appelant résout — un connecteur n'a pas
    #: à connaître le catalogue.
    origins: tuple[str, ...] = ("ecmwf",)

    def __post_init__(self) -> None:
        if not self.parameters:
            raise ValueError("At least one parameter is required.")
        rejected = sorted(p for p in self.parameters if not PARAMETER.match(p))
        if rejected:
            raise UnsafeDestinationError(
                f"Parameter name(s) {rejected} are not plain identifiers "
                f"({PARAMETER.pattern}); a parameter enters the file name."
            )
        if len(set(self.parameters)) != len(self.parameters):
            raise ValueError("A parameter cannot appear twice in the selection.")
        if self.time is not None and self.time not in (0, 6, 12, 18):
            raise ValueError(f"Unknown run hour {self.time}. Expected 0, 6, 12 or 18 UTC.")
        if self.date is not None:
            if not 19000101 <= self.date <= 99991231:
                raise ValueError(
                    f"date={self.date}: write the day as YYYYMMDD, or omit it for the "
                    "latest run. A relative date designates a calendar day at 00 UTC, "
                    "not the latest run."
                )
            if self.time is None:
                raise ValueError("A date designates a run only with its hour: give time too.")
            datetime.strptime(str(self.date), "%Y%m%d")
        if not self.origins:
            raise ValueError("At least one origin is required.")
        inconnues = sorted(set(self.origins) - set(ORIGINS))
        if inconnues:
            raise ValueError(
                f"Unknown origin(s): {', '.join(inconnues)}. Expected one of {ORIGINS}."
            )
        if len(set(self.origins)) != len(self.origins):
            raise ValueError("An origin cannot appear twice in the fallback order.")
        if self.step < 0:
            raise ValueError("The forecast step cannot be negative.")
        if self.stream not in STREAMS:
            raise ValueError(f"Unknown stream {self.stream!r}. Expected one of {STREAMS}.")
        if self.type not in TYPES:
            raise ValueError(f"Unknown type {self.type!r}. Expected one of {TYPES}.")
        if self.levtype not in LEVTYPES:
            raise ValueError(f"Unknown level type {self.levtype!r}. Expected one of {LEVTYPES}.")
        # Un numero de membre sur un flux deterministe n'a pas de sens, et le
        # service l'ignorerait en silence -- on prefere le dire.
        if self.numbers and self.stream not in ENSEMBLE_STREAMS:
            raise ValueError(
                f"Members only apply to ensemble streams {ENSEMBLE_STREAMS}, "
                f"not to {self.stream!r}."
            )
        out_of_range = sorted(n for n in self.numbers if not 1 <= n <= MEMBERS)
        if out_of_range:
            raise ValueError(
                f"Member number(s) out of range: {out_of_range}. Expected 1 to {MEMBERS}."
            )
        if len(set(self.numbers)) != len(self.numbers):
            raise ValueError("A member cannot appear twice in the selection.")


class EcmwfIfsOpenDataConnector(BaseConnector):
    """Télécharge une sélection de messages GRIB2 depuis ECMWF open data.

    Le client officiel n'expose **aucun délai maximal** de requête, et ses
    valeurs de reprise par défaut — 500 tentatives espacées de 120 secondes —
    autorisent une attente de plusieurs heures. Les valeurs retenues ici sont
    délibérément basses.
    """

    def __init__(
        self,
        destination: Path,
        request: EcmwfIfsRequest | None = None,
        *,
        max_bytes: int = DEFAULT_MAX_BYTES,
        max_retries: int = 3,
        retry_after: int = 10,
        run_id: str | None = None,
        client_factory: Callable[..., OpenDataClient] | None = None,
    ) -> None:
        super().__init__(SOURCE_NAME)
        self.destination = destination
        self.request = request or EcmwfIfsRequest()
        self.max_bytes = max_bytes
        self.max_retries = max_retries
        self.retry_after = retry_after
        #: Fourni par l'appelant quand il en a un — l'identifiant d'exécution
        #: d'un ordonnanceur corrèle alors nos journaux aux siens.
        self.run_id = run_id or str(uuid.uuid4())
        self._client_factory = client_factory

    def _client(self, origin: str) -> OpenDataClient:  # couvert par les tests reseau
        if self._client_factory is not None:
            return self._client_factory(
                source=origin,
                maximum_retries=self.max_retries,
                retry_after=self.retry_after,
            )
        try:
            from ecmwf.opendata import Client
        except ImportError as exc:  # pragma: no cover - depend de l'extra
            raise EcmwfIfsError(
                "The official client is missing. Install the extra: "
                "uv sync --all-packages --extra ecmwf"
            ) from exc
        client: OpenDataClient = Client(
            source=origin,
            model=MODEL,
            resol=RESOLUTION,
            verify=True,
            maximum_retries=self.max_retries,
            retry_after=self.retry_after,
        )
        return client

    def _selection(self) -> dict[str, Any]:
        """La sélection commune à tous les paramètres, sans date ni paramètre."""
        mars: dict[str, Any] = {
            "step": self.request.step,
            "stream": self.request.stream,
            "type": self.request.type,
            "levtype": self.request.levtype,
        }
        # `number` n'est pose que s'il est demande : le client officiel refuse
        # la cle sur un flux deterministe.
        if self.request.numbers:
            mars["number"] = list(self.request.numbers)
        return mars

    def _resolve(self, client: OpenDataClient) -> datetime:
        """Le réseau à prendre sur cette origine, **une fois pour tous les paramètres**.

        Laisser le client officiel le résoudre à chaque paramètre mélangeait
        deux réseaux dans une même acquisition dès qu'une publication tombait
        entre deux requêtes. `latest()` retient le premier réseau dont toutes
        les URL demandées répondent : un réseau sans l'échéance demandée est
        sauté.
        """
        if self.request.date is not None and self.request.time is not None:
            day = datetime.strptime(str(self.request.date), "%Y%m%d")
            return day.replace(hour=self.request.time, tzinfo=UTC)
        query = {**self._selection(), "param": list(self.request.parameters)}
        if self.request.time is not None:
            query["time"] = self.request.time
        try:
            run = client.latest(query)
        except ValueError as error:
            raise RunNotFoundError(f"No model run carries the selection: {error}") from error
        return run.replace(tzinfo=UTC) if run.tzinfo is None else run.astimezone(UTC)

    def granule_name(self, parameter: str, run: datetime) -> str:
        """Le nom d'un granule : **tout ce qui le distingue d'un autre**.

        Réseau, flux, type, niveau, paramètre, échéance et membres. Sans le
        réseau, deux exécutions écrivaient le même nom et la seconde écrasait
        la première ; sans les membres, deux sélections d'ensemble aussi.
        """
        name = (
            f"{MODEL}__{RESOLUTION}__{run_label(run)}__{self.request.stream}__"
            f"{self.request.type}__{self.request.levtype}__{parameter}__{self.request.step}h"
        )
        if self.request.numbers:
            name += f"__m{_members(self.request.numbers)}"
        return f"{name}.grib2"

    def _download(self, root: Path, origin: str, created: list[Path]) -> _Attempt:
        client = self._client(origin)
        run = self._resolve(client)
        sent = {**self._selection(), "date": int(f"{run:%Y%m%d}"), "time": run.hour}
        artefacts: list[Path] = []
        downloaded = 0
        for parameter in self.request.parameters:
            target = safe_target(root, self.granule_name(parameter, run))
            if not target.exists():
                created.append(target)
            # Le client officiel écrit lui-même, à l'emplacement qu'on lui
            # désigne : on lui désigne donc le provisoire. Le plafond est
            # vérifié **avant** publication, de sorte qu'un dépassement ne
            # laisse rien sous le nom définitif.
            with atomic_write(target) as provisoire:
                client.retrieve(request={**sent, "param": parameter}, target=str(provisoire))

                if not provisoire.exists():
                    raise EcmwfIfsError(f"No file produced for parameter {parameter!r}.")
                size = provisoire.stat().st_size
                if downloaded + size > self.max_bytes:
                    raise EcmwfIfsError(
                        f"Downloaded volume above the {self.max_bytes} byte ceiling. "
                        "The check runs after the write: the client does not expose the "
                        "stream, so the transfer cannot be interrupted midway."
                    )
                # Le fichier dit son réseau : on le lit plutôt que de croire
                # la requête. Un écart ne se publie pas.
                read_times = reference_times(provisoire.read_bytes())
                others = sorted({t for t in read_times if t != run})
                if others:
                    raise EcmwfIfsError(
                        f"Parameter {parameter!r}: run {run_label(run)} was requested, the "
                        f"file carries {', '.join(run_label(t) for t in others)}."
                    )
            downloaded += size
            artefacts.append(target)
        return _Attempt(artefacts, downloaded, run, sent)

    def _start_fields(self, origin: str, attempt: int) -> dict[str, Any]:
        return fetch_started_fields(
            source=SOURCE_NAME,
            run_id=self.run_id,
            origin=origin,
            attempt=attempt,
            details={
                "parameters": list(self.request.parameters),
                "step": self.request.step,
            },
        )

    def _tenter(self, root: Path, origin: str) -> _Attempt:
        """Une tentative sur une origine. En cas d'échec, retire **ce qu'elle a
        créé, et rien d'autre** : un granule d'une autre exécution, au même
        nom ou non, reste en place."""
        created: list[Path] = []
        try:
            return self._download(root, origin, created)
        except Exception:
            for leftover in created:
                leftover.unlink(missing_ok=True)
            raise

    def fetch(self) -> ConnectorResult:
        root = self.destination.resolve()
        root.mkdir(parents=True, exist_ok=True)

        started_at = datetime.now(UTC)
        start = time.perf_counter_ns()
        origins = self.request.origins

        attempt: _Attempt | None = None
        retenue = ""
        for rang, origin in enumerate(origins, start=1):
            _log.info(
                "ECMWF IFS retrieval started",
                extra=self._start_fields(origin, rang),
            )
            try:
                attempt = self._tenter(root, origin)
            except NOT_RETRYABLE as error:
                # Un défaut de notre fait ou de la requête : une autre origine
                # servirait la même donnée et échouerait de la même manière.
                _log.error(
                    "ECMWF IFS retrieval failed, no fallback",
                    extra={
                        **self._start_fields(origin, rang),
                        **failure_fields(error),
                        "event.duration": time.perf_counter_ns() - start,
                    },
                )
                raise
            except Exception as error:
                # Un repli reste un incident mineur ; l'échec de la dernière
                # origine est terminal et doit remonter comme tel.
                last = rang == len(origins)
                journalise = _log.error if last else _log.warning
                journalise(
                    "Toutes les origines sont inaccessibles"
                    if last
                    else "Origine inaccessible, repli sur la suivante",
                    extra={
                        **self._start_fields(origin, rang),
                        **failure_fields(error),
                        "event.duration": time.perf_counter_ns() - start,
                    },
                )
                if last:
                    raise
                continue
            retenue = origin
            break

        if attempt is None:  # pragma: no cover - garde de typage : la boucle a levé
            raise EcmwfIfsError("No origin was attempted.")
        artefacts, downloaded = attempt.artefacts, attempt.downloaded
        result = ConnectorResult(
            source=SOURCE_NAME,
            outcome="success",
            message=(
                f"{len(artefacts)} GRIB2 message(s) retrieved from origin "
                f"{retenue!r}, {downloaded} bytes."
            ),
            run_id=self.run_id,
            origin=retenue,
            started_at=started_at,
            duration_ns=time.perf_counter_ns() - start,
            bytes_downloaded=downloaded,
            retrieval=Retrieval(
                artefacts=tuple(artefacts),
                retrieved_at=datetime.now(UTC),
                dataset=SOURCE_NAME,
                origin=retenue,
                # Ce qui a été **demandé**, ce qui a été **envoyé**, et le
                # réseau effectivement pris : trois choses distinctes dès que
                # la date est laissée au résolveur.
                selection={
                    "parameters": list(self.request.parameters),
                    "step": self.request.step,
                    "run": f"{attempt.run:%Y-%m-%dT%H:%M:%SZ}",
                    "requested_date": self.request.date,
                    "requested_time": self.request.time,
                    "sent": {
                        **attempt.sent,
                        "param": list(self.request.parameters),
                        "model": MODEL,
                        "resol": RESOLUTION,
                    },
                    "origins": list(self.request.origins),
                },
                agent=AGENT,
                license=SOURCE_LICENSE,
                rights=SOURCE_RIGHTS,
                cdm_data_type=CDM_DATA_TYPE,
            ),
        )
        _log.info("ECMWF IFS retrieval finished", extra=fetch_finished_fields(result))
        return result


__all__ = [
    "AGENT",
    "CDM_DATA_TYPE",
    "DEFAULT_MAX_BYTES",
    "DEFAULT_PARAMETERS",
    "ENSEMBLE_STREAMS",
    "LEVTYPES",
    "MEMBERS",
    "MODEL",
    "NOT_RETRYABLE",
    "ORIGINS",
    "PARAMETER",
    "RESOLUTION",
    "SOURCE_FORMAT",
    "SOURCE_KIND",
    "SOURCE_LICENSE",
    "SOURCE_NAME",
    "SOURCE_PROVIDER",
    "SOURCE_RIGHTS",
    "SOURCE_URL",
    "STREAMS",
    "TYPES",
    "EcmwfIfsError",
    "EcmwfIfsOpenDataConnector",
    "EcmwfIfsRequest",
    "OpenDataClient",
    "RunNotFoundError",
    "reference_times",
]
