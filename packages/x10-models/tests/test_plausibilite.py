"""Vocabulaire de plausibilité : drapeaux QARTOD, résultats EARL, seuils et mesures.

Deux vocabulaires fermés, repris de leurs référentiels sans ajout. Ces tests
vérifient qu'ils le restent, et que les modèles refusent ce qui produirait un
jugement silencieux : une borne sans source, un `FAIL` sur un seuil empirique,
un `UNKNOWN` qui ne dit pas pourquoi.
"""

from __future__ import annotations

from decimal import Decimal

import pytest
from pydantic import ValidationError

from x10_models import (
    ConversionAssertion,
    DomainThreshold,
    EarlOutcome,
    PlausibilityTable,
    QartodFlag,
    QualityMeasurement,
    Span,
    worst_flag,
    worst_outcome,
)

#: `ioos_qc.qartod.QartodFlags`, relu le 04/12/2026.
QARTOD = {"GOOD": 1, "UNKNOWN": 2, "SUSPECT": 3, "FAIL": 4, "MISSING": 9}
#: `earl:OutcomeValue`, EARL 1.0, W3C Working Group Note du 02/02/2017.
EARL = {"passed", "failed", "cantTell", "inapplicable", "untested"}

PHYSIQUE = Span(lower=Decimal(0), basis="physical", source="zéro absolu")


def test_les_drapeaux_sont_ceux_de_qartod_codes_compris():
    assert {f.name: f.value for f in QartodFlag} == QARTOD


def test_les_resultats_sont_ceux_d_earl_sans_ajout():
    assert {o.value for o in EarlOutcome} == EARL


def test_ne_pas_avoir_pu_juger_l_emporte_sur_un_bon_drapeau():
    """Un agrégat de `GOOD` et d'`UNKNOWN` qui rendrait `GOOD` affirmerait un
    jugement que personne n'a porté."""
    assert worst_flag([QartodFlag.GOOD, QartodFlag.UNKNOWN]) is QartodFlag.UNKNOWN
    assert worst_flag([QartodFlag.SUSPECT, QartodFlag.FAIL]) is QartodFlag.FAIL
    assert worst_flag([QartodFlag.MISSING, QartodFlag.GOOD]) is QartodFlag.MISSING


def test_sans_aucune_mesure_le_drapeau_est_inconnu():
    assert worst_flag([]) is QartodFlag.UNKNOWN


def test_n_avoir_rien_etabli_n_est_pas_un_succes():
    assert worst_outcome([]) is EarlOutcome.UNTESTED
    assert worst_outcome([EarlOutcome.PASSED, EarlOutcome.CANT_TELL]) is EarlOutcome.CANT_TELL
    assert worst_outcome([EarlOutcome.INAPPLICABLE, EarlOutcome.PASSED]) is EarlOutcome.PASSED


def test_une_borne_sans_source_est_refusee():
    with pytest.raises(ValidationError):
        Span(lower=Decimal(0), basis="physical", source="")


def test_une_plage_sans_borne_ou_inversee_est_refusee():
    with pytest.raises(ValidationError, match="at least one bound"):
        Span(basis="physical", source="s")
    with pytest.raises(ValidationError, match="above upper"):
        Span(lower=Decimal(2), upper=Decimal(1), basis="physical", source="s")


def test_un_seuil_empirique_ne_peut_que_rendre_suspect():
    """Un record battu n'est pas une valeur fausse : une borne empirique ne va
    que dans la plage de suspicion, comme dans QARTOD."""
    empirique = Span(upper=Decimal(330), basis="empirical", source="record")
    with pytest.raises(ValidationError, match="physical basis"):
        DomainThreshold(standard_name="air_temperature", units="K", fail_span=empirique)
    DomainThreshold(standard_name="air_temperature", units="K", suspect_span=empirique)


def test_un_seuil_sans_plage_est_refuse():
    with pytest.raises(ValidationError, match="fail or suspect"):
        DomainThreshold(standard_name="air_temperature", units="K")


def test_deux_seuils_pour_la_meme_grandeur_et_hauteur_sont_refuses():
    seuil = DomainThreshold(standard_name="air_temperature", units="K", fail_span=PHYSIQUE)
    with pytest.raises(ValidationError, match="Duplicate"):
        PlausibilityTable(revision="t", thresholds=(seuil, seuil))
    PlausibilityTable(
        revision="t",
        thresholds=(seuil, seuil.model_copy(update={"max_height_m": 10.0})),
    )


def test_un_drapeau_inconnu_doit_dire_pourquoi():
    with pytest.raises(ValidationError, match="must say why"):
        QualityMeasurement(criterion="domain:x", family="domain_consistency", variable="x", flag=2)


def test_mesure_et_assertion_franchissent_le_json():
    mesure = QualityMeasurement(
        criterion="domain:air_temperature",
        family="domain_consistency",
        variable="t2m",
        flag=QartodFlag.SUSPECT,
        points=10,
        suspect_points=1,
        value=Decimal("0.1"),
        threshold_source="record",
    )
    assert QualityMeasurement.model_validate_json(mesure.model_dump_json()) == mesure
    assertion = ConversionAssertion(
        criterion="conversion:unit-identity", variable="t2m", outcome=EarlOutcome.PASSED
    )
    assert ConversionAssertion.model_validate_json(assertion.model_dump_json()) == assertion


def test_une_tolerance_de_faux_sous_celle_de_suspect_est_refusee():
    from x10_models import InternalRelation

    with pytest.raises(ValidationError, match="fail tolerance"):
        InternalRelation(
            identifier="r",
            lhs="a",
            rhs="b",
            units="K",
            suspect_tolerance=Decimal(1),
            fail_tolerance=Decimal("0.5"),
            source="s",
        )
