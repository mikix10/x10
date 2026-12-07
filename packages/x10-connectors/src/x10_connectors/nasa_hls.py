"""NASA HLS L30 — réflectance Landsat harmonisée, servie en COG après authentification.

**La seule chaîne d'imagerie authentifiée**, et ce qu'elle exerce de plus :
un jeton Earthdata en en-tête `Bearer`, une redirection vers une URL signée
qui refuse `HEAD` (X10-DIV-0026), et un codage **signé** (`int16`), où une
réflectance négative est une valeur légitime et non un écrêtage.

**L30 seule, et c'est un choix** (I-24). HLS publie deux collections, L30
(Landsat 8 et 9) et S30 (Sentinel-2). Elles ne servent **pas** le même
contenu : prises de vue différentes, capteurs différents. Ce sont deux jeux,
et non deux origines d'un même jeu — l'inverse des deux collections
Sentinel-2 d'Earth Search. S30 recouperait la chaîne Sentinel-2 ; L30 apporte
un second capteur.

**Les items ne déclarent ni plateforme, ni constellation, ni bandes `eo`** —
relevé le 01/12/2026 sur CMR-STAC LPCLOUD. La constellation est donc posée
par la source, et la bande se désigne par sa clé d'actif.

**Jusqu'à la version 1.0, chaque utilisateur emploie son propre jeton**
(décision du 01/12/2026). Le connecteur ne lit pas l'environnement : il
reçoit le jeton de l'appelant, que le client résout pour l'utilisateur qui
l'exécute.

**La licence est celle que le producteur déclare**, et elle est écrite
comme telle : CMR-STAC pose `CC0-1.0` sur la collection `HLSL30_2.0`,
`LPCLOUD` — le LP DAAC de la NASA — en rôle `producer`, `NASA EOSDIS` en
`host`, et **aucun `licensor`** (relevé du 30/11/2026, relu le 07/12/2026).
La politique EOSDIS vers laquelle pointe son lien `rel=license` rend 403 au
poste de mesure : elle n'a pas été lue, et rien ne la remplace.

**Le concédant est une lecture X10, pas un constat.** CC0 est une
renonciation, et aucune source ne nomme qui la consent ; X10 écrit en
concédant celui qui la déclare, le producteur. CC0 n'impose aucune
mention ; la citation par DOI que la NASA demande est une demande, pas une
obligation, et ne sort donc pas en `attribution`.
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

SOURCE_NAME = "nasa-hls-l30"
DATASET = "nasa-hls-l30"
#: Le producteur que la collection STAC déclare : `LPCLOUD`, le LP DAAC.
SOURCE_PRODUCER = "NASA Land Processes Distributed Active Archive Center (LP DAAC)"
#: Une image : relief et réflectance se servent en COG.
CDM_DATA_TYPE: CdmDataType = "Image"
SOURCE_LICENSE = "CC0-1.0"

#: Sur la foi de la déclaration STAC du producteur. Le concédant est le
#: déclarant de la renonciation CC0 : une lecture X10 — voir la docstring.
_LP_DAAC = Agent(name=SOURCE_PRODUCER, roles=("producer", "licensor"))
SOURCE_RIGHTS = Rights(
    producer=_LP_DAAC,
    licensor=_LP_DAAC,
    license_id=SOURCE_LICENSE,
    license_url="https://creativecommons.org/publicdomain/zero/1.0/",
)

#: L'identifiant que le client doit résoudre pour cette source : l'émetteur,
#: et la part. C'est lui, et non le connecteur, qui lit l'environnement.
CREDENTIAL = ("earthdata", "token")

ORIGINS = (
    Origin(
        name="lpcloud",
        api_url="https://cmr.earthdata.nasa.gov/stac/LPCLOUD",
        collection="HLSL30_2.0",
        allowed_hosts=("data.lpdaac.earthdatacloud.nasa.gov",),
        host="NASA LP DAAC — Earthdata Cloud",
        requires_token=True,
    ),
)

REFLECTANCE = "surface_bidirectional_reflectance"

#: Bandes L30, par leur nom commun et la clé d'actif de la collection. Le
#: proche infrarouge de Landsat 8 est la bande étroite, `nir08`.
BANDS = (
    Band("coastal", "B01", REFLECTANCE, "1", 0.443),
    Band("blue", "B02", REFLECTANCE, "1", 0.482),
    Band("green", "B03", REFLECTANCE, "1", 0.561),
    Band("red", "B04", REFLECTANCE, "1", 0.655),
    Band("nir08", "B05", REFLECTANCE, "1", 0.865),
    Band("swir16", "B06", REFLECTANCE, "1", 1.609),
    Band("swir22", "B07", REFLECTANCE, "1", 2.201),
)

SOURCE = StacSource(
    name=SOURCE_NAME,
    dataset=DATASET,
    license=SOURCE_LICENSE,
    rights=SOURCE_RIGHTS,
    origins=ORIGINS,
    bands=BANDS,
    cdm_data_type=CDM_DATA_TYPE,
    constellation="landsat",
    provenance_properties=("eo:cloud_cover",),
)


class HlsL30Request(StacRequest):
    """Une requête HLS L30 : zone, période, bandes."""


class HlsL30Connector(StacCogConnector):
    """Rapporte des fenêtres HLS L30, avec le jeton de l'utilisateur."""

    def __init__(
        self,
        destination: Path,
        request: HlsL30Request,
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
    "CREDENTIAL",
    "DATASET",
    "ORIGINS",
    "REFLECTANCE",
    "SOURCE",
    "SOURCE_LICENSE",
    "SOURCE_NAME",
    "SOURCE_PRODUCER",
    "SOURCE_RIGHTS",
    "HlsL30Connector",
    "HlsL30Request",
]
