"""La session face à un granule GeoTIFF : aiguillage par format, verdict par perte.

Le verdict suit ce qui est **perdu**, pas ce qui est signalé : l'eau écrêtée
par l'hôte rend `PARTIAL`, une contradiction tranchée par le fichier laisse
`COMPLETE`.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from x10_client.report import Verdict
from x10_client.session import Session

pytest.importorskip("rasterio")

from x10_connectors.stac import RasterWindow, write_granule

BALISES = {
    "BAND": "red",
    "STANDARD_NAME": "surface_bidirectional_reflectance",
    "UNITS": "1",
    "DATETIME": "2023-08-27T08:59:47Z",
    "CATALOGUE_SCALE": "0.0001",
    "CATALOGUE_OFFSET": "-0.1",
    "REQUIRES_DECLARED_SCALE": "true",
}


def _granule(chemin: Path, donnees: np.ndarray, **balises: str) -> Path:
    write_granule(
        RasterWindow(
            data=donnees,
            crs="EPSG:32635",
            transform=(10.0, 0.0, 499980.0, 0.0, -10.0, 4100040.0),
            nodata=0,
            scale=1.0,
            offset=0.0,
            dtype=str(donnees.dtype),
        ),
        chemin,
        {**BALISES, **balises},
    )
    return chemin


@pytest.fixture
def session(tmp_path: Path) -> Session:
    return Session.from_env({"X10_DESTINATION": str(tmp_path / "sortie")})


def test_l_eau_ecretee_rend_un_granule_partiel_et_nomme_la_perte(
    session: Session, tmp_path: Path
) -> None:
    eau = np.array([[1, 1, 1], [1, 1, 40]], dtype="uint16")
    rapport = session.normalise_granule(
        _granule(tmp_path / "eau.tif", eau, CATALOGUE_OFFSET_APPLIED="True")
    )
    assert rapport.verdict is Verdict.PARTIAL
    assert "clipped" in rapport.reason
    assert "X10-DIV-0021" in rapport.reason
    assert len(rapport.outputs) == len(rapport.output_digests) == 1
    assert rapport.outputs[0].suffix == ".nc"


def test_une_terre_decalee_et_signalee_reste_complete(session: Session, tmp_path: Path) -> None:
    terre = np.array([[864, 900], [800, 864]], dtype="uint16")
    rapport = session.normalise_granule(
        _granule(tmp_path / "terre.tif", terre, CATALOGUE_OFFSET_APPLIED="True")
    )
    assert rapport.verdict is Verdict.COMPLETE
    assert "X10-DIV-0021" in rapport.reason
    assert rapport.contract is not None


def test_un_compte_sans_echelle_declaree_est_partiel(session: Session, tmp_path: Path) -> None:
    terre = np.array([[864, 900], [800, 864]], dtype="uint16")
    balises = {"CATALOGUE_SCALE": "", "CATALOGUE_OFFSET": ""}
    rapport = session.normalise_granule(_granule(tmp_path / "nu.tif", terre, **balises))
    assert rapport.verdict is Verdict.PARTIAL
    assert "without a standard name" in rapport.reason


def test_le_client_resout_le_jeton_de_l_utilisateur_et_le_transmet(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Le client résout, le connecteur reçoit — le connecteur ne lit rien."""
    from x10_client import credentials as module

    from x10_connectors import HlsL30Request

    monkeypatch.setitem(module.ENVIRONMENT, "earthdata", {"token": "X10_EARTHDATA_TOKEN"})
    session = Session.from_env(
        {"X10_DESTINATION": str(tmp_path), "X10_EARTHDATA_TOKEN": "jeton-factice-de-test"}
    )
    connecteur = session._connector(HlsL30Request(bbox=(27.9, 36.08, 27.96, 36.13), bands=("red",)))
    jeton = connecteur.reader._token  # type: ignore[attr-defined]
    assert jeton is not None
    assert jeton.get_secret_value() == "jeton-factice-de-test"


def test_la_comparaison_de_deux_origines_impose_une_origine_par_lecture(
    session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sans origine imposée, la bascule comparerait une origine à elle-même."""
    from datetime import UTC, datetime

    from x10_connectors import ConnectorResult, Sentinel2Request
    from x10_models import Retrieval

    terre_c1 = np.array([[1864, 1900], [1800, 1864]], dtype="uint16")
    terre_l2a = np.array([[864, 900], [800, 864]], dtype="uint16")
    granules = {
        "earth-search-c1": _granule(tmp_path / "c1.tif", terre_c1),
        "earth-search-l2a": _granule(
            tmp_path / "l2a.tif", terre_l2a, CATALOGUE_OFFSET_APPLIED="True"
        ),
    }
    vues: list[tuple[str, ...]] = []

    def acquerir(requete: Sentinel2Request) -> ConnectorResult:
        vues.append(requete.origins)
        (origine,) = requete.origins
        return ConnectorResult(
            source="s",
            outcome="success",
            run_id="r",
            started_at=datetime.now(UTC),
            duration_ns=0,
            retrieval=Retrieval(
                artefacts=(granules[origine],),
                retrieved_at=datetime.now(UTC),
                dataset="d",
                origin=origine,
                agent="a",
            ),
        )

    monkeypatch.setattr(Session, "acquire", lambda self, requete: acquerir(requete))
    resultat = session.cross_check(
        Sentinel2Request(bbox=(27.9, 36.08, 27.96, 36.13), bands=("red",)),
        ("earth-search-c1", "earth-search-l2a"),
    )
    assert vues == [("earth-search-c1",), ("earth-search-l2a",)]
    ecarts, _ = resultat["red"]
    assert not ecarts


def test_la_comparaison_refuse_plusieurs_prises_de_vue(session: Session) -> None:
    from x10_connectors import Sentinel2Request

    with pytest.raises(ValueError, match="max_items"):
        session.cross_check(
            Sentinel2Request(bbox=(27.9, 36.08, 27.96, 36.13), bands=("red",), max_items=2),
            ("earth-search-c1", "earth-search-l2a"),
        )


def test_un_jeton_expire_est_refuse_avant_toute_requete(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sans ce refus, la NASA redirige vers sa page de connexion (X10-DIV-0026)."""
    import base64
    import json

    from x10_client import credentials as module
    from x10_client.credentials import ExpiredCredential

    from x10_connectors import HlsL30Request

    charge = base64.urlsafe_b64encode(json.dumps({"exp": 1_000_000_000}).encode()).decode()
    monkeypatch.setitem(module.ENVIRONMENT, "earthdata", {"token": "X10_EARTHDATA_TOKEN"})
    session = Session.from_env(
        {"X10_DESTINATION": str(tmp_path), "X10_EARTHDATA_TOKEN": f"e30.{charge}.sig"}
    )
    with pytest.raises(ExpiredCredential):
        session._connector(HlsL30Request(bbox=(27.9, 36.08, 27.96, 36.13), bands=("red",)))


def test_le_message_d_echec_de_run_est_redige(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Relecture de sécurité du 03/12/2026 : le journal était rédigé, le
    compte rendu de `run()` ne l'était pas."""
    from x10_client import credentials as module

    from x10_connectors import HlsL30Request
    from x10_connectors.nasa_hls import HlsL30Connector

    secret = "jeton-factice-assez-long-pour-etre-redige"

    def lever(self: object) -> None:
        raise RuntimeError(f"failed with {secret} at https://h.example/a.tif?Signature=abc")

    monkeypatch.setitem(module.ENVIRONMENT, "earthdata", {"token": "X10_EARTHDATA_TOKEN"})
    monkeypatch.setattr(HlsL30Connector, "fetch", lever)
    session = Session.from_env(
        {
            "X10_DESTINATION": str(tmp_path),
            "X10_JOURNAL": str(tmp_path / "journal"),
            "X10_EARTHDATA_TOKEN": secret,
        }
    )
    rapport = session.run(HlsL30Request(bbox=(27.9, 36.08, 27.96, 36.13), bands=("red",)))
    assert rapport.acquisition.outcome == "failure"
    assert secret not in rapport.acquisition.message
    assert "Signature=abc" not in rapport.acquisition.message


def test_la_comparaison_transmet_une_tolerance_par_bande(
    session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Une bande sans pas déclaré se compare avec la tolérance de l'appelant."""
    from datetime import UTC, datetime

    from x10_connectors import ConnectorResult, Sentinel2Request, crosscheck
    from x10_connectors.contract import Divergences
    from x10_models import Retrieval

    vues: list[object] = []

    def comparer(a: object, b: object, *, share: float, tolerance: object) -> tuple:
        vues.append((share, tolerance))
        return (Divergences(), ())

    sans = {"CATALOGUE_SCALE": "", "CATALOGUE_OFFSET": "", "REQUIRES_DECLARED_SCALE": "false"}
    granules = {
        o: _granule(tmp_path / f"{o}.tif", np.array([[1, 2], [3, 4]], dtype="uint16"), **sans)
        for o in ("earth-search-c1", "earth-search-l2a")
    }

    def acquerir(requete: Sentinel2Request) -> ConnectorResult:
        (origine,) = requete.origins
        return ConnectorResult(
            source="s",
            outcome="success",
            run_id="r",
            started_at=datetime.now(UTC),
            duration_ns=0,
            retrieval=Retrieval(
                artefacts=(granules[origine],),
                retrieved_at=datetime.now(UTC),
                dataset="d",
                origin=origine,
                agent="a",
            ),
        )

    monkeypatch.setattr(Session, "acquire", lambda self, requete: acquerir(requete))
    monkeypatch.setattr(crosscheck, "compare_fields", comparer)
    session.cross_check(
        Sentinel2Request(bbox=(27.9, 36.08, 27.96, 36.13), bands=("red",)),
        ("earth-search-c1", "earth-search-l2a"),
        share=0.05,
        tolerance={"red": 0.5},
    )
    assert vues == [(0.05, 0.5)]


def test_la_perte_d_un_raster_est_nommee_dans_dropped(session: Session, tmp_path: Path) -> None:
    """Écrêtage et échelle absente : deux pertes, chacune sous son nom."""
    eau = np.array([[1, 1, 1], [1, 1, 40]], dtype="uint16")
    ecretee = session.normalise_granule(
        _granule(tmp_path / "eau.tif", eau, CATALOGUE_OFFSET_APPLIED="True")
    )
    terre = np.array([[864, 900], [800, 864]], dtype="uint16")
    sans_echelle = session.normalise_granule(
        _granule(tmp_path / "brut.tif", terre, CATALOGUE_SCALE="", CATALOGUE_OFFSET="")
    )
    assert ecretee.dropped == ("red:clipped",)
    assert sans_echelle.dropped == ("red:scale",)


def test_la_confrontation_de_deux_prises_de_vue_de_dates_differentes_rompt(
    session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Chaque origine choisit sa prise de vue : deux dates ne se comparent pas."""
    from datetime import UTC, datetime

    from x10_connectors import ConnectorResult, Sentinel2Request
    from x10_models import Retrieval

    terre = np.array([[1864, 1900], [1800, 1864]], dtype="uint16")
    granules = {
        "earth-search-c1": _granule(tmp_path / "c1.tif", terre, DATETIME="2023-06-01T08:59:47Z"),
        "earth-search-l2a": _granule(tmp_path / "l2a.tif", terre, DATETIME="2023-06-21T08:59:47Z"),
    }

    def acquerir(requete: Sentinel2Request) -> ConnectorResult:
        (origine,) = requete.origins
        return ConnectorResult(
            source="s",
            outcome="success",
            run_id="r",
            started_at=datetime.now(UTC),
            duration_ns=0,
            retrieval=Retrieval(
                artefacts=(granules[origine],),
                retrieved_at=datetime.now(UTC),
                dataset="d",
                origin=origine,
                agent="a",
            ),
        )

    monkeypatch.setattr(Session, "acquire", lambda self, requete: acquerir(requete))
    resultat = session.cross_check(
        Sentinel2Request(bbox=(27.9, 36.08, 27.96, 36.13), bands=("red",)),
        ("earth-search-c1", "earth-search-l2a"),
    )
    ecarts, _ = resultat["red"]
    assert [d.path for d in ecarts.breaking_changes] == ["time/red"]
