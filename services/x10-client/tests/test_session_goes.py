"""netCDF-4 GOES-19 ABI : la session compare l'inventaire d'entrée à la sortie.

Le verdict n'est plus câblé : une variable du fichier est servie, écartée par
une règle nommée, ou perdue — et seule la perte rend `PARTIAL`. Le fichier
est synthétique, bâti ici : les fixtures de `x10-connectors` ne sont pas
atteignables depuis ce membre.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from fixtures_grib2_min import minimal_granule
from x10_client import Session, Verdict

pytest.importorskip("netCDF4")
pytest.importorskip("rasterio")

from x10_connectors.stac import RasterWindow, write_granule

xr = pytest.importorskip("xarray")

#: Les variables scalaires relevées le 07/12/2026 sur le granule réel du canal
#: 13, **indépendamment** des tables de `noaa_goes` : un mauvais classement
#: s'y voit comme une perte.
VARIABLES_RELEVEES = (
    "y_image_bounds",
    "x_image_bounds",
    "nominal_satellite_subpoint_lat",
    "nominal_satellite_subpoint_lon",
    "nominal_satellite_height",
    "geospatial_lat_lon_extent",
    "total_number_of_points",
    "valid_pixel_count",
    "outlier_pixel_count",
    "min_brightness_temperature",
    "max_brightness_temperature",
    "mean_brightness_temperature",
    "std_dev_brightness_temperature",
    "planck_fk1",
    "planck_fk2",
    "planck_bc1",
    "planck_bc2",
    "algorithm_dynamic_input_data_container",
    "percent_uncorrectable_GRB_errors",
    "percent_uncorrectable_L0_errors",
    "earth_sun_distance_anomaly_in_AU",
    "processing_parm_version_container",
    "algorithm_product_version_container",
    "esun",
    "kappa0",
    "focal_plane_temperature_threshold_exceeded_count",
    "maximum_focal_plane_temperature",
    "focal_plane_temperature_threshold_increasing",
    "focal_plane_temperature_threshold_decreasing",
    "channel_integration_time",
    "channel_gain_field",
    "y_image",
    "x_image",
)

NOM = "OR_ABI-L2-CMIPC-M6C13_G19_s20263341201177_e20263341203562_c20263341204038.nc"


def _granule(dossier: Path, *, en_plus: tuple[str, ...] = ()) -> Path:
    """Un granule de la forme réelle : la grandeur, sa qualité, et ce qui les entoure."""
    debut = np.datetime64("2026-11-30T12:01:17", "ns")
    fin = np.datetime64("2026-11-30T12:03:56", "ns")
    jeu = xr.Dataset(
        {
            "CMI": xr.DataArray(
                np.array([[280.0, 281.0], [282.0, 283.0]], dtype="float32"),
                dims=("y", "x"),
                attrs={
                    "standard_name": "toa_brightness_temperature",
                    "units": "K",
                    "grid_mapping": "goes_imager_projection",
                },
            ),
            "DQF": xr.DataArray(np.zeros((2, 2), dtype="int8"), dims=("y", "x")),
            "goes_imager_projection": xr.DataArray(
                0,
                attrs={
                    "grid_mapping_name": "geostationary",
                    "perspective_point_height": 35786023.0,
                    "semi_major_axis": 6378137.0,
                    "semi_minor_axis": 6356752.31414,
                    "longitude_of_projection_origin": -75.0,
                    "latitude_of_projection_origin": 0.0,
                    "sweep_angle_axis": "x",
                },
            ),
            "band_id": xr.DataArray(np.array([13], dtype="int8"), dims=("band",)),
            "time_bounds": xr.DataArray(np.array([debut, fin]), dims=("number_of_time_bounds",)),
            **{nom: xr.DataArray(np.float32(1.0)) for nom in (*VARIABLES_RELEVEES, *en_plus)},
        },
        coords={
            "x": ("x", [-0.1013, -0.1012], {"units": "rad"}),
            "y": ("y", [0.1282, 0.1281], {"units": "rad"}),
            "t": np.datetime64("2026-11-30T12:02:36", "ns"),
        },
        attrs={"dataset_name": NOM},
    )
    # L'échelle de temps du fichier réel : des secondes en flottant.
    epoque = {"units": "seconds since 2000-01-01 12:00:00", "dtype": "float64"}
    jeu["t"].encoding.update(epoque)
    jeu["time_bounds"].encoding.update(epoque)
    dossier.mkdir(parents=True, exist_ok=True)
    chemin = dossier / NOM
    jeu.to_netcdf(chemin, engine="netcdf4")
    return chemin


@pytest.fixture
def session(tmp_path: Path) -> Session:
    return Session.from_env({"X10_DESTINATION": str(tmp_path / "sortie")})


def test_un_granule_goes_nomme_ses_retraits_et_reste_complet(
    session: Session, tmp_path: Path
) -> None:
    rapport = session.normalise_granule(_granule(tmp_path / "entree"))

    assert rapport.verdict is Verdict.COMPLETE
    assert rapport.dropped == ()
    regles = {e.name: str(e.rule) for e in rapport.excluded}
    assert regles["kappa0"] == "outside_served_quantities"
    assert regles["valid_pixel_count"] == "recomputable_statistic"
    assert rapport.parameters_in > rapport.fields_out == 2
    with xr.open_dataset(rapport.outputs[0]) as ds:
        assert "rule outside_served_quantities" in ds.attrs["history"]
        assert ds["time"].attrs["bounds"] == "time_bnds"


def test_une_variable_ni_servie_ni_ecartee_rend_le_granule_partiel(
    session: Session, tmp_path: Path
) -> None:
    rapport = session.normalise_granule(_granule(tmp_path / "entree", en_plus=("new_variable",)))

    assert rapport.verdict is Verdict.PARTIAL
    assert rapport.dropped == ("new_variable",)
    assert "neither served nor excluded" in rapport.reason
    assert rapport.outputs, "ce qui reste est écrit : amputé n'est pas perdu"


def _raster(chemin: Path, donnees: np.ndarray) -> Path:
    """Une bande Sentinel-2 dont le catalogue dit le décalage déjà retranché."""
    write_granule(
        RasterWindow(
            data=donnees,
            crs="EPSG:32635",
            transform=(10.0, 0.0, 499980.0, 0.0, -10.0, 4100040.0),
            nodata=0,
            scale=1.0,
            offset=0.0,
            dtype=str(donnees.dtype),
        ),
        chemin,
        {
            "BAND": "red",
            "STANDARD_NAME": "surface_bidirectional_reflectance",
            "UNITS": "1",
            "DATETIME": "2023-08-27T08:59:47Z",
            "CATALOGUE_SCALE": "0.0001",
            "CATALOGUE_OFFSET": "-0.1",
            "CATALOGUE_OFFSET_APPLIED": "True",
            "REQUIRES_DECLARED_SCALE": "true",
        },
    )
    return chemin


@pytest.mark.parametrize("format_", ["GRIB2", "netCDF-4", "GeoTIFF"])
def test_une_perte_rend_le_meme_verdict_quel_que_soit_le_format(
    session: Session, tmp_path: Path, format_: str
) -> None:
    """Une même situation dans chaque format : une entrée saine, puis une amputée.

    Saine, rien n'est perdu et le granule est complet ; amputée, ce qui manque
    est nommé dans `dropped`, et le verdict est le même partout.
    """
    if format_ == "GRIB2":
        sain = minimal_granule(tmp_path / "sain.grib2", ((0, 0), (2, 2)))
        ampute = minimal_granule(tmp_path / "ampute.grib2", ((16, 192), (16, 193)))
    elif format_ == "netCDF-4":
        sain = _granule(tmp_path / "sain")
        ampute = _granule(tmp_path / "ampute", en_plus=("new_variable",))
    else:
        sain = _raster(tmp_path / "sain.tif", np.array([[864, 900], [800, 864]], dtype="uint16"))
        ampute = _raster(tmp_path / "ampute.tif", np.array([[1, 1, 1], [1, 1, 40]], dtype="uint16"))

    complet = session.normalise_granule(sain)
    partiel = session.normalise_granule(ampute)

    assert (complet.verdict, complet.dropped) == (Verdict.COMPLETE, ())
    assert partiel.verdict is Verdict.PARTIAL
    assert partiel.dropped
