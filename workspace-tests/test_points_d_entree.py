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
import re
import tomllib
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent

#: Le manifeste de tâche ponctuelle, et la commande que son enveloppe appelle.
MANIFESTE = RACINE / "deploy" / "k8s" / "job.yaml"

#: Une commande lancée par l'enveloppe du manifeste. `exec` est la forme
#: retenue — le processus remplace le shell, de sorte que le code de sortie
#: soit celui de la commande et non celui de `bash`.
_EXEC = re.compile(r"^\s*exec\s+(\S+)", re.MULTILINE)


def _images() -> list[Path]:
    """**Toutes** les recettes d'image, jamais une seule.

    Récursif, et nommément : un balayage à plat cesserait de voir une recette
    le jour où elle descend d'un cran. Et `deploy/Dockerfile*`, pas
    `deploy/Dockerfile` : couvrir une image des deux est l'écart que ce dépôt
    a payé le 10/12/2026 — `Dockerfile.api` portait encore un manque corrigé
    le matin même dans sa jumelle, et rien ne le lisait.
    """
    return sorted(chemin for chemin in (RACINE / "deploy").rglob("Dockerfile*") if chemin.is_file())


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


def test_le_point_d_entree_de_chaque_image_nomme_une_commande_du_depot():
    """Le lien entre l'image et le paquet, qui n'existe nulle part ailleurs.

    Renommer la commande sans toucher au `Dockerfile` produit une image qui
    se construit, se publie, et ne démarre pas.

    **Les deux images, depuis le 11/12/2026.** Le contrôle ne lisait que
    `deploy/Dockerfile` : `deploy/Dockerfile.api` pouvait nommer n'importe
    quoi en `ENTRYPOINT`, et la suite restait verte.
    """
    images = _images()
    assert images, "aucune recette d'image : le controle passerait a vide"
    connues = set(_commandes()) | set(INTERPRETEURS)
    for image in images:
        nom = image.relative_to(RACINE)
        ligne = next(
            (
                ligne
                for ligne in image.read_text(encoding="utf-8").splitlines()
                if ligne.startswith("ENTRYPOINT ")
            ),
            None,
        )
        assert ligne is not None, f"{nom} : aucun ENTRYPOINT"

        argv = json.loads(ligne.removeprefix("ENTRYPOINT ").strip())
        assert argv, f"{nom} : ENTRYPOINT vide"
        assert argv[0] in connues, (
            f"{nom} : ENTRYPOINT appelle « {argv[0]} », "
            "qui n'est ni une commande declaree ni un interpreteur"
        )


def test_l_enveloppe_du_manifeste_appelle_une_commande_du_depot():
    """**Le nom que le manifeste lance n'était relié à rien.**

    L'enveloppe de `deploy/k8s/job.yaml` finit par `exec x10 "$@"`. Ce nom
    vient de `[project.scripts]`, mais aucun contrôle ne le disait : le
    renommer laissait la suite verte, l'image se construire, et la tâche
    programmée échouer dans l'orchestrateur — là où personne ne lit les
    journaux. Même défaut que l'`ENTRYPOINT`, un cran plus loin.
    """
    appels = _EXEC.findall(MANIFESTE.read_text(encoding="utf-8"))
    assert appels, f"{MANIFESTE.name} : aucune commande lancee par `exec`"
    connues = set(_commandes()) | set(INTERPRETEURS)
    inconnues = sorted(set(appels) - connues)
    assert inconnues == [], (
        f"{MANIFESTE.name} lance {inconnues}, qui n'est ni une commande declaree ni un interpreteur"
    )


# --- Ce que `deploy/` promet, et qu'il doit pouvoir tenir ---------------------

#: Ce qu'on écrit en attendant de savoir, et qu'on oublie d'écrire ensuite.
MARQUEURS = ("A_RENSEIGNER", "A_COMPLETER", "TODO", "FIXME", "XXX", "CHANGEME")

#: Une image se désigne par son empreinte, jamais par son étiquette : une
#: étiquette est mutable, et la même doctrine fait épingler les actions.
_IMAGE = re.compile(r"^\s*(?:image:|FROM)\s+(\S+)", re.MULTILINE)


#: Le repertoire que le controleur de deploiement reconcilie. **Il ne
#: contient que des manifestes**, et c'est tout l'objet de la separation :
#: mesure du 08/12/2026, un `deploy/` qui melangeait un `Dockerfile`, une
#: composition et une configuration de client n'etait pas reconciliable --
#: le controleur lit tous les `.yaml` et `.json` du chemin et echoue sur
#: `Object 'Kind' is missing`.
MANIFESTES = RACINE / "deploy" / "k8s"


def _fichiers_de_deploiement() -> list[Path]:
    """**Recursif**, et ce n'est pas un detail : un balayage a plat aurait
    cesse de voir le manifeste le jour ou il est descendu d'un cran, et les
    deux controles ci-dessous seraient passes au vert sans rien couvrir."""
    return sorted(p for p in (RACINE / "deploy").rglob("*") if p.is_file())


def test_le_balayage_de_deploy_voit_des_fichiers():
    """Un balayage vide passe au vert pour la mauvaise raison."""
    assert len(_fichiers_de_deploiement()) >= 2


def test_aucun_manifeste_ne_porte_de_marqueur_a_renseigner():
    """**Le défaut mesuré le 03/12/2026, et il a duré dix jours.**

    `deploy/k8s/job.yaml` épinglait `…/verifier@sha256:A_RENSEIGNER`, une
    empreinte que personne ne renseignait. Le seul manifeste du dépôt
    n'était donc pas déployable — et rien ne le disait, parce que rien ne
    l'exécutait. Un gabarit à trous se découvre au lancement, c'est-à-dire
    dans l'orchestrateur, c'est-à-dire trop tard.
    """
    fautifs = [
        f"{chemin.name}: {marqueur}"
        for chemin in _fichiers_de_deploiement()
        for marqueur in MARQUEURS
        if marqueur in chemin.read_text(encoding="utf-8")
    ]
    assert fautifs == [], "un fichier de déploiement reste à trous : " + "; ".join(fautifs)


def test_toute_image_de_deploiement_est_epinglee_par_empreinte():
    """Une étiquette est mutable ; l'empreinte identifie le code **et** les
    tables embarquées, ce sur quoi repose la promesse de reproductibilité."""
    fautives = [
        f"{chemin.name}: {reference}"
        for chemin in _fichiers_de_deploiement()
        for reference in _IMAGE.findall(chemin.read_text(encoding="utf-8"))
        if "@sha256:" not in reference
    ]
    assert fautives == [], "image non épinglée par empreinte : " + "; ".join(fautives)


def test_le_chemin_reconcilie_ne_contient_que_des_manifestes():
    """**Le defaut mesure le 08/12/2026.** Le controleur lit chaque `.yaml`
    et chaque `.json` du chemin qu'on lui donne, et refuse tout ce qui n'est
    pas un objet Kubernetes. Un repertoire qui melange manifestes, recettes
    de construction et configurations de client n'est donc pas
    reconciliable -- et rien ne le dit avant la premiere synchronisation.
    """
    fautifs = [
        chemin.name
        for chemin in sorted(MANIFESTES.rglob("*"))
        if chemin.is_file()
        and chemin.suffix in {".yaml", ".yml", ".json"}
        and not {"apiVersion:", "kind:"}
        <= {
            ligne.split(" ")[0]
            for ligne in chemin.read_text(encoding="utf-8").splitlines()
            if ligne and not ligne.startswith((" ", "#"))
        }
    ]
    assert fautifs == [], "non reconciliable : " + "; ".join(fautifs)


def test_le_chemin_reconcilie_porte_au_moins_un_manifeste():
    """Un chemin vide se reconcilie sans rien faire, et passe au vert."""
    assert [p for p in MANIFESTES.rglob("*") if p.is_file()] != []


def test_toute_image_de_deploiement_nomme_la_revision_qui_la_construite():
    """**Une image qui ne se nomme pas rend un fichier inattribuable.**

    L'empreinte de registre ne se lit pas depuis le conteneur : l'API
    descendante de l'orchestrateur la refuse, mesure du 10/12/2026. C'est
    donc la construction qui doit inscrire la revision -- et ce controle
    porte sur **toutes** les images de `deploy/`, parce qu'en couvrir une
    seule des deux est l'ecart que ce depot a deja laisse passer une fois.
    """
    images = _images()
    assert images, "aucune image de deploiement : le controle passerait a vide"
    for image in images:
        texte = image.read_text(encoding="utf-8")
        nom = image.relative_to(RACINE)
        assert "ARG X10_IMAGE_REVISION" in texte, f"{nom} ne declare pas l argument"
        assert "ENV X10_IMAGE_REVISION" in texte, f"{nom} ne l expose pas au conteneur"
        assert "org.opencontainers.image.revision" in texte, f"{nom} ne porte pas l etiquette OCI"


def test_la_construction_passe_la_revision_a_chaque_image():
    """L argument declare ne sert a rien si la construction ne le renseigne pas.

    C est le defaut symetrique du precedent, et il est silencieux : une image
    construite sans `--build-arg` porte une revision **vide**, donc ne se
    nomme pas, et aucune etape ne s en plaint.
    """
    workflow = (RACINE / ".github" / "workflows" / "image.yml").read_text(encoding="utf-8")
    constructions = [ligne for ligne in workflow.splitlines() if "docker build" in ligne]
    assert constructions, "aucune construction trouvee : le controle passerait a vide"
    for ligne in constructions:
        assert "--build-arg X10_IMAGE_REVISION=" in ligne, ligne.strip()
