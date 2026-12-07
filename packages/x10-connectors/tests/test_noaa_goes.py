"""GOES-19 ABI L2 (netCDF-4) : listage, trois hébergeurs, et un fichier déjà CF.

Le transport est substitué ; le fichier est un netCDF-4 synthétique de la
forme relevée le 01/12/2026 sur un CMIPC du canal 13 : `CMI` empaqueté en
`int16`, `DQF`, projection géostationnaire, et l'attribut `license` qui
annonce un accès restreint.
"""

from __future__ import annotations

import urllib.parse
from pathlib import Path

import numpy as np
import pytest

from x10_connectors import noaa_goes

xr = pytest.importorskip("xarray")

CLE = (
    "ABI-L2-CMIPC/2026/334/12/OR_ABI-L2-CMIPC-M6C13_G19_s20263341201177_"
    "e20263341203562_c20263341204038.nc"
)
AUTRE = CLE.replace("M6C13", "M6C01")
#: Même canal, balayage plus tardif mais mode de balayage « plus petit » en
#: ordre alphabétique : seul un tri sur l'heure de début le classe second.
TARDIVE = CLE.replace("M6C13", "M3C13").replace("s20263341201177", "s20263341259177")


def _fichier_abi(chemin: Path) -> Path:
    cmi = xr.DataArray(
        np.array([[2000, 2100], [np.nan, 2200]]) * 0.06145332 + 89.62,
        dims=("y", "x"),
        attrs={
            "standard_name": "toa_brightness_temperature",
            "units": "K",
            "long_name": "ABI L2+ Cloud and Moisture Imagery brightness temperature",
            "grid_mapping": "goes_imager_projection",
        },
    )
    cmi.encoding = {
        "dtype": "int16",
        "scale_factor": 0.06145332,
        "add_offset": 89.62,
        "_FillValue": -1,
    }
    jeu = xr.Dataset(
        {
            "CMI": cmi,
            "DQF": xr.DataArray(
                np.zeros((2, 2), dtype="int8"),
                dims=("y", "x"),
                attrs={
                    "standard_name": "status_flag",
                    "flag_values": np.array([0, 1], dtype="int8"),
                    "flag_meanings": "good_pixels_qf conditionally_usable_pixels_qf",
                },
            ),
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
                    "long_name": "GOES-R ABI fixed grid projection",
                },
            ),
            "band_id": xr.DataArray(np.array([13], dtype="int8"), dims=("band",)),
        },
        coords={
            "x": (
                "x",
                [-0.1013, -0.1012],
                {"standard_name": "projection_x_coordinate", "units": "rad", "axis": "X"},
            ),
            "y": (
                "y",
                [0.1282, 0.1281],
                {"standard_name": "projection_y_coordinate", "units": "rad", "axis": "Y"},
            ),
            "t": np.datetime64("2026-11-30T12:02:36"),
        },
        attrs={
            "license": "Unclassified data.  Access is restricted to approved users only.",
            "dataset_name": chemin.name,
            "platform_ID": "G19",
        },
    )
    jeu.to_netcdf(chemin, engine="netcdf4")
    return chemin


class FauxTransport:
    def __init__(self, gabarit: Path, *, en_panne: tuple[str, ...] = (), html: bool = False):
        self.gabarit = gabarit
        self.en_panne = en_panne
        self.html = html
        self.telecharges: list[str] = []
        self.listes: list[str] = []

    def lire(self, url: str) -> bytes:
        self.listes.append(url)
        if any(url.startswith(noaa_goes.ORIGINS[o]) for o in self.en_panne):
            raise ConnectionError("hébergeur en panne")
        azure = urllib.parse.urlsplit(url).hostname == "goeseuwest.blob.core.windows.net"
        balise = "Name" if azure else "Key"
        return (
            f"<R><{balise}>{AUTRE}</{balise}><{balise}>{CLE}</{balise}>"
            f"<{balise}>{TARDIVE}</{balise}></R>"
        ).encode()

    def telecharger(self, url: str, target: Path, ceiling: int) -> int:
        self.telecharges.append(url)
        if any(url.startswith(noaa_goes.ORIGINS[o]) for o in self.en_panne):
            raise ConnectionError("hébergeur en panne")
        contenu = b"<html>login</html>" if self.html else self.gabarit.read_bytes()
        target.write_bytes(contenu)
        return len(contenu)


@pytest.fixture
def gabarit(tmp_path: Path) -> Path:
    dossier = tmp_path / "gabarit"
    dossier.mkdir()
    return _fichier_abi(dossier / CLE.rsplit("/", 1)[-1])


def test_la_cle_est_celle_du_canal_demande(tmp_path: Path, gabarit: Path) -> None:
    connecteur = noaa_goes.GoesAbiConnector(
        tmp_path,
        noaa_goes.GoesAbiRequest(channel=13, day="2026-11-30", hour=12),
        transport=FauxTransport(gabarit),
    )
    assert connecteur.key("aws") == CLE


def test_un_hebergeur_en_panne_passe_la_main(tmp_path: Path, gabarit: Path) -> None:
    transport = FauxTransport(gabarit, en_panne=("aws",))
    resultat = noaa_goes.GoesAbiConnector(
        tmp_path / "sortie",
        noaa_goes.GoesAbiRequest(channel=13, day="2026-11-30", hour=12),
        transport=transport,
    ).fetch()
    assert resultat.origin == "gcp"
    # La panne se voit dès le listage : AWS n'est jamais téléchargé.
    assert [u.split("/")[2] for u in transport.listes] == [
        "noaa-goes19.s3.amazonaws.com",
        "storage.googleapis.com",
    ]
    assert [u.split("/")[2] for u in transport.telecharges] == ["storage.googleapis.com"]


def test_l_acquisition_porte_les_clauses_nodd(tmp_path: Path, gabarit: Path) -> None:
    """X10 modifie la donnée : les deux clauses NODD qui obligent qui la
    rediffuse voyagent avec elle."""
    resultat = noaa_goes.GoesAbiConnector(
        tmp_path / "sortie",
        noaa_goes.GoesAbiRequest(channel=13, day="2026-11-30", hour=12),
        transport=FauxTransport(gabarit),
    ).fetch()
    assert resultat.retrieval is not None
    assert resultat.retrieval.cdm_data_type == "Image"
    droits = resultat.retrieval.rights
    assert droits is not None
    assert droits.producer.name == noaa_goes.SOURCE_PRODUCER
    termes = " ".join(droits.additional_terms)
    assert "not permissible to state or imply endorsement" in termes
    assert "original, unaltered NOAA data" in termes


def test_une_page_html_n_est_pas_un_netcdf(tmp_path: Path, gabarit: Path) -> None:
    with pytest.raises(noaa_goes.NoaaGoesError, match="did not serve a netCDF-4"):
        noaa_goes.GoesAbiConnector(
            tmp_path / "sortie",
            noaa_goes.GoesAbiRequest(channel=13, day="2026-11-30", hour=12, origins=("aws",)),
            transport=FauxTransport(gabarit, html=True),
        ).fetch()
    assert list((tmp_path / "sortie").glob("*.nc")) == []


@pytest.mark.parametrize(
    "requete",
    [
        {"channel": 17, "day": "2026-11-30", "hour": 12},
        {"channel": 13, "day": "2026-11-30", "hour": 24},
        {"channel": 13, "day": "30/11/2026", "hour": 12},
        {"channel": 13, "day": "2026-11-30", "hour": 12, "origins": ("ailleurs",)},
    ],
)
def test_une_requete_hors_vocabulaire_est_refusee(requete: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        noaa_goes.GoesAbiRequest(**requete)  # type: ignore[arg-type]


def test_le_granule_normalise_garde_la_grandeur_et_la_mention_d_origine(gabarit: Path) -> None:
    jeu = noaa_goes.open_granule(gabarit)
    assert sorted(jeu.data_vars) == ["C13", "DQF", "crs"]
    assert jeu["C13"].attrs["standard_name"] == "toa_brightness_temperature"
    assert float(jeu["C13"].values[0, 0]) == pytest.approx(2000 * 0.06145332 + 89.62, rel=1e-6)
    assert np.isnan(jeu["C13"].values[1, 0])
    assert jeu["crs"].attrs["grid_mapping_name"] == "geostationary"
    # X10-DIV-0027 : lisible à côté, jamais reprise comme licence.
    assert "restricted" in jeu.attrs["x10_source_license_statement"]
    assert "license" not in jeu.attrs


def test_seul_un_granule_abi_est_reconnu(gabarit: Path, tmp_path: Path) -> None:
    assert noaa_goes.is_granule(gabarit)
    assert not noaa_goes.is_granule(tmp_path / "autre.nc")


def test_un_nom_standard_hors_tableau_cf_est_retire_et_garde_a_cote(tmp_path: Path) -> None:
    """X10-DIV-0028 : retirer plutôt que renommer, et la donnée sort quand même."""
    chemin = _fichier_abi(tmp_path / CLE.rsplit("/", 1)[-1].replace("C13", "C02"))
    with xr.open_dataset(chemin) as brut:
        brut.load()
    brut["CMI"].attrs["standard_name"] = (
        "toa_lambertian_equivalent_albedo_multiplied_by_cosine_solar_zenith_angle"
    )
    brut["CMI"].attrs["units"] = "1"
    brut["CMI"].encoding = {
        "dtype": "int16",
        "scale_factor": 0.0001,
        "add_offset": 0.0,
        "_FillValue": -1,
    }
    brut["CMI"].values[:] = np.array([[0.2, 0.3], [np.nan, 0.4]])
    reecrit = tmp_path / "reecrit" / chemin.name
    reecrit.parent.mkdir()
    brut.to_netcdf(reecrit, engine="netcdf4")
    jeu = noaa_goes.open_granule(reecrit)
    variable = next(n for n in jeu.data_vars if n not in ("DQF", "crs"))
    assert "standard_name" not in jeu[variable].attrs
    assert jeu[variable].attrs["units"] == "1"
    assert jeu[variable].attrs["x10_source_standard_name"].startswith("toa_lambertian")
    assert "X10-DIV-0028" in jeu[variable].attrs["comment"]


def test_chaque_hebergeur_se_liste_lui_meme(tmp_path: Path, gabarit: Path) -> None:
    """Relecture du 01/12/2026 : lire Azure ne doit pas dépendre d'AWS."""
    transport = FauxTransport(gabarit, en_panne=("aws",))
    noaa_goes.GoesAbiConnector(
        tmp_path / "sortie",
        noaa_goes.GoesAbiRequest(channel=13, day="2026-11-30", hour=12, origins=("azure",)),
        transport=transport,
    ).fetch()
    assert [u.split("/")[2] for u in transport.listes] == ["goeseuwest.blob.core.windows.net"]


def test_une_sortie_normalisee_n_est_pas_un_granule_brut(gabarit: Path) -> None:
    assert not noaa_goes.is_granule(gabarit.with_name(gabarit.stem + "__x10.nc"))


def test_les_coordonnees_sont_des_angles_et_le_drapeau_reste_entier(gabarit: Path) -> None:
    jeu = noaa_goes.open_granule(gabarit)
    assert jeu["x"].attrs["standard_name"] == "projection_x_angular_coordinate"
    assert jeu["x"].attrs["units"] == "rad"
    assert jeu["DQF"].dtype.kind == "i"


# --- Ce que devient chaque variable d'un granule ---------------------------------

#: Les variables relevées le 07/12/2026 sur un granule réel du canal 13, hors
#: celles que `_fichier_abi` écrit déjà.
VARIABLES_RELEVEES = (
    "y_image_bounds",
    "x_image_bounds",
    "nominal_satellite_subpoint_lat",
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


def _fichier_abi_complet(chemin: Path, *, en_plus: tuple[str, ...] = ()) -> Path:
    """Le granule synthétique, avec toutes les variables du fichier réel, et `en_plus`."""
    minimal = _fichier_abi(chemin.with_name("minimal.nc"))
    with xr.open_dataset(minimal) as brut:
        brut.load()
    for nom in (*VARIABLES_RELEVEES, *en_plus):
        brut[nom] = xr.DataArray(np.float32(1.0))
    debut, fin = (
        np.datetime64("2026-11-30T12:01:17", "ns"),
        np.datetime64("2026-11-30T12:03:56", "ns"),
    )
    brut["time_bounds"] = xr.DataArray(np.array([debut, fin]), dims=("number_of_time_bounds",))
    brut["t"].attrs["bounds"] = "time_bounds"
    epoque = {"units": "seconds since 2000-01-01 12:00:00", "dtype": "float64"}
    brut["t"].encoding.update(epoque)
    brut["time_bounds"].encoding.update(epoque)
    brut["band_wavelength"] = xr.DataArray(
        np.array([10.33], dtype="float32"), dims=("band",), attrs={"units": "um"}
    )
    brut["nominal_satellite_subpoint_lon"] = xr.DataArray(
        np.float32(-75.2), attrs={"units": "degrees_east"}
    )
    brut["CMI"].attrs["cell_methods"] = "t: point area: point"
    brut["DQF"].attrs["percent_good_pixel_qf"] = np.float32(0.9999997)
    brut.attrs.update({"orbital_slot": "GOES-East", "scene_id": "CONUS"})
    brut.attrs["time_coverage_start"] = "2026-11-30T12:01:17.7Z"
    brut.attrs["time_coverage_end"] = "2026-11-30T12:03:56.2Z"
    brut.to_netcdf(chemin, engine="netcdf4")
    return chemin


def test_la_fenetre_de_balayage_est_restituee_en_bornes_cf(tmp_path: Path) -> None:
    """CF §7.1 admet des bornes sur une coordonnée scalaire ; ACDD a la couverture."""
    jeu = noaa_goes.open_granule(_fichier_abi_complet(tmp_path / CLE.rsplit("/", 1)[-1]))
    assert jeu["time"].attrs["bounds"] == "time_bnds"
    assert jeu["time_bnds"].dims == ("bnds",)
    assert str(jeu["time_bnds"].values[0]).startswith("2026-11-30T12:01:17")
    assert str(jeu["time_bnds"].values[1]).startswith("2026-11-30T12:03:56")
    assert jeu.attrs["time_coverage_start"] == "2026-11-30T12:01:17.7Z"
    assert jeu.attrs["time_coverage_end"] == "2026-11-30T12:03:56.2Z"
    assert float(jeu["radiation_wavelength"]) == pytest.approx(10.33e-6)


def test_chaque_variable_d_un_granule_est_servie_ou_ecartee_par_une_regle(
    tmp_path: Path,
) -> None:
    """Le relevé du granule réel : rien ne reste sans destin, donc rien n'est perdu."""
    chemin = _fichier_abi_complet(tmp_path / CLE.rsplit("/", 1)[-1])
    entree, servi, ecarte = noaa_goes.account(chemin, noaa_goes.open_granule(chemin))
    assert entree - servi - {e.name for e in ecarte} == set()
    regles = {e.name: str(e.rule) for e in ecarte}
    assert regles["kappa0"] == "outside_served_quantities"
    assert regles["mean_brightness_temperature"] == "recomputable_statistic"
    assert regles["x_image_bounds"] == "recomputable_from_grid"
    assert {"CMI", "DQF", "t", "time_bounds", "band_wavelength"} <= servi


def test_une_variable_que_le_producteur_ajoute_reste_une_perte(tmp_path: Path) -> None:
    """Ni servie ni écartée : l'appelant la nomme, au lieu qu'elle disparaisse."""
    chemin = _fichier_abi_complet(tmp_path / CLE.rsplit("/", 1)[-1], en_plus=("new_variable",))
    entree, servi, ecarte = noaa_goes.account(chemin, noaa_goes.open_granule(chemin))
    assert entree - servi - {e.name for e in ecarte} == {"new_variable"}


def test_le_retrait_d_un_nom_standard_hors_tableau_est_nomme(tmp_path: Path) -> None:
    """X10-DIV-0028, au compte rendu comme dans le fichier."""
    chemin = _fichier_abi(tmp_path / CLE.rsplit("/", 1)[-1].replace("C13", "C02"))
    with xr.open_dataset(chemin) as brut:
        brut.load()
    brut["CMI"].attrs["standard_name"] = "toa_lambertian_equivalent_albedo"
    reecrit = tmp_path / "reecrit" / chemin.name
    reecrit.parent.mkdir()
    brut.to_netcdf(reecrit, engine="netcdf4")
    _, _, ecarte = noaa_goes.account(reecrit, noaa_goes.open_granule(reecrit))
    assert [(e.name, str(e.rule)) for e in ecarte] == [
        ("CMI:standard_name", "not_in_cf_standard_name_table")
    ]


def test_ce_que_ni_la_grille_ni_la_projection_ne_restituent_sort_en_attribut(
    tmp_path: Path,
) -> None:
    """Le point subsatellite nominal (-75,2°) n'est pas l'origine de projection (-75,0°)."""
    chemin = _fichier_abi_complet(tmp_path / CLE.rsplit("/", 1)[-1])
    jeu = noaa_goes.open_granule(chemin)
    assert jeu.attrs["x10_nominal_satellite_subpoint_lon"] == pytest.approx(-75.2)
    assert jeu.attrs["x10_nominal_satellite_subpoint_lon_units"] == "degrees_east"
    assert "x10_percent_uncorrectable_L0_errors" in jeu.attrs
    assert jeu.attrs["x10_platform_id"] == "G19"
    assert (jeu.attrs["x10_orbital_slot"], jeu.attrs["x10_scene_id"]) == ("GOES-East", "CONUS")
    assert jeu["C13"].attrs["x10_source_cell_methods"] == "t: point area: point"
    assert jeu["DQF"].attrs["percent_good_pixel_qf"] == pytest.approx(0.9999997)
    _, servi, ecarte = noaa_goes.account(chemin, jeu)
    assert "nominal_satellite_subpoint_lon" in servi
    assert "nominal_satellite_subpoint_lon" not in {e.name for e in ecarte}


def test_le_drapeau_de_qualite_garde_son_nom_standard_a_l_ecriture(tmp_path: Path) -> None:
    """Un drapeau n'a pas d'unité (CF §3.5) : ce n'est pas une raison de taire `status_flag`."""
    from x10_connectors.netcdf_cf import write_netcdf

    jeu = noaa_goes.open_granule(_fichier_abi_complet(tmp_path / CLE.rsplit("/", 1)[-1]))
    cible = write_netcdf(jeu, tmp_path / "sortie.nc", source_format="netCDF-4")
    with xr.open_dataset(cible) as relu:
        assert relu["DQF"].attrs["standard_name"] == "status_flag"
        assert "comment" not in relu["DQF"].attrs
