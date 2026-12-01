"""Granules GeoTIFF synthétiques, aux déclarations radiométriques connues.

Les valeurs reprennent la scène témoin du 30/11/2026 : un rouge à 1 864
comptes dans la collection qui déclare son décalage, 864 dans celle qui l'a
déjà retranché, et l'eau écrêtée à 1 dans la seconde.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from x10_connectors.stac import RasterWindow, write_granule

#: Coin nord-ouest de la tuile 35SNA, en UTM 35N.
TRANSFORM = (10.0, 0.0, 499980.0, 0.0, -10.0, 4100040.0)

TAGS_C1 = {
    "BAND": "red",
    "STANDARD_NAME": "surface_bidirectional_reflectance",
    "UNITS": "1",
    "CENTRAL_WAVELENGTH_UM": "0.665",
    "DATETIME": "2023-08-27T08:59:47.000000Z",
    "PLATFORM": "sentinel-2a",
    "CONSTELLATION": "sentinel-2",
    "COLLECTION": "sentinel-2-c1-l2a",
    "ORIGIN": "earth-search-c1",
    "ITEM": "S2A_T35SNA_20230827T085947_L2A",
    "CATALOGUE_SCALE": "0.0001",
    "CATALOGUE_OFFSET": "-0.1",
    "CATALOGUE_OFFSET_APPLIED": "",
    "REQUIRES_DECLARED_SCALE": "true",
    "PROPERTY_S2_PROCESSING_BASELINE": "05.09",
}


def granule(
    target: Path,
    data: np.ndarray,
    *,
    scale: float = 1.0,
    offset: float = 0.0,
    tags: dict[str, str] | None = None,
    crs: str = "EPSG:32635",
    transform: tuple[float, float, float, float, float, float] = TRANSFORM,
    nodata: float | None = 0,
) -> Path:
    """Écrit un granule par le même chemin que le connecteur."""
    write_granule(
        RasterWindow(
            data=data,
            crs=crs,
            transform=transform,
            nodata=nodata,
            scale=scale,
            offset=offset,
            dtype=str(data.dtype),
        ),
        target,
        tags if tags is not None else TAGS_C1,
    )
    return target


def terre_c1() -> np.ndarray:
    """Une fenêtre terrestre telle que la sert la collection qui déclare son décalage."""
    return np.array([[0, 1864, 1864], [1900, 1800, 1864]], dtype="uint16")


def terre_l2a() -> np.ndarray:
    """La même fenêtre, décalage déjà retranché par l'hôte."""
    return np.array([[0, 864, 864], [900, 800, 864]], dtype="uint16")


def eau_l2a() -> np.ndarray:
    """De l'eau sombre écrêtée au plancher 1 par l'hôte."""
    return np.array([[1, 1, 1], [1, 1, 40]], dtype="uint16")
