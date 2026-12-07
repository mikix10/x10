"""Sentinel-2 niveau 2A — réflectance de surface, servie en COG par Earth Search.

**Deux origines, un même jeu** (choix I-01 de
`docs/imagerie-et-acces-raster.md`). Earth Search sert la même prise de vue
dans deux collections :

| Origine | Collection | Décalage radiométrique |
|---|---|---|
| `earth-search-c1` | `sentinel-2-c1-l2a` | déclaré **dans le fichier**, non appliqué |
| `earth-search-l2a` | `sentinel-2-l2a` | **déjà retranché**, encore déclaré (X10-DIV-0021) |

La première est préférée : elle conserve les réflectances négatives de l'eau
sombre, que la seconde écrête à 1. Normalisées, les deux donnent la même
réflectance sur terre — 0,0864 au rouge médian de la fenêtre témoin, mesuré
le 30/11/2026 —, ce qui fait de leur comparaison un contrôle.

**La licence ne vient pas du catalogue** (X10-DIV-0025) : les deux
collections y déclarent `proprietary`. Elle vient de l'avis juridique de la
Commission européenne sur les données Sentinel, relu le 01/12/2026 dans sa
version servie par `sentinels.copernicus.eu`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from x10_models import Agent, CdmDataType, Rights

from .stac import (
    DEFAULT_MAX_BYTES,
    DEFAULT_MAX_PIXELS,
    Band,
    Catalogue,
    Origin,
    Reader,
    StacCogConnector,
    StacRequest,
    StacSource,
)

if TYPE_CHECKING:  # pragma: no cover
    from pathlib import Path

    from pydantic import SecretStr

SOURCE_NAME = "copernicus-sentinel2-l2a"
DATASET = "copernicus-sentinel2-l2a"
SOURCE_PRODUCER = "European Space Agency"
#: Une image : relief et réflectance se servent en COG.
CDM_DATA_TYPE: CdmDataType = "Image"
SOURCE_LICENSE = "LicenseRef-Copernicus-Sentinel-Data"
SOURCE_LICENSE_URL = (
    "https://sentinels.copernicus.eu/documents/247904/690755/Sentinel_Data_Legal_Notice"
)

#: Ce que l'avis juridique impose, **mot pour mot**. La donnée que X10 livre
#: est découpée et convertie en grandeur physique, donc « adaptée ou
#: modifiée » au sens de l'avis : c'est la seconde formule qui s'applique.
#: `[Year]` est celui du texte, qui ne dit pas ce qu'il désigne : le
#: rédacteur y lit l'année d'acquisition, et garde le gabarit à côté.
SOURCE_RIGHTS = Rights(
    producer=Agent(name=SOURCE_PRODUCER, roles=("producer",)),
    licensor=Agent(name="European Union, Copernicus programme", roles=("licensor", "owner")),
    license_id=SOURCE_LICENSE,
    license_url=SOURCE_LICENSE_URL,
    attribution="Contains modified Copernicus Sentinel data [Year]",
    disclaimer=(
        "Users shall have a free, full and open access to Copernicus Sentinel Data and "
        "Service Information without any express or implied warranty, including as "
        "regards quality and suitability for any purpose."
    ),
)

EARTH_SEARCH = "https://earth-search.aws.element84.com/v1"
EARTH_SEARCH_HOST = "Element 84 — Earth Search (AWS Open Data)"

ORIGINS = (
    Origin(
        name="earth-search-c1",
        api_url=EARTH_SEARCH,
        collection="sentinel-2-c1-l2a",
        allowed_hosts=("e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com",),
        host=EARTH_SEARCH_HOST,
    ),
    Origin(
        name="earth-search-l2a",
        api_url=EARTH_SEARCH,
        collection="sentinel-2-l2a",
        allowed_hosts=("sentinel-cogs.s3.us-west-2.amazonaws.com",),
        host=EARTH_SEARCH_HOST,
    ),
)

#: Réflectance de surface : nom standard CF, unité adimensionnelle.
REFLECTANCE = "surface_bidirectional_reflectance"

#: Les bandes servies, par leur nom commun STAC et leur longueur d'onde
#: centrale (µm) telles que les items les déclarent. Les trois bords rouges
#: n'y sont pas : STAC leur donne le même nom commun, `rededge`, ce qui
#: rendrait la requête ambiguë.
BANDS = (
    Band("coastal", "coastal", REFLECTANCE, "1", 0.443),
    Band("blue", "blue", REFLECTANCE, "1", 0.49),
    Band("green", "green", REFLECTANCE, "1", 0.56),
    Band("red", "red", REFLECTANCE, "1", 0.665),
    Band("nir", "nir", REFLECTANCE, "1", 0.842),
    Band("nir08", "nir08", REFLECTANCE, "1", 0.865),
    Band("nir09", "nir09", REFLECTANCE, "1", 0.945),
    Band("swir16", "swir16", REFLECTANCE, "1", 1.61),
    Band("swir22", "swir22", REFLECTANCE, "1", 2.19),
)

SOURCE = StacSource(
    name=SOURCE_NAME,
    dataset=DATASET,
    license=SOURCE_LICENSE,
    rights=SOURCE_RIGHTS,
    origins=ORIGINS,
    bands=BANDS,
    cdm_data_type=CDM_DATA_TYPE,
    constellation="sentinel-2",
    provenance_properties=("s2:processing_baseline", "eo:cloud_cover", "s2:product_uri"),
)


class Sentinel2Request(StacRequest):
    """Une requête Sentinel-2 L2A : zone, période, bandes."""


class Sentinel2Connector(StacCogConnector):
    """Rapporte des fenêtres Sentinel-2 L2A, de la collection préférée à l'autre."""

    def __init__(
        self,
        destination: Path,
        request: Sentinel2Request,
        *,
        max_bytes: int = DEFAULT_MAX_BYTES,
        max_pixels: int = DEFAULT_MAX_PIXELS,
        run_id: str | None = None,
        catalogue: Catalogue | None = None,
        reader: Reader | None = None,
        token: SecretStr | None = None,
    ) -> None:
        super().__init__(
            SOURCE,
            destination,
            request,
            max_bytes=max_bytes,
            max_pixels=max_pixels,
            run_id=run_id,
            catalogue=catalogue,
            reader=reader,
            token=token,
        )


__all__ = [
    "BANDS",
    "CDM_DATA_TYPE",
    "DATASET",
    "EARTH_SEARCH",
    "ORIGINS",
    "REFLECTANCE",
    "SOURCE",
    "SOURCE_LICENSE",
    "SOURCE_LICENSE_URL",
    "SOURCE_NAME",
    "SOURCE_PRODUCER",
    "SOURCE_RIGHTS",
    "Sentinel2Connector",
    "Sentinel2Request",
]
