# X10 — GeoMetOc Open Data Server

[![CI](https://github.com/mikix10/x10/actions/workflows/ci.yml/badge.svg)](https://github.com/mikix10/x10/actions/workflows/ci.yml)
[![Python 3.12](https://img.shields.io/badge/python-3.12-blue)](https://www.python.org/downloads/release/python-3120/)
[![Licence BSD-3-Clause](https://img.shields.io/badge/licence-BSD--3--Clause-blue)](LICENSE)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)
[![Vérifié par mypy](https://www.mypy-lang.org/static/mypy_badge.svg)](https://mypy-lang.org/)
[![pre-commit](https://img.shields.io/badge/pre--commit-actif-brightgreen?logo=pre-commit&logoColor=white)](https://github.com/pre-commit/pre-commit)

> **Par où entrer.** [CONTRIBUTING.md](CONTRIBUTING.md) pour contribuer —
> mise en route, portes de qualité, et ce qui n'entre jamais dans ce dépôt.
> [AGENTS.md](AGENTS.md) pour le guide de travail complet, y compris pour un
> agent. [docs/README.md](docs/README.md) pour les décisions arrêtées et leur
> mesure. [chaine-de-traitement](docs/chaine-de-traitement.md) pour la carte
> de la chaîne, de bout en bout. [PLAN.md](PLAN.md) pour l'objectif et les
> axes en cours.

## Contexte

X10 est la composante d'exploitation de données géo-hydro-océano-météo open data.

Objectif général : fournir une base technique robuste pour exposer ces données open data sous forme d'API à des systèmes clients, avec une architecture évolutive et une exploitation en conteneur Docker/Kubernetes.

## Cadre fonctionnel

- Plusieurs packages Python à gérer dans un monorepo
- CI/CD sur GitHub
- Publication sur PyPI
- Documentation ReadTheDocs
- Déploiement Docker/Kubernetes, dont les recettes vivent dans [`deploy/`](deploy/)
- Architecture pensée comme composant réutilisable par des systèmes clients

## Architecture cible

### Monorepo Python

- Utiliser `uv` et un workspace Python basé sur `pyproject.toml`
- Séparer les composants publiables dans un dossier `packages/`
- Séparer les démonstrateurs / services dans un dossier `services/`
- Python 3.12 comme cible de développement ; la CI exécute en plus, sans bloquer, 3.13 et 3.14 sous Linux et 3.13 sous Windows et macOS, en canaris de compatibilité
- Licence BSD-3-Clause

### Les six membres du workspace

Quatre paquets publiables sous `packages/`, deux services sous `services/`.
Les volumes à jour sont engendrés dans
[chiffres.txt](workspace-tests/chiffres.txt).

| Membre | Rôle |
|---|---|
| `x10-models` | modèles Pydantic v2 immuables : unités, emprises, horodatage, provenance, droits, qualité |
| `x10-catalog` | registre des sources — producteurs, formats, licences, modalités d'accès — et recherche à facettes |
| `x10-connectors` | découverte, téléchargement, décodage GRIB2 et imagerie, normalisation NetCDF-CF |
| `x10-storage` | persistance : un objet par enregistrement, écrit en entier ou pas du tout |
| `x10-api` | exposition OGC API, et COG du relief et de l'imagerie sur `/files` |
| `x10-client` | l'appelant de la chaîne, son compte rendu et ses sondes |

Comment ils s'enchaînent : [chaine-de-traitement](docs/chaine-de-traitement.md).

## Positionnement technique

Les composants doivent rester indépendants, publiables et réutilisables par d'autres projets, tout en servant de socle technique pour la couche API et l'orchestration du système global.

## Démarrage

```bash
uv sync --all-packages --dev   # installer le workspace et l'outillage
uv run pytest                  # tests
uv run ruff check .            # lint
uv run ruff format .           # format
uv run mypy                    # typage strict
uv build --all-packages        # construire les distributions
```

**Pour voir ce que X10 produit sans lire le dépôt**, le carnet
[examples/x10-en-dix-minutes](examples/x10-en-dix-minutes.ipynb) s'exécute
tel quel, dans n'importe quel environnement Python 3.12 à 3.14 ayant un
accès sortant : il acquiert un paramètre et une échéance d'un modèle ouvert,
puis lit les noms standards, la provenance et la licence **dans la sortie**.

Pour aller plus loin : [CONTRIBUTING.md](CONTRIBUTING.md) décrit la mise en
route complète, les portes de qualité et ce qui est attendu d'une
modification. Les notes techniques — chacune une décision mesurée et datée —
sont indexées par sujet dans [docs/README.md](docs/README.md).

## Plan

L'objectif et les axes en cours sont dans [PLAN.md](PLAN.md).

## Ce que X10 sait faire

**Deux sources de prévision sont intégrées de bout en bout** : les
prévisions IFS d'ECMWF, et les paquets AROME et ARPEGE de Météo-France. La
donnée est téléchargée avec sa provenance et sa licence, décodée en tableaux
maillés, et normalisée vers les noms standards des conventions CF. Le
réseau de prévision est résolu une fois, vérifié dans le fichier reçu, et
porté par le nom et les attributs de chaque sortie ; seul un réseau complet
est publié, sous une adresse stable par produit — voir le
[README du client](services/x10-client/README.md).

**Quatre sources d'imagerie satellite le sont aussi** : Sentinel-2 L2A,
Copernicus DEM, NASA HLS L30 et GOES-19 ABI. Une fenêtre est lue à distance
— le fichier entier pour GOES, qui n'a pas de catalogue STAC —, livrée en
grandeur physique, et la redondance des origines sert de contrôle
de valeurs — voir [imagerie-et-acces-raster](docs/imagerie-et-acces-raster.md).

Le catalogue est peuplé depuis le 19/10/2026, d'un inventaire **dérivé des
fichiers** plutôt que des descriptifs des producteurs. Le journal des
exécutions est persisté — un objet par exécution, sur disque ou sur magasin
d'objets — et c'est tout ce qui l'est : la donnée acquise n'est gardée que le
temps d'une rétention courte, et une livraison passée se retrouve par son
réseau et son empreinte au journal. L'API sert les sorties d'un dossier en
OGC API — EDR, Coverages, Records — par pygeoapi, et le relief et l'imagerie
en COG sur `/files`. Une requête hors de la grammaire servie est refusée avec
sa cause, et une sortie sans droits n'est pas exposée : voir
[exposition-ogc](docs/exposition-ogc.md).

**Le dépôt construit ses propres images de conteneur** : une pour la
collecte, une pour le serveur OGC API. Les deux recettes, le manifeste de
tâche ponctuelle qui lance la collecte et la sonde embarquée vivent dans
[`deploy/`](deploy/). L'image de base y est épinglée par empreinte, chaque
recette déclare les modules que son image doit pouvoir importer, et chaque
image nomme la révision qui l'a construite — que la sortie reporte, de sorte
qu'un fichier produit désigne l'artefact qui l'a produit.

**Trois écarts, au 11/12/2026**, et ils portent sur ce que le paragraphe
ci-dessus laisserait croire :

- cette construction est à **déclenchement manuel**, et n'entre dans aucune
  vérification obligatoire ;
- l'image de collecte installe **cinq des six sources** : le domaine pilote
  n'y démarre pas, et il lève à l'exécution, pas à `--help` ;
- l'empreinte que le manifeste épingle **précède** la recette qui nomme la
  révision, donc l'image qu'il lance ne la porte pas, et la sonde embarquée
  n'y est que dans l'image de collecte ;
- la chaîne qui mène la révision jusqu'au fichier est tenue pièce par pièce
  et **nulle part de bout en bout** : rien n'écrit un fichier pour y relire
  l'attribut, et la [table de conformité](docs/conformite.md) le dit.

**Chaque sortie porte son producteur et sa licence**, identiques d'un canal à
l'autre, et un **verdict** qui distingue ce qui a été perdu — que la sortie
ne permet plus de reconstituer — de ce que X10 a retiré par décision, nommé :
voir [qualite-des-sorties](docs/qualite-des-sorties.md).

Des relevés publiés établissent **par la mesure** ce que les sources
exposent réellement, là où les descriptifs des producteurs s'en écartent ;
ils sont indexés source par source dans [docs/README.md](docs/README.md).
