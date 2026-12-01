"""X10-DIV-0025 — le champ licence d'une collection Sentinel ne nomme pas la licence.

**Le constat.** Earth Search et Planetary Computer déclarent `proprietary`
pour leurs collections Sentinel-2 L2A. La licence des données Sentinel est
pourtant ouverte et nommée : le règlement délégué (UE) n° 1159/2013 en fixe
les conditions, attribution comprise. Le lien `license` d'Earth Search
renvoie vers l'avis juridique de l'agence ; celui de Planetary Computer, le
30/11/2026, vers un document d'un portail fermé en 2023 — relevé à la main : la sonde
ne lit que le champ `license`.

Relevé le même jour sur six catalogues : `proprietary` ou `other` dans la
très grande majorité des collections, et un catalogue national pose une
licence **de logiciel** sur ses 68 collections de données.

**La conséquence pour X10** : la licence d'une distribution ne se recopie
jamais depuis le champ STAC. Elle est tenue à la main, par collection, avec
sa source.
"""

from __future__ import annotations

import re
from datetime import UTC, date, datetime

from _stac import EARTH_SEARCH, PLANETARY_COMPUTER, collection
from x10_client.probes import Assertion, Handling, Mode, Nature, Outcome, Probe, Side, Status

#: La forme d'un identifiant SPDX. `proprietary`, `other` et `various` en ont
#: la forme sans en être : STAC les admet comme valeurs, et ils ne nomment rien.
_SPDX = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.+-]*$")
_OPAQUES = ("proprietary", "other", "various")

PROBE = Probe(
    identifier="X10-DIV-0025",
    title="Sentinel-2 STAC collections declare the licence as proprietary",
    nature=Nature.DIVERGENCE,
    status=Status.CONFIRMED,
    side=Side.SOURCE,
    observed_on=date(2026, 11, 30),
    producer="Element 84 — Earth Search ; Microsoft — Planetary Computer",
    artefact="STAC collection license field, sentinel-2-l2a and sentinel-2-c1-l2a",
    workaround=(
        "La licence et ses mentions sont tenues à la main par collection, "
        "avec leur source réglementaire, et jamais recopiées du catalogue."
    ),
    handling=Handling.DOCUMENTED,
    mode=Mode.AUTOMATIC,
)


def check() -> Assertion:
    """Le champ licence de trois collections."""
    valeurs = {
        "earth-search/sentinel-2-c1-l2a": collection(EARTH_SEARCH, "sentinel-2-c1-l2a").get(
            "license"
        ),
        "earth-search/sentinel-2-l2a": collection(EARTH_SEARCH, "sentinel-2-l2a").get("license"),
        "planetary-computer/sentinel-2-l2a": collection(PLANETARY_COMPUTER, "sentinel-2-l2a").get(
            "license"
        ),
    }
    opaques = {k: v for k, v in valeurs.items() if v in _OPAQUES}
    if opaques:
        resultat = Outcome.FAILED
        detail = f"Licence field without an identifier: {opaques}."
    elif all(isinstance(v, str) and _SPDX.match(v) for v in valeurs.values()):
        resultat = Outcome.PASSED
        detail = f"All three collections now name their licence: {valeurs}."
    else:
        resultat = Outcome.CANT_TELL
        detail = f"Licence fields are neither opaque nor SPDX identifiers: {valeurs}."
    return Assertion(
        identifier=PROBE.identifier, outcome=resultat, detail=detail, observed_at=datetime.now(UTC)
    )
