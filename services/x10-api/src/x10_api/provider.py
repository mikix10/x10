"""Les fournisseurs xarray de pygeoapi 0.24, dérivés pour ne plus lever en 500.

pygeoapi les charge par leur chemin pointé, que la configuration écrite par
`assemble` lui donne ; ce module importe donc pygeoapi à son chargement, et
n'est jamais importé par le noyau.

**Coverages, `f=netcdf` avec une sélection.** pygeoapi écrit le NetCDF dans un
`NamedTemporaryFile` encore ouvert, puis HDF5 le rouvre par son nom : refusé
sous Windows (`errno 13`), d'où un 500 pour toute sélection — `subset`,
`bbox`, `properties` (mesuré le 07/12/2026). Le dérivé exécute la méthode
`query` de pygeoapi **telle quelle**, avec un seul nom changé : son
`tempfile`, qui écrit ici dans un chemin fermé d'un dossier temporaire, ce que
tout système admet. Aucune ligne de pygeoapi n'est recopiée ; le chargement
lève si `query` cesse de lire `tempfile` comme un nom global.

**Une sélection d'un seul nœud sur chaque axe** lève en 500 : pygeoapi la
modélise en point et applique `float()` à un tableau. Les deux dérivés la
réduisent à un point avant de l'écrire en CoverageJSON.

**EDR `cube` hors du domaine.** Une emprise qui ne contient aucun nœud de la
grille fait lever pygeoapi en 500 sur l'indice de la première coordonnée. Le
dérivé le dit en 204, l'intersection vide d'EDR 1.1 (§9.2), avant de le
laisser sélectionner.
"""

from __future__ import annotations

import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from types import FunctionType, SimpleNamespace

import numpy as np
import xarray as xr
from pygeoapi.provider import xarray_
from pygeoapi.provider.base import ProviderNoDataError
from pygeoapi.provider.xarray_edr import XarrayEDRProvider as _EDRBase


class _ClosedFile:
    """Ce que `query` attend d'un fichier temporaire, sans le tenir ouvert."""

    def __init__(self, name: str) -> None:
        self.name = name

    def seek(self, offset: int) -> None:
        """Rien à faire : chaque lecture relit le fichier entier."""

    def read(self) -> bytes:
        return Path(self.name).read_bytes()


@contextmanager
def _closed_temporary_file(*args: object, **kwargs: object) -> Iterator[_ClosedFile]:
    with tempfile.TemporaryDirectory(prefix="x10-api-", ignore_cleanup_errors=True) as folder:
        yield _ClosedFile(str(Path(folder) / "coverage.nc"))


#: Le `tempfile` que voit la copie de `query` : seul `NamedTemporaryFile` y sert.
_TEMPFILE = SimpleNamespace(NamedTemporaryFile=_closed_temporary_file)
_query = xarray_.XarrayProvider.query
# La substitution ne vaut que si `query` lit encore `tempfile` comme un nom
# global, sans fermeture ni défaut nommé : une montée de pygeoapi qui change
# cela doit échouer au chargement, pas servir le défaut en silence.
if (
    "tempfile" not in _query.__code__.co_names
    or "NamedTemporaryFile" not in _query.__code__.co_names
    or _query.__closure__ is not None
    or _query.__kwdefaults__ is not None
):
    raise ImportError("pygeoapi XarrayProvider.query changed; x10_api.provider must be revised.")
_closed_query = FunctionType(
    _query.__code__,
    {**_query.__globals__, "tempfile": _TEMPFILE},
    _query.__name__,
    _query.__defaults__,
    _query.__closure__,
)


def _single_node(data: xr.Dataset, x: str, y: str) -> xr.Dataset:
    """Réduire à un point une sélection d'un seul nœud sur chaque axe.

    pygeoapi la modélise en `PointSeries` et convertit chaque coordonnée par
    `float()`, qui lève sur un tableau à une dimension : 500.
    """
    if data.coords[x].ndim == 1 and data.coords[x].size == 1 and data.coords[y].size == 1:
        return data.squeeze([x, y])
    return data


class XarrayCoverageProvider(xarray_.XarrayProvider):  # type: ignore[misc]
    """Le fournisseur Coverages de pygeoapi, qui écrit son NetCDF dans un chemin fermé."""

    query = _closed_query

    def gen_covjson(self, metadata: object, data: xr.Dataset, fields: object) -> object:
        return super().gen_covjson(metadata, _single_node(data, self.x_field, self.y_field), fields)


class XarrayEDRProvider(_EDRBase):  # type: ignore[misc]
    """Le fournisseur EDR de pygeoapi, qui rend 204 pour une emprise sans nœud."""

    # pygeoapi déduit les types de requête des méthodes que la classe
    # **définit** : hérité seulement, `position` cesserait d'être servi.
    position = _EDRBase.position

    def cube(self, **kwargs: object) -> object:
        bbox = kwargs.get("bbox")
        if isinstance(bbox, list | tuple) and len(bbox) == 4:
            x = self._data[self.x_field].values
            y = self._data[self.y_field].values
            west, south, east, north = bbox
            if not (np.any((x >= west) & (x <= east)) and np.any((y >= south) & (y <= north))):
                raise ProviderNoDataError()
        return super().cube(**kwargs)

    def gen_covjson(self, metadata: object, data: xr.Dataset, fields: object) -> object:
        return super().gen_covjson(metadata, _single_node(data, self.x_field, self.y_field), fields)


__all__ = ["XarrayCoverageProvider", "XarrayEDRProvider"]
