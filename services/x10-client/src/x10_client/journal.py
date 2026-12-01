"""Le journal des exécutions — **un objet par exécution**, et non une ligne
ajoutée à un fichier.

C'est le changement de forme du 30/11/2026, et il n'est pas cosmétique. Le
journal vivait dans un `runs.jsonl` ouvert en ajout, ce qui suppose un
système de fichiers. Sur la cible, la chaîne tourne dans un conteneur dont
le disque meurt avec lui : le journal doit donc pouvoir vivre sur un magasin
d'objets, **qui n'ajoute pas**. Y faire grossir un objet impose de le
relire, le concaténer et le réécrire ; deux exécutions concurrentes qui le
font en même temps produisent un journal où la seconde a effacé la
première, sans erreur et avec une taille plausible.

Une clé par exécution supprime la question : rien ne grossit, chaque
écriture est un objet entier, et deux exécutions simultanées écrivent deux
clés différentes. Le contrat d'atomicité est tenu par `x10-storage`.

> **Ce que ce déplacement change pour la confidentialité.** Le compte rendu
> porte `error.message`, seul champ dont le texte vient d'une bibliothèque
> tierce — et une bibliothèque HTTP y place volontiers l'URL complète d'une
> requête échouée. Tant que le journal vivait dans le conteneur, la portée
> d'une fuite s'arrêtait là ; sur un magasin partagé, elle ne s'arrête plus.
> Aucune source intégrée n'exige d'identifiant à ce jour, donc rien ne fuit
> aujourd'hui ; le filtrage prévu par le skill `security` devient en
> revanche une condition de la première source authentifiée, et non une
> précaution. **Depuis le 01/12/2026, le magasin partagé n'est plus une
> hypothèse** : `X10_JOURNAL` accepte une adresse `s3://`, et la portée
> d'une fuite est celle du seau.

**L'historique déjà écrit n'est pas perdu.** `read()` lit toujours un
`runs.jsonl` présent dans le magasin, et le fusionne avec les
enregistrements par exécution. Un dossier d'état antérieur au 30/11/2026
continue donc de nourrir `observe()`.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from x10_storage import StorageAdapter

#: Préfixe des enregistrements par exécution. Le datage par jour n'est pas
#: décoratif : il borne le nombre de clés qu'un listage rend par partition,
#: ce qui compte sur un magasin où lister coûte une requête.
PREFIX = "runs/"

#: Le journal d'avant, lu et jamais écrit. Le nom reste celui que les
#: dossiers d'état existants portent.
LEGACY_KEY = "runs.jsonl"


@dataclass(frozen=True)
class JournalRead:
    """Ce qu'une lecture du journal a rendu, **et ce qu'elle n'a pas pu lire**.

    Le second champ existe par principe : un enregistrement illisible écarté
    en silence serait une exécution disparue de la disponibilité sans que
    personne l'apprenne. Entre deux défauts, le plus cher est celui qui ne
    se voit pas.
    """

    entries: tuple[dict[str, Any], ...] = ()
    unreadable: tuple[str, ...] = field(default=())


class DuplicateRecord(RuntimeError):
    """Une clé du journal est déjà prise. Voir `write`."""


def record_key(started_at: datetime, run_id: str) -> str:
    """La clé d'une exécution — **l'instant d'abord, l'identifiant ensuite**.

    L'instant n'est pas décoratif, et l'omettre a coûté un enregistrement
    perdu à l'essai du 30/11/2026 : `put` écrase, donc une clé qui ne
    porterait que l'identifiant ferait disparaître la première de deux
    exécutions qui le partagent — sans erreur, et avec un journal d'allure
    normale. Le préfixer rend aussi les clés triables dans l'ordre réel.
    """
    return f"{PREFIX}{started_at.date().isoformat()}/{started_at:%H%M%S%f}-{run_id}.json"


def write(storage: StorageAdapter, started_at: datetime, run_id: str, document: str) -> str:
    """Dépose le compte rendu sérialisé, et rend la clé écrite.

    **Refuse d'écraser.** Un journal ne se corrige pas, il s'ajoute ; une
    clé déjà prise signale que deux exécutions se croient la même, et le
    dire vaut mieux que d'en effacer une.

    > Limite assumée : c'est une garde, pas un verrou. Entre la lecture et
    > l'écriture il reste une fenêtre, qu'aucun magasin d'objets ne ferme
    > sans écriture conditionnelle. Elle n'est atteignable que par deux
    > exécutions partageant à la fois la microseconde et l'identifiant.
    """
    key = record_key(started_at, run_id)
    if storage.get(key) is not None:
        raise DuplicateRecord(f"{key}: this journal key is already taken.")
    storage.put(key, document.encode("utf-8"))
    return key


def read(storage: StorageAdapter) -> JournalRead:
    """Tout l'historique : les enregistrements par exécution, et l'ancien
    fichier s'il est là."""
    entries: list[dict[str, Any]] = []
    unreadable: list[str] = []

    legacy = storage.get(LEGACY_KEY)
    if legacy is not None:
        for number, line in enumerate(legacy.decode("utf-8").splitlines(), start=1):
            if not line.strip():
                continue
            try:
                entries.append(json.loads(line))
            except json.JSONDecodeError:
                # Une ligne tronquée — l'ajout était interruptible — ne
                # disqualifie pas les autres. C'est précisément ce risque que
                # la forme par objet supprime pour les suivantes.
                unreadable.append(f"{LEGACY_KEY}:{number}")

    for key in storage.keys(PREFIX):
        raw = storage.get(key)
        if raw is None:
            continue
        try:
            entries.append(json.loads(raw.decode("utf-8")))
        except (json.JSONDecodeError, UnicodeDecodeError):
            unreadable.append(key)

    return JournalRead(entries=tuple(entries), unreadable=tuple(unreadable))


__all__ = [
    "LEGACY_KEY",
    "PREFIX",
    "DuplicateRecord",
    "JournalRead",
    "read",
    "record_key",
    "write",
]
