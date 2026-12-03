"""X10-DIV-0027 — un fichier servi sans compte annonce un accès restreint.

**Le constat**, sur un fichier GOES-19 ABI L2 CMIPC du canal 13, servi sans
compte et à l'identique par trois hébergeurs (même SHA-256 chez AWS, Google
et Azure, mesuré le 01/12/2026) : son attribut global `license` vaut

> Unclassified data.  Access is restricted to approved users only.

**Pourquoi c'est un écart et non une erreur de lecture** : le fichier est
publié dans un programme de diffusion ouverte, et la mention vient de la
chaîne de production d'origine. Un outil qui recopierait l'attribut
`license` dans sa sortie annoncerait une restriction que rien n'applique ;
un outil qui le jetterait effacerait ce que le producteur a écrit.

La parade est la troisième tension d'`AGENTS.md` : l'exploitabilité
l'emporte, à condition que la forme d'origine reste lisible à côté.

**Sonde manuelle** : lire un attribut netCDF-4 exige un lecteur HDF5, qu'une
sonde ne justifie pas seule.
"""

from __future__ import annotations

from datetime import date

from x10_client.probes import Handling, Mode, Nature, Probe, Side, Status

PROBE = Probe(
    identifier="X10-DIV-0027",
    title="Openly served GOES-19 files declare access restricted to approved users",
    nature=Nature.DIVERGENCE,
    status=Status.CONFIRMED,
    side=Side.SOURCE,
    observed_on=date(2026, 12, 1),
    producer="NOAA — GOES-R ground segment",
    artefact="ABI L2 CMIPC netCDF-4, global attribute license",
    workaround=(
        "`noaa_goes.open_granule` ne reprend pas l'attribut comme licence et "
        "le garde sous `x10_source_license_statement`."
    ),
    handling=Handling.WORKED_AROUND,
    mode=Mode.MANUAL,
    replay_note=(
        "Télécharger un fichier ABI-L2-CMIPC récent chez noaa-goes19 (AWS, sans "
        "compte) et lire l'attribut global `license` avec ncdump -h ou xarray."
    ),
)
