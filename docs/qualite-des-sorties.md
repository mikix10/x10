# Qualité des sorties — plausibilité, preuves de la chaîne, table de conformité

**Mesuré le 07/12/2026** sur les six sources intégrées : IFS d'ECMWF,
AROME 0,025° et ARPEGE 0,25° de Météo-France, Sentinel-2 L2A, Copernicus DEM,
NASA HLS L30 et GOES-19 ABI.

## Ce qui est arrêté

**Trois sujets de vérification, trois noms, et aucun ne se fond dans un
autre.**

| Sujet | Nom | Ce qui est jugé | Vocabulaire | Où |
|---|---|---|---|---|
| notre code | test | le comportement du logiciel | EARL | `tests/`, [conformite](conformite.md) |
| un tiers, à une date | sonde | un constat sur un producteur tient-il ? | EARL, sens inversé | [divergences-observees](divergences-observees.md) |
| une valeur produite | contrôle de plausibilité | la donnée est-elle vraisemblable ? | QARTOD pour la donnée, EARL pour la chaîne | `x10_connectors.plausibility` |

**Le verdict naît d'une comparaison d'identités**, la même pour tous les
formats : chaque identité de l'entrée — paramètre GRIB, variable netCDF,
bande raster — est servie, écartée par une règle nommée (`excluded`), ou
perdue (`dropped`). Un raster nomme en plus ce qu'une bande servie a perdu :
`<bande>:clipped`, `<bande>:scale`. **Seule une perte rend `partial`**, et
toute perte est nommée dans `dropped`. L'identité GRIB est celle du
paramètre, sans type de niveau ni traitement : un paramètre perdu sur un
seul de ses niveaux n'est pas vu. Les attributs ne sont pas inventoriés ; un retrait se lit au
compte rendu et dans une ligne `history` par règle. Le vent dérivé n'est
retiré que si u et v le reconstituent dans le même contexte. Vocabulaire :
[vocabulaire](vocabulaire.md), « Pertes et retraits ».

**La plausibilité est un axe à part du verdict.** `verdict` dit si tout ce
qui est entré est ressorti, la plausibilité si ce qui est ressorti est
vraisemblable. Une collecte peut être `complete` et suspecte. Le compte
rendu porte les deux, côte à côte : `plausibility_flag` et
`conversion_outcome`.

**Deux vocabulaires, repris sans ajout.** Une valeur se juge en drapeaux
QARTOD — `GOOD`, `UNKNOWN`, `SUSPECT`, `FAIL`, `MISSING`, codes 1 à 4 et 9 —,
parce que QARTOD connaît l'état « suspect » qu'EARL n'a pas : un record battu
n'est pas une valeur fausse. Une affirmation de la chaîne — une unité
réécrite, un fichier écrit — se juge en résultats EARL. Ajouter un
« suspect » à EARL aurait été énoncer *dans* un schéma que nous ne
gouvernons pas.

**Le paquet fournit le mécanisme, l'application fournit les valeurs.** Les
bornes, relations et tolérances vivent dans une table JSON
(`x10_client/data/plausibility.json`, remplaçable par `X10_PLAUSIBILITY`).
Chaque borne cite sa source, et déclare si elle est `physical`, `specified`
ou `empirical`. **Seule une borne physique rend `FAIL`** : le modèle refuse
une plage de faux qui n'en serait pas une.

**Ne pas avoir pu juger n'est jamais un succès.** Une grandeur sans nom
standard, sans seuil, ou dont l'unité ne se rapproche pas rend `UNKNOWN`,
motivé ; une preuve impossible rend `cantTell` ou `untested`. Dans un
agrégat, `UNKNOWN` l'emporte sur `GOOD`.

**Un contrôle signale, il ne fait jamais échouer un granule.** S'il lève, la
mesure le dit sur son axe ; la donnée, écrite, reste bonne à prendre.

## Les familles de preuves

| Famille | Ce qu'elle vérifie | Rattachement | État |
|---|---|---|---|
| P1 — domaine | chaque valeur d'une grandeur CF dans ses plages | ISO 19157 `DQ_DomainConsistency` | outillée |
| P2 — cohérence interne | une relation entre deux grandeurs, dans une sortie ou entre deux sorties d'une exécution | OMM « internal consistency » | outillée |
| P3 — continuité | sauts, plateaux, monotonie d'un cumul | QARTOD | attend des séries conservées |
| P4 — statistique de champ | moyenne ou percentiles d'un champ | ISO 19157 `DQ_QuantitativeAttributeAccuracy` | attend des séries conservées |
| P5 — confrontation | une grandeur, deux sources, aux seuls nœuds communs | idem, évaluation directe externe | outillée |
| P6 — preuve de la chaîne | unité réécrite au facteur un ; fichier relu identique | EARL | outillée |

**P6 ne prouve que ce que la chaîne fait.** X10 ne convertit aucune valeur :
il réécrit la chaîne d'unité du GRIB dans la grammaire UDUNITS. La preuve est
donc « la réécriture est une identité », lue contre `GRIB_units`. Le fichier
écrit est relu **brut** — ni masquage ni mise à l'échelle — et doit porter
exactement les valeurs attendues ; ses coordonnées et ses bornes de temps,
relues décodées, aussi.

**P5 ne regrille rien.** La méthode dépend de la grandeur, et ce choix
n'appartient pas à l'outil ([agregation-et-reechantillonnage](agregation-et-reechantillonnage.md),
§ 3). Deux sources ne se comparent qu'à leurs nœuds communs, longitudes
ramenées à [-180, 180), au même instant, au même niveau et avec le même
traitement statistique : un instantané ne se compare pas à un maximum. Un désaccord est suspect au-delà d'une part
déclarée, **jamais faux** : il ne dit pas laquelle des sources se trompe.

## Ce que la mesure a établi

Trois passages le 07/12/2026, sur de petites sélections : un réseau IFS
(six paramètres de surface, échéance 6 h), AROME 0,025° SP1 et SP2 (tranche
00H06H), ARPEGE 0,25° SP1 (000H024H), une fenêtre Sentinel-2 et Copernicus
DEM au large de Marseille, deux canaux GOES-19 ; un quatrième, le même jour,
pour NASA HLS sur la même fenêtre — 15,7 % de réflectances négatives en
rouge, 41,3 % en proche infrarouge.

| Source | Verdict | Plausibilité | Preuves de la chaîne |
|---|---|---|---|
| IFS | `complete` | `GOOD` sur les grandeurs à seuil ; P2 évalué entre granules | `passed` |
| AROME 0,025° | `complete` | `GOOD` une fois la tolérance d'empaquetage posée ; P2 évalué entre SP1 et SP2 | `passed` |
| ARPEGE 0,25° | `complete` | `GOOD` sur les grandeurs à seuil | `passed` |
| Sentinel-2 L2A | `complete` | `SUSPECT` : réflectances négatives, voir plus bas | `passed` |
| NASA HLS L30 | `complete` | `SUSPECT` : réflectances négatives, comme Sentinel-2 | `passed` |
| Copernicus DEM | `complete` | `GOOD` | `passed` |
| GOES-19 ABI | `complete` | `GOOD` en infrarouge ; le canal visible n'a pas de nom standard | `passed` |

**Pertes et retraits, remesurés le 07/12/2026** sur les mêmes granules :
aucune perte. GOES-19 : 42 variables en entrée, coordonnées comprises ;
2 grandeurs servies avec leurs coordonnées, leurs bornes de balayage et leur
projection ; 5 variables restituées en attribut — position nominale de la
plateforme, taux d'erreurs de transmission ; 28 écartées par une règle —
statistiques de scène, emprise, coefficients d'étalonnage et télémétrie —,
et sur le canal visible le nom standard retiré (X10-DIV-0028). AROME SP1 et ARPEGE SP1 : direction et force du vent
écartées, composantes présentes. AROME SP2 : 11 paramètres en entrée,
13 variables en sortie, rien d'écarté.

**Le drapeau seul ne suffit pas.** Sur presque toute exécution réelle, un
champ sans nom standard ou sans seuil — les composantes de rafale d'AROME,
le drapeau de qualité de GOES — rend `UNKNOWN`, qui l'emporte à juste titre
sur `GOOD`. Le compte rendu porte donc aussi la **couverture**, combien de
mesures ont pu juger sur combien (`plausibility_coverage`).

**P5, IFS contre ARPEGE, le 07/12 à 06 h** : 1 038 240 nœuds communs, toute
la grille globale à 0,25°, sans aucune interpolation. Température à 2 m :
1,8 % des nœuds au-delà de 5 K. Pression au niveau de la mer : 0,3 % au-delà
de 5 hPa. Les deux sont sous la part tolérée de 10 %. **Deux instants
différents ne se comparent jamais** : le dernier réseau IFS disponible et
celui d'ARPEGE n'en avaient d'abord aucun en commun, et la mesure l'a dit.

**Trois défauts que seule la donnée réelle montrait.**
- **La hauteur.** cfgrib nomme la coordonnée `heightAboveGround` et en fait
  une dimension de longueur 1. La chercher sous le nom `height` manquait
  toutes les sorties GRIB : aucun seuil « sous abri » ne s'appliquait. Elle
  se reconnaît désormais à son `standard_name`.
- **L'empaquetage.** Les trois fractions nuageuses d'AROME portent un
  décalage constant d'environ +0,003 % sur toute leur plage — minimum
  0,0033, maximum 100,0033. La borne [0, 100] est juste ; une **tolérance**
  déclarée, de 0,01 %, dit ce que le codage ajoute sans déplacer la borne.
  Sans elle, le contrôle criait sur 39 % des points.
- **Des relations jamais rencontrées.** Le point de rosée et la température
  arrivent dans deux fichiers : SP1 et SP2 chez AROME, un granule par
  paramètre chez ECMWF. P2 ne s'évaluait jamais ; il s'évalue désormais
  entre les sorties d'une exécution. **On n'apparie que ce qui ne laisse
  aucun choix** : grille identique et même traitement statistique. Chaque
  paire disjointe est jugée — deux tranches donnent deux paires — ; un champ
  comparable à deux partenaires rend la relation ambiguë. AROME
  porte quatre champs `air_temperature` — l'instantané, le maximum et le
  minimum à 2 m, et un champ au niveau de la surface ; seul l'instantané à
  2 m se rapproche du point de rosée. Sur l'IFS, chaque dépassement valait
  exactement 0,0541 K, un pas d'empaquetage : la tolérance de suspicion est
  de 0,1 K.

**Une preuve d'applicabilité : Sentinel-2.** Sur une fenêtre surtout
marine, 60 % des réflectances lues à l'origine `earth-search-c1` sont
négatives, et P1 les marque suspectes. P5 entre les deux origines de la
même prise de vue montre que l'origine `earth-search-l2a` les **écrête** à
zéro : les pixels où les origines divergent sont **exactement** ceux que P1
marquait, au pixel près. Deux contrôles génériques, sans connaissance de la
source, désignent l'écart déjà recensé
([X10-DIV-0021](divergences-observees.md)). C'est aussi ce qui confirme que la
borne inférieure d'une réflectance doit rester une suspicion : en `FAIL`,
l'origine la plus fidèle aurait été la plus mal notée.

## Ce qui a été écarté

- **Les tables CMIP6 comme source de bornes.** Leurs champs `valid_min` et
  `valid_max` sont **vides** : 0 variable sur 150 dans `Amon`, `day` et
  `6hrPlevPt`, mesuré le 04/12/2026. Les bornes citées pour `tas` venaient
  d'une ancienne documentation CMOR, et étaient empiriques.
- **`valid_min` et `valid_max` de CF.** Dans le mécanisme NUG qu'ils servent,
  une valeur hors plage est **manquante**, pas implausible.
- **Élargir une borne pour absorber l'empaquetage.** Une définition — une
  fraction ne dépasse pas 100 % — ne devient pas une mesure ; la tolérance
  est un champ à part.
- **Un regrillage pour P5.** Voir ci-dessus.

## Ce qui reste ouvert

- **Le coût.** Chaque sortie est relue en entier et copiée en flottants
  64 bits ; une variable de 500 Mo peut monter à 2 ou 3 Go. Un traitement par
  blocs sera nécessaire avant de gros volumes. `NormaliseOptions(plausibility=False)`
  coupe le contrôle.
- **Les seuils** sont posés sur sources citées et vérifiées ; ils restent à
  relire par un expert de chaque domaine. Les tolérances de P5 sont
  **provisoires**.
- **P3 et P4** attendent que les sorties soient conservées.

## Comment rejouer

La table de conformité se régénère par
`X10_CONFORMITE_UPDATE=1 uv run pytest workspace-tests/test_conformite.py`.
Les contrôles de plausibilité tournent à chaque `x10 run`, et leurs mesures
sont au journal des exécutions, avec le compte rendu.
