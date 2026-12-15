# Empreinte d'une sortie, et traçabilité de l'exécution

**Deux exigences du projet se rencontrent dans un seul attribut.** Toute
donnée servie porte sa provenance ; et une chaîne doit pouvoir être rejouée.
Mesuré le 14/12/2026 : le même attribut sert la première et empêche la
seconde.

## L'écart, mesuré le 14/12/2026

Deux exécutions du même ordre, séparées de deux minutes et résolvant le
**même réseau de prévision**, ont rendu six sorties NetCDF-CF.

| Ce qui est comparé | Résultat |
|---|---|
| noms des fichiers | identiques |
| tailles, à l'octet | identiques |
| valeurs, variable par variable, sur toutes les variables | **identiques** — aucune différence, aucune variable non comparée |
| attributs | **un seul diffère** : `history`, global |
| empreintes SHA-256 | **les six diffèrent** |

**La chaîne est déterministe sur la donnée, et elle ne l'est pas sur les
octets.** Deux livraisons comparées par leur empreinte se déclarent donc
différentes alors qu'elles portent la même donnée.

## Pourquoi les octets diffèrent

X10 écrit dans `history` un journal d'audit cumulatif. Chaque ligne a la même
forme — **un instant, puis ce que l'étape a fait** :

| Ligne | L'instant | Ce que la ligne dit |
|---|---|---|
| `retrieved …` | quand la donnée a été acquise | le jeu, l'origine effectivement retenue, l'agent et sa version |
| `converted from …` | quand le fichier a été écrit | le format d'entrée, l'agent et sa version |
| `normalised by …` | quand le fichier a été écrit | les empreintes de nos tables, la révision de l'artefact qui a écrit, les versions du décodeur |
| `excluded …` | quand le fichier a été écrit | ce qui a été écarté, et la règle qui le décide |

**Seul l'instant varie d'une exécution à l'autre.** Ce qui le suit est
déterminé par l'entrée et par les versions en place : à entrée constante et
outillage constant, les quatre textes se reproduisent mot pour mot.

## Ce que CF demande, et ce qu'il ne demande pas

*Relevé le 14/12/2026 sur CF-1.11, la version que X10 déclare.*

- **La description normative de l'attribut ne mentionne aucune date.**
  Annexe A, table A.1 : « *List of the applications that have modified the
  original data.* »
- **L'horodatage est une recommandation, et CF la nomme comme telle.**
  §2.6.2 : « *We recommend that each line begin with a timestamp indicating
  the date and time of day that the program was executed.* »
- **CF dit lui-même ce qu'une recommandation engage.** §1.3 : « *An
  application must not depend on a dataset's adherence to recommendations.* »
- **CF nomme le destinataire de ces attributs.** §2.6.2 : « *This information
  is mainly for the benefit of human readers.* »
- **Ni la reproductibilité des octets ni la somme de contrôle n'y sont
  mentionnées** — absence relevée sur les sections lues, non sur la totalité
  du texte.

## Ce que l'écart coûte, et à qui

Comparer deux livraisons par leur empreinte est la comparaison la moins
chère et la plus répandue. Elle conclut ici **« la donnée a changé » là où
elle n'a pas changé**, et le consommateur n'a aucun moyen de le savoir depuis
le fichier : rien dans la sortie ne dit que son empreinte bouge sans que la
donnée bouge. C'est le défaut que le critère **C1** place en premier — celui
qui ne se signale pas.

## Ce qui sépare les deux notions

`history` mêle aujourd'hui deux choses qui n'ont pas le même régime.

| | Ce que c'est | Se reproduit |
|---|---|---|
| **les instants** | une propriété de **l'exécution** : quand le programme a tourné | non, par construction |
| **le reste de la ligne** | une propriété de **la donnée et de son traitement** : d'où elle vient, par quelles versions elle est passée, ce qui en a été écarté | oui |

**La date officielle du producteur n'est dans ni l'une ni l'autre** : elle
est dans la donnée, en coordonnée scalaire `forecast_reference_time`, donc
déjà reproductible et déjà couverte par l'empreinte.

## Où vivent déjà les instants de l'exécution

Le compte rendu d'exécution, écrit au journal, porte **la date d'acquisition,
l'origine effectivement retenue, l'agent et sa version**, et **l'empreinte
SHA-256 de chaque fichier écrit**. Les instants que porte `history` sont donc
déjà tenus ailleurs, dans l'enregistrement qui cite le fichier par son
empreinte.

Contrepartie, à porter telle quelle : **un fichier qui voyage sans son
enregistrement ne dit plus quand il a été produit.**

## Portée de la mesure

Elle porte sur **une source**, par la voie GRIB2 vers NetCDF-CF ; elle
n'établit rien sur la voie raster ni sur une source servie en netCDF. Et la
sonde compare les attributs et les valeurs : **elle n'inspecte pas la
disposition interne du conteneur**. Elle établit donc « `history` seul diffère
parmi ce qui a été comparé », non « `history` seul diffère ».
