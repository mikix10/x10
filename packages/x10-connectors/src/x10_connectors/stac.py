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

import ipaddress
import math
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from http.client import HTTPMessage
from pathlib import Path
from typing import IO, TYPE_CHECKING, Any, Protocol

from x10_models import CdmDataType, Retrieval, Rights

from .base import AGENT, BaseConnector, ConnectorResult, atomic_write, safe_target
from .observability import (
    connector_logger,
    failure_fields,
    fetch_finished_fields,
    fetch_started_fields,
    redact,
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

#: Plafond de pixels d'une **tuile interne** du COG. GDAL décompresse une
#: tuile entière pour en lire un pixel : un fichier à tuile unique de
#: plusieurs milliards de pixels serait une bombe que `max_pixels`, qui borne
#: la fenêtre de sortie, ne verrait pas. Un COG Sentinel-2 a des tuiles de
#: 1 024 x 1 024.
MAX_BLOCK_PIXELS = 4096 * 4096

#: Nombre maximal de redirections suivies par le contrôle d'octet magique.
MAX_REDIRECTS = 5

#: Octets magiques d'un TIFF et d'un BigTIFF, petit- et gros-boutistes.
TIFF_MAGIC = (b"II*\x00", b"MM\x00*", b"II+\x00", b"MM\x00+")

#: Préfixe des balises qu'X10 pose sur un granule.
TAG_PREFIX = "X10_"

#: Options GDAL de toute lecture distante. Chacune répond à une mesure ou à
#: une règle de sécurité ; aucune n'est un réglage de confort.
GDAL_OPTIONS: Mapping[str, str | int] = {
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
    # Le cache de blocs de GDAL, borné en mégaoctets.
    "GDAL_CACHEMAX": 256,
}


class StacError(RuntimeError):
    """Échec d'une acquisition STAC/COG."""


class UntrustedHrefError(StacError):
    """Une adresse d'actif n'est ni en `https`, ni chez un hôte admis."""


class MissingTokenError(StacError):
    """Une origine exige un jeton, et l'appelant n'en a fourni aucun."""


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
    #: L'origine exige-t-elle le jeton ? **Il n'est envoyé qu'à elle** : un
    #: jeton confié au connecteur entier partirait vers les hôtes de toutes
    #: les origines, y compris celles qui n'en demandent pas.
    requires_token: bool = False
    #: Compartiments S3 publics que les items désignent en `s3://`, et leur
    #: adresse `https` mesurée. Une adresse `s3://` n'est jamais lue telle
    #: quelle : elle est réécrite ici, puis contrôlée comme les autres.
    s3_https: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class StacSource:
    """Tout ce qu'une source d'imagerie déclare. Les valeurs, pas le mécanisme."""

    name: str
    dataset: str
    #: Identifiant de la licence, toujours connu.
    license: str
    #: Ce que la licence oblige à conserver. **`None` quand le texte n'a pas
    #: pu être instruit** : l'absence se voit dans la sortie, elle n'est pas
    #: comblée par une mention de mémoire.
    rights: Rights | None
    origins: tuple[Origin, ...]
    bands: tuple[Band, ...]
    #: La forme de la donnée rapportée (ACDD `cdm_data_type`).
    cdm_data_type: CdmDataType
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
    date d'acquisition, en `AAAA-MM-JJ` ; sans eux la recherche ne filtre
    pas sur le temps, ce qui convient à un jeu statique comme un relief.
    `origins = ()` prend l'ordre de la source ; une liste force l'ordre, et
    une seule origine interdit la bascule — c'est ainsi qu'on lit
    délibérément un hôte donné.
    """

    bbox: tuple[float, float, float, float]
    start: str | None = None
    end: str | None = None
    bands: tuple[str, ...] = ()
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
        if (self.start is None) != (self.end is None):
            raise ValueError("start and end go together: give both, or neither.")


# --- Les deux accès, substituables -------------------------------------------


class Catalogue(Protocol):
    """Recherche STAC. Un protocole : les tests le substituent."""

    def search(self, origin: Origin, request: StacRequest, *, limit: int) -> list[dict[str, Any]]:
        """Les items d'une origine pour la requête, sous forme de dictionnaires STAC."""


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
        self,
        href: str,
        bbox: tuple[float, float, float, float],
        *,
        max_pixels: int,
        authenticated: bool = False,
    ) -> RasterWindow:
        """La fenêtre de l'emprise, lue en pleine résolution."""


class PystacCatalogue:  # couvert par les tests reseau
    """La recherche par `pystac-client`, qui suit la pagination et les liens."""

    def search(self, origin: Origin, request: StacRequest, *, limit: int) -> list[dict[str, Any]]:
        from pystac_client import Client

        client = Client.open(origin.api_url, timeout=TIMEOUT)
        requete: dict[str, Any] = {
            "collections": [origin.collection],
            "bbox": list(request.bbox),
            "max_items": limit,
        }
        if request.start is not None and request.end is not None:
            requete["datetime"] = f"{request.start}T00:00:00Z/{request.end}T23:59:59Z"
        if request.max_cloud_cover is not None:
            requete["query"] = {"eo:cloud_cover": {"lt": request.max_cloud_cover}}
        return [item.to_dict() for item in client.search(**requete).items()]


def _adresse_publique(url: str) -> bool:
    """L'hôte de l'adresse ne se résout-il qu'en adresses publiques ?

    Le cas SSRF classique est une redirection vers une adresse privée, de
    bouclage ou de lien local — `169.254.169.254` est le service de
    métadonnées d'une machine en nuage. On refuse dès qu'une des adresses
    résolues n'est pas publique.
    """
    hote = urllib.parse.urlsplit(url).hostname or ""
    try:
        adresses = {info[4][0] for info in socket.getaddrinfo(hote, 443)}
    except OSError:
        return False
    return bool(adresses) and all(ipaddress.ip_address(a).is_global for a in adresses)


class _Redirections(urllib.request.HTTPRedirectHandler):
    """Suit une redirection **si elle reste sûre**, et retire alors le jeton.

    Le gestionnaire standard d'`urllib` recopie tous les en-têtes, jeton
    compris, vers n'importe quel hôte, et accepte un passage en `http`.
    Ici : `https` seulement, vers une adresse publique, et l'en-tête
    `Authorization` ne franchit pas un changement d'hôte — comme `curl`, que
    GDAL emploie. La NASA redirige vers une URL signée qui n'en a pas besoin.
    """

    max_redirections = MAX_REDIRECTS

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: IO[bytes],
        code: int,
        msg: str,
        headers: HTTPMessage,
        newurl: str,
    ) -> urllib.request.Request | None:
        if urllib.parse.urlsplit(newurl).scheme != "https" or not _adresse_publique(newurl):
            raise UntrustedHrefError(
                f"Redirection refused towards {_sans_requete(newurl)!r}: not https, "
                "or not a public address."
            )
        suivante = super().redirect_request(req, fp, code, msg, headers, newurl)
        avant, apres = urllib.parse.urlsplit(req.full_url), urllib.parse.urlsplit(newurl)
        # Comme curl : schéma, hôte **et port**. Un autre port du même hôte est
        # un autre service.
        if suivante is not None and (avant.scheme, avant.hostname, avant.port) != (
            apres.scheme,
            apres.hostname,
            apres.port,
        ):
            suivante.remove_header("Authorization")
        return suivante


def _requete_de_controle(href: str, token: SecretStr | None) -> urllib.request.Request:
    """La requête de contrôle, en-tête compris — construite **ici seulement**.

    Isolée pour qu'aucune variable de `tiff_magic` ne tienne l'en-tête en
    clair : une trace qui afficherait ses variables locales le montrerait
    sinon (relecture du 03/12/2026). Le `repr` d'une `Request` ne montre pas
    ses en-têtes.
    """
    entetes = {"Range": "bytes=0-7"}
    if token is not None:
        entetes["Authorization"] = f"Bearer {token.get_secret_value()}"
    return urllib.request.Request(href, headers=entetes)


def tiff_magic(href: str, token: SecretStr | None) -> str:
    """Vérifie que l'adresse sert un TIFF, et rend l'adresse **finale**.

    GDAL rapporte un refus d'accès comme un « format non reconnu »
    (X10-DIV-0026), et un hôte répond `200` avec une page HTML
    (X10-DIV-0023). Huit octets disent ce qui est servi.

    **Les redirections sont résolues ici, et seulement ici.** L'adresse
    rendue est celle où la chaîne aboutit — l'URL signée de la NASA, par
    exemple —, que GDAL lira **sans jeton** : il ne suit alors plus aucune
    redirection d'un hôte authentifié, et ne détient jamais l'identifiant
    (relecture de sécurité du 03/12/2026).

    **Limite assumée et écrite** : GDAL relit l'adresse finale, et suivrait
    une redirection qu'elle servirait à cette seconde lecture. Sans jeton
    désormais ; mais la fenêtre entre les deux lectures demeure.
    """
    requete = _requete_de_controle(href, token)
    ouvreur = urllib.request.build_opener(_Redirections)
    code_refus: int | None = None
    statut, genre, debut, finale = 0, "", b"", href
    try:
        with ouvreur.open(requete, timeout=TIMEOUT) as reponse:
            statut = int(reponse.status)
            genre = reponse.headers.get("Content-Type", "")
            debut = reponse.read(8)
            finale = str(reponse.geturl())
    except urllib.error.HTTPError as erreur:
        code_refus = int(erreur.code)
    if code_refus is not None:
        # Levée **hors** du bloc `except` : l'erreur HTTP, qui porte l'URL
        # signée, ne reste pas attachée en `__context__`.
        raise NotATiffError(
            f"HTTP {code_refus} for {_sans_requete(href)!r}: access refused or missing."
        )
    if debut[:4] not in TIFF_MAGIC:
        raise NotATiffError(
            f"HTTP {statut} with {genre!r} for {_sans_requete(href)!r}: not a TIFF "
            f"(first bytes {debut[:4]!r})."
        )
    return finale


class GdalReader:  # couvert par les tests reseau
    """Lecture d'une fenêtre par GDAL, à distance, en pleine résolution.

    Le jeton éventuel voyage en en-tête `Authorization: Bearer`, jamais dans
    l'URL, et **seulement dans la requête de contrôle** : `tiff_magic` résout
    la redirection, et GDAL lit l'adresse finale sans jeton. Une option GDAL
    est globale au processus ; n'y jamais poser le jeton évite qu'une autre
    lecture concurrente l'emporte. Le jeton est reçu de l'appelant — le
    connecteur ne lit pas l'environnement.
    """

    def __init__(self, token: SecretStr | None = None) -> None:
        self._token = token

    def __reduce__(self) -> str | tuple[object, ...]:
        """Interdit la sérialisation binaire : ses octets porteraient le jeton."""
        raise TypeError(f"{type(self).__name__} must not be pickled: it holds a token.")

    @contextmanager
    def _environnement(self) -> Iterator[None]:
        import rasterio

        with rasterio.Env(**GDAL_OPTIONS):
            yield

    def read(
        self,
        href: str,
        bbox: tuple[float, float, float, float],
        *,
        max_pixels: int,
        authenticated: bool = False,
    ) -> RasterWindow:
        import rasterio
        from rasterio.errors import WindowError
        from rasterio.warp import transform_bounds
        from rasterio.windows import Window, from_bounds

        finale = tiff_magic(href, self._token if authenticated else None)
        with self._environnement(), rasterio.open(finale, driver="GTiff") as src:
            if src.crs is None:
                raise StacError(f"No CRS in {_sans_requete(href)!r}.")
            hauteur_bloc, largeur_bloc = src.block_shapes[0]
            if hauteur_bloc * largeur_bloc > MAX_BLOCK_PIXELS:
                raise WindowTooLargeError(
                    f"Internal tile of {largeur_bloc} x {hauteur_bloc} pixels exceeds "
                    f"{MAX_BLOCK_PIXELS}: refused before decompression."
                )
            limites = transform_bounds("EPSG:4326", src.crs, *bbox, densify_pts=21)
            brute = from_bounds(*limites, transform=src.transform)
            # Plancher du début, plafond de la fin : tout pixel que l'emprise
            # touche est pris. Arrondir début et longueur séparément perdait
            # un pixel de bord (relecture du 01/12/2026).
            colonne, ligne = math.floor(brute.col_off), math.floor(brute.row_off)
            fin_col = math.ceil(brute.col_off + brute.width)
            fin_lig = math.ceil(brute.row_off + brute.height)
            fenetre = Window(colonne, ligne, fin_col - colonne, fin_lig - ligne)
            try:
                fenetre = fenetre.intersection(Window(0, 0, src.width, src.height))
            except WindowError:
                raise EmptyWindowError(f"The bbox {bbox} does not overlap the image.") from None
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


def _https(href: str, origine: Origin) -> str:
    """Réécrit une adresse `s3://` d'un compartiment déclaré en son adresse `https`.

    Un compartiment non déclaré reste en `s3://` et sera refusé par
    `checked_href` : on ne devine pas l'adresse publique d'un compartiment.
    """
    morceaux = urllib.parse.urlsplit(href)
    if morceaux.scheme == "s3" and morceaux.netloc in origine.s3_https:
        if morceaux.query or morceaux.fragment:
            # Un `?` ou un `#` dans une clé S3 désignerait, une fois en `https`,
            # un autre objet que celui que le catalogue nomme.
            raise UntrustedHrefError("An s3:// key with a query or fragment is refused.")
        return f"{origine.s3_https[morceaux.netloc].rstrip('/')}{morceaux.path}"
    return href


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
        #: Le jeton a-t-il été fourni ? Une origine qui l'exige échoue **avant**
        # toute requête, et le dit : sans cela, le producteur redirige vers une
        # page de connexion, et l'échec se lit comme un fichier illisible.
        self.has_token = token is not None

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
        if origine.requires_token and not self.has_token:
            raise MissingTokenError(
                f"Origin {origine.name} requires a token and none was given: set the "
                "credential this source declares."
            )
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
                    href = checked_href(
                        _https(item["assets"][asset]["href"], origine), origine.allowed_hosts
                    )
                    fenetre = self.reader.read(
                        href,
                        self.request.bbox,
                        max_pixels=self.max_pixels,
                        authenticated=origine.requires_token,
                    )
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
                # Rédigé comme le journal : une erreur de GDAL cite l'adresse
                # entière, chaîne de requête signée comprise.
                echecs.append(f"{origine.name}: {type(erreur).__name__}: {redact(str(erreur))}")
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
                    license=self.source.license,
                    rights=self.source.rights,
                    cdm_data_type=self.source.cdm_data_type,
                ),
            )
            _log.info("STAC retrieval finished", extra=fetch_finished_fields(resultat))
            return resultat
        raise StacError("Every origin failed: " + " | ".join(echecs))


__all__ = [
    "DEFAULT_MAX_BYTES",
    "DEFAULT_MAX_PIXELS",
    "GDAL_OPTIONS",
    "MAX_BLOCK_PIXELS",
    "MAX_REDIRECTS",
    "TAG_PREFIX",
    "TIFF_MAGIC",
    "TIMEOUT",
    "Band",
    "Catalogue",
    "EmptyWindowError",
    "GdalReader",
    "MissingTokenError",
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
