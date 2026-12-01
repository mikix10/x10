"""Lire l'en-tête d'un TIFF distant par plage d'octets — bibliothèque standard seulement.

**Pourquoi une sonde peut s'en passer de `rasterio`.** Ce que les écarts
d'imagerie mettent en cause tient dans les **répertoires d'image** du TIFF,
pas dans ses pixels : l'échelle et le décalage que GDAL déclare vivent dans
la balise 42112 (`GDAL_METADATA`), et un COG place tous ses répertoires en
tête de fichier. Quelques dizaines de kilo-octets suffisent donc à dire ce
qu'un fichier déclare, pour chacun de ses niveaux d'aperçu.

**Aucun analyseur XML n'est employé**, et c'est délibéré : le contenu de la
balise vient d'un tiers, et le skill `security` proscrit `xml.etree` nu sur
une entrée distante. Deux expressions régulières suffisent à ce qu'on y lit.

Le nom commence par `_` : le chargeur de catalogue ignore ces modules.
"""

from __future__ import annotations

import re
import struct

from _access import fetch

#: Ce qu'on lit d'un coup. Les répertoires d'un COG Sentinel-2 ou HLS tiennent
#: dans les premiers kilo-octets ; une valeur hors de la fenêtre déclenche une
#: lecture de plus plutôt qu'une erreur.
HEAD_BYTES = 65536

#: Bornes contre un fichier malformé, qui vient d'un tiers : sans elles,
#: un répertoire déclarant 65 535 entrées coûterait autant de requêtes.
MAX_ENTRIES = 4096
MAX_ASCII = 1024 * 1024

#: Balises lues. 42112 et 42113 sont les balises privées de GDAL.
WIDTH, HEIGHT, GDAL_METADATA, GDAL_NODATA = 256, 257, 42112, 42113

_ITEM = re.compile(r'<Item name="(?P<name>[A-Z_]+)" sample="0"[^>]*>(?P<value>[^<]*)</Item>')


def _range(url: str, start: int, length: int, entetes: dict[str, str]) -> bytes:
    """Une plage d'octets, et rien d'autre.

    Un hôte qui ignore `Range` répond `200` avec le fichier **depuis l'octet
    0** : accepté au début du fichier, tronqué à la longueur demandée, mais
    refusé ailleurs — les octets n'y seraient pas ceux qu'on croit lire.
    """
    code, corps = fetch(url, entetes={**entetes, "Range": f"bytes={start}-{start + length - 1}"})
    if code == 206 or (code == 200 and start == 0):
        return corps[:length]
    raise RuntimeError(f"Range request at byte {start} answered HTTP {code}.")


class TiffReader:
    """Les répertoires d'image d'un TIFF distant, sans en lire les pixels."""

    def __init__(self, url: str, entetes: dict[str, str] | None = None) -> None:
        self.url = url
        self.entetes = entetes or {}
        self.tete = _range(url, 0, HEAD_BYTES, self.entetes)
        ordre = self.tete[:2]
        if ordre not in (b"II", b"MM"):
            raise ValueError(f"Not a TIFF: first bytes are {self.tete[:4]!r}.")
        self.fin = "<" if ordre == b"II" else ">"
        version = struct.unpack(self.fin + "H", self.tete[2:4])[0]
        if version not in (42, 43):
            raise ValueError(f"Unknown TIFF version {version}.")
        self.big = version == 43
        #: Les plages lues hors de la tête, pour ne pas les redemander.
        self.lus: list[tuple[int, bytes]] = []

    def _octets(self, debut: int, longueur: int) -> bytes:
        if debut + longueur <= len(self.tete):
            return self.tete[debut : debut + longueur]
        for origine, morceau in self.lus:
            if origine <= debut and debut + longueur <= origine + len(morceau):
                return morceau[debut - origine : debut - origine + longueur]
        morceau = _range(self.url, debut, longueur, self.entetes)
        self.lus.append((debut, morceau))
        return morceau

    def _uint(self, debut: int, taille: int) -> int:
        forme = {2: "H", 4: "I", 8: "Q"}[taille]
        return int(struct.unpack(self.fin + forme, self._octets(debut, taille))[0])

    def directories(self) -> list[dict[int, object]]:
        """Chaque répertoire, réduit aux balises que les sondes lisent."""
        taille_off = 8 if self.big else 4
        position = self._uint(8 if self.big else 4, taille_off)
        repertoires: list[dict[int, object]] = []
        while position and len(repertoires) < 64:
            nombre = self._uint(position, 8 if self.big else 2)
            if nombre > MAX_ENTRIES:
                raise ValueError(f"Directory declares {nombre} entries, above {MAX_ENTRIES}.")
            entree0 = position + (8 if self.big else 2)
            largeur = 20 if self.big else 12
            # Le bloc entier d'un coup : une requête, et non une par champ.
            self._octets(entree0, nombre * largeur + taille_off)
            balises: dict[int, object] = {}
            for i in range(nombre):
                e = entree0 + i * largeur
                balise = self._uint(e, 2)
                if balise not in (WIDTH, HEIGHT, GDAL_METADATA, GDAL_NODATA):
                    continue
                genre = self._uint(e + 2, 2)
                compte = self._uint(e + 4, taille_off)
                champ = e + 4 + taille_off
                if genre == 2 and compte > MAX_ASCII:
                    raise ValueError(f"ASCII tag {balise} declares {compte} bytes.")
                if genre == 2:  # ASCII
                    debut = champ if compte <= taille_off else self._uint(champ, taille_off)
                    balises[balise] = self._octets(debut, compte).rstrip(b"\0").decode("latin-1")
                elif genre in (3, 4, 16):  # SHORT, LONG, LONG8
                    balises[balise] = self._uint(champ, {3: 2, 4: 4, 16: 8}[genre])
            repertoires.append(balises)
            position = self._uint(entree0 + nombre * largeur, taille_off)
        return repertoires


def declared(metadata: object) -> dict[str, float]:
    """L'échelle et le décalage que GDAL déclare pour la première bande."""
    if not isinstance(metadata, str):
        return {}
    trouve = {m["name"]: m["value"] for m in _ITEM.finditer(metadata)}
    return {cle.lower(): float(trouve[cle]) for cle in ("SCALE", "OFFSET") if cle in trouve}
