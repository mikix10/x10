# Le socle technique, et ce qui fait un paquet publiable

Ce que le dépôt a décidé une fois pour toutes sur sa base : version de
Python, modèles, volumétrie, backend de build, langue, journalisation,
écriture atomique, et les références qui rendent une dérive visible.

Ces décisions sont les plus anciennes du projet et les plus structurantes :
elles valent pour **tout membre du workspace**, présent ou à venir. Elles
vivaient dans le guide d'agent ; elles sont ici depuis le 20/11/2026.

Voir aussi [tests-et-couverture.md](tests-et-couverture.md) pour ce qui
garde ces règles, et [standards-et-outillage.md](standards-et-outillage.md)
pour le modèle de la chaîne d'outillage.

## Décisions arrêtées

- **Cible de développement : Python 3.12 uniquement.** Le code peut utiliser librement les constructions 3.12.

- **La CI teste 3.12 (bloquant), 3.13 et 3.14 (canaris de compatibilité ascendante, `continue-on-error`).** Conséquence technique : `requires-python` vaut `>=3.12,<3.15` partout, sinon `uv sync` refuserait de résoudre sur un canari avant même de lancer les tests. Ne pas resserrer sous le canari le plus récent.
  **3.14 est entré le 20/11/2026, pour une raison d'exploitation et non de goût.** Une cible de déploiement sert déjà des images en 3.14 : sous `<3.14`, `pip install` y échoue avant toute question de dépendance. **Mesuré avant de relever** — toute la pile résout, `eccodeslib` ayant sa roue `cp314-manylinux_2_28_x86_64`, `netCDF4` et `cf-units` livrant de l'`abi3` valide dès 3.11, `numpy` 2.5.5 sa `cp314`, et `cfgrib`, `eccodes` et `xarray` étant purs Python. Aucune dépendance n'imposait le plafond : il était le nôtre.
  **Correction du 20/11/2026, mesurée sur la plateforme.** Le chart y déploie `py3.13.15`, non 3.14 : `pip install` y aurait fonctionné sous `<3.14`. Le relèvement **prévient** un blocage, il n'en levait pas un. La décision ne change pas — l'image de base construit déjà en 3.14 sur sa branche principale, et le plafond doit tomber avant la bascule, pas après.
  **Le plafond n'est pas la cible.** « Cible de développement : Python 3.12 uniquement » reste vrai, et le code continue d'écrire du 3.12. Le plafond existe pour laisser un canari résoudre, rien de plus.

- **Modèles en Pydantic v2**, pas de couche dataclasses parallèle. La validation à l'ingestion (unités, bornes géographiques, provenance obligatoire) est le cœur du travail de `x10-connectors` ; OpenAPI et JSON Schema en découlent gratuitement pour `x10-api`.

- **Règle de volumétrie** : ne jamais instancier un modèle Pydantic par point de grille. Les données maillées (GRIB/NetCDF) restent dans des tableaux `xarray`/`numpy` ; les modèles servent aux métadonnées, entrées de catalogue, provenance et payloads API. `Observation` vaut pour les séries ponctuelles (stations, bouées), pas pour un champ IFS 0.25°.

- **Backend de build : `hatchling`, déclaré membre par membre.** Les six membres **Python** du workspace sont en Python pur ; la seule chose que `setuptools` ferait mieux, compiler des extensions C, ne nous sert pas puisque le travail natif est délégué à `cfgrib`/`eccodes`, que nous consommons sous forme de wheels sans jamais les construire. Le backend n'a par ailleurs aucun effet sur le déploiement : la vraie contrainte de conteneurisation sera la bibliothèque C ecCodes, identique quel que soit le backend.
  **Correction du 23/11/2026, mesurée par notre propre intégration continue.** Cette contrainte n'existe pas. Aucun workflow n'installe de paquet système ; `eccodeslib` fournit la bibliothèque C en roue `manylinux`, déclarée `sys_platform != "win32"` au groupe de développement ; et sur Linux la suite rend **624 réussis, 11 désélectionnés, zéro sauté** — donc aucun `importorskip` n'a joué et le décodage GRIB2 est bien exercé. L'argument tient, sa prédiction était fausse : le backend reste sans effet sur le déploiement, mais parce qu'il **n'y a aucune contrainte native à porter**.
  **Révision du 11/12/2026 : la contrainte native existe, et ce n'est pas ecCodes.** « Aucun workflow n'installe de paquet système » reste vrai des workflows et faux de ce que le dépôt construit — `deploy/Dockerfile` et `deploy/Dockerfile.api` installent tous deux `libexpat1`, et il est **portant** : les roues de `rasterio` le chargent dynamiquement, et les deux images `python:3.12-slim` mesurées — trixie et bookworm — ne le fournissent pas. Mesuré le 10/12/2026 en servant réellement : sans lui, `ImportError: libexpat.so.1` à l'assemblage du serveur, donc l'API entière. La conclusion sur le backend ne bouge pas — il reste sans effet sur le déploiement —, mais la prémisse qui la portait tombe.
  **Corollaire à ne pas perdre de vue** : chaque membre porte son propre `[build-system]`. Le jour où un paquet devra embarquer une extension compilée — hypothèse crédible en géosciences — il basculera seul vers `setuptools` ou `meson-python`. Ne jamais uniformiser le backend « par cohérence » : c'est cette granularité qui donne l'évolutivité.

- **Journalisation : `logging` standard, champs Elastic Common Schema, et la bibliothèque n'impose rien.** Aucun `basicConfig`, aucun handler, aucun format — seulement un `NullHandler`. C'est l'application qui choisit la destination et le rendu ; imposer du JSON casserait toute application nous intégrant. Un `EcsJsonFormatter` est fourni **pour les applications**, rien ne l'installe.
  **Trois points du schéma à respecter.** `event.outcome` n'admet que `success`, `failure` ou `unknown` — le champ `outcome` de `ConnectorResult` reprend ce vocabulaire pour éviter une correspondance. `event.duration` se compte en **nanosecondes**. Et `event.category` a un vocabulaire fermé où aucune valeur ne désigne l'acquisition de données ; `network` et `file` sont retenues.
  **Deux pièges vérifiés.** `extra=` lève une `KeyError` sur les attributs réservés de `LogRecord` — `message`, `name`, `levelname`, `asctime`, `args` — donc la journalisation échouerait elle-même ; un test vérifie qu'aucun champ émis n'y figure. Et le rendu JSON est en **ASCII pur** : une console `cp1252` corromprait sinon les accents de nos messages.

- **Pas de dépendance à `MeteoFetch`.** Le paquet couvre un périmètre voisin, mais son dépôt porte un `LICENSE` en **GPL-2.0** tandis que son `pyproject.toml` déclare **MIT**. Sous GPL-2.0, la dépendance contaminerait notre publication BSD-3-Clause. Ni dépendance ni reprise de structure tant que l'ambiguïté n'est pas levée.

- **Les constantes propres à une source ne sont pas réexportées par `x10_connectors`.** Deux sources ne peuvent pas partager `SOURCE_NAME` dans un espace plat ; elles se prennent au module. Seuls le commun et les points d'entrée sont réexportés.

- **Langue : l'anglais pour ce qu'un programme lit, le français pour la prose.** C'est le **meilleur compromis retenu le 16/10/2026**, pas une décision définitive : il se rouvre si le public du dépôt change, si un intégrateur impose sa langue, ou si une interface destinée à un utilisateur final apparaît.
  **La frontière est la sérialisation, pas le registre.** En anglais : identifiants, champs de modèles, valeurs d'énumération, **messages d'exception**, messages de journalisation ECS, `ConnectorResult.message`, retours des contrôles de conformité, variables d'environnement. En français : docstrings, commentaires, documentation, **textes d'aide de la ligne de commande**, noms de `def test_*` et identifiants de `parametrize`, que pytest affiche comme description de comportement. Les noms propres ne se traduisent pas — `Météo-France` reste tel quel.
  **Pourquoi ce partage.** Un message traduit cesse d'être cherchable — dans un journal, un moteur de recherche, un ticket —, et la journalisation structurée veut des champs stables, non localisés. C'est le prolongement exact de la règle déjà posée sur les journaux : la bibliothèque n'impose rien, l'application décide du rendu.
  **Mesuré le 16/10/2026 avant bascule** : 29 messages d'exception français contre 4 anglais, ces quatre-là étant les `NotImplementedError` dont `AGENTS.md` impose le texte. La seule règle écrite du dépôt produisait donc de l'anglais, et tout le reste était français sans décision. Pire, du français franchissait la frontière : `ConnectorResult.message` et les retours de `check_tables_version` et `check_local_tables` sont lus par un tiers.
  **Pas d'internationalisation du code, et ce n'est pas un oubli.** Rien dans X10 n'a d'interface utilisateur final ; monter une chaîne `gettext` — `.pot`, `.po`, `.mo`, une étape de compilation au paquetage — coûterait un outillage pour zéro lecteur. **Le jour où un service en aura besoin**, la forme est connue et ne remet rien en cause : exceptions typées portant la donnée plutôt que la phrase, `gettext` **dans le service** et jamais dans les paquets, et la langue courante dans un `contextvars.ContextVar` et non dans une variable de module — une API sert des requêtes concurrentes, et un global ferait fuir la langue d'une requête dans la suivante. La documentation Python interdit d'ailleurs explicitement à un module d'installer `_()` : « localized modules should never install `_()` ».
  Résidu assumé : `x10-connectors` porte encore une quarantaine de **variables locales** françaises, survivantes de la PR #35. Elles ne franchissent aucune frontière, et un renommage de masse a son coût.

- **Le vocabulaire public est versionné, et toute entrée passe par une relecture.** `workspace-tests/lexique-public.txt` énumère les champs de modèles, les valeurs d'énumération et les entrées d'`__all__` de **tous** les membres — 524 termes au 26/11/2026, et le compte à jour est dans [chiffres.txt](../workspace-tests/chiffres.txt) ; `workspace-tests/test_lexique_public.py` le régénère et échoue si le fichier commité diffère.
  **Il ne juge pas la langue, délibérément.** Une liste de mots français ne trouve que ce qu'on y a déjà mis, et le prochain mot français sera un mot nouveau. Ce que la référence garantit est plus modeste et plus sûr : un ajout au vocabulaire public produit **une ligne de `git diff` qu'un relecteur lit**. C'est la mécanique du contrat de sortie, appliquée aux noms — rendre la dérive visible plutôt que la trancher.
  Elle existe parce que le dépôt s'est fait prendre : `x10-client` est né le 15/10/2026 avec **18 de ses 25 champs sérialisés en français**, et ni `ruff`, ni `mypy`, ni les tests, ni les hooks ne l'ont vu. Régénérer par `X10_LEXIQUE_UPDATE=1 uv run pytest workspace-tests/test_lexique_public.py`.
  **Le test vit dans `workspace-tests/`, troisième chemin de `testpaths`, et non dans un paquet** : il porte sur tous les membres, donc le placer dans l'un d'eux ferait dépendre sa suite des sources des autres. Il n'importe rien — il analyse des fichiers par AST —, donc il tourne sans installation.
  **Le dossier ne s'appelle pas `tests/`, délibérément** : chaque membre a déjà le sien, et un `tests/` à la racine dirait « les tests » au lieu de dire sa portée. `workspace` est le mot que le dépôt emploie déjà pour ce qui est transverse — `[tool.uv.workspace]`, « membre du workspace », et le scope de commit du même nom.

- **Rien n'apparaît sous son nom définitif avant d'être complet.** Toute écriture — téléchargement comme sortie NetCDF — passe par `base.atomic_write` : un nom provisoire voisin de la cible, puis un renommage. Sans cela, un processus interrompu en cours de transfert — délai d'ordonnanceur dépassé, conteneur évincé — laisse un fichier partiel que **rien ne distingue d'un fichier entier**. La reprise le trouve, le croit bon, et l'erreur ressort trois étapes plus loin — ou jamais, sur une donnée tronquée qui se décode. C'est un défaut qui se produit sous le régime même pour lequel X10 est conçu, et qui ne se signale pas.
  **Trois propriétés, chacune nécessaire.** Le renommage est celui d'`os.replace`, atomique sous POSIX comme sous Windows. Le provisoire est un **voisin** de la cible, donc sur le même système de fichiers — ailleurs le renommage copierait, et ne serait plus atomique. Et son nom est **unique par processus**, condition de l'exécution en plusieurs exemplaires.
  **Deux effets voulus.** Un échec **préserve la version précédente**, là où l'ancien code supprimait la cible ; une acquisition ratée ne détruit plus la bonne. Et un bloc qui n'écrit rien **lève** `NoOutputFileError` : publier une absence en silence serait la même faute à l'envers.
  Limite assumée : un processus tué sans remontée d'exception laisse le provisoire en place. C'est un déchet, non un faux fichier complet, et le suffixe `.partiel` le désigne comme tel.
  **Deux autres limites, nommées le 22/10/2026, et elles sont en amont de l'écriture.** L'écriture atomique garantit qu'un fichier est **entier**, jamais qu'il est **juste**. Un cache de diffusion peut rendre la **même copie fausse** au re-téléchargement — incident mesuré chez un magasin Copernicus — et nos empreintes ne protègent alors de rien : les octets sont stables, et faux. Et une description peut désigner **un tout autre champ** : un masque de glacier décrit par ses clés GRIB comme un vent à 10 m, que `cfgrib` nomme `si10` en conséquence. Dans les deux cas le fichier est complet, conforme, et sans rapport avec ce qu'on croit tenir. **La parade n'est pas dans l'écriture, elle est dans la redondance** — un second chemin vers la même grandeur, et un écart qu'on mesure.

---

## Typage : pourquoi la dérogation est nommée

`strict = true` porte sur **notre** code : fonctions annotées, pas d'appel non typé, pas d'`Any` implicite. C'est un choix durable, pas une position provisoire.

Une dépendance sans types ne remet pas ce réglage en cause. Elle déclenche une erreur distincte, `import-untyped`, qui n'appartient d'ailleurs pas à `strict` : mypy refuse par défaut un import sans stubs ni marqueur `py.typed`. La réponse est une dérogation nommée et limitée au module fautif, jamais un abaissement du réglage global :

```toml
[[tool.mypy.overrides]]
module = ["cfgrib.*", "eccodes.*"]
ignore_missing_imports = true
```

Même principe si un appel dans une bibliothèque non typée bloque `disallow_untyped_calls` : on désactive le contrôle sur ce module précis. L'intérêt est la lisibilité — on lit dans le `pyproject.toml` exactement quelles bibliothèques ne sont pas typées, au lieu d'un affaissement silencieux de tout le projet.

Pydantic, FastAPI, xarray embarquent `py.typed` et numpy a ses stubs ; ce sont surtout les liaisons GRIB (`cfgrib`, `eccodes`) qui risquent d'exiger une dérogation.

**Révision du 07/12/2026.** FastAPI est déclaré par `x10-api` sans qu'aucun module l'importe : le serveur est l'application Starlette de pygeoapi. Les dérogations par module se sont multipliées au-delà des liaisons GRIB ; leur compte est tenu dans `workspace-tests/chiffres.txt` (`typage.derogations`).

## Nommer un module par ce qu'il traite

La règle et le tableau des trois couches sont dans
[AGENTS.md](../AGENTS.md). Voici ce qui les a produits.

**Révision du 07/12/2026.** [AGENTS.md](../AGENTS.md) ne porte plus de tableau : la règle de nommage y tient en une phrase — par sa fonction, par source, par format. Ce qui suit l'a produite.

Un nom générique pour un travail spécifique à un format est le défaut à éviter : `decoding.py` portait 53 références au GRIB2 et `output.py` 71 au NetCDF-CF, de sorte que rien dans leur nom — ni dans celui de leurs tests — ne disait à quoi ils se rattachaient. Ils sont devenus `grib2.py` et `netcdf_cf.py`.

Le sens de lecture n'est pas perdu : nous ne produisons jamais de GRIB et ne relisons jamais notre NetCDF hors tests. Le jour où nous relirons du NetCDF, le code ira dans `netcdf_cf.py` — là où `decoding`/`output` auraient imposé un arbitrage.

**Révision du 07/12/2026.** Notre NetCDF est désormais relu hors tests : par `x10_api` (`collection`, `cog`), par la plausibilité de `x10-connectors` et par la session de `x10_client` — et par aucune fonction de `netcdf_cf.py`. La relecture s'est donc dispersée chez ses appelants au lieu de rejoindre le module du format. Savoir si elle doit y être regroupée reste une question ouverte.

Et la question « où vont les tests d'un modèle numérique de terrain ? » a désormais une réponse : `dem.py` ou `geotiff.py` à côté de `grib2.py`, avec `test_geotiff*.py`.
