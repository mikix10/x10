"""Normalisation d'un granule GeoTIFF en jeu CF : la grandeur physique, et ce qui la fonde.

Le granule est celui qu'écrit `stac` : une fenêtre d'image qui conserve la
déclaration radiométrique **du fichier source** et porte en balises celle
**du catalogue**. Ce module décide laquelle appliquer, le dit dans la
sortie, et signale ce qu'il a dû trancher.

**La règle, et ce qui l'a décidée.** Mesuré le 30/11/2026 sur la même scène
Sentinel-2 (X10-DIV-0021) : le fichier qui déclare son échelle et son
décalage donne la bonne réflectance, 0,0864 ; le catalogue qui déclare un
décalage déjà appliqué donne -0,0136. **Le fichier fait foi.**

| Le fichier déclare | Le catalogue déclare | Ce qui est appliqué | `x10_radiometry` |
|---|---|---|---|
| échelle ou décalage | n'importe quoi | celle du fichier | `file` |
| rien | échelle, « déjà appliqué » | l'échelle seule | `catalogue_offset_already_applied` |
| rien | échelle et décalage | ceux du catalogue | `catalogue` |
| rien | rien, valeur déjà physique | rien | `physical` |
| aucune échelle (codée) | aucune échelle | rien — **nom standard retiré** | `undeclared` |

La dernière ligne applique la règle du dépôt : **retirer plutôt que
renommer**. Un compte numérique dont personne ne déclare l'échelle n'est pas
une réflectance ; il sort, mais sans le nom qui l'affirmerait.

**Ce qui se signale sans lever** : un catalogue qui contredit le fichier, et
un **écrêtage** — la part des pixels valides au plancher du codage, que
retrancher un décalage à des entiers non signés produit sur l'eau. Les deux
sont portés par la sortie et rendus à l'appelant ; la décision d'en faire
un refus appartient à l'intégrateur.

**Les référentiels admis sont deux familles**, celles des sources
intégrées : UTM sur WGS84 (Sentinel-2, HLS) et la latitude-longitude WGS84
(Copernicus DEM). Une autre lève : un `grid_mapping` deviné serait la faute
que `netcdf_cf.grid_mapping` existe déjà pour éviter.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from .netcdf_cf import CRS_VARIABLE
from .stac import TAG_PREFIX

if TYPE_CHECKING:  # pragma: no cover
    import xarray as xr

#: Ce qui a fondé la grandeur écrite. Vocabulaire fermé, émis en attribut.
Radiometry = Literal[
    "file", "catalogue", "catalogue_offset_already_applied", "physical", "undeclared"
]

#: Au-delà de cette part de pixels valides au plancher du codage, l'écrêtage
#: est signalé. Mesuré sur la fenêtre littorale de la scène témoin : 60 %
#: dans la collection écrêtée, 0 % dans l'autre. Un pour cent laisse passer
#: une image terrestre sans faux positif.
FLOOR_FRACTION_THRESHOLD = 0.01

#: Paramètres CF de la projection UTM, annexe F « transverse_mercator ».
UTM_SCALE_FACTOR = 0.9996
UTM_FALSE_EASTING = 500000.0
UTM_FALSE_NORTHING_SOUTH = 10000000.0
WGS84_SEMI_MAJOR_AXIS = 6378137.0
WGS84_INVERSE_FLATTENING = 298.257223563

_UTM = re.compile(r"^EPSG:32([67])(\d{2})$")

#: Les noms standards CF que la normalisation d'un raster peut écrire, avec
#: leur unité canonique. **Seule source de ces noms** : le contrôle du dépôt
#: refuse un nom écrit en dur, et le test réseau confronte cette table au
#: tableau officiel de CF, comme les tables du GRIB.
CF_IMAGERY: dict[str, str] = {
    "surface_bidirectional_reflectance": "1",
    "surface_altitude": "m",
    "longitude": "degrees_east",
    "latitude": "degrees_north",
    "projection_x_coordinate": "m",
    "projection_y_coordinate": "m",
    "radiation_wavelength": "m",
    "time": "",
    # Satellite météorologique (GOES-19 ABI) : température de brillance des
    # canaux émis, et drapeau de qualité. Le nom que le producteur pose sur
    # les canaux réfléchis **n'est pas au tableau CF** (X10-DIV-0028) : il
    # n'entre pas ici, et ces canaux sortent sans nom standard.
    "toa_brightness_temperature": "K",
    "status_flag": "",
    # Angles de balayage d'une projection géostationnaire.
    "projection_x_angular_coordinate": "rad",
    "projection_y_angular_coordinate": "rad",
}


def _cf(nom: str) -> str:
    """Un nom standard, à condition qu'il soit dans la table."""
    if nom not in CF_IMAGERY:
        raise KeyError(f"{nom!r} is not in CF_IMAGERY.")
    return nom


def cf_attrs(nom: str, **autres: str) -> dict[str, str]:
    """Les attributs d'une coordonnée : nom standard et unité, de la table."""
    attrs = {"standard_name": _cf(nom), **autres}
    if CF_IMAGERY[nom]:
        attrs["units"] = CF_IMAGERY[nom]
    return attrs


class UnsupportedProjectionError(ValueError):
    """Un référentiel hors des deux familles admises."""


@dataclass(frozen=True)
class Assessment:
    """Ce que la normalisation a tranché, pour l'appelant.

    `signals` nomme ce qui mérite d'être lu sans empêcher d'écrire ;
    `clipped` dit qu'une part de la donnée est perdue, ce qui fait d'une
    sortie complète une sortie **partielle**.
    """

    radiometry: Radiometry
    scale: float
    offset: float
    floor_fraction: float | None
    signals: tuple[str, ...]

    @property
    def clipped(self) -> bool:
        return self.floor_fraction is not None and self.floor_fraction > FLOOR_FRACTION_THRESHOLD


def _flottant(texte: str | None) -> float | None:
    if texte is None or texte == "":
        return None
    try:
        return float(texte)
    except ValueError:
        return None


def assess(
    *,
    file_scale: float,
    file_offset: float,
    tags: dict[str, str],
    stored_minimum: float | None,
    floor_fraction: float | None,
) -> Assessment:
    """Décide de la grandeur à écrire, d'après les deux déclarations.

    Fonction pure : la table de la docstring du module, et rien d'autre.
    """
    cat_scale = _flottant(tags.get("CATALOGUE_SCALE"))
    cat_offset = _flottant(tags.get("CATALOGUE_OFFSET"))
    deja = tags.get("CATALOGUE_OFFSET_APPLIED", "").lower() == "true"
    requise = tags.get("REQUIRES_DECLARED_SCALE", "true").lower() == "true"
    fichier_declare = not (file_scale == 1.0 and file_offset == 0.0)
    catalogue_declare = cat_scale is not None or cat_offset is not None
    signaux: list[str] = []
    # **Une valeur codée exige une échelle**, pas seulement une déclaration :
    # un décalage seul laisserait sortir des comptes bruts sous un nom de
    # réflectance (relecture du 01/12/2026, C1).
    echelle_declaree = file_scale != 1.0 or (cat_scale is not None and cat_scale != 1.0)
    decision: Radiometry

    if requise and not echelle_declaree:
        decision = "undeclared"
        echelle, decalage = 1.0, 0.0
        signaux.append(
            f"no scale is declared (file scale={file_scale} offset={file_offset}, catalogue "
            f"scale={cat_scale} offset={cat_offset}); stored counts are written without a "
            "standard name"
        )
    elif (
        requise
        and fichier_declare
        and file_scale == 1.0
        and cat_scale is not None
        and not math.isclose(cat_scale, 1.0)
    ):
        # **Un décalage au fichier, une échelle au seul catalogue : on ne mêle
        # pas les deux sources** (C3). Appliquer le décalage du fichier sans
        # échelle sortait 1 864 en 1 863,9 au lieu de 0,0864, sous un nom de
        # réflectance ; appliquer l'échelle du catalogue serait deviner qu'elle
        # vaut pour ce fichier.
        decision = "undeclared"
        echelle, decalage = 1.0, 0.0
        signaux.append(
            f"the file declares offset={file_offset} without a scale, the catalogue declares "
            f"scale={cat_scale}; the two are not combined, and stored counts are written "
            "without a standard name"
        )
    elif fichier_declare:
        if catalogue_declare and (
            (cat_scale is not None and not math.isclose(cat_scale, file_scale))
            or (cat_offset is not None and not math.isclose(cat_offset, file_offset))
        ):
            signaux.append(
                f"catalogue declares scale={cat_scale} offset={cat_offset}, file declares "
                f"scale={file_scale} offset={file_offset}; the file was applied"
            )
        decision = "file"
        echelle, decalage = file_scale, file_offset
    elif catalogue_declare and deja:
        decision = "catalogue_offset_already_applied"
        echelle, decalage = (cat_scale if cat_scale is not None else 1.0), 0.0
        signaux.append(
            f"catalogue declares offset={cat_offset} and says it was already applied; "
            "only the scale was applied (X10-DIV-0021)"
        )
    elif catalogue_declare:
        decision = "catalogue"
        echelle = cat_scale if cat_scale is not None else 1.0
        decalage = cat_offset if cat_offset is not None else 0.0
        signaux.append("scale and offset come from the catalogue only; the file declares none")
    else:
        decision, echelle, decalage = "physical", 1.0, 0.0

    if floor_fraction is not None and floor_fraction > FLOOR_FRACTION_THRESHOLD:
        signaux.append(
            f"{floor_fraction:.1%} of valid pixels sit at the stored floor "
            f"{stored_minimum}: values below it were clipped by the host"
        )
    return Assessment(decision, echelle, decalage, floor_fraction, tuple(signaux))


def grid_mapping_for(crs: str, wkt: str) -> dict[str, object]:
    """Les attributs CF du référentiel, pour les deux familles admises."""
    ellipsoide: dict[str, object] = {
        "semi_major_axis": WGS84_SEMI_MAJOR_AXIS,
        "inverse_flattening": WGS84_INVERSE_FLATTENING,
        "longitude_of_prime_meridian": 0.0,
        "horizontal_datum_name": "WGS_1984",
        "crs_wkt": wkt,
    }
    if crs in ("EPSG:4326", "OGC:CRS84"):
        return {"grid_mapping_name": "latitude_longitude", **ellipsoide}
    if (m := _UTM.match(crs)) is not None:
        hemisphere, fuseau = m.group(1), int(m.group(2))
        if not 1 <= fuseau <= 60:
            raise UnsupportedProjectionError(f"Invalid UTM zone in {crs}.")
        return {
            "grid_mapping_name": "transverse_mercator",
            "scale_factor_at_central_meridian": UTM_SCALE_FACTOR,
            "longitude_of_central_meridian": -183.0 + 6.0 * fuseau,
            "latitude_of_projection_origin": 0.0,
            "false_easting": UTM_FALSE_EASTING,
            "false_northing": UTM_FALSE_NORTHING_SOUTH if hemisphere == "7" else 0.0,
            **ellipsoide,
        }
    raise UnsupportedProjectionError(
        f"{crs} is neither UTM on WGS84 nor geographic WGS84; no grid mapping is guessed."
    )


def open_granule(path: Path) -> tuple[xr.Dataset, Assessment]:
    """Lit un granule GeoTIFF et rend le jeu CF, avec ce qui a été tranché."""
    import numpy as np
    import rasterio
    import xarray as xr

    with rasterio.open(path) as src:
        stocke = src.read(1)
        nodata = src.nodata
        echelle_fichier = float(src.scales[0])
        decalage_fichier = float(src.offsets[0])
        balises = {
            k.removeprefix(TAG_PREFIX): v for k, v in src.tags().items() if k.startswith(TAG_PREFIX)
        }
        crs = src.crs.to_string() if src.crs else ""
        wkt = src.crs.to_wkt() if src.crs else ""
        transform = src.transform
        if transform.b != 0.0 or transform.d != 0.0:
            raise UnsupportedProjectionError(
                f"{path.name} has a rotated grid; centres along one axis would be wrong."
            )
        hauteur, largeur = src.height, src.width

    valides = stocke != nodata if nodata is not None else np.ones(stocke.shape, dtype=bool)
    minimum: float | None = None
    plancher: float | None = None
    if valides.any() and np.issubdtype(stocke.dtype, np.integer):
        # **Le plancher du codage, pas le minimum observé** : la plus petite
        # valeur valide que le type peut porter. C'est là que s'accumulent les
        # valeurs qu'un hôte a écrêtées ; le minimum d'une fenêtre terrestre
        # n'est qu'une valeur parmi d'autres, et le compter ferait de toute
        # image une image écrêtée.
        borne = int(np.iinfo(stocke.dtype).min)
        minimum = float(borne + 1 if nodata is not None and int(nodata) == borne else borne)
        plancher = float((stocke[valides] == minimum).mean())
    evaluation = assess(
        file_scale=echelle_fichier,
        file_offset=decalage_fichier,
        tags=balises,
        stored_minimum=minimum,
        floor_fraction=plancher,
    )

    physique = stocke.astype("float64") * evaluation.scale + evaluation.offset
    physique = np.where(valides, physique, np.nan).astype("float32")

    # Centres de pixel : CF rapporte une coordonnée au centre de la cellule.
    xs = transform.c + transform.a * (np.arange(largeur) + 0.5)
    ys = transform.f + transform.e * (np.arange(hauteur) + 0.5)
    mapping = grid_mapping_for(crs, wkt)
    if mapping["grid_mapping_name"] == "latitude_longitude":
        x_attrs = cf_attrs("longitude", axis="X")
        y_attrs = cf_attrs("latitude", axis="Y")
        x_nom, y_nom = "lon", "lat"
    else:
        x_attrs = cf_attrs("projection_x_coordinate", axis="X")
        y_attrs = cf_attrs("projection_y_coordinate", axis="Y")
        x_nom, y_nom = "x", "y"

    nom = balises.get("BAND") or "band"
    attrs: dict[str, object] = {
        "grid_mapping": CRS_VARIABLE,
        "x10_radiometry": evaluation.radiometry,
        "x10_scale_applied": evaluation.scale,
        "x10_offset_applied": evaluation.offset,
        "x10_file_scale": echelle_fichier,
        "x10_file_offset": decalage_fichier,
    }
    nom_standard = balises.get("STANDARD_NAME", "")
    if evaluation.radiometry != "undeclared" and nom_standard in CF_IMAGERY:
        # La table fait foi pour le nom **et** l'unité : l'unité déclarée par
        # la source n'est pas reprise, elle est vérifiée par le test qui
        # confronte chaque bande à la table.
        attrs["standard_name"] = nom_standard
        if CF_IMAGERY[nom_standard]:
            attrs["units"] = CF_IMAGERY[nom_standard]
    for cle in ("CATALOGUE_SCALE", "CATALOGUE_OFFSET", "CATALOGUE_OFFSET_APPLIED"):
        if balises.get(cle):
            attrs[f"x10_{cle.lower()}"] = balises[cle]
    if evaluation.floor_fraction is not None:
        attrs["x10_floor_fraction"] = round(evaluation.floor_fraction, 6)
    if evaluation.signals:
        attrs["comment"] = " ; ".join(evaluation.signals)

    coords: dict[str, object] = {
        x_nom: xr.Variable((x_nom,), xs, attrs=x_attrs),
        y_nom: xr.Variable((y_nom,), ys, attrs=y_attrs),
    }
    if quand := balises.get("DATETIME"):
        instant = datetime.fromisoformat(quand.replace("Z", "+00:00"))
        # Ramené en UTC **avant** de perdre le fuseau : RFC 3339, que STAC
        # emploie, admet un décalage, et le retirer sans convertir décalerait
        # l'heure en silence. Une date sans fuseau est prise pour de l'UTC.
        if instant.tzinfo is not None:
            instant = instant.astimezone(UTC).replace(tzinfo=None)
        coords["time"] = xr.Variable(
            (),
            np.datetime64(instant, "ns"),
            attrs=cf_attrs("time", axis="T"),
        )
    if onde := _flottant(balises.get("CENTRAL_WAVELENGTH_UM")):
        coords["radiation_wavelength"] = xr.Variable(
            (), onde * 1e-6, attrs=cf_attrs("radiation_wavelength")
        )

    jeu = xr.Dataset(
        {nom: xr.Variable((y_nom, x_nom), physique, attrs=attrs)},
        coords=coords,
    )
    jeu[CRS_VARIABLE] = xr.DataArray(0, attrs=mapping)
    jeu.attrs = _attributs_globaux(balises)
    return jeu, evaluation


def _attributs_globaux(balises: dict[str, str]) -> dict[str, str]:
    """La provenance d'une prise de vue, en attributs ACDD et en attributs X10.

    Les noms ACDD d'abord quand ACDD en a un — `platform`, `instrument`,
    `source` —, un nom `x10_` sinon. Les propriétés STAC recopiées le sont
    telles que l'hôte les écrit : c'est une trace, pas un vocabulaire.
    """
    attrs: dict[str, str] = {}
    if balises.get("PLATFORM"):
        from x10_models import canonical_platform

        attrs["platform"] = canonical_platform(balises["PLATFORM"])
    if balises.get("CONSTELLATION") and balises.get("COLLECTION"):
        attrs["source"] = f"{balises['CONSTELLATION']} {balises['COLLECTION']}"
    for cle in ("ORIGIN", "HOST", "COLLECTION", "ITEM", "DATASET", "ASSET"):
        if balises.get(cle):
            attrs[f"x10_{cle.lower()}"] = balises[cle]
    for cle, valeur in sorted(balises.items()):
        if cle.startswith("PROPERTY_") and valeur:
            attrs[f"x10_{cle.lower()}"] = valeur
    return attrs


__all__ = [
    "CF_IMAGERY",
    "FLOOR_FRACTION_THRESHOLD",
    "UTM_FALSE_EASTING",
    "UTM_FALSE_NORTHING_SOUTH",
    "UTM_SCALE_FACTOR",
    "WGS84_INVERSE_FLATTENING",
    "WGS84_SEMI_MAJOR_AXIS",
    "Assessment",
    "Radiometry",
    "UnsupportedProjectionError",
    "assess",
    "cf_attrs",
    "grid_mapping_for",
    "open_granule",
]
