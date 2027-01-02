# -*- coding: utf-8 -*-
"""Gehörte Baken: wohin ist das Band gerade offen?

Baken senden rund um die Uhr ihr Rufzeichen (meist mit Locator) auf festen Frequenzen. Wer eine Bake hört, weiß,
dass das Band in diese Richtung offen ist. Erkannt wird eine Bake an
  - einem Rufzeichen mit angehängtem /B (auch /BCN, /BEACON),
  - einem Rufzeichen der 18 weltweiten NCDXF/IARU-Baken auf deren Frequenz (10 m: 28.200 kHz),
  - einem Rufzeichen, das im Bakenbereich mehrmals kommt oder zusammen mit „BCN“, „BEACON“ oder „BAKE“.
Die Liste sammelt über alle Sitzungen und steht in %APPDATA%\\CW-Konsole\\baken.json."""

import json
import math
import os
import re
import time

from PyQt5.QtCore import Qt, QPointF, QRectF
from PyQt5.QtGui import QColor, QFont, QIcon, QPainter, QPen, QPixmap
from PyQt5.QtWidgets import (QAbstractItemView, QComboBox, QDialog, QHBoxLayout, QHeaderView, QLabel, QPushButton,
                             QTableWidget, QTableWidgetItem, QToolTip, QVBoxLayout, QWidget)

import cwk_cty
import cwk_farben as F

ORDNER = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~/.config"), "CW-Konsole")
DATEI = os.path.join(ORDNER, "baken.json")

# Bereiche, in denen Baken senden (kHz). 10 m: 28.190–28.225 (Region 1) und die weltweiten Baken bis 28.300.
BEREICHE = [(14099.0, 14101.0, "20m"), (18109.0, 18111.0, "17m"), (21149.0, 21151.0, "15m"),
            (24929.0, 24931.0, "12m"), (28190.0, 28300.0, "10m"), (144400.0, 144490.0, "2m"),
            (432400.0, 432490.0, "70cm")]
# NCDXF/IARU International Beacon Project: 18 Baken, alle auf denselben fünf Frequenzen, je 10 s reihum
IBP_KHZ = (14100.0, 18110.0, 21150.0, 24930.0, 28200.0)
IBP = {
    "4U1UN": ("FN30AS", "New York"), "VE8AT": ("CP38GH", "Inuvik"), "W6WX": ("CM97BD", "Kalifornien"),
    "KH6RS": ("BL10TS", "Maui, Hawaii"), "ZL6B": ("RE78TW", "Masterton"), "VK6RBP": ("OF87AV", "Perth"),
    "JA2IGY": ("PM84JK", "Mt. Asama"), "RR9O": ("NO14KX", "Nowosibirsk"), "VR2B": ("OL72BG", "Hongkong"),
    "4S7B": ("MJ96WV", "Colombo"), "ZS6DN": ("KG33XI", "Pretoria"), "5Z4B": ("KI88KV", "Kenia"),
    "4X6TU": ("KM72JB", "Tel Aviv"), "OH2B": ("KP20EH", "Lohja"), "CS3B": ("IM12JT", "Madeira"),
    "LU4AA": ("GF05TJ", "Buenos Aires"), "OA4B": ("FH17MW", "Lima"), "YV5B": ("FK60ND", "Caracas"),
}
_ANHANG = ("/B", "/BCN", "/BEACON", "/BAKE")
_STICHWORT = ("BCN", "BEACON", "BAKE", "BALISE")
_LOCATOR = re.compile(r"[A-R]{2}[0-9]{2}(?:[A-X]{2})?")
_WORT = re.compile(r"[A-Z0-9/]+")
RICHTUNGEN = ("N", "NO", "O", "SO", "S", "SW", "W", "NW")
RICHTUNG_LANG = {"N": "Norden", "NO": "Nordosten", "O": "Osten", "SO": "Südosten", "S": "Süden", "SW": "Südwesten",
                 "W": "Westen", "NW": "Nordwesten"}
NAH_KM = 300.0            # näher als das: Bodenwelle, sagt nichts über die Ausbreitung
NEU_NACH = 600.0          # s: nach so langer Pause zählt dieselbe Bake als neuer Empfang
ZEITRAUM = [("Letzte Stunde", 3600), ("Letzte 6 Stunden", 6 * 3600), ("Heute (24 h)", 86400), ("Letzte 7 Tage", 7 * 86400),
            ("Alle", None)]


def bereich(hz):
    """Band, wenn die Frequenz in einem Bakenbereich liegt (500 Hz Rand), sonst „“."""
    if not hz:
        return ""
    khz = hz / 1000.0
    for a, b, band in BEREICHE:
        if a - 0.5 <= khz <= b + 0.5:
            return band
    return ""


def auf_ibp(hz):
    return bool(hz) and any(abs(hz / 1000.0 - f) <= 1.5 for f in IBP_KHZ)


def grund(call):
    """Rufzeichen ohne Baken-Anhang: „DL0IGI/B“ → „DL0IGI“."""
    call = (call or "").strip().upper()
    for a in sorted(_ANHANG, key=len, reverse=True):
        if call.endswith(a) and len(call) > len(a) + 2:
            return call[:-len(a)]
    return call


def richtung(az):
    return RICHTUNGEN[int(((az % 360.0) + 22.5) // 45) % 8]


def _ist_call(w):
    try:
        return len(w) >= 3 and cwk_cty.ist_rufzeichen(w) and cwk_cty.laden().lookup(w) is not None
    except Exception:
        return False


def _locator(woerter, ab, call):
    """Der Locator, den die Bake nennt: das erste passende Wort nach dem Rufzeichen, das zum Land passt."""
    for w in woerter[ab:ab + 8]:
        if _LOCATOR.fullmatch(w) and cwk_cty.grid_to_ll(w):
            try:
                if cwk_cty.locator_falsch(cwk_cty.laden(), call, w):
                    continue
            except Exception:
                pass
            return w
    return ""


def erkennen(text, hz, mein="", frisch=12):
    """Steht im Empfangstext eine Bake? Rückgabe {"call", "anzeige", "loc", "art"} oder None.
    call: Rufzeichen ohne /B, anzeige: so wie gesendet, art: "b" (Anhang /B), "ibp" oder "bereich".
    Das Rufzeichen muss unter den letzten `frisch` Wörtern stehen – was weiter oben steht, ist schon verklungen."""
    woerter = _WORT.findall((text or "").upper())[-60:]
    mein = grund(mein)
    drin = bereich(hz)
    stichwort = any(w in _STICHWORT for w in woerter)
    zahl = {}
    for w in woerter:
        zahl[w] = zahl.get(w, 0) + 1
    for i in range(len(woerter) - 1, max(-1, len(woerter) - 1 - frisch), -1):
        w = woerter[i]
        g = grund(w)
        if g == mein or not _ist_call(g):
            continue
        art = None
        if g != w:
            art = "b"
        elif g in IBP and auf_ibp(hz):
            art = "ibp"
        elif drin and (zahl[w] >= 2 or stichwort):
            art = "bereich"
        if art:
            loc = _locator(woerter, i + 1, g)
            if not loc:
                # der Locator kann auch bei einer früheren Wiederholung gestanden haben
                for j, x in enumerate(woerter):
                    if x == w and j != i:
                        loc = _locator(woerter, j + 1, g)
                        if loc:
                            break
            return {"call": g, "anzeige": w, "loc": loc, "art": art}
    return None


def ort(call, loc="", mein_locator=""):
    """Land, Fahne, Entfernung und Richtung einer Bake. Mit Locator (gesendet oder aus der IBP-Liste) genau."""
    d = cwk_cty.info(call, mein_locator) or {"land": "?", "fahne": "", "km": None, "az": None}
    aus = {"land": d.get("land", "?"), "fahne": d.get("fahne", ""), "km": d.get("km"), "az": d.get("az"),
           "loc": loc or "", "genau": False, "ort": ""}
    if call in IBP:
        aus["loc"] = aus["loc"] or IBP[call][0]
        aus["ort"] = IBP[call][1]
    ich, ziel = cwk_cty.grid_to_ll(mein_locator), cwk_cty.grid_to_ll(aus["loc"])
    if ich and ziel:
        aus["km"], aus["az"] = cwk_cty.dist_az(ich, ziel)
        aus["genau"] = True
    return aus


class Baken:
    """Speicher der gehörten Baken: je Rufzeichen Frequenz, Locator, erster und letzter Empfang, Anzahl."""

    def __init__(self, datei=None):
        self.datei = datei or DATEI
        self.b = {}
        self.schmutzig = False
        self.gespeichert = time.time()
        self.laden()

    def laden(self):
        try:
            with open(self.datei, encoding="utf-8") as f:
                d = json.load(f)
            self.b = {k: v for k, v in (d.get("baken") or {}).items() if isinstance(v, dict)}
        except (OSError, ValueError, AttributeError):
            self.b = {}

    def speichern(self):
        try:
            os.makedirs(os.path.dirname(os.path.abspath(self.datei)), exist_ok=True)
            with open(self.datei + ".neu", "w", encoding="utf-8") as f:
                json.dump({"version": 1, "baken": self.b}, f, ensure_ascii=False, indent=1)
            os.replace(self.datei + ".neu", self.datei)
            self.schmutzig = False
        except OSError:
            pass
        self.gespeichert = time.time()

    def gehoert(self, treffer, hz, snr=None, jetzt=None):
        """Einen Empfang eintragen. Rückgabe: "neu" (erstes Mal), "wieder" (nach einer Pause wieder gehört),
        "" (läuft weiter)."""
        jetzt = time.time() if jetzt is None else jetzt
        call = treffer["call"]
        e = self.b.get(call)
        was = ""
        if e is None:
            e = self.b[call] = {"anzeige": treffer["anzeige"], "erst": jetzt, "n": 0, "loc": "", "snr": None}
            was = "neu"
        elif jetzt - e.get("zuletzt", 0) > NEU_NACH:
            was = "wieder"
        if was:
            e["n"] = int(e.get("n", 0)) + 1
            e["snr"] = None
        e["zuletzt"] = jetzt
        e["anzeige"] = treffer["anzeige"] if treffer["anzeige"] != call else e.get("anzeige", call)
        if hz:
            e["hz"] = int(round(hz / 100.0) * 100)
        if treffer.get("loc") and (len(treffer["loc"]) >= len(e.get("loc") or "")):
            e["loc"] = treffer["loc"]
        if snr is not None and (e.get("snr") is None or snr > e["snr"]):
            e["snr"] = round(float(snr), 1)
        e["art"] = treffer.get("art", "")
        self.schmutzig = True
        return was

    def entfernen(self, call):
        if call in self.b:
            del self.b[call]
            self.schmutzig = True

    def liste(self, seit=None, mein_locator="", jetzt=None):
        """Baken, die seit `seit` Sekunden gehört wurden (None = alle), jüngste zuerst, mit Land und Richtung."""
        jetzt = time.time() if jetzt is None else jetzt
        aus = []
        for call, e in self.b.items():
            if seit is not None and jetzt - e.get("zuletzt", 0) > seit:
                continue
            d = dict(e)
            d["call"] = call
            d.update(ort(call, e.get("loc", ""), mein_locator))
            d["alter"] = max(0.0, jetzt - e.get("zuletzt", 0))
            aus.append(d)
        aus.sort(key=lambda d: d["alter"])
        return aus

    def anzahl(self, seit=3600, jetzt=None):
        jetzt = time.time() if jetzt is None else jetzt
        return sum(1 for e in self.b.values() if jetzt - e.get("zuletzt", 0) <= seit)


def offen_nach(liste):
    """Zusammenfassung „wohin offen“: [(Richtung, Anzahl, [Länder], weiteste km)], stärkste Richtung zuerst."""
    r = {}
    for d in liste:
        if d.get("az") is None or (d.get("km") or 0) < NAH_KM:
            continue                              # Baken in der Nähe kommen über die Bodenwelle – kein Zeichen für „offen“
        k = richtung(d["az"])
        e = r.setdefault(k, [0, [], 0.0])
        e[0] += 1
        if d["land"] not in e[1]:
            e[1].append(d["land"])
        e[2] = max(e[2], d.get("km") or 0.0)
    return sorted(((k, n, l, km) for k, (n, l, km) in r.items()), key=lambda x: (-x[1], -x[3]))


def zehn_meter(liste):
    """Baken auf 10 m aus der Ferne (über der Nähe-Grenze): (Anzahl, jüngste oder None). Zeigt, ob das Band offen ist."""
    fern = [d for d in liste if bereich(d.get("hz")) == "10m" and (d.get("km") or 0) >= NAH_KM]
    return len(fern), (fern[0] if fern else None)


def satz(liste):
    """Ein Satz für die Kopfzeile des Fensters – aus den Baken der letzten Stunde."""
    o = offen_nach(liste)
    if not o:
        return ("In der letzten Stunde nur Baken aus der Nähe gehört (Bodenwelle)." if liste
                else "In der letzten Stunde keine Bake gehört.")
    teile = []
    for k, n, laender, km in o[:4]:
        teile.append("%s (%s, bis %s km)" % (RICHTUNG_LANG[k], ", ".join(laender[:3]) + (" …" if len(laender) > 3 else ""),
                                             "{:,.0f}".format(km).replace(",", ".")))
    return "Jetzt offen nach: " + " · ".join(teile)


def _km_text(km):
    return "{:,.0f} km".format(km).replace(",", ".") if km is not None else "–"


def _alter_text(s):
    if s < 90:
        return "gerade eben"
    if s < 3600:
        return "vor %d min" % round(s / 60.0)
    if s < 48 * 3600:
        return "vor %d h" % round(s / 3600.0)
    return "vor %d Tagen" % round(s / 86400.0)


class Rose(QWidget):
    """Kompass um den eigenen Standort: jede gehörte Bake ein Punkt in ihrer Richtung, außen = weit weg.
    Frisch gehörte Baken sind kräftig, ältere blass."""
    RINGE = (1000, 3000, 6000, 12000)
    WEIT = 20000.0

    def __init__(self):
        super().__init__()
        self.daten = []
        self.frisch = 3600.0
        self._punkte = []                # (x, y, Eintrag)
        self.setMinimumSize(380, 380)
        self.setMouseTracking(True)

    def setzen(self, daten, frisch=3600.0):
        self.daten = [d for d in daten if d.get("az") is not None and d.get("km") is not None]
        self.frisch = frisch
        self.update()

    def _radius(self, km, r):
        return r * math.sqrt(min(km, self.WEIT) / self.WEIT)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(F.f("flaeche")))
        b, h = self.width(), self.height()
        r = min(b, h) / 2.0 - 30
        mx, my = b / 2.0, h / 2.0
        mut, text, akzent = QColor(F.f("rand_mut")), QColor(F.f("text")), QColor(F.f("akzent"))
        klein = QFont(self.font())
        klein.setPointSizeF(8.0)
        p.setFont(klein)
        p.setPen(QPen(mut, 1))
        p.setBrush(Qt.NoBrush)
        for km in self.RINGE + (self.WEIT,):
            rr = self._radius(km, r)
            p.drawEllipse(QPointF(mx, my), rr, rr)
        for i in range(8):
            w = math.radians(i * 45)
            p.drawLine(QPointF(mx, my), QPointF(mx + r * math.sin(w), my - r * math.cos(w)))
        p.setPen(QColor(F.f("text_mut")))
        for km in self.RINGE:
            rr = self._radius(km, r)
            p.drawText(QRectF(mx + 3, my - rr - 13, 70, 12), Qt.AlignLeft | Qt.AlignVCenter,
                       "{:,.0f} km".format(km).replace(",", "."))
        fett = QFont(self.font())
        fett.setBold(True)
        p.setFont(fett)
        p.setPen(text)
        for i, name in enumerate(RICHTUNGEN):
            w = math.radians(i * 45)
            x, y = mx + (r + 16) * math.sin(w), my - (r + 16) * math.cos(w)
            p.drawText(QRectF(x - 16, y - 9, 32, 18), Qt.AlignCenter, name)
        # eigener Standort
        p.setPen(Qt.NoPen)
        p.setBrush(text)
        p.drawEllipse(QPointF(mx, my), 3, 3)
        self._punkte = []
        p.setFont(klein)
        belegt = []
        for d in sorted(self.daten, key=lambda d: -d["alter"]):          # frische zuletzt (obenauf)
            w = math.radians(d["az"])
            rr = self._radius(d["km"], r)
            x, y = mx + rr * math.sin(w), my - rr * math.cos(w)
            frisch = d["alter"] <= self.frisch
            farbe = QColor(akzent)
            if not frisch:
                farbe.setAlpha(90)
            p.setPen(QPen(QColor(F.f("flaeche")), 2))
            p.setBrush(farbe)
            p.drawEllipse(QPointF(x, y), 6, 6)
            self._punkte.append((x, y, d))
            # Beschriftung nur für frische Baken und nur, wo Platz ist
            if frisch:
                feld = QRectF(x + 8, y - 8, 8 + 7 * len(d["anzeige"]), 16)
                if feld.right() > b - 2:
                    feld.moveRight(x - 8)
                if not any(feld.intersects(o) for o in belegt):
                    belegt.append(feld)
                    p.setPen(text)
                    p.drawText(feld, Qt.AlignLeft | Qt.AlignVCenter, d["anzeige"])
        if not self.daten:
            p.setPen(QColor(F.f("text_mut")))
            p.drawText(QRectF(0, my + r * 0.25, b, 40), Qt.AlignCenter, "noch keine Bake gehört")

    def mouseMoveEvent(self, e):
        naechst, d_min = None, 14.0
        for x, y, d in self._punkte:
            a = math.hypot(e.x() - x, e.y() - y)
            if a < d_min:
                naechst, d_min = d, a
        if naechst:
            d = naechst
            QToolTip.showText(e.globalPos(), "%s – %s%s\n%s, %d° %s\n%s kHz, zuletzt %s" % (
                d["anzeige"], d["land"], (" (%s)" % d["ort"]) if d.get("ort") else "", _km_text(d["km"]), round(d["az"]),
                richtung(d["az"]), ("{:,.1f}".format(d["hz"] / 1000.0).replace(",", "X").replace(".", ",").replace("X", "."))
                if d.get("hz") else "–", _alter_text(d["alter"])), self)
        else:
            QToolTip.hideText()


class BakenFenster(QDialog):
    SPALTEN = ["Zuletzt (UTC)", "Bake", "kHz", "Land", "Locator", "Entfernung", "Richtung", "S/N", "Gehört"]

    def __init__(self, baken, mein_locator="", parent=None):
        super().__init__(parent)
        self.baken = baken
        self.loc = mein_locator
        self._fahnen = {}
        self.setWindowTitle("Baken – wohin ist das Band offen?")
        self.setModal(False)
        self.resize(1320, 600)
        aussen = QVBoxLayout(self)
        info = QLabel("Baken senden rund um die Uhr auf festen Frequenzen (10 m: 28.190–28.300 kHz, die 18 weltweiten "
                      "Baken reihum auf 28.200 kHz). Jede Bake, die hier gelesen wird, kommt in die Liste – so siehst "
                      "du, wohin das Band offen ist. Im Bakenbereich wird nur gehört, senden ist dort gesperrt.")
        info.setWordWrap(True)
        aussen.addWidget(info)
        r = QHBoxLayout()
        r.addWidget(QLabel("Zeitraum"))
        self.zeitraum = QComboBox()
        for name, _s in ZEITRAUM:
            self.zeitraum.addItem(name)
        self.zeitraum.setCurrentIndex(2)
        self.zeitraum.currentIndexChanged.connect(self.aktualisieren)
        r.addWidget(self.zeitraum)
        r.addSpacing(16)
        self.kopf = QLabel("")
        self.kopf.setStyleSheet("font-weight: bold;")
        self.kopf.setWordWrap(True)
        r.addWidget(self.kopf, 1)
        aussen.addLayout(r)
        mitte = QHBoxLayout()
        self.rose = Rose()
        self.rose.setFixedWidth(420)
        mitte.addWidget(self.rose)
        self.tab = QTableWidget(0, len(self.SPALTEN))
        self.tab.setHorizontalHeaderLabels(self.SPALTEN)
        self.tab.verticalHeader().setVisible(False)
        self.tab.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tab.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tab.setSelectionMode(QAbstractItemView.SingleSelection)
        self.tab.setAlternatingRowColors(True)
        self.tab.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.tab.horizontalHeader().setStretchLastSection(True)
        mitte.addWidget(self.tab, 1)
        aussen.addLayout(mitte, 1)
        u = QHBoxLayout()
        self.legende = QLabel("Punkt = Bake in ihrer Richtung, außen = weit weg. Kräftig: in der letzten Stunde gehört, "
                              "blass: älter.")
        self.legende.setStyleSheet("color: %s;" % F.f("text_mut"))
        u.addWidget(self.legende, 1)
        self.k_weg = QPushButton("Eintrag entfernen")
        self.k_weg.setToolTip("Die gewählte Bake aus der Liste nehmen (z. B. ein falsch gelesenes Rufzeichen)")
        self.k_weg.clicked.connect(self._entfernen)
        u.addWidget(self.k_weg)
        zu = QPushButton("Schließen")
        zu.clicked.connect(self.close)
        u.addWidget(zu)
        aussen.addLayout(u)
        self.aktualisieren()

    def _fahne(self, code):
        if code not in self._fahnen:
            ico = None
            try:
                b = cwk_cty.flag_bytes(code) if code else None
                pm = QPixmap()
                if b and pm.loadFromData(b):
                    ico = QIcon(pm)
            except Exception:
                ico = None
            self._fahnen[code] = ico
        return self._fahnen[code]

    def aktualisieren(self):
        seit = ZEITRAUM[self.zeitraum.currentIndex()][1]
        daten = self.baken.liste(seit, self.loc)
        self.kopf.setText(satz(self.baken.liste(3600, self.loc)))
        self.rose.setzen(daten)
        gewaehlt = self._gewaehlt()
        self.tab.setRowCount(len(daten))
        for z, d in enumerate(daten):
            werte = [
                time.strftime("%d.%m. %H:%M", time.gmtime(d.get("zuletzt", 0))),
                d["anzeige"],
                ("{:,.1f}".format(d["hz"] / 1000.0).replace(",", "X").replace(".", ",").replace("X", ".")) if d.get("hz") else "",
                d["land"],
                d.get("loc") or "",
                _km_text(d.get("km")),
                ("%d° %s" % (round(d["az"]), richtung(d["az"]))) if d.get("az") is not None else "",
                ("%.0f dB" % d["snr"]) if d.get("snr") is not None else "",
                "%d×" % int(d.get("n", 1)),
            ]
            for s, w in enumerate(werte):
                it = QTableWidgetItem(w)
                if s in (2, 5, 6, 7):
                    it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                if s == 1:
                    it.setData(Qt.UserRole, d["call"])
                    f = it.font()
                    f.setBold(True)
                    it.setFont(f)
                if s == 3 and self._fahne(d.get("fahne")):
                    it.setIcon(self._fahne(d.get("fahne")))
                if s == 3 and d.get("ort"):
                    it.setToolTip("Standort: %s (weltweite NCDXF/IARU-Bake)" % d["ort"])
                if s == 5 and not d.get("genau"):
                    it.setToolTip("ungefähr: zur Mitte des Landes gerechnet (kein Locator gelesen)")
                self.tab.setItem(z, s, it)
            if d["call"] == gewaehlt:
                self.tab.selectRow(z)

    def _gewaehlt(self):
        z = self.tab.currentRow()
        it = self.tab.item(z, 1) if z >= 0 else None
        return it.data(Qt.UserRole) if it else None

    def _entfernen(self):
        c = self._gewaehlt()
        if c:
            self.baken.entfernen(c)
            self.baken.speichern()
            self.aktualisieren()
