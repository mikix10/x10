"""Ce que les artefacts de déploiement se promettent les uns aux autres.

**Trois valeurs sont écrites deux fois, à la main, dans des fichiers que
personne ne lit côte à côte** : l'identifiant de l'utilisateur sans
privilège, l'empreinte de l'image de base et la version d'`uv`. Les
commentaires disent déjà qu'elles doivent concorder — `deploy/Dockerfile`
écrit « les deux doivent concorder », `deploy/Dockerfile.api` promet « même
base, même `uv` et même utilisateur ». Rien ne le tenait.

**Troisième occurrence de la même asymétrie, donc un contrôle.** La première
a laissé `Dockerfile.api` sans `libexpat1` une journée durant ; la deuxième a
laissé le contrôle de point d'entrée ne lire qu'une recette sur deux. À ce
rang, on écrit le contrôle plutôt que la consigne.

Et un quatrième point, de nature différente : **ce que les recettes copient
dans le contexte de construction**. L'image publiée est publique, donc chaque
couche est inspectable par quiconque. `.dockerignore` est une seconde ligne —
ce qui décide est la liste des `COPY`, et c'est elle qu'on verrouille.

Comme les autres contrôles de ce dossier, celui-ci **n'importe rien** : il lit
les fichiers et les analyse, donc il tourne sans installation.
"""

from __future__ import annotations

import re
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
MANIFESTE = RACINE / "deploy" / "k8s" / "job.yaml"

#: L'utilisateur que la recette crée, et celui sous lequel elle fait tourner
#: le conteneur. Les deux sont numériques, et le manifeste reprend le même.
_USERADD = re.compile(r"^RUN useradd .*--uid\s+(\d+)", re.MULTILINE)
_USER = re.compile(r"^USER\s+(\d+)\s*$", re.MULTILINE)
_RUN_AS_USER = re.compile(r"^\s*runAsUser:\s*(\d+)\s*$", re.MULTILINE)

#: L'image de base, épinglée par empreinte, et la version d'`uv` installée.
_FROM = re.compile(r"^FROM\s+(\S+@sha256:[0-9a-f]{64})\s*$", re.MULTILINE)
_UV = re.compile(r"\buv==(\S+)")

#: Ce que l'image déclare devoir pouvoir importer, et que la sonde embarquée
#: lit : voir `deploy/verifier.py`.
_MODULES = re.compile(r'^ENV X10_IMAGE_MODULES="([^"]*)"\s*$', re.MULTILINE)

#: Une instruction `COPY`, dépouillée de ses options.
_COPY = re.compile(r"^COPY\s+(.*)$", re.MULTILINE)

#: **Ce qui a le droit d'entrer dans une image, et rien d'autre.**
#:
#: Élargir cette liste est une décision : l'image publiée est publique, une
#: couche supprimée y reste, et ce qui n'entre pas dans le contexte n'y entre
#: jamais. Un ajout doit donc se lire dans un `git diff`, pas se découvrir
#: dans un registre.
SOURCES_ADMISES = frozenset(
    {
        "pyproject.toml",
        "uv.lock",
        "packages/",
        "services/",
        "deploy/verifier.py",
    }
)


def _images() -> list[Path]:
    """Toutes les recettes d'image, récursivement."""
    return sorted(c for c in (RACINE / "deploy").rglob("Dockerfile*") if c.is_file())


def _textes() -> dict[str, str]:
    return {i.relative_to(RACINE).as_posix(): i.read_text(encoding="utf-8") for i in _images()}


def test_le_balayage_voit_les_deux_recettes():
    """Un balayage vide passerait au vert sans rien couvrir.

    Deux, et non « au moins une » : c'est la *concordance* qui est contrôlée
    ici, et elle n'a de sens qu'à partir de deux recettes.
    """
    assert len(_images()) >= 2, "la concordance ne se contrôle qu'entre deux recettes"


def test_chaque_recette_fait_tourner_l_utilisateur_qu_elle_cree():
    """Créer un utilisateur sans privilège et en lancer un autre ne se voit pas.

    `USER 10001` sur une image dont `useradd` a posé un autre identifiant
    démarre quand même : l'identifiant numérique n'a pas besoin d'exister.
    Le conteneur tourne alors sans foyer et sans nom, et l'écart n'apparaît
    qu'à la première écriture.
    """
    for nom, texte in _textes().items():
        crees = _USERADD.findall(texte)
        lances = _USER.findall(texte)
        assert crees, f"{nom} : aucun utilisateur cree par useradd --uid"
        assert lances, f"{nom} : aucun USER numerique"
        assert set(crees) == set(lances), f"{nom} : cree {crees}, lance {lances}"


def test_le_manifeste_lance_l_utilisateur_que_les_recettes_creent():
    """**Le commentaire le disait, rien ne le tenait.**

    `deploy/Dockerfile` écrit « dont l'identifiant numérique est repris tel
    quel par `runAsUser` dans le manifeste : les deux doivent concorder ».
    Changer l'un sans l'autre produit un pod qui démarre sous un identifiant
    sans foyer — `HOME` est posé à `/tmp`, donc rien ne le signale — et
    `fsGroup` cesse de donner la main sur le volume.
    """
    recettes = {uid for texte in _textes().values() for uid in _USER.findall(texte)}
    manifeste = set(_RUN_AS_USER.findall(MANIFESTE.read_text(encoding="utf-8")))
    assert manifeste, f"{MANIFESTE.name} : aucun runAsUser"
    assert recettes == manifeste, f"recettes {sorted(recettes)}, manifeste {sorted(manifeste)}"


def test_les_deux_images_partent_de_la_meme_base_et_du_meme_uv():
    """**La promesse explicite de `deploy/Dockerfile.api`**, et elle était nue.

    « Même base, même `uv` […] : deux images d'un même commit doivent
    résoudre le même verrou de la même façon. » Deux empreintes différentes,
    ou deux versions d'`uv`, et cette phrase devient fausse sans qu'aucune
    porte ne le dise — alors que c'est elle qui fonde la comparabilité des
    deux images.
    """
    bases = {nom: set(_FROM.findall(t)) for nom, t in _textes().items()}
    uv = {nom: set(_UV.findall(t)) for nom, t in _textes().items()}
    for nom in bases:
        assert len(bases[nom]) == 1, f"{nom} : {len(bases[nom])} image(s) de base epinglee(s)"
        assert len(uv[nom]) == 1, f"{nom} : {len(uv[nom])} version(s) d'uv"
    assert len(set().union(*bases.values())) == 1, f"images de base divergentes : {bases}"
    assert len(set().union(*uv.values())) == 1, f"versions d'uv divergentes : {uv}"


def test_chaque_recette_declare_ce_que_son_image_doit_importer():
    """Sans déclaration, la sonde embarquée n'a rien à vérifier.

    `deploy/verifier.py` n'écrit aucun nom de module : il importe ce que
    l'image déclare. Une recette muette rendrait donc la sonde muette — et
    une sonde muette est exactement ce que ce contrôle existe pour empêcher.
    """
    for nom, texte in _textes().items():
        declares = _MODULES.findall(texte)
        assert len(declares) == 1, f"{nom} : {len(declares)} declaration(s) X10_IMAGE_MODULES"
        modules = [m.strip() for m in declares[0].split(",") if m.strip()]
        assert modules, f"{nom} : X10_IMAGE_MODULES est vide"


def _sources_copiees(texte: str) -> list[str]:
    """Les chemins du dépôt qu'une recette fait entrer dans l'image.

    Le dernier argument d'un `COPY` est la destination dans l'image, et les
    options (`--chown`, `--from`) ne sont pas des chemins.
    """
    sources: list[str] = []
    for ligne in _COPY.findall(texte):
        arguments = [a for a in ligne.split() if not a.startswith("--")]
        sources += arguments[:-1]
    return sources


def test_aucune_recette_ne_copie_autre_chose_que_ce_qui_est_admis():
    """**Ce qui décide de ce qui devient public, c'est cette liste-ci.**

    Aucune recette ne fait `COPY . .` : elles nomment leurs chemins, et
    `.dockerignore` ne les rattrape donc qu'en seconde ligne. Un `COPY`
    ajouté fait entrer un chemin dans une couche publique, et une couche
    supprimée plus loin y reste — l'ajout doit se relire, pas se découvrir.

    Un échec ici n'est pas une faute : c'est le signal qu'un chemin nouveau
    entre dans une image publique, et il demande la relecture que le skill
    `security` décrit avant d'élargir `SOURCES_ADMISES`.
    """
    for nom, texte in _textes().items():
        sources = _sources_copiees(texte)
        assert sources, f"{nom} : aucun COPY, le controle passerait a vide"
        hors = sorted(set(sources) - SOURCES_ADMISES)
        assert hors == [], (
            f"{nom} copie {hors} dans une image publique. Relire ce que ces chemins "
            "exposent avant de les ajouter a SOURCES_ADMISES."
        )
