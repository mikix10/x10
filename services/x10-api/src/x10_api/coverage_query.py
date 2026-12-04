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

**Tout ce qu'on ne sait pas réécrire est refusé en 400, avec sa cause**, et
jamais transmis : pygeoapi l'ignorerait, l'écraserait ou lèverait. Cela
couvre :
- un autre `bbox-crs` que CRS84 ;
- une traversée de l'antiméridien ;
- un autre fuseau qu'UTC, ou un intervalle ouvert ou inversé ;
- un `bbox` accompagné d'un `subset` sur la latitude ou la longitude.
  pygeoapi remplacerait en silence le `subset` d'un seul axe par l'emprise ;
- un `subset` illisible ;
- un `datetime` sur une collection sans axe daté ;
- **tout paramètre hors de la liste admise.** pygeoapi 0.24 ne lit que
  `bbox`, `bbox-crs`, `datetime`, `subset`, `properties`, `f` et `lang`, et
  ignore le reste sans le dire : `scaleSize`, envoyé par le pilote `OGCAPI` de
  GDAL, ramenait la grille entière, 1440 sur 721 pour 256 sur 256 demandés
  (mesuré le 04/12/2026). La liste est fermée plutôt que les cas : le
  prochain paramètre ignoré est refusé sans qu'on ait à le connaître (C4).
- **un format hors de ceux que pygeoapi sert réellement.** Sur `/coverage`, un
  `f` inconnu (`geotiff`, `zarr`, `jsonld`) prend le chemin du format natif :
  500 sous Windows, le NetCDF natif sous un autre nom ailleurs.

**Les requêtes EDR `position` et `cube` suivent la même règle**, sans
réécriture : pygeoapi ignore en silence `bbox`, `z`, `limit`, `within` sur
`position`, `coords` et `z` sur `cube`, et `f=jsonld` rend du CoverageJSON
(mesuré le 04/12/2026). Chaque point d'accès a sa liste admise.

**`profile` est réservé**, pour que la forme d'une réponse puisse un jour
s'adapter à une famille de clients sans rompre l'existant. Seule la valeur
`default` existe ; elle est consommée ici, jamais transmise, et toute autre
est refusée en nommant celles qui existent.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Awaitable, Callable, Mapping, MutableMapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from urllib.parse import parse_qsl, urlencode

from x10_api.collection import CRS84

Scope = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[MutableMapping[str, Any]]]
Send = Callable[[MutableMapping[str, Any]], Awaitable[None]]
ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]

_COVERAGE_PATH = re.compile(r"^/collections/(?P<collection>[^/]+)/coverage/?$")
_EDR_PATH = re.compile(r"^/collections/(?P<collection>[^/]+)/(?P<query>position|cube)/?$")
_CRS84 = {CRS84, "CRS84", "OGC:CRS84"}
_SUBSET_PART = re.compile(r'(?P<axis>[A-Za-z_][\w.-]*)\((?P<values>(?:"[^"]*"|[^)"])*)\)')
#: `+` non encodé arrive en espace : ` 00:00` est le `+00:00` d'un client.
_UTC_SUFFIX = re.compile(r"([Zz]|[+ ]00:00)$")
_OFFSET = re.compile(r"[+ -]\d{2}:\d{2}$")
#: Les paramètres que pygeoapi 0.24 lit sur `/coverage` (`api/coverages.py`),
#: plus `f` et `lang`, lus pour toute requête. Les noms sont sensibles à la
#: casse : `BBOX` serait ignoré par pygeoapi comme un inconnu.
_ADMITTED = frozenset(
    {"bbox", "bbox-crs", "datetime", "subset", "properties", "f", "lang", "profile"}
)
#: Ce que pygeoapi 0.24 lit et honore sur EDR (`api/environmental_data_retrieval.py`,
#: `provider/xarray_edr.py`) : `crs` est vérifié par lui contre CRS84 seul.
_EDR_ADMITTED = {
    "position": frozenset({"coords", "datetime", "parameter-name", "crs", "f", "lang", "profile"}),
    "cube": frozenset({"bbox", "datetime", "parameter-name", "crs", "f", "lang", "profile"}),
}
#: Les valeurs de `f` que pygeoapi sert réellement, mesurées par point d'accès.
_COVERAGE_FORMATS = frozenset({"json", "html", "netcdf"})
_EDR_FORMATS = frozenset({"json", "html"})
#: Les profils de réponse ; un seul tant qu'aucune famille de clients n'en
#: demande un autre (C8).
PROFILES = frozenset({"default"})


class CoverageQueryRefused(ValueError):
    """La requête ne peut pas être servie juste ; le message dit pourquoi."""


@dataclass
class Axes:
    """Les noms d'axes d'une collection, tels que le fichier les porte."""

    latitude: str
    longitude: str
    time: str | None = None


def _instant(value: str) -> str:
    value = value.strip().strip('"')
    if _UTC_SUFFIX.search(value):
        return _UTC_SUFFIX.sub("", value)
    if _OFFSET.search(value):
        raise CoverageQueryRefused(f"time {value!r} is not in UTC; give it in UTC.")
    return value


def _time_interval(axis: str, start: str, end: str) -> str:
    start, end = _instant(start), _instant(end)
    try:
        reversed_ = datetime.fromisoformat(start) > datetime.fromisoformat(end)
    except ValueError:
        reversed_ = False
    if reversed_:
        raise CoverageQueryRefused(f"{axis} interval starts after it ends.")
    return f'{axis}("{start}":"{end}")'


def _time_subset(axis: str, values: str) -> str:
    quoted = re.findall(r'"([^"]*)"', values)
    if not quoted:
        raise CoverageQueryRefused(f'quote the values of {axis}, as {axis}("2026-12-03T15:00:00").')
    if len(quoted) == 1:
        return _time_interval(axis, quoted[0], quoted[0])
    if len(quoted) == 2:
        return _time_interval(axis, quoted[0], quoted[1])
    raise CoverageQueryRefused(f"{axis} takes one value or one interval.")


def _datetime(axis: str, value: str) -> str:
    bounds = value.split("/")
    if len(bounds) == 1:
        return _time_interval(axis, bounds[0], bounds[0])
    if len(bounds) == 2 and ".." not in bounds and all(bounds):
        return _time_interval(axis, bounds[0], bounds[1])
    raise CoverageQueryRefused("datetime must be an instant or a closed interval.")


def _bbox_subset(values: Mapping[str, list[str]], axes: Axes) -> str:
    if len(values["bbox"]) > 1:
        raise CoverageQueryRefused("bbox is given more than once.")
    crs = values.get("bbox-crs", [CRS84])[-1]
    if crs not in _CRS84:
        raise CoverageQueryRefused(f"bbox-crs {crs!r} is not supported; give bbox in CRS84.")
    try:
        numbers = [float(v) for v in values["bbox"][0].split(",")]
    except ValueError as error:
        raise CoverageQueryRefused("bbox must be four numbers: west,south,east,north.") from error
    if len(numbers) != 4 or not all(math.isfinite(n) for n in numbers):
        raise CoverageQueryRefused("bbox must be four numbers: west,south,east,north.")
    west, south, east, north = numbers
    if south > north:
        raise CoverageQueryRefused("bbox south is greater than north.")
    if west > east:
        raise CoverageQueryRefused("bbox crossing the antimeridian is not supported.")
    return f"{axes.latitude}({south}:{north}),{axes.longitude}({west}:{east})"


def _bounded(names: list[str]) -> str:
    # Les noms viennent du client : bornés, pour que le refus ne renvoie pas
    # une requête arbitrairement longue.
    return ", ".join(name[:40] for name in names[:5]) + (", …" if len(names) > 5 else "")


def _closed(
    pairs: list[tuple[str, str]], admitted: frozenset[str], formats: frozenset[str]
) -> bool:
    """Refuser ce que le serveur ignorerait ; vrai si un `profile` est à retirer."""
    unknown = sorted({key for key, _ in pairs} - admitted)
    if unknown:
        raise CoverageQueryRefused(
            f"parameter(s) {_bounded(unknown)} not supported by this server; "
            f"supported: {', '.join(sorted(admitted))}."
        )
    for key, value in pairs:
        if key == "f" and value not in formats:
            raise CoverageQueryRefused(
                f"format {_bounded([value])} not served here; served: {', '.join(sorted(formats))}."
            )
        if key == "profile" and value not in PROFILES:
            raise CoverageQueryRefused(
                f"profile {_bounded([value])} does not exist; "
                f"profiles: {', '.join(sorted(PROFILES))}."
            )
    return any(key == "profile" for key, _ in pairs)


def check_edr_query(query: str, query_type: str) -> str:
    """La requête EDR sans son `profile`, ou le refus de ce que pygeoapi ignorerait."""
    pairs = parse_qsl(query, keep_blank_values=True)
    if not _closed(pairs, _EDR_ADMITTED[query_type], _EDR_FORMATS):
        return query
    return urlencode([(k, v) for k, v in pairs if k != "profile"])


def rewrite_query(query: str, axes: Axes) -> str:
    """La chaîne de requête réécrite, inchangée si rien n'est à corriger."""
    pairs = parse_qsl(query, keep_blank_values=True)
    profiled = _closed(pairs, _ADMITTED, _COVERAGE_FORMATS)
    values: dict[str, list[str]] = {}
    for key, value in pairs:
        values.setdefault(key.lower(), []).append(value)
    parts = []
    for subset in values.get("subset", []):
        found = list(_SUBSET_PART.finditer(subset))
        leftover = _SUBSET_PART.sub("", subset).replace(",", "").strip()
        if leftover:
            raise CoverageQueryRefused(f"subset {subset!r} is not understood.")
        parts.extend(found)
    rewritten: list[str] = []
    changed = False
    for part in parts:
        if axes.time is not None and part["axis"] == axes.time:
            new = _time_subset(part["axis"], part["values"])
            changed |= new != part.group(0)
            rewritten.append(new)
        else:
            rewritten.append(part.group(0))
    dropped = {"subset", "profile"}
    changed = changed or profiled
    if "datetime" in values:
        if axes.time is None:
            raise CoverageQueryRefused("this collection has no time axis; drop datetime.")
        if any(part["axis"] == axes.time for part in parts):
            raise CoverageQueryRefused(f"give the time either as datetime or as {axes.time}(…).")
        rewritten.append(_datetime(axes.time, values["datetime"][-1]))
        dropped.add("datetime")
        changed = True
    if "bbox" in values:
        if {axes.latitude, axes.longitude} & {part["axis"] for part in parts}:
            raise CoverageQueryRefused(
                f"give the area either as bbox or as {axes.latitude}(…),{axes.longitude}(…)."
            )
        rewritten.append(_bbox_subset(values, axes))
        dropped |= {"bbox", "bbox-crs"}
        changed = True
    if not changed:
        return query
    kept = [(k, v) for k, v in pairs if k.lower() not in dropped]
    if rewritten:
        kept.append(("subset", ",".join(rewritten)))
    return urlencode(kept)


async def _refuse(send: Send, reason: str, cors: bool) -> None:
    body = json.dumps(
        {"code": "InvalidParameterValue", "type": "InvalidParameterValue", "description": reason}
    ).encode("utf-8")
    headers = [
        (b"content-type", b"application/json"),
        (b"content-length", str(len(body)).encode("ascii")),
    ]
    # Le refus part avant l'intergiciel CORS de pygeoapi : sans cet en-tête,
    # une visionneuse d'une autre origine ne verrait qu'une erreur réseau, et
    # jamais la cause que le refus nomme.
    if cors:
        headers.append((b"access-control-allow-origin", b"*"))
    await send({"type": "http.response.start", "status": 400, "headers": headers})
    await send({"type": "http.response.body", "body": body})


class CoverageQuery:
    """Intergiciel ASGI : réécrit les requêtes Coverages et ferme les requêtes EDR."""

    def __init__(self, app: ASGIApp, axes: Mapping[str, Axes], *, cors: bool = False) -> None:
        self.app = app
        self.axes = dict(axes)
        self.cors = cors

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope.get("type") == "http":
            path = scope.get("path", "")
            # Monté sous un préfixe, le chemin le garde : sans ce retrait, la
            # réécriture serait sautée en silence.
            prefix = scope.get("root_path", "")
            if prefix and path.startswith(prefix):
                path = path[len(prefix) :]
            coverage = _COVERAGE_PATH.match(path)
            edr = _EDR_PATH.match(path)
            match = coverage or edr
            if match and match["collection"] in self.axes:
                query = scope.get("query_string", b"").decode("latin-1")
                try:
                    if coverage:
                        new = rewrite_query(query, self.axes[match["collection"]])
                    else:
                        new = check_edr_query(query, match["query"])
                except CoverageQueryRefused as refusal:
                    await _refuse(send, str(refusal), self.cors)
                    return
                if new != query:
                    scope = {**scope, "query_string": new.encode("latin-1")}
        await self.app(scope, receive, send)


__all__ = [
    "PROFILES",
    "Axes",
    "CoverageQuery",
    "CoverageQueryRefused",
    "check_edr_query",
    "rewrite_query",
]
