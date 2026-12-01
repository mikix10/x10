"""X10-DIV-0021 — un décalage déclaré au catalogue et déjà retranché du fichier.

**Le constat**, sur la même scène Sentinel-2 L2A, lue dans les deux
collections d'Earth Search :

| Collection | `raster:bands.offset` | « déjà appliqué » | Fichier | Rouge |
|---|---|---|---|---|
| `sentinel-2-l2a` | -0,1 | **oui** | aucun | 864 |
| `sentinel-2-c1-l2a` | -0,1 | — | -0,1 | 1 864 |

La première collection a déjà retranché les 1 000 comptes que l'agence
spatiale européenne ajoute depuis la version de traitement 04.00, **et
déclare encore** le décalage. Un lecteur qui applique la métadonnée du
catalogue le retranche deux fois : réflectance rouge médiane -0,0136 au lieu
de 0,0864. Les eaux sombres, dont la réflectance est légèrement négative,
valent toutes 1 dans cette collection : l'écrêtage est irréversible.

**Pourquoi c'est un écart et non une erreur de lecture** : les deux
informations du catalogue se contredisent entre elles, et seul le fichier
tranche. La parade est donc de lire l'échelle et le décalage **dans le
fichier**, en pleine résolution.
"""

from __future__ import annotations

from datetime import UTC, date, datetime

from _stac import earth_search_scene
from _tiff import GDAL_METADATA, TiffReader, declared
from x10_client.probes import Assertion, Handling, Mode, Nature, Outcome, Probe, Side, Status

PROBE = Probe(
    identifier="X10-DIV-0021",
    title="Sentinel-2 L2A offset is declared in the catalogue after being applied to the file",
    nature=Nature.DIVERGENCE,
    status=Status.CONFIRMED,
    side=Side.SOURCE,
    observed_on=date(2026, 11, 30),
    producer="Element 84 — Earth Search",
    artefact="STAC collection sentinel-2-l2a, raster:bands and earthsearch:boa_offset_applied",
    workaround=(
        "`geotiff.assess` lit le fichier d'abord ; une contradiction est signalée dans "
        "l'attribut `comment` et dans la raison du compte rendu."
    ),
    handling=Handling.WORKED_AROUND,
    mode=Mode.AUTOMATIC,
)


def check() -> Assertion:
    """Un item, et l'en-tête de sa bande rouge."""
    item = earth_search_scene("sentinel-2-l2a")
    applique = item["properties"].get("earthsearch:boa_offset_applied")
    bande = (item["assets"]["red"].get("raster:bands") or [{}])[0]
    au_catalogue = bande.get("offset")
    entete = TiffReader(item["assets"]["red"]["href"]).directories()[0]
    au_fichier = declared(entete.get(GDAL_METADATA))

    if applique and au_catalogue and not au_fichier.get("offset"):
        resultat = Outcome.FAILED
        detail = (
            f"Catalogue declares offset {au_catalogue} and boa_offset_applied=true; "
            "the file declares no offset."
        )
    elif not au_catalogue or not applique:
        resultat = Outcome.PASSED
        detail = (
            f"The catalogue no longer contradicts itself: applied={applique}, "
            f"offset={au_catalogue}."
        )
    else:
        resultat = Outcome.CANT_TELL
        detail = (
            f"Unexpected combination: applied={applique}, catalogue offset={au_catalogue}, "
            f"file={au_fichier}."
        )
    return Assertion(
        identifier=PROBE.identifier, outcome=resultat, detail=detail, observed_at=datetime.now(UTC)
    )
