"""Le contrat d'atomicité, et les clés qui ne sortent pas du magasin.

Le cœur de ce fichier est `test_une_ecriture_interrompue_*`. Le dépôt pose
que la chaîne refuse de partir plutôt que de produire à moitié ; cette
propriété était tenue en local et **n'avait jamais été éprouvée là où le
transfert est interruptible**. Ce qui suit l'éprouve des deux côtés de
l'interruption : celle qui lève, et celle qui tue.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from x10_storage import (
    KNOWN_SCHEMES,
    PARTIAL_SUFFIX,
    FileSystemStorage,
    MemoryStorage,
    StorageAdapter,
    UnsupportedLocation,
    open_storage,
)

ADAPTATEURS = ("memoire", "disque", "objets")


@pytest.fixture
def magasin(request, tmp_path, monkeypatch):
    """Les trois implémentations passent les mêmes épreuves de surface.

    C'est ce qui donne son sens au magasin sur disque : il n'est utile que
    s'il se comporte comme celui qu'il remplace. Et c'est ce qui rend le
    magasin d'objets substituable sans relire le code de l'appelant — la
    propriété qui permet de n'éprouver en local que ce qui tournera là-bas.

    Le préfixe non vide n'est pas décoratif : il fait éprouver, par chacune
    de ces épreuves, que ce qui entre par `put` ressort par `keys`.
    """
    if request.param == "memoire":
        yield MemoryStorage()
        return
    if request.param == "disque":
        yield FileSystemStorage(tmp_path)
        return

    moto = pytest.importorskip("moto", reason="l'outillage du magasin d'objets n'est pas installé")
    boto3 = pytest.importorskip("boto3", reason="l'extra s3 n'est pas installé")
    from x10_storage.s3 import S3Storage

    # Identifiants factices posés d'abord : sans eux, une interception
    # défaillante ferait partir la requête avec ceux du poste.
    for variable in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN"):
        monkeypatch.setenv(variable, "essai")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    with moto.mock_aws():
        client = boto3.client("s3", region_name="us-east-1")
        client.create_bucket(Bucket="x10-essai")
        yield S3Storage("x10-essai", prefix="x10/journal", client=client)


# --- La surface commune -------------------------------------------------------


def test_base_adapter_requires_implementations():
    adapter = StorageAdapter()
    with pytest.raises(NotImplementedError):
        adapter.put("k", b"")
    with pytest.raises(NotImplementedError):
        adapter.get("k")
    with pytest.raises(NotImplementedError):
        adapter.keys()


@pytest.mark.parametrize("magasin", ADAPTATEURS, indirect=True)
def test_un_objet_ecrit_se_relit_a_l_identique(magasin):
    magasin.put("runs/2026-11-30/abc.json", b'{"source": "arome"}')
    assert magasin.get("runs/2026-11-30/abc.json") == b'{"source": "arome"}'


@pytest.mark.parametrize("magasin", ADAPTATEURS, indirect=True)
def test_une_cle_absente_rend_none_et_ne_leve_pas(magasin):
    """Ne pas savoir n'est pas une panne — même règle que `success_rate`."""
    assert magasin.get("jamais/ecrit.json") is None


@pytest.mark.parametrize("magasin", ADAPTATEURS, indirect=True)
def test_les_cles_sortent_triees_et_filtrees_par_prefixe(magasin):
    magasin.put("runs/2026-11-29/b.json", b"2")
    magasin.put("runs/2026-11-30/a.json", b"1")
    magasin.put("autre/c.json", b"3")

    assert magasin.keys() == ("autre/c.json", "runs/2026-11-29/b.json", "runs/2026-11-30/a.json")
    assert magasin.keys("runs/") == ("runs/2026-11-29/b.json", "runs/2026-11-30/a.json")


@pytest.mark.parametrize("magasin", ADAPTATEURS, indirect=True)
def test_une_cle_reecrite_porte_la_derniere_valeur(magasin):
    magasin.put("k.json", b"avant")
    magasin.put("k.json", b"apres")
    assert magasin.get("k.json") == b"apres"


@pytest.mark.parametrize("magasin", ADAPTATEURS, indirect=True)
@pytest.mark.parametrize(
    "cle",
    ["", "/absolue.json", "../dehors.json", "runs/../../dehors.json", "a\\b.json", "dossier/"],
)
def test_une_cle_qui_sortirait_du_magasin_est_refusee(magasin, cle):
    """Une clé peut venir d'une entrée distante : le contrôle est au point
    unique où toutes passent, et non chez chaque appelant."""
    with pytest.raises(ValueError):
        magasin.put(cle, b"charge")


# --- Le contrat d'atomicité ---------------------------------------------------


def test_une_ecriture_interrompue_qui_leve_ne_laisse_rien(tmp_path, monkeypatch):
    magasin = FileSystemStorage(tmp_path)

    def _coupure(*_args, **_kwargs):
        raise OSError("coupure pendant la publication")

    monkeypatch.setattr(os, "replace", _coupure)
    with pytest.raises(OSError):
        magasin.put("runs/2026-11-30/abc.json", b'{"source": "arome"}')

    assert magasin.get("runs/2026-11-30/abc.json") is None
    assert magasin.keys() == ()
    assert list(tmp_path.rglob(f"*{PARTIAL_SUFFIX}")) == []


def test_une_ecriture_interrompue_laisse_la_valeur_precedente_intacte(tmp_path, monkeypatch):
    """Ni l'ancienne ni la nouvelle à moitié : l'ancienne, entière."""
    magasin = FileSystemStorage(tmp_path)
    magasin.put("k.json", b"complet et valide")

    monkeypatch.setattr(os, "replace", lambda *_a, **_k: (_ for _ in ()).throw(OSError("coupure")))
    with pytest.raises(OSError):
        magasin.put("k.json", b"tronq")

    assert magasin.get("k.json") == b"complet et valide"


def test_un_processus_tue_laisse_un_brouillon_que_le_lecteur_ne_voit_pas(tmp_path):
    """Le cas que `finally` ne couvre pas : le processus ne finit pas.

    Le brouillon reste sur le disque — il est visible à l'exploitant, c'est
    voulu — mais il ne porte pas la clé, donc aucun lecteur ne le prend pour
    un enregistrement.
    """
    magasin = FileSystemStorage(tmp_path)
    (tmp_path / "runs" / "2026-11-30").mkdir(parents=True)
    (tmp_path / "runs" / "2026-11-30" / f"abc.json.deadbeef{PARTIAL_SUFFIX}").write_bytes(b'{"so')

    assert magasin.keys() == ()
    assert magasin.get("runs/2026-11-30/abc.json") is None


def test_le_magasin_sur_disque_ne_sort_pas_de_sa_racine(tmp_path):
    magasin = FileSystemStorage(tmp_path / "magasin")
    with pytest.raises(ValueError):
        magasin.put("../dehors.json", b"charge")
    assert not (tmp_path / "dehors.json").exists()


# --- Résoudre un emplacement --------------------------------------------------


def test_un_chemin_nu_donne_un_magasin_sur_disque(tmp_path):
    magasin = open_storage(str(tmp_path))
    assert isinstance(magasin, FileSystemStorage)
    assert magasin.root == Path(tmp_path).resolve()


def test_une_adresse_file_donne_le_meme_magasin(tmp_path):
    magasin = open_storage(Path(tmp_path).resolve().as_uri())
    assert isinstance(magasin, FileSystemStorage)
    assert magasin.root == Path(tmp_path).resolve()


def test_un_schema_inconnu_est_refuse_en_se_nommant():
    """**Et ne se rabat pas sur le disque.** Un repli silencieux écrirait le
    journal dans un conteneur qui l'emporte en mourant, après avoir eu l'air
    de fonctionner — ce que ce paquet existe pour empêcher."""
    with pytest.raises(UnsupportedLocation) as leve:
        open_storage("https://exemple.invalid/journal")
    assert "https" in str(leve.value)


def test_les_schemas_annonces_sont_ceux_qui_resolvent(tmp_path):
    """`KNOWN_SCHEMES` est une annonce, et une annonce se vérifie.

    Y laisser un schéma que `open_storage` refuse ferait mentir le message
    d'erreur lui-même, qui l'énumère pour orienter l'appelant.
    """
    assert set(KNOWN_SCHEMES) == {"", "file", "s3"}
    assert isinstance(open_storage(str(tmp_path)), FileSystemStorage)
    assert isinstance(open_storage(Path(tmp_path).resolve().as_uri()), FileSystemStorage)
    # Le cas `s3` demande un client, donc il est éprouvé dans `test_s3`.
