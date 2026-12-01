"""X10-DIV-0022 — les aperçus d'un COG ne portent pas l'échelle de la bande.

**Le constat.** GDAL inscrit l'échelle et le décalage d'une bande dans la
balise 42112 du **premier** répertoire d'image seulement. Les répertoires
d'aperçu, qui sont ceux qu'on lit quand on demande une résolution réduite,
n'en portent aucune :

| Répertoire | Largeur | Échelle | Décalage |
|---|---|---|---|
| pleine résolution | 10 980 | 0,0001 | -0,1 |
| aperçus 1 à 4 | 5 490 à 687 | — | — |

Mesuré sur un COG Sentinel-2 `c1-l2a` le 01/12/2026, et le même jour sur un
COG NASA HLS, authentifié : `rasterio.open(url, overview_level=1)` y rend
une échelle de **1,0**, et `rioxarray` la recopie dans ses attributs. Qui
applique ces attributs obtient une réflectance multipliée par 10 000.

**C'est le format, pas un hôte** : tous les COG écrits par GDAL ont cette
forme. La sonde n'en lit qu'un, celui d'Earth Search : un `passed` dirait
que **ce fichier** a changé, pas GDAL. La parade est de prendre l'échelle **au répertoire de pleine
résolution**, quel que soit le niveau lu.
"""

from __future__ import annotations

from datetime import UTC, date, datetime

from _stac import earth_search_scene
from _tiff import GDAL_METADATA, WIDTH, TiffReader, declared
from x10_client.probes import Assertion, Handling, Mode, Nature, Outcome, Probe, Side, Status

PROBE = Probe(
    identifier="X10-DIV-0022",
    title="COG overview directories carry no band scale or offset",
    nature=Nature.DIVERGENCE,
    status=Status.CONFIRMED,
    side=Side.SOURCE,
    observed_on=date(2026, 12, 1),
    producer="GDAL — COG driver",
    artefact="GeoTIFF tag 42112 (GDAL_METADATA) on overview directories",
    workaround=(
        "L'échelle et le décalage se prennent au répertoire de pleine "
        "résolution, quel que soit le niveau d'aperçu lu."
    ),
    handling=Handling.DOCUMENTED,
    mode=Mode.AUTOMATIC,
)


def check() -> Assertion:
    """Les répertoires de la bande rouge, un par niveau."""
    item = earth_search_scene("sentinel-2-c1-l2a")
    repertoires = TiffReader(item["assets"]["red"]["href"]).directories()
    pleine = declared(repertoires[0].get(GDAL_METADATA))
    apercus = [declared(r.get(GDAL_METADATA)) for r in repertoires[1:]]

    if not pleine or not apercus:
        resultat = Outcome.CANT_TELL
        detail = f"Full resolution declares {pleine}; {len(apercus)} overview(s)."
    elif all(not a for a in apercus):
        resultat = Outcome.FAILED
        detail = (
            f"Full resolution (width {repertoires[0].get(WIDTH)}) declares {pleine}; "
            f"none of the {len(apercus)} overviews declares a scale or offset."
        )
    else:
        resultat = Outcome.PASSED
        detail = "Overviews now carry the band scale and offset."
    return Assertion(
        identifier=PROBE.identifier, outcome=resultat, detail=detail, observed_at=datetime.now(UTC)
    )
