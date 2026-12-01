---
name: security
description: Relecture de sécurité pour X10 — secrets, chaîne d'approvisionnement, et surface d'attaque propre à l'ingestion de fichiers distants (SSRF, traversée de chemin, bombes de décompression, XXE). À invoquer avant toute intégration d'une nouvelle source de données, d'un nouveau moyen d'accès ou d'une nouvelle surface d'exposition, ainsi qu'en cas de suspicion de fuite de secret.
---

# Relecture de sécurité — X10

Document vivant, à compléter au fil des sources et des moyens d'accès intégrés. Si une relecture fait apparaître un risque non listé ici, l'ajouter.

## Quand l'invoquer

- Intégration d'une **nouvelle source de données** ou d'un nouveau producteur.
- Nouveau **moyen ou protocole d'accès** : HTTP Byte-Range, S3, FTP, API authentifiée, OPeNDAP.
- Nouvelle **surface d'exposition** : endpoint d'API, format de sortie, téléversement.
- Toute PR touchant `x10-connectors` ou `x10-api`.
- Avant une publication sur PyPI.
- Dès qu'une fuite de secret est suspectée.

## 1. Secrets

### Prévention

- `gitleaks` tourne en hook `pre-commit` : un secret est bloqué avant le commit.
- Le *push protection* GitHub bloque côté serveur un push contenant un jeton reconnu.
- `detect-private-key` en `pre-commit` couvre les clés privées.
- `.env`, `.env.*` et `.pypirc` sont ignorés par git.

### Identifiants personnels — un angle mort distinct

`gitleaks` traque des **secrets** ; une adresse de messagerie ou un chemin nominatif n'en est pas un, donc il les laisse passer. Le hook `no-personal-identifiers` comble cet angle mort — **le raisonnement et le motif sont dans le skill `commit`**, et ne se redisent pas ici.

La configuration personnelle du mainteneur — identité, chemins, outillage du poste — vit dans un `CLAUDE.local.md` non versionné, jamais dans `AGENTS.md` ni dans un skill.

### En cas de fuite — l'ordre compte

**L'historique git est permanent.** Un secret commité puis retiré au commit suivant reste lisible dans l'historique, et sur un dépôt public il est moissonné en quelques minutes.

1. **Révoquer et faire tourner le secret.** C'est la seule action qui referme réellement la brèche, et elle passe avant tout le reste.
2. Vérifier les journaux d'usage du service concerné.
3. Seulement ensuite, envisager la réécriture d'historique — utile pour l'hygiène, sans effet sur un secret déjà moissonné.
4. Consigner l'incident.

Ne jamais inverser 1 et 3. Nettoyer l'historique en laissant le jeton actif donne l'illusion d'avoir traité le problème.

## 2. Chaîne d'approvisionnement

- `uv.lock` est commité, la CI installe avec `--locked` : les versions sont figées et vérifiées.
- Les actions GitHub sont épinglées sur des **SHA complets**, pas sur des tags. Un tag est mutable ; un SHA non.
- Toute nouvelle dépendance du domaine (`cfgrib`, `eccodes`, `ecmwf-opendata`, `xarray`) reste cantonnée à `x10-connectors`, en extra optionnel. Le noyau ne doit pas être contaminé.
- Ces bibliothèques enveloppent du code natif (ecCodes est en C) : leur surface de bug mémoire est réelle sur des fichiers malformés. Raison de plus pour ne pas les rendre obligatoires.

## 3. Relecture de code — surface d'attaque propre à X10

X10 télécharge des fichiers décrits par un catalogue et les transforme. Les entrées sont donc **distantes et non maîtrisées**, même quand la source est réputée fiable.

### URL et requêtes sortantes

- Une URL venant du catalogue est une **entrée non fiable**. Valider le schéma (`https` uniquement) et l'hôte contre une liste connue avant toute requête.
- **Ce chemin n'existe pas encore, et c'est épinglé.** Vérifié le 19/10/2026 : toutes les URL requêtées sont des constantes de module, et `Distribution.access_url` n'est lu que pour être décrit — jamais pour aller chercher. `workspace-tests/test_surface_reseau.py` le constate, et échouera le jour où un module qui émet des requêtes se mettra à le lire. Un échec n'y est pas une faute : c'est le signal qu'une relecture est due **avant** d'élargir la liste des lecteurs admis.
- Le même fichier interdit toute URL `http://` en clair dans les sources — la façon la plus discrète de contourner la règle TLS.
- Refuser les redirections vers des adresses privées ou de bouclage — c'est le cas SSRF classique.
- Toujours poser un `timeout` explicite. Jamais de requête sans délai maximal.
- Ne jamais désactiver la vérification TLS, même « temporairement pour tester ».

### Sources authentifiées — l'angle mort de `error.message`

Le champ `error.message` reprend le texte d'une exception tierce, dont nous ne maîtrisons pas le contenu. Une bibliothèque HTTP y place volontiers l'URL complète de la requête ayant échoué — avec son jeton si celui-ci voyage dans l'URL, ou son en-tête si la trace est verbeuse.

**Mesuré le 19/10/2026, avant la première source authentifiée.** `observability.redact`, qui retire la chaîne de requête, couvre **un** des quatre chemins réalistes :

| Forme du message | `redact` seule |
|---|---|
| jeton en paramètre d'URL | rédigé |
| jeton dans le **chemin** de l'URL | **fuite** |
| en-tête recopié dans le texte de l'exception | **fuite** |
| identifiant cité en clair dans une phrase | **fuite** |

Les trois qui échappent viennent du **texte de la bibliothèque tierce**, que notre règle sur la construction d'URL ne gouverne pas. Deviner la forme d'un message tiers est une course perdue.

**La parade est la rédaction par valeur**, `observability.SecretRedactor` : un filtre `logging` qui remplace toute occurrence d'une valeur connue. Il couvre les quatre cas et ne suppose rien de la bibliothèque.

Le partage est celui que le dépôt a déjà posé ailleurs : **le paquet fournit le mécanisme, l'application fournit les valeurs**. `x10-connectors` ne détient aucun secret ; `Credentials.redactor()` construit le filtre côté client, et c'est l'appelant qui l'installe :

```python
handler.addFilter(session.credentials.redactor())
```

Trois propriétés à ne pas casser, chacune couverte par un test : le `repr` du filtre ne montre jamais ses valeurs ; un secret trop court est **refusé** et non ignoré ; et un secret contenu dans un autre est rédigé en premier, sinon le plus long ressortirait tronqué.

Limite assumée : un filtre s'exécute avant le formatage, donc il ne voit pas une trace d'appels rendue ensuite par un formateur tiers. Le message de l'exception, lui, est couvert — c'est le chemin par lequel un secret voyage réellement.

Le contrat d'interface décrit cette limite aux intégrateurs : la tenir à jour si la surface change.

### Écriture des fichiers téléchargés

- Le nom de fichier ne doit **jamais** provenir directement de la réponse distante (`Content-Disposition`, dernier segment d'URL). Traversée de chemin garantie à terme.
- Construire le chemin de destination soi-même, puis vérifier qu'il reste sous la racine prévue après résolution.

### Volumétrie

- Plafonner la taille téléchargée. Ne pas se fier au `Content-Length` annoncé : il peut mentir.
- GRIB, NetCDF et les archives compressées se prêtent aux **bombes de décompression** : une entrée de quelques Mo peut en produire plusieurs Go.
- Ne pas charger un champ maillé entier en mémoire sans borne.

### Parsing

- Métadonnées XML : utiliser `defusedxml`, jamais `xml.etree` nu. Les entités externes permettent la lecture de fichiers locaux et le SSRF.
- Jamais de `pickle`, `eval` ou `yaml.load` non sûr sur une donnée distante.

### Où X10 écrit — un magasin distant est une surface, pas une commodité

Les points ci-dessus portent sur ce que X10 **lit**. Depuis le 01/12/2026, il écrit aussi ailleurs que sur son disque : `X10_JOURNAL` accepte une adresse `s3://`. Trois règles, et la première est celle qui se perd en premier.

- **Aucun identifiant ne transite par X10.** La bibliothèque cliente résout les siens par sa chaîne standard ; nous ne les lisons pas, ne les nommons pas, ne les journalisons pas. Un test de `workspace-tests/` interdit à tout fichier de `packages/` de lire l'environnement — c'est lui qui tient la règle, pas la bonne volonté.
- **L'emplacement vient de l'exploitant, jamais d'une entrée distante.** C'est une classe de confiance différente de celle d'une URL de catalogue, et l'y confondre ferait accepter un jour qu'une réponse de producteur choisisse où l'on écrit.
- **Une clé de magasin est une entrée comme une autre.** Elle passe par le même contrôle que sur disque — pas de chemin absolu, pas de `..`, pas de contre-oblique —, bien qu'un magasin d'objets les accepte : un seau recopié vers un système de fichiers les rendrait traversants.

Et ce qu'il faut assumer : **le message d'erreur d'un magasin nomme le seau et le point de terminaison**. Il sort sur la sortie d'erreur de l'exploitant, sur son infrastructure, et le masquer rendrait une panne de configuration indiagnosticable. La règle est de ne pas l'envoyer ailleurs.

**Le rayon d'une fuite change avec l'emplacement.** Tant que le journal vivait dans le conteneur, `error.message` — seul champ dont le texte vient d'une bibliothèque tierce — ne fuyait que là. Sur un magasin partagé, le filtrage prévu plus haut devient une **condition** de la première source authentifiée.

### Exposition par l'API

- Ne pas refléter dans une réponse d'erreur un chemin de système de fichiers, une URL interne ou une trace d'exception.
- Valider les paramètres d'emprise et de pagination : une requête peut demander un volume dissuasif.

## 4. Divulgation

**Ne jamais décrire une faille non corrigée et non publiée dans un message de commit, une PR ou une issue publique.** Sur un dépôt public, `fix: prevent path traversal in the GRIB writer` est une notice d'exploitation offerte à tous ceux qui n'ont pas encore mis à jour.

La marche à suivre : avis de sécurité GitHub (GHSA) en mode privé, correctif préparé et publié, puis publication de l'avis avec la description. Le commit de correctif référence l'avis, il ne détaille pas l'exploit.

## 5. En place depuis

- **Dependabot** et **CodeQL** sont actifs depuis le 09/10/2026 (`e449c02`), la condition posée ici — du code métier plutôt que des ébauches — étant remplie. Dependabot couvre `github-actions` et `uv`, en groupes relus ensemble et majeures isolées ; CodeQL analyse `python` **et** `actions`, cette seconde langue vérifiant nos propres workflows.

## 6. À mettre en place plus tard

- **SECURITY.md** : politique de divulgation publique, à écrire au moment de la première publication PyPI, quand le projet aura des utilisateurs à qui s'adresser.
