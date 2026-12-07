"""La configuration de pygeoapi, engendrée depuis les sorties et le catalogue.

**X10 n'importe pas pygeoapi pour le configurer** : il en écrit le fichier
de configuration, et pygeoapi tourne tel quel. Le paquet fournit le
mécanisme ; l'appelant fournit les valeurs de service (C6).

Trois réglages corrigent des défauts mesurés de pygeoapi 0.24 (voir
`docs/exposition-ogc.md`) :
- `storage_crs` est déclaré, parce que son analyse depuis la variable `crs`
  lève sur un attribut entier NumPy. La sphère d'origine reste lisible dans
  la description de la collection ;
- `time_field` désigne l'axe daté réel, parce que la détection par le nom
  `time` retiendrait l'heure du réseau ;
- la licence de chaque collection est un lien `rel=license`, parce que la
  donnée servie ne porte pas les attributs globaux du fichier.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from x10_api.collection import CRS84, Collection

RECORDS_COLLECTION = "catalogue"


@dataclass
class Service:
    """Les valeurs propres à un déploiement : elles ne se devinent pas."""

    title: str
    url: str
    contact: str
    #: La licence des *métadonnées* du service, pas celle des données :
    #: chaque collection porte la sienne.
    metadata_license_name: str
    metadata_license_url: str
    description: str = ""
    #: Fond de carte des pages HTML de pygeoapi. Vide par défaut : aucune
    #: requête vers un tiers sans que le déploiement l'ait décidé.
    map_url: str = ""
    map_attribution: str = ""
    #: Autoriser les requêtes d'une autre origine (`Access-Control-Allow-Origin:
    #: *`). Désactivé par défaut : c'est au déploiement de dire qu'une
    #: visionneuse servie ailleurs doit pouvoir lire l'API.
    cors: bool = False


def _grid_description(native: Mapping[str, str]) -> str:
    grid_name = native.get("grid_mapping_name", "unknown")
    radius = native.get("earth_radius")
    if radius:
        return f"{grid_name} on a sphere of radius {radius} m"
    semi_major = native.get("semi_major_axis")
    if semi_major:
        return f"{grid_name}, semi-major axis {semi_major} m"
    return grid_name


def _license_text(c: Collection) -> str:
    """L'identifiant, et l'attribut brut à côté quand il dit autre chose (C5)."""
    if c.license_id is None or c.license_id == c.license:
        return c.license
    if c.license_url is not None:
        return f"{c.license_id} ({c.license_url})"
    return f"{c.license_id}; license attribute: {c.license}"


def _resource(c: Collection) -> dict[str, Any]:
    common_provider: dict[str, Any] = {
        "data": str(c.path),
        "format": {"name": "netcdf", "mimetype": "application/x-netcdf"},
        "x_field": c.longitude,
        "y_field": c.latitude,
        "storage_crs": CRS84,
    }
    if c.time is not None:
        common_provider["time_field"] = c.time
    # La licence est toujours dite en clair, lien ou non : un client qui ne
    # suit pas les liens la lit quand même.
    parts = [f"{c.title}."]
    # Une adresse stable sert le dernier réseau complet : la description dit
    # lequel, avant la licence, pour qui lit la liste des collections.
    if c.reference_time is not None:
        parts.append(f"Forecast reference time: {c.reference_time}.")
    parts.append(f"License: {_license_text(c)}.")
    if c.producer:
        parts.append(f"Producer: {c.producer}.")
    if c.licensor:
        role = f" ({c.licensor_role})" if c.licensor_role else ""
        parts.append(f"Licensor{role}: {c.licensor}.")
    if c.attribution:
        parts.append(f"Required attribution: {c.attribution}")
    parts.extend(f"{name}: {value}" for name, value in c.terms.items())
    if c.history:
        # La trace d'audit CF, la même que celle du fichier et du COG.
        parts.append(f"History: {c.history}")
    if c.unitless:
        parts.append(f"Not served, no units: {', '.join(c.unitless)}.")
    parts.append(
        f"Native grid: {_grid_description(c.native_crs)}; coordinates are served as CRS84."
    )
    links = []
    if c.license_url is not None:
        links.append(
            {
                "type": "text/html",
                "rel": "license",
                "title": c.license_id or c.license_url,
                "href": c.license_url,
            }
        )
    return {
        "type": "collection",
        "title": c.title,
        "description": " ".join(parts),
        "keywords": list(c.variables),
        "links": links,
        "extents": {"spatial": {"bbox": list(c.bbox), "crs": CRS84}},
        "providers": [
            # Le fournisseur par défaut fixe le type de la collection. Typée
            # EDR, elle ne publie aucun lien `coverage`, et un client Coverages
            # n'en voit aucune ; les liens EDR, eux, sont ajoutés dans tous les cas.
            {"type": "coverage", "name": "xarray", "default": True, **common_provider},
            {"type": "edr", "name": "xarray-edr", **common_provider},
        ],
    }


def write_records(records: Iterable[Mapping[str, Any]], target: Path) -> Path:
    """Écrire des enregistrements OGC API Records au format que lit TinyDB."""
    table = {str(i): dict(r) for i, r in enumerate(records, start=1)}
    target.write_text(
        json.dumps({"_default": table}, ensure_ascii=False, sort_keys=True), encoding="utf-8"
    )
    return target


def build(
    service: Service, collections: Iterable[Collection], records: Path | None = None
) -> dict[str, Any]:
    """La configuration complète, prête à sérialiser en YAML."""
    resources: dict[str, Any] = {}
    for c in collections:
        if c.identifier in resources or c.identifier == RECORDS_COLLECTION:
            raise ValueError(f"Duplicate collection identifier: {c.identifier!r}.")
        resources[c.identifier] = _resource(c)
    if records is not None:
        resources[RECORDS_COLLECTION] = {
            "type": "collection",
            "title": "X10 catalogue",
            "description": "Datasets X10 can acquire, with their origins and licences.",
            "keywords": ["catalogue"],
            "extents": {"spatial": {"bbox": [-180, -90, 180, 90], "crs": CRS84}},
            "providers": [
                {
                    "type": "record",
                    "name": "TinyDBCatalogue",
                    "data": str(records),
                    "id_field": "id",
                    "time_field": "time",
                    "title_field": "title",
                }
            ],
        }
    return {
        "server": {
            "bind": {"host": "127.0.0.1", "port": 5000},
            "url": service.url,
            "mimetype": "application/json; charset=UTF-8",
            "encoding": "utf-8",
            "languages": ["en-US"],
            "limits": {"default_items": 10, "max_items": 100},
            "map": {"url": service.map_url, "attribution": service.map_attribution},
            "cors": service.cors,
        },
        "logging": {"level": "ERROR"},
        "metadata": {
            "identification": {
                "title": service.title,
                "description": service.description or service.title,
                "keywords": ["open-data", "meteorology"],
                "terms_of_service": service.url,
                "url": service.url,
            },
            "license": {
                "name": service.metadata_license_name,
                "url": service.metadata_license_url,
            },
            "provider": {"name": service.contact, "url": service.url},
            "contact": {"name": service.contact},
        },
        "resources": resources,
    }


__all__ = ["RECORDS_COLLECTION", "Service", "build", "write_records"]
