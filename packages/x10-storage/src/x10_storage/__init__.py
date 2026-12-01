"""Persister ce qui doit survivre au processus — **un objet par
enregistrement, écrit en entier ou pas du tout**.

**Un magasin d'objets n'ajoute pas.** C'est la contrainte qui dicte toute
cette interface, et elle n'a pas d'équivalent sur un système de fichiers où
`open("a")` règle la question. Pour faire grossir un objet, il faut le lire,
le concaténer et le réécrire — et deux exécutions concurrentes qui le font
en même temps produisent un objet où la seconde a effacé la première, sans
erreur, sans trace, et avec une taille qui paraît plausible. **Entre deux
défauts, le plus cher est celui qui ne se voit pas** : celui-là ne se voit
pas du tout.

D'où la forme retenue : **une clé par enregistrement**, et `put` écrit un
objet complet. Rien ne grossit, donc rien ne se perd à grossir.

> **Le contrat d'atomicité, et il engage l'implémentation.** `put` est une
> opération unique : à l'issue d'une interruption, la clé porte l'ancienne
> valeur ou la nouvelle, jamais un mélange, et jamais une valeur tronquée.
> Sur S3, cela signifie un `PutObject` simple — **pas de téléversement en
> plusieurs parties**, qui laisse des fragments derrière lui. Sur un
> système de fichiers, une écriture en deux temps suivie d'un `os.replace`.
> Un enregistrement de journal pèse quelques kibioctets : la contrainte ne
> coûte rien.

**Le noyau ne dépend de rien.** Le magasin d'objets vit dans `s3`, derrière
l'extra du même nom, et n'est chargé que lorsqu'un `s3://` est présenté :
qui journalise sur disque n'installe aucune pile infonuagique.

**Et rien ne se replie en silence.** `open_storage` refuse en nommant soit
le schéma qu'aucun adaptateur ne sert, soit l'extra qui manque — deux
pannes distinctes, deux messages. Un repli sur le disque local écrirait les
comptes rendus dans un conteneur qui les emporte en mourant, après avoir eu
l'air de fonctionner.
"""

from __future__ import annotations

import os
import uuid
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import url2pathname

#: Suffixe d'une écriture en cours. `keys()` l'ignore, de sorte qu'un
#: processus tué pendant un `put` laisse un déchet visible à l'exploitant
#: mais **invisible au lecteur** : il ne verra jamais un demi-enregistrement.
PARTIAL_SUFFIX = ".x10-partial"

#: Schémas qu'un adaptateur de ce paquet sait servir. L'inexistence des
#: autres se mesure comme le reste : elle se déclare.
KNOWN_SCHEMES = ("", "file", "s3")


class UnsupportedLocation(ValueError):
    """L'emplacement demandé n'a pas d'adaptateur dans cette installation."""


class MissingBackend(UnsupportedLocation):
    """L'adaptateur existe, mais sa dépendance optionnelle n'est pas là.

    Sous-classe, et non exception sœur : l'appelant qui traite « je ne sais
    pas servir cet emplacement » traite déjà ce cas, et n'a rien à changer.
    Qui veut distinguer le peut, parce que celui-ci se répare par une
    commande.
    """


def _checked(key: str) -> str:
    """Refuse une clé qui sortirait du magasin, ou qui n'y voyagerait pas.

    La clé n'est pas toujours la nôtre : un lecteur peut en composer une
    depuis une entrée distante. Le contrôle est donc ici, au point unique
    où toutes passent, et non chez chaque appelant.
    """
    if not key or key.endswith("/"):
        raise ValueError(f"{key!r}: a key is a non-empty name, not a folder.")
    if key.startswith("/") or "\\" in key or ".." in key.split("/"):
        raise ValueError(
            f"{key!r}: a key is relative, uses '/' only, and never climbs out of the store."
        )
    return key


class StorageAdapter:
    """Interface de persistance, indépendante du magasin concret."""

    def put(self, key: str, payload: bytes) -> None:
        """Écrit l'objet **en entier**. Voir le contrat d'atomicité du module."""
        raise NotImplementedError("Subclasses must implement put().")

    def get(self, key: str) -> bytes | None:
        """Rend l'objet, ou `None` s'il n'existe pas — jamais une exception
        pour une absence : ne pas savoir n'est pas une panne."""
        raise NotImplementedError("Subclasses must implement get().")

    def keys(self, prefix: str = "") -> tuple[str, ...]:
        """Les clés présentes, triées, **écritures en cours exclues**."""
        raise NotImplementedError("Subclasses must implement keys().")


class MemoryStorage(StorageAdapter):
    """Magasin en mémoire. Ne survit à rien, et c'est son usage : éprouver
    un appelant sans lui donner de disque."""

    def __init__(self) -> None:
        self._objects: dict[str, bytes] = {}

    def put(self, key: str, payload: bytes) -> None:
        self._objects[_checked(key)] = payload

    def get(self, key: str) -> bytes | None:
        return self._objects.get(_checked(key))

    def keys(self, prefix: str = "") -> tuple[str, ...]:
        return tuple(sorted(key for key in self._objects if key.startswith(prefix)))


class FileSystemStorage(StorageAdapter):
    """Magasin sur disque, qui tient le même contrat qu'un magasin d'objets.

    **Il n'est pas une commodité de développement** : c'est lui qui rend le
    comportement du journal identique en local et sur la cible, de sorte
    qu'un test local éprouve le même enchaînement.
    """

    def __init__(self, root: Path | str) -> None:
        self.root = Path(root).expanduser().resolve()

    def _path(self, key: str) -> Path:
        target = (self.root / _checked(key)).resolve()
        if self.root not in target.parents:
            raise ValueError(f"{key!r}: resolves outside the store.")
        return target

    def put(self, key: str, payload: bytes) -> None:
        target = self._path(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        # Dans le MEME dossier que la cible : `os.replace` n'est atomique
        # qu'au sein d'un système de fichiers, et un dossier temporaire
        # système n'en est pas toujours un.
        draft = target.with_name(f"{target.name}.{uuid.uuid4().hex}{PARTIAL_SUFFIX}")
        try:
            with draft.open("wb") as stream:
                stream.write(payload)
                stream.flush()
                # Sans cela, « écrit » veut dire « dans le cache du système ».
                # Une coupure d'alimentation rendrait alors un fichier présent
                # et vide — le défaut qui ne se voit pas, une fois de plus.
                os.fsync(stream.fileno())
            os.replace(draft, target)
        finally:
            # Un `put` qui lève ne laisse rien. Un processus TUÉ, lui, laisse
            # le brouillon : il porte le suffixe, donc `keys()` ne le rend pas.
            draft.unlink(missing_ok=True)

    def get(self, key: str) -> bytes | None:
        target = self._path(key)
        return target.read_bytes() if target.is_file() else None

    def keys(self, prefix: str = "") -> tuple[str, ...]:
        if not self.root.is_dir():
            return ()
        found = sorted(
            path.relative_to(self.root).as_posix()
            for path in self.root.rglob("*")
            if path.is_file() and not path.name.endswith(PARTIAL_SUFFIX)
        )
        return tuple(key for key in found if key.startswith(prefix))


def open_storage(location: str) -> StorageAdapter:
    """Résout un emplacement en adaptateur, ou **refuse en le nommant**.

    Un chemin nu, une adresse `file://`, une adresse `s3://`. Tout le reste
    lève : se rabattre sur le disque local donnerait un journal qui disparaît
    avec le conteneur, après avoir eu l'air de fonctionner.
    """
    parsed = urlparse(location)
    scheme = parsed.scheme.lower()

    # Sous Windows, `D:\...` s'analyse en schéma `d`. Une lettre seule n'est
    # jamais un schéma : c'est un disque.
    if len(scheme) == 1:
        scheme = ""

    if scheme == "file":
        return FileSystemStorage(url2pathname(parsed.path))
    if scheme == "":
        return FileSystemStorage(location)
    if scheme == "s3":
        # Importé ici et nulle part ailleurs : c'est ce qui garde `boto3`
        # optionnel. Une importation en tête de paquet rendrait l'extra
        # obligatoire sans que personne l'ait décidé.
        from .s3 import S3Storage

        if not parsed.netloc:
            raise UnsupportedLocation(f"{location!r}: an s3:// address needs a bucket name.")
        return S3Storage(parsed.netloc, parsed.path)
    raise UnsupportedLocation(
        f"{location!r}: no adapter for scheme {scheme!r}. "
        f"This installation serves {KNOWN_SCHEMES!r}. Falling back to local disk "
        "here would silently lose every record when the container ends."
    )


__all__ = [
    "KNOWN_SCHEMES",
    "PARTIAL_SUFFIX",
    "FileSystemStorage",
    "MemoryStorage",
    "MissingBackend",
    "StorageAdapter",
    "UnsupportedLocation",
    "open_storage",
]
