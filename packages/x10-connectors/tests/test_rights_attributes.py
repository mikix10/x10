"""Attributs globaux NetCDF-CF de droits, de provenance et de forme, source par source.

La liste est celle que trois canaux publient ; chaque source y apporte ses
droits instruits et la forme de ce qu'elle rapporte.
"""

from __future__ import annotations

import importlib
import pkgutil

import pytest

import x10_connectors
from x10_connectors.rights_attributes import (
    CARRIED_ATTRIBUTES,
    FORM_ATTRIBUTES,
    INSTRUCTED_RIGHTS,
    PROVENANCE_ATTRIBUTES,
    RIGHTS_ATTRIBUTES,
    missing_rights,
)


def _sources() -> list[str]:
    """Les modules de source : ceux qui déclarent `SOURCE_NAME`."""
    noms = []
    for info in pkgutil.iter_modules(x10_connectors.__path__):
        module = importlib.import_module(f"x10_connectors.{info.name}")
        if hasattr(module, "SOURCE_NAME"):
            noms.append(info.name)
    return sorted(noms)


def test_les_six_sources_sont_trouvees() -> None:
    """Un contrôle qui ne parcourt rien passe : le compte est fixé."""
    assert len(_sources()) == 6


@pytest.mark.parametrize("nom", _sources())
def test_chaque_source_declare_sa_forme_et_ses_droits(nom: str) -> None:
    """Une source sans forme serait refusée au COG ; sans droits, partout."""
    module = importlib.import_module(f"x10_connectors.{nom}")
    assert module.CDM_DATA_TYPE in ("Grid", "Image")
    assert module.SOURCE_RIGHTS is not None
    assert module.SOURCE_RIGHTS.license_id == module.SOURCE_LICENSE


def test_les_grilles_de_modele_et_les_images_sont_nommees_par_leur_forme() -> None:
    """La forme, pas le domaine : GOES est de la météo, et une image."""
    formes = {
        nom: importlib.import_module(f"x10_connectors.{nom}").CDM_DATA_TYPE for nom in _sources()
    }
    assert formes == {
        "copernicus_dem": "Image",
        "copernicus_sentinel2": "Image",
        "ecmwf_ifs": "Grid",
        "meteofrance_pnt": "Grid",
        "nasa_hls": "Image",
        "noaa_goes": "Image",
    }


def test_les_trois_listes_sont_disjointes_et_reunies() -> None:
    familles = (RIGHTS_ATTRIBUTES, PROVENANCE_ATTRIBUTES, FORM_ATTRIBUTES)
    assert sum(len(f) for f in familles) == len(set(CARRIED_ATTRIBUTES))
    assert set(INSTRUCTED_RIGHTS) <= set(RIGHTS_ATTRIBUTES)


def test_il_manque_ce_qui_est_absent_ou_vide() -> None:
    assert missing_rights({"license": "CC0-1.0", "x10_license_id": ""}) == (
        "x10_license_id",
        "contributor_name",
        "contributor_role",
    )
    assert missing_rights(dict.fromkeys(INSTRUCTED_RIGHTS, "x")) == ()
