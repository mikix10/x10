"""NetCDF-CF de sortie X10, décrit comme collection : axes, licence, refus nommés."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from conftest import _grille

from x10_api import UnservableFile, describe


def test_l_axe_temporel_est_la_dimension_datee_et_non_time(grille: Path):
    """`time` est l'heure du réseau, scalaire ; la découpe porte sur `valid_time`."""
    c = describe(grille)
    assert c.time == "valid_time"
    assert (c.latitude, c.longitude) == ("latitude", "longitude")
    assert c.variables == ("t2m",)


def test_la_licence_vient_du_fichier(grille: Path):
    c = describe(grille)
    assert c.license_url == "https://creativecommons.org/licenses/by/4.0/"
    assert c.license_id == "CC-BY-4.0"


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


def test_un_fichier_aux_droits_non_instruits_n_est_pas_expose(sans_droits: Path):
    """La licence seule ne porte pas les mentions qu'elle impose : la servir
    sans elles enfreindrait la licence, sans que rien ne le signale."""
    with pytest.raises(UnservableFile, match=r"rights not instructed \(no x10_license_id"):
        describe(sans_droits)


def test_une_sortie_ecrite_avant_contributor_est_refusee_en_le_disant(tmp_path: Path):
    """Une sortie antérieure au 07/12/2026 a des droits instruits, le
    concédant écrit en `creator_name` : la dire « non instruite » serait faux."""
    import xarray as xr

    from x10_api.cog import UnconvertibleFile, convert

    chemin = _grille(tmp_path / "ancienne.nc")
    with xr.open_dataset(chemin) as ds:
        jeu = ds.load()
    del jeu.attrs["contributor_name"], jeu.attrs["contributor_role"]
    chemin.unlink()
    jeu.to_netcdf(chemin)
    with pytest.raises(UnservableFile, match="written before contributor_name"):
        describe(chemin)
    with pytest.raises(UnconvertibleFile, match="written before contributor_name"):
        convert(chemin, tmp_path / "files")


def test_une_sortie_ecrite_sans_droits_est_refusee_par_chaque_canal(tmp_path: Path):
    """De bout en bout : le rédacteur, sans `Rights`, n'écrit que la licence ;
    ni la collection ni le COG ne l'exposent."""
    from datetime import UTC, datetime

    import xarray as xr

    from x10_api.cog import UnconvertibleFile, convert
    from x10_connectors.netcdf_cf import write_netcdf
    from x10_models import Retrieval

    with xr.open_dataset(_grille(tmp_path / "g.nc")) as ds:
        jeu = ds.load()
    lignage = Retrieval(
        retrieved_at=datetime(2026, 12, 7, tzinfo=UTC),
        dataset="essai",
        origin="essai",
        agent="x10-connectors 0.1.0",
        license="CC-BY-4.0",
    )
    ecrit = write_netcdf(jeu, tmp_path / "sortie" / "g.nc", retrieval=lignage)
    with pytest.raises(UnservableFile, match="rights not instructed"):
        describe(ecrit)
    with pytest.raises(UnconvertibleFile, match="rights not instructed"):
        convert(ecrit, tmp_path / "files")


def test_l_identifiant_ne_garde_que_des_caracteres_d_url(tmp_path: Path, grille: Path):
    cible = tmp_path / "arome__0025__SP1 (copie).nc"
    grille.rename(cible)
    assert describe(cible).identifier == "arome__0025__SP1-copie"


def test_une_licence_en_identifiant_ne_devient_pas_un_lien(tmp_path: Path):
    """Un `LicenseRef-` n'a pas de page canonique : aucune URL n'est supposée."""
    c = describe(_grille(tmp_path / "g.nc", licence="LicenseRef-Copernicus-Sentinel-Data"))
    assert c.license == "LicenseRef-Copernicus-Sentinel-Data"
    assert c.license_url is None


def test_les_conditions_de_la_licence_voyagent_avec_elle(grille: Path):
    c = describe(grille)
    assert c.attribution == "This data is based on data and products of the ECMWF."
    assert c.licensor is not None and "ECMWF" in c.licensor
    assert "ECMWF Terms of Use" in c.terms["x10_additional_terms"]


def test_une_grille_en_0_360_est_refusee(tmp_path: Path):
    """Sous CRS84, une emprise qui franchit le méridien d'origine serait coupée en deux."""
    with pytest.raises(UnservableFile, match=r"0\.\.360"):
        describe(_grille(tmp_path / "g.nc", lon=np.arange(0.0, 360.0, 30.0)))


def test_les_orthographes_cf_de_l_unite_sont_admises(tmp_path: Path):
    c = describe(_grille(tmp_path / "g.nc", unite_longitude="degree_east"))
    assert c.longitude == "longitude"


def test_un_nom_sans_caractere_utile_est_refuse(tmp_path: Path):
    with pytest.raises(UnservableFile, match="no usable identifier"):
        describe(_grille(tmp_path / "((( ))).nc"))


def test_un_temps_scalaire_sans_axe_date_est_refuse(tmp_path: Path, grille: Path):
    """pygeoapi le prendrait pour l'axe daté et lèverait au démarrage du serveur."""
    import xarray as xr

    with xr.open_dataset(grille) as ds:
        ds.isel(valid_time=0, drop=True).to_netcdf(tmp_path / "un-pas.nc")
    with pytest.raises(UnservableFile, match="scalar `time`"):
        describe(tmp_path / "un-pas.nc")


def test_une_variable_sans_unites_est_ecartee_en_le_disant(tmp_path: Path, grille: Path):
    """pygeoapi l'écarterait en silence, et la collection paraîtrait servie."""
    import xarray as xr

    with xr.open_dataset(grille) as ds:
        ds["unknown"] = ds["t2m"].copy()
        del ds["unknown"].attrs["units"]
        ds.to_netcdf(tmp_path / "mixte.nc")
    c = describe(tmp_path / "mixte.nc")
    assert c.variables == ("t2m",)
    assert c.unitless == ("unknown",)


def test_un_fichier_sans_variable_a_unites_est_refuse(tmp_path: Path, grille: Path):
    import xarray as xr

    with xr.open_dataset(grille) as ds:
        del ds["t2m"].attrs["units"]
        ds.to_netcdf(tmp_path / "vide.nc")
    with pytest.raises(UnservableFile, match="no variable declares units"):
        describe(tmp_path / "vide.nc")


def test_l_etendue_temporelle_ignore_un_pas_sans_date(tmp_path: Path):
    """`NaT` en texte deviendrait une borne illisible de `*` ou de `..`."""
    import xarray as xr

    chemin = _grille(tmp_path / "g.nc")
    with xr.open_dataset(chemin) as ds:
        temps = ds.valid_time.values.copy()
        ds = ds.load()
    temps[-1] = np.datetime64("NaT")
    ds.assign_coords(valid_time=("valid_time", temps, ds.valid_time.attrs)).to_netcdf(
        tmp_path / "nat.nc"
    )
    assert describe(tmp_path / "nat.nc").time_extent == (
        "2026-12-02T00:00:00",
        "2026-12-02T06:00:00",
    )
    assert describe(chemin).time_extent == ("2026-12-02T00:00:00", "2026-12-02T12:00:00")


def test_le_reseau_de_prevision_vient_du_fichier(grille: Path):
    """Une adresse stable sert le dernier réseau : la description dit lequel."""
    assert describe(grille).reference_time == "2026-12-02T00:00:00Z"


def test_sans_reseau_aucun_n_est_affirme(tmp_path: Path, grille: Path):
    import xarray as xr

    with xr.open_dataset(grille) as ds:
        sans = ds.drop_vars("time").load()
    sans.to_netcdf(tmp_path / "sans.nc")
    assert describe(tmp_path / "sans.nc").reference_time is None
