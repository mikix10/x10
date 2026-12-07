"""NetCDF-CF : plausibilité des valeurs produites, et preuves de la chaîne.

Jeux `xarray` synthétiques : chaque test pose la valeur qui doit faire basculer
le drapeau, et vérifie qu'un jugement impossible ne rend jamais `GOOD` ni
`passed`.
"""

from __future__ import annotations

from decimal import Decimal

import numpy as np
import pytest
import xarray as xr

from x10_connectors import plausibility
from x10_connectors.plausibility import (
    domain_consistency,
    internal_consistency,
    unit_identity,
    write_roundtrip,
)
from x10_models import (
    DomainThreshold,
    EarlOutcome,
    InternalRelation,
    PlausibilityTable,
    QartodFlag,
    Span,
)

ZERO = Span(lower=Decimal(0), basis="physical", source="zéro absolu")
RECORDS = Span(
    lower=Decimal("183.95"), upper=Decimal("329.85"), basis="empirical", source="records"
)
TABLE = PlausibilityTable(
    revision="test",
    thresholds=(
        DomainThreshold(standard_name="air_temperature", units="K", fail_span=ZERO),
        DomainThreshold(
            standard_name="air_temperature",
            units="K",
            max_height_m=10.0,
            fail_span=ZERO,
            suspect_span=RECORDS,
        ),
    ),
    relations=(
        InternalRelation(
            identifier="td-le-t",
            lhs="dew_point_temperature",
            rhs="air_temperature",
            units="K",
            suspect_tolerance=Decimal(0),
            fail_tolerance=Decimal(1),
            source="définition",
        ),
    ),
)


def _champ(valeurs, *, standard_name="air_temperature", units="K", hauteur=2.0, **attrs):
    var = xr.DataArray(
        np.asarray(valeurs, dtype="float32"),
        dims=("x",),
        attrs={"standard_name": standard_name, "units": units, **attrs},
    )
    if hauteur is not None:
        var = var.assign_coords(height=xr.DataArray(hauteur, attrs={"units": "m"}))
    return var


def _jeu(**variables):
    return xr.Dataset(dict(variables))


# --- P1 ---------------------------------------------------------------------------


def test_des_valeurs_dans_les_plages_sont_bonnes():
    (mesure,) = domain_consistency(_jeu(t2m=_champ([280.0, 290.0])), TABLE)
    assert mesure.flag is QartodFlag.GOOD
    assert (mesure.points, mesure.fail_points, mesure.suspect_points) == (2, 0, 0)
    assert mesure.criterion == "domain:air_temperature"


def test_un_record_battu_est_suspect_et_non_faux():
    (mesure,) = domain_consistency(_jeu(t2m=_champ([280.0, 335.0])), TABLE)
    assert mesure.flag is QartodFlag.SUSPECT
    assert mesure.suspect_points == 1
    assert mesure.value == Decimal("0.5")
    assert "records" in (mesure.threshold_source or "")


def test_une_temperature_negative_en_kelvins_est_fausse():
    (mesure,) = domain_consistency(_jeu(t2m=_champ([-1.0, 335.0, 280.0])), TABLE)
    assert mesure.flag is QartodFlag.FAIL
    assert (mesure.fail_points, mesure.suspect_points) == (1, 1)


def test_le_record_sous_abri_ne_s_applique_pas_en_altitude():
    """Un champ sans hauteur — un niveau de pression — prend le seuil générique."""
    (mesure,) = domain_consistency(_jeu(t=_champ([200.0, 180.0], hauteur=None)), TABLE)
    assert mesure.flag is QartodFlag.GOOD


def test_un_champ_entierement_manquant_est_manquant():
    (mesure,) = domain_consistency(_jeu(t2m=_champ([np.nan, np.nan])), TABLE)
    assert mesure.flag is QartodFlag.MISSING
    assert mesure.missing_points == 2


def test_sans_nom_standard_ni_seuil_le_drapeau_est_inconnu_et_motive():
    sans_nom = _champ([1.0], standard_name="")
    sans_seuil = _champ([1.0], standard_name="geopotential", units="m2 s-2")
    mesures = domain_consistency(_jeu(a=sans_nom, b=sans_seuil), TABLE)
    assert [m.flag for m in mesures] == [QartodFlag.UNKNOWN, QartodFlag.UNKNOWN]
    assert "standard_name" in mesures[0].reason
    assert "No threshold" in mesures[1].reason


def test_le_seuil_est_ramene_a_l_unite_de_la_variable():
    pytest.importorskip("cf_units")
    (mesure,) = domain_consistency(_jeu(t2m=_champ([10.0, 62.0], units="degC")), TABLE)
    assert mesure.flag is QartodFlag.SUSPECT
    assert mesure.suspect_points == 1


def test_sans_cf_units_une_unite_differente_n_est_pas_jugee(monkeypatch):
    monkeypatch.setattr(plausibility, "_cf_units", lambda: None)
    (mesure,) = domain_consistency(_jeu(t2m=_champ([10.0], units="degC")), TABLE)
    assert mesure.flag is QartodFlag.UNKNOWN
    assert "cannot be matched" in mesure.reason


def test_le_referentiel_et_les_bornes_ne_sont_pas_des_grandeurs():
    jeu = _jeu(
        t2m=_champ([280.0]),
        crs=xr.DataArray(0),
        valid_time_bnds=xr.DataArray(np.zeros((1, 2)), dims=("t", "bnds")),
    )
    assert [m.variable for m in domain_consistency(jeu, TABLE)] == ["t2m"]


# --- P2 ---------------------------------------------------------------------------


def test_un_point_de_rosee_au_dessus_de_la_temperature_est_suspect_puis_faux():
    jeu = _jeu(
        t2m=_champ([280.0, 280.0, 280.0]),
        d2m=_champ([279.0, 280.5, 282.0], standard_name="dew_point_temperature"),
    )
    (mesure,) = internal_consistency(jeu, TABLE)
    assert mesure.criterion == "internal:td-le-t"
    assert mesure.flag is QartodFlag.FAIL
    assert (mesure.suspect_points, mesure.fail_points) == (1, 1)
    assert mesure.variable == "d2m <= t2m"


def test_une_relation_sans_ses_grandeurs_n_est_pas_mesuree():
    assert internal_consistency(_jeu(t2m=_champ([280.0])), TABLE) == ()


def test_deux_champs_de_meme_nom_ne_s_apparient_pas_au_jugé():
    jeu = _jeu(
        t2m=_champ([280.0]),
        t850=_champ([270.0], hauteur=None),
        d2m=_champ([279.0], standard_name="dew_point_temperature"),
    )
    (mesure,) = internal_consistency(jeu, TABLE)
    assert mesure.flag is QartodFlag.UNKNOWN
    assert "guess" in mesure.reason


def test_deux_grilles_differentes_ne_se_comparent_pas():
    jeu = _jeu(
        t2m=_champ([280.0, 281.0]),
        d2m=xr.DataArray(
            np.asarray([279.0], dtype="float32"),
            dims=("y",),
            attrs={"standard_name": "dew_point_temperature", "units": "K"},
        ),
    )
    (mesure,) = internal_consistency(jeu, TABLE)
    assert mesure.flag is QartodFlag.UNKNOWN


# --- P6 : identité d'unité ------------------------------------------------------


@pytest.mark.parametrize(
    ("origine", "emise", "attendu"),
    [
        ("m s**-1", "m s-1", EarlOutcome.PASSED),
        ("kg m**-3", "kg m-3", EarlOutcome.PASSED),
        ("K", "degC", EarlOutcome.FAILED),
        ("m", "K", EarlOutcome.FAILED),
        ("(0 - 1)", "1", EarlOutcome.CANT_TELL),
    ],
)
def test_une_unite_reecrite_doit_etre_la_meme_grandeur_au_facteur_un(origine, emise, attendu):
    pytest.importorskip("cf_units")
    var = _champ([1.0], units=emise, GRIB_units=origine)
    (assertion,) = unit_identity(_jeu(v=var), subject="abc")
    assert assertion.outcome is attendu
    assert assertion.subject == "abc"


def test_sans_reecriture_il_n_y_a_rien_a_prouver():
    sans_origine = _champ([1.0])
    non_traduite = _champ([1.0], GRIB_units="dB")
    del non_traduite.attrs["units"]
    issues = [a.outcome for a in unit_identity(_jeu(a=sans_origine, b=non_traduite))]
    assert issues == [EarlOutcome.INAPPLICABLE, EarlOutcome.INAPPLICABLE]


def test_sans_cf_units_la_preuve_n_est_pas_faite(monkeypatch):
    monkeypatch.setattr(plausibility, "_cf_units", lambda: None)
    (assertion,) = unit_identity(_jeu(v=_champ([1.0], units="m s-1", GRIB_units="m s**-1")))
    assert assertion.outcome is EarlOutcome.UNTESTED


# --- P6 : relecture du fichier écrit -----------------------------------------------


def test_un_fichier_relu_identique_passe(tmp_path):
    jeu = _jeu(t2m=_champ([280.0, np.nan, 290.0]))
    cible = tmp_path / "x.nc"
    jeu.to_netcdf(cible, engine="netcdf4", encoding={"t2m": {"zlib": True, "complevel": 4}})
    (assertion,) = write_roundtrip(jeu, cible)
    assert assertion.outcome is EarlOutcome.PASSED


def test_un_fichier_altere_echoue_et_compte_les_ecarts(tmp_path):
    jeu = _jeu(t2m=_champ([280.0, 285.0, 290.0]))
    cible = tmp_path / "x.nc"
    jeu.to_netcdf(
        cible,
        engine="netcdf4",
        encoding={"t2m": {"scale_factor": 10.0, "dtype": "int16", "_FillValue": -32767}},
    )
    (assertion,) = write_roundtrip(jeu, cible)
    assert assertion.outcome is EarlOutcome.FAILED
    assert "differ" in assertion.detail


def test_une_variable_absente_du_fichier_echoue(tmp_path):
    cible = tmp_path / "x.nc"
    _jeu(t2m=_champ([280.0])).to_netcdf(cible, engine="netcdf4")
    attendu = _jeu(t2m=_champ([280.0]), d2m=_champ([279.0], standard_name="dew_point_temperature"))
    issues = {a.variable: a.outcome for a in write_roundtrip(attendu, cible)}
    assert issues == {"t2m": EarlOutcome.PASSED, "d2m": EarlOutcome.FAILED}


# --- Cas relevés par la relecture du 04/12/2026 ---------------------------------------


def test_une_valeur_infinie_est_fausse_et_non_manquante():
    """Un débordement de décodage ne doit pas passer pour une absence."""
    (mesure,) = domain_consistency(_jeu(t2m=_champ([np.inf, -np.inf, 280.0])), TABLE)
    assert mesure.flag is QartodFlag.FAIL
    assert (mesure.fail_points, mesure.missing_points) == (2, 0)


def test_deux_grilles_differentes_de_meme_forme_ne_se_comparent_pas():
    """Deux grilles d'un même jeu ont des dimensions de noms distincts ; la
    forme seule ne suffit pas à les apparier."""
    t = _champ([280.0, 281.0])
    d = _champ([279.0, 290.0], standard_name="dew_point_temperature").rename(x="x2")
    (mesure,) = internal_consistency(_jeu(t2m=t, d2m=d), TABLE)
    assert mesure.flag is QartodFlag.UNKNOWN


def test_une_relation_s_evalue_dans_son_unite():
    pytest.importorskip("cf_units")
    jeu = _jeu(
        t2m=_champ([10.0], units="degC"),
        d2m=_champ([283.65], standard_name="dew_point_temperature"),
    )
    (mesure,) = internal_consistency(jeu, TABLE)
    assert mesure.flag is QartodFlag.SUSPECT


def test_un_entier_avec_valeur_de_remplissage_se_relit_identique(tmp_path):
    """Relu décodé, il reviendrait en flottant masqué : un faux échec."""
    var = xr.DataArray(np.asarray([1, 2, -9999], dtype="int16"), dims=("x",))
    jeu = _jeu(v=var)
    cible = tmp_path / "x.nc"
    jeu.to_netcdf(cible, engine="netcdf4", encoding={"v": {"_FillValue": -9999}})
    (assertion,) = write_roundtrip(jeu, cible)
    assert assertion.outcome is EarlOutcome.PASSED


def test_la_hauteur_se_reconnait_a_son_nom_standard_comme_cfgrib_l_ecrit():
    """cfgrib écrit `heightAboveGround`, dimension de longueur 1 : c'est la
    forme des sorties réelles, et le record sous abri doit s'y appliquer."""
    var = xr.DataArray(
        np.asarray([[280.0, 335.0]], dtype="float32"),
        dims=("heightAboveGround", "x"),
        coords={
            "heightAboveGround": xr.DataArray(
                [2.0], dims=("heightAboveGround",), attrs={"standard_name": "height", "units": "m"}
            )
        },
        attrs={"standard_name": "air_temperature", "units": "K"},
    )
    (mesure,) = domain_consistency(_jeu(t2m=var), TABLE)
    assert mesure.flag is QartodFlag.SUSPECT
