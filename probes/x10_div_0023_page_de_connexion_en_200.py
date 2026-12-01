"""X10-DIV-0023 — un actif d'image répond `200` avec une page de connexion.

**Le constat.** L'actif `red` d'un item Landsat Collection 2 du catalogue
STAC de l'USGS, demandé sans compte, est redirigé vers la page de connexion
du service d'identité, qui répond **`200 text/html`**. Les autres hôtes
relevés le 30/11/2026 refusent par `401` ou `409`.

**Pourquoi c'est le pire des quatre refus** : un client qui ne contrôle que
le code HTTP écrit une page HTML sous un nom `.TIF`, et l'erreur ne
ressort qu'au décodage — ou jamais, si le fichier n'est pas relu. Un
connecteur raster doit donc vérifier le **type rendu** et l'**octet
magique** d'un TIFF (`II*\\0` ou `MM\\0*`), pas le seul statut.
"""

from __future__ import annotations

from datetime import UTC, date, datetime

from _access import fetch_typed
from _stac import USGS_LANDSAT, search
from x10_client.probes import Assertion, Handling, Mode, Nature, Outcome, Probe, Side, Status

PROBE = Probe(
    identifier="X10-DIV-0023",
    title="Unauthenticated image asset answers HTTP 200 with an HTML login page",
    nature=Nature.DIVERGENCE,
    status=Status.CONFIRMED,
    side=Side.SOURCE,
    observed_on=date(2026, 11, 30),
    producer="USGS — landsatlook STAC",
    artefact="STAC collection landsat-c2l2-sr, asset href",
    workaround=(
        "Le connecteur raster vérifie le type rendu et l'octet magique du "
        "TIFF, et refuse une réponse qui n'en est pas un."
    ),
    handling=Handling.DOCUMENTED,
    mode=Mode.AUTOMATIC,
)

_MAGIQUES = (b"II*\x00", b"MM\x00*", b"II+\x00", b"MM\x00+")


def check() -> Assertion:
    """Un item récent sur Rhodes, et les huit premiers octets de son actif rouge."""
    items = search(
        USGS_LANDSAT,
        {
            "collections": ["landsat-c2l2-sr"],
            "bbox": [27.9, 36.1, 28.0, 36.3],
            "datetime": "2023-08-01T00:00:00Z/2023-08-31T23:59:59Z",
            "limit": 1,
        },
    )
    if not items:
        return Assertion(
            identifier=PROBE.identifier,
            outcome=Outcome.CANT_TELL,
            detail="No item returned by the search.",
            observed_at=datetime.now(UTC),
        )
    href = items[0]["assets"]["red"]["href"]
    statut, genre, corps = fetch_typed(href, entetes={"Range": "bytes=0-7"})
    debut = corps[:8]

    if debut[:4] in _MAGIQUES:
        resultat = Outcome.PASSED
        detail = f"HTTP {statut} now serves a TIFF without an account."
    elif statut == 200 and genre.startswith("text/html"):
        resultat = Outcome.FAILED
        detail = f"HTTP {statut} with {genre!r}: an HTML page instead of a TIFF."
    else:
        resultat = Outcome.CANT_TELL
        detail = f"HTTP {statut} with {genre!r}."
    return Assertion(
        identifier=PROBE.identifier, outcome=resultat, detail=detail, observed_at=datetime.now(UTC)
    )
