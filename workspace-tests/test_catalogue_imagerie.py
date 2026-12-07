"""Le catalogue d'imagerie, engendré depuis les sources que la chaîne sait atteindre.

**Une référence versionnée, comme `meteofrance.json`.** Le registre des jeux
d'imagerie est dérivé des descriptions que portent les modules sources —
origines, bandes, licences — et écrit dans
`packages/x10-catalog/src/x10_catalog/data/imagerie.json`. Ce test le
régénère et exige qu'il soit identique au fichier commité : une source qui
change d'origine ou de bande produit une ligne de `git diff`.

**Ce qui n'est pas mesuré reste vide.** Les emprises de Sentinel-2, HLS et
du relief ne sont pas décrites : elles ne masquent alors aucun jeu (choix
I-07). Celle de GOES-19 CONUS est **lue dans le fichier**
(`geospatial_lat_lon_extent`, 01/12/2026).

**Il vit hors des paquets** parce qu'il lit `x10-connectors` pour écrire une
donnée de `x10-catalog`, que la règle de dépendance sépare.

Régénérer après un changement délibéré :

```bash
X10_IMAGERIE_UPDATE=1 uv run pytest workspace-tests/test_catalogue_imagerie.py
```
"""

from __future__ import annotations

import os
from datetime import UTC, datetime
from pathlib import Path

import pytest

from x10_catalog import CatalogEntry, Query, Registry
from x10_connectors import copernicus_dem, copernicus_sentinel2, nasa_hls, noaa_goes, stac
from x10_models import (
    Acquisition,
    Agent,
    Dataset,
    Distribution,
    InventorySource,
    SpatialExtent,
    Variable,
)

REFERENCE = (
    Path(__file__).resolve().parent.parent
    / "packages"
    / "x10-catalog"
    / "src"
    / "x10_catalog"
    / "data"
    / "imagerie.json"
)

#: Date à laquelle la description a été relue contre les sources. Fixe, pour
#: que la régénération soit déterministe.
RELU_LE = datetime(2026, 12, 1, tzinfo=UTC)
COG = "image/tiff; application=geotiff; profile=cloud-optimized"

#: Mesurée dans un fichier CMIPC le 01/12/2026, attribut `geospatial_lat_lon_extent`.
GOES_CONUS = SpatialExtent(bbox=(-152.109, 14.571, -52.947, 56.761), crs=None)


def _variables(source: stac.StacSource) -> tuple[Variable, ...]:
    from x10_models import BandName

    noms = set(BandName.__args__)
    return tuple(
        Variable(
            standard_name=b.standard_name,
            units=b.units,
            band=b.common_name if b.common_name in noms else None,  # type: ignore[arg-type]
            central_wavelength_um=b.central_wavelength_um,
        )
        for b in source.bands
    )


def _entree_stac(
    source: stac.StacSource,
    *,
    titre: str,
    producteur: str,
    acquisition: Acquisition,
    domaine: str = "geo",
) -> CatalogEntry:
    return CatalogEntry(
        dataset=Dataset(
            identifier=source.dataset,
            title=titre,
            producer=Agent(name=producteur, roles=("producer",)),
            domain=domaine,
            variables=_variables(source),
            acquisition=acquisition,
            inventory_source=InventorySource(
                derived_at=RELU_LE, toolchain="x10-connectors source description"
            ),
        ),
        distributions=tuple(
            Distribution(
                dataset=source.dataset,
                origin=o.name,
                provider=Agent(name=o.host, roles=("distributor",)),
                access_url=f"{o.api_url}/collections/{o.collection}",
                media_type=COG,
                license=source.license,
                priority=rang * 10,
            )
            for rang, o in enumerate(source.origins)
        ),
        tags=("imagery",),
    )


def registre() -> Registry:
    goes = CatalogEntry(
        dataset=Dataset(
            identifier=noaa_goes.DATASET,
            title="GOES-19 ABI L2 Cloud and Moisture Imagery, CONUS",
            producer=Agent(name=noaa_goes.SOURCE_PRODUCER, roles=("producer",)),
            domain="meteo",
            variables=(
                Variable(standard_name="toa_brightness_temperature", units="K"),
                # Les canaux réfléchis : pas de nom standard CF (X10-DIV-0028).
                Variable(standard_name=None, units="1"),
            ),
            spatial_extent=GOES_CONUS,
            acquisition=Acquisition(
                constellation="goes",
                platforms=("goes-19",),
                instruments=("abi",),
                processing_level="L2",
            ),
            inventory_source=InventorySource(
                derived_at=RELU_LE, toolchain="x10-connectors source description"
            ),
        ),
        distributions=tuple(
            Distribution(
                dataset=noaa_goes.DATASET,
                origin=nom,
                provider=Agent(
                    name=f"NOAA Open Data Dissemination — {nom}", roles=("distributor",)
                ),
                access_url=f"{base}/{noaa_goes.PRODUCT}/",
                media_type="application/x-netcdf",
                license=noaa_goes.SOURCE_LICENSE,
                priority=rang * 10,
            )
            for rang, (nom, base) in enumerate(noaa_goes.ORIGINS.items())
        ),
        tags=("imagery",),
    )
    return Registry(
        entries=(
            _entree_stac(
                copernicus_sentinel2.SOURCE,
                titre="Sentinel-2 L2A surface reflectance",
                producteur=copernicus_sentinel2.SOURCE_PRODUCER,
                acquisition=Acquisition(
                    constellation="sentinel-2",
                    platforms=("sentinel-2a", "sentinel-2b", "sentinel-2c"),
                    instruments=("msi",),
                    processing_level="L2A",
                ),
            ),
            _entree_stac(
                copernicus_dem.SOURCE,
                titre="Copernicus DEM GLO-30",
                producteur=copernicus_dem.SOURCE_PRODUCER,
                acquisition=Acquisition(constellation="tandem-x"),
            ),
            _entree_stac(
                nasa_hls.SOURCE,
                titre="Harmonized Landsat Sentinel-2, Landsat L30",
                producteur=nasa_hls.SOURCE_PRODUCER,
                acquisition=Acquisition(
                    constellation="landsat",
                    platforms=("landsat-8", "landsat-9"),
                    instruments=("oli",),
                    processing_level="L2",
                ),
            ),
            goes,
        )
    )


def test_le_catalogue_d_imagerie_commite_est_celui_des_sources() -> None:
    attendu = registre().to_json() + "\n"
    if os.environ.get("X10_IMAGERIE_UPDATE"):
        REFERENCE.write_text(attendu, encoding="utf-8")
        pytest.skip("catalogue d'imagerie regenere")
    assert REFERENCE.exists(), "imagerie.json manque ; regenerer avec X10_IMAGERIE_UPDATE=1"
    assert REFERENCE.read_text(encoding="utf-8") == attendu


def test_le_catalogue_se_relit_et_rend_l_ordre_des_connecteurs() -> None:
    """Ce que le catalogue transmet au connecteur est l'ordre que la source déclare."""
    relu = Registry.from_file(REFERENCE)
    assert relu.origins(copernicus_sentinel2.DATASET) == tuple(
        o.name for o in copernicus_sentinel2.ORIGINS
    )
    assert relu.origins(noaa_goes.DATASET) == tuple(noaa_goes.ORIGINS)


def test_le_dialogue_le_rouge_sur_rhodes_aboutit_a_deux_jeux() -> None:
    relu = Registry.from_file(REFERENCE)
    rhodes = SpatialExtent(bbox=(27.7, 35.8, 28.3, 36.5))
    requete = Query(extent=rhodes, band="red")
    assert sorted(e.dataset.identifier for e in relu.matches(requete)) == [
        copernicus_sentinel2.DATASET,
        nasa_hls.DATASET,
    ]
    assert relu.facets(requete, "platform") == (
        "landsat",
        "landsat-8",
        "landsat-9",
        "sentinel-2",
        "sentinel-2a",
        "sentinel-2b",
        "sentinel-2c",
    )
    # GOES ne couvre pas la Méditerranée : son emprise mesurée l'écarte.
    assert noaa_goes.DATASET not in {
        e.dataset.identifier for e in relu.matches(Query(extent=rhodes))
    }


def test_le_producteur_du_catalogue_est_celui_des_droits() -> None:
    """Le catalogue et le fichier nomment le même producteur : sinon l'un des
    deux crédite à tort, et c'est le fichier qui part chez l'utilisateur."""
    relu = Registry.from_file(REFERENCE)
    for module in (copernicus_sentinel2, copernicus_dem, nasa_hls, noaa_goes):
        (entree,) = [e for e in relu.entries if e.dataset.identifier == module.DATASET]
        assert entree.dataset.producer.name == module.SOURCE_RIGHTS.producer.name, module.DATASET
