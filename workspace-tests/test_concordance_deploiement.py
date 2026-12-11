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
import tomllib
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

#: Une instruction `COPY`, dépouillée de ses options. **Insensible à la
#: casse, et c'est un correctif du 11/12/2026** : Docker accepte `copy`, donc
#: un motif ancré sur `^COPY` échouait **ouvert** — une ligne en minuscules
#: devenait invisible au contrôle au lieu de le faire rougir. Les motifs
#: voisins échouent fermé ; celui-ci ne le faisait pas.
_COPY = re.compile(r"^COPY\s+(.*)$", re.MULTILINE | re.IGNORECASE)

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


#: La ligne qui installe, et ce qu'elle installe : le membre, et ses extras.
_UV_SYNC = re.compile(r"^RUN uv sync .*$", re.MULTILINE)
_PACKAGE = re.compile(r"--package\s+(\S+)")
_EXTRA = re.compile(r"--extra\s+(\S+)")

#: Le nom d'une dépendance, dépouillé de ses extras, de sa version et de son
#: marqueur : `eccodeslib>=2.49; sys_platform != 'win32'` donne `eccodeslib`.
_NOM_DE_DISTRIBUTION = re.compile(r"^\s*([A-Za-z0-9._-]+)")
_EXTRAS_DEMANDES = re.compile(r"\[([^\]]*)\]")

#: **Ce qu'il faut importer pour prouver qu'une distribution est là.**
#:
#: Tenue à la main, et c'est délibéré : dériver le nom d'un module de celui
#: de sa distribution serait deviner à la place du producteur — `pystac-client`
#: donne `pystac_client`, mais `eccodeslib` ne donne rien du tout. Une
#: distribution absente de cette table **fait échouer** le contrôle : une
#: dépendance nouvelle force donc une décision, au lieu de passer en silence.
#:
#: `None` veut dire « rien à importer », et la raison est écrite à côté.
DISTRIBUTION_VERS_MODULE: dict[str, str | None] = {
    "boto3": "boto3",
    "cfgrib": "cfgrib",
    "eccodes": "eccodes",
    # Roue qui ne fournit que la bibliothèque C : `eccodes` la charge, elle
    # n'expose aucun module Python à importer.
    "eccodeslib": None,
    "fsspec": "fsspec",
    "netCDF4": "netCDF4",
    "pygeoapi": "pygeoapi",
    "pystac-client": "pystac_client",
    "rasterio": "rasterio",
    "tinydb": "tinydb",
    "xarray": "xarray",
}


def _membres() -> dict[str, dict]:
    """Les `pyproject.toml` du workspace, indexés par nom de distribution."""
    trouves: dict[str, dict] = {}
    for famille in ("packages", "services"):
        for fichier in sorted((RACINE / famille).glob("*/pyproject.toml")):
            contenu = tomllib.loads(fichier.read_text(encoding="utf-8"))
            trouves[contenu["project"]["name"]] = contenu
    return trouves


def _distributions(membre: str, extras: list[str]) -> set[str]:
    """Les distributions tierces qu'installent ces extras de ce membre.

    Un extra d'un membre peut en viser un autre — `x10-client[grib]` vise
    `x10-connectors[grib]` —, donc la résolution descend tant qu'elle reste
    dans le workspace. Ce qui en sort est une distribution tierce.
    """
    membres = _membres()
    trouvees: set[str] = set()
    a_voir = [(membre, extra) for extra in extras]
    vus: set[tuple[str, str]] = set()
    while a_voir:
        courant = a_voir.pop()
        if courant in vus:
            continue
        vus.add(courant)
        nom, extra = courant
        declarees = membres[nom]["project"].get("optional-dependencies", {}).get(extra, [])
        for brute in declarees:
            correspondance = _NOM_DE_DISTRIBUTION.match(brute)
            assert correspondance, f"dependance illisible : {brute}"
            cible = correspondance.group(1)
            if cible in membres:
                demandes = _EXTRAS_DEMANDES.search(brute)
                for suivant in demandes.group(1).split(",") if demandes else []:
                    a_voir.append((cible, suivant.strip()))
            else:
                trouvees.add(cible)
    return trouvees


def _installe_par(texte: str) -> tuple[str, list[str]]:
    """Le membre et les extras que la ligne `uv sync` de cette recette pose."""
    ligne = _UV_SYNC.search(texte)
    assert ligne, "aucune ligne `uv sync` dans la recette"
    membre = _PACKAGE.search(ligne.group(0))
    assert membre, "la ligne `uv sync` ne nomme pas de membre"
    return membre.group(1), _EXTRA.findall(ligne.group(0))


def test_chaque_distribution_installee_est_connue_de_la_table():
    """Une dépendance nouvelle force une décision, elle ne passe pas en silence.

    C'est ce qui ferme la classe. Sans ce test, la table ci-dessus se
    désynchroniserait des extras sans que rien ne le dise, et le contrôle
    suivant resterait vert en ne contrôlant plus rien.
    """
    inconnues: dict[str, set[str]] = {}
    for chemin, texte in _textes().items():
        membre, extras = _installe_par(texte)
        manquantes = _distributions(membre, extras) - set(DISTRIBUTION_VERS_MODULE)
        if manquantes:
            inconnues[chemin] = manquantes
    assert not inconnues, (
        "distributions installees et absentes de DISTRIBUTION_VERS_MODULE : "
        f"{inconnues}. Ajouter chacune, avec son module ou `None` et sa raison."
    )


def test_chaque_recette_declare_ce_que_ses_extras_installent():
    """La declaration suit ce que la recette installe, et rien ne l'en dispense.

    **Le defaut que ce test ferme a ete mesure le 11/12/2026** : la recette
    de collecte installait `xarray` et `netCDF4` par les extras `grib` et
    `stac` et ne les declarait pas. Or `grib2.py` et `netcdf_cf.py` ne les
    importent que dans le chemin d'ecriture : la garde d'import passait, la
    sonde passait, et la collecte levait dans le cluster. C'est exactement
    le mode de panne que la declaration existe pour fermer.
    """
    manques: dict[str, list[str]] = {}
    for chemin, texte in _textes().items():
        declares = _MODULES.search(texte)
        assert declares, f"{chemin} ne declare aucun module"
        poses = {nom.strip() for nom in declares.group(1).split(",") if nom.strip()}
        membre, extras = _installe_par(texte)
        attendus = {
            module
            for distribution in _distributions(membre, extras)
            if (module := DISTRIBUTION_VERS_MODULE.get(distribution)) is not None
        }
        if absents := sorted(attendus - poses):
            manques[chemin] = absents
    assert not manques, f"installes et non declares : {manques}"
