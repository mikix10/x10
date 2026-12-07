"""GOES-19 ABI L2 — imagerie de nuages et d'humidité, servie sur trois nuages sans compte.

**La source qui exerce la redondance au sens strict.** NOAA publie les mêmes
fichiers chez trois hébergeurs, sous la même clé. Mesuré le 01/12/2026 sur
un fichier CMIPC du canal 13 : **même empreinte SHA-256** chez AWS, Google
et Azure, 3 867 689 octets. Trois origines d'un même jeu au sens de
`Distribution`, sans la divergence de valeurs de Sentinel-2.

**Ce qu'elle exerce de plus que l'imagerie STAC** : pas de catalogue STAC,
mais un listage de compartiment ; un format **netCDF-4 déjà CF**, dont
l'échelle est déclarée dans le fichier ; une projection **géostationnaire** ;
et un fichier entier plutôt qu'une fenêtre — le produit CONUS est déjà un
secteur.

**Un fichier ouvert qui se dit restreint** (X10-DIV-0027) : l'attribut
global `license` de ces fichiers annonce « Access is restricted to approved
users only », alors qu'ils sont servis sans compte. La sortie ne le reprend
pas comme licence, mais **le garde lisible à côté**, sous
`x10_source_license_statement` : l'exploitabilité l'emporte à condition que
la forme d'origine reste lisible.

**La licence est celle de la diffusion ouverte de la NOAA (NODD)**, relue le
07/12/2026 sur la fiche du programme : la donnée « can be used as desired »,
mais il est interdit de suggérer un soutien de la NOAA, et une donnée
modifiée ne doit pas passer pour la donnée d'origine. X10 la modifie — il
la découpe et la réécrit —, donc ces deux clauses voyagent avec elle ;
l'attribution que la NOAA *demande* ne vaut que pour une donnée inaltérée.
"""

from __future__ import annotations

import re
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Protocol
from urllib.request import Request, build_opener

from x10_models import Agent, CdmDataType, Exclusion, ExclusionRule, Retrieval, Rights

from .base import AGENT, BaseConnector, ConnectorResult, atomic_write, safe_target
from .netcdf_cf import BOUNDS_SUFFIX, CRS_VARIABLE, TIME_ENCODING
from .observability import (
    connector_logger,
    failure_fields,
    fetch_finished_fields,
    fetch_started_fields,
    redact,
)

if TYPE_CHECKING:  # pragma: no cover
    import xarray as xr

_log = connector_logger(__name__)

SOURCE_NAME = "noaa-goes19-abi-l2"
DATASET = "noaa-goes19-abi-l2-cmipc"
SOURCE_PRODUCER = "NOAA"
#: Une image, de la météo par son domaine : la forme et le domaine sont deux
#: notions. Le COG la refuse aujourd'hui pour une autre raison, faute d'un
#: référentiel juste (`crs_wkt`).
CDM_DATA_TYPE: CdmDataType = "Image"
SOURCE_LICENSE = "LicenseRef-NOAA-Open-Data-Dissemination"
#: La fiche du programme, où ses conditions sont écrites.
SOURCE_LICENSE_URL = "https://registry.opendata.aws/noaa-goes/"

_NOAA = Agent(name=SOURCE_PRODUCER, roles=("producer", "licensor"), url="https://www.noaa.gov")
#: Les deux clauses NODD qui obligent qui modifie et rediffuse, mot pour mot.
SOURCE_RIGHTS = Rights(
    producer=_NOAA,
    licensor=_NOAA,
    license_id=SOURCE_LICENSE,
    license_url=SOURCE_LICENSE_URL,
    additional_terms=(
        "NOAA Open Data Dissemination: it is not permissible to state or imply "
        "endorsement by or affiliation with NOAA.",
        "NOAA Open Data Dissemination: If you modify NOAA data, you may not state or "
        "imply that it is original, unaltered NOAA data.",
    ),
)

#: Les trois origines, **dans l'ordre de préférence**. La première sert aussi
#: au listage : les trois portent les mêmes clés.
ORIGINS: dict[str, str] = {
    "aws": "https://noaa-goes19.s3.amazonaws.com",
    "gcp": "https://storage.googleapis.com/gcp-public-data-goes-19",
    "azure": "https://goeseuwest.blob.core.windows.net/noaa-goes19",
}

#: Le listage de chaque hébergeur, mesuré le 01/12/2026 : AWS et Google
#: rendent des `<Key>`, Azure des `<Name>`. **Chacun se liste lui-même** :
#: lire délibérément un hébergeur, ou les comparer, ne doit pas dépendre
#: d'un autre.
LISTINGS: dict[str, str] = {
    "aws": "{base}/?list-type=2&prefix={prefix}&max-keys=1000",
    "gcp": "{base}?prefix={prefix}&max-keys=1000",
    "azure": "{base}?restype=container&comp=list&prefix={prefix}&maxresults=1000",
}

#: Plafond d'un listage : quelques centaines de clés par heure.
MAX_LISTING_BYTES = 8 * 1024 * 1024

#: Le produit retenu : CONUS, imagerie de nuages et d'humidité.
PRODUCT = "ABI-L2-CMIPC"

#: Délai et plafond : un fichier CMIPC pèse quelques mégaoctets.
TIMEOUT = 60
DEFAULT_MAX_BYTES = 64 * 1024 * 1024

#: Octets magiques de HDF5, donc de netCDF-4.
HDF5_MAGIC = b"\x89HDF\r\n\x1a\n"

#: Une clé admise : produit, date julienne, heure, canal, satellite.
VALID_KEY = re.compile(
    r"ABI-L2-CMIPC/\d{4}/\d{3}/\d{2}/OR_ABI-L2-CMIPC-M\dC(?P<canal>\d{2})_G19"
    r"_s(?P<debut>\d{14})_e\d{14}_c\d{14}\.nc"
)
_KEY = re.compile(r"<(?:Key|Name)>([^<]+)</(?:Key|Name)>")

#: Canaux réfléchis (1 à 6) et émis (7 à 16) : deux grandeurs physiques.
REFLECTIVE_CHANNELS = range(1, 7)

#: **Ce que devient chaque variable d'un granule**, en trois tables fermées.
#: Mesuré le 07/12/2026 sur les canaux 2 et 13 : 42 variables, coordonnées
#: comprises. Une variable absente des trois tables n'est ni servie ni
#: écartée : c'est une **perte**, nommée au compte rendu, et non un oubli
#: silencieux.
#:
#: Variables **servies**, sous le nom qu'elles prennent en sortie. `CMI` et
#: `band_id` sortent sous le nom du canal, résolu à l'ouverture.
CARRIED: dict[str, str] = {
    "CMI": "",
    "band_id": "",
    "DQF": "DQF",
    "x": "x",
    "y": "y",
    "t": "time",
    "time_bounds": f"time{BOUNDS_SUFFIX}",
    "band_wavelength": "radiation_wavelength",
    "goes_imager_projection": CRS_VARIABLE,
}

#: Variables **servies en attribut global** : une valeur par granule, que ni
#: la grille ni la projection ne restituent. Mesuré le 07/12/2026 : le point
#: subsatellite nominal est à -75,2°, la projection à -75,0°.
CARRIED_AS_ATTRIBUTES: dict[str, str] = {
    "nominal_satellite_subpoint_lat": "x10_nominal_satellite_subpoint_lat",
    "nominal_satellite_subpoint_lon": "x10_nominal_satellite_subpoint_lon",
    "nominal_satellite_height": "x10_nominal_satellite_height",
    "percent_uncorrectable_GRB_errors": "x10_percent_uncorrectable_GRB_errors",
    "percent_uncorrectable_L0_errors": "x10_percent_uncorrectable_L0_errors",
}

#: Attributs globaux du producteur **repris** : la plateforme et sa position,
#: la scène, l'instrument, l'institution (CF) et le niveau de traitement
#: (ACDD). Les autres décrivent la production du producteur ou le fichier
#: d'origine, et la sortie les remplace.
GLOBAL_ATTRIBUTES: dict[str, str] = {
    "institution": "institution",
    "processing_level": "processing_level",
    "platform_ID": "x10_platform_id",
    "orbital_slot": "x10_orbital_slot",
    "scene_id": "x10_scene_id",
    "instrument_ID": "x10_instrument_id",
}

#: Variables **écartées**, chacune par sa règle. Le verdict juge les grandeurs
#: servies (décision du 07/12/2026) : un coefficient d'étalonnage que la
#: sortie ne permet pas de recalculer est un retrait de périmètre, pas une
#: perte.
EXCLUDED: dict[str, ExclusionRule] = {
    **dict.fromkeys(
        (
            "valid_pixel_count",
            "outlier_pixel_count",
            "total_number_of_points",
            "min_reflectance_factor",
            "max_reflectance_factor",
            "mean_reflectance_factor",
            "std_dev_reflectance_factor",
            "min_brightness_temperature",
            "max_brightness_temperature",
            "mean_brightness_temperature",
            "std_dev_brightness_temperature",
        ),
        ExclusionRule.RECOMPUTABLE_STATISTIC,
    ),
    **dict.fromkeys(
        (
            "x_image",
            "y_image",
            "x_image_bounds",
            "y_image_bounds",
            "geospatial_lat_lon_extent",
        ),
        ExclusionRule.RECOMPUTABLE_FROM_GRID,
    ),
    **dict.fromkeys(
        (
            "esun",
            "kappa0",
            "planck_fk1",
            "planck_fk2",
            "planck_bc1",
            "planck_bc2",
            "earth_sun_distance_anomaly_in_AU",
            "algorithm_dynamic_input_data_container",
            "processing_parm_version_container",
            "algorithm_product_version_container",
            "focal_plane_temperature_threshold_exceeded_count",
            "maximum_focal_plane_temperature",
            "focal_plane_temperature_threshold_increasing",
            "focal_plane_temperature_threshold_decreasing",
            "channel_integration_time",
            "channel_gain_field",
        ),
        ExclusionRule.OUTSIDE_SERVED_QUANTITIES,
    ),
}


class NoaaGoesError(RuntimeError):
    """Échec d'une acquisition GOES-19."""


class Transport(Protocol):
    """Accès HTTP. Un protocole : les tests le substituent."""

    def lire(self, url: str) -> bytes:
        """Le corps d'une réponse, entier."""

    def telecharger(self, url: str, target: Path, ceiling: int) -> int:
        """Écrit le fichier, borné, et rend le nombre d'octets reçus."""


class TransportHttp:  # couvert par les tests reseau
    """Accès par la bibliothèque standard, borné pendant le transfert.

    Les redirections passent par le même contrôle que l'imagerie STAC :
    `https` seulement, vers une adresse publique.
    """

    def __init__(self) -> None:
        from .stac import _Redirections

        self._ouvreur = build_opener(_Redirections)

    def lire(self, url: str) -> bytes:
        with self._ouvreur.open(Request(url), timeout=TIMEOUT) as reponse:
            contenu: bytes = reponse.read(MAX_LISTING_BYTES + 1)
        if len(contenu) > MAX_LISTING_BYTES:
            raise NoaaGoesError(f"Listing above {MAX_LISTING_BYTES} bytes.")
        return contenu

    def telecharger(self, url: str, target: Path, ceiling: int) -> int:
        recu = 0
        with (
            self._ouvreur.open(Request(url), timeout=TIMEOUT) as reponse,
            target.open("wb") as sortie,
        ):
            while morceau := reponse.read(1024 * 1024):
                recu += len(morceau)
                if recu > ceiling:
                    raise NoaaGoesError(f"Volume above the {ceiling} byte ceiling.")
                sortie.write(morceau)
        return recu


@dataclass(frozen=True)
class GoesAbiRequest:
    """Un canal, une heure : le premier balayage CONUS de l'heure est pris.

    `origins = ()` prend l'ordre de préférence ; une seule origine interdit
    la bascule, ce qui sert à lire délibérément un hébergeur.
    """

    channel: int
    day: str
    hour: int
    origins: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not 1 <= self.channel <= 16:
            raise ValueError("ABI channels run from 1 to 16.")
        if not 0 <= self.hour <= 23:
            raise ValueError("The hour runs from 0 to 23.")
        datetime.strptime(self.day, "%Y-%m-%d")
        for origine in self.origins:
            if origine not in ORIGINS:
                connues = ", ".join(ORIGINS)
                raise ValueError(f"Unknown origin {origine!r}. Expected one of {connues}.")

    def prefix(self) -> str:
        jour = datetime.strptime(self.day, "%Y-%m-%d")
        return f"{PRODUCT}/{jour:%Y}/{jour.timetuple().tm_yday:03d}/{self.hour:02d}/"


class GoesAbiConnector(BaseConnector):
    """Liste chez la première origine, télécharge de la première qui répond."""

    def __init__(
        self,
        destination: Path,
        request: GoesAbiRequest,
        *,
        max_bytes: int = DEFAULT_MAX_BYTES,
        run_id: str | None = None,
        transport: Transport | None = None,
    ) -> None:
        super().__init__(SOURCE_NAME)
        self.destination = destination
        self.request = request
        self.max_bytes = max_bytes
        self.run_id = run_id or str(uuid.uuid4())
        self.transport: Transport = transport or TransportHttp()

    def key(self, origin: str) -> str:
        """La clé du premier balayage de l'heure, listée **chez cet hébergeur**.

        « Premier » au sens de l'heure de début (`s…`), et non de l'ordre des
        chaînes : le mode de balayage précède l'heure dans le nom.
        """
        url = LISTINGS[origin].format(base=ORIGINS[origin], prefix=self.request.prefix())
        retenues: list[tuple[str, str]] = []
        for brute in _KEY.findall(self.transport.lire(url).decode("utf-8", "replace")):
            if (m := VALID_KEY.fullmatch(brute)) and int(m["canal"]) == self.request.channel:
                retenues.append((m["debut"], str(brute)))
        if not retenues:
            raise NoaaGoesError(
                f"No CMIPC file for channel {self.request.channel} under {self.request.prefix()}."
            )
        return min(retenues)[1]

    def fetch(self) -> ConnectorResult:
        racine = self.destination.resolve()
        racine.mkdir(parents=True, exist_ok=True)
        started_at = datetime.now(UTC)
        debut = time.perf_counter_ns()
        echecs: list[str] = []
        for origine in self.request.origins or tuple(ORIGINS):
            champs = fetch_started_fields(
                source=SOURCE_NAME,
                run_id=self.run_id,
                origin=origine,
                details={"prefix": self.request.prefix(), "channel": self.request.channel},
            )
            _log.info("GOES retrieval started", extra=champs)
            try:
                cle = self.key(origine)
                cible = safe_target(racine, cle.rsplit("/", 1)[-1])
                with atomic_write(cible) as provisoire:
                    recu = self.transport.telecharger(
                        f"{ORIGINS[origine]}/{cle}", provisoire, self.max_bytes
                    )
                    with provisoire.open("rb") as flux:
                        if flux.read(8) != HDF5_MAGIC:
                            raise NoaaGoesError(f"{origine} did not serve a netCDF-4 file.")
            except Exception as erreur:
                echecs.append(f"{origine}: {type(erreur).__name__}: {redact(str(erreur))}")
                _log.error("GOES retrieval failed", extra={**champs, **failure_fields(erreur)})
                continue
            resultat = ConnectorResult(
                source=SOURCE_NAME,
                outcome="success",
                message=f"1 netCDF-4 file from {origine}, {recu} bytes.",
                run_id=self.run_id,
                origin=origine,
                started_at=started_at,
                duration_ns=time.perf_counter_ns() - debut,
                bytes_downloaded=recu,
                retrieval=Retrieval(
                    artefacts=(cible,),
                    retrieved_at=datetime.now(UTC),
                    dataset=DATASET,
                    origin=origine,
                    selection={
                        "channel": self.request.channel,
                        "day": self.request.day,
                        "hour": self.request.hour,
                        "key": cle,
                    },
                    agent=AGENT,
                    license=SOURCE_LICENSE,
                    rights=SOURCE_RIGHTS,
                    cdm_data_type=CDM_DATA_TYPE,
                ),
            )
            _log.info("GOES retrieval finished", extra=fetch_finished_fields(resultat))
            return resultat
        raise NoaaGoesError("Every origin failed: " + " | ".join(echecs))


def is_granule(path: Path) -> bool:
    """Ce fichier est-il un granule GOES ABI L2 brut que ce module sait normaliser ?

    Une sortie déjà normalisée (`…__x10.nc`) n'en est pas un : la renvoyer à
    la normalisation la ferait échouer sur une variable absente.
    """
    return (
        path.suffix == ".nc"
        and path.name.startswith("OR_ABI-L2-CMIP")
        and not path.stem.endswith("__x10")
    )


def open_granule(path: Path) -> xr.Dataset:
    """Le jeu CF d'un granule : la grandeur, sa qualité, sa projection, sa provenance.

    Le fichier est **déjà CF** : l'échelle et le décalage y sont déclarés, et
    `xarray` les applique. La normalisation garde la grandeur et son drapeau
    de qualité, ramène la projection sous le nom de variable commun, et
    remplace les attributs globaux par une provenance que X10 sait tenir.
    """
    import xarray as xr

    from .geotiff import CF_IMAGERY, cf_attrs

    with xr.open_dataset(path, mask_and_scale=True) as brut:
        brut.load()
    # Le drapeau de qualité reste **entier** : décodé, il deviendrait un
    # flottant à NaN, et `flag_values` ne lui correspondrait plus en type.
    with xr.open_dataset(path, mask_and_scale=False) as cru:
        dqf = cru["DQF"].load()
    cmi = brut["CMI"]
    projection = brut[cmi.attrs["grid_mapping"]]
    if projection.attrs.get("grid_mapping_name") != "geostationary":
        raise NoaaGoesError(f"{path.name}: expected a geostationary grid mapping.")
    nom_standard = str(cmi.attrs.get("standard_name", ""))

    nom = _channel_name(brut)
    attrs_cmi: dict[str, object] = {
        "long_name": str(cmi.attrs.get("long_name", "")),
        "grid_mapping": CRS_VARIABLE,
        "x10_radiometry": "file",
        "ancillary_variables": "DQF",
    }
    # La méthode de cellule du producteur reste **lisible à côté**, sans être
    # reprise : elle nomme l'axe `t`, qui sort sous le nom `time`, et l'écrivain
    # ne déclare que ce qu'il établit lui-même (`netcdf_cf.DECLARABLE_AXES`).
    if (methode := cmi.attrs.get("cell_methods")) is not None:
        attrs_cmi["x10_source_cell_methods"] = str(methode)
    if nom_standard in CF_IMAGERY:
        attrs_cmi["standard_name"] = nom_standard
        attrs_cmi["units"] = CF_IMAGERY[nom_standard]
    else:
        # **Retirer plutôt que renommer** : un nom absent du tableau CF rendrait
        # le fichier non conforme en silence (X10-DIV-0028). La grandeur sort,
        # avec son unité et son libellé ; le nom du producteur reste lisible.
        attrs_cmi["units"] = str(cmi.attrs.get("units", ""))
        attrs_cmi["x10_source_standard_name"] = nom_standard
        attrs_cmi["comment"] = (
            f"source standard name {nom_standard!r} is not in the CF standard name "
            "table; withdrawn (X10-DIV-0028)"
        )
    attrs_dqf = {
        k: dqf.attrs[k] for k in ("flag_values", "flag_meanings", "long_name") if k in dqf.attrs
    }
    if dqf.attrs.get("standard_name") in CF_IMAGERY:
        attrs_dqf["standard_name"] = dqf.attrs["standard_name"]
    attrs_dqf["grid_mapping"] = CRS_VARIABLE
    # La part de pixels par drapeau, que le producteur calcule sur le granule.
    attrs_dqf.update({k: v for k, v in dqf.attrs.items() if str(k).startswith("percent_")})
    if "_FillValue" in dqf.attrs:
        attrs_dqf["_FillValue"] = dqf.attrs["_FillValue"]
    cles_projection = (
        "grid_mapping_name",
        "perspective_point_height",
        "semi_major_axis",
        "semi_minor_axis",
        "inverse_flattening",
        "latitude_of_projection_origin",
        "longitude_of_projection_origin",
        "sweep_angle_axis",
    )
    jeu = xr.Dataset(
        {
            nom: xr.Variable(("y", "x"), cmi.values, attrs=attrs_cmi),
            "DQF": xr.Variable(("y", "x"), dqf.values, attrs=attrs_dqf),
        },
        # Des **angles de balayage**, en radians : CF les nomme
        # `projection_x_angular_coordinate`. Le nom que porte le fichier,
        # `projection_x_coordinate`, attend des mètres — un consommateur qui
        # s'y fierait se tromperait d'un facteur 35 786 km (relecture du
        # 01/12/2026).
        coords={
            "x": xr.Variable(
                ("x",),
                brut["x"].values,
                attrs=cf_attrs("projection_x_angular_coordinate", axis="X"),
            ),
            "y": xr.Variable(
                ("y",),
                brut["y"].values,
                attrs=cf_attrs("projection_y_angular_coordinate", axis="Y"),
            ),
            "time": xr.Variable((), brut["t"].values, attrs=cf_attrs("time")),
        },
    )
    # **La fenêtre de balayage est restituée, pas déclarée perdue** : CF admet
    # des bornes sur une coordonnée scalaire (§7.1, une seule dimension, celle
    # des sommets), et ACDD a deux attributs pour la couverture temporelle.
    # L'instant seul ne disait plus qu'un balayage dure plusieurs minutes.
    if "time_bounds" in brut:
        bornes = f"time{BOUNDS_SUFFIX}"
        jeu[bornes] = xr.Variable(("bnds",), brut["time_bounds"].values.ravel())
        jeu["time"].attrs["bounds"] = bornes
        echelle = {k: v for k, v in brut["t"].encoding.items() if k in TIME_ENCODING}
        jeu["time"].encoding.update(echelle)
        jeu[bornes].encoding.update(echelle)
    if "band_wavelength" in brut:
        onde = brut["band_wavelength"]
        if str(onde.attrs.get("units", "")) == "um":
            jeu.coords["radiation_wavelength"] = xr.Variable(
                (),
                # Le producteur écrit deux décimales en `float32` : sans arrondi,
                # 0,64 µm sortirait en 0,6399999856 µm.
                float(f"{float(onde.values.ravel()[0]):.6g}") * 1e-6,
                attrs=cf_attrs("radiation_wavelength"),
            )
    jeu[CRS_VARIABLE] = xr.DataArray(
        0, attrs={k: projection.attrs[k] for k in cles_projection if k in projection.attrs}
    )
    globaux = brut.attrs
    jeu.attrs = {
        "platform": "goes-19",
        "instrument": "abi",
        "source": f"GOES-19 {PRODUCT}",
        "x10_dataset": DATASET,
        "x10_dataset_name": str(globaux.get("dataset_name", path.name)),
        "x10_date_created": str(globaux.get("date_created", "")),
    }
    for cle in ("time_coverage_start", "time_coverage_end"):
        if (valeur := globaux.get(cle)) is not None:
            jeu.attrs[cle] = str(valeur)
    for source, cible in GLOBAL_ATTRIBUTES.items():
        if (valeur := globaux.get(source)) is not None:
            jeu.attrs[cible] = str(valeur)
    for source, cible in CARRIED_AS_ATTRIBUTES.items():
        if source in brut:
            variable = brut[source]
            # Sept chiffres significatifs, ceux d'un `float32` : -75,2 et non
            # -75,19999694824219.
            jeu.attrs[cible] = float(f"{float(variable.values.ravel()[0]):.7g}")
            if unite := variable.attrs.get("units"):
                jeu.attrs[f"{cible}_units"] = str(unite)
    # La mention d'origine, gardée lisible et **non reprise** comme licence :
    # X10-DIV-0027.
    if (mention := globaux.get("license")) is not None:
        jeu.attrs["x10_source_license_statement"] = str(mention)
    return jeu


def _channel_name(brut: xr.Dataset) -> str:
    """Le nom de la grandeur en sortie : le canal, ou `CMI` à défaut."""
    canal = int(brut["band_id"].values.ravel()[0]) if "band_id" in brut else None
    return f"C{canal:02d}" if canal is not None else "CMI"


def account(
    path: Path, dataset: xr.Dataset
) -> tuple[frozenset[str], frozenset[str], tuple[Exclusion, ...]]:
    """Ce qui est entré, ce qui est servi, ce qui est écarté : `(entrée, servi, écarté)`.

    L'entrée est l'inventaire des variables du fichier, coordonnées
    comprises. Une variable est **servie** si son nom de sortie se trouve dans
    `dataset` — vérifié, pas supposé —, **écartée** si `EXCLUDED` lui donne une
    règle. Ce qui reste est une perte, que l'appelant nomme.

    Le retrait d'un nom standard hors du tableau CF (X10-DIV-0028) s'y ajoute :
    la grandeur sort, sans le nom du producteur, qui reste lisible à côté.
    """
    import xarray as xr

    with xr.open_dataset(path, decode_cf=False) as brut:
        entree = frozenset(str(n) for n in brut.variables)
        canal = _channel_name(brut)
    presents = {str(n) for n in dataset.variables}
    servi = frozenset(
        n
        for n in entree
        if (n in CARRIED and (CARRIED[n] or canal) in presents)
        or (n in CARRIED_AS_ATTRIBUTES and CARRIED_AS_ATTRIBUTES[n] in dataset.attrs)
    )
    ecarte = [Exclusion(name=n, rule=EXCLUDED[n]) for n in sorted(entree) if n in EXCLUDED]
    if canal in dataset and "x10_source_standard_name" in dataset[canal].attrs:
        ecarte.append(
            Exclusion(name="CMI:standard_name", rule=ExclusionRule.NOT_IN_CF_STANDARD_NAME_TABLE)
        )
    return entree, servi, tuple(ecarte)


__all__ = [
    "CARRIED",
    "CARRIED_AS_ATTRIBUTES",
    "CDM_DATA_TYPE",
    "DATASET",
    "DEFAULT_MAX_BYTES",
    "EXCLUDED",
    "GLOBAL_ATTRIBUTES",
    "HDF5_MAGIC",
    "LISTINGS",
    "MAX_LISTING_BYTES",
    "ORIGINS",
    "PRODUCT",
    "REFLECTIVE_CHANNELS",
    "SOURCE_LICENSE",
    "SOURCE_LICENSE_URL",
    "SOURCE_NAME",
    "SOURCE_PRODUCER",
    "SOURCE_RIGHTS",
    "VALID_KEY",
    "GoesAbiConnector",
    "GoesAbiRequest",
    "NoaaGoesError",
    "Transport",
    "TransportHttp",
    "account",
    "is_granule",
    "open_granule",
]
