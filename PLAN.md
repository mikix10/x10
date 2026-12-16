# Plan de travail X10

**L'objectif et les axes sur lesquels le travail porte.** Ce document ne
suit pas l'avancement : ce que X10 sait faire se lit dans
[README.md](README.md), ce qu'il fait et par quels modules dans
[architecture-fonctionnelle](docs/architecture-fonctionnelle.md), et le *pourquoi* des
choix dans les notes de [docs/](docs/README.md).

## Objectif

Exploiter des données **géo-hydro-océano-météo open data** et les exposer à
des systèmes clients par des interfaces normalisées, depuis un socle de
paquets Python indépendants, publiables et réutilisables.

**Toute donnée servie porte sa provenance et sa licence**, et une perte ne
passe jamais en silence : ce qu'une sortie n'a pas pu porter est nommé.

## Les axes en cours

- **De nouvelles chaînes complètes** — de l'acquisition jusqu'à
  l'exposition —, au-delà de la météo et de l'imagerie déjà intégrées, vers
  l'hydrologie et l'océanographie.
- **Des API d'exposition stables** : des interfaces OGC dont le
  comportement est fermé et documenté, et qui se demandent dans les termes
  du besoin — une grandeur, une emprise, une échéance — plutôt que dans le
  découpage du producteur.
- **Des clients pour nos propres besoins de test et de vérification** :
  appeler la chaîne, en rendre compte, et confronter ce qu'elle sert à ce
  que les sources publient.

## Critères de réussite

- architecture claire et modulaire
- paquets réutilisables et publiables
- portes de qualité automatisées
- documentation exploitable
- base solide pour les services clients

## Ce qui contraint une décision de conception

Les points à **avoir en tête au moment de trancher**, pas au moment d'ouvrir
un chantier.

- **L'empreinte d'une sortie et la traçabilité de l'exécution se tranchent
  ensemble.** Deux exécutions du même ordre rendent la même donnée et des
  empreintes différentes, parce que `history` date chaque ligne : un
  consommateur qui compare deux livraisons par leur empreinte conclut à tort
  que la donnée a changé, et rien dans le fichier ne le lui signale. Ce que
  l'empreinte doit couvrir, et où vivent les instants de l'exécution, sont
  posés dans
  [empreinte-et-tracabilite](docs/empreinte-et-tracabilite.md).
- **Ce qui dépend de la cible d'exploitation.** Ce que `x10-storage` doit
  porter au-delà du journal des exécutions, le sort de Zarr, et l'endroit
  où vivent les modèles que l'API expose dépendent de la manière dont le
  système sera exploité. Voir « Préciser la cible d'exploitation avant de
  trancher » dans [AGENTS.md](AGENTS.md).
- **Le stockage du vecteur se tranche pour tous les domaines à la fois.**
  Réseau hydrographique, limites maritimes, référentiels topographiques ou
  OpenStreetMap portent le même modèle d'entités : un choix fait depuis un
  seul domaine fixerait pour les autres le conteneur, l'emplacement de la
  licence et la voie d'exposition, sans les avoir mesurés. Les candidats ne
  s'opposent pas par leur modèle mais par leur encodage et leur conteneur —
  voir [vocabulaire](docs/vocabulaire.md#format-dune-distribution--modèle-encodage-conteneur-emballage).
- **Codecov, à réexaminer une fois, à la publication de la 1.0.0.** La
  barrière de couverture est locale et sans service tiers ; les courbes de
  tendance et le commentaire de couverture différentielle prennent leur sens
  quand le projet a une histoire et des contributeurs. Raisonnement complet
  dans [tests-et-couverture](docs/tests-et-couverture.md).
- **Métriques de supervision.** Les journaux permettent à une chaîne ELK de
  dériver taux de succès, latence et volume, mais la détection d'incident
  dépend alors du délai d'indexation. Un point d'entrée de métriques, ou un
  contrôle de santé par source, se prévoit si un besoin de supervision temps
  réel apparaît.
- **Montée de majeure des actions GitHub** — proposée par Dependabot, **une
  demande par majeure** et non groupée : c'est un changement fonctionnel, à
  éprouver isolément. Sans jamais abandonner l'épinglage par empreinte, que
  Dependabot comprend et met à jour de concert avec le commentaire de
  version. Si un nom de job change au passage, suivre la règle d'ordre du
  skill `github-protection` : un contexte requis sans job correspondant
  bloque toute fusion définitivement.
- **Documentation publiée : une version anglaise `/en/`.** La documentation
  et les commentaires sont en français par décision ; une publication Read
  the Docs porterait donc `/fr/` et `/en/`. Ce sont les **docstrings** qui
  alimenteraient une référence d'API automatique, donc le coût de traduction
  croît à chaque module ajouté. Même échéance que la publication PyPI.
- **Sous-paquet `formats/`.** Le seuil fixé — un troisième format lu ou
  écrit — est atteint : `grib2`, `geotiff`, `netcdf_cf`. Un `formats/`
  appellerait un `sources/` par symétrie, et se décide avec lui.
- **Publication PyPI** — par Trusted Publishing plutôt qu'un jeton. Le jour
  venu, la matrice trois systèmes est la garantie que le paquet s'installe
  ailleurs que sur la machine du mainteneur.
