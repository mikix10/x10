"""Configuration pygeoapi engendrée : licence par collection, réglages correctifs."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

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
    assert [f["name"] for f in fournisseurs] == ["xarray-edr", "xarray"]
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
