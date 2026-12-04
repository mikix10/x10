"""Exposer les sorties X10 en OGC API, par pygeoapi.

Le noyau ne charge ni pygeoapi ni xarray : ils viennent avec l'extra
`serve`, et ne sont importés qu'au moment de décrire un fichier ou
d'assembler le serveur.
"""

from __future__ import annotations

from x10_api.app import Assembly, assemble, collect
from x10_api.collection import CRS84, Collection, UnservableFile, describe, identifier_of
from x10_api.coverage_query import (
    PROFILES,
    Axes,
    CoverageQuery,
    CoverageQueryRefused,
    check_edr_query,
    rewrite_query,
)
from x10_api.pygeoapi_config import RECORDS_COLLECTION, Service, build, write_records


def hello() -> str:
    return "X10 API ready"


__all__ = [
    "CRS84",
    "PROFILES",
    "RECORDS_COLLECTION",
    "Assembly",
    "Axes",
    "Collection",
    "CoverageQuery",
    "CoverageQueryRefused",
    "Service",
    "UnservableFile",
    "assemble",
    "build",
    "check_edr_query",
    "collect",
    "describe",
    "hello",
    "identifier_of",
    "rewrite_query",
    "write_records",
]
