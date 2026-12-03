"""Emprise, acquisition et bande spectrale — le vocabulaire qu'apporte l'imagerie.

Les cas viennent des relevés du 30/11/2026 : les trois graphies d'un même
satellite (X10-DIV-0024), et une emprise de tuile Sentinel-2 réelle.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from x10_models import (
    Acquisition,
    Agent,
    Dataset,
    SpatialExtent,
    Variable,
    canonical_platform,
)

#: Emprise WGS84 de la tuile Sentinel-2 35SNA, celle de la scène témoin.
TUILE_35SNA = (26.99, 36.05, 28.22, 37.04)


@pytest.mark.parametrize(
    ("ecrit", "attendu"),
    [
        ("sentinel-2", "sentinel-2"),
        ("Sentinel 2", "sentinel-2"),
        ("Sentinel-2A", "sentinel-2a"),
        ("LANDSAT_7", "landsat-7"),
        ("  GOES 19 ", "goes-19"),
        ("landsat--8", "landsat-8"),
    ],
)
def test_les_graphies_d_un_meme_satellite_convergent(ecrit: str, attendu: str) -> None:
    assert canonical_platform(ecrit) == attendu


def test_un_nom_vide_est_refuse_plutot_que_normalise_en_rien() -> None:
    with pytest.raises(ValueError, match="empty"):
        canonical_platform("  ")


def test_l_acquisition_normalise_ses_noms_a_la_construction() -> None:
    """Un nom tel que l'hôte l'écrit n'entre jamais dans le modèle."""
    acquisition = Acquisition(
        constellation="Sentinel 2",
        platforms=("Sentinel-2A", "sentinel-2b"),
        instruments=("MSI",),
        processing_level="L2A",
    )
    assert acquisition.constellation == "sentinel-2"
    assert acquisition.platforms == ("sentinel-2a", "sentinel-2b")
    assert acquisition.instruments == ("msi",)


def test_un_niveau_de_traitement_hors_vocabulaire_est_refuse() -> None:
    with pytest.raises(ValidationError):
        Acquisition(processing_level="level-2")  # type: ignore[arg-type]


def test_une_emprise_valide_et_son_referentiel_natif() -> None:
    emprise = SpatialExtent(bbox=TUILE_35SNA, crs="EPSG:32635")
    assert not emprise.crosses_antimeridian()


@pytest.mark.parametrize(
    "bbox",
    [(-200.0, 0.0, 10.0, 10.0), (0.0, 10.0, 10.0, 0.0), (0.0, -95.0, 10.0, 10.0)],
)
def test_une_emprise_impossible_est_refusee(bbox: tuple[float, float, float, float]) -> None:
    with pytest.raises(ValidationError):
        SpatialExtent(bbox=bbox)


def test_un_referentiel_sans_autorite_est_refuse() -> None:
    with pytest.raises(ValidationError, match="AUTHORITY:CODE"):
        SpatialExtent(bbox=TUILE_35SNA, crs="32635")


def test_l_antimeridien_est_une_emprise_et_non_une_erreur() -> None:
    """Un ouest supérieur à l'est traverse le 180e méridien, comme STAC le permet."""
    pacifique = SpatialExtent(bbox=(170.0, -20.0, -170.0, -10.0))
    assert pacifique.crosses_antimeridian()
    assert pacifique.intersects(SpatialExtent(bbox=(175.0, -15.0, 176.0, -14.0)))
    assert pacifique.intersects(SpatialExtent(bbox=(-175.0, -15.0, -174.0, -14.0)))
    assert not pacifique.intersects(SpatialExtent(bbox=(0.0, -15.0, 10.0, -14.0)))


def test_deux_emprises_qui_se_touchent_se_recouvrent() -> None:
    a = SpatialExtent(bbox=(0.0, 0.0, 1.0, 1.0))
    assert a.intersects(SpatialExtent(bbox=(1.0, 1.0, 2.0, 2.0)))
    assert not a.intersects(SpatialExtent(bbox=(1.5, 0.0, 2.0, 1.0)))
    assert not a.intersects(SpatialExtent(bbox=(0.0, 1.5, 1.0, 2.0)))


def test_une_bande_porte_son_nom_commun_et_sa_longueur_d_onde() -> None:
    rouge = Variable(
        standard_name="surface_bidirectional_reflectance",
        units="1",
        band="red",
        central_wavelength_um=0.665,
    )
    assert rouge.band == "red"
    with pytest.raises(ValidationError):
        Variable(band="red", central_wavelength_um=0.0)


def test_un_jeu_d_observation_porte_emprise_et_acquisition() -> None:
    jeu = Dataset(
        identifier="copernicus-sentinel2-l2a",
        title="Sentinel-2 L2A",
        producer=Agent(name="ESA", roles=("producer",)),
        domain="geo",
        spatial_extent=SpatialExtent(bbox=(-180.0, -56.0, 180.0, 84.0)),
        acquisition=Acquisition(constellation="sentinel-2", processing_level="L2A"),
    )
    assert jeu.acquisition is not None
    assert jeu.acquisition.constellation == "sentinel-2"


def test_un_jeu_de_prevision_reste_sans_acquisition() -> None:
    """L'absence se voit : une prévision n'a ni satellite ni emprise décrite."""
    jeu = Dataset(
        identifier="x",
        title="x",
        producer=Agent(name="ECMWF", roles=("producer",)),
        domain="meteo",
    )
    assert jeu.spatial_extent is None
    assert jeu.acquisition is None


def test_une_chaine_seule_n_est_pas_decoupee_en_caracteres() -> None:
    """Relecture du 01/12/2026 : `platforms="S2A"` rendait `('s', '2', 'a')`."""
    with pytest.raises(ValidationError):
        Acquisition(platforms="S2A")  # type: ignore[arg-type]


@pytest.mark.parametrize("valeurs", [{"constellation": 2}, {"platforms": [None]}])
def test_une_valeur_non_textuelle_leve_une_erreur_de_validation(valeurs) -> None:
    with pytest.raises(ValidationError):
        Acquisition.model_validate(valeurs)


def test_deux_graphies_d_un_meme_satellite_sont_un_doublon() -> None:
    with pytest.raises(ValidationError, match="Duplicate"):
        Acquisition(platforms=("Sentinel-2A", "sentinel_2a"))


def test_une_constellation_vide_est_refusee() -> None:
    with pytest.raises(ValidationError):
        Acquisition(constellation="")


def test_deux_emprises_qui_se_touchent_a_l_antimeridien_se_recoupent() -> None:
    est = SpatialExtent(bbox=(170.0, 0.0, 180.0, 10.0))
    assert est.intersects(SpatialExtent(bbox=(-180.0, 0.0, -170.0, 10.0)))
    assert not est.intersects(SpatialExtent(bbox=(-179.0, 0.0, -170.0, 10.0)))


def test_un_nom_de_bande_du_producteur_est_refuse() -> None:
    with pytest.raises(ValidationError):
        Variable(band="B04")  # type: ignore[arg-type]


def test_un_referentiel_reduit_au_separateur_est_refuse() -> None:
    with pytest.raises(ValidationError):
        SpatialExtent(bbox=TUILE_35SNA, crs=":")


def test_une_emprise_qui_part_de_l_antimeridien_s_ecrit_sans_le_traverser() -> None:
    with pytest.raises(ValidationError, match="antimeridian"):
        SpatialExtent(bbox=(180.0, 0.0, -170.0, 10.0))
