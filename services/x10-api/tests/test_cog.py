"""COG (GeoTIFF optimisé pour le web) du relief et de l'imagerie : conversion et service.

Le témoin est la voie B : la même grille écrite directement en GeoTIFF. Le COG
converti depuis le NetCDF-CF doit lui être égal au bit, géotransformation
comprise — ce qui attrape un décalage d'un demi-pixel entre centres de
cellule (CF) et coins (GeoTIFF).
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import rasterio
import xarray as xr
from rasterio.crs import CRS
from rasterio.transform import from_origin
from starlette.testclient import TestClient

from x10_api.cog import COG_MEDIA_TYPE, FileRoutes, UnconvertibleFile, convert, convert_all

X0, Y0, RES = 686400.0, 4800000.0, 10.0
LICENCE = "https://creativecommons.org/publicdomain/zero/1.0/"


def _valeurs() -> np.ndarray:
    v = (np.arange(7 * 9, dtype="float32").reshape(7, 9) * 0.25) - 3.0
    v[2, 3] = np.nan
    return v


#: Ce que le rédacteur écrit quand les droits sont instruits.
DROITS = {
    "cdm_data_type": "Image",
    "x10_license_id": "CC0-1.0",
    "contributor_name": "Un concedant",
    "contributor_role": "rightsHolder",
}


def _netcdf(
    chemin: Path,
    *,
    wkt: bool = True,
    licence: bool = True,
    droits: bool = True,
    forme: str | None = "Image",
    pas: int = 1,
) -> Path:
    v = _valeurs()
    x = X0 + RES * (np.arange(9) + 0.5)
    y = Y0 - RES * (np.arange(7) + 0.5)
    crs_attrs: dict[str, object] = {"grid_mapping_name": "transverse_mercator"}
    if wkt:
        crs_attrs["crs_wkt"] = CRS.from_epsg(32631).to_wkt()
    donnees = np.stack([v] * pas) if pas > 1 else v
    dims = ("time", "y", "x") if pas > 1 else ("y", "x")
    coords: dict[str, object] = {
        "x": ("x", x, {"standard_name": "projection_x_coordinate", "units": "m"}),
        "y": ("y", y, {"standard_name": "projection_y_coordinate", "units": "m"}),
    }
    if pas > 1:
        coords["time"] = ("time", pd.date_range("2026-07-24", periods=pas, freq="D"))
    else:
        coords["time"] = ((), np.datetime64("2026-07-24T10:39:26"))
    ds = xr.Dataset(
        {
            "red": (dims, donnees, {"units": "1", "grid_mapping": "crs"}),
            "crs": ((), 0, crs_attrs),
        },
        coords=coords,
        attrs={
            "title": "essai",
            "acknowledgement": "Contains modified test data 2026",
            **({"license": LICENCE} if licence else {}),
            **(DROITS if droits else {}),
        },
    )
    ds.attrs.pop("cdm_data_type", None)
    if forme is not None:
        ds.attrs["cdm_data_type"] = forme
    ds.to_netcdf(chemin, encoding={"red": {"_FillValue": np.float32(np.nan)}})
    return chemin


def _geotiff(chemin: Path) -> Path:
    v = _valeurs()
    with rasterio.open(
        chemin,
        "w",
        driver="GTiff",
        width=9,
        height=7,
        count=1,
        dtype="float32",
        crs=CRS.from_epsg(32631),
        transform=from_origin(X0, Y0, RES, RES),
        nodata=np.nan,
    ) as ds:
        ds.write(v, 1)
    return chemin


def test_le_cog_egale_au_bit_la_fenetre_brute_geotransformation_comprise(tmp_path: Path):
    (cog,) = convert(_netcdf(tmp_path / "s2__x10.nc"), tmp_path / "files")
    temoin = _geotiff(tmp_path / "s2.tif")
    with rasterio.open(cog.path) as a, rasterio.open(temoin) as b:
        assert a.transform == b.transform
        assert a.crs == b.crs
        va, vb = a.read(1), b.read(1)
        assert np.array_equal(np.isnan(va), np.isnan(vb))
        assert np.array_equal(va[~np.isnan(va)], vb[~np.isnan(vb)])
        assert a.dtypes == ("float32",)


def test_le_cog_porte_licence_attribution_unite_et_date(tmp_path: Path):
    (cog,) = convert(_netcdf(tmp_path / "s2__x10.nc"), tmp_path / "files")
    with rasterio.open(cog.path) as ds:
        tags = ds.tags()
        assert tags["license"] == LICENCE
        assert tags["TIFFTAG_COPYRIGHT"] == "Contains modified test data 2026"
        assert tags["TIFFTAG_DATETIME"] == "2026:07:24 10:39:26"
        assert tags["x10_source"] == "s2__x10.nc"
        assert ds.units == ("1",)
        assert ds.descriptions == ("red",)
    assert cog.crs == "EPSG:32631"


def test_le_cog_est_tuile_et_ses_apercus_ne_lissent_pas(tmp_path: Path):
    """Un aperçu au plus proche voisin ne contient que des valeurs du fichier."""
    v = np.arange(1024 * 1024, dtype="float32").reshape(1024, 1024)
    x = 0.5 + np.arange(1024)
    y = 1023.5 - np.arange(1024)
    ds = xr.Dataset(
        {
            "h": (("y", "x"), v, {"units": "m", "grid_mapping": "crs"}),
            "crs": ((), 0, {"crs_wkt": CRS.from_epsg(32631).to_wkt()}),
        },
        coords={"x": ("x", x), "y": ("y", y)},
        attrs={"license": LICENCE, **DROITS},
    )
    ds.to_netcdf(tmp_path / "grand__x10.nc")
    (cog,) = convert(tmp_path / "grand__x10.nc", tmp_path / "files")
    with rasterio.open(cog.path) as src:
        assert src.profile["tiled"]
        assert src.overviews(1)
        apercu = src.read(1, out_shape=(256, 256))
    assert set(np.unique(apercu)) <= set(np.unique(v))


@pytest.mark.parametrize(
    ("options", "cause"),
    [
        ({"wkt": False}, "no crs_wkt"),
        ({"licence": False}, "no license"),
        ({"droits": False}, "rights not instructed"),
        ({"forme": "Grid"}, "cdm_data_type is 'Grid'; only an Image is served"),
        ({"forme": None}, "no cdm_data_type"),
        ({"pas": 2}, "a COG holds one field"),
    ],
)
def test_ce_qui_ne_peut_devenir_un_cog_juste_est_refuse_en_le_nommant(
    tmp_path: Path, options: dict[str, object], cause: str
):
    with pytest.raises(UnconvertibleFile, match=cause):
        convert(_netcdf(tmp_path / "x__x10.nc", **options), tmp_path / "files")  # type: ignore[arg-type]


def _client(tmp_path: Path) -> TestClient:
    fichiers = convert(_netcdf(tmp_path / "s2__x10.nc"), tmp_path / "files")

    async def application(scope, receive, send):  # type: ignore[no-untyped-def]
        raise AssertionError("une requête /files ne doit pas atteindre pygeoapi")

    return TestClient(FileRoutes(application, fichiers, "http://localhost:5000", cors=True))


def test_l_index_dit_type_licence_et_referentiel(tmp_path: Path):
    rep = _client(tmp_path).get("/files")
    assert rep.status_code == 200
    (entree,) = rep.json()["files"]
    assert entree["href"] == "http://localhost:5000/files/s2__x10.tif"
    assert entree["type"] == COG_MEDIA_TYPE
    assert entree["license"] == LICENCE
    assert entree["crs"] == "EPSG:32631"
    assert rep.headers["access-control-allow-origin"] == "*"


def test_une_plage_d_octets_est_servie_seule(tmp_path: Path):
    """C'est ce qui permet à QGIS de ne lire que ce qu'il affiche."""
    client = _client(tmp_path)
    entier = client.get("/files/s2__x10.tif")
    assert entier.status_code == 200
    assert entier.headers["content-type"].startswith("image/tiff")
    partiel = client.get("/files/s2__x10.tif", headers={"Range": "bytes=0-15"})
    assert partiel.status_code == 206
    assert partiel.content == entier.content[:16]


@pytest.mark.parametrize("nom", ["inconnu.tif", "..%2Fs2__x10.nc", "s2__x10.nc"])
def test_un_nom_hors_de_la_liste_n_est_jamais_joint_a_un_chemin(tmp_path: Path, nom: str):
    assert _client(tmp_path).get(f"/files/{nom}").status_code == 404


def _empreinte(chemin: Path) -> str:
    return hashlib.sha256(chemin.read_bytes()).hexdigest()


def test_un_identifiant_deja_attribue_est_refuse_sans_toucher_au_premier_cog(tmp_path: Path):
    """Écrire avant de détecter la collision servirait les octets du second
    fichier sous la licence et le titre du premier."""
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    premier = _netcdf(tmp_path / "a" / "s2__x10.nc")
    second = tmp_path / "b" / "s2__x10.nc"
    with xr.open_dataset(premier) as ds:
        autre = ds.load()
    autre["red"] = autre["red"] + 100.0
    autre.to_netcdf(second)

    (cog,), _ = convert_all([premier], tmp_path / "files")
    empreinte = _empreinte(cog.path)

    fichiers, refuses = convert_all([premier, second], tmp_path / "files")
    assert [f.source for f in fichiers] == [premier]
    assert "'s2__x10' is taken" in refuses[second]
    assert _empreinte(fichiers[0].path) == empreinte


def _toutes_mentions(chemin: Path) -> Path:
    """Une grille en latitude-longitude, que les deux canaux acceptent, et qui
    porte chaque attribut de droits et de provenance."""
    from x10_connectors.rights_attributes import CARRIED_ATTRIBUTES

    lat = np.arange(45.0, 43.0, -0.5)
    lon = np.arange(3.0, 6.0, 0.5)
    ds = xr.Dataset(
        {
            "h": (
                ("latitude", "longitude"),
                np.ones((lat.size, lon.size), "float32"),
                {"units": "m", "grid_mapping": "crs"},
            ),
            "crs": (
                (),
                0,
                {
                    "grid_mapping_name": "latitude_longitude",
                    "crs_wkt": CRS.from_epsg(4326).to_wkt(),
                },
            ),
        },
        coords={
            "latitude": ("latitude", lat, {"units": "degrees_north"}),
            "longitude": ("longitude", lon, {"units": "degrees_east"}),
        },
        attrs={nom: f"valeur de {nom}" for nom in CARRIED_ATTRIBUTES},
    )
    ds.attrs["license"] = LICENCE
    ds.attrs["cdm_data_type"] = "Image"
    ds.to_netcdf(chemin)
    return chemin


def test_chaque_canal_porte_les_memes_droits_et_la_meme_provenance(tmp_path: Path):
    """Le COG et la description OGC API sont deux distributions du même
    fichier : aucune ne publie moins de droits que l'autre."""
    from x10_api import build, describe
    from x10_api.pygeoapi_config import Service
    from x10_connectors.rights_attributes import CARRIED_ATTRIBUTES

    source = _toutes_mentions(tmp_path / "relief__x10.nc")
    with xr.open_dataset(source) as ds:
        attendus = {k: str(ds.attrs[k]) for k in CARRIED_ATTRIBUTES}
    (cog,) = convert(source, tmp_path / "files")
    with rasterio.open(cog.path) as lu:
        balises = lu.tags()
    assert {k: balises.get(k) for k in CARRIED_ATTRIBUTES} == attendus

    c = describe(source)
    service = Service("X10", "http://localhost:5000", "x10", "CC0", "https://exemple.invalid")
    description = build(service, [c])["resources"][c.identifier]["description"]
    absents = [k for k, v in attendus.items() if v not in description]
    assert absents == []


def test_deux_identifiants_qui_ne_different_que_par_la_casse_sont_une_collision(tmp_path: Path):
    """Sur un système de fichiers insensible à la casse, `S2__x10.tif` et
    `s2__x10.tif` sont un seul fichier : le second écraserait le premier."""
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    premier = _netcdf(tmp_path / "a" / "S2__x10.nc")
    second = _netcdf(tmp_path / "b" / "s2__x10.nc")

    fichiers, refuses = convert_all([premier, second], tmp_path / "files")
    assert [f.source for f in fichiers] == [premier]
    assert "'s2__x10' is taken" in refuses[second]
