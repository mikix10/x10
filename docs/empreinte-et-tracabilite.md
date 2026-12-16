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

> **Révision du 15/12/2026 — la disposition du conteneur est mesurée.** La
> section ci-dessus reste exacte pour `T-19`. Une mesure de plus la complète :
> **à instant figé, deux écritures du même jeu rendent les mêmes octets**,
> disposition interne comprise. Le contrôle s'exécute hors ligne —
> `test_a_instant_fige_deux_ecritures_rendent_les_memes_octets`. Même portée
> qu'au-dessus : une source, voie GRIB2 vers NetCDF-CF.

## Ce que l'empreinte doit couvrir — trois propriétés

Elles se lisent sur les objets que la chaîne manipule, et chacune se réfute
par une mesure.

| | Énoncé | Réfutée si |
|---|---|---|
| **P-A** | Deux `Retrieval` de mêmes `dataset`, `selection` et `origin`, sur une source non actualisée, rapportent des `artefacts` de **même empreinte** | une empreinte d'artefact diffère |
| **P-B** | Les `outputs` que la chaîne en tire portent alors les **mêmes** `output_digests` | un `output_digests` diffère |
| **P-C** | Entre ces deux passes, **seul** le compte rendu écrit au journal diffère | un écart subsiste ailleurs que dans le journal |

**« Source non actualisée » se mesure et ne se suppose pas.** Une `selection`
ne fige pas nécessairement le réseau de prévision : la condition est **même
réseau résolu, et `origin_last_modified` inchangé**.

**État au 15/12/2026.** `P-B` est **réfutée** — c'est l'écart que cette note
mesure. `P-A` n'est **pas mesurée** : la comparaison porte sur les sorties,
jamais sur les octets des artefacts d'entrée. `P-C` est ce vers quoi la
séparation ci-dessous conduit.

## Quel champ relève de la donnée, et lequel relève de l'exécution

Un champ est objectivement associable à **la donnée rapportée ou à son
traitement**, ou bien il ne décrit que **l'exécution qui l'a rapportée**. La
règle se lit champ par champ, elle ne se déduit pas d'un récit.

| Champ | Propriété de | Fichier | Compte rendu |
|---|---|---|---|
| `Retrieval.dataset`, `.origin`, `.agent`, `.license`, `.rights` | la donnée rapportée et sa provenance | oui | oui |
| `Retrieval.selection` | l'ordre, donc ce qui a été rapporté | oui | oui |
| `Retrieval.origin_last_modified` | la donnée, **datée par l'origine** | oui, attribut `x10_origin_last_modified` | oui |
| coordonnée `forecast_reference_time` | la donnée, **datée par le producteur** | oui | — |
| `Retrieval.retrieved_at` | **l'exécution** | aujourd'hui dans `history` | oui |
| l'instant d'écriture | **l'exécution** | aujourd'hui dans `history` | les bornes de l'exécution |

**Les deux dernières lignes sont l'écart**, et elles seules. Les quatre
premières sont déjà en place : une sortie porte déjà la date de l'origine et
celle du producteur, de sorte que **le fichier ne perdrait aucune date**.

**Écart connu, 15/12/2026** : `origin_last_modified` n'est renseigné que par
**une source sur six**. Pour les cinq autres, la date déclarée par l'origine
n'existe pas dans la sortie, et ne doit pas y être inventée (**C3**).

## Quand la question se pose, et quand elle ne se pose pas

Une seconde collecte n'a lieu que si l'on ignore que la donnée est inchangée.
Deux règles se suivent donc, et ne s'opposent pas :

1. **Faut-il collecter ?** Si l'origine signale l'absence de changement, la
   collecte n'a pas lieu, et la question de l'empreinte ne se pose pas.
2. **Que porte la sortie, une fois collecté ?** C'est l'objet de cette note.

**Et la première a besoin de la seconde.** Un signal d'origine est une
autorité, qui se vérifie avant d'être reprise (**C10**). La seule
vérification locale possible est de comparer ce qui vient d'être rapporté à
ce que l'on détient — donc par empreinte. Tant que `P-B` est réfutée, cette
vérification ne peut pas se faire.

**État du contrôle au 15/12/2026** : X10 ne fait **aucune requête
conditionnelle** — ni `If-Modified-Since` ni `If-None-Match` — et ne saute
aucun téléchargement. `origin_last_modified` n'en est pas un : il enregistre
la date déclarée par l'origine, il ne l'interroge pas.
