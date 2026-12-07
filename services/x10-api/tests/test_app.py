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


# Grammaire des requêtes, de bout en bout : chaque ligne de la table fermée,
# servie par pygeoapi 0.24. La grille a trois pas : 00, 06 et 12 UTC.
JOUR = "2026-12-02"
POSITION = "/collections/2t-6h__00/position?coords=POINT(5 43)&f=json"
CUBE = "/collections/2t-6h__00/cube?bbox=4,42,6,44&f=json"
COUVERTURE = "/collections/2t-6h__00/coverage?bbox=5.0,43.0,5.5,43.5&f=json"


def _pas(client: TestClient, url: str) -> list[str]:
    rep = client.get(url)
    assert rep.status_code == 200, (url, rep.status_code, rep.text[:200])
    return [v[11:16] for v in rep.json()["domain"]["axes"]["t"]["values"]]


@pytest.mark.parametrize(
    ("datetime", "pas"),
    [
        (f"{JOUR}T06:00:00Z", ["06:00"]),
        # D1 : l'heure sans secondes est lue `:00`, comme dans les exemples d'EDR.
        (f"{JOUR}T06:00Z", ["06:00"]),
        (f"{JOUR}T00:00:00Z/{JOUR}T06:00:00Z", ["00:00", "06:00"]),
        (f"{JOUR}T06:00:00Z/..", ["06:00", "12:00"]),
        (f"../{JOUR}T06:00:00Z", ["00:00", "06:00"]),
        # Une borne vide vaut `..` (Common, permission 7 ; brouillon Coverages).
        (f"{JOUR}T06:00:00Z/", ["06:00", "12:00"]),
        # `-00:00` est de l'UTC (RFC 3339 §4.3) ; `+00:00` aussi.
        (f"{JOUR}T06:00:00-00:00", ["06:00"]),
        (f"{JOUR}T06:00:00%2B00:00", ["06:00"]),
    ],
)
def test_edr_datetime_sert_l_instant_et_les_intervalles(
    serveur: tuple[TestClient, Assembly], datetime: str, pas: list[str]
):
    """EDR 1.1 A.5.9 : un instant, ou un intervalle fermé ou ouvert par `..`."""
    client, _ = serveur
    assert _pas(client, f"{POSITION}&datetime={datetime}") == pas
    assert _pas(client, f"{CUBE}&datetime={datetime}") == pas


def test_edr_position_a_un_instant_rend_le_pas_et_non_204(
    serveur: tuple[TestClient, Assembly],
):
    """pygeoapi comparait l'instant à la seule date des pas : 204 sur un pas existant."""
    client, _ = serveur
    assert _pas(client, f"{POSITION}&datetime={JOUR}T12:00:00Z") == ["12:00"]


@pytest.mark.parametrize(
    ("datetime", "cause"),
    [
        ("foo", "not a date-time"),
        ("a/", "not a date-time"),
        # Une date seule : `position` la lisait comme la journée, `cube` comme minuit.
        (JOUR, "no time of day"),
        (f"{JOUR}T00:00:00Z,{JOUR}T06:00:00Z", "lists are not supported"),
        ("../..", "open at both ends"),
        (f"{JOUR}T06:00:00%2B02:00", "not in UTC"),
        # RFC 3339 exige un décalage : une heure sans lui n'est pas lue UTC.
        (f"{JOUR}T06:00:00", "no UTC offset"),
    ],
)
def test_edr_datetime_hors_grammaire_rend_400_et_sa_cause(
    serveur: tuple[TestClient, Assembly], datetime: str, cause: str
):
    """pygeoapi rendait 500 sur `foo`, `a/` et une liste, 200 sur une date seule."""
    client, _ = serveur
    for url in (POSITION, CUBE):
        rep = client.get(f"{url}&datetime={datetime}")
        assert rep.status_code == 400, url
        assert cause in rep.json()["description"]


@pytest.mark.parametrize(
    "datetime", ["2027-01-01T00:00:00Z/..", "../2026-01-01T00:00:00Z", "2027-01-01T00:00:00Z"]
)
def test_edr_hors_du_domaine_rend_204_et_jamais_le_pas_extreme(
    serveur: tuple[TestClient, Assembly], datetime: str
):
    """pygeoapi bornait `..` par l'axe, puis remettait l'intervalle à l'endroit."""
    client, _ = serveur
    assert client.get(f"{POSITION}&datetime={datetime}").status_code == 204


@pytest.mark.parametrize(
    ("subset", "pas"),
    [
        # Une valeur unique est l'instant exact, composantes omises à zéro.
        (f'valid_time("{JOUR}")', ["00:00"]),
        (f'valid_time("{JOUR}T06:00Z")', ["06:00"]),
        # Dans un intervalle, la fin s'étend à sa plus petite composante.
        (f'valid_time("{JOUR}":"{JOUR}")', ["00:00", "06:00", "12:00"]),
        (f'valid_time("{JOUR}T06:00:00Z":"{JOUR}T06:00:00Z")', ["06:00"]),
    ],
)
def test_coverages_une_valeur_est_un_instant_et_un_intervalle_s_etend(
    serveur: tuple[TestClient, Assembly], subset: str, pas: list[str]
):
    """Brouillon Coverages 1.0.0rc4, /req/subsetting-temporal/subset."""
    client, _ = serveur
    assert _pas(client, f"{COUVERTURE}&subset={subset}") == pas


@pytest.mark.parametrize(
    ("requete", "pas"),
    [
        (f'subset=valid_time("{JOUR}T06:00:00Z":*)', ["06:00", "12:00"]),
        (f'subset=valid_time(*:"{JOUR}T06:00:00Z")', ["00:00", "06:00"]),
        ("subset=valid_time(*:*)", ["00:00", "06:00", "12:00"]),
        # `*` seul vaut le dernier pas (/req/subsetting-general/wildcard-limits).
        ("subset=valid_time(*)", ["12:00"]),
        (f"datetime={JOUR}T06:00:00Z/..", ["06:00", "12:00"]),
        (f"datetime=../{JOUR}T06:00:00Z", ["00:00", "06:00"]),
        (f"datetime={JOUR}T06:00:00Z/", ["06:00", "12:00"]),
    ],
)
def test_coverages_l_etoile_et_le_datetime_ouvert_valent_la_borne_de_l_axe(
    serveur: tuple[TestClient, Assembly], requete: str, pas: list[str]
):
    """`*` gardait la seule borne citée : un pas au lieu de deux (B1)."""
    client, _ = serveur
    assert _pas(client, f"{COUVERTURE}&{requete}") == pas


def test_coverages_l_alias_time_designe_l_axe_date(serveur: tuple[TestClient, Assembly]):
    """Brouillon Coverages : `time` exigé quand la collection publie une étendue temporelle."""
    client, _ = serveur
    assert _pas(client, f'{COUVERTURE}&subset=time("{JOUR}T06:00:00Z")') == ["06:00"]


def test_coverages_des_subset_repetes_se_fusionnent(serveur: tuple[TestClient, Assembly]):
    client, _ = serveur
    rep = client.get(
        "/collections/2t-6h__00/coverage?subset=latitude(43:44)"
        f'&subset=longitude(5:6)&subset=valid_time("{JOUR}T06:00:00Z")&f=json'
    )
    assert rep.status_code == 200
    axes = rep.json()["domain"]["axes"]
    assert (axes["x"]["num"], axes["y"]["num"], len(axes["t"]["values"])) == (5, 5, 1)


@pytest.mark.parametrize(
    "requete",
    [
        f'subset=valid_time("{JOUR}T06:00:00Z")&subset=valid_time("{JOUR}T12:00:00Z")',
        f'subset=valid_time("{JOUR}T06:00:00Z"),time("{JOUR}T12:00:00Z")',
        "subset=latitude(43:44)&subset=latitude(42:43)",
    ],
)
def test_un_meme_axe_donne_deux_fois_rend_400(serveur: tuple[TestClient, Assembly], requete: str):
    """La dernière valeur l'emportait en silence."""
    client, _ = serveur
    rep = client.get(f"/collections/2t-6h__00/coverage?{requete}&f=json")
    assert rep.status_code == 400
    assert "more than once" in rep.json()["description"]


@pytest.mark.parametrize(
    ("url", "cause"),
    [
        (f"{POSITION}&datetime={JOUR}T12:00:00Z/{JOUR}T06:00:00Z", "after it ends"),
        # Moins d'une minute : sous EDR, chaque borne est l'instant qu'elle nomme.
        (f"{POSITION}&datetime={JOUR}T06:00:30Z/{JOUR}T06:00Z", "after it ends"),
        ("/collections/2t-6h__00/cube?bbox=4,44,6,42&f=json", "south is greater"),
        (
            f'{COUVERTURE}&subset=valid_time("{JOUR}T12:00:00Z":"{JOUR}T06:00:00Z")',
            "after it ends",
        ),
        (f"{COUVERTURE}&datetime={JOUR}T12:00:00Z/{JOUR}T06:00:00Z", "after it ends"),
        ("/collections/2t-6h__00/coverage?subset=latitude(44:43)&f=json", "after it ends"),
        ("/collections/2t-6h__00/coverage?bbox=5,43.5,5.5,43&f=json", "south is greater"),
    ],
)
def test_un_intervalle_inverse_rend_400_partout(
    serveur: tuple[TestClient, Assembly], url: str, cause: str
):
    """Une règle (C4) : EDR le remettait à l'endroit en silence, Coverages rendait 204."""
    client, _ = serveur
    rep = client.get(url)
    assert rep.status_code == 400
    assert cause in rep.json()["description"]


@pytest.mark.parametrize(
    "url",
    [
        f"{POSITION}&datetime={JOUR}T06:00:00Z&datetime={JOUR}T12:00:00Z",
        f"{POSITION}&parameter-name=t2m&parameter-name=t2m",
        f"{COUVERTURE}&datetime={JOUR}T06:00:00Z&datetime={JOUR}T12:00:00Z",
        f"{COUVERTURE}&properties=t2m&properties=t2m",
    ],
)
def test_un_parametre_repete_rend_400(serveur: tuple[TestClient, Assembly], url: str):
    """pygeoapi n'en gardait que la dernière valeur : 200 ou 204 selon l'ordre."""
    client, _ = serveur
    rep = client.get(url)
    assert rep.status_code == 400
    assert "more than once" in rep.json()["description"]


@pytest.mark.parametrize(
    "chemin",
    [
        "/collections/2t-6h__00/instances",
        "/collections/2t-6h__00/instances/zzz?f=json",
        "/collections/2t-6h__00/instances/zzz/cube?bbox=4,42,6,44&f=json",
        "/collections/2t-6h__00/instances/zzz/position?coords=POINT(5 43)&foo=bar",
    ],
)
def test_les_instances_rendent_404_nomme(serveur: tuple[TestClient, Assembly], chemin: str):
    """EDR 1.1 §9.2 : la ressource n'existe pas. pygeoapi servait sous tout identifiant."""
    client, assembly = serveur
    rep = client.get(chemin)
    assert rep.status_code == 404
    assert "Instances" in rep.json()["description"]
    with TestClient(Starlette(routes=[Mount("/ogc", app=assembly.app)])) as monte:
        rep = monte.get(f"/ogc{chemin}")
        assert rep.status_code == 404
        assert "Instances" in rep.json()["description"]


@pytest.mark.parametrize(
    "requete", ["subset=latitude(43:44)", "bbox=5.0,43.0,5.5,43.5", "properties=t2m"]
)
def test_netcdf_avec_une_selection_est_servi_sur_tout_systeme(
    serveur: tuple[TestClient, Assembly], requete: str, tmp_path: Path
):
    """pygeoapi rouvrait par son nom un fichier temporaire ouvert : 500 sous Windows."""
    client, _ = serveur
    rep = client.get(f"/collections/2t-6h__00/coverage?{requete}&f=netcdf")
    assert rep.status_code == 200
    (tmp_path / "rendu.nc").write_bytes(rep.content)
    with xr.open_dataset(tmp_path / "rendu.nc") as ds:
        assert ds.t2m.dtype == np.float32
        assert ds.sizes["valid_time"] == 3


@pytest.mark.parametrize(
    ("url", "statut"),
    [
        # Une emprise sans nœud : pygeoapi levait sur la première coordonnée.
        ("/collections/2t-6h__00/cube?bbox=50,10,51,11&f=json", 204),
        # Une valeur spatiale unique : pygeoapi levait sur la borne manquante.
        ("/collections/2t-6h__00/coverage?subset=latitude(43)&f=json", 200),
        ("/collections/2t-6h__00/coverage?subset=latitude(43.1)&f=json", 204),
        # Un seul nœud sur chaque axe : pygeoapi levait sur `float()` d'un tableau.
        ("/collections/2t-6h__00/coverage?bbox=5,43,5,43&f=json", 200),
        ("/collections/2t-6h__00/cube?bbox=5,43,5,43&f=json", 200),
        ("/collections/2t-6h__00/coverage?subset=latitude(43:43),longitude(5:5)&f=json", 200),
        # Un nom inconnu parmi d'autres : pygeoapi rendait 204.
        (f"{POSITION}&parameter-name=t2m,foo", 400),
    ],
)
def test_une_entree_du_client_ne_rend_jamais_500(
    serveur: tuple[TestClient, Assembly], url: str, statut: int
):
    """204 est réservé à l'intersection vide ; le reste est servi ou refusé."""
    client, _ = serveur
    assert client.get(url).status_code == statut


def test_un_seul_noeud_rend_la_valeur_du_fichier(
    serveur: tuple[TestClient, Assembly], tmp_path: Path
):
    client, _ = serveur
    attendu = xr.open_dataset(_grille(tmp_path / "ref.nc")).t2m.sel(latitude=43.0, longitude=5.0)
    for url in (
        "/collections/2t-6h__00/coverage?bbox=5,43,5,43&f=json",
        "/collections/2t-6h__00/cube?bbox=5,43,5,43&f=json",
    ):
        couverture = client.get(url).json()
        assert couverture["domain"]["axes"]["x"]["values"] == [5.0]
        assert couverture["domain"]["axes"]["y"]["values"] == [43.0]
        valeurs = couverture["ranges"]["t2m"]["values"]
        assert valeurs == pytest.approx(attendu.values.ravel().tolist())


@pytest.mark.parametrize(
    ("subset", "cause"),
    [
        # Sous `subset`, une borne ouverte s'écrit `*`.
        (f'valid_time("{JOUR}T06:00:00Z":)', "empty bound"),
        (f'valid_time(:"{JOUR}T06:00:00Z")', "empty bound"),
        ("latitude(43:44)longitude(5:6)", "not understood"),
        ("latitude(43:44),,longitude(5:6)", "not understood"),
        ("latitude(43:44),", "not understood"),
        (f'TIME("{JOUR}T06:00:00Z")', "case-sensitive: time"),
        ("LATITUDE(43:44)", "case-sensitive: latitude"),
    ],
)
def test_coverages_subset_hors_grammaire_rend_400_et_sa_cause(
    serveur: tuple[TestClient, Assembly], subset: str, cause: str
):
    """Une borne vide était lue comme un instant ; une partie sans virgule, passée."""
    client, _ = serveur
    rep = client.get(f"/collections/2t-6h__00/coverage?subset={subset}&f=json")
    assert rep.status_code == 400
    assert cause in rep.json()["description"]


def test_la_configuration_charge_les_fournisseurs_derives(serveur: tuple[TestClient, Assembly]):
    """Sans eux, le défaut NetCDF ne se voit que sous Windows : le test le départage partout."""
    import json

    from pygeoapi.plugin import load_plugin

    from x10_api.provider import XarrayCoverageProvider, XarrayEDRProvider

    _, assembly = serveur
    ressource = json.loads(assembly.config.read_text(encoding="utf-8"))["resources"]["2t-6h__00"]
    noms = [f["name"] for f in ressource["providers"]]
    assert noms == ["x10_api.provider.XarrayCoverageProvider", "x10_api.provider.XarrayEDRProvider"]
    charges = [load_plugin("provider", f) for f in ressource["providers"]]
    assert isinstance(charges[0], XarrayCoverageProvider)
    assert isinstance(charges[1], XarrayEDRProvider)
