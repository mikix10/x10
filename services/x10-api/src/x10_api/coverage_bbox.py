"""Faire respecter `bbox` sur OGC API Coverages, que pygeoapi 0.24 ignore seul.

**Le défaut, mesuré le 03/12/2026.** Le fournisseur xarray de pygeoapi
n'applique `bbox` que si un `subset` ou un `datetime` l'accompagne. Sans eux,
il renvoie le domaine entier avec un statut 200 : 192 Mo pour une emprise
AROME de 0,8° sur 0,6°. La réponse a l'air juste, ce qui en fait le défaut le
plus cher (C1).

**La correction réécrit la requête, pas la réponse.** `bbox` devient un
`subset` sur les axes de latitude et de longitude, que la norme définit avec
le même sens. Rien n'est deviné : la réécriture n'a lieu que si `bbox` porte
quatre nombres en CRS84, et si aucun `subset` ne vise déjà ces axes. Dans
tous les autres cas, la requête passe telle quelle, et pygeoapi répond ce
qu'il répond.
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable, Mapping, MutableMapping
from typing import Any
from urllib.parse import parse_qsl, urlencode

from x10_api.collection import CRS84

Scope = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[MutableMapping[str, Any]]]
Send = Callable[[MutableMapping[str, Any]], Awaitable[None]]
ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]

_COVERAGE = re.compile(r"^/collections/(?P<collection>[^/]+)/coverage/?$")
_CRS84 = {CRS84, "CRS84", "OGC:CRS84"}


def rewrite_query(query: str, latitude: str, longitude: str) -> str:
    """La chaîne de requête réécrite, ou inchangée si rien n'autorise à le faire."""
    paires = parse_qsl(query, keep_blank_values=True)
    cles = {k.lower(): v for k, v in paires}
    if "bbox" not in cles:
        return query
    if cles.get("bbox-crs", CRS84) not in _CRS84:
        return query
    try:
        ouest, sud, est, nord = (float(v) for v in cles["bbox"].split(","))
    except ValueError:
        return query
    subset = cles.get("subset", "")
    if re.search(rf"\b({re.escape(latitude)}|{re.escape(longitude)})\(", subset):
        return query
    ajout = f"{latitude}({sud}:{nord}),{longitude}({ouest}:{est})"
    reste = [(k, v) for k, v in paires if k.lower() not in {"bbox", "bbox-crs", "subset"}]
    reste.append(("subset", f"{subset},{ajout}" if subset else ajout))
    return urlencode(reste)


class CoverageBbox:
    """Intergiciel ASGI : réécrit `bbox` des requêtes Coverages connues."""

    def __init__(self, app: ASGIApp, axes: Mapping[str, tuple[str, str]]) -> None:
        #: Pour chaque collection : (latitude, longitude).
        self.app = app
        self.axes = dict(axes)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope.get("type") == "http":
            trouve = _COVERAGE.match(scope.get("path", ""))
            if trouve and trouve["collection"] in self.axes:
                latitude, longitude = self.axes[trouve["collection"]]
                query = scope.get("query_string", b"").decode("latin-1")
                nouvelle = rewrite_query(query, latitude, longitude)
                if nouvelle != query:
                    scope = {**scope, "query_string": nouvelle.encode("latin-1")}
        await self.app(scope, receive, send)


__all__ = ["CoverageBbox", "rewrite_query"]
