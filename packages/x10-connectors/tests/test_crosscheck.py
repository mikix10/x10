"""Redondance comme contrôle : deux origines d'un même jeu, comparées sur leurs valeurs.

Les granules reprennent la scène témoin : la terre concorde entre les deux
collections Sentinel-2, l'eau non, parce que l'une l'écrête.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from fixtures_geotiff import TAGS_C1, eau_l2a, granule, terre_c1, terre_l2a

from x10_connectors import crosscheck, geotiff

pytest.importorskip("rasterio")

TAGS_L2A = {**TAGS_C1, "CATALOGUE_OFFSET_APPLIED": "True"}


def _ouvrir(chemin: Path):
    jeu, _ = geotiff.open_granule(chemin)
    return jeu


def test_la_terre_concorde_entre_les_deux_collections(tmp_path: Path) -> None:
    c1 = _ouvrir(granule(tmp_path / "c1.tif", terre_c1(), scale=0.0001, offset=-0.1))
    l2a = _ouvrir(granule(tmp_path / "l2a.tif", terre_l2a(), tags=TAGS_L2A))
    ecarts, (chiffres,) = crosscheck.compare_fields(c1, l2a, share=0.01)
    assert not ecarts
    assert chiffres.disagreeing == 0
    assert chiffres.max_difference == pytest.approx(0.0, abs=1e-6)


def test_l_eau_ecretee_est_une_rupture_nommee(tmp_path: Path) -> None:
    """La c1 garde des réflectances négatives ; la l2a les a toutes mises au plancher."""
    eau_c1 = np.array([[517, 700, 800], [950, 990, 1040]], dtype="uint16")
    c1 = _ouvrir(granule(tmp_path / "c1.tif", eau_c1, scale=0.0001, offset=-0.1))
    l2a = _ouvrir(granule(tmp_path / "l2a.tif", eau_l2a(), tags=TAGS_L2A))
    ecarts, (chiffres,) = crosscheck.compare_fields(c1, l2a, share=0.01)
    assert ecarts
    (rupture,) = ecarts.breaking_changes
    assert rupture.path == "values/red"
    assert chiffres.disagreeing > 0


def test_une_grille_differente_est_une_rupture_sans_comparaison(tmp_path: Path) -> None:
    a = _ouvrir(granule(tmp_path / "a.tif", terre_c1(), scale=0.0001, offset=-0.1))
    decalee = (10.0, 0.0, 500000.0, 0.0, -10.0, 4100040.0)
    b = _ouvrir(
        granule(tmp_path / "b.tif", terre_c1(), scale=0.0001, offset=-0.1, transform=decalee)
    )
    ecarts, chiffres = crosscheck.compare_fields(a, b, share=0.01)
    assert [d.path for d in ecarts.breaking_changes] == ["grid/red"]
    assert chiffres == ()


def test_un_masque_a_peine_different_se_signale_sans_rompre(tmp_path: Path) -> None:
    pleine = np.full((100, 100), 1864, dtype="uint16")
    trouee = pleine.copy()
    trouee[0, 0] = 0
    a = _ouvrir(granule(tmp_path / "a.tif", pleine, scale=0.0001, offset=-0.1))
    b = _ouvrir(granule(tmp_path / "b.tif", trouee, scale=0.0001, offset=-0.1))
    ecarts, _ = crosscheck.compare_fields(a, b, share=0.01)
    assert not ecarts
    assert [d.path for d in ecarts.additions] == ["missing/red"]


def test_une_origine_vide_est_une_rupture(tmp_path: Path) -> None:
    """Relecture du 01/12/2026 : sans pixel commun, il n'y a rien de concordant."""
    a = _ouvrir(granule(tmp_path / "a.tif", terre_c1(), scale=0.0001, offset=-0.1))
    vide = np.zeros((2, 3), dtype="uint16")
    b = _ouvrir(granule(tmp_path / "b.tif", vide, scale=0.0001, offset=-0.1))
    ecarts, _ = crosscheck.compare_fields(a, b, share=0.01)
    assert [d.path for d in ecarts.breaking_changes] == ["coverage/red"]


# --- La tolérance vient du fichier (révision du 03/12/2026) ------------------


def test_la_tolerance_est_le_pas_de_quantification_declare(tmp_path: Path) -> None:
    """Un pas d'écart est un arrondi ; deux pas sont un désaccord."""
    base = np.full((10, 10), 1864, dtype="uint16")
    un_pas = base.copy()
    un_pas[0, :] += 1
    deux_pas = base.copy()
    deux_pas[0, :] += 2
    ref = _ouvrir(granule(tmp_path / "ref.tif", base, scale=0.0001, offset=-0.1))
    pres = _ouvrir(granule(tmp_path / "pres.tif", un_pas, scale=0.0001, offset=-0.1))
    loin = _ouvrir(granule(tmp_path / "loin.tif", deux_pas, scale=0.0001, offset=-0.1))

    _, (chiffres,) = crosscheck.compare_fields(ref, pres, share=0.01)
    assert chiffres.tolerance == pytest.approx(0.0001)
    assert chiffres.disagreeing == 0

    ecarts, (chiffres,) = crosscheck.compare_fields(ref, loin, share=0.01)
    assert chiffres.disagreeing == 10
    assert [d.path for d in ecarts.breaking_changes] == ["values/red"]


def test_la_part_est_celle_de_l_appelant(tmp_path: Path) -> None:
    base = np.full((10, 10), 1864, dtype="uint16")
    loin = base.copy()
    loin[0, :] += 5
    ref = _ouvrir(granule(tmp_path / "ref.tif", base, scale=0.0001, offset=-0.1))
    obs = _ouvrir(granule(tmp_path / "obs.tif", loin, scale=0.0001, offset=-0.1))
    assert crosscheck.compare_fields(ref, obs, share=0.01)[0]
    assert not crosscheck.compare_fields(ref, obs, share=0.2)[0]


def test_sans_pas_declare_ni_tolerance_la_comparaison_leve(tmp_path: Path) -> None:
    altitude = {
        "BAND": "elevation",
        "STANDARD_NAME": "surface_altitude",
        "UNITS": "m",
        "REQUIRES_DECLARED_SCALE": "false",
    }
    donnees = np.array([[12.5, 30.0], [100.25, 3.0]], dtype="float32")
    a = _ouvrir(granule(tmp_path / "a.tif", donnees, tags=altitude, nodata=None))
    b = _ouvrir(granule(tmp_path / "b.tif", donnees, tags=altitude, nodata=None))
    with pytest.raises(crosscheck.UndeclaredQuantizationError):
        crosscheck.compare_fields(a, b, share=0.01)
    ecarts, (chiffres,) = crosscheck.compare_fields(a, b, share=0.01, tolerance=0.5)
    assert not ecarts
    assert chiffres.tolerance == 0.5


def test_un_pas_d_ecart_en_float32_reste_un_arrondi(tmp_path: Path) -> None:
    """Relecture du 03/12/2026 : à 1e-6 de marge relative, 65 % de ces pixels
    étaient comptés en désaccord."""
    rng = np.random.default_rng(0)
    base = rng.integers(500, 6000, size=(100, 100)).astype("uint16")
    ref = _ouvrir(granule(tmp_path / "ref.tif", base, scale=0.0001, offset=-0.1))
    obs = _ouvrir(granule(tmp_path / "obs.tif", base + 1, scale=0.0001, offset=-0.1))
    assert ref["red"].dtype == np.float32
    ecarts, (chiffres,) = crosscheck.compare_fields(ref, obs, share=0.01)
    assert chiffres.disagreeing == 0
    assert not ecarts


# --- Même instant, même produit, tolérance telle quelle ---------------------------


def test_deux_dates_differentes_sont_une_rupture_nommee(tmp_path: Path) -> None:
    """Chaque origine choisit sa prise de vue : un écart de date n'est pas un désaccord."""
    juin = {**TAGS_C1, "DATETIME": "2023-06-01T08:59:47Z"}
    plus_tard = {**TAGS_C1, "DATETIME": "2023-06-21T08:59:47Z"}
    a = _ouvrir(granule(tmp_path / "a.tif", terre_c1(), scale=0.0001, offset=-0.1, tags=juin))
    b = _ouvrir(granule(tmp_path / "b.tif", terre_c1(), scale=0.0001, offset=-0.1, tags=plus_tard))
    ecarts, chiffres = crosscheck.compare_fields(a, b, share=0.01)
    assert [d.path for d in ecarts.breaking_changes] == ["time/red"]
    assert chiffres == ()


def test_une_date_d_un_seul_cote_est_une_rupture(tmp_path: Path) -> None:
    sans_date = {**TAGS_C1, "DATETIME": ""}
    a = _ouvrir(granule(tmp_path / "a.tif", terre_c1(), scale=0.0001, offset=-0.1))
    b = _ouvrir(granule(tmp_path / "b.tif", terre_c1(), scale=0.0001, offset=-0.1, tags=sans_date))
    ecarts, _ = crosscheck.compare_fields(a, b, share=0.01)
    assert [d.path for d in ecarts.breaking_changes] == ["time/red"]


def test_deux_produits_differents_sont_une_rupture(tmp_path: Path) -> None:
    """Un retraitement n'est pas une seconde origine du même produit."""
    a_tags = {**TAGS_C1, "PROPERTY_S2_PRODUCT_URI": "S2A_MSIL2A_N0509.SAFE"}
    b_tags = {**TAGS_C1, "PROPERTY_S2_PRODUCT_URI": "S2A_MSIL2A_N0511.SAFE"}
    a = _ouvrir(granule(tmp_path / "a.tif", terre_c1(), scale=0.0001, offset=-0.1, tags=a_tags))
    b = _ouvrir(granule(tmp_path / "b.tif", terre_c1(), scale=0.0001, offset=-0.1, tags=b_tags))
    ecarts, _ = crosscheck.compare_fields(a, b, share=0.01)
    assert [d.path for d in ecarts.breaking_changes] == ["product/red"]


def test_la_tolerance_de_l_appelant_s_applique_telle_quelle(tmp_path: Path) -> None:
    """0,6 contre 0,5 : un désaccord, et le compte rendu affiche bien 0,5.

    Un relief n'a pas de date : la comparaison ne s'y arrête pas.
    """
    altitude = {
        "BAND": "elevation",
        "STANDARD_NAME": "surface_altitude",
        "UNITS": "m",
        "REQUIRES_DECLARED_SCALE": "false",
    }
    donnees = np.array([[12.5, 30.0], [100.25, 3.0]], dtype="float32")
    a = _ouvrir(granule(tmp_path / "a.tif", donnees, tags=altitude, nodata=None))
    b = _ouvrir(granule(tmp_path / "b.tif", donnees + 0.6, tags=altitude, nodata=None))
    ecarts, (chiffres,) = crosscheck.compare_fields(a, b, share=0.01, tolerance=0.5)
    assert chiffres.tolerance == 0.5
    assert chiffres.disagreeing == 4
    assert [d.path for d in ecarts.breaking_changes] == ["values/elevation"]
