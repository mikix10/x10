"""Vocabulaire de domaine partagé par les composants X10.

Les noms suivent **DCAT** et **PROV-O** plutôt qu'une invention maison. Ces
standards distinguent depuis longtemps ce que notre premier modèle confondait :
qui produit une information, qui la diffuse, qui la ré-expose, et d'où vient ce
qu'on a effectivement récupéré.

| Notion | Terme normalisé repris ici |
|---|---|
| producteur | `dcterms:creator` — `Dataset.producer` |
| diffuseur | `dcterms:publisher` — `Distribution.publisher` |
| accès concret, un par diffuseur | `dcat:Distribution` |
| lignage d'acquisition | `prov:Entity` / `Activity` / `Agent` — `Retrieval` |

Aucune sérialisation RDF n'est imposée : un export DCAT ou STAC reste possible
sans rien reprendre du modèle.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import datetime
from decimal import Decimal
from enum import IntEnum, StrEnum
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

#: Rôles d'un acteur. Vocabulaire fermé, délibérément : un champ libre se
#: dégrade en texte que personne ne peut plus agréger.
#:
#: Réunit les rôles de STAC et ceux d'INSPIRE, chacun conservant l'orthographe
#: de sa source — camelCase pour INSPIRE, dont la codelist est gouvernée au
#: niveau « Legal (EU) ». Voir `docs/vocabulaire.md` pour la correspondance.
#:
#: `producer` est notre terme canonique pour « a créé la ressource » ; il
#: s'exporte vers `originator` (INSPIRE) et `dcterms:creator` (DCAT). Ne pas
#: ajouter `originator` : deux termes pour un concept invitent l'incohérence.
AgentRole = Literal[
    # STAC
    "producer",
    "licensor",
    "harvester",
    # communs à STAC et INSPIRE
    "publisher",
    "processor",
    # INSPIRE — https://inspire.ec.europa.eu/metadata-codelist/ResponsiblePartyRole
    "distributor",
    "custodian",
    "owner",
    "user",
    "author",
    "resourceProvider",
    "pointOfContact",
    "principalInvestigator",
]

#: Restrictions d'accès public, codelist INSPIRE renvoyant aux alinéas de
#: l'article 13 de la directive.
#: https://inspire.ec.europa.eu/metadata-codelist/LimitationsOnPublicAccess
#:
#: **À ne pas confondre avec la licence.** INSPIRE sépare les conditions
#: d'usage — la licence — des motifs juridiques de restriction d'accès, et
#: DCAT fait de même avec `dcterms:license` et `dcterms:accessRights`.
AccessRights = Literal[
    "noLimitations",
    "INSPIRE_Directive_Article13_1a",
    "INSPIRE_Directive_Article13_1b",
    "INSPIRE_Directive_Article13_1c",
    "INSPIRE_Directive_Article13_1d",
    "INSPIRE_Directive_Article13_1e",
    "INSPIRE_Directive_Article13_1f",
    "INSPIRE_Directive_Article13_1g",
    "INSPIRE_Directive_Article13_1h",
]

#: La forme d'une sortie, au sens de l'attribut `cdm_data_type` d'ACDD 1.3 —
#: le « dataType » du modèle commun d'Unidata (THREDDS). **Une forme, pas un
#: domaine** : une image satellite de nuages est de la météo, et une `Image`.
#: Vocabulaire fermé aux deux formes que X10 produit ; ACDD en connaît
#: d'autres (`Point`, `Swath`, `Trajectory`…), qui entreront avec une source.
CdmDataType = Literal["Grid", "Image"]

#: Les quatre domaines physiques du périmètre.
PhysicalDomain = Literal["geo", "hydro", "oceano", "meteo"]


class Agent(BaseModel):
    """Acteur intervenant sur une donnée, et ce qu'il y fait.

    Un même organisme peut cumuler des rôles : ECMWF produit les sorties IFS
    *et* les diffuse, tout en en étant le concédant de licence.
    """

    model_config = ConfigDict(frozen=True)

    name: str = Field(min_length=1)
    roles: tuple[AgentRole, ...] = Field(min_length=1)
    url: str | None = None


#: Noms communs de bande de l'extension STAC `eo` v1.1.0 — vocabulaire **fermé**
#: : un nom de producteur (`B04`, `SR_B4`) y est refusé. Une bande sans nom
#: commun reste nommée dans la vue source, et sort ici sans nom de bande.
BandName = Literal[
    "coastal",
    "blue",
    "green",
    "red",
    "yellow",
    "pan",
    "rededge",
    "rededge071",
    "rededge075",
    "rededge078",
    "nir",
    "nir08",
    "nir09",
    "cirrus",
    "swir16",
    "swir22",
    "lwir",
    "lwir11",
    "lwir12",
]


class Variable(BaseModel):
    """Une grandeur d'un jeu, **dans le vocabulaire normalisé et lui seul**.

    C'est la vue que X10 engage : les noms viennent de CF, les unités de la
    forme canonique d'UDUNITS. Rien du producteur n'entre ici — ni nom court,
    ni `typeOfLevel` d'ecCodes, ni triplet GRIB. Ces termes-là vivent dans
    `SourceTerms`, et un test interdit leur présence ici.

    **La raison tient en une phrase** : un consommateur qui s'accroche à un
    nom de producteur hérite de notre couplage à ce producteur. La vue
    normalisée existe pour qu'il n'ait pas à le faire.

    `standard_name` peut valoir `None`, et c'est assumé. CF ne couvre pas
    tout — `grib2.WITHOUT_CF_NAME` recense ce qui lui échappe —, et la règle
    arrêtée est **retirer plutôt que renommer** : une grandeur sans nom
    standard se voit comme telle, au lieu de porter une supposition. Sans
    cette soupape, un seul code exotique rendrait un jeu entier inexposable.
    """

    model_config = ConfigDict(frozen=True)

    #: Nom standard CF. `None` quand CF ne couvre pas la grandeur.
    standard_name: str | None = None
    #: Unité sous la forme canonique d'UDUNITS — `m s-1`, pas `m s**-1`.
    units: str | None = None
    #: Traitement statistique, vocabulaire CF — `time: sum`, `time: maximum`.
    cell_methods: str | None = None
    #: Référence verticale par son **nom standard CF** — `height`,
    #: `air_pressure` —, et non par le `typeOfLevel` du producteur.
    level_reference: str | None = None
    levels: tuple[float, ...] = ()
    level_units: str | None = None
    #: Bande spectrale, par son **nom commun STAC** (`eo:common_name`) —
    #: `red`, `nir`, `swir16`. Vocabulaire fermé de l'extension `eo`, et non
    #: le nom du producteur (`B04`, `B4`, `SR_B4`), qui change d'un capteur à
    #: l'autre pour la même longueur d'onde. `None` hors imagerie.
    band: BandName | None = None
    #: Longueur d'onde centrale de la bande, en **micromètres** — l'unité de
    #: `eo:center_wavelength`. CF ne nomme pas de champ équivalent : il
    #: porte la longueur d'onde en coordonnée scalaire `radiation_wavelength`,
    #: en mètres.
    central_wavelength_um: float | None = Field(default=None, gt=0)
    #: Nombre de membres, quand la grandeur vient d'une prévision
    #: d'ensemble. `None` pour un déterministe — et c'est une distinction,
    #: pas une valeur manquante : un champ déterministe n'a pas un membre,
    #: il n'a pas d'axe de membres.
    #:
    #: Le nom vient de CF, qui appelle `realization` l'axe d'un ensemble.
    #: C'est un **compte** et non la liste des numéros : le catalogue
    #: répond à « ce jeu est-il un ensemble, et de quelle taille », pas à
    #: « quel est le quarante-deuxième membre », qui se lit dans la donnée.
    realizations: int | None = None


class SourceTerms(BaseModel):
    """Les termes tels que la chaîne de décodage les rend. **Aucune stabilité promise.**

    > Cette vue ne promet **rien, par construction, puisqu'elle suit sa
    > source**. Si le vocabulaire amont change, elle change — c'est son objet.
    > Qui l'interroge accepte ce régime en l'interrogeant.

    **Correction du 22/10/2026 : « les termes du producteur » était faux, et
    ses exemples étaient des contre-exemples.** Ni Météo-France ni l'OMM ne
    nomment `t2m` : la table 4.2 ne porte aucune colonne d'abréviation, le
    message GRIB déclare `2t`, et `t2m` est le `cfVarName` qu'ecCodes en
    dérive — identique sous les quatre centres essayés, donc **indépendant du
    producteur**. La vue suit donc le vocabulaire d'**ecCodes**, ce qui ne la
    rend pas moins utile mais désigne le bon responsable d'un changement.

    Elle existe pour l'usage expert : savoir demander « `t2m` d'AROME 0,025° »
    quand on connaît déjà la source. Elle n'est **pas encore exposée** par une
    interface d'interrogation ; les termes sont dérivés et rangés dès la
    première passe parce que décoder le corpus est l'étape coûteuse, et la
    refaire plus tard pour cela seul serait du gâchis.

    À ne pas confondre avec le contrat de sortie de `x10-connectors`, qui
    porte aussi l'identité GRIB : celui-là est une **trace** qui constate
    qu'une source a changé, celui-ci un **vocabulaire d'interrogation**.
    """

    model_config = ConfigDict(frozen=True)

    #: Nom de la variable tel que la chaîne de décodage la nomme — `t2m`,
    #: `u10`. C'est le `cfVarName` d'ecCodes, et c'est sous ce nom que la
    #: grandeur apparaît dans nos fichiers NetCDF.
    short_name: str = Field(min_length=1)
    #: Nom court que les tables résolvent — `2t`, `10u`. C'est l'idiome de
    #: qui interroge une archive GRIB, et il diffère du précédent 949 fois
    #: sur 6 566 paramètres. **Ni l'un ni l'autre n'est une abréviation du
    #: producteur** : l'OMM n'en publie aucune, et le nom court n'est pas
    #: dans le message — c'est une clé que la bibliothèque calcule, et
    #: qu'elle a déjà renommée (ECC-2128, septembre 2025).
    #:
    #: `None` quand les tables ne résolvent pas le paramètre : la sentinelle
    #: `unknown` d'ecCodes n'est pas un nom, et la publier en serait un faux.
    grib_short_name: str | None = None
    #: Type de niveau dans le vocabulaire d'ecCodes — `heightAboveGround`.
    level_type: str | None = None
    #: Identité du champ chez le producteur, reprise telle quelle.
    grib: dict[str, str] = Field(default_factory=dict)


class InventorySource(BaseModel):
    """Sous quoi un inventaire a été dérivé. **Datée, et c'est le point.**

    À ne pas confondre avec `Retrieval`, qui dit d'où vient la **donnée**.
    Celle-ci dit d'où vient notre **lecture** de la donnée.

    Un inventaire dérivé de fichiers vaut pour une version d'outillage, une
    version de tables déclarée par le producteur, et un état du jeu à une
    date. Les standards bougent — l'OMM a réécrit quatre entrées en place en
    mai 2025, sans mécanisme de dépréciation — et les producteurs ne les
    suivent pas au même rythme : notre ecCodes connaît les tables jusqu'à la
    37 quand AROME en déclare 15.

    Sans ces quatre champs, une divergence future serait **inattribuable** :
    impossible de dire si le producteur a bougé ou si notre outillage a
    changé.
    """

    model_config = ConfigDict(frozen=True)

    derived_at: datetime
    #: La chaîne qui a lu — `"eccodes 2.49.0"`.
    toolchain: str = Field(min_length=1)
    #: Version de tables maîtresses **déclarée par le producteur**.
    tables_version: int | None = None
    #: Empreintes des granules dérivés, pour pouvoir rejouer à l'identique.
    granules: tuple[str, ...] = ()


#: `AUTORITÉ:CODE` — `EPSG:32635`, `OGC:CRS84`.
_CRS = re.compile(r"^[A-Za-z][A-Za-z0-9_-]*:[A-Za-z0-9._-]+$")


class SpatialExtent(BaseModel):
    """Où porte une information : une emprise, et le référentiel natif.

    **Deux des trois écarts INSPIRE que `docs/vocabulaire.md` nommait** —
    emprise géographique et référentiel de coordonnées — se comblent ici.

    L'emprise est en **WGS84, degrés**, dans l'ordre de STAC et de GeoJSON :
    ouest, sud, est, nord. Un ouest supérieur à l'est désigne une emprise qui
    **traverse l'antiméridien**, comme le permet STAC ; ce n'est pas une
    erreur de saisie, et la refuser rendrait inexprimable un jeu du
    Pacifique.

    `crs` dit le référentiel **natif** des données — `EPSG:32635` pour une
    tuile Sentinel-2 en UTM 35N —, distinct de celui de l'emprise. C'est
    `proj:code` chez STAC, *reference system* chez ISO 19115.
    """

    model_config = ConfigDict(frozen=True)

    bbox: tuple[float, float, float, float]
    #: Référentiel natif, sous la forme `AUTORITÉ:CODE`. `None` quand il varie
    #: d'un granule à l'autre — les tuiles Sentinel-2 changent de fuseau UTM.
    crs: str | None = None

    @model_validator(mode="after")
    def _emprise_valide(self) -> SpatialExtent:
        ouest, sud, est, nord = self.bbox
        if not (-180.0 <= ouest <= 180.0 and -180.0 <= est <= 180.0):
            raise ValueError(f"Longitudes outside [-180, 180]: {self.bbox}.")
        if ouest > est and (ouest == 180.0 or est == -180.0):
            raise ValueError(
                f"An extent starting or ending at the antimeridian is written without "
                f"crossing it (-180 rather than 180 as west): {self.bbox}."
            )
        if not (-90.0 <= sud <= nord <= 90.0):
            raise ValueError(f"Latitudes outside [-90, 90] or south above north: {self.bbox}.")
        if self.crs is not None and not _CRS.match(self.crs):
            raise ValueError(f"A CRS is written AUTHORITY:CODE, got {self.crs!r}.")
        return self

    def crosses_antimeridian(self) -> bool:
        """L'emprise passe-t-elle le 180e méridien ?"""
        return self.bbox[0] > self.bbox[2]

    def intersects(self, other: SpatialExtent) -> bool:
        """Les deux emprises se recouvrent-elles, bords compris ?"""

        def intervalles(e: SpatialExtent) -> list[tuple[float, float]]:
            ouest, _, est, _ = e.bbox
            return [(ouest, 180.0), (-180.0, est)] if e.crosses_antimeridian() else [(ouest, est)]

        en_latitude = self.bbox[1] <= other.bbox[3] and other.bbox[1] <= self.bbox[3]
        # +180 et -180 sont le même méridien : on compare aussi l'autre emprise
        # décalée d'un tour, sans quoi deux emprises qui s'y touchent seraient
        # disjointes alors que la docstring dit « bords compris ».
        en_longitude = any(
            a0 <= b1 + tour and b0 + tour <= a1
            for a0, a1 in intervalles(self)
            for b0, b1 in intervalles(other)
            for tour in (-360.0, 0.0, 360.0)
        )
        return en_latitude and en_longitude


def canonical_platform(name: str) -> str:
    """Ramène un nom de satellite ou de constellation à la forme STAC recommandée.

    Minuscules, tirets : `Sentinel 2` → `sentinel-2`, `Sentinel-2A` →
    `sentinel-2a`, `LANDSAT_7` → `landsat-7`. Mesuré le 30/11/2026, trois
    hôtes écrivent le même satellite de trois façons (X10-DIV-0024) ; une
    facette qui compare par égalité en perdait un sur deux.

    **Fermer la classe à l'entrée** plutôt que comparer sans casse à chaque
    usage : une comparaison oubliée une fois suffit à perdre un hôte.
    """
    forme = "-".join(name.strip().lower().replace("_", " ").replace("-", " ").split())
    if not forme:
        raise ValueError("An empty platform name cannot be normalised.")
    return forme


#: Un nom de plateforme, normalisé **par son type** : toute valeur qui entre
#: dans un modèle par validation passe par `canonical_platform`. Une chaîne
#: n'est jamais itérée caractère par caractère, et une valeur non textuelle
#: lève une `ValidationError` comme n'importe quel champ.
PlatformName = Annotated[str, AfterValidator(canonical_platform)]

#: Niveaux de traitement admis. Ceux des agences — CEOS, NASA, ESA les
#: emploient tous — sans le suffixe de produit : `L2A` est un niveau 2
#: Sentinel-2, `L2` en est la famille.
ProcessingLevel = Literal["L0", "L1", "L1A", "L1B", "L1C", "L2", "L2A", "L3", "L4"]


class Acquisition(BaseModel):
    """Qui a observé, avec quoi, et jusqu'à quel niveau de traitement.

    STAC `constellation`, `platform`, `instruments` et `processing:level` ;
    ISO 19115-2 `MI_AcquisitionInformation`. **Les noms sont normalisés à la
    validation** par `canonical_platform` : un nom tel que l'hôte l'écrit
    n'entre pas par `Acquisition(...)` ni par `model_validate`. Pydantic
    laisse deux portes ouvertes, `model_construct` et `model_copy(update=...)`,
    qui contournent toute validation — aucun code de X10 ne les emprunte.

    Le jeu de niveaux est **fermé** alors que `processing:level` est libre en
    STAC : un niveau inconnu est refusé plutôt que deviné (C3), et s'ajoute
    quand une source réelle l'emploie.

    La **version** de traitement — la *processing baseline* de Sentinel-2 —
    n'est pas ici : elle varie d'une prise de vue à l'autre au sein d'un même
    jeu, et relève donc du lignage de ce qui a été rapporté, pas du jeu.
    """

    model_config = ConfigDict(frozen=True)

    constellation: PlatformName | None = None
    platforms: tuple[PlatformName, ...] = ()
    instruments: tuple[PlatformName, ...] = ()
    processing_level: ProcessingLevel | None = None

    @model_validator(mode="after")
    def _sans_doublon(self) -> Acquisition:
        """Deux graphies d'un même satellite deviennent un doublon une fois
        normalisées : c'est une erreur de saisie, pas deux satellites."""
        for nom, valeurs in (("platforms", self.platforms), ("instruments", self.instruments)):
            if len(set(valeurs)) != len(valeurs):
                raise ValueError(f"Duplicate names in {nom} once normalised: {valeurs}.")
        return self


class Dataset(BaseModel):
    """Information logique, indépendante de tout moyen d'accès.

    « Température à 2 m, IFS 0.25° » existe qu'on la télécharge ou non. Les
    moyens de l'obtenir sont des `Distribution`.
    """

    model_config = ConfigDict(frozen=True)

    identifier: str = Field(min_length=1)
    title: str = Field(min_length=1)
    #: `dcterms:creator` — qui a créé la ressource. `originator` sous INSPIRE.
    producer: Agent
    #: `dcterms:publisher` — qui l'a publiée. DCAT porte cette propriété sur la
    #: ressource, donc ici et non sur la distribution. Souvent le producteur.
    publisher: Agent | None = None
    domain: PhysicalDomain
    #: L'inventaire **normalisé**, celui qu'on expose.
    variables: tuple[Variable, ...] = ()
    #: Les mêmes grandeurs dans les termes du producteur, dans l'ordre de
    #: `variables`. Vide tant que la vue source n'est pas dérivée.
    source_terms: tuple[SourceTerms, ...] = ()
    #: Échéance maximale servie, en heures. **Capacité du jeu**, statique —
    #: à ne pas confondre avec la présence d'un réseau donné, que dit
    #: l'historique d'exécution et non le catalogue.
    max_step_hours: int | None = Field(default=None, ge=0)
    #: Sous quoi l'inventaire a été dérivé. `None` quand il est saisi à la main.
    inventory_source: InventorySource | None = None
    #: Où porte le jeu. `None` pour une couverture que le catalogue ne
    #: décrit pas encore — l'absence se voit, elle ne vaut pas « partout ».
    spatial_extent: SpatialExtent | None = None
    #: Plateforme, instruments et niveau, pour une observation. `None` pour
    #: une prévision numérique, qui n'a ni satellite ni instrument.
    acquisition: Acquisition | None = None


class Distribution(BaseModel):
    """Accès concret à un `Dataset`, chez un diffuseur donné.

    **Une distribution par origine**, et non une distribution à plusieurs URL :
    chacune porte sa priorité et sa licence, ce sur quoi s'appuie la politique
    de résolution. Des miroirs du même fichier restent des distributions
    distinctes.

    La licence figure ici et pas seulement sur le `Dataset` : un ré-exposant
    peut ajouter ses propres conditions à celles du producteur.
    """

    model_config = ConfigDict(frozen=True)

    dataset: str = Field(min_length=1)
    origin: str = Field(min_length=1)
    #: **Extension X10.** DCAT ne porte aucun agent sur une `Distribution` —
    #: `dcterms:publisher` appartient à la ressource. Or une distribution par
    #: origine n'a de sens que si l'on sait qui la sert. Les rôles de l'agent
    #: portent la précision : `distributor` pour un miroir, `resourceProvider`
    #: pour un fournisseur, `publisher` quand c'est l'éditeur lui-même.
    provider: Agent
    #: `dcat:accessURL`
    access_url: str = Field(min_length=1)
    #: `dcat:mediaType`
    media_type: str = Field(min_length=1)
    #: `dcterms:license` — les conditions d'usage.
    license: str = Field(min_length=1)
    #: `dcterms:accessRights` — les restrictions juridiques d'accès, distinctes
    #: de la licence. Sans objet pour de l'open data, essentiel dès qu'une
    #: source est à diffusion restreinte.
    access_rights: AccessRights = "noLimitations"
    #: Plus la valeur est basse, plus l'origine est préférée.
    priority: int = Field(default=100, ge=0)


class Rights(BaseModel):
    """Ce qu'une licence oblige à conserver, et qui doit voyager avec la donnée.

    **Les champs ne sont pas une conception, ce sont des clauses mesurées.**
    CC BY 4.0 §3(a)(1) impose de conserver, *si le concédant les fournit*,
    l'identification du créateur, un avis de droit d'auteur, un avis de
    licence, une exclusion de garantie et une URI vers le matériel ; la
    Licence Ouverte 2.0 impose la source, « a minima le nom du concédant ».
    **Un champ vide dit que le concédant ne fournit pas la mention**, et non
    que nous l'avons omise — c'est la gradation que le dépôt applique déjà à
    `standard_name`.

    **Deux notions voisines, deux champs.** `license_id` *identifie* la
    licence, `license_url` *localise* son texte. SPDX donne le premier de
    façon fiable ; il ne donne pas nécessairement le second sous la forme
    que le concédant veut voir citée — mesuré le 24/11/2026, son `seeAlso`
    pour `etalab-2.0` désigne un miroir et non le site du concédant.
    """

    model_config = ConfigDict(frozen=True)

    #: Qui a **produit** la donnée — `dcterms:creator`, `creator_name` d'ACDD.
    #: CC BY §3(a)(1)(A)(i) oblige à conserver l'identification du créateur.
    #: **À ne pas confondre avec le concédant** : sur Sentinel-2 ou le relief,
    #: ce ne sont pas le même organisme, et l'écrire à la place du concédant
    #: ferait créditer l'Union européenne comme productrice d'une image.
    #:
    #: **`None` n'existe qu'à la relecture** d'un journal écrit avant le
    #: 07/12/2026, quand le champ n'existait pas : il est rendu absent, jamais
    #: deviné depuis le concédant. À l'écriture, le rédacteur NetCDF refuse
    #: des droits sans producteur.
    producer: Agent | None = None
    #: Qui accorde la licence : le **concédant**, jamais le rediffuseur. Sur
    #: une source republiée, ce ne sont pas le même organisme, et c'est le
    #: premier qui détient ou gère les droits.
    licensor: Agent
    #: Identifiant SPDX — `CC-BY-4.0`, `etalab-2.0`.
    license_id: str = Field(min_length=1)
    #: URI du texte de la licence, telle que le concédant la cite.
    license_url: str | None = None
    #: La phrase d'attribution que le concédant **impose**, mot pour mot.
    #: Vide quand il n'en impose aucune.
    attribution: str | None = None
    #: L'avis de droit d'auteur fourni par le concédant, mot pour mot.
    copyright_notice: str | None = None
    #: L'exclusion de garantie fournie par le concédant, mot pour mot.
    disclaimer: str | None = None
    #: Les instruments qui **s'ajoutent** à la licence. L'ECMWF en impose un,
    #: et le taire reviendrait à annoncer une licence plus permissive que la
    #: sienne.
    additional_terms: tuple[str, ...] = ()


class Retrieval(BaseModel):
    """Lignage d'une acquisition, structuré comme PROV-O.

    Répond à « d'où vient ce fichier » : les artefacts produits (`prov:Entity`),
    quand (`prov:Activity`), depuis quelle distribution (`prov:used`), et par
    quel agent (`prov:wasAssociatedWith`).

    `origin` porte l'origine **effectivement retenue**, qui peut différer de
    celle demandée si une bascule a eu lieu.

    Le lignage de transformation — `prov:wasDerivedFrom` — n'est pas modélisé :
    rien n'est encore transformé, et le concevoir sans dérivation à décrire
    serait spéculatif.
    """

    model_config = ConfigDict(frozen=True)

    artefacts: tuple[Path, ...] = ()
    retrieved_at: datetime
    dataset: str = Field(min_length=1)
    origin: str = Field(min_length=1)
    selection: dict[str, Any] = Field(default_factory=dict)
    #: Agent responsable, avec sa version : `x10-connectors 0.1.0`.
    agent: str = Field(min_length=1)
    license: str | None = None
    #: Ce que la licence oblige à conserver. `None` quand l'origine n'a pas
    #: été instruite — l'absence doit se voir, et non se combler.
    rights: Rights | None = None
    #: Date de dernière écriture **déclarée par l'origine** pour ce qui a été
    #: rapporté — la plus récente quand l'acquisition porte sur plusieurs
    #: objets. La Licence Ouverte 2.0 exige une date de dernière mise à jour ;
    #: celle-ci est la meilleure dont nous disposions sans requête de plus,
    #: et son nom dit qu'elle vient du stockage et non du producteur.
    origin_last_modified: datetime | None = None
    #: La forme de la donnée, déclarée par le connecteur : une grille de
    #: modèle (`Grid`) ou une image (`Image`). `None` quand l'appelant ne la
    #: connaît pas — la sortie ne la porte alors pas, et ce qui en dépend la
    #: refuse.
    cdm_data_type: CdmDataType | None = None


class GeoPoint(BaseModel):
    """Position géographique en WGS84."""

    model_config = ConfigDict(frozen=True)

    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)
    elevation_m: float | None = None


class Provenance(BaseModel):
    """Attribution légère portée par une **valeur** de donnée.

    À ne pas confondre avec `Retrieval`, qui décrit l'acquisition d'un
    **artefact**. Les deux répondent à des questions différentes : « à qui cette
    valeur est-elle attribuée » et « comment ce fichier est-il arrivé ». Un
    `Retrieval` peut produire la `Provenance` des valeurs qui en dérivent.
    """

    model_config = ConfigDict(frozen=True)

    source_name: str = Field(min_length=1)
    source_url: str | None = None
    retrieval_time: datetime | None = None
    license: str | None = None


class Observation(BaseModel):
    """Mesure ponctuelle d'une variable, horodatée et localisée.

    Réservé aux séries ponctuelles (stations, bouées). Les champs maillés
    (GRIB/NetCDF) restent dans des tableaux ; voir AGENTS.md.
    """

    model_config = ConfigDict(frozen=True)

    variable: str = Field(min_length=1)
    value: Decimal
    unit: str = Field(min_length=1)
    timestamp: datetime
    location: GeoPoint
    provenance: Provenance | None = None


# --- Plausibilité et preuves de la chaîne ---------------------------------------
#
# **Deux sujets, deux vocabulaires, et aucun terme ajouté à l'un ni à l'autre.**
# Une **valeur** produite se juge en drapeaux QARTOD, vocabulaire de
# l'océanographie opérationnelle, qui connaît l'état « suspect » qu'EARL n'a
# pas : une borne empirique dépassée ne rend pas une valeur fausse. Une
# **affirmation de la chaîne** — une unité réécrite, un fichier écrit — se juge
# en résultats EARL. Mêler les deux ferait lire « donnée plausible » comme
# « logiciel correct ». Correspondances : `docs/vocabulaire.md`.


class QartodFlag(IntEnum):
    """Drapeau primaire QARTOD, valeurs et codes repris tels quels.

    Source : `ioos_qc.qartod.QartodFlags`, et le schéma de drapeaux de l'UNESCO
    (*Ocean Data Standards*, vol. 3). L'ordre numérique n'est **pas** l'ordre
    de gravité : `MISSING` vaut 9. Voir `QARTOD_SEVERITY`.
    """

    GOOD = 1
    UNKNOWN = 2
    SUSPECT = 3
    FAIL = 4
    MISSING = 9


#: Du moins grave au plus grave. `UNKNOWN` passe **devant** `GOOD` : ne pas
#: avoir pu juger n'est pas une bonne nouvelle, et un agrégat qui mêle
#: `GOOD` et `UNKNOWN` doit rendre `UNKNOWN`. `MISSING` reste sous `SUSPECT` :
#: l'absence se dit déjà ailleurs, dans le compte des champs perdus.
QARTOD_SEVERITY: tuple[QartodFlag, ...] = (
    QartodFlag.GOOD,
    QartodFlag.MISSING,
    QartodFlag.UNKNOWN,
    QartodFlag.SUSPECT,
    QartodFlag.FAIL,
)


def worst_flag(flags: Iterable[QartodFlag]) -> QartodFlag:
    """Le plus grave d'un ensemble de drapeaux ; `UNKNOWN` s'il est vide."""
    rangs = [QARTOD_SEVERITY.index(f) for f in flags]
    return QARTOD_SEVERITY[max(rangs)] if rangs else QartodFlag.UNKNOWN


class EarlOutcome(StrEnum):
    """Résultat d'une assertion, `earl:OutcomeValue` d'EARL 1.0.

    W3C Working Group Note du 02/02/2017. Les cinq valeurs, sans ajout.
    """

    PASSED = "passed"
    FAILED = "failed"
    CANT_TELL = "cantTell"
    INAPPLICABLE = "inapplicable"
    UNTESTED = "untested"


#: Du moins grave au plus grave. `untested` et `cantTell` passent devant
#: `passed` : n'avoir rien établi n'est pas un succès.
EARL_SEVERITY: tuple[EarlOutcome, ...] = (
    EarlOutcome.INAPPLICABLE,
    EarlOutcome.PASSED,
    EarlOutcome.UNTESTED,
    EarlOutcome.CANT_TELL,
    EarlOutcome.FAILED,
)


def worst_outcome(outcomes: Iterable[EarlOutcome]) -> EarlOutcome:
    """Le plus grave d'un ensemble de résultats ; `untested` s'il est vide."""
    rangs = [EARL_SEVERITY.index(o) for o in outcomes]
    return EARL_SEVERITY[max(rangs)] if rangs else EarlOutcome.UNTESTED


#: Familles de preuves. Les noms sont **les nôtres**, faute de référentiel qui
#: numérote des familles de plausibilité ; chacune déclare son rattachement
#: le plus proche dans `docs/vocabulaire.md` — ISO 19157 pour les cinq
#: premières, EARL pour la dernière.
PlausibilityFamily = Literal[
    "domain_consistency",  # ISO 19157 DQ_DomainConsistency
    "internal_consistency",  # OMM « internal consistency »
    "continuity",
    "field_statistic",  # ISO 19157 DQ_QuantitativeAttributeAccuracy
    "external_comparison",  # ISO 19157 DQ_QuantitativeAttributeAccuracy
    "conversion",  # affirmation de la chaîne : EARL
]

#: D'où vient une borne. Terme **inventé**, et il ne décide pas du drapeau :
#: c'est la plage où la borne est rangée qui le décide, comme dans QARTOD.
#: Seule une borne `physical` **peut** aller dans `fail_span` ; toute borne
#: peut aller dans `suspect_span`, y compris `physical` quand le producteur
#: publie lui-même des valeurs hors domaine — une réflectance négative issue
#: de la correction atmosphérique. Il dit seulement pourquoi elle est là.
ThresholdBasis = Literal["physical", "specified", "empirical"]


class Span(BaseModel):
    """Une plage de valeurs admises, et la raison opposable de ses bornes.

    Le mot est celui de QARTOD (`fail_span`, `suspect_span`). Une borne
    absente n'est pas contrôlée de ce côté.
    """

    model_config = ConfigDict(frozen=True)

    lower: Decimal | None = None
    upper: Decimal | None = None
    basis: ThresholdBasis
    #: Référence opposable, ou mesure datée. **Jamais vide** : une borne sans
    #: source est une opinion.
    source: str = Field(min_length=1)
    #: Marge ajoutée de chaque côté, dans l'unité du seuil. **La borne reste
    #: exacte ; la tolérance dit ce que le codage du producteur ajoute.** Un
    #: empaquetage GRIB décale une fraction de quelques millièmes : sans
    #: marge, une borne physique juste crierait sur chaque point, et un
    #: contrôle qui crie toujours est un contrôle qu'on désactive. La source
    #: dit d'où vient la marge.
    tolerance: Decimal = Field(default=Decimal(0), ge=0)

    @model_validator(mode="after")
    def _bornes_ordonnees(self) -> Span:
        if self.lower is None and self.upper is None:
            raise ValueError("A span needs at least one bound.")
        if self.lower is not None and self.upper is not None and self.lower > self.upper:
            raise ValueError(f"Lower bound {self.lower} above upper bound {self.upper}.")
        return self


class DomainThreshold(BaseModel):
    """Les plages admises pour une grandeur CF, dans une unité UDUNITS.

    **Fourni par l'application, jamais par le paquet** : le mécanisme vit dans
    `x10-connectors`, les valeurs dans une table de données.
    """

    model_config = ConfigDict(frozen=True)

    standard_name: str = Field(min_length=1)
    units: str = Field(min_length=1)
    #: Hors de cette plage, la valeur est fausse : drapeau `FAIL`.
    fail_span: Span | None = None
    #: Hors de cette plage, la valeur est suspecte : drapeau `SUSPECT`.
    suspect_span: Span | None = None
    #: Restreint la borne aux champs dont la coordonnée `height` ne dépasse
    #: pas cette hauteur, en mètres. Un record de température **sous abri**
    #: ne s'applique pas à 500 hPa.
    max_height_m: float | None = None

    @model_validator(mode="after")
    def _au_moins_une_plage(self) -> DomainThreshold:
        if self.fail_span is None and self.suspect_span is None:
            raise ValueError(f"{self.standard_name}: a threshold needs a fail or suspect span.")
        if self.fail_span is not None and self.fail_span.basis != "physical":
            raise ValueError(
                f"{self.standard_name}: a fail span must rest on a physical basis; "
                "a specified or empirical bound only makes a value suspect."
            )
        return self


class InternalRelation(BaseModel):
    """Une relation entre deux grandeurs d'un même jeu : `lhs ≤ rhs + tolérance`.

    Le point de rosée ne dépasse pas la température de l'air. Au-delà de
    `suspect_tolerance` le point est suspect, au-delà de `fail_tolerance` il
    est faux — toutes deux dans `units`.
    """

    model_config = ConfigDict(frozen=True)

    identifier: str = Field(min_length=1)
    lhs: str = Field(min_length=1)
    rhs: str = Field(min_length=1)
    units: str = Field(min_length=1)
    suspect_tolerance: Decimal = Decimal(0)
    fail_tolerance: Decimal | None = None
    source: str = Field(min_length=1)

    @model_validator(mode="after")
    def _faux_au_dela_du_suspect(self) -> InternalRelation:
        if self.fail_tolerance is not None and self.fail_tolerance < self.suspect_tolerance:
            raise ValueError(
                f"{self.identifier}: the fail tolerance cannot be below the suspect tolerance."
            )
        return self


class ExternalComparison(BaseModel):
    """Ce qu'on tolère entre deux sources d'une même grandeur — P5.

    Deux modèles ne s'accordent jamais point à point : un écart au-delà de
    `tolerance` rend le point suspect, et la mesure n'est `SUSPECT` que si la
    part de tels points dépasse `share`. **Jamais `FAIL`** : un désaccord entre
    deux sources ne dit pas laquelle se trompe.
    """

    model_config = ConfigDict(frozen=True)

    standard_name: str = Field(min_length=1)
    units: str = Field(min_length=1)
    tolerance: Decimal = Field(gt=0)
    share: Decimal = Field(ge=0, le=1)
    source: str = Field(min_length=1)


class PlausibilityTable(BaseModel):
    """Ce qu'une application déclare plausible. Se lit depuis un fichier JSON."""

    model_config = ConfigDict(frozen=True)

    #: Version de la table, à citer dans le compte rendu.
    revision: str = Field(min_length=1)
    thresholds: tuple[DomainThreshold, ...] = ()
    relations: tuple[InternalRelation, ...] = ()
    comparisons: tuple[ExternalComparison, ...] = ()

    @model_validator(mode="after")
    def _un_seuil_par_grandeur_et_hauteur(self) -> PlausibilityTable:
        cles = [(t.standard_name, t.max_height_m) for t in self.thresholds]
        doublons = {c for c in cles if cles.count(c) > 1}
        if doublons:
            raise ValueError(f"Duplicate thresholds: {sorted(map(str, doublons))}.")
        return self


class QualityMeasurement(BaseModel):
    """Le résultat d'un contrôle de plausibilité sur une variable produite.

    `dqv:QualityMeasurement` : `computed_on` est `dqv:computedOn`, `value`
    est `dqv:value`. Le drapeau est le plus grave des points examinés.
    """

    model_config = ConfigDict(frozen=True)

    #: Identifiant du critère, par exemple `domain:air_temperature`.
    criterion: str = Field(min_length=1)
    family: PlausibilityFamily
    #: L'empreinte SHA-256 de la sortie, pas son chemin : seule l'empreinte
    #: franchit une frontière. Vide quand rien n'a été écrit.
    computed_on: str = ""
    variable: str = Field(min_length=1)
    flag: QartodFlag
    #: Points examinés, et combien relèvent de chaque drapeau non nominal.
    points: int = Field(default=0, ge=0)
    suspect_points: int = Field(default=0, ge=0)
    fail_points: int = Field(default=0, ge=0)
    missing_points: int = Field(default=0, ge=0)
    #: La part de points `FAIL` ou `SUSPECT` — la valeur mesurée.
    value: Decimal | None = None
    #: La source de la borne appliquée, recopiée de la table.
    threshold_source: str | None = None
    #: Pourquoi ce drapeau, en clair. Obligatoire pour `UNKNOWN`.
    reason: str = ""

    @model_validator(mode="after")
    def _un_inconnu_dit_pourquoi(self) -> QualityMeasurement:
        if self.flag is QartodFlag.UNKNOWN and not self.reason:
            raise ValueError(f"{self.criterion}: an UNKNOWN flag must say why.")
        return self


class ConversionAssertion(BaseModel):
    """Une affirmation de la chaîne, vérifiée sur une exécution : `earl:Assertion`.

    Le sujet n'est pas la donnée mais ce que la chaîne en a fait — une unité
    réécrite, un fichier écrit puis relu.
    """

    model_config = ConfigDict(frozen=True)

    criterion: str = Field(min_length=1)
    #: `earl:subject` : l'empreinte de la sortie, vide si rien n'a été écrit.
    subject: str = ""
    variable: str = Field(min_length=1)
    outcome: EarlOutcome
    #: `earl:mode` : toujours `automatic` ici, la chaîne se vérifie seule.
    mode: Literal["automatic"] = "automatic"
    detail: str = ""


# --- Pertes et retraits ----------------------------------------------------------
#
# **Deux notions, deux noms.** Une **perte** est ce que la sortie ne permet plus
# de reconstituer : elle est subie, nommée dans `dropped`, et dégrade le
# verdict. Un **retrait** est une décision de X10 : il est nommé avec sa règle,
# et ne le dégrade pas. Le mot `withdrawn` n'est pas employé, il désigne déjà
# un constat révisé dans les sondes. Correspondances : `docs/vocabulaire.md`.


class ExclusionRule(StrEnum):
    """Pourquoi X10 écarte ce qu'une entrée portait. Vocabulaire **fermé**.

    Chaque règle dit ce qu'un consommateur peut encore faire : les trois
    premières écartent ce qui se **reconstitue** depuis la sortie ; les deux
    dernières, ce que X10 ne sert pas.
    """

    #: Une grandeur dérivée de composantes servies dans le même contexte :
    #: direction et force du vent, recalculées de u et v.
    DERIVED_FROM_COMPONENTS = "derived_from_components"
    #: Une statistique de scène que la grandeur servie permet de recalculer.
    RECOMPUTABLE_STATISTIC = "recomputable_statistic"
    #: Une emprise ou un centre d'image que la grille servie permet de
    #: recalculer.
    RECOMPUTABLE_FROM_GRID = "recomputable_from_grid"
    #: Hors des grandeurs servies : coefficient d'étalonnage, télémétrie
    #: d'instrument, trace de traitement du producteur. Le verdict juge les
    #: grandeurs servies, pas le fichier source entier.
    OUTSIDE_SERVED_QUANTITIES = "outside_served_quantities"
    #: Un nom standard absent du tableau CF, retiré plutôt que recopié ; le nom
    #: du producteur reste lisible à côté (X10-DIV-0028).
    NOT_IN_CF_STANDARD_NAME_TABLE = "not_in_cf_standard_name_table"


class Exclusion(BaseModel):
    """Ce que X10 a écarté d'une entrée, et par quelle règle."""

    model_config = ConfigDict(frozen=True)

    #: Ce qui est écarté, dans le vocabulaire de l'entrée : identifiant GRIB,
    #: nom de variable, ou `variable:attribut`.
    name: str = Field(min_length=1)
    rule: ExclusionRule


__all__ = [
    "EARL_SEVERITY",
    "QARTOD_SEVERITY",
    "AccessRights",
    "Acquisition",
    "Agent",
    "AgentRole",
    "BandName",
    "CdmDataType",
    "ConversionAssertion",
    "Dataset",
    "Distribution",
    "DomainThreshold",
    "EarlOutcome",
    "Exclusion",
    "ExclusionRule",
    "ExternalComparison",
    "GeoPoint",
    "InternalRelation",
    "InventorySource",
    "Observation",
    "PhysicalDomain",
    "PlatformName",
    "PlausibilityFamily",
    "PlausibilityTable",
    "ProcessingLevel",
    "Provenance",
    "QartodFlag",
    "QualityMeasurement",
    "Retrieval",
    "Rights",
    "SourceTerms",
    "Span",
    "SpatialExtent",
    "ThresholdBasis",
    "Variable",
    "canonical_platform",
    "worst_flag",
    "worst_outcome",
]
