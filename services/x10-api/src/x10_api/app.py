"""Assembler le serveur : décrire les sorties, configurer pygeoapi, l'envelopper.

pygeoapi lit sa configuration **au chargement de son module**, depuis deux
variables d'environnement, et ses gestionnaires relisent l'état du module à
chaque requête. **Un processus sert donc une seule configuration** : recharger
le module ferait servir la seconde par la première application, en silence.
Un second `assemble` dans le même processus lève.

pygeoapi n'est pas typé : il relève d'une dérogation `mypy` nommée, et
n'est importé qu'à l'assemblage, parce que son module d'application lit la
configuration à son chargement.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from x10_api.cog import CogFile, FileRoutes, convert_all
from x10_api.collection import Collection, UnservableFile, describe
from x10_api.coverage_query import ASGIApp, Axes, CoverageQuery
from x10_api.pygeoapi_config import Service, build, write_records

#: Les fournisseurs de pygeoapi que X10 remplace par un dérivé, chargé par
#: son chemin pointé : voir `x10_api.provider`.
_PROVIDERS = {
    "xarray": "x10_api.provider.XarrayCoverageProvider",
    "xarray-edr": "x10_api.provider.XarrayEDRProvider",
}


@dataclass
class Assembly:
    """Le serveur assemblé, et ce qui a été écarté en disant pourquoi."""

    app: ASGIApp
    config: Path
    collections: tuple[Collection, ...]
    refused: dict[Path, str] = field(default_factory=dict)
    files: tuple[CogFile, ...] = ()
    files_refused: dict[Path, str] = field(default_factory=dict)


def collect(sources: Iterable[Path]) -> tuple[tuple[Collection, ...], dict[Path, str]]:
    """Décrire chaque NetCDF trouvé ; un refus est gardé avec sa cause."""
    served: list[Collection] = []
    refused: dict[Path, str] = {}
    seen: dict[str, Path] = {}
    for source in sources:
        files = sorted(source.rglob("*.nc")) if source.is_dir() else [source]
        for file in files:
            try:
                c = describe(file)
            except UnservableFile as error:
                refused[file] = str(error)
                continue
            previous = seen.get(c.identifier)
            if previous is not None:
                refused[file] = (
                    f"{file.name}: collection identifier {c.identifier!r} is already "
                    f"taken by {previous}."
                )
                continue
            seen[c.identifier] = file
            served.append(c)
    return tuple(served), refused


def _axes(c: Collection) -> Axes:
    west, south, east, north = c.bbox
    extent = {c.latitude: (str(south), str(north)), c.longitude: (str(west), str(east))}
    if c.time is not None and c.time_extent is not None:
        extent[c.time] = c.time_extent
    return Axes(c.latitude, c.longitude, c.time, extent, frozenset(c.variables))


def _derived(config: dict[str, Any]) -> dict[str, Any]:
    """Servir par les fournisseurs dérivés de X10, à la place de ceux de pygeoapi."""
    for resource in config["resources"].values():
        for provider in resource["providers"]:
            provider["name"] = _PROVIDERS.get(provider["name"], provider["name"])
    return config


def assemble(
    service: Service,
    sources: Iterable[Path],
    workdir: Path,
    records: Iterable[dict[str, Any]] | None = None,
) -> Assembly:
    """Écrire la configuration dans `workdir` et rendre l'application ASGI."""
    module_name = "pygeoapi.starlette_app"
    if module_name in sys.modules:
        raise RuntimeError(
            "pygeoapi is already configured in this process; one assembly per process."
        )
    sources = list(sources)
    collections, refused = collect(sources)
    workdir.mkdir(parents=True, exist_ok=True)
    files, files_refused = convert_all(sources, workdir / "files")
    base = write_records(records, workdir / "records.tinydb") if records is not None else None
    config = workdir / "pygeoapi-config.yml"
    # Un document JSON est un document YAML valide : pas de dépendance à
    # `yaml`, et l'écriture reste déterministe.
    config.write_text(
        json.dumps(_derived(build(service, collections, base)), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    openapi = workdir / "pygeoapi-openapi.yml"
    os.environ["PYGEOAPI_CONFIG"] = str(config)
    os.environ["PYGEOAPI_OPENAPI"] = str(openapi)
    from pygeoapi.openapi import generate_openapi_document

    openapi.write_text(generate_openapi_document(config, "yaml"), encoding="utf-8")
    import pygeoapi.starlette_app as module

    axes = {c.identifier: _axes(c) for c in collections}
    served = CoverageQuery(module.APP, axes, cors=service.cors)
    return Assembly(
        app=FileRoutes(served, files, service.url, cors=service.cors),
        config=config,
        collections=collections,
        refused=refused,
        files=files,
        files_refused=files_refused,
    )


__all__ = ["Assembly", "assemble", "collect"]
