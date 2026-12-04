"""Servir les sorties X10 en OGC API : EDR, Coverages et Records.

    x10-api serve <dossier ou fichier>... --url URL --title T --contact C \\
        --metadata-license-name N --metadata-license-url U [--catalogue]

Ce qui ne peut pas être servi est listé sur la sortie d'erreur, avec sa
cause, avant le démarrage : un fichier écarté ne disparaît pas en silence.
"""

from __future__ import annotations

import argparse
import sys
import tempfile
from importlib.resources import files
from pathlib import Path
from typing import Any


def _catalogue_records() -> list[dict[str, Any]]:
    from x10_catalog import Registry

    records: list[dict[str, Any]] = []
    for resource in sorted(files("x10_catalog").joinpath("data").iterdir(), key=str):
        if resource.name.endswith(".json"):
            registry = Registry.from_file(Path(str(resource)))
            records.extend(registry.to_records())
    return records


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="x10-api", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command")
    serve = sub.add_parser("serve", help="sert les sorties sur un port local")
    serve.add_argument("sources", nargs="+", type=Path, help="dossier ou fichier NetCDF-CF")
    serve.add_argument("--url", required=True, help="adresse publique du service")
    serve.add_argument("--title", required=True)
    serve.add_argument("--contact", required=True)
    serve.add_argument("--metadata-license-name", required=True)
    serve.add_argument("--metadata-license-url", required=True)
    serve.add_argument("--map-url", default="", help="fond de carte des pages HTML")
    serve.add_argument("--catalogue", action="store_true", help="expose le catalogue livré")
    serve.add_argument(
        "--cors", action="store_true", help="autorise une visionneuse servie sur une autre origine"
    )
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=5000)
    serve.add_argument("--workdir", type=Path, default=None)
    args = parser.parse_args(argv)
    if args.command != "serve":
        parser.print_help()
        return 2

    try:
        import uvicorn

        from x10_api.app import assemble
        from x10_api.pygeoapi_config import Service
    except ModuleNotFoundError as error:
        print(f"{error}. Install the extra: x10-api[serve]", file=sys.stderr)
        return 3

    service = Service(
        title=args.title,
        url=args.url,
        contact=args.contact,
        metadata_license_name=args.metadata_license_name,
        metadata_license_url=args.metadata_license_url,
        map_url=args.map_url,
        cors=args.cors,
    )
    workdir = args.workdir or Path(tempfile.mkdtemp(prefix="x10-api-"))
    assembly = assemble(
        service, args.sources, workdir, _catalogue_records() if args.catalogue else None
    )
    for cause in assembly.refused.values():
        print(f"refused: {cause}", file=sys.stderr)
    if not assembly.collections and not assembly.files:
        print("No servable collection nor file.", file=sys.stderr)
        return 1
    print(f"{len(assembly.collections)} collection(s), configuration {assembly.config}")
    for cause in assembly.files_refused.values():
        print(f"no COG: {cause}", file=sys.stderr)
    print(f"{len(assembly.files)} COG file(s) under /files")
    uvicorn.run(assembly.app, host=args.host, port=args.port)
    return 0


if __name__ == "__main__":
    sys.exit(main())
