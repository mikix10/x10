"""OGC API EDR, Coverages et Records servis par pygeoapi sur un NetCDF-CF X10."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import numpy as np
import pytest
import xarray as xr
from conftest import _grille
from starlette.testclient import TestClient

from x10_api import RECORDS_COLLECTION, Assembly, Service, assemble

SERVICE = Service(
    title="X10",
    url="http://localhost:5000",
    contact="X10 Team",
    metadata_license_name="CC-BY-4.0",
    metadata_license_url="https://creativecommons.org/licenses/by/4.0/",
)
RECORD = {
    "id": "meteofrance-arome-0025",
    "type": "Feature",
    "geometry": None,
    "time": None,
    "properties": {"title": "AROME", "type": "dataset"},
    "links": [],
}


@pytest.fixture(scope="module")
def serveur(tmp_path_factory: pytest.TempPathFactory) -> Iterator[tuple[TestClient, Assembly]]:
    racine = tmp_path_factory.mktemp("sorties")
    _grille(racine / "2t-6h__00.nc")
    projetee = racine / "imagerie"
    projetee.mkdir()
    xr.Dataset(
        {"red": (("y", "x"), np.zeros((2, 2), "float32"), {"grid_mapping": "crs"})},
        coords={"x": ("x", [0.0, 10.0], {"units": "m"}), "y": ("y", [0.0, 10.0], {"units": "m"})},
    ).assign(crs=((), 0, {"grid_mapping_name": "transverse_mercator"})).to_netcdf(
        projetee / "s2.nc"
    )
    assembly = assemble(SERVICE, [racine], tmp_path_factory.mktemp("travail"), [RECORD])
    with TestClient(assembly.app) as client:
        yield client, assembly


def test_le_fichier_projete_est_ecarte_avec_sa_cause(serveur: tuple[TestClient, Assembly]):
    _, assembly = serveur
    [(chemin, cause)] = assembly.refused.items()
    assert chemin.name == "s2.nc"
    assert "transverse_mercator" in cause


def test_la_collection_annonce_sa_licence(serveur: tuple[TestClient, Assembly]):
    client, _ = serveur
    liens = client.get("/collections/2t-6h__00?f=json").json()["links"]
    assert any(
        lien["rel"] == "license" and lien["href"] == "https://creativecommons.org/licenses/by/4.0/"
        for lien in liens
    )


def test_edr_position_rend_la_valeur_du_noeud_le_plus_proche(
    serveur: tuple[TestClient, Assembly], tmp_path: Path
):
    client, _ = serveur
    rep = client.get(
        "/collections/2t-6h__00/position?coords=POINT(5.37 43.30)&parameter-name=t2m&f=json"
    )
    assert rep.status_code == 200
    couverture = rep.json()
    attendu = xr.open_dataset(_grille(tmp_path / "ref.nc")).t2m.sel(
        latitude=43.30, longitude=5.37, method="nearest"
    )
    assert couverture["domain"]["axes"]["x"]["values"] == [float(attendu.longitude)]
    assert couverture["domain"]["axes"]["y"]["values"] == [float(attendu.latitude)]
    valeurs = couverture["ranges"]["t2m"]["values"]
    assert valeurs == pytest.approx(attendu.values.ravel().tolist())


def test_coverages_respecte_bbox(serveur: tuple[TestClient, Assembly]):
    """Sans la réécriture, pygeoapi 0.24 renvoie la grille entière (21 sur 13)."""
    client, _ = serveur
    rep = client.get("/collections/2t-6h__00/coverage?bbox=5.0,43.0,5.5,43.5&f=json")
    assert rep.status_code == 200
    axes = rep.json()["domain"]["axes"]
    assert axes["x"]["num"] == 3
    assert axes["y"]["num"] == 3


def test_records_sert_le_catalogue(serveur: tuple[TestClient, Assembly]):
    client, _ = serveur
    rep = client.get(f"/collections/{RECORDS_COLLECTION}/items/meteofrance-arome-0025?f=json")
    assert rep.status_code == 200
    assert rep.json()["id"] == "meteofrance-arome-0025"
