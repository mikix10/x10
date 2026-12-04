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
> mesure. [PLAN.md](PLAN.md) pour l'état des phases.

## Contexte

X10 est la composante d'exploitation de données géo-hydro-océano-météo open data.

Objectif général : fournir une base technique robuste pour exposer ces données open data sous forme d'API à des systèmes clients, avec une architecture évolutive pour des usages futurs en conteneurisation Docker/Kubernetes.

## Cadre fonctionnel

- Plusieurs packages Python à gérer dans un monorepo
- CI/CD sur GitHub
- Publication sur PyPI
- Documentation ReadTheDocs
- Référence technique pour un futur déploiement Docker/Kubernetes
- Architecture pensée comme composant réutilisable par des systèmes clients

## Architecture cible

### Monorepo Python

- Utiliser `uv` et un workspace Python basé sur `pyproject.toml`
- Séparer les composants publiables dans un dossier `packages/`
- Séparer les démonstrateurs / services dans un dossier `services/`
- Python 3.12 comme cible de développement ; la CI exécute en plus deux jobs non bloquants, 3.13 et 3.14, en canaris de compatibilité ascendante
- Licence BSD-3-Clause

### Les six membres du workspace

Quatre paquets publiables sous `packages/`, deux services sous `services/`.
Les volumes à jour sont engendrés dans
[chiffres.txt](workspace-tests/chiffres.txt).

| Membre | Rôle | État |
|---|---|---|
| `x10-models` | modèles Pydantic v2 immuables : unités, emprises, horodatage, provenance, droits | **écrit** |
| `x10-catalog` | registre des sources — producteurs, formats, licences, modalités d'accès — et recherche à facettes | **écrit et peuplé** |
| `x10-connectors` | découverte, téléchargement, décodage GRIB2 et imagerie, normalisation NetCDF-CF | **écrit**, six sources réelles |
| `x10-storage` | persistance : un objet par enregistrement, écrit en entier ou pas du tout | **écrit**, trois adaptateurs, un appelant |
| `x10-api` | exposition OGC API | EDR, Coverages et Records par pygeoapi |
| `x10-client` | l'appelant de la chaîne, son compte rendu et ses sondes | **écrit** |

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

Pour aller plus loin : [CONTRIBUTING.md](CONTRIBUTING.md) décrit la mise en
route complète, les portes de qualité et ce qui est attendu d'une
modification. L'organisation de la suite de tests et la politique de
couverture sont dans [docs/tests-et-couverture.md](docs/tests-et-couverture.md).
Les pièges d'interopérabilité entre GRIB, CF et UDUNITS, et ce que les outils
de la chaîne en font réellement, sont relevés dans
[docs/unites-et-interoperabilite.md](docs/unites-et-interoperabilite.md). Une
seconde note, [docs/agregation-et-reechantillonnage.md](docs/agregation-et-reechantillonnage.md),
établit ce que l'interpolation des producteurs conserve et détruit, et ce
qu'il est donc légitime de déclarer sur un champ. Une troisième,
[docs/intervalles-de-temps.md](docs/intervalles-de-temps.md), traite de la
période sur laquelle porte un champ agrégé — un cumul n'a pas d'instant de
validité, il a une durée. Une quatrième,
[docs/formats-de-sortie.md](docs/formats-de-sortie.md), relève ce que coûtent
et permettent le modèle de données, la compression et le découpage.

## Plan retenu

Sept phases, dont l'état détaillé est dans [PLAN.md](PLAN.md).

1. Initialiser le monorepo et le packaging Python — **faite**
2. Créer le socle commun des paquets techniques — **faite**
3. Définir les paquets métier et données — **en cours**
4. Préparer le démonstrateur API / FastAPI
5. Intégration continue, publication PyPI et gestion des versions — **partiellement faite**
6. Documentation ReadTheDocs — **en cours**
7. Déploiement Docker / Kubernetes

## Où en est le projet

**Deux sources de prévision sont intégrées de bout en bout** : les
prévisions IFS d'ECMWF, et les paquets AROME et ARPEGE de Météo-France. La
donnée est téléchargée avec sa provenance et sa licence, décodée en tableaux
maillés, et normalisée vers les noms standards des conventions CF.

**Quatre sources d'imagerie satellite le sont aussi** : Sentinel-2 L2A,
Copernicus DEM, NASA HLS L30 et GOES-19 ABI. Une fenêtre est lue à distance,
livrée en grandeur physique, et la redondance des origines sert de contrôle
de valeurs — voir [imagerie-et-acces-raster](docs/imagerie-et-acces-raster.md).

Le catalogue est peuplé depuis le 19/10/2026, d'un inventaire **dérivé des
fichiers** plutôt que des descriptifs des producteurs. Le journal des
exécutions est persisté — un objet par exécution, sur disque ou sur magasin
d'objets — et c'est tout ce qui l'est : la donnée acquise n'a pas de
stockage durable, et l'API n'expose aucun point d'entrée.

Deux relevés publiés établissent **par la mesure** ce que les sources
exposent réellement, là où les descriptifs des producteurs s'en écartent :
[AROME](docs/arome-paquets-et-api-ciblee.md) et
[ARPEGE](docs/arpege-paquets-et-api-ciblee.md).
