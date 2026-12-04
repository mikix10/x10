"""Diagnostic jetable : le plantage a la sortie de pytest sous Linux."""

from __future__ import annotations

import faulthandler
import itertools
import os
import subprocess
import sys

NATIFS = [
    "netCDF4",
    "rasterio",
    "pyproj",
    "shapely",
    "cfgrib",
    "xarray",
    "sqlalchemy",
    "regex",
    "rpds",
]


def _essai(code: str) -> str:
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
    fin = (r.stderr.strip().splitlines() or [""])[-1][:160]
    return f"rc={r.returncode} {code!r} {fin}"


def _doublons() -> str:
    code = (
        "import netCDF4, rasterio, pyproj, shapely, xarray\n"
        "import collections, re\n"
        "libs = collections.defaultdict(set)\n"
        "for l in open('/proc/self/maps'):\n"
        "    p = l.split()[-1]\n"
        "    if '.so' in p and 'site-packages' in p:\n"
        "        base = re.sub(r'-[0-9a-f]{8}', '', p.rsplit('/', 1)[-1]).split('.so')[0]\n"
        "        libs[base].add(p.split('site-packages/')[1].split('/')[0])\n"
        "for b, d in sorted(libs.items()):\n"
        "    if len(d) > 1: print('DOUBLON', b, sorted(d))\n"
    )
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
    return r.stdout + r.stderr[-400:]


def pytest_unconfigure(config: object) -> None:
    if not sys.platform.startswith("linux") or os.environ.get("X10_DIAG"):
        return
    os.environ["X10_DIAG"] = "1"
    print("\n=== DIAG teardown ===", flush=True)
    print(_doublons(), flush=True)
    for a in NATIFS:
        print(_essai(f"import {a}"), flush=True)
    for a, b in itertools.combinations(NATIFS[:5], 2):
        print(_essai(f"import {a}; import {b}"), flush=True)
    print(_essai("import pygeoapi.starlette_app"), flush=True)
    nc = (
        "import numpy as np, xarray as xr; "
        "xr.Dataset({'a': (('y','x'), np.zeros((2,2)))}).to_netcdf('/tmp/d.nc'); "
    )
    print(_essai(nc + "xr.open_dataset('/tmp/d.nc').load()"), flush=True)
    print(_essai(nc + "import pyproj; pyproj.CRS('OGC:CRS84')"), flush=True)
    print(_essai(nc + "import pyproj; pyproj.CRS('OGC:CRS84').to_proj4()"), flush=True)
    print(_essai("import pyproj; pyproj.CRS('OGC:CRS84'); import netCDF4"), flush=True)
    print(_essai("import netCDF4; import pyproj; pyproj.CRS('OGC:CRS84')"), flush=True)
    print(_essai("import rasterio; import pyproj; pyproj.CRS('OGC:CRS84')"), flush=True)
    print(_essai("import pyproj; pyproj.CRS('OGC:CRS84'); import rasterio"), flush=True)
    print(_essai("import shapely; import pyproj; pyproj.CRS('OGC:CRS84')"), flush=True)
    for etape in ["grille", "describe", "provider", "provider-ferme", "assemble", "client"]:
        r = subprocess.run(
            [sys.executable, "diag_etapes.py", etape], capture_output=True, text=True, timeout=600
        )
        fin = " | ".join(r.stderr.strip().splitlines()[-1:])[:200]
        print(f"rc={r.returncode} etape {etape} :: {fin}", flush=True)
    print(_essai("import pyproj; pyproj.CRS('OGC:CRS84').to_proj4(); import netCDF4"), flush=True)
    print(
        _essai("import netCDF4, pyproj; pyproj.CRS.from_user_input('EPSG:4326').to_proj4()"),
        flush=True,
    )
    print("=== DIAG fin ===", flush=True)
    faulthandler.enable(all_threads=True)
