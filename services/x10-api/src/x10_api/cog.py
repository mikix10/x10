"""Servir le relief et l'imagerie en COG, que les clients SIG lisent par URL.

**Pourquoi.** pygeoapi refuse les grilles projetées et les fichiers datés sans
axe temporel ; un client SIG lit en revanche un GeoTIFF optimisé pour le web
(COG) par plages d'octets, sans rien télécharger d'autre que ce qu'il
affiche. Mesuré le 04/12/2026 : le fichier X10 d'un relief et d'une image
Sentinel-2 est lu exactement par QGIS, référentiel reconnu
(`docs/exposition-ogc.md`, section « Relief et imagerie »).

**La conversion se fait à la diffusion, depuis le NetCDF X10** : le COG porte
les valeurs normalisées, les mêmes que les canaux EDR et Coverages, et le
stockage n'est pas dédoublé — « la fidélité au stockage, l'adaptation à la
diffusion » (`docs/formats-de-sortie.md`).

**Le COG est réservé aux images**, et la clé est la **forme** que le
connecteur déclare, l'attribut `cdm_data_type` d'ACDD : `Image` est admise,
`Grid` est refusée, et son absence aussi. Un COG perd ce qu'une grille de
modèle porte — heure de réseau et échéance distinctes, `cell_methods`,
axes —, et la grille se sert par Coverages et EDR. La clé n'est pas le
domaine physique : une image de nuages est de la météo et une `Image`.

**Ce qui est refusé, en le nommant** :
- un fichier sans `crs_wkt` : le COG n'aurait pas de référentiel déclaré, et
  GDAL en reconstruirait un depuis des coordonnées qu'il comprend mal (les
  angles de balayage de GOES, lus comme des mètres) ;
- un fichier sans licence, ou dont les droits n'ont pas été instruits ;
- un fichier qui ne se déclare pas `Image` ;
- une variable à plus de deux dimensions utiles (plusieurs pas, plusieurs
  niveaux) : un COG est une image, la découper serait choisir pour le client ;
- une grille au-delà de `MAX_CELLS` cellules ;
- un identifiant déjà servi : le refus tombe avant toute écriture, et le
  fichier déjà attribué n'est pas touché.

**Les aperçus réduits sont calculés au plus proche voisin**, jamais par
moyenne ni interpolation : une valeur d'aperçu est toujours une valeur du
fichier (C3 : on ne lisse pas une donnée mesurée sans le dire).
"""

from __future__ import annotations

import re
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from pathlib import Path

from x10_api.coverage_query import ASGIApp, Receive, Scope, Send
from x10_connectors.rights_attributes import CARRIED_ATTRIBUTES, missing_rights

#: Le type de média d'un COG, tel que le nomme OGC API - Coverages.
COG_MEDIA_TYPE = "image/tiff; application=geotiff; profile=cloud-optimized"
#: Plafond de cellules par variable : la conversion lit la grille en mémoire.
MAX_CELLS = 100_000_000
#: La seule forme servie en COG (ACDD `cdm_data_type`).
IMAGE = "Image"
_SAFE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
#: Attributs globaux recopiés dans les métadonnées du COG : la liste que le
#: rédacteur écrit et que les autres canaux publient, à l'identique.
_CARRIED = CARRIED_ATTRIBUTES


class UnconvertibleFile(ValueError):
    """Le fichier ne peut pas devenir un COG juste ; le message dit pourquoi."""


@dataclass(frozen=True)
class CogFile:
    """Un COG servi : d'où il vient, ce qu'il porte, où il est écrit."""

    identifier: str
    source: Path
    variable: str
    path: Path
    title: str
    license: str
    crs: str
    units: str | None


def _datetime_tag(value: str) -> str | None:
    """`2026-07-24T10:39:26.296` → `2026:07:24 10:39:26`, la forme de TIFF."""
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2}):(\d{2})", value.strip())
    return f"{m[1]}:{m[2]}:{m[3]} {m[4]}:{m[5]}:{m[6]}" if m else None


def _instant(source: Path) -> str | None:
    """L'instant d'une coordonnée `time` scalaire, en UTC, s'il y en a une."""
    import numpy as np
    import xarray as xr

    with xr.open_dataset(source, engine="netcdf4") as ds:
        if "time" in ds.coords and ds["time"].ndim == 0:
            return str(np.datetime_as_string(ds["time"].values, unit="s"))
    return None


def convert(
    source: Path, workdir: Path, *, taken: Collection[str] = frozenset()
) -> tuple[CogFile, ...]:
    """Écrire un COG par variable de `source` dans `workdir`, ou lever la cause.

    **Tout est vérifié avant la première écriture**, identifiants compris :
    un identifiant de `taken` est déjà servi, sous la licence et le titre
    d'un autre fichier. L'écraser servirait les octets de celui-ci sous les
    droits de celui-là, sans que rien ne le signale (C1). `taken` tient les
    identifiants **sans casse** (`str.casefold`).
    """
    import rasterio
    from rasterio.io import MemoryFile
    from rasterio.shutil import copy

    with rasterio.open(source) as top:
        tags = top.tags()
        layers = list(top.subdatasets) or [str(source)]
    globals_ = {
        k.removeprefix("NC_GLOBAL#"): v for k, v in tags.items() if k.startswith("NC_GLOBAL#")
    }
    licence = globals_.get("license")
    if not licence:
        raise UnconvertibleFile(f"{source.name}: no license attribute.")
    if missing := missing_rights(globals_):
        raise UnconvertibleFile(
            f"{source.name}: rights not instructed (no {', '.join(missing)}); "
            "data without instructed rights is not exposed."
        )
    form = globals_.get("cdm_data_type")
    if form != IMAGE:
        declared = f"cdm_data_type is {form!r}" if form else "no cdm_data_type"
        raise UnconvertibleFile(
            f"{source.name}: {declared}; only an {IMAGE} is served as a COG, "
            "a Grid through OGC API Coverages and EDR."
        )
    if not any(k.endswith("#crs_wkt") for k in tags):
        raise UnconvertibleFile(
            f"{source.name}: no crs_wkt; a COG would carry no declared reference system."
        )
    planned: list[tuple[str, str, str]] = []
    for layer in layers:
        with rasterio.open(layer) as ds:
            variable = ds.tags(1).get("NETCDF_VARNAME") or layer.rsplit(":", 1)[-1]
            identifier = f"{source.stem}__{variable}" if len(layers) > 1 else source.stem
            if not _SAFE.match(identifier):
                raise UnconvertibleFile(f"{source.name}: {identifier!r} is not a safe name.")
            # Comparé sans la casse : sur un système de fichiers qui l'ignore
            # (Windows, macOS), `S2.tif` et `s2.tif` sont un seul fichier.
            key = identifier.casefold()
            if key in taken or key in (p[1].casefold() for p in planned):
                raise UnconvertibleFile(f"{source.name}: file identifier {identifier!r} is taken.")
            if ds.count != 1:
                raise UnconvertibleFile(
                    f"{source.name}: {variable} has {ds.count} layers (time or level); "
                    "a COG holds one field."
                )
            if ds.width * ds.height > MAX_CELLS:
                raise UnconvertibleFile(f"{source.name}: {variable} exceeds {MAX_CELLS} cells.")
            if ds.crs is None:
                raise UnconvertibleFile(f"{source.name}: GDAL reads no reference system.")
        planned.append((layer, identifier, variable))
    instant = _instant(source)
    stamp = _datetime_tag(instant) if instant else None
    out: list[CogFile] = []
    for layer, identifier, variable in planned:
        with rasterio.open(layer) as ds:
            band_tags = ds.tags(1)
            values = ds.read(1)
            profile = {
                "driver": "GTiff",
                "width": ds.width,
                "height": ds.height,
                "count": 1,
                "dtype": values.dtype,
                "crs": ds.crs,
                "transform": ds.transform,
                "nodata": ds.nodata,
            }
            crs_name = ds.crs.to_string()
        units = band_tags.get("units")
        dataset_tags = {k: globals_[k] for k in _CARRIED if k in globals_}
        dataset_tags["x10_source"] = source.name
        dataset_tags["x10_variable"] = variable
        dataset_tags["TIFFTAG_COPYRIGHT"] = globals_.get("acknowledgement") or licence
        if stamp:
            dataset_tags["TIFFTAG_DATETIME"] = stamp
            dataset_tags["x10_time"] = str(instant)
        band = {k: band_tags[k] for k in ("units", "long_name", "standard_name") if k in band_tags}
        target = workdir / f"{identifier}.tif"
        workdir.mkdir(parents=True, exist_ok=True)
        with MemoryFile() as memory:
            with memory.open(**profile) as tmp:
                tmp.write(values, 1)
                tmp.update_tags(**dataset_tags)
                tmp.update_tags(1, **band)
                if units:
                    tmp.set_band_unit(1, units)
                tmp.set_band_description(1, variable)
            with memory.open() as ready:
                copy(
                    ready,
                    target,
                    driver="COG",
                    COMPRESS="DEFLATE",
                    RESAMPLING="NEAREST",
                    OVERVIEW_RESAMPLING="NEAREST",
                    BLOCKSIZE=512,
                )
        out.append(
            CogFile(
                identifier=identifier,
                source=source,
                variable=variable,
                path=target,
                title=f"{globals_.get('title', source.stem)} — {variable}",
                license=licence,
                crs=crs_name,
                units=units,
            )
        )
    return tuple(out)


def convert_all(
    sources: Iterable[Path], workdir: Path
) -> tuple[tuple[CogFile, ...], dict[Path, str]]:
    """Convertir chaque NetCDF trouvé ; un refus est gardé avec sa cause."""
    files: list[CogFile] = []
    refused: dict[Path, str] = {}
    seen: set[str] = set()
    for source in sources:
        for file in sorted(source.rglob("*.nc")) if source.is_dir() else [source]:
            try:
                converted = convert(file, workdir, taken=seen)
            except UnconvertibleFile as error:
                refused[file] = str(error)
                continue
            seen.update(cog.identifier.casefold() for cog in converted)
            files.extend(converted)
    return tuple(files), refused


class FileRoutes:
    """Intergiciel ASGI : sert `/files` et `/files/{id}.tif`, passe le reste.

    Un fichier n'est servi que s'il figure dans la liste convertie : le nom
    demandé n'est **jamais** joint à un chemin, il est cherché dans un
    dictionnaire. `FileResponse` honore les requêtes `Range`, qui permettent
    au client de ne lire que ce qu'il affiche.
    """

    def __init__(
        self, app: ASGIApp, files: Iterable[CogFile], base_url: str, *, cors: bool
    ) -> None:
        self.app = app
        self.files = {f"{f.identifier}.tif": f for f in files}
        self.base_url = base_url.rstrip("/")
        self.cors = cors

    def index(self) -> dict[str, object]:
        return {
            "files": [
                {
                    "id": f.identifier,
                    "title": f.title,
                    "href": f"{self.base_url}/files/{name}",
                    "type": COG_MEDIA_TYPE,
                    "license": f.license,
                    "crs": f.crs,
                    "units": f.units,
                    "source": f.source.name,
                    "variable": f.variable,
                }
                for name, f in sorted(self.files.items())
            ]
        }

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = scope.get("path", "") if scope.get("type") == "http" else ""
        prefix = scope.get("root_path", "")
        if prefix and path.startswith(prefix):
            path = path[len(prefix) :]
        if path.rstrip("/") == "/files" or path.startswith("/files/"):
            from starlette.responses import FileResponse, JSONResponse, Response

            headers = {"access-control-allow-origin": "*"} if self.cors else {}
            name = path[len("/files/") :] if path.startswith("/files/") else ""
            response: Response
            if not name:
                response = JSONResponse(self.index(), headers=headers)
            elif name in self.files:
                response = FileResponse(
                    self.files[name].path, media_type=COG_MEDIA_TYPE, headers=headers
                )
            else:
                response = JSONResponse(
                    {"code": "NotFound", "description": "no such file; see /files"},
                    status_code=404,
                    headers=headers,
                )
            await response(scope, receive, send)
            return
        await self.app(scope, receive, send)


__all__ = [
    "COG_MEDIA_TYPE",
    "MAX_CELLS",
    "CogFile",
    "FileRoutes",
    "UnconvertibleFile",
    "convert",
    "convert_all",
]
