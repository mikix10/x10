"""Les commandes déclarées existent, s'appellent sans argument, et l'image
les nomme.

**Trois défauts que rien d'autre n'attrape, et qui ont tous la même forme :
ils ne se voient qu'à l'exécution, donc dans l'orchestrateur.**

Une cible de `[project.scripts]` qui ne pointe sur rien s'installe sans
bruit — `pip` et `uv` écrivent le lanceur sans jamais résoudre la cible. Une
fonction d'entrée qui exige un paramètre s'installe tout aussi bien, et
lève une `TypeError` au premier appel : le lanceur engendré appelle
`main()`, sans rien. Et un `ENTRYPOINT` qui nomme une commande renommée
depuis construit une image qui ne démarre pas.

Dans les trois cas, la construction passe, la publication passe, et c'est la
tâche programmée qui échoue — là où personne ne lit les journaux.

Comme les autres contrôles de ce dossier, celui-ci **n'importe rien** : il
lit les fichiers et les analyse. Il tourne donc sans installation, ce qui
est la condition pour qu'il attrape une cible absente plutôt que de butter
sur son absence.
"""

from __future__ import annotations

import ast
import json
import tomllib
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent

#: Le `Dockerfile` de déploiement, et la commande qu'il appelle par défaut.
DOCKERFILE = RACINE / "deploy" / "Dockerfile"

#: Points d'entrée légitimes qui ne sont pas des commandes du dépôt :
#: l'interpréteur appelé directement, pour une sonde qui vit hors des
#: paquets. Nommer l'exception vaut mieux que relâcher le contrôle.
INTERPRETEURS = ("python", "python3")


def _membres() -> list[Path]:
    """Les `pyproject.toml` des membres du workspace, paquets et services."""
    return sorted(
        chemin
        for dossier in ("packages", "services")
        for chemin in (RACINE / dossier).glob("*/pyproject.toml")
    )


def _commandes() -> dict[str, tuple[Path, str]]:
    """Nom de commande → (`pyproject.toml` qui la déclare, cible `mod:attr`)."""
    trouvees: dict[str, tuple[Path, str]] = {}
    for manifeste in _membres():
        declare = tomllib.loads(manifeste.read_text(encoding="utf-8"))
        for nom, cible in declare.get("project", {}).get("scripts", {}).items():
            trouvees[nom] = (manifeste, cible)
    return trouvees


def _fichier_du_module(manifeste: Path, module: str) -> Path | None:
    """Le fichier source d'un module, résolu sans import.

    Les membres suivent tous le layout `src/`, ce qu'`AGENTS.md` impose au
    moule commun : la racine d'import est donc `<membre>/src`.
    """
    base = manifeste.parent / "src" / Path(*module.split("."))
    for candidat in (base.with_suffix(".py"), base / "__init__.py"):
        if candidat.is_file():
            return candidat
    return None


def _fonction(fichier: Path, nom: str) -> ast.FunctionDef | None:
    arbre = ast.parse(fichier.read_text(encoding="utf-8"), filename=str(fichier))
    for noeud in arbre.body:
        if isinstance(noeud, ast.FunctionDef) and noeud.name == nom:
            return noeud
    return None


def test_le_depot_declare_au_moins_une_commande():
    """Sans quoi les deux contrôles suivants seraient vrais par vacuité.

    C'est l'état d'avant le 30/11/2026 : aucun membre ne déclarait de
    commande, et un `command:` de manifeste écrivait `python -m x10_client`.
    """
    assert _commandes(), "aucun membre ne declare [project.scripts]"


def test_chaque_commande_declaree_pointe_sur_une_fonction_existante():
    for nom, (manifeste, cible) in sorted(_commandes().items()):
        assert ":" in cible, f"{nom} : cible « {cible} » sans « module:attribut »"
        module, _, attribut = cible.partition(":")

        fichier = _fichier_du_module(manifeste, module)
        assert fichier is not None, f"{nom} : le module « {module} » n'existe pas sous src/"

        fonction = _fonction(fichier, attribut)
        assert fonction is not None, f"{nom} : « {attribut} » absent de {fichier.name}"


def test_chaque_commande_declaree_s_appelle_sans_argument():
    """Le lanceur engendré appelle `main()`, et rien d'autre.

    Un paramètre sans valeur par défaut lève donc au premier appel — après
    l'installation, après la construction de l'image, à l'exécution.
    """
    for nom, (manifeste, cible) in sorted(_commandes().items()):
        module, _, attribut = cible.partition(":")
        fichier = _fichier_du_module(manifeste, module)
        assert fichier is not None
        fonction = _fonction(fichier, attribut)
        assert fonction is not None

        arguments = fonction.args
        obligatoires = len(arguments.posonlyargs) + len(arguments.args) - len(arguments.defaults)
        sans_defaut = [
            argument.arg
            for argument, valeur in zip(arguments.kwonlyargs, arguments.kw_defaults, strict=True)
            if valeur is None
        ]
        assert obligatoires <= 0, f"{nom} : {obligatoires} parametre(s) positionnel(s) exige(s)"
        assert not sans_defaut, f"{nom} : parametre(s) nomme(s) exige(s) : {sans_defaut}"


def test_le_point_d_entree_de_l_image_nomme_une_commande_du_depot():
    """Le lien entre l'image et le paquet, qui n'existe nulle part ailleurs.

    Renommer la commande sans toucher au `Dockerfile` produit une image qui
    se construit, se publie, et ne démarre pas.
    """
    ligne = next(
        (
            ligne
            for ligne in DOCKERFILE.read_text(encoding="utf-8").splitlines()
            if ligne.startswith("ENTRYPOINT ")
        ),
        None,
    )
    assert ligne is not None, f"{DOCKERFILE.name} : aucun ENTRYPOINT"

    argv = json.loads(ligne.removeprefix("ENTRYPOINT ").strip())
    assert argv, "ENTRYPOINT vide"
    assert argv[0] in set(_commandes()) | set(INTERPRETEURS), (
        f"ENTRYPOINT appelle « {argv[0]} », qui n'est ni une commande declaree ni un interpreteur"
    )
