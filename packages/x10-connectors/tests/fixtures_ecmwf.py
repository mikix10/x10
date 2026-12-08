"""Messages GRIB2 inertes pour les doublures du client ECMWF open data.

Un message porte ses sections 0 et 1 réelles — longueur totale, date de
référence — et du remplissage : assez pour que le connecteur lise le réseau
dans le fichier, sans pile de décodage.
"""

from __future__ import annotations

import struct
from datetime import UTC, datetime

#: Le réseau que les doublures publient comme le plus récent.
RESEAU = datetime(2026, 12, 7, 6, tzinfo=UTC)


def message(run: datetime = RESEAU, size: int = 1024) -> bytes:
    """Un message GRIB2 de `size` octets, daté de `run` en section 1."""
    section1 = struct.pack(
        ">IBHHBBBHBBBBB",
        21,
        1,
        98,
        0,
        34,
        0,
        1,
        run.year,
        run.month,
        run.day,
        run.hour,
        run.minute,
        run.second,
    )
    section0 = b"GRIB" + b"\x00\x00" + bytes([0, 2]) + struct.pack(">Q", size)
    corps = section0 + section1
    return corps + b"\x00" * (size - len(corps) - 4) + b"7777"


def latest(request: dict[str, object]) -> datetime:
    """Comme le client officiel : une date **sans fuseau**, en UTC."""
    return RESEAU.replace(tzinfo=None)


__all__ = ["RESEAU", "latest", "message"]
