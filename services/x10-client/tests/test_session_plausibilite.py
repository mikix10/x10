"""GRIB2 vers NetCDF-CF : la plausibilité branchée sur la chaîne.

Un granule minimal traverse `Session.run`. On vérifie que chaque sortie est
jugée et prouvée, que la table vient des réglages, et surtout qu'un contrôle
**signale sans jamais faire échouer** un granule dont la donnée est bonne.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fixtures_grib2_min import minimal_granule
from x10_client import Session, Verdict
from x10_client import session as module_session
from x10_client.options import NormaliseOptions

from x10_connectors import ConnectorResult, plausibility
from x10_models import EarlOutcome, QartodFlag, Retrieval

pytest.importorskip("cfgrib")
pytest.importorskip("netCDF4")


class FakeRequest:
    """Une requête que seul le connecteur factice sait traiter."""


def _wire(monkeypatch, artefacts: tuple[Path, ...]) -> None:
    class FakeConnector:
        def __init__(self, destination, request, **_):
            self.destination = destination

        def fetch(self):
            return ConnectorResult(
                source="source-factice",
                outcome="success",
                run_id="essai",
                origin="factice",
                started_at=datetime.now(UTC),
                duration_ns=1,
                retrieval=Retrieval(
                    dataset="jeu-factice",
                    origin="factice",
                    retrieved_at=datetime.now(UTC),
                    agent="x10-client (essai)",
                    artefacts=artefacts,
                ),
            )

    monkeypatch.setattr(module_session, "_connector_for", lambda _r: FakeConnector)


@pytest.fixture
def session(tmp_path, monkeypatch):
    monkeypatch.setenv("X10_DESTINATION", str(tmp_path / "output"))
    return Session.from_env()


def test_chaque_sortie_est_jugee_et_prouvee(session, tmp_path, monkeypatch):
    _wire(monkeypatch, (minimal_granule(tmp_path / "g.grib2", ((0, 0), (2, 2))),))

    report = session.run(FakeRequest())

    granule = report.granules[0]
    assert granule.plausibility_table is not None
    assert {m.variable for m in granule.plausibility} == {"t", "u"}
    # Chaque mesure porte l'empreinte du fichier qu'elle juge.
    assert {m.computed_on for m in granule.plausibility} == set(granule.output_digests)
    roundtrip = [a for a in granule.conversion if a.criterion == plausibility.WRITE_ROUNDTRIP]
    assert roundtrip and all(a.outcome is EarlOutcome.PASSED for a in roundtrip)
    assert report.conversion_outcome is not EarlOutcome.FAILED


def test_une_grandeur_sans_seuil_rend_l_execution_inconnue_et_non_bonne(
    session, tmp_path, monkeypatch
):
    """La composante du vent n'a de seuil qu'à 10 m ; sur ce niveau de surface,
    rien ne la juge, et l'exécution ne peut pas se dire plausible."""
    _wire(monkeypatch, (minimal_granule(tmp_path / "g.grib2", ((0, 0), (2, 2))),))

    report = session.run(FakeRequest())

    assert report.plausibility_flag is QartodFlag.UNKNOWN
    assert report.plausibility_coverage == (1, 2)
    assert "plausibilité : UNKNOWN (1 jugées sur 2)" in report.summary()


def test_une_valeur_implausible_signale_sans_faire_echouer(session, tmp_path, monkeypatch):
    table = tmp_path / "table.json"
    table.write_text(
        json.dumps(
            {
                "revision": "essai",
                "thresholds": [
                    {
                        "standard_name": "air_temperature",
                        "units": "K",
                        "fail_span": {"upper": "0.5", "basis": "physical", "source": "essai"},
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("X10_PLAUSIBILITY", str(table))
    _wire(monkeypatch, (minimal_granule(tmp_path / "g.grib2", ((0, 0),)),))

    report = Session.from_env().run(FakeRequest())

    assert report.verdict is Verdict.COMPLETE
    assert report.plausibility_flag is QartodFlag.FAIL
    assert report.granules[0].plausibility_table == "essai"


def test_un_controle_qui_leve_ne_fait_pas_echouer_le_granule(session, tmp_path, monkeypatch):
    def leve(*_a, **_k):
        raise RuntimeError("panne du contrôle")

    monkeypatch.setattr(plausibility, "domain_consistency", leve)
    _wire(monkeypatch, (minimal_granule(tmp_path / "g.grib2", ((0, 0),)),))

    report = session.run(FakeRequest())

    assert report.verdict is Verdict.COMPLETE
    (mesure,) = report.granules[0].plausibility
    assert mesure.flag is QartodFlag.UNKNOWN
    assert "panne du contrôle" in mesure.reason


def test_desactivee_la_plausibilite_ne_produit_rien(session, tmp_path):
    source = minimal_granule(tmp_path / "g.grib2", ((0, 0),))

    granule = session.normalise_granule(source, options=NormaliseOptions(plausibility=False))

    assert granule.plausibility == ()
    assert granule.conversion == ()
    assert granule.plausibility_table is None


def test_sans_ecriture_le_jeu_en_memoire_est_juge(session, tmp_path):
    source = minimal_granule(tmp_path / "g.grib2", ((0, 0),))

    granule = session.normalise_granule(source, options=NormaliseOptions(write=False))

    assert granule.outputs == ()
    assert [m.variable for m in granule.plausibility] == ["t"]
    assert all(m.computed_on == "" for m in granule.plausibility)
    assert not [a for a in granule.conversion if a.criterion == plausibility.WRITE_ROUNDTRIP]


def test_une_table_designee_absente_refuse_le_depart(tmp_path, monkeypatch):
    from x10_client.config import MissingConfiguration

    monkeypatch.setenv("X10_DESTINATION", str(tmp_path))
    monkeypatch.setenv("X10_PLAUSIBILITY", str(tmp_path / "absente.json"))
    with pytest.raises(MissingConfiguration, match="X10_PLAUSIBILITY"):
        Session.from_env()


def test_une_table_designee_invalide_refuse_le_depart(tmp_path, monkeypatch):
    """Acceptée, elle rendrait chaque granule « non jugé » pour une faute de
    configuration qui ne touche pas la donnée."""
    from x10_client.config import MissingConfiguration

    table = tmp_path / "table.json"
    table.write_text("{}", encoding="utf-8")
    monkeypatch.setenv("X10_DESTINATION", str(tmp_path))
    monkeypatch.setenv("X10_PLAUSIBILITY", str(table))
    with pytest.raises(MissingConfiguration, match="not a valid plausibility table"):
        Session.from_env()


def test_une_preuve_d_ecriture_qui_leve_se_dit_sur_son_axe(session, tmp_path, monkeypatch):
    """La donnée reste jugée ; la preuve dit qu'elle n'a pas pu conclure."""

    def leve(*_a, **_k):
        raise RuntimeError("panne de la relecture")

    monkeypatch.setattr(plausibility, "write_roundtrip", leve)
    _wire(monkeypatch, (minimal_granule(tmp_path / "g.grib2", ((0, 0),)),))

    report = session.run(FakeRequest())

    granule = report.granules[0]
    assert [m.variable for m in granule.plausibility] == ["t"]
    echec = [a for a in granule.conversion if a.criterion == plausibility.WRITE_ROUNDTRIP]
    assert [a.outcome for a in echec] == [EarlOutcome.CANT_TELL]
    assert report.conversion_outcome is EarlOutcome.CANT_TELL


def test_un_granule_d_imagerie_est_juge_lui_aussi(session, tmp_path):
    """Le chemin raster passe par la même évaluation : la réflectance a un seuil."""
    np = pytest.importorskip("numpy")
    pytest.importorskip("rasterio")
    from x10_connectors.stac import RasterWindow, write_granule

    chemin = tmp_path / "r.tif"
    write_granule(
        RasterWindow(
            data=np.array([[864, 900], [800, 864]], dtype="uint16"),
            crs="EPSG:32635",
            transform=(10.0, 0.0, 499980.0, 0.0, -10.0, 4100040.0),
            nodata=0,
            scale=1.0,
            offset=0.0,
            dtype="uint16",
        ),
        chemin,
        {
            "BAND": "red",
            "STANDARD_NAME": "surface_bidirectional_reflectance",
            "UNITS": "1",
            "DATETIME": "2023-08-27T08:59:47Z",
            "CATALOGUE_SCALE": "0.0001",
            "CATALOGUE_OFFSET": "0",
            "REQUIRES_DECLARED_SCALE": "true",
        },
    )

    granule = session.normalise_granule(chemin)

    criteres = {m.criterion: m.flag for m in granule.plausibility}
    assert criteres["domain:surface_bidirectional_reflectance"] is QartodFlag.GOOD
    assert all(
        a.outcome is EarlOutcome.PASSED
        for a in granule.conversion
        if a.criterion == plausibility.WRITE_ROUNDTRIP
    )


def test_une_relation_entre_deux_granules_s_evalue_au_niveau_de_l_execution(
    session, tmp_path, monkeypatch
):
    """Température et point de rosée dans deux fichiers, comme chez ECMWF."""
    temperature = minimal_granule(tmp_path / "t.grib2", ((0, 0),))
    rosee = minimal_granule(tmp_path / "td.grib2", ((0, 6),))
    _wire(monkeypatch, (temperature, rosee))

    report = session.run(FakeRequest())

    (mesure,) = report.run_plausibility
    assert mesure.criterion == "internal:dew-point-not-above-temperature"
    assert "+" in mesure.computed_on
    assert mesure.flag is QartodFlag.GOOD
