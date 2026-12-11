"""L'assemblage : acquérir, décoder, normaliser, écrire, contracter.

Cet enchaînement n'existait jusqu'ici **que dans du code de test**. Ce module
lui donne un domicile — il ne le retire pas aux tests, qui doivent continuer
d'exercer la chaîne au niveau des paquets, sans ce client.

**Rien ici n'est de la logique de domaine.** Pas une unité convertie, pas un
nom résolu, pas une borne calculée : tout cela appartient aux paquets. Ce
module appelle, configure, et rend compte.

**Trois étapes publiques, et `run()` est leur composition.** C'est voulu : un
carnet qui a déjà téléchargé cent quarante mébioctets doit pouvoir rejouer la
normalisation sans les reprendre, et un fichier déjà sur le disque doit
pouvoir être traité sans acquisition du tout.

| Méthode | Pour qui |
|---|---|
| `acquire(request)` | télécharger, et rien d'autre ; **propage** |
| `normalise_granule(source)` | un fichier déjà là, d'où qu'il vienne |
| `normalise(acquisition)` | reprendre une acquisition sans retélécharger |
| `run(request)` | la chaîne entière, et un compte rendu **quoi qu'il arrive** |
"""

from __future__ import annotations

import functools
import re
import shutil
import time
import uuid
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

from x10_connectors import (
    BaseConnector,
    ConnectorResult,
    base,
    crosscheck,
    geotiff,
    grib2,
    netcdf_cf,
    noaa_goes,
    plausibility,
)
from x10_connectors.contract import Divergence, Divergences, output_contract
from x10_connectors.stac import StacRequest
from x10_models import (
    ConversionAssertion,
    EarlOutcome,
    Exclusion,
    ExclusionRule,
    PlausibilityTable,
    QartodFlag,
    QualityMeasurement,
    Retrieval,
)
from x10_storage import StorageAdapter

from . import journal
from .config import Settings
from .credentials import Credentials
from .options import DEFAULT_OPTIONS, NormaliseOptions
from .report import (
    ErrorType,
    GranuleReport,
    PipelineReport,
    Publication,
    PublicationStatus,
    Verdict,
    contract_fingerprint,
)

if TYPE_CHECKING:  # pragma: no cover
    import xarray as xr

#: Correspondance requête → connecteur, résolue **paresseusement**.
#: L'import d'`EcmwfIfsOpenDataConnector` tire le client officiel, qui est un
#: extra : le résoudre au chargement du module rendrait le client
#: ininstallable sans lui.
_CONNECTORS = {
    "MeteoFrancePntRequest": ("meteofrance_pnt", "MeteoFrancePntConnector"),
    "EcmwfIfsRequest": ("ecmwf_ifs", "EcmwfIfsOpenDataConnector"),
    "Sentinel2Request": ("copernicus_sentinel2", "Sentinel2Connector"),
    "CopernicusDemRequest": ("copernicus_dem", "CopernicusDemConnector"),
    "HlsL30Request": ("nasa_hls", "HlsL30Connector"),
    "GoesAbiRequest": ("noaa_goes", "GoesAbiConnector"),
}

#: Suffixes des granules raster. **L'aiguillage se fait sur le granule**, pas
#: sur la requête : `normalise_granule` accepte un fichier venu d'ailleurs, et
#: c'est le fichier qui dit ce qu'il est.
_RASTER_SUFFIXES = (".tif", ".tiff")

#: Exception d'un paquet → catégorie du compte rendu. Le classement est
#: **nominatif et fermé** : une exception inconnue tombe en `OTHER` plutôt que
#: d'être rangée par ressemblance, ce qui mentirait au premier renommage amont.
_ERROR_TYPES: tuple[tuple[str, ErrorType], ...] = (
    ("UnconvertibleUnitError", ErrorType.UNITS),
    ("UnknownStatisticalProcessingError", ErrorType.CELL_METHODS),
    ("UnrepresentableIntervalError", ErrorType.INTERVAL),
    ("NoOutputFileError", ErrorType.WRITE),
    ("GribUnavailableError", ErrorType.WRITE),
    ("DroppedFieldsError", ErrorType.DECODE),
)

#: Profondeur de remontée dans `__context__`. Une exception de la pile GRIB
#: est souvent enveloppée ; au-delà, on ne saurait plus de quoi on parle.
_CONTEXT_DEPTH = 5


class UnknownRequest(TypeError):
    """Aucun connecteur ne correspond à cette requête."""


#: Les deux connecteurs héritent de `BaseConnector` mais **ne partagent pas
#: de signature de construction** : la classe de base définit le comportement,
#: pas l'instanciation. `type[BaseConnector]` mentirait donc ; un appelable
#: rendant un connecteur dit exactement ce qu'on sait.
ConnectorFactory = Callable[..., BaseConnector]


def _connector_for(request: object) -> ConnectorFactory:
    name = type(request).__name__
    if name not in _CONNECTORS:
        known = ", ".join(sorted(_CONNECTORS))
        raise UnknownRequest(f"{name}: no known connector. Expected one of {known}.")
    import importlib

    module_name, class_name = _CONNECTORS[name]
    module = importlib.import_module(f"x10_connectors.{module_name}")
    factory: ConnectorFactory = getattr(module, class_name)
    return factory


def _classify(error: BaseException) -> ErrorType:
    """Range une exception de paquet dans le vocabulaire fermé du compte rendu."""
    names: set[str] = set()
    modules: set[str] = set()
    current: BaseException | None = error
    for _ in range(_CONTEXT_DEPTH):
        if current is None:
            break
        names.add(type(current).__name__)
        modules.add(type(current).__module__)
        current = current.__context__

    for name, category in _ERROR_TYPES:
        if name in names:
            return category
    # Un fichier que la pile GRIB refuse d'ouvrir ne porte aucune exception à
    # nous : la pile lève la sienne. Elle se range au décodage, qui est bien
    # l'étape en cause. Les trois modules sont nommés plutôt que devinés —
    # `UnsupportedEditionError` vient de `gribapi.errors`, pas d'`eccodes`,
    # et l'oublier rangeait un fichier illisible en « autre ».
    if any(m.startswith(("eccodes", "gribapi", "cfgrib")) for m in modules):
        return ErrorType.DECODE
    return ErrorType.OTHER


@dataclass
class _Assessment:
    """Ce qu'on accumule en jugeant les sorties d'un granule. Interne au processus."""

    measurements: tuple[QualityMeasurement, ...] = ()
    assertions: tuple[ConversionAssertion, ...] = ()
    table: PlausibilityTable | None = None

    @property
    def revision(self) -> str | None:
        return self.table.revision if self.table else None


def _join(*raisons: str) -> str:
    """Des raisons non vides, séparées comme le fait l'imagerie."""
    return " ; ".join(r for r in raisons if r)


def _grib_name(variable: xr.DataArray) -> str:
    """L'identifiant lisible d'un champ GRIB, ou son nom de variable à défaut."""
    code = grib2.identity(variable)
    return grib2.format_identity(code) if code is not None else str(variable.name)


def _reference_time(path: Path) -> datetime | None:
    """Le réseau qu'un fichier écrit porte, lu dans le fichier : il fait foi."""
    import xarray

    with xarray.open_dataset(path, engine="netcdf4", decode_timedelta=True) as dataset:
        return netcdf_cf.forecast_reference_time(dataset)


class _Superseded(Exception):
    """Un réseau plus récent est servi : la bascule n'a pas lieu."""


def _more_recent(served: Path, run: datetime | None) -> datetime | None:
    """Le réseau servi, s'il est plus récent que `run` ; `None` sinon."""
    if run is None or not served.exists():
        return None
    current = _reference_time(served)
    return current if current is not None and current > run else None


def _switch(output: Path, served: Path, run: datetime | None) -> str:
    """Copie `output` sur `served`, **atomiquement** : un provisoire voisin, puis un
    renommage. Rend la raison de ne pas l'avoir fait, ou `""`.

    Le réseau servi est relu **juste avant le renommage** : une exécution
    concurrente a pu publier entre-temps un réseau plus récent.
    """
    if (current := _more_recent(served, run)) is not None:
        return f"run {current:%Y-%m-%dT%H:%MZ} is served, and is more recent"
    try:
        with base.atomic_write(served) as provisional:
            shutil.copyfile(output, provisional)
            if (current := _more_recent(served, run)) is not None:
                raise _Superseded(f"run {current:%Y-%m-%dT%H:%MZ} was served meanwhile")
    except _Superseded as superseded:
        return str(superseded)
    return ""


def _losses(
    incoming: Collection[str], served: Collection[str], excluded: tuple[Exclusion, ...]
) -> tuple[str, ...]:
    """Les **pertes** : ce qui est entré, ni servi ni écarté par une règle nommée.

    **Une comparaison d'identités, la même pour tous les formats**, et non de
    comptes. Mesuré le 07/12/2026 : AROME SP2 porte 11 paramètres et en sort
    13 variables, un paramètre sur deux types de niveau ; comparer les comptes
    serait faux dans les deux sens.
    """
    ecartes = {e.name for e in excluded}
    return tuple(sorted(set(incoming) - set(served) - ecartes))


@dataclass(frozen=True)
class Session:
    """Une configuration résolue, et les opérations qu'elle permet."""

    settings: Settings
    #: Identifiants des sources authentifiees. **Separes des reglages** : la
    #: configuration s'affiche sans risque, et l'objet qui franchit le plus de
    #: frontieres est celui qui ne porte aucun secret.
    credentials: Credentials = field(default_factory=Credentials)

    @functools.cached_property
    def plausibility_table(self) -> PlausibilityTable:
        """La table de plausibilité, lue et validée **une fois par session**."""
        return self.settings.load_plausibility()

    @classmethod
    def from_env(cls, environment: dict[str, str] | None = None) -> Session:
        return cls(
            settings=Settings.from_env(environment),
            credentials=Credentials.from_env(environment),
        )

    # --- Acquisition ---------------------------------------------------------

    def _connector(self, request: object) -> BaseConnector:
        """Construit le connecteur **sans télécharger**.

        Séparé de `acquire` pour que `run` dispose de `source_name` même
        lorsque `fetch()` lève — sans quoi un échec d'acquisition ne saurait
        pas dire de quelle source il parle.
        """
        self.settings.destination.mkdir(parents=True, exist_ok=True)
        factory = _connector_for(request)
        extra: dict[str, object] = (
            {"max_bytes": self.settings.max_bytes} if self.settings.max_bytes is not None else {}
        )
        # **Le client résout, le connecteur reçoit.** Un module qui déclare
        # `CREDENTIAL` reçoit l'identifiant de l'utilisateur qui exécute ; un
        # identifiant absent laisse partir la requête sans jeton, et le refus
        # du producteur se lit dans le compte rendu, nommé comme tel.
        import importlib

        module = importlib.import_module(factory.__module__)
        if (requis := getattr(module, "CREDENTIAL", None)) is not None:
            emetteur, part = requis
            # Un jeton expiré est refusé **ici**, avant toute requête : c'est
            # une erreur de configuration de l'appelant, pas une défaillance du
            # producteur, et `run()` ne l'inscrit donc pas à sa disponibilité.
            self.credentials.check_expiry(emetteur, part)
            extra["token"] = self.credentials.get(emetteur, part)
        return factory(self.settings.destination, request, **extra)

    def acquire(self, request: object) -> ConnectorResult:
        """Télécharge, et rien de plus. Le compte rendu est celui du paquet.

        **Propage.** Qui appelle cette méthode directement veut l'exception du
        connecteur, avec sa trace ; c'est `run()` qui la convertit en compte
        rendu.
        """
        return self._connector(request).fetch()

    # --- Ce qu'un compte rendu a le droit de porter ---------------------------

    def _reportable_text(self, error: BaseException) -> str:
        """Le texte d'une exception, **prêt à quitter le processus**.

        **Point unique, et c'est tout l'objet de la méthode.** Un message
        d'exception finit dans le document du journal, qui vit depuis le
        30/11/2026 sur un magasin pouvant être partagé. Le rédiger à chaque
        endroit où l'on en compose un, c'est en oublier un — mesuré le
        03/12/2026 : l'échec d'acquisition était rédigé, l'échec de granule
        ne l'était pas, et les deux partent dans le même document.

        **Un seul appel suffit, et deux étaient trompeurs.** `scrub` applique
        déjà `redact` — la chaîne de requête d'une URL — avant de remplacer
        toute valeur d'identifiant que la session détient. Le second `redact`
        qui figurait ici ne couvrait rien de plus et laissait croire à deux
        passes distinctes.

        > Ce que cela ne couvre pas, et c'est écrit dans le skill
        > `security` : une trace d'appels rendue par un formateur tiers. Le
        > message de l'exception, lui, est couvert — c'est le chemin par
        > lequel un identifiant voyage réellement.
        """
        return str(self.credentials.redactor().scrub(f"{type(error).__name__}: {error}"))

    # --- Normalisation -------------------------------------------------------

    def normalise_granule(
        self,
        source: Path,
        *,
        retrieval: Retrieval | None = None,
        options: NormaliseOptions | None = None,
    ) -> GranuleReport:
        """Décode, normalise, écrit et contracte **un** granule.

        Publique, et utilisable sur un fichier qui ne vient d'aucune
        acquisition — un granule conservé hors dépôt, par exemple.

        **Le comportement en cas d'échec est une option, pas un câblage.**
        `options.errors` vaut `"raise"` par défaut, qui est le comportement
        d'une bibliothèque ; `run()` passe `"report"`. La divergence se lit au
        lieu de surprendre.

        Le lignage est **transmis à l'écriture** : une donnée qui quitte le
        système sans sa licence n'est pas exploitable, et c'est `netcdf_cf`
        qui sait l'inscrire dans le fichier.
        """
        options = options or DEFAULT_OPTIONS
        try:
            return self._normalise_granule(source, retrieval, options)
        except Exception as error:
            if options.errors == "raise":
                raise
            return GranuleReport(
                source=source,
                verdict=Verdict.FAILED,
                error_type=_classify(error),
                reason=self._reportable_text(error),
            )

    def _normalise_granule(
        self, source: Path, retrieval: Retrieval | None, options: NormaliseOptions
    ) -> GranuleReport:
        """Le traitement nu, qui lève. La politique est au-dessus."""
        if source.suffix.lower() in _RASTER_SUFFIXES:
            return self._normalise_raster(source, retrieval, options)
        if noaa_goes.is_granule(source):
            jeu = noaa_goes.open_granule(source)
            return self._normalise_cf(
                source,
                jeu,
                retrieval,
                options,
                reason="",
                source_format="netCDF-4",
                accounting=noaa_goes.account(source, jeu),
            )
        incoming = grib2.file_identities(source)
        reason = ""

        try:
            datasets = grib2.open_granule(source)
        except grib2.DroppedFieldsError:
            if options.dropped_fields == "raise":
                raise
            # Le grain de l'arbitrage appartient à l'appelant : la bibliothèque
            # refuse une perte silencieuse, le client la **nomme** plutôt que
            # d'abandonner un granule dont le reste est bon.
            datasets = grib2.open_granule(source, errors="ignore")
            reason = (
                f"{len(grib2.dropped_fields(source, datasets))} parameter(s) present on input "
                "do not appear in the decoded output: two parameters share a short name there."
            )

        # **Ce que la normalisation écarte est nommé avant d'être écarté**, jeu
        # par jeu : la règle va au compte rendu et à `history`. Un vent dérivé
        # sans ses composantes est gardé, et dit.
        exclusions: list[tuple[Exclusion, ...]] = []
        gardes: set[str] = set()
        for dataset in datasets:
            ecartables, orphelins = grib2.derived_wind(dataset)
            exclusions.append(
                tuple(
                    Exclusion(
                        name=_grib_name(dataset[nom]), rule=ExclusionRule.DERIVED_FROM_COMPONENTS
                    )
                    for nom in ecartables
                )
            )
            gardes |= {_grib_name(dataset[nom]) for nom in orphelins}
        if gardes:
            reason = _join(
                reason,
                "derived wind kept, its components are not all present in the same "
                f"context: {', '.join(sorted(gardes))}",
            )
        normalised = tuple(grib2.normalise(dataset) for dataset in datasets)
        excluded = tuple(
            sorted({e for lot in exclusions for e in lot}, key=lambda e: (e.name, e.rule))
        )
        served = {
            grib2.format_identity(code)
            for dataset in normalised
            for var in dataset.data_vars.values()
            if (code := grib2.identity(var)) is not None
        }
        dropped = _losses({grib2.format_identity(c) for c in incoming}, served, excluded)
        if dropped and not reason:
            reason = (
                f"{len(dropped)} parameter(s) present on input are neither served nor "
                "excluded by a named rule."
            )
        # Le contrat prend **le même réglage que l'écriture** : bâti sans lui,
        # il levait sur une unité intraduisible trois lignes avant que
        # `strict_units` ne soit consulté, et la tolérance paraissait sans effet.
        reference = contract_fingerprint(
            output_contract(normalised, strict_units=options.strict_units).json_stable()
        )

        # **Un hypercube se nomme par ce qu'il porte**, pas par son rang dans le
        # découpage de `cfgrib` : le rang change quand le découpage change, et
        # le nom de sortie devient un identifiant de collection.
        labels = [grib2.hypercube_label(dataset) for dataset in normalised]
        if duplicates := sorted({e for e in labels if labels.count(e) > 1}):
            raise ValueError(
                f"{source.name}: several hypercubes would share an output name: "
                f"{', '.join(duplicates)}."
            )

        outputs: list[Path] = []
        digests: list[str] = []
        evaluation = _Assessment()
        for index, dataset in enumerate(normalised):
            ecrit: Path | None = None
            if options.write:
                target = self.settings.destination / f"{source.stem}__{labels[index]}.nc"
                ecrit = netcdf_cf.write_netcdf(
                    dataset,
                    target,
                    retrieval=retrieval,
                    strict_units=options.strict_units,
                    compress=options.compress,
                    exclusions=exclusions[index],
                    image_revision=self.settings.image_revision,
                )
                outputs.append(ecrit)
                # L'empreinte se prend **ici**, sur le fichier publié, et non
                # dans l'écrivain : celui-ci rend un chemin, et changer son
                # retour romprait une surface publique pour un besoin qui est
                # celui de l'appelant.
                digests.append(base.file_digest(ecrit))
            self._assess(evaluation, dataset, ecrit, digests[-1] if ecrit else "", options)

        return GranuleReport(
            source=source,
            outputs=tuple(outputs),
            output_digests=tuple(digests),
            parameters_in=len(incoming),
            fields_out=sum(len(d.data_vars) for d in normalised),
            dropped=dropped,
            excluded=excluded,
            contract=reference,
            verdict=Verdict.PARTIAL if dropped else Verdict.COMPLETE,
            reason=reason,
            plausibility=evaluation.measurements,
            conversion=evaluation.assertions,
            plausibility_table=evaluation.revision,
        )

    def _normalise_raster(
        self, source: Path, retrieval: Retrieval | None, options: NormaliseOptions
    ) -> GranuleReport:
        """Un granule d'imagerie : une bande, une grandeur, et ce qui a été tranché.

        **Le verdict suit ce qui est perdu, pas ce qui est signalé.** Un
        écrêtage par l'hôte ampute la donnée — les réflectances sous le
        plancher n'existent plus —, et un compte sans échelle déclarée sort
        sans son nom standard : les deux sont des pertes, nommées dans
        `dropped` sous `<bande>:clipped` et `<bande>:scale`, et rendent
        `PARTIAL`. Une contradiction entre catalogue et fichier, tranchée par
        le fichier, laisse la donnée entière : `COMPLETE`, et la raison écrite.
        """
        dataset, evaluation = geotiff.open_granule(source)
        bande = next(str(n) for n in dataset.data_vars if n != netcdf_cf.CRS_VARIABLE)
        pertes: tuple[str, ...] = (f"{bande}:clipped",) if evaluation.clipped else ()
        if evaluation.radiometry == "undeclared":
            pertes += (f"{bande}:scale",)
        return self._normalise_cf(
            source,
            dataset,
            retrieval,
            options,
            reason=" ; ".join(evaluation.signals),
            source_format="GeoTIFF",
            losses=pertes,
        )

    def _normalise_cf(
        self,
        source: Path,
        dataset: xr.Dataset,
        retrieval: Retrieval | None,
        options: NormaliseOptions,
        *,
        reason: str,
        source_format: str,
        accounting: tuple[frozenset[str], frozenset[str], tuple[Exclusion, ...]] | None = None,
        losses: tuple[str, ...] = (),
    ) -> GranuleReport:
        """Contracte et écrit un jeu **déjà normalisé** par son module de format.

        Le partage est celui du GRIB : le module de format décide de la
        grandeur, ce client contracte, écrit, empreinte et rend compte.

        `accounting` est l'inventaire du module de format — `(entrée, servi,
        écarté)` — quand l'entrée porte plus que ce qui sort. Sans lui, une
        bande raster entre et sort sous le même nom. `losses` nomme ce que le
        module de format a perdu **dans** une grandeur servie : des valeurs
        écrêtées, une échelle absente. **Le verdict ne vient que de `dropped`**,
        pour tous les formats.
        """
        grandeurs = [
            str(n)
            for n in dataset.data_vars
            if n != netcdf_cf.CRS_VARIABLE and not str(n).endswith(netcdf_cf.BOUNDS_SUFFIX)
        ]
        entree, servi, excluded = accounting or (frozenset(grandeurs), frozenset(grandeurs), ())
        perdues = _losses(entree, servi, excluded)
        if perdues:
            reason = _join(
                reason,
                f"{len(perdues)} variable(s) present on input are neither served nor "
                "excluded by a named rule",
            )
        dropped = tuple(sorted({*perdues, *losses}))
        reference = contract_fingerprint(
            output_contract((dataset,), strict_units=options.strict_units).json_stable()
        )
        outputs: list[Path] = []
        digests: list[str] = []
        ecrit: Path | None = None
        if options.write:
            ecrit = netcdf_cf.write_netcdf(
                dataset,
                self.settings.destination / f"{source.stem}__x10.nc",
                retrieval=retrieval,
                strict_units=options.strict_units,
                compress=options.compress,
                source_format=source_format,
                exclusions=excluded,
            )
            outputs.append(ecrit)
            digests.append(base.file_digest(ecrit))
        evaluation = _Assessment()
        self._assess(evaluation, dataset, ecrit, digests[-1] if ecrit else "", options)
        return GranuleReport(
            source=source,
            outputs=tuple(outputs),
            output_digests=tuple(digests),
            parameters_in=len(entree),
            fields_out=len(grandeurs),
            dropped=dropped,
            excluded=excluded,
            contract=reference,
            verdict=Verdict.PARTIAL if dropped else Verdict.COMPLETE,
            reason=reason,
            plausibility=evaluation.measurements,
            conversion=evaluation.assertions,
            plausibility_table=evaluation.revision,
        )

    # --- Plausibilité et preuves -----------------------------------------------

    def _assess(
        self,
        evaluation: _Assessment,
        dataset: xr.Dataset,
        written: Path | None,
        digest: str,
        options: NormaliseOptions,
    ) -> None:
        """Juge une sortie et prouve ce que la chaîne en a fait.

        **Ce qui est jugé est ce qui a été écrit**, relu : unités UDUNITS,
        attributs définitifs, et l'empreinte qui désigne le fichier. Sans
        écriture, le jeu en mémoire, unités réécrites.

        **Un contrôle ne fait jamais échouer un granule.** S'il lève, la
        mesure le dit en `UNKNOWN` : la donnée, elle, a été écrite et reste
        bonne à prendre. Le mécanisme est dans `x10_connectors.plausibility`,
        les valeurs dans la table que désignent les réglages.
        """
        if not options.plausibility:
            return
        table = self.plausibility_table
        evaluation.table = table
        import xarray

        # **Deux axes, deux rattrapages.** Une panne de la preuve d'écriture ne
        # doit pas se lire comme une donnée non jugée, ni l'inverse : chacune
        # se dit sur son axe.
        try:
            if written is not None:
                with xarray.open_dataset(written, engine="netcdf4") as relu:
                    evaluation.measurements += plausibility.domain_consistency(
                        relu, table, computed_on=digest
                    )
                    evaluation.measurements += plausibility.internal_consistency(
                        relu, table, computed_on=digest
                    )
            else:
                prepare = netcdf_cf.convert_units(dataset, strict=False)
                evaluation.measurements += plausibility.domain_consistency(prepare, table)
                evaluation.measurements += plausibility.internal_consistency(prepare, table)
        except Exception as error:
            evaluation.measurements += (
                QualityMeasurement(
                    criterion="plausibility",
                    family="domain_consistency",
                    computed_on=digest,
                    variable="*",
                    flag=QartodFlag.UNKNOWN,
                    reason=f"The checks raised: {self._reportable_text(error)}",
                ),
            )

        critere = plausibility.UNIT_IDENTITY
        try:
            if written is not None:
                with xarray.open_dataset(written, engine="netcdf4") as relu:
                    evaluation.assertions += plausibility.unit_identity(relu, subject=digest)
                critere = plausibility.WRITE_ROUNDTRIP
                attendu = netcdf_cf.cf_shape(
                    netcdf_cf.convert_units(dataset, strict=options.strict_units)
                )
                evaluation.assertions += plausibility.write_roundtrip(
                    attendu, written, subject=digest
                )
            else:
                prepare = netcdf_cf.convert_units(dataset, strict=False)
                evaluation.assertions += plausibility.unit_identity(prepare)
        except Exception as error:
            evaluation.assertions += (
                ConversionAssertion(
                    criterion=critere,
                    subject=digest,
                    variable="*",
                    outcome=EarlOutcome.CANT_TELL,
                    detail=f"The proof raised: {self._reportable_text(error)}",
                ),
            )

    def normalise(
        self, acquisition: ConnectorResult, *, options: NormaliseOptions | None = None
    ) -> tuple[GranuleReport, ...]:
        """Traite tous les granules d'une acquisition, **sans retélécharger**.

        C'est l'étape qui manquait : un carnet garde son `ConnectorResult` et
        rejoue la normalisation autant de fois qu'il veut, en changeant les
        options, sans rien redemander au producteur.
        """
        retrieval = acquisition.retrieval
        artefacts = retrieval.artefacts if retrieval else ()
        return tuple(
            self.normalise_granule(Path(a), retrieval=retrieval, options=options) for a in artefacts
        )

    # --- L'enchaînement complet ----------------------------------------------

    def run(self, request: object, *, options: NormaliseOptions | None = None) -> PipelineReport:
        """Acquiert puis traite, et rend un compte rendu **quoi qu'il arrive**.

        **Ne lève pas** sur un échec d'acquisition ni sur un granule fautif :
        c'est la différence entre une bibliothèque et un client. Le compte
        rendu porte le verdict, et la ligne de commande le traduit en code de
        sortie.

        Le correctif date du 16/10/2026, sur un défaut mesuré : auparavant un
        échec de décodage faisait remonter l'exception **avant**
        l'accumulation, de sorte qu'un téléchargement réussi ne laissait
        aucune trace. La disponibilité sous-déclarait exactement dans le cas
        où la source allait bien et où c'était nous qui échouions.
        """
        options = (options or DEFAULT_OPTIONS).model_copy(update={"errors": "report"})

        # **Résolu avant de télécharger, et c'est le point.** Un journal
        # qu'on ne sait pas écrire doit faire refuser le départ, pas se
        # découvrir après cent quarante mébioctets : la chaîne refuse de
        # partir plutôt que de produire à moitié.
        storage = self.settings.open_journal()

        started = datetime.now(UTC)
        start = time.perf_counter_ns()

        # **Hors du rattrapage, délibérément.** Une requête sans connecteur est
        # une erreur de l'appelant, pas une défaillance de la source. L'inscrire
        # à l'historique ferait chuter le taux de disponibilité d'un producteur
        # qui n'a même pas été contacté.
        connector = self._connector(request)

        try:
            acquisition = connector.fetch()
        except Exception as error:
            # Les connecteurs **lèvent** au lieu de rendre `outcome="failure"`,
            # ce qui est leur droit. Mais sans ce rattrapage aucune défaillance
            # n'entrerait jamais dans l'historique, et le taux de succès
            # vaudrait structurellement 1. Le compte rendu ci-dessous est
            # **composé par le client** ; rien n'y est inventé, tout y est
            # mesuré ou connu avant l'appel.
            acquisition = ConnectorResult(
                source=connector.source_name,
                outcome="failure",
                message=self._reportable_text(error),
                run_id=str(uuid.uuid4()),
                started_at=started,
                duration_ns=time.perf_counter_ns() - start,
            )

        granules: tuple[GranuleReport, ...] = ()
        publication: list[Publication] = []
        expired: list[Path] = []
        failures: list[str] = []
        try:
            granules = self.normalise(acquisition, options=options)
            self._publish(acquisition, granules, publication, failures)
            self._expire(granules, acquisition, expired, failures)
        finally:
            # Dans un `finally` : aucun chemin ne doit sauter l'accumulation,
            # sous peine de reproduire le défaut qu'on corrige.
            report = PipelineReport(
                source=acquisition.source,
                run_id=acquisition.run_id,
                started_at=started,
                acquisition=acquisition,
                granules=granules,
                run_plausibility=self._assess_run(granules, options),
                publication=tuple(publication),
                expired=tuple(expired),
                cleanup_failures=tuple(failures),
            )
            self._accumulate(report, storage)
        return report

    # --- Publier le dernier réseau complet ----------------------------------

    def _publish(
        self,
        acquisition: ConnectorResult,
        granules: tuple[GranuleReport, ...],
        publication: list[Publication],
        failures: list[str],
    ) -> None:
        """Bascule les sorties d'une exécution **complète** dans le dossier servi.

        **Une adresse par produit, et le dernier réseau complet derrière elle.**
        Chaque sortie y prend le nom de son produit — la source, puis son nom
        sans le réseau —, et chaque remplacement est atomique : un lecteur voit
        l'ancien fichier ou le nouveau. Rien n'est basculé quand un granule de
        l'exécution n'est pas complet, ni quand la source n'a pas pu juger la
        complétude du réseau : le précédent reste servi. Un réseau plus ancien
        que celui qui est servi ne le remplace pas non plus.

        **La bascule n'est pas tout-ou-rien** : un échec sur une sortie la
        retient, et laisse basculées celles qui l'ont été. Chacune est inscrite
        dans `publication` au fil de la boucle, pour qu'aucune bascule faite ne
        manque au journal.

        **Deux exécutions concurrentes d'un même produit ne sont pas
        sérialisées** au-delà d'une relecture du réseau servi juste avant le
        renommage.

        Ne lève pas : un échec se lit dans la raison de la sortie retenue.
        """
        served_dir = self.settings.publish
        if served_dir is None:
            return
        source = acquisition.source
        outputs = [
            (output, digest)
            for g in granules
            for output, digest in zip(g.outputs, g.output_digests, strict=True)
        ]
        incomplete = sorted({str(g.verdict) for g in granules if g.verdict is not Verdict.COMPLETE})
        selection = acquisition.retrieval.selection if acquisition.retrieval else {}
        references = selection.get("completeness_reference")
        common = ""
        if incomplete:
            common = f"the run is not complete ({', '.join(incomplete)})"
        elif isinstance(references, dict) and None in references.values():
            common = "no reference of the same cycle: completeness was not judged"
        try:
            served_dir.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            common = common or f"the served folder is not writable: {self._reportable_text(error)}"
        collections: set[str] = set()
        for output, digest in outputs:
            product, _run = base.split_run(output.stem)
            collection = f"{source}__{product}"
            collections.add(collection)
            run: datetime | None = None
            reason = common
            try:
                run = _reference_time(output)
                if not reason:
                    reason = _switch(output, served_dir / f"{collection}{output.suffix}", run)
            except Exception as error:
                reason = f"the switch failed: {self._reportable_text(error)}"
            publication.append(
                Publication(
                    collection=collection,
                    output=output,
                    digest=digest,
                    forecast_reference_time=run,
                    status=PublicationStatus.WITHHELD if reason else PublicationStatus.PUBLISHED,
                    reason=reason,
                )
            )
        if outputs:
            self._retire(source, collections, publication, failures)

    def _retire(
        self,
        source: str,
        current: set[str],
        publication: list[Publication],
        failures: list[str],
    ) -> None:
        """Retire du dossier servi les collections de la source **que plus rien ne
        renouvelle** : leur réseau a dépassé la rétention.

        Une collection servie ne disparaissait jamais : un produit arrêté, ou
        renommé — regroupement de `cfgrib`, contenu d'un paquet, tables
        d'`eccodes` —, restait servi sous son dernier réseau, aussi vieux
        soit-il. Seuls sont touchés les fichiers que X10 a publiés pour cette
        source — nom `<source>__…nc`, réseau lisible — et jamais ceux de
        l'exécution en cours.
        """
        served_dir = self.settings.publish
        if served_dir is None:
            return
        limit = datetime.now(UTC) - self.settings.retention
        pattern = re.compile(rf"^{re.escape(source)}__.+\.nc$")
        for served in sorted(served_dir.iterdir()):
            if not pattern.match(served.name) or served.stem in current or not served.is_file():
                continue
            try:
                run = _reference_time(served)
                if run is None or run >= limit:
                    continue
                digest = base.file_digest(served)
                served.unlink()
            except Exception as error:
                failures.append(f"{served.name}: {self._reportable_text(error)}")
                continue
            hours = self.settings.retention.total_seconds() / 3600
            publication.append(
                Publication(
                    collection=served.stem,
                    output=served,
                    digest=digest,
                    forecast_reference_time=run,
                    status=PublicationStatus.RETIRED,
                    reason=f"run older than the {hours:.0f} h retention, and not renewed",
                )
            )

    def _expire(
        self,
        granules: tuple[GranuleReport, ...],
        acquisition: ConnectorResult,
        expired: list[Path],
        failures: list[str],
    ) -> None:
        """Retire de la destination les fichiers des réseaux **antérieurs** à la rétention.

        Seulement quand la publication est configurée, et seulement les
        fichiers dont le nom porte un réseau : une image ou un relief n'a pas
        de réseau, et rien ne dit qu'il soit périmé. Ce que l'exécution vient
        de produire n'est jamais retiré, quel que soit son réseau. Un échec —
        un nom illisible, une suppression refusée — est inscrit, et ne fait
        pas échouer l'exécution.
        """
        if self.settings.publish is None:
            return
        limit = datetime.now(UTC) - self.settings.retention
        own = {p.resolve() for g in granules for p in (g.source, *g.outputs)}
        if acquisition.retrieval is not None:
            own |= {Path(a).resolve() for a in acquisition.retrieval.artefacts}
        for path in sorted(self.settings.destination.iterdir()):
            if not path.is_file() or path.name.startswith(".") or path.resolve() in own:
                continue
            try:
                _product, run = base.split_run(path.stem)
                if run is not None and run < limit:
                    path.unlink(missing_ok=True)
                    expired.append(path)
            except Exception as error:
                failures.append(f"{path.name}: {self._reportable_text(error)}")

    # --- La redondance comme contrôle ----------------------------------------

    def _assess_run(
        self, granules: tuple[GranuleReport, ...], options: NormaliseOptions
    ) -> tuple[QualityMeasurement, ...]:
        """Les relations entre sorties de l'exécution. Ne lève jamais."""
        sorties = [
            (empreinte, chemin)
            for g in granules
            for chemin, empreinte in zip(g.outputs, g.output_digests, strict=True)
        ]
        if not options.plausibility or len(sorties) < 2:
            return ()
        import contextlib

        import xarray

        try:
            with contextlib.ExitStack() as pile:
                jeux = [
                    (e, pile.enter_context(xarray.open_dataset(c, engine="netcdf4")))
                    for e, c in sorties
                ]
                return plausibility.internal_consistency_across(jeux, self.plausibility_table)
        except Exception as error:
            return (
                QualityMeasurement(
                    criterion="plausibility",
                    family="internal_consistency",
                    variable="*",
                    flag=QartodFlag.UNKNOWN,
                    reason=f"The checks across outputs raised: {self._reportable_text(error)}",
                ),
            )

    def compare_outputs(self, a: Path, b: Path) -> tuple[QualityMeasurement, ...]:
        """P5 — confronte deux sorties écrites, de deux sources, aux nœuds communs.

        **Aucun regrillage** : seuls les nœuds présents dans les deux grilles,
        aux instants présents dans les deux séries, sont comparés. Les
        tolérances viennent de la table de plausibilité. **Ne décide rien** :
        un désaccord ne dit pas laquelle des deux sources se trompe.
        """
        import xarray

        try:
            with (
                xarray.open_dataset(a, engine="netcdf4") as ja,
                xarray.open_dataset(b, engine="netcdf4") as jb,
            ):
                empreintes = f"{base.file_digest(a)}+{base.file_digest(b)}"
                return plausibility.external_comparison(
                    ja, jb, self.plausibility_table, computed_on=empreintes
                )
        except Exception as error:
            return (
                QualityMeasurement(
                    criterion="external",
                    family="external_comparison",
                    variable="*",
                    flag=QartodFlag.UNKNOWN,
                    reason=f"The comparison raised: {self._reportable_text(error)}",
                ),
            )

    def cross_check(
        self,
        request: StacRequest,
        origins: tuple[str, str],
        *,
        share: float = 0.01,
        tolerance: float | Mapping[str, float] | None = None,
    ) -> dict[str, tuple[Divergences, tuple[crosscheck.FieldComparison, ...]]]:
        """Lit la même requête chez deux origines, et compare bande par bande.

        **Une acquisition par origine, imposée** : la bascule entre origines
        est désactivée, sans quoi une origine en panne serait remplacée par
        l'autre et l'on comparerait une origine à elle-même. Rien n'est
        écrit ; les granules rapportés restent dans la destination.

        Rend, par bande, les écarts classés et leurs chiffres. **Ne décide
        rien** : refuser ou annoter une donnée quand deux origines divergent
        est la politique de l'intégrateur.

        `share` est cette politique, en partie : la part de pixels en
        désaccord qui fait une rupture. **Un pour cent par défaut, à fournir
        par l'appelant** — le paquet n'en fixe aucune. Mesuré le 03/12/2026, à la
        tolérance d'un pas de quantification, il sépare la terre (176 pixels sur
        306 304, 0,06 %) de la côte écrêtée (100 %), sans prétendre être un
        seuil universel. La tolérance par pixel, elle,
        se déduit du pas de quantification que chaque fichier déclare ;
        `tolerance` la fournit pour une bande qui n'en déclare pas — une
        valeur pour toutes, ou une par bande.
        """
        import dataclasses

        if request.max_items != 1:
            # Plusieurs prises de vue par origine ne se rapprochent pas par la
            # seule bande : on comparerait peut-être deux dates.
            raise ValueError("A cross-check compares one item per origin: set max_items=1.")
        jeux: list[dict[str, xr.Dataset]] = []
        for origine in origins:
            resultat = self.acquire(dataclasses.replace(request, origins=(origine,)))
            artefacts = resultat.retrieval.artefacts if resultat.retrieval else ()
            par_bande: dict[str, xr.Dataset] = {}
            for artefact in artefacts:
                jeu, _ = geotiff.open_granule(Path(artefact))
                nom = next(str(n) for n in jeu.data_vars if n != netcdf_cf.CRS_VARIABLE)
                par_bande[nom] = jeu
            jeux.append(par_bande)
        reference, observe = jeux
        comparaisons = {
            nom: crosscheck.compare_fields(
                reference[nom],
                observe[nom],
                share=share,
                tolerance=tolerance.get(nom) if isinstance(tolerance, Mapping) else tolerance,
            )
            for nom in sorted(set(reference) & set(observe))
        }
        # Une bande servie par une seule origine est une rupture, pas un oubli.
        for nom in sorted(set(reference) ^ set(observe)):
            comparaisons[nom] = (
                Divergences(
                    breaking_changes=(
                        Divergence(
                            category="breaking",
                            path=f"variables/{nom}",
                            reference="present" if nom in reference else None,
                            observed="present" if nom in observe else None,
                        ),
                    )
                ),
                (),
            )
        return comparaisons

    # --- Constater, ne pas tester --------------------------------------------

    def _accumulate(self, report: PipelineReport, storage: StorageAdapter | None = None) -> str:
        """Dépose le compte rendu au journal, pour en déduire la disponibilité.

        **Aucune requête n'est émise ici.** La disponibilité se constate sur
        le trafic réel — une acquisition dit déjà si la source a répondu, en
        combien de temps et pour quel volume. Sonder pour vérifier qu'on peut
        sonder dépenserait un crédit fini auprès du producteur, et pour rien.

        **Un objet par exécution depuis le 30/11/2026**, et non plus une
        ligne ajoutée à un fichier : l'ajout suppose un système de fichiers,
        que le conteneur emporte en mourant. Le pourquoi du changement de
        forme est dans `journal`.
        """
        return journal.write(
            storage if storage is not None else self.settings.open_journal(),
            report.started_at,
            report.run_id,
            report.model_dump_json(),
        )


__all__ = ["Session", "UnknownRequest"]
