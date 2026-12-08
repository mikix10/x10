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
    external_comparison,
    internal_consistency,
    internal_consistency_across,
    unit_identity,
    write_roundtrip,
)
from x10_models import (
    DomainThreshold,
    EarlOutcome,
    ExternalComparison,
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


# --- P5 : confrontation entre sources ------------------------------------------------

COMPARAISON = PlausibilityTable(
    revision="test",
    comparisons=(
        ExternalComparison(
            standard_name="air_temperature",
            units="K",
            tolerance=Decimal(5),
            share=Decimal("0.25"),
            source="essai",
        ),
    ),
)


def _grille(valeurs, lons, *, units="K"):
    return xr.Dataset(
        {
            "t2m": xr.DataArray(
                np.asarray(valeurs, dtype="float32").reshape(1, 1, len(lons)),
                dims=("valid_time", "latitude", "longitude"),
                coords={
                    "valid_time": [np.datetime64("2026-12-07T06:00")],
                    "latitude": [45.0],
                    "longitude": lons,
                },
                attrs={"standard_name": "air_temperature", "units": units},
            )
        }
    )


def test_deux_sources_se_comparent_aux_noeuds_communs_quel_que_soit_le_meridien():
    """L'une écrit 0..360, l'autre -180..180 : les nœuds sont les mêmes."""
    a = _grille([280.0, 281.0, 282.0, 283.0], [0.0, 0.25, 359.5, 359.75])
    b = _grille([280.5, 281.0, 282.0, 293.0], [-0.5, -0.25, 0.0, 0.25])
    (mesure,) = external_comparison(a, b, COMPARAISON)
    assert mesure.criterion == "external:air_temperature"
    assert mesure.points == 4
    assert mesure.suspect_points == 1
    assert mesure.flag is QartodFlag.GOOD  # 1 sur 4 = 25 %, pas au-delà du seuil


def test_au_dela_de_la_part_toleree_la_confrontation_est_suspecte_jamais_fausse():
    a = _grille([280.0, 281.0], [0.0, 0.25])
    b = _grille([290.0, 281.0], [0.0, 0.25])
    (mesure,) = external_comparison(a, b, COMPARAISON)
    assert mesure.flag is QartodFlag.SUSPECT
    assert mesure.fail_points == 0


def test_sans_noeud_commun_rien_n_est_compare_ni_regrille():
    a = _grille([280.0], [0.0])
    b = _grille([280.0], [0.1])
    (mesure,) = external_comparison(a, b, COMPARAISON)
    assert mesure.flag is QartodFlag.UNKNOWN
    assert "regridding" in mesure.reason


def test_la_confrontation_ramene_les_deux_sources_a_la_meme_unite():
    pytest.importorskip("cf_units")
    a = _grille([280.0], [0.0])
    b = _grille([6.85], [0.0], units="degC")
    (mesure,) = external_comparison(a, b, COMPARAISON)
    assert mesure.flag is QartodFlag.GOOD
    assert mesure.suspect_points == 0


# --- P2 entre sorties, et tolérance -------------------------------------------------------


def test_une_relation_s_evalue_entre_deux_sorties_de_meme_grille():
    """Le point de rosée et la température arrivent dans deux fichiers :
    deux paquets chez AROME, un granule par paramètre chez ECMWF."""
    t = _jeu(t2m=_champ([280.0, 280.0]))
    d = _jeu(d2m=_champ([279.0, 282.0], standard_name="dew_point_temperature"))
    (mesure,) = internal_consistency_across([("aaa", t), ("bbb", d)], TABLE)
    assert mesure.flag is QartodFlag.FAIL
    assert mesure.computed_on == "aaa+bbb"


def test_une_paire_deja_reunie_dans_un_fichier_n_est_pas_comptee_deux_fois():
    jeu = _jeu(t2m=_champ([280.0]), d2m=_champ([279.0], standard_name="dew_point_temperature"))
    assert internal_consistency_across([("aaa", jeu), ("bbb", _jeu(x=_champ([1.0])))], TABLE) == ()


def test_une_tolerance_absorbe_le_decalage_d_empaquetage_sans_deplacer_la_borne():
    """Mesuré sur AROME : +0,003 % sur toute la plage d'une fraction nuageuse."""
    fraction = Span(
        lower=Decimal(0),
        upper=Decimal(100),
        basis="physical",
        source="s",
        tolerance=Decimal("0.01"),
    )
    table = PlausibilityTable(
        revision="t",
        thresholds=(
            DomainThreshold(
                standard_name="low_type_cloud_area_fraction", units="%", fail_span=fraction
            ),
        ),
    )
    jeu = _jeu(
        lcc=_champ([0.003, 100.003, 100.5], standard_name="low_type_cloud_area_fraction", units="%")
    )
    (mesure,) = domain_consistency(jeu, table)
    assert mesure.fail_points == 1


# --- P5 : cas relevés par la relecture du 07/12/2026 ---------------------------------------


def test_deux_instants_differents_ne_se_comparent_jamais():
    """Un fichier à une seule échéance garde son instant : le retirer faisait
    comparer le 07/12 à 06 h au 08/12 à 18 h, et rendre `GOOD`."""
    a = _grille([280.0], [0.0])
    b = _grille([280.0], [0.0]).assign_coords(valid_time=[np.datetime64("2026-12-08T18:00")])
    (mesure,) = external_comparison(a, b, COMPARAISON)
    assert mesure.flag is QartodFlag.UNKNOWN
    assert "instants" in mesure.reason


def test_deux_hauteurs_differentes_ne_se_comparent_jamais():
    """La température à 2 m ne se compare pas à celle de 850 hPa."""

    def a_hauteur(h):
        return _grille([280.0], [0.0]).expand_dims(heightAboveGround=[h], axis=1)

    (mesure,) = external_comparison(a_hauteur(2.0), a_hauteur(10.0), COMPARAISON)
    assert mesure.flag is QartodFlag.UNKNOWN
    assert "heightAboveGround" in mesure.reason
    (meme,) = external_comparison(a_hauteur(2.0), a_hauteur(2.0), COMPARAISON)
    assert meme.flag is QartodFlag.GOOD


def test_une_grille_fermee_ne_double_pas_son_meridien():
    a = _grille([280.0, 281.0, 280.0], [-180.0, 0.0, 180.0])
    b = _grille([280.0, 281.0], [180.0, 0.0])
    (mesure,) = external_comparison(a, b, COMPARAISON)
    assert mesure.points == 2


def test_des_coordonnees_float32_rejoignent_les_memes_en_float64():
    lons = np.arange(0.0, 1.0, 0.1)
    a = _grille([280.0] * lons.size, lons)
    b = _grille([280.0] * lons.size, lons.astype("float32"))
    (mesure,) = external_comparison(a, b, COMPARAISON)
    assert mesure.points == lons.size


def test_seul_l_instantane_se_rapproche_du_point_de_rosee():
    """Le cas d'AROME SP2 : instantané, maximum et minimum à 2 m portent tous
    `air_temperature` ; seul l'instantané se compare au point de rosée."""
    t = _jeu(
        t2m=_champ([280.0], cell_methods="time: point"),
        mx2t=_champ([270.0], cell_methods="time: maximum"),
    )
    d = _jeu(d2m=_champ([279.0], standard_name="dew_point_temperature", cell_methods="time: point"))
    (mesure,) = internal_consistency_across([("aaa", t), ("bbb", d)], TABLE)
    assert mesure.flag is QartodFlag.GOOD
    assert mesure.variable == "d2m <= t2m"


# --- Cas relevés par la relecture distribuée du 07/12/2026 ---------------------------------


@pytest.mark.parametrize(
    ("hauteur", "unite", "attendu"),
    [
        (100.0, "m", QartodFlag.GOOD),  # au-dessus de 10 m : seuil générique
        (0.002, "km", QartodFlag.GOOD),  # unité non métrique : jamais lue comme des mètres
        (2.0, "m", QartodFlag.SUSPECT),  # sous abri : record appliqué
    ],
)
def test_le_record_sous_abri_ne_vaut_que_sous_dix_metres(hauteur, unite, attendu):
    var = _champ([335.0], hauteur=None).assign_coords(
        height=xr.DataArray(hauteur, attrs={"units": unite, "standard_name": "height"})
    )
    (mesure,) = domain_consistency(_jeu(t=var), TABLE)
    assert mesure.flag is attendu


def test_plusieurs_hauteurs_prennent_le_seuil_generique():
    var = xr.DataArray(
        np.asarray([[335.0], [335.0]], dtype="float32"),
        dims=("height", "x"),
        coords={"height": xr.DataArray([2.0, 100.0], dims=("height",), attrs={"units": "m"})},
        attrs={"standard_name": "air_temperature", "units": "K"},
    )
    (mesure,) = domain_consistency(_jeu(t=var), TABLE)
    assert mesure.flag is QartodFlag.GOOD


def test_deux_tranches_donnent_deux_paires_jugees_chacune():
    """Deux instants, quatre sorties : deux paires disjointes, pas une ambiguïté."""

    def a(instant, t, d):
        coords = {"valid_time": [np.datetime64(instant)]}
        tt = xr.DataArray(
            [t],
            dims=("valid_time",),
            coords=coords,
            attrs={"standard_name": "air_temperature", "units": "K"},
        )
        dd = xr.DataArray(
            [d],
            dims=("valid_time",),
            coords=coords,
            attrs={"standard_name": "dew_point_temperature", "units": "K"},
        )
        return xr.Dataset({"t2m": tt}), xr.Dataset({"d2m": dd})

    t06, d06 = a("2026-12-07T06:00", 280.0, 279.0)
    t12, d12 = a("2026-12-07T12:00", 280.0, 282.0)
    mesures = internal_consistency_across(
        [("t06", t06), ("d06", d06), ("t12", t12), ("d12", d12)], TABLE
    )
    assert sorted(m.flag.name for m in mesures) == ["FAIL", "GOOD"]


def test_un_instantane_ne_se_confronte_pas_a_un_maximum():
    a = _grille([280.0], [0.0])
    b = _grille([290.0], [0.0])
    a["t2m"].attrs["cell_methods"] = "time: point"
    b["t2m"].attrs["cell_methods"] = "time: maximum"
    (mesure,) = external_comparison(a, b, COMPARAISON)
    assert mesure.flag is QartodFlag.UNKNOWN
    assert "statistical processing" in mesure.reason


def test_un_fichier_dont_la_grille_est_decalee_echoue(tmp_path):
    jeu = _jeu(t2m=_champ([280.0, 281.0], hauteur=None).assign_coords(x=[0.0, 1.0]))
    cible = tmp_path / "x.nc"
    jeu.assign_coords(x=[0.5, 1.5]).to_netcdf(cible, engine="netcdf4")
    (assertion,) = write_roundtrip(jeu, cible)
    assert assertion.outcome is EarlOutcome.FAILED
    assert "Coordinate x" in assertion.detail


def _cumul(debut_h: int) -> tuple[xr.Dataset, xr.Dataset]:
    """Un cumul d'une heure à 6 h, et ses bornes écrites à partir de `debut_h`."""
    fin = np.datetime64("2026-12-07T06:00", "ns")
    jeu = xr.Dataset(
        {
            "tp": xr.DataArray(
                np.array([1.0], dtype="float32"),
                dims=("valid_time",),
                attrs={"units": "kg m-2", "GRIB_indicatorOfUnitForTimeRange": 1},
            )
        },
        coords={
            "valid_time": ("valid_time", [fin]),
            "lengthOfTimeRange": ("valid_time", [1]),
        },
    )
    ecrit = jeu.copy()
    ecrit["valid_time_bnds"] = xr.DataArray(
        np.array([[fin - np.timedelta64(debut_h, "h"), fin]]), dims=("valid_time", "bnds")
    )
    ecrit["valid_time"].attrs["bounds"] = "valid_time_bnds"
    ecrit["valid_time"].encoding["units"] = "hours since 2026-12-07"
    return jeu, ecrit


def test_des_bornes_de_temps_decalees_echouent(tmp_path):
    """Valeurs et coordonnées exactes, fenêtre fausse : la preuve ne passe pas."""
    attendu, ecrit = _cumul(debut_h=3)
    cible = tmp_path / "cumul.nc"
    ecrit.to_netcdf(cible, engine="netcdf4")
    bornes = [a for a in write_roundtrip(attendu, cible) if a.variable == "valid_time_bnds"]
    assert [a.outcome for a in bornes] == [EarlOutcome.FAILED]


def test_des_bornes_de_temps_relues_identiques_passent(tmp_path):
    attendu, ecrit = _cumul(debut_h=1)
    cible = tmp_path / "cumul.nc"
    ecrit.to_netcdf(cible, engine="netcdf4")
    assert {a.variable: a.outcome for a in write_roundtrip(attendu, cible)} == {
        "tp": EarlOutcome.PASSED,
        "valid_time_bnds": EarlOutcome.PASSED,
    }
