"""Magasin d'objets S3 — le même contrat, sur le magasin qui l'a dicté.

**Ce module n'est jamais importé par le paquet.** `open_storage` ne le
charge que lorsqu'un `s3://` lui est présenté, et c'est ce qui permet à
`boto3` d'être un extra : le noyau reste installable sans pile
infonuagique, et un journal sur disque n'a besoin de rien.

> **Le contrat d'atomicité est tenu par `PutObject`, et par lui seul.** Une
> requête unique : le lecteur voit l'ancien objet ou le nouveau, jamais un
> mélange. `upload_fileobj` basculerait en téléversement **multipart**
> au-delà d'un seuil et laisserait des fragments derrière une interruption —
> exactement ce que le contrat interdit. L'adaptateur n'émet donc qu'un
> `put_object`, et un test le mesure.

**Le listage est paginé, et ce n'est pas une précaution de style.**
`list_objects_v2` rend au plus mille clés par réponse. Sans pagination, un
journal passé mille exécutions en perdrait silencieusement le reste : la
disponibilité se calculerait sur un échantillon tronqué, avec un nombre
d'exécutions parfaitement plausible. Entre deux défauts, le plus cher est
celui qui ne se voit pas.

**Aucun identifiant ne transite par X10.** `boto3` résout les siens par sa
chaîne standard — variables d'exécution du processus, rôle de la machine,
fichier de configuration —, et le point de terminaison se règle de la même
manière. Ce module ne lit rien de tout cela, ne le nomme pas, et ne le
journalise pas : c'est la condition pour qu'un paquet publié ne détienne
jamais de secret. Un appelant qui veut décider lui-même passe son propre
client en paramètre.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any, Protocol

from . import PARTIAL_SUFFIX, MissingBackend, StorageAdapter, _checked

#: Nombre de clés par réponse de listage. `None` laisse celui du service,
#: soit mille. Le réduire est un réglage de mémoire légitime, et c'est aussi
#: la seule façon d'éprouver la pagination sans écrire mille objets.
DEFAULT_PAGE_SIZE: int | None = None


class S3Exceptions(Protocol):
    """La seule exception que l'adaptateur distingue des autres."""

    NoSuchKey: type[Exception]


class S3Paginator(Protocol):
    def paginate(self, **kwargs: object) -> Iterable[Mapping[str, Any]]: ...


class S3Client(Protocol):
    """Ce que l'adaptateur attend d'un client S3, et rien de plus.

    Un protocole plutôt que le type concret de `boto3`, qui n'en publie
    d'ailleurs aucun. Il énonce la surface réellement employée — **trois
    opérations, et aucune qui téléverse en plusieurs parties** — et il
    permet à un appelant de substituer le sien sans que `boto3` soit là.
    """

    exceptions: S3Exceptions

    def put_object(self, **kwargs: object) -> object: ...

    def get_object(self, **kwargs: object) -> Mapping[str, Any]: ...

    def get_paginator(self, operation_name: str) -> S3Paginator: ...


def default_client() -> S3Client:
    """Construit le client S3 par défaut, ou **nomme l'extra qui manque**.

    Le message dit la commande à taper. Un `ImportError` nu enverrait
    chercher dans la trace de quelle bibliothèque il s'agit, alors que la
    réponse tient en une ligne.
    """
    try:
        import boto3
    except ImportError as exc:  # pragma: no cover - dépend de l'extra
        raise MissingBackend(
            "s3:// needs the object-store backend. Install the extra: "
            "uv sync --all-packages --extra s3"
        ) from exc
    cree: S3Client = boto3.client("s3")
    return cree


class S3Storage(StorageAdapter):
    """Magasin d'objets S3, interchangeable avec les deux autres.

    `prefix` isole un magasin dans un seau partagé. Il est **invisible aux
    clés** : ce qui entre par `put` ressort par `keys`, à l'identique, quel
    que soit l'endroit du seau où il est rangé. Sans cela, déplacer un
    journal d'un préfixe à un autre changerait les clés qu'il porte.
    """

    def __init__(
        self,
        bucket: str,
        prefix: str = "",
        *,
        client: S3Client | None = None,
        page_size: int | None = DEFAULT_PAGE_SIZE,
    ) -> None:
        if not bucket:
            raise ValueError("A bucket name is required.")
        self.bucket = bucket
        nettoye = prefix.strip("/")
        self.prefix = f"{nettoye}/" if nettoye else ""
        self.page_size = page_size
        self._client = default_client() if client is None else client

    def _key(self, key: str) -> str:
        return f"{self.prefix}{_checked(key)}"

    def put(self, key: str, payload: bytes) -> None:
        self._client.put_object(Bucket=self.bucket, Key=self._key(key), Body=payload)

    def get(self, key: str) -> bytes | None:
        try:
            response = self._client.get_object(Bucket=self.bucket, Key=self._key(key))
        except self._client.exceptions.NoSuchKey:
            # Une clé absente, et **elle seule**. Un seau absent est une
            # panne de configuration : l'avaler en `None` ferait passer un
            # magasin inexistant pour un magasin vide, et la chaîne partirait
            # en croyant pouvoir journaliser.
            return None
        read: bytes = response["Body"].read()
        return read

    def keys(self, prefix: str = "") -> tuple[str, ...]:
        config = {} if self.page_size is None else {"PageSize": self.page_size}
        pages = self._client.get_paginator("list_objects_v2").paginate(
            Bucket=self.bucket,
            Prefix=f"{self.prefix}{prefix}",
            PaginationConfig=config,
        )
        trouves = [
            str(entree["Key"]).removeprefix(self.prefix)
            for page in pages
            for entree in page.get("Contents", ())
        ]
        # Rien ici n'écrit de brouillon — `put_object` est atomique. Les
        # exclure couvre le seau qui a reçu la copie d'un magasin sur
        # disque : le déchet d'un processus tué y serait devenu une clé, que
        # le lecteur essaierait de décoder.
        return tuple(sorted(cle for cle in trouves if not cle.endswith(PARTIAL_SUFFIX)))


__all__ = [
    "DEFAULT_PAGE_SIZE",
    "S3Client",
    "S3Storage",
    "default_client",
]
