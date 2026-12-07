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
tout système admet. Aucune ligne de pygeoapi n'est recopiée.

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
    with tempfile.TemporaryDirectory(prefix="x10-api-") as folder:
        yield _ClosedFile(str(Path(folder) / "coverage.nc"))


#: Le `tempfile` que voit la copie de `query` : seul `NamedTemporaryFile` y sert.
_TEMPFILE = SimpleNamespace(NamedTemporaryFile=_closed_temporary_file)
_query = xarray_.XarrayProvider.query
_closed_query = FunctionType(
    _query.__code__,
    {**_query.__globals__, "tempfile": _TEMPFILE},
    _query.__name__,
    _query.__defaults__,
    _query.__closure__,
)


class XarrayCoverageProvider(xarray_.XarrayProvider):  # type: ignore[misc]
    """Le fournisseur Coverages de pygeoapi, qui écrit son NetCDF dans un chemin fermé."""

    query = _closed_query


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


__all__ = ["XarrayCoverageProvider", "XarrayEDRProvider"]
