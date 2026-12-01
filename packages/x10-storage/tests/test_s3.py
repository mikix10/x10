"""Le magasin d'objets, éprouvé contre un S3 réel servi en mémoire.

**`moto` plutôt qu'un faux client écrit à la main**, et c'est la même règle
que partout ailleurs ici : un faux client n'éprouverait que l'idée qu'on se
fait du service — nom des jetons de pagination, forme de l'exception sur
une clé absente, absence de `Contents` sur une réponse vide. Ce sont
exactement les trois points où une implémentation se trompe. `moto` répond
avec le client botocore réel, sa sérialisation et ses exceptions, sans
aucune sortie réseau.

Ce fichier ne reprend pas la surface commune : elle est éprouvée sur les
trois adaptateurs par `test_storage`. Ce qui suit est ce que **seul** un
magasin d'objets peut démentir.
"""

from __future__ import annotations

import sys

import pytest

from x10_storage import PARTIAL_SUFFIX, MissingBackend, UnsupportedLocation, open_storage

moto = pytest.importorskip("moto", reason="l'outillage du magasin d'objets n'est pas installé")
boto3 = pytest.importorskip("boto3", reason="l'extra s3 n'est pas installé")

from x10_storage.s3 import S3Storage, default_client  # noqa: E402

SEAU = "x10-essai"


@pytest.fixture
def client(monkeypatch):
    """Un S3 en mémoire, **et des identifiants factices posés d'abord**.

    Les poser n'est pas un rituel : sans eux, une interception défaillante
    ferait partir la requête avec les identifiants réels du poste.
    """
    for variable in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN"):
        monkeypatch.setenv(variable, "essai")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    with moto.mock_aws():
        cree = boto3.client("s3", region_name="us-east-1")
        cree.create_bucket(Bucket=SEAU)
        yield cree


# --- Le contrat d'atomicité, côté objet ---------------------------------------


class _Enregistreur:
    """Un client qui note ce qu'on lui demande, et **refuse le multipart**."""

    INTERDITS = ("create_multipart_upload", "upload_file", "upload_fileobj", "upload_part")

    def __init__(self, reel: object) -> None:
        self._reel = reel
        self.appels: list[str] = []

    def __getattr__(self, nom: str) -> object:
        if nom in self.INTERDITS:
            raise AssertionError(f"l'adaptateur a appelé {nom}, hors du contrat d'atomicité")
        self.appels.append(nom)
        return getattr(self._reel, nom)


def test_une_ecriture_n_emet_qu_un_put_object(client):
    """La clause du contrat que seul S3 peut rompre.

    `upload_fileobj` bascule en téléversement en plusieurs parties au-delà
    d'un seuil, et une interruption y laisse des fragments. Un
    enregistrement de journal passerait sous le seuil aujourd'hui — ce qui
    rendrait la faute invisible jusqu'au jour où un appelant dépose autre
    chose.
    """
    espion = _Enregistreur(client)
    magasin = S3Storage(SEAU, client=espion)
    magasin.put("runs/2026-12-01/abc.json", b'{"source": "arome"}')

    assert [appel for appel in espion.appels if appel != "exceptions"] == ["put_object"]
    assert magasin.get("runs/2026-12-01/abc.json") == b'{"source": "arome"}'


# --- Ce qu'un listage non paginé perdrait en silence --------------------------


def test_le_listage_depasse_la_premiere_page(client):
    """`list_objects_v2` rend au plus mille clés par réponse.

    Sans pagination, un journal passé mille exécutions perdrait les
    suivantes — avec un nombre d'exécutions plausible et un taux calculé sur
    un échantillon tronqué. La taille de page est abaissée ici pour
    l'éprouver sans écrire mille objets.
    """
    magasin = S3Storage(SEAU, client=client, page_size=2)
    for numero in range(5):
        magasin.put(f"runs/{numero}.json", b"{}")

    assert len(magasin.keys("runs/")) == 5


# --- Un seau absent n'est pas un magasin vide ---------------------------------


def test_un_seau_absent_ne_passe_pas_pour_un_magasin_vide(client):
    """`None` dit « cette clé n'existe pas », jamais « ce magasin n'existe
    pas ». Les confondre ferait partir la chaîne en croyant journaliser."""
    magasin = S3Storage("seau-qui-n-existe-pas", client=client)
    with pytest.raises(Exception, match=r"NoSuchBucket|does not exist"):
        magasin.get("runs/abc.json")


# --- Le préfixe isole, et ne se voit pas --------------------------------------


def test_le_prefixe_isole_sans_apparaitre_dans_les_cles(client):
    """Déplacer un magasin d'un préfixe à un autre ne change pas ses clés."""
    ici = S3Storage(SEAU, prefix="x10/journal", client=client)
    ailleurs = S3Storage(SEAU, prefix="autre-equipe", client=client)

    ici.put("runs/a.json", b"1")
    ailleurs.put("runs/b.json", b"2")

    assert ici.keys() == ("runs/a.json",)
    assert ailleurs.keys() == ("runs/b.json",)
    assert ici.get("runs/b.json") is None


def test_un_seau_sans_nom_est_refuse():
    with pytest.raises(ValueError):
        S3Storage("")


def test_un_brouillon_recopie_depuis_un_disque_n_est_pas_rendu(client):
    """Le seau qui a reçu la copie d'un magasin sur disque en porte parfois
    le déchet d'un processus tué. Il ne doit pas devenir une clé."""
    magasin = S3Storage(SEAU, client=client)
    magasin.put("runs/a.json", b"{}")
    client.put_object(Bucket=SEAU, Key=f"runs/a.json.deadbeef{PARTIAL_SUFFIX}", Body=b'{"so')

    assert magasin.keys() == ("runs/a.json",)


# --- Résoudre une adresse `s3://` ---------------------------------------------


def test_une_adresse_s3_donne_un_magasin_d_objets(client, monkeypatch):
    monkeypatch.setattr("x10_storage.s3.default_client", lambda: client)
    magasin = open_storage(f"s3://{SEAU}/x10/journal")
    assert isinstance(magasin, S3Storage)
    assert (magasin.bucket, magasin.prefix) == (SEAU, "x10/journal/")


def test_une_adresse_sans_seau_est_refusee():
    """`s3:///journal` n'a pas de destinataire. Le dire vaut mieux que de
    construire un client qui échouera plus tard, ailleurs."""
    with pytest.raises(UnsupportedLocation, match="bucket"):
        open_storage("s3:///journal")


def test_la_dependance_absente_se_dit_en_nommant_l_extra(monkeypatch):
    """Un `ImportError` nu enverrait chercher dans la trace de quelle
    bibliothèque il s'agit ; la réponse tient en une commande."""
    monkeypatch.setitem(sys.modules, "boto3", None)
    with pytest.raises(MissingBackend, match="--extra s3"):
        default_client()


def test_la_dependance_absente_reste_un_emplacement_non_servi(monkeypatch):
    """Sous-classe, et non exception sœur : l'appelant qui traitait déjà
    « je ne sais pas servir cet emplacement » n'a rien à changer."""
    monkeypatch.setitem(sys.modules, "boto3", None)
    with pytest.raises(UnsupportedLocation):
        open_storage("s3://un-seau/journal")
