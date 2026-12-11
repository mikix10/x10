# x10-client — assembler la chaîne, et dire ce qu'on a fait

**L'API sert, le client consomme.** C'est la phrase qui distingue ce membre
de [`x10-api`](../x10-api/README.md), et elle décide de ce qui a sa place
ici.

Ce paquet **appelle** le socle ; il n'en fait pas partie. Il n'implémente
aucune logique de domaine : il assemble une acquisition, un décodage, une
normalisation, une écriture et un contrat de sortie, puis rend un compte
rendu de ce qui s'est passé.

## À quoi il sert

**À exploiter X10 à la main**, depuis un carnet ou un script, avec son propre
espace de stockage et sa propre configuration.

> **Aucun extra « carnet » n'est déclaré, et c'est une mesure.** En ajouter
> un — JupyterLab et Matplotlib — coûtait **1 202 lignes à `uv.lock`**, que
> la CI vérifie à chaque demande de fusion et que Dependabot suivrait, pour
> des dépendances qu'aucun test n'exerce. Un carnet apporte son propre
> outillage ; le client n'a pas à le déclarer pour lui.

```python
from x10_client import Session
from x10_connectors import MeteoFrancePntRequest

session = Session.from_env()
report = session.run(
    MeteoFrancePntRequest(model="arome", grid="0025", packages=("SP1",), time_ranges=("00H06H",))
)
print(report.summary())
```

**Et à éprouver la chaîne de bout en bout**, de notre côté. Les tests des
paquets exercent chaque étape ; rien n'exerçait leur enchaînement.

```bash
x10 run meteofrance-pnt-opendata --package SP1 --time-range 00H06H
x10 run ecmwf-ifs-opendata --parameter 2t --step 12 --origin aws --origin ecmwf
x10 observe
```

**Une source par sous-commandement, et son nom est celui du journal.** Les
deux sélections n'ont aucun champ commun : à plat, `--stream` passé à la
republication aurait été accepté ici et ignoré par le connecteur. Et la
première colonne d'`x10 observe` se recolle telle quelle derrière `x10 run`,
les deux lisant la même constante.

`python -m x10_client …` reste équivalent ; `x10` est ce qu'un conteneur
appelle, sans dépendre de l'interpréteur ni du répertoire de travail.

### En deux temps, sans retélécharger

`run()` est la composition de trois étapes publiques. Un carnet qui a déjà
rapporté cent quarante mébioctets les garde et rejoue ce qu'il veut :

```python
acquisition = session.acquire(request)  # une seule fois
granules = session.normalise(acquisition)  # autant de fois qu'on veut
```

Et un granule déjà sur le disque se traite sans acquisition du tout :

```python
session.normalise_granule(Path("arome_SP1_00H06H.grib2"))
```

## Configuration

Lue de l'environnement, jamais codée en dur.

| Variable | Rôle | Défaut |
|---|---|---|
| `X10_DESTINATION` | où déposer les artefacts et les sorties | obligatoire |
| `X10_MAX_BYTES` | plafond de volume par acquisition | celui du connecteur |
| `X10_STATE` | où accumuler les comptes rendus | `<destination>/.x10` |
| `X10_JOURNAL` | **où vit le journal des exécutions** | le dossier d'état |
| `X10_PUBLISH` | **le dossier servi** : le dernier réseau complet, sous un nom stable par produit | aucun : rien n'est publié |
| `X10_RETENTION_HOURS` | âge au-delà duquel un réseau antérieur quitte la destination, publication configurée | 48 |

### `X10_PUBLISH` : une adresse par produit, le dernier réseau complet derrière

La destination garde chaque réseau sous son nom complet —
`arome__0025__SP1__00H06H__2026-12-07T03-00-00Z__heightAboveGround2-instant__r2-t2m.nc`.
Le dossier servi n'en garde qu'un par produit, **sans le réseau** :
`meteofrance-pnt-opendata__arome__0025__SP1__00H06H__heightAboveGround2-instant__r2-t2m.nc`.
Une collection servie par `x10-api` depuis ce dossier garde donc son adresse
d'un réseau à l'autre.

- La bascule n'a lieu que si **tous** les granules de l'exécution sont
  `complete` ; sinon chaque sortie est retenue, et le réseau précédent reste
  servi. Un réseau plus ancien que celui servi ne le remplace pas non plus.
- Le remplacement est atomique : un lecteur voit l'ancien fichier ou le
  nouveau.
- Chaque sortie, publiée ou retenue, figure au compte rendu (`publication`)
  avec sa collection, son réseau et l'empreinte du fichier : c'est ce qui
  identifie après coup une livraison passée.
- La destination ne doit pas être sous le dossier servi, que le serveur
  parcourt en profondeur : la configuration est refusée.
- Les fichiers de la destination dont le réseau est plus ancien que la
  rétention en sont retirés (`expired` au compte rendu). Sans `X10_PUBLISH`,
  rien n'est retiré.
- Une collection de la source que plus aucune exécution ne renouvelle —
  produit arrêté ou renommé — quitte le dossier servi au-delà de la
  rétention (`retired`). Seuls les fichiers `<source>__…nc` publiés par X10
  sont touchés.
- Un réseau que la source n'a pas pu juger complet (Météo-France : aucun
  réseau du même cycle pour comparer) n'est pas publié.
- Un échec de nettoyage — fichier illisible, suppression refusée — est
  inscrit (`cleanup_failures`) et ne fait pas échouer l'exécution.

Écarts relevés le 08/12/2026 :

- **La bascule n'est pas tout-ou-rien** : un échec sur une sortie la retient,
  et laisse basculées celles qui l'ont été ; chacune est au compte rendu.
- **Deux exécutions concurrentes d'un même produit ne sont pas
  sérialisées** au-delà d'une relecture du réseau servi juste avant le
  renommage.

Ce que le serveur fait d'une publication pendant qu'il tourne :
[exposition-ogc](../../docs/exposition-ogc.md).

### `X10_JOURNAL`, et pourquoi ce n'est pas `X10_STATE`

`X10_STATE` est un dossier ; le journal est un **emplacement**, qui peut
n'avoir aucun chemin. Un conteneur emporte son disque en mourant : pour que
les exécutions survivent au pod, le journal se pose ailleurs.

```bash
X10_JOURNAL=s3://un-seau/x10/journal   # demande l'extra `s3`
X10_JOURNAL=/var/lib/x10/journal       # un chemin nu reste accepté
```

**Rien ne se replie en silence.** Un `s3://` sans l'extra, ou un schéma
qu'aucun adaptateur ne sert, fait **refuser le départ** — avant le premier
octet téléchargé, et en nommant la commande à taper. Écrire sur le disque
local à la place donnerait un journal qui disparaît avec le conteneur, après
avoir eu l'air de fonctionner.

Les identifiants et le point de terminaison se règlent par la chaîne
standard de `boto3`. **X10 n'en lit aucun, n'en nomme aucun et n'en
journalise aucun** : un paquet publié ne détient pas de secret.

## Secrets

**C'est ici, et nulle part ailleurs, qu'un identifiant a sa place.** La règle
du dépôt — « X10 ne porte aucun secret » — veut dire que les *paquets* n'en
détiennent aucun : le client résout, le connecteur reçoit une valeur déjà
résolue en paramètre. Un test interdit à tout fichier de `packages/` de lire
l'environnement.

| Variable | Source |
|---|---|
| `X10_MF_APPLICATION_ID` | identifiant d'application Météo-France |
| `X10_ECMWF_DATASTORES_TOKEN` | jeton d'accès personnel ECMWF — ouvre CDS, ADS et EWDS |
| `X10_EARTHDATA_TOKEN` | jeton utilisateur Earthdata — ouvre NASA HLS |

`credentials.ENVIRONMENT` fait foi : c'est lui qu'il faut lire si cette
table et le code divergent. **Seul `X10_EARTHDATA_TOKEN` est lu par une
acquisition** — `nasa_hls` est le seul module à déclarer `CREDENTIAL` ; les
deux autres servent les sondes de `probes/`.

**Une variable par part et par source.** Certains services demandent deux
valeurs — un `login` et un mot de passe —, et `Credentials` porte donc des
**parts nommées** plutôt qu'une valeur unique. Les entasser dans une seule
variable avec un séparateur les mélangerait au premier identifiant contenant
ce séparateur.

**Et la source est l'émetteur de l'identifiant, pas le catalogue.** Mesuré le
19/10/2026 : un seul jeton ECMWF ouvre CDS, ADS et EWDS, et les trois rendent
la même identité — même `sub`, même `id`, même `email`. Une entrée par
catalogue aurait fait stocker le même secret trois fois, sans qu'aucune
révocation séparée soit possible. Ce qui diffère d'un magasin à l'autre est
l'acceptation des politiques, tenue **par magasin** : un `403` qui les nomme,
là où un jeton inconnu rendrait `401`. Confondre les deux conclurait à deux
comptes.

```python
session = Session.from_env()
session.credentials.available  # ('ecmwf_datastores',) — les sources utilisables
session.credentials.incomplete  # celles dont il manque une part
session.credentials.require("ecmwf_datastores")  # le jeu complet, ou une erreur
```

Un identifiant posé à moitié n'est **pas** « disponible » : le dire serait un
mensonge qui se paierait au moment de la requête.

### Ce qui protège réellement ces valeurs — et qu'il ne faut pas casser

**Ce sont l'annotation de type et Pydantic qui protègent les secrets, et non
du code propre à X10.** Les parts sont déclarées ainsi :

```python
parts: dict[str, dict[str, SecretStr]]
```

Le type `SecretStr` affiche `**********` partout où la valeur serait rendue —
dans un affichage, un message, une sérialisation JSON —, y compris lorsqu'il
est imbriqué dans un dictionnaire. Seul un appel explicite à
`get_secret_value()` donne la valeur réelle.

**Il est donc proscrit de simplifier ces annotations.** Écrire
`dict[str, dict[str, str]]` à la place suffirait à faire apparaître les
secrets en clair dans les journaux et dans l'historique d'exécutions, qui est
permanent — et sans aucun signe : rien ne tomberait en panne.

Par sécurité supplémentaire, X10 embarque deux tests :

- l'un **vérifie que la conversion automatique en `SecretStr` a bien lieu**,
  y compris quand une valeur est fournie en texte brut ;
- l'autre **parcourt toute la surface publique** de l'objet au lieu
  d'énumérer les accès connus, de sorte qu'un accès ajouté plus tard soit
  couvert sans qu'on ait à y penser.

Une seconde protection vit côté `x10-connectors` : `observability.redact`
retire la chaîne de requête des URL avant qu'elles n'atteignent le journal,
car une bibliothèque HTTP met volontiers l'adresse complète dans son message
d'erreur. **C'est le filet, pas la méthode** — un secret ne voyage jamais en
paramètre d'URL quand un en-tête existe.

### Le plus durable que la source émette

Le jeton de Météo-France vaut **une heure**. Le poser en variable
d'environnement condamnerait toute exécution plus longue, et toute exécution
lancée une heure plus tard. C'est donc l'identifiant de longue durée qui se
configure ici, et le connecteur — seul à connaître le protocole de sa
source — qui fait l'échange.

**Toutes les sources n'offrent pas ce choix.** Earthdata n'émet qu'un jeton
utilisateur : rien de plus durable n'existe derrière lui, et c'est donc lui
qui se pose ici, avec l'échéance que cela impose à l'exploitant. Elle est
mesurée et datée dans [examples/README](../../examples/README.md), et
`Credentials.check_expiry` refuse un jeton périmé avant la première requête.

## Options de traitement

`NormaliseOptions` rend explicites cinq décisions que la chaîne prenait en
dur. Les défauts ne changent rien au comportement ; ils se lisent, désormais.

| Option | Défaut | Ce qu'elle décide |
|---|---|---|
| `errors` | `"raise"` | lever, ou rendre un compte rendu en `failed` |
| `dropped_fields` | `"tolerate"` | tolérer un recouvrement de noms courts en le **nommant**, ou s'arrêter |
| `write` | `True` | écrire les sorties, ou s'arrêter au décodage |
| `strict_units` | `True` | refuser une unité sans correspondance UDUNITS plutôt que deviner |
| `compress` | `4` | niveau `zlib` des sorties |

**`run()` force `errors="report"`**, parce que rendre compte est son métier :
un granule fautif n'emporte pas les autres, et l'exécution est tout de même
accumulée. Appelée directement, `normalise_granule` **lève** — c'est le
comportement d'une bibliothèque, et qui l'appelle veut la trace.

> Cinq champs, et la liste ne s'allongera pas sans raison. Le motif a un mode
> de ruine connu : l'objet d'options finit par absorber la notification, le
> cache, la reprise — des fonctions qu'on n'a pas. **Un champ n'entre ici que
> s'il correspond à une décision que la chaîne prend déjà.**

## Ce qu'un consommateur lit

`PipelineReport` est l'interface ; `GranuleReport` est le détail de
diagnostic. **Le granule est l'unité que le producteur publie** — un
consommateur a demandé « AROME SP1, 00H06H », pas deux granules rendant
chacun N hypercubes. Il répond donc à ses cinq questions au premier niveau,
sans ouvrir `granules` :

| Clé | Question |
|---|---|
| `verdict` | puis-je m'en servir |
| `outputs` | où est ma donnée |
| `dropped` | qu'est-ce qui manque |
| `license` | sous quelles conditions |
| `selection` | ce que j'avais demandé |
| `granule_count`, `complete_count`, `partial_count`, `failed_count` | dans quelle mesure |

Les quatre verdicts, **tous produits quelque part** :

| Valeur | Sens |
|---|---|
| `complete` | tout ce qui est entré est ressorti |
| `partial` | la donnée est là, amputée, et ce qui manque est nommé |
| `failed` | ce granule n'a pas pu être traité ; `error_type` dit pourquoi |
| `not_assessed` | on ne s'est pas prononcé — l'acquisition a échoué |

## Deux règles qui ne sont pas négociables

### Constater la disponibilité, ne pas la tester

Chaque acquisition réelle dit déjà si la source a répondu, en combien de
temps et pour quel volume. **La disponibilité se déduit de ce trafic**, elle
ne se mesure pas par des requêtes synthétiques.

Une sonde n'est légitime que là où le trafic réel ne passe pas, et alors sous
la forme la moins coûteuse — requête conditionnelle ou en-tête seul, jamais
un téléchargement complet pour vérifier qu'une source répond.

> Notre crédit auprès d'un producteur est un bien commun et fini. Une sonde
> qui télécharge pour vérifier qu'on peut télécharger le dépense pour rien.

Conséquence assumée : l'observation a des trous là où l'usage est rare. Mieux
vaut un trou connu qu'une mesure payée par le producteur.

**Deux taux, et leur écart est le signal.** `success_rate` dit la part des
exécutions où **la source a répondu** ; `usable_rate` celle où la donnée est
sortie **complète**. Les confondre masquerait exactement la situation où un
producteur sert parfaitement une donnée que nous ne savons pas traiter.

> Et `run()` n'est jamais sans trace. Avant le 16/10/2026, un échec de
> décodage faisait remonter l'exception **avant** l'accumulation : un
> téléchargement réussi ne laissait rien, et comme les connecteurs lèvent au
> lieu de rendre un échec, `success_rate` valait structurellement `1.0`.
> L'accumulation est désormais dans un `finally`, et un connecteur qui lève
> produit un compte rendu composé par le client.

### Le compte rendu n'est pas une interface

`PipelineReport` est un **prototype interne**, et il le restera tant qu'un
intégrateur n'aura pas dit ce dont il a besoin. Il n'est pas versionné, il
n'est pas documenté comme contrat, et il peut changer sans préavis.

Ce qui est en revanche arrêté : **il référence le contrat de sortie, il ne le
contient pas.** Le contrat décrit la forme d'une source et ne bouge que si le
producteur bouge ; le compte rendu décrit une exécution et diffère à chaque
fois. Les fusionner détruirait l'invariance qui fait du contrat un indicateur
de dérive. Leur comparaison produit le verdict.

## Ce que ce paquet ne fera jamais

- **Porter de la logique de domaine.** Décoder, corriger ou interpréter
  appartient aux paquets. Un client qui s'en charge devient un paquet
  fantôme, et le socle se vide sans que personne le décide.
- **Être une dépendance.** `services/` consomme, il n'est jamais consommé.
  Aucun fichier de `packages/` ne doit l'importer.
- **Reprendre les tests des paquets.** Ceux-ci doivent rester validables
  seuls, par qui les installe sans ce client. Les tests d'ici portent sur
  **l'assemblage et la configuration**, pas sur le décodage ni sur
  l'écriture.
- **Ordonnancer.** Pas de planification, pas de file, pas de service
  résident : une entrée exécutable qu'un ordonnanceur extérieur appelle.
