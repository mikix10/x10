"""Réécrire une requête OGC API en la forme que pygeoapi 0.24 sert juste.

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
- Une valeur unique devient un intervalle dégénéré.
- Le suffixe `Z` ou `+00:00` est retiré : CF définit l'axe en UTC quand ses
  unités ne nomment pas de fuseau.
- `datetime` devient un `subset` sur l'axe daté.

**La grammaire est une table fermée, et sa version de norme est nommée.**

Coverages suit le brouillon *OGC API - Coverages Part 1* 1.0.0rc4 :
- une valeur temporelle unique est l'**instant exact**, ses composantes
  omises valant zéro : `"2026-12-02"` est minuit, pas la journée ;
- dans un intervalle, la borne de fin s'étend à sa plus petite composante :
  `"2026-12-02":"2026-12-02"` couvre la journée ;
- `*` vaut la borne de l'axe, en bas comme en haut, et seul il vaut le
  dernier pas ; `datetime` s'ouvre par `..` ou par une borne vide, `subset`
  par `*` seulement ;
- des `subset` répétés se fusionnent, mais un même axe donné deux fois est
  refusé ; `time` désigne l'axe daté, quel que soit son nom dans le fichier.

EDR suit *OGC API - EDR* 1.1, A.5.9 : `datetime` est un instant RFC 3339 ou
un intervalle, fermé ou ouvert par `..`. Deux tolérances : l'heure sans
secondes est lue `:00`, et une borne vide vaut `..`. Le décalage est exigé,
comme RFC 3339 l'exige : `Z`, `+00:00` ou `-00:00` ; une heure sans décalage
est refusée plutôt que lue UTC. Sous Coverages, le brouillon permet de
l'omettre, et l'heure est alors lue UTC. Une date seule est
refusée : `position` la lirait comme la journée, `cube` comme minuit. Sur
`position`, un instant devient l'intervalle dégénéré qu'il désigne : pygeoapi
le comparerait à la seule date, et rendrait 204 sur un pas existant.

**Un intervalle inversé est refusé partout**, `subset`, `datetime` ou `bbox`,
EDR comme Coverages : pygeoapi le remettait à l'endroit en silence sur EDR, et
rendait 204 sur Coverages.

**Tout ce qu'on ne sait pas réécrire est refusé en 400, avec sa cause**, et
jamais transmis : pygeoapi l'ignorerait, l'écraserait ou lèverait. Cela
couvre :
- un autre `bbox-crs` que CRS84 ;
- une traversée de l'antiméridien ;
- un autre fuseau qu'UTC ;
- un `bbox` accompagné d'un `subset` sur la latitude ou la longitude.
  pygeoapi remplacerait en silence le `subset` d'un seul axe par l'emprise ;
- un `subset` illisible ;
- un `datetime` sur une collection sans axe daté ;
- **un paramètre répété**, hors `subset` : pygeoapi n'en garderait que la
  dernière valeur, sans le dire ;
- **tout paramètre hors de la liste admise.** pygeoapi 0.24 ne lit que
  `bbox`, `bbox-crs`, `datetime`, `subset`, `properties`, `f` et `lang`, et
  ignore le reste sans le dire : `scaleSize`, envoyé par le pilote `OGCAPI` de
  GDAL, ramenait la grille entière, 1440 sur 721 pour 256 sur 256 demandés
  (mesuré le 04/12/2026). La liste est fermée plutôt que les cas : le
  prochain paramètre ignoré est refusé sans qu'on ait à le connaître (C4).
- **un format hors de ceux que pygeoapi sert réellement.** Sur `/coverage`, un
  `f` inconnu (`geotiff`, `zarr`, `jsonld`) prend le chemin du format natif.

**Les requêtes EDR `position` et `cube` suivent la même règle** : pygeoapi
ignore en silence `bbox`, `z`, `limit`, `within` sur `position`, `coords` et
`z` sur `cube`, et `f=jsonld` rend du CoverageJSON (mesuré le 04/12/2026).
Chaque point d'accès a sa liste admise.

**`/collections/{c}/instances` n'existe pas ici, et le dit en 404** : la
classe *Instances* d'EDR n'est pas implémentée, et pygeoapi servait des
données sous n'importe quel identifiant d'instance.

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
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import parse_qsl, urlencode

from x10_api.collection import CRS84

Scope = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[MutableMapping[str, Any]]]
Send = Callable[[MutableMapping[str, Any]], Awaitable[None]]
ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]

_COVERAGE_PATH = re.compile(r"^/collections/(?P<collection>[^/]+)/coverage/?$")
_EDR_PATH = re.compile(r"^/collections/(?P<collection>[^/]+)/(?P<query>position|cube)/?$")
_INSTANCES_PATH = re.compile(r"^/collections/[^/]+/instances(?:/.*)?$")
_CRS84 = {CRS84, "CRS84", "OGC:CRS84"}
_SUBSET_PART = re.compile(r'(?P<axis>[A-Za-z_][\w.-]*)\((?P<values>(?:"[^"]*"|[^)"])*)\)')
#: `+` non encodé arrive en espace : ` 00:00` est le `+00:00` d'un client.
#: `-00:00` est de l'UTC dont le décalage local est inconnu (RFC 3339 §4.3).
_UTC_SUFFIX = re.compile(r"([Zz]|[+ -]00:00)$")
_OFFSET = re.compile(r"[+ -]\d{2}:\d{2}$")
#: Une date, suivie ou non d'une heure ; les secondes sont facultatives.
_DATE_TIME = re.compile(
    r"^(?P<date>\d{4}-\d{2}-\d{2})"
    r"(?:[Tt](?P<hour>\d{2}):(?P<minute>\d{2})(?::(?P<second>\d{2})(?P<fraction>\.\d+)?)?)?$"
)
#: L'axe daté, sous le nom que lui donne le brouillon Coverages.
_TIME_ALIAS = "time"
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
    #: Les bornes de chaque axe, en texte, par nom d'axe : ce que vaut `*` ou
    #: `..`. Un axe absent n'admet pas de borne ouverte.
    extent: dict[str, tuple[str, str]] = field(default_factory=dict)
    #: Les paramètres servis ; vide, `parameter-name` n'est pas vérifié.
    parameters: frozenset[str] = frozenset()


@dataclass(frozen=True)
class _Instant:
    """Un instant demandé : son début, et la fin de sa plus petite composante."""

    start: datetime
    end: datetime
    #: Le texte normalisé, à la précision donnée par le client.
    text: str

    @property
    def exact(self) -> str:
        return self.start.isoformat()


def _instant(value: str, *, date_only: bool, offset_required: bool = False) -> _Instant:
    """Lire une date-heure UTC ; une date seule n'est admise que si `date_only`."""
    raw = value.strip()
    if _UTC_SUFFIX.search(raw):
        raw = _UTC_SUFFIX.sub("", raw)
    elif _OFFSET.search(raw):
        raise CoverageQueryRefused(f"time {value!r} is not in UTC; give it in UTC.")
    elif offset_required and "T" in raw.upper():
        raise CoverageQueryRefused(
            f"time {value[:40]!r} has no UTC offset; give it as {value[:40]}Z (RFC 3339)."
        )
    match = _DATE_TIME.match(raw)
    if match is None:
        raise CoverageQueryRefused(
            f"time {value[:40]!r} is not a date-time; give it as 2026-12-03T15:00:00Z."
        )
    if match["hour"] is None and not date_only:
        raise CoverageQueryRefused(
            f"time {value!r} has no time of day; give a full date-time, as {value}T00:00:00Z."
        )
    text = raw.replace("t", "T")
    try:
        start = datetime.fromisoformat(text)
    except ValueError as error:
        raise CoverageQueryRefused(f"time {value!r} is not a valid date-time.") from error
    if match["hour"] is None:
        step = timedelta(days=1)
    elif match["second"] is None:
        step = timedelta(minutes=1)
    elif match["fraction"] is None:
        step = timedelta(seconds=1)
    else:
        step = timedelta(microseconds=1)
    return _Instant(start, start + step, text)


def _ordered(axis: str, start: _Instant, end: _Instant) -> None:
    if start.start >= end.end:
        raise CoverageQueryRefused(f"{axis} interval starts after it ends.")


def _bound(axes: Axes, axis: str, index: int) -> str:
    try:
        return axes.extent[axis][index]
    except KeyError:
        raise CoverageQueryRefused(
            f"the extent of {axis} is not known here; give a closed interval."
        ) from None


def _time_bounds(axis: str, low: str | None, high: str | None, axes: Axes) -> str:
    """L'intervalle temporel Coverages ; `None` est une borne ouverte."""
    start = _instant(low, date_only=True) if low is not None else None
    end = _instant(high, date_only=True) if high is not None else None
    if start is not None and end is not None:
        _ordered(axis, start, end)
    # Le début vaut le début de sa composante, la fin s'étend à la sienne :
    # pandas le fait pour une chaîne partielle, comme le brouillon le demande.
    first = start.text if start is not None else _bound(axes, axis, 0)
    last = end.text if end is not None else _bound(axes, axis, 1)
    return f'{axis}("{first}":"{last}")'


def _time_bounds_of(axis: str, values: str) -> list[str | None]:
    """Les bornes d'un `subset` temporel : un texte cité, ou `*` (`None`)."""
    bounds = [""]
    for token in re.findall(r'"[^"]*"|:|[^:"]+', values):
        if token == ":":
            bounds.append("")
        else:
            bounds[-1] += token.strip()
    if any(b not in ("", "*") and not (len(b) > 1 and b[0] == b[-1] == '"') for b in bounds):
        raise CoverageQueryRefused(f'quote the values of {axis}, as {axis}("2026-12-03T15:00:00").')
    if len(bounds) > 2:
        raise CoverageQueryRefused(f"{axis} takes one value or one interval.")
    if any(b == "" for b in bounds):
        raise CoverageQueryRefused(f"{axis} has an empty bound; write an open bound as *.")
    return [None if b == "*" else b[1:-1] for b in bounds]


def _time_subset(axis: str, values: str, axes: Axes) -> str:
    bounds = _time_bounds_of(axis, values)
    if len(bounds) == 2:
        return _time_bounds(axis, bounds[0], bounds[1], axes)
    [value] = bounds
    # Une valeur unique est une tranche à l'instant exact ; `*` seul, le
    # dernier pas (/req/subsetting-general/wildcard-limits).
    exact = _instant(value, date_only=True).exact if value is not None else _bound(axes, axis, 1)
    return f'{axis}("{exact}":"{exact}")'


def _number(axis: str, value: str) -> float:
    try:
        number = float(value)
    except ValueError:
        number = math.nan
    if not math.isfinite(number):
        raise CoverageQueryRefused(f"{axis} takes numbers; {value[:40]!r} is not one.")
    return number


def _numeric_subset(axis: str, values: str, axes: Axes) -> str:
    bounds = [b.strip() for b in values.split(":")]
    if len(bounds) == 1 and bounds[0] != "*":
        _number(axis, bounds[0])
        return f"{axis}({bounds[0]}:{bounds[0]})"
    if len(bounds) != 2:
        raise CoverageQueryRefused(f"{axis} takes one value or one interval.")
    low = bounds[0] if bounds[0] != "*" else _bound(axes, axis, 0)
    high = bounds[1] if bounds[1] != "*" else _bound(axes, axis, 1)
    # Seules les bornes données par le client se comparent : une borne `*`
    # au-delà de l'autre est une intersection vide, pas une erreur.
    if _number(axis, low) > _number(axis, high) and "*" not in bounds:
        raise CoverageQueryRefused(f"{axis} interval starts after it ends.")
    return f"{axis}({low}:{high})"


def _datetime(axis: str, value: str, axes: Axes) -> str:
    """`datetime` Coverages : instant, ou intervalle ouvert par `..` ou une borne vide."""
    bounds = value.split("/")
    if len(bounds) == 1:
        return _time_subset(axis, f'"{value}"', axes)
    if len(bounds) == 2:
        low, high = (None if b in ("", "..") else b for b in bounds)
        if low is None and high is None:
            raise CoverageQueryRefused("datetime interval is open at both ends.")
        return _time_bounds(axis, low, high, axes)
    raise CoverageQueryRefused("datetime must be an instant or an interval.")


def _bbox_numbers(value: str) -> list[float]:
    try:
        numbers = [float(v) for v in value.split(",")]
    except ValueError as error:
        raise CoverageQueryRefused("bbox must be four numbers: west,south,east,north.") from error
    if len(numbers) != 4 or not all(math.isfinite(n) for n in numbers):
        raise CoverageQueryRefused("bbox must be four numbers: west,south,east,north.")
    west, south, east, north = numbers
    if south > north:
        raise CoverageQueryRefused("bbox south is greater than north.")
    if west > east:
        raise CoverageQueryRefused("bbox crossing the antimeridian is not supported.")
    return numbers


def _bbox_subset(values: Mapping[str, list[str]], axes: Axes) -> str:
    crs = values.get("bbox-crs", [CRS84])[-1]
    if crs not in _CRS84:
        raise CoverageQueryRefused(f"bbox-crs {crs!r} is not supported; give bbox in CRS84.")
    west, south, east, north = _bbox_numbers(values["bbox"][0])
    return f"{axes.latitude}({south}:{north}),{axes.longitude}({west}:{east})"


def _bounded(names: list[str]) -> str:
    # Les noms viennent du client : bornés, pour que le refus ne renvoie pas
    # une requête arbitrairement longue.
    return ", ".join(name[:40] for name in names[:5]) + (", …" if len(names) > 5 else "")


def _closed(
    pairs: list[tuple[str, str]],
    admitted: frozenset[str],
    formats: frozenset[str],
    repeatable: frozenset[str] = frozenset(),
) -> bool:
    """Refuser ce que le serveur ignorerait ; vrai si un `profile` est à retirer."""
    unknown = sorted({key for key, _ in pairs} - admitted)
    if unknown:
        raise CoverageQueryRefused(
            f"parameter(s) {_bounded(unknown)} not supported by this server; "
            f"supported: {', '.join(sorted(admitted))}."
        )
    keys = [key for key, _ in pairs]
    repeated = sorted({key for key in keys if keys.count(key) > 1} - repeatable)
    if repeated:
        # pygeoapi ne garderait que la dernière valeur, sans le dire.
        raise CoverageQueryRefused(f"parameter(s) {_bounded(repeated)} given more than once.")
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


def _edr_instant(value: str) -> _Instant:
    return _instant(value, date_only=False, offset_required=True)


def _edr_datetime(value: str, query_type: str, axes: Axes | None) -> str:
    """`datetime` EDR sous la forme que pygeoapi sert juste, ou son refus."""
    if "," in value:
        raise CoverageQueryRefused(
            "datetime lists are not supported (EDR 1.2); give one instant or one interval."
        )
    bounds = value.split("/")
    if len(bounds) == 1:
        exact = f"{_edr_instant(value).exact}Z"
        # pygeoapi compare un instant de `position` à la seule date des pas :
        # 204 sur un pas qui existe. L'intervalle dégénéré le sélectionne.
        return f"{exact}/{exact}" if query_type == "position" else exact
    if len(bounds) != 2:
        raise CoverageQueryRefused("datetime must be an instant or an interval.")
    low, high = (None if b in ("", "..") else _edr_instant(b) for b in bounds)
    if low is not None and high is not None:
        # Sous EDR, une borne est l'instant exact qu'elle nomme (D1).
        if low.start > high.start:
            raise CoverageQueryRefused("datetime interval starts after it ends.")
        return f"{low.exact}Z/{high.exact}Z"
    extent = axes.extent.get(axes.time) if axes is not None and axes.time else None
    if extent is not None:
        # pygeoapi borne `..` par l'axe, puis remet à l'endroit un intervalle
        # inversé : une borne au-delà du domaine rendrait le pas extrême. Le
        # domaine connu, l'intervalle se ferme ici, vide s'il doit l'être.
        first, last = (datetime.fromisoformat(e) for e in extent)
        if low is not None:
            return f"{low.exact}Z/{max(low.start, last).isoformat()}Z"
        if high is not None:
            return f"{min(high.start, first).isoformat()}Z/{high.exact}Z"
    if low is not None:
        return f"{low.exact}Z/.."
    if high is not None:
        return f"../{high.exact}Z"
    raise CoverageQueryRefused("datetime interval is open at both ends.")


def check_edr_query(query: str, query_type: str, *, axes: Axes | None = None) -> str:
    """La requête EDR sous la forme que pygeoapi sert juste, ou son refus."""
    pairs = parse_qsl(query, keep_blank_values=True)
    profiled = _closed(pairs, _EDR_ADMITTED[query_type], _EDR_FORMATS)
    kept: list[tuple[str, str]] = []
    changed = profiled
    for key, value in pairs:
        if key == "profile":
            continue
        if key == "bbox":
            _bbox_numbers(value)
        if key == "parameter-name" and axes is not None and axes.parameters:
            # pygeoapi rend 204 si un seul des noms est inconnu.
            unknown = sorted(set(value.split(",")) - axes.parameters)
            if unknown:
                raise CoverageQueryRefused(
                    f"parameter-name {_bounded(unknown)} not served; "
                    f"served: {_bounded(sorted(axes.parameters))}."
                )
        if key == "datetime":
            if axes is not None and axes.time is None:
                raise CoverageQueryRefused("this collection has no time axis; drop datetime.")
            new = _edr_datetime(value, query_type, axes)
            changed |= new != value
            value = new
        kept.append((key, value))
    if not changed:
        return query
    return urlencode(kept)


def _subset_parts(values: Mapping[str, list[str]], axes: Axes) -> list[tuple[str, str]]:
    """Les parties de tous les `subset`, fusionnées, l'alias `time` résolu."""
    parts: list[tuple[str, str]] = []
    known = {axes.latitude, axes.longitude, _TIME_ALIAS} | ({axes.time} if axes.time else set())
    for subset in values.get("subset", []):
        position = 0
        while True:
            part = _SUBSET_PART.match(subset, position)
            if part is None:
                raise CoverageQueryRefused(f"subset {subset[:80]!r} is not understood.")
            axis = part["axis"]
            if axis not in known and axis.lower() in {k.lower() for k in known}:
                [right] = [k for k in known if k.lower() == axis.lower()]
                raise CoverageQueryRefused(
                    f"subset axis {axis[:40]!r} is unknown; axis names are case-sensitive: {right}."
                )
            if axis == _TIME_ALIAS and axes.time is not None:
                axis = axes.time
            parts.append((axis, part["values"]))
            position = part.end()
            if position == len(subset):
                break
            # Une seule virgule entre deux parties, et rien d'autre.
            if subset[position] != ",":
                raise CoverageQueryRefused(f"subset {subset[:80]!r} is not understood.")
            position += 1
    axes_named = [axis for axis, _ in parts]
    repeated = sorted({a for a in axes_named if axes_named.count(a) > 1})
    if repeated:
        raise CoverageQueryRefused(f"subset axis {_bounded(repeated)} given more than once.")
    return parts


def rewrite_query(query: str, axes: Axes) -> str:
    """La chaîne de requête réécrite, inchangée si rien n'est à corriger."""
    pairs = parse_qsl(query, keep_blank_values=True)
    profiled = _closed(pairs, _ADMITTED, _COVERAGE_FORMATS, frozenset({"subset"}))
    values: dict[str, list[str]] = {}
    for key, value in pairs:
        values.setdefault(key.lower(), []).append(value)
    parts = _subset_parts(values, axes)
    rewritten: list[str] = []
    for axis, part_values in parts:
        if axis == axes.time:
            rewritten.append(_time_subset(axis, part_values, axes))
        else:
            rewritten.append(_numeric_subset(axis, part_values, axes))
    changed = profiled or len(values.get("subset", [])) > 1
    changed |= ",".join(rewritten) != ",".join(values.get("subset", []))
    dropped = {"subset", "profile"}
    if "datetime" in values:
        if axes.time is None:
            raise CoverageQueryRefused("this collection has no time axis; drop datetime.")
        if any(axis == axes.time for axis, _ in parts):
            raise CoverageQueryRefused(f"give the time either as datetime or as {axes.time}(…).")
        rewritten.append(_datetime(axes.time, values["datetime"][0], axes))
        dropped.add("datetime")
        changed = True
    if "bbox" in values:
        if {axes.latitude, axes.longitude} & {axis for axis, _ in parts}:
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


async def _refuse(
    send: Send, reason: str, cors: bool, status: int = 400, code: str = "InvalidParameterValue"
) -> None:
    body = json.dumps({"code": code, "type": code, "description": reason}).encode("utf-8")
    headers = [
        (b"content-type", b"application/json"),
        (b"content-length", str(len(body)).encode("ascii")),
    ]
    # Le refus part avant l'intergiciel CORS de pygeoapi : sans cet en-tête,
    # une visionneuse d'une autre origine ne verrait qu'une erreur réseau, et
    # jamais la cause que le refus nomme.
    if cors:
        headers.append((b"access-control-allow-origin", b"*"))
    await send({"type": "http.response.start", "status": status, "headers": headers})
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
            if _INSTANCES_PATH.match(path):
                await _refuse(
                    send,
                    "instances are not served: this server does not implement "
                    "the EDR Instances class.",
                    self.cors,
                    status=404,
                    code="NotFound",
                )
                return
            coverage = _COVERAGE_PATH.match(path)
            edr = _EDR_PATH.match(path)
            match = coverage or edr
            if match and match["collection"] in self.axes:
                query = scope.get("query_string", b"").decode("latin-1")
                axes = self.axes[match["collection"]]
                try:
                    if coverage:
                        new = rewrite_query(query, axes)
                    else:
                        new = check_edr_query(query, match["query"], axes=axes)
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
