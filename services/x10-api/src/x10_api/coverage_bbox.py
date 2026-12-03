"""Faire respecter `bbox` sur OGC API Coverages, que pygeoapi 0.24 ignore seul.

**Le défaut, mesuré le 03/12/2026.** Le fournisseur xarray de pygeoapi
n'applique `bbox` que si un `subset` ou un `datetime` l'accompagne. Sans eux,
il renvoie le domaine entier avec un statut 200 : 192 Mo pour une emprise
AROME de 0,8° sur 0,6°. La réponse a l'air juste, ce qui en fait le défaut le
plus cher (C1).

**La correction réécrit la requête, pas la réponse.** `bbox` devient un
`subset` sur les axes de latitude et de longitude, que la norme définit avec
le même sens. Rien n'est deviné : la réécriture n'a lieu que si `bbox` porte
quatre nombres ordonnés en CRS84.

**Un `bbox` qu'on ne sait pas réécrire est refusé, pas transmis** : le
transmettre reviendrait à laisser pygeoapi l'ignorer, donc à rendre le
domaine entier sous un statut 200. Seule exception, un `subset` qui vise déjà
les axes : pygeoapi refuse lui-même la combinaison.
"""

from __future__ import annotations

import json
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


class BboxRefused(ValueError):
    """`bbox` ne peut pas être réécrit ; le message dit pourquoi."""


def rewrite_query(query: str, latitude: str, longitude: str) -> str:
    """La chaîne de requête réécrite, inchangée sans `bbox`, ou `BboxRefused`."""
    paires = parse_qsl(query, keep_blank_values=True)
    valeurs: dict[str, list[str]] = {}
    for k, v in paires:
        valeurs.setdefault(k.lower(), []).append(v)
    if "bbox" not in valeurs:
        return query
    subsets = valeurs.get("subset", [])
    if any(re.search(rf"\b({re.escape(latitude)}|{re.escape(longitude)})\(", s) for s in subsets):
        return query
    if len(valeurs["bbox"]) > 1:
        raise BboxRefused("bbox is given more than once.")
    crs = valeurs.get("bbox-crs", [CRS84])[-1]
    if crs not in _CRS84:
        raise BboxRefused(f"bbox-crs {crs!r} is not supported; give bbox in CRS84.")
    try:
        nombres = [float(v) for v in valeurs["bbox"][0].split(",")]
    except ValueError as erreur:
        raise BboxRefused("bbox must be four numbers: west,south,east,north.") from erreur
    if len(nombres) != 4:
        raise BboxRefused("bbox must be four numbers: west,south,east,north.")
    ouest, sud, est, nord = nombres
    if sud > nord:
        raise BboxRefused("bbox south is greater than north.")
    if ouest > est:
        raise BboxRefused("bbox crossing the antimeridian is not supported.")
    ajout = f"{latitude}({sud}:{nord}),{longitude}({ouest}:{est})"
    reste = [(k, v) for k, v in paires if k.lower() not in {"bbox", "bbox-crs", "subset"}]
    reste.append(("subset", ",".join([*subsets, ajout])))
    return urlencode(reste)


async def _refuser(send: Send, raison: str) -> None:
    corps = json.dumps(
        {"code": "InvalidParameterValue", "type": "InvalidParameterValue", "description": raison}
    ).encode("utf-8")
    await send(
        {
            "type": "http.response.start",
            "status": 400,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(corps)).encode("ascii")),
            ],
        }
    )
    await send({"type": "http.response.body", "body": corps})


class CoverageBbox:
    """Intergiciel ASGI : réécrit `bbox` des requêtes Coverages connues."""

    def __init__(self, app: ASGIApp, axes: Mapping[str, tuple[str, str]]) -> None:
        #: Pour chaque collection : (latitude, longitude).
        self.app = app
        self.axes = dict(axes)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope.get("type") == "http":
            chemin = scope.get("path", "")
            # Monté sous un préfixe, le chemin le garde : sans ce retrait, la
            # réécriture serait sautée en silence.
            prefixe = scope.get("root_path", "")
            if prefixe and chemin.startswith(prefixe):
                chemin = chemin[len(prefixe) :]
            trouve = _COVERAGE.match(chemin)
            if trouve and trouve["collection"] in self.axes:
                latitude, longitude = self.axes[trouve["collection"]]
                query = scope.get("query_string", b"").decode("latin-1")
                try:
                    nouvelle = rewrite_query(query, latitude, longitude)
                except BboxRefused as refus:
                    await _refuser(send, str(refus))
                    return
                if nouvelle != query:
                    scope = {**scope, "query_string": nouvelle.encode("latin-1")}
        await self.app(scope, receive, send)


__all__ = ["BboxRefused", "CoverageBbox", "rewrite_query"]
