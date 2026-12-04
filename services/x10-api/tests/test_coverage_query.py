"""Requêtes OGC API Coverages réécrites : emprise et temps, et seulement quand c'est sûr."""

from __future__ import annotations

from urllib.parse import parse_qs

import pytest
from starlette.testclient import TestClient

from x10_api import Axes, CoverageQuery, CoverageQueryRefused, rewrite_query

AXES = Axes("latitude", "longitude", "valid_time")


def _q(query: str, axes: Axes = AXES) -> dict[str, list[str]]:
    return parse_qs(rewrite_query(query, axes))


def test_bbox_devient_un_subset_sur_les_deux_axes():
    q = _q("bbox=5.0,43.0,5.8,43.6&f=json")
    assert "bbox" not in q
    assert q["subset"] == ["latitude(43.0:43.6),longitude(5.0:5.8)"]
    assert q["f"] == ["json"]


def test_un_instant_devient_un_intervalle_degenere_sans_fuseau():
    """pygeoapi lève sur une valeur unique, et sur un `Z` face à un axe sans fuseau."""
    q = _q('subset=valid_time("2026-12-03T15:00:00Z")&bbox=5,43,6,44')
    assert q["subset"] == [
        'valid_time("2026-12-03T15:00:00":"2026-12-03T15:00:00"),'
        "latitude(43.0:44.0),longitude(5.0:6.0)"
    ]


def test_datetime_devient_un_subset_sur_l_axe_date():
    q = _q("datetime=2026-12-03T15:00:00Z/2026-12-03T18:00:00Z")
    assert "datetime" not in q
    assert q["subset"] == ['valid_time("2026-12-03T15:00:00":"2026-12-03T18:00:00")']


def test_un_z_minuscule_et_un_plus_non_encode_valent_utc():
    """RFC 3339 admet `z` ; un `+` non encodé arrive en espace."""
    for valeur in ("2026-12-03T15:00:00z", "2026-12-03T15:00:00 00:00"):
        q = _q(f'subset=valid_time("{valeur}")')
        assert q["subset"] == ['valid_time("2026-12-03T15:00:00":"2026-12-03T15:00:00")']


def test_datetime_sans_axe_date_est_refuse():
    """Transmis, il ferait lever pygeoapi en 500."""
    with pytest.raises(CoverageQueryRefused, match="no time axis"):
        rewrite_query("datetime=2026-12-03T15:00:00Z", Axes("latitude", "longitude"))


def test_un_refus_porte_l_en_tete_cors_quand_il_est_ouvert():
    """Sans lui, une visionneuse d'une autre origine ne voit qu'une erreur réseau."""

    async def application(scope, receive, send):  # type: ignore[no-untyped-def]
        raise AssertionError("une requête refusée ne doit pas atteindre le serveur")

    for cors, attendu in ((True, "*"), (False, None)):
        client = TestClient(CoverageQuery(application, {"c": AXES}, cors=cors))
        rep = client.get("/collections/c/coverage?bbox=5,43,6&f=json")
        assert rep.status_code == 400
        assert rep.headers.get("access-control-allow-origin") == attendu


@pytest.mark.parametrize(
    ("query", "cause"),
    [
        ("bbox=600000,4790000,700000,4800000&bbox-crs=EPSG:32631", "bbox-crs"),
        ("bbox=5,43,6", "four numbers"),
        ("bbox=a,b,c,d", "four numbers"),
        ("bbox=5,43,0,6,44,10", "four numbers"),
        ("bbox=5,43.5,5.5,43", "south is greater"),
        ("bbox=170,40,-170,50", "antimeridian"),
        ("bbox=5,43,6,44&bbox=1,2,3,4", "more than once"),
        ('subset=valid_time("2026-12-03T15:00:00%2B02:00")', "not in UTC"),
        ("subset=valid_time(2026-12-03T15:00:00)", "quote"),
        ("datetime=2026-12-03T15:00:00Z/..", "closed interval"),
        ('datetime=2026-12-03T15:00:00Z&subset=valid_time("2026-12-03T15:00:00")', "either"),
        # pygeoapi remplacerait en silence le subset d'un seul axe par l'emprise.
        ("bbox=5,43,6,44&subset=latitude(44.5:45)", "either as bbox"),
        ("bbox=5,43,6,44&subset=latitude(43:44),longitude(5:6)", "either as bbox"),
        ("bbox=5,43,6,44&subset=garbage", "not understood"),
        ("bbox=nan,43,6,44", "four numbers"),
        ("datetime=2026-12-03T18:00:00Z/2026-12-03T15:00:00Z", "starts after"),
    ],
)
def test_ce_qui_ne_se_reecrit_pas_est_refuse_en_le_nommant(query: str, cause: str):
    """Le transmettre laisserait pygeoapi l'ignorer, ou lever en 500."""
    with pytest.raises(CoverageQueryRefused, match=cause):
        rewrite_query(query, AXES)


def test_sans_parametre_a_corriger_la_requete_est_intacte():
    assert rewrite_query("f=json", AXES) == "f=json"


@pytest.mark.parametrize(
    "query",
    [
        # La requête exacte du pilote OGCAPI de GDAL, mesurée le 04/12/2026.
        "subset=Lon(-180.125:-116.125),Lat(26.125:90.125)&scaleSize=Lon(256),Lat(256)",
        "scale-size=longitude(256),latitude(256)",
        "scaleFactor=2",
        "scale-axes=longitude(2)",
        "subset-crs=EPSG:4326",
        "crs=EPSG:4326",
        "BBOX=5,43,6,44",
        "f=json&inconnu=1",
    ],
)
def test_un_parametre_que_pygeoapi_ignorerait_est_refuse(query: str):
    """Ignoré, il rendrait la grille entière avec un statut 200 (C1)."""
    with pytest.raises(CoverageQueryRefused, match="not supported by this server"):
        rewrite_query(query, AXES)


def test_les_parametres_de_geolibre_restent_admis():
    """GeoLibre n'envoie que f, bbox et datetime (relevé réseau du 03/12/2026)."""
    query = "f=json&bbox=5,43,6,44&datetime=2026-12-03T15:00:00Z&properties=u10&lang=fr"
    assert _q(query)["f"] == ["json"]
