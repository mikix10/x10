# Contribuer à X10

Merci de l'intérêt porté au projet. Ce fichier dit comment mettre le dépôt en
route, ce qui est attendu d'une modification, et où trouver les règles qui ne
sont pas ici.

**Chaque règle a un seul domicile.** Ce fichier renvoie plutôt qu'il ne
recopie : une règle écrite à deux endroits finit par y être écrite
différemment.

## Mise en route

Le dépôt est un espace de travail [uv](https://docs.astral.sh/uv/). Il
n'exige ni installation préalable de Python ni environnement virtuel créé à
la main : `uv` s'en charge, à la version épinglée dans `.python-version`.

```bash
uv sync --all-packages --dev   # dependances et outillage
uv run pre-commit install      # controles avant chaque commit
```

Sous VSCode, les extensions recommandées sont proposées à l'ouverture du
dossier. Elles sont configurées pour utiliser le `ruff` et le `mypy` **du
projet**, et non leurs binaires embarqués — faute de quoi l'éditeur et
l'intégration continue divergeraient en silence.

## Avant de proposer une modification

```bash
uv run ruff check .            # lint
uv run ruff format .           # format
uv run mypy                    # typage strict
uv run pytest                  # suite hors ligne
```

La tâche VSCode **« Portes de qualité »** enchaîne lint, typage et tests.
C'est ce que vérifie l'intégration continue ; les lancer avant de pousser
évite un aller-retour.

## Tests et couverture

La suite par défaut **ne touche pas le réseau** et **aucune donnée binaire
n'est commise** : les fichiers GRIB2 dont les tests ont besoin se fabriquent
en mémoire. La couverture se lit en deux vues, dont une seule porte le seuil.

Ces choix et ce qu'ils impliquent pour une contribution sont détaillés dans
**[docs/tests-et-couverture.md](docs/tests-et-couverture.md)** — à lire avant
d'ajouter un test.

Une seconde note, **[docs/unites-et-interoperabilite.md](docs/unites-et-interoperabilite.md)**,
établit par l'exécution ce que GRIB, CF et UDUNITS exigent et ce que les
outils de la chaîne en font — à lire avant de toucher aux unités ou aux noms
standards. Une troisième,
**[docs/agregation-et-reechantillonnage.md](docs/agregation-et-reechantillonnage.md)**,
traite de ce que le rééchantillonnage des producteurs conserve ou détruit —
à lire avant de déclarer une propriété statistique sur un champ. Et
**[docs/intervalles-de-temps.md](docs/intervalles-de-temps.md)** pour la
période des champs agrégés, à lire avant de toucher aux axes temporels. Enfin
**[docs/formats-de-sortie.md](docs/formats-de-sortie.md)** pour le modèle de
données, la compression et le découpage — à lire avant de changer la façon
dont un fichier est écrit.

**Une note par source** dit ce que chaque producteur expose réellement, et
à quelles conditions —
**[docs/copernicus-data-stores.md](docs/copernicus-data-stores.md)** pour les
trois magasins de l'ECMWF,
**[docs/meteofrance-portail-api.md](docs/meteofrance-portail-api.md)** pour le
portail d'API de Météo-France, et les deux notes AROME et ARPEGE pour la voie
des paquets. Les lire avant d'intégrer une source : elles portent des
constats mesurés que le descriptif du producteur ne donne pas.

**[docs/divergences-observees.md](docs/divergences-observees.md)** recense les
écarts que ces mesures ont révélés, chacun avec un identifiant stable et, pour
certains, une sonde qui le rejoue.

Une note prend du recul sur l'ensemble :
**[docs/standards-et-outillage.md](docs/standards-et-outillage.md)** établit
qui fait autorité sur quoi dans la chaîne, pourquoi aucune correspondance de
GRIB vers CF ne fait autorité nulle part, et quel modèle nous en tirons — à
lire avant d'ajouter une table de correspondance, ou avant de supposer qu'un
registre officiel est à jour.

## Analyses automatiques de sécurité

Deux dispositifs tournent sans qu'on les lance. Ils **ne bloquent aucune
fusion**, délibérément : il faut donc savoir où regarder.

| Dispositif | Quand | Ce qu'il examine |
|---|---|---|
| **CodeQL** `python` | chaque push sur `main`, chaque demande de fusion, et le lundi 04 h 17 UTC | le code métier, jeu de règles `security-and-quality` — 172 règles |
| **CodeQL** `actions` | idem | **nos propres workflows** : droits trop larges, injection par `${{ }}`, action non épinglée — 27 règles |
| **Dependabot** `uv` | le lundi | `uv.lock` et les `pyproject.toml` du workspace |
| **Dependabot** `github-actions` | le lundi | les empreintes SHA épinglées dans les workflows |

Le passage hebdomadaire de CodeQL n'est pas une redondance : il applique les
**règles nouvelles** au code existant, ce qu'aucun push ne déclencherait sur
un dépôt calme.

### Où consulter les résultats

| Quoi | Où |
|---|---|
| Alertes CodeQL | onglet **Security → Code scanning**, et en commentaire de revue sur la demande de fusion concernée |
| Montées de version | **demandes de fusion** étiquetées `dependencies` |
| Vulnérabilités connues | onglet **Security → Dependabot alerts** |

### Pourquoi CodeQL ne bloque pas une fusion

Ses contextes ne sont **pas** inscrits au ruleset, et c'est un choix. Une
analyse de sécurité qui barre la route finit contournée ou désactivée au
premier faux positif ; elle informe, et c'est au mainteneur d'arbitrer. Une
analyse rouge n'empêche donc pas de fusionner — mais elle se lit.

### Ce qui est groupé, et ce qui ne l'est pas

Dependabot forme **trois** groupes pour `uv` et **un** pour les actions, et
`.github/dependabot.yml` fait foi : l'**outillage** — ruff, mypy, pytest,
pre-commit, coverage —, la **pile scientifique** — cfgrib, eccodes, xarray,
netCDF4, cf-units, numpy, pandas —, les **autres mineures**, qui ramassent le
reste en mineur et correctif, et les **mineures des actions**.
Sans regroupement, une semaine ordinaire ouvrirait cinq demandes que personne
ne lirait.

**Les montées de majeure restent isolées, une par demande.** C'est un
changement fonctionnel, à éprouver à part.

> **Écart mesuré le 07/12/2026.** Les groupes `outillage` et
> `pile-scientifique` sont définis par motif, sans `update-types` : ils
> regroupent donc **aussi** les majeures de leurs paquets. La règle ci-dessus
> ne vaut aujourd'hui que pour les actions et les autres paquets.
 Dependabot comprend l'épinglage
par empreinte et déplace le commentaire de version avec le SHA : la
discipline survit à l'automatisation.

### Secrets

L'analyse de secrets est active, **protection au push comprise** : un jeton
reconnu d'un fournisseur est refusé à l'envoi, et non signalé après coup.

Elle s'arrête là. Les **motifs hors fournisseur** — clés privées, chaînes de
connexion, mots de passe détectés par modèle — relèvent de GitHub Secret
Protection, indisponible sur un dépôt public gratuit. Mesuré le 09/10/2026 :
l'API accepte la demande d'activation avec un `HTTP 200 OK` et laisse le
réglage désactivé, sans la moindre erreur.

**Le filet qui compte pour ce dépôt est donc local**, et c'est le skill
`commit` qui le décrit : `gitleaks`, le contrôle d'identifiants personnels et
la liste de termes sous confidentialité. Aucun de ces trois contrôles n'a
d'équivalent chez GitHub — une adresse de messagerie, un chemin nominatif ou
le nom d'un tiers ne sont pas des secrets au sens d'un analyseur, et
passeraient sans encombre.

## Conventions de code

Elles vivent dans **[AGENTS.md](AGENTS.md)**, à la racine. Ce fichier est
écrit comme un guide pour l'assistant qui travaille sur le dépôt, mais son
contenu vaut pour tout le monde : structure des paquets, règles de typage,
choix entre Pydantic et dataclass, et les principes qui tranchent. Le
*pourquoi* de chaque décision est dans les notes de [docs/](docs/README.md).

Deux points à en retenir d'emblée :

- **Documentation et commentaires en français, identifiants et code en
  anglais.**
- **Toute donnée exploitée porte sa provenance et sa licence.** C'est une
  exigence produit, pas un détail de présentation.

## Commits et demandes de fusion

- **Conventional Commits** pour les messages.
- **Commits signés** : un job de CI vérifie chaque commit d'une demande, et
  une demande qui en porte un non signé ne se fusionne pas.
- **Pas de poussée directe sur `main`.** Tout passe par une demande de
  fusion, qui déclenche l'intégration continue. La fusion se fait par
  écrasement, l'historique restant linéaire.
- **Une branche poussée ne se réécrit pas.** Pas de `--force`, pas de
  `--no-verify` : les contrôles locaux sont là pour attraper ce que la CI
  attraperait plus tard et plus cher.

Le détail de la protection de branche est versionné à côté du
[skill correspondant](.claude/skills/github-protection/).

## Ce que le dépôt ne doit pas contenir

Le dépôt est public.

- **Aucun secret**, évidemment — un contrôle automatique le vérifie à chaque
  commit.
- **Aucun identifiant personnel** : adresse de courriel, chemin absolu
  nominatif. Un contrôle le vérifie aussi. Un faux positif se corrige en
  anonymisant le fichier, jamais en affaiblissant le contrôle.
- **Aucun nom de projet utilisateur ni de source dont le responsable n'a pas
  donné son accord.** Un contrôle local compare chaque commit à une liste de
  termes, délibérément non versionnée : l'y écrire reviendrait à publier
  précisément ce qu'elle protège. Sur un clone neuf, en demander le contenu
  au mainteneur plutôt que de sauter le contrôle.

Les sources effectivement intégrées échappent à cette dernière règle : leur
nom, leur licence et leur provenance doivent au contraire être explicites.

### Trois niveaux, et celui-ci est le premier

Ce qui précède n'est pas une liste d'interdits isolés : c'est la face visible
d'une organisation en **trois niveaux**, et la connaître évite de se demander
à chaque fichier s'il a le droit d'entrer.

| Niveau | Ce qu'il porte | Où |
|---|---|---|
| **public** | le code, les tests, et le **pourquoi mesuré** de chaque décision | ce dépôt |
| **privé** | ce que le public ne peut pas porter — analyses nommant des tiers, règles portant sur nos propres défenses, configuration du poste | un dépôt séparé |
| **hors dépôt** | ce qu'aucun dépôt ne tient — transcrits, relevés, documents reçus | un dossier voisin, sauvegardé sélectivement |

**La règle tient en une phrase : rien du deuxième ni du troisième n'entre
dans le premier.** Et elle n'est pas tenue par la discipline seule — un
chemin suivi par git dont un segment porte un marqueur de niveau
(`-local`, `hors-depot`, `_priv`) **fait échouer la suite de tests**, voir
`workspace-tests/test_niveaux.py`.

> **Pourquoi un test et pas seulement une ligne de `.gitignore`.** Le
> 26/11/2026, `git add -A` a indexé 6 465 lignes d'un dossier **voisin** de
> celui que la liste nommait. Une liste dit ce qu'on a pensé à exclure ;
> elle ne dit rien de ce qu'on n'a pas prévu. **On ferme la classe, pas le
> cas** — et le test la ferme une seconde fois, parce que les deux peuvent
> dériver séparément.

Un contributeur extérieur n'a affaire qu'au premier niveau. Les deux autres
sont ceux du mainteneur, et rien de ce dépôt n'en dépend pour être
construit, testé ou relu.

## Signaler plutôt que contourner

Si un contrôle bloque, il a le plus souvent raison. S'il a tort, c'est le
contrôle qu'il faut corriger, et la correction intéresse tout le monde —
ouvrir un ticket vaut mieux que la contourner localement.
