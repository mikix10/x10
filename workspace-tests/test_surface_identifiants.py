"""Par où un identifiant entre dans notre code — et par où il n'entre pas.

**`examples/README.md` l'affirme en gras, et c'est public** : « Aucun fichier
de X10 n'analyse un fichier d'identifiants. Ni `.env`, ni `.netrc`, ni
`.cdsapirc` : le client lit l'environnement, et c'est par là que tout
identifiant entre dans notre code. » L'énoncé est vrai, mesuré le 11/12/2026
sur les 71 modules balayés ici. Il ne tenait que par discipline.

C'est l'énoncé le plus structurant du dépôt — c'est lui qui dit *où poser un
identifiant* —, et il était celui que rien ne contrôlait. Un `import netrc`,
un `open(".env")` ou un chemin vers `~/.cdsapirc` entrait sans qu'aucune
porte ne bronche.

**Portée : notre code, jamais ses dépendances.** C'est ce que l'énoncé dit
lui-même, et la nuance n'est pas rhétorique — `requests`, tiré par
`pystac-client`, consulte `~/.netrc` de lui-même, et `boto3` a sa propre
chaîne de résolution. Couper la chaîne d'une bibliothèque tierce n'est pas
notre affaire ; ne pas en ouvrir une nous-mêmes l'est.

**`probes/` est balayé comme les `src/`**, pour la raison déjà écrite dans
`test_surface_reseau.py` : les sondes lisent des identifiants pour rejouer
les relevés de divergence, donc un dossier hors `src/` n'est pas hors de la
surface qu'on tient.

**Ce qui est lu, et ce qui ne l'est pas.** Une chaîne qui forme une
instruction à elle seule — docstring, texte de section — ne peut rien
ouvrir : c'est de la prose, et c'est précisément là que ces noms de fichiers
doivent pouvoir s'écrire pour dire la règle. Seules les chaînes qui *valent
quelque chose* à l'exécution sont examinées.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent

#: Les fichiers d'identifiants que l'énoncé public nomme. **La liste est
#: celle de l'énoncé, pas un inventaire du genre** : l'élargir est une
#: décision, et elle se prendra le jour où le texte public la prendra.
FICHIERS_D_IDENTIFIANTS = ("env", "netrc", "cdsapirc")

#: Un de ces noms, en fichier caché, et non en fin d'un identifiant plus
#: long : sans la garde finale, `os.environ` se lirait comme `.env`.
NOM_DE_FICHIER = re.compile(rf"\.(?:{'|'.join(FICHIERS_D_IDENTIFIANTS)})(?![A-Za-z0-9_])")

#: Le module de la bibliothèque standard qui analyse un `.netrc`. L'importer
#: suffit à ouvrir le chemin que l'énoncé dit fermé, sans qu'aucun nom de
#: fichier n'apparaisse dans le code.
MODULE_PROSCRIT = "netrc"


def _sources() -> list[Path]:
    """Nos modules : les `src/` des membres, et le catalogue de sondes."""
    trouves: list[Path] = []
    for famille in ("packages", "services"):
        for membre in sorted((RACINE / famille).glob("*")):
            trouves += sorted((membre / "src").rglob("*.py"))
    trouves += sorted((RACINE / "probes").glob("*.py"))
    return trouves


def _chaines_executees(arbre: ast.AST) -> list[ast.Constant]:
    """Les chaînes qui valent quelque chose à l'exécution.

    Une chaîne qui constitue à elle seule une instruction — docstring de
    module, de classe, de fonction, ou texte posé entre deux blocs — n'ouvre
    aucun fichier. L'écarter est ce qui permet à la règle de s'énoncer dans
    la prose du code sans que le contrôle la prenne pour sa violation.
    """
    prose = {
        id(noeud.value)
        for noeud in ast.walk(arbre)
        if isinstance(noeud, ast.Expr) and isinstance(noeud.value, ast.Constant)
    }
    return [
        noeud
        for noeud in ast.walk(arbre)
        if isinstance(noeud, ast.Constant)
        and isinstance(noeud.value, str)
        and id(noeud) not in prose
    ]


def test_le_balayage_voit_nos_modules():
    """Un balayage vide passerait au vert sans rien couvrir."""
    assert len(_sources()) >= 10


def test_aucun_module_ne_nomme_un_fichier_d_identifiants():
    """**L'énoncé public, enfin tenu par autre chose que la discipline.**

    Un échec ici n'est pas forcément une faute : c'est le signal qu'un
    chemin de fichier d'identifiants vient d'entrer dans notre code. Il
    demande alors que l'énoncé d'`examples/README.md` soit repris dans la
    même demande — sans quoi le dépôt publierait une affirmation fausse.
    """
    fautifs = [
        f"{chemin.relative_to(RACINE).as_posix()}:{noeud.lineno} -> {noeud.value!r}"
        for chemin in _sources()
        for noeud in _chaines_executees(ast.parse(chemin.read_text(encoding="utf-8")))
        if NOM_DE_FICHIER.search(noeud.value)
    ]
    assert fautifs == [], (
        "Un fichier d'identifiants est nomme dans notre code : "
        f"{fautifs}. `examples/README.md` affirme le contraire, et il est public."
    )


def test_aucun_module_n_importe_l_analyseur_de_netrc():
    """Le chemin qui n'écrit aucun nom de fichier.

    `netrc.netrc()` lit `~/.netrc` sans que la chaîne `.netrc` figure nulle
    part : le contrôle précédent ne le verrait pas, et c'est tout l'objet de
    celui-ci.
    """
    fautifs: list[str] = []
    for chemin in _sources():
        arbre = ast.parse(chemin.read_text(encoding="utf-8"))
        nom = chemin.relative_to(RACINE).as_posix()
        for noeud in ast.walk(arbre):
            if isinstance(noeud, ast.Import):
                fautifs += [
                    f"{nom}:{noeud.lineno}"
                    for alias in noeud.names
                    if alias.name.split(".")[0] == MODULE_PROSCRIT
                ]
            elif (
                isinstance(noeud, ast.ImportFrom)
                and noeud.module
                and noeud.module.split(".")[0] == MODULE_PROSCRIT
            ):
                fautifs.append(f"{nom}:{noeud.lineno}")
    assert fautifs == [], f"`{MODULE_PROSCRIT}` est importe par : {fautifs}"
