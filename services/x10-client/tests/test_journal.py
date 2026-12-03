"""Le journal des executions : sa cle, son refus d'ecraser, et son emplacement.

Ce fichier porte la propriete que le lot a ete ecrit pour eprouver : **la
chaine refuse de partir plutot que de produire a moitie**. Elle etait tenue
en local, ou l'ecriture est un `os.replace` ; elle ne l'avait jamais ete
contre un emplacement que personne ne sait servir.
"""

from __future__ import annotations

import sys
from datetime import UTC, datetime

import pytest
from x10_client import DEFAULT_OPTIONS, Session, Settings, Verdict, journal
from x10_client import session as module_session

from x10_storage import MemoryStorage, MissingBackend, UnsupportedLocation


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
    monkeypatch.setenv("X10_JOURNAL", "https://exemple.invalid/journal")

    class ConnecteurInterdit:
        def __init__(self, *_args, **_kwargs):
            raise AssertionError("la chaine a commence alors que le journal est inecrivable")

    monkeypatch.setattr(module_session, "_connector_for", lambda _r: ConnecteurInterdit)

    with pytest.raises(UnsupportedLocation):
        Session.from_env().run(FakeRequest())


def test_un_magasin_d_objets_sans_son_extra_fait_refuser_le_depart_de_meme(tmp_path, monkeypatch):
    """La même garantie sur le cas qui arrivera vraiment.

    `s3://` est désormais servi — mais seulement là où l'extra est installé.
    Une image construite sans lui ne doit pas écrire le journal sur un
    disque de conteneur après avoir eu l'air d'accepter l'adresse.
    """
    monkeypatch.setitem(sys.modules, "boto3", None)
    monkeypatch.setenv("X10_DESTINATION", str(tmp_path / "sortie"))
    monkeypatch.setenv("X10_JOURNAL", "s3://un-seau/x10/journal")

    class ConnecteurInterdit:
        def __init__(self, *_args, **_kwargs):
            raise AssertionError("la chaine a commence alors que le journal est inecrivable")

    monkeypatch.setattr(module_session, "_connector_for", lambda _r: ConnecteurInterdit)

    with pytest.raises(MissingBackend, match="--extra s3"):
        Session.from_env().run(FakeRequest())


def test_un_magasin_d_objets_servi_laisse_partir_la_chaine(tmp_path, monkeypatch):
    """Le pendant du test précédent, et sans lui il prouverait trop.

    Un refus qui refuserait aussi le cas valable ne démontrerait rien :
    avec son adaptateur, une adresse `s3://` se résout et l'exécution part.
    """
    moto = pytest.importorskip("moto")
    boto3 = pytest.importorskip("boto3")

    for variable in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN"):
        monkeypatch.setenv(variable, "essai")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    monkeypatch.setenv("X10_DESTINATION", str(tmp_path / "sortie"))
    monkeypatch.setenv("X10_JOURNAL", "s3://x10-essai/journal")

    with moto.mock_aws():
        boto3.client("s3", region_name="us-east-1").create_bucket(Bucket="x10-essai")
        magasin = Session.from_env().settings.open_journal()
        magasin.put("runs/essai.json", b"{}")
        assert magasin.keys() == ("runs/essai.json",)


def test_la_ligne_de_commande_traduit_un_journal_inecrivable_en_code_deux(
    tmp_path, monkeypatch, capsys
):
    """Un réglage qu'on ne sait pas servir est une configuration incomplète,
    pas une panne de source : c'est le code 2, et il est lisible."""
    from x10_client.__main__ import main

    monkeypatch.setenv("X10_DESTINATION", str(tmp_path))
    monkeypatch.setenv("X10_JOURNAL", "https://exemple.invalid/journal")
    assert main(["observe"]) == 2
    assert "Journal" in capsys.readouterr().err


def test_un_extra_absent_sort_aussi_en_deux_en_nommant_la_commande(tmp_path, monkeypatch, capsys):
    """Le message dit quoi taper. Une trace d'import ne le dit pas."""
    from x10_client.__main__ import main

    monkeypatch.setitem(sys.modules, "boto3", None)
    monkeypatch.setenv("X10_DESTINATION", str(tmp_path))
    monkeypatch.setenv("X10_JOURNAL", "s3://un-seau/x10/journal")
    assert main(["observe"]) == 2
    assert "--extra s3" in capsys.readouterr().err


# --- La relecture --------------------------------------------------------------


def test_un_journal_vide_se_lit_sans_rien_rendre():
    assert journal.read(MemoryStorage()) == journal.JournalRead()


# --- Ce que le document a le droit de porter ----------------------------------

#: Assez long pour que `SecretRedactor` l'accepte — il refuse en dessous de
#: huit caractères, un secret court détruisant le message sans rien protéger.
SECRET = "jeton-earthdata-0123456789abcdef"


def _session_avec_secret(tmp_path, monkeypatch) -> Session:
    monkeypatch.setenv("X10_DESTINATION", str(tmp_path))
    monkeypatch.setenv("X10_EARTHDATA_TOKEN", SECRET)
    return Session.from_env()


def test_un_echec_d_acquisition_ne_porte_pas_le_secret_dans_le_document(tmp_path, monkeypatch):
    """Le chemin qui était déjà couvert, et qui doit le rester."""
    session = _session_avec_secret(tmp_path, monkeypatch)

    class ConnecteurQuiFuit:
        source_name = "source-essai"

        def __init__(self, *_args, **_kwargs):
            pass

        def fetch(self):
            raise RuntimeError(f"GET https://exemple.invalid/a?token={SECRET} a échoué")

    monkeypatch.setattr(module_session, "_connector_for", lambda _r: ConnecteurQuiFuit)
    rapport = session.run(FakeRequest())

    document = rapport.model_dump_json()
    assert SECRET not in document
    assert "redacted" in document


def test_un_echec_de_granule_non_plus(tmp_path, monkeypatch):
    """**Le contrôle qui manquait, et il porte sur la sortie.**

    Les tests de rédaction éprouvent le filtre et la fonction ; aucun
    n'éprouvait ce qui est réellement écrit. Mesuré le 03/12/2026 : l'échec
    d'acquisition était rédigé, celui-ci ne l'était pas — et c'est le même
    document, qui part désormais sur un magasin pouvant être partagé.
    """
    session = _session_avec_secret(tmp_path, monkeypatch)
    granule = tmp_path / "granule.grib2"
    granule.write_bytes(b"ceci n'est pas un GRIB")

    def _fuite(*_args, **_kwargs):
        raise RuntimeError(f"ouverture de https://exemple.invalid/t/{SECRET}/a.tif refusée")

    monkeypatch.setattr(Session, "_normalise_granule", _fuite)
    rapport = session.normalise_granule(
        granule, options=DEFAULT_OPTIONS.model_copy(update={"errors": "report"})
    )

    assert rapport.verdict is Verdict.FAILED
    document = rapport.model_dump_json()
    assert SECRET not in document
    assert "redacted" in document


def test_le_document_ecrit_au_journal_est_celui_qui_a_ete_caviarde(tmp_path, monkeypatch):
    """Et il est relu depuis le magasin, pas depuis l'objet en mémoire.

    Sans cette relecture, le test prouverait que le compte rendu est propre
    sans rien dire de ce qui a été déposé.
    """
    session = _session_avec_secret(tmp_path, monkeypatch)

    class ConnecteurQuiFuit:
        source_name = "source-essai"

        def __init__(self, *_args, **_kwargs):
            pass

        def fetch(self):
            raise RuntimeError(f"en-tête Authorization: Bearer {SECRET}")

    monkeypatch.setattr(module_session, "_connector_for", lambda _r: ConnecteurQuiFuit)
    session.run(FakeRequest())

    magasin = session.settings.open_journal()
    (cle,) = magasin.keys(journal.PREFIX)
    depose = magasin.get(cle)
    assert depose is not None
    assert SECRET.encode("utf-8") not in depose
