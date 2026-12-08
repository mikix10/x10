"""Les attributs globaux de droits et de provenance, nommés une seule fois.

**Une liste, trois lecteurs.** Le rédacteur NetCDF les écrit, le COG les
recopie, la description OGC API les publie. Trois listes tenues à la main
divergeaient : le COG perdait l'exclusion de garantie, l'avis de droit
d'auteur et l'adresse du créateur, et `history` n'était publié par aucune
réponse OGC API. Or ces canaux sont des distributions d'une même donnée, et
DCAT 3 §6.8.5 déconseille des droits qui divergent d'une distribution à
l'autre (« this can create legal conflicts »).

Le module ne dépend de rien : l'API l'importe sans la pile scientifique.
"""

from __future__ import annotations

from collections.abc import Mapping

#: Ce qu'une licence oblige à conserver, tel que le rédacteur l'écrit. Ils ne
#: viennent que de l'acquisition, jamais d'un attribut hérité du fichier
#: décodé : le rédacteur retire ceux qu'il trouverait déjà posés.
RIGHTS_ATTRIBUTES = (
    "license",
    "x10_license_id",
    "creator_name",
    "creator_url",
    "contributor_name",
    "contributor_role",
    "acknowledgement",
    "x10_attribution_template",
    "x10_copyright_notice",
    "x10_disclaimer",
    "x10_additional_terms",
    "x10_origin_last_modified",
)

#: Le rôle sous lequel le concédant est écrit en `contributor_role`. ACDD
#: recommande le vocabulaire ISO 19115-1 `CI_RoleCode`, qui n'a pas de
#: « licensor » ; `rightsHolder` y est la « party owning or managing rights
#: over the resource », ce qu'est un concédant.
LICENSOR_ROLE = "rightsHolder"

#: Les attributs sans lesquels les droits d'un fichier ne sont pas instruits :
#: une licence, son identifiant, et qui l'accorde. Le rédacteur ne les écrit
#: que depuis des `Rights` ; un fichier qui en manque un n'est pas exposé.
INSTRUCTED_RIGHTS = ("license", "x10_license_id", "contributor_name", "contributor_role")


def missing_rights(attributes: Mapping[str, object]) -> tuple[str, ...]:
    """Les attributs de `INSTRUCTED_RIGHTS` absents ou vides, dans leur ordre."""
    return tuple(name for name in INSTRUCTED_RIGHTS if not attributes.get(name))


def rights_refusal(name: str, attributes: Mapping[str, object]) -> str | None:
    """Pourquoi un fichier n'est pas exposé faute de droits, ou `None`.

    **Deux cas, deux messages.** Un fichier écrit avant le 07/12/2026 porte
    des droits instruits — `x10_license_id`, le concédant en `creator_name`
    — mais pas encore `contributor_*` : le dire « non instruit » serait faux,
    il est d'une écriture antérieure, et se ré-acquiert.
    """
    missing = missing_rights(attributes)
    if not missing:
        return None
    earlier = (
        attributes.get("x10_license_id")
        and attributes.get("creator_name")
        and set(missing) <= {"contributor_name", "contributor_role"}
    )
    if earlier:
        return (
            f"{name}: written before contributor_name and contributor_role "
            "(07/12/2026); its licensor is not stated apart from its creator, "
            "and it is not exposed until re-acquired."
        )
    return (
        f"{name}: rights not instructed (no {', '.join(missing)}); "
        "data without instructed rights is not exposed."
    )


#: D'où vient la donnée, et ce qu'elle a subi. La mention de licence que
#: porte le fichier d'origine en fait partie : X10 ne la reprend pas comme
#: licence (X10-DIV-0027), mais la garde lisible.
PROVENANCE_ATTRIBUTES = ("title", "history", "x10_source_license_statement")

#: La forme de la donnée, `Grid` ou `Image` (ACDD 1.3, `cdm_data_type`).
FORM_ATTRIBUTES = ("cdm_data_type",)

#: Ce que chaque canal de diffusion porte, à l'identique.
CARRIED_ATTRIBUTES = RIGHTS_ATTRIBUTES + PROVENANCE_ATTRIBUTES + FORM_ATTRIBUTES

__all__ = [
    "CARRIED_ATTRIBUTES",
    "FORM_ATTRIBUTES",
    "INSTRUCTED_RIGHTS",
    "LICENSOR_ROLE",
    "PROVENANCE_ATTRIBUTES",
    "RIGHTS_ATTRIBUTES",
    "missing_rights",
    "rights_refusal",
]
