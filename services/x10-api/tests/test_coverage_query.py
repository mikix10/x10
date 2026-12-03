"""Requêtes OGC API Coverages réécrites : emprise et temps, et seulement quand c'est sûr."""

from __future__ import annotations

from urllib.parse import parse_qs

import pytest

from x10_api import Axes, CoverageQueryRefused, rewrite_query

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


def test_rien_n_est_reecrit_si_un_subset_vise_deja_les_axes_et_rien_d_autre_a_corriger():
    query = "bbox=5,43,6,44&subset=latitude(43:44)"
    assert rewrite_query(query, AXES) == query


def test_sans_axe_date_datetime_passe_tel_quel():
    query = "datetime=2026-12-03T15:00:00Z"
    assert rewrite_query(query, Axes("latitude", "longitude")) == query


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
    ],
)
def test_ce_qui_ne_se_reecrit_pas_est_refuse_en_le_nommant(query: str, cause: str):
    """Le transmettre laisserait pygeoapi l'ignorer, ou lever en 500."""
    with pytest.raises(CoverageQueryRefused, match=cause):
        rewrite_query(query, AXES)


def test_sans_parametre_a_corriger_la_requete_est_intacte():
    assert rewrite_query("f=json", AXES) == "f=json"
