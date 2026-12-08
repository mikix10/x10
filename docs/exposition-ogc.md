# Exposition OGC — quel serveur, et ce qu'il faut corriger autour

**Mesuré le 03/12/2026** sur trois sorties réelles de X10 : IFS `2t`, AROME
0,025° `SP1` (vent à 10 m) et une fenêtre Sentinel-2 L2A en UTM 31N.
Candidats : pygeoapi 0.24.0 et Xpublish 0.5.2 avec xpublish-edr 0.12.1, sous
Python 3.12. Chaque requête est faite en processus, par le client de test
du cadriciel.

## Ce qui est arrêté

**pygeoapi est retenu.** Lui seul sert les deux publics d'une même
configuration :
- **les systèmes clients**, de machine à machine, par OGC API EDR ;
- **une visionneuse**, par OGC API Coverages ;
- **le catalogue**, par OGC API Records.

Xpublish ne fournit aucune voie Coverages ni Records : ses extensions
déclarées se limitent à `cf_edr` et à des points d'introspection. Ce
critère suffit, et il ne dépend pas de la performance.

**Licences, relevées sur les métadonnées des paquets installés.** pygeoapi
est sous MIT. Ses dépendances sont sous MIT, BSD ou Apache-2.0, **sauf
`pygeoif`, sous LGPL**, tiré par `pygeofilter`. La LGPL autorise l'usage
comme bibliothèque importée sans étendre ses termes à notre code. C'est ce
qui la distingue de la GPL-2.0 écartée dans
[socle-et-paquetage](socle-et-paquetage.md). Elle n'entre que par l'extra
`serve` de `x10-api`.

## Les mesures

| Requête | pygeoapi | Xpublish |
|---|---|---|
| EDR `position`, IFS et AROME | 200, 200 à 250 ms | 200, 70 à 80 ms |
| EDR `area` | **400** « Unsupported query type » : le fournisseur xarray ne l'implémente pas | 200 |
| EDR `cube` | 200 | — (non exposé) |
| Coverages, `bbox` seul | **200, mais `bbox` ignoré** : 18,8 Mo pour l'IFS, 192 Mo en 14,6 s pour AROME, sur une emprise de 0,8° × 0,6° | — |
| Coverages, `subset=latitude(…),longitude(…)` | 200, 958 o (IFS) et 212 Ko (AROME) | — |
| Coverages, `bbox` + `datetime` | **500** | — |
| Records, catalogue livré | 200 | — |
| Sentinel-2 en UTM | **500**, à toutes les requêtes | **levée** « Only 1D coordinates are supported » |
| Nœud retenu pour `POINT(5.37 43.30)` | (5,25 ; 43,25) | (5,25 ; 43,25) |

## Neuf défauts, et ce que X10 en fait

**1. `bbox` ignoré en silence sur Coverages.** pygeoapi 0.24 n'applique
`bbox` que si un `subset` ou un `datetime` l'accompagne
(`provider/xarray_.py`, `query`). Sans eux, il renvoie le domaine entier,
avec un statut 200. C'est le défaut le plus cher selon C1 : la réponse a
l'air juste.

Un client Coverages qui n'envoie que `bbox` reçoit donc tout le domaine.
Pour AROME, cela dépasse un plafond de téléchargement courant de 128 Mo.

**X10 réécrit `bbox` en `subset` sur les axes de latitude et de longitude,
avant pygeoapi**, quand la requête ne porte pas de `subset` sur ces axes.
Les deux formes ont le même sens dans la norme : la réécriture ne devine
rien (C3). **Un `bbox` qu'elle ne sait pas réécrire est refusé en 400, en
nommant la cause** : un autre `bbox-crs` que CRS84, un nombre de valeurs
différent de quatre, un sud au-delà du nord, une traversée de l'antiméridien.
Le transmettre laisserait pygeoapi l'ignorer, donc rendre tout le domaine.

**Le temps suit la même règle.** pygeoapi lève en 500 sur un `subset`
temporel à valeur unique, et sur une date suffixée par `Z` face à un axe
sans fuseau, sous `subset` comme sous `datetime`. X10 réécrit :
- une valeur unique en intervalle dégénéré ;
- `datetime` en `subset` sur l'axe daté ;
- `Z` ou `+00:00` retiré, parce que CF définit l'axe en UTC quand ses
  unités ne nomment pas de fuseau.

Une visionneuse exige une grille à deux dimensions : sans cette réécriture,
aucune échéance AROME ne s'y affichait.

### La grammaire servie, et sa norme

**La table est fermée** : ce qu'elle ne nomme pas est refusé en 400, en
nommant la cause. Chaque ligne est une promesse de
[la table de conformité](conformite.md), tenue par un test de bout en bout
contre pygeoapi 0.24.

| Forme | Norme visée | Rendu |
|---|---|---|
| EDR `datetime`, instant RFC 3339 | EDR 1.1, A.5.9 | servi ; l'heure sans secondes est lue `:00` ; décalage `Z`, `+00:00` ou `-00:00` exigé, une heure sans décalage est refusée |
| EDR `datetime`, `a/b`, `a/..`, `../b` | EDR 1.1, A.5.9 | servi ; une borne vide vaut `..` |
| EDR `position` à un instant | EDR 1.1, A.5.9 | le pas de cet instant |
| EDR intervalle ouvert au-delà du domaine | EDR 1.1, §9.2 | 204 |
| EDR date seule, liste `a,b`, `../..`, texte illisible | EDR 1.1, A.5.9 | 400 ; les listes d'EDR 1.2 ne sont pas servies |
| Coverages, valeur temporelle unique | Coverages 1.0.0rc4 (brouillon) | l'instant exact, composantes omises à zéro : `"2026-12-02"` est minuit ; sans décalage, l'heure est lue UTC (permission du brouillon) |
| Coverages, intervalle `"d":"d"` | Coverages 1.0.0rc4 (brouillon) | la fin s'étend à sa plus petite composante : la journée |
| Coverages, `*` en borne ; `datetime` ouvert | Coverages 1.0.0rc4 (brouillon) | la borne de l'axe ; `*` seul, le dernier pas |
| Coverages, borne vide sous `subset` (`("a":)`) | Coverages 1.0.0rc4 (brouillon) | 400 : la borne ouverte s'y écrit `*` |
| `subset` mal formé : parties sans virgule, virgule double, axe en casse différente | Coverages 1.0.0rc4 (brouillon) | 400, en nommant l'axe attendu |
| EDR `parameter-name` inconnu, même parmi d'autres | EDR 1.1, §9.2 | 400 |
| sélection d'un seul nœud sur chaque axe | — | servie en point (`PointSeries`) |
| Coverages, axe `time` | Coverages 1.0.0rc4 (brouillon) | l'axe daté de la collection |
| Coverages, `subset` répétés | Coverages 1.0.0rc4 (brouillon) | fusionnés ; un même axe deux fois : 400 |
| tout autre paramètre répété | OGC API Common 1.0, §8.3 | 400 |
| intervalle inversé, en `subset`, `datetime` ou `bbox` | OGC API Common 1.0, §8.3 | 400, EDR comme Coverages |
| `/collections/{c}/instances` et dessous | EDR 1.1, §9.2 | 404 : la classe *Instances* n'est pas servie |
| intersection vide | EDR 1.1, §9.2 ; Coverages 1.0.0rc4 | 204 |

**Trois écarts restent**, écrits aussi dans [la table de conformité](conformite.md) :
- les listes de `datetime` qu'admet EDR 1.2 sont refusées, pygeoapi 0.24 ne
  déclarant que la classe `core` d'EDR 1.0 ;
- une valeur temporelle unique sous Coverages devrait **réduire** la
  dimension (brouillon 1.0.0rc4) : X10 rend un axe `t` à une seule valeur,
  pygeoapi 0.24 découpant toujours par intervalle ;
- `position` rend le nœud le plus proche même pour un point hors de la
  grille : le refuser demanderait de fixer une tolérance au bord, que rien
  ne donne.

**Le domaine temporel n'est pas déclaré dans la configuration.** pygeoapi
le publie dans `extent.temporal`, tiré du fichier, sans `Z` et en
nanosecondes. Le déclarer en texte dans la configuration fait rendre 400 à
toute requête `datetime` : pygeoapi y attend des objets date.

Sont refusés en 400, toujours en nommant la cause :
- un autre décalage horaire qu'UTC ;
- un `subset` illisible ;
- un `datetime` sur une collection sans axe daté ;
- un `bbox` accompagné d'un `subset` sur la latitude ou la longitude. Sur
  un seul axe, pygeoapi remplacerait ce `subset` par l'emprise sans le
  dire ; sur les deux, il lève en 500.
- **tout paramètre que pygeoapi n'honorerait pas**, sur Coverages comme sur
  EDR `position` et `cube` : chaque point d'accès a sa **liste admise**,
  mesurée le 04/12/2026. pygeoapi 0.24 ignorait en silence `scaleSize`
  (envoyé par le pilote `OGCAPI` de GDAL), `z`, `limit`, `within`, `bbox` sur
  `position`, `coords` sur `cube` ; et un `f` inconnu prenait le chemin du
  format natif. La liste est fermée plutôt que les cas (C4) ;
- un `profile` autre que `default`. Le paramètre est **réservé** pour qu'une
  forme de réponse propre à une famille de clients puisse venir sans rompre
  l'existant ; il n'en existe qu'une tant qu'aucun client n'en demande
  d'autre (C8), et il n'est jamais transmis à pygeoapi.

**2. Le système de coordonnées analysé depuis `crs` lève.** pygeoapi passe
les attributs de la variable de projection à `pyproj.CRS.from_cf`, qui les
sérialise en JSON. Chez X10, `GRIB_shapeOfTheEarth` y est un entier NumPy,
que JSON refuse. **La configuration déclare `storage_crs` explicitement**,
ce qui évite l'analyse.

**3. Une collection invalide empêche le serveur de démarrer.** C'est le cas
par défaut de la génération du document OpenAPI. X10 écarte avant la
configuration, avec sa cause, tout fichier dont il sait que pygeoapi ne le
servirait pas juste :
- une grille sans axes latitude et longitude à une dimension ;
- une grille en longitudes 0..360 ;
- des variables sur plusieurs grilles ;
- un fichier sans licence ;
- un fichier dont les droits ne sont pas instruits — sans identifiant de
  licence **ou** sans concédant (ajouté le 07/12/2026) ; un fichier écrit
  avant cette date, dont le concédant n'est pas distingué du créateur, est
  refusé en le disant ;
- un identifiant déjà pris.

Cela ne garantit pas que pygeoapi ouvre tout le reste. Une collection qui
lèverait encore empêcherait le démarrage, ce qui est visible.

**4. Ni pygeoapi ni Xpublish ne portent la licence dans la donnée
servie.** Le CoverageJSON ne garde que les attributs de la variable, pas
les attributs globaux. Xpublish ne montre la licence que sur la page
descriptive du jeu.

**X10 porte donc la licence au niveau de la collection.** Sa description dit
toujours en clair :
- la licence ;
- le concédant ;
- le texte d'attribution exigé ;
- les conditions annexes que la chaîne a écrites dans le fichier.

**Révision du 07/12/2026.** La description nomme le producteur, puis le
concédant avec son rôle, et chaque autre attribut de droits et de
provenance sous son nom, `history` compris. La liste est celle du
rédacteur (`x10_connectors.rights_attributes`), la même que celle du COG :
un test vérifie que les deux canaux portent les mêmes valeurs.

S'y ajoute un lien `rel=license` **quand le fichier porte une URL**. Un
identifiant `LicenseRef-` n'est jamais changé en lien supposé. Quand
l'identifiant et l'attribut brut divergent, les deux sont dits. Les tests
le vérifient. Les enregistrements Records n'en portaient aucune
jusqu'ici. `to_records()` émet désormais `properties.license` : l'identifiant
SPDX commun à toutes les origines, ou `other` quand elles diffèrent. Chaque
lien `item` porte aussi la licence de son origine. Aucune URL de licence
n'est fabriquée : un identifiant `LicenseRef-` n'a pas de page canonique
qu'on puisse supposer.

**5. Le premier fournisseur fixe le type de la collection.** Une collection
déclarée EDR d'abord ne publie aucun lien `coverage`. Un client Coverages
n'en voit alors aucune : mesuré avec une visionneuse, qui listait zéro
collection. Le fournisseur Coverages est déclaré `default`. Les liens EDR
sont publiés dans tous les cas. Contrepartie mesurée : pygeoapi n'annonce
plus `crs` ni `storageCrs` sur la collection, qu'il réserve aux collections
EDR ou Features. Le CoverageJSON servi porte toujours son système de
coordonnées, CRS84, dans `referencing`.

**6. Le titre ne distingue pas les fichiers d'une même source.** Six
sorties AROME d'un même réseau portent le même attribut `title`. Le titre de
la collection lui joint son identifiant.

**7. Une variable sans `units` est écartée en silence.** pygeoapi la
retire de la collection, qui paraît servie et reste vide, sans aucun
paramètre. La suite de conformité EDR y a buté. X10 nomme ces variables dans
la description de la collection, et refuse un fichier qui n'en a aucune
autre.

**8. `f=netcdf` avec une sélection rend 500 sous Windows.** pygeoapi écrit
le NetCDF dans un fichier temporaire encore ouvert, que HDF5 rouvre par son
nom, ce que Windows refuse. Toute sélection est touchée — `subset`, `bbox`,
`properties` —, le fichier entier non. X10 sert Coverages par un **fournisseur
dérivé**, qui exécute la méthode de pygeoapi telle quelle en écrivant dans un
chemin fermé d'un dossier temporaire.

**9. EDR `cube` sur une emprise sans nœud rend 500.** pygeoapi lit la
première coordonnée d'une sélection vide. Le fournisseur EDR dérivé rend
204, l'intersection vide. Une sélection d'**un seul** nœud sur chaque axe
levait aussi, sur Coverages comme sur `cube` : les deux fournisseurs dérivés
la réduisent à un point.

**Constat en amont, non traité ici.** Une sortie AROME `SP1` du 03/12/2026
porte une variable nommée `unknown`, sans unités : le paramètre GRIB 237385,
qu'ecCodes ne reconnaît pas. La chaîne de normalisation l'écrit telle
quelle.

## Essai de bout en bout, le 03/12/2026

Une visionneuse OGC API Coverages, GeoLibre 3.12.0 servie localement, a
affiché le vent à 10 m d'AROME, `u10` sur une échéance, sur une emprise de
2° sur 1,2° autour de Marseille, depuis `x10-api`. Elle a envoyé `bbox` et
`datetime=…Z`, que `x10-api` a réécrits.

Deux limites, mesurées au relevé réseau du navigateur :
- la visionneuse appelle l'API en `http://`, ce que sa politique de contenu
  n'admet que sur la boucle locale. Hors du poste, il faut HTTPS et une même
  origine ;
- son fond de carte vient d'un hôte tiers, et sa politique de déploiement
  ne le règle pas.

Le démonstrateur se lance par
[`deploy/demonstrateur.compose.yaml`](../deploy/demonstrateur.compose.yaml).

## Conformité EDR — suite OGC CITE `ets-ogcapi-edr10` 1.3, le 03/12/2026

La suite a été lancée contre `x10-api` servant huit sorties réelles, classe
`Core`. Résultat : 31 tests, **25 réussis, 1 échec, 5 ignorés**.
- **Ignorés** : `area`, `corridor` et `trajectory`, que le fournisseur
  xarray n'implémente pas, et les deux classes GeoJSON, non déclarées.
- **Échec** : `position`. pygeoapi ne publie pas `output_formats` dans
  `data_queries`, et la suite le lit sans tolérer son absence.

Corriger cela chez X10 demanderait de réécrire les réponses de pygeoapi, ce
que `x10-api` s'interdit. Il réécrit les requêtes, jamais les réponses.

Le même passage avait d'abord révélé le défaut 7 : une collection sans
aucun paramètre faisait échouer ce test autrement.

## Écarts de vocabulaire

Les correspondances sont reportées dans [vocabulaire](vocabulaire.md) :
- pygeoapi identifie un paramètre EDR par le **nom de la variable**
  (`t2m`), et perd le `standard_name` CF ;
- Xpublish le garde dans `observedProperty`, mais émet un `referencing`
  vide, c'est-à-dire sans système de coordonnées.

## Relief et imagerie : des COG servis par URL — 04/12/2026

pygeoapi refuse les grilles projetées et les fichiers datés sans axe : le
relief et l'imagerie n'avaient aucune voie d'API. **`x10-api` les convertit à
l'assemblage en COG** (`x10_api.cog`), depuis le NetCDF X10 — donc avec les
valeurs normalisées des autres canaux —, et les sert sur `/files/{id}.tif`,
plages d'octets comprises ; `/files` en donne l'index (type, licence,
référentiel, source). Un client SIG les lit par URL sans tout télécharger.

- **Le témoin est la fenêtre brute** du producteur : mesuré le 04/12/2026, le
  COG du relief GLO-30 lui est égal au bit (519 120 cellules), celui de
  Sentinel-2 égal au bit à brut × 0,0001 − 0,1 (1 106 614 cellules), même
  géotransformation, même masque. Le même jour, QGIS lit ces deux fichiers
  par URL et en reconnaît le référentiel.
- **Refusés en le nommant** : un fichier sans `crs_wkt` (dont GOES, choix de
  [formats-de-sortie](formats-de-sortie.md)), sans licence, ou une variable à plusieurs pas
  ou niveaux — un COG est un seul champ.
- **Révision du 07/12/2026 : le COG est réservé aux images, par leur
  forme.** Seul un fichier dont l'attribut `cdm_data_type` (ACDD) vaut
  `Image` est converti ; une `Grid` — IFS, AROME, ARPEGE — est refusée, et un
  fichier sans forme déclarée aussi, sorties antérieures comprises. Le
  connecteur déclare la forme. GOES est une `Image`, et reste refusé faute
  de `crs_wkt`. Sont aussi refusés un fichier aux droits non instruits, et
  un identifiant déjà servi — vérifié **avant** toute écriture, de sorte
  que le fichier déjà attribué n'est jamais remplacé.
- **Aperçus au plus proche voisin** : une valeur d'aperçu est toujours une
  valeur du fichier.
- **Licence et attribution** sont dans les métadonnées GDAL et
  `TIFFTAG_COPYRIGHT` ; la date dans `TIFFTAG_DATETIME`. Depuis le
  07/12/2026, les métadonnées GDAL portent tous les attributs de droits et
  de provenance du fichier, les mêmes que la description de collection.
- **Aucun client SIG de bureau générique n'a de voie mesurée vers la
  météo X10.** Le pilote `OGCAPI` de GDAL envoie `scaleSize`, refusé en 400,
  et `/coverage` ne sert pas de GeoTIFF ; le NetCDF reste téléchargeable par
  `f=netcdf`. La visionneuse web mesurée lit la météo par Coverages.
- Un nom demandé n'est jamais joint à un chemin : il est cherché dans la
  liste des fichiers convertis.

## Une adresse par produit, le dernier réseau complet — 07/12/2026

Une collection est un fichier, et son identifiant le nom du fichier. Les
sorties d'une prévision portaient le réseau dans leur nom : chaque réseau
était une collection nouvelle, à une adresse nouvelle. Le client publie
désormais, dans un dossier servi distinct (`X10_PUBLISH`), le dernier réseau
**complet** de chaque produit sous un nom sans réseau. Le réseau servi se lit
dans le fichier (`forecast_reference_time`, coordonnée scalaire) et dans la
description de la collection (« Forecast reference time »).

| | Constat |
|---|---|
| réseaux passés | non servis : la classe *Instances* d'EDR reste à 404 |
| identité d'une livraison passée | au journal : collection, réseau, empreinte du fichier |
| collection que plus rien ne renouvelle | retirée du dossier servi au-delà de la rétention, et nommée au compte rendu (`retired`) |
| Records | décrit le catalogue, pas les sorties : le réseau n'y figure pas |

**Écart : le serveur se configure à son démarrage, et seulement là.**
Mesuré le 07/12/2026 sous Windows, pygeoapi 0.24, en processus :

- **un réseau qui remplace le fichier d'une collection** est servi dès la
  requête suivante — valeurs du nouveau fichier —, mais la description
  garde le réseau du démarrage, comme l'étendue temporelle et l'emprise
  qui bornent `..` et `*` ;
- **un produit nouveau** n'est pas servi : 404 jusqu'au redémarrage ;
- **une collection retirée** disparaît de la liste, et ses requêtes rendent
  500 jusqu'au redémarrage ;
- **sous Windows, un fichier que le serveur tient ouvert** au moment de la
  bascule en refuse le remplacement : la sortie est retenue (`withheld`), le
  réseau précédent reste servi, et rien ne reste dans le dossier servi. Sans
  requête en cours, le remplacement a réussi.

Un redémarrage après chaque publication donne une description juste ; le
décider relève du déploiement.

## Ce qui n'est pas tranché ici

- ~~**L'imagerie projetée** : aucun des deux candidats ne la sert. Elle reste
  hors de l'exposition, et se sert en fichier.~~ **Révisé le 04/12/2026
  (C11)** : elle reste hors d'OGC API, mais elle est servie en COG sur
  `/files` (section précédente).
- **Le stockage** : le serveur lit les NetCDF-CF tels qu'écrits. La
  décision sur Zarr reste ouverte au plan.
