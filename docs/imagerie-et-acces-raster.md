# L'imagerie satellite, et l'accès raster

Ce que le dépôt a arrêté pour la première famille de sources qui n'est pas
de la prévision numérique : **des images d'observation**, servies en COG et
décrites par des catalogues STAC. Les écarts constatés chez les hôtes sont
dans [divergences-observees.md](divergences-observees.md) ; le vocabulaire
qu'elles introduisent, dans la pierre de Rosette de
[vocabulaire.md](vocabulaire.md).

Ouverte le 01/12/2026.

## Ce que la mesure a établi avant toute décision

Mesures du 30/11 et du 01/12/2026, sur la scène Sentinel-2 du 27/08/2023,
tuile 35SNA, lue chez plusieurs hôtes publics.

- **Chercher est ouvert, télécharger rarement.** Six catalogues STAC
  répondent sans compte ; sur cinq où une donnée a été demandée, un seul la
  sert sans compte ni signature.
- **Une même scène ne donne pas la même valeur selon l'hôte.** Les deux
  collections Sentinel-2 d'Earth Search diffèrent de 1 000 comptes : l'une a
  retranché le décalage radiométrique et le déclare encore, l'autre le
  déclare dans le fichier sans l'appliquer. NDVI médian 0,157 ou 0,077 sur
  la même fenêtre. Appliquer l'échelle et le décalage **déclarés dans le
  fichier** donne la même réflectance, 0,0864, aux deux.
- **Retrancher le décalage à des entiers non signés écrête l'eau** : les
  réflectances négatives que le décalage existe pour conserver valent toutes
  1 dans la première collection.
- **Ni `rasterio` ni `rioxarray` n'appliquent l'échelle par défaut**, et
  `rioxarray` ne l'applique, sur demande, que si le fichier la déclare.
- **Un aperçu perd l'échelle.** Un COG NASA HLS déclare 0,0001 en pleine
  résolution et 1,0 à l'aperçu de premier niveau.
- **Un refus d'accès se présente comme un fichier illisible.** Sans jeton,
  GDAL ne dit pas « 401 » mais « format non reconnu ».

## Décisions arrêtées le 01/12/2026

- **X10 livre des champs physiques.** Une bande ou un indice sort en
  grandeur physique sous convention CF, comme le GRIB aujourd'hui. Ni
  composé d'image, ni tuile de visualisation.
- **Première source : Sentinel-2 L2A sur STAC.** C'est là que la mesure a
  trouvé le risque, et la source l'exerce entier : catalogue, plage
  d'octets géographique, décalage, deux collections divergentes.
- **Une zone d'intérêt, pas une tuile.** Le volume cible n'est pas connu ;
  la chaîne lit une **fenêtre** et écrit du NetCDF-CF. Le passage à des
  tuiles entières reste ouvert et se tranchera avec le stockage.
- **Jusqu'à la version 1.0, chaque utilisateur emploie ses propres
  identifiants.** Le client résout ceux de qui l'exécute ; aucun compte
  partagé. Les sources sans compte passent d'abord.
- **Grandeur physique ou donnée telle que servie : ouvert.** La réponse
  appartient à l'intégrateur ; X10 livre la grandeur physique et **signale**
  l'écart de déclaration en attendant.

## Le régime d'accès raster

**Un COG est tuilé : la plage d'octets porte la géographie.** C'est l'inverse
du GRIB2, où elle porte le paramètre et l'échéance
([sources-et-acces.md](sources-et-acces.md)). Lire une fenêtre ne coûte que
les tuiles qui la couvrent.

## Les quatre chaînes, et ce qu'elles exercent

Chacune va du catalogue ou du listage jusqu'au NetCDF-CF écrit, contracté et
rendu compte par le client. Mesures du 01/12/2026, fenêtre de Rhodes pour
les trois premières.

| Chaîne | Accès | Ce qu'elle exerce | Sortie mesurée | Verdict |
|---|---|---|---|---|
| **Sentinel-2 L2A** — `copernicus_sentinel2` | STAC Earth Search, deux collections, sans compte | décalage radiométrique, écrêtage, redondance **de valeurs** | rouge médian 0,083 dans les deux collections | `c1-l2a` complet ; `l2a` partiel sur l'eau, perte nommée |
| **Copernicus DEM GLO-30** — `copernicus_dem` | STAC Earth Search, compartiment `s3://` réécrit en `https` | grandeur déjà physique, grille latitude-longitude | altitude 66 à 398 m | complet ; licence non instruite, visible |
| **NASA HLS L30** — `nasa_hls` | CMR-STAC, jeton Earthdata de l'utilisateur | authentification, redirection vers une URL signée, codage signé | rouge médian 0,0847 | complet |
| **GOES-19 ABI L2** — `noaa_goes` | listage de compartiment, trois hébergeurs, sans compte | netCDF déjà CF, projection géostationnaire, redondance **exacte** | 273,3 K au canal 13 ; même SHA-256 chez les trois | complet ; mention de licence trompeuse gardée à côté |

**La redondance comme contrôle** (`crosscheck`) : sur la même requête, les
deux collections Sentinel-2 concordent sur terre (176 pixels sur 306 304 en
désaccord à un pas de quantification près, soit 0,06 %) et sont en
**rupture** sur la côte (100 % des 607 046 pixels, jusqu'à 0,025). Mesuré le
03/12/2026 ; la première mesure, à une tolérance fixe de 0,005, comptait
40 pixels sur terre. Le constat du 30/11, fait à la main, est
devenu un contrôle.

## Ce que la mise en œuvre dit de X10

**Ce qui a servi sans modification** : la `Distribution` par origine et la
bascule ; la gradation de `Retrieval` — `rights = None` pour une licence non
instruite ; les sondes et leur registre ; l'écriture atomique et le contrôle
de chemin ; la rédaction des journaux ; la règle « le client résout, le
connecteur reçoit ». **Le contrôle des noms CF a trouvé seul un défaut du
producteur** (X10-DIV-0028) : il avait été écrit pour le GRIB.

**Ce qui a dû être généralisé, en peu de lignes** : la trace `history` qui
disait toujours « GRIB2 » ; le contrat qui ne lisait un référentiel que dans
les attributs GRIB ; deux unités UDUNITS (`1`, `rad`) ; l'aiguillage du
client par format de granule ; une fabrique d'options de commande.

**Ce qui a été ajouté** : emprise, acquisition et bande dans les modèles ;
trois facettes au catalogue ; trois modules transverses — `stac`, `geotiff`,
`crosscheck` — et quatre modules sources. Huit écarts nouveaux au registre
(X10-DIV-0021 à 0028).

**Ce qui ne généralise pas encore**, et pourquoi c'est écrit : deux familles
de référentiels seulement (I-17) ; GOES pris en fichier entier (I-32) ; une
sortie en `float32` (I-13) ; un inventaire d'imagerie dérivé des
**descriptions** des sources et non des fichiers (I-33).

## Ce qui reste ouvert

- **Grandeur physique ou telle que servie** : la question est posée à
  l'intégrateur ; X10 livre la grandeur physique et signale.
- **Le volume** : fenêtre ou tuile entière décidera du stockage et du format.
- **Trois licences non instruites** — Copernicus DEM, NASA HLS, NOAA — dont
  le texte n'a pu être relu depuis le poste de mesure.
  **Révision du 07/12/2026 : instruites.** Le relief, sur le texte de sa
  licence (annexe CSCDA de l'ESA, version du 15/02/2024, article 6) :
  producteur Airbus Defence and Space GmbH, concédant l'ESA ; le catalogue,
  qui nommait l'ESA producteur, est corrigé (X10-DIV-0029 pour le champ
  STAC). HLS, sur la déclaration `CC0-1.0` du producteur, écrite comme
  telle : producteur le LP DAAC, que la collection STAC déclare ; elle ne
  déclare aucun concédant, et X10 écrit en concédant le déclarant de la
  renonciation — une lecture, pas un constat. GOES, sur les conditions NODD. **Une sortie dont les droits ne sont
  pas instruits n'est plus exposée** : le constat du tableau ci-dessus,
  « licence non instruite, visible », ne vaut plus pour le relief.

## Registre des choix

Chaque choix porte **son impact** et **ce qu'il généralise** : c'est ce qui
permettra de juger, une fois les chaînes faites, ce qui vaut pour l'imagerie
seule et ce qui vaut pour X10.

| # | Choix | Écarté | Impact | Généralise ? |
|---|---|---|---|---|
| I-01 | Les deux collections Earth Search sont **deux distributions d'un même jeu**, et non deux jeux | deux `Dataset` | la redondance devient un contrôle : leurs valeurs physiques doivent coïncider sur terre | oui — c'est la règle « une distribution par origine », éprouvée sur un contenu qui diverge en partie |
| I-02 | Une bande se nomme par son **nom commun STAC** (`red`, `nir`) dans `Variable.band` | le nom du producteur (`B04`, `SR_B4`) | une requête « le rouge » trouve Sentinel-2 et Landsat sans connaître leurs codes | oui — c'est la vue normalisée contre la vue source, déjà tranchée pour le GRIB |
| I-03 | La longueur d'onde est en **micromètres** dans le catalogue, en mètres dans le fichier CF | une seule unité partout | le catalogue reste lisible au regard de STAC ; la conversion se fait à l'écriture | non — propre aux bandes spectrales |
| I-04 | La version de traitement voyage avec **ce qui est rapporté**, pas avec le jeu | un champ de `Dataset` | deux prises de vue d'un même jeu peuvent différer de version sans que le catalogue mente | oui — la règle « chaque élément s'attache au niveau où il varie » |
| I-05 | Les noms de plateforme sont **normalisés à la construction** du modèle | une comparaison sans casse à chaque usage | une facette ne perd plus d'hôte ; un nom brut ne peut plus entrer | oui — C4, même classe que les coquilles de vocabulaire du GRIB |
| I-06 | Une emprise qui traverse l'antiméridien s'écrit **ouest > est**, et `intersects` la découpe | la refuser, ou exiger deux emprises | un jeu du Pacifique s'exprime en une emprise, comme en STAC | oui — toute source globale |
| I-07 | Une zone d'intérêt **n'écarte pas** un jeu sans emprise décrite | l'écarter | un catalogue incomplet ne masque pas un jeu ; l'appelant tranche | oui — même règle que l'échéance inconnue |
| I-08 | Une plateforme demandée **écarte** un jeu sans acquisition | le garder comme inconnu | une prévision n'a pas de satellite : c'est un fait, pas une inconnue | oui — distinguer « non renseigné » de « sans objet » |
| I-09 | La nébulosité **n'est pas une facette du catalogue** : elle se filtre à la recherche des granules | une facette de `Query` | le catalogue décrit le jeu ; la nébulosité varie d'une prise de vue à l'autre | oui — règle I-04 |
| I-10 | `Query.narrow` **revalide** au lieu de copier | `model_copy` | une plateforme mal écrite ne contourne plus la normalisation en passant par `narrow` | oui — tout validateur de `Query` |
| I-11 | Le granule est une **fenêtre GeoTIFF** qui garde la déclaration du fichier source et porte en balises celle du catalogue | un NetCDF dès l'acquisition ; un fichier annexe | la normalisation confronte les deux déclarations sans catalogue ni annexe ; acquérir et normaliser restent séparables | oui — le granule « se défend seul », règle du lot 15 sur les annexes |
| I-12 | Un granule par **item et par bande**, chacun sur sa grille native | un granule multibande rééchantillonné | aucune bande n'est rééchantillonnée en silence ; 10 m et 20 m coexistent | oui — on refuse d'hériter d'un rééchantillonnage implicite |
| I-13 | La sortie porte la **grandeur physique en `float32`**, valeur manquante en NaN | les entiers d'origine avec `scale_factor`/`add_offset` | l'écrivain NetCDF commun reste inchangé ; aucune ambiguïté sur l'échelle à appliquer | partiel — le choix est à revoir si le volume l'impose (D4) |
| I-14 | Le **fichier fait foi** ; le catalogue ne sert que s'il est seul à déclarer, et se signale | le catalogue d'abord | 0,0864 dans les deux collections ; -0,0136 évité | oui — c'est C10 : une autorité se vérifie, et la donnée est la première |
| I-15 | Une valeur codée **sans échelle déclarée** sort sans nom standard (`undeclared`) | lever ; deviner 1e-4 | la donnée sort, l'affirmation cède — première tension tranchée d'`AGENTS.md` | oui — même règle que « retirer plutôt que renommer » du GRIB |
| I-16 | L'**écrêtage** se mesure au plancher du codage et rend le granule `PARTIAL` au-delà de 1 % | le minimum observé ; un simple signal | l'eau écrêtée par un hôte est une perte nommée, pas une note | oui — le verdict suit ce qui est perdu |
| I-17 | Deux familles de référentiels seulement : **UTM/WGS84** et **latitude-longitude WGS84** | une traduction générale par PROJ | aucun `grid_mapping` deviné ; une troisième famille lèvera | non — C8, à généraliser au troisième cas |
| I-18 | Les noms CF de l'imagerie vivent dans **`geotiff.CF_IMAGERY`**, relevée par le test réseau du tableau CF | des littéraux | le contrôle existant couvre l'imagerie sans rien ajouter | oui — sixième table relevée |
| I-19 | Une adresse d'actif n'est lue que si elle est en `https` **et** chez un hôte que la source déclare | faire confiance au catalogue | un catalogue compromis ne fait pas lire GDAL ailleurs | oui — toute URL venue d'un tiers |
| I-20 | La mention d'attribution est **recopiée mot pour mot** de l'avis juridique, `[Year]` compris | remplir l'année | conforme au texte ; l'année des données se lit dans `time`. **Révisé le 07/12/2026** : `[Year]` est rempli de l'année UTC de l'acquisition dans `acknowledgement`, et la mention telle que l'avis l'écrit reste lisible sous `x10_attribution_template` ; sans instant d'acquisition, l'écriture est refusée | à revoir — un intégrateur peut préférer l'année remplie |
| I-21 | Une adresse `s3://` n'est lue qu'**après réécriture** vers l'adresse `https` d'un compartiment que la source déclare | la lire par le pilote S3 de GDAL ; deviner l'adresse publique | un seul chemin de lecture, contrôlé comme les autres | oui — toute source sur compartiment public |
| I-22 | Une licence dont le texte n'a pas pu être lu sort par son **seul identifiant**, `rights` à `None` | reconstituer la mention de mémoire | l'absence se voit dans le fichier ; elle appelle une instruction. **Révisé le 07/12/2026** : un tel fichier n'est plus exposé, et les trois sources concernées sont instruites | oui — c'est la gradation « non instruit » de `Retrieval` |
| I-23 | Le **jeton** n'est envoyé qu'à l'origine qui l'exige, et ne franchit pas une redirection vers un autre hôte | un jeton par connecteur | un hôte sans compte ne reçoit jamais l'identifiant d'un autre | oui — tout identifiant porté par en-tête |
| I-24 | HLS **L30 et S30 sont deux jeux**, et seul L30 est intégré | deux origines d'un même jeu | des prises de vue différentes ne se substituent pas ; S30 recouperait Sentinel-2 | oui — « deux origines ne sont interchangeables que si elles servent le même contenu » |
| I-25 | Un module source déclare **`CREDENTIAL`** ; le client résout l'identifiant de l'utilisateur et le transmet | le connecteur lit l'environnement | aucun secret dans `packages/` ; jusqu'à la v1.0, l'identifiant est celui de qui exécute (D5) | oui — toute source authentifiée |
| I-26 | Un jeton de **60 jours** entre au vocabulaire des identifiants, contre la règle « jamais un jeton » | un identifiant et mot de passe échangés à chaque exécution | le mot de passe du compte ne transite pas ; la règle visait les jetons d'une heure, révision écrite à côté | à réviser dans `credentials.py`, fichier protégé, gardé local |
| I-27 | La redondance se contrôle **sur les valeurs normalisées**, pixel à pixel, sans rééchantillonner ; une grille différente est déjà une rupture | comparer des métadonnées ; rééchantillonner pour comparer | mesuré le 01/12/2026 : terre concordante, côte en rupture à 100 % — le constat du 30/11 devient automatique | oui — toute source à plusieurs origines |
| I-28 | La comparaison **impose une origine par lecture** et ne décide rien | laisser la bascule ; refuser d'office | une origine en panne n'est pas comparée à elle-même ; la politique reste celle de l'intégrateur | oui — sépare contrôle et politique |
| I-29 | Les **trois hébergeurs de GOES-19** sont trois origines d'un même jeu ; le listage se fait chez le premier | trois listages, trois protocoles | même SHA-256 mesuré chez AWS, Google et Azure : la redondance est exacte, la bascule suffit | oui — c'est le cas que `Distribution` décrivait dès l'origine |
| I-30 | Un produit **déjà CF** est repris tel quel — grandeur, échelle, drapeau de qualité, projection — et ses noms passent par `CF_IMAGERY` | renormaliser | la normalisation se réduit à vérifier et à porter la provenance | oui — « on ne réinvente pas ce qui est conforme » |
| I-31 | Une mention de licence trompeuse **du fichier** n'est pas reprise, mais gardée sous `x10_source_license_statement` | la recopier ; la jeter | troisième tension d'`AGENTS.md` : exploitable, et la forme d'origine lisible à côté | oui — toute métadonnée source contredite par la diffusion |
| I-32 | Un fichier GOES se prend **entier** : le produit CONUS est déjà un secteur | découper par emprise en projection géostationnaire | pas de calcul de projection à écrire ; 4 Mo par canal | non — à revoir si le disque plein est visé (D4) |
| I-33 | Le catalogue d'imagerie est **engendré** depuis les descriptions des modules sources et versionné (`imagerie.json`) | le tenir à la main | une source qui change d'origine ou de bande produit une ligne de `git diff` ; « le rouge sur Rhodes » se résout en deux jeux | oui — même mécanique que `meteofrance.json` ; mais l'inventaire vient ici des **descriptions**, pas des fichiers |
| I-34 | Un nom standard **du producteur** absent du tableau CF est retiré, gardé sous `x10_source_standard_name`, et la grandeur sort | le reprendre ; lever | trouvé par le contrôle existant du dépôt, non par relecture : le nom des canaux réfléchis de GOES-19 n'est pas CF (X10-DIV-0028) | oui — c'est « retirer plutôt que renommer », et le contrôle transverse a couvert l'imagerie sans modification |
| I-35 | Les coordonnées géostationnaires sortent en **angles de balayage** (`projection_x_angular_coordinate`, `rad`), et non sous le nom que porte le fichier | recopier `projection_x_coordinate` en radians | un consommateur ne se trompe plus d'un facteur 35 786 km ; noms vérifiés au tableau CF | oui — un nom standard engage son unité, même hors des grandeurs |
| I-36 | Une origine qui exige un jeton **échoue avant toute requête** si aucun n'est fourni | laisser le producteur refuser | le refus est nommé (`MissingTokenError`) au lieu de se lire comme une page HTML | oui — toute source authentifiée |
| I-37 | L'**échéance d'un jeton se lit dans le jeton** : un jeton expiré est refusé avant toute requête, et l'approche de l'échéance (7 jours) se signale | laisser le producteur refuser | après le 30/01/2027, l'échec se nommera `ExpiredCredential` et non « pas un TIFF » | oui — tout jeton porteur d'une échéance |
| I-38 | La **tolérance** d'une comparaison se déduit du **pas de quantification** que chaque fichier déclare ; la **part** de pixels en désaccord est une politique, fournie par l'appelant (1 % par défaut dans `cross_check`) | une tolérance absolue de 0,005 et une part fixées dans le paquet | la tolérance vaut dans l'unité de la grandeur — réflectance, kelvin, mètre ; sans pas déclaré, la comparaison lève au lieu de supposer. Révise I-27 : le 0,005 était justifié par un « bruit radiométrique » non mesuré | oui — C6 : le paquet fournit le mécanisme, l'application la valeur |
| I-39 | **GDAL ne détient jamais le jeton** : la redirection est résolue par le contrôle préalable, et GDAL lit l'adresse finale | poser le jeton dans la configuration GDAL | plus de redirection suivie par GDAL depuis un hôte authentifié ; une option GDAL globale au processus ne porte plus de secret | oui — tout accès authentifié par redirection signée |
