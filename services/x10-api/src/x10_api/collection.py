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
  sienne.

**Les conditions annexes d'une licence voyagent avec elle.** Le rédacteur
NetCDF les écrit parce que les taire « annoncerait une licence plus
permissive que celle qui s'applique ». Les perdre à l'exposition reviendrait
au même.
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
#: Les orthographes d'unité que CF admet pour chaque axe géographique.
_UNITES_LATITUDE = {"degrees_north", "degree_north", "degree_N", "degrees_N", "degreeN", "degreesN"}
_UNITES_LONGITUDE = {"degrees_east", "degree_east", "degree_E", "degrees_E", "degreeE", "degreesE"}
#: Attributs globaux qui conditionnent la licence, tels que le rédacteur les écrit.
_CONDITIONS = ("x10_additional_terms", "x10_copyright_notice", "x10_disclaimer")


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
    #: Qui accorde la licence (`creator_name`).
    licensor: str | None
    #: Le texte d'attribution que la licence exige (`acknowledgement`).
    attribution: str | None
    history: str | None
    variables: tuple[str, ...]
    latitude: str
    longitude: str
    time: str | None
    bbox: tuple[float, float, float, float]
    #: Conditions annexes de la licence, par nom d'attribut.
    terms: dict[str, str] = field(default_factory=dict)
    #: La définition d'origine du système de coordonnées, telle que le
    #: fichier la porte. Le serveur annonce CRS84 ; ceci reste lisible à côté.
    native_crs: dict[str, str] = field(default_factory=dict)

    @property
    def license_url(self) -> str | None:
        """L'URL de la licence, seulement si le fichier en porte une.

        Un identifiant n'est pas changé en lien : un `LicenseRef-` n'a pas de
        page canonique qu'on puisse supposer (C3).
        """
        return self.license if self.license.startswith(("https://", "http://")) else None


def identifier_of(path: Path) -> str:
    """L'identifiant de collection tiré du nom de fichier."""
    return _IDENTIFIANT_INTERDIT.sub("-", path.stem).strip("-")


def _axe(ds: xr.Dataset, unites: set[str]) -> str | None:
    for nom, coord in ds.coords.items():
        if coord.ndim == 1 and coord.attrs.get("units") in unites and nom in ds.dims:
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

    identifiant = identifier_of(path)
    if not identifiant:
        raise UnservableFile(f"{path.name}: the file name leaves no usable identifier.")
    with xr.open_dataset(path, decode_timedelta=True) as ds:
        variables = tuple(
            str(nom) for nom, var in ds.data_vars.items() if "grid_mapping" in var.attrs
        )
        if not variables:
            raise UnservableFile(f"{path.name}: no data variable declares a grid_mapping.")
        grilles = {ds[v].attrs["grid_mapping"] for v in variables}
        if len(grilles) > 1:
            raise UnservableFile(
                f"{path.name}: variables use several grid_mappings ({', '.join(sorted(grilles))})."
            )
        [mapping] = grilles
        latitude = _axe(ds, _UNITES_LATITUDE)
        longitude = _axe(ds, _UNITES_LONGITUDE)
        if latitude is None or longitude is None:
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
        if float(lon.max()) > 180.0:
            raise UnservableFile(
                f"{path.name}: longitudes run to {float(lon.max())}; a 0..360 grid is not "
                "CRS84, and a bbox across the prime meridian would be cut in two."
            )
        return Collection(
            identifier=identifiant,
            path=path,
            # Plusieurs fichiers d'une même source portent le même `title` :
            # l'identifiant les distingue pour qui choisit dans une liste.
            title=f"{ds.attrs.get('title', path.stem)} ({identifiant})",
            license=str(licence),
            license_id=_texte(ds.attrs.get("x10_license_id")),
            licensor=_texte(ds.attrs.get("creator_name")),
            attribution=_texte(ds.attrs.get("acknowledgement")),
            history=_texte(ds.attrs.get("history")),
            variables=variables,
            latitude=latitude,
            longitude=longitude,
            time=_temps(ds, variables),
            bbox=(float(lon.min()), float(lat.min()), float(lon.max()), float(lat.max())),
            terms={k: str(ds.attrs[k]) for k in _CONDITIONS if ds.attrs.get(k)},
            native_crs={str(k): str(v) for k, v in ds[mapping].attrs.items()},
        )


def _texte(valeur: object) -> str | None:
    return None if valeur is None else str(valeur)


__all__ = ["CRS84", "Collection", "UnservableFile", "describe", "identifier_of"]
