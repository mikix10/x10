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

# LES DEUX RESEAUX SONT RELATIFS A MAINTENANT, et ce n'est pas un confort
# d'ecriture. La retention par defaut vaut 48 h et se mesure sur l'instant
# du reseau, pas sur la date du fichier : une date ecrite en dur fait donc
# passer le test tant qu'elle est fraiche, puis echouer POUR TOUJOURS, sans
# qu'aucun changement de code n'en soit la cause. Mesure du 10/12/2026 —
# figees au 07/12, ces deux constantes ont cesse de passer le 09/12, et
# c'est l'integration continue qui l'a appris la premiere.
_RESEAU = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
PREMIER = _RESEAU - timedelta(hours=6)
SECOND = _RESEAU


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


def _wire(monkeypatch, artefact: Path, selection: dict | None = None) -> None:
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
                    selection=selection or {},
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
    assert f"{SECOND:%Y-%m-%d}" not in nom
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
    """Pouvoir dire après coup ce qui a été livré, pour le rejouer : l'adresse
    ne le permet plus, le journal si — collection, réseau et empreinte du
    fichier servi."""
    _wire(monkeypatch, _granule(session.settings.destination, PREMIER))
    rapport = session.run(FakeRequest())

    [enregistrement] = client_journal.read(session.settings.open_journal()).entries
    [livraison] = enregistrement["publication"]
    servi = next(session.settings.publish.glob("*.nc"))  # type: ignore[union-attr]
    assert livraison["status"] == "published"
    assert livraison["forecast_reference_time"] == f"{PREMIER:%Y-%m-%dT%H:%M:%S}Z"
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


def _servi_ancien(chemin: Path, run: datetime) -> Path:
    """Une sortie publiée naguère : une grandeur, et son réseau en scalaire CF."""
    chemin.parent.mkdir(parents=True, exist_ok=True)
    xr.Dataset(
        {"t": (("x",), [1.0])},
        coords={
            "time": (
                (),
                datetime(run.year, run.month, run.day, run.hour),
                {"standard_name": "forecast_reference_time"},
            )
        },
    ).to_netcdf(chemin)
    return chemin


def test_une_collection_que_plus_rien_ne_renouvelle_est_retiree(session, monkeypatch):
    """Un produit arrêté ou renommé restait servi sous son dernier réseau, aussi
    vieux soit-il. Au-delà de la rétention, il est retiré et nommé ; seuls les
    fichiers que X10 a publiés pour la même source sont touchés."""
    servi = session.settings.publish
    assert servi is not None
    vieux = datetime.now(UTC) - DEFAULT_RETENTION - timedelta(hours=6)
    perime = _servi_ancien(servi / "meteofrance-pnt-opendata__arome__ancien.nc", vieux)
    autre_source = _servi_ancien(servi / "ecmwf-ifs-opendata__ifs__ancien.nc", vieux)
    recent = _servi_ancien(
        servi / "meteofrance-pnt-opendata__arome__recent.nc",
        datetime.now(UTC) - timedelta(hours=6),
    )
    etranger = servi / "meteofrance-pnt-opendata__notes.txt"
    etranger.write_text("pas une sortie", encoding="utf-8")
    _wire(monkeypatch, _granule(session.settings.destination, PREMIER))

    rapport = session.run(FakeRequest())

    retirees = [p for p in rapport.publication if p.status is PublicationStatus.RETIRED]
    assert [p.collection for p in retirees] == [perime.stem]
    assert retirees[0].forecast_reference_time is not None
    assert not perime.exists()
    assert autre_source.exists() and recent.exists() and etranger.exists()
    # La sortie de l'exécution, plus ancienne que la limite, reste servie.
    assert any(p.status is PublicationStatus.PUBLISHED for p in rapport.publication)


def test_une_sortie_illisible_est_retenue_sans_faire_echouer_l_execution(session, monkeypatch):
    _wire(monkeypatch, _granule(session.settings.destination, PREMIER))

    def illisible(path):
        raise OSError("lecture refusee")

    monkeypatch.setattr(module_session, "_reference_time", illisible)
    rapport = session.run(FakeRequest())

    [publication] = rapport.publication
    assert publication.status is PublicationStatus.WITHHELD
    assert "lecture refusee" in publication.reason
    [enregistrement] = client_journal.read(session.settings.open_journal()).entries
    assert enregistrement["publication"][0]["status"] == "withheld"


def test_un_reseau_sans_reference_du_meme_cycle_n_est_pas_publie(session, monkeypatch):
    _wire(
        monkeypatch,
        _granule(session.settings.destination, PREMIER),
        {"completeness_reference": {"SP1": None}},
    )
    rapport = session.run(FakeRequest())

    [publication] = rapport.publication
    assert publication.status is PublicationStatus.WITHHELD
    assert "no reference of the same cycle" in publication.reason
    assert _servi(session) == {}


def test_un_renommage_refuse_retient_la_sortie_sans_residu(session, monkeypatch):
    """Sous Windows, un fichier servi tenu ouvert par le serveur refuse le
    renommage : la sortie est retenue, l'ancien réseau reste servi, et aucun
    provisoire ne reste dans le dossier servi."""
    import os

    destination = session.settings.destination
    _wire(monkeypatch, _granule(destination, PREMIER))
    session.run(FakeRequest())

    servi = session.settings.publish
    assert servi is not None
    remplacer = os.replace

    def refuse(src, dst):
        if Path(dst).parent == servi:
            raise PermissionError(13, "The process cannot access the file", str(dst))
        remplacer(src, dst)

    monkeypatch.setattr(os, "replace", refuse)
    _wire(monkeypatch, _granule(destination, SECOND))
    rapport = session.run(FakeRequest())

    [publication] = rapport.publication
    assert publication.status is PublicationStatus.WITHHELD
    assert "switch failed" in publication.reason
    assert session.settings.publish is not None
    assert [f.name for f in session.settings.publish.iterdir()] == list(_servi(session))
    assert list(_servi(session).values()) == [PREMIER]


def test_un_reseau_publie_pendant_la_copie_n_est_pas_ecrase(session, monkeypatch):
    """Deux exécutions concurrentes : le réseau servi est relu juste avant le
    renommage, et un réseau plus récent publié entre-temps reste servi."""
    _wire(monkeypatch, _granule(session.settings.destination, PREMIER))
    appels = iter([None, SECOND])
    monkeypatch.setattr(module_session, "_more_recent", lambda served, run: next(appels))

    rapport = session.run(FakeRequest())

    [publication] = rapport.publication
    assert publication.status is PublicationStatus.WITHHELD
    assert "served meanwhile" in publication.reason
    assert _servi(session) == {}


def test_un_echec_de_la_retention_est_inscrit_sans_faire_echouer_l_execution(session, monkeypatch):
    destination = session.settings.destination
    destination.mkdir(parents=True)
    double = destination / "x__2020-01-01T00-00-00Z__2020-01-02T00-00-00Z.grib2"
    double.write_bytes(b"")
    _wire(monkeypatch, _granule(destination, PREMIER))

    rapport = session.run(FakeRequest())

    assert rapport.verdict is Verdict.COMPLETE
    assert any(double.name in echec for echec in rapport.cleanup_failures)
    assert double.exists()


def test_une_retention_illisible_est_refusee_en_la_nommant(tmp_path):
    with pytest.raises(MissingConfiguration, match="'abc', not a whole number"):
        Settings.from_env(
            {
                "X10_DESTINATION": str(tmp_path / "d"),
                "X10_PUBLISH": str(tmp_path / "s"),
                "X10_RETENTION_HOURS": "abc",
            }
        )
