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

import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

from x10_models import Agent, CdmDataType, Retrieval, Rights

from .base import AGENT, BaseConnector, ConnectorResult, atomic_write, safe_target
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

#: Plafond de volume par exécution. Généreux au regard des 2,8 Mo attendus,
#: mais borné bien en deçà des 135 Mo du fichier complet.
DEFAULT_MAX_BYTES = 64 * 1024 * 1024


class OpenDataClient(Protocol):
    """Ce que le connecteur attend d'un client ECMWF open data.

    Un protocole plutôt qu'un type concret : le client officiel le satisfait
    structurellement, et les tests peuvent le substituer sans réseau.
    """

    def retrieve(self, request: dict[str, Any], target: str) -> None: ...


class EcmwfIfsError(RuntimeError):
    """Échec d'une récupération ECMWF IFS."""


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

    `date = -1` désigne la dernière exécution disponible, convention du client
    officiel. `step` est une échéance en heures.
    """

    parameters: tuple[str, ...] = DEFAULT_PARAMETERS
    step: int = 0
    time: int = 0
    date: int = -1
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
            model="ifs",
            resol="0p25",
            verify=True,
            maximum_retries=self.max_retries,
            retry_after=self.retry_after,
        )
        return client

    def _mars_request(self, parameter: str) -> dict[str, Any]:
        mars: dict[str, Any] = {
            "date": self.request.date,
            "time": self.request.time,
            "step": self.request.step,
            "stream": self.request.stream,
            "type": self.request.type,
            "levtype": self.request.levtype,
            "param": parameter,
        }
        # `number` n'est pose que s'il est demande : le client officiel refuse
        # la cle sur un flux deterministe.
        if self.request.numbers:
            mars["number"] = list(self.request.numbers)
        return mars

    def _download(self, root: Path, origin: str) -> tuple[list[Path], int]:
        client = self._client(origin)
        artefacts: list[Path] = []
        downloaded = 0
        for parameter in self.request.parameters:
            target = safe_target(root, f"{parameter}-{self.request.step}h.grib2")
            # Le client officiel écrit lui-même, à l'emplacement qu'on lui
            # désigne : on lui désigne donc le provisoire. Le plafond est
            # vérifié **avant** publication, de sorte qu'un dépassement ne
            # laisse rien sous le nom définitif.
            with atomic_write(target) as provisoire:
                client.retrieve(request=self._mars_request(parameter), target=str(provisoire))

                if not provisoire.exists():
                    raise EcmwfIfsError(f"No file produced for parameter {parameter!r}.")
                size = provisoire.stat().st_size
                if downloaded + size > self.max_bytes:
                    raise EcmwfIfsError(
                        f"Downloaded volume above the {self.max_bytes} byte ceiling. "
                        "The check runs after the write: the client does not expose the "
                        "stream, so the transfer cannot be interrupted midway."
                    )
            downloaded += size
            artefacts.append(target)
        return artefacts, downloaded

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

    def _tenter(self, root: Path, origin: str) -> tuple[list[Path], int]:
        """Une tentative sur une origine. Nettoie derrière elle en cas d'échec,
        faute de quoi un fichier partiel subsisterait avant la bascule."""
        try:
            return self._download(root, origin)
        except Exception:
            for reste in root.glob(f"*-{self.request.step}h.grib2"):
                reste.unlink(missing_ok=True)
            raise

    def fetch(self) -> ConnectorResult:
        root = self.destination.resolve()
        root.mkdir(parents=True, exist_ok=True)

        started_at = datetime.now(UTC)
        start = time.perf_counter_ns()
        origins = self.request.origins

        artefacts: list[Path] = []
        downloaded = 0
        retenue = ""
        for rang, origin in enumerate(origins, start=1):
            _log.info(
                "ECMWF IFS retrieval started",
                extra=self._start_fields(origin, rang),
            )
            try:
                artefacts, downloaded = self._tenter(root, origin)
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
                selection={
                    "parameters": list(self.request.parameters),
                    "step": self.request.step,
                    "time": self.request.time,
                    "date": self.request.date,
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
    "NOT_RETRYABLE",
    "ORIGINS",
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
]
