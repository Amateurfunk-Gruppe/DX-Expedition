# -*- coding: utf-8 -*-
"""Bandknöpfe: Bandgrenzen, Start-Frequenz in CW je Band und welche Bänder das Funkgerät überhaupt hat.

Ein Klick stellt das Funkgerät auf die zuletzt in CW benutzte Frequenz des Bandes (sonst auf die Vorgabe unten)
und schaltet auf CW. Gesendet wird damit noch nichts – ob dort gesendet werden darf, prüft weiterhin der
Bandplan (cwk_bandplan) vor jeder Aussendung."""

# (Knopf, Band, von Hz, bis Hz, Vorgabe in CW Hz) – Bandgrenzen IARU Region 1 / Deutschland
BAENDER = [
    ("160", "160m", 1810000, 2000000, 1830000),
    ("80", "80m", 3500000, 3800000, 3540000),
    ("60", "60m", 5351500, 5366500, 5353000),
    ("40", "40m", 7000000, 7200000, 7025000),
    ("30", "30m", 10100000, 10150000, 10120000),
    ("20", "20m", 14000000, 14350000, 14040000),
    ("17", "17m", 18068000, 18168000, 18080000),
    ("15", "15m", 21000000, 21450000, 21040000),
    ("12", "12m", 24890000, 24990000, 24900000),
    ("10", "10m", 28000000, 29700000, 28025000),
    ("6", "6m", 50000000, 52000000, 50090000),
    ("2", "2m", 144000000, 146000000, 144050000),
    ("70", "70cm", 430000000, 440000000, 432050000),
]
BAND = {b[0]: b for b in BAENDER}

_KW_6M = {"160", "80", "60", "40", "30", "20", "17", "15", "12", "10", "6"}
# Welche Bänder das Gerät hat (unbekanntes Gerät: alle)
GERAETE = {
    "Icom IC-7300": _KW_6M,
    "Icom IC-7610": _KW_6M,
    "Icom IC-705": set(BAND),
    "Icom IC-9700": {"2", "70"},
    "Yaesu FT-991A": set(BAND),
}
for _n in ("Yaesu FT-891", "Yaesu FT-710", "Yaesu FTDX-10", "Yaesu FTDX-101D", "Yaesu FTDX-101MP", "Yaesu FT-950",
           "Yaesu FT-450D", "Yaesu FTDX-3000"):
    GERAETE[_n] = _KW_6M


def name(knopf):
    """„10“ → „10 m“, „70“ → „70 cm“."""
    band = BAND[knopf][1]
    return band[:-2] + " cm" if band.endswith("cm") else band[:-1] + " m"


def band_von(hz):
    """Knopf des Bandes, in dem hz liegt, oder None."""
    if not hz:
        return None
    for b in BAENDER:
        if b[2] <= hz <= b[3]:
            return b[0]
    return None


def verfuegbar(geraet):
    return GERAETE.get(geraet, set(BAND))


def ziel(knopf, gemerkt=None):
    """Frequenz für den Knopf: zuletzt in CW benutzt (wenn noch im Band), sonst die Vorgabe."""
    b = BAND[knopf]
    hz = (gemerkt or {}).get(knopf)
    try:
        hz = int(hz)
    except (TypeError, ValueError):
        hz = 0
    return hz if b[2] <= hz <= b[3] else b[4]
