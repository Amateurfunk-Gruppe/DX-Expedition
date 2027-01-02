# -*- coding: utf-8 -*-
"""DX Expedition – eigenständiges Programm auf der Grundlage von WSJT-X (FT8-Empfang, PSK Reporter, Länder, Fahnen, Karte).

Oberfläche: die Original-Baupläne aus dem WSJT-X-Quelltext (mainwindow.ui, Configuration.ui, widegraph.ui)
mit der deutschen Übersetzung aus WS 3.2.1. Decoder: FT8-Decoder aus dem WSJT-X-Quelltext (decoder/dxm_ft8.exe).
"""
import json
import math
import os
import dxm_ordner
import re
import sys
import time

import dxm_zeit
import dxm_anzeige
import traceback
from datetime import datetime, timezone

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HIER)

from PyQt5 import uic
from PyQt5.QtCore import QObject, QSettings, Qt, QTimer, QTranslator, QUrl, pyqtSignal, QLocale
from PyQt5.QtGui import QColor, QDesktopServices, QFont, QIcon, QImage, QTextDocument, QPalette
from PyQt5.QtWidgets import (QAction, QActionGroup, QApplication, QLabel, QMainWindow, QMenu, QMessageBox, QProgressBar,
                             QPushButton, QSizePolicy, QTabWidget, QFrame, QInputDialog)

import dxm_cty
import dxm_kontest
import dxm_log
from dxm_rufzeichen import RufzeichenSteuerung
from widgets.displaytext import ZEIT     # Uhrzeit vorne in den Zeilen (hh:mm:ss)

from version import VERSION, STAND   # fortlaufende Versionsnummer (version.py)
APPDATA = dxm_ordner.daten_ordner()
CFG_DATEI = os.path.join(APPDATA, "DX-Expedition.json")
LOG_DATEI = os.path.join(APPDATA, "DX-Expedition.log")

FT8_FREQ = {"160m": 1840000, "80m": 3573000, "60m": 5357000, "40m": 7074000, "30m": 10136000, "20m": 14074000, "17m": 18100000,
            "15m": 21074000, "12m": 24915000, "10m": 28074000, "6m": 50313000, "4m": 70154000, "2m": 144174000, "70cm": 432174000}
BAND_BTN = {"pb160": "160m", "pb80": "80m", "pb60": "60m", "pb40": "40m", "pb30": "30m", "pb20": "20m", "pb17": "17m", "pb15": "15m",
            "pb12": "12m", "pb10": "10m", "pb6": "6m", "pb2": "2m", "pb70": "70cm"}
VHF_BTN = ["pb8", "pb50", "pb4", "pb144", "pb220", "pb432", "pb902", "pb23", "pb13", "pb9", "pb5G", "pb10G", "pb24G"]
# Reihe „VHF / UHF Buttons“ (Menü Ansicht): nur Bänder mit FT8-Frequenz, die das Programm kennt
VHF_KNOPF = {"pb50": "6m", "pb4": "4m", "pb144": "2m", "pb432": "70cm"}
BANDS = [(1800000, 2000000, "160m"), (3500000, 4000000, "80m"), (5060000, 5450000, "60m"), (7000000, 7300000, "40m"),
         (10100000, 10150000, "30m"), (14000000, 14350000, "20m"), (18068000, 18168000, "17m"), (21000000, 21450000, "15m"),
         (24890000, 24990000, "12m"), (28000000, 29700000, "10m"), (50000000, 54000000, "6m"), (70000000, 71000000, "4m"),
         (144000000, 148000000, "2m"), (420000000, 450000000, "70cm")]
# Farben wie WSJT-X (DecodeHighlightingModel::defaults_)
HL_DEFAULT = [("MyCall", True, None, "#ff6666"), ("Continent", True, None, "#ff0063"), ("ContinentBand", True, None, "#ff99c2"),
              ("CQZone", True, None, "#ffbf00"), ("CQZoneBand", True, None, "#ffe499"), ("ITUZone", False, None, "#a6ff00"),
              ("ITUZoneBand", False, None, "#ddff99"), ("DXCC", True, None, "#ff00ff"), ("DXCCBand", True, None, "#ffaaff"),
              ("Grid", False, None, "#ff8000"), ("GridBand", False, None, "#ffcc99"), ("Call", False, None, "#00ffff"),
              ("CallBand", False, None, "#99ffff"), ("LotW", False, "#990000", None), ("CQ", True, None, "#66ff66"), ("Tx", True, None, "#ffff00")]


def band_of(hz):
    for lo, hi, n in BANDS:
        if lo <= hz <= hi:
            return n
    return "OOB"


def log(text):
    zeile = time.strftime("%Y-%m-%d %H:%M:%S ") + text
    try:
        print(zeile, flush=True)
    except Exception:
        pass
    try:
        os.makedirs(APPDATA, exist_ok=True)
        with open(LOG_DATEI, "a", encoding="utf-8") as f:
            f.write(zeile + "\n")
    except OSError:
        pass


# ---------------------------------------------------------------------------
# Einstellungen: beim ersten Start aus WS.ini (oder WSJT-X.ini) übernehmen
# ---------------------------------------------------------------------------
def ini_entschluesseln(v):
    v = v.strip()
    if v.startswith(("@ByteArray", "@Rect", "@Size", "@Point")):
        return None
    if len(v) >= 2 and v[0] == '"' and v[-1] == '"':
        v = v[1:-1]
    t = re.sub(r"\\x([0-9a-fA-F]+)", lambda m: chr(int(m.group(1), 16)) if int(m.group(1), 16) < 0x110000 else "", v)
    for e, c in (("\\0", "\0"), ("\\a", "\a"), ("\\b", "\b"), ("\\t", "\t"), ("\\n", "\n"), ("\\v", "\v"), ("\\f", "\f"), ("\\r", "\r")):
        t = t.replace(e, c)
    t = t.replace("\\\\", "\\").replace('\\"', '"')
    if t.startswith("@Variant("):
        namen = re.findall(r"[A-Za-z_][A-Za-z0-9_]*", t[9:])
        return namen[-1] if namen else ""
    return t


def ini_sektion(text, name):
    mt = re.search(r"^\[" + re.escape(name) + r"\]\s*$(.*?)(?=^\[|\Z)", text, re.M | re.S)
    out = {}
    if not mt:
        return out
    for zeile in mt.group(1).splitlines():
        if "=" not in zeile or zeile.startswith(";"):
            continue
        k, v = zeile.split("=", 1)
        k = k.strip()
        if "\\" in k or "/" in k:
            continue
        if k == "DecodeHighlighting_v2":
            out[k] = v.strip().strip('"')
            continue
        w = ini_entschluesseln(v)
        if w is not None:
            out[k] = w
    return out


def fremde_ini():
    basis = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/.local/share")
    for ordner, name in (("WS", "WS.ini"), ("WSJT-X", "WSJT-X.ini")):
        p = os.path.join(basis, ordner, name)
        if os.path.isfile(p):
            return p
    return None


class Einstellungen:
    def __init__(self):
        self.d = {"Configuration": {}, "DXMonitor": {}}
        try:
            with open(CFG_DATEI, encoding="utf-8") as f:
                self.d.update(json.load(f))
        except (OSError, ValueError):
            pass
        if not self.d["Configuration"]:
            self.importieren()

    def importieren(self):
        p = fremde_ini()
        if not p:
            return
        t = open(p, encoding="utf-8", errors="replace").read()
        self.d["Configuration"] = ini_sektion(t, "Configuration")
        mt = re.search(r"^CurrentName=(.*)$", t, re.M)
        self.d["DXMonitor"].setdefault("Konfiguration", mt.group(1).strip() if mt else "Default")
        for sek, keys in (("Common", ("RxFreq", "TxFreq", "DialFreq", "NDepth", "HoldTxFreq")),
                          ("MainWindow", ("DXcall", "DXgrid", "RespondCQ", "TxFirst")),
                          ("WideGraph", ("BinsPerPixel", "StartFreq", "PlotZero", "PlotGain", "WaterfallAvg", "PlotWidth", "Flatten", "Bars", "Freq"))):
            mw = ini_sektion(t, sek)
            for k in keys:
                if k in mw:
                    self.d["DXMonitor"].setdefault(("Wf" + k) if sek == "WideGraph" else k, mw[k])
        self.d["DXMonitor"]["Importiert"] = p
        self.speichern()
        log("Einstellungen übernommen aus " + p)

    def speichern(self):
        try:
            os.makedirs(APPDATA, exist_ok=True)
            with open(CFG_DATEI + ".neu", "w", encoding="utf-8") as f:
                json.dump(self.d, f, ensure_ascii=False, indent=1)
            os.replace(CFG_DATEI + ".neu", CFG_DATEI)
        except OSError as e:
            log("Einstellungen konnten nicht gespeichert werden: %s" % e)

    @property
    def c(self):
        return self.d["Configuration"]

    @property
    def m(self):
        return self.d["DXMonitor"]


# ---------------------------------------------------------------------------
# Brücke vom Empfangs-Thread in den Qt-Thread
# ---------------------------------------------------------------------------
class Melder(QObject):
    ereignis = pyqtSignal(str, object)

    def __call__(self, art, d):
        self.ereignis.emit(art, d)


# ---------------------------------------------------------------------------
# Hauptfenster
# ---------------------------------------------------------------------------
from dxm_qso import SendeSteuerung
from dxm_frei import FreiSteuerung
from dxm_js8chat import Js8Steuerung
import dxm_modi


FOX_PRUEFZAHL = re.compile(r"^([A-Z0-9]{2,6})\.([0-9]{6})$")    # Prüfzahl einer herkömmlichen Fox, wie in WSJT-X

class MainWindow(QMainWindow, SendeSteuerung, Js8Steuerung, FreiSteuerung, RufzeichenSteuerung):
    fehlerHinweis = pyqtSignal()             # ein unerwarteter Fehler steht im Protokoll (auch aus einem Hintergrund-Ablauf)

    def __init__(self):
        super().__init__()
        uic.loadUi(os.path.join(HIER, "ui", "mainwindow.ui"), self)
        self.E = Einstellungen()
        import dxm_farben
        dxm_farben.setzen(self.E.m.get("DunkelStil", "icom"))     # Farbschema für den dunklen Stil
        self.lang = self.E.m.get("Sprache", "de")
        import dxm_dateien                      # neuere cty.dat: heruntergeladene (Einstellungen → Dateien) oder mitgelieferte
        self.cty_pfad = dxm_dateien.cty_pfad()
        self.cty = dxm_cty.Cty(self.cty_pfad, os.path.join(HIER, "meta.json"))
        self.logbook = dxm_log.LogBook(self.cty)
        self.alert_types = set()
        self.cq_only = False
        self.hl = self._highlight_laden()
        self.flag_cache = {}
        self.mode = "FT8"
        self.TRperiod = 15
        self.dial = int(self.E.m.get("DialFreq") or 28074000)
        if band_of(self.dial) == "OOB":
            self.dial = 28074000
        self.rx_freq = int(self.E.m.get("RxFreq") or 1500)
        self.tx_freq = int(self.E.m.get("TxFreq") or 1500)
        self.monitoring = True
        self.last_period = None
        self.ndecodes = 0
        self.decodes_this_period = 0
        self.empfang = None
        self.psk = None
        self.wide = None
        self.karte = None
        self.pegel = -99.0

        self._oberflaeche()
        self._statuszeile()
        self._modus_ft8()
        self._regler()
        self._verbinden()
        self._wasserfall_einrichten()
        self._extras_improved()
        self._senden_einrichten()
        self._band_verbinden()
        self._modi_einrichten()
        try:
            from dxm_hopping import BandHopping         # Band-Hopping wie WS (Menü Werkzeuge)
            self.hopping = BandHopping(self, self.band_hopping_label)
        except Exception as e:
            log("Band-Hopping nicht verfügbar: %s" % e)
        try:
            from dxm_jagd import Jagd                   # Warteliste und Wait & Pounce (Menü Werkzeuge)
            self.jagd = Jagd(self, self.jagd_label)
        except Exception as e:
            self.jagd = None
            log("Warteliste / Wait & Pounce nicht verfügbar: %s" % e)
        try:
            import dxm_cloudlog                          # Cloudlog / Wavelog (Datei → Log-Upload)
            self.cloudlog = dxm_cloudlog.Cloudlog(self.E, log)
            self.cloudlog.meldung.connect(lambda t: self.status(t, 10000))
        except Exception as e:
            self.cloudlog = None
            log("Cloudlog nicht verfügbar: %s" % e)
        self.udp = None
        try:
            import dxm_udp                               # UDP-Schnittstelle wie WSJT-X (GridTracker, JTAlert …)
            self.udp = dxm_udp.UdpSchnittstelle(self, log)
            self.decodedTextBrowser.erased.connect(lambda: self.udp.clear(0))
            self.decodedTextBrowser2.erased.connect(lambda: self.udp.clear(1))
        except Exception as e:
            log("UDP-Schnittstelle nicht verfügbar: %s" % e)
        for k in ("txb4", "txrb4"):
            b = getattr(self, k, None)
            if b is not None and hasattr(b, "doubleClicked"):
                b.doubleClicked.connect(self._rr73_umschalten)
                b.setToolTip("Doppelklick: zwischen RRR und RR73 wechseln")
        self.zeit = dxm_zeit.ZeitAbgleich(self, log)          # Uhrzeit-Abgleich (Einstellungen → DX Expedition)
        self._archiv_uhr = QTimer(self)
        self._archiv_uhr.timeout.connect(self.archiv_speichern)
        self._archiv_uhr.start(60 * 1000)                    # jede Minute sichern (auch bei Absturz fast nichts weg)
        dxm_cty.call3_vorladen()                              # CALL3.TXT für die Prüfung auf Falschdekodierungen
        self._cq_uhr = QTimer(self)                           # „nur CQ“: abgelaufene CQ auch ohne eigenen Decoder entfernen
        self._cq_uhr.timeout.connect(lambda: time.time() - getattr(self, "_cq_neu_t", 0) > 20 and self._cq_aufraeumen())
        self._cq_uhr.start(15 * 1000)
        QTimer.singleShot(0, self.archiv_laden)
        import dxm_sprache
        self.sprecher = dxm_sprache.Sprecher(log)
        self.sprache_einstellen()
        self._log_laden()
        self._qrz_starten()
        self.setze_dial(self.dial, still=True)
        self.TxFreqSpinBox.setValue(self.tx_freq)
        self.RxFreqSpinBox.setValue(self.rx_freq)
        self._dx_changed()
        self.genStdMsgs()
        self._naechste(6)               # beim Start: Nächste = Tx6 (CQ), auch wenn noch ein DX Call von voriger Sitzung dasteht
        self.uhr = QTimer(self)
        self.uhr.timeout.connect(self._takt)
        self.uhr.start(200)
        QTimer.singleShot(300, self._empfang_starten)

    # ---------- Einstellungen lesen ----------
    def cfg(self, k, d=""):
        return self.E.c.get(k, d)

    def cfg_bool(self, k, d=False):
        v = self.E.c.get(k)
        return d if v is None else str(v).lower() == "true"

    def cfg_int(self, k, d=0):
        try:
            return int(float(self.E.c.get(k, d)))
        except (TypeError, ValueError):
            return d

    @property
    def my_grid(self):
        return (self.cfg("MyGrid") or "").strip()

    # ---------- Farben ----------
    def _highlight_laden(self):
        items = []
        raw = self.cfg("DecodeHighlighting_v2")
        if raw:
            try:
                import base64
                from PyQt5.QtCore import QByteArray, QDataStream, QIODevice
                from PyQt5.QtGui import QBrush
                ba = QByteArray(base64.b64decode(raw))       # Referenz halten, sonst stürzt QDataStream ab
                s = QDataStream(ba, QIODevice.ReadOnly)
                for _ in range(s.readInt32()):
                    name = s.readBytes().decode("latin-1").rstrip("\0")
                    en = s.readBool()
                    fg, bg = QBrush(), QBrush()
                    s >> fg
                    s >> bg
                    items.append((name, en, fg.color() if fg.style() != Qt.NoBrush else None, bg.color() if bg.style() != Qt.NoBrush else None))
            except Exception as e:
                log("Farben aus WS.ini nicht lesbar: %s" % e)
                items = []
        if not items:
            items = [(n, en, QColor(f) if f else None, QColor(b) if b else None) for n, en, f, b in HL_DEFAULT]
        return items

    def highlight(self, types):
        """Wie set_colours() in WSJT-X: rückwärts durch die Liste, die vorderste passende Farbe gewinnt."""
        top, bg, fg = "CQ", None, None
        for name, en, f, b in reversed(self.hl):
            if en and name in types:
                if b is not None:
                    bg = b
                if f is not None:
                    fg = f
                top = name
        return top, bg, fg

    # ---------- Fahnen, Entfernung ----------
    flag_bilder = {}

    def flag_bild(self, code):
        """Fahnenbild zu einem Code – auch nach „Löschen“ (das wirft die Bilder aus dem Textfeld)."""
        img = self.flag_bilder.get(code)
        if img is None:
            img = QImage()
            data = dxm_cty.flag_bytes(code)
            if data:
                img.loadFromData(data, "PNG")
            self.flag_bilder[code] = img
        return img

    def flag_resource(self, call):
        lk = self.cty.lookup(call)
        if not lk:
            return None
        code = self.cty.flag(lk["e"])
        if not code:
            return None
        url = "flag:" + code
        if code not in self.flag_cache:
            img = QImage()
            data = dxm_cty.flag_bytes(code)
            if data:
                img.loadFromData(data, "PNG")
            if img.isNull():
                self.flag_cache[code] = None
                return None
            self.flag_bilder[code] = img
            for b in (self.decodedTextBrowser, self.decodedTextBrowser2):
                b.document().addResource(QTextDocument.ImageResource, QUrl(url), img)
            self.flag_cache[code] = url
        return self.flag_cache[code]

    def land_tooltip(self, call):
        """Text für die Fahne: Land (deutsch und englisch), Präfix, Kontinent, CQ- und ITU-Zone."""
        lk = self.cty.lookup(call)
        if not lk:
            return ""
        e = lk["e"]
        de, en = self.cty.name(e, "de"), e["name"]
        kont = {"EU": "Europa", "AF": "Afrika", "AS": "Asien", "NA": "Nordamerika", "SA": "Südamerika", "OC": "Ozeanien", "AN": "Antarktis"}.get(lk["cont"], lk["cont"])
        zeile1 = de if de == en or self.lang == "en" else "%s (%s)" % (de, en)
        return "%s\n%s · %s · CQ-Zone %d · ITU-Zone %d" % (zeile1, e["p"].replace("*", ""), kont, lk["cq"], lk["itu"])

    def distance_text(self, call, grid):
        if not grid or not (self.cfg_bool("showDistance") or self.cfg_bool("showAzimuth")):
            return ""
        a, b = dxm_cty.grid_to_ll(self.my_grid), dxm_cty.grid_to_ll(grid)
        if not a or not b:
            return ""
        km, az = dxm_cty.dist_az(a, b)
        t = []
        if self.cfg_bool("showDistance"):
            t.append("%d mi" % round(km / 1.609344) if self.cfg_bool("Miles") else "%d km" % round(km))
        if self.cfg_bool("showAzimuth"):
            t.append("%d°" % round(az))
        return " ".join(t)

    def text_schrift(self):
        """Schrift der Fenster Bandaktivität und Rx-Frequenz (Einstellungen → Allgemein → Schriftart für
        dekodierten Text), sonst Courier 10 wie WSJT-X."""
        f = QFont()
        if self.cfg("DecodedTextFont") and f.fromString(self.cfg("DecodedTextFont")):
            return f
        return QFont("Courier", 10)

    def text_schrift_setzen(self):
        """Textschrift für beide Fenster setzen – beim Start und nach OK in den Einstellungen. Die Spaltenköpfe
        bekommen dieselbe Schrift (wie WSJT-X), damit UTC, dB, DT und Freq genau über ihren Spalten stehen."""
        f = self.text_schrift()
        for b in (self.decodedTextBrowser, self.decodedTextBrowser2):
            b.setContentFont(f)
            b.viewport().update()
        for lab in (self.lh_decodes_headings_label, self.rh_decodes_headings_label):
            lab.setFont(f)
            lab.update()

    # ---------- Oberfläche ----------
    def _oberflaeche(self):
        self.setWindowTitle("DX Expedition  v%s   by DN9REH   (%s)" % (VERSION, STAND))
        log("Start: DX Expedition v%s (%s) · Prozess %d" % (VERSION, STAND, os.getpid()))
        ico = os.path.join(HIER, "dxmonitor.ico")
        if os.path.isfile(ico):
            self.setWindowIcon(QIcon(ico))
        for b in (self.decodedTextBrowser, self.decodedTextBrowser2):
            b.app = self
            b.selectCallsign.connect(lambda mods, w=b: self.doubleClickOnCall(w, mods))
        self.text_schrift_setzen()
        # Reiter: Bandaktivität / Rx-Frequenz und Karte (einzige Ergänzung zu WSJT-X)
        split = self.decodes_splitter
        lay = QMainWindow.centralWidget(self).layout()
        idx = lay.indexOf(split)
        self.mainTabs = QTabWidget(QMainWindow.centralWidget(self))
        self.mainTabs.setDocumentMode(True)
        lay.insertWidget(idx, self.mainTabs, lay.stretch(idx))
        self.mainTabs.addTab(split, self.tr("Band Activity") + " / " + self.tr("Rx Frequency"))
        from dxm_karte import Karte
        self.karte = Karte(self)
        self.mainTabs.addTab(self.karte, "Karte")
        from dxm_beam import BeamReiter      # Azimutalkarte mit Beam-Richtung (gleich nach der Karte)
        self.beam = BeamReiter(self)
        self.mainTabs.addTab(self.beam, "Beam")
        from dxm_alarm import AlarmReiter
        self.alarm = AlarmReiter(self)
        from PyQt5.QtWidgets import QScrollArea, QFrame as _QF
        rolle = QScrollArea()                       # mit Rollbalken: der Reiter darf nicht die Fensterhöhe erzwingen
        rolle.setWidgetResizable(True)
        rolle.setFrameShape(_QF.NoFrame)
        self.alarm.setMinimumHeight(520)
        rolle.setWidget(self.alarm)
        self.mainTabs.addTab(rolle, "Gesucht && Alarm")
        from dxm_dxkalender import DXKalender          # DX-Kalender (NG3K, IZ5CML): Liste „DX-Expeditionen“ aktuell halten
        self.dxkalender = DXKalender(self)

        self.alarm.kalender_status()
        # Info-Fenster für Bandaktivität / Rx-Frequenz (Maus 2 Sekunden auf einer Zeile)
        from dxm_popup import StationPopup
        self.zeilenPopup = StationPopup(self.karte, self)
        self.zeilenPopup.andere = [self.karte.popup]
        self.karte.popup.andere = [self.zeilenPopup]
        from dxm_stationen import Stationen
        self.stationen = Stationen(self)
        self.mainTabs.addTab(self.stationen, "Stationen")
        from dxm_spots import SpotsReiter            # DX-Cluster, POTA, SOTA, Sonne und Bandbedingungen
        self.spots = SpotsReiter(self)
        self.mainTabs.addTab(self.spots, "Spots")
        from dxm_contestkalender import ContestReiter  # Contest-Kalender aus ICS-Dateien und ICS-Adressen
        self.contests = ContestReiter(self)
        self.mainTabs.addTab(self.contests, "Contests")
        from dxm_logbuch import Logbuch
        self.logbuch = Logbuch(self)
        self.mainTabs.addTab(self.logbuch, "Logbuch")
        from dxm_statistik import Statistik        # was gehört und was gearbeitet wurde
        self.statistik = Statistik(self, os.path.join(APPDATA, "Gehoert"), log)
        self.mainTabs.addTab(self.statistik, "Statistik")
        from dxm_qrzlogbuch import QrzReiter       # öffentliches QRZ.com-Logbuch eines Rufzeichens
        self.qrzlog = QrzReiter(self)
        self.mainTabs.addTab(self.qrzlog, "QRZ")
        self.mainTabs.currentChanged.connect(lambda i: self.karte.aktualisieren() if i == 1 else None)
        self.mainTabs.currentChanged.connect(lambda i: self.smeter_zeigen() if hasattr(self, "smeter_zeigen") else None)
        self._karte_fenster = None
        if self.E.m.get("KarteFenster"):
            QTimer.singleShot(500, lambda: self.karte.gross.setChecked(True))
        # Sprache (wie WS 3.2.1)
        mb = QMainWindow.menuBar(self)
        sprache = QMenu("Sprache", self)
        g = QActionGroup(self)
        for code, text in (("de", "Deutsch"), ("en", "English")):
            a = QAction(text, self, checkable=True)
            a.setChecked(self.lang == code)
            a.triggered.connect(lambda _=False, c=code: self.sprache(c))
            g.addAction(a)
            sprache.addAction(a)
        mb.insertMenu(self.menuHelp.menuAction(), sprache)
        # Konfigurationen
        self.menuConfig.clear()
        name = self.E.m.get("Konfiguration", "Default")
        a = QAction(name, self, checkable=True, checked=True)
        self.menuConfig.addAction(a)
        self.menuConfig.addSeparator()
        r = QAction("Umbenennen …", self)
        r.triggered.connect(self.konfig_umbenennen)
        self.menuConfig.addAction(r)

    def _statuszeile(self):
        sb = QMainWindow.statusBar(self)
        def lab(minw):
            l = QLabel()
            l.setAlignment(Qt.AlignHCenter)
            l.setMinimumSize(minw, 18)
            l.setFrameStyle(QFrame.Panel | QFrame.Sunken)
            return l
        self.tx_status_label = lab(100)
        self.tx_status_label.setStyleSheet("QLabel{color: #000000; background-color: #00ff00}")
        sb.addWidget(self.tx_status_label)
        self.config_label = lab(80)
        sb.addWidget(self.config_label)
        self.mode_label = lab(80)
        sb.addWidget(self.mode_label)
        self.ndecodes_label = lab(30)
        sb.addWidget(self.ndecodes_label)
        self.last_tx_label = lab(150)
        sb.addWidget(self.last_tx_label)
        # Mitlesen: wie viele Stationen je Betriebsart in den letzten zwei Minuten auf diesem Band zu hören waren
        self.modi_label = lab(0)
        self.modi_label.setToolTip("Stationen je Betriebsart in den letzten zwei Minuten auf diesem Band.\n"
                                   "Welche Betriebsarten mitgelesen werden: Menü Modus.")
        self.modi_label.hide()
        sb.addWidget(self.modi_label)
        # Uhrzeit-Kontrolle: mittlere DT der letzten 2 Minuten (fehlt in WSJT-X)
        self.dt_label = lab(170)
        self.dt_label.setToolTip("Mittlere Zeitabweichung (DT) der sicher dekodierten Stationen der letzten 2 Minuten.\n"
                                 "Ab ±0,5 s orange, ab ±1,0 s rot.\n"
                                 "Klick: Uhr jetzt mit dem Zeitserver (PTB) abgleichen und im Programm ausgleichen.")
        self.dt_label.setCursor(Qt.PointingHandCursor)
        self.dt_label.mousePressEvent = lambda e: self._dt_klick()
        self.dt_label.hide()
        self.dt_werte = []
        sb.addWidget(self.dt_label)
        # SWR vom Funkgerät (CAT): live beim Senden, danach der Wert der letzten Aussendung
        self.swr_label = lab(80)
        self.swr_label.setText(" SWR – ")
        self.swr_label.setToolTip(self.SWR_TIPP)
        sb.addWidget(self.swr_label)
        # Sonnendaten (N0NBH) kurz: SFI und K-Index, Tooltip mit den Bandbedingungen, Klick öffnet „Spots“
        class _Klick(QLabel):
            def mousePressEvent(s2, e):
                if getattr(self, "spots", None) is not None:
                    self.mainTabs.setCurrentWidget(self.spots)
        self.sonne_label = _Klick()
        self.sonne_label.setFrameStyle(self.swr_label.frameStyle())
        self.sonne_label.setText(" SFI – ")
        self.sonne_label.setToolTip("Sonnendaten (N0NBH) – werden geladen. Klick: Reiter „Spots“")
        self.sonne_label.setCursor(Qt.PointingHandCursor)
        sb.addWidget(self.sonne_label)
        self.band_hopping_label = lab(80)
        sb.addPermanentWidget(self.band_hopping_label)        # Band-Hopping (dxm_hopping), sonst versteckt
        self.band_hopping_label.hide()
        self.jagd_label = lab(80)
        sb.addPermanentWidget(self.jagd_label)                # Warteliste / Wait & Pounce (dxm_jagd), sonst versteckt
        self.jagd_label.hide()
        from PyQt5.QtWidgets import QPushButton
        self.qrzKnopf = QPushButton()          # QRZ-Upload, wird in _qrz_starten eingerichtet
        sb.addPermanentWidget(self.qrzKnopf)
        self.progressBar = QProgressBar()
        self.progressBar.setMinimumSize(150, 18)
        self.progressBar.setFormat("%v/%m")
        self.progressBar.setMaximum(15)
        sb.addPermanentWidget(self.progressBar)
        self.watchdog_label = lab(0)
        sb.addPermanentWidget(self.watchdog_label)
        self.config_label.setText(self.E.m.get("Konfiguration", ""))
        self.config_label.setVisible(self.E.m.get("Konfiguration", "Default") != "Default")
        wd = self.cfg_int("TxWatchdog", 6)
        self.watchdog_label.setText(" WD:%dm " % wd if wd else "")

    def _knopf_1500(self):
        """Knopf „1500“ zwischen ▲ und ▼: setzt Tx und Rx zurück auf 1500 Hz."""
        from PyQt5.QtWidgets import QLayout
        def suche(lay):
            for i in range(lay.count()):
                it = lay.itemAt(i)
                if it.widget() is self.pbT2R:
                    return lay
                if it.layout():
                    r = suche(it.layout())
                    if r:
                        return r
            return None
        eltern = self.pbT2R.parentWidget()
        lay = suche(eltern.layout()) if eltern and eltern.layout() else None
        self.pb1500 = QPushButton("1500", eltern)
        self.pb1500.setToolTip("Tx und Rx auf 1500 Hz zurücksetzen")
        self.pb1500.setSizePolicy(self.pbT2R.sizePolicy())
        self.pb1500.setMinimumHeight(self.pbT2R.minimumHeight())
        self.pb1500.clicked.connect(self._auf_1500)
        if lay is not None:
            i = lay.indexOf(self.pbT2R)
            j = lay.indexOf(self.pbR2T)
            lay.insertWidget(max(i, j) if min(i, j) >= 0 else i + 1, self.pb1500)
        else:
            self.pb1500.hide()

    def _auf_1500(self):
        self.TxFreqSpinBox.setValue(1500)
        self.RxFreqSpinBox.setValue(1500)

    def _modus_ft8(self):
        """MainWindow::on_actionFT8_triggered() und displayWidgets() aus WSJT-X."""
        mask = "11101000010011100001000010011000100000"
        w = {0: ["txFirstCheckBox"], 1: ["TxFreqSpinBox"], 2: ["RxFreqSpinBox"], 3: ["sbFtol"], 4: ["rptSpinBox"], 5: ["sbTR"],
             6: ["sbCQTxFreq", "cbCQTx"], 7: ["cbShMsgs"], 8: ["cbFast9"], 9: ["cbAutoSeq"], 10: ["cbTx6"], 12: ["pbR2T"], 13: ["pbT2R"],
             14: ["cbHoldTxFreq"], 15: ["sbSubmode"], 16: ["syncSpinBox"], 17: ["WSPR_controls_widget"], 18: ["ClrAvgButton"],
             23: ["cbSWL"], 27: ["respondComboBox"], 29: ["measure_check_box"], 30: ["labDXped"], 31: ["cbRxAll"], 32: ["cbCQonly"],
             33: ["sbTR_FST4W"], 35: ["sbF_High"], 37: ["sbMaxDrift"]}
        for i, names in w.items():
            for n in names:
                o = getattr(self, n, None)
                if o is not None:
                    o.setVisible(mask[i] == "1")
        self.opt_controls_stack.setCurrentIndex(1 if mask[34] == "1" else 0)
        if hasattr(self, "sbF_Low"):
            self.sbF_Low.setVisible(mask[34] == "1")
        for n in ("pbBestSP", "sbEchoAvg", "sbSerialNumber", "sbNB", "echoButton", "pb15A", "pb15C", "pb30B", "pb60C", "pb60D", "pb60E"):
            o = getattr(self, n, None)
            if o is not None:
                o.setVisible(False)
        for n in VHF_BTN:
            getattr(self, n).setVisible(False)
        self._band_knoepfe_zeigen()
        for a in ("actionInclude_averaging", "actionInclude_correlation", "actionEnable_AP_JT65", "actionAuto_Clear_Avg"):
            o = getattr(self, a, None)
            if o is not None:
                o.setVisible(False)
        self.lh_decodes_title_label.setText(self.tr("Band Activity"))
        self.lh_decodes_headings_label.setText("  UTC     dB   DT Freq Mod " + self.tr("Message"))
        self.rh_decodes_title_label.setText(self.tr("Rx Frequency"))
        self.rh_decodes_headings_label.setText("  UTC     dB   DT Freq Mod " + self.tr("Message"))
        self.mode_label.setText("FT8")
        self.mode_label.setStyleSheet("QLabel{color: #000000; background-color: #ff6699}")
        self.actionFT8.setChecked(True)
        self.cbAutoSeq.setChecked(True)
        self.cbCQonly.setText("nur CQ")
        self.respondComboBox.clear()
        self.respondComboBox.addItems(["keine", "erster Anrufer", "größte Entfernung", "stärkstes Signal", "schwächstes Signal"])
        self.respondComboBox.setCurrentIndex(int(self.E.m.get("RespondCQ") or 0))
        self.respondComboBox.currentIndexChanged.connect(lambda i: self.E.m.__setitem__("RespondCQ", str(i)))
        self.label.setText("Pwr")
        self.DX_Call_Button.setStyleSheet("QPushButton {background-color: #ffff00; color: #000000; border: 1px solid #adadad; padding: 3px;}")
        self.label_4.setStyleSheet("QLabel {background-color: #b0c4de; color: #1e3a6e; padding: 3px;}")
        self.label_4.setAlignment(Qt.AlignCenter)
        self.readFreq.setText("")
        self.cbHoldTxFreq.setChecked(str(self.E.m.get("HoldTxFreq", "true")).lower() == "true")
        self.cbHoldTxFreq.toggled.connect(lambda b: self.E.m.__setitem__("HoldTxFreq", "true" if b else "false"))
        self.dxCallEntry.setText(self.E.m.get("DXcall", ""))
        self.dxGridEntry.setText(self.E.m.get("DXgrid", ""))
        # FT2-Knopf wie WS 3.2.1
        self.ft2Button = QPushButton("FT2", self.ft4Button.parentWidget())
        self.ft2Button.setToolTip("Betriebsart FT2 (3,75 s) – Decoder aus WS / WSJT-X Improved 3.1")
        # LQ8 und JS8: eigene Decoder und Sender (decoder/dxm_lq.exe, decoder/dxm_js8.exe)
        self.lq8Button = QPushButton("LQ8", self.ft4Button.parentWidget())
        self.lq8Button.setToolTip("Betriebsart LQ8 (15 s, QSO in vier Schritten) – lq8.org")
        self.js8Button = QPushButton("JS8", self.ft4Button.parentWidget())
        self.js8Button.setToolTip("Betriebsart JS8 (freier Text wie in JS8Call)")
        from PyQt5.QtWidgets import QLayout
        for pl in self.findChildren(QLayout):
            i = pl.indexOf(self.ft4Button)
            if i >= 0 and hasattr(pl, "insertWidget"):
                pl.insertWidget(i + 1, self.ft2Button)
                pl.insertWidget(i + 2, self.lq8Button)
                pl.insertWidget(i + 3, self.js8Button)
                break
        self._modus_knoepfe2()
        self.ft8Button.setStyleSheet("QPushButton {background-color: #00ff00; color: #000000; border: 1px solid #32414B; border-radius: 5px; padding: 3px; outline: none;}")
        # Farben der Knöpfe wie in WS 3.2.1
        knopf = "QPushButton:checked {color: #000000; background-color: %s; border-style: outset; border-width: 1px; border-radius: 5px; border-color: black; min-width: 5em; padding: 3px;}"
        self.monitorButton.setStyleSheet(knopf % "#ffff00")
        self.autoButton.setStyleSheet(knopf % "#ffff00")
        self.DecodeButton.setStyleSheet(knopf % "cyan")
        dc = {"QuickDecode": 1, "MediumDecode": 2, "DeepestDecode": 3}
        depth = int(self.E.m.get("NDepth") or 3) & 3 or 3
        grp = QActionGroup(self)
        for a, v in dc.items():
            act = getattr(self, "action" + a)
            grp.addAction(act)
            act.setCheckable(True)
            act.setChecked(v == depth)
            act.triggered.connect(lambda _=False, v=v: self.decodiertiefe(v))

    def _verbinden(self):
        self._frei_knopf()
        self.actionExit.triggered.connect(self.close)
        self.actionSettings.triggered.connect(self.einstellungen)
        self.actionLandNeben = QAction("Land neben dem Rufzeichen", self, checkable=True)
        self.actionLandNeben.setChecked(bool(self.E.m.get("LandNebenCall", True)))
        self.actionLandNeben.setToolTip("Fahne, Rufzeichen und [Land] direkt nebeneinander, z. B. DN9REH [Germany]")
        self.actionLandNeben.toggled.connect(lambda an: (self.E.m.__setitem__("LandNebenCall", an), self.E.speichern()))
        ap = getattr(self, "actionEnable_AP_FT8", None)
        if ap is not None:                        # Dekodieren → Enable AP (FT8), wie WSJT-X
            ap.setCheckable(True)
            ap.setChecked(bool(self.E.m.get("FT8AP", True)))
            ap.setToolTip("A-priori-Dekodierung (FT8) wie WSJT-X: nutzt dein Rufzeichen, das DX-Rufzeichen und den\n"
                          "QSO-Stand, um sehr schwache Antworten zu dekodieren (in der Bandaktivität „a1“…„a6“).\n"
                          "Aus: wie die Vorgabe in WSJT-X – weniger schwache Decodes, keine Phantom-Anrufer.")
            ap.toggled.connect(self.ap_umschalten)
        self._mtd_menue()
        self._sfox_menue()
        self._filter_menue()
        self.actionFahneSpalte = QAction("Fahnen in einer Reihe", self, checkable=True)
        self.actionFahneSpalte.setChecked(bool(self.E.m.get("FahneSpalte", True)))
        self.actionFahneSpalte.setToolTip("Fahnen untereinander vor der Nachricht statt vor dem Rufzeichen (gilt für neue Zeilen)")
        self.actionFahneSpalte.toggled.connect(lambda an: (self.E.m.__setitem__("FahneSpalte", an), self.E.speichern()))
        self.actionSpaltenLinien = QAction("Spaltenlinien und Spaltennamen", self, checkable=True)
        self.actionSpaltenLinien.setChecked(bool(self.E.m.get("SpaltenLinien", True)))
        self.actionSpaltenLinien.setToolTip("Bandaktivität und Rx-Frequenz: senkrechte Linien zwischen UTC, dB, DT, Freq,\n"
                                            "Nachricht und Entfernung, die Spaltennamen im Balken darüber")
        self.actionSpaltenLinien.toggled.connect(self.spalten_linien_umschalten)
        self.decodedTextBrowser.kopf_setzen(self.lh_decodes_headings_label)
        self.decodedTextBrowser2.kopf_setzen(self.rh_decodes_headings_label)
        self.actionNeuesteOben = QAction("Neueste Meldungen oben (Bandaktivität)", self, checkable=True)
        self.actionNeuesteOben.setToolTip("Jede neue Periode erscheint ganz oben, Älteres rutscht nach unten.\n"
                                          "Aus: wie WSJT-X, Neues kommt unten dazu.")
        self.actionNeuesteOben.setChecked(bool(self.E.m.get("NeuesteOben", True)))
        self.decodedTextBrowser.neueste_oben(self.actionNeuesteOben.isChecked())
        self.actionNeuesteOben.toggled.connect(self.neueste_oben_umschalten)
        self.decodedTextBrowser.erased.connect(lambda: setattr(self, "_geloescht_ts", time.time() * 1000))
        self.menuView.addSeparator()
        self.menuView.addAction(self.actionNeuesteOben)
        self._cq_effekt_menue()
        self.menuView.addAction(self.actionLandNeben)
        self.menuView.addAction(self.actionFahneSpalte)
        self.menuView.addAction(self.actionSpaltenLinien)
        self.actionQrz = QAction("QRZ.com-Logbuch …", self)
        self.actionQrz.triggered.connect(self.qrz_dialog)
        self.menuFile.insertAction(self.actionSettings, self.actionQrz)
        self.actionSettings.setShortcut("F2")
        # Ansicht → Wasserfall: ein Haken zum Ein- und Ausschalten (Haken = Wasserfall offen)
        self.actionWide_Waterfall.setCheckable(True)
        self.actionWide_Waterfall.setToolTip("Wasserfall ein- oder ausschalten (Haken = an).")
        self.actionWide_Waterfall.triggered.connect(self._wasserfall_menue)
        self.menuView.aboutToShow.connect(self._wasserfall_haken)
        # Werkzeuge → Referenzspektrum messen / löschen (für „Ref.-Spek.“ im Wasserfall, wie WSJT-X)
        for name, tun in (("actionMeasure_reference_spectrum", "ref_messen"), ("actionErase_reference_spectrum", "ref_loeschen")):
            a = getattr(self, name, None)
            if a is not None:
                a.triggered.connect(lambda _=False, tun=tun: getattr(self.wide, tun)() if getattr(self, "wide", None) else None)
        self.actionUse_Dark_Style.setCheckable(True)
        self.actionUse_Dark_Style.setChecked(self.E.m.get("Dunkel", False))
        self.actionUse_Dark_Style.toggled.connect(self.dunkel)
        import dxm_farben
        from PyQt5.QtWidgets import QActionGroup
        schema_menue = self.menuView.addMenu("Farbschema")
        grp = QActionGroup(self)
        self._schema_aktionen = {}
        for k, n in dxm_farben.SCHEMATA:
            a = schema_menue.addAction(n)
            a.setCheckable(True)
            grp.addAction(a)
            a.triggered.connect(lambda _=False, k=k: self.farbschema(k))
            self._schema_aktionen[k] = a
        self._schema_menue_setzen()
        # Schalter oben rechts: Tag (Sonne) / Nacht (Mond)
        from PyQt5.QtWidgets import QHBoxLayout, QWidget
        ecke = QWidget()
        el = QHBoxLayout(ecke)
        el.setContentsMargins(0, 2, 8, 2)
        self.knopfStil = StilSchalter(bool(self.E.m.get("Dunkel", False)))
        self.knopfStil.umgeschaltet.connect(self.actionUse_Dark_Style.setChecked)
        # Uhr wie die WSJT-X-Anzeige: schwarz, Datum, deutsche Zeit gelb, UTC grün (Vorschlag C)
        self._rapport_auto_einbauen()
        # Spalte Tx/Rx/Rapport enger zusammen: kleiner Abstand, freier Platz nach unten
        from PyQt5.QtWidgets import QVBoxLayout as _VB
        _sp = self.findChild(_VB, "verticalLayout_14")
        if _sp is not None:
            _sp.setSpacing(4)
            _sp.addStretch(1)
        self.eckUhr = QLabel()
        self.eckUhr.setFont(QFont("Consolas", 11, QFont.Bold))
        self._eck_dunkel = None                  # Farben passend zu Hell/Dunkel, Hintergrund wie die Leiste
        self.eckUhr.setToolTip("Deutsche Zeit (MEZ/MESZ) und UTC")
        el.addWidget(self.ruf_feld_bauen())       # eigenes Rufzeichen: Amateurfunk oder CB, je nach Frequenz
        el.addSpacing(10)
        el.addWidget(self.eckUhr)
        el.addSpacing(10)
        el.addWidget(self.knopfStil)
        self._eck_uhr()
        self._eck_uhr_takt = QTimer(self)
        self._eck_uhr_takt.timeout.connect(self._eck_uhr)
        self._eck_uhr_takt.start(1000)
        QMainWindow.menuBar(self).setCornerWidget(ecke, Qt.TopRightCorner)
        self._ecke_stil(bool(self.E.m.get("Dunkel", False)))
        self.actionAbout.triggered.connect(self.ueber)
        # Update von GitHub: Hilfe → Nach Update suchen, beim Start einstellbar
        from dxm_update import Updater
        self.updater = Updater(self)
        a = QAction("Nach Update suchen …", self)
        a.triggered.connect(lambda: self.updater.pruefen(True))
        self.menuHelp.insertAction(self.actionAbout, a)
        a = QAction("Beim Start nach Updates suchen", self, checkable=True)
        a.setChecked(bool(self.E.m.get("UpdateBeimStart", True)))
        a.toggled.connect(lambda an: (self.E.m.__setitem__("UpdateBeimStart", an), self.E.speichern()))
        self.menuHelp.insertAction(self.actionAbout, a)
        self.menuHelp.insertSeparator(self.actionAbout)
        # Fehlerbericht: alles zum Finden eines Fehlers in einer ZIP-Datei (ohne Kennwörter und Schlüssel)
        self.actionFehlerbericht = QAction("Fehlerbericht erstellen …", self)
        self.actionFehlerbericht.triggered.connect(self.fehlerbericht)
        self.menuHelp.insertAction(self.actionAbout, self.actionFehlerbericht)
        self.menuHelp.insertSeparator(self.actionAbout)
        # Menüpunkte aus der Oberflächen-Datei, hinter denen nichts stand: anschließen oder ausblenden
        import dxm_menue
        dxm_menue.einrichten(self)
        self.fehlerHinweis.connect(self._fehler_hinweis)
        self.monitorButton.setCheckable(True)
        self.monitorButton.clicked.connect(self.on_monitor)
        self.stopButton.clicked.connect(self.on_stop)
        self.EraseButton.clicked.connect(self.on_erase)
        self.EraseButton.setContextMenuPolicy(Qt.CustomContextMenu)
        self.EraseButton.customContextMenuRequested.connect(lambda _: self.decodedTextBrowser2.erase() if self.cfg_bool("AlternateEraseButtonBehavior") else None)
        self.erase_ms = 0
        self.DecodeButton.setCheckable(True)
        self.genStdMsgsPushButton.clicked.connect(self.genStdMsgs)
        self.dxCallEntry.textChanged.connect(self._dx_changed)
        self.dxGridEntry.textChanged.connect(self._dx_changed)
        self.TxFreqSpinBox.valueChanged.connect(self._tx_changed)
        self.RxFreqSpinBox.valueChanged.connect(self._rx_changed)
        self.pbT2R.clicked.connect(lambda: self.RxFreqSpinBox.setValue(self.TxFreqSpinBox.value()))
        self.pbR2T.clicked.connect(lambda: self.TxFreqSpinBox.setValue(self.RxFreqSpinBox.value()))
        self._knopf_1500()
        self.lookupButton.clicked.connect(self.nachschlagen)
        self.ignoreButton.clicked.connect(self.ignorieren)
        self.cbMenus.toggled.connect(lambda b: QMainWindow.menuBar(self).setVisible(b))
        self.cbMenus.setChecked(True)
        for n, band in list(BAND_BTN.items()) + list(VHF_KNOPF.items()):
            getattr(self, n).clicked.connect(lambda _=False, b=band: self.setze_dial(self._band_frequenz(b)))
        import dxm_frequenzen
        if self.E.m.get("Arbeitsfrequenzen") and not self.E.m.get("FreqLQ8JS8"):
            # eigene Liste aus einer früheren Version: die Frequenzen für LQ8 und JS8 einmal nachtragen
            self.E.m["Arbeitsfrequenzen"] = dxm_frequenzen.ergaenzen(self.E.m["Arbeitsfrequenzen"], ("LQ8", "JS8"))
        self.E.m["FreqLQ8JS8"] = True
        # Betriebsarten ohne Zeittakt: jede wird einer eigenen Liste genau einmal nachgetragen – auch die, die eine
        # spätere Version neu bringt. Wer die Frequenzen einer Betriebsart danach löscht, bekommt sie nicht wieder.
        schon = self.E.m.get("FreqErgaenzt")
        if not isinstance(schon, list):
            schon = ["JTTY", "PSK31", "RTTY", "SSTV"] if self.E.m.get("FreqFrei") else []
        neu = [m for m in dxm_modi.FREI if m not in schon]
        if self.E.m.get("Arbeitsfrequenzen") and neu:
            self.E.m["Arbeitsfrequenzen"] = dxm_frequenzen.ergaenzen(self.E.m["Arbeitsfrequenzen"], neu)
        self.E.m["FreqErgaenzt"] = schon + neu
        self.E.m["FreqFrei"] = True
        dxm_frequenzen.setzen(self.E.m.get("Arbeitsfrequenzen"), self.cfg("Region", "ALL"))
        self._bandliste_fuellen()
        self.bandComboBox.activated.connect(self._bandliste_gewaehlt)
        self._band_knoepfe_menue()

    # ---------- Log ----------
    def _log_laden(self):
        imp = self.E.m.get("Importiert") or fremde_ini() or ""
        kandidaten = [self.cfg("MyLog")] if self.cfg("MyLog") else []
        if imp:
            kandidaten.append(os.path.join(os.path.dirname(imp), "wsjtx_log.adi"))
        self.log_pfad = next((p for p in kandidaten if p), "")
        for p in kandidaten:
            if p and os.path.isfile(p):
                self.log_pfad = p
                n = self.logbook.laden(p)
                log("Log gelesen: %s (%d QSOs)" % (p, n))
                break
        self._cw_log_dazu()

    def _cw_log_dazu(self):
        """Das Logbuch der CW-Konsole mitlesen (2 in 1): Ihre QSOs zählen hier als gearbeitet und stehen im Reiter
        Logbuch. Die Datei wird nur gelesen; hochgeladen werden diese QSOs von der CW-Konsole."""
        self.cw_qsos = []
        try:
            import dxm_cw_konsole
            if dxm_cw_konsole.vorhanden():
                self.cw_qsos = dxm_cw_konsole.log_lesen(ausser=getattr(self, "log_pfad", ""))
        except Exception as ex:
            log("Logbuch der CW-Konsole: %s" % ex)
        for r in self.cw_qsos:
            self.logbook.add(r.get("CALL", ""), r.get("GRIDSQUARE", ""), r.get("BAND", ""),
                             r.get("SUBMODE") or r.get("MODE", ""), wann=dxm_log.adif_zeit(r))
        if self.cw_qsos:
            log("Logbuch der CW-Konsole mitgelesen: %d QSOs" % len(self.cw_qsos))

    def cw_log_neu(self):
        """Zurück aus der CW-Konsole: ihr Logbuch neu lesen."""
        pfad = getattr(self, "log_pfad", "")
        self.logbook = dxm_log.LogBook(self.cty)
        self.logbook.laden(pfad)
        self._cw_log_dazu()
        lb = getattr(self, "logbuch", None)
        if lb is not None and lb.geladen:
            lb.laden()
        self._gearbeitet_neu_zeigen()

    def _qrz_starten(self):
        import dxm_qrz
        self.qrz = dxm_qrz.QrzLogbuch(self.E, self.ham_call, log)
        self.qrz.beobachten(self.log_pfad)
        self.qrz.meldung.connect(lambda t: self.status(t, 10000))
        # neue QSOs sofort für "schon gearbeitet" berücksichtigen
        self.qrz.neues_qso.connect(lambda r: self._log_neu(r))
        # Knopf "QRZ-Upload" in der Statuszeile mit Zahl der offenen QSOs
        # Log-Upload zu LoTW, DCL, eQSL, Club Log, QRZ.com und Log-Export in mehreren Formaten
        import dxm_upload
        self.upload = dxm_upload.Upload(self)
        import dxm_lotw                      # LoTW automatisch: senden und Bestätigungen holen
        self.lotw_auto = dxm_lotw.LotwAuto(self)
        self.qrzKnopf.clicked.connect(self.log_upload)
        self.qrz.neues_qso.connect(lambda r: self._qrz_zaehler())
        self.qrz.neues_qso.connect(lambda r: self.logbuch.neues_qso(r) if hasattr(self, "logbuch") else None)
        self.upload.geaendert.connect(self._qrz_zaehler)
        self._qrz_zaehler()
        self.actionUpload = QAction("Log-Upload (LoTW, DCL, eQSL, Club Log, QRZ) …", self)
        self.actionUpload.triggered.connect(self.log_upload)
        self.actionExport = QAction("Log exportieren (ADIF, ADX, Cabrillo, CSV) …", self)
        self.actionExport.triggered.connect(self.log_export)
        self.menuFile.insertAction(self.actionQrz, self.actionUpload)
        self.menuFile.insertAction(self.actionQrz, self.actionExport)

    def _qrz_zaehler(self):
        import dxm_upload
        teile = ["%s: %d neu" % (dxm_upload.NAME[k], self.upload.offen(k)) for k in self.upload.aktiv()]
        n = max([self.upload.offen(k) for k in self.upload.aktiv()] or [0])
        self.qrzKnopf.setText(" Log-Upload (%d) " % n)
        self.qrzKnopf.setToolTip("QSOs zu LoTW, DCL, eQSL, Club Log und QRZ.com hochladen\n" + "\n".join(teile))

    def log_upload(self):
        import dxm_upload
        dxm_upload.UploadDialog(self, self.upload).exec_()
        self._qrz_zaehler()

    def log_export(self):
        import dxm_export
        dxm_export.ExportDialog(self, self.log_pfad).exec_()

    def qrz_upload(self):
        n = self.qrz.offen()
        if not n:
            self.status("Keine neuen QSOs für QRZ.com.")
            return
        ziel, n = self.qrz.upload_vorbereiten()
        QApplication.clipboard().setText(ziel)
        QDesktopServices.openUrl(QUrl("https://logbook.qrz.com/"))
        if os.name == "nt":
            import subprocess
            subprocess.Popen(["explorer", "/select,", ziel])
        box = QMessageBox(self)
        box.setWindowTitle("QRZ.com-Upload")
        box.setIcon(QMessageBox.Information)
        box.setText("%d %s in der Datei:\n%s\n\n"
                    "QRZ.com ist im Browser geöffnet. Dort unter Settings → ADIF Import diese Datei auswählen "
                    "und hochladen. Der Dateipfad liegt schon in der Zwischenablage (Strg+V im Dateifenster).\n\n"
                    "Wenn das Hochladen geklappt hat, auf „Erledigt“ klicken."
                    % (n, "QSO" if n == 1 else "QSOs", ziel))
        erledigt = box.addButton("Erledigt", QMessageBox.AcceptRole)
        box.addButton("Später", QMessageBox.RejectRole)
        box.exec_()
        if box.clickedButton() is erledigt:
            self.qrz.upload_erledigt()
            self.status("QRZ.com-Upload erledigt.")
        self._qrz_zaehler()

    def qrz_dialog(self):
        import dxm_qrz
        dxm_qrz.QrzDialog(self.qrz, self).exec_()
        self._qrz_zaehler()

    # ---------- Frequenzen ----------
    def setze_dial(self, hz, still=False):
        self.dial = int(hz)
        b = band_of(self.dial)
        mhz = self.dial / 1e6
        # wie am Funkgerät / ÄTHERWACHT: MHz.kHz.10-Hz, z. B. 28.074.00 – immer Punkte, kein Komma
        t = "%d.%03d.%02d" % (self.dial // 1000000, (self.dial // 1000) % 1000, (self.dial % 1000) // 10)
        self.labDialFreq.setText(t)
        self.labDialFreq.setProperty("oob", b == "OOB")
        self.labDialFreq.style().unpolish(self.labDialFreq)
        self.labDialFreq.style().polish(self.labDialFreq)
        self._bandliste_zeigen(b)
        an = "QPushButton {background-color: #00ff00; color: #000000; border: 1px solid #32414B; border-radius: 5px; padding: 3px; outline: none;}"
        aus = "" if not self.E.m.get("Dunkel") else ""
        for n, band in list(BAND_BTN.items()) + list(VHF_KNOPF.items()):
            getattr(self, n).setStyleSheet(an if band == b else aus)
        self.E.m["DialFreq"] = str(self.dial)
        if not still:
            self.cat_dial(self.dial)
            self.E.speichern()
            self.empfang_einstellen()

        # auch wenn das Band am Funkgerät gewechselt wurde (CAT)
        if b != getattr(self, "_band_vorher", b) and (self.E.m.get("BandWechselLoeschen", True) or self.cfg_bool("erase_BandActivity")):
            self._band_gewechselt(b)
        self._band_vorher = b
        self.ruf_pruefen()                          # Grenze Amateurfunk/CB-Funk überschritten: anderes Rufzeichen
        if self.wide:
            self.wide.info(self.dial)
        if getattr(self, "wfNeu", None) is not None:
            self.wfNeu.info(self.dial)
        if getattr(self, "mitlesenAktionen", None) is not None:
            self._modus_etikett()                   # Hinweis „… auf FT8-Frequenz“ kommt und geht mit der Frequenz

    # ---------- Betriebsarten (FT8, FT4, MSK144, Q65, JT65, JT9, JT4, FST4, FST4W, WSPR) ----------
    MODUS_FARBE = dict(dxm_modi.FARBE)
    # zweite Spalte der Betriebsarten-Knöpfe, rechts neben H, FT8 … JT65 (Zeile für Zeile)
    MODUS_SPALTE2 = ("JTTY", "PSK31", "RTTY", "SSTV", "JT9", "JT4", "FST4", "FST4W", "WSPR", "APRS")
    MODUS_SPALTE3 = ("PSK63", "PSK125", "HELL", "OLIVIA", "CONTESTIA", "MT63", "MFSK", "THOR", "DOMINOEX")
    MODUS_UNTEN1 = ("CW",)                          # kommt unten an die erste Spalte
    MODUS_KURZ = {"CONTESTIA": "CONT", "DOMINOEX": "DOMEX"}      # Aufschrift, wo der Name für den Knopf zu lang ist

    def _modus_knoepfe2(self):
        """Knöpfe für die Betriebsarten der zweiten und dritten Spalte (und den zehnten der ersten) anlegen; ihren Platz
        bekommen sie in _linke_spalte_umbauen."""
        for name in self.MODUS_SPALTE2 + self.MODUS_SPALTE3 + self.MODUS_UNTEN1:
            b = QPushButton(self.MODUS_KURZ.get(name, name), self.ft4Button.parentWidget())
            b.hide()
            setattr(self, name.lower() + "Button", b)

    def _uhr_breite(self):
        """(Breite des Textes der Uhr in ihrer gewohnten Schrift, Breite des Feldes mit Rand)."""
        from PyQt5.QtGui import QFontMetrics
        import dxm_i18n
        f = QFont("Arial")
        f.setBold(True)
        f.setPixelSize(dxm_anzeige.UHR_PX)
        t = self.labUTC.text()
        if not t or "<" in t or len(t) > 40:        # noch der Platzhalter aus der Vorlage: mit einem Muster rechnen
            t = "2026 Dec 29   10:33:03" if dxm_i18n.aktiv() else "29.12.2026   10:33:03"
        text = QFontMetrics(f).horizontalAdvance(t) or 1
        return text, text + 22

    def _modus_knopfbreite(self):
        """Alle Betriebsarten-Knöpfe gleich breit – und nur so breit, wie die längste Aufschrift braucht.
        Den Platz für die zweite und dritte Spalte gibt der Block mit Frequenz, DX-Rufzeichen und Uhr ab: Er ist
        breiter, als sein Inhalt braucht. Rechts davon bleibt alles, wo es ist."""
        from PyQt5.QtWidgets import QSizePolicy
        knoepfe = [getattr(self, n, None) for n in ["houndButton"] + list(self.MODUS_KNOPF.values())]
        knoepfe = [b for b in knoepfe if b is not None]
        if not knoepfe or getattr(self, "_linke_spalte", None) is None:
            return
        breite = max(b.fontMetrics().horizontalAdvance(b.text().replace("&", "")) for b in knoepfe) + 12
        for b in knoepfe:
            b.setFixedWidth(breite)
        mehr = 3 * breite + 10 - self.ft2Button.sizeHint().width()     # so viel breiter als die eine Spalte von früher
        if mehr > 0:
            # Die Uhr bestimmte bisher die Mindestbreite des Blocks. Sie darf um dieses Stück schmaler werden
            # (ihre Schrift passt sich an, falls das Feld einmal schmaler ist als der Text).
            self.labUTC.setSizePolicy(QSizePolicy.Ignored, self.labUTC.sizePolicy().verticalPolicy())
            self.labUTC.setMinimumWidth(max(160, self._uhr_breite()[1] - mehr))
            # Der Block und der Teil rechts davon teilen sich die Breite bisher 2 : 5. Der Anteil des Blocks wird um so viel
            # kleiner, dass der rechte Teil so breit bleibt wie ohne die zweite Spalte (gerechnet für ein übliches Fenster;
            # bei anderen Breiten weicht es um wenige Bildpunkte ab).
            from PyQt5.QtWidgets import QGridLayout
            gl = next((g for g in self.findChildren(QGridLayout) if g.indexOf(self.labDialFreq) >= 0), None)
            if gl is not None and gl.columnCount() >= 7:
                anteil = int(round(500 * (2.0 - 7.0 * mehr / (1600.0 + mehr))))
                gl.setColumnStretch(4, anteil)
                gl.setColumnStretch(5, anteil)
                gl.setColumnStretch(6, 5000)

    MODUS_KNOPF = {"FT8": "ft8Button", "FT4": "ft4Button", "FT2": "ft2Button", "LQ8": "lq8Button", "JS8": "js8Button",
                   "MSK144": "msk144Button", "Q65": "q65Button", "JT65": "jt65Button", "JTTY": "jttyButton",
                   "PSK31": "psk31Button", "RTTY": "rttyButton", "SSTV": "sstvButton", "JT9": "jt9Button", "JT4": "jt4Button",
                   "FST4": "fst4Button", "FST4W": "fst4wButton", "WSPR": "wsprButton", "APRS": "aprsButton",
                   "PSK63": "psk63Button", "PSK125": "psk125Button", "HELL": "hellButton", "OLIVIA": "oliviaButton",
                   "CONTESTIA": "contestiaButton", "MT63": "mt63Button", "MFSK": "mfskButton", "THOR": "thorButton",
                   "DOMINOEX": "dominoexButton", "CW": "cwButton"}

    def _rr73_umschalten(self):
        """Doppelklick auf Tx4 (Knopf oder Auswahlpunkt) wechselt zwischen RRR und RR73 – wie WSJT-X."""
        self.E.m["TxRR73"] = not self.E.m.get("TxRR73", True)
        self.E.speichern()
        self.genStdMsgs(schritt=False)
        self.status("Tx4 sendet jetzt %s" % ("RR73" if self.E.m["TxRR73"] else "RRR"), 4000)

    def _modi_einrichten(self):
        from PyQt5.QtWidgets import QComboBox
        self._js8_einrichten()
        self._frei_einrichten()
        # Periode und Untermodus als Auswahllisten an der Stelle der WSJT-X-Felder
        self.cbTR = QComboBox()
        self.cbTR.setToolTip("Periode (T/R) in Sekunden")
        self.cbSub = QComboBox()
        self.cbSub.setToolTip("Untermodus (Tonabstand)")
        for alt, neu in ((self.sbTR, self.cbTR), (self.sbSubmode, self.cbSub)):
            lay = alt.parentWidget().layout() if alt.parentWidget() else None
            if lay is not None and lay.replaceWidget(alt, neu) is not None:
                alt.hide()
            else:
                neu.setParent(alt.parentWidget())
        self.cbTR.activated.connect(lambda _i: self._tr_gewaehlt())
        self.cbSub.activated.connect(lambda _i: self._sub_gewaehlt())
        self.sbFtol.setRange(10, 1000)
        self.sbFtol.setSingleStep(10)
        self.sbFtol.setPrefix("F Tol ")
        self.sbFtol.setSuffix(" Hz")
        self.sbFtol.setValue(int(self.E.m.get("FTol", 100) or 100))
        self.sbFtol.valueChanged.connect(lambda v: (self.E.m.__setitem__("FTol", v), self.empfang_einstellen()))
        if getattr(self, "actionFT2", None) is None:            # FT2 gibt es in der WSJT-X-Vorlage nicht
            self.actionFT2 = QAction("FT2", self)
            for wdg in self.actionFT4.associatedWidgets():
                if isinstance(wdg, QMenu):
                    liste = wdg.actions()
                    i = liste.index(self.actionFT4)
                    wdg.insertAction(liste[i + 1] if i + 1 < len(liste) else None, self.actionFT2)
        for name, nach in (("LQ8", "FT8"), ("JS8", "LQ8")):     # LQ8 und JS8 hinter FT8
            if getattr(self, "action" + name, None) is None:
                a = QAction(name, self)
                setattr(self, "action" + name, a)
                vor = getattr(self, "action" + nach)
                for wdg in vor.associatedWidgets():
                    if isinstance(wdg, QMenu):
                        liste = wdg.actions()
                        i = liste.index(vor)
                        wdg.insertAction(liste[i + 1] if i + 1 < len(liste) else None, a)
        for name, nach in (("JTTY", "WSPR"), ("PSK31", "JTTY"), ("PSK63", "PSK31"), ("PSK125", "PSK63"), ("RTTY", "PSK125"),
                           ("HELL", "RTTY"), ("OLIVIA", "HELL"), ("CONTESTIA", "OLIVIA"), ("MT63", "CONTESTIA"),
                           ("MFSK", "MT63"), ("THOR", "MFSK"), ("DOMINOEX", "THOR"), ("CW", "DOMINOEX"),
                           ("APRS", "CW"), ("SSTV", "APRS")):
            a = QAction(name, self)
            setattr(self, "action" + name, a)
            for wdg in getattr(self, "action" + nach).associatedWidgets():
                if isinstance(wdg, QMenu):
                    liste = wdg.actions()
                    i = liste.index(getattr(self, "action" + nach))
                    wdg.insertAction(liste[i + 1] if i + 1 < len(liste) else None, a)
        self._mitlesen_menue()
        grp = QActionGroup(self)
        for m in dxm_modi.REIHENFOLGE:
            a = getattr(self, "action" + m, None)
            if a is not None:
                a.setCheckable(True)
                a.setEnabled(True)
                grp.addAction(a)
                a.triggered.connect(lambda _=False, m=m: self.modus_setzen(m))
        for m, n in self.MODUS_KNOPF.items():
            b = getattr(self, n, None)
            if b is not None:
                b.setEnabled(True)
                b.setToolTip("Betriebsart %s" % m)
                b.clicked.connect(lambda _=False, m=m: self.modus_setzen(m))
        self.lq8Button.setToolTip("Betriebsart LQ8 (15 s, QSO in vier Schritten) – lq8.org")
        self.js8Button.setToolTip("Betriebsart JS8 (freier Text wie in JS8Call)")
        self.jttyButton.setToolTip("JTTY: schreiben wie in RTTY, aber für schwache Signale (neu in WSJT-X 3.2)")
        self.psk31Button.setToolTip("PSK31: schreiben von Hand, sehr schmales Signal.")
        self.rttyButton.setToolTip("RTTY: Funkfernschreiben, 45 Baud, 170 Hz Shift.")
        for name, tipp in (("psk63", "PSK63: wie PSK31, doppelt so schnell."),
                           ("psk125", "PSK125: wie PSK31, viermal so schnell."),
                           ("hell", "Hellschreiber (Feld-Hell): der Text kommt als Bildstreifen."),
                           ("olivia", "Olivia: schreiben von Hand, sehr robust bei schwachen Signalen."),
                           ("contestia", "Contestia: wie Olivia, doppelt so schnell, nur Großbuchstaben."),
                           ("mt63", "MT63: schreiben von Hand, sehr robust gegen Störungen und Schwund."),
                           ("mfsk", "MFSK: schreiben von Hand mit vielen Tönen (MFSK16 und andere)."),
                           ("thor", "THOR: schreiben von Hand, verträgt ungenaue Abstimmung."),
                           ("dominoex", "DominoEX: schreiben von Hand, verträgt ungenaue Abstimmung."),
                           ("aprs", "APRS (Packet Radio, AX.25): Standort, Status und Nachrichten."),
                           ("cw", "CW (Morsetelegrafie) mit eigener Bedienfläche.")):
            b = getattr(self, name + "Button", None)
            if b is not None:
                b.setToolTip(tipp)
        self.sstvButton.setToolTip("SSTV: Bilder empfangen und senden")
        if getattr(self, "actionEcho", None) is not None:
            self.actionEcho.setEnabled(False)
        self.modus_setzen(self.E.m.get("Mode") or "FT8", start=True)

    def mitlesen(self):
        """Betriebsarten, die zusätzlich zur gewählten dekodiert werden (Menü Modus → „… mitlesen“)."""
        roh = self.E.m.get("Mitlesen")
        if not isinstance(roh, list):
            roh = list(dxm_modi.GLEICHER_TAKT)
        return [m for m in dxm_modi.GLEICHER_TAKT if m in roh]

    def _mitlesen_menue(self):
        """Menü Modus: je ein Haken „FT8 mitlesen“, „LQ8 mitlesen“, „JS8 mitlesen“."""
        menue = next((w for w in self.actionFT8.associatedWidgets() if isinstance(w, QMenu)), None)
        self.mitlesenAktionen = {}
        if menue is None:
            return
        menue.addSeparator()
        menue.setToolTipsVisible(True)
        an = self.mitlesen()
        for m in dxm_modi.GLEICHER_TAKT:
            a = QAction("%s mitlesen" % m, self, checkable=True)
            a.setChecked(m in an)
            a.setToolTip("%s zusätzlich dekodieren, während du in einer anderen der drei Betriebsarten arbeitest\n"
                         "(FT8, LQ8 und JS8 laufen im selben Takt). Die Zeilen stehen mit ihrer Betriebsart in der\n"
                         "Bandaktivität; ein Doppelklick wechselt dorthin. Die Betriebsart, in der du gerade arbeitest,\n"
                         "wird immer dekodiert." % m)
            a.toggled.connect(lambda ein, m=m: self.mitlesen_umschalten(m, ein))
            menue.addAction(a)
            self.mitlesenAktionen[m] = a

    def mitlesen_umschalten(self, mode, ein):
        liste = [m for m in self.mitlesen() if m != mode] + ([mode] if ein else [])
        self.E.m["Mitlesen"] = [m for m in dxm_modi.GLEICHER_TAKT if m in liste]
        self.E.speichern()
        self.empfang_einstellen()
        self._modi_zaehler()
        if not dxm_modi.decoder_vorhanden(mode) and ein:
            self.status("%s mitlesen: der Decoder fehlt im Ordner „decoder“." % mode, 12000)
        elif mode == getattr(self, "mode", "FT8"):
            self.status("%s ist die gewählte Betriebsart – sie wird immer dekodiert." % mode, 8000)
        elif getattr(self, "mode", "FT8") not in dxm_modi.GLEICHER_TAKT:
            self.status("Mitgelesen wird, solange du in FT8, LQ8 oder JS8 arbeitest.", 8000)
        elif ein:
            self.status("%s wird mitgelesen." % mode, 8000)
        else:
            self.status("%s wird nicht mehr mitgelesen." % mode, 8000)

    def fremdes_segment(self):
        """Steht das Funkgerät auf einer Arbeitsfrequenz, die für eine andere Betriebsart eingetragen ist, aber nicht
        für die gewählte? Dann deren Name (z. B. „FT8“, wenn nach einem Doppelklick in JS8 gewechselt wurde und die
        Frequenz blieb), sonst ''."""
        try:
            import dxm_frequenzen
            nah = [e["mode"] for e in dxm_frequenzen.aktiv() if abs(int(e["f"]) - int(self.dial)) <= 500]
        except Exception:
            return ""
        if not nah or self.mode in nah or "ALL" in nah:
            return ""
        for m in dxm_modi.REIHENFOLGE:              # teilen sich mehrere die Frequenz: die üblichere nennen
            if m in nah:
                return m
        return nah[0]

    def _modus_etikett(self):
        """Statuszeile: die Betriebsart in ihrer Farbe. Gelb mit Hinweis, wenn das Funkgerät auf einer Frequenz steht,
        die für eine andere Betriebsart eingetragen ist (z. B. JS8 auf der FT8-Frequenz)."""
        mode = getattr(self, "mode", "FT8")
        fremd = self.fremdes_segment() if hasattr(self, "dial") else ""
        if fremd:
            self.mode_label.setText(" %s auf %s-Frequenz " % (mode, fremd))
            self.mode_label.setStyleSheet("QLabel{color: #000000; background-color: #facc15}")
            self.mode_label.setToolTip("Du arbeitest in %s, das Funkgerät steht aber auf einer Frequenz, die für %s eingetragen ist.\n"
                                       "Mitlesen und Antworten gehen so – zum Rufen besser auf die %s-Frequenz wechseln (Bandliste)."
                                       % (mode, fremd, mode))
        else:
            self.mode_label.setText(mode)
            self.mode_label.setStyleSheet("QLabel{color: #000000; background-color: %s}" % self.MODUS_FARBE.get(mode, "#ff6699"))
            self.mode_label.setToolTip("")

    def segment_hinweis(self, balken=False):
        """Hinweis, wenn in einer Betriebsart auf der Frequenz einer anderen gearbeitet wird. Gesperrt wird nichts."""
        fremd = self.fremdes_segment()
        if not fremd:
            return ""
        import dxm_i18n
        eigen = dxm_modi.frequenz(self.mode, band_of(self.dial))
        if eigen:
            text = ("%s auf der %s-Frequenz %.3f MHz – %s arbeitet üblicherweise auf %.3f MHz (Bandliste)"
                    % (self.mode, fremd, self.dial / 1e6, self.mode, eigen / 1e6))
        else:
            text = "%s auf der %s-Frequenz %.3f MHz" % (self.mode, fremd, self.dial / 1e6)
        self.status("Hinweis: %s." % dxm_i18n.tr(text), 20000)
        marke = (self.mode, int(self.dial))
        if balken and getattr(self, "_segment_gemeldet", None) != marke:
            self._segment_gemeldet = marke
            self._balken("\u26a0 " + dxm_i18n.tr(text), "#b45309")
        return text

    def _modus_wechsel_ruhe(self):
        """Wechsel der Betriebsart: laufende Aussendung beenden, Tx aus, QSO-Ablauf und Hound zurücksetzen –
        nichts aus der alten Betriebsart darf in der neuen weiterlaufen."""
        if not hasattr(self, "sender"):
            return
        self.js8_abbrechen(still=True)
        self.frei_abbrechen()
        if self.sender.laeuft() and not self.tuneButton.isChecked():
            self._tx_neu = False
            self.sender.anhalten()
        self.autoButton.setChecked(False)
        if getattr(self, "hound_an", lambda: False)():
            self.houndButton.setChecked(False)
        self.qso = None
        self._anrufer = []
        self._rufe = ("", 0)
        self._rr73_mal = 0
        self._cq_mal = 0
        self._cq_wart = 0
        self._tx_per = None
        self._naechste(6)

    def modus_setzen(self, mode, start=False, halten=False, periode=None):
        """Betriebsart wählen. halten: Frequenz und Fenster bleiben (Doppelklick auf eine mitgelesene Zeile);
        periode: Periodenlänge, falls die Betriebsart mehrere kennt (JS8: Geschwindigkeit der gewählten Station)."""
        if mode not in dxm_modi.MODI:
            mode = "FT8"
        alt = getattr(self, "mode", "FT8")
        if mode == "CW" and self.cw_konsole().gewuenscht():
            # 2 in 1: CW ist die CW-Konsole. Sie übernimmt Fenster, Funkgerät und Soundkarte; DX Expedition bleibt in
            # der bisherigen Betriebsart und kommt mit dem Knopf „◀ DX EXPEDITION“ zurück.
            if start:
                mode = "FT8"                                # beim Programmstart nicht gleich hinüberwechseln
            else:
                self.cw_konsole().starten()
                return
        info = dxm_modi.info(mode)
        if mode != alt and not start:
            self._modus_wechsel_ruhe()
        if periode and float(periode) in [float(x) for x in info["perioden"]]:
            self.E.m["TR_" + mode] = str(periode)
        self.mode = mode
        self.E.m["Mode"] = mode
        if mode != alt and hasattr(self, "bandComboBox"):
            self._bandliste_fuellen()                       # weitere Frequenzen gelten je Betriebsart
        if getattr(self, "wide", None) is not None:
            self.wide.modus(mode)                           # Split im Wasserfall nur bei FST4 (wie WSJT-X)
        if getattr(self, "wfNeu", None) is not None:
            self.wfNeu.modus(mode)
        if mode != "FT8" and getattr(self, "hound_an", lambda: False)():
            self.houndButton.setChecked(False)              # Hound gibt es nur in FT8
        # Periode: zuletzt gewählte je Betriebsart, sonst Vorgabe
        try:
            tr = float(self.E.m.get("TR_" + mode) or info["periode"])
        except (TypeError, ValueError):
            tr = info["periode"]
        if tr not in info["perioden"]:
            tr = info["periode"]
        self.TRperiod = tr
        self.submode = int(self.E.m.get("Sub_" + mode, 0) or 0) if info["sub"] else 0
        self.cbTR.blockSignals(True)
        self.cbTR.clear()
        for p in info["perioden"]:
            if mode == "JS8":                               # JS8: die Periode ist die Geschwindigkeit
                import dxm_js8chat
                self.cbTR.addItem("%s %g s" % (dxm_js8chat.NAMEN.get(float(p), ""), p), p)
            else:
                self.cbTR.addItem("T/R %g s" % p, p)
        self.cbTR.setCurrentIndex(max(0, self.cbTR.findData(tr)))
        self.cbTR.blockSignals(False)
        self.cbTR.setVisible(len(info["perioden"]) > 1)
        self.cbSub.blockSignals(True)
        self.cbSub.clear()
        for i, b in enumerate(info["sub"]):
            self.cbSub.addItem("Submode %s" % b, i)
        self.cbSub.setCurrentIndex(min(self.submode, max(0, self.cbSub.count() - 1)))
        self.cbSub.blockSignals(False)
        self.cbSub.setVisible(bool(info["sub"]))
        self.sbFtol.setVisible(mode in ("JT4", "JT9", "JT65", "Q65", "MSK144"))
        self.progressBar.setMaximum(int(round(tr)))
        # Anzeige: Etikett, Knöpfe, Menü
        self._modus_etikett()
        an = "QPushButton {background-color: #00ff00; color: #000000; border: 1px solid #32414B; border-radius: 5px; padding: 3px; outline: none;}"
        for m, n in self.MODUS_KNOPF.items():
            b = getattr(self, n, None)
            if b is not None:
                # die Familie (PSK31 für PSK63/PSK125) leuchtet nur, wenn die Betriebsart keinen eigenen Knopf hat
                b.setStyleSheet(an if m == mode or (m == dxm_modi.FAMILIE.get(mode) and mode not in self.MODUS_KNOPF) else "")
        a = getattr(self, "action" + mode, None)
        if a is not None:
            a.setChecked(True)
        self.js8_bedienung(mode)                         # JS8: Chat-Seite statt Tx-Felder; LQ8: vier Schritte
        self.frei_bedienung(mode)                        # JTTY, PSK31, RTTY, SSTV: eigene Fenster
        if not dxm_modi.decoder_vorhanden(mode):
            if mode in ("LQ8", "JS8", "JTTY"):
                self.status("%s: der Decoder fehlt im Ordner „decoder“ (%s)." % (mode, {"LQ8": "dxm_lq", "JS8": "dxm_js8"}.get(mode, "dxm_jtty")),
                            15000)
            else:
                self.status("%s: Decoder nicht gefunden – bitte WS oder WSJT-X installieren (jt9.exe)." % mode, 15000)
        # Standardfrequenz der Betriebsart auf dem aktuellen Band (wie WSJT-X beim Moduswechsel)
        if not start and mode != alt:
            ohne_frequenz = False
            if not halten:
                f = dxm_modi.frequenz(mode, band_of(self.dial))
                if f and f != self.dial:
                    self.setze_dial(f)
                ohne_frequenz = not f
                self.last_period = None                     # die Listen bleiben stehen; nur ein anderes Band leert sie
            self.genStdMsgs(schritt=False)
            if ohne_frequenz and mode in dxm_modi.FREI:
                # z. B. APRS auf Kurzwelle: nichts eingetragen – sonst stünde man unbemerkt auf der Frequenz von vorher
                self.status("Betriebsart %s · auf %s ist keine Arbeitsfrequenz eingetragen – die Frequenz bleibt stehen."
                            % (mode, band_of(self.dial)), 15000)
            else:
                self.status("Betriebsart %s" % mode if mode in dxm_modi.FREI else "Betriebsart %s · T/R %g s" % (mode, tr), 5000)
            if halten and mode != "JS8":
                self.segment_hinweis()
        if hasattr(self, "kontest_anzeige"):
            self.kontest_anzeige()                      # Contest gibt es nur in FT8/FT4/FT2
        self.E.speichern()
        self.empfang_einstellen()

    def _tr_gewaehlt(self):
        tr = self.cbTR.currentData()
        if tr:
            if self.mode == "JS8" and float(tr) != float(self.TRperiod):
                self.js8_abbrechen()                    # die Rahmen sind für die alte Geschwindigkeit gebaut
            self.E.m["TR_" + self.mode] = str(tr)
            self.modus_setzen(self.mode, start=True)

    def _sub_gewaehlt(self):
        self.E.m["Sub_" + self.mode] = str(self.cbSub.currentData() or 0)
        self.modus_setzen(self.mode, start=True)

    def _band_gewechselt(self, b):
        """Neues Band: alles Gehörte aus der Anzeige nehmen (Karte/Stationen zeigen nur noch das neue Band)."""
        self.decodedTextBrowser.erase()
        self.decodedTextBrowser2.erase()
        self.last_period = None
        try:
            self.wide.widePlot.leeren()              # Wasserfall mit den Rufzeichen des alten Bandes auch leeren
            self.wfNeu.leeren()
        except Exception:
            pass
        for cb in (getattr(self.karte, "cbNurBand", None) if self.karte else None, getattr(self.stationen, "cbBand", None)):
            if cb is not None and not cb.isChecked():
                cb.setChecked(True)
        try:
            if self.karte:
                self.karte.aktualisieren()
            self.stationen.neu_zeigen()
        except Exception as e:
            log("Bandwechsel: %s" % e)
        self.status("Band %s – Anzeige geleert" % b, 5000)

    def _tx_changed(self, v):
        self.tx_freq = v
        self.E.m["TxFreq"] = str(v)
        if self.wide:
            self.wide.marker(self.rx_freq, self.tx_freq)
            self.wfNeu.marker(self.rx_freq, self.tx_freq)

    def _rx_changed(self, v):
        self.rx_freq = v
        self.E.m["RxFreq"] = str(v)
        self.empfang_einstellen()
        if getattr(self, "_frei_an", False):
            self._frei_einst()
        if self.wide:
            self.wide.marker(self.rx_freq, self.tx_freq)
            self.wfNeu.marker(self.rx_freq, self.tx_freq)

    def decodiertiefe(self, v):
        self.E.m["NDepth"] = str(v)
        self.E.speichern()
        self.empfang_einstellen()

    # ---------- Knöpfe ----------
    def on_monitor(self):
        self.monitoring = True
        self.monitorButton.setChecked(True)
        self.empfang_einstellen()

    def on_stop(self):
        self.monitoring = False
        self.monitorButton.setChecked(False)
        self.empfang_einstellen()
        self.signal_meter_widget.setValue(0, 0)

    def on_erase(self):
        ms = time.time() * 1000
        if self.cfg_bool("AlternateEraseButtonBehavior"):
            self.decodedTextBrowser.erase()
            if ms - self.erase_ms < 500:
                self.decodedTextBrowser2.erase()
        else:
            self.decodedTextBrowser2.erase()
            if ms - self.erase_ms < 500:
                self.decodedTextBrowser.erase()
        self.erase_ms = ms

    def nachschlagen(self):
        from PyQt5.QtGui import QDesktopServices
        c = self.dxCallEntry.text().strip().upper()
        if c:
            QDesktopServices.openUrl(QUrl("https://www.qrz.com/db/" + c))

    def status(self, text, ms=5000):
        QMainWindow.statusBar(self).showMessage(text, ms)

    # ---------- DX-Rufzeichen, Standardnachrichten ----------
    def _dx_changed(self, *_):
        call = self.dxCallEntry.text().strip().upper()
        grid = self.dxGridEntry.text().strip().upper()
        self.E.m["DXcall"], self.E.m["DXgrid"] = call, grid
        if getattr(self, "empfang", None):
            self.empfang.setzen({"dx_call": call, "dx_grid": grid})     # für die AP-Dekodierung (wie WSJT-X)
        t = ""
        a, b = dxm_cty.grid_to_ll(self.my_grid), dxm_cty.grid_to_ll(grid)
        if a and b:
            km, az = dxm_cty.dist_az(a, b)
            t = "Az: %d    %d km" % (round(az), round(km))
        elif call:
            lk = self.cty.lookup(call)
            if lk and a:
                km, az = dxm_cty.dist_az(a, (lk["e"]["lat"], lk["e"]["lon"]))
                t = "Az: %d    %d km" % (round(az), round(km))
        self.labAz.setText(t)

    def report(self):
        n = max(-50, min(49, self.rptSpinBox.value()))
        return ("+%02d" % n) if n >= 0 else ("-%02d" % -n)

    # ---------- Rapport: automatisch (echtes SNR) oder von Hand ----------
    def _rapport_auto_einbauen(self):
        """Haken „Auto“ neben dem Feld „Rapport“. An: der Rapport ist immer das SNR, mit dem die
        Gegenstation zuletzt gehört wurde (Feld grau). Aus: es geht genau der Wert im Feld raus."""
        from PyQt5.QtWidgets import QCheckBox, QHBoxLayout, QVBoxLayout
        sb = self.rptSpinBox
        self.cbRapportAuto = QCheckBox("Auto")
        self.cbRapportAuto.setToolTip("An: Rapport = SNR, mit dem die Gegenstation zuletzt gehört wurde\n"
                                      "(wird vor jeder Aussendung aufgefrischt).\n"
                                      "Aus: es wird genau der Wert im Feld gesendet – von Hand einstellen.")
        self.cbRapportAuto.setChecked(bool(self.E.m.get("RapportAuto", True)))
        eltern = sb.parentWidget().layout()

        def einsetzen(lay):
            for i in range(lay.count()):
                it = lay.itemAt(i)
                if it.widget() is sb and isinstance(lay, QVBoxLayout):
                    lay.removeWidget(sb)
                    h = QHBoxLayout()
                    h.setContentsMargins(0, 0, 0, 0)
                    h.addWidget(sb, 1)
                    h.addWidget(self.cbRapportAuto)
                    lay.insertLayout(i, h)
                    return True
                if it.layout() and einsetzen(it.layout()):
                    return True
            return False
        if eltern is None or not einsetzen(eltern):
            self.cbRapportAuto.setParent(sb.parentWidget())
        self.cbRapportAuto.toggled.connect(self._rapport_auto_umgeschaltet)
        from PyQt5.QtCore import QObject, QEvent

        class VonHand(QObject):                     # Pfeil/Mausrad/Tippen im Feld → „Auto“ aus
            def eventFilter(_s, obj, e):
                if e.type() in (QEvent.MouseButtonPress, QEvent.Wheel, QEvent.KeyPress) and self.rapport_auto():
                    self.cbRapportAuto.setChecked(False)
                return False
        self._rpt_filter = VonHand(sb)
        sb.installEventFilter(self._rpt_filter)
        sb.lineEdit().installEventFilter(self._rpt_filter)
        sb.valueChanged.connect(lambda _v: self.genStdMsgs(schritt=False) if not self.rapport_auto() else None)
        self._rapport_auto_umgeschaltet(self.cbRapportAuto.isChecked())

    def _rapport_auto_umgeschaltet(self, an):
        self.E.m["RapportAuto"] = bool(an)
        self.rptSpinBox.setEnabled(True)            # Pfeile immer sichtbar und bedienbar
        self.rptSpinBox.setToolTip("Wird automatisch gesetzt (Haken „Auto“).\nPfeil, Mausrad oder Eintippen schaltet auf Hand um."
                                   if an else "Dieser Rapport wird gesendet")

    def rapport_auto(self):
        cb = getattr(self, "cbRapportAuto", None)
        return cb is None or cb.isChecked()

    def rapport_setzen(self, snr):
        """Rapport aus einem echten Signal – nur wenn „Auto“ an ist."""
        if self.rapport_auto():
            self.rptSpinBox.setValue(int(snr))

    def genStdMsgs(self, schritt=True):
        """schritt=False: nur die Texte neu (z. B. neuer Rapport), die gewählte Nachricht bleibt."""
        my = self.my_call
        g4 = self.my_grid[:4]
        dx = self.dxCallEntry.text().strip().upper()
        if dx and schritt and self.rapport_auto():
            # neue Gegenstation (auch von Hand oder über die Karte): Rapport = zuletzt gehörtes SNR
            t = getattr(self, "_snr_von", {}).get(dx)
            if t and dxm_zeit.jetzt() - t[0] < 600:
                self.rptSpinBox.blockSignals(True)
                self.rptSpinBox.setValue(max(-30, min(49, t[1])))
                self.rptSpinBox.blockSignals(False)
        rpt = self.report()
        if not dx:
            for i in range(1, 6):
                w = getattr(self, "tx%d" % i)
                w.setCurrentText("") if hasattr(w, "setCurrentText") else w.setText("")
        else:
            rr = "RR73" if self.E.m.get("TxRR73", True) and getattr(self, "mode", "FT8") not in ("JT65", "JT9", "JT4") else "RRR"
            msgs = ["%s %s %s" % (dx, my, g4), "%s %s %s" % (dx, my, rpt), "%s %s R%s" % (dx, my, rpt), "%s %s %s" % (dx, my, rr), "%s %s 73" % (dx, my)]
            if my and getattr(self, "mode", "FT8") in ("FT8", "FT4", "FT2", "MSK144", "FST4", "Q65"):
                # Sonder-Rufzeichen (HC1MD/2, PJ4/K1ABC …) gehen in FT8 nur als <Hash> – genau wie
                # MainWindow::genStdMsgs in WSJT-X: „<HC1MD/2> DN9REH JN59“, am Ende „HC1MD/2 <DN9REH> RR73“
                from dxm_qso import std_call
                b_my, b_his = std_call(my), std_call(dx)
                t0a, t0b = "<%s> %s " % (dx, my), "%s <%s> " % (dx, my)
                if not b_his:
                    msgs[:3] = [t0a + g4, t0a + rpt, t0a + "R" + rpt]
                elif not b_my:
                    msgs[:3] = [t0a.strip(), t0b + rpt, t0b + "R" + rpt]
                if not b_his and b_my:
                    msgs[3:] = [t0b + rr, t0b + "73"]
                elif b_his and not b_my:
                    msgs[3:] = [t0a + rr, t0a + "73"]
                elif not b_his and not b_my:
                    from dxm_qso import basis_call
                    t0 = "%s %s " % (basis_call(dx), basis_call(my))
                    if self.cb_bereich:             # CB-Rufzeichen haben keine Kurzform: ein Rufzeichen als <Hash>
                        t0 = t0a
                    msgs[3:] = [t0 + rr, t0 + "73"]
            ka = self.kontest()
            if getattr(self, "mode", "FT8") == "LQ8":
                # LQ8: vier Schritte – CQ · Anruf mit Locator und Rapport (Tx1) · „R + Rapport“, darin steckt
                # schon das 73 (Tx3) · 73 (Tx4). Rapporte von -26 bis +05 dB.
                from dxm_qso import lq_rapport
                r = lq_rapport(self.rptSpinBox.value())
                msgs = ["%s %s %s %s" % (dx, my, g4, r), "", "%s %s R%s" % (dx, my, r), "%s %s 73" % (dx, my), ""]
            elif ka:
                # Contest (Einstellungen → Advanced): Locator bzw. RST + Nummer statt dB-Rapport (dxm_kontest)
                from dxm_qso import std_call
                if std_call(my) and std_call(dx):
                    msgs = dxm_kontest.nachrichten(ka, dx, my, g4, self.rptSpinBox.value(),
                                                   self.kontest_austausch(), rr)
            elif self.gruss_an():
                msgs[4] = self.gruss_text()        # „Gruß statt 73“ (Kasten Automatik)
            for i, m in enumerate(msgs, 1):
                w = getattr(self, "tx%d" % i)
                if hasattr(w, "setCurrentText"):
                    w.setCurrentText(m)
                else:
                    w.setText(m)
        zusatz = str(self.E.m.get("CQZusatz", "") or "").strip().upper()
        if getattr(self, "mode", "FT8") in ("WSPR", "FST4W"):
            # Bake: Rufzeichen, Locator, Leistung in dBm (WSPR-Nachricht)
            self.tx6.setText("%s %s %d" % (my, g4, int(self.E.m.get("WSPRdBm", 37) or 37)))
        else:
            from dxm_qso import std_call
            ka = self.kontest()
            if ka and std_call(my):
                zusatz = dxm_kontest.cq_wort(self.E.c, ka)     # CQ WW / CQ TEST / CQ RU (wie genCQMsg)
            self.tx6.setText(("CQ %s %s %s" % (zusatz, my, g4)) if zusatz else ("CQ %s %s" % (my, g4)))
        if not schritt:
            return
        self.txrb6.setChecked(not dx)
        if dx:
            self.txrb1.setChecked(True)

    def doubleClickOnCall(self, browser, mods):
        """Wie MainWindow::doubleClickOnCall / processMessage: Rufzeichen, Locator, Frequenz, Rapport übernehmen."""
        pos = getattr(browser, "_klick_pos", None)
        if pos is None:
            pos = browser.viewport().mapFromGlobal(browser.cursor().pos())
        cur = browser.cursorForPosition(pos)
        cur.select(cur.LineUnderCursor)
        self.zeile_uebernehmen(cur.selectedText(), mods)

    def wasserfall_qso(self, call, df):
        """Doppelklick auf ein Rufzeichen im Wasserfall (wie WS): die letzte Nachricht dieser Station
        übernehmen wie beim Doppelklick in der Bandaktivität."""
        s = self.karte.stationen.get(call) if getattr(self, "karte", None) else None
        if not s:
            self.status("%s: keine Nachricht mehr gespeichert." % call)
            return
        line = dxm_modi.zeile(time.strftime(ZEIT, time.gmtime(s["t"])), int(s.get("snr", 0)), float(s.get("dt") or 0.0),
                              int(s.get("df", df)), s.get("mode") or self.mode, s["msg"])
        self.zeile_uebernehmen(line)

    def _zurueck_auf_frequenz(self, m, df, mode):
        """Zeile einer anderen Betriebsart, gehört vor dem Umschalten auf deren eigener Frequenz (FT8 auf 28,074 MHz,
        jetzt JS8 auf 28,078 MHz): das Funkgerät dorthin zurückstellen – sonst ginge der Ruf auf die falsche Frequenz."""
        hms = m.group(1).replace(":", "")
        for x in reversed(getattr(self, "_archiv", [])):
            if (x.get("mode") == mode and int(x.get("df", -1)) == df
                    and time.strftime("%H%M%S", time.gmtime(x.get("ts", 0) / 1000.0)) == hms):
                f = int(x.get("dial") or 0)
                if f and abs(f - int(self.dial)) > 500 and band_of(f) == band_of(int(self.dial)):
                    self._modus_wechsel_ruhe()
                    self.setze_dial(f)
                return

    def zeile_uebernehmen(self, line, mods=Qt.NoModifier):
        """Eine Zeile aus Bandaktivität / Rx-Frequenz übernehmen (Knopf „Übernehmen“ im Info-Fenster):
        Rufzeichen, Locator, Rapport, Frequenz, Periode und Tx-Schritt wie beim Doppelklick in WSJT-X."""
        line = line.replace("\u2029", " ")
        # Fahne (Bild-Platzhalter), schmale Leerzeichen und [Land] entfernen – dann wie WSJT-X auswerten
        line = line.replace("\ufffc\u2009", "").replace("\ufffc", "").replace("\u2009", "").replace("\xa0", " ")
        line = re.sub(r"\s*\[[^\]]*\]", "", line)
        # Spalte „Mode“: die Betriebsart der Zeile (FT8, LQ8, JS8 …)
        m = dxm_modi.ANZEIGE_RE.match(line.strip())
        if not m:
            return
        snr, df = int(m.group(2)), int(m.group(4))
        zm = dxm_modi.von_spalte(m.group(5), self.mode)
        msg = " ".join(re.split(r"\s{2,}", m.group(6).strip())[0].split())
        from widgets.displaytext import de_call_and_grid, GRID_RE
        call, grid = de_call_and_grid(msg)
        if zm != self.mode and zm in dxm_modi.MODI:
            self._zurueck_auf_frequenz(m, df, zm)
        if zm == "JS8":
            # JS8 ist freier Text: in den Chat wechseln statt einen QSO-Ablauf zu beginnen
            if call and call == self.my_call:
                return
            self.js8_uebernehmen(call, grid, snr, df, mods)
            return
        if not call or call == self.my_call:
            return
        sperre = self.cq_dx_gesperrt(msg)
        if sperre:
            self.cq_dx_hinweis(call, sperre)
            return
        if zm != self.mode and zm in dxm_modi.MODI:
            # mitgelesene Zeile einer anderen Betriebsart: dorthin wechseln, Frequenz und Fenster bleiben
            self.modus_setzen(zm, halten=True)
        self.dxCallEntry.setText(call)
        self.dxGridEntry.setText(grid if GRID_RE.match(grid or "") else "")
        self.rapport_setzen(snr)
        self.RxFreqSpinBox.setValue(df)
        if not self.cbHoldTxFreq.isChecked() or (mods & Qt.ShiftModifier):
            self.TxFreqSpinBox.setValue(df)
        self.genStdMsgs()
        self.karte and self.karte.markiere(call)
        self.nach_doppelklick(line, msg)

    # ---------- Empfang ----------
    def _empfang_starten(self):
        try:
            import dxm_empfang
        except Exception as e:
            log("Empfang nicht verfügbar: %s" % e)
            self.status("Empfang nicht verfügbar: %s" % e, 0)
            return
        self.melder = Melder()
        self.melder.ereignis.connect(self._ereignis)
        exe = lambda: os.environ.get("DXM_DECODER") or os.path.join(HIER, "decoder", "dxm_ft8.exe" if os.name == "nt" else "dxm_ft8")
        self.empfang = dxm_empfang.Empfaenger(exe, self.melder, log)
        self.empfang.nf_setzen(self.nfRegler.value() / 10.0)
        self.empfang.direkt = self.frei.ton
        try:
            import dxm_psk
            self.psk = dxm_psk.PskReporter(log)
        except Exception as e:
            log("PSK Reporter nicht verfügbar: %s" % e)
        self.monitorButton.setChecked(not self.cfg_bool("MonitorOFF"))
        self.monitoring = self.monitorButton.isChecked()
        self.empfang_einstellen()

    def empfang_einstellen(self):
        if not self.empfang:
            self.psk_einstellen()
            return
        self.empfang.setzen({"aktiv": self.monitoring, "geraet": self.cfg("SoundInName"), "dial": self.dial, "call": self.my_call,
                             "grid": self.my_grid, "tiefe": int(self.E.m.get("NDepth") or 3) & 3 or 3, "rx_df": self.rx_freq,
                             "tx_df": self.tx_freq, "fmax": 4000,
                             "fmin": int(self.E.m.get("WfSplit", 200) or 200) if str(self.mode).startswith("FST4") else 200,
                             "mode": self.mode, "periode": self.TRperiod, "sub": getattr(self, "submode", 0),
                             "mitlesen": self.mitlesen(),
                             "ftol": self.sbFtol.value() if self.sbFtol.isVisible() else 0,
                             "dx_call": self.dxCallEntry.text().strip().upper(),
                             "dx_grid": self.dxGridEntry.text().strip().upper(),
                             "ap": 1 if self.E.m.get("FT8AP", True) else 0, "fortschritt": self.qso_fortschritt(),
                             "mtd": 2 if self.E.m.get("FT8Beide", False) else (1 if self.E.m.get("MTD", False) else 0),
                             "mtd_param": self.mtd_parameter(),
                             "sfox": 1 if (self.hound_an() and self.E.m.get("SuperFox", True)) else 0})
        self.psk_einstellen()

    def qso_fortschritt(self):
        """Stand des QSOs wie m_QSOProgress in WSJT-X: 0 CQ (Tx6), 1 Tx1 … 5 Tx5 – für die AP-Dekodierung."""
        return {6: 0, 1: 1, 2: 2, 3: 3, 4: 4, 5: 5}.get(getattr(self, "ntx", 6), 0)

    def ap_umschalten(self, an):
        """Menü Dekodieren → „Enable AP“ (FT8): wie WSJT-X, hier aber standardmäßig an."""
        self.E.m["FT8AP"] = bool(an)
        self.E.speichern()
        self.empfang_einstellen()
        self.status("AP-Dekodierung (FT8) %s." % ("an" if an else "aus"))

    # ----- FT8-Mehrkern-Decoder (Menü Decode wie WS) -----
    MTD_GRUPPEN = {          # Schlüssel: (Aktionen in der Reihenfolge der Werte, Werte)
        "threads": (["actionMTAuto"] + ["actionMT%d" % i for i in range(1, 13)], list(range(0, 13))),
        "zyklen": (["actionDecFT8cycles1", "actionDecFT8cycles2", "actionDecFT8cycles3"], [1, 2, 3]),
        "rx_empf": (["actionRXfLow", "actionRXfMedium", "actionRXfHigh"], [1, 2, 3]),
        "empf": (["actionFT8SensMin", "actionlowFT8thresholds", "actionFT8subpass"], [1, 2, 3]),
    }
    MTD_VORGABE = {"threads": 0, "zyklen": 3, "rx_empf": 2, "empf": 3}

    def mtd_parameter(self):
        p = {}
        for k, v in self.MTD_VORGABE.items():
            try:
                p[k] = int(self.E.m.get("MTD_" + k, v))
            except (TypeError, ValueError):
                p[k] = v
        p["breit_dx"] = bool(self.E.m.get("MTD_breit_dx", False))
        p["dupes_aus"] = bool(self.E.m.get("MTD_dupes_aus", True))
        return p

    def _frei_knopf(self):
        """Knopf „Frei“ rechts neben der Tx-Frequenz: ruhigste Lücke suchen (dxm_qso.freie_stelle)."""
        from PyQt5.QtWidgets import QHBoxLayout
        lay = getattr(self, "verticalLayout_14", None)
        if lay is None or lay.indexOf(self.TxFreqSpinBox) < 0:
            return
        i = lay.indexOf(self.TxFreqSpinBox)
        lay.removeWidget(self.TxFreqSpinBox)
        zeile = QHBoxLayout()
        zeile.setSpacing(3)
        zeile.setContentsMargins(0, 0, 0, 0)
        zeile.addWidget(self.TxFreqSpinBox, 1)
        self.freiButton = QPushButton("Frei")
        self.freiButton.setObjectName("freiButton")
        self.freiButton.setFixedWidth(42)
        self.freiButton.setToolTip("Freie Stelle suchen: die ruhigste 50-Hz-Lücke der letzten Minuten,\n"
                                   "1500–2400 Hz (mit Split „Fake It“/„Rig“ 300–2700 Hz). Setzt Tx dorthin und Hold Tx Freq.\n"
                                   "Rx geht mit, solange kein QSO läuft (im QSO bleibt Rx auf der Gegenstation).")
        self.freiButton.clicked.connect(self.freie_stelle)
        zeile.addWidget(self.freiButton)
        lay.insertLayout(i, zeile)

    def _mtd_menue(self):
        """Decode → „Use multithreaded FT8 decoder“ und Decode → Parameters wie in WS 3.2.1.

        Der Mehrkern-Decoder ist jt9 -8 -M aus der WS- bzw. WSJT-X-Installation (ab WSJT-X 3.0).
        Fehlt er oder läuft er nicht, dekodiert der eigene Decoder wie bisher."""
        haupt = getattr(self, "actionUse_multithreaded_FT8_decoder", None)
        if haupt is None:
            return
        haupt.setCheckable(True)
        haupt.setChecked(bool(self.E.m.get("MTD", False)))
        haupt.setToolTip("FT8 mit dem Mehrkern-Decoder aus WS/WSJT-X (jt9 -M): verteilt die Dekodierung auf\n"
                         "mehrere Prozessorkerne und dekodiert in bis zu drei Durchgängen. Braucht eine installierte\n"
                         "WS- oder WSJT-X-Version ab 3.0. Fehlt sie, dekodiert der eigene Decoder wie bisher.")
        haupt.toggled.connect(self.mtd_umschalten)
        # Beide Decoder zugleich: steht direkt darunter und geht vor
        beide = QAction("Beide FT8-Decoder zugleich (findet am meisten)", self, checkable=True)
        beide.setObjectName("actionBeideDecoder")
        beide.setChecked(bool(self.E.m.get("FT8Beide", False)))
        beide.setToolTip("Der eigene Decoder und der Mehrkern-Decoder aus WS/WSJT-X dekodieren jede Periode gleichzeitig;\n"
                         "jede Nachricht erscheint einmal. Der eigene findet auf vollem Band mehr, der Mehrkern-Decoder\n"
                         "einzelne sehr schwache CQ-Rufer – zusammen finden sie am meisten. Braucht mehr Rechenleistung\n"
                         "und eine installierte WS- oder WSJT-X-Version ab 3.0; fehlt sie, dekodiert der eigene allein.")
        beide.toggled.connect(self.beide_umschalten)
        self.actionBeideDecoder = beide
        for m in self.findChildren(QMenu):
            akt = m.actions()
            if haupt in akt:
                i = akt.index(haupt)
                m.insertAction(akt[i + 1] if i + 1 < len(akt) else None, beide)
                break
        p = self.mtd_parameter()
        for k, (namen, werte) in self.MTD_GRUPPEN.items():
            grp = QActionGroup(self)
            grp.setExclusive(True)
            for n, v in zip(namen, werte):
                a = getattr(self, n, None)
                if a is None:
                    continue
                grp.addAction(a)
                a.setCheckable(True)
                a.setChecked(v == p[k])
                a.triggered.connect(lambda _=False, k=k, v=v: self._mtd_setzen(k, v))
        tipps = {"actionFT8SensMin": "Normale Schwellen, ohne Zusatzdurchgang (schnell, wenig Fehldecodes)",
                 "actionlowFT8thresholds": "Niedrigere Schwellen: mehr schwache Signale",
                 "actionFT8subpass": "Niedrigere Schwellen und Zusatzdurchgang: die meisten Decodes (Vorgabe)",
                 "actionRXfLow": "Empfindlichkeit um die Rx-Frequenz: niedrig",
                 "actionRXfMedium": "Empfindlichkeit um die Rx-Frequenz: mittel (Vorgabe)",
                 "actionRXfHigh": "Empfindlichkeit um die Rx-Frequenz: hoch (mehr schwache Antworten, mehr Fehldecodes)",
                 "actionMTAuto": "Anzahl der Kerne automatisch – ein bis drei Kerne bleiben für das Programm frei"}
        for n, t in tipps.items():
            a = getattr(self, n, None)
            if a is not None:
                a.setToolTip(t)
        for n, k in (("actionFT8WidebandDXCallSearch", "breit_dx"), ("actionHide_FT8_dupe_messages", "dupes_aus")):
            a = getattr(self, n, None)
            if a is None:
                continue
            a.setCheckable(True)
            a.setChecked(p[k])
            a.toggled.connect(lambda an, k=k: self._mtd_setzen(k, bool(an)))
        breit = getattr(self, "actionFT8WidebandDXCallSearch", None)
        if breit is not None:
            breit.setToolTip("Sucht das DX-Rufzeichen auf dem ganzen Band, nicht nur um die Rx-Frequenz")
        # „Decoder start“ steuert in WS, wann im Live-Betrieb dekodiert wird. Hier wird die fertige Periode
        # auf einmal dekodiert (immer bis zum Periodenende), darum ausgeblendet.
        start = getattr(self, "menuDecoder_start", None)
        if start is not None:
            start.menuAction().setVisible(False)
        menue = getattr(self, "menuParameters", None)
        if menue is not None:
            an = lambda *_: menue.setEnabled(haupt.isChecked() or beide.isChecked())
            an()
            haupt.toggled.connect(an)
            beide.toggled.connect(an)

    def _sfox_menue(self):
        """Dekodieren → SuperFox: im Hound-Betrieb mitlesen (Vorgabe an) und die Fox online prüfen (Vorgabe an)."""
        haupt = getattr(self, "actionUse_multithreaded_FT8_decoder", None)
        menue = None
        if haupt is not None:
            for m in self.findChildren(QMenu):
                if haupt in m.actions():
                    menue = m
                    break
        if menue is None:
            return
        menue.addSeparator()
        a = QAction("SuperFox lesen (im Hound-Betrieb)", self, checkable=True)
        a.setObjectName("actionSuperFox")
        a.setChecked(bool(self.E.m.get("SuperFox", True)))
        a.setToolTip("Viele DX-Expeditionen senden im SuperFox-Verfahren: ein breites Signal ab 750 Hz, das bis zu neun\n"
                     "Anrufern zugleich antwortet. Im Hound-Betrieb (Knopf H) liest das Programm solche Sendungen mit –\n"
                     "in der 1. Periode, wenn die Fox sendet. Gerufen wird wie gewohnt in FT8.")
        a.toggled.connect(lambda an: self._sfox_schalter("SuperFox", an))
        menue.addAction(a)
        self.actionSuperFox = a
        b = QAction("SuperFox: Fox-Station online prüfen", self, checkable=True)
        b.setObjectName("actionSuperFoxPruefen")
        b.setChecked(bool(self.E.m.get("SuperFoxPruefen", True)))
        b.setToolTip("Jede SuperFox-Sendung trägt eine Prüfzahl. Wie WSJT-X fragt das Programm bei www.9dx.cc nach, ob sie zu\n"
                     "dieser Station und Zeit gehört – so fällt ein Pirat auf. Übertragen werden Rufzeichen der Fox, Zeit und\n"
                     "Prüfzahl. Ohne Internet oder abgeschaltet: keine Prüfung, gelesen wird trotzdem.")
        b.toggled.connect(lambda an: self._sfox_schalter("SuperFoxPruefen", an))
        menue.addAction(b)
        self.actionSuperFoxPruefen = b

    def _sfox_schalter(self, name, an):
        self.E.m[name] = bool(an)
        self.E.speichern()
        self.empfang_einstellen()
        if name == "SuperFox":
            self.status("SuperFox lesen: %s." % ("an" if an else "aus"))

    def _mtd_setzen(self, k, v):
        self.E.m["MTD_" + k] = v
        self.E.speichern()
        self.empfang_einstellen()

    def beide_umschalten(self, an):
        """Dekodieren → „Beide FT8-Decoder zugleich“: eigener Decoder und Mehrkern-Decoder dekodieren jede Periode."""
        self.E.m["FT8Beide"] = bool(an)
        self.E.speichern()
        self.empfang_einstellen()
        if an and not dxm_modi.jt9_mtd():
            self.status("Beide Decoder: kein Mehrkern-Decoder gefunden (WS oder WSJT-X ab 3.0) – es dekodiert der eigene allein.", 15000)
        else:
            self.status("Beide FT8-Decoder zugleich: %s." % ("an" if an else "aus"))

    def mtd_umschalten(self, an):
        self.E.m["MTD"] = bool(an)
        self.E.speichern()
        self.empfang_einstellen()
        if an:
            import dxm_modi
            prog = dxm_modi.jt9_mtd()
            if prog:
                self.status("FT8: Mehrkern-Decoder an (%s)." % prog)
            else:
                self.status("FT8: Mehrkern-Decoder an – aber kein jt9 mit Mehrkern-Decoder gefunden (WS oder "
                            "WSJT-X ab 3.0). Es dekodiert weiter der eigene Decoder.")
        else:
            self.status("FT8: eigener Decoder.")

    def psk_einstellen(self):
        if self.psk:
            self.psk.setzen(self.cfg_bool("PSKReporter"), self.cfg_bool("PSKReporterTCPIP"), self.ham_call, self.my_grid,
                            self.E.m.get("Antenne", ""), "DX Expedition v" + VERSION, self._psk_rig())

    def _psk_rig(self):
        """Funkgerät für PSK Reporter: eigener Text oder der Funkgerätename aus den CAT-Einstellungen."""
        r = (self.E.m.get("PSKRig") or "").strip()
        if not r:
            r = self.cfg("Rig") or ""
            r = "" if r in ("None", "Keines", "") else r
        return r

    def _ereignis(self, art, d):
        try:
            if art == "eigen_decode":
                self.decode(d)
                if d.get("mode") == "FT8" and "." in d.get("msg", "") and self.hound_an():
                    p = FOX_PRUEFZAHL.match(d["msg"].strip())     # herkömmliche Fox: „K8R.920749“
                    if p:
                        self.sfox_pruefen({"t0": d["ts"] / 1000.0, "call": p.group(1), "zahl": p.group(2)})
            elif art == "eigen_falsch" and self.kontest() and (d.get("msg", "").startswith("TU; ") or "/R" in d.get("msg", "")):
                self.decode(d)          # Contest: „TU; …“ und /R (Rover) sind echt – der Decoder kennt den Modus nicht
            elif art == "eigen_falsch":
                self.stationen.neu(d, band_of(int(d.get("dial") or self.dial)), falsch=True)
            elif art == "audio":
                self.pegel = d.get("pegel", -99)
                if self.monitoring:
                    v = max(0.0, self.pegel + 90.3) if self.pegel > -99 else 0
                    self.signal_meter_widget.setValue(v, v)
                if self.wide:
                    self.wide.audio(d)
                    self.wfNeu.audio(d)
                self._nf_anzeige(d.get("clip", 0))
            elif art == "empfang":
                self._empfang_status(d)
            elif art == "sfox_pruefzahl":
                self.sfox_pruefen(d)               # SuperFox: Prüfzahl der Fox nachfragen
            elif art == "sfox_ergebnis":
                self.sfox_ergebnis(d)
            elif art == "fertig":
                self._dekodiert_t0 = d.get("t0")   # Dekodierung dieser Periode abgeschlossen
                self._cq_aufraeumen()
        except Exception:
            log("Fehler: " + traceback.format_exc())

    def _empfang_status(self, d):
        ok = d.get("laeuft") and self.monitoring
        if d.get("fehler"):
            self.tx_status_label.setText(" Kein Ton ")
            self.tx_status_label.setStyleSheet("QLabel{color: #ffffff; background-color: #ff0000}")
            self.tx_status_label.setToolTip(d["fehler"])
        elif ok:
            self.tx_status_label.setText(self.tr("Receiving"))
            self.tx_status_label.setStyleSheet("QLabel{color: #000000; background-color: #00ff00}")
        else:
            self.tx_status_label.setText("")
            self.tx_status_label.setStyleSheet("QLabel{color: #000000; background-color: #00ff00}")
        self.readFreq.setStyleSheet(self.readFreq.styleSheet().replace("background-color: white", "background-color: #00ff00") if ok else
                                    self.readFreq.styleSheet().replace("background-color: #00ff00", "background-color: white"))
        self.ndecodes_label.setText(str(d.get("decodes", 0)))

    def eigenes_echo(self, d, per):
        """Das eigene Sendesignal, das der Empfang mitgehört hat (z. B. „CQ DN9REH JN59“ mit +34 dB in
        derselben Periode, in der gesendet wurde). WSJT-X dekodiert eigene Sendeperioden nicht –
        solche Zeilen sahen aus, als würde man gerufen, und gingen sonst sogar an PSK Reporter."""
        my = self.my_call
        if not my:
            return False
        from widgets.displaytext import de_call_and_grid
        call, _ = de_call_and_grid(d["msg"])
        if (call or "").upper() != my.upper():
            return False
        for t, _msg, _dial, _f in reversed(getattr(self, "_gesendet", [])[-20:]):
            if int(t // self.TRperiod) == per:
                return True
        return False

    def decode(self, d):
        ts = d["ts"] / 1000.0
        per = int(ts // self.TRperiod)
        zm = d.get("mode") or self.mode
        aktiv = zm == self.mode                 # sonst: mitgelesene Zeile einer anderen Betriebsart
        js = zm == "JS8"
        if zm == "LQ8" and d.get("osd"):
            grund = self._lq_zweifelhaft(d)
            if grund:                           # vermutlich eine Falschdekodierung: nur unter Stationen → False Decodes
                log("LQ8: unsichere Dekodierung nicht angezeigt (%s): %s" % (grund, d["msg"]))
                self.stationen.neu(d, band_of(int(d.get("dial") or self.dial)), falsch=True)
                return
        if js and d.get("js8") and self.js8_rahmen(d) is False:
            return                              # dieselbe Sendung zweimal dekodiert
        if self.eigenes_echo(d, per):
            log("Eigenes Sendesignal mitgehört, nicht angezeigt: %s (%+d dB)" % (d["msg"], d["snr"]))
            return
        # zuletzt gehörtes SNR jeder Station – für den Rapport, der tatsächlich gesendet wird
        from widgets.displaytext import de_call_and_grid
        _c, _g = de_call_and_grid(d["msg"])
        if _c and not d.get("low_confidence") and aktiv:
            self.__dict__.setdefault("_snr_von", {})[_c.upper()] = (ts, int(d["snr"]))
            self.__dict__.setdefault("_zuletzt_von", {})[_c.upper()] = (time.time(), d["msg"])   # für die CQ-DX-Sperre
            # Rapport für die aktuelle Gegenstation laufend nachführen, solange er noch nicht gesendet ist
            # (Tx1–Tx3) – so steht in Tx2/Tx3 der Wert, mit dem sie gerade gehört wird. Ist er einmal
            # gesendet, bleibt er bei Wiederholungen gleich (wie WSJT-X).
            _q = getattr(self, "qso", None) or {}
            if (not js and _c.upper() == self.dxCallEntry.text().strip().upper() and self.rapport_auto()
                    and getattr(self, "ntx", 6) in (1, 2, 3) and int(d["snr"]) != self.rptSpinBox.value()
                    and not (_q.get("call") == _c.upper() and _q.get("rpt_raus"))):
                n = self.ntx
                self.rptSpinBox.blockSignals(True)
                self.rptSpinBox.setValue(max(-30, min(49, int(d["snr"]))))
                self.rptSpinBox.blockSignals(False)
                self.genStdMsgs(schritt=False)
                self._naechste(n)
        band = band_of(int(d.get("dial") or self.dial))
        self._archiv_merken(d, band)
        self.statistik.neu(d, band)
        self._zeile_zeigen(d, band)
        # Logbuchprogramme (UDP) und der QSO-Ablauf bekommen nur die gewählte Betriebsart; JS8 ist freier Text
        if aktiv and not js:
            if getattr(self, "udp", None):
                self.udp.decode(d)
            try:
                self.auto_seq(d)
            except Exception as e:
                log("Auto-Seq: %s" % e)
        self._decode_rest(d, band, ts, per)

    def _zeile_zeigen(self, d, band, rechts=True, links_auch=True):
        """Eine Dekodierung in Bandaktivität / Rx-Frequenz schreiben (auch beim Wiederherstellen)."""
        ts = d["ts"] / 1000.0
        per = int(ts // self.TRperiod)
        hhmmss = time.strftime(ZEIT, time.gmtime(ts))
        line = dxm_modi.zeile(hhmmss, d["snr"], d["dt"], d["df"], d.get("mode") or self.mode, d["msg"])
        if links_auch:
            self._zeile_links(d, band, per, line)
        if not rechts:
            return
        self._zeile_rechts(d, band, line)

    def _zeile_links(self, d, band, per, line):
        links = self.decodedTextBrowser
        if (self.last_period is not None and per < self.last_period
                and float(d.get("tempo") or self.TRperiod) != float(self.TRperiod)):
            per = self.last_period              # JS8 in anderer Geschwindigkeit (anderer Takt): kein Sprung zurück
        if per != self.last_period:
            self.last_period = per
            self.alert_types = set()
            self._kopf_offen = None
            links.periode_neu()                     # „neueste oben“: die neue Periode beginnt ganz oben
            if self.cfg_bool("InsertBlank", True):
                t = datetime.fromtimestamp(per * self.TRperiod, timezone.utc)
                if self.cfg_bool("DetailedBlank", True):
                    sp = "------ %s - %s UTC - %s - %s ------" % (t.strftime("%Y-%m-%d"), t.strftime("%H:%M:%S"), band, self.mode)
                else:
                    sp = "----------"
                self._kopf_offen = sp               # Trennzeile erst mit der ersten Zeile, die auch erscheint
            links.new_period()
        if (not self._zeile_versteckt(d, band) and not self._cq_filter_weg(d["msg"])   # Menü Filter / „nur CQ“
                and not self._cq_veraltet(d) and not self._js8_hb_weg(d)):
            if getattr(self, "_kopf_offen", None):
                links.insertLineSpacer(self._kopf_offen)
                self._kopf_offen = None
            links.displayDecodedText(line, d, band, self.mode)

    def _zeile_rechts(self, d, band, line):
        my = self.my_call
        to_me = my and my in d["msg"].replace("<", " ").replace(">", " ").split()
        j = d.get("js8") or {}
        if j:
            # JS8: alle Rahmen einer Nachricht an mich (nur der erste trägt mein Rufzeichen), dazu im JS8-Betrieb
            # alles von der gewählten Station
            dx = self.dxCallEntry.text().strip().upper()
            to_me = bool(j.get("fuer_mich")) or (self.mode == "JS8" and bool(dx) and j.get("von") == dx)
        # Einstellung „RxNurMich“ (Vorgabe an): rechts stehen nur Nachrichten, die mein Rufzeichen enthalten,
        # also wer mich ruft bzw. mit mir im QSO ist. Was die Gegenstation an andere sendet (ihr CQ, ihr QSO
        # mit einer anderen Station), gehört nicht dazu – das steht links in der Bandaktivität.
        # Aus: wie WSJT-X – zusätzlich alles bei der Rx-Frequenz (±10 Hz) und die Gegenstation aus „DX Call“,
        # solange mit ihr ein QSO läuft (Tx eingeschaltet oder QSO noch nicht im Log).
        if to_me:
            zeigen = True
        elif self.E.m.get("RxNurMich", True):
            zeigen = False
        else:
            zeigen = abs(d["df"] - self.rx_freq) <= 10 or self._qso_partner_zeile(d["msg"])
        if zeigen:
            self.decodedTextBrowser2.displayDecodedText(line, d, band, self.mode)

    # ---------- LQ8: unsichere Dekodierungen nachprüfen ----------
    def _lq_zweifelhaft(self, d):
        """LQ8-Nachricht, die erst die gründliche Suche des Decoders gefunden hat: Passt sie zu einer echten Station?
        Falschdekodierungen bestehen aus zufälligen Zeichen – das Rufzeichen gehört dann meist zu keinem Land, oder
        der Locator liegt weit neben dem Land. Rückgabe: Grund als Text, oder "" wenn nichts dagegen spricht."""
        from widgets.displaytext import de_call_and_grid, GRID_RE, lq_sammel
        msg = d["msg"]
        my = (self.my_call or "").upper()
        w = msg.replace("<", " ").replace(">", " ").split()
        call, grid = de_call_and_grid(msg)
        call = (call or "").upper()
        if not call or not dxm_cty.ist_rufzeichen(call):
            return "kein Rufzeichen erkennbar"
        grid = grid if GRID_RE.match(grid or "") and grid != "RR73" else ""
        if dxm_cty.phantom_anrufer(self.cty, call, grid):
            return "Rufzeichen ohne Land" if not self.cty.lookup(call) else "Locator passt nicht zum Land"
        if grid:
            return ""
        # ohne Locator (R + Rapport, 73, Sammelantwort): wenigstens eine der beteiligten Stationen muss bekannt sein
        sammel = lq_sammel(msg)
        beteiligt = set([call] + ([z for z, _ in sammel[1]] if sammel else w[:1]))
        bekannt = set(k for k, v in self.stationen.daten.items() if not v.get("falsch"))
        bekannt |= {my, self.dxCallEntry.text().strip().upper()}
        if not (beteiligt & bekannt - {""}):
            return "keine der Stationen bisher gehört"
        return ""

    # ---------- Mitlesen: Zähler je Betriebsart, JS8-Heartbeats ----------
    def _modi_zaehler(self):
        """Statuszeile: „FT8 24 · LQ8 3 · JS8 5“ – Stationen je Betriebsart in den letzten zwei Minuten auf diesem
        Band. Nur zu sehen, wenn mehr als eine Betriebsart dekodiert wird."""
        self._modi_zaehler_t = time.time()
        lab = getattr(self, "modi_label", None)
        if lab is None:
            return
        modi = [m for m in dxm_modi.GLEICHER_TAKT if m == self.mode or m in self.mitlesen()]
        if self.mode not in dxm_modi.GLEICHER_TAKT or len(modi) < 2:
            lab.hide()
            return
        from widgets.displaytext import de_call_and_grid
        jetzt = dxm_zeit.jetzt() * 1000.0
        band = band_of(int(self.dial))
        wer = {m: set() for m in modi}
        for x in reversed(getattr(self, "_archiv", [])[-1500:]):
            if jetzt - x.get("ts", 0) > 120000:
                break
            m = x.get("mode") or "FT8"
            if m not in wer or x.get("band") != band or x.get("low_confidence"):
                continue
            call, _g = de_call_and_grid(x.get("msg", ""))
            wer[m].add(call or "?%d" % (int(x.get("df", 0)) // 20))     # ohne Rufzeichen: je Frequenz einmal
        text = " " + " \u00b7 ".join("%s %d" % (m, len(wer[m])) for m in modi) + " "
        if lab.text() != text:
            lab.setText(text)
        if QMainWindow.statusBar(self).currentMessage():
            lab.setAttribute(Qt.WA_WState_ExplicitShowHide, False)     # erscheint, sobald die Meldung weg ist
        else:
            lab.show()

    def _js8_hb_weg(self, d):
        """Menü Filter → „JS8-Heartbeats ausblenden“: True, wenn die Zeile nicht erscheinen soll (Lebenszeichen und
        die Antworten darauf). Was an mich geht, bleibt immer sichtbar."""
        j = d.get("js8")
        if not j or not self.E.m.get("JS8HeartbeatsAus", False) or j.get("fuer_mich"):
            return False
        if j.get("heartbeat") and not j.get("cq"):
            return True
        return str(j.get("kommando") or "").startswith("HEARTBEAT")

    def js8_hb_umschalten(self, an):
        self.E.m["JS8HeartbeatsAus"] = bool(an)
        self.E.speichern()
        self.status("JS8-Heartbeats werden ausgeblendet." if an else "JS8-Heartbeats werden angezeigt.", 6000)

    # ---------- Menü Filter: auf diesem Band gearbeitete Stationen ausblenden (wie WSJT-X Improved) ----------
    def gearbeitet_aus(self):
        """Filter an und nicht mit „BP“ (Filter umgehen) aufgehoben."""
        return bool(self.E.m.get("GearbeiteteAus", True)) and not self.cbBypass.isChecked()

    def gearbeitet_verstecken(self, call, band, mode="", msg=""):
        """True, wenn diese Station nicht erscheinen soll: schon auf diesem Band gearbeitet (je Betriebsart, wenn das
        auch für die Farben gilt). Immer sichtbar bleiben Nachrichten mit meinem Rufzeichen und die Gegenstation
        im laufenden QSO."""
        if not call or not band or not self.gearbeitet_aus():
            return False
        if msg:
            if self.my_call and self.my_call in msg.replace("<", " ").replace(">", " ").split():
                return False
            if self._qso_partner_zeile(msg):
                return False
        mode = (mode or self.mode) if self.cfg_bool("HighlightByMode", True) else ""
        return self.logbook.gearbeitet(call, band, mode)

    def _zeile_versteckt(self, d, band):
        from widgets.displaytext import de_call_and_grid
        call, _g = de_call_and_grid(d["msg"])
        return self.gearbeitet_verstecken(call, band, d.get("mode") or self.mode, d["msg"])

    def _log_neu(self, r):
        """QSO aus der Log-Datei (z. B. von WSJT-X geloggt): für „schon gearbeitet“ berücksichtigen."""
        self.logbook.add(r.get("CALL", ""), r.get("GRIDSQUARE", ""), r.get("BAND", ""), r.get("SUBMODE") or r.get("MODE", ""),
                         wann=dxm_log.adif_zeit(r) or None)
        self._gearbeitet_neu_zeigen()

    def _gearbeitet_neu_zeigen(self, bandaktivitaet=False):
        """Nach einem neuen QSO: Stationen und Karte gleich ohne die Gearbeiteten zeigen. Beim Umschalten des
        Filters auch die Bandaktivität neu aufbauen (nach einem QSO bleiben dort die geschriebenen Zeilen stehen)."""
        self._dxe_neu_zeichnen(listen=False)
        if bandaktivitaet:
            self.bandaktivitaet_neu()

    def bandaktivitaet_neu(self):
        """Bandaktivität aus dem bisher Gehörten (aktuelles Band) neu schreiben, damit ein umgeschalteter Filter
        oder die Reihenfolge sofort gilt. Was mit „Erase“ oder beim Bandwechsel gelöscht wurde, kommt nicht wieder."""
        ab = getattr(self, "_geloescht_ts", 0)
        band = band_of(int(self.dial or 0))
        liste = [x for x in getattr(self, "_archiv", []) if x.get("ts", 0) >= ab
                 and (x.get("band") or band_of(int(x.get("dial") or self.dial or 0))) == band][-1500:]
        typen = set(getattr(self, "alert_types", set()))
        self._cq_besetzt = self._cq_besetzt_rechnen(liste) if self.nur_cq_an() else {}
        self._cq_neu_t = time.time()
        b = self.decodedTextBrowser
        b.setUpdatesEnabled(False)
        b.still = True                              # beim Neuaufbau keine CQ-Effekte
        try:
            b.leeren()
            self.last_period = None
            self._bandaktivitaet_fuellen(liste, band, rechts=False)
        finally:
            b.still = False
            b.setUpdatesEnabled(True)
        self.alert_types = typen
        sb = b.verticalScrollBar()
        sb.setValue(0 if b.oben else sb.maximum())

    def _bandaktivitaet_fuellen(self, liste, band, rechts=True):
        """Viele Dekodierungen auf einmal in die (leere) Bandaktivität schreiben. Bei „neueste oben“ werden die
        Perioden von neu nach alt hinten angehängt – das ist viel schneller, als jede Zeile oben einzufügen."""
        b = self.decodedTextBrowser
        if not b.oben or not b.document().isEmpty():
            for d in liste:
                try:
                    self._zeile_zeigen(d, band, rechts=rechts)
                except Exception as e:
                    log("Bandaktivität füllen: %s" % e)
                    break
            return
        if rechts:                                  # rechts (Rx-Frequenz) bleibt in der Zeitfolge
            for d in liste:
                try:
                    self._zeile_zeigen(d, band, rechts=True, links_auch=False)
                except Exception as e:
                    log("Rx-Frequenz füllen: %s" % e)
                    break
        plen = float(self.TRperiod or 15)
        gruppen = []
        for d in liste:
            per = int(d["ts"] / 1000.0 // plen)
            if not gruppen or gruppen[-1][0] != per:
                gruppen.append((per, []))
            gruppen[-1][1].append(d)
        doc = b.document()
        neueste = None
        b.oben = False                              # vorübergehend anhängen
        try:
            for i, (per, zeilen) in enumerate(reversed(gruppen)):
                for d in zeilen:
                    self._zeile_zeigen(d, band, rechts=False)
                if i == 0:
                    neueste = (0 if doc.isEmpty() else doc.blockCount(), self.last_period, getattr(self, "_kopf_offen", None))
        except Exception as e:
            log("Bandaktivität füllen: %s" % e)
        finally:
            b.oben = True
        b._einf = None
        if neueste:
            n, self.last_period, self._kopf_offen = neueste
            if n:                                   # weitere Zeilen dieser Periode kommen unter ihre letzte Zeile
                from PyQt5.QtGui import QTextCursor
                c = QTextCursor(doc.findBlockByNumber(n - 1))
                c.movePosition(QTextCursor.EndOfBlock)
                b._einf = c
        b._unten_kuerzen()
        b.verticalScrollBar().setValue(0)

    # ---------- Menü Ansicht → Band Buttons / VHF / UHF Buttons (wie WS) ----------
    def _band_frequenz(self, band):
        """Bandknopf: Arbeitsfrequenz der eingestellten Betriebsart auf diesem Band (wie WSJT-X), sonst FT8."""
        import dxm_modi
        return dxm_modi.frequenz(getattr(self, "mode", "FT8"), band) or FT8_FREQ[band]

    def _bandliste_fuellen(self):
        """Bandliste: je Band die Arbeitsfrequenz, darunter weitere Frequenzen der Betriebsart (Einstellungen → Frequenzen)."""
        import dxm_frequenzen
        cb = self.bandComboBox
        cb.blockSignals(True)
        cb.clear()
        mode = getattr(self, "mode", "FT8")
        for b in FT8_FREQ:
            cb.addItem(b)
            cb.setItemData(cb.count() - 1, b, Qt.UserRole + 1)
            try:
                extra = dxm_frequenzen.weitere(mode, b, self._band_frequenz(b))
            except Exception:
                extra = []
            for e in extra:
                f = e["f"]
                text = "%s  %d.%03d.%02d" % (b, f // 1000000, (f // 1000) % 1000, (f % 1000) // 10)
                if e["text"]:
                    text += "  " + e["text"]
                cb.addItem(text, f)
                cb.setItemData(cb.count() - 1, b, Qt.UserRole + 1)
                tipp = "%s %s MHz" % (e["mode"], dxm_frequenzen.mhz_text(f))
                if e["text"]:
                    tipp += " – " + e["text"]
                cb.setItemData(cb.count() - 1, tipp, Qt.ToolTipRole)
        cb.blockSignals(False)
        if getattr(self, "dial", None):
            self._bandliste_zeigen(band_of(self.dial))

    def _bandliste_zeigen(self, b):
        cb = self.bandComboBox
        i = cb.findData(int(self.dial or 0)) if getattr(self, "dial", None) else -1
        if i < 0:
            i = cb.findText(b)
        if i >= 0:
            cb.setCurrentIndex(i)

    def _bandliste_gewaehlt(self, i):
        f = self.bandComboBox.itemData(i)
        if f:
            self.setze_dial(int(f))
        else:
            self.setze_dial(self._band_frequenz(self.bandComboBox.itemText(i)))

    def _band_knoepfe_menue(self):
        m = self.E.m
        # zweite Reihe ohne Lücken: 6, 4, 2, 70 links unter 160, 80, 60, 40
        from PyQt5.QtWidgets import QGridLayout
        for lay in self.findChildren(QGridLayout):
            if lay.indexOf(self.pb144) >= 0:
                for spalte, n in enumerate(VHF_KNOPF):
                    w = getattr(self, n)
                    lay.removeWidget(w)
                    lay.addWidget(w, 1, spalte)
                for n in VHF_BTN:
                    if n not in VHF_KNOPF:
                        lay.removeWidget(getattr(self, n))
                break
        for name, key, vorgabe in (("actionBand_Buttons", "BandKnoepfe", True), ("actionVHF_UHF_Buttons", "VHFKnoepfe", False)):
            a = getattr(self, name, None)
            if a is None:
                continue
            a.setCheckable(True)
            a.setChecked(bool(m.get(key, vorgabe)))
            a.toggled.connect(lambda an, key=key: (self.E.m.__setitem__(key, bool(an)), self.E.speichern(), self._band_knoepfe_zeigen()))
        a = getattr(self, "actionBand_Buttons", None)
        if a is not None:
            a.setToolTip("Reihe mit den Bandknöpfen 160 … 70 ein- oder ausblenden")
        v = getattr(self, "actionVHF_UHF_Buttons", None)
        if v is not None:
            v.setToolTip("Zweite Reihe mit 6 m, 4 m, 2 m und 70 cm ein- oder ausblenden")
        self._band_knoepfe_zeigen()

    def _band_knoepfe_zeigen(self):
        m = self.E.m
        hf, vhf = bool(m.get("BandKnoepfe", True)), bool(m.get("VHFKnoepfe", False))
        for n in BAND_BTN:
            getattr(self, n).setVisible(hf)
        for n in VHF_BTN:
            getattr(self, n).setVisible(vhf and n in VHF_KNOPF)

    CQ_EFFEKTE = [("aus", "Aus"), ("aufleuchten", "Aufleuchten"), ("pulsieren", "Pulsieren"), ("lauflicht", "Lauflicht")]

    def _cq_effekt_menue(self):
        """Menü Ansicht → Effekt, wenn jemand CQ ruft (Bandaktivität): neue CQ-Zeilen leuchten kurz auf."""
        menue = self.menuView.addMenu("Effekt, wenn jemand CQ ruft")
        menue.setToolTipsVisible(True)
        grp = QActionGroup(self)
        wahl = self.E.m.get("CQEffekt", "aufleuchten")
        if wahl not in dict(self.CQ_EFFEKTE):
            wahl = "aufleuchten"
        tips = {"aus": "Kein Effekt",
                "aufleuchten": "Neue CQ-Zeilen leuchten hell auf und werden in gut einer Sekunde wieder normal",
                "pulsieren": "Neue CQ-Zeilen pulsieren dreimal",
                "lauflicht": "Ein Lichtstreifen läuft einmal über neue CQ-Zeilen"}
        self._cq_effekt_aktionen = {}
        for k, n in self.CQ_EFFEKTE:
            a = menue.addAction(n)
            a.setCheckable(True)
            a.setToolTip(tips[k])
            grp.addAction(a)
            a.setChecked(k == wahl)
            a.triggered.connect(lambda _=False, k=k: self.cq_effekt_setzen(k))
            self._cq_effekt_aktionen[k] = a
        self.decodedTextBrowser.effekt = wahl

    def cq_effekt_setzen(self, k):
        self.E.m["CQEffekt"] = k
        self.E.speichern()
        b = self.decodedTextBrowser
        b.effekte_stoppen()
        b.effekt = k
        b.effekt_vorfuehren()                       # gleich an den neuesten CQ-Zeilen zeigen

    def neueste_oben_umschalten(self, an):
        self.E.m["NeuesteOben"] = bool(an)
        self.E.speichern()
        self.decodedTextBrowser.neueste_oben(an)
        self.bandaktivitaet_neu()

    def _filter_menue(self):
        """Menü Filter aus WSJT-X Improved: angeschlossen ist „auf diesem Band gearbeitete Stationen ausblenden“,
        dazu „nur CQ“ und „BP“ (Filter umgehen). Die übrigen Punkte hatten keine Funktion und sind ausgeblendet."""
        menue = getattr(self, "menuFilters", None)
        a = getattr(self, "actionHideB4", None)
        if menue is None or a is None:
            return
        menue.setTitle("Filter")
        for x in menue.actions():
            if x is not a:
                x.setVisible(False)
        a.setText("Auf diesem Band gearbeitete Stationen ausblenden")
        a.setToolTip("Stationen, die auf diesem Band schon im Log stehen (wie bei den Farben je Betriebsart),\n"
                     "erscheinen nicht mehr in Bandaktivität, Stationen, Karte und Wasserfall\n"
                     "und lösen keinen Ton aus. Wer dich ruft und deine Gegenstation im laufenden QSO bleiben sichtbar.\n"
                     "„BP“ unten links hebt den Filter kurz auf.")
        menue.setToolTipsVisible(True)
        a.setCheckable(True)
        a.setChecked(bool(self.E.m.get("GearbeiteteAus", True)))
        a.toggled.connect(self.gearbeitet_umschalten)
        self.cbBypass.setToolTip("Filter umgehen: auch schon gearbeitete Stationen zeigen und „nur CQ“ kurz aufheben (Menü Filter)")
        self.cbBypass.setChecked(False)
        self.cbBypass.toggled.connect(lambda _an: self._gearbeitet_neu_zeigen(bandaktivitaet=True))
        # „nur CQ“ unten links (früher der Platzhalter „CQ/73“) und gleich im Menü Filter
        self.actionNurCQ = QAction("Nur CQ rufende Stationen zeigen", self)
        self.actionNurCQ.setCheckable(True)
        self.actionNurCQ.setToolTip(self.NUR_CQ_TIPP)
        menue.addAction(self.actionNurCQ)
        self.cbCQonly.setToolTip(self.NUR_CQ_TIPP)
        an = bool(self.E.m.get("NurCQ", False))
        self.cbCQonly.setChecked(an)
        self.actionNurCQ.setChecked(an)
        self._nur_cq_stil(an)
        self.cbCQonly.toggled.connect(self.nur_cq_umschalten)
        self.actionNurCQ.toggled.connect(self.nur_cq_umschalten)
        self.actionJs8Hb = QAction("JS8-Heartbeats ausblenden", self)
        self.actionJs8Hb.setCheckable(True)
        self.actionJs8Hb.setToolTip("JS8: die selbsttätigen Lebenszeichen (@HB HEARTBEAT) und die Antworten darauf nicht in der\n"
                                    "Bandaktivität zeigen. CQ-Rufe und alles, was an dich geht, bleiben sichtbar.")
        self.actionJs8Hb.setChecked(bool(self.E.m.get("JS8HeartbeatsAus", False)))
        self.actionJs8Hb.toggled.connect(self.js8_hb_umschalten)
        menue.addAction(self.actionJs8Hb)

    NUR_CQ_TIPP = ("Nur CQ: In der Bandaktivität und im Wasserfall nur Stationen zeigen, die CQ (oder QRZ) rufen.\n"
                   "In der Bandaktivität stehen nur aktive CQ: Ein CQ verschwindet nach 3 Minuten und sobald die\n"
                   "Station mit jemandem in Kontakt ist (ruft CQ sie danach wieder, steht sie wieder da).\n"
                   "Wer dich ruft und deine Gegenstation im laufenden QSO bleiben sichtbar.\n"
                   "„BP“ unten links hebt den Filter kurz auf. Ton und Ansage bleiben wie eingestellt.")
    CQ_HALTEN = 180                     # s: so lange bleibt ein CQ bei „nur CQ“ in der Bandaktivität stehen

    def _cq_besetzt_rechnen(self, liste):
        """„nur CQ“: je Station der letzte Zeitpunkt (ms), an dem sie mit jemandem in Kontakt war –
        eigene Nachricht, die kein CQ ist, oder Rapport / RRR / RR73 / 73 an sie."""
        from widgets.displaytext import de_call_and_grid
        from dxm_qso import basis_call, RPT_RE, RRPT_RE
        besetzt = {}
        for d in liste:
            w = (d.get("msg") or "").replace("<", " ").replace(">", " ").split()
            if not w or w[0] in ("CQ", "QRZ"):
                continue
            ts = d.get("ts", 0)
            call, _g = de_call_and_grid(d["msg"])
            if call:
                k = basis_call(call.upper())
                besetzt[k] = max(besetzt.get(k, 0), ts)
            if len(w) >= 3 and (RPT_RE.match(w[2]) or RRPT_RE.match(w[2]) or w[2] in ("RRR", "RR73", "73")):
                k = basis_call(w[0].upper())
                besetzt[k] = max(besetzt.get(k, 0), ts)
        return besetzt

    def _cq_veraltet(self, d):
        """„nur CQ“: True für ein CQ, das nicht mehr aktiv ist (älter als 3 Min. oder Station inzwischen im QSO)."""
        if not self.nur_cq_an():
            return False
        w = (d.get("msg") or "").replace("<", " ").replace(">", " ").split()
        if not w or w[0] not in ("CQ", "QRZ"):
            return False
        if dxm_zeit.jetzt() - d.get("ts", 0) / 1000.0 > self.CQ_HALTEN:
            return True
        from widgets.displaytext import de_call_and_grid
        from dxm_qso import basis_call
        call, _g = de_call_and_grid(d["msg"])
        return bool(call) and getattr(self, "_cq_besetzt", {}).get(basis_call(call.upper()), 0) > d.get("ts", 0)

    def _cq_aufraeumen(self):
        """„nur CQ“: abgelaufene und besetzte CQ aus der Bandaktivität nehmen (nach jeder Periode)."""
        if self.nur_cq_an():
            self.bandaktivitaet_neu()

    def dist_spalte_setzen(self, spalte):
        """Spalte, ab der Entfernung/Richtung stehen (im Spaltenkopf verschoben); 0 = wie vorher."""
        if spalte:
            self.E.m["DistSpalte"] = int(spalte)
        else:
            self.E.m.pop("DistSpalte", None)
        self.E.speichern()
        self.bandaktivitaet_neu()               # Bandaktivität sofort neu; rechts gilt es für neue Zeilen
        self.status("Entfernung steht jetzt ab Spalte %d." % spalte if spalte else
                    "Entfernung wieder an der Stelle aus den Einstellungen.", 6000)

    def spalten_linien_umschalten(self, an):
        self.E.m["SpaltenLinien"] = bool(an)
        self.E.speichern()
        for b, lab in ((self.decodedTextBrowser, self.lh_decodes_headings_label),
                       (self.decodedTextBrowser2, self.rh_decodes_headings_label)):
            b.viewport().update()
            lab.update()

    def nur_cq_an(self):
        return self.cbCQonly.isChecked() and not self.cbBypass.isChecked()

    def _cq_filter_weg(self, msg):
        """„nur CQ“: True, wenn die Zeile nicht erscheinen soll."""
        if not self.nur_cq_an():
            return False
        w = msg.replace("<", " ").replace(">", " ").split()
        if w and w[0] in ("CQ", "QRZ"):
            return False
        if self.my_call and self.my_call in w:
            return False
        return not self._qso_partner_zeile(msg)

    def nur_cq_umschalten(self, an):
        an = bool(an)
        for x in (self.cbCQonly, getattr(self, "actionNurCQ", None)):
            if x is not None and x.isChecked() != an:
                x.blockSignals(True)
                x.setChecked(an)
                x.blockSignals(False)
        self.E.m["NurCQ"] = an
        self.E.speichern()
        self._nur_cq_stil(an)
        self.bandaktivitaet_neu()
        self.status("Bandaktivität: nur CQ rufende Stationen." if an else "Bandaktivität: wieder alle Stationen.", 6000)

    def _nur_cq_stil(self, an):
        """Eingeschaltet grün hinterlegt, damit man sieht, dass gefiltert wird."""
        self.cbCQonly.setStyleSheet("QCheckBox{background-color:#39ff14; color:#000000; border-radius:3px; padding:1px 4px}"
                                    if an else "")

    def gearbeitet_umschalten(self, an):
        self.E.m["GearbeiteteAus"] = bool(an)
        self.E.speichern()
        a = getattr(self, "actionHideB4", None)
        if a is not None and a.isChecked() != bool(an):
            a.blockSignals(True)
            a.setChecked(bool(an))
            a.blockSignals(False)
        self._gearbeitet_neu_zeigen(bandaktivitaet=True)
        self.status("Gearbeitete Stationen werden ausgeblendet." if an else "Gearbeitete Stationen werden wieder gezeigt.", 6000)

    def _qso_partner_zeile(self, msg):
        dx = self.dxCallEntry.text().strip().upper()
        if not dx or dx not in msg.replace("<", " ").replace(">", " ").split():
            return False
        if self.autoButton.isChecked() and getattr(self, "ntx", 6) != 6:
            return True                      # ich rufe sie bzw. bin mit ihr im QSO (bei CQ zählt DX Call nicht)
        q = getattr(self, "qso", None)
        return bool(q and q.get("call") == dx and dx not in getattr(self, "_geloggt", ()))

    def _decode_rest(self, d, band, ts, per):
        zm = d.get("mode") or self.mode
        if self.psk:
            try:
                if zm == "JS8":
                    # JS8: gemeldet wird, wer sich mit Rufzeichen und Locator selbst nennt (Heartbeat, CQ)
                    j = d.get("js8") or {}
                    if j.get("heartbeat") and j.get("von") and j.get("feld"):
                        self.psk.melden(j["von"], j["feld"], d["snr"], d.get("dial") or self.dial, d["df"], int(ts), "JS8",
                                        d.get("low_confidence", False))
                else:
                    self.psk.decode(d["msg"], d["snr"], d.get("dial") or self.dial, d["df"], int(ts), zm,
                                    d.get("low_confidence", False))
            except Exception as e:
                log("PSK Reporter: %s" % e)
        if self.karte:
            self.karte.station(d, band)
        self.stationen.neu(d, band)
        self._ansage(d)
        if zm == self.mode:
            self._dt_pruefen(ts, d)
        if self.wide and self._wasserfall_sichtbar():
            from widgets.displaytext import de_call_and_grid
            call, _g = de_call_and_grid(d["msg"])
            if call and "." not in call and not self._zeile_versteckt(d, band) and not self._cq_filter_weg(d["msg"]):
                st = {"call": call, "msg": d["msg"], "lk": self.cty.lookup(call), "cq": d["msg"].startswith(("CQ ", "QRZ "))}
                kat = self.karte.kategorie(st) if self.karte else ("cq" if st["cq"] else "other")
                kat = "me" if kat == "call" else kat
                land, fahne = "", None
                if st["lk"]:
                    land = self.decodedTextBrowser._land_kurz(st["lk"]["e"])
                    code = self.cty.flag(st["lk"]["e"])
                    fahne = self.flag_bild(code) if code else None
                self.wide.rufzeichen(call, d["df"], int((per + 1) * self.TRperiod * 1000) - 1, kat, land, fahne)
                self.wfNeu.rufzeichen(call, d["df"], int((per + 1) * self.TRperiod * 1000) - 1, kat, land, fahne,
                                      d.get("dial") or self.dial)

    # ---------- Empfangenes über einen Neustart behalten (bis 24 Stunden) ----------
    ARCHIV = os.path.join(APPDATA, "Empfangen.json")
    ARCHIV_STUNDEN = 24

    def _archiv_merken(self, d, band):
        a = self.__dict__.setdefault("_archiv", [])
        e = ({k: d[k] for k in ("ts", "snr", "dt", "df", "msg", "mode", "dial", "low_confidence", "ap", "tempo") if k in d}
             | {"band": band, "dial": d.get("dial") or self.dial})
        j = d.get("js8")
        if j:                                   # JS8: nur, was die Anzeige nach einem Neustart braucht
            e["js8"] = {k: j[k] for k in ("cq", "heartbeat", "fuer_mich", "von", "an", "kommando") if j.get(k)}
        a.append(e)

    def archiv_zeile_vergessen(self, line):
        """Einzeln gelöschte Zeile auch aus dem Empfangsarchiv nehmen, sonst käme sie nach dem Neustart wieder."""
        line = line.replace("\ufffc\u2009", "").replace("\ufffc", "").replace("\u2009", "").replace("\xa0", " ")
        line = re.sub(r"\s*\[[^\]]*\]", "", line)
        m = dxm_modi.ANZEIGE_RE.match(line.strip())
        if not m:
            return
        hms, df = m.group(1).replace(":", ""), int(m.group(4))
        msg = " ".join(re.split(r"\s{2,}", m.group(6).strip())[0].split())
        vorher = len(getattr(self, "_archiv", []))
        self._archiv = [x for x in getattr(self, "_archiv", [])
                        if not (time.strftime("%H%M%S", time.gmtime(x["ts"] / 1000.0)) == hms and int(x.get("df", -1)) == df
                                and " ".join(str(x.get("msg", "")).split()) == msg)]
        if len(self._archiv) != vorher:
            log("Zeile gelöscht: %s %s" % (hms, msg))

    def archiv_speichern(self):
        self.statistik.gehoert.speichern()
        if not self.E.m.get("ArchivAn", True):
            return
        grenze = (time.time() - self.ARCHIV_STUNDEN * 3600) * 1000
        a = [x for x in getattr(self, "_archiv", []) if x["ts"] >= grenze][-40000:]
        self._archiv = a
        try:
            tmp = self.ARCHIV + ".neu"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"version": 1, "decodes": a}, f, ensure_ascii=False, separators=(",", ":"))
            os.replace(tmp, self.ARCHIV)
        except OSError as e:
            log("Empfangen.json: %s" % e)

    def archiv_laden(self):
        """Nach dem Start: Karte, Stationen und Bandaktivität mit dem füllen, was vor dem Neustart empfangen wurde."""
        self._archiv = []
        if not self.E.m.get("ArchivAn", True) or not os.path.isfile(self.ARCHIV):
            return
        try:
            a = json.load(open(self.ARCHIV, encoding="utf-8")).get("decodes", [])
        except (OSError, ValueError) as e:
            log("Empfangen.json nicht lesbar: %s" % e)
            return
        grenze = (time.time() - self.ARCHIV_STUNDEN * 3600) * 1000
        a = [x for x in a if x.get("ts", 0) >= grenze and x.get("msg")]
        a.sort(key=lambda x: x["ts"])
        self._archiv = a
        self.statistik.erstes_mal(a)
        if not a:
            return
        for d in a:
            band = d.get("band") or band_of(int(d.get("dial") or self.dial))
            try:
                if self.karte and d["ts"] / 1000.0 > self.E.m.get("KarteReset", 0):
                    self.karte.station(d, band)
                self.stationen.neu(d, band)
            except Exception as e:
                log("Wiederherstellen: %s" % e)
        jetzt_band = band_of(int(self.dial))
        self._bandaktivitaet_fuellen([x for x in a if (x.get("band") or band_of(int(x.get("dial") or self.dial))) == jetzt_band][-500:],
                                     jetzt_band)    # nur das aktuelle Band
        if self.decodedTextBrowser.oben:
            self.decodedTextBrowser.periode_neu()
            self.decodedTextBrowser.insertLineSpacer("------ Neustart %s UTC – darunter: vor dem Neustart empfangen ------"
                                                     % time.strftime("%H:%M", time.gmtime()))
        else:
            self.decodedTextBrowser.insertLineSpacer("------ Neustart %s UTC – oben: vor dem Neustart empfangen ------"
                                                     % time.strftime("%H:%M", time.gmtime()))
        self.last_period = None
        if self.karte:
            self.karte.aktualisieren()
        log("Wiederhergestellt: %d Dekodierungen (%d Stationen)" % (len(a), len(self.karte.stationen) if self.karte else 0))
        self.status("Wiederhergestellt: %d Stationen von vor dem Neustart" % (len(self.karte.stationen) if self.karte else 0), 8000)

    def zeit_anzeigen(self):
        k = dxm_zeit.korrektur
        tip = "Deutsche Zeit (MEZ/MESZ) und UTC"
        if abs(k) >= 0.005:
            tip += "\nUhrzeit-Korrektur im Programm: %s s" % dxm_zeit.zahl(k)
        tip += "\n" + self.zeit.text
        self.eckUhr.setToolTip(tip)
        self._eck_uhr()
        dlg = getattr(self, "_einst_dlg", None)
        if dlg is not None:
            try:
                dlg.extra.zeit_neu()
            except Exception:
                pass

    def _eck_uhr(self):
        jetzt = dxm_zeit.jetzt()
        lo, ut = time.localtime(jetzt), time.gmtime(jetzt)
        import dxm_i18n
        tag = dxm_i18n.wochentag(lo.tm_wday)
        if dxm_i18n.aktiv():
            zone = "CEST" if lo.tm_isdst > 0 else "CET"
        else:
            zone = "MESZ" if lo.tm_isdst > 0 else "MEZ"
        dunkel = bool(self.E.m.get("Dunkel"))
        if dunkel != self._eck_dunkel:
            self._eck_dunkel = dunkel
            self.eckUhr.setStyleSheet("QLabel{background:transparent; color:%s; padding:1px 10px}"
                                      % ("#cbd5e1" if dunkel else "#374151"))
        # hell: kräftiges Bernstein/Grün auf hellem Grund, dunkel: Gelb/Giftgrün auf dunklem Grund
        lokal, utc = ("#facc15", "#39ff14") if dunkel else ("#b45309", "#15803d")
        self.eckUhr.setText("%s %s &nbsp;<span style='color:%s'>%s %s</span> &nbsp;<span style='color:%s'>UTC %s</span>"
                            % (tag, time.strftime("%d %b %Y" if dxm_i18n.aktiv() else "%d.%m.%Y", lo), lokal, zone, time.strftime("%H:%M:%S", lo), utc,
                               time.strftime("%H:%M:%S", ut)))

    def _dt_klick(self):
        self.status("Uhrzeit: frage den Zeitserver …", 4000)
        self.zeit.pruefen(anwenden=True)

    def dt_nach_abgleich(self, abw):
        """Nach dem Zeitserver-Abgleich: neu messen. Stimmt die PC-Uhr schon (unter 0,2 s), die Signale
        liegen aber trotzdem daneben, liegt es nicht an der Uhr – dann Hinweis statt weiter zu stellen."""
        alt = sorted(v for _, v in self.dt_werte)
        m = alt[len(alt) // 2] if alt else 0.0
        self.dt_werte = []
        self.dt_label.setStyleSheet("")
        self.dt_label.setText(" DT: wird neu gemessen … ")
        if abs(abw) < 0.2 and abs(m) >= 0.5:
            self.status("PC-Uhr stimmt (Abweichung %s s). DT %s s kommt dann von den Stationen selbst oder der "
                        "Soundkarte – das stört den Betrieb nicht." % (dxm_zeit.zahl(abw), dxm_zeit.zahl(m)), 15000)

    def _dt_pruefen(self, ts, d):
        if d.get("low_confidence") or d["snr"] < -18:
            return
        self.dt_werte = [(t, v) for t, v in self.dt_werte if ts - t <= 120] + [(ts, float(d["dt"]))]
        if len(self.dt_werte) < 6:
            return
        if self.zeit.dt_auswerten([v for _, v in self.dt_werte]):
            self.dt_werte = []                              # Uhr nachgestellt: neu sammeln
            return
        w = sorted(v for _, v in self.dt_werte)
        m = w[len(w) // 2]
        if abs(m) >= 1.0:
            farbe = "QLabel{color:#ffffff; background-color:#d00000}"
        elif abs(m) >= 0.5:
            farbe = "QLabel{color:#000000; background-color:#ff9900}"
        else:
            farbe = ""
        self.dt_label.setStyleSheet(farbe)
        txt = (" Uhr prüfen: DT %+.1f s " if farbe else " DT Ø %+.1f s ") % m
        self.dt_label.setText(txt if self.lang == "en" else txt.replace(".", ","))
        self.dt_label.show()

    # ---------- Uhr, Fortschritt ----------
    def _takt(self):
        now = datetime.fromtimestamp(dxm_zeit.jetzt(), timezone.utc)
        # Datum und Uhrzeit (UTC) nebeneinander, Schrift wie die Frequenzanzeige
        import dxm_i18n
        self.labUTC.setText(now.strftime("%Y %b %d" if dxm_i18n.aktiv() else "%d.%m.%Y") + "   " + now.strftime("%H:%M:%S"))
        sec = int(dxm_zeit.jetzt() % self.TRperiod)
        self.progressBar.setValue(sec)
        if time.time() - getattr(self, "_modi_zaehler_t", 0) > 5:
            self._modi_zaehler()
        if self.psk and self.psk.fehler:
            self.status("PSK Reporter: " + self.psk.fehler, 1000)

    # ---------- Menüs ----------
    def einstellungen(self, seite=None):
        from dxm_settings import EinstellungenDialog
        dlg = EinstellungenDialog(self)
        self._einst_dlg = dlg
        if isinstance(seite, str):                       # gleich auf einem bestimmten Reiter öffnen, z. B. „colors_tab“
            reiter = dlg.findChild(QObject, seite)
            if reiter is not None and dlg.configuration_tabs.indexOf(reiter) >= 0:
                dlg.configuration_tabs.setCurrentWidget(reiter)
        schrift_war = (self.cfg("Font"), self.cfg("DecodedTextFont"))
        ruf_war = self.my_call
        ok = dlg.exec_()
        self._einst_dlg = None
        if ok:
            self.cat.c = self.sender.c = self.E.c        # neue Funkgerät-Einstellungen übernehmen
            if self.cfg("Font") != schrift_war[0]:
                schrift_setzen(QApplication.instance(), self)
                self._knoepfe_schrift()
            if self.cfg("DecodedTextFont") != schrift_war[1]:
                self.text_schrift_setzen()
            try:
                self.alarm.neu_laden()
            except Exception:
                pass
            if self.cat.aktiv():
                self.cat.neu_verbinden()
            self.hl = self._highlight_laden()
            self.empfang_einstellen()
            self.kontest_anzeige()                      # Contest-Modus (Einstellungen → Advanced)
            self._bandliste_fuellen()                   # Arbeitsfrequenzen (Einstellungen → Frequenzen)
            if getattr(self, "cbCqDx", None) is not None:
                self.cbCqDx.setChecked(bool(self.E.m.get("CqDxSperre", True)))     # Schalter im Kasten Automatik
            self.genStdMsgs(schritt=False)              # gewählte Nachricht (z. B. CQ) bleibt
            self._dx_changed()
            self.ruf_nach_einstellungen(ruf_war)
            self._wd_anzeige()
            if getattr(self, "udp", None):
                self.udp.einstellen()                   # UDP-Server / Port geändert
        self._einst_freigeben(dlg)

    def _einst_freigeben(self, dlg):
        """Geschlossenes Einstellungsfenster freigeben. Es besteht aus rund 900 Teilen; blieben sie bestehen,
        würde jedes Umstellen von Schrift oder Hell/Dunkel mit jedem Öffnen der Einstellungen langsamer.
        Lädt das Fenster noch etwas herunter (Hamlib, CTY, CALL3), bleibt es bestehen, damit der Download
        zu Ende läuft."""
        try:
            for name in ("hamlib_download_button", "CTY_download_button", "CALL3_download_button",
                         "CALL3_EME_download_button"):
                b = getattr(dlg, name, None)
                if b is not None and not b.isEnabled():
                    return
            dlg.deleteLater()
        except Exception:
            pass

    # ---------- Einstellungen der ersten Version (Reiter „DX Expedition“) ----------
    def extras_anwenden(self, dunkel):
        m = self.E.m
        st = self.stationen
        for b in st.snr_gruppe.buttons():
            b.setChecked(b.property("stufe") == m.get("StationenSNR", "all"))
        for cb, k in ((st.cbBand, "StationenBand"), (st.cbCQ, "StationenCQ"), (st.cbFalsch, "FalseDecodes")):
            cb.blockSignals(True)
            cb.setChecked(bool(m.get(k)))
            cb.blockSignals(False)
        a = getattr(self, "actionHideB4", None)
        if a is not None and a.isChecked() != bool(m.get("GearbeiteteAus", True)):
            a.blockSignals(True)
            a.setChecked(bool(m.get("GearbeiteteAus", True)))
            a.blockSignals(False)
        st.neu_zeigen()
        k = self.karte
        i = k.auswahl.findData(m.get("KarteStil", "builtin"))
        k.auswahl.setCurrentIndex(i if i >= 0 else k.auswahl.findData("builtin"))
        for cb, key in ((k.cbGray, "KarteGrau"), (k.cbZeiten, "KarteZeiten"), (k.cbNamen, "KarteNamen")):
            cb.setChecked(bool(m.get(key, True)))
        k.alter.setCurrentIndex(max(0, k.alter.findData(int(m.get("KarteAlter", 15)))))
        self.actionLandNeben.setChecked(bool(m.get("LandNebenCall", True)))
        self.actionFahneSpalte.setChecked(bool(m.get("FahneSpalte", True)))
        self.actionSpaltenLinien.setChecked(bool(m.get("SpaltenLinien", True)))
        self.anzeige_stil()
        import dxm_farben
        if m.get("DunkelStil", "icom") != dxm_farben.variante():
            dxm_farben.setzen(m.get("DunkelStil", "icom"))
            if dunkel and bool(m.get("Dunkel")):
                self.dunkel(True)                 # dunkel bleibt, aber anderes Schema: alles neu einfärben
        if dunkel != bool(m.get("Dunkel")):
            self.actionUse_Dark_Style.setChecked(dunkel)
        self._schema_menue_setzen()
        k.aktualisieren()

    def _ansage(self, d):
        """Ansagen: Ton (MP3 wie in der ersten Version) und/oder Sprachausgabe von Rufzeichen und Land."""
        import dxm_extra_einst as X
        from widgets.displaytext import de_call_and_grid
        m = self.E.m
        call, grid = de_call_and_grid(d["msg"])
        if not call or "." in call or call == self.my_call or call in m.get("Ignorieren", []):
            if not self.dxe_sender(d["msg"]):
                return
        worte = d["msg"].replace("<", " ").replace(">", " ").split()
        cq = d["msg"].startswith(("CQ ", "QRZ "))
        lk = self.cty.lookup(call)
        schluessel = self.cty.dxcc_key(lk["e"]) if lk else ""
        gehoert = self.__dict__.setdefault("_laender_gehoert", set())
        neues_land = bool(schluessel) and schluessel not in gehoert
        if schluessel:
            gehoert.add(schluessel)
        spr = m.get("SprAn", False)
        arten = []
        j = d.get("js8") or {}
        js8_mich = bool(j.get("fuer_mich")) and bool(j.get("neu"))      # JS8: Nachricht an mich (einmal je Nachricht)
        if js8_mich or (self.my_call and worte and worte[0] == self.my_call
                        and not dxm_cty.phantom_anrufer(self.cty, call, grid)):
            arten.append("TonMich")          # Falschdekodierung (ohne Land, Locator weit daneben): kein Alarm
        elif self._zeile_versteckt(d, d.get("band") or band_of(int(d.get("dial") or self.dial or 0))):
            return                           # Menü Filter: ausgeblendete (gearbeitete) Station – kein Ton, keine Ansage
        dxe = self.dxe_sender(d["msg"])
        if dxe:
            call = dxe
            lk = self.cty.lookup(call)
            arten.append("TonDXE")
        if not m.get("TonNurCQ") or cq:
            if self.call_gesucht(call):
                arten.append("TonCall")
            elif self.land_gesucht(call):
                arten.append("TonLand")
        if cq and m.get("TonCQ", False) and self._cq_ton_passt(call, grid, lk):
            arten.append("TonCQ")              # Ton, wenn jemand CQ ruft (Reiter Gesucht & Alarm)
        if spr and neues_land and m.get("Spr_NeuLand", False):
            arten.append("NeuLand")
        if spr and cq and m.get("Spr_AlleCQ", False):
            arten.append("AlleCQ")
        for art in arten:
            ton = art in X.TOENE_ALLE and m.get(art, art != "TonCQ") and bool(X.ton_datei(art, m))
            if art == "TonCQ":                  # CQ: vorlesen nur, wenn „Jede Station, die CQ ruft“ an ist
                sprechen = spr and m.get("Spr_AlleCQ", False)
            else:
                sprechen = (spr or art == "TonDXE") and m.get("Spr_" + art, art in X.TOENE_ALLE)
            if not ton and not sprechen:
                continue
            jetzt = time.time()
            merk = self.__dict__.setdefault("_ansage_zuletzt", {})
            if art in ("NeuLand", "AlleCQ", "TonCQ"):       # dieselbe Station höchstens alle 10 Minuten
                if jetzt - merk.get(("*", call), 0) < 600:
                    continue
                if art == "TonCQ" and jetzt - merk.get("cq_ton", 0) < 10:
                    continue                                # mehrere CQ in einer Periode: ein Ton
                if art == "TonCQ":
                    merk["cq_ton"] = jetzt
            elif jetzt - merk.get((art, call), 0) < 60 * int(m.get("AlarmMin", 2)):   # Gesuchtes/Ich
                continue
            merk[(art, call)] = merk[("*", call)] = jetzt
            text = self._ansage_text(art, call, grid, lk, d) if sprechen else ""
            if ton:
                X.ton_abspielen(X.ton_datei(art, m), danach=(lambda t=text: self.sprecher.sagen(t)) if text else None)
            elif text:
                self.sprecher.sagen(text)
            return                                         # pro Dekodierung nur eine Ansage

    def _cq_ton_passt(self, call, grid, lk):
        """CQ-Ton: Filter aus dem Reiter Gesucht & Alarm – jede Station, nur neue Rufzeichen oder nur neue Länder
        (je Band und Betriebsart wie WSJT-X); während eines eigenen QSOs auf Wunsch still."""
        m = self.E.m
        if dxm_cty.phantom_anrufer(self.cty, call, grid):
            return False
        if m.get("TonCQNichtImQSO", True) and (self.sender.laeuft() or (self.ntx in (2, 3, 4, 5) and self.autoButton.isChecked())):
            return False
        art = m.get("TonCQFilter", "alle")
        if art == "alle":
            return True
        res = self.logbook.match(call, self.mode, grid or "", lk, band_of(int(self.dial or 0)))
        return not res["call"] if art == "neu_call" else not res["country"]

    def sprache_einstellen(self):
        import dxm_sprache
        m = self.E.m
        dxm_sprache.PIPER_ORDNER[:] = [m["PiperOrdner"]] if m.get("PiperOrdner") else []
        # „Automatisch“: Piper-Stimme Thorsten, wenn vorhanden – sonst deutsche Windows-Stimme
        stimme = m.get("SprStimme") or dxm_sprache.piper_vorgabe() or None
        self.sprecher.einstellen(stimme, m.get("SprTempo", 0), m.get("SprLaut", 100))

    def _ansage_text(self, art, call, grid, lk, d):
        import dxm_sprache
        m = self.E.m
        rz = dxm_sprache.rufzeichen_sprechen(call, m.get("SprBuchstabieren", "buchstaben"))
        land = self.cty.name(lk["e"], "de") if lk and m.get("SprLand", True) else ""
        vorlage = {"TonDXE": "DX-Expedition. {rz}. {land}", "TonMich": "{rz} ruft dich", "TonCQ": "{rz}. {land}", "TonCall": "Gesuchtes Rufzeichen. {rz}. {land}",
                   "TonLand": "Gesuchtes Land. {land}. {rz}", "NeuLand": "Neues Land. {land}. {rz}",
                   "AlleCQ": "{rz}. {land}"}[art]
        if art == "TonMich" and self.dx_expedition(call):
            vorlage = "DX-Expedition {rz} ruft dich"
        text = vorlage.format(rz=rz, land=land).replace(". .", ".").strip(". ")
        if m.get("SprSNR", False):
            text += ". Signal %s %d" % ("minus" if d["snr"] < 0 else "plus", abs(int(d["snr"])))
        if m.get("SprKm", False):
            a = dxm_cty.grid_to_ll(self.my_grid)
            p = dxm_cty.grid_to_ll(grid or "") or ((lk["e"]["lat"], lk["e"]["lon"]) if lk else None)
            if a and p:
                text += ". %d Kilometer" % int(round(dxm_cty.dist_az(a, p)[0], -1))
        return text

    def cty_neu_laden(self):
        """Nach dem Herunterladen einer neuen cty.dat: Länder sofort neu, ohne Neustart."""
        import dxm_dateien
        pfad = dxm_dateien.cty_pfad()
        neu = dxm_cty.Cty(pfad, os.path.join(HIER, "meta.json"))
        self.cty_pfad, self.cty = pfad, neu
        if hasattr(self.logbook, "cty"):
            self.logbook.cty = neu
        for cache in (getattr(dxm_cty, "_PRUEF_CACHE", None), getattr(dxm_cty, "_LAND_CACHE", None)):
            if isinstance(cache, dict):
                cache.clear()
        log("cty.dat neu geladen: %s (Version %s)" % (pfad, neu.version))

    # ---------- Spots: Sonne in der Statusleiste, POTA/SOTA in der Bandaktivität ----------
    def sonne_statuszeile(self, w):
        k = w.get("kindex", "")
        try:
            kz = int(float(k))
        except ValueError:
            kz = None
        self.sonne_label.setText(" SFI %s · K %s " % (w.get("solarflux") or "–", k or "–"))
        if kz is not None and kz >= 5:
            self.sonne_label.setStyleSheet("QLabel{background-color:#d00000; color:#ffffff; font-weight:bold}")
        elif kz is not None and kz >= 4:
            self.sonne_label.setStyleSheet("QLabel{background-color:#ff9900; color:#000000}")
        else:
            self.sonne_label.setStyleSheet("")
        self.sonne_label.setToolTip(self.spots.sonnen_tipp())

    def spots_aktivierung(self, call):
        sp = getattr(self, "spots", None)
        return sp.aktivierung(call) if sp is not None else ""

    # ---------- DX-Expeditionen ----------
    def dx_expedition(self, call):
        """Eintrag der DX-Expedition zu diesem Rufzeichen (auch /P, EA8/…, Platzhalter 3Y0* oder VK9?Y) oder None."""
        from dxm_alarm import muster_passt
        for e in self.E.m.get("DXExpeditionen", []):
            if e.get("on", True) and muster_passt(call, e.get("p") or e.get("call", "")):
                return e
        return None

    def call_gesucht(self, call):
        from dxm_alarm import muster_passt, gesucht_liste
        for e in gesucht_liste(self.E.m):
            if e.get("on", True) and muster_passt(call, e["p"]):
                return e
        return None

    def dxe_sender(self, msg):
        """Rufzeichen der DX-Expedition, wenn sie selbst sendet (normal oder als Fox mit <...>), sonst ''."""
        from widgets.displaytext import de_call_and_grid
        if not self.E.m.get("DXExpeditionen"):
            return ""
        call, _ = de_call_and_grid(msg)
        if call and self.dx_expedition(call):
            return call.strip("<>")
        for w in re.findall(r"<([A-Z0-9/]+)>", msg.upper()):
            if self.dx_expedition(w):
                return w
        return ""

    def dxe_hinzufuegen(self, call, notiz=""):
        liste = self.E.m.setdefault("DXExpeditionen", [])
        if not self.dx_expedition(call):
            lk = self.cty.lookup(call)
            liste.append({"p": call.upper(), "note": notiz or (self.cty.name(lk["e"], "de") if lk else ""), "on": True})
            self.E.speichern()
        self.status("%s als DX-Expedition eingetragen." % call)
        self._dxe_neu_zeichnen()

    def dxe_entfernen(self, call):
        liste = self.E.m.get("DXExpeditionen", [])
        self.E.m["DXExpeditionen"] = [e for e in liste if e is not self.dx_expedition(call)]
        self.E.speichern()
        self.status("%s aus den DX-Expeditionen entfernt." % call)
        self._dxe_neu_zeichnen()

    def _dxe_neu_zeichnen(self, listen=True):
        try:
            if listen:
                self.alarm.dxe.zeigen()
        except Exception:
            pass
        for f in (lambda: self.stationen.neu_zeigen(), lambda: self.karte.aktualisieren()):
            try:
                f()
            except Exception:
                pass

    def _log_zaehler(self):
        """Die Stellen in der Log-Datei, bis zu denen QRZ und die Upload-Dienste gelesen haben (Name -> Byte-Position).
        Ändert sich die Datei davor, wandern sie mit (_log_zaehler_setzen)."""
        m = self.E.m
        offs = {}
        q = m.get("QRZ", {})
        for k in ("Offset", "ExportOffset"):
            if k in q:
                offs["QRZ." + k] = q[k]
        for dienst, c in m.get("Upload", {}).items():
            if "ExportOffset" in c:
                offs["Upload.%s" % dienst] = c["ExportOffset"]
        vm = getattr(getattr(self, "upload", None), "vorgemerkt", {}) or {}
        for dienst, o in vm.items():
            offs["Vorgemerkt.%s" % dienst] = o
        return offs

    def _log_zaehler_setzen(self, neu):
        m = self.E.m
        vm = getattr(getattr(self, "upload", None), "vorgemerkt", {}) or {}
        for name, o in neu.items():
            art, k = name.split(".", 1)
            if art == "QRZ":
                m["QRZ"][k] = o
            elif art == "Upload":
                m["Upload"][k]["ExportOffset"] = o
            else:
                vm[k] = o
        self.E.speichern()

    def log_loeschen(self, keys):
        """Markierte QSOs aus der Log-Datei löschen (Sicherung vorher, Upload-Zähler werden angepasst)."""
        import dxm_logdatei
        pfad = getattr(self, "log_pfad", "")
        if not pfad or not os.path.isfile(pfad):
            return 0, ""
        n, gesichert, neu = dxm_logdatei.loeschen(pfad, set(keys), os.path.join(APPDATA, "Log-Sicherungen"),
                                                  self._log_zaehler())
        if not n:
            return 0, ""
        self._log_zaehler_setzen(neu)
        self.logbook = dxm_log.LogBook(self.cty)
        self.logbook.laden(pfad)
        self._cw_log_dazu()
        log("Logbuch: %d QSOs gelöscht, Sicherung: %s" % (n, gesichert))
        return n, gesichert

    def log_berichtigen(self, rec, felder):
        """Einen Eintrag der Log-Datei berichtigen (z. B. den empfangenen Rapport). rec: der Eintrag, wie er geschrieben
        wurde. Die Upload-Zähler wandern mit, die Anzeige im Reiter Logbuch auch. Liefert True, wenn geändert wurde.
        Was schon an QRZ.com, Cloudlog oder ein Logbuchprogramm gegangen ist, bleibt dort, wie es war."""
        import dxm_logdatei
        pfad = getattr(self, "log_pfad", "")
        if not pfad or not os.path.isfile(pfad):
            return False
        key = dxm_logdatei.schluessel(rec)
        ok, gesichert, neu = dxm_logdatei.aendern(pfad, key, felder, os.path.join(APPDATA, "Log-Sicherungen"),
                                                  self._log_zaehler())
        if not ok:
            return False
        self._log_zaehler_setzen(neu)
        rec.update(felder)
        lb = getattr(self, "logbuch", None)
        if lb is not None and lb.geladen:
            for q in reversed(lb.qsos):
                if dxm_logdatei.schluessel(q["r"]) == key:
                    q["r"].update(felder)
                    break
            lb.zeigen()
        letztes = getattr(self, "_letztes_qso", None)
        if letztes and dxm_logdatei.schluessel(letztes) == key:
            letztes.update(felder)
        log("Logbuch: Eintrag %s berichtigt (%s), Sicherung: %s"
            % (rec.get("CALL", ""), ", ".join("%s %s" % kv for kv in felder.items()), gesichert))
        return True

    def land_gesucht(self, call):
        wunsch = [w.upper() for w in self.E.m.get("GesuchtLaender", [])]
        if not wunsch:
            return False
        lk = self.cty.lookup(call)
        if not lk:
            return False
        e = lk["e"]
        namen = {self.cty.name(e, "de").upper(), e["name"].upper(), e["p"].replace("*", "").upper()}
        return any(w in namen for w in wunsch)

    def ignorieren(self):
        call = self.dxCallEntry.text().strip().upper()
        if not call:
            return
        ign = self.E.m.setdefault("Ignorieren", [])
        if call not in ign:
            ign.append(call)
            self.E.speichern()
        self.status("%s wird ignoriert (Einstellungen → DX Expedition)." % call)
        self.stationen.neu_zeigen()
        self.karte.aktualisieren()

    # ---------- Kleinigkeiten wie in WSJT-X Improved ----------
    def _extras_improved(self):
        # Rechtsklick: Rufzeichen nachschlagen (Suchen = qrz.com, Hinzufügen = hamqth.com, Ignorieren = qrzcq.com)
        seiten = {"lookupButton": ("qrz.com", "https://www.qrz.com/db/%s"),
                  "addButton": ("hamqth.com", "https://www.hamqth.com/%s"),
                  "ignoreButton": ("qrzcq.com", "https://www.qrzcq.com/call/%s")}
        for name, (seite, url) in seiten.items():
            b = getattr(self, name, None)
            if b is None:
                continue
            b.setContextMenuPolicy(Qt.CustomContextMenu)
            b.customContextMenuRequested.connect(lambda _p, u=url, s2=seite: self._nachschlagen(u, s2))
            b.setToolTip(b.toolTip() + "<br>Rechtsklick: Rufzeichen auf %s nachschlagen" % seite)
        # Knöpfe nie abschneiden (der NF-Regler braucht etwas Breite)
        for name in ("lookupButton", "addButton", "ignoreButton"):
            b = getattr(self, name, None)
            if b is not None:
                b.setMinimumWidth(b.fontMetrics().horizontalAdvance(b.text().replace("&", "")) + 18)
        # Bandaktivität und Rx-Frequenz: Überschriften auf gleicher Höhe (links hatte die Vorlage 11 px Rand oben)
        try:
            ll = self.lh_decodes_title_label.parentWidget().layout()
            rl = self.rh_decodes_title_label.parentWidget().layout()
            m, r = ll.contentsMargins(), rl.contentsMargins()
            ll.setContentsMargins(m.left(), r.top(), m.right(), r.bottom())
            ll.setSpacing(rl.spacing())
        except Exception:
            pass
        # Mausrad über der Frequenzanzeige: verstellt die gewählte Ziffer (Dreieck darüber), ab Werk 1 kHz je Raste
        self.labDialFreq.installEventFilter(self)
        self.labDialFreq.setCursor(Qt.PointingHandCursor)
        self.freqMarke = dxm_anzeige.FreqMarke(self.labDialFreq)
        self._freq_stelle = dxm_anzeige.stelle_gueltig(self.E.m.get("FreqStelle", dxm_anzeige.STELLE_VORGABE))
        self.freqMarke.setzen(self._freq_stelle)
        # Frequenzanzeige größer, Schrift wie im ÄTHERWACHT-Display (Arial fett), mehr Höhe;
        # Farben nach dem gewählten Anzeige-Stil (rechte Maustaste auf der Anzeige)
        self.labDialFreq.setMinimumHeight(80)
        self._freq_schrift(36)
        if not self.E.m.get("AnzeigeStilV2"):           # einmalig: neue Vorgabe „Automatisch“
            self.E.m["AnzeigeStilV2"] = True
            self.E.m["AnzeigeStil"] = "auto"
        self._uhr_px = dxm_anzeige.UHR_PX
        self.labUTC.setStyleSheet(dxm_anzeige.uhr_qss(self.E.m.get("AnzeigeStil", dxm_anzeige.VORGABE),
                                                      bool(self.E.m.get("Dunkel"))))
        self.labUTC.installEventFilter(self)
        self.labUTC.setMinimumHeight(50)
        self.labUTC.setToolTip("Datum und Uhrzeit in UTC\nRechte Maustaste: Aussehen der Anzeige")
        self.labDialFreq.setToolTip("Klick auf eine Ziffer: Das Mausrad verstellt diese Stelle (Dreieck darüber).\n"
                                    "Noch ein Klick auf dieselbe Ziffer: aus – dann gilt die Ziffer unter der Maus.\n"
                                    "Rechte Maustaste: Aussehen der Anzeige")
        for lab in (self.labDialFreq, self.labUTC):
            lab.setContextMenuPolicy(Qt.CustomContextMenu)
            lab.customContextMenuRequested.connect(lambda pos, l=lab: self._anzeige_menue(l, pos))
        self._linke_spalte_umbauen()

    def _nachschlagen(self, url, seite):
        call = self.dxCallEntry.text().strip().upper()
        if not call:
            self.status("Erst ein DX-Rufzeichen eintragen.")
            return
        from PyQt5.QtCore import QUrl as _U
        QDesktopServices.openUrl(_U(url % call.split("/")[0] if "/" in call and len(call.split("/")[0]) > 3 else url % call))
        self.status("%s auf %s nachgeschlagen." % (call, seite))

    def _linke_spalte_umbauen(self):
        """Links neben der Frequenz: Band oben, direkt darunter NF-Anzeige und Modus-Knöpfe über die ganze
        Höhe – keine Lücke mehr unter dem Band, die NF-Skala wird dafür größer."""
        from PyQt5.QtWidgets import QGridLayout, QHBoxLayout, QLayout, QVBoxLayout
        gl = next((g for g in self.findChildren(QGridLayout) if g.indexOf(self.labDialFreq) >= 0), None)
        if gl is None:
            return
        teile = {}
        for name in ("horizontalLayout_16", "verticalLayout_11", "verticalLayout_15"):
            lay = self.findChild(QLayout, name)
            if lay is None or gl.indexOf(lay) < 0:
                return
            teile[name] = lay
        for lay in teile.values():
            gl.removeItem(lay)
            lay.setParent(None)
        spalte = QVBoxLayout()
        spalte.setSpacing(6)
        spalte.addLayout(teile["horizontalLayout_16"])
        reihe = QHBoxLayout()
        reihe.setSpacing(6)
        reihe.addLayout(teile["verticalLayout_11"], 1)
        zweite = QVBoxLayout()                      # zweite Spalte der Betriebsarten, Abstand wie zwischen den Zeilen
        beide = QHBoxLayout()
        beide.setSpacing(5)
        beide.addLayout(teile["verticalLayout_15"])
        beide.addLayout(zweite)
        dritte = QVBoxLayout()                      # dritte Spalte: die Schreib-Betriebsarten ab 1.3.190
        beide.addLayout(dritte)
        reihe.addLayout(beide)
        spalte.addLayout(reihe, 1)
        gl.addLayout(spalte, 0, 2, 3, 2)
        self._linke_spalte = spalte
        # Modus-Knöpfe höher: sie teilen sich die Höhe, kleine Lücken statt großer
        from PyQt5.QtWidgets import QSizePolicy, QSpacerItem
        knoepfe = teile["verticalLayout_15"]
        knoepfe.setSpacing(5)
        for i in reversed(range(knoepfe.count())):
            it = knoepfe.itemAt(i)
            if isinstance(it, QSpacerItem):
                knoepfe.removeItem(it)
                continue
            w = it.widget()
            if w is not None:
                w.setSizePolicy(w.sizePolicy().horizontalPolicy(), QSizePolicy.Expanding)
                w.setMinimumHeight(22)              # zehn Zeilen statt neun in derselben Höhe
                w.setMaximumHeight(46)
        zweite.setSpacing(5)
        dritte.setSpacing(5)
        for lay, namen in ((knoepfe, self.MODUS_UNTEN1), (zweite, self.MODUS_SPALTE2), (dritte, self.MODUS_SPALTE3)):
            for name in namen:
                w = getattr(self, name.lower() + "Button", None)
                if w is not None:
                    w.setSizePolicy(w.sizePolicy().horizontalPolicy(), QSizePolicy.Expanding)
                    w.setMinimumHeight(22)
                    w.setMaximumHeight(46)
                    lay.addWidget(w)
                    w.show()
        leer = _QWidget()                           # dritte Spalte: der zehnte Platz bleibt frei, die Zeilen bleiben bündig
        leer.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)
        leer.setMinimumHeight(22)
        leer.setMaximumHeight(46)
        dritte.addWidget(leer)
        self._modus_knopfbreite()

    def _freq_schrift(self, px):
        """Frequenzanzeige: Arial fett in px Bildpunkten, Farben nach Anzeige-Stil (rot außerhalb des Bandes)."""
        if getattr(self, "_freq_px", None) == px:
            return
        self._freq_px = px
        self.labDialFreq.setStyleSheet(dxm_anzeige.freq_qss(self.E.m.get("AnzeigeStil", dxm_anzeige.VORGABE), px,
                                                            bool(self.E.m.get("Dunkel"))))

    def anzeige_stil(self, stil=None):
        """Aussehen von Frequenzanzeige und Uhr setzen (None = gespeicherten Stil neu anwenden)."""
        if stil is not None:
            self.E.m["AnzeigeStil"] = dxm_anzeige.gueltig(stil)
            self.E.speichern()
        st = self.E.m.get("AnzeigeStil", dxm_anzeige.VORGABE)
        px = getattr(self, "_freq_px", None) or 36
        self._freq_px = None
        self._freq_schrift(px)
        self.labUTC.setStyleSheet(dxm_anzeige.uhr_qss(st, bool(self.E.m.get("Dunkel")), getattr(self, "_uhr_px", dxm_anzeige.UHR_PX)))

    def _anzeige_menue(self, lab, pos):
        from PyQt5.QtWidgets import QActionGroup, QMenu
        menue = QMenu(self)
        menue.addSection("Aussehen der Anzeige")
        grp = QActionGroup(menue)
        jetzt = dxm_anzeige.gueltig(self.E.m.get("AnzeigeStil", dxm_anzeige.VORGABE))
        for key, name in dxm_anzeige.STILE:
            act = menue.addAction(name)
            act.setCheckable(True)
            act.setChecked(key == jetzt)
            grp.addAction(act)
            act.triggered.connect(lambda _=False, k=key: self.anzeige_stil(k))
        menue.exec_(lab.mapToGlobal(pos))

    def eventFilter(self, obj, e):
        from PyQt5.QtCore import QEvent as _E
        if obj is getattr(self, "labDialFreq", None) and e.type() == _E.Resize:
            # Schrift so groß, wie das Feld es hergibt: höchstens 70 % der Höhe, Text mit Rand in der Breite
            from PyQt5.QtGui import QFont, QFontMetrics
            l = self.labDialFreq
            f = QFont("Arial")
            f.setBold(True)
            f.setPixelSize(100)
            breite100 = QFontMetrics(f).horizontalAdvance(l.text() or "28.074.00") or 1
            self._freq_schrift(dxm_anzeige.freq_px(l.height(), l.width(), breite100))
        if obj is getattr(self, "labUTC", None) and e.type() == _E.Resize:
            # Uhr: Schrift wie gewohnt; nur wenn das Feld schmaler ist als der Text, wird sie kleiner
            px = max(14, min(dxm_anzeige.UHR_PX, int((self.labUTC.width() - 24) * dxm_anzeige.UHR_PX / float(self._uhr_breite()[0]))))
            if px != getattr(self, "_uhr_px", dxm_anzeige.UHR_PX):
                self._uhr_px = px
                self.anzeige_stil()
        if obj is getattr(self, "labDialFreq", None) and e.type() == _E.Resize and getattr(self, "freqMarke", None):
            self.freqMarke.setGeometry(self.labDialFreq.rect())
        if obj is getattr(self, "labDialFreq", None) and e.type() == _E.MouseButtonPress and e.button() == Qt.LeftButton:
            s = dxm_anzeige.stelle_bei(self.labDialFreq, e.pos().x())
            if s is not None:
                self.freq_stelle_setzen(None if s == self._freq_stelle_jetzt() else s)
            return True
        if obj is getattr(self, "labDialFreq", None) and e.type() == _E.Wheel:
            d = e.angleDelta().y()
            if not d:
                return True
            schritte = d // 120 or (1 if d > 0 else -1)
            # gewählte Stelle (Dreieck) – sonst die Ziffer unter der Maus, neben den Ziffern 1 kHz wie früher
            s = self._freq_stelle_jetzt() or dxm_anzeige.stelle_bei(self.labDialFreq, e.pos().x()) or dxm_anzeige.STELLE_VORGABE
            self.setze_dial(max(0, self.dial + 10 ** s * schritte))
            return True
        return super().eventFilter(obj, e)

    def _freq_stelle_jetzt(self):
        """Die gewählte Stelle – höchstens die vorderste Ziffer der Anzeige (None: keine gewählt)."""
        s = getattr(self, "_freq_stelle", None)
        if s is None:
            return None
        return min(s, max(1, len(dxm_anzeige.ziffern_felder(self.labDialFreq)) or s))

    def freq_stelle_setzen(self, stelle):
        """Ziffernwahl der Frequenzanzeige: Stelle 1 (10 Hz) … 10, None = aus. Bleibt über den Neustart erhalten."""
        self._freq_stelle = dxm_anzeige.stelle_gueltig(stelle)
        self.E.m["FreqStelle"] = self._freq_stelle or 0
        self.E.speichern()
        self.freqMarke.setzen(self._freq_stelle)
        if self._freq_stelle is None:
            self.status("Ziffernwahl aus – das Mausrad verstellt die Ziffer unter der Maus.", 8000)
        else:
            self.status("Mausrad stellt jetzt die %s-Stelle (noch ein Klick auf die Ziffer: aus)."
                        % dxm_anzeige.STELLEN[self._freq_stelle], 8000)

    # ---------- Wasserfall: eigenes Fenster oder oben / Mitte / unten angedockt ----------
    PLAETZE = [("fenster", "Eigenes Fenster"), ("oben", "Oben andocken"), ("mitte", "In der Mitte (zwischen den Fenstern)"),
               ("unten", "Unten andocken")]

    def _wasserfall_einrichten(self):
        from PyQt5.QtWidgets import QDockWidget, QSplitter, QVBoxLayout, QWidget
        from PyQt5.QtWidgets import QStackedWidget
        from dxm_widegraph import WideGraph
        import dxm_panorama
        self.wide = WideGraph(self, eingebettet=True)
        self.wide.setMinimumHeight(170)
        # Der Wasserfall aus WSJT-X und der neue Look (wie die CW-Konsole) liegen übereinander – einer ist zu sehen
        self.wfNeu = dxm_panorama.WasserfallNeu(self)
        self.wfNeu.setMinimumHeight(170)
        self.wfNeu.originalWunsch.connect(lambda: self.wasserfall_look(False))
        self.wfNeu.abstimmen.connect(lambda hz: self.setze_dial(hz))
        self.wfHalter = QStackedWidget()
        self.wfHalter.addWidget(self.wide)
        self.wfHalter.addWidget(self.wfNeu)
        self._platz_wechsel = False
        # Dock für eigenes Fenster / oben / unten
        self.wfDock = QDockWidget("Wasserfall", self)
        self.wfDock.setObjectName("wasserfallDock")
        self.wfDock.setAllowedAreas(Qt.TopDockWidgetArea | Qt.BottomDockWidgetArea)
        self.wfDock.setFeatures(QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetFloatable |
                                QDockWidget.DockWidgetClosable)
        self.wfDock.setWidget(self.wfHalter)
        self.wfKopf = WasserfallKopf(self)               # eigene Titelleiste: Knöpfe Fenster / Oben / Mitte / Unten
        self.wfDock.setTitleBarWidget(self.wfKopf)
        self.addDockWidget(Qt.BottomDockWidgetArea, self.wfDock)
        self.wfDock.hide()
        self.wfDock.topLevelChanged.connect(self._dock_gezogen)
        self.wfDock.setToolTip("Am Rand ziehen: Wasserfall größer oder kleiner.\nTitelleiste ziehen: oben/unten andocken oder herauslösen.")
        self.wfDock.dockLocationChanged.connect(self._dock_gezogen)
        # Mitte: verschiebbare Trennung zwischen den Reitern und dem Bedienteil
        lay = QMainWindow.centralWidget(self).layout()
        idx = lay.indexOf(self.mainTabs)
        stretch = lay.stretch(idx)
        lay.removeWidget(self.mainTabs)
        self.mitte = GriffSplitter(Qt.Vertical)
        self.mitte.setChildrenCollapsible(False)
        self.mitte.setHandleWidth(9)
        self.mitte.addWidget(self.mainTabs)
        # Die Reiter nehmen sonst die Mindesthöhe der größten Seite (Gesucht & Alarm, Karte) –
        # mit Wasserfall in der Mitte passte das Fenster dann nicht mehr auf den Bildschirm.
        self.mainTabs.setMinimumHeight(110)
        self.mitteHalter = QWidget()
        hl = QVBoxLayout(self.mitteHalter)
        hl.setContentsMargins(0, 2, 0, 0)
        hl.setSpacing(0)
        self.wfKopfMitte = WasserfallKopf(self)          # dieselbe Leiste, wenn er in der Mitte sitzt
        hl.addWidget(self.wfKopfMitte)
        self.mitte.addWidget(self.mitteHalter)
        self.mitteHalter.hide()
        lay.insertWidget(idx, self.mitte, stretch)
        # Menü Ansicht → Wasserfall-Platz
        from PyQt5.QtWidgets import QActionGroup, QMenu
        menue = QMenu("Wasserfall-Platz", self)
        g = QActionGroup(self)
        self.platzAktionen = {}
        for key, text in self.PLAETZE:
            a = QAction(text, self, checkable=True)
            a.triggered.connect(lambda _=False, k=key: self.wasserfall_platz(k, zeigen=True))
            g.addAction(a)
            menue.addAction(a)
            self.platzAktionen[key] = a
        menue.addSeparator()
        aus = QAction("Wasserfall ausblenden", self)
        aus.triggered.connect(self.wasserfall_aus)
        menue.addAction(aus)
        self.menuView.insertMenu(self.actionWide_Waterfall, menue)
        self.actionWfNeu = QAction("Wasserfall im neuen Look (wie die CW-Konsole)", self, checkable=True)
        self.actionWfNeu.setToolTip("NORMAL/3D, REF, FARBE, GROSS, TEMPO und das Band-Spektrum vom Funkgerät.\n"
                                    "Aus: der Wasserfall aus WSJT-X.")
        self.actionWfNeu.toggled.connect(lambda an: self.wasserfall_look(an))
        self.actionWfNeu.triggered.connect(self._look_menue)
        self.menuView.insertAction(self.actionWide_Waterfall, self.actionWfNeu)
        self.wasserfall_look(bool(self.E.m.get("WfNeu", True)))
        # Angedockt (oben/Mitte/unten) nur auf dem Hauptreiter Bandaktivität – auf Karte, Gesucht & Alarm,
        # Stationen und Logbuch weg, damit dort der ganze Platz frei ist. Als eigenes Fenster bleibt er stehen.
        self._haupt_reiter = self.mainTabs.widget(0)
        self._wf_reiter_weg = False
        self.mainTabs.currentChanged.connect(self._wasserfall_reiter)
        # an, aber in der Mitte eingeklappt (ganz nach unten geschoben): nur die Leiste zum Hochziehen steht da
        self._wf_eingeklappt = False
        platz = self.E.m.get("WfPlatz", "fenster")
        offen = bool(self.E.m.get("WfOffen", False))
        eingeklappt = offen and platz == "mitte" and bool(self.E.m.get("WfEingeklappt", False))
        self.wasserfall_platz(platz, zeigen=offen and not eingeklappt)
        self._wf_eingeklappt = eingeklappt
        self._wasserfall_reiter()
        # Unter den Reitern eine Leiste zum Hochziehen: holt den Wasserfall in die Mitte. Ganz nach unten
        # geschoben verschwindet er wieder, dann steht die Leiste wieder da.
        self.mitte.setCollapsible(1, True)
        self.mitte.splitterMoved.connect(self._mitte_bewegt)
        self.ziehLeiste = ZiehLeiste(self)
        lay.insertWidget(lay.indexOf(self.mitte) + 1, self.ziehLeiste, 0)
        # Steht kein Wasserfall in der Mitte (er ist aus oder an einem anderen Platz), verschiebt die Leiste nur
        # die Unterkante der Listen: Das Bedienteil rückt mit hoch, der Platz bleibt ganz unten im Fenster frei –
        # unter der Leiste erscheint nichts, und der Wasserfall wird weder eingeschaltet noch verschoben.
        self._mitte_stretch = stretch
        self.untenFrei = FreiUnten()
        lay.addWidget(self.untenFrei, 0)
        self.untenFrei.hide()
        try:
            self._leiste_hoch = 0 if (offen and platz != "fenster") else max(0, int(self.E.m.get("LeisteHoch", 0) or 0))
        except (TypeError, ValueError):
            self._leiste_hoch = 0
        self._frei_setzen()
        self.ziehLeiste.pruefen()

    def wasserfall_platz(self, platz, zeigen=True):
        if platz not in dict(self.PLAETZE):
            platz = "fenster"
        self._platz_wechsel = True
        if zeigen or platz != "mitte":
            self._wf_eingeklappt = False
            self.E.m["WfEingeklappt"] = False
        # War die Leiste hochgeschoben und der Wasserfall kommt jetzt in die Mitte, bekommt er genau diesen Platz.
        # Wird er oben oder unten angedockt, rückt das Bedienteil wieder nach unten (sonst blieben für die Listen
        # nur ein paar Zeilen). Im eigenen Fenster bleibt die Leiste, wo sie ist.
        fertig = hasattr(self, "untenFrei")
        in_mitte = zeigen and platz == "mitte" and fertig
        andocken = zeigen and platz in ("oben", "unten") and fertig and not getattr(self, "_reiter_zurueck", False)
        frei_war = self.leiste_hoch() if in_mitte else 0
        listen_war = self.mitte.height()
        if in_mitte or andocken:
            self._leiste_unten()
        try:
            self.E.m["WfPlatz"] = platz
            self.platzAktionen[platz].setChecked(True)
            for k in (self.wfKopf, self.wfKopfMitte):
                k.platz(platz)
            if platz == "mitte":
                self.wfDock.hide()
                self.mitteHalter.layout().addWidget(self.wfHalter)
                self.wfHalter.show()
                self.mitteHalter.setVisible(zeigen)
                passt = False
                if frei_war:                                # er steht genau in dem Platz, den die Leiste frei gemacht hat
                    self._leiste_pruefen()
                    QMainWindow.centralWidget(self).layout().activate()
                    unten = self.mitte.height() - self.mitte.handleWidth() - listen_war
                    if unten >= self.mitteHalter.minimumSizeHint().height():
                        self.mitte.setSizes([listen_war, unten])
                        passt = True
                g = self.E.m.get("WfMitte")
                if passt:
                    pass
                elif isinstance(g, (list, tuple)) and len(g) == 2 and min(g) > 60:
                    self.mitte.setSizes(g)
                else:
                    h = max(400, self.mitte.height())
                    self.mitte.setSizes([int(h * 0.5), int(h * 0.5)])
            else:
                self.mitteHalter.hide()
                self.mitte.setSizes([100000, 0])            # Mitte frei machen, sonst fehlt unten Platz
                if self.wfDock.widget() is not self.wfHalter:
                    self.wfDock.setWidget(self.wfHalter)
                    self.wfHalter.show()
                if platz == "fenster":
                    self.wfDock.setFloating(True)
                    geo = self.E.m.get("WfDockGeo")
                    if geo:
                        from PyQt5.QtCore import QByteArray
                        self.wfDock.restoreGeometry(QByteArray.fromBase64(geo.encode()))
                    else:
                        self.wfDock.resize(int(self.E.m.get("WfPlotWidth", 918)) + 20, 330)
                        self.wfDock.move(self.geometry().left() + 40, self.geometry().top() + 60)
                else:
                    self.wfDock.setFloating(False)
                    self.addDockWidget(Qt.TopDockWidgetArea if platz == "oben" else Qt.BottomDockWidgetArea, self.wfDock)
                    # so hoch wie gewünscht, aber nie so hoch, dass unten das Bedienteil abgeschnitten wird
                    cw = QMainWindow.centralWidget(self)
                    frei = cw.height() + self.wfDock.height() - cw.minimumSizeHint().height() - 6
                    hoehe = max(160, min(int(self.E.m.get("WfDockHoehe", 260)), frei))
                    self.resizeDocks([self.wfDock], [hoehe], Qt.Vertical)
                    QTimer.singleShot(0, lambda h=hoehe: self.resizeDocks([self.wfDock], [h], Qt.Vertical))
                self.wfDock.setVisible(zeigen)
                if zeigen:
                    self.wfDock.raise_()
        finally:
            self._platz_wechsel = False
        self._frei_setzen()
        self._leiste_pruefen()
        self.wide.info(self.dial)
        self.wide.marker(self.rx_freq, self.tx_freq)
        self.wfNeu.info(self.dial)
        self.wfNeu.marker(self.rx_freq, self.tx_freq)

    def wasserfall_look(self, neu):
        """Wasserfall im neuen Look (wie die CW-Konsole) oder der aus WSJT-X."""
        neu = bool(neu)
        self.wide.gross_zurueck()                        # großes Fenster des Originals zu (es kommt zurück)
        if not neu:
            self.wfNeu.gross_zurueck()                   # großes Fenster zu, das Bild kommt zurück
        else:
            self.wfNeu.einstellungen_lesen()             # Breite, Balken, Rufzeichen wie im WSJT-X-Wasserfall
        self.wfHalter.setCurrentWidget(self.wfNeu if neu else self.wide)
        self.E.m["WfNeu"] = neu
        a = getattr(self, "actionWfNeu", None)
        if a is not None and a.isChecked() != neu:
            a.blockSignals(True)
            a.setChecked(neu)
            a.blockSignals(False)

    def _look_menue(self, *_):
        """Ansicht → Wasserfall im neuen Look: Wer das Aussehen wählt, will den Wasserfall sehen. Ist er aus oder
        eingeklappt, wird er dabei gezeigt (sonst passierte beim Anklicken sichtbar nichts)."""
        if not (self.wfDock.isVisible() or self.mitteHalter.isVisible()):
            self.wasserfall()
        self._wasserfall_haken()

    def _band_verbinden(self):
        """Band-Spektrum: Wünsche des neuen Wasserfalls ans CAT, Zeilen und REF vom CAT zurück."""
        n, c = self.wfNeu, self.cat
        n.bandWunsch.connect(c.band_spektrum)
        n.spanneWunsch.connect(c.band_spanne)
        n.refWunsch.connect(c.band_ref)
        c.spektrum.connect(n.spektrum)
        c.band_stand.connect(n.band_stand)
        c.ref_stand.connect(n.ref_stand)
        c.band_rate.connect(n.band_rate)
        c.verbindung.connect(n.funk_stand)               # ohne Funkgerät springt der Ton-Wasserfall für BAND ein
        c.meldung.connect(lambda t: self.status(t, 10000))
        c.ptt_an.connect(n.sendet)
        n._band_gemeldet = None
        n._band_pruefen_bald()

    def _dock_gezogen(self, *_):
        """Mit der Maus herausgezogen oder oben/unten angedockt: Platz merken."""
        if self._platz_wechsel or self.E.m.get("WfPlatz") == "mitte":
            return
        if self.wfDock.isFloating():
            neu = "fenster"
        else:
            neu = "oben" if self.dockWidgetArea(self.wfDock) == Qt.TopDockWidgetArea else "unten"
        if self.E.m.get("WfPlatz") == "fenster" and neu != "fenster" and getattr(self, "_leiste_hoch", 0):
            self._leiste_unten()                         # aus dem eigenen Fenster angedockt: Bedienteil wieder nach unten
        self.E.m["WfPlatz"] = neu
        self.platzAktionen[neu].setChecked(True)
        for k in (self.wfKopf, self.wfKopfMitte):
            k.platz(neu)

    def wasserfall_hochziehen(self):
        """Leiste hochgezogen, während der Wasserfall in der Mitte eingeklappt ist: wieder zeigen. Sonst nichts –
        die Leiste schaltet den Wasserfall nicht ein und holt ihn von keinem anderen Platz."""
        if not self._wf_eingeklappt:
            return False
        self._wf_reiter_weg = False
        self.wasserfall_platz("mitte", zeigen=True)
        return True

    # ----- Leiste ohne Wasserfall in der Mitte: Unterkante der Listen verschieben -----
    def _leiste_unten(self):
        """Leiste wieder ganz nach unten: die Listen reichen bis zum Bedienteil."""
        self._leiste_hoch = 0
        self.E.m["LeisteHoch"] = 0
        self._frei_setzen()

    def _frei_abstand(self):
        return max(0, QMainWindow.centralWidget(self).layout().spacing())

    def leiste_hoch(self):
        """So weit ist die Leiste gerade hochgeschoben (Pixel; 0: die Listen reichen bis zum Bedienteil)."""
        f = self.untenFrei
        return 0 if f.isHidden() else f.height() + self._frei_abstand()

    def leiste_setzen(self, hoch, grenze=None):
        """Leiste um so viele Pixel hochschieben: Listen kleiner, das Bedienteil rückt mit."""
        hoch = int(hoch) if grenze is None else min(int(hoch), int(grenze))
        self._leiste_hoch = hoch if hoch > self._frei_abstand() else 0
        self._frei_setzen()

    def _frei_setzen(self):
        """Freier Platz ganz unten: nur, wenn die Leiste hochgeschoben ist und kein Wasserfall in der Mitte steht
        (auch nicht eingeklappt) – und nur auf dem Hauptreiter (Karte, Logbuch … behalten die ganze Höhe)."""
        f = getattr(self, "untenFrei", None)
        if f is None:
            return
        lay = QMainWindow.centralWidget(self).layout()
        haupt = self.mainTabs.currentWidget() is self._haupt_reiter
        mitte = not self.mitteHalter.isHidden() or self._wf_eingeklappt
        h = self._leiste_hoch - self._frei_abstand() if haupt and not mitte else 0
        an = h > 0
        if an:
            f.hoehe(h)
        f.setVisible(an)
        # solange unten Platz frei bleibt, bekommen die Listen genau den Rest der Höhe
        lay.setStretch(lay.indexOf(self.mitte), 1 if an else self._mitte_stretch)

    def _mitte_bewegt(self, *_):
        """Trennleiste über dem Wasserfall in der Mitte ganz nach unten geschoben: Wasserfall einklappen. Er bleibt
        an, unter den Reitern steht wieder die Leiste zum Hochziehen. Aus ist er nur mit dem Kreuz oder dem Menü."""
        s = self.mitte.sizes()
        if len(s) > 1 and s[1] == 0 and self.mitteHalter.isVisible():
            self.mitteHalter.hide()
            self._wf_eingeklappt = True
            self.E.m["WfOffen"] = True
            self.E.m["WfEingeklappt"] = True
            self._leiste_pruefen()

    def _leiste_pruefen(self):
        z = getattr(self, "ziehLeiste", None)
        if z is not None:
            z.pruefen()

    def _wasserfall_menue(self, an):
        """Ansicht → Wasserfall: Haken setzen zeigt ihn (am gewählten Platz), Haken weg schaltet ihn aus."""
        if an:
            self.wasserfall()
        else:
            self.wasserfall_aus()
            self.E.m["WfOffen"] = False
        self._wasserfall_haken()

    def _wasserfall_haken(self):
        a = getattr(self, "actionWide_Waterfall", None)
        if a is not None and hasattr(self, "wfDock"):
            a.setChecked(bool(self._wasserfall_sichtbar()))

    def wasserfall(self):
        self._wf_reiter_weg = False
        self.wasserfall_platz(self.E.m.get("WfPlatz", "fenster"), zeigen=True)
        self._wasserfall_reiter()

    def wasserfall_aus(self):
        self._wf_reiter_weg = False
        self._wf_eingeklappt = False
        self.E.m["WfEingeklappt"] = False
        self.wfDock.hide()
        self.mitteHalter.hide()
        self._leiste_pruefen()

    def _wasserfall_reiter(self, *_):
        """Reiterwechsel: angedockter Wasserfall nur auf dem Hauptreiter (Bandaktivität / Rx-Frequenz)."""
        if not hasattr(self, "_haupt_reiter"):
            return
        haupt = self.mainTabs.currentWidget() is self._haupt_reiter
        angedockt = self.E.m.get("WfPlatz", "fenster") in ("oben", "mitte", "unten")
        if not haupt and angedockt and self._wasserfall_sichtbar() and not self._wf_eingeklappt:
            if self.mitteHalter.isVisible():
                self.E.m["WfMitte"] = self.mitte.sizes()      # Aufteilung merken, für die Rückkehr
            elif self.wfDock.isVisible() and not self.wfDock.isFloating():
                self.E.m["WfDockHoehe"] = self.wfDock.height()
            self.wfDock.hide()
            self.mitteHalter.hide()
            self._wf_reiter_weg = True
        elif haupt and self._wf_reiter_weg:
            self._wf_reiter_weg = False
            if angedockt:
                self._reiter_zurueck = True              # nur wieder zeigen – die Leiste bleibt, wo sie war
                try:
                    self.wasserfall_platz(self.E.m.get("WfPlatz"), zeigen=True)
                finally:
                    self._reiter_zurueck = False
        self._frei_setzen()

    def _wasserfall_sichtbar(self):
        """Wasserfall an: zu sehen, auf einem anderen Reiter nur weggeräumt oder in der Mitte eingeklappt."""
        return (self.wfDock.isVisible() or self.mitteHalter.isVisible() or bool(getattr(self, "_wf_reiter_weg", False))
                or bool(getattr(self, "_wf_eingeklappt", False)))

    def _wasserfall_merken(self):
        self.E.m["WfOffen"] = self._wasserfall_sichtbar()
        self.E.m["WfEingeklappt"] = bool(getattr(self, "_wf_eingeklappt", False))
        self.E.m["LeisteHoch"] = int(getattr(self, "_leiste_hoch", 0))
        self.E.m["WfControls"] = self.wide.cbControls.isChecked()
        if self.wfDock.isFloating():
            self.E.m["WfDockGeo"] = bytes(self.wfDock.saveGeometry().toBase64()).decode()
        elif self.wfDock.isVisible():
            self.E.m["WfDockHoehe"] = self.wfDock.height()
        if self.mitteHalter.isVisible():
            self.E.m["WfMitte"] = self.mitte.sizes()

    def farbschema(self, schema):
        """Menü Ansicht → Farbschema: Hell oder Dunkel (ICOM)."""
        import dxm_farben
        if schema == "hell":
            self.actionUse_Dark_Style.setChecked(False)
            self._schema_menue_setzen()
            return
        alt = dxm_farben.variante()
        self.E.m["DunkelStil"] = schema
        dxm_farben.setzen(schema)
        if self.actionUse_Dark_Style.isChecked():
            if alt != schema:
                self.dunkel(True)
        else:
            self.actionUse_Dark_Style.setChecked(True)
        self.E.speichern()

    def _schema_menue_setzen(self):
        import dxm_farben
        akt = getattr(self, "_schema_aktionen", {})
        jetzt = dxm_farben.variante() if self.E.m.get("Dunkel") else "hell"
        for k, a in akt.items():
            a.blockSignals(True)
            a.setChecked(k == jetzt)
            a.blockSignals(False)

    def dunkel(self, an):
        self.E.m["Dunkel"] = bool(an)
        self.E.speichern()
        stil_setzen(QApplication.instance(), an)
        self._knoepfe_stil(an)
        if getattr(self, "smeter", None) is not None:
            self.smeter.nacht = bool(an)
            self.smeter.update()
        for b in (self.decodedTextBrowser, self.decodedTextBrowser2):
            b.farben_pruefen()
        for kopf in (getattr(self, "wfKopf", None), getattr(self, "wfKopfMitte", None)):
            if kopf is not None:
                kopf.farben()
        if getattr(self, "wide", None) is not None:
            self.wide.farben(bool(an))                # Frequenzskala über dem Wasserfall
        if getattr(self, "knopfStil", None) is not None:
            self.knopfStil._tip()
        self._schema_menue_setzen()
        self.anzeige_stil()                       # „Automatisch“: Frequenzanzeige und Uhr wechseln mit
        self.setze_dial(self.dial, still=True)
        if self.karte:
            self.karte.neu_zeichnen()

    # ---------- Pwr- und NF-Regler ----------
    # schlanker Regler wie im Original, gefüllter Teil giftgrün
    REGLER_QSS = """
        QSlider:vertical {{ min-width: 22px; }}
        QSlider::groove:vertical {{ width: 6px; border-radius: 3px; margin: 2px 0; background: {leer}; }}
        QSlider::{voll}:vertical {{ background: #39ff14; border-radius: 3px; }}
        QSlider::{rest}:vertical {{ background: {leer}; border-radius: 3px; }}
        QSlider::handle:vertical {{ height: 10px; margin: 0 -5px; border-radius: 4px;
            background: #9aa3ad; border: 1px solid #5c6672; }}
        QSlider::handle:vertical:hover {{ background: #c3cad2; }}
    """

    def _regler(self):
        from PyQt5.QtWidgets import QGridLayout, QSlider

        class NFRegler(QSlider):
            def mouseDoubleClickEvent(s2, e):        # Doppelklick = zurück auf 0 dB
                s2.setValue(0)

        gl = next((l for l in self.findChildren(QGridLayout) if l.indexOf(self.outAttenuation) >= 0), None)
        self.nfRegler = NFRegler(Qt.Vertical)
        self.nfRegler.setRange(-300, 300)             # 0,1 dB
        self.nfRegler.setSingleStep(5)
        self.nfRegler.setPageStep(30)
        self.nfRegler.setValue(int(round(float(self.E.m.get("NFdB", 0)) * 10)))
        self.nfRegler.setToolTip("NF-Eingang (Empfang) lauter oder leiser, ohne Windows-Einstellungen.\n"
                                 "Ziel: Pegelanzeige links etwa 30–50 dB. Doppelklick = 0 dB.")
        self.nfLabel = QLabel()
        self.nfLabel.setAlignment(Qt.AlignCenter)
        self.nfLabel.setToolTip(self.nfRegler.toolTip())
        # Pwr- und NF-Regler direkt rechts neben die Pegelanzeige
        from PyQt5.QtWidgets import QHBoxLayout, QVBoxLayout
        zeile = next((l for l in self.findChildren(QHBoxLayout) if l.indexOf(self.signal_meter_widget) >= 0), None)
        if zeile is not None:
            if gl is not None:
                gl.removeWidget(self.label)
                gl.removeWidget(self.outAttenuation)
            stelle = zeile.indexOf(self.signal_meter_widget) + 1
            for lab, sl in ((self.label, self.outAttenuation), (self.nfLabel, self.nfRegler)):
                spalte = QVBoxLayout()
                spalte.setContentsMargins(0, 0, 0, 0)
                spalte.setSpacing(2)
                spalte.addWidget(lab, 0, Qt.AlignHCenter)
                spalte.addWidget(sl, 1, Qt.AlignHCenter)
                zeile.insertLayout(stelle, spalte)
                stelle += 1
        elif gl is not None:
            gl.addWidget(self.nfLabel, 0, 8)
            gl.addWidget(self.nfRegler, 1, 8, 2, 1, Qt.AlignHCenter)
        self.outAttenuation.setValue(int(self.E.m.get("Pwr", 0)))
        self.outAttenuation.setToolTip("Pwr = NF-Pegel (Sound) zum Funkgerät, damit stellst du die ALC ein – nicht die Sendeleistung.\nOben = voller Pegel (0 dB), nach unten leiser. Die Leistung stellst du am Funkgerät ein.")
        self.outAttenuation.valueChanged.connect(self._pwr_geaendert)
        self.nfRegler.valueChanged.connect(self._nf_geaendert)
        self._clip_bis = 0
        # feste Breite für die dB-Anzeige, damit beim Regeln nichts hin und her springt (Platz für „-45,0 dB“ fett)
        from PyQt5.QtGui import QFont, QFontMetrics
        f = QFont(self.label.font())
        f.setPointSize(8)
        f.setBold(True)
        breit = QFontMetrics(f).horizontalAdvance("-45,0 dB") + 12
        for lab in (self.label, self.nfLabel):
            lab.setFixedWidth(breit)
            lab.setAlignment(Qt.AlignCenter)
        self._pwr_geaendert(self.outAttenuation.value())
        self._nf_geaendert(self.nfRegler.value())

    def _reiter_stil(self, dunkel):
        """Reiter als Karteikarten: oben rund, der aktive mit giftgrünem Balken oben (Vorschlag B)."""
        if not hasattr(self, "mainTabs"):
            return
        import dxm_farben as F
        c = dict(tab=F.d("knopf"), fg=F.d("text"), mut=F.d("reiter_mut"), rand=F.d("rand"), aktiv=F.d("fenster"),
                 akzent=F.d("akzent")) if dunkel else \
            dict(tab="#e3e6ea", fg="#1f2937", mut="#3f4a59", rand="#b9c0ca", aktiv="#f8f8f8", akzent="#39ff14")
        self.mainTabs.setStyleSheet(("""
            QTabWidget::tab-bar {{ left: 6px; }}
            QTabBar::tab {{ background: {tab}; color: {mut}; border: 1px solid {rand}; border-bottom: none;
                border-top-left-radius: 8px; border-top-right-radius: 8px; padding: 5px 18px; margin-right: 3px; margin-top: 4px; }}
            QTabBar::tab:selected {{ background: {aktiv}; color: {fg}; border-top: 4px solid {akzent}; margin-top: 0px; }}
            QTabBar::tab:hover:!selected {{ border-top: 2px solid {akzent}; margin-top: 2px; color: {fg}; }}
        """).format(**c))

    def _regler_stil(self, dunkel):
        if not hasattr(self, "nfRegler"):
            return
        import dxm_farben as F
        leer = F.d("regler_leer") if dunkel else "#b8c0cc"
        for sl in (self.outAttenuation, self.nfRegler):
            # grün ist bei beiden Reglern der Teil unterhalb des Griffs
            voll, rest = "add-page", "sub-page"
            sl.setStyleSheet(self.REGLER_QSS.format(leer=leer, voll=voll, rest=rest))

    def _zahl(self, x):
        t = "%+.1f" % x if x else "0,0"
        return t.replace(".", ",") if self.lang != "en" else t.replace(",", ".")

    def _pwr_geaendert(self, v):
        self.E.m["Pwr"] = int(v)
        self.label.setText("Pwr<br><span style='font-size:8pt'>%s dB</span>" % self._zahl(-v / 10.0))

    def _nf_geaendert(self, v):
        self.E.m["NFdB"] = v / 10.0
        if self.empfang:
            self.empfang.nf_setzen(v / 10.0)
        self._nf_anzeige(0)

    def _nf_anzeige(self, clip):
        if clip:
            self._clip_bis = time.time() + 2
        rot = time.time() < self._clip_bis
        self.nfLabel.setText("NF<br><span style='font-size:8pt;%s'>%s dB</span>"
                             % ("color:#ff4040;font-weight:bold" if rot else "", self._zahl(self.nfRegler.value() / 10.0)))
        self.nfLabel.setToolTip(("Übersteuert! NF-Regler etwas herunter.\n" if rot else "") + self.nfRegler.toolTip())

    def _ecke_stil(self, dunkel):
        if hasattr(self, "knopfStil"):
            self.knopfStil.setzen(dunkel)

    def _griffe_stil(self, dunkel):
        """Trennleiste zwischen Hauptfenster und angedocktem Wasserfall gut sichtbar (zum Ziehen)."""
        import dxm_farben as F
        # dunkel: Leiste im Grundton, nur die Griffpunkte grau – kein grauer Balken quer durchs Fenster
        grund, hover = (F.d("griff"), F.d("hover")) if dunkel else ("#b9c3d6", "#2a6bd8")
        self.griff_punkte = QColor(F.d("griff_punkte")) if dunkel else QColor(255, 255, 255, 220)
        self.setStyleSheet("QMainWindow::separator { height: 9px; width: 9px; background: %s; }"
                           "QMainWindow::separator:hover { background: %s; }" % (grund, hover))
        if hasattr(self, "mitte"):
            self.mitte.farben(grund, hover)
            self.js8Hoch.farben(grund, hover)
        self._rahmen_stil(dunkel)
        if getattr(self, "freiText", None) is not None:
            self.frei_stil()
        if hasattr(self, "ziehLeiste"):
            self.ziehLeiste.update()

    def _rahmen_stil(self, dunkel):
        """Gleicher Rahmen rundherum für alle Textfenster und Listen. Windows zeichnet sonst Textfelder nur unten
        dunkel, Tabellen dagegen auf allen vier Seiten."""
        import dxm_farben as F
        rand = F.d("rand") if dunkel else "#6b7280"
        for name in ("decodedTextBrowser", "decodedTextBrowser2", "js8Verlauf", "js8Eingabe", "js8Rufe", "js8Plan"):
            b = getattr(self, name, None)
            if b is None:
                continue
            stil = "#%s {border: 1px solid %s;" % (name, rand)
            if name == "js8Verlauf" and not dunkel:
                stil += " background-color: #fff7da;"       # Verlauf hell gelb wie in JS8Call
            stil += "}"
            if name == "js8Rufe":
                stil += " QHeaderView::section {padding: 2px 3px;}"
            if b.styleSheet() != stil:
                b.setStyleSheet(stil)

    def _knoepfe_stil(self, dunkel):
        """Knöpfe mit eigenem Stylesheet (nur :checked) bekämen im dunklen Stil einen hellen Grund – Grundfarbe ergänzen."""
        import dxm_farben as F
        basis = "QPushButton {%s} " % F.d("knopf_qss")
        ausnahmen = set(BAND_BTN) | set(VHF_KNOPF) | {"ft8Button", "DX_Call_Button", "readFreq"}
        self._ecke_stil(dunkel)
        self._griffe_stil(dunkel)
        if hasattr(self, "_automatik_stil"):
            self._automatik_stil(dunkel)
        for name in ("lookupButton", "addButton", "ignoreButton"):      # nie abgeschnitten, in beiden Stilen
            b = getattr(self, name, None)
            if b is not None:
                b.setMinimumWidth(0)
                b.setMinimumWidth(b.sizeHint().width())
        self._regler_stil(dunkel)
        self._reiter_stil(dunkel)
        # Bandaktivität, Rx-Frequenz, Stationen, Logbuch und die drei Listen unter „Gesucht & Alarm“:
        # im dunklen Stil anthrazit wie der ICOM-Grund, Eingabefelder bleiben schwarz wie die Anzeigen
        alarm = getattr(self, "alarm", None)
        flaechen = [getattr(self, "decodedTextBrowser", None), getattr(self, "decodedTextBrowser2", None),
                    getattr(getattr(self, "stationen", None), "t", None), getattr(getattr(self, "logbuch", None), "tab", None),
                    getattr(getattr(alarm, "gesucht", None), "liste", None), getattr(alarm, "laender", None),
                    getattr(getattr(alarm, "dxe", None), "liste", None), getattr(getattr(self, "spots", None), "t", None)]
        for wdg in flaechen:
            if wdg is None:
                continue
            pal = QPalette(QApplication.palette())
            if dunkel:
                pal.setColor(QPalette.Base, QColor(F.d("nachrichten")))
                pal.setColor(QPalette.AlternateBase, QColor(F.d("basis2")))
            wdg.setPalette(pal)
            if hasattr(wdg, "viewport"):
                wdg.viewport().setPalette(pal)        # die Fläche mit den Zeilen hat eine eigene Palette
        # Spaltenüberschriften (grauer Balken aus der WSJT-X-Vorlage): Schrift passend zum Grau
        from widgets.displaytext import lesbar
        for lab in (self.lh_decodes_headings_label, self.rh_decodes_headings_label):
            pal = lab.palette()
            pal.setColor(QPalette.WindowText, lesbar(None, pal.color(QPalette.Window)))
            lab.setPalette(pal)
        for b in self.findChildren(QPushButton):
            if b.objectName() in ausnahmen:
                continue
            orig = b.property("dxm_orig_ss")
            if orig is None:
                orig = b.styleSheet()
                b.setProperty("dxm_orig_ss", orig)
            if orig:
                b.setStyleSheet((basis + orig) if dunkel else orig)
            elif F.d("knopf_an_qss"):
                # ICOM: auch die übrigen Knöpfe schwarz glänzend – Breite wie vorher (das Stylesheet ließe sie schrumpfen)
                if dunkel:
                    if b.property("dxm_min_w") is None:
                        b.setProperty("dxm_min_w", b.minimumWidth())
                        b.setProperty("dxm_hint_w", b.sizeHint().width())
                    b.setStyleSheet("QPushButton {%s} QPushButton:hover {%s} QPushButton:checked {%s}"
                                    % (F.d("knopf_qss"), F.d("knopf_hover_qss"), F.d("knopf_an_qss")))
                    if b.maximumWidth() > 10000:
                        b.setMinimumWidth(max(int(b.property("dxm_min_w")), int(b.property("dxm_hint_w"))))
            if not dunkel or not F.d("knopf_an_qss"):
                if not orig and b.property("dxm_min_w") is not None:
                    b.setStyleSheet("")
                    b.setMinimumWidth(int(b.property("dxm_min_w")))

    def _knoepfe_schrift(self):
        """Nach einem Wechsel der Programmschrift: Knopfbreiten neu bestimmen wie beim Programmstart. Die Breiten,
        die _knoepfe_stil sich gemerkt hat, gelten für die alte Schrift – Knöpfe zuerst auf den Stil der Vorlage
        zurück, das Gemerkte vergessen, dann den Stil neu anwenden."""
        for b in self.findChildren(QPushButton):
            orig = b.property("dxm_orig_ss")
            if orig:
                b.setStyleSheet(orig)
            elif b.property("dxm_min_w") is not None:
                b.setStyleSheet("")
                b.setMinimumWidth(int(b.property("dxm_min_w")))
                b.setProperty("dxm_min_w", None)
                b.setProperty("dxm_hint_w", None)
        self._knoepfe_stil(bool(self.E.m.get("Dunkel", False)))

    def sprache(self, code):
        if code == self.E.m.get("Sprache", "de"):
            return
        self.lang = code
        self.E.m["Sprache"] = code
        self.E.speichern()
        log("Sprache: %s – Neustart" % code)
        # gleich neu starten, damit die ganze Oberfläche in der neuen Sprache kommt
        from dxm_update import neu_starten
        neu_starten(self)

    def karte_fenster(self, an):
        """Karte aus dem Reiter in ein eigenes, großes Fenster holen – und zurück."""
        from PyQt5.QtCore import QByteArray
        from PyQt5.QtWidgets import QPushButton, QVBoxLayout, QWidget
        app = self
        if an and self._karte_fenster is None:
            class Fenster(QWidget):
                def keyPressEvent(self, e):
                    if e.key() == Qt.Key_F11:
                        self.showNormal() if self.isFullScreen() else self.showFullScreen()
                    elif e.key() == Qt.Key_Escape and self.isFullScreen():
                        self.showNormal()
                    else:
                        super().keyPressEvent(e)

                def closeEvent(self, e):
                    self._schliesst = True
                    app.E.m["KarteFensterGeo"] = bytes(self.saveGeometry().toBase64()).decode()
                    if not getattr(app, "_beenden", False):
                        app.karte.gross.setChecked(False)
                    e.accept()
            idx = self.mainTabs.indexOf(self.karte)
            platz = QWidget()
            lay = QVBoxLayout(platz)
            lay.addStretch(1)
            knopf = QPushButton("Die Karte ist im eigenen Fenster – zurück in den Reiter holen")
            knopf.clicked.connect(lambda: self.karte.gross.setChecked(False))
            lay.addWidget(knopf, 0, Qt.AlignCenter)
            lay.addStretch(1)
            self.mainTabs.removeTab(idx)
            self.mainTabs.insertTab(idx, platz, "Karte")
            self._karte_platz = platz
            f = Fenster(None)
            f.setWindowTitle("Karte – DX Expedition")
            f.setWindowIcon(self.windowIcon())
            QVBoxLayout(f).setContentsMargins(0, 0, 0, 0)
            f.layout().addWidget(self.karte)
            self.karte.show()
            geo = self.E.m.get("KarteFensterGeo")
            if geo:
                f.restoreGeometry(QByteArray.fromBase64(geo.encode()))
            else:
                f.resize(1400, 850)
            f.show()
            self._karte_fenster = f
            self.E.m["KarteFenster"] = True
            QTimer.singleShot(100, self.karte.aktualisieren)
        elif not an and self._karte_fenster is not None:
            f, self._karte_fenster = self._karte_fenster, None
            if f.isVisible() and not getattr(f, "_schliesst", False):
                f._schliesst = True
                f.close()
            idx = self.mainTabs.indexOf(self._karte_platz)
            self.mainTabs.removeTab(idx)
            self._karte_platz.deleteLater()
            self.mainTabs.insertTab(idx, self.karte, "Karte")
            self.mainTabs.setCurrentIndex(idx)
            f.deleteLater()
            if not getattr(self, "_beenden", False):
                self.E.m["KarteFenster"] = False
            self.karte.aktualisieren()

    def konfig_umbenennen(self):
        alt = self.E.m.get("Konfiguration", "Default")
        neu, ok = QInputDialog.getText(self, "Konfiguration umbenennen", "Neuer Name:", text=alt)
        if ok and neu.strip():
            self.E.m["Konfiguration"] = neu.strip()
            self.E.speichern()
            self.config_label.setText(neu.strip())
            self.config_label.setVisible(neu.strip() != "Default")
            self.menuConfig.actions()[0].setText(neu.strip())

    def ueber(self, seite=0):
        from dxm_ueber import UeberFenster
        UeberFenster(self, seite).exec_()

    def fehlerbericht(self):
        import dxm_fehlerbericht
        dxm_fehlerbericht.zeigen(self, log)

    def _fehler_hinweis(self):
        self.status("Unerwarteter Fehler – steht im Protokoll. Bitte melden: Hilfe → Fehlerbericht erstellen …", 30000)

    def cw_konsole(self):
        """Die Übergabe an die CW-Konsole (dxm_cw_konsole), beim ersten Gebrauch angelegt."""
        u = getattr(self, "_cw_konsole", None)
        if u is None:
            import dxm_cw_konsole
            u = self._cw_konsole = dxm_cw_konsole.Uebergabe(self, log)
        return u

    def closeEvent(self, e):
        self._beenden = True
        try:
            self.cw_konsole().beenden()
        except Exception:
            pass
        if getattr(self, "frei", None) is not None:
            self.frei.beenden()                 # Decoder für JTTY beenden
        if getattr(self, "udp", None):
            try:
                self.udp.schliessen()
            except Exception:
                pass
        if self._karte_fenster is not None:
            self._karte_fenster.close()
        try:
            self._smeter_geo_merken()
            self._smeter_intern = True
            self.smeterFenster.close()
        except Exception:
            pass
        try:
            self.archiv_speichern()
        except Exception as ex:
            log("Archiv: %s" % ex)
        try:
            self.sender.anhalten()
            self.cat.beenden()
            self.sprecher.beenden()
        except Exception:
            pass
        self.E.speichern()
        try:
            if self.psk:
                self.psk.beenden()
            if self.empfang:
                self.empfang.setzen({"aktiv": False})
        except Exception:
            pass
        if self.wide:
            self.wfNeu.schliessen()
            self.wide.gross_zurueck()
            self._wasserfall_merken()
            self.E.speichern()
        e.accept()


# ---------------------------------------------------------------------------
# Schalter Hell / Dunkel (oben rechts in der Menüleiste)
# ---------------------------------------------------------------------------
from PyQt5.QtCore import QPropertyAnimation, QEasingCurve, pyqtProperty, QRectF as _QRectF, QPointF as _QPointF
from PyQt5.QtWidgets import QWidget as _QWidget


class WasserfallKopf(_QWidget):
    """Titelleiste des Wasserfalls: zeigt, wo er sitzt, und dockt mit einem Klick um.
    An der freien Fläche lässt er sich wie gewohnt mit der Maus ziehen (Doppelklick: andocken/lösen)."""

    def __init__(self, app):
        super().__init__()
        from PyQt5.QtWidgets import QButtonGroup, QHBoxLayout, QLabel, QToolButton
        self.app = app
        self.setObjectName("wfKopf")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.farben()
        h = QHBoxLayout(self)
        h.setContentsMargins(8, 2, 4, 2)
        h.setSpacing(4)
        t = QLabel("Wasserfall")
        t.setToolTip("Hier anfassen und ziehen: frei verschieben oder oben/unten andocken.\n"
                     "Doppelklick: zwischen eigenem Fenster und angedockt wechseln.")
        h.addWidget(t)
        h.addStretch(1)
        h.addWidget(QLabel("Platz:"))
        self.gruppe = QButtonGroup(self)
        self.knoepfe = {}
        for key, text, tip in (("fenster", "⧉ Fenster", "Als eigenes Fenster"), ("oben", "▲ Oben", "Oben andocken"),
                               ("mitte", "◼ Mitte", "In der Mitte zwischen Bandaktivität und Bedienteil"),
                               ("unten", "▼ Unten", "Unten andocken")):
            b = QToolButton()
            b.setText(text)
            b.setToolTip(tip)
            b.setCheckable(True)
            b.setFocusPolicy(Qt.NoFocus)
            b.clicked.connect(lambda _=False, k=key: self.app.wasserfall_platz(k, zeigen=True))
            self.gruppe.addButton(b)
            h.addWidget(b)
            self.knoepfe[key] = b
        zu = QToolButton()
        zu.setObjectName("zu")
        zu.setText("✕")
        zu.setToolTip("Wasserfall ausblenden (wieder öffnen: Ansicht → Wasserfall)")
        zu.clicked.connect(self.app.wasserfall_aus)
        h.addSpacing(6)
        h.addWidget(zu)


    def farben(self):
        """Kopfleiste des Wasserfalls: hellgrau im hellen Stil, schwarz-grau im dunklen (ICOM)."""
        icom = bool(self.app.E.m.get("Dunkel"))
        c = dict(grund="#e9edf3", rand="#c4ccd8", text="#1f2937", knopf="#ffffff", hover="#dbe7fb",
                 an="#39ff14", an_text="#0a1a00", an_rand="#22b80a")
        if icom:
            c = dict(grund="#1a1a1a", rand="#494949", text="#f2f2f2", knopf="#2e2e2e", hover="#454545",
                     an="#008beb", an_text="#ffffff", an_rand="#5fb3ff")
        self.setStyleSheet((
            "#wfKopf{{background:{grund}; border-bottom:1px solid {rand}}}"
            "#wfKopf QLabel{{color:{text}; font-weight:bold; background:transparent}}"
            "#wfKopf QToolButton{{color:{text}; background:{knopf}; border:1px solid {rand}; border-radius:4px; padding:1px 8px}}"
            "#wfKopf QToolButton:hover{{background:{hover}}}"
            "#wfKopf QToolButton:checked{{background:{an}; color:{an_text}; border-color:{an_rand}; font-weight:bold}}"
            "#wfKopf QToolButton#zu{{background:transparent; border:none; font-size:14px}}"
            "#wfKopf QToolButton#zu:hover{{background:#dc2626; color:#ffffff}}").format(**c))
    def platz(self, key):
        b = self.knoepfe.get(key)
        if b is not None:
            b.setChecked(True)


class StilSchalter(_QWidget):
    """Schiebeschalter: links Sonne auf hellem Himmel, rechts Mond auf Nachthimmel."""
    umgeschaltet = pyqtSignal(bool)

    def __init__(self, dunkel=False):
        super().__init__()
        self._pos = 1.0 if dunkel else 0.0
        self._dunkel = dunkel
        self._ueber = False
        self.setFixedSize(54, 26)
        self.setCursor(Qt.PointingHandCursor)
        self._anim = QPropertyAnimation(self, b"lage", self)
        self._anim.setDuration(180)
        self._anim.setEasingCurve(QEasingCurve.InOutCubic)
        self._tip()

    def _tip(self):
        import dxm_farben
        self.setToolTip("Auf Hell umschalten" if self._dunkel else "Auf Dunkel (%s) umschalten" % dxm_farben.name())

    def getPos(self):
        return self._pos

    def setPos(self, v):
        self._pos = v
        self.update()

    lage = pyqtProperty(float, getPos, setPos)

    def setzen(self, dunkel, animiert=True):
        if dunkel == self._dunkel and abs(self._pos - (1.0 if dunkel else 0.0)) < 1e-3:
            return
        self._dunkel = dunkel
        self._tip()
        ziel = 1.0 if dunkel else 0.0
        if animiert and self.isVisible():
            self._anim.stop()
            self._anim.setStartValue(self._pos)
            self._anim.setEndValue(ziel)
            self._anim.start()
        else:
            self.setPos(ziel)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.rect().contains(e.pos()):
            self.setzen(not self._dunkel)
            self.umgeschaltet.emit(self._dunkel)

    def enterEvent(self, e):
        self._ueber = True
        self.update()

    def leaveEvent(self, e):
        self._ueber = False
        self.update()

    @staticmethod
    def _misch(a, b, t):
        return QColor(int(a.red() + (b.red() - a.red()) * t), int(a.green() + (b.green() - a.green()) * t),
                      int(a.blue() + (b.blue() - a.blue()) * t))

    def paintEvent(self, e):
        from PyQt5.QtGui import QPainter, QPainterPath, QPen, QLinearGradient, QRadialGradient
        t = self._pos
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = _QRectF(1, 1, self.width() - 2, self.height() - 2)
        rad = r.height() / 2
        # Himmel: Tag hellblau -> Nacht dunkelblau
        g = QLinearGradient(r.topLeft(), r.bottomLeft())
        g.setColorAt(0, self._misch(QColor("#7cc4f8"), QColor("#1b2a5c"), t))
        g.setColorAt(1, self._misch(QColor("#3b9ae8"), QColor("#0b1435"), t))
        p.setPen(QPen(self._misch(QColor("#2b7fc4"), QColor("#4f86f7") if self._ueber else QColor("#3b5aa8"), t), 1.2))
        if self._ueber and t < 0.5:
            p.setPen(QPen(QColor("#0a5bd3"), 1.6))
        p.setBrush(g)
        p.drawRoundedRect(r, rad, rad)
        # Sterne (Nacht) und Wölkchen (Tag)
        p.setPen(Qt.NoPen)
        if t > 0.05:
            p.setBrush(QColor(255, 255, 255, int(230 * t)))
            for x, y, d in ((9, 8, 1.6), (15, 15, 1.1), (21, 7, 1.3), (12, 19, 0.9), (25, 13, 0.8)):
                p.drawEllipse(_QPointF(x, y), d, d)
        if t < 0.95:
            p.setBrush(QColor(255, 255, 255, int(220 * (1 - t))))
            for cx, cy, rr in ((36, 16, 4.2), (41, 14, 5.0), (46, 16.5, 3.6)):
                p.drawEllipse(_QPointF(cx, cy), rr, rr * 0.8)
        # Schieber: Sonne links (Tag) oder Mond rechts (Nacht)
        k = r.height() - 4
        x = r.left() + 2 + (r.width() - 4 - k) * t
        kr = _QRectF(x, r.top() + 2, k, k)
        c = kr.center()
        p.setBrush(QColor(0, 0, 0, 45))
        p.drawEllipse(kr.translated(0, 1))
        if t < 0.5:
            sg = QRadialGradient(c - _QPointF(3, 3), k)
            sg.setColorAt(0, QColor("#fff7c2"))
            sg.setColorAt(0.55, QColor("#fcd34d"))
            sg.setColorAt(1, QColor("#f59e0b"))
            p.setBrush(sg)
            p.setPen(QPen(QColor("#e08a00"), 1))
            p.drawEllipse(kr)
        else:
            mg = QRadialGradient(c - _QPointF(3, 3), k)
            mg.setColorAt(0, QColor("#ffffff"))
            mg.setColorAt(1, QColor("#cfd8e8"))
            p.setBrush(mg)
            p.setPen(QPen(QColor("#9fb0d0"), 1))
            p.drawEllipse(kr)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#b4c0d6"))
            for dx, dy, d in ((-3.2, -2.5, 2.4), (3.0, 1.5, 1.8), (-1.0, 4.0, 1.3)):
                p.drawEllipse(c + _QPointF(dx, dy), d, d)


# ---------------------------------------------------------------------------
# Trennlinie mit Griff (Wasserfall in der Mitte größer/kleiner ziehen)
# ---------------------------------------------------------------------------
from PyQt5.QtWidgets import QSplitter, QSplitterHandle


class GriffHandle(QSplitterHandle):
    def __init__(self, o, parent):
        super().__init__(o, parent)
        self.setToolTip("Ziehen: Wasserfall größer oder kleiner. Ganz nach unten: einklappen (die Leiste bleibt zum Hochziehen).")
        self.setMouseTracking(True)
        self._ueber = False

    def enterEvent(self, e):
        self._ueber = True
        self.update()

    def leaveEvent(self, e):
        self._ueber = False
        self.update()

    def paintEvent(self, e):
        from PyQt5.QtGui import QPainter
        sp = self.splitter()
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(sp.hover if self._ueber else sp.grund))
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        punkte = getattr(sp.window(), "griff_punkte", None)
        p.setBrush(QColor(255, 255, 255, 220) if (self._ueber or punkte is None) else punkte)
        cx, cy = self.width() / 2, self.height() / 2
        for i in range(-3, 4):                     # Griffpunkte in der Mitte
            p.drawEllipse(int(cx + i * 9 - 2), int(cy - 2), 4, 4)


class GriffSplitter(QSplitter):
    grund, hover = "#b9c3d6", "#2a6bd8"

    def createHandle(self):
        return GriffHandle(self.orientation(), self)

    def farben(self, grund, hover):
        self.grund, self.hover = grund, hover
        for i in range(self.count()):
            self.handle(i).update()


def _griff_malen(w, p, grund, hover, ueber, pfeile=False):
    """Trennleiste wie zwischen den Fenstern: Grundton, sieben Griffpunkte in der Mitte."""
    from PyQt5.QtGui import QPainter, QPen
    from PyQt5.QtCore import QPointF
    p.fillRect(w.rect(), QColor(hover if ueber else grund))
    p.setRenderHint(QPainter.Antialiasing)
    punkte = getattr(w.window(), "griff_punkte", None)
    farbe = QColor(255, 255, 255, 220) if (ueber or punkte is None) else QColor(punkte)
    p.setPen(Qt.NoPen)
    p.setBrush(farbe)
    cx, cy = w.width() / 2, w.height() / 2
    for i in range(-3, 4):
        p.drawEllipse(int(cx + i * 9 - 2), int(cy - 2), 4, 4)
    if pfeile:                                   # kleine Pfeile nach oben: hier lässt sich etwas hochziehen
        p.setPen(QPen(farbe, 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        for x in (cx - 62, cx + 62):
            p.drawPolyline(QPointF(x - 5, cy + 2), QPointF(x, cy - 2.5), QPointF(x + 5, cy + 2))


class FreiUnten(_QWidget):
    """Freier Platz ganz unten im Fenster, unter dem Bedienteil: so viel, wie die Leiste bei ausgeschaltetem
    Wasserfall hochgeschoben ist. Gibt nach, wenn das Fenster kleiner wird (Mindesthöhe 0)."""

    def __init__(self):
        super().__init__()
        from PyQt5.QtWidgets import QSizePolicy
        self._h = 0
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)

    def hoehe(self, h):
        h = max(0, int(h))
        if h != self._h:
            self._h = h
            self.updateGeometry()

    def sizeHint(self):
        from PyQt5.QtCore import QSize
        return QSize(0, self._h)

    def minimumSizeHint(self):
        from PyQt5.QtCore import QSize
        return QSize(0, 0)


class ZiehLeiste(_QWidget):
    """Leiste zwischen den Reitern (Bandaktivität / Rx-Frequenz) und dem Bedienteil, solange in der Mitte kein
    Wasserfall zu sehen ist. Sie lässt sich immer verschieben:
    - Wasserfall in der Mitte eingeklappt (ganz nach unten geschoben): nach oben ziehen zeigt ihn wieder.
    - sonst (Wasserfall aus oder an einem anderen Platz): sie verschiebt nur die Unterkante der Listen, das
      Bedienteil rückt mit. Es erscheint kein Wasserfall und keine Fläche; der Platz bleibt ganz unten im
      Fenster frei. Den Wasserfall schaltet sie nicht ein und holt ihn von keinem anderen Platz."""
    SCHWELLE = 10

    def __init__(self, haupt):
        super().__init__()
        self.haupt = haupt
        self.setFixedHeight(9)
        self.setCursor(Qt.SplitVCursor)
        self.setMouseTracking(True)
        self._ueber = False
        self._start = None
        self._offen = False
        self._aus = False
        self._hoch0 = 0
        self._grenze = 0
        haupt.mitteHalter.installEventFilter(self)
        haupt.wfDock.installEventFilter(self)
        haupt.mainTabs.currentChanged.connect(lambda *_: self.pruefen())

    def eventFilter(self, obj, e):
        from PyQt5.QtCore import QEvent
        if e.type() in (QEvent.Show, QEvent.Hide):
            QTimer.singleShot(0, self.pruefen)
        return False

    def pruefen(self):
        if self._start is not None:              # beim Ziehen bleibt sie stehen
            return
        h = self.haupt
        haupt = h.mainTabs.currentWidget() is getattr(h, "_haupt_reiter", None)
        # immer da, solange in der Mitte kein Wasserfall zu sehen ist – an, aus oder eingeklappt
        self.setVisible(bool(haupt) and not h.mitteHalter.isVisible())
        if self._klappt():
            self.setToolTip("Nach oben ziehen: Wasserfall hier in der Mitte zeigen – so hoch, wie du ziehst.\n"
                            "Ganz nach unten geschoben klappt er wieder ein.")
        else:
            self.setToolTip("Ziehen: Listen kleiner oder größer – das Bedienteil rückt mit.\n"
                            "Der Wasserfall wird dabei weder eingeschaltet noch verschoben.")
        self.update()

    def _klappt(self):
        """Wasserfall steht eingeklappt in der Mitte: Hochziehen zeigt ihn wieder."""
        return bool(getattr(self.haupt, "_wf_eingeklappt", False))

    def enterEvent(self, e):
        self._ueber = True
        self.update()

    def leaveEvent(self, e):
        self._ueber = False
        self.update()

    def paintEvent(self, _e):
        from PyQt5.QtGui import QPainter
        sp = self.haupt.mitte
        p = QPainter(self)
        # Pfeile nur, wenn Hochziehen den Wasserfall zeigt
        _griff_malen(self, p, sp.grund, sp.hover, self._ueber or self._start is not None, pfeile=self._klappt())
        p.end()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            h = self.haupt
            self._start = e.globalPos().y()
            self._offen = False
            self._aus = not self._klappt()
            if self._aus:                        # kein Wasserfall in der Mitte: nur die Unterkante der Listen verschieben
                self._hoch0 = h.leiste_hoch()
                self._grenze = h.mitte.height() + self._hoch0 - max(h.mainTabs.minimumHeight(),
                                                                    h.mitte.minimumSizeHint().height())
            self.update()
        e.accept()

    def mouseMoveEvent(self, e):
        if self._start is None:
            return
        hoch = self._start - e.globalPos().y()
        h = self.haupt
        if self._aus:
            h.leiste_setzen(max(0, self._hoch0 + hoch), self._grenze)
            e.accept()
            return
        if not self._offen:
            if hoch < self.SCHWELLE:
                return
            if not h.wasserfall_hochziehen():
                return
            self._offen = True
        gesamt = h.mitte.height() - h.mitte.handleWidth()
        unten = max(h.mitteHalter.minimumSizeHint().height(), min(gesamt - h.mainTabs.minimumHeight(), hoch))
        if gesamt > 0 and unten > 0:
            h.mitte.setSizes([max(0, gesamt - unten), unten])
        e.accept()

    def mouseReleaseEvent(self, e):
        if self._start is not None:
            self._start = None
            if self._aus:
                self._aus = False
                self.haupt.E.m["LeisteHoch"] = int(self.haupt._leiste_hoch)
                self.update()
                e.accept()
                return
            offen = self._offen and self.haupt.mitteHalter.isVisible()
            self._offen = False
            self.pruefen()
            self.update()
            if offen:
                self.haupt.E.m["WfOffen"] = True
                QTimer.singleShot(0, self._merken)               # erst wenn die Leiste weg ist
        e.accept()

    def _merken(self):
        h = self.haupt
        if h.mitteHalter.isVisible():
            h.E.m["WfMitte"] = h.mitte.sizes()


# ---------------------------------------------------------------------------
# Dunkler Stil (ICOM-Farben, dxm_farben)
# ---------------------------------------------------------------------------
def _haken_bild():
    """Weißer Haken als PNG (für das grüne Häkchenkästchen), einmal pro Start erzeugt."""
    import tempfile
    from PyQt5.QtGui import QImage, QPainter, QPen
    from PyQt5.QtCore import QPointF
    pfad = os.path.join(tempfile.gettempdir(), "dxm_haken_weiss.png")
    img = QImage(28, 28, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor("#ffffff"), 4.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.drawPolyline(QPointF(6, 14.5), QPointF(11.5, 20), QPointF(22, 8))
    p.end()
    img.save(pfad)
    return pfad.replace("\\", "/")


def haken_stil(app, dunkel):
    """Aktivierte Häkchen grün mit weißem Haken – in Hell und Dunkel."""
    if not hasattr(app, "_haken_png"):
        try:
            app._haken_png = _haken_bild()
        except Exception:
            app._haken_png = ""
        app._grund_qss = app.styleSheet()
    import dxm_farben as F
    rand, grund, aus = (F.d("haken_rand"), F.d("text"), F.d("haken_aus")) if dunkel else ("#7a8699", "#ffffff", "#e5e7eb")
    bild = ("image: url(%s);" % app._haken_png) if app._haken_png else ""
    app.setStyleSheet(app._grund_qss + (F.d("app_qss") if dunkel else "") + """
QCheckBox::indicator { width: 13px; height: 13px; border: 1px solid %s; border-radius: 3px; background: %s; }
QCheckBox::indicator:hover { border: 1px solid #16a34a; }
QCheckBox::indicator:checked { background: #16a34a; border: 1px solid #0f6b31; %s }
QCheckBox::indicator:disabled { background: %s; }
QCheckBox::indicator:checked:disabled { background: #6b9f7e; border: 1px solid #5b7f68; }
""" % (rand, grund, bild, aus))


def stil_setzen(app, dunkel):
    """Hell = Windows-Stil wie WSJT-X; Dunkel = ICOM-Farben (dxm_farben) – Fusion mit eigener Palette,
    Pfeile und Reiter bleiben erhalten."""
    if not hasattr(app, "_std_stil"):
        app._std_stil = app.style().objectName()
        app._std_pal = QPalette(app.palette())
    if dunkel:
        app.setStyle("Fusion")
        p = QPalette()
        import dxm_farben as F
        farben = {QPalette.Window: F.d("fenster"), QPalette.WindowText: F.d("text"), QPalette.Base: F.d("basis"),
                  QPalette.AlternateBase: F.d("basis2"), QPalette.ToolTipBase: F.d("basis2"), QPalette.ToolTipText: F.d("text"),
                  QPalette.Text: F.d("text"), QPalette.Button: F.d("knopf"), QPalette.ButtonText: F.d("text"),
                  QPalette.BrightText: "#ff6b6b", QPalette.Highlight: F.d("markierung"), QPalette.HighlightedText: "#ffffff",
                  QPalette.Link: F.d("link"), QPalette.Light: F.d("rand"), QPalette.Midlight: F.d("mitte"), QPalette.Mid: F.d("knopf"),
                  QPalette.Dark: F.d("tief"), QPalette.Shadow: "#000000"}
        for rolle, f in farben.items():
            p.setColor(rolle, QColor(f))
        for rolle in (QPalette.Text, QPalette.ButtonText, QPalette.WindowText):
            p.setColor(QPalette.Disabled, rolle, QColor(F.d("aus")))       # ausgegraute Knöpfe bleiben lesbar
        app.setPalette(p)
        # Häkchen- und Auswahlkästchen hell mit dunklem Haken, sonst verschwinden sie auf dem dunklen Grund
        kp = QPalette(p)
        kp.setColor(QPalette.Base, QColor(F.d("text")))
        kp.setColor(QPalette.Text, QColor(F.d("basis")))
        kp.setColor(QPalette.Disabled, QPalette.Base, QColor(F.d("haken_aus")))
        for klasse in ("QCheckBox", "QRadioButton"):
            app.setPalette(kp, klasse)
    else:
        app.setStyle(app._std_stil)
        app.setPalette(app._std_pal)
        for klasse in ("QCheckBox", "QRadioButton"):
            app.setPalette(app._std_pal, klasse)
    haken_stil(app, dunkel)


def schrift_setzen(app, w):
    """Schrift des Programms (Einstellungen → Allgemein → Schriftart) setzen – beim Start und nach OK in den
    Einstellungen. Solange das Programm ein eigenes Stylesheet trägt, erreicht eine neue Schrift die schon
    vorhandenen Fenster nicht; es wird deshalb kurz abgenommen und danach unverändert wieder gesetzt. So sieht
    das Programm nach OK genauso aus wie nach einem Neustart."""
    f = QFont()
    if not (w.cfg("Font") and f.fromString(w.cfg("Font"))):
        return
    qss = app.styleSheet()
    if qss:
        app.setStyleSheet("")
    app.setFont(f)
    if qss:
        app.setStyleSheet(qss)
    if hasattr(w, "_modus_knopfbreite"):
        w._modus_knopfbreite()                      # die Knöpfe richten sich nach der Breite der Aufschrift


def main():
    fehler_protokollieren()                  # auch beim Start über „DX Expedition.pyw“ (dort lief es bis v1.3.164 ohne)
    absturz_aufzeichnen()
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    if os.name == "nt":
        # eigenes Symbol in der Taskleiste (sonst zeigt Windows das Python-Symbol)
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("DN9REH.WSJTX.DXExpedition")
        except Exception:
            pass
    app = QApplication(sys.argv)
    app.setApplicationName("DX Expedition")
    if os.path.isfile(os.path.join(HIER, "dxmonitor.ico")):
        app.setWindowIcon(QIcon(os.path.join(HIER, "dxmonitor.ico")))      # alle Fenster: Karte, S-Meter, Dialoge
    import dxm_i18n
    if dxm_i18n.sprache_aus_datei(CFG_DATEI) == "en":
        # WSJT-X-Oberfläche ist im Original englisch: deutsche .qm nicht laden,
        # eigene deutsche Texte werden zur Laufzeit übersetzt (dxm_i18n)
        dxm_i18n.installieren(app)
        QLocale.setDefault(QLocale(QLocale.English, QLocale.UnitedKingdom))
    else:
        for name in ("qt_de.qm", "wsjtx_de.qm"):
            t = QTranslator(app)
            if t.load(os.path.join(HIER, "i18n", name)):
                app.installTranslator(t)
        QLocale.setDefault(QLocale(QLocale.German, QLocale.Germany))
    w = MainWindow()
    _HINWEIS[:] = [w]
    wache = QTimer(app)
    wache.timeout.connect(absturz_wache)
    wache.start(60000)
    schrift_setzen(app, w)
    stil_setzen(app, w.E.m.get("Dunkel", False))
    w._knoepfe_stil(w.E.m.get("Dunkel", False))
    geo = w.E.m.get("Fenster")
    if geo:
        try:
            from PyQt5.QtCore import QByteArray
            w.restoreGeometry(QByteArray.fromBase64(geo.encode()))
        except Exception:
            pass
    else:
        w.resize(1334, 880)
    w.show()
    rc = app.exec_()
    w.E.m["Fenster"] = bytes(w.saveGeometry().toBase64()).decode()
    w.E.speichern()
    # fehlt diese Zeile nach einem Start, ist der Lauf abgebrochen (Absturz, Prozess beendet, Rechner aus)
    log("Ende: DX Expedition v%s · Prozess %d (normal beendet)" % (VERSION, os.getpid()))
    return rc


_HINWEIS = []                               # Hauptfenster: zeigt einen unerwarteten Fehler in der Statuszeile
_absturz = None                             # offene Absturz-Datei (muss offen bleiben, solange das Programm läuft)
ABSTURZ_DATEI = os.path.join(APPDATA, "DX-Expedition-Absturz.txt")


def fehler_protokollieren(abstand=60):
    """Unerwartete Fehler ins Protokoll schreiben – auch die aus Hintergrund-Abläufen (Empfang, Netz, Funkgerät).
    Ohne das verschwinden sie, wenn das Programm ohne Konsolenfenster läuft, und ein Fehler in einer
    Bedienfunktion beendet das Programm ohne jede Meldung.
    Ein Fehler steht beim ersten Mal ausführlich im Protokoll. Tritt er an derselben Stelle wieder auf, folgt
    höchstens alle „abstand“ Sekunden eine kurze Zeile: ein Fehler in einem Zeitgeber, der mehrmals je Sekunde
    läuft, soll die Platte nicht füllen."""
    import threading
    gesehen = {}                            # Stelle des Fehlers -> [wie oft, wann zuletzt ins Protokoll geschrieben]
    sperre = threading.Lock()

    def melden(kopf, typ, wert, tb):
        try:
            schritte = traceback.extract_tb(tb)
            stelle = (getattr(typ, "__name__", str(typ)),) + tuple((f.filename, f.lineno) for f in schritte)
            ort = "%s Zeile %d" % (os.path.basename(schritte[-1].filename), schritte[-1].lineno) if schritte else "?"
        except Exception:
            stelle, ort = (str(typ),), "?"
        jetzt = time.monotonic()
        with sperre:
            e = gesehen.get(stelle)
            if e is None:
                if len(gesehen) >= 200:
                    gesehen.clear()
                gesehen[stelle] = [1, jetzt]
                zeile = kopf + "".join(traceback.format_exception(typ, wert, tb))
            else:
                e[0] += 1
                if jetzt - e[1] < abstand:
                    return
                e[1] = jetzt
                zeile = "%swieder in %s, bisher %d-mal: %s" % (
                    kopf, ort, e[0], "".join(traceback.format_exception_only(typ, wert)).strip())
        log(zeile)
        for w in list(_HINWEIS):            # Hinweis in der Statuszeile (über ein Signal: geht auch aus einem Hintergrund-Ablauf)
            try:
                w.fehlerHinweis.emit()
            except Exception:
                pass

    def im_hintergrund(a):
        if a.exc_type is SystemExit:
            return
        melden("Unerwarteter Fehler im Hintergrund (%s): " % getattr(a.thread, "name", "?"),
               a.exc_type, a.exc_value, a.exc_traceback)

    sys.excepthook = lambda typ, wert, tb: melden("Unerwarteter Fehler: ", typ, wert, tb)
    threading.excepthook = im_hintergrund


def absturz_aufzeichnen():
    """Stürzt das Programm hart ab (z. B. in einer Bibliothek für Funkgerät oder Ton), schreibt Python noch auf, in
    welcher Funktion es gerade war – in eine eigene Datei im Datenordner. Sie kommt mit in den Fehlerbericht."""
    global _absturz
    import faulthandler
    try:
        if _absturz is not None:
            faulthandler.disable()
            _absturz.close()
            _absturz = None
        os.makedirs(APPDATA, exist_ok=True)
        if os.path.isfile(ABSTURZ_DATEI) and os.path.getsize(ABSTURZ_DATEI) > 300000:       # nicht endlos wachsen lassen
            with open(ABSTURZ_DATEI, "rb") as f:
                f.seek(-100000, 2)
                rest = f.read()
            with open(ABSTURZ_DATEI, "wb") as f:
                f.write(rest[rest.find(b"\n") + 1:])
        _absturz = open(ABSTURZ_DATEI, "a", encoding="utf-8")
        _absturz.write("=== Start %s · v%s · Prozess %d\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), VERSION, os.getpid()))
        _absturz.flush()
        faulthandler.enable(_absturz)
    except Exception as ex:
        log("Absturz-Aufzeichnung nicht möglich: %s" % ex)


def absturz_wache():
    """Unter Windows landen in der Absturz-Datei auch Fehler aus Bibliotheken, die das Programm übersteht. Meldet
    eine Bibliothek so etwas laufend, wird die Aufzeichnung abgeschaltet, bevor die Datei groß wird."""
    global _absturz
    if _absturz is None:
        return
    try:
        if os.path.getsize(ABSTURZ_DATEI) > 2000000:
            import faulthandler
            faulthandler.disable()
            _absturz.close()
            _absturz = None
            log("Absturz-Aufzeichnung für diesen Lauf abgeschaltet: die Datei ist über 2 MB groß geworden.")
    except Exception:
        pass


if __name__ == "__main__":
    sys.exit(main())
