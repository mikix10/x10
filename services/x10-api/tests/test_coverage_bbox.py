"""Requêtes OGC API Coverages : `bbox` réécrit en `subset`, et seulement quand c'est sûr."""

from __future__ import annotations

from urllib.parse import parse_qs

from x10_api import rewrite_query


def _q(query: str) -> dict[str, list[str]]:
    return parse_qs(rewrite_query(query, "latitude", "longitude"))


def test_bbox_devient_un_subset_sur_les_deux_axes():
    q = _q("bbox=5.0,43.0,5.8,43.6&f=json")
    assert "bbox" not in q
    assert q["subset"] == ["latitude(43.0:43.6),longitude(5.0:5.8)"]
    assert q["f"] == ["json"]


def test_un_subset_temporel_existant_est_conserve():
    q = _q("bbox=5,43,6,44&subset=valid_time(2026-12-02T00:00:00Z)")
    assert q["subset"] == [
        "valid_time(2026-12-02T00:00:00Z),latitude(43.0:44.0),longitude(5.0:6.0)"
    ]


def test_rien_n_est_reecrit_si_un_subset_vise_deja_ces_axes():
    query = "bbox=5,43,6,44&subset=latitude(43:44)"
    assert rewrite_query(query, "latitude", "longitude") == query


def test_rien_n_est_reecrit_dans_un_autre_systeme_de_coordonnees():
    query = (
        "bbox=600000,4790000,700000,4800000&bbox-crs=http://www.opengis.net/def/crs/EPSG/0/32631"
    )
    assert rewrite_query(query, "latitude", "longitude") == query


def test_un_bbox_mal_forme_passe_tel_quel():
    """Le serveur répond à une requête fausse ; la réécriture ne la corrige pas."""
    for query in ("bbox=5,43,6", "bbox=a,b,c,d", "bbox=5,43,0,6,44,10"):
        assert rewrite_query(query, "latitude", "longitude") == query


def test_sans_bbox_la_requete_est_intacte():
    assert rewrite_query("f=json", "latitude", "longitude") == "f=json"
