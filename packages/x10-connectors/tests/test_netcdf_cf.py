"""NetCDF-CF — l'écriture de sortie, sans aucun accès réseau.

Les paquets sont fabriqués en mémoire par `fixtures_grib2` ; les fichiers
produits vivent dans le `tmp_path` de pytest et disparaissent avec lui.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime

import numpy as np
import pytest
import xarray as xr
from fixtures_grib2 import DEFAULT_GRID, Field, granule, wind_fields

from x10_connectors.base import AGENT
from x10_connectors.grib2 import (
    CF_ACCUMULATED,
    cf_tables_revision,
    normalise,
    open_granule,
)
from x10_connectors.netcdf_cf import (
    BOUNDS_SUFFIX,
    CELL_METHODS,
    CIRCULAR_COMMENT,
    CONVENTIONS,
    CRS_VARIABLE,
    DECLARABLE_AXES,
    ECCODES_MISSING,
    STEP_TYPE_DIFFERENCE,
    UDUNITS,
    UNITS_METADATA_ON_SCALE,
    WITHOUT_CELL_METHOD,
    UnconvertibleUnitError,
    UnknownStatisticalProcessingError,
    UnrepresentableIntervalError,
    cell_methods,
    cf_shape,
    convert_units,
    global_attributes,
    grid_mapping,
    is_circular,
    production_source,
    time_bounds,
    udunits,
    units_metadata,
    write_netcdf,
)
from x10_models import Agent, Exclusion, ExclusionRule, Retrieval, Rights

N = int(DEFAULT_GRID["ni"] * DEFAULT_GRID["nj"])


def _lignage(
    licence: str | None = "etalab-2.0", droits: Rights | None = None, maj: datetime | None = None
) -> Retrieval:
    return Retrieval(
        artefacts=(),
        retrieved_at=datetime(2026, 10, 8, 3, 0, tzinfo=UTC),
        dataset="meteofrance-pnt-opendata:arome:0025",
        origin="data.gouv.fr",
        agent="x10-connectors 0.1.0",
        license=licence,
        rights=droits,
        origin_last_modified=maj,
    )


def _jeu(tmp_path, champs=None):
    champs = champs or wind_fields(steps=(0,))
    return normalise(open_granule(granule(tmp_path / "p.grib2", champs))[0])


# --- Unités --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("grib", "attendu"),
    [
        ("K", "K"),
        ("m s**-1", "m s-1"),
        ("kg m**-2 s**-1", "kg m-2 s-1"),
        ("m**2 s**-2", "m2 s-2"),
        ("K m**2 kg**-1 s**-1", "K m2 kg-1 s-1"),
        ("Degree true", "degree"),
        ("(0 - 1)", "1"),
    ],
)
def test_les_unites_connues_se_traduisent_en_udunits(grib, attendu):
    assert udunits(grib) == attendu


@pytest.mark.parametrize("grib", ["unknown", "(Code table 4.201)", "", None])
def test_une_unite_sans_sens_ne_produit_rien(grib):
    """Mieux vaut aucune unité qu'une unité inventée."""
    assert udunits(grib) is None


def test_une_unite_inconnue_fait_echouer_plutot_que_deviner():
    with pytest.raises(UnconvertibleUnitError, match="no known UDUNITS counterpart"):
        udunits("parsecs par fortnight")


def test_aucune_unite_emise_n_utilise_la_syntaxe_eccodes():
    """L'ensemble fermé, vérifié dans son intégralité.

    UDUNITS sait lire `**` — sa grammaire en fait un opérateur d'exposant —,
    mais la forme à tiret est la forme canonique, celle de sa propre suite de
    tests et celle qu'émettent les producteurs."""
    for grib, udu in UDUNITS.items():
        assert "**" not in (udu or ""), f"{grib!r} traduit en {udu!r}"


def test_udunits_valide_lui_meme_chaque_unite_emise():
    """**Vérifier au lieu d'affirmer.**

    Le test précédent compare nos cibles à une liste tenue à la main ; celui-ci
    les soumet à UDUNITS-2, dont `cf-units` embarque la bibliothèque C.

    **Piège écarté explicitement.** `cf-units` court-circuite les chaînes
    `unknown` et `no_unit`, qu'il traite comme des sentinelles internes sans
    les soumettre à UDUNITS. Elles passeraient donc cette validation alors
    qu'UDUNITS les refuse. Nous n'émettons ni l'une ni l'autre — la table les
    traduit par `None` —, mais le contrôle doit le dire plutôt que de le
    supposer.
    """
    import cf_units

    sentinelles = {cf_units._UNKNOWN_UNIT_STRING, cf_units._NO_UNIT_STRING}
    emises = {u for u in UDUNITS.values() if u is not None}
    assert not (emises & sentinelles), "une sentinelle de cf-units échapperait au contrôle"

    for unite in sorted(emises):
        # `UT_DEFINITION` force la réduction aux unités de base : une chaîne
        # que la grammaire accepterait sans savoir l'interpréter échouerait ici.
        cf_units.Unit(unite).format(cf_units.UT_DEFINITION)


def test_la_conversion_preserve_la_grandeur():
    """Une canonicalisation ne doit rien changer d'autre que l'écriture.

    La définition réduite d'UDUNITS est comparée des deux côtés : si elle est
    identique, la réécriture n'a pas altéré la grandeur. C'est une garantie
    plus forte qu'une simple validité syntaxique.
    """
    import cf_units

    for grib, udu in UDUNITS.items():
        if udu is None:
            continue
        try:
            avant = cf_units.Unit(grib).format(cf_units.UT_DEFINITION)
        except ValueError:
            # Les cas nommés : `Degree true`, `(0 - 1)`, `dimensionless` et
            # les codes de table ne sont pas des unités UDUNITS lisibles, il
            # n'y a donc rien à comparer de part et d'autre.
            continue
        apres = cf_units.Unit(udu).format(cf_units.UT_DEFINITION)
        assert avant == apres, f"{grib!r} -> {udu!r} : {avant!r} devient {apres!r}"


def test_la_conversion_remplace_les_unites_du_jeu(tmp_path):
    jeu = _jeu(tmp_path)
    assert jeu["u"].attrs["units"] == "m s**-1"
    converti = convert_units(jeu)
    assert converti["u"].attrs["units"] == "m s-1"


def test_la_conversion_preserve_l_unite_d_origine_dans_les_cles_grib(tmp_path):
    converti = convert_units(_jeu(tmp_path))
    assert converti["u"].attrs["GRIB_units"] == "m s**-1"


def test_sans_strict_une_unite_inconnue_retire_l_attribut(tmp_path):
    jeu = _jeu(tmp_path)
    jeu["u"].attrs["units"] = "parsecs par fortnight"
    converti = convert_units(jeu, strict=False)
    assert "units" not in converti["u"].attrs


def test_en_strict_une_unite_inconnue_interrompt(tmp_path):
    jeu = _jeu(tmp_path)
    jeu["u"].attrs["units"] = "parsecs par fortnight"
    with pytest.raises(UnconvertibleUnitError):
        convert_units(jeu, strict=True)


# --- Attributs globaux ---------------------------------------------------------


def test_les_attributs_cf_attendus_sont_poses(tmp_path):
    attrs = global_attributes(_jeu(tmp_path), retrieval=_lignage())
    assert attrs["Conventions"] == CONVENTIONS
    assert "history" in attrs
    assert "institution" in attrs
    # `source` décrit désormais la **production**, ce que CF demande, et non
    # l'acquisition — qui a rejoint `history`, sa place. Le libellé exact
    # dépend de ce que la donnée déclare : « operational analysis » sur une
    # fixture, « operational forecast » sur un granule réel. On vérifie donc
    # la structure, pas le mot.
    assert "operational" in attrs["source"]
    assert "centre lfpw" in attrs["source"]
    assert "generating process" in attrs["source"]
    assert "retrieved meteofrance-pnt-opendata" in attrs["history"]
    assert attrs["title"] == "meteofrance-pnt-opendata:arome:0025"


def test_la_licence_du_lignage_voyage_avec_le_fichier(tmp_path):
    attrs = global_attributes(_jeu(tmp_path), retrieval=_lignage())
    assert attrs["license"] == "etalab-2.0"


def test_sans_lignage_la_licence_n_est_pas_inventee(tmp_path):
    """L'absence de provenance doit se voir, non être comblée.

    `source` fait exception, et ce n'est pas une entorse : il décrit la
    **production**, que la donnée déclare elle-même. Le lire n'est pas
    l'inventer. La licence, elle, ne se trouve nulle part dans un GRIB.
    """
    attrs = global_attributes(_jeu(tmp_path))
    assert "license" not in attrs
    assert "retrieved" not in attrs.get("history", "")
    assert "source" in attrs, "la production se lit dans la donnée"


def test_un_lignage_sans_licence_ne_pose_pas_l_attribut(tmp_path):
    attrs = global_attributes(_jeu(tmp_path), retrieval=_lignage(licence=None))
    assert "license" not in attrs


def _droits(**remplaces) -> Rights:
    """Des droits au gabarit de ce qu'un concedant fournit reellement."""
    defauts = {
        "producer": Agent(name="Un producteur", roles=("producer",)),
        "licensor": Agent(name="Un concedant", roles=("licensor",)),
        "license_id": "CC-BY-4.0",
        "license_url": "https://creativecommons.org/licenses/by/4.0/",
    }
    return Rights(**{**defauts, **remplaces})


def test_les_mentions_fournies_par_le_concedant_voyagent_avec_le_fichier(tmp_path):
    """CC BY §3(a)(1) oblige à **conserver** ce que le concédant fournit.

    Les quatre mentions sortent donc, et `license` porte l'URI : c'est ce
    que la clause (C) exige — « include the text of, or the URI […] to,
    this Public License » — et ce qu'ACDD demande en premier choix.
    """
    droits = _droits(
        producer=Agent(name="Un producteur", roles=("producer",), url="https://exemple.invalid"),
        attribution="This data is based on data and products of Un concedant.",
        copyright_notice='Copyright "Un concedant".',
        disclaimer="Un concedant accepts no liability.",
        additional_terms=("Un concedant Terms of Use: https://exemple.invalid/terms",),
    )
    attrs = global_attributes(_jeu(tmp_path), retrieval=_lignage(droits=droits))

    assert attrs["license"] == "https://creativecommons.org/licenses/by/4.0/"
    assert attrs["x10_license_id"] == "CC-BY-4.0"
    assert attrs["creator_name"] == "Un producteur"
    assert attrs["creator_url"] == "https://exemple.invalid"
    assert attrs["acknowledgement"] == droits.attribution
    assert attrs["x10_copyright_notice"] == droits.copyright_notice
    assert attrs["x10_disclaimer"] == droits.disclaimer
    assert "terms" in attrs["x10_additional_terms"].lower()


def test_le_createur_est_le_producteur_et_le_concedant_un_contributeur(tmp_path):
    """ACDD et DCAT disent producteur pour `creator` ; un moissonneur qui lit
    `creator_name` créditerait sinon le concédant de la production."""
    droits = _droits(
        producer=Agent(name="European Space Agency", roles=("producer",)),
        licensor=Agent(name="European Union, Copernicus programme", roles=("licensor",)),
    )
    attrs = global_attributes(_jeu(tmp_path), retrieval=_lignage(droits=droits))
    assert attrs["creator_name"] == "European Space Agency"
    assert attrs["contributor_name"] == "European Union, Copernicus programme"
    assert attrs["contributor_role"] == "rightsHolder"


def test_des_droits_sans_producteur_ne_s_ecrivent_pas(tmp_path):
    """Relus d'un journal ancien, des droits peuvent manquer de producteur ;
    les écrire mettrait le concédant en créateur, ou rien."""
    from x10_connectors.netcdf_cf import MissingProducerError

    droits = _droits().model_copy(update={"producer": None})
    with pytest.raises(MissingProducerError, match="no producer"):
        global_attributes(_jeu(tmp_path), retrieval=_lignage(droits=droits))


def test_ce_que_le_concedant_ne_fournit_pas_ne_s_invente_pas(tmp_path):
    """La Licence Ouverte n'impose aucune phrase et ne fournit ni avis de
    droit d'auteur ni exclusion de garantie. **Les attributs correspondants
    doivent être absents, et non vides** : une mention vide se lirait comme
    une mention, c'est la gradation déjà retenue pour `standard_name`."""
    attrs = global_attributes(
        _jeu(tmp_path),
        retrieval=_lignage(droits=_droits(license_id="etalab-2.0", license_url=None)),
    )

    assert attrs["license"] == "etalab-2.0", "sans URI, l'identifiant tient la place"
    assert attrs["contributor_name"] == "Un concedant"
    for absent in (
        "acknowledgement",
        "creator_url",
        "x10_copyright_notice",
        "x10_disclaimer",
        "x10_additional_terms",
    ):
        assert absent not in attrs


def test_chaque_mention_ecrite_figure_dans_la_liste_que_les_canaux_publient(tmp_path):
    """Un attribut de droits que le rédacteur écrit hors de la liste partagée
    serait perdu par le COG et par la description OGC API."""
    from x10_connectors.rights_attributes import CARRIED_ATTRIBUTES, RIGHTS_ATTRIBUTES

    droits = _droits(
        producer=Agent(name="Un producteur", roles=("producer",), url="https://exemple.invalid"),
        attribution="Une phrase [Year].",
        copyright_notice="Un avis.",
        disclaimer="Une exclusion.",
        additional_terms=("Un instrument.",),
    )
    lignage = _lignage(droits=droits, maj=datetime(2026, 11, 24, tzinfo=UTC))
    attrs = global_attributes(_prise_de_vue("2026-07-24T10:39:26"), retrieval=lignage)
    hors_cf = set(attrs) - {"Conventions", "source", "institution", "references"}
    assert hors_cf <= set(CARRIED_ATTRIBUTES)
    assert set(RIGHTS_ATTRIBUTES) <= set(attrs)


def test_un_droit_herite_du_fichier_decode_n_est_pas_reecrit(tmp_path):
    """Seule l'acquisition pose des droits : une licence héritée n'a été
    instruite par personne."""
    jeu = _jeu(tmp_path)
    jeu.attrs["license"] = "Access is restricted to approved users only"
    jeu.attrs["creator_name"] = "Quelqu'un"
    jeu.attrs["cdm_data_type"] = "Image"
    ecrit = write_netcdf(jeu, tmp_path / "sortie.nc", retrieval=_lignage(licence=None))
    with xr.open_dataset(ecrit) as relu:
        assert "license" not in relu.attrs
        assert "creator_name" not in relu.attrs
        assert "cdm_data_type" not in relu.attrs, "la forme vient du connecteur seul"


def _prise_de_vue(instant: str | None) -> xr.Dataset:
    coords = {} if instant is None else {"time": ((), np.datetime64(instant, "ns"))}
    return xr.Dataset({"red": (("y", "x"), np.zeros((2, 2), "float32"))}, coords=coords)


def test_l_annee_de_l_attribution_est_celle_de_l_acquisition_et_le_gabarit_reste(tmp_path):
    """L'avis Sentinel ne dit pas ce que désigne `[Year]` : X10 y lit l'année
    d'acquisition en UTC, et garde le gabarit lisible à côté."""
    droits = _droits(attribution="Contains modified Copernicus Sentinel data [Year]")
    attrs = global_attributes(
        _prise_de_vue("2023-12-31T23:30:00"), retrieval=_lignage(droits=droits)
    )
    assert attrs["acknowledgement"] == "Contains modified Copernicus Sentinel data 2023"
    assert attrs["x10_attribution_template"] == droits.attribution


def test_sans_instant_d_acquisition_l_attribution_a_trou_est_refusee(tmp_path):
    from x10_connectors.netcdf_cf import UnresolvedAttributionError

    droits = _droits(attribution="Contains modified Copernicus Sentinel data [Year]")
    with pytest.raises(UnresolvedAttributionError, match=r"\[Year\]|acquisition year"):
        global_attributes(_prise_de_vue(None), retrieval=_lignage(droits=droits))


def test_la_forme_declaree_par_le_connecteur_voyage_avec_le_fichier(tmp_path):
    lignage = _lignage().model_copy(update={"cdm_data_type": "Grid"})
    assert global_attributes(_jeu(tmp_path), retrieval=lignage)["cdm_data_type"] == "Grid"
    assert "cdm_data_type" not in global_attributes(_jeu(tmp_path), retrieval=_lignage())


def test_un_instrument_additionnel_n_est_jamais_taise(tmp_path):
    """Annoncer la seule licence quand un second instrument s'y ajoute
    déclarerait des conditions plus permissives que celles qui
    s'appliquent."""
    attrs = global_attributes(
        _jeu(tmp_path),
        retrieval=_lignage(droits=_droits(additional_terms=("Terms A", "Terms B"))),
    )
    assert "Terms A" in attrs["x10_additional_terms"]
    assert "Terms B" in attrs["x10_additional_terms"]


def test_sans_droits_le_comportement_anterieur_tient(tmp_path):
    """Un lignage qui ne porte pas de droits continue d'émettre sa licence
    telle quelle : l'ajout ne retire rien à ce qui existait."""
    attrs = global_attributes(_jeu(tmp_path), retrieval=_lignage())
    assert attrs["license"] == "etalab-2.0"
    assert "x10_license_id" not in attrs


def test_la_date_declaree_par_l_origine_voyage_avec_le_fichier(tmp_path):
    """La Licence Ouverte exige une date de dernière mise à jour. Le nom de
    l'attribut dit qu'elle vient du stockage, pas du producteur : surnommer
    cette valeur « date du producteur » serait affirmer plus qu'on ne sait."""
    maj = datetime(2026, 11, 24, 13, 15, 33, tzinfo=UTC)
    attrs = global_attributes(_jeu(tmp_path), retrieval=_lignage(maj=maj))
    assert attrs["x10_origin_last_modified"].startswith("2026-11-24T13:15:33")


def test_sans_date_declaree_l_attribut_est_absent(tmp_path):
    attrs = global_attributes(_jeu(tmp_path), retrieval=_lignage())
    assert "x10_origin_last_modified" not in attrs


def test_acdd_n_est_pas_declare(tmp_path):
    """Le nom `license` vient d'ACDD, mais nous n'émettons pas l'ensemble
    qu'ACDD exige : le déclarer serait prétendre à une conformité absente."""
    attrs = global_attributes(_jeu(tmp_path), retrieval=_lignage())
    assert "ACDD" not in attrs["Conventions"]


def test_une_trace_history_anterieure_est_preservee(tmp_path):
    jeu = _jeu(tmp_path)
    jeu.attrs["history"] = "ligne anterieure"
    attrs = global_attributes(jeu, retrieval=_lignage())
    # CF veut un journal **cumulatif** où les filtres *ajoutent* leur ligne :
    # la trace antérieure vient donc en tête, les nouvelles à la suite, dans
    # l'ordre chronologique.
    lignes = attrs["history"].splitlines()
    assert lignes[0] == "ligne anterieure"
    assert "retrieved" in lignes[1]
    assert "converted from GRIB2" in lignes[2]
    assert "normalised by" in lignes[3]


# --- Écriture ------------------------------------------------------------------


def test_le_fichier_s_ecrit_et_se_relit(tmp_path):
    jeu = _jeu(tmp_path)
    cible = write_netcdf(jeu, tmp_path / "sortie.nc", retrieval=_lignage())
    assert cible.exists()

    relu = xr.open_dataset(cible)
    try:
        assert set(relu.data_vars) == {"u", "v", "crs"}
        # Les valeurs sont comparées à plat : l'écriture remet l'axe temporel
        # en une seule dimension — voir `cf_shape` —, donc les formes
        # diffèrent sans qu'aucune valeur n'ait bougé.
        np.testing.assert_allclose(
            relu["u"].values.reshape(-1), jeu["u"].values.reshape(-1), atol=1e-5
        )
        assert relu["u"].attrs["units"] == "m s-1"
        assert relu["u"].attrs["standard_name"] == "eastward_wind"
        assert relu.attrs["license"] == "etalab-2.0"
        assert relu.attrs["Conventions"] == CONVENTIONS
    finally:
        relu.close()


def test_les_coordonnees_survivent_a_l_aller_retour(tmp_path):
    jeu = _jeu(tmp_path)
    cible = write_netcdf(jeu, tmp_path / "sortie.nc")
    relu = xr.open_dataset(cible)
    try:
        np.testing.assert_allclose(relu.latitude.values, jeu.latitude.values)
        np.testing.assert_allclose(relu.longitude.values, jeu.longitude.values)
        assert relu.longitude.attrs["units"] == "degrees_east"
    finally:
        relu.close()


def test_les_valeurs_manquantes_restent_manquantes(tmp_path):
    champs = [Field(category=0, number=0, missing=7, values=np.full(N, 280.0))]
    jeu = normalise(open_granule(granule(tmp_path / "trous.grib2", champs))[0])
    cible = write_netcdf(jeu, tmp_path / "trous.nc")
    relu = xr.open_dataset(cible)
    try:
        assert np.isnan(relu["t"].values).sum() == 7
    finally:
        relu.close()


def test_l_ecriture_cree_le_dossier_parent(tmp_path):
    cible = write_netcdf(_jeu(tmp_path), tmp_path / "a" / "b" / "sortie.nc")
    assert cible.exists()


def test_les_valeurs_explicites_l_emportent_sur_celles_du_lignage(tmp_path):
    attrs = global_attributes(
        _jeu(tmp_path),
        retrieval=_lignage(),
        title="Vent a 10 m, AROME 0,025",
        source="AROME 0.025 deg, Meteo-France",
        references="https://www.data.gouv.fr/datasets/paquets-arome-resolution-0-025deg",
    )
    assert attrs["title"] == "Vent a 10 m, AROME 0,025"
    assert attrs["source"] == "AROME 0.025 deg, Meteo-France"
    assert attrs["references"].startswith("https://")


def test_une_source_explicite_suffit_sans_lignage(tmp_path):
    attrs = global_attributes(_jeu(tmp_path), source="essai")
    assert attrs["source"] == "essai"
    assert "license" not in attrs


# --- Referentiel geodesique ----------------------------------------------------


def test_le_referentiel_est_decrit_et_non_suppose(tmp_path):
    """Le GRIB déclare une sphère de 6 371 229 m ; sans `grid_mapping`, le
    consommateur doit supposer, et rien ne l'avertit qu'il suppose."""
    mapping = grid_mapping(_jeu(tmp_path))
    assert mapping is not None
    assert mapping["grid_mapping_name"] == "latitude_longitude"
    assert mapping["earth_radius"] == 6371229.0
    assert "semi_major_axis" not in mapping


def test_la_variable_de_referentiel_voyage_avec_le_fichier(tmp_path):
    cible = write_netcdf(_jeu(tmp_path), tmp_path / "crs.nc")
    relu = xr.open_dataset(cible, decode_coords=False)
    try:
        assert relu[CRS_VARIABLE].attrs["earth_radius"] == 6371229.0
        for nom in ("u", "v"):
            assert relu[nom].attrs["grid_mapping"] == CRS_VARIABLE
    finally:
        relu.close()


def test_un_ellipsoide_est_decrit_par_ses_deux_axes(tmp_path):
    """WGS84 et les autres sphéroïdes n'ont pas de rayon unique : CF attend
    alors le couple d'axes, et non un `earth_radius` inventé."""
    jeu = _jeu(tmp_path)
    for var in jeu.data_vars.values():
        var.attrs.update(
            GRIB_shapeOfTheEarth=5,
            GRIB_earthIsOblate=1,
            GRIB_earthMajorAxis=6378137.0,
            GRIB_earthMinorAxis=6356752.314,
        )
        var.attrs.pop("GRIB_radius", None)
    mapping = grid_mapping(jeu)
    assert mapping is not None
    assert mapping["semi_major_axis"] == 6378137.0
    assert mapping["semi_minor_axis"] == 6356752.314
    assert "earth_radius" not in mapping


def test_le_wkt_decrit_la_sphere_sans_lui_preter_d_autorite(tmp_path):
    """Aucun code EPSG ne désigne la sphère de 6 371 229 m : en citer un,
    4326 par exemple, déclarerait un référentiel faux. pyproj et GDAL, qui
    servent QGIS, doivent relire la même figure."""
    import pyproj

    wkt = grid_mapping(_jeu(tmp_path))["crs_wkt"]  # type: ignore[index]
    crs = pyproj.CRS.from_wkt(str(wkt))
    assert crs.is_geographic
    assert crs.to_epsg() is None
    assert crs.ellipsoid.semi_major_metre == 6371229.0
    assert crs.ellipsoid.semi_minor_metre == 6371229.0
    assert crs.datum.name.startswith("Unspecified datum")
    assert "value 6" in crs.remarks


def test_le_wkt_d_un_ellipsoide_garde_ses_axes(tmp_path):
    import pyproj

    jeu = _jeu(tmp_path)
    for var in jeu.data_vars.values():
        var.attrs.update(
            GRIB_shapeOfTheEarth=4,
            GRIB_earthIsOblate=1,
            GRIB_earthMajorAxis=6378137.0,
            GRIB_earthMinorAxis=6356752.314,
        )
        var.attrs.pop("GRIB_radius", None)
    crs = pyproj.CRS.from_wkt(str(grid_mapping(jeu)["crs_wkt"]))  # type: ignore[index]
    assert crs.ellipsoid.semi_major_metre == 6378137.0
    assert abs(crs.ellipsoid.semi_minor_metre - 6356752.314) < 1e-3
    assert crs.to_epsg() is None


def test_la_valeur_8_n_a_pas_de_wkt_faute_de_forme_juste(tmp_path):
    """Une sphère dans le cadre WGS-84 : aucune forme WKT ne le dit sans rien
    ajouter, donc rien n'est écrit plutôt qu'un référentiel approché."""
    jeu = _jeu(tmp_path)
    for var in jeu.data_vars.values():
        var.attrs.update(GRIB_shapeOfTheEarth=8, GRIB_radius=6371200.0)
    mapping = grid_mapping(jeu)
    assert mapping is not None
    assert mapping["horizontal_datum_name"] == "WGS84"
    assert "crs_wkt" not in mapping


def test_le_wkt_voyage_avec_le_fichier_et_gdal_le_relit(tmp_path):
    import rasterio

    cible = write_netcdf(_jeu(tmp_path), tmp_path / "wkt.nc")
    with rasterio.open(f"netcdf:{cible}:u") as ds:
        assert ds.crs is not None
        assert "Unspecified datum based upon a sphere of radius 6371229 m" in ds.crs.to_wkt()
        assert ds.crs.to_epsg() is None


def test_le_marqueur_d_absence_d_eccodes_n_est_pas_pris_pour_un_rayon(tmp_path):
    """`INT32_MAX` signale une clé absente. Lu sans précaution il donnerait
    une Terre de 2 147 483 647 mètres, qu'aucun contrôle ne rattraperait."""
    jeu = _jeu(tmp_path)
    for var in jeu.data_vars.values():
        var.attrs["GRIB_radius"] = ECCODES_MISSING
    assert grid_mapping(jeu) is None


def test_sans_information_aucun_referentiel_n_est_invente(tmp_path):
    jeu = _jeu(tmp_path)
    for var in jeu.data_vars.values():
        for key in list(var.attrs):
            if key.startswith("GRIB_shapeOfTheEarth"):
                del var.attrs[key]
    assert grid_mapping(jeu) is None
    cible = write_netcdf(jeu, tmp_path / "sans.nc")
    relu = xr.open_dataset(cible, decode_coords=False)
    try:
        assert CRS_VARIABLE not in relu.variables
    finally:
        relu.close()


# --- Service reel --------------------------------------------------------------


@pytest.mark.network
def test_ecriture_depuis_un_paquet_reel(tmp_path):
    """Confirme que la table d'unites couvre un paquet entier.

    Les fixtures ne produisent que les unites qu'on leur demande ; seul un
    fichier reel dit si une unite echappe a la table."""
    from x10_connectors import MeteoFrancePntConnector, MeteoFrancePntRequest

    resultat = MeteoFrancePntConnector(
        tmp_path,
        MeteoFrancePntRequest(
            model="arome", grid="0025", packages=("SP1",), time_ranges=("00H06H",)
        ),
    ).fetch()
    assert resultat.retrieval is not None

    ecrits = 0
    types_vus: set[str] = set()
    for n, jeu in enumerate(open_granule(resultat.retrieval.artefacts[0])):
        decode = normalise(jeu)
        types_vus |= {
            str(v.attrs["GRIB_stepType"])
            for v in decode.data_vars.values()
            if "GRIB_stepType" in v.attrs
        }
        # Resout par variable : un jeu reel mele les traitements, ce que les
        # fixtures ne montraient pas.
        cell_methods(decode)
        assert grid_mapping(decode) is not None

        cible = write_netcdf(decode, tmp_path / f"sortie-{n}.nc", retrieval=resultat.retrieval)
        relu = xr.open_dataset(cible, decode_coords=False)
        try:
            assert relu.attrs["license"] == resultat.retrieval.license
            assert relu[CRS_VARIABLE].attrs["grid_mapping_name"] == "latitude_longitude"
            for var in relu.data_vars.values():
                assert "**" not in var.attrs.get("units", "")
                assert var.attrs.get("cell_methods", "time: point").startswith("time: ")
        finally:
            relu.close()
        ecrits += 1
    assert ecrits >= 1
    # Un paquet de surface reel porte instantanes, cumuls et maxima. Si l'un
    # disparait, c'est le producteur qui a change.
    assert {"instant", "accum", "max"} <= types_vus, types_vus


# --- Methodes de cellule -------------------------------------------------------

#: Table 4.10 du GRIB2, le `stepType` qu'ecCodes en tire, et la methode CF.
TRAITEMENTS = [
    (0, "avg", "time: mean"),
    (1, "accum", "time: sum"),
    (2, "max", "time: maximum"),
    (3, "min", "time: minimum"),
    (5, "rms", "time: root_mean_square"),
    (6, "sd", "time: standard_deviation"),
    (11, "sum", "time: sum"),
]


def _jeu_traite(tmp_path, code):
    champs = [Field(category=1, number=8, accumulation=3, statistic=code, step=s) for s in (3, 6)]
    return normalise(open_granule(granule(tmp_path / f"t{code}.grib2", champs))[0])


@pytest.mark.parametrize(("code", "step_type", "methode"), TRAITEMENTS)
def test_chaque_traitement_statistique_donne_sa_methode_cf(tmp_path, code, step_type, methode):
    jeu = _jeu_traite(tmp_path, code)
    assert {str(v.attrs["GRIB_stepType"]) for v in jeu.data_vars.values()} == {step_type}
    assert set(cell_methods(jeu).values()) == {methode}


def test_un_instantane_est_declare_comme_tel(tmp_path):
    """`time: point` n'est pas une formalité : c'est ce qui dit qu'il n'y a
    eu aucune agrégation, là où l'absence d'attribut ne dit rien."""
    assert set(cell_methods(_jeu(tmp_path)).values()) == {"time: point"}


def test_un_cumul_ne_peut_plus_passer_pour_un_instantane(tmp_path):
    """Le danger que cette table écarte.

    Décodés, un cumul et un instantané ont mêmes dimensions, même unité,
    mêmes coordonnées. Sans `cell_methods`, un consommateur moyenne des
    cumuls — la faute déjà écartée sur les directions de vent.
    """
    cible = write_netcdf(_jeu_traite(tmp_path, 1), tmp_path / "cumul.nc")
    relu = xr.open_dataset(cible, decode_coords=False)
    try:
        # Les vraies variables de données sont celles qui pointent vers le
        # référentiel ; `valid_time` remonte ici en variable faute de
        # décodage des coordonnées.
        methodes = {
            v.attrs.get("cell_methods")
            for v in relu.data_vars.values()
            if v.attrs.get("grid_mapping") == CRS_VARIABLE
        }
        assert methodes == {"time: sum"}
    finally:
        relu.close()


@pytest.mark.parametrize(("code", "step_type"), [(4, "diff"), (7, "cov"), (9, "ratio")])
def test_un_traitement_que_cf_ne_couvre_pas_n_emet_rien(tmp_path, code, step_type):
    """Recensé plutôt que rapproché de force d'une méthode voisine : `range`
    n'est pas une différence fin moins début, et CF n'a ni covariance ni
    rapport."""
    jeu = _jeu_traite(tmp_path, code)
    assert {str(v.attrs["GRIB_stepType"]) for v in jeu.data_vars.values()} == {step_type}
    assert cell_methods(jeu) == {}


def test_un_traitement_inconnu_interrompt_plutot_que_de_se_taire(tmp_path):
    """Se taire produirait un cumul qui se présente comme un instantané."""
    jeu = _jeu(tmp_path)
    for var in jeu.data_vars.values():
        var.attrs["GRIB_stepType"] = "sorcellerie"
    with pytest.raises(UnknownStatisticalProcessingError, match="Unknown GRIB"):
        cell_methods(jeu)


def test_des_traitements_meles_dans_un_jeu_sont_resolus_un_a_un(tmp_path):
    """Le cas que les fixtures ne montraient pas, et qu'un fichier réel a
    révélé.

    On pouvait croire `cfgrib` capable de séparer les traitements
    statistiques, puisqu'il éclate un paquet en plusieurs jeux. Il groupe en
    fait par **forme d'hypercube**. Mesuré le 08/10/2026 sur un paquet AROME
    de surface : un même jeu réunit quatre champs cumulés et un instantané.
    """
    jeu = _jeu(tmp_path)
    noms = sorted(jeu.data_vars)
    jeu[noms[0]].attrs["GRIB_stepType"] = "accum"
    jeu[noms[1]].attrs["GRIB_stepType"] = "instant"
    assert cell_methods(jeu) == {noms[0]: "time: sum", noms[1]: "time: point"}


def test_une_variable_sans_traitement_declare_n_emet_rien(tmp_path):
    jeu = _jeu(tmp_path)
    for var in jeu.data_vars.values():
        var.attrs.pop("GRIB_stepType", None)
    assert cell_methods(jeu) == {}


def test_toutes_les_methodes_emises_sont_au_tableau_de_cf():
    """Ensemble fermé, vérifié dans son intégralité contre le tableau E.1
    du standard, lu le 08/10/2026."""
    tableau_e1 = {
        "point",
        "sum",
        "anomaly_wrt",
        "maximum",
        "maximum_absolute_value",
        "median",
        "mid_range",
        "minimum",
        "minimum_absolute_value",
        "mean",
        "mean_absolute_value",
        "mean_of_upper_decile",
        "mode",
        "range",
        "root_mean_square",
        "standard_deviation",
        "sum_of_squares",
        "variance",
    }
    for methode in CELL_METHODS.values():
        axe, nom = methode.split(": ")
        assert axe == "time"
        assert nom in tableau_e1, f"{nom!r} absent du tableau E.1"


def test_aucune_methode_n_est_declaree_hors_de_l_axe_temporel(tmp_path):
    """Seul le temps se traduit depuis le GRIB. Une méthode spatiale cesse
    d'être vraie dès que le producteur rééchantillonne — ce que tous font."""
    assert DECLARABLE_AXES == ("time",)
    for methode in CELL_METHODS.values():
        assert methode.split(": ")[0] in DECLARABLE_AXES


def test_une_methode_heritee_est_retiree_et_non_recopiee(tmp_path):
    """Le vrai danger n'est pas d'émettre `area:`, c'est de le **recopier**.

    Un attribut hérité est une affirmation dont personne n'a vérifié qu'elle
    tient encore après le traitement subi.
    """
    jeu = _jeu_traite(tmp_path, 4)  # `diff`, sans équivalent CF : rien à émettre
    for var in jeu.data_vars.values():
        var.attrs["cell_methods"] = "area: mean"
    cible = write_netcdf(jeu, tmp_path / "herite.nc")
    relu = xr.open_dataset(cible, decode_coords=False)
    try:
        for v in relu.data_vars.values():
            if v.attrs.get("grid_mapping") == CRS_VARIABLE:
                assert "cell_methods" not in v.attrs
    finally:
        relu.close()


# --- Periode d'agregation : bornes de coordonnee -------------------------------


def _jeu_fenetres(tmp_path, champs, nom):
    return normalise(open_granule(granule(tmp_path / f"{nom}.grib2", champs))[0])


def test_la_remise_en_forme_ramene_a_quatre_dimensions(tmp_path):
    """CF n'admet des bornes à deux sommets que sur une coordonnée **1D**.

    La chaîne rend `(time, step, …)`, donc un `valid_time` bidimensionnel.
    Réduire l'axe de réseau en coordonnée scalaire conserve la date sans
    coûter une dimension.
    """
    avant = _jeu(tmp_path)
    assert next(iter(avant.data_vars.values())).ndim == 5
    apres = cf_shape(avant)
    v = next(iter(apres.data_vars.values()))
    assert v.dims == ("valid_time", "heightAboveGround", "latitude", "longitude")
    assert apres["valid_time"].ndim == 1
    assert apres["time"].ndim == 0, "la date de réseau doit rester, en scalaire"


def test_la_remise_en_forme_ne_perd_pas_la_date_de_reseau(tmp_path):
    avant = _jeu(tmp_path)
    apres = cf_shape(avant)
    assert apres["time"].values == avant["time"].values[0]


def test_un_jeu_a_plusieurs_reseaux_reste_intact(tmp_path):
    """Réduire serait alors une **perte**. Nos granules n'appartiennent qu'à
    un réseau, mais le code ne doit pas le supposer."""
    import numpy as np
    import xarray as xr

    deux = xr.Dataset(
        {"x": (("time", "step", "y"), np.zeros((2, 3, 4)))},
        coords={
            "time": np.array(["2026-10-08T00", "2026-10-08T12"], dtype="datetime64[ns]"),
            "step": np.arange(3),
        },
    )
    assert cf_shape(deux) is deux


def test_une_fenetre_glissante_donne_des_bornes_glissantes(tmp_path):
    """Les maxima de rafale portent sur l'heure écoulée."""
    champs = [Field(category=1, number=8, accumulation=1, step=n) for n in (0, 1, 2)]
    bornes = time_bounds(cf_shape(_jeu_fenetres(tmp_path, champs, "glissant")))
    assert bornes is not None
    ecarts = {(f - d).astype("timedelta64[h]").astype(int) for d, f in bornes}
    assert ecarts == {1}, "chaque fenêtre couvre une heure"
    assert bornes[0][1] == bornes[1][0], "les fenêtres sont jointives"


def test_une_fenetre_cumulative_donne_des_bornes_croissantes(tmp_path):
    """Les cumuls courent depuis le début du réseau : c'est le piège de
    lecture que ces bornes lèvent."""
    champs = [Field(category=1, number=8, accumulation=n, step=0) for n in (1, 2, 3)]
    bornes = time_bounds(cf_shape(_jeu_fenetres(tmp_path, champs, "cumul")))
    assert bornes is not None
    assert len({d for d, _ in bornes}) == 1, "toutes partent de la même origine"
    ecarts = sorted((f - d).astype("timedelta64[h]").astype(int) for d, f in bornes)
    assert ecarts == [1, 2, 3]


def test_un_instantane_n_a_pas_de_bornes(tmp_path):
    """Une valeur ponctuelle n'a pas d'étendue, et `time: point` le dit."""
    assert time_bounds(cf_shape(_jeu(tmp_path))) is None


def test_la_longueur_vient_de_la_coordonnee_et_non_de_l_attribut(tmp_path):
    """`cfgrib` prend l'attribut au **premier message** : sur des fenêtres
    variables il rendrait une seule valeur, et les bornes seraient fausses
    partout sauf à la première échéance."""
    champs = [Field(category=1, number=8, accumulation=n, step=0) for n in (1, 2, 3)]
    jeu = _jeu_fenetres(tmp_path, champs, "variable")
    assert list(jeu["lengthOfTimeRange"].values) == [1, 2, 3]

    # Et l'attribut n'est **pas** remonté, délibérément : `cfgrib` le prend
    # au premier message, donc il vaudrait 1 pour ces trois fenêtres. Un
    # attribut juste à une échéance sur trois est pire qu'une absence, car
    # rien ne signale qu'il ne vaut que là.
    attrs = next(iter(jeu.data_vars.values())).attrs
    assert "GRIB_lengthOfTimeRange" not in attrs


def test_une_unite_d_intervalle_non_representable_interrompt(tmp_path):
    """Les mois et les années n'ont pas de durée fixe : en faire des bornes
    produirait une fenêtre fausse selon la date."""
    champs = [Field(category=1, number=8, accumulation=1, step=n) for n in (0, 1)]
    jeu = cf_shape(_jeu_fenetres(tmp_path, champs, "unite"))
    for var in jeu.data_vars.values():
        var.attrs["GRIB_indicatorOfUnitForTimeRange"] = 3  # mois
    with pytest.raises(UnrepresentableIntervalError, match=r"table 4\.4"):
        time_bounds(jeu)


def test_des_unites_melees_interrompent(tmp_path):
    champs = [Field(category=1, number=8, accumulation=1, step=n) for n in (0, 1)]
    jeu = cf_shape(_jeu_fenetres(tmp_path, champs, "melees"))
    for i, var in enumerate(jeu.data_vars.values()):
        var.attrs["GRIB_indicatorOfUnitForTimeRange"] = (1, 0)[i % 2]
    if len(jeu.data_vars) > 1:
        with pytest.raises(UnrepresentableIntervalError, match="Mixed interval units"):
            time_bounds(jeu)


def test_le_fichier_porte_ses_bornes_et_les_designe(tmp_path):
    champs = [Field(category=1, number=8, accumulation=n, step=0) for n in (1, 2, 3)]
    cible = write_netcdf(_jeu_fenetres(tmp_path, champs, "ecrit"), tmp_path / "b.nc")
    relu = xr.open_dataset(cible, decode_coords=False)
    try:
        assert relu["valid_time"].attrs["bounds"] == f"valid_time{BOUNDS_SUFFIX}"
        assert relu[f"valid_time{BOUNDS_SUFFIX}"].shape == (3, 2)
    finally:
        relu.close()


# --- Format et compression -----------------------------------------------------


def test_la_sortie_est_compressee_par_defaut(tmp_path):
    import netCDF4

    cible = write_netcdf(_jeu(tmp_path), tmp_path / "zip.nc")
    ds = netCDF4.Dataset(cible)
    try:
        assert ds.variables["u"].filters()["zlib"] is True
    finally:
        ds.close()


def test_la_compression_se_desactive(tmp_path):
    import netCDF4

    cible = write_netcdf(_jeu(tmp_path), tmp_path / "brut.nc", compress=0)
    ds = netCDF4.Dataset(cible)
    try:
        assert ds.variables["u"].filters()["zlib"] is False
    finally:
        ds.close()


def test_la_sortie_ne_contient_aucun_groupe(tmp_path):
    """Seule incompatibilité que CDO nomme avec le modèle de données
    classique. `xarray` n'en écrit pas, mais c'est une propriété du fichier
    produit, pas une intention — donc on la vérifie."""
    import netCDF4

    cible = write_netcdf(_jeu(tmp_path), tmp_path / "plat.nc")
    ds = netCDF4.Dataset(cible)
    try:
        assert ds.groups == {}
    finally:
        ds.close()


# --- Ce qu'un consommateur retrouve dans le fichier ----------------------------


def _ecrit_cumuls(tmp_path):
    import netCDF4

    champs = [Field(category=1, number=8, accumulation=n, step=0) for n in (1, 2, 3)]
    cible = write_netcdf(_jeu_fenetres(tmp_path, champs, "attrs"), tmp_path / "a.nc")
    return netCDF4.Dataset(cible)


def test_la_remise_en_forme_ne_perd_aucun_attribut_temporel(tmp_path):
    """Le point d'attention : `squeeze` et `swap_dims` peuvent dépouiller une
    coordonnée en silence. Un consommateur qui n'exploiterait ni les bornes
    ni la longueur de fenêtre doit malgré tout savoir ce qu'il lit.
    """
    ds = _ecrit_cumuls(tmp_path)
    try:
        assert ds.variables["valid_time"].standard_name == "time"
        assert ds.variables["valid_time"].bounds == f"valid_time{BOUNDS_SUFFIX}"
        # La date de réseau survit en scalaire, et se décrit elle-même.
        assert ds.variables["time"].standard_name == "forecast_reference_time"
        assert ds.variables["time"].dimensions == ()
        # L'échéance reste lisible le long de l'axe de validité.
        assert ds.variables["step"].standard_name == "forecast_period"
    finally:
        ds.close()


def test_la_longueur_de_fenetre_est_etiquetee(tmp_path):
    """`cfgrib` la remonte en nombre nu : sans libellé ni unité, un lecteur y
    verrait un entier sans signification."""
    ds = _ecrit_cumuls(tmp_path)
    try:
        v = ds.variables["lengthOfTimeRange"]
        assert "aggregation window" in v.long_name
        assert v.units == "hours"
    finally:
        ds.close()


def test_les_bornes_n_ont_pas_d_unite_propre(tmp_path):
    """CF veut qu'une variable de bornes **hérite** de sa coordonnée.

    Une unité propre y est dangereuse : un encodage indépendant leur a donné,
    une fois, une époque décalée d'une heure de celle de la coordonnée.
    """
    ds = _ecrit_cumuls(tmp_path)
    try:
        assert "units" not in ds.variables[f"valid_time{BOUNDS_SUFFIX}"].ncattrs()
        assert ds.variables["valid_time"].units
    finally:
        ds.close()


def test_aucune_coordonnee_ne_porte_de_valeur_de_remplissage(tmp_path):
    """CF n'admet pas de valeur manquante dans une coordonnée, et `xarray` en
    pose une d'office sur toute variable flottante."""
    ds = _ecrit_cumuls(tmp_path)
    try:
        for nom in ("valid_time", "step", "latitude", "longitude"):
            assert "_FillValue" not in ds.variables[nom].ncattrs(), nom
    finally:
        ds.close()


# --- Lignage : production contre acquisition -----------------------------------


def test_la_source_decrit_la_production_telle_que_declaree(tmp_path):
    """CF : « the method of production of the original data ». La fonction
    lit les tables 1.3 et 4.3, et rien de plus."""
    texte = production_source(_jeu(tmp_path))
    assert texte is not None
    assert texte.startswith("operational ")
    assert "centre lfpw" in texte


def test_le_code_de_processus_local_est_cite_jamais_traduit(tmp_path):
    """`generatingProcessIdentifier` est **local au centre** : aucune table
    publique ne le traduit, et ecCodes ne sait pas le rendre littéralement.
    En déduire « AROME » serait une interprétation."""
    texte = production_source(_jeu(tmp_path))
    assert texte is not None
    assert "generating process 128" in texte


def test_un_code_de_table_inconnu_n_est_pas_traduit(tmp_path):
    """Mieux vaut taire un type de processus qu'en inventer un."""
    jeu = _jeu(tmp_path)
    for var in jeu.data_vars.values():
        var.attrs["GRIB_typeOfGeneratingProcess"] = 200  # réservé à un usage local
    texte = production_source(jeu)
    assert texte is not None
    assert "analysis" not in texte and "forecast" not in texte
    assert "centre lfpw" in texte, "le reste du lignage subsiste"


def test_une_source_explicite_l_emporte_sur_la_lecture(tmp_path):
    """Le jour où le catalogue saura dire « AROME 0,025° », il le passera."""
    attrs = global_attributes(_jeu(tmp_path), source="AROME 0.025 deg, Meteo-France")
    assert attrs["source"] == "AROME 0.025 deg, Meteo-France"


def test_sans_rien_de_declare_aucune_source_n_est_forgee(tmp_path):
    jeu = _jeu(tmp_path)
    for var in jeu.data_vars.values():
        for key in list(var.attrs):
            if key.startswith("GRIB_"):
                del var.attrs[key]
    jeu.attrs.pop("GRIB_centre", None)
    jeu.attrs.pop("GRIB_centreDescription", None)
    assert production_source(jeu) is None


# --- Grandeurs circulaires -----------------------------------------------------


@pytest.mark.parametrize(
    "nom_standard",
    [
        "sea_surface_wave_from_direction",
        "sea_surface_wave_to_direction",
        "wind_from_direction",
    ],
)
def test_un_relevement_est_reconnu_circulaire(nom_standard):
    assert is_circular(nom_standard)


@pytest.mark.parametrize(
    "nom_standard",
    [
        "sea_surface_wave_significant_height",
        "sea_surface_wave_directional_spread",
        "air_temperature",
        None,
        42,
    ],
)
def test_ce_qui_n_est_pas_un_relevement_ne_l_est_pas(nom_standard):
    """`directional_spread` est une dispersion d'angles, pas un relèvement :
    elle s'additionne."""
    assert not is_circular(nom_standard)


def test_une_direction_ecrite_porte_son_avertissement(tmp_path):
    """CF n'offre rien de plus structuré qu'un commentaire ; au moins est-il
    posé, et dit-il pourquoi."""
    champs = [
        Field(discipline=10, category=0, number=14, level_type=1, level=0, values=np.zeros(N))
    ]
    jeu = normalise(open_granule(granule(tmp_path / "mwd.grib2", champs))[0])
    cible = tmp_path / "mwd.nc"
    write_netcdf(jeu, cible)

    import netCDF4

    with netCDF4.Dataset(cible) as nc:
        direction = next(
            v
            for v in nc.variables.values()
            if getattr(v, "standard_name", None) == "sea_surface_wave_from_direction"
        )
        assert direction.comment == CIRCULAR_COMMENT
        assert direction.units == "degree"


def test_un_champ_scalaire_ne_porte_aucun_avertissement(tmp_path):
    """Un commentaire sur tout est un commentaire qu'on ne lit plus."""
    champs = [Field(category=0, number=0, level=2, values=np.zeros(N))]
    jeu = normalise(open_granule(granule(tmp_path / "t2m.grib2", champs))[0])
    cible = tmp_path / "t2m.nc"
    write_netcdf(jeu, cible)

    import netCDF4

    with netCDF4.Dataset(cible) as nc:
        for nom, v in nc.variables.items():
            assert CIRCULAR_COMMENT not in getattr(v, "comment", ""), nom


def test_les_deux_tables_de_methodes_sont_disjointes():
    """Un `stepType` présent des deux côtés gagnerait **en silence**.

    `cell_method` consulte `WITHOUT_CELL_METHOD` **avant** `CELL_METHODS` :
    une entrée dans les deux ne produirait donc aucune méthode, et un cumul
    se présenterait comme un instantané — la faute même que ce module existe
    pour éviter. Rien ne le vérifiait.
    """
    communs = sorted(WITHOUT_CELL_METHOD & set(CELL_METHODS))
    assert communs == [], (
        f"`stepType` présent dans les deux tables : {communs}. "
        "`WITHOUT_CELL_METHOD` étant consulté en premier, la méthode de "
        "`CELL_METHODS` serait ignorée sans un mot."
    )


# --- Ce que la sortie doit dire d'elle-même -----------------------------------


def _jeu_temperature(tmp_path):
    return _jeu(tmp_path, [Field(category=0, number=0, values=np.full(N, 288.0))])


def test_une_temperature_declare_son_echelle(tmp_path):
    """Sans `units_metadata`, CF 1.11 prescrit de supposer `temperature:
    unknown`, donc une conversion d'échelle **non garantie**. L'absence
    affirme ; le fichier doit dire ce qu'il en est."""
    jeu = _jeu_temperature(tmp_path)
    assert units_metadata(jeu["t"].attrs) == UNITS_METADATA_ON_SCALE


def test_une_difference_de_temperature_ne_declare_pas_d_echelle():
    """Le seul cas où une grandeur en kelvins n'est pas sur une échelle, et
    que rien d'autre ne signalerait : CF ne couvre pas ce `stepType`, qui est
    recensé à `WITHOUT_CELL_METHOD`."""
    assert units_metadata({"units": "K", "GRIB_stepType": STEP_TYPE_DIFFERENCE}) is None


def test_une_grandeur_sans_kelvin_ne_declare_pas_d_echelle():
    assert units_metadata({"units": "m s-1"}) is None
    assert units_metadata({}) is None


def test_la_sortie_porte_la_version_de_notre_outillage(tmp_path):
    """**Le défaut que le redressement des noms cumulés avait créé.**

    `GRIB_tablesVersion` dit la version des tables du producteur ; rien ne
    disait la nôtre. Deux fichiers écrits depuis le même granule à six mois
    d'écart peuvent porter deux `standard_name` différents, et le lecteur
    doit pouvoir dire lequel de nous ou du producteur a bougé — c'est la
    règle d'`InventorySource`, appliquée à la sortie.
    """
    import netCDF4

    cible = write_netcdf(_jeu_temperature(tmp_path), tmp_path / "trace.nc")
    with netCDF4.Dataset(cible) as lu:
        histoire = lu.getncattr("history")
    assert cf_tables_revision() in histoire
    assert "x10 cf tables " in histoire


def test_l_empreinte_des_tables_suit_leur_contenu():
    """Dérivée plutôt que tenue à la main : une version qu'un mainteneur doit
    penser à incrémenter ne l'est pas."""
    avant = cf_tables_revision()
    CF_ACCUMULATED["un_nom_de_test_flux"] = "un_nom_de_test_amount"
    try:
        cf_tables_revision.cache_clear()
        assert cf_tables_revision() != avant
    finally:
        del CF_ACCUMULATED["un_nom_de_test_flux"]
        cf_tables_revision.cache_clear()
    assert cf_tables_revision() == avant


def test_la_quantification_subie_voyage_en_attribut(tmp_path):
    """La sortie est en `float32` ; rien n'y dirait sans ces clés que la
    donnée ne porte que douze bits. Elles sont émises **hors** de CF § 8.4,
    dont aucun des quatre algorithmes n'est l'empaquetage du GRIB2."""
    import netCDF4

    cible = write_netcdf(_jeu_temperature(tmp_path), tmp_path / "quantification.nc")
    with netCDF4.Dataset(cible) as lu:
        attrs = set(lu.variables["t"].ncattrs())
    assert {"GRIB_bitsPerValue", "GRIB_packingType", "GRIB_bitmapPresent"} <= attrs
    assert "quantization" not in attrs, "CF § 8.4 ne décrit pas l'empaquetage du GRIB2"


def test_une_unite_intraduisible_ne_se_declare_pas_sans_dimension(tmp_path):
    """CF § 3.1 : « a variable with no units attribute is assumed to be
    dimensionless ». Retirer l'unité **affirme** ; le nom standard part donc
    avec elle, et un commentaire nomme l'unité d'origine."""
    jeu = _jeu_temperature(tmp_path)
    jeu["t"].attrs["units"] = "parsecs par fortnight"

    sortie = convert_units(jeu, strict=False)

    assert "units" not in sortie["t"].attrs
    assert "standard_name" not in sortie["t"].attrs
    assert "parsecs par fortnight" in sortie["t"].attrs["comment"]


# --- Ce qui aurait levé, et qui ne lève plus ---------------------------------


def test_une_table_de_codes_n_a_pas_d_unite():
    """Une **règle** plutôt qu'une liste : huit orthographes de « Code table »
    circulent, et seule la 4.201 était traitée. La forme est celle d'ecCodes,
    elle est stable, une énumération rouillerait."""
    assert udunits("(Code table 4.201)") is None
    assert udunits("(Code table 4.222)") is None
    assert udunits("(Code table 4.5)") is None
    assert udunits("~") is None


def test_les_familles_mecaniques_ne_levent_plus():
    """**Mesuré** : 42 chaînes qu'ecCodes émet n'avaient aucune entrée,
    couvrant 127 triplets sur 451 — 28 %. Une source nouvelle avait plus
    d'une chance sur quatre de bloquer l'écriture sur une traduction purement
    mécanique."""
    assert udunits("Numeric") == "1"
    assert udunits("Proportion") == "1"
    assert udunits("radians") == "rad"
    assert udunits("kg m**-3") == "kg m-3"
    assert udunits("Bq m**-3") == "Bq m-3"


def test_le_metre_geopotentiel_leve_toujours():
    """`gpm` vers `m` passerait la validation d'UDUNITS et serait **faux**.
    C'est la faute corrigée sur `(0, 3, 6)` : une unité qui se convertit n'est
    pas une unité qui veut dire la même chose."""
    with pytest.raises(UnconvertibleUnitError):
        udunits("gpm")


def test_le_mode_est_traduit_et_la_mediane_ne_l_est_pas():
    """Les deux figurent au tableau E.1 de CF et à la table 4.10 de l'OMM,
    mais ecCodes n'expose que le premier : poser le traitement 13 fait lever
    à la lecture de `stepType`. Une entrée pour la médiane serait du code
    mort."""
    assert CELL_METHODS["mode"] == "time: mode"
    assert "median" not in CELL_METHODS
    assert "median" not in WITHOUT_CELL_METHOD


def test_le_datum_n_est_emis_que_s_il_est_declare():
    """Le code 8 de la table 3.2 est le seul qui nomme un datum ; le code 6,
    le nôtre, ne dit rien. Supposer à la place du producteur serait la faute
    que `grid_mapping` corrige déjà en rendant `None`."""
    from x10_connectors.netcdf_cf import _datum

    assert _datum({"GRIB_shapeOfTheEarth": "8"}) == {"horizontal_datum_name": "WGS84"}
    assert _datum({"GRIB_shapeOfTheEarth": "6"}) == {}
    assert _datum({}) == {}


def test_chaque_regle_de_retrait_ecrit_une_ligne_history(tmp_path):
    """CF n'a que `history` pour dire une modification : une ligne par règle."""
    exclusions = (
        Exclusion(name="GRIB2 (0, 2, 1)", rule=ExclusionRule.DERIVED_FROM_COMPONENTS),
        Exclusion(name="GRIB2 (0, 2, 0)", rule=ExclusionRule.DERIVED_FROM_COMPONENTS),
        Exclusion(name="kappa0", rule=ExclusionRule.OUTSIDE_SERVED_QUANTITIES),
    )
    cible = write_netcdf(
        _jeu(tmp_path), tmp_path / "sortie.nc", retrieval=_lignage(), exclusions=exclusions
    )
    with xr.open_dataset(cible) as ds:
        toutes = ds.attrs["history"].splitlines()
    lignes = [ligne for ligne in toutes if "excluded" in ligne]
    # Les retraits viennent **après** la normalisation qui les décide.
    assert toutes[-2:] == lignes
    assert len(lignes) == 2
    assert lignes[0].endswith(
        f"excluded GRIB2 (0, 2, 0), GRIB2 (0, 2, 1) (rule derived_from_components) by {AGENT}"
    )
    assert "excluded kappa0 (rule outside_served_quantities)" in lignes[1]


# --- Déterminisme des octets : ce que l'instant seul fait varier ---------------


def test_a_instant_fige_deux_ecritures_rendent_les_memes_octets(tmp_path, monkeypatch):
    """NetCDF — deux écritures du même jeu ne diffèrent que par l'horodatage.

    Mesuré par `T-19` le 14/12/2026 : deux exécutions du même ordre rendent la
    même donnée et six empreintes différentes. La sonde de cet essai compare
    attributs et valeurs, **jamais les octets** : elle ne pouvait donc pas dire
    si l'horodatage est le *seul* écart, ni si la disposition interne du
    conteneur en introduit un autre. Ce test le dit, et il est la forme
    exécutable de la question (C9).

    Un échec ici ne se corrige pas en relâchant l'assertion : il **nomme** ce
    qui, en plus de l'instant, varie d'une écriture à l'autre.
    """
    import x10_connectors.netcdf_cf as netcdf_cf

    monkeypatch.setattr(netcdf_cf, "_maintenant", lambda: "2026-12-15 00:00:00 UTC")
    jeu = _jeu(tmp_path)
    cible = tmp_path / "sortie.nc"

    write_netcdf(jeu, cible, retrieval=_lignage())
    premiere = hashlib.sha256(cible.read_bytes()).hexdigest()
    cible.unlink()
    write_netcdf(jeu, cible, retrieval=_lignage())
    seconde = hashlib.sha256(cible.read_bytes()).hexdigest()

    assert premiere == seconde
