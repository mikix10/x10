"""X10-DIV-0024 — un même satellite s'écrit différemment d'un hôte à l'autre.

**Le constat**, sur la même prise de vue Sentinel-2A :

| Hôte | `constellation` | `platform` |
|---|---|---|
| Earth Search | `sentinel-2` | `sentinel-2a` |
| Planetary Computer | `Sentinel 2` | `Sentinel-2A` |

Et l'USGS écrit `LANDSAT_7` là où d'autres écrivent `landsat-7`. STAC
recommande des minuscules sans espace, sans l'imposer.

**La conséquence** : une facette qui filtre par égalité perd un hôte sur
deux. C'est la classe des coquilles de vocabulaire de X10-DIV-0002, et elle
se ferme de la même façon — en normalisant **à l'entrée**, vers un
vocabulaire fermé, plutôt qu'en comparant sans casse à chaque usage.
"""

from __future__ import annotations

from datetime import UTC, date, datetime

from _stac import PLANETARY_COMPUTER, SCENE_DATE, SCENE_TILE, earth_search_scene, search
from x10_client.probes import Assertion, Handling, Mode, Nature, Outcome, Probe, Side, Status

PROBE = Probe(
    identifier="X10-DIV-0024",
    title="The same satellite is spelt differently by two STAC hosts",
    nature=Nature.DATA_QUALITY,
    status=Status.CONFIRMED,
    side=Side.SOURCE,
    observed_on=date(2026, 11, 30),
    producer="Microsoft — Planetary Computer",
    artefact="STAC item properties constellation and platform",
    workaround=(
        "Plateforme et constellation sont ramenées à l'entrée vers un "
        "vocabulaire fermé, en minuscules et à tirets."
    ),
    handling=Handling.DOCUMENTED,
    mode=Mode.AUTOMATIC,
)


def check() -> Assertion:
    """La même prise de vue chez les deux hôtes."""
    es = earth_search_scene("sentinel-2-c1-l2a")["properties"]
    mpc_items = search(
        PLANETARY_COMPUTER,
        {
            "collections": ["sentinel-2-l2a"],
            "datetime": f"{SCENE_DATE}T00:00:00Z/{SCENE_DATE}T23:59:59Z",
            "query": {"s2:mgrs_tile": {"eq": SCENE_TILE}},
            "limit": 1,
        },
    )
    if not mpc_items:
        return Assertion(
            identifier=PROBE.identifier,
            outcome=Outcome.CANT_TELL,
            detail="No item for the reference scene on Planetary Computer.",
            observed_at=datetime.now(UTC),
        )
    mpc = mpc_items[0]["properties"]
    paires = {cle: (es.get(cle), mpc.get(cle)) for cle in ("constellation", "platform")}
    if any(a is None or b is None for a, b in paires.values()):
        resultat = Outcome.CANT_TELL
        detail = f"A host no longer declares a field: {paires}."
    elif all(a == b for a, b in paires.values()):
        resultat = Outcome.PASSED
        detail = f"Both hosts now agree: {paires}."
    else:
        resultat = Outcome.FAILED
        detail = f"Earth Search vs Planetary Computer: {paires}."
    return Assertion(
        identifier=PROBE.identifier, outcome=resultat, detail=detail, observed_at=datetime.now(UTC)
    )
