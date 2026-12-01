"""Deux origines d'un même jeu, comparées sur leurs valeurs : la redondance comme contrôle.

**Le contrat de sortie compare ce qu'un fichier déclare ; ce module compare
ce qu'il contient.** Deux origines d'un même jeu peuvent déclarer la même
chose et servir des valeurs différentes : mesuré le 30/11/2026, les deux
collections Sentinel-2 d'Earth Search concordent sur terre et divergent sur
l'eau, que l'une écrête (X10-DIV-0021). Aucun contrôle de métadonnées ne le
voit ; une comparaison de valeurs, si.

Le résultat reprend le vocabulaire du contrat — `Divergence`, `Divergences`
— parce que la question posée est la même : **qu'est-ce qui a changé, et
est-ce une rupture ?** Une grille différente ou une part de pixels en
désaccord au-delà du seuil est une rupture ; un masque de valeurs manquantes
différent est une nouveauté qui se signale sans faire échouer.

**La politique n'est pas ici.** Refuser, annoter ou livrer quand deux
origines divergent appartient à l'intégrateur ; ce module dit seulement ce
qui diffère, et de combien.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from .contract import Divergence, Divergences
from .netcdf_cf import CRS_VARIABLE

if TYPE_CHECKING:  # pragma: no cover
    import xarray as xr

#: Écart absolu au-delà duquel deux valeurs d'un pixel sont en désaccord. En
#: réflectance, 0,005 est l'ordre du bruit radiométrique ; les deux
#: collections Sentinel-2 concordent à 1e-6 sur terre.
DEFAULT_TOLERANCE = 0.005

#: Part des pixels communs en désaccord au-delà de laquelle la divergence est
#: une rupture. Un pour cent laisse passer un arrondi, pas une eau écrêtée.
DEFAULT_SHARE = 0.01


@dataclass(frozen=True)
class FieldComparison:
    """Ce que deux origines rendent d'une même grandeur, en chiffres."""

    variable: str
    common_pixels: int
    disagreeing: int
    median_difference: float | None
    max_difference: float | None

    @property
    def share(self) -> float:
        return self.disagreeing / self.common_pixels if self.common_pixels else 0.0


def compare_fields(
    reference: xr.Dataset,
    observed: xr.Dataset,
    *,
    tolerance: float = DEFAULT_TOLERANCE,
    share: float = DEFAULT_SHARE,
) -> tuple[Divergences, tuple[FieldComparison, ...]]:
    """Compare deux jeux normalisés de même grandeur, pixel à pixel.

    Les grilles doivent coïncider : deux origines d'un même jeu servent la
    même tuile, et une grille différente est déjà une rupture — on ne
    rééchantillonne pas pour comparer, ce serait comparer notre traitement.
    """
    import numpy as np

    ruptures: list[Divergence] = []
    nouveautes: list[Divergence] = []
    chiffres: list[FieldComparison] = []

    noms_ref = {str(n) for n in reference.data_vars if n != CRS_VARIABLE}
    noms_obs = {str(n) for n in observed.data_vars if n != CRS_VARIABLE}
    for absent in sorted(noms_ref ^ noms_obs):
        ruptures.append(
            Divergence(
                category="breaking",
                path=f"variables/{absent}",
                reference="present" if absent in noms_ref else None,
                observed="present" if absent in noms_obs else None,
            )
        )

    for nom in sorted(noms_ref & noms_obs):
        a, b = reference[nom], observed[nom]
        if (
            a.dims != b.dims
            or a.shape != b.shape
            or any(not np.allclose(reference[d].values, observed[d].values) for d in a.dims)
        ):
            ruptures.append(
                Divergence(
                    category="breaking",
                    path=f"grid/{nom}",
                    reference=str(dict(zip(a.dims, a.shape, strict=True))),
                    observed=str(dict(zip(b.dims, b.shape, strict=True))),
                )
            )
            continue
        va, vb = a.values, b.values
        communs = ~np.isnan(va) & ~np.isnan(vb)
        manquants = int((np.isnan(va) != np.isnan(vb)).sum())
        if manquants:
            nouveautes.append(
                Divergence(
                    category="addition",
                    path=f"missing/{nom}",
                    reference=str(int(np.isnan(va).sum())),
                    observed=str(int(np.isnan(vb).sum())),
                )
            )
        ecarts = np.abs(va[communs] - vb[communs])
        comparaison = FieldComparison(
            variable=nom,
            common_pixels=int(communs.sum()),
            disagreeing=int((ecarts > tolerance).sum()),
            median_difference=float(np.median(ecarts)) if ecarts.size else None,
            max_difference=float(ecarts.max()) if ecarts.size else None,
        )
        chiffres.append(comparaison)
        part_manquante = manquants / va.size if va.size else 0.0
        if comparaison.common_pixels == 0 or part_manquante > share:
            # Une origine **vide** ou largement masquée n'est pas une nouveauté :
            # rien ne se compare, et le dire autrement laisserait passer une
            # origine morte (relecture du 01/12/2026, C1).
            ruptures.append(
                Divergence(
                    category="breaking",
                    path=f"coverage/{nom}",
                    reference=f"{int(np.isnan(va).sum())} missing of {va.size}",
                    observed=f"{int(np.isnan(vb).sum())} missing of {vb.size}",
                )
            )
        elif comparaison.share > share:
            ruptures.append(
                Divergence(
                    category="breaking",
                    path=f"values/{nom}",
                    reference=f"tolerance {tolerance}",
                    observed=(
                        f"{comparaison.share:.1%} of {comparaison.common_pixels} pixels differ, "
                        f"up to {comparaison.max_difference:.4f}"
                    ),
                )
            )

    return (
        Divergences(breaking_changes=tuple(ruptures), additions=tuple(nouveautes)),
        tuple(chiffres),
    )


__all__ = [
    "DEFAULT_SHARE",
    "DEFAULT_TOLERANCE",
    "FieldComparison",
    "compare_fields",
]
