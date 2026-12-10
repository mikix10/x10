"""X10-DIV-0029 — la collection STAC du relief ne nomme pas sa licence.

**Le constat**, relevé le 07/12/2026 : Earth Search déclare `proprietary`
pour `cop-dem-glo-30`. Son lien `rel=license` renvoie pourtant vers un texte
qui la nomme et l'ouvre : l'annexe « Mission-specific » de la licence
utilisateur CSCDA de l'ESA, dont la version du 15/02/2024 contient la
licence « COP-DEM-GLO-30-F Global 30m Full, Free & Open ». Son article 4
accorde reproduction, distribution, communication au public et adaptation.

**L'écart est le même que X10-DIV-0025, sur une autre collection** : un
champ STAC qui admet `proprietary` comme valeur, et que personne ne peut
agréger. Il n'est pas rangé sous 0025, qui nomme Sentinel-2 dans son titre
et le vérifie sur ses seules collections.

**La conséquence pour X10** : les droits du relief sont tenus à la main dans
`copernicus_dem.SOURCE_RIGHTS`, d'après le texte de l'annexe.
"""

from __future__ import annotations

from datetime import UTC, date, datetime

from _stac import EARTH_SEARCH, collection
from x10_client.probes import Assertion, Handling, Mode, Nature, Outcome, Probe, Side, Status

_OPAQUES = ("proprietary", "other", "various")

PROBE = Probe(
    identifier="X10-DIV-0029",
    title="The Copernicus DEM STAC collection declares the licence as proprietary",
    nature=Nature.DIVERGENCE,
    status=Status.CONFIRMED,
    side=Side.SOURCE,
    observed_on=date(2026, 12, 7),
    producer="Element 84 — Earth Search",
    artefact="STAC collection license field, cop-dem-glo-30",
    workaround=(
        "Droits tenus à la main dans `copernicus_dem.SOURCE_RIGHTS`, d'après l'annexe "
        "CSCDA de l'ESA, version du 15/02/2024, relue le 07/12/2026."
    ),
    handling=Handling.WORKED_AROUND,
    mode=Mode.AUTOMATIC,
)


def check() -> Assertion:
    """Le champ licence de la collection du relief."""
    valeur = collection(EARTH_SEARCH, "cop-dem-glo-30").get("license")
    if valeur in _OPAQUES:
        resultat = Outcome.FAILED
        detail = f"Licence field without an identifier: {valeur!r}."
    elif isinstance(valeur, str) and valeur:
        resultat = Outcome.PASSED
        detail = f"The collection now names its licence: {valeur!r}."
    else:
        resultat = Outcome.CANT_TELL
        detail = f"Licence field absent or empty: {valeur!r}."
    return Assertion(
        identifier=PROBE.identifier, outcome=resultat, detail=detail, observed_at=datetime.now(UTC)
    )
