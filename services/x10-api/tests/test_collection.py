"""NetCDF-CF de sortie X10, décrit comme collection : axes, licence, refus nommés."""

from __future__ import annotations

from pathlib import Path

import pytest

from x10_api import UnservableFile, describe


def test_l_axe_temporel_est_la_dimension_datee_et_non_time(grille: Path):
    """`time` est l'heure du réseau, scalaire ; la découpe porte sur `valid_time`."""
    c = describe(grille)
    assert c.time == "valid_time"
    assert (c.latitude, c.longitude) == ("latitude", "longitude")
    assert c.variables == ("t2m",)


def test_la_licence_et_l_attribution_viennent_du_fichier(grille: Path):
    c = describe(grille)
    assert c.license_url == "https://creativecommons.org/licenses/by/4.0/"
    assert c.license_id == "CC-BY-4.0"
    assert c.attribution is not None and "ECMWF" in c.attribution


def test_l_emprise_suit_les_axes_meme_decroissants(grille: Path):
    assert describe(grille).bbox == (3.0, 42.0, 8.0, 45.0)


def test_la_sphere_d_origine_reste_lisible(grille: Path):
    """Le serveur annonce CRS84 ; la définition du fichier est gardée à côté."""
    native = describe(grille).native_crs
    assert native["grid_mapping_name"] == "latitude_longitude"
    assert native["earth_radius"] == "6371229.0"


def test_une_grille_projetee_est_refusee_en_le_disant(projetee: Path):
    with pytest.raises(UnservableFile, match="transverse_mercator"):
        describe(projetee)


def test_un_fichier_sans_licence_n_est_pas_expose(sans_licence: Path):
    with pytest.raises(UnservableFile, match="no license"):
        describe(sans_licence)


def test_l_identifiant_ne_garde_que_des_caracteres_d_url(tmp_path: Path, grille: Path):
    cible = tmp_path / "arome__0025__SP1 (copie).nc"
    grille.rename(cible)
    assert describe(cible).identifier == "arome__0025__SP1-copie"
