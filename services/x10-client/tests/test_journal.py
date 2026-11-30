"""Le journal des executions : sa cle, son refus d'ecraser, et son emplacement.

Ce fichier porte la propriete que le lot a ete ecrit pour eprouver : **la
chaine refuse de partir plutot que de produire a moitie**. Elle etait tenue
en local, ou l'ecriture est un `os.replace` ; elle ne l'avait jamais ete
contre un emplacement que personne ne sait servir.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from x10_client import Session, Settings, journal
from x10_client import session as module_session

from x10_storage import MemoryStorage, UnsupportedLocation


class FakeRequest:
    """Une requête qu'aucun connecteur réel ne traite."""


# --- La cle -------------------------------------------------------------------


def test_la_cle_porte_l_instant_avant_l_identifiant():
    instant = datetime(2026, 11, 30, 18, 17, 4, 961485, tzinfo=UTC)
    assert journal.record_key(instant, "r1") == "runs/2026-11-30/181704961485-r1.json"


def test_deux_executions_de_meme_identifiant_ne_s_ecrasent_pas():
    """Sans l'instant dans la clé, la seconde effaçait la première — sans
    erreur, et en laissant un journal d'allure normale."""
    magasin = MemoryStorage()
    journal.write(magasin, datetime(2026, 11, 30, 10, 0, 0, 1, tzinfo=UTC), "meme", "{}")
    journal.write(magasin, datetime(2026, 11, 30, 10, 0, 0, 2, tzinfo=UTC), "meme", "{}")
    assert len(magasin.keys(journal.PREFIX)) == 2


def test_une_cle_deja_prise_est_refusee_et_non_ecrasee():
    magasin = MemoryStorage()
    instant = datetime(2026, 11, 30, 10, 0, 0, tzinfo=UTC)
    journal.write(magasin, instant, "r1", '{"premier": true}')

    with pytest.raises(journal.DuplicateRecord):
        journal.write(magasin, instant, "r1", '{"second": true}')

    assert b"premier" in magasin.get(journal.record_key(instant, "r1"))


# --- L'emplacement, et le refus de partir -------------------------------------


def test_sans_reglage_le_journal_est_le_dossier_d_etat(tmp_path):
    reglages = Settings(destination=tmp_path, state=tmp_path / ".x10")
    assert reglages.open_journal().root == (tmp_path / ".x10").resolve()


def test_un_emplacement_regle_l_emporte_sur_le_dossier_d_etat(tmp_path, monkeypatch):
    monkeypatch.setenv("X10_DESTINATION", str(tmp_path / "sortie"))
    monkeypatch.setenv("X10_JOURNAL", str(tmp_path / "ailleurs"))
    assert Settings.from_env().open_journal().root == (tmp_path / "ailleurs").resolve()


def test_un_magasin_d_objets_fait_refuser_le_depart_avant_tout_telechargement(
    tmp_path, monkeypatch
):
    """**D5, et c'est la raison d'etre de ce lot.**

    Decouvrir apres cent quarante mebioctets qu'on ne sait pas ou ecrire le
    compte rendu, ce serait exactement produire a moitie. Le connecteur
    factice echoue le test s'il est seulement construit.
    """
    monkeypatch.setenv("X10_DESTINATION", str(tmp_path / "sortie"))
    monkeypatch.setenv("X10_JOURNAL", "s3://un-seau/x10/journal")

    class ConnecteurInterdit:
        def __init__(self, *_args, **_kwargs):
            raise AssertionError("la chaine a commence alors que le journal est inecrivable")

    monkeypatch.setattr(module_session, "_connector_for", lambda _r: ConnecteurInterdit)

    with pytest.raises(UnsupportedLocation):
        Session.from_env().run(FakeRequest())


def test_la_ligne_de_commande_traduit_un_journal_inecrivable_en_code_deux(
    tmp_path, monkeypatch, capsys
):
    """Un réglage qu'on ne sait pas servir est une configuration incomplète,
    pas une panne de source : c'est le code 2, et il est lisible."""
    from x10_client.__main__ import main

    monkeypatch.setenv("X10_DESTINATION", str(tmp_path))
    monkeypatch.setenv("X10_JOURNAL", "s3://un-seau/x10/journal")
    assert main(["observe"]) == 2
    assert "Journal" in capsys.readouterr().err


# --- La relecture --------------------------------------------------------------


def test_un_journal_vide_se_lit_sans_rien_rendre():
    assert journal.read(MemoryStorage()) == journal.JournalRead()
