"""OGC API EDR, Coverages et Records servis par pygeoapi sur un NetCDF-CF X10."""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import numpy as np
import pytest
import xarray as xr
from conftest import _grille
from starlette.applications import Starlette
from starlette.routing import Mount
from starlette.testclient import TestClient

from x10_api import RECORDS_COLLECTION, Assembly, Service, assemble, collect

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
        {"red": (("y", "x"), np.zeros((2, 2), "float32"), {"grid_mapping": "crs", "units": "1"})},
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


def test_la_collection_servie_nomme_producteur_concedant_et_historique(
    serveur: tuple[TestClient, Assembly],
):
    """pygeoapi recopie la description telle quelle : c'est le seul canal OGC
    API des droits et de la provenance, et X10 en dépend."""
    client, _ = serveur
    description = client.get("/collections/2t-6h__00?f=json").json()["description"]
    assert "Producer: European Centre for Medium-Range Weather Forecasts (ECMWF)." in description
    assert "Licensor (rightsHolder): European Centre" in description
    assert "History: 2026-12-03 : retrieved ecmwf-ifs-opendata" in description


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


def test_bbox_est_respecte_sous_un_prefixe_de_montage(serveur: tuple[TestClient, Assembly]):
    """Monté, le chemin garde son préfixe : la réécriture ne doit pas être sautée."""
    _, assembly = serveur
    with TestClient(Starlette(routes=[Mount("/ogc", app=assembly.app)])) as client:
        rep = client.get("/ogc/collections/2t-6h__00/coverage?bbox=5.0,43.0,5.5,43.5&f=json")
    assert rep.status_code == 200
    assert rep.json()["domain"]["axes"]["x"]["num"] == 3


def test_un_bbox_non_reecrivable_rend_400_et_sa_cause(serveur: tuple[TestClient, Assembly]):
    client, _ = serveur
    rep = client.get("/collections/2t-6h__00/coverage?bbox=5,43,6,44&bbox-crs=EPSG:4326&f=json")
    assert rep.status_code == 400
    assert "bbox-crs" in rep.json()["description"]


def test_un_second_assemblage_dans_le_processus_leve(
    serveur: tuple[TestClient, Assembly], tmp_path: Path
):
    """Recharger pygeoapi ferait servir la seconde configuration par la première."""
    with pytest.raises(RuntimeError, match="one assembly per process"):
        assemble(SERVICE, [tmp_path], tmp_path / "w")


def test_deux_fichiers_au_meme_identifiant_l_un_est_ecarte(tmp_path: Path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    _grille(tmp_path / "a" / "g.nc")
    _grille(tmp_path / "b" / "g.nc")
    servies, refus = collect([tmp_path])
    assert [c.identifier for c in servies] == ["g"]
    [cause] = refus.values()
    assert "already taken" in cause


def test_la_collection_publie_ses_liens_coverage_et_edr(serveur: tuple[TestClient, Assembly]):
    """Un client Coverages ne retient une collection que par son lien `coverage`."""
    client, _ = serveur
    liens = client.get("/collections?f=json").json()["collections"][0]["links"]
    coverage = "http://www.opengis.net/def/rel/ogc/1.0/coverage"
    assert any(
        lien["rel"] == coverage and lien["type"] == "application/prs.coverage+json"
        for lien in liens
    )
    assert any(lien["rel"] == "data" and "/position" in lien["href"] for lien in liens)


def test_une_echeance_unique_en_z_rend_une_grille_a_deux_dimensions(
    serveur: tuple[TestClient, Assembly],
):
    """Une visionneuse exige une grille 2D : l'axe daté doit se réduire à une valeur."""
    client, _ = serveur
    rep = client.get(
        "/collections/2t-6h__00/coverage?bbox=5.0,43.0,5.5,43.5"
        "&datetime=2026-12-02T06:00:00Z&f=json"
    )
    assert rep.status_code == 200
    axes = rep.json()["domain"]["axes"]
    assert (axes["x"]["num"], axes["y"]["num"]) == (3, 3)
    assert len(axes["t"]["values"]) == 1


def test_le_titre_distingue_les_fichiers_d_une_meme_source(
    serveur: tuple[TestClient, Assembly],
):
    client, _ = serveur
    titre = client.get("/collections/2t-6h__00?f=json").json()["title"]
    assert titre == "ecmwf-ifs-opendata (2t-6h__00)"


def test_le_chemin_serve_sort_proprement_d_un_interpreteur_neuf(tmp_path: Path):
    """Décrire puis assembler, dans un processus vierge : il doit sortir en 0.

    Sous Linux, une ouverture qui réveille `eccodes` avant `pyproj` fait
    abandonner le processus à sa sortie. La suite ne le verrait pas, puisque
    `-p pyproj` y fixe l'ordre : seul un interpréteur neuf exerce l'ordre réel
    de `x10-api serve`.
    """
    _grille(tmp_path / "2t-6h__00.nc")
    script = """
import sys
from pathlib import Path
from x10_api import Service, assemble
racine = Path(sys.argv[1])
service = Service(
    title='X10', url='http://localhost:5000', contact='X10',
    metadata_license_name='CC-BY-4.0',
    metadata_license_url='https://creativecommons.org/licenses/by/4.0/',
)
assembly = assemble(service, [racine], racine / 'travail')
assert assembly.collections, assembly.refused
"""
    resultat = subprocess.run(
        [sys.executable, "-c", script, str(tmp_path)],
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert resultat.returncode == 0, resultat.stderr[-2000:]
