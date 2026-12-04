"""Diagnostic jetable : quelle etape du montage corrompt le tas a la sortie."""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, "services/x10-api/tests")
from conftest import _grille

etape = sys.argv[1]
racine = Path(tempfile.mkdtemp())
_grille(racine / "2t-6h__00.nc")
if etape == "grille":
    sys.exit(0)

from x10_api import Service, assemble, build, collect  # noqa: E402

service = Service(
    title="X10",
    url="http://localhost:5000",
    contact="X10",
    metadata_license_name="CC-BY-4.0",
    metadata_license_url="https://creativecommons.org/licenses/by/4.0/",
)
collections, _ = collect([racine])
if etape == "describe":
    sys.exit(0)
if etape == "provider":
    from pygeoapi.provider.xarray_ import XarrayProvider

    config = build(service, collections)
    for r in config["resources"].values():
        for p in r.get("providers", []):
            if p["name"] == "xarray":
                XarrayProvider(p)
    sys.exit(0)
if etape == "provider-ferme":
    from pygeoapi.provider.xarray_ import XarrayProvider

    config = build(service, collections)
    for r in config["resources"].values():
        for p in r.get("providers", []):
            if p["name"] == "xarray":
                XarrayProvider(p)._data.close()
    sys.exit(0)
assembly = assemble(service, [racine], Path(tempfile.mkdtemp()))
if etape == "assemble":
    sys.exit(0)
from starlette.testclient import TestClient  # noqa: E402

with TestClient(assembly.app) as client:
    client.get("/collections")
sys.exit(0)
