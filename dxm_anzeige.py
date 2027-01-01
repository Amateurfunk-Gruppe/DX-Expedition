# -*- coding: utf-8 -*-
"""Aussehen der großen Frequenzanzeige und der Uhr (Datum/UTC) im Hauptfenster.

Vorgabe „Automatisch“: helles Fenster → Hell, dunkles Fenster (ICOM) → weiß auf Schwarz. Dazu fünf feste Stile, umschaltbar mit der rechten Maustaste auf der Anzeige oder unter
Einstellungen → DX Expedition → Darstellung. Schrift bleibt Arial fett (wie im ÄTHERWACHT-Display).

Ziffernwahl wie in der CW-Konsole: Ein Klick auf eine Ziffer der Frequenz wählt diese Stelle – ein kleines Dreieck
steht dann darüber, und das Mausrad verstellt genau diese Stelle (10 Hz bis 10 MHz). Noch ein Klick auf dieselbe
Ziffer hebt die Wahl auf; dann verstellt das Mausrad die Ziffer, über der die Maus steht."""
from PyQt5.QtCore import QPointF, Qt
from PyQt5.QtGui import QFontMetricsF, QPainter, QPolygonF
from PyQt5.QtWidgets import QWidget

STILE = [
    ("auto", "Automatisch (hell: Hell · dunkel: ICOM)"),
    ("funkgeraet", "Funkgerät (weiß auf Blau)"),
    ("hell", "Hell (dunkle Schrift, passt zum Fenster)"),
    ("roehre", "Leuchtanzeige (türkis auf Schwarz)"),
    ("klassisch", "Klassisch (gelb auf Schwarz)"),
    ("icom", "ICOM (weiß auf Schwarz, wie RS-BA1)"),
]
VORGABE = "auto"

# je Stil: Hintergrund oben/unten, Schrift, Rand, Uhr-Schrift, außerhalb des Bandes: Hintergrund oben/unten, Schrift, Rand
_FARBEN = {
    "funkgeraet": ("#1a4677", "#0b2342", "#ffffff", "#3d72aa", "#dbeafe",
                   "#8b1d1d", "#4c0d0d", "#ffffff", "#c0392b"),
    "hell":       ("#ffffff", "#e6edf5", "#0f2747", "#b7c6d9", "#1e3a5f",
                   "#fde8e8", "#f9caca", "#9b1c1c", "#e08a8a"),
    "roehre":     ("#0e1b1a", "#050b0b", "#5ef2d6", "#1f4440", "#5ef2d6",
                   "#2a0b0b", "#140404", "#ff7b7b", "#6b2020"),
    "klassisch":  ("#000000", "#000000", "#ffff00", "#000000", "#ffff00",
                   "#ff0000", "#ff0000", "#ffff00", "#ff0000"),
    "icom":       ("#000000", "#000000", "#ffffff", "#5c5c5c", "#ffffff",
                   "#2a0000", "#140000", "#ff4d4d", "#e02020"),
}

_SCHRIFT = "font-family:Arial, Helvetica, sans-serif; font-weight:bold;"


def gueltig(stil):
    return stil if stil in _FARBEN or stil == "auto" else VORGABE


def _farben(stil, dunkel):
    """„auto“: im hellen Fenster Hell, im dunklen (ICOM) weiß auf Schwarz wie die Anzeige im RS-BA1."""
    stil = gueltig(stil)
    if stil == "auto":
        stil = "icom" if dunkel else "hell"
    return _FARBEN[stil]


def _verlauf(oben, unten):
    if oben == unten:
        return oben
    return "qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 %s, stop:1 %s)" % (oben, unten)


POLSTER_OBEN, POLSTER_UNTEN = 8, 2        # Rand über und unter den Ziffern: oben ist Platz für das Dreieck der Ziffernwahl
SCHRIFT_ANTEIL = 0.78                     # Schrifthöhe höchstens dieser Anteil der Höhe ohne die Ränder


def freq_px(hoehe, breite, breite_bei_100px):
    """Schriftgröße der Frequenzanzeige: so groß, wie das Feld es hergibt (22 … 64 Bildpunkte)."""
    px = int(min((hoehe - POLSTER_OBEN - POLSTER_UNTEN - 4) * SCHRIFT_ANTEIL, (breite - 30) * 100.0 / (breite_bei_100px or 1)))
    return max(22, min(64, px))


def freq_qss(stil, px, dunkel=False):
    """Stylesheet der Frequenzanzeige (QLabel labDialFreq) – außerhalb des Bandes rot (Eigenschaft oob)."""
    o, u, fg, rand, _, oo, ou, ofg, orand = _farben(stil, dunkel)
    return ("QLabel{%s font-size:%dpx; color:%s; background:%s; border:1px solid %s; border-radius:8px; padding:%dpx 10px %dpx 10px}"
            "QLabel[oob=\"true\"]{color:%s; background:%s; border:1px solid %s}"
            % (_SCHRIFT, px, fg, _verlauf(o, u), rand, POLSTER_OBEN, POLSTER_UNTEN, ofg, _verlauf(oo, ou), orand))


UHR_PX = 30


def uhr_qss(stil, dunkel=False, px=UHR_PX):
    """Stylesheet für Datum und Uhrzeit (QLabel labUTC). px: Schriftgröße – kleiner nur, wenn das Feld schmal ist."""
    o, u, _, rand, uhr = _farben(stil, dunkel)[:5]
    return ("QLabel{%s font-size:%dpx; color:%s; background:%s; border:1px solid %s; border-radius:8px; padding:4px 10px}"
            % (_SCHRIFT, px, uhr, _verlauf(o, u), rand))


# ---------- Ziffernwahl ----------
STELLEN = {1: "10 Hz", 2: "100 Hz", 3: "1 kHz", 4: "10 kHz", 5: "100 kHz", 6: "1 MHz", 7: "10 MHz", 8: "100 MHz",
           9: "1 GHz", 10: "10 GHz"}
STELLE_VORGABE = 3                # 1 kHz je Raste – so arbeitete das Mausrad bisher


def stelle_gueltig(wert):
    """Gespeicherte Stelle (1 … 10) oder None für „keine gewählt“."""
    try:
        wert = int(wert)
    except (TypeError, ValueError):
        return None
    return wert if wert in STELLEN else None


def ziffern_felder(label):
    """Wo die Ziffern der Anzeige stehen: [(x links, x rechts, Stelle)] – ganz rechts Stelle 1 (10 Hz).
    Gerechnet wie der Text gezeichnet wird: in der Schrift der Anzeige, waagerecht in der Mitte."""
    text = label.text() or ""
    ziffern = sum(1 for c in text if c.isdigit())
    if not ziffern or any(not (c.isdigit() or c == ".") for c in text):
        return []
    fm = QFontMetricsF(label.font())
    x0 = (label.width() - fm.horizontalAdvance(text)) / 2.0
    felder, k = [], 0
    for i, c in enumerate(text):
        if c.isdigit():
            felder.append((x0 + fm.horizontalAdvance(text[:i]), x0 + fm.horizontalAdvance(text[:i + 1]), ziffern - k))
            k += 1
    return felder


def stelle_bei(label, x):
    """Stelle der Ziffer unter der Maus (x im Feld der Anzeige) – None neben den Ziffern."""
    for links, rechts, stelle in ziffern_felder(label):
        if links <= x < rechts:
            return stelle
    return None


def ziffern_oben(label):
    """Oberkante der Ziffern im Feld (Bildpunkte von oben): darüber ist Platz für das Dreieck."""
    fm = QFontMetricsF(label.font())
    oben, unten = 1.0 + POLSTER_OBEN, label.height() - 1.0 - POLSTER_UNTEN        # Feld innerhalb von Rand und Polster
    return oben + (unten - oben - fm.height()) / 2.0 + fm.ascent() + fm.tightBoundingRect("0").top()


class FreqMarke(QWidget):
    """Das kleine Dreieck über der gewählten Ziffer. Liegt durchsichtig über der Frequenzanzeige und nimmt keine
    Mausklicks an – die bekommt die Anzeige selbst."""

    def __init__(self, label):
        super().__init__(label)
        self.label = label
        self.stelle = None
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setGeometry(label.rect())
        self.show()
        self.raise_()

    def setzen(self, stelle):
        self.stelle = stelle_gueltig(stelle)
        self.update()

    def dreieck(self):
        """(Mitte x, oben y, halbe Breite, Höhe) des Dreiecks – oder None, wenn keine Stelle gewählt ist."""
        felder = ziffern_felder(self.label)
        if self.stelle is None or not felder:
            return None
        s = min(self.stelle, len(felder))
        links, rechts = next((l, r) for l, r, st in felder if st == s)
        platz = ziffern_oben(self.label) - 4.0              # zwischen Rand oben und Ziffer
        hoehe = max(5.0, min(10.0, platz * 0.5))
        return (links + rechts) / 2.0, 2.0 + max(0.0, platz - hoehe) * 0.4, hoehe * 0.85, hoehe

    def paintEvent(self, _ev):
        d = self.dreieck()
        if d is None:
            return
        m, oben, halb, hoehe = d
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(self.label.palette().color(self.label.foregroundRole()))
        p.drawPolygon(QPolygonF([QPointF(m - halb, oben), QPointF(m + halb, oben), QPointF(m, oben + hoehe)]))
        p.end()
