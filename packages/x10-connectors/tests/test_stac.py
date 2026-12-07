"""STAC et COG : chercher, contrôler l'adresse, lire une fenêtre, rapporter un granule.

Le catalogue et le lecteur sont substitués : aucun test n'atteint le réseau.
Les items reprennent la forme de ceux d'Earth Search relevés le 30/11/2026.
"""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from x10_connectors import copernicus_dem, stac
from x10_connectors.copernicus_sentinel2 import (
    SOURCE,
    SOURCE_RIGHTS,
    Sentinel2Connector,
    Sentinel2Request,
)

pytest.importorskip("rasterio")

HOTE_C1 = "e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com"
HOTE_L2A = "sentinel-cogs.s3.us-west-2.amazonaws.com"
BBOX = (27.90, 36.08, 27.96, 36.13)


def _item(ident: str, hote: str, *, nuages: float, applique: bool | None = None) -> dict[str, Any]:
    proprietes: dict[str, Any] = {
        "datetime": "2023-08-27T08:59:47Z",
        "platform": "sentinel-2a",
        "constellation": "sentinel-2",
        "eo:cloud_cover": nuages,
        "s2:processing_baseline": "05.09",
    }
    if applique is not None:
        proprietes["earthsearch:boa_offset_applied"] = applique
    actif = {"raster:bands": [{"scale": 0.0001, "offset": -0.1, "nodata": 0}]}
    return {
        "id": ident,
        "properties": proprietes,
        "assets": {
            nom: {**actif, "href": f"https://{hote}/{ident}/{nom}.tif"} for nom in ("red", "nir")
        },
    }


class FauxCatalogue:
    def __init__(self, items: dict[str, list[dict[str, Any]]], echecs: tuple[str, ...] = ()):
        self.items = items
        self.echecs = echecs
        self.demandes: list[str] = []

    def search(
        self, origin: stac.Origin, request: stac.StacRequest, *, limit: int
    ) -> list[dict[str, Any]]:
        self.demandes.append(origin.name)
        if origin.name in self.echecs:
            raise RuntimeError(f"{origin.name} is down")
        return self.items.get(origin.name, [])


class FauxLecteur:
    def __init__(self) -> None:
        self.lus: list[str] = []
        self.authentifies: list[bool] = []

    def read(
        self,
        href: str,
        bbox: tuple[float, float, float, float],
        *,
        max_pixels: int,
        authenticated: bool = False,
    ) -> stac.RasterWindow:
        self.lus.append(href)
        self.authentifies.append(authenticated)
        return stac.RasterWindow(
            data=np.array([[1864, 1864], [0, 1900]], dtype="uint16"),
            crs="EPSG:32635",
            transform=(10.0, 0.0, 582440.0, 0.0, -10.0, 3997560.0),
            nodata=0,
            scale=0.0001,
            offset=-0.1,
            dtype="uint16",
        )


def _connecteur(
    tmp_path: Path, catalogue: FauxCatalogue, **requete: Any
) -> tuple[Sentinel2Connector, FauxLecteur]:
    lecteur = FauxLecteur()
    parametres = {"bbox": BBOX, "start": "2023-08-27", "end": "2023-08-27", "bands": ("red",)}
    return (
        Sentinel2Connector(
            tmp_path,
            Sentinel2Request(**{**parametres, **requete}),
            catalogue=catalogue,
            reader=lecteur,
        ),
        lecteur,
    )


# --- L'adresse d'actif est une entrée ------------------------------------------


def test_une_adresse_https_chez_un_hote_admis_passe() -> None:
    href = f"https://{HOTE_C1}/a/B04.tif"
    assert stac.checked_href(href, (HOTE_C1,)) == href


@pytest.mark.parametrize(
    "href",
    [
        f"http://{HOTE_C1}/a/B04.tif",
        "file:///etc/passwd",
        f"https://{HOTE_C1}.attaquant.example/a.tif",
        "https://autre.example/a.tif",
    ],
)
def test_une_adresse_hors_regle_est_refusee(href: str) -> None:
    with pytest.raises(stac.UntrustedHrefError):
        stac.checked_href(href, (HOTE_C1,))


def test_le_message_de_refus_ne_porte_pas_la_chaine_de_requete() -> None:
    """Une URL signée porte l'identité du compte en paramètre (X10-DIV-0026)."""
    with pytest.raises(stac.UntrustedHrefError) as erreur:
        stac.checked_href("http://hote.example/a.tif?A-userid=quelquun&Signature=x", ())
    assert "A-userid" not in str(erreur.value)


# --- La requête -------------------------------------------------------------------


@pytest.mark.parametrize(
    "requete",
    [
        {"bbox": (28.0, 36.0, 27.0, 37.0)},
        {"bbox": (27.0, 37.0, 28.0, 36.0)},
        {"bands": ()},
        {"bands": ("red", "red")},
        {"max_items": 0},
    ],
)
def test_une_requete_mal_formee_est_refusee(requete: dict[str, Any]) -> None:
    base = {"bbox": BBOX, "start": "2023-08-27", "end": "2023-08-27", "bands": ("red",)}
    with pytest.raises(ValueError):
        stac.StacRequest(**{**base, **requete})


def test_une_bande_ou_une_origine_inconnue_est_refusee_a_la_construction(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Unknown band"):
        _connecteur(tmp_path, FauxCatalogue({}), bands=("B04",))
    with pytest.raises(ValueError, match="Unknown origin"):
        _connecteur(tmp_path, FauxCatalogue({}), origins=("ailleurs",))


# --- Le connecteur ---------------------------------------------------------------


def test_l_item_le_moins_nuageux_est_retenu(tmp_path: Path) -> None:
    catalogue = FauxCatalogue(
        {
            "earth-search-c1": [
                _item("NUAGEUX", HOTE_C1, nuages=40),
                _item("CLAIR", HOTE_C1, nuages=2),
            ]
        }
    )
    connecteur, lecteur = _connecteur(tmp_path, catalogue)
    resultat = connecteur.fetch()
    assert resultat.origin == "earth-search-c1"
    assert lecteur.lus == [f"https://{HOTE_C1}/CLAIR/red.tif"]
    assert resultat.retrieval is not None
    assert resultat.retrieval.selection["items"] == ["CLAIR"]
    assert resultat.retrieval.rights == SOURCE_RIGHTS


def test_le_granule_porte_les_deux_declarations(tmp_path: Path) -> None:
    rasterio = pytest.importorskip("rasterio")
    catalogue = FauxCatalogue({"earth-search-l2a": [_item("X", HOTE_L2A, nuages=1, applique=True)]})
    connecteur, _ = _connecteur(tmp_path, catalogue, origins=("earth-search-l2a",))
    resultat = connecteur.fetch()
    assert resultat.retrieval is not None
    (chemin,) = resultat.retrieval.artefacts
    with rasterio.open(chemin) as granule:
        assert granule.scales == (0.0001,)
        assert granule.offsets == (-0.1,)
        balises = granule.tags()
    assert balises["X10_CATALOGUE_OFFSET"] == "-0.1"
    assert balises["X10_CATALOGUE_OFFSET_APPLIED"] == "True"
    assert balises["X10_COLLECTION"] == "sentinel-2-l2a"
    assert balises["X10_PROPERTY_S2_PROCESSING_BASELINE"] == "05.09"
    assert balises["X10_STANDARD_NAME"] == "surface_bidirectional_reflectance"


def test_une_origine_en_echec_passe_la_main_a_la_suivante(tmp_path: Path) -> None:
    catalogue = FauxCatalogue(
        {"earth-search-l2a": [_item("X", HOTE_L2A, nuages=1)]}, echecs=("earth-search-c1",)
    )
    connecteur, _ = _connecteur(tmp_path, catalogue)
    assert connecteur.fetch().origin == "earth-search-l2a"
    assert catalogue.demandes == ["earth-search-c1", "earth-search-l2a"]


def test_une_origine_imposee_interdit_la_bascule(tmp_path: Path) -> None:
    catalogue = FauxCatalogue(
        {"earth-search-l2a": [_item("X", HOTE_L2A, nuages=1)]}, echecs=("earth-search-c1",)
    )
    connecteur, _ = _connecteur(tmp_path, catalogue, origins=("earth-search-c1",))
    with pytest.raises(stac.StacError, match="Every origin failed"):
        connecteur.fetch()


def test_un_actif_chez_un_hote_non_admis_n_est_jamais_lu(tmp_path: Path) -> None:
    """Un catalogue qui renverrait vers un autre hôte ne fait pas lire GDAL."""
    catalogue = FauxCatalogue({"earth-search-c1": [_item("X", "ailleurs.example", nuages=1)]})
    connecteur, lecteur = _connecteur(tmp_path, catalogue, origins=("earth-search-c1",))
    with pytest.raises(stac.StacError, match="UntrustedHrefError"):
        connecteur.fetch()
    assert lecteur.lus == []


def test_le_plafond_de_volume_arrete_et_ne_laisse_rien(tmp_path: Path) -> None:
    catalogue = FauxCatalogue({"earth-search-c1": [_item("X", HOTE_C1, nuages=1)]})
    connecteur, _ = _connecteur(
        tmp_path, catalogue, origins=("earth-search-c1",), bands=("red", "nir")
    )
    connecteur.max_bytes = 10
    with pytest.raises(stac.StacError, match="ceiling"):
        connecteur.fetch()
    assert list(tmp_path.glob("*.tif")) == []


def test_aucun_item_est_un_echec_nomme(tmp_path: Path) -> None:
    connecteur, _ = _connecteur(tmp_path, FauxCatalogue({}), origins=("earth-search-c1",))
    with pytest.raises(stac.StacError, match="No item"):
        connecteur.fetch()


# --- L'octet magique ---------------------------------------------------------------


class _Reponse(io.BytesIO):
    def __init__(self, corps: bytes, genre: str) -> None:
        super().__init__(corps)
        self.status = 200
        self.headers = {"Content-Type": genre}

    def __enter__(self) -> _Reponse:
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def geturl(self) -> str:
        return "https://signee.example/a.tif?Signature=x"


class _Ouvreur:
    def __init__(self, reponse: _Reponse) -> None:
        self.reponse = reponse

    def open(self, *args: object, **kwargs: object) -> _Reponse:
        return self.reponse


def _servir(monkeypatch: pytest.MonkeyPatch, corps: bytes, genre: str) -> None:
    monkeypatch.setattr(
        stac.urllib.request, "build_opener", lambda *a: _Ouvreur(_Reponse(corps, genre))
    )


def test_une_page_de_connexion_en_200_n_est_pas_un_tiff(monkeypatch: pytest.MonkeyPatch) -> None:
    """X10-DIV-0023 : le statut seul ne dit pas qu'une image est arrivée."""
    _servir(monkeypatch, b"<!DOCTYPE html>", "text/html; charset=UTF-8")
    with pytest.raises(stac.NotATiffError, match="not a TIFF"):
        stac.tiff_magic("https://hote.example/a.tif", None)


def test_un_tiff_passe_le_controle(monkeypatch: pytest.MonkeyPatch) -> None:
    _servir(monkeypatch, b"II*\x00\x08\x00\x00\x00", "image/tiff")
    stac.tiff_magic("https://hote.example/a.tif", None)


# --- Les redirections (relecture du 01/12/2026) -----------------------------------


def _rediriger(vers: str, *, jeton: bool = True) -> object:
    import urllib.request
    from http.client import HTTPMessage

    gestionnaire = stac._Redirections()
    entetes = {"Authorization": "Bearer secret"} if jeton else {}
    requete = urllib.request.Request("https://depart.example/a.tif", headers=entetes)
    return gestionnaire.redirect_request(requete, io.BytesIO(), 302, "Found", HTTPMessage(), vers)


@pytest.mark.parametrize(
    "cible", ["http://ailleurs.example/a.tif", "https://169.254.169.254/latest/meta-data"]
)
def test_une_redirection_hors_https_ou_vers_une_adresse_privee_est_refusee(
    cible: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        stac.socket, "getaddrinfo", lambda h, p: [(0, 0, 0, "", ("169.254.169.254", p))]
    )
    with pytest.raises(stac.UntrustedHrefError, match="Redirection refused"):
        _rediriger(cible)


def test_le_jeton_ne_franchit_pas_un_changement_d_hote(monkeypatch: pytest.MonkeyPatch) -> None:
    """Comme curl : la NASA redirige vers une URL signée qui n'en a pas besoin."""
    monkeypatch.setattr(stac.socket, "getaddrinfo", lambda h, p: [(0, 0, 0, "", ("8.8.8.8", p))])
    suivante = _rediriger("https://signee.example/a.tif?Signature=x")
    assert suivante is not None
    assert not suivante.has_header("Authorization")


def test_le_jeton_n_est_envoye_qu_a_l_origine_qui_l_exige(tmp_path: Path) -> None:
    catalogue = FauxCatalogue({"earth-search-c1": [_item("X", HOTE_C1, nuages=1)]})
    connecteur, lecteur = _connecteur(tmp_path, catalogue, origins=("earth-search-c1",))
    connecteur.fetch()
    assert lecteur.authentifies == [False]


def test_l_erreur_finale_ne_porte_pas_d_url_signee(tmp_path: Path) -> None:
    """Le journal était rédigé, le message levé ne l'était pas."""

    class LecteurBavard(FauxLecteur):
        def read(self, href: str, *a: object, **k: object) -> stac.RasterWindow:
            raise RuntimeError(f"'/vsicurl/{href}?X-Amz-Signature=secret' not recognized")

    catalogue = FauxCatalogue({"earth-search-c1": [_item("X", HOTE_C1, nuages=1)]})
    connecteur = Sentinel2Connector(
        tmp_path,
        Sentinel2Request(
            bbox=BBOX,
            start="2023-08-27",
            end="2023-08-27",
            bands=("red",),
            origins=("earth-search-c1",),
        ),
        catalogue=catalogue,
        reader=LecteurBavard(),
    )
    with pytest.raises(stac.StacError) as erreur:
        connecteur.fetch()
    assert "X-Amz-Signature" not in str(erreur.value)


def test_une_adresse_s3_d_un_compartiment_declare_est_reecrite() -> None:
    origine = stac.Origin(
        name="o",
        api_url="https://api.example",
        collection="c",
        allowed_hosts=("seau.example",),
        host="h",
        s3_https={"seau": "https://seau.example"},
    )
    assert stac._https("s3://seau/dossier/a.tif", origine) == "https://seau.example/dossier/a.tif"
    assert stac._https("s3://autre/a.tif", origine) == "s3://autre/a.tif"


def test_la_source_sentinel2_declare_ses_deux_origines_dans_l_ordre() -> None:
    assert [o.name for o in SOURCE.origins] == ["earth-search-c1", "earth-search-l2a"]
    assert SOURCE.rights.attribution == "Contains modified Copernicus Sentinel data [Year]"


def test_chaque_bande_declaree_emet_un_nom_de_la_table_cf() -> None:
    """Un nom standard hors de `CF_IMAGERY` serait retiré à la normalisation."""
    from x10_connectors.geotiff import CF_IMAGERY

    for bande in SOURCE.bands:
        assert bande.standard_name in CF_IMAGERY
        assert bande.units == CF_IMAGERY[bande.standard_name]


def test_l_environnement_gdal_s_ouvre_sans_reseau_et_sans_jeton() -> None:
    """Un type d'option refusé par `rasterio` ne s'était vu qu'au premier accès réel ;
    et depuis le 03/12/2026, aucune option GDAL ne porte plus le jeton."""
    import rasterio
    from pydantic import SecretStr

    with stac.GdalReader(SecretStr("jeton-factice"))._environnement():
        options = rasterio.env.getenv()
    assert "GDAL_HTTP_BEARER" not in options
    assert "jeton-factice" not in repr(options)


def test_gdal_lit_l_adresse_finale_sans_jamais_recevoir_le_jeton(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Relecture de sécurité du 03/12/2026 : GDAL ne suit plus de redirection
    d'un hôte authentifié, et ne détient jamais l'identifiant."""
    import rasterio
    from pydantic import SecretStr

    vu: dict[str, object] = {}
    monkeypatch.setattr(
        stac, "tiff_magic", lambda href, jeton: "https://signee.example/final.tif?Signature=x"
    )

    def ouvrir(chemin: str, **_: object) -> None:
        vu["chemin"] = chemin
        vu["options"] = repr(rasterio.env.getenv())
        raise RuntimeError("arrêt du test")

    monkeypatch.setattr(rasterio, "open", ouvrir)
    with pytest.raises(RuntimeError, match="arrêt"):
        stac.GdalReader(SecretStr("jeton-factice")).read(
            "https://depart.example/a.tif", BBOX, max_pixels=10, authenticated=True
        )
    assert vu["chemin"] == "https://signee.example/final.tif?Signature=x"
    assert "jeton-factice" not in str(vu["options"])


def test_le_lecteur_refuse_d_etre_serialise() -> None:
    import pickle

    from pydantic import SecretStr

    with pytest.raises(TypeError, match="must not be pickled"):
        pickle.dumps(stac.GdalReader(SecretStr("jeton-factice")))


def test_un_refus_http_ne_garde_pas_l_url_signee_en_contexte(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import urllib.error
    from email.message import Message

    class Refus:
        def open(self, *a: object, **k: object) -> object:
            raise urllib.error.HTTPError(
                "https://signee.example/a.tif?A-userid=quelquun", 403, "Forbidden", Message(), None
            )

    monkeypatch.setattr(stac.urllib.request, "build_opener", lambda *a: Refus())
    with pytest.raises(stac.NotATiffError) as erreur:
        stac.tiff_magic("https://depart.example/a.tif", None)
    assert erreur.value.__context__ is None
    assert "A-userid" not in str(erreur.value)


def test_le_relief_reecrit_l_adresse_s3_et_la_lit_en_https(tmp_path: Path) -> None:
    from x10_connectors.copernicus_dem import CopernicusDemConnector, CopernicusDemRequest

    item = {
        "id": "Copernicus_DSM_COG_10_N36_00_E027_00_DEM",
        "properties": {"datetime": "2021-04-22T00:00:00Z", "platform": "tandem-x"},
        "assets": {
            "data": {
                "href": "s3://copernicus-dem-30m/Copernicus_DSM_COG_10_N36_00_E027_00_DEM/a.tif",
                "raster:bands": [{"data_type": "float32", "unit": "meter"}],
            }
        },
    }
    lecteur = FauxLecteur()
    connecteur = CopernicusDemConnector(
        tmp_path,
        CopernicusDemRequest(bbox=BBOX, bands=("elevation",)),
        catalogue=FauxCatalogue({"earth-search": [item]}),
        reader=lecteur,
    )
    resultat = connecteur.fetch()
    assert lecteur.lus == [
        "https://copernicus-dem-30m.s3.amazonaws.com/Copernicus_DSM_COG_10_N36_00_E027_00_DEM/a.tif"
    ]
    assert resultat.retrieval is not None
    assert resultat.retrieval.license == "LicenseRef-Copernicus-DEM"
    assert resultat.retrieval.rights == copernicus_dem.SOURCE_RIGHTS
    assert resultat.retrieval.cdm_data_type == "Image"


def test_les_droits_du_relief_reprennent_l_article_6_mot_pour_mot() -> None:
    """Annexe CSCDA de l'ESA, version du 15/02/2024 : l'avis 6(b) d'une donnée
    modifiée, la phrase 6(c), et le producteur que la licence désigne."""
    droits = copernicus_dem.SOURCE_RIGHTS
    assert droits.attribution == (
        "produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence "
        "and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; "
        "all rights reserved"
    )
    assert droits.disclaimer is not None and droits.disclaimer.startswith(
        "The organisations in charge of the Copernicus programme"
    )
    assert [t.split(":")[0] for t in droits.additional_terms] == [
        "Copernicus WorldDEM-30 licence, Article 6(d)",
        "Copernicus WorldDEM-30 licence, Article 6(e)",
    ]
    assert droits.producer.name == "Airbus Defence and Space GmbH"
    assert droits.licensor.name == "European Space Agency (ESA)"


def test_le_relief_emet_une_altitude_deja_physique() -> None:
    from x10_connectors.copernicus_dem import SOURCE as RELIEF
    from x10_connectors.geotiff import CF_IMAGERY

    (bande,) = RELIEF.bands
    assert bande.standard_name in CF_IMAGERY
    assert not bande.requires_declared_scale


def test_une_periode_se_donne_entiere_ou_pas_du_tout() -> None:
    with pytest.raises(ValueError, match="together"):
        stac.StacRequest(bbox=BBOX, start="2023-08-27", bands=("red",))
    assert stac.StacRequest(bbox=BBOX, bands=("red",)).start is None


def test_hls_envoie_le_jeton_a_son_origine(tmp_path: Path) -> None:
    from x10_connectors.nasa_hls import CREDENTIAL, HlsL30Connector, HlsL30Request

    hote = "data.lpdaac.earthdatacloud.nasa.gov"
    item = {
        "id": "HLS.L30.T35SNA.2023215T084619.v2.0",
        "properties": {"datetime": "2023-08-03T08:46:19.198Z", "eo:cloud_cover": 0},
        "assets": {"B04": {"href": f"https://{hote}/lp-prod-protected/HLSL30.020/a/B04.tif"}},
    }
    from pydantic import SecretStr

    lecteur = FauxLecteur()
    requete = HlsL30Request(bbox=BBOX, start="2023-08-01", end="2023-08-31", bands=("red",))
    HlsL30Connector(
        tmp_path,
        requete,
        catalogue=FauxCatalogue({"lpcloud": [item]}),
        reader=lecteur,
        token=SecretStr("jeton-factice"),
    ).fetch()
    assert lecteur.authentifies == [True]
    assert CREDENTIAL == ("earthdata", "token")

    # Sans jeton : refus nommé, et aucune lecture tentée.
    lecteur_sans = FauxLecteur()
    with pytest.raises(stac.StacError, match="MissingTokenError"):
        HlsL30Connector(
            tmp_path / "sans",
            requete,
            catalogue=FauxCatalogue({"lpcloud": [item]}),
            reader=lecteur_sans,
        ).fetch()
    assert lecteur_sans.lus == []


def test_le_jeton_ne_suit_pas_un_changement_de_port(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(stac.socket, "getaddrinfo", lambda h, p: [(0, 0, 0, "", ("8.8.8.8", p))])
    suivante = _rediriger("https://depart.example:8443/a.tif")
    assert suivante is not None
    assert not suivante.has_header("Authorization")


def test_une_cle_s3_avec_requete_est_refusee() -> None:
    origine = stac.Origin(
        name="o",
        api_url="https://api.example",
        collection="c",
        allowed_hosts=("seau.example",),
        host="h",
        s3_https={"seau": "https://seau.example"},
    )
    with pytest.raises(stac.UntrustedHrefError):
        stac._https("s3://seau/a.tif?versionId=1", origine)


def test_le_jeton_est_retire_sur_un_passage_en_http_d_un_meme_hote() -> None:
    """Le passage en `http` est refusé avant même la question du jeton."""
    with pytest.raises(stac.UntrustedHrefError):
        _rediriger("http://depart.example/a.tif")


def test_le_jeton_reste_sur_une_redirection_vers_la_meme_origine(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(stac.socket, "getaddrinfo", lambda h, p: [(0, 0, 0, "", ("8.8.8.8", p))])
    suivante = _rediriger("https://depart.example/autre.tif")
    assert suivante is not None
    assert suivante.has_header("Authorization")


def test_la_requete_de_controle_porte_le_jeton_sans_le_montrer() -> None:
    from pydantic import SecretStr

    requete = stac._requete_de_controle("https://h.example/a.tif", SecretStr("jeton-factice"))
    assert requete.get_header("Authorization") == "Bearer jeton-factice"
    assert "jeton-factice" not in repr(requete)
    assert (
        stac._requete_de_controle("https://h.example/a.tif", None).get_header("Authorization")
        is None
    )
