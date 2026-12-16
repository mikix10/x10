# Les notes techniques de X10

**Chaque note porte les décisions arrêtées de son sujet, avec la mesure et la
date qui les fondent.** Elles ne décrivent pas le code — le code se lit — mais
**pourquoi il est ainsi**, et ce qui a été écarté.

> **À consulter avant de trancher dans un domaine couvert ici.** La plupart
> des questions qui s'y posent ont déjà reçu une réponse mesurée, et la
> rouvrir sans mesure nouvelle est précisément ce que le critère C2 écarte.

## Pour entrer

| Note | Ce qu'elle montre |
|---|---|
| [architecture-fonctionnelle](architecture-fonctionnelle.md) | ce que fait X10 de bout en bout : six fonctions, les modules et les objets qui circulent, qui dépend de qui, le compte rendu d'une exécution |

## Principes

| Note | Ce qu'elle tranche |
|---|---|
| [criteres-de-choix](criteres-de-choix.md) | les onze critères qui tranchent ce qu'aucune note ne couvre, leur ordre, et les cas qui les ont produits |

## Par sujet

### Socle et contribution

| Note | Ce qu'elle tranche |
|---|---|
| [socle-et-paquetage](socle-et-paquetage.md) | Python, Pydantic, volumétrie, build, langue, journalisation ECS, écriture atomique, lexique public |
| [tests-et-couverture](tests-et-couverture.md) | corpus hors ligne, deux vues de couverture, contrat de sortie, signatures, CodeQL |

### Acquisition

| Note | Ce qu'elle tranche |
|---|---|
| [sources-et-acces](sources-et-acces.md) | ECMWF, Météo-France, plages d'octets, place d'un secret, cadence |
| [imagerie-et-acces-raster](imagerie-et-acces-raster.md) | l'imagerie satellite : champs physiques, fenêtre plutôt que tuile, régime COG, registre des choix |
| [catalogue](catalogue.md) | les deux vues, la gradation, l'inventaire dérivé, les facettes, les origines |

### Normalisation vers NetCDF-CF

| Note | Ce qu'elle tranche |
|---|---|
| [triplet-et-tables-grib](triplet-et-tables-grib.md) | la correspondance GRIB vers CF, les versions de tables, les deux contrôles |
| [unites-et-interoperabilite](unites-et-interoperabilite.md) | la forme canonique d'UDUNITS, et sa validation |
| [intervalles-de-temps](intervalles-de-temps.md) | `cell_methods`, périodes d'agrégation, hypercubes non homogènes |
| [agregation-et-reechantillonnage](agregation-et-reechantillonnage.md) | composantes vectorielles, méthode par axe, ce qu'on refuse d'hériter |
| [standards-et-outillage](standards-et-outillage.md) | le modèle LinkML de la chaîne, et les vocabulaires ajoutés |

### Sortie et exposition

| Note | Ce qu'elle tranche |
|---|---|
| [formats-de-sortie](formats-de-sortie.md) | NetCDF-CF, options de `cfgrib`, référentiel géodésique, compression |
| [exposition-ogc](exposition-ogc.md) | le serveur OGC API retenu, les neuf défauts que X10 corrige autour, la grammaire des requêtes, les COG sur `/files` |
| [vocabulaire](vocabulaire.md) | DCAT, PROV-O, INSPIRE, licence contre droits d'accès, le mot `granule` |

### Qualité et preuves

| Note | Ce qu'elle tranche |
|---|---|
| [qualite-des-sorties](qualite-des-sorties.md) | plausibilité des valeurs et preuves de la chaîne : trois sujets, deux vocabulaires, ce que la mesure sur les sources a établi |
| [empreinte-et-tracabilite](empreinte-et-tracabilite.md) | ce qu'une empreinte de sortie recouvre, pourquoi deux exécutions du même ordre n'en rendent pas la même, et ce qui sépare une propriété de la donnée d'une propriété de l'exécution |
| [divergences-observees](divergences-observees.md) | le registre engendré depuis les sondes, et ce qu'une sonde établit |
| [conformite](conformite.md) | **engendrée** : les promesses de la chaîne, les tests qui les tiennent, et celles qu'aucun ne tient |

## Les relevés, source par source

Établis **par la mesure et non par le descriptif du producteur** — ce qu'une
source sert réellement, et où elle s'écarte de ce qu'elle annonce.

| Source | Où vit son relevé |
|---|---|
| ECMWF IFS open data | **aucun relevé dédié** : l'accès est tranché dans [sources-et-acces](sources-et-acces.md) |
| AROME 0,025° | [arome-paquets-et-api-ciblee](arome-paquets-et-api-ciblee.md) |
| ARPEGE, aux deux résolutions | [arpege-paquets-et-api-ciblee](arpege-paquets-et-api-ciblee.md) |
| Sentinel-2 L2A, Copernicus DEM, NASA HLS L30, GOES-19 ABI | [imagerie-et-acces-raster](imagerie-et-acces-raster.md) |

Deux services relevés **sans être des sources intégrées** :
[meteofrance-portail-api](meteofrance-portail-api.md), le portail d'API et ses
services ; [copernicus-data-stores](copernicus-data-stores.md), CDS, ADS et
EWDS — un jeton, trois catalogues.

## Engendrés, ou tenus à la main

Deux fichiers engendrés, jamais tenus à la main :

- `divergences.tsv`, régénéré depuis les sondes de `probes/` :
  `X10_DIVERGENCES_UPDATE=1 uv run pytest workspace-tests/test_divergences.py` ;
- `conformite.md`, régénéré depuis `conformite/promesses.yaml` :
  `X10_CONFORMITE_UPDATE=1 uv run pytest workspace-tests/test_conformite.py`.

Les modifier à la main serait rendre faux le test qui les vérifie. **Sont
tenus à la main**, parce qu'ils sont la source et non un produit : le modèle
LinkML `standards-et-outillage.yaml`, dont dérivent les classes, et
`conformite/promesses.yaml`, qui énonce les promesses.
