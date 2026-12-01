"""Interroger un catalogue STAC API — bibliothèque standard seulement.

Une recherche STAC est un `POST` JSON ; les sondes n'en demandent pas plus.
`pystac-client` reste réservé au connecteur, qui le justifie par un besoin
produit : une sonde ne justifie jamais seule une dépendance.

Le nom commence par `_` : le chargeur de catalogue ignore ces modules.
"""

from __future__ import annotations

import json
from typing import Any

from _access import fetch, post_json

EARTH_SEARCH = "https://earth-search.aws.element84.com/v1"
PLANETARY_COMPUTER = "https://planetarycomputer.microsoft.com/api/stac/v1"
USGS_LANDSAT = "https://landsatlook.usgs.gov/stac-server"

#: La scène témoin de tous les relevés d'imagerie : Sentinel-2A, 27/08/2023,
#: tuile 35SNA. Le jour de l'incendie de Rhodes de la leçon rejouée.
SCENE_DATE = "2023-08-27"
SCENE_TILE = "35SNA"


def search(api: str, body: dict[str, Any]) -> list[dict[str, Any]]:
    """Les items d'une recherche, première page."""
    code, corps = post_json(f"{api}/search", body)
    if code != 200:
        raise RuntimeError(f"STAC search answered HTTP {code}.")
    features: list[dict[str, Any]] = json.loads(corps)["features"]
    return features


def collection(api: str, identifier: str) -> dict[str, Any]:
    """La description d'une collection."""
    code, corps = fetch(f"{api}/collections/{identifier}")
    if code != 200:
        raise RuntimeError(f"STAC collection {identifier} answered HTTP {code}.")
    decrite: dict[str, Any] = json.loads(corps)
    return decrite


def earth_search_scene(collection_id: str) -> dict[str, Any]:
    """L'item de la scène témoin dans une collection Sentinel-2 d'Earth Search."""
    items = search(
        EARTH_SEARCH,
        {
            "collections": [collection_id],
            "datetime": f"{SCENE_DATE}T00:00:00Z/{SCENE_DATE}T23:59:59Z",
            "query": {"grid:code": {"eq": f"MGRS-{SCENE_TILE}"}},
            "limit": 5,
        },
    )
    if not items:
        raise RuntimeError(f"No item for the reference scene in {collection_id}.")
    return items[0]
