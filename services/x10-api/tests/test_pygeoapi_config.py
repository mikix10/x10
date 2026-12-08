"""Configuration pygeoapi engendrée : licence par collection, réglages correctifs."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from conftest import _grille

from x10_api import CRS84, RECORDS_COLLECTION, Service, build, describe, write_records

SERVICE = Service(
    title="X10",
    url="http://localhost:5000",
    contact="X10 Team",
    metadata_license_name="CC-BY-4.0",
    metadata_license_url="https://creativecommons.org/licenses/by/4.0/",
)


def test_chaque_collection_porte_le_lien_de_sa_licence(grille: Path):
    c = describe(grille)
    ressource = build(SERVICE, [c])["resources"][c.identifier]
    assert {"rel": "license", "href": c.license_url, "title": "CC-BY-4.0", "type": "text/html"} in (
        ressource["links"]
    )


def test_les_reglages_correctifs_sont_poses_sur_les_deux_fournisseurs(grille: Path):
    c = describe(grille)
    fournisseurs = build(SERVICE, [c])["resources"][c.identifier]["providers"]
    assert [f["name"] for f in fournisseurs] == ["xarray", "xarray-edr"]
    assert fournisseurs[0]["default"] is True
    for f in fournisseurs:
        assert f["storage_crs"] == CRS84
        assert f["time_field"] == "valid_time"
        assert (f["x_field"], f["y_field"]) == ("longitude", "latitude")


def test_la_description_dit_la_grille_d_origine(grille: Path):
    c = describe(grille)
    description = build(SERVICE, [c])["resources"][c.identifier]["description"]
    assert "sphere of radius 6371229.0 m" in description
    assert "served as CRS84" in description


def test_aucun_fond_de_carte_tiers_par_defaut():
    assert build(SERVICE, [])["server"]["map"]["url"] == ""


def test_cors_n_est_ouvert_que_sur_demande():
    assert build(SERVICE, [])["server"]["cors"] is False


def test_deux_collections_au_meme_identifiant_sont_refusees(grille: Path):
    c = describe(grille)
    with pytest.raises(ValueError, match="Duplicate"):
        build(SERVICE, [c, c])


def test_le_catalogue_devient_une_collection_records(tmp_path: Path):
    base = write_records([{"id": "a", "type": "Feature"}], tmp_path / "r.json")
    assert json.loads(base.read_text(encoding="utf-8")) == {
        "_default": {"1": {"id": "a", "type": "Feature"}}
    }
    ressource = build(SERVICE, [], base)["resources"][RECORDS_COLLECTION]
    assert ressource["providers"][0]["name"] == "TinyDBCatalogue"


def test_une_licence_en_identifiant_est_dite_sans_lien(tmp_path: Path):
    c = describe(_grille(tmp_path / "g.nc", licence="LicenseRef-Copernicus-DEM"))
    ressource = build(SERVICE, [c])["resources"][c.identifier]
    assert ressource["links"] == []
    # Deux déclarations qui divergent sont dites toutes deux, pas tranchées.
    assert (
        "License: CC-BY-4.0; license attribute: LicenseRef-Copernicus-DEM."
        in (ressource["description"])
    )


def test_la_description_porte_licence_attribution_et_conditions(grille: Path):
    c = describe(grille)
    description = build(SERVICE, [c])["resources"][c.identifier]["description"]
    assert "License: CC-BY-4.0 (https://creativecommons.org/licenses/by/4.0/)." in description
    assert "Required attribution: This data is based on data and products of the ECMWF." in (
        description
    )
    assert "ECMWF Terms of Use" in description
    assert "Producer: European Centre for Medium-Range Weather Forecasts (ECMWF)." in description
    assert "Licensor (rightsHolder): European Centre" in description


def test_la_description_nomme_les_variables_non_servies(grille: Path):
    c = describe(grille)
    c.unitless = ("unknown",)
    assert (
        "Not served, no units: unknown."
        in build(SERVICE, [c])["resources"][c.identifier]["description"]
    )


def test_la_description_dit_le_reseau_servi(grille: Path):
    """L'adresse ne change pas d'un réseau à l'autre ; la description dit
    lequel elle sert."""
    c = describe(grille)
    description = build(SERVICE, [c])["resources"][c.identifier]["description"]
    assert "Forecast reference time: 2026-12-02T00:00:00Z." in description
