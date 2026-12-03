"""Une sortie NetCDF-CF de X10, décrite comme collection OGC API.

**La description vient du fichier, pas du catalogue.** La licence,
l'attribution et la provenance y ont été écrites par la chaîne au moment de
l'acquisition. Le fichier est donc la seule autorité sur ce qu'il contient.
Le catalogue dit ce qu'une source *peut* servir ; il n'a pas à redire ce
qu'un fichier précis porte.

**Ce qui n'est pas servi est refusé en le nommant**, jamais servi faux :
- une grille sans axes de latitude et de longitude à une dimension, ce qui
  exclut l'imagerie projetée, que le serveur retenu ne sait pas lire ;
- un fichier sans licence, puisque toute donnée exposée doit porter la
  sienne.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import xarray as xr

CRS84 = "http://www.opengis.net/def/crs/OGC/1.3/CRS84"

_IDENTIFIANT_INTERDIT = re.compile(r"[^A-Za-z0-9._-]+")


class UnservableFile(ValueError):
    """Le fichier ne peut pas être exposé tel quel ; le message dit pourquoi."""


@dataclass
class Collection:
    """Ce que la configuration du serveur doit savoir d'une sortie."""

    identifier: str
    path: Path
    title: str
    license_url: str
    license_id: str | None
    attribution: str | None
    history: str | None
    variables: tuple[str, ...]
    latitude: str
    longitude: str
    time: str | None
    bbox: tuple[float, float, float, float]
    #: La définition d'origine du système de coordonnées, telle que le
    #: fichier la porte. Le serveur annonce CRS84 ; ceci reste lisible à côté.
    native_crs: dict[str, str] = field(default_factory=dict)


def _axe(ds: xr.Dataset, unite: str) -> str | None:
    for nom, coord in ds.coords.items():
        if coord.ndim == 1 and coord.attrs.get("units") == unite and nom in ds.dims:
            return str(nom)
    return None


def _temps(ds: xr.Dataset, variables: tuple[str, ...]) -> str | None:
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

    with xr.open_dataset(path, decode_timedelta=True) as ds:
        variables = tuple(
            str(nom) for nom, var in ds.data_vars.items() if "grid_mapping" in var.attrs
        )
        if not variables:
            raise UnservableFile(f"{path.name}: no data variable declares a grid_mapping.")
        latitude = _axe(ds, "degrees_north")
        longitude = _axe(ds, "degrees_east")
        if latitude is None or longitude is None:
            mapping = ds[variables[0]].attrs["grid_mapping"]
            nom_grille = ds[mapping].attrs.get("grid_mapping_name", "unknown")
            raise UnservableFile(
                f"{path.name}: no 1-D latitude/longitude axis (grid_mapping {nom_grille}); "
                "projected grids are served as files, not through OGC API."
            )
        licence = ds.attrs.get("license")
        if not licence:
            raise UnservableFile(
                f"{path.name}: no license attribute; unlicensed data is not exposed."
            )
        lat = ds.coords[latitude].values
        lon = ds.coords[longitude].values
        mapping = ds[variables[0]].attrs["grid_mapping"]
        return Collection(
            identifier=_IDENTIFIANT_INTERDIT.sub("-", path.stem).strip("-"),
            path=path,
            title=str(ds.attrs.get("title", path.stem)),
            license_url=str(licence),
            license_id=_texte(ds.attrs.get("x10_license_id")),
            attribution=_texte(ds.attrs.get("creator_name")),
            history=_texte(ds.attrs.get("history")),
            variables=variables,
            latitude=latitude,
            longitude=longitude,
            time=_temps(ds, variables),
            bbox=(float(lon.min()), float(lat.min()), float(lon.max()), float(lat.max())),
            native_crs={str(k): str(v) for k, v in ds[mapping].attrs.items()},
        )


def _texte(valeur: object) -> str | None:
    return None if valeur is None else str(valeur)


__all__ = ["CRS84", "Collection", "UnservableFile", "describe"]
