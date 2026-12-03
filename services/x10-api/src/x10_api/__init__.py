"""Exposer les sorties X10 en OGC API, par pygeoapi.

Le noyau ne charge ni pygeoapi ni xarray : ils viennent avec l'extra
`serve`, et ne sont importés qu'au moment de décrire un fichier ou
d'assembler le serveur.
"""

from __future__ import annotations

from x10_api.app import Assembly, assemble, collect
from x10_api.collection import CRS84, Collection, UnservableFile, describe
from x10_api.coverage_bbox import CoverageBbox, rewrite_query
from x10_api.pygeoapi_config import RECORDS_COLLECTION, Service, build, write_records


def hello() -> str:
    return "X10 API ready"


__all__ = [
    "CRS84",
    "RECORDS_COLLECTION",
    "Assembly",
    "Collection",
    "CoverageBbox",
    "Service",
    "UnservableFile",
    "assemble",
    "build",
    "collect",
    "describe",
    "hello",
    "rewrite_query",
    "write_records",
]
