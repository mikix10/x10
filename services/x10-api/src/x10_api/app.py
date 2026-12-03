"""Assembler le serveur : décrire les sorties, configurer pygeoapi, l'envelopper.

pygeoapi lit sa configuration **au chargement de son module**, depuis deux
variables d'environnement, et ses gestionnaires relisent l'état du module à
chaque requête. **Un processus sert donc une seule configuration** : recharger
le module ferait servir la seconde par la première application, en silence.
Un second `assemble` dans le même processus lève.

pygeoapi est chargé par `importlib` et non par un `import` : il n'est pas
typé, et un import direct exigerait une dérogation `mypy` sur ce module.
Rien de son API Python n'est appelé hors de ces deux points — la génération
du document OpenAPI et l'application ASGI —, ce qui borne ce que le typage
ne voit pas.
"""

from __future__ import annotations

import importlib
import json
import os
import sys
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from x10_api.collection import Collection, UnservableFile, describe
from x10_api.coverage_query import ASGIApp, Axes, CoverageQuery
from x10_api.pygeoapi_config import Service, build, write_records


@dataclass
class Assembly:
    """Le serveur assemblé, et ce qui a été écarté en disant pourquoi."""

    app: ASGIApp
    config: Path
    collections: tuple[Collection, ...]
    refused: dict[Path, str] = field(default_factory=dict)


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
    collections, refused = collect(sources)
    workdir.mkdir(parents=True, exist_ok=True)
    base = write_records(records, workdir / "records.tinydb") if records is not None else None
    config = workdir / "pygeoapi-config.yml"
    # Un document JSON est un document YAML valide : pas de dépendance à
    # `yaml`, et l'écriture reste déterministe.
    config.write_text(
        json.dumps(build(service, collections, base), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    openapi = workdir / "pygeoapi-openapi.yml"
    os.environ["PYGEOAPI_CONFIG"] = str(config)
    os.environ["PYGEOAPI_OPENAPI"] = str(openapi)
    generator: Any = importlib.import_module("pygeoapi.openapi")
    openapi.write_text(generator.generate_openapi_document(config, "yaml"), encoding="utf-8")
    module: Any = importlib.import_module(module_name)
    axes = {c.identifier: Axes(c.latitude, c.longitude, c.time) for c in collections}
    return Assembly(
        app=CoverageQuery(module.APP, axes, cors=service.cors),
        config=config,
        collections=collections,
        refused=refused,
    )


__all__ = ["Assembly", "assemble", "collect"]
