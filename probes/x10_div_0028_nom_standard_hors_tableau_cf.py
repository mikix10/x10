"""X10-DIV-0028 — un nom standard que le tableau CF ne connaît pas.

**Le constat.** Les fichiers GOES-19 ABI L2 CMIP des canaux réfléchis (1 à 6)
posent sur `CMI` le nom standard
`toa_lambertian_equivalent_albedo_multiplied_by_cosine_solar_zenith_angle`.
Ce nom **n'est pas** dans le tableau officiel des noms standards CF,
version 95, relu le 01/12/2026 par le test de cohérence du dépôt.

**Comment il a été trouvé** : repris du producteur dans la table des noms
de l'imagerie, il a été refusé par le contrôle qui confronte tout nom
commis au tableau officiel. Le contrôle existait pour le GRIB ; il a couvert
l'imagerie sans rien ajouter.

**La conséquence** : un outil qui recopie l'attribut écrit un fichier qui se
dit CF et ne l'est pas. La parade est la règle du dépôt — **retirer plutôt
que renommer** : la grandeur sort sans nom standard, son unité et son
libellé restent, et le nom du producteur est gardé à côté.

**Sonde manuelle** : lire un attribut netCDF-4 exige un lecteur HDF5.
"""

from __future__ import annotations

from datetime import date

from x10_client.probes import Handling, Mode, Nature, Probe, Side, Status

PROBE = Probe(
    identifier="X10-DIV-0028",
    title="GOES-19 reflective channels carry a standard name absent from the CF table",
    nature=Nature.NON_CONFORMITY,
    status=Status.CONFIRMED,
    side=Side.SOURCE,
    observed_on=date(2026, 12, 1),
    producer="NOAA — GOES-R ground segment",
    artefact="ABI L2 CMIP netCDF-4, variable CMI, channels 1 to 6",
    clause=(
        "CF Conventions 1.11, section 3.3: a standard_name must be taken from the "
        "standard name table; table version 95 has no such entry."
    ),
    workaround=(
        "`noaa_goes.open_granule` retire le nom, garde l'unité et le libellé, et "
        "conserve le nom du producteur sous `x10_source_standard_name`."
    ),
    handling=Handling.WORKED_AROUND,
    mode=Mode.MANUAL,
    replay_note=(
        "Lire l'attribut standard_name de CMI d'un fichier ABI-L2-CMIPC du canal 2 "
        "(noaa-goes19, sans compte), puis le chercher dans le tableau CF courant."
    ),
)
