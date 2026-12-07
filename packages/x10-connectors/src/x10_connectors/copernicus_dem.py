"""Copernicus DEM GLO-30 — altitude de surface, servie en COG par Earth Search.

**Ce que cette source exerce que Sentinel-2 n'exerce pas** : une grandeur
**déjà physique** — une altitude en mètres, sans échelle à appliquer —, une
grille en **latitude-longitude**, et des items qui désignent leurs fichiers
en `s3://`. Le compartiment est public et se lit en `https` sans compte :
mesuré le 01/12/2026, `206 image/tiff` sur l'adresse mondiale comme sur
l'adresse régionale.

**La licence vient de son texte, pas du catalogue.** La collection STAC
déclare `proprietary` (X10-DIV-0029) et renvoie vers l'annexe
« Mission-specific » de la licence utilisateur CSCDA de l'ESA. Sa version du
15/02/2024, relue le 07/12/2026, contient la « Licence for Copernicus DEM
instance COP-DEM-GLO-30-F Global 30m Full, Free & Open ». **Qui est qui,
comme le texte le désigne** : le *Provider* est Airbus Defence and Space
GmbH, qui a produit le WorldDEM « derived from the TanDEM-X Mission data » ;
le *Licensor* est « the entity offering these terms […] in the framework of
the European Union Copernicus Programme », soit l'ESA, dont c'est la
licence utilisateur et que l'origine déclare `licensor` ; les titulaires du
droit d'auteur, DLR et Airbus, sont nommés dans l'avis de l'article 6(b).

Le jeu est statique : la recherche ne filtre pas sur le temps.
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

SOURCE_NAME = "copernicus-dem-glo30"
DATASET = "copernicus-dem-glo30"
#: Le *Provider* de la licence, qui a produit le WorldDEM-30.
SOURCE_PRODUCER = "Airbus Defence and Space GmbH"
#: Identifiant local : la licence du Copernicus DEM n'a pas d'identifiant SPDX.
#: Une image : relief et réflectance se servent en COG.
CDM_DATA_TYPE: CdmDataType = "Image"
SOURCE_LICENSE = "LicenseRef-Copernicus-DEM"
#: L'annexe que l'origine désigne par son lien `rel=license`.
SOURCE_LICENSE_URL = (
    "https://spacedata.copernicus.eu/documents/20126/0/CSCDA_ESA_Mission-specific+Annex.pdf"
)

#: Ce que l'article 6 impose, **mot pour mot**. La donnée que X10 livre est
#: découpée et réécrite, donc « adapted or modified » : c'est l'avis 6(b) qui
#: s'applique, et non 6(a). La phrase 6(c) doit figurer dans « any legal
#: warning or notice » ; 6(d) et 6(e) obligent qui rediffuse, et voyagent
#: donc avec la donnée.
SOURCE_RIGHTS = Rights(
    producer=Agent(name=SOURCE_PRODUCER, roles=("producer",)),
    licensor=Agent(name="European Space Agency (ESA)", roles=("licensor",)),
    license_id=SOURCE_LICENSE,
    license_url=SOURCE_LICENSE_URL,
    attribution=(
        "produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence "
        "and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; "
        "all rights reserved"
    ),
    disclaimer=(
        "The organisations in charge of the Copernicus programme by law or by delegation "
        "do not incur any liability for any use of the Copernicus WorldDEM-30"
    ),
    additional_terms=(
        "Copernicus WorldDEM-30 licence, Article 6(d): User shall make sure not to convey "
        "the impression to the General Public that the user's activities are officially "
        "endorsed by the Provider, the Licensor or any other legal entities in charge of "
        "the Copernicus programme or the delivery of Copernicus data and information under "
        "the Copernicus programme.",
        "Copernicus WorldDEM-30 licence, Article 6(e): Where the user grants to any "
        "Subsequent User the rights to distribute or communicate to the General Public the "
        "Copernicus WorldDEM-30, modified or not, he shall ensure that its Subsequent Users "
        "are bound by the above obligations.",
    ),
)

#: Le compartiment public, à son adresse `https` mesurée.
BUCKET = "copernicus-dem-30m"
BUCKET_HTTPS = "https://copernicus-dem-30m.s3.amazonaws.com"

ORIGINS = (
    Origin(
        name="earth-search",
        api_url="https://earth-search.aws.element84.com/v1",
        collection="cop-dem-glo-30",
        allowed_hosts=("copernicus-dem-30m.s3.amazonaws.com",),
        host="Element 84 — Earth Search (AWS Open Data)",
        s3_https={BUCKET: BUCKET_HTTPS},
    ),
)

#: Une bande : l'altitude, déjà physique. `surface_altitude` est, pour CF,
#: l'altitude de la surface au-dessus du géoïde — le Copernicus DEM est
#: rapporté à EGM2008.
BANDS = (Band("elevation", "data", "surface_altitude", "m", None, requires_declared_scale=False),)

SOURCE = StacSource(
    name=SOURCE_NAME,
    dataset=DATASET,
    license=SOURCE_LICENSE,
    rights=SOURCE_RIGHTS,
    origins=ORIGINS,
    bands=BANDS,
    cdm_data_type=CDM_DATA_TYPE,
    constellation="tandem-x",
)


class CopernicusDemRequest(StacRequest):
    """Une requête sur le relief : une zone, et la bande `elevation`."""


class CopernicusDemConnector(StacCogConnector):
    """Rapporte des fenêtres du Copernicus DEM GLO-30."""

    def __init__(
        self,
        destination: Path,
        request: CopernicusDemRequest,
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
    "BUCKET",
    "BUCKET_HTTPS",
    "CDM_DATA_TYPE",
    "DATASET",
    "ORIGINS",
    "SOURCE",
    "SOURCE_LICENSE",
    "SOURCE_LICENSE_URL",
    "SOURCE_NAME",
    "SOURCE_PRODUCER",
    "SOURCE_RIGHTS",
    "CopernicusDemConnector",
    "CopernicusDemRequest",
]
