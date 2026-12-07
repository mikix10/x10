"""NetCDF-CF synthétiques, à la forme des sorties X10 mesurées le 03/12/2026.

Ils reprennent ce qui a fait échouer pygeoapi sur les vraies sorties : l'axe
daté `valid_time` à côté d'un `time` scalaire, la dimension
`heightAboveGround` de taille un, des latitudes décroissantes et un attribut
entier NumPy dans la variable `crs`.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import xarray as xr

LICENCE = "https://creativecommons.org/licenses/by/4.0/"


def _grille(
    chemin: Path,
    *,
    licence: str | None = LICENCE,
    lon: np.ndarray | None = None,
    unite_longitude: str = "degrees_east",
) -> Path:
    lat = np.arange(45.0, 41.75, -0.25)
    lon = np.arange(3.0, 8.25, 0.25) if lon is None else lon
    temps = pd.date_range("2026-12-02T00:00", periods=3, freq="6h")
    valeurs = (
        280.0
        + np.arange(3 * lat.size * lon.size, dtype="float32").reshape(3, 1, lat.size, lon.size)
        / 1000.0
    )
    ds = xr.Dataset(
        {
            "t2m": (
                ("valid_time", "heightAboveGround", "latitude", "longitude"),
                valeurs,
                {
                    "standard_name": "air_temperature",
                    "long_name": "2 metre temperature",
                    "units": "K",
                    "grid_mapping": "crs",
                },
            ),
            "crs": (
                (),
                0,
                {
                    "grid_mapping_name": "latitude_longitude",
                    "earth_radius": 6371229.0,
                    "GRIB_shapeOfTheEarth": np.int64(6),
                },
            ),
        },
        coords={
            "time": (
                (),
                np.datetime64("2026-12-02T00:00"),
                {"standard_name": "forecast_reference_time"},
            ),
            "valid_time": ("valid_time", temps, {"standard_name": "time"}),
            "heightAboveGround": ("heightAboveGround", [2.0], {"units": "m"}),
            "latitude": ("latitude", lat, {"units": "degrees_north", "standard_name": "latitude"}),
            "longitude": (
                "longitude",
                lon,
                {"units": unite_longitude, "standard_name": "longitude"},
            ),
        },
        attrs={
            "Conventions": "CF-1.11",
            "title": "ecmwf-ifs-opendata",
            "creator_name": "European Centre for Medium-Range Weather Forecasts (ECMWF)",
            "contributor_name": "European Centre for Medium-Range Weather Forecasts (ECMWF)",
            "contributor_role": "rightsHolder",
            "x10_license_id": "CC-BY-4.0",
            "acknowledgement": "This data is based on data and products of the ECMWF.",
            "x10_additional_terms": "ECMWF Terms of Use: https://apps.ecmwf.int/datasets/licences/general/",
            "history": "2026-12-03 : retrieved ecmwf-ifs-opendata by x10-connectors",
        },
    )
    if licence is not None:
        ds.attrs["license"] = licence
    ds.to_netcdf(chemin)
    return chemin


@pytest.fixture
def grille(tmp_path: Path) -> Path:
    return _grille(tmp_path / "2t-6h__00.nc")


@pytest.fixture
def sans_licence(tmp_path: Path) -> Path:
    return _grille(tmp_path / "sans-licence.nc", licence=None)


@pytest.fixture
def sans_droits(tmp_path: Path) -> Path:
    """Ce que le rédacteur écrit quand `Retrieval.rights` vaut `None` : la
    licence seule, sans identifiant ni concédant."""
    chemin = _grille(tmp_path / "sans-droits.nc")
    with xr.open_dataset(chemin) as ds:
        jeu = ds.load()
    for nom in ("x10_license_id", "contributor_name", "contributor_role"):
        del jeu.attrs[nom]
    chemin.unlink()
    jeu.to_netcdf(chemin)
    return chemin


@pytest.fixture
def projetee(tmp_path: Path) -> Path:
    """Une fenêtre en UTM 31N, comme l'imagerie Sentinel-2."""
    x = np.arange(686405.0, 686405.0 + 10 * 10, 10)
    y = np.arange(4799995.0, 4799995.0 - 8 * 10, -10)
    ds = xr.Dataset(
        {
            "red": (
                ("y", "x"),
                np.zeros((y.size, x.size), "float32"),
                {"grid_mapping": "crs", "units": "1"},
            ),
            "crs": ((), 0, {"grid_mapping_name": "transverse_mercator"}),
        },
        coords={
            "x": ("x", x, {"units": "m", "standard_name": "projection_x_coordinate"}),
            "y": ("y", y, {"units": "m", "standard_name": "projection_y_coordinate"}),
        },
        attrs={
            "license": "https://example.invalid/licence",
            "x10_license_id": "LicenseRef-essai",
            "contributor_name": "Un concedant",
            "contributor_role": "rightsHolder",
        },
    )
    chemin = tmp_path / "s2-red.nc"
    ds.to_netcdf(chemin)
    return chemin
