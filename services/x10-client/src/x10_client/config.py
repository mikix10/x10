"""Ce que le client lit de son environnement, et rien d'autre.

**Dataclass et non modèle Pydantic**, par la règle du dépôt : le critère est
le franchissement de frontière, pas le rôle de l'objet. Ces réglages ne
quittent jamais le processus. Le compte rendu, lui, en sort — il est donc un
modèle Pydantic, voir `report`.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

from x10_models import PlausibilityTable
from x10_storage import StorageAdapter, open_storage


class MissingConfiguration(RuntimeError):
    """Un réglage obligatoire n'est pas dans l'environnement."""


#: Sous-dossier où s'accumulent les comptes rendus, sous la destination.
#: Un point en tête : ce n'est pas de la donnée, et cela ne doit pas se
#: confondre avec ce que l'utilisateur est venu chercher.
DEFAULT_STATE_DIR = ".x10"

#: Âge, mesuré sur le réseau, au-delà duquel un fichier de prévision quitte
#: la destination, et une collection publiée le dossier servi. **Court, et
#: c'est une configuration** : la durée n'est pas tranchée.
#:
#: Quarante-huit heures, parce que chaque produit servi aujourd'hui est
#: publié au moins une fois par jour : une collection n'est retirée qu'après
#: un jour entier sans réseau nouveau, et une exécution manquée ne suffit pas
#: à la faire disparaître.
DEFAULT_RETENTION = timedelta(hours=48)


@dataclass(frozen=True)
class Settings:
    """Les réglages d'une session, résolus une fois pour toutes.

    Rien n'est codé en dur, et rien n'est deviné : un réglage absent dont
    l'absence empêche de travailler **lève**, au lieu de retenir un défaut
    qui enverrait des fichiers quelque part d'inattendu.
    """

    #: Où déposer les artefacts acquis et les sorties écrites.
    destination: Path

    #: Où accumuler les comptes rendus, pour en déduire la disponibilité.
    state: Path

    #: **Où vit le journal des exécutions, et c'est une autre notion que
    #: `state`.** `state` est un dossier local ; le journal est un
    #: emplacement, qui peut n'avoir aucun chemin — d'où la chaîne. Les
    #: confondre reviendrait à promettre un `Path` là où un magasin
    #: d'objets n'en a pas, et la promesse se romprait à l'exécution.
    #: Vide, le journal est le dossier d'état : le comportement local ne
    #: change pas.
    journal: str = ""

    #: Plafond de volume par acquisition. `None` laisse celui du connecteur,
    #: qui en a un : ne pas en imposer un ici évite d'en avoir deux.
    max_bytes: int | None = None

    #: **La révision de l'artefact qui exécute**, posée à la construction de
    #: l'image et reportée dans `history`. Vide hors conteneur, et c'est
    #: voulu : une révision inventée désignerait un artefact qui n'a pas écrit
    #: le fichier.
    #:
    #: **Le client la résout, le connecteur la reçoit.** Un paquet qui lirait
    #: l'environnement détiendrait un secret, ce qu'un contrôle transverse
    #: refuse — et il a refusé celui-ci le 10/12/2026.
    image_revision: str = ""

    #: La table de plausibilité : bornes et relations que l'application tient
    #: pour vraisemblables. `None` prend celle que livre le client. **Le paquet
    #: fournit le mécanisme, l'application fournit les valeurs** : remplacer la
    #: table ne demande aucun code.
    plausibility_table: Path | None = None

    #: **Le dossier servi.** Le client y bascule, sous un nom stable par
    #: produit, les sorties d'une exécution complète ; la destination garde
    #: les sorties de chaque réseau sous leur nom complet. `None` : rien n'est
    #: publié, et rien n'est retiré de la destination.
    publish: Path | None = None

    #: Âge au-delà duquel un réseau antérieur quitte la destination, et une
    #: collection publiée le dossier servi, quand la publication est
    #: configurée. Voir `DEFAULT_RETENTION`.
    retention: timedelta = DEFAULT_RETENTION

    def load_plausibility(self) -> PlausibilityTable:
        """La table à appliquer : celle désignée, ou celle du client."""
        if self.plausibility_table is not None:
            texte = self.plausibility_table.read_text(encoding="utf-8")
        else:
            from importlib import resources

            texte = (
                resources.files("x10_client")
                .joinpath("data", "plausibility.json")
                .read_text(encoding="utf-8")
            )
        return PlausibilityTable.model_validate_json(texte)

    def open_journal(self) -> StorageAdapter:
        """Résout le journal en magasin, ou **refuse en nommant le schéma**.

        Aucun repli : un emplacement que personne ne sait servir doit lever
        ici, au démarrage, et non écrire dans un conteneur qui emportera
        tout en mourant après avoir eu l'air de fonctionner.
        """
        return open_storage(self.journal or str(self.state))

    @classmethod
    def from_env(cls, environment: dict[str, str] | None = None) -> Settings:
        """Résout les réglages depuis l'environnement.

        `environnement` sert aux tests ; en usage normal on lit `os.environ`.
        """
        env = os.environ if environment is None else environment

        raw = env.get("X10_DESTINATION", "").strip()
        if not raw:
            raise MissingConfiguration(
                "X10_DESTINATION is not set. The client does not choose where to "
                "write on your behalf."
            )
        destination = Path(raw).expanduser().resolve()

        raw_state = env.get("X10_STATE", "").strip()
        state = (
            Path(raw_state).expanduser().resolve() if raw_state else destination / DEFAULT_STATE_DIR
        )

        journal = env.get("X10_JOURNAL", "").strip()

        ceiling = env.get("X10_MAX_BYTES", "").strip()
        max_bytes = int(ceiling) if ceiling else None
        if max_bytes is not None and max_bytes <= 0:
            raise MissingConfiguration(
                f"X10_MAX_BYTES is {max_bytes}, which would allow no download at "
                "all. Remove the variable to keep the connector's own "
                "ceiling."
            )

        raw_table = env.get("X10_PLAUSIBILITY", "").strip()
        table = Path(raw_table).expanduser().resolve() if raw_table else None
        if table is not None and not table.is_file():
            raise MissingConfiguration(
                f"X10_PLAUSIBILITY designates {table}, which is not a file. Remove the "
                "variable to apply the table shipped with the client."
            )

        raw_publish = env.get("X10_PUBLISH", "").strip()
        publish = Path(raw_publish).expanduser().resolve() if raw_publish else None
        # Le serveur parcourt son dossier en profondeur : une destination
        # placée dessous y servirait chaque réseau, sous son nom complet.
        if publish is not None and destination.is_relative_to(publish):
            raise MissingConfiguration(
                f"X10_PUBLISH ({publish}) contains X10_DESTINATION ({destination}); "
                "every run would then be served. Publish to a folder of its own."
            )

        raw_retention = env.get("X10_RETENTION_HOURS", "").strip()
        retention = DEFAULT_RETENTION
        if raw_retention:
            try:
                hours = int(raw_retention)
            except ValueError as error:
                raise MissingConfiguration(
                    f"X10_RETENTION_HOURS is {raw_retention!r}, not a whole number of hours."
                ) from error
            if hours <= 0:
                raise MissingConfiguration(
                    f"X10_RETENTION_HOURS is {hours}: the run just served would be "
                    "removed from the destination at once. Remove the variable to keep "
                    f"{DEFAULT_RETENTION.total_seconds() / 3600:.0f} hours."
                )
            retention = timedelta(hours=hours)

        reglages = cls(
            destination=destination,
            state=state,
            journal=journal,
            max_bytes=max_bytes,
            image_revision=env.get("X10_IMAGE_REVISION", "").strip(),
            plausibility_table=table,
            publish=publish,
            retention=retention,
        )
        # **Une table invalide refuse le départ**, comme une table absente :
        # acceptée, elle rendrait chaque granule « non jugé » pour une faute
        # de configuration qui ne touche pas la donnée.
        if table is not None:
            try:
                reglages.load_plausibility()
            except ValueError as error:
                raise MissingConfiguration(
                    f"X10_PLAUSIBILITY designates {table}, which is not a valid "
                    f"plausibility table: {error}"
                ) from error
        return reglages


__all__ = ["DEFAULT_RETENTION", "DEFAULT_STATE_DIR", "MissingConfiguration", "Settings"]
