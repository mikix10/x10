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


class UndeclaredQuantizationError(ValueError):
    """Aucune tolérance ne se déduit : ni pas de quantification, ni valeur fournie."""


def quantization_step(variable: xr.DataArray) -> float | None:
    """Le pas de quantification que le fichier déclarait pour cette grandeur.

    C'est l'échelle appliquée à la normalisation (`x10_scale_applied`) : deux
    valeurs codées voisines diffèrent d'exactement ce pas une fois converties.
    Une échelle de 1 n'est pas un pas déclaré — c'est l'absence d'échelle — et
    rend `None`.
    """
    echelle = variable.attrs.get("x10_scale_applied")
    if echelle is None:
        return None
    try:
        pas = abs(float(echelle))
    except (TypeError, ValueError):
        return None
    return pas if pas not in (0.0, 1.0) else None


@dataclass(frozen=True)
class FieldComparison:
    """Ce que deux origines rendent d'une même grandeur, en chiffres."""

    variable: str
    #: L'écart toléré pour cette grandeur, et d'où il vient : il est rendu
    #: pour que le chiffre de désaccord se lise avec son seuil.
    tolerance: float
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
    share: float,
    tolerance: float | None = None,
) -> tuple[Divergences, tuple[FieldComparison, ...]]:
    """Compare deux jeux normalisés de même grandeur, pixel à pixel.

    Les grilles doivent coïncider : deux origines d'un même jeu servent la
    même tuile, et une grille différente est déjà une rupture — on ne
    rééchantillonne pas pour comparer, ce serait comparer notre traitement.

    **Deux seuils, deux natures** (révision du 03/12/2026) :

    - `tolerance`, l'écart au-delà duquel un pixel est en désaccord, **se
      déduit du fichier** : deux origines d'un même produit concordent à un
      pas de quantification près, et ce pas est l'échelle que le fichier
      déclarait. Il vaut dans l'unité de la grandeur — réflectance, kelvin,
      mètre. Une valeur fournie l'emporte ; sans pas déclaré ni valeur
      fournie, la comparaison **lève** plutôt que de supposer un seuil.
    - `share`, la part de pixels en désaccord qui fait une rupture, est une
      **politique** : elle appartient à l'appelant, et le paquet n'en fixe
      aucune.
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
        pas = [p for p in (quantization_step(a), quantization_step(b)) if p is not None]
        seuil = tolerance if tolerance is not None else (max(pas) if pas else None)
        if seuil is None:
            raise UndeclaredQuantizationError(
                f"{nom}: no quantization step is declared by either file; pass a tolerance."
            )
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
            tolerance=seuil,
            common_pixels=int(communs.sum()),
            # Un écart d'**un** pas est un arrondi, deux pas un désaccord. Les
            # valeurs codées diffèrent par pas entiers, donc la marge d'un
            # demi-pas est sûre — et nécessaire : en `float32`, un pas de 1e-4
            # porte une erreur de l'ordre de 3e-8, qu'une marge relative de
            # 1e-6 ne couvrait pas (relecture du 03/12/2026).
            disagreeing=int((ecarts > 1.5 * seuil).sum()),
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
                    reference=f"tolerance {seuil}, share {share}",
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
    "FieldComparison",
    "UndeclaredQuantizationError",
    "compare_fields",
    "quantization_step",
]
