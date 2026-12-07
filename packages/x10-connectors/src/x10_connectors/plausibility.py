"""Plausibilité des valeurs produites, et preuves de ce que la chaîne en a fait.

**Le paquet fournit le mécanisme, l'application fournit les valeurs.** Les
bornes et les relations arrivent dans une `PlausibilityTable` ; ce module ne
porte aucun seuil.

Deux sujets, deux vocabulaires (voir `x10_models`) :

| Contrôle | Sujet | Rend |
|---|---|---|
| `domain_consistency` — P1 | chaque valeur d'une grandeur CF | mesure, drapeau QARTOD |
| `internal_consistency` — P2 | une relation entre deux grandeurs | mesure, drapeau QARTOD |
| `unit_identity` — P6 | l'unité réécrite par la chaîne | `ConversionAssertion`, résultat EARL |
| `write_roundtrip` — P6 | le fichier écrit, relu | `ConversionAssertion`, résultat EARL |

**Rien n'est jamais rendu `GOOD` ou `passed` faute de pouvoir juger.** Une
grandeur sans nom standard, sans seuil, ou dont l'unité ne se rapproche pas
de celle du seuil rend `UNKNOWN` en disant pourquoi ; une preuve impossible
rend `cantTell` ou `untested`.

**Un contrôle signale, il ne lève pas** : la sortie peut porter l'écart, donc
on le porte. Refuser ou annoter une donnée suspecte est la politique de
l'intégrateur.

Le rapprochement d'unités passe par `cf-units` — la liaison à UDUNITS-2,
grammaire que CF impose — derrière l'extra `quality`. Sans lui, une unité
doit être identique à celle du seuil, et la preuve d'identité d'unité rend
`untested`.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING

from x10_models import (
    ConversionAssertion,
    DomainThreshold,
    EarlOutcome,
    InternalRelation,
    PlausibilityFamily,
    PlausibilityTable,
    QartodFlag,
    QualityMeasurement,
    Span,
)

from .netcdf_cf import BOUNDS_SUFFIX, CRS_VARIABLE

if TYPE_CHECKING:
    import numpy as np
    import xarray as xr

#: Les quatre critères de ce module, cités tels quels dans les comptes rendus.
DOMAIN = "domain"
INTERNAL = "internal"
UNIT_IDENTITY = "conversion:unit-identity"
WRITE_ROUNDTRIP = "conversion:write-roundtrip"


def load_table(path: Path) -> PlausibilityTable:
    """Lit une table de plausibilité JSON."""
    return PlausibilityTable.model_validate(json.loads(path.read_text(encoding="utf-8")))


# --- Unités --------------------------------------------------------------------


def _cf_units() -> ModuleType | None:
    import importlib

    try:
        return importlib.import_module("cf_units")
    except ImportError:
        return None


def _factor(origin: str, target: str) -> tuple[float, float] | None:
    """`(échelle, décalage)` pour passer d'`origin` à `target`, ou `None`.

    `None` quand les unités ne se rapprochent pas, ou que `cf-units` manque
    et qu'elles diffèrent.
    """
    if origin == target:
        return (1.0, 0.0)
    cf = _cf_units()
    if cf is None:
        return None
    try:
        source, cible = cf.Unit(origin), cf.Unit(target)
    except ValueError:
        return None
    if not source.is_convertible(cible):
        return None
    zero = float(source.convert(0.0, cible))
    return (float(source.convert(1.0, cible)) - zero, zero)


# --- Sélection des variables ----------------------------------------------------


def _quantities(dataset: xr.Dataset) -> Iterator[tuple[str, xr.DataArray]]:
    """Les grandeurs d'un jeu : ni référentiel, ni bornes, ni valeurs non numériques."""
    for name, var in dataset.data_vars.items():
        nom = str(name)
        if nom == CRS_VARIABLE or nom.endswith(BOUNDS_SUFFIX):
            continue
        if var.dtype.kind not in "fiu":
            continue
        yield nom, var


#: Les écritures UDUNITS du mètre qu'une coordonnée de hauteur peut porter.
_METRES = ("m", "metre", "meter", "metres", "meters")


def _height(var: xr.DataArray) -> float | None:
    """La hauteur unique d'un champ, en mètres, ou `None` si elle n'est pas déclarée.

    **La coordonnée se reconnaît à son nom standard CF, `height`, pas à son
    nom de variable.** cfgrib l'appelle `heightAboveGround` et en fait une
    dimension de longueur 1 : chercher `height` par son nom manquait toutes
    les sorties GRIB réelles, mesuré le 07/12/2026 sur AROME, et les seuils
    sous abri ne s'appliquaient jamais.
    """
    for nom, coord in var.coords.items():
        if coord.attrs.get("standard_name") != "height" and str(nom) != "height":
            continue
        if coord.size != 1 or str(coord.attrs.get("units", "m")) not in _METRES:
            return None
        return float(coord.values.reshape(-1)[0])
    return None


def _threshold(
    table: PlausibilityTable, standard_name: str, height: float | None
) -> DomainThreshold | None:
    """Le seuil le plus spécifique applicable : hauteur bornée d'abord, générique ensuite."""
    candidats = [t for t in table.thresholds if t.standard_name == standard_name]
    bornes = sorted(
        (t for t in candidats if t.max_height_m is not None),
        key=lambda t: t.max_height_m or 0.0,
    )
    if height is not None:
        for seuil in bornes:
            if seuil.max_height_m is not None and height <= seuil.max_height_m:
                return seuil
    return next((t for t in candidats if t.max_height_m is None), None)


# --- P1 : domaine physique ------------------------------------------------------


def _outside(values: np.ndarray, span: Span, scale: float, offset: float) -> np.ndarray:
    import numpy as np

    dehors = np.zeros(values.shape, dtype=bool)
    if span.lower is not None:
        dehors |= values < float(span.lower) * scale + offset
    if span.upper is not None:
        dehors |= values > float(span.upper) * scale + offset
    return dehors


def _unknown(
    criterion: str, family: PlausibilityFamily, variable: str, computed_on: str, reason: str
) -> QualityMeasurement:
    return QualityMeasurement(
        criterion=criterion,
        family=family,
        computed_on=computed_on,
        variable=variable,
        flag=QartodFlag.UNKNOWN,
        reason=reason,
    )


def _measure(
    criterion: str,
    family: PlausibilityFamily,
    variable: str,
    computed_on: str,
    present: np.ndarray,
    fail: np.ndarray,
    suspect: np.ndarray,
    source: str | None,
) -> QualityMeasurement:
    """Compte les points, et rend le drapeau du plus grave.

    Seul `NaN` est manquant. Un champ sans aucun point rend `MISSING` : rien
    n'y est jugeable, et le dire vaut mieux qu'un `GOOD` vide.
    """
    points = int(present.size)
    manquants = int(points - present.sum())
    echecs = int((fail & present).sum())
    suspects = int((suspect & ~fail & present).sum())
    if manquants == points:
        drapeau = QartodFlag.MISSING
    elif echecs:
        drapeau = QartodFlag.FAIL
    elif suspects:
        drapeau = QartodFlag.SUSPECT
    else:
        drapeau = QartodFlag.GOOD
    examines = points - manquants
    part = Decimal(echecs + suspects) / Decimal(examines) if examines else None
    return QualityMeasurement(
        criterion=criterion,
        family=family,
        computed_on=computed_on,
        variable=variable,
        flag=drapeau,
        points=points,
        suspect_points=suspects,
        fail_points=echecs,
        missing_points=manquants,
        value=part.quantize(Decimal("0.000001")) if part is not None else None,
        threshold_source=source,
    )


def domain_consistency(
    dataset: xr.Dataset, table: PlausibilityTable, *, computed_on: str = ""
) -> tuple[QualityMeasurement, ...]:
    """P1 — chaque valeur d'une grandeur CF dans les plages de la table.

    Une valeur hors de `fail_span` rend `FAIL`, hors de `suspect_span`
    `SUSPECT`. Les seuils sont exprimés dans leur unité et ramenés à celle de
    la variable, jamais l'inverse : la donnée n'est pas touchée.
    """
    import numpy as np

    mesures: list[QualityMeasurement] = []
    for nom, var in _quantities(dataset):
        nom_standard = var.attrs.get("standard_name")
        critere = f"{DOMAIN}:{nom_standard or nom}"
        if not nom_standard:
            mesures.append(
                _unknown(critere, "domain_consistency", nom, computed_on, "No standard_name.")
            )
            continue
        seuil = _threshold(table, str(nom_standard), _height(var))
        if seuil is None:
            mesures.append(
                _unknown(
                    critere,
                    "domain_consistency",
                    nom,
                    computed_on,
                    f"No threshold for {nom_standard} in table {table.revision}.",
                )
            )
            continue
        unite = var.attrs.get("units")
        facteur = _factor(seuil.units, str(unite)) if unite else None
        if facteur is None:
            mesures.append(
                _unknown(
                    critere,
                    "domain_consistency",
                    nom,
                    computed_on,
                    f"Units {unite!r} cannot be matched to the threshold units {seuil.units!r}.",
                )
            )
            continue
        valeurs = np.asarray(var.values, dtype=float)
        presentes = ~np.isnan(valeurs)
        vide = np.zeros(valeurs.shape, dtype=bool)
        echec = _outside(valeurs, seuil.fail_span, *facteur) if seuil.fail_span else vide
        # Une valeur infinie n'est pas une grandeur physique : elle est fausse
        # quelle que soit la table, et surtout pas manquante.
        echec = echec | np.isinf(valeurs)
        suspect = _outside(valeurs, seuil.suspect_span, *facteur) if seuil.suspect_span else vide
        sources = "; ".join(s.source for s in (seuil.fail_span, seuil.suspect_span) if s)
        mesures.append(
            _measure(
                critere, "domain_consistency", nom, computed_on, presentes, echec, suspect, sources
            )
        )
    return tuple(mesures)


# --- P2 : cohérence interne -----------------------------------------------------


def _by_standard_name(dataset: xr.Dataset, standard_name: str) -> list[tuple[str, xr.DataArray]]:
    return [
        (n, v) for n, v in _quantities(dataset) if v.attrs.get("standard_name") == standard_name
    ]


def internal_consistency(
    dataset: xr.Dataset, table: PlausibilityTable, *, computed_on: str = ""
) -> tuple[QualityMeasurement, ...]:
    """P2 — `lhs ≤ rhs + tolérance` pour chaque relation de la table.

    La relation ne s'évalue que si les deux grandeurs sont présentes **une
    fois chacune** et sur la même grille : deviner quelle hauteur rapprocher
    de quelle autre serait juger à la place du producteur. Une relation dont
    les grandeurs sont absentes n'est pas mesurée du tout.
    """
    mesures: list[QualityMeasurement] = []
    for relation in table.relations:
        gauches = _by_standard_name(dataset, relation.lhs)
        droites = _by_standard_name(dataset, relation.rhs)
        if not gauches or not droites:
            continue
        critere = f"{INTERNAL}:{relation.identifier}"
        variable = f"{gauches[0][0]} <= {droites[0][0]}"
        if len(gauches) > 1 or len(droites) > 1:
            mesures.append(
                _unknown(
                    critere,
                    "internal_consistency",
                    variable,
                    computed_on,
                    "Several fields carry the same standard name; pairing them would be a guess.",
                )
            )
            continue
        (_, gauche), (_, droite) = gauches[0], droites[0]
        mesures.append(_relation(relation, gauche, droite, critere, variable, computed_on))
    return tuple(mesures)


def _relation(
    relation: InternalRelation,
    gauche: xr.DataArray,
    droite: xr.DataArray,
    critere: str,
    variable: str,
    computed_on: str,
) -> QualityMeasurement:
    import numpy as np

    if not _same_grid(gauche, droite):
        return _unknown(
            critere,
            "internal_consistency",
            variable,
            computed_on,
            "The two fields do not share a grid, scalar coordinates included.",
        )
    fg = _factor(str(gauche.attrs.get("units")), relation.units)
    fd = _factor(str(droite.attrs.get("units")), relation.units)
    if fg is None or fd is None:
        return _unknown(
            critere,
            "internal_consistency",
            variable,
            computed_on,
            f"Units cannot be matched to the relation units {relation.units!r}.",
        )
    (ag, bg), (ad, bd) = fg, fd
    g = np.asarray(gauche.values, dtype=float) * ag + bg
    d = np.asarray(droite.values, dtype=float) * ad + bd
    presentes = ~np.isnan(g) & ~np.isnan(d)
    infinies = np.isinf(g) | np.isinf(d)
    ecart = np.where(presentes & ~infinies, g - d, 0.0)
    suspect = ecart > float(relation.suspect_tolerance)
    echec = (
        ecart > float(relation.fail_tolerance)
        if relation.fail_tolerance is not None
        else np.zeros(ecart.shape, dtype=bool)
    )
    return _measure(
        critere,
        "internal_consistency",
        variable,
        computed_on,
        presentes,
        echec | infinies,
        suspect,
        relation.source,
    )


def _same_grid(a: xr.DataArray, b: xr.DataArray) -> bool:
    """Même dimensions, et mêmes coordonnées — scalaires comprises.

    La forme seule ne suffit pas : deux grilles de même forme portent des
    dimensions ou des coordonnées distinctes, et ne se comparent pas point à
    point.

    **Limite** : dans un même `Dataset`, une coordonnée scalaire s'attache à
    toutes les variables, et ne peut donc pas distinguer deux champs. Les
    sorties de X10 n'y exposent pas : `cfgrib` sépare les niveaux en
    hypercubes distincts, et chaque hypercube est écrit dans son fichier.
    """
    import numpy as np

    if a.dims != b.dims or a.shape != b.shape or set(a.coords) != set(b.coords):
        return False
    return all(
        np.array_equal(np.asarray(a.coords[c].values), np.asarray(b.coords[c].values))
        for c in a.coords
    )


# --- P6 : preuves de la chaîne ----------------------------------------------------


def unit_identity(dataset: xr.Dataset, *, subject: str = "") -> tuple[ConversionAssertion, ...]:
    """P6 — l'unité émise désigne la même grandeur que celle de la source, facteur 1.

    La chaîne ne convertit aucune valeur : elle **réécrit** la chaîne d'unité
    du GRIB (`kg m**-3`) dans la grammaire UDUNITS (`kg m-3`). L'affirmation
    à prouver est donc que la réécriture est une identité. `GRIB_units`, que
    le décodage conserve, porte la forme d'origine.
    """
    cf = _cf_units()
    assertions: list[ConversionAssertion] = []
    for nom, var in _quantities(dataset):
        origine = var.attrs.get("GRIB_units")
        emise = var.attrs.get("units")

        def rend(outcome: EarlOutcome, detail: str, nom: str = nom) -> None:
            assertions.append(
                ConversionAssertion(
                    criterion=UNIT_IDENTITY,
                    subject=subject,
                    variable=nom,
                    outcome=outcome,
                    detail=detail,
                )
            )

        if origine is None:
            rend(EarlOutcome.INAPPLICABLE, "No source unit recorded: no rewriting to prove.")
            continue
        if emise is None:
            rend(
                EarlOutcome.INAPPLICABLE,
                f"Source unit {origine!r} not translated; the file says so in its comment.",
            )
            continue
        if cf is None:
            rend(EarlOutcome.UNTESTED, "cf-units is not installed (extra 'quality').")
            continue
        try:
            source, cible = cf.Unit(str(origine)), cf.Unit(str(emise))
        except ValueError:
            rend(EarlOutcome.CANT_TELL, f"UDUNITS cannot parse the source unit {origine!r}.")
            continue
        if not source.is_convertible(cible):
            rend(EarlOutcome.FAILED, f"{origine!r} and {emise!r} are not the same quantity.")
            continue
        un, zero = float(source.convert(1.0, cible)), float(source.convert(0.0, cible))
        if un == 1.0 and zero == 0.0:
            rend(EarlOutcome.PASSED, f"{origine!r} rewritten as {emise!r}, factor 1.")
        else:
            rend(
                EarlOutcome.FAILED,
                f"{origine!r} rewritten as {emise!r} without converting the values "
                f"(factor {un - zero}, offset {zero}).",
            )
    return tuple(assertions)


def write_roundtrip(
    expected: xr.Dataset, written: Path, *, subject: str = ""
) -> tuple[ConversionAssertion, ...]:
    """P6 — le fichier écrit, relu, porte exactement les valeurs attendues.

    `expected` est le jeu tel que l'écrivain le prépare : unités réécrites et
    axe du temps remis en forme, valeurs intactes. L'égalité est **exacte**,
    valeurs manquantes comprises : l'écriture est sans perte par construction
    (compression zlib, aucun empaquetage), et c'est ce qu'on prouve.

    **Le fichier est relu brut** — ni masquage, ni mise à l'échelle, ni
    décodage du temps. Relu décodé, un entier qui porte un `_FillValue`
    reviendrait en flottant masqué et ne serait plus comparable à ce qu'on a
    écrit : un faux échec. Brut, on compare ce qui est stocké à ce qui devait
    l'être ; un empaquetage par `scale_factor` reste donc visible, et fait
    échouer la preuve, ce qui est voulu.
    """
    import numpy as np
    import xarray as xr

    assertions: list[ConversionAssertion] = []
    with xr.open_dataset(
        written,
        engine="netcdf4",
        mask_and_scale=False,
        decode_times=False,
        decode_timedelta=False,
    ) as relu:
        for nom, var in _quantities(expected):
            if nom not in relu:
                issue, detail = EarlOutcome.FAILED, "Variable absent from the written file."
            elif set(relu[nom].dims) != set(var.dims):
                issue, detail = (
                    EarlOutcome.FAILED,
                    f"Dimensions differ: {relu[nom].dims} written, {var.dims} expected.",
                )
            else:
                attendu = np.asarray(var.values)
                lu = np.asarray(relu[nom].transpose(*var.dims).values)
                if attendu.shape != lu.shape:
                    issue, detail = (
                        EarlOutcome.FAILED,
                        f"Shape {lu.shape}, expected {attendu.shape}.",
                    )
                elif np.array_equal(attendu, lu, equal_nan=attendu.dtype.kind == "f"):
                    issue, detail = (
                        EarlOutcome.PASSED,
                        f"{attendu.size} value(s) read back identical.",
                    )
                else:
                    differents = int(
                        (~((attendu == lu) | (np.isnan(attendu) & np.isnan(lu)))).sum()
                        if attendu.dtype.kind == "f"
                        else (attendu != lu).sum()
                    )
                    issue, detail = (
                        EarlOutcome.FAILED,
                        f"{differents} of {attendu.size} value(s) differ once read back.",
                    )
            assertions.append(
                ConversionAssertion(
                    criterion=WRITE_ROUNDTRIP,
                    subject=subject,
                    variable=nom,
                    outcome=issue,
                    detail=detail,
                )
            )
    return tuple(assertions)


__all__ = [
    "DOMAIN",
    "INTERNAL",
    "UNIT_IDENTITY",
    "WRITE_ROUNDTRIP",
    "domain_consistency",
    "internal_consistency",
    "load_table",
    "unit_identity",
    "write_roundtrip",
]
