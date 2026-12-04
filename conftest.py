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
    nc = (
        "import numpy as np, xarray as xr; "
        "xr.Dataset({'a': (('y','x'), np.zeros((2,2)))}).to_netcdf('/tmp/d.nc'); "
        "xr.open_dataset('/tmp/d.nc').load(); "
    )
    epsg = "c = pyproj.CRS.from_authority('OGC', 'CRS84'); pyproj.CRS(c.to_proj4()).to_epsg()"
    nc4 = "import netCDF4; d = netCDF4.Dataset('/tmp/e.nc', 'w'); d.close(); "
    variantes = {
        "repro": nc + "import pyproj; " + epsg,
        "pyproj importe avant": "import pyproj; " + nc + epsg,
        "base PROJ seule": nc + "import pyproj; pyproj.CRS.from_epsg(4326)",
        "netCDF4 direct": nc4 + "import pyproj; " + epsg,
        "reseau PROJ coupe": nc
        + "import pyproj; pyproj.network.set_network_enabled(False); "
        + epsg,
    }
    subprocess.run(
        ["sudo", "apt-get", "install", "-y", "-q", "valgrind"], capture_output=True, timeout=600
    )
    env = {**os.environ, "PYTHONMALLOC": "malloc"}
    for nom in ["repro", "pyproj importe avant"]:
        r = subprocess.run(
            [
                "valgrind",
                "--error-limit=no",
                "--num-callers=14",
                "--suppressions=/dev/null",
                sys.executable,
                "-c",
                variantes[nom],
            ],
            capture_output=True,
            text=True,
            timeout=1500,
            env=env,
        )
        lignes = r.stderr.splitlines()
        print(f"--- valgrind {nom} rc={r.returncode}", flush=True)
        blocs, courant = [], []
        for x in lignes:
            x = x.split("== ", 1)[-1]
            if x.startswith(("Invalid write", "Invalid free", "Invalid read")):
                courant = [x]
                blocs.append(courant)
            elif courant and x.strip().startswith(("at ", "by ", "Address")):
                courant.append(x)
            else:
                courant = []
        for b in blocs[:6]:
            print(chr(10).join(b), flush=True)
        print(chr(10).join(x for x in lignes if "ERROR SUMMARY" in x), flush=True)
    print("=== DIAG fin ===", flush=True)
    faulthandler.enable(all_threads=True)
