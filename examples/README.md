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

## Ce qu'ils ne montrent pas

Ni mise en service, ni exposition : tout meurt avec le noyau d'exécution.
Faire survivre les comptes rendus demande un magasin d'objets — voir
[`deploy/k8s/`](../deploy/k8s/) — et servir les sorties par une interface
normalisée est le rôle de `x10-api`.
