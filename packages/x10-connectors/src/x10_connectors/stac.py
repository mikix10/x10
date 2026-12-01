"""Acquisition d'imagerie décrite par un catalogue STAC et servie en COG.

**Le mécanisme, pas les valeurs.** Ce module sait chercher dans un
catalogue STAC, lire une fenêtre d'un COG distant et la rapporter en
granule ; il ne sait rien d'une source. Chaque source — Sentinel-2, NASA
HLS, Copernicus DEM — se décrit par une `StacSource` dans son propre module,
qui porte son catalogue, ses collections, sa licence et ses hôtes admis.

**Le granule est une fenêtre GeoTIFF, et il se défend seul.** Il conserve
l'échelle et le décalage **du fichier source, lus en pleine résolution**, et
porte en balises ce que le catalogue déclarait de la même bande. La
normalisation (`geotiff`) peut ainsi confronter les deux déclarations sans
consulter le catalogue ni lire un fichier annexe :

| Où | Ce qui y est |
|---|---|
| échelle et décalage GDAL de la bande | ceux du fichier source, pleine résolution |
| balises `X10_CATALOGUE_*` | `raster:bands` de l'item, et « décalage déjà appliqué » |
| balises `X10_*` | collection, item, hôte, plateforme, date, version de traitement |

Trois pièges mesurés le 30/11 et le 01/12/2026 décident de la forme :

- **Un aperçu perd l'échelle** (X10-DIV-0022) : la fenêtre se lit toujours
  en pleine résolution, et l'échelle se prend au jeu de pleine résolution.
- **Un `200` peut porter une page de connexion** (X10-DIV-0023) : l'octet
  magique du TIFF est vérifié avant toute lecture GDAL.
- **L'URL signée de la NASA refuse `HEAD`** (X10-DIV-0026), et GDAL commence
  par là : `CPL_VSIL_CURL_USE_HEAD=NO`.

**Une adresse d'actif est une entrée non fiable** : elle vient d'un
catalogue tiers. Elle n'est lue que si elle est en `https` et si son hôte
figure parmi ceux que la source déclare.

Les dépendances (`pystac-client`, `rasterio`) sont dans l'extra `stac` et
ne se chargent qu'à l'usage : le module s'importe sans elles.
"""

from __future__ import annotations

import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

from x10_models import Retrieval, Rights

from .base import AGENT, BaseConnector, ConnectorResult, atomic_write, safe_target
from .observability import (
    connector_logger,
    failure_fields,
    fetch_finished_fields,
    fetch_started_fields,
)

if TYPE_CHECKING:  # pragma: no cover
    import numpy as np
    from pydantic import SecretStr

_log = connector_logger(__name__)

#: Délai maximal d'une requête, en secondes. Jamais de lecture sans borne.
TIMEOUT = 60

#: Plafond de pixels d'une fenêtre, par bande. Une tuile Sentinel-2 entière
#: à 10 m en compte 120 millions ; une zone d'intérêt, quelques millions.
#: Le dépasser doit être un acte délibéré, pas l'effet d'une emprise mal
#: bornée — la décision du 01/12/2026 retient la fenêtre, pas la tuile.
DEFAULT_MAX_PIXELS = 16 * 1024 * 1024

#: Plafond du volume écrit par exécution, tous granules confondus.
DEFAULT_MAX_BYTES = 512 * 1024 * 1024

#: Octets magiques d'un TIFF et d'un BigTIFF, petit- et gros-boutistes.
TIFF_MAGIC = (b"II*\x00", b"MM\x00*", b"II+\x00", b"MM\x00+")

#: Préfixe des balises qu'X10 pose sur un granule.
TAG_PREFIX = "X10_"

#: Options GDAL de toute lecture distante. Chacune répond à une mesure ou à
#: une règle de sécurité ; aucune n'est un réglage de confort.
GDAL_OPTIONS: Mapping[str, str] = {
    # Jamais de requête sans borne, et des reprises comptées.
    "GDAL_HTTP_TIMEOUT": str(TIMEOUT),
    "GDAL_HTTP_MAX_RETRY": "3",
    "GDAL_HTTP_RETRY_DELAY": "2",
    # Sans quoi GDAL liste le « répertoire » distant à la recherche de
    # fichiers annexes : des requêtes pour rien, et parfois un refus.
    "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR",
    "CPL_VSIL_CURL_ALLOWED_EXTENSIONS": ".tif,.TIF,.tiff",
    # X10-DIV-0026 : l'URL signée de la NASA répond 403 à un HEAD.
    "CPL_VSIL_CURL_USE_HEAD": "NO",
}


class StacError(RuntimeError):
    """Échec d'une acquisition STAC/COG."""


class UntrustedHrefError(StacError):
    """Une adresse d'actif n'est ni en `https`, ni chez un hôte admis."""


class NotATiffError(StacError):
    """La réponse ne porte pas un TIFF, quel que soit son statut HTTP."""


class WindowTooLargeError(StacError):
    """La fenêtre demandée dépasse le plafond de pixels."""


class EmptyWindowError(StacError):
    """L'emprise demandée ne recoupe pas l'image."""


def _sans_requete(url: str) -> str:
    """L'adresse sans sa chaîne de requête : une URL signée porte l'identité
    du compte en paramètre, et ne doit atteindre ni un message ni un journal."""
    morceaux = urllib.parse.urlsplit(url)
    return urllib.parse.urlunsplit((morceaux.scheme, morceaux.netloc, morceaux.path, "", ""))


def checked_href(href: str, allowed_hosts: Sequence[str]) -> str:
    """Rend l'adresse si elle est sûre à lire, et lève sinon.

    `https` seulement, et un hôte **égal** à l'un des hôtes admis — pas un
    suffixe : `exemple.org.attaquant.net` se termine par un nom admis.
    """
    morceaux = urllib.parse.urlsplit(href)
    if morceaux.scheme != "https":
        raise UntrustedHrefError(f"Asset href is not https: {_sans_requete(href)!r}.")
    if (morceaux.hostname or "") not in allowed_hosts:
        raise UntrustedHrefError(
            f"Asset host {morceaux.hostname!r} is not among the source's allowed hosts."
        )
    return href


@dataclass(frozen=True)
class Band:
    """Une bande que la source sait servir, et ce qu'elle mesure.

    `asset` est la clé de l'actif dans l'item — le nom de l'hôte, qui varie —,
    `common_name` le nom normalisé STAC `eo`, qui ne varie pas.
    """

    common_name: str
    asset: str
    standard_name: str
    units: str
    central_wavelength_um: float | None = None
    #: La valeur stockée est-elle **codée** — une réflectance multipliée par
    #: 10 000 — ou déjà physique, comme une altitude en mètres ? Une valeur
    #: codée sans échelle déclarée perd son nom standard à la normalisation.
    requires_declared_scale: bool = True


@dataclass(frozen=True)
class Origin:
    """Un catalogue et une collection qui servent la source."""

    name: str
    api_url: str
    collection: str
    allowed_hosts: tuple[str, ...]
    #: Agent qui sert les fichiers, pour la provenance.
    host: str
    #: Les noms d'actifs de cette origine, quand ils diffèrent du nom commun.
    assets: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class StacSource:
    """Tout ce qu'une source d'imagerie déclare. Les valeurs, pas le mécanisme."""

    name: str
    dataset: str
    rights: Rights
    origins: tuple[Origin, ...]
    bands: tuple[Band, ...]
    #: Constellation, si l'item ne la déclare pas lui-même.
    constellation: str | None = None
    #: Propriétés STAC à recopier en provenance, telles que l'hôte les écrit.
    provenance_properties: tuple[str, ...] = ()

    def origin(self, name: str) -> Origin:
        for origine in self.origins:
            if origine.name == name:
                return origine
        connues = ", ".join(o.name for o in self.origins)
        raise ValueError(f"Unknown origin {name!r} for {self.name}. Expected one of {connues}.")

    def band(self, common_name: str) -> Band:
        for bande in self.bands:
            if bande.common_name == common_name:
                return bande
        connues = ", ".join(b.common_name for b in self.bands)
        raise ValueError(f"Unknown band {common_name!r} for {self.name}. Expected {connues}.")


@dataclass(frozen=True)
class StacRequest:
    """Ce qu'on demande : une zone, une période, des bandes.

    `bbox` est en WGS84, ouest-sud-est-nord. `start` et `end` bornent la
    date d'acquisition, en `AAAA-MM-JJ`. `origins = ()` prend l'ordre de la
    source ; une liste force l'ordre, et une seule origine interdit la
    bascule — c'est ainsi qu'on lit délibérément un hôte donné.
    """

    bbox: tuple[float, float, float, float]
    start: str
    end: str
    bands: tuple[str, ...]
    max_cloud_cover: float | None = None
    max_items: int = 1
    origins: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        ouest, sud, est, nord = self.bbox
        if not (-180 <= ouest < est <= 180 and -90 <= sud < nord <= 90):
            raise ValueError(f"Invalid WGS84 bbox (west, south, east, north): {self.bbox}.")
        if not self.bands:
            raise ValueError("At least one band is required.")
        if len(set(self.bands)) != len(self.bands):
            raise ValueError("A band cannot appear twice in the request.")
        if self.max_items < 1:
            raise ValueError("max_items must be at least 1.")


# --- Les deux accès, substituables -------------------------------------------


class Catalogue(Protocol):
    """Recherche STAC. Un protocole : les tests le substituent."""

    def search(
        self, origin: Origin, request: StacRequest, *, limit: int
    ) -> list[dict[str, Any]]: ...


@dataclass
class RasterWindow:
    """Une fenêtre lue en pleine résolution, et ce que le fichier déclarait."""

    data: np.ndarray
    crs: str
    transform: tuple[float, float, float, float, float, float]
    nodata: float | None
    scale: float
    offset: float
    dtype: str


class Reader(Protocol):
    """Lecture d'une fenêtre de COG. Un protocole : les tests le substituent."""

    def read(
        self, href: str, bbox: tuple[float, float, float, float], *, max_pixels: int
    ) -> RasterWindow: ...


class PystacCatalogue:  # couvert par les tests reseau
    """La recherche par `pystac-client`, qui suit la pagination et les liens."""

    def search(self, origin: Origin, request: StacRequest, *, limit: int) -> list[dict[str, Any]]:
        from pystac_client import Client

        client = Client.open(origin.api_url, timeout=TIMEOUT)
        requete: dict[str, Any] = {
            "collections": [origin.collection],
            "bbox": list(request.bbox),
            "datetime": f"{request.start}T00:00:00Z/{request.end}T23:59:59Z",
            "max_items": limit,
        }
        if request.max_cloud_cover is not None:
            requete["query"] = {"eo:cloud_cover": {"lt": request.max_cloud_cover}}
        return [item.to_dict() for item in client.search(**requete).items()]


def tiff_magic(href: str, headers: Mapping[str, str]) -> None:
    """Vérifie que l'adresse sert un TIFF, **avant** de la confier à GDAL.

    GDAL rapporte un refus d'accès comme un « format non reconnu »
    (X10-DIV-0026), et un hôte répond `200` avec une page HTML
    (X10-DIV-0023). Huit octets disent ce qui est servi.
    """
    requete = urllib.request.Request(href, headers={**headers, "Range": "bytes=0-7"})
    try:
        with urllib.request.urlopen(requete, timeout=TIMEOUT) as reponse:
            statut = int(reponse.status)
            genre = reponse.headers.get("Content-Type", "")
            debut = reponse.read(8)
    except urllib.error.HTTPError as erreur:
        raise NotATiffError(
            f"HTTP {erreur.code} for {_sans_requete(href)!r}: access refused or missing."
        ) from None
    if debut[:4] not in TIFF_MAGIC:
        raise NotATiffError(
            f"HTTP {statut} with {genre!r} for {_sans_requete(href)!r}: not a TIFF "
            f"(first bytes {debut[:4]!r})."
        )


class GdalReader:  # couvert par les tests reseau
    """Lecture d'une fenêtre par GDAL, à distance, en pleine résolution.

    Le jeton éventuel voyage en en-tête `Authorization: Bearer`, jamais dans
    l'URL ; il est reçu de l'appelant — le connecteur ne lit pas
    l'environnement.
    """

    def __init__(self, token: SecretStr | None = None) -> None:
        self._token = token

    def headers(self) -> dict[str, str]:
        if self._token is None:
            return {}
        return {"Authorization": f"Bearer {self._token.get_secret_value()}"}

    @contextmanager
    def _environnement(self) -> Iterator[None]:
        import rasterio

        options = dict(GDAL_OPTIONS)
        if self._token is not None:
            options["GDAL_HTTP_AUTH"] = "BEARER"
            options["GDAL_HTTP_BEARER"] = self._token.get_secret_value()
        with rasterio.Env(**options):
            yield

    def read(
        self, href: str, bbox: tuple[float, float, float, float], *, max_pixels: int
    ) -> RasterWindow:
        import rasterio
        from rasterio.warp import transform_bounds
        from rasterio.windows import Window, from_bounds

        tiff_magic(href, self.headers())
        with self._environnement(), rasterio.open(href, driver="GTiff") as src:
            if src.crs is None:
                raise StacError(f"No CRS in {_sans_requete(href)!r}.")
            limites = transform_bounds("EPSG:4326", src.crs, *bbox, densify_pts=21)
            fenetre = from_bounds(*limites, transform=src.transform)
            fenetre = fenetre.round_offsets().round_lengths()
            fenetre = fenetre.intersection(Window(0, 0, src.width, src.height))
            if fenetre.width <= 0 or fenetre.height <= 0:
                raise EmptyWindowError(f"The bbox {bbox} does not overlap the image.")
            if fenetre.width * fenetre.height > max_pixels:
                raise WindowTooLargeError(
                    f"Window of {int(fenetre.width)} x {int(fenetre.height)} pixels exceeds "
                    f"the {max_pixels} pixel ceiling."
                )
            donnees = src.read(1, window=fenetre)
            transform = src.window_transform(fenetre)
            return RasterWindow(
                data=donnees,
                crs=src.crs.to_string(),
                transform=tuple(transform)[:6],
                nodata=src.nodata,
                # Pleine résolution, toujours : X10-DIV-0022.
                scale=float(src.scales[0]),
                offset=float(src.offsets[0]),
                dtype=str(donnees.dtype),
            )


def write_granule(window: RasterWindow, target: Path, tags: Mapping[str, str]) -> int:
    """Écrit la fenêtre en GeoTIFF, avec la déclaration du fichier source.

    L'échelle et le décalage sont recopiés **tels que le fichier source les
    déclarait** — pas appliqués : la décision de les appliquer, et la
    confrontation au catalogue, appartiennent à la normalisation.
    """
    import rasterio

    hauteur, largeur = window.data.shape
    profil = {
        "driver": "GTiff",
        "width": largeur,
        "height": hauteur,
        "count": 1,
        "dtype": window.dtype,
        "crs": window.crs,
        "transform": rasterio.Affine(*window.transform),
        "nodata": window.nodata,
        "compress": "deflate",
    }
    with atomic_write(target) as provisoire, rasterio.open(provisoire, "w", **profil) as dst:
        dst.write(window.data, 1)
        dst.scales = (window.scale,)
        dst.offsets = (window.offset,)
        dst.update_tags(**{f"{TAG_PREFIX}{k}": v for k, v in tags.items()})
    return target.stat().st_size


# --- Le connecteur générique -------------------------------------------------


def _texte(valeur: object) -> str:
    """Une valeur d'item STAC rendue en balise, `None` compris."""
    return "" if valeur is None else str(valeur)


def _declaration_catalogue(item: dict[str, Any], asset: str) -> dict[str, str]:
    """Ce que l'item déclare de l'échelle et du décalage de cet actif.

    `raster:bands` vient de l'extension STAC `raster` ; l'indicateur
    `earthsearch:boa_offset_applied` est propre à un hôte (X10-DIV-0021), et
    recopié tel quel quand il existe.
    """
    bande = (item["assets"][asset].get("raster:bands") or [{}])[0]
    return {
        "CATALOGUE_SCALE": _texte(bande.get("scale")),
        "CATALOGUE_OFFSET": _texte(bande.get("offset")),
        "CATALOGUE_OFFSET_APPLIED": _texte(
            item["properties"].get("earthsearch:boa_offset_applied")
        ),
    }


class StacCogConnector(BaseConnector):
    """Rapporte une fenêtre par bande et par item, depuis la première origine qui répond.

    **La bascule entre origines est la redondance du catalogue** : une
    origine en échec passe la main à la suivante. Elle n'est **pas** un
    contrôle de cohérence — deux origines peuvent servir des valeurs
    différentes (X10-DIV-0021). Ce contrôle se fait en lisant délibérément
    deux origines, une par requête.
    """

    def __init__(
        self,
        source: StacSource,
        destination: Path,
        request: StacRequest,
        *,
        max_bytes: int = DEFAULT_MAX_BYTES,
        max_pixels: int = DEFAULT_MAX_PIXELS,
        run_id: str | None = None,
        catalogue: Catalogue | None = None,
        reader: Reader | None = None,
        token: SecretStr | None = None,
    ) -> None:
        super().__init__(source.name)
        for nom in request.bands:
            source.band(nom)
        for nom in request.origins:
            source.origin(nom)
        self.source = source
        self.destination = destination
        self.request = request
        self.max_bytes = max_bytes
        self.max_pixels = max_pixels
        self.run_id = run_id or str(uuid.uuid4())
        self.catalogue: Catalogue = catalogue or PystacCatalogue()
        self.reader: Reader = reader or GdalReader(token)

    def _origines(self) -> tuple[Origin, ...]:
        if self.request.origins:
            return tuple(self.source.origin(n) for n in self.request.origins)
        return self.source.origins

    def _items(self, origine: Origin) -> list[dict[str, Any]]:
        """Les items retenus : les moins nuageux d'abord, puis par date."""
        limite = max(50, self.request.max_items)
        trouves = self.catalogue.search(origine, self.request, limit=limite)
        if not trouves:
            raise StacError(
                f"No item in {origine.collection} for bbox {self.request.bbox} between "
                f"{self.request.start} and {self.request.end}."
            )

        def cle(item: dict[str, Any]) -> tuple[float, str, str]:
            nuages = item["properties"].get("eo:cloud_cover")
            return (
                float(nuages) if nuages is not None else 100.0,
                str(item["properties"].get("datetime", "")),
                str(item["id"]),
            )

        return sorted(trouves, key=cle)[: self.request.max_items]

    def _tags(
        self, origine: Origin, item: dict[str, Any], band: Band, asset: str
    ) -> dict[str, str]:
        props = item["properties"]
        tags = {
            "SOURCE": self.source.name,
            "DATASET": self.source.dataset,
            "ORIGIN": origine.name,
            "HOST": origine.host,
            "COLLECTION": origine.collection,
            "ITEM": str(item["id"]),
            "DATETIME": _texte(props.get("datetime")),
            "PLATFORM": _texte(props.get("platform")),
            "CONSTELLATION": _texte(props.get("constellation") or self.source.constellation),
            "BAND": band.common_name,
            "ASSET": asset,
            "STANDARD_NAME": band.standard_name,
            "UNITS": band.units,
            "CENTRAL_WAVELENGTH_UM": _texte(band.central_wavelength_um),
            "REQUIRES_DECLARED_SCALE": str(band.requires_declared_scale).lower(),
            **_declaration_catalogue(item, asset),
        }
        for propriete in self.source.provenance_properties:
            tags[f"PROPERTY_{propriete.replace(':', '_').upper()}"] = _texte(props.get(propriete))
        return tags

    def _depuis(self, origine: Origin, racine: Path) -> tuple[list[Path], int, list[str]]:
        artefacts: list[Path] = []
        ecrits = 0
        identifiants: list[str] = []
        try:
            for item in self._items(origine):
                identifiants.append(str(item["id"]))
                for nom in self.request.bands:
                    bande = self.source.band(nom)
                    asset = origine.assets.get(nom, bande.asset)
                    if asset not in item["assets"]:
                        raise StacError(f"Item {item['id']} has no asset {asset!r}.")
                    href = checked_href(item["assets"][asset]["href"], origine.allowed_hosts)
                    fenetre = self.reader.read(href, self.request.bbox, max_pixels=self.max_pixels)
                    nom_fichier = f"{origine.name}__{item['id']}__{nom}.tif"
                    cible = safe_target(racine, nom_fichier)
                    ecrits += write_granule(fenetre, cible, self._tags(origine, item, bande, asset))
                    artefacts.append(cible)
                    if ecrits > self.max_bytes:
                        raise StacError(
                            f"Volume above the {self.max_bytes} byte ceiling. "
                            "Narrow the bbox or raise `max_bytes`."
                        )
        except Exception:
            for fait in artefacts:
                fait.unlink(missing_ok=True)
            raise
        return artefacts, ecrits, identifiants

    def fetch(self) -> ConnectorResult:
        racine = self.destination.resolve()
        racine.mkdir(parents=True, exist_ok=True)
        started_at = datetime.now(UTC)
        debut = time.perf_counter_ns()
        details = {
            "bbox": list(self.request.bbox),
            "start": self.request.start,
            "end": self.request.end,
            "bands": list(self.request.bands),
        }
        echecs: list[str] = []
        for origine in self._origines():
            champs = fetch_started_fields(
                source=self.source.name, run_id=self.run_id, origin=origine.name, details=details
            )
            _log.info("STAC retrieval started", extra=champs)
            try:
                artefacts, ecrits, items = self._depuis(origine, racine)
            except Exception as erreur:
                echecs.append(f"{origine.name}: {type(erreur).__name__}: {erreur}")
                _log.error(
                    "STAC retrieval failed",
                    extra={
                        **champs,
                        **failure_fields(erreur),
                        "event.duration": time.perf_counter_ns() - debut,
                    },
                )
                continue
            resultat = ConnectorResult(
                source=self.source.name,
                outcome="success",
                message=(
                    f"{len(artefacts)} GeoTIFF window(s) from {len(items)} item(s) of "
                    f"{origine.collection}, {ecrits} bytes."
                ),
                run_id=self.run_id,
                origin=origine.name,
                started_at=started_at,
                duration_ns=time.perf_counter_ns() - debut,
                bytes_downloaded=ecrits,
                retrieval=Retrieval(
                    artefacts=tuple(artefacts),
                    retrieved_at=datetime.now(UTC),
                    dataset=self.source.dataset,
                    origin=origine.name,
                    selection={**details, "collection": origine.collection, "items": items},
                    agent=AGENT,
                    license=self.source.rights.license_id,
                    rights=self.source.rights,
                ),
            )
            _log.info("STAC retrieval finished", extra=fetch_finished_fields(resultat))
            return resultat
        raise StacError("Every origin failed: " + " | ".join(echecs))


__all__ = [
    "DEFAULT_MAX_BYTES",
    "DEFAULT_MAX_PIXELS",
    "GDAL_OPTIONS",
    "TAG_PREFIX",
    "TIFF_MAGIC",
    "TIMEOUT",
    "Band",
    "Catalogue",
    "EmptyWindowError",
    "GdalReader",
    "NotATiffError",
    "Origin",
    "PystacCatalogue",
    "RasterWindow",
    "Reader",
    "StacCogConnector",
    "StacError",
    "StacRequest",
    "StacSource",
    "UntrustedHrefError",
    "WindowTooLargeError",
    "checked_href",
    "tiff_magic",
    "write_granule",
]
