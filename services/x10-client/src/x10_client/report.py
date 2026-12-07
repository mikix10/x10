"""Ce qui s'est passé pendant une exécution.

> **Prototype interne. Ce n'est pas une interface.** Il n'est pas versionné,
> il n'est pas documenté comme contrat, et il changera. Un intégrateur nous a
> demandé un compte rendu ; nous lui avons répondu que son contenu serait
> arrêté **avec lui**. Ce module existe pour éprouver la forme d'ici là, pas
> pour la figer.

**Deux niveaux de lecture, et le premier se suffit.** `PipelineReport` est ce
qu'un consommateur lit ; `GranuleReport` est le détail de diagnostic. Le
granule **explique** le compte rendu, il n'est pas la seule façon de le lire.

La raison est une mesure du 16/10/2026. Les clés de premier niveau du JSON
accumulé étaient `source`, `run_id`, `started_at`, `finished_at`,
`acquisition`, `granules` — **`verdict` n'y figurait pas**, étant une simple
`@property`. Qui relisait `runs.jsonl` devait donc réimplémenter « le pire
des granules », c'est-à-dire connaître à la fois notre découpage et sa règle
de préséance. Or le granule est l'unité que **le producteur** publie : un
consommateur a demandé « AROME SP1, 00H06H », pas deux granules rendant
chacun N hypercubes.

D'où des `computed_field` plutôt que des champs stockés : une seule source de
vérité — les granules —, aucune divergence possible, et une présence dans le
JSON qu'une `@property` n'a pas.

**Ce qui est arrêté par ailleurs**, et ne bougera pas : le compte rendu
**référence** le contrat de sortie au lieu de le contenir. Deux réseaux
consécutifs donnent un contrat **identique** — c'est cette invariance qui en
fait un indicateur de dérive du producteur, et la verser dans un journal la
détruirait. Le contrat décrit **la source** et dure ; le compte rendu décrit
**une exécution** et passe.

Modèles Pydantic et non dataclasses : ces objets franchissent une frontière
de processus — journal, fichier d'accompagnement, réponse d'appel — et
doivent se sérialiser sans code de conversion.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, computed_field, model_validator

from x10_connectors import ConnectorResult
from x10_models import (
    ConversionAssertion,
    EarlOutcome,
    Exclusion,
    QartodFlag,
    QualityMeasurement,
    worst_flag,
    worst_outcome,
)


class Verdict(StrEnum):
    """Ce qu'on peut dire d'un granule après l'avoir traité.

    Le vocabulaire est **fermé**, et les quatre valeurs sont distinctes pour
    un programme qui doit décider :

    | Valeur | Sens |
    |---|---|
    | `COMPLETE` | tout ce qui est entré est ressorti, ou a été écarté par une règle nommée |
    | `PARTIAL` | la donnée est là, amputée, et ce qui manque est nommé |
    | `FAILED` | ce granule n'a pas pu être traité |
    | `NOT_ASSESSED` | on ne s'est pas prononcé |

    **Une perte n'est pas un retrait.** Une perte est ce que la sortie ne
    permet plus de reconstituer : elle va dans `dropped` et rend `PARTIAL`.
    Un retrait est une décision de X10, nommée avec sa règle dans `excluded` :
    il laisse `COMPLETE`. Les compter ensemble ferait crier le verdict sur
    tout granule qui porte du vent dérivé, et un contrôle qui crie toujours
    cesse d'être lu.

    `FAILED` et `NOT_ASSESSED` ne se confondent pas : « j'ai essayé et je n'ai
    pas pu » n'est pas « je n'ai pas eu de quoi essayer ». Le second arrive
    quand l'acquisition elle-même a échoué, donc qu'aucun granule n'était à
    juger.

    **Chaque valeur est produite quelque part**, et un test l'exige. Une
    valeur inatteignable serait une réserve que personne n'émet et que tout
    consommateur devrait pourtant gérer — le défaut relevé le 16/10/2026 sur
    `NOT_ASSESSED`.
    """

    COMPLETE = "complete"
    PARTIAL = "partial"
    FAILED = "failed"
    NOT_ASSESSED = "not_assessed"


class ErrorType(StrEnum):
    """Catégorie d'un échec de traitement, pour qui doit décider sans lire.

    Une phrase ne permet aucun arbitrage programmatique ; une catégorie, si.
    Le vocabulaire est **fermé et dérivé des exceptions que les paquets
    exposent déjà** — il n'invente rien et se vérifie en les relisant.
    """

    #: Le fichier n'est pas lisible comme GRIB, ou son édition est inconnue.
    DECODE = "decode"
    #: Une unité GRIB sans correspondance UDUNITS — `UnconvertibleUnitError`.
    UNITS = "units"
    #: Un `stepType` hors table — `UnknownStatisticalProcessingError`.
    CELL_METHODS = "cell_methods"
    #: Un intervalle de durée variable — `UnrepresentableIntervalError`.
    INTERVAL = "interval"
    #: L'écriture n'a rien produit, ou la pile d'écriture manque.
    WRITE = "write"
    #: Tout le reste. Son emploi fréquent signalerait une catégorie à ajouter.
    OTHER = "other"


class PublicationStatus(StrEnum):
    """Ce qu'une sortie est devenue au regard du dossier servi. Vocabulaire fermé."""

    #: Basculée dans le dossier servi, sous le nom stable de son produit.
    PUBLISHED = "published"
    #: Retenue hors du dossier servi, et la raison le dit : un réseau
    #: incomplet ou plus ancien ne remplace pas celui qui est servi.
    WITHHELD = "withheld"
    #: Retirée du dossier servi : son réseau a dépassé la rétention sans
    #: qu'aucune exécution le remplace — produit arrêté, ou renommé.
    RETIRED = "retired"


class Publication(BaseModel):
    """Une sortie de l'exécution, et ce que le dossier servi en a fait.

    **L'identité d'une livraison** : la collection qui la sert, le réseau
    qu'elle porte et l'empreinte du fichier. L'adresse d'une collection reste
    la même d'un réseau à l'autre ; c'est ce triplet, au journal, qui permet
    de dire après coup ce qui a été servi.
    """

    model_config = ConfigDict(frozen=True)

    #: L'identifiant stable : la source, puis le nom de la sortie sans son
    #: réseau.
    collection: str
    #: Le fichier de l'exécution, sous son nom complet ; pour une collection
    #: retirée, le fichier qui était servi.
    output: Path
    #: L'empreinte SHA-256 du fichier, servi ou retenu.
    digest: str
    #: Le réseau que porte la sortie ; `None` hors prévision.
    forecast_reference_time: datetime | None = None
    status: PublicationStatus
    reason: str = ""


def contract_fingerprint(json_stable: str) -> str:
    """Référence courte et stable d'un contrat de sortie.

    Douze caractères d'un SHA-256 : assez pour distinguer deux contrats,
    assez court pour se lire dans un compte rendu. Calculée sur le rendu
    **stable** du contrat, donc déterministe d'une exécution à l'autre —
    c'est ce qui permet de dire « conforme au contrat C » sans transporter C.
    """
    return hashlib.sha256(json_stable.encode("utf-8")).hexdigest()[:12]


class GranuleReport(BaseModel):
    """Ce qu'est devenu un granule acquis. **Détail de diagnostic.**

    Un consommateur n'a pas à le parcourir : `PipelineReport` répond à ses
    questions. Ce niveau existe pour qui enquête — nous, un exploitant, ou un
    producteur à qui l'on signale un écart.
    """

    model_config = ConfigDict(frozen=True)

    #: Le fichier tel qu'il a été acquis.
    source: Path

    #: Les fichiers écrits. Plusieurs, un granule rendant plusieurs jeux.
    outputs: tuple[Path, ...] = ()
    #: L'empreinte SHA-256 de chaque fichier écrit, **dans l'ordre de
    #: `outputs`**. Un chemin ne survit pas au franchissement d'une
    #: frontière ; une empreinte, si — c'est elle qui permet de rapprocher ce
    #: qui a été écrit de ce qui est arrivé.
    output_digests: tuple[str, ...] = ()

    #: Identités distinctes de l'**inventaire d'entrée** : un paramètre GRIB
    #: dans son édition, une variable netCDF, une bande raster. Lues sans
    #: décompresser de donnée.
    parameters_in: int = 0

    #: Variables écrites. **Une autre unité que `parameters_in`** : un
    #: paramètre GRIB sur deux types de niveau sort en deux variables. Comparer
    #: les deux comptes serait faux dans les deux sens ; le verdict naît de la
    #: comparaison des identités, qui rend `dropped` et `excluded`.
    fields_out: int = 0

    #: Les **pertes** : identités présentes à l'entrée, ni servies ni écartées
    #: par une règle, et ce qu'une grandeur servie a perdu en route —
    #: `<bande>:clipped`, `<bande>:scale` pour un raster. « Il manque quelque
    #: chose » ne permet aucun arbitrage ; la liste, si.
    dropped: tuple[str, ...] = ()

    #: Ce que X10 a **décidé** d'écarter, avec la règle qui le décide. Ne
    #: dégrade pas le verdict : la sortie permet de le reconstituer, ou X10 ne
    #: le sert pas. Voir `Verdict`.
    excluded: tuple[Exclusion, ...] = ()

    #: **Référence** au contrat, jamais le contrat. Voir le module.
    contract: str | None = None

    verdict: Verdict = Verdict.NOT_ASSESSED

    #: Catégorie de l'échec, renseignée avec `FAILED` et elle seule.
    error_type: ErrorType | None = None

    #: Pourquoi ce verdict, en clair. Vide quand il n'y a rien à dire.
    reason: str = ""

    #: Les mesures de plausibilité des sorties, en drapeaux QARTOD. **Un
    #: autre axe que `verdict`** : `verdict` dit si tout ce qui est entré est
    #: ressorti ou a été écarté par une règle, la plausibilité si ce qui est
    #: ressorti est vraisemblable. Une sortie complète peut être suspecte.
    #: Vide : non évalué, pas « plausible ».
    plausibility: tuple[QualityMeasurement, ...] = ()

    #: Les preuves de ce que la chaîne a fait des valeurs, en résultats EARL :
    #: unité réécrite, fichier relu.
    conversion: tuple[ConversionAssertion, ...] = ()

    #: La révision de la table de plausibilité appliquée.
    plausibility_table: str | None = None

    @model_validator(mode="after")
    def _empreintes_alignees(self) -> GranuleReport:
        """Deux suites parallèles se désynchronisent ; celle-ci ne peut pas.

        Le champ reste facultatif — un compte rendu écrit avant lui n'en
        porte pas —, mais **dès qu'il est renseigné il l'est pour chaque
        sortie**. Sans ce contrôle, une empreinte de trop ou de moins
        décalerait toute la correspondance sans que rien ne le signale.
        """
        if self.output_digests and len(self.output_digests) != len(self.outputs):
            raise ValueError(
                f"{len(self.output_digests)} empreintes pour {len(self.outputs)} "
                "fichiers écrits : la correspondance serait décalée."
            )
        return self


class PipelineReport(BaseModel):
    """Une exécution du client. **C'est ce qu'un consommateur lit.**

    Il doit pouvoir répondre à ses cinq questions — ai-je eu ce que j'ai
    demandé, où est-ce, qu'est-ce qui manque, sous quelle licence, puis-je
    m'en servir — **sans ouvrir `granules`**, dont la forme est celle du
    producteur et non la sienne.
    """

    model_config = ConfigDict(frozen=True)

    source: str
    run_id: str
    started_at: datetime
    finished_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    #: Le compte rendu d'acquisition, **repris tel quel** et non recopié :
    #: il porte déjà l'origine retenue, le volume, la provenance et la
    #: licence, et le redéfinir en ferait deux sources de vérité.
    acquisition: ConnectorResult

    #: Le détail, pour qui enquête. Tout ce qui suit s'en déduit.
    granules: tuple[GranuleReport, ...] = ()

    #: Les mesures qui portent sur **plusieurs sorties** de l'exécution : une
    #: relation dont les deux grandeurs arrivent dans deux fichiers. Elles
    #: n'appartiennent à aucun granule.
    run_plausibility: tuple[QualityMeasurement, ...] = ()

    #: Ce que l'exécution a basculé dans le dossier servi, ou retenu. Vide
    #: quand la publication n'est pas configurée.
    publication: tuple[Publication, ...] = ()

    #: Les fichiers de réseaux antérieurs retirés de la destination, leur
    #: durée de rétention écoulée. **Une autre notion que `dropped`** : rien
    #: de ce que l'exécution a produit n'y figure.
    expired: tuple[Path, ...] = ()

    #: Ce que la publication ou la rétention n'a pas pu faire — un fichier
    #: illisible, une suppression refusée. **Ne dégrade pas le verdict** :
    #: la donnée de l'exécution n'en est pas touchée, mais l'écart se lit.
    cleanup_failures: tuple[str, ...] = ()

    # --- Ce qu'un consommateur lit, sans connaître les granules -------------
    #
    # `computed_field` et non champs stockés : les granules restent la seule
    # source de vérité, donc rien ne peut diverger, et la valeur apparaît
    # pourtant dans le JSON — ce qu'une simple `@property` ne fait pas.

    @computed_field  # type: ignore[prop-decorator]
    @property
    def verdict(self) -> Verdict:
        """Le verdict de l'exécution : le pire de ses granules.

        Un granule amputé suffit à amputer l'exécution. Rendre « complet »
        parce que la majorité l'est serait exactement le silence que ce
        compte rendu existe pour fermer.

        L'ordre de préséance est **ici et nulle part ailleurs** : c'est
        précisément pour éviter qu'un consommateur ait à le réimplémenter que
        ce champ est sérialisé.
        """
        if not self.granules:
            return Verdict.NOT_ASSESSED
        for pire in (Verdict.FAILED, Verdict.PARTIAL, Verdict.NOT_ASSESSED):
            if any(g.verdict is pire for g in self.granules):
                return pire
        return Verdict.COMPLETE

    @computed_field  # type: ignore[prop-decorator]
    @property
    def outputs(self) -> tuple[Path, ...]:
        """Tous les fichiers écrits — « où est ma donnée », en une clé."""
        return tuple(sortie for g in self.granules for sortie in g.outputs)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def dropped(self) -> tuple[str, ...]:
        """Tout ce qui manque, dédoublonné et trié — « que n'ai-je pas eu »."""
        return tuple(sorted({code for g in self.granules for code in g.dropped}))

    @computed_field  # type: ignore[prop-decorator]
    @property
    def excluded(self) -> tuple[Exclusion, ...]:
        """Tout ce qui a été écarté par une règle, dédoublonné et trié."""
        uniques = {e for g in self.granules for e in g.excluded}
        return tuple(sorted(uniques, key=lambda e: (e.name, e.rule)))

    @computed_field  # type: ignore[prop-decorator]
    @property
    def license(self) -> str | None:
        """La licence de réutilisation, remontée du lignage.

        Une donnée qui quitte le système sans ses conditions d'usage n'est pas
        exploitable ; l'enfouir sous `acquisition.retrieval` revenait à parier
        que le consommateur irait l'y chercher.
        """
        return self.acquisition.retrieval.license if self.acquisition.retrieval else None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def selection(self) -> dict[str, Any]:
        """La sélection retenue pour la demande, remontée du lignage.

        Sans elle, un compte rendu dit ce qu'on a obtenu sans dire par rapport
        à quoi.

        **Ni la demande verbatim, ni une résolution garantie** : chaque
        connecteur y inscrit ce qu'il choisit d'en dire. Météo-France y met le
        réseau et les tranches retenus ; STAC, les prises de vue retenues, en
        nombre au plus `max_items` ; ECMWF IFS, la demande, la requête
        effectivement envoyée et le réseau résolu (`run`).
        """
        return self.acquisition.retrieval.selection if self.acquisition.retrieval else {}

    @computed_field  # type: ignore[prop-decorator]
    @property
    def granule_count(self) -> int:
        return len(self.granules)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def complete_count(self) -> int:
        return sum(1 for g in self.granules if g.verdict is Verdict.COMPLETE)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def partial_count(self) -> int:
        return sum(1 for g in self.granules if g.verdict is Verdict.PARTIAL)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def failed_count(self) -> int:
        return sum(1 for g in self.granules if g.verdict is Verdict.FAILED)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def parameters_in(self) -> int:
        """Paramètres présents à l'entrée, tous granules confondus."""
        return sum(g.parameters_in for g in self.granules)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def fields_out(self) -> int:
        """Champs effectivement écrits, tous granules confondus."""
        return sum(g.fields_out for g in self.granules)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def plausibility_flag(self) -> QartodFlag:
        """Le plus grave des drapeaux de plausibilité ; `UNKNOWN` sans mesure.

        Une exécution sans aucune mesure n'est pas plausible par défaut : elle
        n'a pas été jugée, et le dit.
        """
        return worst_flag(
            [m.flag for g in self.granules for m in g.plausibility]
            + [m.flag for m in self.run_plausibility]
        )

    @computed_field  # type: ignore[prop-decorator]
    @property
    def plausibility_coverage(self) -> tuple[int, int]:
        """`(jugées, mesures)` : combien de mesures ont pu juger, sur combien.

        **Le drapeau seul ne suffit pas**, mesuré le 07/12/2026 : sur presque
        toute exécution réelle, un champ sans nom standard ou sans seuil rend
        `UNKNOWN`, qui l'emporte à juste titre sur `GOOD`. La couverture dit
        alors ce que le drapeau tait : douze champs jugés bons et trois non
        jugés ne sont pas quinze non jugés.
        """
        mesures = [m for g in self.granules for m in g.plausibility] + list(self.run_plausibility)
        return (sum(1 for m in mesures if m.flag is not QartodFlag.UNKNOWN), len(mesures))

    @computed_field  # type: ignore[prop-decorator]
    @property
    def conversion_outcome(self) -> EarlOutcome:
        """Le plus grave des résultats de preuve ; `untested` sans preuve."""
        return worst_outcome(a.outcome for g in self.granules for a in g.conversion)

    # --- Rendu lisible --------------------------------------------------------

    def summary(self) -> str:
        """Une ligne par granule, lisible à l'œil."""
        lignes = [
            f"{self.source} — {self.verdict} — {self.granule_count} granule(s), "
            f"{self.acquisition.bytes_downloaded / 1024 / 1024:.1f} Mio acquis",
            f"  plausibilité : {self.plausibility_flag.name} "
            f"({self.plausibility_coverage[0]} jugées sur {self.plausibility_coverage[1]}), "
            f"preuves de la chaîne : {self.conversion_outcome.value}",
        ]
        # Le journal sur la sortie d'erreur ne porte que le message, sans ses
        # champs : la cause n'est ailleurs qu'au compte rendu JSON.
        if self.acquisition.outcome != "success" and self.acquisition.message:
            lignes.append(f"  cause : {self.acquisition.message}")
        for pub in self.publication:
            lignes.append(
                f"  {pub.collection} : {pub.status}"
                + (
                    f", réseau {pub.forecast_reference_time:%Y-%m-%dT%H:%MZ}"
                    if pub.forecast_reference_time
                    else ""
                )
                + (f" — {pub.reason}" if pub.reason else "")
            )
        if self.expired:
            lignes.append(f"  {len(self.expired)} fichier(s) de réseaux antérieurs retiré(s)")
        lignes.extend(f"  nettoyage : {failure}" for failure in self.cleanup_failures)
        for g in self.granules:
            detail = f" dropped={', '.join(g.dropped)}" if g.dropped else ""
            if g.excluded:
                detail += f" excluded={', '.join(f'{e.name} ({e.rule})' for e in g.excluded)}"
            cause = f" [{g.error_type}]" if g.error_type else ""
            lignes.append(
                f"  {g.source.name} : {g.verdict}{cause}, "
                f"{g.parameters_in} en entrée -> {g.fields_out} en sortie"
                f"{detail}" + (f", contrat {g.contract}" if g.contract else "")
            )
        return "\n".join(lignes)


__all__ = [
    "ErrorType",
    "GranuleReport",
    "PipelineReport",
    "Publication",
    "PublicationStatus",
    "Verdict",
    "contract_fingerprint",
]
