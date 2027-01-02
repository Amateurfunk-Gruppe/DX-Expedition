# -*- coding: utf-8 -*-
"""Sendesperre nach Bandplan: gesendet wird nur, wo CW hingehört und die Lizenzklasse es erlaubt.

Grundlage: IARU-Region-1-Bandplan (CW-Bereich und Bereich für schmalbandige Betriebsarten) und die
Frequenzbereiche der Klassen nach Anlage 1 AFuV (Klasse N: 10 m, 2 m, 70 cm). Gesperrt sind außerdem die
Bakenbereiche und die FT8/FT4-Fenster. Zum Rand jedes Bereichs bleiben 500 Hz Abstand, damit das eigene Signal
(Tastung, Seitenbänder) den Bereich nicht verlässt. Die Frequenz ist die Sendefrequenz in CW (Anzeige des
Funkgeräts)."""

import time

RAND_HZ = 500
NOTFALL_MINUTEN = 30           # so lange gelten die Sperren im Notfall-Modus nicht (danach wieder alles gesperrt)
_notfall_bis = 0.0


def notfall_an(minuten=NOTFALL_MINUTEN):
    """Notfall-Modus einschalten: Lizenzklasse, Bandplan und Bakenbereiche sperren für diese Zeit nicht."""
    global _notfall_bis
    _notfall_bis = time.time() + 60.0 * minuten


def notfall_aus():
    global _notfall_bis
    _notfall_bis = 0.0


def notfall_rest():
    """Sekunden bis zum Ende des Notfall-Modus (0 = nicht aktiv)."""
    return max(0.0, _notfall_bis - time.time())


def notfall_aktiv():
    return notfall_rest() > 0.0


def _khz(khz):
    """28030.5 → „28.030,50 kHz“ (wie im Fenster)."""
    return ("{:,.2f}".format(khz)).replace(",", "X").replace(".", ",").replace("X", ".") + " kHz"

# (von kHz, bis kHz, Band) – wo CW gesendet werden darf (IARU Region 1)
CW_BEREICHE = [
    (1810.0, 1840.0, "160m"),
    (3500.0, 3600.0, "80m"),
    (7000.0, 7050.0, "40m"),
    (10100.0, 10150.0, "30m"),
    (14000.0, 14099.0, "20m"),
    (18068.0, 18109.0, "17m"),
    (21000.0, 21149.0, "15m"),
    (24890.0, 24929.0, "12m"),
    (28000.0, 28190.0, "10m"),
    (144025.0, 144400.0, "2m"),
    (432000.0, 432400.0, "70cm"),
]
# Fenster, die frei bleiben (Digitalbetrieb), kHz
GESPERRT = [
    (1840.0, 1843.0, "FT8"), (3573.0, 3576.0, "FT8"), (3575.0, 3578.0, "FT4"), (7047.0, 7050.0, "FT4"),
    (10136.0, 10139.0, "FT8"), (10140.0, 10143.0, "FT4"), (14074.0, 14077.0, "FT8"), (14080.0, 14083.0, "FT4"),
    (18100.0, 18103.0, "FT8"), (18104.0, 18107.0, "FT4"), (21074.0, 21077.0, "FT8"), (21140.0, 21143.0, "FT4"),
    (24915.0, 24918.0, "FT8"), (24919.0, 24922.0, "FT4"), (28074.0, 28077.0, "FT8"), (28180.0, 28183.0, "FT4"),
    (144174.0, 144177.0, "FT8"),
]
# Bakenbereiche (nur für eine verständliche Meldung)
BAKEN = [(14099.0, 14101.0), (18109.0, 18111.0), (21149.0, 21151.0), (24929.0, 24931.0), (28190.0, 28225.0),
         (144400.0, 144490.0), (432400.0, 432490.0)]
KLASSEN = {
    "N": {"10m", "2m", "70cm"},
    "E": {"160m", "80m", "15m", "10m", "2m", "70cm"},
    "A": {"160m", "80m", "40m", "30m", "20m", "17m", "15m", "12m", "10m", "2m", "70cm"},
}


def sendeerlaubnis(hz, klasse="N"):
    """(darf senden?, kurze Begründung). hz: Sendefrequenz des Funkgeräts (Hz) oder None (unbekannt)."""
    if not hz:
        return False, "Frequenz unbekannt (CAT)"
    if notfall_aktiv():
        return True, ""
    khz = hz / 1000.0
    rand = RAND_HZ / 1000.0
    for a, b in BAKEN:
        if a - rand <= khz <= b + rand:
            return False, "%s im Bakenbereich" % _khz(khz)
    for a, b, was in GESPERRT:
        if a - rand <= khz <= b + rand:
            return False, "%s im %s-Bereich" % (_khz(khz), was)
    for a, b, band in CW_BEREICHE:
        if a <= khz <= b:
            if band not in KLASSEN.get(klasse, KLASSEN["N"]):
                return False, "%s nicht freigegeben" % band
            if khz < a + rand or khz > b - rand:
                return False, "%s zu nah am Bereichsrand" % _khz(khz)
            return True, ""
    return False, "%s außerhalb der CW-Bereiche" % _khz(khz)
