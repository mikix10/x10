# Architecture fonctionnelle, de bout en bout

**Une carte pour entrer dans le dépôt** : ce que fait X10, par quels
modules, avec quels objets entre eux. Les décisions et leurs mesures sont
dans les notes indexées par [docs/README.md](README.md) ; ce document n'en
tranche aucune, il dit **où elles s'appliquent**.

**Elle ne nomme que des modules et les objets principaux** : le détail —
fonctions, champs, options — se lit dans le code, qui ne se périme pas.

**Une architecture fonctionnelle, plusieurs filières.** Les six fonctions
sont les mêmes pour toute donnée ; chaque **forme** — grille, image, série,
entités… — les réalise par sa **filière**, et chaque **cas d'usage** en
parcourt tout ou partie. Ces termes sont définis dans
[vocabulaire](vocabulaire.md#architecture--architecture-fonctionnelle-cas-dusage-chaîne-fonctionnelle-forme-filière).

## 1. Six fonctions

```
   ┌────────────┐   ┌────────────┐   ┌────────────┐
   │ 1. CHERCHER│──▶│2. RAPPORTER│──▶│ 3. TRADUIRE│
   │  catalogue │   │ le morceau │   │ en langue  │
   │  mesuré    │   │   utile    │   │  commune   │
   └────────────┘   └────────────┘   └─────┬──────┘
                                           │
   ┌────────────┐   ┌────────────┐   ┌─────▼──────┐
   │ 6. SERVIR  │◀──│ 5. RENDRE  │◀──│4. ÉTIQUETER│
   │ en OGC API │   │   COMPTE   │   │ + contrôle │
   │  et en COG │   │ reçu/manque│   │            │
   └────────────┘   └────────────┘   └────────────┘
```

1. **Chercher.** Le catalogue dit ce que chaque jeu de données contient
   **réellement** — relevé en ouvrant les fichiers, pas dans le descriptif du
   producteur — et chez quels hébergeurs. L'appelant choisit la source et
   l'ordre des hébergeurs (voir « Où intervient le catalogue »).
2. **Rapporter le morceau utile** : un paramètre, une échéance, une fenêtre
   d'image, par plages d'octets quand le format le permet. Un hébergeur
   défaillant cède la place au suivant.
3. **Traduire** vers NetCDF-CF : noms standards, unités UDUNITS, grille et
   référentiel décrits.
4. **Étiqueter et contrôler.** Chaque fichier porte sa provenance, sa
   licence et les mentions que la licence impose ; ses valeurs sont
   confrontées à une table de plausibilité, et sa relecture à ce qui a été
   écrit.
5. **Rendre compte.** Chaque exécution laisse un compte rendu au journal :
   complète, partielle — et ce qui manque —, ou en échec, et pourquoi.
6. **Servir** les sorties en OGC API — EDR et Coverages —, le relief et
   l'imagerie en COG, et le catalogue en OGC API Records. Une prévision se
   sert à une adresse stable par produit, qui ne porte que le dernier réseau
   complet : le client l'y bascule quand tous ses granules sont complets.

## 2. Les modules qui les réalisent

```
 x10-client ── Session ────────────────────────────────────────────┐
 │                                                                 │
 │  résout le journal et le connecteur, puis lance l'acquisition   │
 │        │                                                        │
 │        ▼                                                        │
 │  ┌── x10-connectors ── un connecteur par source ────────────┐   │
 │  │ ecmwf_ifs          GRIB2, plages d'octets                │   │
 │  │ meteofrance_pnt    GRIB2, listage du compartiment        │   │
 │  │ stac               COG cherchés en STAC, fenêtre lue     │   │
 │  │                    (Sentinel-2, relief, HLS)             │   │
 │  │ noaa_goes          netCDF-4, listage du compartiment     │   │
 │  └──────────────────────────┬───────────────────────────────┘   │
 │                             │ ConnectorResult                   │
 │                             │   └─ Retrieval : provenance       │
 │                             │        └─ Rights : droits         │
 │                             ▼                                   │
 │  par granule : grib2 · geotiff · noaa_goes   (lecture)          │
 │                contract                      (contrat)          │
 │                netcdf_cf                     (écriture CF)      │
 │                plausibility                  (contrôle)         │
 │        │                                                        │
 │        ▼                                                        │
 │  GranuleReport ×N ─▶ PipelineReport ─▶ journal                  │
 └──────────────────────────────────┬──────────────────────────────┘
                                    ▼
                    x10-storage : mémoire · disque · s3 (extra)

 dossier de *.nc ─▶ x10-api ─▶ pygeoapi : EDR · Coverages
                             ─▶ /files   : COG du relief et de l'imagerie
                             ─▶ Records  : le catalogue, sur option
```

**Où intervient le catalogue.** `x10-catalog` ne figure pas dans la boucle
d'acquisition : un connecteur reçoit l'ordre des origines de son appelant,
qui peut le tenir du catalogue. `x10-api` sert le catalogue en OGC API
Records, sur option.

**Où lire le détail de chaque étape.**

| Étape | Module | Note |
|---|---|---|
| sources et accès | `x10_connectors.ecmwf_ifs`, `meteofrance_pnt`, `stac`, `noaa_goes` | [sources-et-acces](sources-et-acces.md), [imagerie-et-acces-raster](imagerie-et-acces-raster.md) |
| traduction GRIB vers CF | `x10_connectors.grib2` | [triplet-et-tables-grib](triplet-et-tables-grib.md), [unites-et-interoperabilite](unites-et-interoperabilite.md) |
| écriture | `x10_connectors.netcdf_cf` | [formats-de-sortie](formats-de-sortie.md), [vocabulaire](vocabulaire.md) |
| contrôle | `x10_connectors.plausibility`, `contract`, `crosscheck` | [qualite-des-sorties](qualite-des-sorties.md), [conformite](conformite.md) |
| compte rendu | `x10_client.report`, `journal` | ci-dessous |
| exposition | `x10_api` | [exposition-ogc](exposition-ogc.md) |

## 3. Qui dépend de qui

```
            services/ : consomment, ne sont jamais consommés
       ┌──────────────┐                ┌──────────────┐
       │  x10-client  │                │   x10-api    │
       └───┬──────┬───┘                └──────┬───────┘
           │      │                           │
     ┌─────┘      └──────┐                    │
     ▼                   ▼                    ▼
┌───────────┐   ┌────────────────┐     ┌─────────────┐
│x10-storage│   │ x10-connectors │     │ x10-catalog │
└───────────┘   └───────┬────────┘     └──────┬──────┘
 ne dépend              │    aucun lien       │
 d'aucun membre         ▼    entre les deux   ▼
                ┌─────────────────────────────────┐
                │           x10-models            │  ne dépend de rien
                └─────────────────────────────────┘
```

Le graphe suit les imports des sources. La règle de dépendance et
l'interdiction pour un paquet d'importer un service sont tenues par des
tests. Les piles lourdes sont derrière des extras : les paquets de
`packages/` s'installent sans pile scientifique.

## 4. Ce que dit le compte rendu d'une exécution

Chaque exécution produit un `PipelineReport`, versé au journal dès que
l'acquisition est lancée, échec compris. Une erreur de l'appelant — requête
sans connecteur, jeton expiré, journal inaccessible — lève avant.

```
PipelineReport                 une exécution : verdict, sorties, licence,
│                              ce qui manque — lisibles sans ouvrir le détail
├─ acquisition: ConnectorResult    comment l'appel s'est passé
│   └─ retrieval: Retrieval        d'où vient la donnée
│       └─ rights: Rights          ce que sa licence impose
├─ granules: GranuleReport[]       le détail, granule par granule
└─ publication: Publication[]      ce que le dossier servi en a fait :
                                   collection, réseau, empreinte
```

**Le verdict d'une exécution est celui de son pire granule** ; sans granule,
il ne juge rien, et la cause se lit dans l'acquisition. Les champs, et ce que
chaque format sait dire d'une perte, sont dans `x10_client.report`.
