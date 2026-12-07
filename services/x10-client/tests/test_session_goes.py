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

from x10_connectors import noaa_goes

xr = pytest.importorskip("xarray")
pytest.importorskip("netCDF4")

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
            **{
                nom: xr.DataArray(np.float32(1.0))
                for nom in (*noaa_goes.EXCLUDED, *en_plus)
                if "reflectance" not in nom
            },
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


def test_une_perte_rend_le_meme_verdict_quel_que_soit_le_format(
    session: Session, tmp_path: Path
) -> None:
    """GRIB2 ou netCDF-4 : ce qui manque est nommé, et le verdict est le même."""
    grib = session.normalise_granule(
        minimal_granule(tmp_path / "partiel.grib2", ((16, 192), (16, 193)))
    )
    goes = session.normalise_granule(_granule(tmp_path / "entree", en_plus=("new_variable",)))

    assert grib.verdict is goes.verdict is Verdict.PARTIAL
    assert grib.dropped and goes.dropped
