"""Le registre face à l'imagerie : emprise, bande et plateforme comme facettes.

Le dialogue visé est celui d'un usage réel — la leçon Carpentries rejouée le
30/11/2026 : « le rouge et le proche infrarouge, sur Rhodes, vus par
Sentinel-2 ».
"""

from __future__ import annotations

import pytest

from x10_catalog import CatalogEntry, Query, Registry
from x10_models import Acquisition, Agent, Dataset, Distribution, SpatialExtent, Variable

ESA = Agent(name="ESA", roles=("producer", "licensor"))
HOTE = Agent(name="Un hôte", roles=("distributor",))
RHODES = SpatialExtent(bbox=(27.7, 35.8, 28.3, 36.5))


def _bande(nom: str, onde: float) -> Variable:
    return Variable(
        standard_name="surface_bidirectional_reflectance",
        units="1",
        band=nom,
        central_wavelength_um=onde,
    )


def _entree(
    identifiant: str,
    *,
    variables: tuple[Variable, ...],
    emprise: SpatialExtent | None = None,
    acquisition: Acquisition | None = None,
    domaine: str = "geo",
) -> CatalogEntry:
    return CatalogEntry(
        dataset=Dataset(
            identifier=identifiant,
            title=identifiant,
            producer=ESA,
            domain=domaine,
            variables=variables,
            spatial_extent=emprise,
            acquisition=acquisition,
        ),
        distributions=(
            Distribution(
                dataset=identifiant,
                origin="hote",
                provider=HOTE,
                access_url="https://exemple.invalid/stac",
                media_type="image/tiff; application=geotiff; profile=cloud-optimized",
                license="LicenseRef-Copernicus-Sentinel",
            ),
        ),
    )


@pytest.fixture
def registre() -> Registry:
    return Registry(
        entries=(
            _entree(
                "sentinel2",
                variables=(_bande("red", 0.665), _bande("nir", 0.842)),
                emprise=SpatialExtent(bbox=(-180.0, -56.0, 180.0, 84.0)),
                acquisition=Acquisition(constellation="Sentinel 2", processing_level="L2A"),
            ),
            _entree(
                "landsat-europe",
                variables=(_bande("red", 0.655),),
                emprise=SpatialExtent(bbox=(-25.0, 34.0, 45.0, 72.0)),
                acquisition=Acquisition(constellation="landsat", platforms=("LANDSAT_8",)),
            ),
            _entree(
                "pacifique",
                variables=(_bande("red", 0.665),),
                emprise=SpatialExtent(bbox=(170.0, -30.0, -170.0, 0.0)),
                acquisition=Acquisition(constellation="sentinel-2"),
            ),
            _entree(
                "sans-emprise",
                variables=(_bande("nir", 0.842),),
                acquisition=Acquisition(constellation="sentinel-2"),
            ),
            _entree(
                "prevision",
                variables=(Variable(standard_name="air_temperature", units="K"),),
                domaine="meteo",
            ),
        )
    )


def _ids(entrees: tuple[CatalogEntry, ...]) -> list[str]:
    return sorted(e.dataset.identifier for e in entrees)


def test_une_zone_d_interet_ecarte_les_jeux_qui_ne_la_recoupent_pas(registre) -> None:
    trouves = _ids(registre.matches(Query(extent=RHODES)))
    assert "pacifique" not in trouves
    assert {"sentinel2", "landsat-europe", "prevision"} <= set(trouves)


def test_un_jeu_sans_emprise_decrite_n_est_pas_masque(registre) -> None:
    """On ne sait pas où il porte : on n'affirme pas qu'il est ailleurs."""
    assert "sans-emprise" in _ids(registre.matches(Query(extent=RHODES)))


def test_une_zone_au_dela_de_l_antimeridien_trouve_le_jeu_du_pacifique(registre) -> None:
    fidji = SpatialExtent(bbox=(178.0, -19.0, -179.0, -16.0))
    assert "pacifique" in _ids(registre.matches(Query(extent=fidji)))


def test_la_plateforme_se_demande_sous_n_importe_quelle_graphie(registre) -> None:
    """La requête est normalisée comme le catalogue : `Sentinel 2` vaut `sentinel-2`."""
    attendu = ["pacifique", "sans-emprise", "sentinel2"]
    assert _ids(registre.matches(Query(platform="Sentinel 2"))) == attendu
    assert _ids(registre.matches(Query(platform="sentinel-2"))) == attendu
    assert _ids(registre.matches(Query(platform="landsat-8"))) == ["landsat-europe"]


def test_une_plateforme_demandee_ecarte_la_prevision(registre) -> None:
    assert "prevision" not in _ids(registre.matches(Query(platform="sentinel-2")))


def test_narrow_normalise_aussi_la_plateforme(registre) -> None:
    resserree = Query().narrow(platform="LANDSAT_8")
    assert resserree.platform == "landsat-8"


def test_le_dialogue_rouge_sur_rhodes_vu_par_sentinel2(registre) -> None:
    requete = Query(extent=RHODES)
    assert registre.facets(requete, "band") == ("nir", "red")
    requete = requete.narrow(band="red")
    assert registre.facets(requete, "platform") == ("landsat", "landsat-8", "sentinel-2")
    requete = requete.narrow(platform="sentinel-2")
    assert _ids(registre.matches(requete)) == ["sentinel2"]


def test_l_export_records_porte_la_geometrie_de_l_emprise(registre) -> None:
    records = {r["id"]: r for r in registre.to_records()}
    assert records["landsat-europe"]["geometry"]["type"] == "Polygon"
    assert records["landsat-europe"]["geometry"]["coordinates"][0][0] == [-25.0, 34.0]
    assert records["sans-emprise"]["geometry"] is None


def test_l_antimeridien_s_exporte_en_deux_polygones(registre) -> None:
    """RFC 7946 §3.1.9 : couper plutôt que faire le tour du globe à l'envers."""
    geometrie = {r["id"]: r for r in registre.to_records()}["pacifique"]["geometry"]
    assert geometrie["type"] == "MultiPolygon"
    assert [p[0][1][0] for p in geometrie["coordinates"]] == [180.0, -170.0]


def test_un_nom_de_bande_du_producteur_est_refuse_dans_la_requete() -> None:
    """Relecture du 01/12/2026 : `B04` rendait un résultat vide sans erreur."""
    with pytest.raises(ValueError):
        Query(band="B04")  # type: ignore[arg-type]


def test_une_contrainte_mal_orthographiee_leve_dans_narrow() -> None:
    with pytest.raises(ValueError):
        Query().narrow(platfrom="landsat-8")
