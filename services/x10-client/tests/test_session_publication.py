"""GRIB2 puis NetCDF-CF — la publication du dernier réseau complet, et la rétention.

Une adresse stable par produit, qui ne sert que le dernier réseau complet :
c'est le client, seul à connaître le verdict, qui bascule une sortie dans le
dossier servi. Les réseaux antérieurs restent dans la destination, sous leur
nom complet, le temps de la rétention.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fixtures_grib2_min import minimal_granule
from x10_client import PublicationStatus, Session, Verdict
from x10_client import journal as client_journal
from x10_client import session as module_session
from x10_client.config import DEFAULT_RETENTION, MissingConfiguration, Settings

from x10_connectors import ConnectorResult
from x10_models import Retrieval

xr = pytest.importorskip("xarray")
pytest.importorskip("cfgrib")
pytest.importorskip("netCDF4")

PREMIER = datetime(2026, 12, 7, 0, tzinfo=UTC)
SECOND = datetime(2026, 12, 7, 6, tzinfo=UTC)


class FakeRequest:
    """Une requête que seul le connecteur factice sait traiter."""


def _granule(dossier: Path, run: datetime) -> Path:
    """Un granule minimal, daté de `run` en section 1 et nommé d'après lui."""
    eccodes = pytest.importorskip("eccodes")
    nom = f"arome__0025__SP1__00H06H__{run:%Y-%m-%dT%H-%M-%S}Z.grib2"
    chemin = minimal_granule(dossier / nom, ((0, 0), (2, 2)))
    messages = b""
    with chemin.open("rb") as flux:
        while (h := eccodes.codes_grib_new_from_file(flux)) is not None:
            try:
                eccodes.codes_set(h, "dataDate", int(f"{run:%Y%m%d}"))
                eccodes.codes_set(h, "dataTime", int(f"{run:%H%M}"))
                messages += bytes(eccodes.codes_get_message(h))
            finally:
                eccodes.codes_release(h)
    chemin.write_bytes(messages)
    return chemin


def _wire(monkeypatch, artefact: Path) -> None:
    class FakeConnector:
        def __init__(self, destination, request, **_):
            self.destination = destination

        def fetch(self):
            return ConnectorResult(
                source="meteofrance-pnt-opendata",
                outcome="success",
                run_id="essai",
                started_at=datetime.now(UTC),
                duration_ns=1,
                retrieval=Retrieval(
                    dataset="jeu",
                    origin="factice",
                    retrieved_at=datetime.now(UTC),
                    agent="essai",
                    artefacts=(artefact,),
                    license="etalab-2.0",
                ),
            )

    monkeypatch.setattr(module_session, "_connector_for", lambda _r: FakeConnector)


@pytest.fixture
def session(tmp_path, monkeypatch):
    monkeypatch.setenv("X10_DESTINATION", str(tmp_path / "destination"))
    monkeypatch.setenv("X10_PUBLISH", str(tmp_path / "servi"))
    return Session.from_env()


def _servi(session: Session) -> dict[str, datetime | None]:
    assert session.settings.publish is not None
    sortie: dict[str, datetime | None] = {}
    for f in sorted(session.settings.publish.glob("*.nc")):
        with xr.open_dataset(f, engine="netcdf4") as ds:
            sortie[f.name] = module_session.netcdf_cf.forecast_reference_time(ds)
    return sortie


def test_l_adresse_d_un_produit_ne_change_pas_d_un_reseau_a_l_autre(session, monkeypatch):
    destination = session.settings.destination
    _wire(monkeypatch, _granule(destination, PREMIER))
    premier = session.run(FakeRequest())
    apres_premier = _servi(session)

    _wire(monkeypatch, _granule(destination, SECOND))
    second = session.run(FakeRequest())
    apres_second = _servi(session)

    assert list(apres_premier) == list(apres_second), "même nom servi d'un réseau à l'autre"
    [nom] = apres_second
    assert nom.startswith("meteofrance-pnt-opendata__arome__0025__SP1__00H06H__surface0-instant")
    assert "2026-12-07" not in nom
    assert apres_premier[nom] == PREMIER
    assert apres_second[nom] == SECOND
    assert {p.collection for p in premier.publication} == {p.collection for p in second.publication}
    # Les deux réseaux restent dans la destination, sous leur nom complet.
    assert len(list(destination.glob("*.nc"))) == 2


def test_un_reseau_partiel_ne_remplace_pas_un_reseau_complet(session, monkeypatch):
    """Sous une adresse stable, un `partial` remplacerait un réseau entier sans
    que l'adresse change : il est retenu, et le précédent reste servi."""
    destination = session.settings.destination
    _wire(monkeypatch, _granule(destination, PREMIER))
    session.run(FakeRequest())

    _wire(monkeypatch, _granule(destination, SECOND))
    monkeypatch.setattr(module_session, "_losses", lambda *a: ("GRIB2 (0, 0, 0)",))
    rapport = session.run(FakeRequest())

    assert rapport.verdict is Verdict.PARTIAL
    [publication] = rapport.publication
    assert publication.status is PublicationStatus.WITHHELD
    assert "not complete" in publication.reason
    assert list(_servi(session).values()) == [PREMIER]


def test_un_reseau_plus_ancien_ne_remplace_pas_le_plus_recent(session, monkeypatch):
    destination = session.settings.destination
    _wire(monkeypatch, _granule(destination, SECOND))
    session.run(FakeRequest())

    _wire(monkeypatch, _granule(destination, PREMIER))
    rapport = session.run(FakeRequest())

    [publication] = rapport.publication
    assert publication.status is PublicationStatus.WITHHELD
    assert "more recent" in publication.reason
    assert list(_servi(session).values()) == [SECOND]


def test_le_journal_porte_le_reseau_et_l_empreinte_de_chaque_livraison(session, monkeypatch):
    """E-001 : rejouer une livraison passée. L'adresse ne le permet plus, le
    journal si — collection, réseau et empreinte du fichier servi."""
    _wire(monkeypatch, _granule(session.settings.destination, PREMIER))
    rapport = session.run(FakeRequest())

    [enregistrement] = client_journal.read(session.settings.open_journal()).entries
    [livraison] = enregistrement["publication"]
    servi = next(session.settings.publish.glob("*.nc"))  # type: ignore[union-attr]
    assert livraison["status"] == "published"
    assert livraison["forecast_reference_time"] == "2026-12-07T00:00:00Z"
    assert livraison["digest"] == module_session.base.file_digest(servi)
    assert livraison["collection"] == servi.stem
    assert livraison["digest"] == rapport.granules[0].output_digests[0]


def test_les_reseaux_anterieurs_a_la_retention_quittent_la_destination(session, monkeypatch):
    destination = session.settings.destination
    destination.mkdir(parents=True)
    vieux = datetime.now(UTC) - DEFAULT_RETENTION - timedelta(hours=6)
    recent = datetime.now(UTC) - timedelta(hours=6)
    perimes = [
        destination / f"arome__0025__SP1__00H06H__{vieux:%Y-%m-%dT%H}-00-00Z.grib2",
        destination / f"arome__0025__SP1__00H06H__{vieux:%Y-%m-%dT%H}-00-00Z__x.nc",
    ]
    gardes = [
        destination / f"arome__0025__SP1__00H06H__{recent:%Y-%m-%dT%H}-00-00Z.grib2",
        destination / "relief__x10.nc",
    ]
    for f in perimes + gardes:
        f.write_bytes(b"")
    _wire(monkeypatch, _granule(destination, PREMIER))

    rapport = session.run(FakeRequest())

    assert sorted(rapport.expired) == sorted(perimes)
    assert not any(f.exists() for f in perimes)
    assert all(f.exists() for f in gardes)
    # Ce que l'exécution vient de produire reste, même plus ancien que la limite.
    assert all(p.output.exists() for p in rapport.publication)


def test_sans_dossier_servi_rien_n_est_publie_ni_retire(tmp_path, monkeypatch):
    monkeypatch.setenv("X10_DESTINATION", str(tmp_path / "destination"))
    monkeypatch.delenv("X10_PUBLISH", raising=False)
    session = Session.from_env()
    destination = session.settings.destination
    destination.mkdir(parents=True)
    ancien = destination / "arome__0025__SP1__00H06H__2020-01-01T00-00-00Z.grib2"
    ancien.write_bytes(b"")
    _wire(monkeypatch, _granule(destination, PREMIER))

    rapport = session.run(FakeRequest())

    assert rapport.publication == ()
    assert rapport.expired == ()
    assert ancien.exists()


def test_un_dossier_servi_qui_contient_la_destination_est_refuse(tmp_path):
    """Le serveur parcourt son dossier en profondeur : chaque réseau y serait
    servi sous son nom complet."""
    with pytest.raises(MissingConfiguration, match="every run would then be served"):
        Settings.from_env(
            {
                "X10_DESTINATION": str(tmp_path / "servi" / "travail"),
                "X10_PUBLISH": str(tmp_path / "servi"),
            }
        )


def test_la_retention_se_configure_et_refuse_zero(tmp_path):
    base = {"X10_DESTINATION": str(tmp_path / "d"), "X10_PUBLISH": str(tmp_path / "s")}
    assert Settings.from_env(base).retention == DEFAULT_RETENTION == timedelta(hours=48)
    assert Settings.from_env({**base, "X10_RETENTION_HOURS": "6"}).retention == timedelta(hours=6)
    with pytest.raises(MissingConfiguration, match="X10_RETENTION_HOURS"):
        Settings.from_env({**base, "X10_RETENTION_HOURS": "0"})


def test_le_compte_rendu_publie_se_relit(session, monkeypatch):
    _wire(monkeypatch, _granule(session.settings.destination, PREMIER))
    rapport = session.run(FakeRequest())

    relu = json.loads(rapport.model_dump_json())
    assert relu["publication"][0]["status"] == "published"
    assert "published" in rapport.summary()
