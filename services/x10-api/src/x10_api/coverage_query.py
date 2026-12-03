"""Réécrire une requête OGC API Coverages en la forme que pygeoapi 0.24 sert juste.

**Trois défauts, mesurés le 03/12/2026 sur des sorties X10 réelles.**

1. `bbox` seul est ignoré : le domaine entier revient avec un statut 200,
   192 Mo pour une emprise AROME de 0,8° sur 0,6°. La réponse a l'air juste,
   ce qui en fait le défaut le plus cher (C1).
2. Un `subset` temporel à valeur unique lève en 500.
3. Une date suffixée par `Z`, sous `subset` comme sous `datetime`, lève en
   500 : pygeoapi la compare à un axe sans fuseau.

**La correction réécrit la requête, pas la réponse, et ne change jamais son
sens.**
- `bbox` devient un `subset` sur la latitude et la longitude.
- Une valeur temporelle unique devient un intervalle dégénéré.
- Le suffixe `Z` ou `+00:00` est retiré : CF définit l'axe en UTC quand ses
  unités ne nomment pas de fuseau.
- `datetime`, instant ou intervalle fermé, devient un `subset` sur l'axe daté.

**Ce qu'on ne sait pas réécrire est refusé en 400, avec sa cause**, jamais
transmis : pygeoapi l'ignorerait ou lèverait. Un autre `bbox-crs` que CRS84,
une traversée de l'antiméridien, un autre fuseau qu'UTC, un intervalle
ouvert. Seule exception, un `subset` qui vise déjà latitude ou longitude avec
un `bbox` : pygeoapi refuse lui-même la combinaison.
"""

from __future__ import annotations

import json
import re
from collections.abc import Awaitable, Callable, Mapping, MutableMapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qsl, urlencode

from x10_api.collection import CRS84

Scope = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[MutableMapping[str, Any]]]
Send = Callable[[MutableMapping[str, Any]], Awaitable[None]]
ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]

_COVERAGE = re.compile(r"^/collections/(?P<collection>[^/]+)/coverage/?$")
_CRS84 = {CRS84, "CRS84", "OGC:CRS84"}
_MORCEAU = re.compile(r"(?P<axe>[A-Za-z_][\w.-]*)\((?P<valeurs>[^)]*)\)")
_UTC = re.compile(r"(Z|\+00:00)$")
_FUSEAU = re.compile(r"[+-]\d{2}:\d{2}$")


class CoverageQueryRefused(ValueError):
    """La requête ne peut pas être servie juste ; le message dit pourquoi."""


@dataclass
class Axes:
    """Les noms d'axes d'une collection, tels que le fichier les porte."""

    latitude: str
    longitude: str
    time: str | None = None


def _instant(valeur: str) -> str:
    valeur = valeur.strip().strip('"')
    if _UTC.search(valeur):
        return _UTC.sub("", valeur)
    if _FUSEAU.search(valeur):
        raise CoverageQueryRefused(f"time {valeur!r} is not in UTC; give it in UTC.")
    return valeur


def _intervalle_temps(axe: str, debut: str, fin: str) -> str:
    return f'{axe}("{_instant(debut)}":"{_instant(fin)}")'


def _temps(axe: str, valeurs: str) -> str:
    citees = re.findall(r'"([^"]*)"', valeurs)
    if not citees:
        raise CoverageQueryRefused(f'quote the values of {axe}, as {axe}("2026-12-03T15:00:00").')
    if len(citees) == 1:
        return _intervalle_temps(axe, citees[0], citees[0])
    if len(citees) == 2:
        return _intervalle_temps(axe, citees[0], citees[1])
    raise CoverageQueryRefused(f"{axe} takes one value or one interval.")


def _datetime(axe: str, valeur: str) -> str:
    bornes = valeur.split("/")
    if len(bornes) == 1:
        return _intervalle_temps(axe, bornes[0], bornes[0])
    if len(bornes) == 2 and ".." not in bornes and all(bornes):
        return _intervalle_temps(axe, bornes[0], bornes[1])
    raise CoverageQueryRefused("datetime must be an instant or a closed interval.")


def _emprise(valeurs: Mapping[str, list[str]], axes: Axes) -> str:
    if len(valeurs["bbox"]) > 1:
        raise CoverageQueryRefused("bbox is given more than once.")
    crs = valeurs.get("bbox-crs", [CRS84])[-1]
    if crs not in _CRS84:
        raise CoverageQueryRefused(f"bbox-crs {crs!r} is not supported; give bbox in CRS84.")
    try:
        nombres = [float(v) for v in valeurs["bbox"][0].split(",")]
    except ValueError as erreur:
        raise CoverageQueryRefused("bbox must be four numbers: west,south,east,north.") from erreur
    if len(nombres) != 4:
        raise CoverageQueryRefused("bbox must be four numbers: west,south,east,north.")
    ouest, sud, est, nord = nombres
    if sud > nord:
        raise CoverageQueryRefused("bbox south is greater than north.")
    if ouest > est:
        raise CoverageQueryRefused("bbox crossing the antimeridian is not supported.")
    return f"{axes.latitude}({sud}:{nord}),{axes.longitude}({ouest}:{est})"


def rewrite_query(query: str, axes: Axes) -> str:
    """La chaîne de requête réécrite, inchangée si rien n'est à corriger."""
    paires = parse_qsl(query, keep_blank_values=True)
    valeurs: dict[str, list[str]] = {}
    for k, v in paires:
        valeurs.setdefault(k.lower(), []).append(v)
    morceaux = [m for s in valeurs.get("subset", []) for m in _MORCEAU.finditer(s)]
    sortie: list[str] = []
    change = False
    for m in morceaux:
        if axes.time is not None and m["axe"] == axes.time:
            nouveau = _temps(m["axe"], m["valeurs"])
            change |= nouveau != m.group(0)
            sortie.append(nouveau)
        else:
            sortie.append(m.group(0))
    retires = {"subset"}
    if "datetime" in valeurs and axes.time is not None:
        if any(m["axe"] == axes.time for m in morceaux):
            raise CoverageQueryRefused(f"give the time either as datetime or as {axes.time}(…).")
        sortie.append(_datetime(axes.time, valeurs["datetime"][-1]))
        retires.add("datetime")
        change = True
    vise = {axes.latitude, axes.longitude} & {m["axe"] for m in morceaux}
    if "bbox" in valeurs and not vise:
        sortie.append(_emprise(valeurs, axes))
        retires |= {"bbox", "bbox-crs"}
        change = True
    if not change:
        return query
    reste = [(k, v) for k, v in paires if k.lower() not in retires]
    reste.append(("subset", ",".join(sortie)))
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


class CoverageQuery:
    """Intergiciel ASGI : réécrit les requêtes Coverages des collections connues."""

    def __init__(self, app: ASGIApp, axes: Mapping[str, Axes]) -> None:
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
                query = scope.get("query_string", b"").decode("latin-1")
                try:
                    nouvelle = rewrite_query(query, self.axes[trouve["collection"]])
                except CoverageQueryRefused as refus:
                    await _refuser(send, str(refus))
                    return
                if nouvelle != query:
                    scope = {**scope, "query_string": nouvelle.encode("latin-1")}
        await self.app(scope, receive, send)


__all__ = ["Axes", "CoverageQuery", "CoverageQueryRefused", "rewrite_query"]
