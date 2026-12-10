"""Une sortie NetCDF-CF de X10, décrite comme collection OGC API.

**La description vient du fichier, pas du catalogue.** La licence,
l'attribution et la provenance y ont été écrites par la chaîne au moment de
l'acquisition. Le fichier est donc la seule autorité sur ce qu'il contient.
Le catalogue dit ce qu'une source *peut* servir ; il n'a pas à redire ce
qu'un fichier précis porte.

**Ce qui n'est pas servi est refusé en le nommant**, jamais servi faux :
- une grille sans axes de latitude et de longitude à une dimension, ce qui
  exclut l'imagerie projetée, que le serveur retenu ne sait pas lire ;
- une grille en longitudes 0..360 : la servir sous CRS84 couperait en deux
  toute emprise qui franchit le méridien d'origine ;
- des variables sur des grilles différentes ;
- un fichier sans licence, puisque toute donnée exposée doit porter la
  sienne ;
- un fichier dont les droits n'ont pas été instruits — sans identifiant de
  licence **ou** sans concédant : la licence seule ne porte pas les mentions qu'elle
  impose, et les servir sans elles enfreindrait la licence (C1).

**Les conditions annexes d'une licence voyagent avec elle.** Le rédacteur
NetCDF les écrit parce que les taire « annoncerait une licence plus
permissive que celle qui s'applique ». Les perdre à l'exposition reviendrait
au même. La liste est celle du rédacteur, `x10_connectors.rights_attributes`,
la même que celle du COG : un canal ne publie pas moins qu'un autre.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from x10_connectors.rights_attributes import CARRIED_ATTRIBUTES, rights_refusal

if TYPE_CHECKING:
    import xarray as xr

CRS84 = "http://www.opengis.net/def/crs/OGC/1.3/CRS84"

_FORBIDDEN_CHARS = re.compile(r"[^A-Za-z0-9._-]+")
#: Les orthographes d'unité que CF admet pour chaque axe géographique.
_LATITUDE_UNITS = {"degrees_north", "degree_north", "degree_N", "degrees_N", "degreeN", "degreesN"}
_LONGITUDE_UNITS = {"degrees_east", "degree_east", "degree_E", "degrees_E", "degreeE", "degreesE"}
#: Les attributs de droits et de provenance que `Collection` ne range pas dans
#: un champ propre : ils sont publiés tels quels, sous leur nom.
_FIELDED = frozenset(
    {
        "license",
        "x10_license_id",
        "creator_name",
        "contributor_name",
        "contributor_role",
        "acknowledgement",
        "title",
    }
)
_TERMS = tuple(a for a in CARRIED_ATTRIBUTES if a not in _FIELDED and a != "history")


class UnservableFile(ValueError):
    """Le fichier ne peut pas être exposé tel quel ; le message dit pourquoi."""


@dataclass
class Collection:
    """Ce que la configuration du serveur doit savoir d'une sortie."""

    identifier: str
    path: Path
    title: str
    #: L'attribut `license` tel qu'écrit : une URL, ou un identifiant SPDX.
    license: str
    license_id: str | None
    #: Qui a produit la donnée (`creator_name`).
    producer: str | None
    #: Qui accorde la licence (`contributor_name`), et sous quel rôle.
    licensor: str | None
    licensor_role: str | None
    #: Le texte d'attribution que la licence exige (`acknowledgement`).
    attribution: str | None
    history: str | None
    variables: tuple[str, ...]
    latitude: str
    longitude: str
    time: str | None
    bbox: tuple[float, float, float, float]
    #: Les autres attributs de droits et de provenance, par nom d'attribut :
    #: conditions annexes, avis, exclusion de garantie, adresse du créateur.
    terms: dict[str, str] = field(default_factory=dict)
    #: La définition d'origine du système de coordonnées, telle que le
    #: fichier la porte. Le serveur annonce CRS84 ; ceci reste lisible à côté.
    native_crs: dict[str, str] = field(default_factory=dict)
    #: Variables du fichier que le serveur ne sert pas, faute d'unités.
    unitless: tuple[str, ...] = ()
    #: Le premier et le dernier pas de l'axe daté, en UTC à la seconde.
    time_extent: tuple[str, str] | None = None
    #: Le réseau de prévision que le fichier porte, en UTC à la seconde
    #: (`forecast_reference_time`). `None` hors prévision.
    reference_time: str | None = None

    @property
    def license_url(self) -> str | None:
        """L'URL de la licence, seulement si le fichier en porte une.

        Un identifiant n'est pas changé en lien : un `LicenseRef-` n'a pas de
        page canonique qu'on puisse supposer (C3).
        """
        return self.license if self.license.startswith(("https://", "http://")) else None


def identifier_of(path: Path) -> str:
    """L'identifiant de collection tiré du nom de fichier."""
    return _FORBIDDEN_CHARS.sub("-", path.stem).strip("-")


def _axis(ds: xr.Dataset, units: set[str]) -> str | None:
    for name, coord in ds.coords.items():
        if coord.ndim == 1 and coord.attrs.get("units") in units and name in ds.dims:
            return str(name)
    return None


def _time_axis(ds: xr.Dataset, variables: tuple[str, ...]) -> str | None:
    """L'axe temporel est la dimension datée des variables, pas `time`.

    Chez X10, `time` est l'heure du réseau, un scalaire. L'axe qui varie est
    `valid_time` : c'est lui qu'une requête temporelle doit découper.
    """
    for dim in ds[variables[0]].dims:
        if dim in ds.coords and ds.coords[dim].dtype.kind == "M":
            return str(dim)
    return None


def describe(path: Path) -> Collection:
    """Décrire une sortie X10, ou lever `UnservableFile` en nommant la cause."""
    import xarray as xr

    identifier = identifier_of(path)
    if not identifier:
        raise UnservableFile(f"{path.name}: the file name leaves no usable identifier.")
    # Le moteur est nommé : sans lui, xarray réveille chaque moteur installé,
    # dont `cfgrib`, qui charge la PROJ embarquée par `eckitlib`. Chargée avant
    # celle de `pyproj`, elle fait détruire deux fois les objets de PROJ à la
    # sortie du processus. Mesuré sous Linux le 04/12/2026.
    with xr.open_dataset(path, engine="netcdf4", decode_timedelta=True) as ds:
        variables = tuple(
            str(name) for name, var in ds.data_vars.items() if "grid_mapping" in var.attrs
        )
        if not variables:
            raise UnservableFile(f"{path.name}: no data variable declares a grid_mapping.")
        # pygeoapi écarte en silence une variable sans `units` : la collection
        # paraîtrait servie, et serait vide. L'écart est dit ou refusé.
        unitless = tuple(v for v in variables if not ds[v].attrs.get("units"))
        variables = tuple(v for v in variables if v not in unitless)
        if not variables:
            raise UnservableFile(
                f"{path.name}: no variable declares units ({', '.join(unitless)}); "
                "the server would publish an empty collection."
            )
        mappings = {ds[v].attrs["grid_mapping"] for v in variables}
        if len(mappings) > 1:
            raise UnservableFile(
                f"{path.name}: variables use several grid_mappings ({', '.join(sorted(mappings))})."
            )
        [mapping] = mappings
        latitude = _axis(ds, _LATITUDE_UNITS)
        longitude = _axis(ds, _LONGITUDE_UNITS)
        if latitude is None or longitude is None:
            grid_name = ds[mapping].attrs.get("grid_mapping_name", "unknown")
            raise UnservableFile(
                f"{path.name}: no 1-D latitude/longitude axis (grid_mapping {grid_name}); "
                "projected grids are served as files, not through OGC API."
            )
        time_axis = _time_axis(ds, variables)
        if time_axis is None and any(
            str(n).lower() == "time" and ds.coords[n].ndim == 0 for n in ds.coords
        ):
            # pygeoapi prend une coordonnée nommée `time` pour l'axe daté ; scalaire,
            # elle le fait lever au chargement, et le serveur entier ne démarre pas.
            raise UnservableFile(
                f"{path.name}: a scalar `time` coordinate and no time axis; "
                "the server would fail to load it."
            )
        license_value = ds.attrs.get("license")
        if not license_value:
            raise UnservableFile(
                f"{path.name}: no license attribute; unlicensed data is not exposed."
            )
        if refusal := rights_refusal(path.name, ds.attrs):
            raise UnservableFile(refusal)
        lat = ds.coords[latitude].values
        lon = ds.coords[longitude].values
        if float(lon.max()) > 180.0:
            raise UnservableFile(
                f"{path.name}: longitudes run to {float(lon.max())}; a 0..360 grid is not "
                "CRS84, and a bbox across the prime meridian would be cut in two."
            )
        return Collection(
            identifier=identifier,
            path=path,
            # Plusieurs fichiers d'une même source portent le même `title` :
            # l'identifiant les distingue pour qui choisit dans une liste.
            title=f"{ds.attrs.get('title', path.stem)} ({identifier})",
            license=str(license_value),
            license_id=_text(ds.attrs.get("x10_license_id")),
            producer=_text(ds.attrs.get("creator_name")),
            licensor=_text(ds.attrs.get("contributor_name")),
            licensor_role=_text(ds.attrs.get("contributor_role")),
            attribution=_text(ds.attrs.get("acknowledgement")),
            history=_text(ds.attrs.get("history")),
            variables=variables,
            latitude=latitude,
            longitude=longitude,
            time=time_axis,
            bbox=(float(lon.min()), float(lat.min()), float(lon.max()), float(lat.max())),
            terms={k: str(ds.attrs[k]) for k in _TERMS if ds.attrs.get(k)},
            unitless=unitless,
            native_crs={str(k): str(v) for k, v in ds[mapping].attrs.items()},
            time_extent=_time_extent(ds, time_axis),
            reference_time=_reference_time(ds),
        )


def _time_extent(ds: xr.Dataset, axis: str | None) -> tuple[str, str] | None:
    import numpy as np

    if axis is None:
        return None
    # Un pas sans date (`NaT`) ne borne rien : il est ignoré, et un axe qui
    # n'en a pas d'autre n'a pas d'étendue.
    values = ds.coords[axis].values
    values = values[~np.isnat(values)]
    if values.size == 0:
        return None
    first, last = (str(np.datetime_as_string(v, unit="s")) for v in (values.min(), values.max()))
    return first, last


def _reference_time(ds: xr.Dataset) -> str | None:
    """Le réseau, lu sur la coordonnée scalaire `forecast_reference_time`.

    Une adresse stable sert le dernier réseau : sans lui, rien ne dirait
    lequel. Plusieurs réseaux dans un fichier : aucun n'est affirmé.
    """
    import numpy as np

    for coord in ds.coords.values():
        if coord.attrs.get("standard_name") != "forecast_reference_time":
            continue
        if coord.size != 1 or coord.dtype.kind != "M" or np.isnat(coord.values.reshape(-1)[0]):
            return None
        return f"{np.datetime_as_string(coord.values.reshape(-1)[0], unit='s')}Z"
    return None


def _text(value: object) -> str | None:
    return None if value is None else str(value)


__all__ = ["CRS84", "Collection", "UnservableFile", "describe", "identifier_of"]
