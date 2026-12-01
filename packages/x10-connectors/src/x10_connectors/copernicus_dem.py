"""Copernicus DEM GLO-30 — altitude de surface, servie en COG par Earth Search.

**Ce que cette source exerce que Sentinel-2 n'exerce pas** : une grandeur
**déjà physique** — une altitude en mètres, sans échelle à appliquer —, une
grille en **latitude-longitude**, et des items qui désignent leurs fichiers
en `s3://`. Le compartiment est public et se lit en `https` sans compte :
mesuré le 01/12/2026, `206 image/tiff` sur l'adresse mondiale comme sur
l'adresse régionale.

**La licence n'est pas instruite, et la sortie le dit.** Le catalogue
déclare `proprietary` (X10-DIV-0025) et renvoie vers une annexe que nous
n'avons pas pu lire depuis le poste de mesure le 01/12/2026. Plutôt qu'une
mention reconstituée de mémoire, `rights` vaut `None` : `Retrieval` est
conçu pour que cette absence se voie.

Le jeu est statique : la recherche ne filtre pas sur le temps.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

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
SOURCE_PRODUCER = "European Space Agency"
#: Identifiant local : la licence du Copernicus DEM n'a pas d'identifiant
#: SPDX, et son texte n'a pas été relu — voir la docstring du module.
SOURCE_LICENSE = "LicenseRef-Copernicus-DEM"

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
    rights=None,
    origins=ORIGINS,
    bands=BANDS,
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
    "DATASET",
    "ORIGINS",
    "SOURCE",
    "SOURCE_LICENSE",
    "SOURCE_NAME",
    "SOURCE_PRODUCER",
    "CopernicusDemConnector",
    "CopernicusDemRequest",
]
