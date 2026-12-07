"""Connecteurs de sources externes.

**Les constantes propres à une source ne sont pas réexportées ici.** Chaque
connecteur décrit la sienne — nom, licence, format, plafond de volume — et deux
sources ne peuvent pas se partager un même nom dans un espace plat. Elles se
prennent au module : `from x10_connectors.ecmwf_ifs import SOURCE_LICENSE`.

Ne sont réexportés que les éléments **communs** — base, compte rendu,
journalisation, garde-fou de chemin — et les points d'entrée de chaque
connecteur, dont les noms sont déjà qualifiés par leur source.
"""

from __future__ import annotations

from . import (
    contract,
    copernicus_dem,
    copernicus_sentinel2,
    crosscheck,
    ecmwf_ifs,
    geotiff,
    grib2,
    meteofrance_pnt,
    nasa_hls,
    netcdf_cf,
    noaa_goes,
    plausibility,
    stac,
)
from .base import (
    BaseConnector,
    ConnectorResult,
    NoOutputFileError,
    Outcome,
    UnsafeDestinationError,
    atomic_write,
    file_digest,
    safe_target,
)
from .contract import Contract, Divergences, compare_contracts, output_contract
from .copernicus_dem import CopernicusDemConnector, CopernicusDemRequest
from .copernicus_sentinel2 import Sentinel2Connector, Sentinel2Request
from .ecmwf_ifs import (
    EcmwfIfsError,
    EcmwfIfsOpenDataConnector,
    EcmwfIfsRequest,
    OpenDataClient,
)
from .grib2 import GribUnavailableError
from .meteofrance_pnt import (
    MeteoFrancePntConnector,
    MeteoFrancePntError,
    MeteoFrancePntRequest,
    Transport,
)
from .nasa_hls import HlsL30Connector, HlsL30Request
from .netcdf_cf import UnconvertibleUnitError, write_netcdf
from .noaa_goes import GoesAbiConnector, GoesAbiRequest
from .observability import (
    EVENT_CATEGORY,
    EVENT_DATASET,
    RESERVED_RECORD_ATTRIBUTES,
    EcsJsonFormatter,
    connector_logger,
    failure_fields,
    fetch_finished_fields,
    fetch_started_fields,
)

__all__ = [
    "EVENT_CATEGORY",
    "EVENT_DATASET",
    "RESERVED_RECORD_ATTRIBUTES",
    "BaseConnector",
    "ConnectorResult",
    "Contract",
    "CopernicusDemConnector",
    "CopernicusDemRequest",
    "Divergences",
    "EcmwfIfsError",
    "EcmwfIfsOpenDataConnector",
    "EcmwfIfsRequest",
    "EcsJsonFormatter",
    "GoesAbiConnector",
    "GoesAbiRequest",
    "GribUnavailableError",
    "HlsL30Connector",
    "HlsL30Request",
    "MeteoFrancePntConnector",
    "MeteoFrancePntError",
    "MeteoFrancePntRequest",
    "NoOutputFileError",
    "OpenDataClient",
    "Outcome",
    "Sentinel2Connector",
    "Sentinel2Request",
    "Transport",
    "UnconvertibleUnitError",
    "UnsafeDestinationError",
    "atomic_write",
    "compare_contracts",
    "connector_logger",
    "contract",
    "copernicus_dem",
    "copernicus_sentinel2",
    "crosscheck",
    "ecmwf_ifs",
    "failure_fields",
    "fetch_finished_fields",
    "fetch_started_fields",
    "file_digest",
    "geotiff",
    "grib2",
    "meteofrance_pnt",
    "nasa_hls",
    "netcdf_cf",
    "noaa_goes",
    "output_contract",
    "plausibility",
    "safe_target",
    "stac",
    "write_netcdf",
]
