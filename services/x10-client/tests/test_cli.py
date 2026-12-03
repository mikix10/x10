"""L'entrée exécutable, ses codes de sortie, et les sources qu'elle exprime.

Le code de sortie est **la seule chose qu'un ordonnanceur lit**. Le tester
n'est donc pas une formalité de couverture : c'est le seul endroit où se
vérifie que « amputé » ne se présente pas comme un succès.

**Et la couverture des sources est éprouvée par la classe, pas par le cas** :
un test compare ce que la commande sait exprimer à ce que la bibliothèque
sait résoudre. Ajouter un connecteur sans lui donner sa sélection fait
échouer ce test, au lieu de laisser une source atteignable en bibliothèque
et muette en commande — le défaut mesuré le 30/11/2026 sur l'IFS, qui est
pourtant le domaine pilote.
"""

from __future__ import annotations

import argparse
import importlib
from datetime import UTC, datetime
from pathlib import Path

import pytest
from x10_client import GranuleReport, PipelineReport, Verdict
from x10_client.__main__ import SOURCES, main

from x10_connectors import ConnectorResult, ecmwf_ifs, meteofrance_pnt

#: Les deux invocations minimales, écrites une fois.
PNT = ["run", meteofrance_pnt.SOURCE_NAME, "--package", "SP1"]
IFS = ["run", ecmwf_ifs.SOURCE_NAME]


def _report(verdict: Verdict, outcome: str = "success") -> PipelineReport:
    return PipelineReport(
        source="source-essai",
        run_id="r1",
        started_at=datetime.now(UTC),
        acquisition=ConnectorResult(
            source="source-essai",
            outcome=outcome,
            run_id="r1",
            started_at=datetime.now(UTC),
            duration_ns=1,
            bytes_downloaded=42,
        ),
        granules=(GranuleReport(source=Path("g.grib2"), verdict=verdict),),
    )


@pytest.fixture
def destination(tmp_path, monkeypatch):
    monkeypatch.setenv("X10_DESTINATION", str(tmp_path))
    return tmp_path


def _stub_run(monkeypatch, report: PipelineReport) -> list[object]:
    """Court-circuite l'exécution, et **rend ce qui lui a été demandé**."""
    from x10_client import session as module_session

    recues: list[object] = []

    def _run(_self, request, **_kwargs):
        recues.append(request)
        return report

    monkeypatch.setattr(module_session.Session, "run", _run)
    return recues


# --- Les codes de sortie ------------------------------------------------------


def test_sans_commande_l_aide_s_affiche_et_le_code_vaut_deux(capsys):
    assert main([]) == 2
    assert "observe" in capsys.readouterr().out


def test_une_configuration_absente_sort_en_deux(monkeypatch, capsys):
    monkeypatch.delenv("X10_DESTINATION", raising=False)
    assert main(["observe"]) == 2
    assert "X10_DESTINATION" in capsys.readouterr().err


def test_une_execution_complete_sort_en_zero(destination, monkeypatch, capsys):
    _stub_run(monkeypatch, _report(Verdict.COMPLETE))
    assert main(PNT) == 0
    assert "complete" in capsys.readouterr().out


def test_une_acquisition_echouee_sort_en_un(destination, monkeypatch):
    _stub_run(monkeypatch, _report(Verdict.NOT_ASSESSED, outcome="failure"))
    assert main(PNT) == 1


def test_une_execution_amputee_sort_en_trois(destination, monkeypatch, capsys):
    """Ni 0 ni 1 : la donnée est là, il en manque une partie. Laisser un
    ordonnanceur croire à l'un ou à l'autre serait le silence même que ce
    client existe pour fermer."""
    _stub_run(monkeypatch, _report(Verdict.PARTIAL))
    assert main(PNT) == 3
    assert "partial" in capsys.readouterr().out


def test_une_requete_sans_connecteur_sort_en_deux(destination, monkeypatch, capsys):
    from x10_client import session as module_session

    monkeypatch.setattr(
        module_session,
        "_connector_for",
        lambda _r: (_ for _ in ()).throw(module_session.UnknownRequest("aucun connecteur connu")),
    )
    assert main(PNT) == 2
    assert "Requête" in capsys.readouterr().err


# --- Les sources, et ce que la commande sait en dire --------------------------


def test_toute_source_que_la_bibliotheque_resout_s_exprime_en_commande():
    """Le contrôle qui manquait, et il ferme la classe.

    Jusqu'au 30/11/2026 la commande n'exprimait que la republication
    Météo-France, alors que `session._CONNECTORS` résolvait déjà l'IFS :
    une source atteignable en bibliothèque et absente de la commande, sans
    que rien ne le dise. Comparer les deux ensembles fait échouer le
    prochain cas au lieu de le laisser se découvrir à l'usage.
    """
    from x10_client import session as module_session

    resolues = {
        importlib.import_module(f"x10_connectors.{module}").SOURCE_NAME
        for module, _ in module_session._CONNECTORS.values()
    }
    assert set(SOURCES) == resolues


def _namespace(source: str) -> argparse.Namespace:
    """Les arguments par défaut d'une source, obtenus de l'analyseur lui-même."""
    parser = argparse.ArgumentParser()
    SOURCES[source][1](parser)
    # `--package` est obligatoire côté Météo-France : il n'a pas de défaut.
    obligatoires = ["--package", "SP1"] if source == meteofrance_pnt.SOURCE_NAME else []
    # Une source d'imagerie exige une zone, une période et une bande ; la
    # bande est la première que la source déclare, lue et non recopiée.
    actions = {a.dest: a for a in parser._actions}
    if "channel" in actions:
        obligatoires = ["--channel", "13", "--day", "2026-11-30", "--hour", "12"]
    if "bbox" in actions:
        bande = next(iter(actions["band"].choices or ()))
        obligatoires = [
            "--bbox",
            "27.9",
            "36.08",
            "27.96",
            "36.13",
            "--start",
            "2023-08-27",
            "--end",
            "2023-08-27",
            "--band",
            bande,
        ]
    return parser.parse_args(obligatoires)


def test_le_nom_que_run_accepte_est_celui_que_le_journal_porte(destination):
    """Ce qu'`observe` affiche en première colonne se recolle derrière `run`.

    La chaîne éprouvée est entière : nom de la commande → constructeur de
    requête → connecteur → `source_name`, qui est ce que le compte rendu
    inscrit. Deux vocabulaires auraient demandé une table, et une table se
    désaccorde en silence.
    """
    from x10_client import Session, Settings

    session = Session(Settings(destination=destination, state=destination / ".x10"))
    for nom, (_resume, _options, construire) in SOURCES.items():
        args = _namespace(nom)
        assert session._connector(construire(args)).source_name == nom


def test_run_sans_source_affiche_la_liste_et_sort_en_deux(destination, capsys):
    """Ce qui manque à l'appelant est la liste, pas une ligne d'usage."""
    assert main(["run"]) == 2
    affiche = capsys.readouterr().out
    assert ecmwf_ifs.SOURCE_NAME in affiche
    assert meteofrance_pnt.SOURCE_NAME in affiche


def test_une_option_d_une_source_est_refusee_a_l_autre(destination):
    """Le gain du sous-commandement, et la raison de l'avoir pris.

    À plat, `--stream` passé à la republication Météo-France aurait été
    accepté par la ligne de commande et ignoré par le connecteur : une
    exécution qui rapporte autre chose que ce qui a été demandé, sans rien
    signaler.
    """
    with pytest.raises(SystemExit) as refus:
        main([*PNT, "--stream", "enfo"])
    assert refus.value.code == 2

    with pytest.raises(SystemExit):
        main([*IFS, "--model", "arome"])


def test_une_valeur_hors_vocabulaire_est_refusee_en_enumerant_le_vocabulaire(destination, capsys):
    """Les listes closes sont lues chez le connecteur, donc le message est exact."""
    with pytest.raises(SystemExit):
        main([*IFS, "--stream", "inexistant"])
    assert "enfo" in capsys.readouterr().err


# --- L'IFS, domaine pilote, exprimé en commande -------------------------------


def test_une_selection_ifs_parvient_telle_quelle_au_connecteur(destination, monkeypatch):
    recues = _stub_run(monkeypatch, _report(Verdict.COMPLETE))
    code = main(
        [
            *IFS,
            "--parameter",
            "2t",
            "--parameter",
            "10u",
            "--step",
            "12",
            "--stream",
            "enfo",
            "--type",
            "pf",
            "--number",
            "1",
            "--number",
            "2",
            "--origin",
            "aws",
            "--origin",
            "ecmwf",
        ]
    )
    assert code == 0
    (requete,) = recues
    assert isinstance(requete, ecmwf_ifs.EcmwfIfsRequest)
    assert requete.parameters == ("2t", "10u")
    assert requete.step == 12
    assert requete.numbers == (1, 2)
    # L'ordre des origines est celui de la ligne de commande : c'est l'ordre
    # des tentatives, et le trier le détruirait.
    assert requete.origins == ("aws", "ecmwf")


def test_les_defauts_de_la_commande_sont_ceux_de_la_requete(destination, monkeypatch):
    """Lus, et non recopiés — une copie se serait décalée sans le dire."""
    recues = _stub_run(monkeypatch, _report(Verdict.COMPLETE))
    assert main(IFS) == 0
    assert recues == [ecmwf_ifs.EcmwfIfsRequest()]


def test_une_selection_refusee_par_le_connecteur_sort_en_deux_sans_trace(destination, capsys):
    """Un membre sur un flux déterministe : la requête lève à la
    construction. Sans rattrapage, un ordonnanceur recevait une trace
    d'exception, qui ne lui dit rien et qui nomme nos chemins de fichiers."""
    assert main([*IFS, "--number", "3"]) == 2
    erreur = capsys.readouterr().err
    assert "Sélection" in erreur
    assert "Traceback" not in erreur


def test_un_paquet_en_double_sort_aussi_en_deux(destination, capsys):
    """Le même rattrapage, côté Météo-France : c'est une classe, pas un cas."""
    assert main([*PNT, "--package", "SP1"]) == 2
    assert "Sélection" in capsys.readouterr().err


# --- `observe` ----------------------------------------------------------------


def test_constater_sans_historique_le_dit_au_lieu_de_se_taire(destination, capsys):
    assert main(["observe"]) == 0
    assert "Aucune exécution" in capsys.readouterr().out


def test_constater_rend_une_ligne_par_source(destination, monkeypatch, capsys):
    _stub_run(monkeypatch, _report(Verdict.COMPLETE))
    main(PNT)

    # Le `run` ci-dessus court-circuite l'accumulation : on l'écrit à la main,
    # car ce test porte sur l'affichage et non sur l'enchaînement.
    state = destination / ".x10"
    state.mkdir(parents=True, exist_ok=True)
    (state / "runs.jsonl").write_text(
        '{"source": "arome", "finished_at": "2026-10-15T12:00:00+00:00", '
        '"acquisition": {"outcome": "success", "duration_ns": 3000000, '
        '"bytes_downloaded": 1048576}}\n',
        encoding="utf-8",
    )
    assert main(["observe"]) == 0
    output = capsys.readouterr().out
    assert "arome" in output
    assert "100%" in output


# --- Identifiants et journaux de la commande (03/12/2026) --------------------


def test_la_commande_transmet_les_identifiants_de_qui_execute(
    destination, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Jusqu'au 03/12/2026, `Session(settings)` partait sans identifiants."""
    from x10_client import credentials as module
    from x10_client.session import Session

    vus: list[tuple[str, ...]] = []

    def courir(self: Session, requete: object) -> object:
        vus.append(self.credentials.available)
        raise SystemExit(0)

    monkeypatch.setitem(module.ENVIRONMENT, "duo", {"login": "X10_DUO_LOGIN", "pw": "X10_DUO_PW"})
    monkeypatch.setenv("X10_DUO_LOGIN", "jean-dupont-factice")
    monkeypatch.setenv("X10_DUO_PW", "un-secret-factice-assez-long")
    monkeypatch.setattr(Session, "run", courir)
    with pytest.raises(SystemExit):
        main(["run", meteofrance_pnt.SOURCE_NAME, "--package", "SP1"])
    assert vus == [("duo",)]


def test_un_message_de_gdal_n_ecrit_ni_url_signee_ni_jeton(
    destination, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Le gestionnaire de dernier recours de Python n'avait aucun filtre."""
    import logging

    from x10_client import credentials as module
    from x10_client.session import Session

    secret = "un-secret-factice-assez-long"

    def courir(self: Session, requete: object) -> object:
        logging.getLogger("rasterio._env").error(
            "GDAL signalled an error: %r",
            f"'/vsicurl/https://h.example/a.tif?A-userid=quelquun&Signature=s' {secret}",
        )
        raise SystemExit(0)

    monkeypatch.setitem(module.ENVIRONMENT, "duo", {"login": "X10_DUO_LOGIN", "pw": "X10_DUO_PW"})
    monkeypatch.setenv("X10_DUO_LOGIN", "jean-dupont-factice")
    monkeypatch.setenv("X10_DUO_PW", secret)
    monkeypatch.setattr(Session, "run", courir)
    with pytest.raises(SystemExit):
        main(["run", meteofrance_pnt.SOURCE_NAME, "--package", "SP1"])
    erreur = capsys.readouterr().err
    assert "GDAL signalled an error" in erreur
    assert "A-userid" not in erreur
    assert secret not in erreur
    assert not any(
        isinstance(h, logging.StreamHandler) and h.filters for h in logging.getLogger().handlers
    ), "le gestionnaire de la commande doit être retiré après l'exécution"


def test_un_identifiant_trop_court_est_une_erreur_de_configuration(
    destination, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from x10_client import credentials as module

    monkeypatch.setitem(module.ENVIRONMENT, "duo", {"login": "X10_DUO_LOGIN", "pw": "X10_DUO_PW"})
    monkeypatch.setenv("X10_DUO_LOGIN", "jean")
    monkeypatch.setenv("X10_DUO_PW", "un-secret-factice-assez-long")
    assert main(["run", meteofrance_pnt.SOURCE_NAME, "--package", "SP1"]) == 2
    assert "too short" in capsys.readouterr().err
