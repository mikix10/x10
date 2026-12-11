# Exemples

Des carnets qui s'exécutent tels quels, pour voir ce que X10 produit sans
avoir à lire le dépôt.

| Carnet | Ce qu'il montre | Ce qu'il coûte au producteur |
|---|---|---|
| [x10-en-dix-minutes](x10-en-dix-minutes.ipynb) | acquérir un paramètre et une échéance d'un modèle météo ouvert, le normaliser en NetCDF-CF, puis lire les noms standards, la provenance et la licence **dans la sortie** | **un granule de 0,3 Mio**, un seul paramètre, une seule échéance |

## Deux propriétés que ces carnets tiennent

**La révision est nommée, et elle est imprimée.** Chaque carnet épingle la
révision de X10 qu'il installe et l'affiche. Un carnet qui suivrait une
branche rendrait des résultats différents d'une semaine à l'autre sans que
rien ne le dise ; en contrepartie, un carnet **vieillit**, et c'est visible.

**La lecture passe par l'environnement installé, pas par le noyau.**
L'environnement est en Python 3.12 et porte des modules compilés ; le noyau
qui exécute le carnet peut être sur une autre version, et l'interface
binaire ne se partage pas. Les carnets lisent donc leurs sorties par
sous-processus — c'est moins élégant, et cela évite une panne que rien
n'annonce.

## Les sources qui demandent un identifiant

**Le carnet ci-dessus n'en demande aucun** : la source qu'il acquiert est
ouverte sans inscription. Certaines sources en exigent un, et
**c'est à vous de l'obtenir et de le fournir** — nous n'en distribuons
aucun, et aucun n'est partageable.

| Source | Variable lue | Où le demander |
|---|---|---|
| NASA HLS | `X10_EARTHDATA_TOKEN` | compte sur [urs.earthdata.nasa.gov](https://urs.earthdata.nasa.gov/), puis [engendrer un jeton utilisateur](https://urs.earthdata.nasa.gov/documentation/for_users/user_token) |
| CDS, ADS et EWDS Copernicus | `X10_ECMWF_DATASTORES_TOKEN` | [votre profil CDS](https://cds.climate.copernicus.eu/profile) — **un seul jeton ouvre les trois services** ; mise en place sur [how-to-api](https://cds.climate.copernicus.eu/how-to-api) |
| Météo-France | `X10_MF_APPLICATION_ID` | [portail-api.meteofrance.fr](https://portail-api.meteofrance.fr/), par la création d'une application |

Les noms de variables font foi dans `x10_client.credentials.ENVIRONMENT` :
c'est lui qu'il faut lire si cette table et le code divergent.

**Ce que la chaîne lit aujourd'hui, et ce qui ne la traverse pas.** Un
connecteur reçoit un identifiant quand son module déclare `CREDENTIAL`, et
`nasa_hls` est le seul à le faire : `X10_EARTHDATA_TOKEN` est donc la seule
variable de cette table qu'une acquisition lit. Les deux autres servent les
sondes de [`probes/`](../probes/), qui rejouent les relevés de divergence.

**Aucun fichier de X10 n'analyse un fichier d'identifiants.** Ni `.env`, ni
`.netrc`, ni `.cdsapirc` : le client lit l'environnement, et c'est par là
que tout identifiant entre dans notre code.

**L'énoncé porte sur notre code, pas sur le processus**, et la nuance n'est
pas rhétorique : une bibliothèque tierce garde sa propre chaîne de
résolution, que nous ne coupons pas. `requests`, tiré par `pystac-client`,
consulte `~/.netrc` de lui-même, et `x10_storage.s3` dit déjà la même chose
de `boto3`.

> **Révision du 11/12/2026, et ce qu'elle retire.** Ce paragraphe disait
> jusqu'ici : « **X10 ne lit jamais un fichier d'identifiants** […] il lit
> l'environnement, et rien d'autre. » C'était vrai de notre code et faux du
> processus : `.netrc` y était nommément cité, alors que `requests` le
> consulte sur le chemin STAC, qui est un chemin de source. Ce qui est
> tenu par un contrôle — `workspace-tests/test_surface_identifiants.py` —
> est l'énoncé en gras ci-dessus, et sa portée est celle des modules que X10
> livre ou exécute.

### Sur une plateforme qui fournit un coffre par utilisateur

**Déposez-y vos propres identifiants, un par chemin**, sous
`x10/sources/<source>` — `earthdata`, `ecmwf-datastores`, `meteofrance` —,
la clé portant **exactement le nom de la variable** de la table ci-dessus.
Un lanceur exporte alors sans table de correspondance, et une
correspondance se désaccorde.

Un chemin par source, et non un chemin commun : un secret partagé entre
deux sources serait impossible à révoquer pour l'une sans casser l'autre.

> **Daté du 10/12/2026**, parce que c'est une mesure et non une promesse de
> l'émetteur : un jeton utilisateur Earthdata vaut **60 jours**, et deux au
> maximum coexistent. Les deux autres émetteurs n'annoncent aucune échéance.

## Ce qu'ils ne montrent pas

Ni mise en service, ni exposition : tout meurt avec le noyau d'exécution.
Faire survivre les comptes rendus demande un magasin d'objets — voir
[`deploy/k8s/`](../deploy/k8s/) — et servir les sorties par une interface
normalisée est le rôle de `x10-api`.
