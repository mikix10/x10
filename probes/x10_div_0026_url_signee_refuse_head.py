"""X10-DIV-0026 — l'URL signée de la NASA refuse `HEAD`, et GDAL commence par là.

**Le constat**, sur un COG NASA HLS, avec un jeton utilisateur Earthdata
valide :

| Requête | Réponse |
|---|---|
| `GET` sur l'adresse du centre, jeton en `Bearer` | `303` vers une URL signée |
| `GET` avec plage sur l'URL signée | `206`, la plage demandée |
| `HEAD` sur l'URL signée | **`403`** |

GDAL interroge un fichier distant par `HEAD` avant de le lire. Il échoue
donc avec « not recognized as being in a supported file format » — un refus
d'accès qui se présente comme un fichier illisible. Sans jeton, le message
est **le même**.

La parade tient en une option : `CPL_VSIL_CURL_USE_HEAD=NO`. L'URL signée
porte en outre l'identifiant du compte en paramètre (`A-userid`) : elle ne
doit jamais atteindre un journal.

**Sonde manuelle** : elle exige un compte Earthdata, que chacun peut ouvrir.
"""

from __future__ import annotations

from datetime import date

from x10_client.probes import Handling, Mode, Nature, Probe, Side, Status

PROBE = Probe(
    identifier="X10-DIV-0026",
    title="NASA signed data URL rejects HEAD, which GDAL reports as an unreadable file",
    nature=Nature.DIVERGENCE,
    status=Status.CONFIRMED,
    side=Side.SOURCE,
    observed_on=date(2026, 12, 1),
    producer="NASA — LP DAAC Earthdata Cloud",
    artefact="HLS COG asset, CloudFront signed URL after Earthdata redirection",
    workaround=(
        "Lecture GDAL avec `CPL_VSIL_CURL_USE_HEAD=NO`, jeton en en-tête "
        "Bearer, et chaîne de requête retirée des journaux."
    ),
    handling=Handling.DOCUMENTED,
    mode=Mode.MANUAL,
    replay_note=(
        "Avec un jeton Earthdata : GET de l'actif B04 d'un item HLSL30 sans "
        "suivre la redirection, puis HEAD et GET avec plage sur l'adresse "
        "rendue ; enfin rasterio.open avec et sans CPL_VSIL_CURL_USE_HEAD=NO."
    ),
)
