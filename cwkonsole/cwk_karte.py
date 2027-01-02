# -*- coding: utf-8 -*-
"""Reiter „Karte“: Weltkarte mit Tag und Nacht (Graulinie), den gearbeiteten und bestätigten Ländern aus dem Log
und „Wer hört mich“ von PSK Reporter – nach dem Vorbild der Karte in WSJT-X DX Expedition.

Die Karte ist eingebaut (kein Internet nötig): Ländergrenzen aus world110.json, DXCC-Gebiete aus
dxcc_flaechen.json. Nur PSK Reporter fragt im Internet nach – höchstens alle 5 Minuten, wie PSK Reporter es wünscht."""
import json
import math
import os
import threading
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zlib

from PyQt5.QtCore import QObject, QPoint, QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen, QPixmap, QPolygonF, QTransform
from PyQt5.QtWidgets import (QAbstractItemView, QAction, QActionGroup, QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QHeaderView, QLabel,
                             QMenu, QPushButton, QSplitter, QTableWidget, QTableWidgetItem, QToolButton, QToolTip,
                             QVBoxLayout, QWidget)

import cwk_cty
import cwk_farben as F
import cwk_kacheln
import cwk_rbn
import cwk_stationskarte
import cwk_baender
import cwk_export
import cwk_log

HIER = os.path.dirname(os.path.abspath(__file__))
MAXLAT = 84.0
WELLE_N = 72                    # Funkwellen: Punkte je Bogen
WELLE_PULS = 0.14               # Länge des Lichtpulses (Anteil der Strecke)
WELLE_DAUER = 2.6               # Sekunden für einen Weg
WELLE_TAKT = 60                 # Millisekunden zwischen zwei Bildern (gut 16 je Sekunde)
WELLEN_MAX = 120                # so viele Bögen höchstens (die neuesten)
WELLE_HOERE = QColor("#1f5fbf")     # wen ich höre: blau wie die Raute, der Puls läuft zu mir
WELLE_HOERT = QColor("#d21f1f")     # wer mich hört: rot wie der Punkt, der Puls läuft von mir weg
WELLE_HOERE_SAT = QColor(96, 165, 250)      # dieselben auf dem dunklen Satellitenbild: heller
WELLE_HOERT_SAT = QColor(34, 211, 238)
# Schilder an den Stationen: Art → (Grund, Schrift)
SCHILD_FARBE = {"psk": ("#22d3ee", "#06283d"), "gehoert": ("#3b82f6", "#ffffff"), "rbn": ("#22c55e", "#06280f")}
GELB = QColor("#e0a800")        # gearbeitet
GRUEN = QColor("#22c40f")       # bestätigt
BAENDER = ["160m", "80m", "60m", "40m", "30m", "20m", "17m", "15m", "12m", "10m", "6m", "2m", "70cm"]

# Ort eines Skimmers: aus dem Rufzeichen nur ungefähr (Mitte des Landes). In großen Ländern hilft die Ziffer des
# Rufzeichens: Rufzeichengebiete der USA, Kanadas und Japans (Mitte des Gebiets).
_GEBIET_K = {"1": (42.5, -71.8), "2": (41.3, -74.5), "3": (40.0, -77.0), "4": (34.0, -82.5), "5": (32.5, -96.5),
             "6": (36.5, -120.0), "7": (43.5, -114.0), "8": (40.5, -82.5), "9": (41.7, -88.0), "0": (40.5, -97.5)}
_GEBIET_VE = {"1": (45.5, -63.5), "2": (46.8, -71.5), "3": (44.5, -79.5), "4": (50.0, -97.5), "5": (52.0, -106.0),
              "6": (53.5, -113.5), "7": (49.5, -123.0), "8": (62.5, -114.5), "9": (46.0, -66.0)}
_GEBIET_JA = {"1": (35.7, 139.7), "2": (35.0, 137.0), "3": (34.7, 135.5), "4": (34.5, 133.0), "5": (33.8, 133.5),
              "6": (32.8, 130.7), "7": (39.0, 140.5), "8": (43.1, 141.3), "9": (36.6, 136.6), "0": (36.6, 138.2)}


def skimmer_ort(call, lk):
    """(Breite, Länge) eines Skimmers – Landesmitte aus cty.dat, in USA, Kanada und Japan Mitte des Rufzeichengebiets."""
    e = lk["e"]
    tab = {"K": _GEBIET_K, "VE": _GEBIET_VE, "JA": _GEBIET_JA}.get(e.get("p"))
    if tab:
        c = cwk_rbn.stamm(call)
        for ch in c:
            if ch.isdigit():
                if ch in tab:
                    return tab[ch]
                break
    return (e["lat"], e["lon"])


def ist_bake(g):
    """Bake (Beacon, NCDXF, /B) statt einer rufenden Station?"""
    art = (g.get("art") or "").upper()
    return "BEACON" in art or "NCDXF" in art or g["call"].upper().endswith("/B")
ALTER = [("5 Min.", 5), ("15 Min.", 15), ("1 Std.", 60), ("6 Std.", 360), ("24 Std.", 1440)]


# ---------------------------------------------------------------------------------------------------------------
# PSK Reporter: wer hört mich?
# ---------------------------------------------------------------------------------------------------------------
ADRESSE = "https://retrieve.pskreporter.info/query"
ABSTAND = 5 * 60            # Sekunden zwischen zwei Abfragen (Bitte von PSK Reporter)


def psk_auswerten(xml_text, mein_call):
    """XML von PSK Reporter → Liste von Meldungen (je Empfänger nur die neueste)."""
    wurzel = ET.fromstring(xml_text)
    neu = {}
    for r in wurzel.iter("receptionReport"):
        a = r.attrib
        if a.get("senderCallsign", "").upper() != mein_call.upper():
            continue
        rx = a.get("receiverCallsign", "").upper()
        if not rx:
            continue
        try:
            t = int(a.get("flowStartSeconds", "0"))
            f = int(a.get("frequency", "0") or 0)
            snr = int(a.get("sNR")) if a.get("sNR") not in (None, "") else None
        except ValueError:
            continue
        alt = neu.get(rx)
        m = {"call": rx, "grid": a.get("receiverLocator", "")[:6], "t": t, "freq": f, "snr": snr,
             "mode": a.get("mode", ""), "n": (alt["n"] + 1) if alt else 1}
        if alt is None or t >= alt["t"]:
            neu[rx] = m
        else:
            alt["n"] = m["n"]
    return list(neu.values())


class WerHoert(QObject):
    daten = pyqtSignal(list, str)        # Meldungen, Fehlertext ("" = ok)

    def __init__(self, rufzeichen):
        super().__init__()
        self.rufzeichen = rufzeichen     # Funktion, die das eigene Rufzeichen liefert
        self.letzte = 0.0
        self.laeuft = False
        self.t = QTimer(self)
        self.t.timeout.connect(self.abfragen)

    def an(self, ein):
        if ein:
            self.t.start(60 * 1000)      # jede Minute prüfen, ob 5 Minuten um sind
            self.abfragen()
        else:
            self.t.stop()

    def abfragen(self, sofort=False):
        call = (self.rufzeichen() or "").strip().upper()
        if not call:
            self.daten.emit([], "Kein eigenes Rufzeichen eingestellt")
            return
        if self.laeuft or (not sofort and time.time() - self.letzte < ABSTAND):
            return
        self.laeuft = True
        self.letzte = time.time()
        threading.Thread(target=self._holen, args=(call,), daemon=True).start()

    def _holen(self, call):
        try:
            q = urllib.parse.urlencode({"senderCallsign": call, "flowStartSeconds": -24 * 3600, "rronly": 1,
                                        "noactive": 1, "appcontact": call})
            req = urllib.request.Request(ADRESSE + "?" + q, headers={"User-Agent": "CW-Konsole"})
            with urllib.request.urlopen(req, timeout=45) as r:
                text = r.read().decode("utf-8", "replace")
            self.daten.emit(psk_auswerten(text, call), "")
        except Exception as e:
            self.daten.emit([], "PSK Reporter: %s" % e)
        finally:
            self.laeuft = False


# ---------------------------------------------------------------------------------------------------------------
# Sonne, Projektion, Daten
# ---------------------------------------------------------------------------------------------------------------
def sonne(t=None):
    """Stand der Sonne: (Deklination in rad, Länge in Grad, über der sie im Zenit steht)."""
    t = time.time() if t is None else t
    d = t / 86400.0 - 10957.5                                   # Tage seit 1.1.2000 12 Uhr UTC
    g = math.radians((357.529 + 0.98560028 * d) % 360)
    q = (280.459 + 0.98564736 * d) % 360
    lam = math.radians(q + 1.915 * math.sin(g) + 0.020 * math.sin(2 * g))
    eps = math.radians(23.439 - 0.00000036 * d)
    dec = math.asin(math.sin(eps) * math.sin(lam))
    ra = math.degrees(math.atan2(math.cos(eps) * math.sin(lam), math.cos(lam)))
    gmst = (18.697374558 + 24.06570982441908 * d) % 24 * 15     # Sternzeit Greenwich in Grad
    return dec, (ra - gmst + 540) % 360 - 180


def sonnenhoehe(lat, lon, sp):
    dec, sub = sp
    la = math.radians(lat)
    return math.degrees(math.asin(math.sin(la) * math.sin(dec) + math.cos(la) * math.cos(dec) * math.cos(math.radians(lon - sub))))


def breite_bei(lon, hoehe, sp):
    """Breitengrad, an dem die Sonne bei Länge lon genau `hoehe` Grad hoch steht (Tag-Nacht-Grenze: hoehe 0)."""
    dec, sub = sp
    a = math.sin(dec)
    b = math.cos(dec) * math.cos(math.radians(lon - sub))
    r = math.hypot(a, b) or 1e-9
    x = max(-1.0, min(1.0, math.sin(math.radians(hoehe)) / r))
    phi = math.atan2(b, a)
    beste = None
    for c in (math.asin(x) - phi, math.pi - math.asin(x) - phi):
        c = (c + math.pi) % (2 * math.pi) - math.pi
        if abs(c) <= math.pi / 2 + 1e-9 and (beste is None or abs(c) < abs(beste)):
            beste = c
    if beste is None:
        beste = math.copysign(math.pi / 2, -phi)
    return max(-MAXLAT, min(MAXLAT, math.degrees(beste)))


def xy(lat, lon):
    """Mercator: Länge/Breite → Punkt im Einheitsquadrat (0…1, 0…1), Norden oben."""
    lat = max(-MAXLAT, min(MAXLAT, lat))
    s = math.sin(math.radians(lat))
    return QPointF((lon + 180.0) / 360.0, 0.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi))


_LAND = None
_FLAECHEN = None
_PFADE = {}


def _ring(pfad, paare):
    """Einen Ring (Folge von (lon, lat)) an den Pfad hängen. Geht er über die Datumsgrenze, wird er nicht quer über
    die ganze Karte gezogen, sondern läuft über den Kartenrand hinaus – die Nachbarkopie der Welt zeigt den Rest."""
    versatz, vor = 0.0, None
    for i, (lon, lat) in enumerate(paare):
        if vor is not None:
            if lon - vor > 180:
                versatz -= 360.0
            elif lon - vor < -180:
                versatz += 360.0
        vor = lon
        q = xy(lat, lon + versatz)
        pfad.moveTo(q) if i == 0 else pfad.lineTo(q)
    pfad.closeSubpath()


def land_pfad():
    """Alle Länder der eingebauten Karte als ein Pfad."""
    global _LAND
    if _LAND is None:
        pfad = QPainterPath()
        try:
            welt = json.load(open(os.path.join(HIER, "world110.json"), encoding="utf-8"))
            for f in welt.get("features", []):
                g = f.get("geometry") or {}
                polys = g.get("coordinates", []) if g.get("type") == "MultiPolygon" else [g.get("coordinates", [])]
                for poly in polys:
                    for ring in poly:
                        _ring(pfad, [(q[0], q[1]) for q in ring])
        except Exception:
            pass
        _LAND = pfad
    return _LAND


def flaechen():
    """DXCC-Kennung → Liste von Ringen [lon, lat, lon, lat, …]."""
    global _FLAECHEN
    if _FLAECHEN is None:
        try:
            _FLAECHEN = json.load(open(os.path.join(HIER, "dxcc_flaechen.json"), encoding="utf-8"))
        except Exception:
            _FLAECHEN = {}
    return _FLAECHEN


def gebiet_pfad(key):
    if key not in _PFADE:
        pfad = QPainterPath()
        for ring in flaechen().get(key, []):
            _ring(pfad, [(ring[i], ring[i + 1]) for i in range(0, len(ring) - 1, 2)])
        _PFADE[key] = pfad
    return _PFADE[key]


def gearbeitet(cty, pfad, band=""):
    """Gearbeitete Gebiete aus dem ADIF-Log: Kennung → {name, n, baender, bestaetigt, erst, erst_call}."""
    aus = {}
    for r in cwk_export.lesen(pfad)[0]:
        if not cwk_log.amateurfunk(r):
            continue
        b = (r.get("BAND") or "").lower()
        if band and b != band.lower():
            continue
        lk = cty.lookup(r.get("CALL", ""))
        if not lk:
            continue
        key = cty.dxcc_key(lk["e"])
        e = next((x for x in cty.ents if x["p"] == key), lk["e"])
        d = aus.setdefault(key, {"name": cty.name(e, "de"), "n": 0, "baender": set(), "bestaetigt": False,
                                 "erst": "", "erst_call": ""})
        d["n"] += 1
        if b:
            d["baender"].add(b)
        d["bestaetigt"] = d["bestaetigt"] or any((r.get(k) or "").upper().startswith(("Y", "V"))
                                                 for k in ("LOTW_QSL_RCVD", "QSL_RCVD", "EQSL_QSL_RCVD"))
        datum = r.get("QSO_DATE", "")
        if datum and (not d["erst"] or datum < d["erst"]):
            d["erst"], d["erst_call"] = datum, r.get("CALL", "")
    return aus


def _bandsort(b):
    try:
        return -float(b.rstrip("cm").rstrip("m")) * (0.01 if b.endswith("cm") else 1)
    except ValueError:
        return 0


def gebiet_tipp(d):
    erst = d["erst"]
    erst = "%s.%s.%s" % (erst[6:8], erst[4:6], erst[:4]) if len(erst) == 8 else erst
    return ("<b>%s</b><br>%s<br>%d QSO%s · %s<br>zuerst: %s mit %s"
            % (d["name"], "bestätigt" if d["bestaetigt"] else "gearbeitet, noch nicht bestätigt", d["n"],
               "" if d["n"] == 1 else "s", " ".join(sorted(d["baender"], key=_bandsort)) or "–", erst or "–",
               d["erst_call"] or "–"))


# ---------------------------------------------------------------------------------------------------------------
# Die Karte selbst
# ---------------------------------------------------------------------------------------------------------------
LISTE_MAX = 400                # so viele Stationen höchstens in der Spot-Liste (die neuesten)


class Weltkarte(QWidget):
    frequenzGewaehlt = pyqtSignal(int)       # Doppelklick auf eine RBN-Station: das Funkgerät soll dorthin (Hz)
    stationGeklickt = pyqtSignal(str, str, QPoint)    # Klick auf eine Station: Art („gehoert“, „rbn“, „psk“), Rufzeichen, Ort

    def __init__(self):
        super().__init__()
        self.rbn = []                        # Stationen aus dem Reverse Beacon Network (siehe KartenSeite)
        self.rbn_linien = False              # Linien von den Skimmern zu den Stationen, die sie hören
        self._gk = {}                        # (Ort a, Ort b) → Punkte des Großkreises im Einheitsquadrat
        self._linien = None                  # fertig gemalte Linien …
        self._linien_fuer = None             # … und wofür sie gelten
        self._rbn_lage = None                # RBN-Stationen: Plätze und Schilder (welche zu sehen sind) …
        self._rbn_lage_fuer = None           # … und wofür sie gelten
        self._rbn_schicht = None             # RBN-Zeichen und -Schilder als fertiges Bild …
        self._rbn_schicht_fuer = None        # … und wofür es gilt
        self.merk = set()                    # gemerkte Rufzeichen: goldener Ring
        self.wellen = False                  # Funkwellen: Bogen mit laufendem Lichtpuls zu jeder Station
        self._bogen = {}                     # (Rufzeichen, Ort, mein Ort) → Punkte des Großkreises im Einheitsquadrat
        self._bogen_breite = {}              # zu jedem Bogen: kleinste und größte x-Stelle
        self._grund = None                   # fertig gemalter Hintergrund (Land, Gebiete, Nacht) …
        self._grund_fuer = None              # … und wofür er gilt
        self.bilder = 0                      # gemalte Bilder (für die Prüfung)
        self.stil = "builtin"                # Kartenart: „night“ (NASA, Tag und Nacht), „nasa“ (Satellit), „builtin“
        self.speicher = None                 # Kachelspeicher (cwk_kacheln) für die NASA-Karten
        self._kachel_stand = 0               # zählt mit jeder neu angekommenen Kachel
        self._nacht_bilder = {}              # (z, x, y) → (Maske, Bild der Nachtseite)
        self._lichter = {}                   # (z, x, y) → Bild der Stadtlichter
        self._nacht_sp = None
        self._fahnen = {}                    # Rufzeichen → Fahne (QPixmap) oder None
        self.sat_im_bild = False             # das zuletzt gemalte Bild zeigt eine NASA-Karte
        self._wellen_uhr = QTimer(self)
        self._wellen_uhr.setInterval(WELLE_TAKT)
        self._wellen_uhr.timeout.connect(self.update)
        self.setMouseTracking(True)
        self.setMinimumSize(200, 120)
        self.zoom, self.mx, self.my = 1.0, 0.5, 0.40      # Mitte im Einheitsquadrat; 0,40 ≈ 32° Nord
        self.graulinie = True
        self.namen = True
        self.gebiete = {}              # Kennung → Angaben (gearbeitet)
        self.zeige_gebiete = True
        self.meldungen = []            # PSK Reporter: gefilterte Meldungen mit Ort (lat, lon)
        self.gehoert = []              # Stationen, die man selbst hört: dict(call, lat, lon, t, band, land, genau)
        self.mein = None               # (lat, lon, Rufzeichen)
        self.kopf = ""                 # Zeile oben rechts
        self.legende = ""
        self.sp = sonne()
        self._zieh = None

    # ---- Ansicht ----
    def massstab(self):
        return max(1.0, self.width() * self.zoom)

    def welt(self):
        """Ganze Welt zeigen."""
        self.zoom = max(0.5, min(1.0, self.height() / max(1.0, float(self.width()))))
        self.mx, self.my = 0.5, 0.5 if self.zoom < 1.0 else 0.40
        self.update()

    def _begrenzen(self):
        s = self.massstab()
        halb = self.height() / 2.0 / s
        self.my = 0.5 if halb >= 0.5 else max(halb, min(1.0 - halb, self.my))
        self.mx %= 1.0

    def zu_bild(self, q, versatz=0):
        s = self.massstab()
        return QPointF((q.x() + versatz - self.mx) * s + self.width() / 2.0, (q.y() - self.my) * s + self.height() / 2.0)

    def zu_welt(self, pos):
        s = self.massstab()
        return QPointF((pos.x() - self.width() / 2.0) / s + self.mx, (pos.y() - self.height() / 2.0) / s + self.my)

    def vergroessern(self, faktor, um=None):
        um = um if um is not None else QPointF(self.width() / 2.0, self.height() / 2.0)
        vor = self.zu_welt(um)
        self.zoom = max(0.5, min(40.0, self.zoom * faktor))
        nach = self.zu_welt(um)
        self.mx += vor.x() - nach.x()
        self.my += vor.y() - nach.y()
        self._begrenzen()
        self.update()

    def wheelEvent(self, e):
        self.vergroessern(1.25 if e.angleDelta().y() > 0 else 0.8, QPointF(e.pos()))

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._zieh = (e.pos(), self.mx, self.my)
            self.setCursor(Qt.ClosedHandCursor)

    def mouseReleaseEvent(self, e):
        z, self._zieh = self._zieh, None
        self.unsetCursor()
        if z and e.button() == Qt.LeftButton and (e.pos() - z[0]).manhattanLength() < 5:
            st = self.station_bei(e.pos())                  # ein Klick, kein Ziehen: Einzelheiten zur Station
            if st is not None:
                QToolTip.hideText()
                self.stationGeklickt.emit(st[0], st[1]["call"], e.pos())

    def mouseMoveEvent(self, e):
        if self._zieh:
            p0, mx, my = self._zieh
            s = self.massstab()
            self.mx, self.my = mx - (e.pos().x() - p0.x()) / s, my - (e.pos().y() - p0.y()) / s
            self._begrenzen()
            self.update()
            return
        if self.station_bei(e.pos()) is not None:
            self.setCursor(Qt.PointingHandCursor)           # hier öffnet ein Klick das Info-Fenster
        else:
            self.unsetCursor()
        t = self.tipp_bei(e.pos())
        if t:
            QToolTip.showText(e.globalPos(), t, self)
        else:
            QToolTip.hideText()

    def resizeEvent(self, e):
        self._begrenzen()
        super().resizeEvent(e)

    def _versaetze(self):
        """Die Welt wiederholt sich nach links und rechts: welche Kopien sind zu sehen?"""
        halb = self.width() / 2.0 / self.massstab()
        return [v for v in (-2, -1, 0, 1, 2) if v + 1.15 > self.mx - halb and v - 0.15 < self.mx + halb]

    # ---- Station unter der Maus ----
    def _schrift_marken(self):
        f = QFont(self.font())
        f.setPixelSize(11)
        f.setBold(True)
        return f

    @staticmethod
    def _schild_platz(fm, ort, text, unten=False):
        """Wo das Schild mit dem Rufzeichen steht (fm: Maße der Schrift)."""
        return QRectF(ort.x(), ort.y() if unten else ort.y() - fm.height(), fm.horizontalAdvance(text) + 8, fm.height() + 2)

    def _fahne(self, call):
        """Fahne des Landes der Station (12 Bildpunkte hoch) oder None."""
        if call not in self._fahnen:
            if len(self._fahnen) > 3000:
                self._fahnen.clear()
            pm = None
            try:
                cty = cwk_cty.laden()
                lk = cty.lookup(call)
                name = cty.flag(lk["e"]) if lk else None
                if name:
                    # je Land nur einmal aus dem Archiv lesen (im Contest Hunderte Rufzeichen aus denselben Ländern)
                    land = getattr(self, "_fahnen_land", None)
                    if land is None:
                        land = self._fahnen_land = {}
                    if name not in land:
                        b = cwk_cty.flag_bytes(name)
                        roh = QPixmap()
                        land[name] = roh.scaledToHeight(12, Qt.SmoothTransformation) if b and roh.loadFromData(b) else None
                    pm = land[name]
            except Exception:
                pm = None
            self._fahnen[call] = pm
        return self._fahnen[call]

    @staticmethod
    def alter_text(sekunden):
        m = int(max(0, sekunden) // 60)
        if m < 1:
            return "jetzt"
        if m < 120:
            return "%d Min." % m
        return "%d Std." % (m // 60)

    def schild_text(self, art, g, jetzt=None):
        """Was auf dem Schild der Station steht: Rufzeichen, bei „hört mich“ der Rapport, bei RBN das Tempo, Alter."""
        jetzt = time.time() if jetzt is None else jetzt
        teile = [g["call"]]
        if art == "psk" and g.get("snr") is not None:
            teile.append("%+d dB" % g["snr"])
        elif art == "rbn" and g.get("wpm"):
            teile.append("%d WPM" % g["wpm"])
        teile.append(self.alter_text(jetzt - g["t"]))
        return " · ".join(teile)

    def _schild_station(self, fm, art, g, q, jetzt=None):
        """Schild einer Station: (Platz, Text, Fahne). Es steht rechts oberhalb des Zeichens, bei gehörten
        Stationen rechts unterhalb (dort liegt sonst das Schild einer anderen Art)."""
        text = self.schild_text(art, g, jetzt)
        pm = self._fahne(g["call"])
        breite = fm.horizontalAdvance(text) + 12 + ((pm.width() + 5) if pm is not None else 0)
        hoch = fm.height() + 4
        x, y = q.x() + 9, (q.y() + 8) if art == "gehoert" else (q.y() - 8 - hoch)
        return QRectF(x, y, breite, hoch), text, pm

    def _schild_malen(self, p, art, g, q, jetzt):
        r, text, pm = self._schild_station(QFontMetricsF(p.font()), art, g, q, jetzt)
        self._schild_zeichnen(p, art, r, text, pm)

    def _schild_zeichnen(self, p, art, r, text, pm):
        grund, schrift = SCHILD_FARBE[art]
        p.setPen(QPen(QColor(0, 0, 0, 90), 1.0))
        p.setBrush(QColor(grund))
        p.drawRoundedRect(r, 4, 4)
        x = r.x() + 6
        if pm is not None:
            p.drawPixmap(QPointF(x, r.y() + (r.height() - pm.height()) / 2.0), pm)
            x += pm.width() + 5
        p.setPen(QColor(schrift))
        p.drawText(QRectF(x, r.y(), r.right() - x - 4, r.height()), Qt.AlignVCenter | Qt.AlignLeft, text)

    def _stationen_im_bild(self):
        """Alle gezeigten Stationen mit ihrem Platz: [(Art, Station, Punkt des Zeichens, Platz des Schilds oder None)]."""
        fm = QFontMetricsF(self._schrift_marken())
        aus = []
        for g, q, r, _t, _pm in self._rbn_anordnung():     # nur die Schilder, die auch zu sehen sind
            aus.append(("rbn", g, q, r))
        for v in self._versaetze():
            for g, q in self._gehoert_orte(v):
                aus.append(("gehoert", g, q, self._schild_station(fm, "gehoert", g, q)[0] if self.namen else None))
            for m in self.meldungen:
                q = self.zu_bild(xy(m["lat"], m["lon"]), v)
                aus.append(("psk", m, q, self._schild_station(fm, "psk", m, q)[0] if self.namen else None))
        return aus

    def station_bei(self, pos, nur=None):
        """Station unter der Maus: (Art, Station) oder None. Art: „rbn“, „gehoert“ oder „psk“ (hört mich).
        Es zählt das Zeichen der Station und ebenso das Schild mit ihrem Rufzeichen; liegt beides übereinander,
        gewinnt das Zeichen. nur: nur diese Art."""
        alle = [t for t in self._stationen_im_bild() if nur is None or t[0] == nur]
        for art, g, q, _ in alle:
            if abs(q.x() - pos.x()) <= 8 and abs(q.y() - pos.y()) <= 8:
                return art, g
        pf = QPointF(pos)
        for art, g, q, schild in alle:
            if schild is not None and schild.contains(pf):
                return art, g
        return None

    def rbn_bei(self, pos):
        """RBN-Station unter der Maus (oder None)."""
        st = self.station_bei(pos, "rbn")
        return st[1] if st else None

    def tipp_bei(self, pos):
        """Hinweis unter der Maus: das Land mit dem, was dort gearbeitet ist. Über einer Station kommt keiner –
        alles zu ihr steht im Info-Fenster, das ein Klick öffnet (ein zweites, kleines Fenster daneben stört nur)."""
        if self.station_bei(pos) is not None:
            return ""
        if self.zeige_gebiete:
            w = self.zu_welt(pos)
            w = QPointF(w.x() % 1.0, w.y())
            for key, d in self.gebiete.items():
                if gebiet_pfad(key).contains(w):
                    return gebiet_tipp(d)
        return ""

    def mouseDoubleClickEvent(self, e):
        g = self.rbn_bei(e.pos())
        if g is not None:
            self.frequenzGewaehlt.emit(int(round(g["khz"] * 1000.0)))
        e.accept()

    # ---- Malen ----
    def wellen_setzen(self, an):
        self.wellen = bool(an)
        self._wellen_takt()
        self.update()

    def _wellen_takt(self):
        """Die Wellen laufen nur, solange die Karte zu sehen ist."""
        if self.wellen and self.isVisible():
            if not self._wellen_uhr.isActive():
                self._wellen_uhr.start()
        else:
            self._wellen_uhr.stop()

    def showEvent(self, e):
        super().showEvent(e)
        self._wellen_takt()

    def hideEvent(self, e):
        super().hideEvent(e)
        self._wellen_takt()

    def _hintergrund(self):
        """Land, gearbeitete Gebiete und die Nacht als fertiges Bild. Es wird nur neu gemalt, wenn sich daran
        etwas ändert – die Funkwellen brauchen viele Bilder je Sekunde, und das Land zu malen ist das Teure."""
        dpr = self.devicePixelRatioF()
        fuer = (self.width(), self.height(), dpr, self.zoom, self.mx, self.my, self.graulinie, self.zeige_gebiete, self.sp,
                tuple(sorted((k, bool(d["bestaetigt"])) for k, d in self.gebiete.items())) if self.zeige_gebiete else (),
                self.stil, self._kachel_stand)
        if self._grund is not None and fuer == self._grund_fuer:
            return self._grund
        bild = QPixmap(max(1, int(round(self.width() * dpr))), max(1, int(round(self.height() * dpr))))
        bild.setDevicePixelRatio(dpr)
        p = QPainter(bild)
        p.setRenderHint(QPainter.Antialiasing, True)
        s = self.massstab()
        sat = self.satellit()
        kacheln = self._kacheln_im_bild() if sat else []
        ebene = self.ebene()
        bilder = [self.speicher.bild(ebene, z, x, y) for z, x, y, _ in kacheln]
        if sat and not any(b is not None for b in bilder) and self.speicher.bild(ebene, 0, 0, 0, laden=False) is None:
            sat = False                                             # noch gar kein Bild da (kein Internet): eingebaute Karte
        self.sat_im_bild = sat
        fehlt = (not sat) or any(b is None for b in bilder)
        if fehlt:
            p.fillRect(self.rect(), QColor("#0b2238" if F.dunkel() else "#a9c7ea"))   # Meer
        for v in self._versaetze():
            p.save()
            p.translate(self.width() / 2.0 + (v - self.mx) * s, self.height() / 2.0 - self.my * s)
            p.scale(s, s)
            if fehlt:                                               # eingebaute Karte – auch als Unterlage, solange
                stift = QPen(QColor("#3f6b8a" if F.dunkel() else "#8a8f98"), 0.8)                # eine Kachel noch nicht da ist
                stift.setCosmetic(True)
                p.setPen(stift)
                p.setBrush(QColor("#1b3447" if F.dunkel() else "#f5f1e6"))
                p.drawPath(land_pfad())
            if not sat:
                self._gebiete_malen(p, False)
                if self.graulinie:
                    self._nacht(p)
            p.restore()
        if sat:
            self._kacheln_malen(p, kacheln, bilder)
            if self.graulinie and self.stil == "night" and cwk_kacheln.np is not None:
                self._nachtseite_malen(p, kacheln)
            for v in self._versaetze():
                p.save()
                p.translate(self.width() / 2.0 + (v - self.mx) * s, self.height() / 2.0 - self.my * s)
                p.scale(s, s)
                if self.graulinie:
                    self._graulinie_sat(p)
                self._gebiete_malen(p, True)
                p.restore()
        p.end()
        self._grund, self._grund_fuer = bild, fuer
        return bild

    def _gebiete_malen(self, p, sat):
        """Gearbeitete (gelb) und bestätigte (grün) Gebiete – auf dem Satellitenbild kräftiger."""
        if not self.zeige_gebiete:
            return
        for key, d in self.gebiete.items():
            farbe = (QColor("#39ff14") if d["bestaetigt"] else QColor("#facc15")) if sat else (GRUEN if d["bestaetigt"] else GELB)
            stift = QPen(farbe, 2.0)
            stift.setCosmetic(True)
            p.setPen(stift)
            f = QColor(farbe)
            f.setAlpha(80 if sat else 70)
            p.setBrush(f)
            p.drawPath(gebiet_pfad(key))

    # ---- NASA-Karten: Kacheln, Nachtseite, Stadtlichter ----
    def satellit(self):
        """Kartenbild aus Kacheln (NASA oder OpenStreetMap) statt der eingebauten Karte?"""
        return self.stil in ("night", "nasa", "osm") and self.speicher is not None

    def ebene(self):
        return cwk_kacheln.ebene_von(self.stil) or "BlueMarble"

    def stil_setzen(self, stil):
        self.stil = stil if stil in ("night", "nasa", "osm", "builtin") else "builtin"
        self.update()

    def kacheln_setzen(self, speicher):
        self.speicher = speicher
        speicher.geladen.connect(self._kachel_da)

    def _kachel_da(self, _key):
        self._kachel_stand += 1
        if self.satellit() and self.isVisible():
            self.update()

    def kachel_stufe(self):
        """Zoomstufe der Kacheln für den Maßstab (0 = die Welt in einer Kachel von 256 Bildpunkten)."""
        hoechste = cwk_kacheln.EBENEN[self.ebene()][1]           # NASA bis 8, OpenStreetMap bis 19
        return max(0, min(hoechste, int(math.ceil(math.log2(max(1e-6, self.massstab() * self.devicePixelRatioF() / 256.0)) - 0.25))))

    def _kacheln_im_bild(self):
        """Die Kacheln, die zu sehen sind: [(z, x, y, Platz im Bild)]."""
        z = self.kachel_stufe()
        n = 2 ** z
        a, b = self.zu_welt(QPointF(0, 0)), self.zu_welt(QPointF(self.width(), self.height()))
        y0, y1 = max(0, int(math.floor(a.y() * n))), min(n - 1, int(math.floor(b.y() * n)))
        aus = []
        for v in self._versaetze():
            x0, x1 = max(0, int(math.floor((a.x() - v) * n))), min(n - 1, int(math.floor((b.x() - v) * n)))
            for x in range(x0, x1 + 1):
                for y in range(y0, y1 + 1):
                    q0, q1 = self.zu_bild(QPointF(x / float(n), y / float(n)), v), self.zu_bild(QPointF((x + 1) / float(n), (y + 1) / float(n)), v)
                    aus.append((z, x, y, QRectF(round(q0.x()), round(q0.y()), round(q1.x()) - round(q0.x()), round(q1.y()) - round(q0.y()))))
        return aus

    def _kacheln_malen(self, p, kacheln, bilder):
        p.save()
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        p.setRenderHint(QPainter.Antialiasing, False)             # sonst weiche Kachelränder = sichtbare Nähte
        for (z, x, y, platz), im in zip(kacheln, bilder):
            ziel = platz.adjusted(0, 0, 1, 1)                     # 1 Bildpunkt Überlappung gegen Nähte
            if im is not None:
                p.drawImage(ziel, im)
                continue
            for dz in range(1, z + 1):                            # gröbere Kachel vergrößert zeigen, bis die feine da ist
                f = 2 ** dz
                im = self.speicher.bild(self.ebene(), z - dz, x // f, y // f, laden=False)
                if im is not None:
                    sw = 256.0 / f
                    p.drawImage(ziel, im, QRectF((x % f) * sw, (y % f) * sw, sw, sw))
                    break
        p.restore()

    def _nachtseite_malen(self, p, kacheln):
        """Tag & Nacht: die Nachtseite abgedunkelt, darauf die Stadtlichter."""
        if self._nacht_sp != self.sp:
            self._nacht_sp = self.sp
            self._nacht_bilder.clear()
            self._lichter.clear()
        p.save()
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        p.setRenderHint(QPainter.Antialiasing, False)
        for z, x, y, platz in kacheln:
            k = (z, x, y)
            if k not in self._nacht_bilder:
                if len(self._nacht_bilder) > 400:
                    self._nacht_bilder.clear()
                m = cwk_kacheln.nacht_maske(z, x, y, self.sp)
                self._nacht_bilder[k] = (m, cwk_kacheln.maske_bild(m, (0, 2, 10), 0.84))
            m, dunkel = self._nacht_bilder[k]
            if not m[1:-1, 1:-1].any():
                continue
            n = m.shape[0] - 2
            p.drawImage(platz, dunkel, QRectF(1, 1, n, n))    # genau auf die Kachel: Überlappung gäbe dunkle Nähte
            li = self._lichter.get(k)
            if li is None:
                q = self.speicher.bild("CityLights", z, x, y)
                if q is None:
                    continue
                if len(self._lichter) > 300:
                    self._lichter.clear()
                li = self._lichter[k] = cwk_kacheln.lichter_bild(q, m, 0, 0, 256.0)
            p.drawImage(platz, li)
        p.restore()

    def _graulinie_sat(self, p):
        """Tag-Nacht-Grenze auf dem Satellitenbild: Dämmerungsband (Sonne 6° über bis 6° unter dem Horizont) als
        goldener Schleier, die Grenze selbst als gelbe Linie mit dunklem Rand."""
        sp = self.sp
        lons = list(range(-180, 181, 2))
        oben = [xy(breite_bei(l, 6.0, sp), l) for l in lons]
        unten = [xy(breite_bei(l, -6.0, sp), l) for l in lons]
        flaeche = QPainterPath(oben[0])
        for q in oben[1:]:
            flaeche.lineTo(q)
        for q in reversed(unten):
            flaeche.lineTo(q)
        flaeche.closeSubpath()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 196, 70, 52))
        p.drawPath(flaeche)
        linie = QPainterPath()
        for i, l in enumerate(lons):
            q = xy(breite_bei(l, 0.0, sp), l)
            linie.moveTo(q) if i == 0 else linie.lineTo(q)
        p.setBrush(Qt.NoBrush)
        for farbe, breite in ((QColor(0, 0, 0, 150), 3.4), (QColor(255, 200, 60, 230), 1.6)):
            stift = QPen(farbe, breite)
            stift.setCosmetic(True)
            p.setPen(stift)
            p.drawPath(linie)

    def paintEvent(self, _):
        t0 = time.time()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.drawPixmap(0, 0, self._hintergrund())
        versaetze = self._versaetze()
        if self.rbn_linien and self.rbn:
            p.drawPixmap(0, 0, self._linien_bild(versaetze))
        if self.wellen:
            self._wellen_malen(p, versaetze)
        if self.rbn:
            p.drawPixmap(0, 0, self._rbn_bild())
        for v in versaetze:
            self._marken(p, v)
        self._schrift(p)
        p.end()
        self.bilder += 1
        self.mal_dauer = time.time() - t0

    # ---- Linien Skimmer → Station (wie auf reversebeacon.net) ----
    def gk_punkte(self, a, b, n=None):
        """Großkreis von a nach b ((Breite, Länge)) als Linienzug im Einheitsquadrat, über die Datumsgrenze
        durchgehend. Kurze Wege mit weniger Punkten (8 bis 40)."""
        key = (round(a[0], 2), round(a[1], 2), round(b[0], 2), round(b[1], 2))
        pkt = self._gk.get(key)
        if pkt is None:
            if len(self._gk) > 4000:
                self._gk.clear()
            if n is None:
                try:
                    km = cwk_cty.dist_az(a, b)[0]
                except Exception:
                    km = 20000.0
                n = int(max(8, min(40, km / 400.0)))
            roh = [xy(lat, lon) for lat, lon in cwk_cty.grosskreis(a, b, n - 1)]
            liste, plus = [roh[0]], 0.0
            for q0, q in zip(roh, roh[1:]):
                if q.x() - q0.x() > 0.5:
                    plus -= 1.0
                elif q0.x() - q.x() > 0.5:
                    plus += 1.0
                liste.append(QPointF(q.x() + plus, q.y()))
            pkt = QPolygonF(liste)
            self._gk[key] = pkt
        return pkt

    def linien_liste(self):
        """[(Ort des Skimmers, Ort der Station)] für alle gezeigten RBN-Stationen – jedes Paar nur einmal (Skimmer und
        Stationen stehen oft in der Mitte ihres Landes oder Rufzeichengebiets: im Contest dieselbe Linie hundertfach)."""
        aus, schon = [], set()
        for g in self.rbn:
            b = (round(g["lat"], 2), round(g["lon"], 2))
            for ort in (g.get("sp_orte") or {}).values():
                k = (round(ort[0], 2), round(ort[1], 2), b)
                if k not in schon:
                    schon.add(k)
                    aus.append((ort, (g["lat"], g["lon"])))
        return aus

    def _linien_bild(self, versaetze):
        """Die Linien als fertiges Bild – neu gemalt nur, wenn sich Ansicht oder Stationen ändern (die Funkwellen
        malen die Karte viele Male je Sekunde)."""
        paare = self.linien_liste()
        dpr = self.devicePixelRatioF()
        fuer = (self.width(), self.height(), dpr, self.zoom, self.mx, self.my, hash(tuple(paare)), len(paare))
        if self._linien is not None and fuer == self._linien_fuer:
            return self._linien
        bild = QPixmap(max(1, int(round(self.width() * dpr))), max(1, int(round(self.height() * dpr))))
        bild.setDevicePixelRatio(dpr)
        bild.fill(Qt.transparent)
        p = QPainter(bild)
        p.setRenderHint(QPainter.Antialiasing, True)
        stift = QPen(QColor(226, 40, 226, 170), 1.3)
        p.setPen(stift)
        p.setBrush(Qt.NoBrush)
        s = self.massstab()
        sicht = QRectF(-5, -5, self.width() + 10, self.height() + 10)
        um = {v: QTransform(s, 0, 0, s, self.width() / 2.0 + (v - self.mx) * s, self.height() / 2.0 - self.my * s)
              for v in versaetze}
        orte = set()
        for a, b in paare:
            pkt = self.gk_punkte(a, b)
            for v in versaetze:
                zug = um[v].map(pkt)                      # in C++ umgerechnet – im Contest sind es Tausende Punkte
                if zug.boundingRect().intersects(sicht):
                    p.drawPolyline(zug)
            orte.add((round(a[0], 3), round(a[1], 3)))
        p.setPen(QPen(QColor("#ffffff"), 1.0))
        p.setBrush(QColor("#e0261b"))
        for lat, lon in orte:                          # die Skimmer: rote Punkte
            for v in versaetze:
                q = self.zu_bild(xy(lat, lon), v)
                if -6 <= q.x() <= self.width() + 6 and -6 <= q.y() <= self.height() + 6:
                    p.drawEllipse(q, 3.2, 3.2)
        p.end()
        self._linien, self._linien_fuer = bild, fuer
        return bild

    # ---- RBN-Stationen: Plätze, Schilder, fertiges Bild ----
    def _rbn_anordnung(self):
        """[(Station, Punkt, Platz des Schilds oder None, Text, Fahne)] für alle Kopien der Welt im Bild.
        Schilder, die auf einem schon gesetzten liegen würden, fallen weg (die neuesten Stationen zuerst) – im Contest
        sind es Hunderte, übereinander nicht zu lesen und sehr langsam zu malen. Das Zeichen bleibt immer."""
        jetzt = time.time()
        vs = tuple(self._versaetze())
        fuer = (self.width(), self.height(), self.zoom, self.mx, self.my, vs, self.namen, int(jetzt // 60),
                id(self.rbn), len(self.rbn), hash(tuple((g["call"], g["t"]) for g in self.rbn)))
        if self._rbn_lage is not None and fuer == self._rbn_lage_fuer:
            return self._rbn_lage
        fm = QFontMetricsF(self._schrift_marken())
        alle = []
        for v in vs:
            alle.extend(self._gehoert_orte(v, self.rbn))
        aus = [None] * len(alle)                      # Reihenfolge wie bisher (Kopie der Welt, dann Station)
        raster = {}                                   # 80-Punkte-Felder → Schilder darin (schnell auf Überlappung prüfen)
        for i in sorted(range(len(alle)), key=lambda i: -alle[i][0]["t"]):      # Schilder: die neuesten zuerst
            g, q = alle[i]
            if not (-20 <= q.x() <= self.width() + 20 and -20 <= q.y() <= self.height() + 20):
                # außerhalb des Bilds: nichts zu malen; der Platz zählt wie bisher für die Maus (Kopie der Welt daneben)
                aus[i] = (g, q, self._schild_station(fm, "rbn", g, q, jetzt)[0] if self.namen else None, "", None)
                continue
            r, text, pm = self._schild_station(fm, "rbn", g, q, jetzt) if self.namen else (None, "", None)
            if r is not None:
                felder = [(fx, fy) for fx in range(int(r.left() // 80), int(r.right() // 80) + 1)
                          for fy in range(int(r.top() // 80), int(r.bottom() // 80) + 1)]
                if any(r.intersects(o) for f in felder for o in raster.get(f, ())):
                    r = None
                else:
                    for f in felder:
                        raster.setdefault(f, []).append(r)
            aus[i] = (g, q, r, text, pm)
        self._rbn_lage, self._rbn_lage_fuer = aus, fuer
        self._rbn_lage_nr = getattr(self, "_rbn_lage_nr", 0) + 1
        return aus

    def _rbn_bild(self):
        """RBN-Zeichen (grüne Dreiecke) mit Schildern als fertiges Bild – die Funkwellen malen die Karte viele Male je
        Sekunde, da sollen nicht jedes Mal Hunderte Schilder neu entstehen."""
        lage = self._rbn_anordnung()
        dpr = self.devicePixelRatioF()
        fuer = (self._rbn_lage_nr, dpr, frozenset(self.merk), int(time.time() // 60))
        if self._rbn_schicht is not None and fuer == self._rbn_schicht_fuer:
            return self._rbn_schicht
        bild = QPixmap(max(1, int(round(self.width() * dpr))), max(1, int(round(self.height() * dpr))))
        bild.setDevicePixelRatio(dpr)
        bild.fill(Qt.transparent)
        p = QPainter(bild)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setFont(self._schrift_marken())
        jetzt = time.time()
        lage = sorted(lage, key=lambda x: x[0]["t"])  # die neuesten zuletzt: sie liegen oben
        for g, q, r, text, pm in lage:
            if not (-20 <= q.x() <= self.width() + 20 and -20 <= q.y() <= self.height() + 20):
                continue
            self._ring(p, q, g["call"])
            dreieck = QPainterPath()
            dreieck.moveTo(q.x(), q.y() - 7.0)
            dreieck.lineTo(q.x() + 6.5, q.y() + 5.0)
            dreieck.lineTo(q.x() - 6.5, q.y() + 5.0)
            dreieck.closeSubpath()
            p.setPen(QPen(QColor("#ffffff"), 1.2))
            p.setBrush(QColor("#12a14b") if jetzt - g["t"] < 5 * 60 else QColor("#86c9a0"))
            p.drawPath(dreieck)
        for g, q, r, text, pm in lage:
            if r is not None and text:
                self._schild_zeichnen(p, "rbn", r, text, pm)
        p.end()
        self._rbn_schicht, self._rbn_schicht_fuer = bild, fuer
        return bild

    # ---- Funkwellen ----
    def _bogen_punkte(self, g):
        """Der Großkreis von mir zur Station als Punkte im Einheitsquadrat (Punkt 0 = ich). Über die Datumsgrenze
        zählen die Längen durchgehend weiter – die Kopien der Welt links und rechts ergänzen den Rest."""
        ich = (round(self.mein[0], 3), round(self.mein[1], 3))
        key = (g["call"], round(g["lat"], 2), round(g["lon"], 2), ich)
        pkt = self._bogen.get(key)
        if pkt is None:
            if len(self._bogen) > 2000:
                self._bogen.clear()
                self._bogen_breite.clear()
            roh = [xy(lat, lon) for lat, lon in cwk_cty.grosskreis(ich, (g["lat"], g["lon"]), WELLE_N - 1)]
            pkt, plus = [roh[0]], 0.0
            for q0, q in zip(roh, roh[1:]):
                if q.x() - q0.x() > 0.5:
                    plus -= 1.0
                elif q0.x() - q.x() > 0.5:
                    plus += 1.0
                pkt.append(QPointF(q.x() + plus, q.y()))
            self._bogen[key] = pkt
            self._bogen_breite[id(pkt)] = (min(q.x() for q in pkt), max(q.x() for q in pkt))
        return pkt

    @staticmethod
    def welle_phase(call, jetzt=None):
        """0 … 1: wo der Puls gerade ist. Jede Station läuft versetzt, sonst liefen alle im Gleichschritt."""
        jetzt = time.time() if jetzt is None else jetzt
        return (jetzt / WELLE_DAUER + (zlib.crc32(call.encode("utf-8", "replace")) % 1000) / 1000.0) % 1.0

    @staticmethod
    def welle_puls(n, ph, zu_mir):
        """Punkte [i0, i1] des Pulses auf einem Bogen mit n Punkten (Punkt 0 = ich)."""
        mitte = (1.0 - ph) if zu_mir else ph
        i1 = int(round(mitte * (n - 1)))
        i0 = max(0, i1 - int(WELLE_PULS * (n - 1)))
        return i0, max(i0 + 1, i1)

    def wellen_liste(self):
        """Wozu ein Bogen gehört: [(Station, zu mir?)] – wen ich höre (Puls läuft zu mir) und wer mich hört
        (Puls läuft von mir weg). Stationen aus dem RBN, die nur Skimmer hören, bekommen keinen."""
        if not self.mein:
            return []
        alle = [(g, True) for g in self.gehoert] + [(m, False) for m in self.meldungen]
        alle.sort(key=lambda x: -x[0]["t"])
        return alle[:WELLEN_MAX]

    def _wellen_malen(self, p, versaetze):
        """Alle Bögen und Pulse. Jeder Bogen ist ein Linienzug von 1 Bildpunkt Breite – das malt der Maler schnell
        (ein gemeinsamer Pfad für alle wäre um ein Vielfaches langsamer); die Pulse sind kurze, dickere Stücke."""
        liste = self.wellen_liste()
        if not liste:
            return
        jetzt = time.time()
        s = self.massstab()
        sicht = QRectF(-6, -6, self.width() + 12, self.height() + 12)
        sat = self.sat_im_bild
        p.setBrush(Qt.NoBrush)
        for v in sorted(set(v + d for v in versaetze for d in (-1, 0, 1))):    # ein Bogen kann über den Rand der Welt laufen
            um = QTransform(s, 0, 0, s, self.width() / 2.0 + (v - self.mx) * s, self.height() / 2.0 - self.my * s)
            for g, zu in liste:
                pkt = self._bogen_punkte(g)
                if len(pkt) < 3:
                    continue
                links, rechts = self._bogen_breite[id(pkt)]
                if (rechts + v - self.mx) * s + self.width() / 2.0 < -6 or (links + v - self.mx) * s + self.width() / 2.0 > self.width() + 6:
                    continue                                  # diese Kopie der Welt liegt nicht im Bild
                zug = um.map(QPolygonF(pkt))
                if not zug.boundingRect().intersects(sicht):
                    continue
                c = (WELLE_HOERE_SAT if zu else WELLE_HOERT_SAT) if sat else (WELLE_HOERE if zu else WELLE_HOERT)
                p.setPen(QPen(QColor(c.red(), c.green(), c.blue(), 170 if sat else 150), 1.0))
                p.drawPolyline(zug)
                i0, i1 = self.welle_puls(len(pkt), self.welle_phase(g["call"], jetzt), zu)
                puls = QPolygonF([zug[i] for i in range(i0, i1 + 1)])
                if not puls.boundingRect().intersects(sicht):
                    continue
                p.setPen(QPen(QColor(255, 255, 255, 235), 5.0, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
                p.drawPolyline(puls)
                p.setPen(QPen(c, 3.0, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
                p.drawPolyline(puls)
                p.setPen(QPen(c, 1.4))
                p.setBrush(QColor("#ffffff"))
                p.drawEllipse(zug[i0 if zu else i1], 3.4, 3.4)
                p.setBrush(Qt.NoBrush)

    def _nacht(self, p):
        sp = self.sp
        oben = sp[0] < 0                                             # Winter im Norden: der Nordpol liegt im Dunkeln
        rand = 0.0 if oben else 1.0
        for hoehe, alpha in ((0.0, 70), (-6.0, 55), (-12.0, 45)):    # Dämmerung in Stufen, dann Nacht
            pfad = QPainterPath()
            pfad.moveTo(QPointF(0.0, rand))
            for lon in range(-180, 181, 2):
                pfad.lineTo(xy(breite_bei(lon, hoehe, sp), lon))
            pfad.lineTo(QPointF(1.0, rand))
            pfad.closeSubpath()
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(22, 30, 62, alpha))
            p.drawPath(pfad)
        linie = QPainterPath()
        for i, lon in enumerate(range(-180, 181, 2)):
            q = xy(breite_bei(lon, 0.0, sp), lon)
            linie.moveTo(q) if i == 0 else linie.lineTo(q)
        stift = QPen(QColor(255, 200, 60, 220), 1.6)
        stift.setCosmetic(True)
        p.setPen(stift)
        p.setBrush(Qt.NoBrush)
        p.drawPath(linie)

    def _ring(self, p, q, call):
        """Gemerkte Station: goldener Ring um ihr Zeichen."""
        if call in self.merk:
            p.setPen(QPen(QColor("#111827"), 4.6))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(q, 11.0, 11.0)
            p.setPen(QPen(QColor("#facc15"), 2.6))
            p.drawEllipse(q, 11.0, 11.0)

    def _marken(self, p, v):
        jetzt = time.time()
        p.setFont(self._schrift_marken())
        for m in self.meldungen:
            q = self.zu_bild(xy(m["lat"], m["lon"]), v)
            if not (-20 <= q.x() <= self.width() + 20 and -20 <= q.y() <= self.height() + 20):
                continue
            self._ring(p, q, m["call"])
            frisch = jetzt - m["t"] < 15 * 60
            p.setPen(QPen(QColor("#ffffff"), 1.2))
            p.setBrush(QColor("#d21f1f") if frisch else QColor("#e07b39"))
            p.drawEllipse(q, 5.0, 5.0)
            if self.namen:
                self._schild_malen(p, "psk", m, q, jetzt)
        # RBN: wo in CW gerufen wird – grüne Dreiecke, siehe _rbn_bild (als fertiges Bild darunter)
        for g, q in self._gehoert_orte(v):                     # wen ich höre: blaue Raute
            if not (-20 <= q.x() <= self.width() + 20 and -20 <= q.y() <= self.height() + 20):
                continue
            self._ring(p, q, g["call"])
            raute = QPainterPath()
            raute.moveTo(q.x(), q.y() - 6.5)
            raute.lineTo(q.x() + 6.5, q.y())
            raute.lineTo(q.x(), q.y() + 6.5)
            raute.lineTo(q.x() - 6.5, q.y())
            raute.closeSubpath()
            p.setPen(QPen(QColor("#ffffff"), 1.2))
            p.setBrush(QColor("#1f5fbf") if jetzt - g["t"] < 15 * 60 else QColor("#7d9bc9"))
            p.drawPath(raute)
            if self.namen:
                self._schild_malen(p, "gehoert", g, q, jetzt)
        if self.mein:
            q = self.zu_bild(xy(self.mein[0], self.mein[1]), v)
            p.setPen(QPen(QColor("#16212e"), 1.6))
            p.setBrush(QColor("#ffffff"))
            p.drawEllipse(q, 6.0, 6.0)
            self._schild(p, q + QPointF(-22, 10), self.mein[2], QColor("#16212e"), unten=True)

    def _gehoert_orte(self, v, liste=None):
        """Gehörte Stationen mit ihrem Platz im Bild. Stehen mehrere am selben Ort (nur das Land ist bekannt, alle
        in der Landesmitte), werden sie im Kreis darum verteilt – sonst läge eine Raute auf der anderen."""
        gruppen = {}
        for g in (self.gehoert if liste is None else liste):
            gruppen.setdefault((round(g["lat"], 2), round(g["lon"], 2)), []).append(g)
        aus = []
        for liste in gruppen.values():
            q0 = self.zu_bild(xy(liste[0]["lat"], liste[0]["lon"]), v)
            n = len(liste)
            for i, g in enumerate(sorted(liste, key=lambda x: x["call"])):
                if n == 1:
                    aus.append((g, q0))
                else:
                    w = 2 * math.pi * i / n - math.pi / 2
                    rad = 13.0 + 2.5 * max(0, n - 4)
                    aus.append((g, QPointF(q0.x() + rad * math.cos(w), q0.y() + rad * math.sin(w))))
        return aus

    def _schild(self, p, ort, text, farbe, unten=False):
        r = self._schild_platz(QFontMetricsF(p.font()), ort, text, unten)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 215))
        p.drawRoundedRect(r, 3, 3)
        p.setPen(farbe)
        p.drawText(r, Qt.AlignCenter, text)

    def _schrift(self, p):
        f = QFont(self.font())
        f.setPixelSize(12)
        p.setFont(f)
        fm = p.fontMetrics()
        quelle = cwk_kacheln.QUELLE.get(self.stil, "") if self.sat_im_bild else ""
        if quelle:                                                  # woher die Bilder stammen: unten rechts
            r = QRectF(self.width() - fm.horizontalAdvance(quelle) - 16, self.height() - fm.height() - 8, fm.horizontalAdvance(quelle) + 12, fm.height() + 4)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, 140))
            p.drawRect(r)
            p.setPen(QColor("#e5e7eb"))
            p.drawText(r, Qt.AlignCenter, quelle)
        if self.kopf:
            r = QRectF(self.width() - fm.horizontalAdvance(self.kopf) - 24, 8, fm.horizontalAdvance(self.kopf) + 16, fm.height() + 6)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, 225))
            p.drawRoundedRect(r, 4, 4)
            p.setPen(QColor("#16212e"))
            p.drawText(r, Qt.AlignCenter, self.kopf)
        if self.legende:
            b = fm.horizontalAdvance(self.legende) + 60
            r = QRectF(8, self.height() - fm.height() - 14, b, fm.height() + 8)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(16, 24, 32, 225))
            p.drawRect(r)
            for i, farbe in enumerate((GELB, GRUEN)):
                p.setPen(QPen(farbe, 2))
                p.setBrush(Qt.NoBrush)
                p.drawRect(QRectF(r.x() + 6 + i * 22, r.y() + 5, 14, r.height() - 10))
            p.setPen(QColor("#ffffff"))
            p.drawText(QRectF(r.x() + 52, r.y(), b - 52, r.height()), Qt.AlignVCenter | Qt.AlignLeft, self.legende)


# ---------------------------------------------------------------------------------------------------------------
# Die Seite: Bedienzeile, Karte, Bandknöpfe
# ---------------------------------------------------------------------------------------------------------------
class _Zelle(QTableWidgetItem):
    """Zelle der Spot-Liste: Zahlen werden als Zahlen sortiert (sonst stünde „8 dB“ über „21 dB“)."""
    def __lt__(self, other):
        a, b = self.data(Qt.UserRole + 1), other.data(Qt.UserRole + 1)
        if a is not None and b is not None:
            return a < b
        return super().__lt__(other)


class KartenSeite(QWidget):
    rbn_spots = pyqtSignal(list)             # [(Hz, Rufzeichen)] der letzten 10 Minuten – für das Band-Spektrum
    frequenz_wunsch = pyqtSignal(int)        # Doppelklick auf eine RBN-Station
    call_wunsch = pyqtSignal(str)            # „Übernehmen“ im Info-Fenster: Rufzeichen in das Feld CALL
    gehoert_auf = pyqtSignal(str, int)       # … bei einer Station, die mich in CW gehört hat: auf dieser Frequenz (Hz)

    def __init__(self, dienste):
        super().__init__()
        self.rbn_st = {}               # Rufzeichen → Station, die Skimmer in CW hören (Reverse Beacon Network)
        self.rbn_mich = {}             # Skimmer → Meldung: dieser Skimmer hört mich
        self.rbn_stand = ""
        self._rbn_pan = False          # das Band-Spektrum braucht die Meldungen auch
        self._rbn_abgl = False         # … und im Contest der Rufzeichen-Abgleich (Tafel GEGENSTATION)
        self.rbn = cwk_rbn.Rbn(lambda: dienste.my_call)
        self.rbn.neu.connect(self._rbn_neu)
        self.rbn.stand.connect(self._rbn_meldung)
        self.d = dienste
        self.E = dienste.E
        self.band = ""                 # gewähltes Band ("" = alle)
        self.band_funk = ""            # Band, auf dem das Funkgerät steht
        self.band_hand = False         # das Band wurde von Hand gewählt
        self.roh = []                  # alle Meldungen von PSK Reporter
        self.gehoert = {}              # Rufzeichen → Station, die man selbst gehört hat (siehe gehoert_setzen)
        self.psk_stand = ""
        self.psk_fehler = ""
        self._gestartet = False
        cfg = self.E.m.setdefault("Karte", {})
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(4)
        h = QHBoxLayout()
        h.setSpacing(9)
        t = QLabel("KARTE")
        t.setObjectName("tafel_titel")
        h.addWidget(t)

        def haken(text, schl, vorgabe, tipp, ziel=None):
            c = QCheckBox(text)
            c.setChecked(bool(cfg.get(schl, vorgabe)))
            c.setToolTip(tipp)
            c.toggled.connect(lambda an, k=schl: self._haken(k, an))
            (ziel if ziel is not None else h).addWidget(c)    # „ziel or h“ ginge nicht: ein leeres Layout zählt als falsch
            return c
        self.c_grau = haken("Graulinie", "Graulinie", True, "Tag und Nacht mit der Dämmerungszone zeigen")
        self.c_gearb = haken("Gearbeitet", "Gearbeitet", True, "Gearbeitete (gelb) und bestätigte (grün) Länder aus dem Log zeigen")
        self.c_psk = haken("PSK Reporter", "Psk", True, "Wer hört mich? Empfangsmeldungen deines Rufzeichens von pskreporter.info\n"
                           "(Abfrage höchstens alle 5 Minuten, nur solange dieses Kästchen angekreuzt ist)")
        rbn_box = QHBoxLayout()                              # „RBN“ und sein Menü ▾ dicht beieinander
        rbn_box.setSpacing(2)
        h.addLayout(rbn_box)
        self.c_rbn = haken("RBN", "Rbn", True, "Reverse Beacon Network: wo wird auf dem Band gerade in CW gerufen?\n"
                           "Grüne Dreiecke: Stationen, die Skimmer in den letzten Minuten gehört haben – in Deutschland,\n"
                           "Europa oder weltweit, einstellbar im Menü ▾ daneben (dort auch Linien, Spot-Liste, Baken)\n"
                           "(Doppelklick stellt das Funkgerät auf ihre Frequenz). Rote Punkte: Skimmer, die dich hören.\n"
                           "Braucht Internet; das Programm liest nur mit und meldet selbst nichts.", rbn_box)
        self.k_rbn = QToolButton()                           # Einstellungen zum RBN – im Menü, damit die Zeile schmal bleibt
        self.k_rbn.setText("▾")
        self.k_rbn.setFixedWidth(22)
        self.k_rbn.setToolTip("Reverse Beacon Network: Skimmer nur in Deutschland, in Europa oder weltweit, Linien von den Skimmern\n"
                              "zu den Stationen, Spot-Liste neben der Karte, Baken ausblenden")
        self.k_rbn.setPopupMode(QToolButton.InstantPopup)
        menue = QMenu(self.k_rbn)

        def wahl(text, schl, vorgabe, tipp):
            a = QAction(text, menue)
            a.setCheckable(True)
            a.setChecked(bool(cfg.get(schl, vorgabe)))
            a.setToolTip(tipp)
            a.toggled.connect(lambda an, k=schl: self._haken(k, an))
            menue.addAction(a)
            return a
        # Welche Skimmer zählen: nur Deutschland, Europa (Vorgabe) oder weltweit – eine Wahl aus dreien
        gebiet = cfg.get("RbnGebiet") or ("WELT" if cfg.get("RbnWelt") else "EU")
        self.a_gebiet = QActionGroup(menue)
        self.a_gebiet.setExclusive(True)
        for schl, text, tipp in (
                ("DL", "Skimmer nur in Deutschland",
                 "Nur was Skimmer in Deutschland hören – am nächsten an dem, was du in Ebelsbach hörst"),
                ("EU", "Skimmer in Europa",
                 "Was Skimmer in Europa hören – also was du hier meist auch hören kannst (Vorgabe)"),
                ("WELT", "Skimmer weltweit",
                 "Alle Skimmer der Welt, wie reversebeacon.net – zeigt, wo das Band überall offen ist")):
            a = QAction(text, menue)
            a.setCheckable(True)
            a.setChecked(schl == gebiet)
            a.setToolTip(tipp + ".\nNach dem Umschalten füllt sich die Karte in wenigen Minuten neu.")
            a.setData(schl)
            a.toggled.connect(lambda an, k=schl: an and self._gebiet(k))
            self.a_gebiet.addAction(a)
            menue.addAction(a)
        self.a_dl, self.a_eu, self.a_welt = self.a_gebiet.actions()
        if self.a_gebiet.checkedAction() is None:
            self.a_eu.setChecked(True)
        menue.addSeparator()
        self.a_linien = wahl("Linien Skimmer → Station", "RbnLinien", True,
                             "Von jedem Skimmer (roter Punkt) ein Bogen zur Station, die er hört – zeigt, wohin das Band offen ist.\n"
                             "Der Ort des Skimmers ist ungefähr: Landesmitte, in USA, Kanada und Japan Mitte des Rufzeichengebiets")
        self.a_liste = wahl("Spot-Liste neben der Karte", "RbnListe", True,
                            "Tabelle der Stationen, die Skimmer hören: Doppelklick stellt die Frequenz ein und übernimmt das Rufzeichen")
        self.a_baken = wahl("Baken ausblenden", "RbnBakenAus", True, "Baken (BEACON, NCDXF, /B) nicht zeigen")
        menue.setToolTipsVisible(True)
        self.k_rbn.setMenu(menue)
        rbn_box.addWidget(self.k_rbn)
        self.c_gehoert = haken("Gehört", "Gehoert", True, "Wen höre ich? Die Stationen aus der Reihe GEHÖRT als blaue Rauten –\n"
                               "am Ort ihres Locators, wenn er bekannt ist, sonst in der Mitte ihres Landes")
        self.c_band = haken("nur akt. Band", "NurBand", False, "Nur Meldungen auf dem gewählten Band zeigen")
        self.c_namen = haken("Rufzeichen", "Namen", True, "Rufzeichen an den Empfangsstationen zeigen")
        self.c_wellen = haken("Funkwellen", "Funkwellen", True, "Funkwellen: zu jeder Station läuft ein Lichtpuls über den Großkreis.\n"
                              "Blau – wen du hörst: der Puls läuft von der Station zu dir.\n"
                              "Rot – wer dich hört (PSK Reporter, Skimmer): der Puls läuft von dir zur Station.")
        self.stil = QComboBox()                              # schmal halten: die Zeile darf das Fenster nicht breiter machen
        self.stil.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.stil.setMinimumContentsLength(13)
        for schl, name, _, _ in cwk_kacheln.STILE:
            self.stil.addItem(name, schl)
        self.stil.view().setMinimumWidth(210)
        i = self.stil.findData(cfg.get("Stil", "night"))
        self.stil.setCurrentIndex(i if i >= 0 else 0)
        self.stil.setToolTip("Kartenbild wählen. Die NASA-Karten (Blue Marble, bei „Tag & Nacht“ mit dunkler Nachtseite und Stadtlichtern)\n"
                             "werden beim ersten Ansehen aus dem Internet geladen und auf der Festplatte gespeichert – danach\n"
                             "gehen sie ohne Internet. OpenStreetMap: Straßenkarte mit Orten, bis in die Nähe genau – auch sie\n"
                             "wird nur geladen, was du ansiehst, und gespeichert. „eingebaut“ braucht nie Internet.")
        self.stil.currentIndexChanged.connect(lambda _: self._stil())
        h.addWidget(self.stil)
        h.addWidget(QLabel("Alter:"))
        self.alter = QComboBox()
        for text, minuten in ALTER:
            self.alter.addItem(text, minuten)
        i = self.alter.findData(int(cfg.get("Alter", 60)))
        self.alter.setCurrentIndex(i if i >= 0 else 2)
        self.alter.setToolTip("Wie alt eine Meldung von PSK Reporter höchstens sein darf")
        self.alter.currentIndexChanged.connect(lambda _: self._alter())
        h.addWidget(self.alter)
        h.addStretch(1)
        for text, tipp, tun in (("+", "Vergrößern (auch mit dem Mausrad)", lambda: self.karte.vergroessern(1.5)),
                                ("−", "Verkleinern", lambda: self.karte.vergroessern(1 / 1.5)),
                                ("Welt", "Die ganze Welt zeigen", lambda: self.karte.welt()),
                                ("Als Bild", "Die Karte als Bild (PNG) speichern", self._bild)):
            k = QPushButton(text)
            k.setToolTip(tipp)
            k.clicked.connect(lambda _=False, f=tun: f())
            if len(text) == 1:
                k.setFixedWidth(34)
            h.addWidget(k)
        v.addLayout(h)
        self.karte = Weltkarte()
        self.karte.kacheln_setzen(cwk_kacheln.Kachelspeicher(self.d.my_call))
        self.karte.frequenzGewaehlt.connect(self.frequenz_wunsch.emit)
        self.merk = set(c for c in (self.E.m.get("Merkliste") or []) if isinstance(c, str))
        self.karte.merk = self.merk
        self.fenster = cwk_stationskarte.StationsFenster(self, self.karte)       # Info-Fenster zur angeklickten Station
        self.karte.stationGeklickt.connect(self._station_geklickt)
        self.fenster.uebernehmen.connect(self._station_uebernehmen)
        self.fenster.gehoert_auf.connect(self.gehoert_auf.emit)
        self.fenster.merken.connect(self._station_merken)
        self.liste = QTableWidget(0, 8)
        self.liste.setHorizontalHeaderLabels(["UTC", "Station", "Land", "kHz", "dB", "WPM", "km", "Skimmer"])
        self.liste.verticalHeader().setVisible(False)
        self.liste.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.liste.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.liste.setSelectionMode(QAbstractItemView.SingleSelection)
        self.liste.horizontalHeader().setSortIndicator(0, Qt.DescendingOrder)    # zuerst: das Neueste oben
        self.liste.setSortingEnabled(True)
        self.liste.setWordWrap(False)
        # Spaltenbreiten einmal nach dem Füllen (nicht „ResizeToContents“: dann rechnet Qt bei jeder Zelle alle Zeilen
        # neu durch – im Contest mit Hunderten Stationen fror das Programm dabei ein)
        self.liste.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.liste.horizontalHeader().setStretchLastSection(True)
        self.liste.setMinimumWidth(300)
        self.liste.setToolTip("Stationen, die Skimmer in CW hören (wie auf reversebeacon.net). Klick auf eine Spalte sortiert.\n"
                              "Doppelklick: Frequenz einstellen und Rufzeichen übernehmen.")
        self.liste.cellDoubleClicked.connect(self._liste_doppelklick)
        # Über der Spot-Liste die Schalter zum RBN, gut sichtbar (dieselben wie im Menü ▾ neben „RBN“)
        self.rbn_tafel = QWidget()
        tv = QVBoxLayout(self.rbn_tafel)
        tv.setContentsMargins(0, 0, 0, 0)
        tv.setSpacing(4)
        zeile = QHBoxLayout()
        zeile.setSpacing(8)
        zeile.addWidget(QLabel("Skimmer:"))
        self.c_gebiet = QComboBox()
        for a in self.a_gebiet.actions():
            self.c_gebiet.addItem({"DL": "Deutschland", "EU": "Europa", "WELT": "weltweit"}[a.data()], a.data())
        self.c_gebiet.setToolTip("Welche Skimmer zählen: nur in Deutschland (am nächsten an dem, was du hörst), in Europa oder\n"
                                 "weltweit wie reversebeacon.net. Nach dem Umschalten füllt sich die Karte in wenigen Minuten neu.")
        self.c_gebiet.setCurrentIndex(max(0, self.c_gebiet.findData(self.rbn_gebiet())))
        self.c_gebiet.currentIndexChanged.connect(
            lambda i: self.a_gebiet.actions()[i].setChecked(True) if 0 <= i < len(self.a_gebiet.actions()) else None)
        zeile.addWidget(self.c_gebiet)
        self.c_linien = QCheckBox("Linien")
        self.c_linien.setToolTip(self.a_linien.toolTip())
        self.c_baken = QCheckBox("Baken aus")
        self.c_baken.setToolTip(self.a_baken.toolTip())
        for c, a in ((self.c_linien, self.a_linien), (self.c_baken, self.a_baken)):
            c.setChecked(a.isChecked())
            c.toggled.connect(a.setChecked)
            a.toggled.connect(lambda an, c=c: (c.blockSignals(True), c.setChecked(an), c.blockSignals(False)))
            zeile.addWidget(c)
        zeile.addStretch(1)
        tv.addLayout(zeile)
        tv.addWidget(self.liste, 1)
        self.rbn_tafel.setMinimumWidth(360)
        for a in self.a_gebiet.actions():
            a.toggled.connect(lambda an, a=a: an and self._gebiet_zeigen(a.data()))
        self.teiler = QSplitter(Qt.Horizontal)
        self.teiler.setChildrenCollapsible(False)
        self.teiler.addWidget(self.karte)
        self.teiler.addWidget(self.rbn_tafel)
        self.teiler.setStretchFactor(0, 3)
        self.teiler.setStretchFactor(1, 1)
        self.teiler.setSizes([1240, 620])                    # die Liste anfangs so breit, dass alle Spalten zu sehen sind
        self.rbn_tafel.setVisible(self.a_liste.isChecked())
        v.addWidget(self.teiler, 1)
        reihe = QHBoxLayout()
        reihe.setSpacing(4)
        self.k_band = {}
        for b in BAENDER:
            k = QPushButton(b.rstrip("cm").rstrip("m") if b != "70cm" else "70")
            k.setCheckable(True)
            k.setProperty("art", "baustein")
            k.setToolTip("Gearbeitete Länder auf %s zeigen. Noch einmal klicken: alle Bänder." % b)
            k.clicked.connect(lambda _=False, band=b: self._band_klick(band))
            reihe.addWidget(k, 1)
            self.k_band[b] = k
        v.addLayout(reihe)
        self.psk = WerHoert(lambda: self.d.my_call)
        self.psk.daten.connect(self._psk_daten)
        self.uhr = QTimer(self)
        self.uhr.timeout.connect(self._minute)
        self.uhr.start(60 * 1000)
        self.d.log_geaendert.connect(self._log_neu)
        self._alt = True               # die Länder müssen neu aus dem Log gelesen werden
        self._uebernehmen()

    # ---- Info-Fenster zur Station ----
    def finde(self, art, call):
        """Die Station, wie die Karte sie gerade zeigt – oder None, wenn sie nicht mehr gezeigt wird."""
        k = self.karte
        for g in {"rbn": k.rbn, "gehoert": k.gehoert, "psk": k.meldungen}.get(art, []):
            if g["call"] == call:
                return g
        return None

    def _station_geklickt(self, art, call, pos):
        self.fenster.zeigen(art, call, pos)
        self.d.log("Karte: Klick auf %s (%s) – Info-Fenster %s" % (call, {"rbn": "ruft in CW", "gehoert": "gehört",
                   "psk": "hört mich"}.get(art, art), "offen" if self.fenster.isVisible() else "nicht geöffnet"))

    def my_grid(self):
        return self.d.my_grid

    def sonne(self):
        return self.karte.sp

    sonnenhoehe = staticmethod(sonnenhoehe)

    def gemerkt(self, call):
        return call in self.merk

    def _station_uebernehmen(self, call, hz):
        self.call_wunsch.emit(call)
        if hz:
            self.frequenz_wunsch.emit(int(hz))

    def _liste_doppelklick(self, zeile, _spalte):
        it = self.liste.item(zeile, 1)
        if it is None:
            return
        call, hz = it.data(Qt.UserRole)
        self.d.log("Karte: Spot-Liste, Doppelklick auf %s (%.1f kHz)" % (call, hz / 1000.0))
        self._station_uebernehmen(call, hz)

    def _liste_fuellen(self, stationen):
        """Die Spot-Liste neu füllen – Auswahl und Sortierung bleiben."""
        t = self.liste
        gewaehlt = None
        if t.currentRow() >= 0 and t.item(t.currentRow(), 1) is not None:
            gewaehlt = t.item(t.currentRow(), 1).text()
        ll = cwk_cty.grid_to_ll(self.d.my_grid)
        stationen = sorted(stationen, key=lambda g: -g["t"])[:LISTE_MAX]      # die neuesten; mehr liest niemand
        t.setUpdatesEnabled(False)
        t.setSortingEnabled(False)
        t.setRowCount(len(stationen))

        def zelle(r, c, text, wert=None, rechts=False, daten=None):
            it = _Zelle(text)
            if wert is not None:
                it.setData(Qt.UserRole + 1, wert)            # zum Sortieren als Zahl
            if rechts:
                it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            if daten is not None:
                it.setData(Qt.UserRole, daten)
            t.setItem(r, c, it)
        for r, g in enumerate(stationen):
            km = int(round(cwk_cty.dist_az(ll, (g["lat"], g["lon"]))[0])) if ll else None
            zelle(r, 0, time.strftime("%H:%M", time.gmtime(g["t"])), g["t"])
            zelle(r, 1, g["call"], daten=(g["call"], int(round(g["khz"] * 1000))))
            zelle(r, 2, g.get("land", ""))
            zelle(r, 3, "%.1f" % g["khz"], g["khz"], True)
            zelle(r, 4, "%d" % g["db"], g["db"], True)
            zelle(r, 5, "%d" % g.get("wpm", 0), g.get("wpm", 0), True)
            zelle(r, 6, "%d" % km if km is not None else "", km if km is not None else 0, True)
            zelle(r, 7, "%d" % len(g.get("spotter") or ()), len(g.get("spotter") or ()), True)
            t.item(r, 7).setToolTip(", ".join(sorted(g.get("spotter") or ())))
        t.setSortingEnabled(True)
        t.resizeColumnsToContents()                      # einmal je Füllen statt bei jeder Zelle
        t.setUpdatesEnabled(True)
        if gewaehlt:
            for r in range(t.rowCount()):
                if t.item(r, 1) and t.item(r, 1).text() == gewaehlt:
                    t.selectRow(r)
                    break

    def _station_merken(self, call):
        if call in self.merk:
            self.merk.discard(call)
        else:
            self.merk.add(call)
        self.E.m["Merkliste"] = sorted(self.merk)
        self.E.speichern()
        self.karte.update()

    # ---- Einstellungen ----
    def _haken(self, schl, an):
        self.E.m.setdefault("Karte", {})[schl] = bool(an)
        self.E.speichern()
        if schl == "Psk":
            self.psk.an(bool(an) and self._gestartet)
        if schl == "Rbn":
            self._rbn_schalten()
        self._uebernehmen()
        self.karte.update()

    def _gebiet_zeigen(self, schl):
        """Auswahl über der Spot-Liste nachziehen, wenn das Gebiet im Menü ▾ gewählt wurde."""
        i = self.c_gebiet.findData(schl)
        if i >= 0 and i != self.c_gebiet.currentIndex():
            self.c_gebiet.blockSignals(True)
            self.c_gebiet.setCurrentIndex(i)
            self.c_gebiet.blockSignals(False)

    def rbn_gebiet(self):
        """Welche Skimmer zählen: "DL" (Deutschland), "EU" (Europa) oder "WELT"."""
        a = self.a_gebiet.checkedAction()
        return a.data() if a is not None else "EU"

    def _gebiet(self, schl):
        cfg = self.E.m.setdefault("Karte", {})
        if cfg.get("RbnGebiet") == schl:
            return
        cfg["RbnGebiet"] = schl
        cfg.pop("RbnWelt", None)
        self.E.speichern()
        self.rbn_st.clear()                    # andere Skimmer: die Karte füllt sich in wenigen Minuten neu
        self._uebernehmen()
        self.karte.update()

    def _stil(self):
        self.E.m.setdefault("Karte", {})["Stil"] = self.stil.currentData()
        self.E.speichern()
        self._uebernehmen()

    def _alter(self):
        self.E.m.setdefault("Karte", {})["Alter"] = int(self.alter.currentData())
        self.E.speichern()
        self._uebernehmen()

    def _bild(self):
        desktop = os.path.join(os.path.expanduser("~"), "Desktop")
        vorschlag = os.path.join(desktop if os.path.isdir(desktop) else os.path.expanduser("~"),
                                 "Karte_%s_%s.png" % (self.d.my_call or "CW-Konsole", time.strftime("%Y-%m-%d_%H%M")))
        ziel, _ = QFileDialog.getSaveFileName(self, "Karte speichern", vorschlag, "*.png")
        if ziel:
            self.karte.grab().save(ziel)
            self.d.status("Karte gespeichert: %s" % ziel, 8000)

    # ---- Band ----
    def band_setzen(self, band):
        """Das Funkgerät steht auf diesem Band. Die Karte folgt, solange kein Band von Hand gewählt ist."""
        band = (band or "").lower()
        if band == self.band_funk:
            return
        self.band_funk = band
        self._rbn_bereich()
        if not self.band_hand and band in self.k_band:
            self.band = band
            self._alt = True
        self._uebernehmen()

    def _band_klick(self, band):
        self.band_hand = True
        self.band = "" if self.band == band else band
        self._alt = True
        self._uebernehmen()

    # ---- Daten ----
    def showEvent(self, e):
        if not self._gestartet:
            self._gestartet = True
            self.karte.welt() if self.karte.height() >= self.karte.width() else None
            self.psk.an(self.c_psk.isChecked())
            self._rbn_schalten()
        self._uebernehmen()
        super().showEvent(e)

    # ---- Reverse Beacon Network ----
    def rbn_bedarf(self, an):
        """Das Band-Spektrum ist zu sehen (oder nicht mehr): dort stehen die Rufzeichen an den Signalen."""
        self._rbn_pan = bool(an)
        self._rbn_schalten()

    def rbn_fuer_abgleich(self, an):
        """Contest: der Rufzeichen-Abgleich vergleicht gelesene Rufzeichen mit den RBN-Meldungen – die Verbindung
        läuft dann auch, wenn Karte und Band-Spektrum zu sind (nur lesen; abschaltbar mit dem Kästchen RBN)."""
        self._rbn_abgl = bool(an)
        self._rbn_schalten()

    def _rbn_schalten(self):
        self.rbn.an(self.c_rbn.isChecked() and (self._gestartet or self._rbn_pan or self._rbn_abgl))

    def _rbn_bereich(self):
        for _k, name, von, bis, _v in cwk_baender.BAENDER:
            if name.lower() == self.band_funk:
                self.rbn.bereich_setzen(von / 1000.0, bis / 1000.0)
                return
        self.rbn.bereich_setzen(None, None)

    def _rbn_meldung(self, text):
        self.rbn_stand = text
        if self.isVisible():
            self._uebernehmen()

    def _rbn_neu(self, liste):
        jetzt = time.time()
        cty = self.d.cty
        mein = cwk_rbn.stamm(self.d.my_call)
        for sp in liste:
            if mein and cwk_rbn.stamm(sp["call"]) == mein:           # ein Skimmer hört mich
                lk = cty.lookup(sp["spotter"]) if cty else None
                if lk:
                    self.rbn_mich[sp["spotter"]] = {"call": sp["spotter"], "lat": lk["e"]["lat"], "lon": lk["e"]["lon"],
                                                    "t": jetzt, "snr": sp["db"], "freq": int(sp["khz"] * 1000),
                                                    "mode": "CW", "grid": cty.name(lk["e"]) + " (Skimmer)", "n": 1}
                continue
            ls = cty.lookup(sp["spotter"]) if cty else None
            gebiet = self.rbn_gebiet()
            if not ls or (gebiet == "EU" and ls.get("cont") != "EU") or (gebiet == "DL" and ls["e"].get("p") != "DL"):
                continue                                             # nur, was Skimmer im gewählten Gebiet hören
            g = self.rbn_st.get(sp["call"])
            if g is None or jetzt - g["t"] > 600 or abs(g["khz"] - sp["khz"]) > 1.0:
                lk = cty.lookup(sp["call"]) if cty else None
                if not lk:
                    continue
                g = self.rbn_st[sp["call"]] = {"call": sp["call"], "lat": lk["e"]["lat"], "lon": lk["e"]["lon"],
                                               "land": cty.name(lk["e"]), "db": sp["db"], "spotter": set(),
                                               "band": cwk_log.band_von(int(sp["khz"] * 1000)) or "", "gebiet": gebiet}
            g["t"], g["khz"], g["wpm"], g["art"] = jetzt, sp["khz"], sp["wpm"], sp.get("art", "")
            g["db"] = max(g["db"], sp["db"])
            g["spotter"].add(sp["spotter"])
            g.setdefault("sp_orte", {})[sp["spotter"]] = skimmer_ort(sp["spotter"], ls)
        for tab in (self.rbn_st, self.rbn_mich):
            for k in [k for k, g in tab.items() if jetzt - g["t"] > 3600]:
                del tab[k]
        self.rbn_spots.emit([(int(round(g["khz"] * 1000)), g["call"]) for g in self.rbn_st.values() if jetzt - g["t"] <= 600])
        if self.isVisible():
            # Im Contest kommen alle 2 s Hunderte Spots: die Karte nicht öfter neu aufbauen, als sie es schafft –
            # Wartezeit das Vierfache dessen, was das letzte Mal gebraucht wurde (höchstens 5 s), sonst friert alles ein
            uhr = getattr(self, "_rbn_uhr", None)
            if uhr is None:
                uhr = self._rbn_uhr = QTimer(self)
                uhr.setSingleShot(True)
                uhr.timeout.connect(self._rbn_zeigen)
            if not uhr.isActive():
                dauer = max(getattr(self, "_rbn_dauer", 0.0), getattr(self.karte, "mal_dauer", 0.0))
                frei = getattr(self, "_rbn_zuletzt", 0.0) + min(5.0, 4.0 * dauer)
                uhr.start(int(max(0.0, frei - time.time()) * 1000))

    def _rbn_zeigen(self):
        t = time.time()
        self._uebernehmen()
        self.karte.update()
        self._rbn_zuletzt = time.time()
        self._rbn_dauer = self._rbn_zuletzt - t

    def _log_neu(self):
        self._alt = True
        if self.isVisible():
            self._uebernehmen()

    def _minute(self):
        self.karte.sp = sonne()
        if self.isVisible():
            self._uebernehmen()

    def gehoert_setzen(self, calls, band, hz=0):
        """Die Reihe GEHÖRT der Konsole (neuestes Rufzeichen zuerst), gehört auf dem Band des Funkgeräts.
        Neu gehörte Stationen kommen dazu, die neueste bekommt die Zeit von jetzt; die Karte zeigt sie nach Alter.
        hz: Frequenz der eben gehörten Station (Funkgerät und Tonhöhe) – „Übernehmen“ stellt das Funkgerät dorthin."""
        jetzt = time.time()
        geaendert = False
        for i, call in enumerate(calls or []):
            call = (call or "").upper()
            g = self.gehoert.get(call)
            if g is None:
                d = cwk_cty.info(call, self.d.my_grid)
                if not d:
                    continue
                ll = cwk_cty.grid_to_ll(d.get("locator") or "") if d.get("genau") else None
                if not ll:
                    lk = self.d.cty.lookup(call) if self.d.cty else None
                    if not lk:
                        continue
                    ll = (lk["e"]["lat"], lk["e"]["lon"])
                g = self.gehoert[call] = {"call": call, "lat": ll[0], "lon": ll[1], "t": jetzt, "band": band or "",
                                          "land": d.get("land") or "", "genau": bool(d.get("genau")),
                                          "erst": jetzt, "n": 1, "hz": int(hz) if (i == 0 and hz) else 0}
                geaendert = True
            elif i == 0 and (jetzt - g["t"] > 20 or g["band"] != (band or g["band"])):
                g["t"], g["band"] = jetzt, band or g["band"]
                g["n"] = g.get("n", 1) + 1
                geaendert = True
            if i == 0 and hz:
                g["hz"] = int(hz)                     # die neueste Station: dort hört man sie gerade
        if geaendert and self.isVisible():
            self._uebernehmen()
            self.karte.update()

    def _psk_daten(self, liste, fehler):
        self.psk_fehler = fehler
        if not fehler:
            self.roh = liste
            self.psk_stand = time.strftime("%H:%M")
        self._uebernehmen()

    def _uebernehmen(self):
        """Alles, was die Karte zeigt, aus den Einstellungen und Daten zusammenstellen."""
        k = self.karte
        for b, knopf in self.k_band.items():
            knopf.setChecked(b == self.band)
            knopf.setStyleSheet("background: #22e03a; font-weight: bold;" if b == self.band else "")
        k.graulinie = self.c_grau.isChecked()
        k.namen = self.c_namen.isChecked()
        k.rbn_linien = self.a_linien.isChecked()
        self.rbn_tafel.setVisible(self.a_liste.isChecked() and self.c_rbn.isChecked())
        k.wellen_setzen(self.c_wellen.isChecked())
        k.stil_setzen(self.stil.currentData())
        k.zeige_gebiete = self.c_gearb.isChecked()
        ll = cwk_cty.grid_to_ll(self.d.my_grid)
        k.mein = (ll[0], ll[1], self.d.my_call) if ll else None
        if self._alt and self.isVisible():
            try:
                k.gebiete = gearbeitet(self.d.cty, self.d.log_pfad, self.band)
            except Exception:
                k.gebiete = {}
            self._alt = False
        best = sum(1 for d in k.gebiete.values() if d["bestaetigt"])
        k.legende = ("Gearbeitet %s: %d nur gearbeitet · %d bestätigt"
                     % ("auf " + self.band if self.band else "auf allen Bändern", len(k.gebiete) - best, best)
                     if k.zeige_gebiete else "")
        teile = []
        k.gehoert = []
        if self.c_gehoert.isChecked():
            ab = time.time() - int(self.alter.currentData()) * 60
            k.gehoert = [g for g in self.gehoert.values()
                         if g["t"] >= ab and not (self.c_band.isChecked() and self.band and g["band"] != self.band)]
            teile.append("Du hörst: %d" % len(k.gehoert))
        k.meldungen = []
        k.rbn = []
        if self.c_rbn.isChecked():
            ab = time.time() - int(self.alter.currentData()) * 60
            k.rbn = [g for g in self.rbn_st.values()
                     if g["t"] >= ab and not (self.c_band.isChecked() and self.band and g["band"] != self.band)
                     and not (self.a_baken.isChecked() and ist_bake(g))]
            for m in self.rbn_mich.values():
                if m["t"] >= ab and not (self.c_band.isChecked() and self.band and cwk_log.band_von(m["freq"]) != self.band):
                    k.meldungen.append(dict(m))
            if self.rbn_stand and self.rbn_stand not in ("verbunden", "getrennt"):
                teile.append(self.rbn_stand)
            elif self.rbn.ein:
                teile.append("RBN (Skimmer %s): %d Stationen rufen in CW, %d Skimmer hören dich"
                             % ({"DL": "in Deutschland", "WELT": "weltweit"}.get(self.rbn_gebiet(), "in Europa"),
                                len(k.rbn), len(k.meldungen)))
        n_rbn = len(k.meldungen)
        if self.a_liste.isChecked() and self.c_rbn.isChecked():
            self._liste_fuellen(k.rbn)
        if self.c_psk.isChecked():
            minuten = int(self.alter.currentData())
            ab = time.time() - minuten * 60
            for m in self.roh:
                if m["t"] < ab:
                    continue
                if self.c_band.isChecked() and self.band and cwk_log.band_von(m["freq"]) != self.band:
                    continue
                ort = cwk_cty.grid_to_ll(m["grid"])
                if not ort:
                    continue
                n = dict(m)
                n["lat"], n["lon"] = ort
                k.meldungen.append(n)
            if self.psk_fehler:
                teile.append(self.psk_fehler)
            elif self.psk_stand:
                teile.append("PSK Reporter: %d hören dich (letzte %s, Stand %s)"
                             % (len(k.meldungen) - n_rbn, self.alter.currentText(), self.psk_stand))
            else:
                teile.append("PSK Reporter: Abfrage läuft …" if self._gestartet else "PSK Reporter")
        k.kopf = " · ".join(teile)
        k.update()
        if self.fenster.isVisible():
            self.fenster.fuellen()                          # zeigt die Station nicht mehr: das Fenster geht zu
