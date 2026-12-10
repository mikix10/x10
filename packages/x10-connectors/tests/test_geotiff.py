"""GeoTIFF : la grandeur physique d'un granule d'imagerie, et ce qui la fonde.

Chaque ligne de la table de `geotiff` est exercée, avec les valeurs de la
scène témoin : la même réflectance doit sortir des deux collections, et
l'écrêtage de l'eau doit se voir.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from fixtures_geotiff import TAGS_C1, eau_l2a, granule, terre_c1, terre_l2a

from x10_connectors import geotiff, netcdf_cf
from x10_connectors.contract import output_contract

pytest.importorskip("rasterio")

TAGS_L2A = {
    **TAGS_C1,
    "COLLECTION": "sentinel-2-l2a",
    "ORIGIN": "earth-search-l2a",
    "CATALOGUE_OFFSET_APPLIED": "True",
}


# --- La décision, fonction pure ----------------------------------------------


def _decide(scale: float, offset: float, tags: dict[str, str]) -> geotiff.Assessment:
    return geotiff.assess(
        file_scale=scale, file_offset=offset, tags=tags, stored_minimum=None, floor_fraction=None
    )


def test_le_fichier_fait_foi_quand_il_declare() -> None:
    decision = _decide(0.0001, -0.1, TAGS_C1)
    assert (decision.radiometry, decision.scale, decision.offset) == ("file", 0.0001, -0.1)
    assert decision.signals == ()


def test_un_catalogue_qui_contredit_le_fichier_est_signale() -> None:
    decision = _decide(0.0001, -0.1, {**TAGS_C1, "CATALOGUE_OFFSET": "0"})
    assert decision.radiometry == "file"
    assert "the file was applied" in decision.signals[0]


def test_un_decalage_deja_applique_n_est_pas_retranche_deux_fois() -> None:
    """X10-DIV-0021 : appliquer le catalogue donnerait -0,0136 au lieu de 0,0864."""
    decision = _decide(1.0, 0.0, TAGS_L2A)
    assert decision.radiometry == "catalogue_offset_already_applied"
    assert (decision.scale, decision.offset) == (0.0001, 0.0)
    assert "X10-DIV-0021" in decision.signals[0]


def test_un_catalogue_seul_s_applique_et_le_dit() -> None:
    decision = _decide(1.0, 0.0, {**TAGS_C1, "CATALOGUE_OFFSET_APPLIED": ""})
    assert (decision.radiometry, decision.scale, decision.offset) == ("catalogue", 0.0001, -0.1)
    assert decision.signals


def test_une_valeur_codee_sans_declaration_perd_son_nom() -> None:
    sans = {k: v for k, v in TAGS_C1.items() if not k.startswith("CATALOGUE_")}
    assert _decide(1.0, 0.0, sans).radiometry == "undeclared"


def test_une_valeur_deja_physique_n_est_pas_signalee() -> None:
    altitude = {k: v for k, v in TAGS_C1.items() if not k.startswith("CATALOGUE_")} | {
        "REQUIRES_DECLARED_SCALE": "false"
    }
    decision = _decide(1.0, 0.0, altitude)
    assert decision.radiometry == "physical"
    assert decision.signals == ()


def test_l_ecretage_se_signale_au_dela_du_seuil() -> None:
    decision = geotiff.assess(
        file_scale=1.0, file_offset=0.0, tags=TAGS_L2A, stored_minimum=1.0, floor_fraction=0.6
    )
    assert decision.clipped
    assert "clipped" in decision.signals[-1]
    assert not geotiff.assess(
        file_scale=1.0, file_offset=0.0, tags=TAGS_L2A, stored_minimum=1.0, floor_fraction=0.005
    ).clipped


# --- Le référentiel ------------------------------------------------------------


@pytest.mark.parametrize(
    ("crs", "meridien", "nord_faux"),
    [("EPSG:32635", 27.0, 0.0), ("EPSG:32731", 3.0, 10000000.0), ("EPSG:32601", -177.0, 0.0)],
)
def test_utm_se_traduit_en_transverse_mercator(crs: str, meridien: float, nord_faux: float) -> None:
    mapping = geotiff.grid_mapping_for(crs, "WKT")
    assert mapping["grid_mapping_name"] == "transverse_mercator"
    assert mapping["longitude_of_central_meridian"] == meridien
    assert mapping["false_northing"] == nord_faux
    assert mapping["scale_factor_at_central_meridian"] == 0.9996


def test_la_latitude_longitude_wgs84_est_admise() -> None:
    assert geotiff.grid_mapping_for("EPSG:4326", "WKT")["grid_mapping_name"] == (
        "latitude_longitude"
    )


@pytest.mark.parametrize("crs", ["EPSG:3857", "EPSG:32661", "EPSG:32600"])
def test_un_autre_referentiel_leve_plutot_que_d_etre_devine(crs: str) -> None:
    with pytest.raises(geotiff.UnsupportedProjectionError):
        geotiff.grid_mapping_for(crs, "WKT")


# --- Le granule entier ----------------------------------------------------------


def test_les_deux_collections_rendent_la_meme_reflectance(tmp_path: Path) -> None:
    """Le cœur du lot : 1 864 déclaré dans le fichier et 864 déjà décalé donnent 0,0864."""
    c1, _ = geotiff.open_granule(
        granule(tmp_path / "c1.tif", terre_c1(), scale=0.0001, offset=-0.1)
    )
    l2a, _ = geotiff.open_granule(granule(tmp_path / "l2a.tif", terre_l2a(), tags=TAGS_L2A))
    np.testing.assert_allclose(c1["red"].values, l2a["red"].values, atol=1e-6, equal_nan=True)
    assert float(c1["red"].values[0, 1]) == pytest.approx(0.0864, abs=1e-6)


def test_la_valeur_sans_donnee_devient_nan(tmp_path: Path) -> None:
    jeu, _ = geotiff.open_granule(
        granule(tmp_path / "g.tif", terre_c1(), scale=0.0001, offset=-0.1)
    )
    assert np.isnan(jeu["red"].values[0, 0])


def test_l_eau_ecretee_se_voit_dans_la_sortie(tmp_path: Path) -> None:
    jeu, evaluation = geotiff.open_granule(granule(tmp_path / "eau.tif", eau_l2a(), tags=TAGS_L2A))
    assert evaluation.clipped
    assert jeu["red"].attrs["x10_floor_fraction"] == pytest.approx(5 / 6, abs=1e-6)
    assert "clipped" in jeu["red"].attrs["comment"]


def test_le_jeu_porte_coordonnees_referentiel_temps_et_longueur_d_onde(tmp_path: Path) -> None:
    jeu, _ = geotiff.open_granule(
        granule(tmp_path / "g.tif", terre_c1(), scale=0.0001, offset=-0.1)
    )
    rouge = jeu["red"]
    assert rouge.dims == ("y", "x")
    assert rouge.attrs["standard_name"] == "surface_bidirectional_reflectance"
    assert rouge.attrs["grid_mapping"] == netcdf_cf.CRS_VARIABLE
    assert jeu[netcdf_cf.CRS_VARIABLE].attrs["grid_mapping_name"] == "transverse_mercator"
    # Centre du premier pixel, et non son coin.
    assert float(jeu["x"].values[0]) == 499985.0
    assert float(jeu["y"].values[0]) == 4100035.0
    assert float(jeu["radiation_wavelength"]) == pytest.approx(0.665e-6)
    assert str(jeu["time"].values).startswith("2023-08-27T08:59:47")
    assert jeu.attrs["platform"] == "sentinel-2a"
    assert jeu.attrs["x10_property_s2_processing_baseline"] == "05.09"


def test_un_compte_non_declare_sort_sans_nom_standard(tmp_path: Path) -> None:
    sans = {k: v for k, v in TAGS_C1.items() if not k.startswith("CATALOGUE_")}
    jeu, evaluation = geotiff.open_granule(granule(tmp_path / "g.tif", terre_c1(), tags=sans))
    assert evaluation.radiometry == "undeclared"
    assert "standard_name" not in jeu["red"].attrs
    assert "units" not in jeu["red"].attrs


def test_l_ecriture_netcdf_dit_le_format_d_entree_et_garde_le_referentiel(tmp_path: Path) -> None:
    xr = pytest.importorskip("xarray")
    jeu, _ = geotiff.open_granule(
        granule(tmp_path / "g.tif", terre_c1(), scale=0.0001, offset=-0.1)
    )
    sortie = netcdf_cf.write_netcdf(jeu, tmp_path / "g.nc", source_format="GeoTIFF")
    with xr.open_dataset(sortie) as relu:
        assert "converted from GeoTIFF" in relu.attrs["history"]
        assert "GRIB2" not in relu.attrs["history"]
        assert relu["red"].attrs["units"] == "1"
        assert relu["red"].attrs["grid_mapping"] == "crs"
        assert relu["crs"].attrs["grid_mapping_name"] == "transverse_mercator"


def test_le_contrat_porte_le_referentiel_sans_son_wkt(tmp_path: Path) -> None:
    jeu, _ = geotiff.open_granule(
        granule(tmp_path / "g.tif", terre_c1(), scale=0.0001, offset=-0.1)
    )
    contrat = output_contract((jeu,))
    assert list(contrat.variables) == ["red"]
    assert contrat.geometry.crs is not None
    assert contrat.geometry.crs["grid_mapping_name"] == "transverse_mercator"
    assert "crs_wkt" not in contrat.geometry.crs


def test_un_granule_en_latitude_longitude_rend_lat_et_lon(tmp_path: Path) -> None:
    altitude = {
        "BAND": "elevation",
        "STANDARD_NAME": "surface_altitude",
        "UNITS": "m",
        "REQUIRES_DECLARED_SCALE": "false",
    }
    donnees = np.array([[12.5, 30.0], [100.25, -3.0]], dtype="float32")
    jeu, evaluation = geotiff.open_granule(
        granule(
            tmp_path / "dem.tif",
            donnees,
            tags=altitude,
            crs="EPSG:4326",
            transform=(0.001, 0.0, 27.9, 0.0, -0.001, 36.2),
            nodata=None,
        )
    )
    assert evaluation.radiometry == "physical"
    assert jeu["elevation"].dims == ("lat", "lon")
    assert jeu["elevation"].attrs["standard_name"] == "surface_altitude"
    np.testing.assert_allclose(jeu["elevation"].values, donnees)


# --- Relecture du 01/12/2026 : une valeur codée exige une échelle ----------------


@pytest.mark.parametrize(
    ("echelle", "decalage", "balises"),
    [
        (1.0, 0.0, {"CATALOGUE_OFFSET": "-0.1"}),
        (1.0, 0.0, {"CATALOGUE_OFFSET": "-0.1", "CATALOGUE_OFFSET_APPLIED": "True"}),
        (1.0, -0.1, {}),
        (1.0, -0.1, {"CATALOGUE_SCALE": "0.0001"}),
    ],
)
def test_un_decalage_sans_echelle_ne_fait_pas_une_reflectance(
    echelle: float, decalage: float, balises: dict[str, str]
) -> None:
    sans = {k: v for k, v in TAGS_C1.items() if not k.startswith("CATALOGUE_")}
    decision = _decide(echelle, decalage, {**sans, **balises})
    assert decision.radiometry == "undeclared"


def test_une_date_avec_fuseau_est_ramenee_en_utc(tmp_path: Path) -> None:
    balises = {**TAGS_C1, "DATETIME": "2023-08-27T10:59:47+02:00"}
    jeu, _ = geotiff.open_granule(
        granule(tmp_path / "g.tif", terre_c1(), scale=0.0001, offset=-0.1, tags=balises)
    )
    assert str(jeu["time"].values).startswith("2023-08-27T08:59:47")


def test_l_annee_de_l_attribution_suit_l_instant_utc_a_la_borne_du_fuseau(tmp_path: Path) -> None:
    """Prise de vue le 01/01/2024 à 00:30 en UTC+1, soit le 31/12/2023 en
    UTC : la mention imposée porte 2023, de la balise jusqu'à l'attribut."""
    from datetime import UTC, datetime

    from x10_connectors.copernicus_sentinel2 import SOURCE_RIGHTS
    from x10_models import Retrieval

    balises = {**TAGS_C1, "DATETIME": "2024-01-01T00:30:00+01:00"}
    jeu, _ = geotiff.open_granule(
        granule(tmp_path / "g.tif", terre_c1(), scale=0.0001, offset=-0.1, tags=balises)
    )
    lignage = Retrieval(
        retrieved_at=datetime(2026, 12, 7, tzinfo=UTC),
        dataset="copernicus-sentinel2-l2a",
        origin="earth-search-c1",
        agent="x10-connectors 0.1.0",
        rights=SOURCE_RIGHTS,
    )
    attrs = netcdf_cf.global_attributes(jeu, retrieval=lignage, source_format="GeoTIFF")
    assert attrs["acknowledgement"] == "Contains modified Copernicus Sentinel data 2023"


def test_une_grille_tournee_est_refusee(tmp_path: Path) -> None:
    with pytest.raises(geotiff.UnsupportedProjectionError, match="rotated"):
        geotiff.open_granule(
            granule(
                tmp_path / "t.tif",
                terre_c1(),
                scale=0.0001,
                offset=-0.1,
                transform=(10.0, 1.0, 499980.0, 0.0, -10.0, 4100040.0),
            )
        )


def test_une_echelle_au_seul_catalogue_et_un_decalage_au_fichier_ne_sont_pas_meles() -> None:
    """Relecture du 07/12/2026 : 1 864 sortait en 1 863,9 sous un nom de réflectance."""
    decision = _decide(1.0, -0.1, {**TAGS_C1, "CATALOGUE_OFFSET": ""})
    assert decision.radiometry == "undeclared"
    assert (decision.scale, decision.offset) == (1.0, 0.0)
    assert "not combined" in decision.signals[0]
