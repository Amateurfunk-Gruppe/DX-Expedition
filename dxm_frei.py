# -*- coding: utf-8 -*-
"""Betriebsarten ohne Zeittakt: JTTY, PSK31, PSK63, PSK125, RTTY, Hellschreiber, Olivia, Contestia (schreiben von Hand)
und SSTV (Bilder).

FT8 und Verwandte arbeiten in festen Perioden; hier wird durchgehend empfangen, gesendet wird sofort auf Knopfdruck.
- FreiEmpfang: nimmt den laufenden Ton (12000 Hz) entgegen und reicht ihn an das passende Verfahren weiter
  (dxm_textmodem, dxm_hell, dxm_olivia, dxm_mt63, dxm_fldigi, dxm_paket, dxm_sstv, decoder/dxm_jtty) – in einem eigenen Thread.
- FreiSteuerung: Teil des Hauptfensters – die Fenster anstelle von Bandaktivität und Rx-Frequenz, Senden, Loggen.
"""
import os
import queue
import re
import struct
import subprocess
import threading
import time

import numpy as np

from PyQt5.QtCore import QObject, QSize, Qt, QTimer, QUrl, pyqtSignal
from PyQt5.QtGui import (QColor, QDesktopServices, QFont, QFontMetrics, QIcon, QImage, QPainter, QPainterPath, QPen, QPixmap,
                         QTextBlockFormat,
                         QTextCharFormat, QTextCursor)
from PyQt5.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QGridLayout, QHBoxLayout, QLabel,
                             QLineEdit, QListWidget, QListWidgetItem, QPlainTextEdit, QProgressBar, QPushButton, QScrollArea,
                             QSizePolicy, QSlider, QSpinBox, QSplitter, QStackedWidget, QVBoxLayout, QWidget)

import dxm_cw
import dxm_cw_flaeche
import dxm_fldigi
import dxm_hell
import dxm_i18n
import dxm_modi
import dxm_mt63
import dxm_olivia
import dxm_paket
import dxm_sstv
import dxm_textmodem
import dxm_wfbild
import dxm_zeit
from dxm_js8chat import Eingabefeld

TEXTARTEN = dxm_modi.SCHREIBEN

# Betriebsarten mit Spielart: Name → (Spielarten, Vorgabe). Bis auf CW und APRS rechnet sie ein Hilfsprogramm aus dem
# Ordner decoder. In CW ist die Spielart das eigene Gebetempo – das Tempo der Gegenstation erkennt der Decoder selbst.
SPIELARTEN = {m: (dxm_olivia.ARTEN[m], dxm_olivia.VORGABE[m]) for m in dxm_olivia.ARTEN}
SPIELARTEN["MT63"] = (dxm_mt63.ARTEN, dxm_mt63.VORGABE)
SPIELARTEN.update({m: (dxm_fldigi.ARTEN[m], dxm_fldigi.VORGABE[m]) for m in dxm_fldigi.ARTEN})
SPIELARTEN["CW"] = (dxm_cw.ARTEN, dxm_cw.VORGABE)
SPIELARTEN["APRS"] = (dxm_paket.ARTEN, dxm_paket.VORGABE)
ART_SCHLUESSEL = {"OLIVIA": "OliviaArt", "CONTESTIA": "ContestiaArt", "MT63": "Mt63Art", "MFSK": "MfskArt",
                  "THOR": "ThorArt", "DOMINOEX": "DominoexArt", "CW": "CwTempo",
                  "APRS": "AprsArt"}                # so steht die Spielart in den Einstellungen
SIGNALMITTE = 1500                # Mitte des Signals im Ton (Hz): Arbeitsfrequenz + 1500 Hz
MITTE_JE_ART = {"APRS": dxm_paket.MITTE,          # Packet auf Kurzwelle: üblich 1700 Hz
                "CW": dxm_cw.MITTE}               # CW: Ton 700 Hz – Arbeitsfrequenz + 700 Hz = Frequenz des Signals


def art_pruefen(mode, art):
    """Spielart, die es für die Betriebsart gibt (sonst die Vorgabe)."""
    arten, vorgabe = SPIELARTEN[mode]
    return art if art in arten else vorgabe


def hilfs_programm(mode):
    """(Pfad des Hilfsprogramms oder leer, Dateiname ohne Endung)"""
    if mode in ("APRS", "CW"):
        return "eingebaut", ""
    if mode in dxm_olivia.ARTEN:
        return dxm_olivia.exe(), "dxm_olivia"
    if mode == "MT63":
        return dxm_mt63.exe(), "dxm_mt63"
    return dxm_fldigi.exe(), "dxm_fldigi"


def hilfs_empfang(mode, art, f, sperre, log):
    if mode == "APRS":
        return dxm_paket.PaketEmpfang(art, f, sperre, log)
    if mode == "CW":
        return dxm_cw.CwEmpfang(art, f, sperre, log)
    if mode in dxm_olivia.ARTEN:
        return dxm_olivia.OliviaEmpfang(mode, art, f, sperre, log)
    if mode == "MT63":
        return dxm_mt63.Mt63Empfang(art, f, sperre, log)
    return dxm_fldigi.FldigiEmpfang(mode, art, f, sperre, log)


def hilfs_welle(mode, art, text, f):
    if mode == "APRS":
        return dxm_paket.welle(art, text, f)
    if mode == "CW":
        return dxm_cw.welle(art, text, f)
    if mode in dxm_olivia.ARTEN:
        return dxm_olivia.welle(mode, art, text, f)
    if mode == "MT63":
        return dxm_mt63.welle(art, text, f)
    return dxm_fldigi.welle(mode, art, text, f)
MAKROS = [("CQ", "CQ CQ CQ de %M %M %M pse k"), ("Anruf", "%H de %M %M k"), ("Rapport", "%H de %M ur 599 599 loc %G hw? k"),
          ("73", "%H de %M tnx QSO 73 sk"), ("Station", "%H de %M "), ("QRZ?", "QRZ? de %M k")]
RUF_RE = re.compile(r"^(?=.*\d)(?=.*[A-Z])(?:[A-Z0-9]{1,4}/)?[A-Z0-9]{1,3}\d[A-Z0-9]{0,3}[A-Z](?:/[A-Z0-9]{1,4})?$")


# --------------------------------------------------------------------------- Empfang
class FreiEmpfang(QObject):
    """Ereignisse (Signal neu): ("text", str) · ("hell", Spalten) · ("jtty", nr, stand, hz, db, text) · ("sstv", Meldung) ·
    ("fehler", text)"""
    neu = pyqtSignal(object)

    def __init__(self, log=print):
        super().__init__()
        self.log = log
        self.schlange = queue.Queue()
        self.mode = ""
        self.modem = None
        self.guete = 0.0
        self.freq = 0.0
        self.wpm = 0.0                  # CW: Tempo der Gegenstation
        self.cw = {}                    # CW: Lock, SNR, Tonhöhe, Filterbreite, Tastung der Station
        self.cw_spek = None             # CW: Spektrum um die Tonhöhe (für das Filterbild)
        self._ring = []                 # CW: die letzten Sekunden Ton (für MITSCHNITT)
        self._ring_n = 0
        self._proc = None
        self._e = {"f": 1500.0, "nachziehen": True, "sperre": 30, "umkehr": False, "arten": {m: v[1] for m, v in SPIELARTEN.items()},
                   "cw": dict(dxm_cw_flaeche.REGLER)}
        self._wartend = 0
        self._stumm = False
        threading.Thread(target=self._lauf, daemon=True).start()

    # ----- vom Programm -----
    def betriebsart(self, mode):
        self.schlange.put(("mode", mode if mode in dxm_modi.FREI else ""))

    def einstellen(self, **k):
        self._e.update(k)
        self.schlange.put(("einst", dict(self._e)))

    def stumm(self, an):
        """Beim Senden: der eigene Ton wird nicht mitgelesen."""
        self._stumm = bool(an)

    def von_hand(self, name):
        self.schlange.put(("hand", name))

    def abbrechen(self):
        self.schlange.put(("schluss", None))

    def cw_befehl(self, was, wert=None):
        """CW: „suchen“ (REACQUIRE), „bruch“ (am Funkgerät wurde gedreht), „mitschnitt“ (Pfad der WAV-Datei)."""
        self.schlange.put(("cw", (was, wert)))

    def ton(self, werte):
        """Aus dem Empfangs-Thread: neue Abtastwerte (array('h'))."""
        if self.mode and self._wartend < 12000 * 60:        # kommt der Rechner nicht nach: auslassen statt aufstauen
            self._wartend += len(werte)
            self.schlange.put(("ton", bytes(werte.tobytes())))

    # ----- eigener Thread -----
    def _lauf(self):
        while True:
            art, d = self.schlange.get()
            try:
                if art == "ton":
                    self._wartend -= len(d) // 2
                    self._ton(d)
                elif art == "mode":
                    self._umstellen(d)
                elif art == "einst":
                    self._einst(d)
                elif art == "cw":
                    self._cw(*d)
                elif art == "hand" and isinstance(self.modem, dxm_sstv.Empfang):
                    if self.modem.art is not None:
                        self.neu.emit(("sstv", self.modem.abbrechen()))
                    self.neu.emit(("sstv", self.modem.von_hand(d)))
                elif art == "schluss" and isinstance(self.modem, dxm_sstv.Empfang):
                    m = self.modem.abbrechen()
                    if m:
                        self.neu.emit(("sstv", m))
            except RuntimeError:                            # Programm wird gerade beendet
                return
            except Exception as ex:
                self.log("%s: %s" % (self.mode or "Empfang", ex))

    def _umstellen(self, mode):
        if mode == self.mode:
            return
        self._jtty_ende()
        self._modem_ende()
        self.modem, self.guete, self.wpm, self.freq = None, 0.0, 0.0, 0.0
        self.mode = mode
        e = self._e
        if mode in dxm_textmodem.PSK_TEMPO:
            self.modem = dxm_textmodem.PskEmpfang(e["f"], e["nachziehen"], e["sperre"], dxm_textmodem.PSK_TEMPO[mode])
        elif mode == "RTTY":
            self.modem = dxm_textmodem.RttyEmpfang(e["f"], e["nachziehen"], e["sperre"], e["umkehr"])
        elif mode == "HELL":
            self.modem = dxm_hell.HellEmpfang(e["f"], e["nachziehen"], e["sperre"])
        elif mode in SPIELARTEN:
            self.modem = hilfs_empfang(mode, e["arten"].get(mode), e["f"], e["sperre"], self.log)
            if mode == "CW":
                self.modem.nachziehen = e["nachziehen"]
                self.modem.regler(**e.get("cw", {}))
                self.cw, self.cw_spek, self._ring, self._ring_n = {}, None, [], 0
            pfad, datei = hilfs_programm(mode)
            if not pfad:
                self.neu.emit(("fehler", "%s: decoder/%s.exe fehlt." % (mode, datei)))
        elif mode == "SSTV":
            self.modem = dxm_sstv.Empfang()
        elif mode == "JTTY":
            self._jtty_start()

    def _modem_ende(self):
        """Ein Empfänger mit eigenem Hilfsprogramm (Olivia, Contestia, MT63, MFSK, THOR, DominoEX) wird beendet."""
        m = self.modem
        if m is not None and hasattr(m, "schliessen"):
            m.schliessen()

    def _einst(self, e):
        m = self.modem
        if self.mode == "CW" and m is not None:
            m.art = art_pruefen("CW", e["arten"].get("CW"))      # nur das Gebetempo – der Empfänger läuft weiter
            m.nachziehen = e["nachziehen"]
            m.regler(**e.get("cw", {}))                          # Empfindlichkeit, Breite, Glätte, AUTO der CW-Fläche
            m.frequenz(e["f"])
            return
        if self.mode in SPIELARTEN and m is not None:
            if art_pruefen(self.mode, e["arten"].get(self.mode)) != m.art:      # andere Spielart: neuer Empfänger
                m.schliessen()
                self.modem = m = hilfs_empfang(self.mode, e["arten"].get(self.mode), e["f"], e["sperre"], self.log)
                self.guete = 0.0
            m.sperre = e["sperre"]
            m.frequenz(e["f"])
            return
        if (self.mode in dxm_textmodem.PSK_TEMPO or self.mode in ("RTTY", "HELL")) and m is not None:
            m.nachziehen, m.sperre = e["nachziehen"], e["sperre"]
            m.frequenz(e["f"])
            if self.mode == "RTTY":
                m.umkehren(e["umkehr"])
        elif self.mode == "JTTY":
            self._jtty_rahmen(struct.pack("<5i", -1, 200, 2900, int(e["f"]), 50))

    def _cw(self, was, wert):
        m = self.modem
        if self.mode != "CW" or m is None:
            return
        if was == "suchen":
            m.neu_suchen()
        elif was == "bruch":
            t = m.unterbrechung()
            if t:
                self.neu.emit(("text", t))
        elif was == "mitschnitt":
            try:
                import wave
                if not self._ring:
                    raise IOError("noch kein Ton da")
                os.makedirs(os.path.dirname(wert), exist_ok=True)
                with wave.open(wert, "wb") as f:
                    f.setnchannels(1)
                    f.setsampwidth(2)
                    f.setframerate(12000)
                    f.writeframes(b"".join(self._ring))
                self.neu.emit(("cwinfo", "Mitschnitt gesichert (%d s): %s" % (self._ring_n // 24000, wert)))
            except Exception as ex:
                self.neu.emit(("fehler", "Mitschnitt: %s" % ex))

    def _ton(self, roh):
        x = np.frombuffer(roh, dtype="<i2")
        if self._stumm:
            if self.mode != "JTTY":
                return
            x = np.zeros(len(x), dtype="<i2")               # die Zeit muss in JTTY weiterlaufen
        if self.mode == "JTTY":
            for i in range(0, len(x), 8000):
                s = x[i:i + 8000]
                self._jtty_rahmen(struct.pack("<i", len(s)) + s.tobytes())
        elif self.mode == "SSTV":
            for m in self.modem.ton(x):
                if m[0] == "zeilen":
                    m = ("zeilen", m[1], m[2].copy())
                self.neu.emit(("sstv", m))
            self.guete = 100.0 * getattr(self.modem, "sync_guete", 0.0) if self.modem.art is not None else 0.0
        elif self.mode == "HELL" and self.modem is not None:
            spalten = self.modem.ton(x)                     # Hellschreiber: ein Bildstreifen, kein Text
            self.guete, self.freq = self.modem.guete, self.modem.f
            if len(spalten):
                self.neu.emit(("hell", spalten))
        elif self.modem is not None:
            t = self.modem.ton(x)
            self.guete, self.freq = self.modem.guete, self.modem.f
            self.wpm = getattr(self.modem, "wpm", 0.0)
            if self.mode == "CW":
                m = self.modem
                self.cw = {"lock": m.lock, "snr": m.snr, "pitch": m.f if m.lock != "suche" else None,
                           "filter_hz": m.filter_hz, "tastung": m.tastung, "quelle": m.quelle}
                if m.meldung:
                    self.neu.emit(("cwinfo", m.meldung))
                    m.meldung = ""
                self.cw_spek = m.spektrum()
                self._ring.append(bytes(roh))
                self._ring_n += len(roh)
                while self._ring_n > 24000 * dxm_cw_flaeche.MITSCHNITT_S and len(self._ring) > 1:
                    self._ring_n -= len(self._ring.pop(0))
            if t:
                self.neu.emit(("text", t))

    # ----- JTTY: decoder/dxm_jtty läuft mit -----
    def _jtty_start(self):
        exe = dxm_modi.jtty_exe()
        if not exe:
            self.neu.emit(("fehler", "JTTY: decoder/dxm_jtty.exe fehlt."))
            return
        self._proc = subprocess.Popen([exe, "rx"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                      creationflags=0x08000000 if os.name == "nt" else 0)
        threading.Thread(target=self._jtty_lesen, args=(self._proc,), daemon=True).start()
        self._einst(self._e)

    def _jtty_rahmen(self, daten):
        p = self._proc
        if p is None:
            return
        try:
            p.stdin.write(daten)
            p.stdin.flush()
        except (OSError, ValueError):
            self._proc = None
            if self.mode == "JTTY":
                self.log("JTTY: der Decoder wurde beendet, neuer Start")
                time.sleep(1.0)
                self._jtty_start()

    def _jtty_lesen(self, p):
        try:
            for z in p.stdout or ():
                t = z.decode("latin-1").rstrip("\r\n").split("|", 6)
                if len(t) == 7 and t[0] == "U" and p is self._proc:
                    self.neu.emit(("jtty", int(t[1]), int(t[2]), float(t[3]), int(t[4]), t[6].strip()))
        except (OSError, ValueError, RuntimeError):
            pass

    def _jtty_ende(self):
        p, self._proc = self._proc, None
        if p is not None:
            try:
                p.stdin.close()
                p.wait(timeout=2)
            except (OSError, subprocess.TimeoutExpired):
                p.kill()

    def beenden(self):
        self._jtty_ende()
        self._modem_ende()


def jtty_toene(text):
    """Text (höchstens 80 Zeichen) → (gesendeter Text, Töne)."""
    exe = dxm_modi.jtty_exe()
    if not exe:
        raise RuntimeError("Senden in JTTY braucht decoder/dxm_jtty.exe")
    r = subprocess.run([exe, "tx", text], capture_output=True, text=True, timeout=20, encoding="latin-1",
                       creationflags=0x08000000 if os.name == "nt" else 0)
    d = dict(z.split(" ", 1) for z in r.stdout.splitlines() if " " in z)
    if r.returncode or "TONES" not in d:
        raise RuntimeError("JTTY: „%s“ lässt sich nicht senden" % text)
    return d.get("SENT", text).strip(), [int(x) for x in d["TONES"].split()]


def jtty_stuecke(text, laenge=60):
    """Langen Text an Wortgrenzen teilen: eine JTTY-Nachricht fasst höchstens 80 Zeichen."""
    aus, zeile = [], ""
    for w in dxm_textmodem.ohne_umlaute(text).split():
        while len(w) > laenge:
            if zeile:
                aus.append(zeile)
                zeile = ""
            aus.append(w[:laenge])
            w = w[laenge:]
        if zeile and len(zeile) + 1 + len(w) > laenge:
            aus.append(zeile)
            zeile = w
        else:
            zeile = (zeile + " " + w).strip()
    return aus + ([zeile] if zeile else [])


def text_welle(mode, text, f, umkehr=False, art=None):
    """(gesendeter Text, Ton) für eine der Tastatur-Betriebsarten."""
    if mode in dxm_textmodem.PSK_TEMPO:
        t = dxm_textmodem.ohne_umlaute(text)
        return t, dxm_textmodem.psk_welle(t + "\n", f, baud=dxm_textmodem.PSK_TEMPO[mode])
    if mode == "RTTY":
        t = dxm_textmodem.ohne_umlaute(text).upper()
        return t, dxm_textmodem.rtty_welle("\n" + t + "\n", f, umkehr)
    if mode == "HELL":
        t = dxm_hell.sendetext(text)
        return t, dxm_hell.hell_welle(t, f)
    if mode in SPIELARTEN:
        return hilfs_welle(mode, art, text, f)
    raus, wellen = [], []
    for s in jtty_stuecke(text):
        t, toene = jtty_toene(s)
        raus.append(t)
        wellen += [dxm_textmodem.jtty_welle(toene, f), np.zeros(9600, dtype=np.float32)]
    return " ".join(raus), np.concatenate(wellen)


# --------------------------------------------------------------------------- Bilder
def qbild(a):
    a = np.ascontiguousarray(a)
    return QImage(a.data, a.shape[1], a.shape[0], 3 * a.shape[1], QImage.Format_RGB888).copy()


def feld(q):
    """QImage → Feld Höhe × Breite × 3."""
    q = q.convertToFormat(QImage.Format_RGB888)
    p = q.constBits()
    p.setsize(q.byteCount())
    return np.frombuffer(p, np.uint8).reshape(q.height(), q.bytesPerLine())[:, :q.width() * 3].reshape(q.height(), q.width(), 3).copy()


def sendebild(quelle, art, oben, unten):
    """Bild auf die Größe der Bildart bringen (mittig zugeschnitten) und beschriften."""
    q = QImage(art.breite, art.hoehe, QImage.Format_RGB888)
    q.fill(QColor("#1e3a5f"))
    p = QPainter(q)
    p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform)
    if quelle is not None and not quelle.isNull():
        s = quelle.scaled(art.breite, art.hoehe, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
        p.drawImage((art.breite - s.width()) // 2, (art.hoehe - s.height()) // 2, s)
    for text, wo in ((oben, 0), (unten, 1)):
        text = " ".join(text.split())
        if not text:
            continue
        f = QFont("Arial")
        f.setBold(True)
        g = art.hoehe // 9
        while g > 8:
            f.setPixelSize(g)
            pfad = QPainterPath()
            pfad.addText(0, 0, f, text)
            if pfad.boundingRect().width() <= art.breite * 0.94:
                break
            g -= 1
        b = pfad.boundingRect()
        y = art.hoehe * 0.04 - b.top() if wo == 0 else art.hoehe * 0.96 - b.bottom()
        pfad.translate((art.breite - b.width()) / 2 - b.left(), y)
        p.strokePath(pfad, QPen(QColor(0, 0, 0), max(3.0, g / 6.0), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.fillPath(pfad, QColor("#ffee00" if wo == 0 else "#ffffff"))
    p.end()
    return q


class Bildflaeche(QLabel):
    """Zeigt ein Bild so groß wie möglich, ohne es zu verzerren."""

    def __init__(self, hinweis=""):
        super().__init__(hinweis)
        self.bild = None
        self.setAlignment(Qt.AlignCenter)
        self.setWordWrap(True)
        self.setMinimumSize(120, 90)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)

    def zeigen(self, q):
        self.bild = q
        self._neu()

    def _neu(self):
        if self.bild is not None:
            self.setPixmap(QPixmap.fromImage(self.bild).scaled(self.contentsRect().size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._neu()


class HellStreifen(QWidget):
    """Der Bildstreifen des Hellschreibers: Spalte für Spalte von links nach rechts, jede Spalte zweimal übereinander.
    Ist eine Zeile voll, beginnt darunter die nächste – die neueste steht unten. Eigene Aussendungen in Rot.
    Mausrad: zurückblättern."""
    REIHEN = dxm_hell.ZEILEN
    MERKEN = 300                                    # so viele Zeilen bleiben zum Zurückblättern

    def __init__(self):
        super().__init__()
        self.dunkel = False
        self.hoehe = 64                             # Höhe einer Zeile (beide Abzüge) in Bildpunkten
        self.zeilen = []                            # je Zeile: {"tx": bool, "zeit": "HH:MM", "sp": [Spalten …]}
        self.zurueck = 0                            # so viele Zeilen zurückgeblättert
        self.setMinimumSize(200, 80)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    # ----- Maße -----
    def _rand(self):
        return self.fontMetrics().horizontalAdvance("00:00 Tx") + 10

    def spaltenbreite(self):
        return self.hoehe / 14.0                    # eine Spalte ist so breit wie ein Punkt hoch ist (7 Punkte je Abzug)

    def fassung(self):
        """So viele Spalten passen in eine Zeile."""
        return max(20, int((self.width() - self._rand() - 4) / self.spaltenbreite()))

    # ----- Inhalt -----
    def _neue_zeile(self, tx):
        self.zeilen.append({"tx": tx, "zeit": time.strftime("%H:%M", time.gmtime(dxm_zeit.jetzt())), "sp": []})
        if self.zurueck:
            self.zurueck += 1                       # beim Zurückblättern bleibt stehen, was man gerade liest
        if len(self.zeilen) > self.MERKEN:
            del self.zeilen[0]
            self.zurueck = min(self.zurueck, len(self.zeilen) - 1)

    def _anfuegen(self, spalten, tx):
        n = self.fassung()
        for s in spalten:
            if not self.zeilen or self.zeilen[-1]["tx"] != tx or len(self.zeilen[-1]["sp"]) >= n:
                self._neue_zeile(tx)
            self.zeilen[-1]["sp"].append(s)
        self.update()

    def dazu(self, spalten):
        """Empfangene Spalten (n × 28, Zeile 0 unten, 0 = Papier … 255 = schwarz)."""
        self._anfuegen(list(np.asarray(spalten, dtype=np.uint8)), False)

    def tx(self, text):
        """Eigene Aussendung: so, wie sie beim Empfänger ankommt."""
        r = dxm_hell.raster(text)
        if len(r):
            self._anfuegen(list((np.repeat(r, self.REIHEN // dxm_hell.HALB, axis=1) * 255).astype(np.uint8)), True)
            self._neue_zeile(False)                 # der Empfang geht in einer eigenen Zeile weiter
            self.update()

    def tx_raster(self, r):
        """Eigene Aussendung eines Bildes (Raster Spalten × 14)."""
        r = np.asarray(r, dtype=np.uint8).reshape(-1, dxm_hell.HALB)
        if len(r):
            self._anfuegen(list((np.repeat(r, self.REIHEN // dxm_hell.HALB, axis=1) * 255).astype(np.uint8)), True)
            self._neue_zeile(False)
            self.update()

    def leeren(self):
        self.zeilen, self.zurueck = [], 0
        self.update()

    def spalten_gesamt(self, tx=None):
        return sum(len(z["sp"]) for z in self.zeilen if tx is None or z["tx"] == tx)

    # ----- Zeichnen -----
    def _farben(self):
        if self.dunkel:
            return (24, 24, 27), (229, 231, 235), (248, 113, 113), QColor("#9ca3af")
        return (255, 255, 255), (0, 0, 0), (200, 30, 30), QColor("#6b7280")

    def zeilenbild(self, z):
        """Eine Zeile als Bild: zwei Abzüge übereinander, oben = Ende der Spalte. Der obere Abzug ist um eine Spalte
        versetzt: Auf das Ende einer Spalte folgt in der Zeit der Anfang der nächsten. So steht ein Zeichen, das über
        die Grenze der beiden Abzüge reicht, gerade und ohne Stufe da – gleich, wie der Takt der Gegenstation liegt."""
        papier, tinte, rot, _ = self._farben()
        a = np.array(z["sp"], dtype=np.float32).T[::-1] / 255.0          # Reihen × Spalten, oben zuerst
        oben = np.zeros_like(a)
        oben[:, :-1] = a[:, 1:]
        a = np.vstack([oben, a])[:, :, None]
        von, nach = np.array(papier, np.float32), np.array(rot if z["tx"] else tinte, np.float32)
        return qbild(np.round(von + (nach - von) * a).astype(np.uint8))

    def paintEvent(self, _e):
        from PyQt5.QtCore import QRectF
        p = QPainter(self)
        papier, _tinte, _rot, grau = self._farben()
        p.fillRect(self.rect(), QColor(*papier))
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        rand, sb = self._rand(), self.spaltenbreite()
        y = self.height() - 3
        ende = len(self.zeilen) - self.zurueck
        for z in reversed(self.zeilen[:max(0, ende)]):
            if not z["sp"]:
                continue
            y -= self.hoehe
            if y + self.hoehe < 0:
                break
            p.drawImage(QRectF(rand, y, len(z["sp"]) * sb, self.hoehe), self.zeilenbild(z))
            p.setPen(QColor(200, 30, 30) if z["tx"] else grau)
            p.drawText(4, int(y + self.hoehe / 2 + self.fontMetrics().ascent() / 2), z["zeit"] + (" Tx" if z["tx"] else ""))
            y -= 4
        if self.zurueck:
            p.setPen(grau)
            p.drawText(self.rect().adjusted(0, 2, -6, 0), Qt.AlignRight | Qt.AlignTop, dxm_i18n.tr("zurückgeblättert – Mausrad nach unten"))
        p.end()

    def wheelEvent(self, e):
        schritt = 1 if e.angleDelta().y() > 0 else -1
        self.zurueck = max(0, min(len(self.zeilen) - 1, self.zurueck + schritt))
        self.update()


def hell_grau(q):
    """QImage → Feld 12 Zeilen × n Spalten (Helligkeit 0 … 255) in der Größe, in der es in Hell hinausgeht.
    Durchsichtige Stellen gelten als Papier (weiß)."""
    q = q.convertToFormat(QImage.Format_ARGB32)
    grund = QImage(q.size(), QImage.Format_RGB32)
    grund.fill(QColor(255, 255, 255))
    p = QPainter(grund)
    p.drawImage(0, 0, q)
    p.end()
    n = dxm_hell.bild_spalten(q.width(), q.height())
    klein = grund.scaled(n, dxm_hell.BILD_HOEHE, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    return feld(klein).astype(np.float32).mean(axis=2)


def hell_vorschau(r, dunkel=False, punkt=6):
    """Raster → QImage, wie es beim Empfänger auf dem Streifen steht (vergrößert)."""
    r = np.asarray(r, dtype=np.uint8).reshape(-1, dxm_hell.HALB)
    papier, tinte = ((30, 34, 40), (235, 238, 242)) if dunkel else ((250, 248, 240), (20, 20, 20))
    bild = np.empty((dxm_hell.HALB, max(1, len(r)), 3), dtype=np.uint8)
    bild[:] = papier
    if len(r):
        bild[r.T[::-1].astype(bool)] = tinte
    q = qbild(bild)
    return q.scaled(q.width() * punkt, q.height() * punkt // 2, Qt.IgnoreAspectRatio, Qt.FastTransformation)


class HellBildDialog(QDialog):
    """Hellschreiber: ein Bild wählen, ansehen, wie es hinausgeht, und erst dann senden."""

    def __init__(self, eltern, rufzeichen="", dunkel=False, pfad=""):
        super().__init__(eltern)
        self.setWindowTitle(dxm_i18n.tr("Hellschreiber: Bild senden"))
        self.rufzeichen, self.dunkel = (rufzeichen or "").upper(), dunkel
        self.grau, self.raster, self.pfad = None, None, ""
        v = QVBoxLayout(self)
        z = QHBoxLayout()
        b = QPushButton(dxm_i18n.tr("Bilddatei wählen …"))
        b.clicked.connect(self._waehlen)
        z.addWidget(b)
        self.datei = QLabel(dxm_i18n.tr("noch kein Bild gewählt"))
        z.addWidget(self.datei, 1)
        v.addLayout(z)
        self.bild = QLabel()
        self.bild.setMinimumSize(560, 56)
        self.bild.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.bild.setToolTip(dxm_i18n.tr("So steht das Bild beim Empfänger auf dem Streifen."))
        rahmen = QScrollArea()
        rahmen.setWidget(self.bild)
        rahmen.setWidgetResizable(True)
        rahmen.setMinimumHeight(84)
        rahmen.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        v.addWidget(rahmen)
        z = QHBoxLayout()
        z.addWidget(QLabel(dxm_i18n.tr("Schwelle")))
        self.schwelle = QSlider(Qt.Horizontal)
        self.schwelle.setRange(1, 254)
        self.schwelle.setValue(128)
        self.schwelle.setToolTip(dxm_i18n.tr("Was dunkler ist als die Schwelle, wird geschrieben."))
        self.schwelle.valueChanged.connect(lambda *_: self._rechnen())
        z.addWidget(self.schwelle, 1)
        self.tauschen = QCheckBox(dxm_i18n.tr("Hell und Dunkel tauschen"))
        self.tauschen.setToolTip(dxm_i18n.tr("Für helle Schrift auf dunklem Grund."))
        self.tauschen.toggled.connect(lambda *_: self._rechnen())
        z.addWidget(self.tauschen)
        v.addLayout(z)
        self.mit_ruf = QCheckBox(dxm_i18n.tr("Rufzeichen anhängen (DE %s)") % (self.rufzeichen or "…"))
        self.mit_ruf.setToolTip(dxm_i18n.tr("Hinter dem Bild in Schrift – ein Bild allein nennt die Station nicht."))
        self.mit_ruf.setChecked(bool(self.rufzeichen))
        self.mit_ruf.setEnabled(bool(self.rufzeichen))
        self.mit_ruf.toggled.connect(lambda *_: self._rechnen())
        v.addWidget(self.mit_ruf)
        self.stand = QLabel(dxm_i18n.tr("Ein Bild ist in Hell 6 Punkte hoch und schwarz-weiß – breite, flache Vorlagen (Schriftzug, Logo) "
                                        "kommen am besten."))
        self.stand.setWordWrap(True)
        v.addWidget(self.stand)
        self.knoepfe = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.knoepfe.button(QDialogButtonBox.Ok).setText(dxm_i18n.tr("Senden"))
        self.knoepfe.button(QDialogButtonBox.Cancel).setText(dxm_i18n.tr("Abbrechen"))
        self.knoepfe.accepted.connect(self.accept)
        self.knoepfe.rejected.connect(self.reject)
        v.addWidget(self.knoepfe)
        self.knoepfe.button(QDialogButtonBox.Ok).setEnabled(False)
        self.resize(860, self.sizeHint().height())
        if pfad:
            self.laden(pfad)

    def _waehlen(self):
        pfad, _ = QFileDialog.getOpenFileName(self, dxm_i18n.tr("Bild für Hellschreiber"), os.path.dirname(self.pfad),
                                              dxm_i18n.tr("Bilder (*.png *.jpg *.jpeg *.bmp *.gif)"))
        if pfad:
            self.laden(pfad)

    def laden(self, pfad):
        q = QImage(pfad)
        if q.isNull() or q.width() < 2 or q.height() < 2:
            self.grau, self.raster = None, None
            self.datei.setText(dxm_i18n.tr("Diese Datei lässt sich nicht als Bild lesen."))
            self.bild.clear()
            self.knoepfe.button(QDialogButtonBox.Ok).setEnabled(False)
            return False
        self.pfad = pfad
        self.datei.setText("%s  (%d × %d)" % (os.path.basename(pfad), q.width(), q.height()))
        self.grau = hell_grau(q)
        self.schwelle.blockSignals(True)
        self.schwelle.setValue(dxm_hell.schwelle_von(self.grau))
        self.schwelle.blockSignals(False)
        self._rechnen()
        return True

    def _rechnen(self):
        if self.grau is None:
            return
        r = dxm_hell.bild_raster(self.grau, self.schwelle.value(), self.tauschen.isChecked())
        bild_n = len(r)
        if self.mit_ruf.isChecked() and self.rufzeichen:
            r = dxm_hell.mit_text(r, "DE " + self.rufzeichen)
        self.raster = r
        q = hell_vorschau(r, self.dunkel)
        self.bild.setPixmap(QPixmap.fromImage(q))
        self.bild.setMinimumSize(q.width(), q.height())
        dauer = dxm_hell.bild_dauer(len(r))
        leer = not r.any()
        zu_lang = dauer > dxm_hell.BILD_MAX_S
        text = dxm_i18n.tr("%d Spalten (Bild %d) · Sendezeit %.1f s") % (len(r), bild_n, dauer)
        if leer:
            text += " · " + dxm_i18n.tr("nichts zu schreiben – Schwelle verstellen oder Hell und Dunkel tauschen")
        elif zu_lang:
            text += " · " + dxm_i18n.tr("zu lang (höchstens %d s) – bitte ein schmaleres Bild nehmen") % dxm_hell.BILD_MAX_S
        self.stand.setText(text)
        self.knoepfe.button(QDialogButtonBox.Ok).setEnabled(not leer and not zu_lang)


def wf_bild(q, rufzeichen=""):
    """Bild fürs Senden im Wasserfall: auf weißem Grund (Durchsichtiges wird Papier), auf Wunsch mit dem Rufzeichen
    als heller Schrift auf einem dunklen Streifen darunter."""
    q = q.convertToFormat(QImage.Format_ARGB32)
    streifen = max(12, int(q.height() * 0.22)) if rufzeichen else 0
    bild = QImage(q.width(), q.height() + streifen, QImage.Format_RGB32)
    bild.fill(QColor(255, 255, 255))
    p = QPainter(bild)
    p.drawImage(0, 0, q)
    if rufzeichen:
        p.fillRect(0, q.height(), q.width(), streifen, QColor(0, 0, 0))
        f = QFont("Arial")
        f.setBold(True)
        f.setPixelSize(max(8, int(streifen * 0.8)))
        while f.pixelSize() > 8 and QFontMetrics(f).horizontalAdvance(rufzeichen) > q.width() * 0.96:
            f.setPixelSize(f.pixelSize() - 1)
        p.setFont(f)
        p.setPen(QColor(255, 255, 255))
        p.drawText(0, q.height(), q.width(), streifen, Qt.AlignCenter, rufzeichen)
    p.end()
    return bild


def wf_grau(bild, spalten, zeilen):
    """QImage → Feld Zeilen × Spalten (Helligkeit 0 … 255) in der Auflösung, in der es hinausgeht."""
    klein = bild.scaled(int(spalten), int(zeilen), Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    return feld(klein).astype(np.float32).mean(axis=2)


class WasserfallBildDialog(QDialog):
    """Wasserfall-Bild: ein Bild wählen, einstellen, ansehen, wie es im Wasserfall steht – und erst dann senden."""

    def __init__(self, eltern, rufzeichen="", einst=None, pfad=""):
        super().__init__(eltern)
        self.setWindowTitle(dxm_i18n.tr("Wasserfall-Bild senden"))
        e = einst if isinstance(einst, dict) else {}
        self.rufzeichen = (rufzeichen or "").upper()
        self.quelle, self.grau, self.pfad = None, None, ""
        v = QVBoxLayout(self)
        z = QHBoxLayout()
        b = QPushButton(dxm_i18n.tr("Bilddatei wählen …"))
        b.clicked.connect(self._waehlen)
        z.addWidget(b)
        self.datei = QLabel(dxm_i18n.tr("noch kein Bild gewählt"))
        z.addWidget(self.datei, 1)
        v.addLayout(z)
        self.bild = QLabel()
        self.bild.setMinimumSize(520, 260)
        self.bild.setAlignment(Qt.AlignCenter)
        self.bild.setStyleSheet("background: #000000; border: 1px solid #6b7280;")
        self.bild.setToolTip(dxm_i18n.tr("So steht das Bild im Wasserfall der Gegenstation: links tiefe, rechts hohe Töne, hell = lauter Ton."))
        v.addWidget(self.bild, 1)
        g = QGridLayout()
        def zahl(von, bis, wert, schritt, einheit):
            s = QSpinBox()
            s.setRange(von, bis)
            s.setSingleStep(schritt)
            s.setValue(max(von, min(bis, int(wert))))
            s.setSuffix(" " + einheit)
            s.valueChanged.connect(lambda *_: self._rechnen())
            return s
        self.dauer = zahl(int(dxm_wfbild.DAUER_MIN), int(dxm_wfbild.DAUER_MAX), e.get("dauer", 15), 5, "s")
        self.f_von = zahl(dxm_wfbild.F_MIN, dxm_wfbild.F_MAX - dxm_wfbild.BREITE_MIN, e.get("von", 500), 100, "Hz")
        self.f_bis = zahl(dxm_wfbild.F_MIN + dxm_wfbild.BREITE_MIN, dxm_wfbild.F_MAX, e.get("bis", 2500), 100, "Hz")
        for i, (titel, w) in enumerate(((dxm_i18n.tr("Sendezeit"), self.dauer), (dxm_i18n.tr("Töne von"), self.f_von),
                                        (dxm_i18n.tr("bis"), self.f_bis))):
            g.addWidget(QLabel(titel), 0, 2 * i)
            g.addWidget(w, 0, 2 * i + 1)
        g.setColumnStretch(6, 1)
        v.addLayout(g)
        self.tauschen = QCheckBox(dxm_i18n.tr("Hell und Dunkel tauschen"))
        self.tauschen.setToolTip(dxm_i18n.tr("Für dunkle Zeichnungen auf hellem Grund: dann wird die Zeichnung gesendet, nicht das Papier."))
        self.tauschen.setChecked(bool(e.get("tauschen", False)))
        self.mit_ruf = QCheckBox(dxm_i18n.tr("Rufzeichen unter das Bild (%s)") % (self.rufzeichen or "…"))
        self.mit_ruf.setToolTip(dxm_i18n.tr("Als Schrift im Bild – ein Bild allein nennt die Station nicht."))
        self.mit_ruf.setChecked(bool(self.rufzeichen) and bool(e.get("ruf", True)))
        self.mit_ruf.setEnabled(bool(self.rufzeichen))
        self.umdrehen = QCheckBox(dxm_i18n.tr("Wasserfall der Gegenstation läuft von unten nach oben"))
        self.umdrehen.setToolTip(dxm_i18n.tr("Die meisten Wasserfälle laufen von oben nach unten – dafür geht die unterste Bildzeile zuerst hinaus.\n"
                                            "Mit Haken geht die oberste zuerst hinaus."))
        self.umdrehen.setChecked(bool(e.get("umdrehen", False)))
        for w in (self.tauschen, self.mit_ruf, self.umdrehen):
            w.toggled.connect(lambda *_: self._rechnen())
            v.addWidget(w)
        self.stand = QLabel(dxm_i18n.tr("Jede Bildspalte wird ein Ton, jede Bildzeile ein Zeitabschnitt. Das Signal ist so breit wie der gewählte "
                                        "Tonbereich – bitte nur dort senden, wo Bildübertragung üblich ist (SSTV-Frequenzen)."))
        self.stand.setWordWrap(True)
        v.addWidget(self.stand)
        self.knoepfe = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.knoepfe.button(QDialogButtonBox.Ok).setText(dxm_i18n.tr("Senden"))
        self.knoepfe.button(QDialogButtonBox.Cancel).setText(dxm_i18n.tr("Abbrechen"))
        self.knoepfe.accepted.connect(self.accept)
        self.knoepfe.rejected.connect(self.reject)
        v.addWidget(self.knoepfe)
        self.knoepfe.button(QDialogButtonBox.Ok).setEnabled(False)
        self.resize(640, self.sizeHint().height())
        if pfad:
            self.laden(pfad)

    def einstellungen(self):
        return {"dauer": self.dauer.value(), "von": self.f_von.value(), "bis": self.f_bis.value(),
                "tauschen": self.tauschen.isChecked(), "ruf": self.mit_ruf.isChecked(), "umdrehen": self.umdrehen.isChecked()}

    def _waehlen(self):
        pfad, _ = QFileDialog.getOpenFileName(self, dxm_i18n.tr("Bild für den Wasserfall"), os.path.dirname(self.pfad),
                                              dxm_i18n.tr("Bilder (*.png *.jpg *.jpeg *.bmp *.gif)"))
        if pfad:
            self.laden(pfad)

    def laden(self, pfad):
        q = QImage(pfad)
        if q.isNull() or q.width() < 8 or q.height() < 4:
            self.quelle, self.grau = None, None
            self.datei.setText(dxm_i18n.tr("Diese Datei lässt sich nicht als Bild lesen."))
            self.bild.clear()
            self.knoepfe.button(QDialogButtonBox.Ok).setEnabled(False)
            return False
        self.pfad, self.quelle = pfad, q
        self.datei.setText("%s  (%d × %d)" % (os.path.basename(pfad), q.width(), q.height()))
        self._rechnen()
        return True

    def _rechnen(self):
        if self.quelle is None:
            return
        von, bis = self.f_von.value(), self.f_bis.value()
        ok = bis - von >= dxm_wfbild.BREITE_MIN
        bild = wf_bild(self.quelle, self.rufzeichen if self.mit_ruf.isChecked() else "")
        spalten, zeilen = dxm_wfbild.plan(bild.width(), bild.height(), self.dauer.value(), von, max(bis, von + dxm_wfbild.BREITE_MIN))
        self.grau = wf_grau(bild, spalten, zeilen)
        a = dxm_wfbild.pegel(self.grau, self.tauschen.isChecked())
        leer = not a.any()
        # Vorschau: so, wie ein Wasserfall die Pegel zeigt (gleichmäßig in dB)
        hell = np.where(a > 0, 1.0 + 20.0 * np.log10(np.maximum(a, 1e-6)) / dxm_wfbild.UMFANG, 0.0)
        v = (np.clip(hell, 0.0, 1.0) * 255).astype(np.uint8)
        q = qbild(np.repeat(v[:, :, None], 3, axis=2))
        self.bild.setPixmap(QPixmap.fromImage(q).scaled(self.bild.width() - 4, self.bild.height() - 4, Qt.KeepAspectRatio,
                                                        Qt.SmoothTransformation))
        text = dxm_i18n.tr("%d × %d Bildpunkte · Sendezeit %d s · Töne %d bis %d Hz (%d Hz breit)") % (
            spalten, zeilen, self.dauer.value(), von, bis, bis - von)
        if not ok:
            text += " · " + dxm_i18n.tr("der Tonbereich muss mindestens %d Hz breit sein") % dxm_wfbild.BREITE_MIN
        elif leer:
            text += " · " + dxm_i18n.tr("nichts zu senden – das Bild ist schwarz (Hell und Dunkel tauschen?)")
        self.stand.setText(text)
        self.knoepfe.button(QDialogButtonBox.Ok).setEnabled(ok and not leer)


class Lesefenster(QPlainTextEdit):
    """Empfangener und gesendeter Text. Doppelklick auf ein Rufzeichen übernimmt es."""
    gewaehlt = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.setReadOnly(True)
        self.setMaximumBlockCount(3000)
        self.dunkel = False

    def _farbe(self, art):
        hell = {"rx": "#111827", "tx": "#b91c1c", "kopf": "#6b7280", "offen": "#1d4ed8"}
        dunkel = {"rx": "#e5e7eb", "tx": "#fca5a5", "kopf": "#9ca3af", "offen": "#93c5fd"}
        f = QTextCharFormat()
        f.setForeground(QColor((dunkel if self.dunkel else hell)[art]))
        return f

    def _unten(self):
        b = self.verticalScrollBar()
        return b.value() >= b.maximum() - 4

    def _mit(self, unten):
        if unten:
            self.verticalScrollBar().setValue(self.verticalScrollBar().maximum())

    def dazu(self, text, art="rx"):
        u = self._unten()
        c = QTextCursor(self.document())
        c.movePosition(c.End)
        for teil in re.split("(\b)", text):
            if teil == "\b":
                if not c.atBlockStart():
                    c.deletePreviousChar()
            elif teil:
                c.insertText(teil, self._farbe(art))
        self._mit(u)

    def neue_zeile(self):
        c = QTextCursor(self.document())
        c.movePosition(c.End)
        if not c.atBlockStart():
            c.insertBlock(QTextBlockFormat())

    def mouseDoubleClickEvent(self, e):
        c = self.cursorForPosition(e.pos())
        z, i = c.block().text(), c.positionInBlock()
        for m in re.finditer(r"[A-Za-z0-9/]+", z):
            if m.start() <= i <= m.end() and RUF_RE.match(m.group(0).upper()):
                self.gewaehlt.emit(m.group(0).upper())
                return
        super().mouseDoubleClickEvent(e)


# --------------------------------------------------------------------------- Hauptfenster
class FreiSteuerung:
    """JTTY, PSK31, RTTY und SSTV im Hauptfenster (zusammen mit SendeSteuerung in MainWindow)."""

    def _frei_einrichten(self):
        from dxmonitor import log
        self.frei = FreiEmpfang(log)
        self.frei.neu.connect(self._frei_ereignis)
        self._frei_an = False
        self._frei_sendet = None                    # was gerade hinausgeht: (Betriebsart, Text oder Bildart, Beginn, Dauer)
        self._frei_offen = []                       # Texte, die danach noch hinausgehen
        self._jtty_zeilen = {}
        self._sstv_bild = None
        self._sstv_quelle = None
        self._sstv_art = None
        self.freiStapel = QStackedWidget()
        self.freiStapel.addWidget(self._frei_textseite())
        self.freiStapel.addWidget(self._frei_bildseite())
        self.cwFlaeche = dxm_cw_flaeche.CwFlaeche(self, Lesefenster)       # CW: eigene Bedienfläche
        self.freiStapel.addWidget(self.cwFlaeche)
        # an die Stelle von Bandaktivität und Rx-Frequenz: gleicher Reiter, eines von beiden ist sichtbar
        halter = QWidget()
        lay = QVBoxLayout(halter)
        lay.setContentsMargins(0, 0, 0, 0)
        i = self.mainTabs.indexOf(self.decodes_splitter)
        titel = self.mainTabs.tabText(i)
        jetzt = self.mainTabs.currentIndex()
        self.mainTabs.blockSignals(True)            # der Tausch ist kein Reiterwechsel
        try:
            self.mainTabs.removeTab(i)
            lay.addWidget(self.decodes_splitter)
            lay.addWidget(self.freiStapel)
            self.decodes_splitter.show()
            self.freiStapel.hide()
            self.mainTabs.insertTab(i, halter, titel)
            self.mainTabs.setCurrentIndex(jetzt)
        finally:
            self.mainTabs.blockSignals(False)
        self._frei_halter = halter
        if getattr(self, "_haupt_reiter", None) is self.decodes_splitter:
            # „Hauptreiter“ ist jetzt die Seite mit beiden Ansichten: daran hängt, ob der angedockte Wasserfall zu sehen ist
            self._haupt_reiter = halter
        self._frei_uhr = QTimer(self)
        self._frei_uhr.timeout.connect(self._frei_takt)
        self._frei_uhr.start(250)

    # ---------- Seite für Text ----------
    def _frei_textseite(self):
        s = QWidget()
        v = QVBoxLayout(s)
        v.setContentsMargins(0, 2, 0, 0)
        v.setSpacing(4)
        self.freiText = Lesefenster()
        self.freiText.setObjectName("freiText")
        self.freiText.setToolTip("Empfangener Text, eigene Aussendungen in Rot. Doppelklick auf ein Rufzeichen übernimmt es als DX Call.")
        self.freiText.gewaehlt.connect(self._frei_ruf)
        v.addWidget(self.freiText, 1)
        self.freiHell = HellStreifen()
        self.freiHell.setObjectName("freiHell")
        self.freiHell.setToolTip("Hellschreiber: Das Bild wird mit dem Auge gelesen, nicht dekodiert. Jede Zeile steht zweimal\n"
                                 "übereinander – eine davon ist immer vollständig. Wandert die Schrift langsam nach oben oder unten,\n"
                                 "stimmt der Takt der Gegenstation nicht ganz; lesbar bleibt sie trotzdem. Eigene Aussendungen in Rot.\n"
                                 "Mausrad: zurückblättern. Das Rufzeichen der Gegenstation von Hand in „DX Call“ eintragen.")
        self.freiHell.hide()
        v.addWidget(self.freiHell, 1)
        z = QHBoxLayout()
        self.freiArt = QComboBox()
        self.freiArt.setObjectName("freiArt")
        self.freiArt.addItems(list(TEXTARTEN))
        self.freiArt.setToolTip("Schreib-Betriebsart wechseln. PSK63 und PSK125 arbeiten wie PSK31, nur doppelt und\n"
                                "viermal so schnell – entsprechend breiter und mit weniger Reichweite.\n"
                                "HELL: Hellschreiber (Feld-Hell) – die Schrift kommt als Bildstreifen an.\n"
                                "OLIVIA und CONTESTIA: für sehr schwache Signale; die Spielart steht daneben.\n"
                                "MT63: breit und schnell, übersteht Schwund und Störträger.\n"
                                "MFSK, THOR, DOMINOEX: ein springender Ton; die Zahl daneben ist die Geschwindigkeit.\n"
                                "CW: Morsetelegrafie – der Decoder liest mit, gegeben wird der Text aus dem Eingabefeld.\n"
                                "APRS: Packet Radio – Standorte, Status und Nachrichten in Paketen mit Prüfsumme.")
        self.freiArt.activated.connect(lambda _i: self.modus_setzen(self.freiArt.currentText()))
        z.addWidget(self.freiArt)
        self.freiSpielart = QComboBox()
        self.freiSpielart.setObjectName("freiSpielart")
        self.freiSpielart.setToolTip("Spielart. Beide Stationen müssen dieselbe einstellen.\n"
                                     "Olivia und Contestia: Töne / Bandbreite in Hz. Mehr Töne und weniger Bandbreite: langsamer,\n"
                                     "aber es reicht weiter. Üblich zum Anrufen: Olivia 8/250.\n"
                                     "MT63: Bandbreite in Hz und Verschachtelung (S kurz, L lang – sicherer, aber der Text kommt später).\n"
                                     "MFSK, THOR, DOMINOEX: Geschwindigkeit. Kleinere Zahl: langsamer, schmaler, es reicht weiter.\n"
                                     "Bei diesen erscheint der Text erst einige Sekunden, nachdem er gesendet wurde.\n"
                                     "CW: das eigene Gebetempo in Wörtern je Minute. Die Gegenstation darf ein anderes Tempo\n"
                                     "haben – der Decoder erkennt es selbst (5 bis 50 WpM). Betriebszeichen in spitzen Klammern\n"
                                     "schreiben (AR, SK, KN, BT); „+“ gibt AR, „=“ gibt BT.\n"
                                     "APRS: 1200 Baud für UKW (FM, 144,800 MHz), 300 Baud für Kurzwelle (SSB, Mitte 1700 Hz).\n"
                                     "Eingabe mit „!“ am Anfang sendet den Standort, mit DX Call eine Nachricht dorthin, sonst Status.")
        self.freiSpielart.activated.connect(self._frei_spielart_gewaehlt)
        self.freiSpielart.hide()
        z.addWidget(self.freiSpielart)
        self.freiGueteText = QLabel("Signal")
        z.addWidget(self.freiGueteText)
        self.freiGuete = QProgressBar()
        self.freiGuete.setRange(0, 100)
        self.freiGuete.setFixedWidth(110)
        self.freiGuete.setTextVisible(False)
        self.freiGuete.setToolTip("Wie sauber das Signal auf der Rx-Frequenz ist. Unter der Rauschsperre wird nichts geschrieben.")
        z.addWidget(self.freiGuete)
        self.freiSperreText = QLabel("Rauschsperre")
        z.addWidget(self.freiSperreText)
        self.freiSperre = QSlider(Qt.Horizontal)
        self.freiSperre.setRange(0, 90)
        self.freiSperre.setFixedWidth(100)
        self.freiSperre.setValue(int(self.E.m.get("FreiSperre", 30) or 0))
        self.freiSperre.setToolTip("Weiter rechts: weniger Zeichensalat aus dem Rauschen, aber schwache Signale fallen weg.")
        self.freiSperre.valueChanged.connect(self._frei_einst)
        z.addWidget(self.freiSperre)
        self.freiAfc = QCheckBox("Frequenz nachziehen")
        self.freiAfc.setChecked(bool(self.E.m.get("FreiAFC", True)))
        self.freiAfc.setToolTip("Folgt einem Signal, das etwas neben der Rx-Frequenz liegt oder langsam wandert.")
        self.freiAfc.toggled.connect(self._frei_einst)
        z.addWidget(self.freiAfc)
        self.freiUmkehr = QCheckBox("Umkehr")
        self.freiUmkehr.setChecked(bool(self.E.m.get("RTTYUmkehr", False)))
        self.freiUmkehr.setToolTip("RTTY mit vertauschten Tönen – ausprobieren, wenn nur Unsinn kommt, obwohl das Signal kräftig ist.")
        self.freiUmkehr.toggled.connect(self._frei_einst)
        z.addWidget(self.freiUmkehr)
        self.freiStand = QLabel("")
        self.freiStand.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        z.addWidget(self.freiStand, 1)
        self.freiBild = QPushButton("Bild …")
        self.freiBild.setToolTip("Hellschreiber: ein Bild senden (Logo, Schriftzug). Erst ansehen, dann senden.")
        self.freiBild.clicked.connect(self.hell_bild)
        self.freiBild.hide()
        z.addWidget(self.freiBild)
        b = QPushButton("Leeren")
        b.setToolTip("Den Text oben löschen")
        b.clicked.connect(self._frei_leeren)
        z.addWidget(b)
        v.addLayout(z)
        z = QHBoxLayout()
        self.freiEingabe = Eingabefeld()
        self.freiEingabe.setObjectName("freiEingabe")
        self.freiEingabe.setPlaceholderText("Text eingeben – Enter sendet")
        self.freiEingabe.setFixedHeight(self.freiEingabe.fontMetrics().lineSpacing() * 2 + 14)
        self.freiEingabe.returnPressed.connect(self.frei_senden)
        z.addWidget(self.freiEingabe, 1)
        self.freiSenden = QPushButton("Senden")
        self.freiSenden.setObjectName("freiSenden")
        self.freiSenden.setStyleSheet(self.js8Knopf.styleSheet())
        self.freiSenden.setToolTip("Den Text jetzt auf der Rx-Frequenz senden")
        self.freiSenden.clicked.connect(self.frei_senden)
        self.freiStopp = QPushButton("Stopp")
        self.freiStopp.setToolTip("Aussendung sofort beenden")
        self.freiStopp.clicked.connect(self.tx_anhalten)
        k = QVBoxLayout()
        k.setSpacing(2)
        k.addWidget(self.freiSenden)
        k.addWidget(self.freiStopp)
        z.addLayout(k)
        v.addLayout(z)
        z = QHBoxLayout()
        z.setSpacing(4)
        self.freiKnoepfe = []
        for i in range(len(MAKROS)):
            b = QPushButton()
            b.setContextMenuPolicy(Qt.CustomContextMenu)
            b.customContextMenuRequested.connect(lambda _p, i=i: self._frei_makro_aendern(i))
            b.clicked.connect(lambda _=False, i=i: self._frei_makro(i))
            z.addWidget(b)
            self.freiKnoepfe.append(b)
        b = QPushButton("QSO loggen")
        b.setToolTip("QSO mit dem Rufzeichen aus „DX Call“ ins Logbuch, Rapport 599")
        b.clicked.connect(self.frei_loggen)
        z.addWidget(b)
        v.addLayout(z)
        self._frei_makros_zeigen()
        return s

    def _frei_makros(self):
        g = self.E.m.get("FreiMakros")
        if isinstance(g, list) and len(g) == len(MAKROS) and all(isinstance(x, list) and len(x) == 2 for x in g):
            return [(str(a), str(b)) for a, b in g]
        return list(MAKROS)

    def _frei_makros_zeigen(self):
        for b, (name, text) in zip(self.freiKnoepfe, self._frei_makros()):
            b.setText(name.replace("&", "&&"))
            b.setToolTip("%s\n\n%s" % (text, dxm_i18n.tr("Klick: Text ins Eingabefeld. Rechte Maustaste: Knopf ändern.")))

    def _frei_makro(self, i):
        text = self._frei_makros()[i][1]
        dx = self.dxCallEntry.text().strip().upper()
        if "%H" in text and not dx:
            self.status("Erst eine Station wählen: Doppelklick auf ihr Rufzeichen oder „DX Call“ ausfüllen.", 8000)
            return
        for a, b in (("%M", self.my_call or ""), ("%H", dx), ("%G", (self.my_grid or "")[:6])):
            text = text.replace(a, b)
        self.freiEingabe.setText(" ".join(text.split()) + (" " if text.endswith(" ") else ""))
        self.freiEingabe.setFocus()

    def _frei_makro_aendern(self, i):
        from PyQt5.QtWidgets import QDialog, QDialogButtonBox, QFormLayout
        alle = self._frei_makros()
        d = QDialog(self)
        d.setWindowTitle(dxm_i18n.tr("Knopf ändern"))
        f = QFormLayout(d)
        n, t = QLineEdit(alle[i][0]), QLineEdit(alle[i][1])
        t.setMinimumWidth(420)
        f.addRow(dxm_i18n.tr("Aufschrift"), n)
        f.addRow(dxm_i18n.tr("Text"), t)
        f.addRow(QLabel(dxm_i18n.tr("%M = dein Rufzeichen, %H = DX Call, %G = dein Locator")))
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel | QDialogButtonBox.RestoreDefaults)
        bb.accepted.connect(d.accept)
        bb.rejected.connect(d.reject)
        bb.button(QDialogButtonBox.RestoreDefaults).clicked.connect(lambda: (n.setText(MAKROS[i][0]), t.setText(MAKROS[i][1])))
        f.addRow(bb)
        if d.exec_() == QDialog.Accepted and n.text().strip():
            alle[i] = (n.text().strip()[:12], t.text()[:200])
            self.E.m["FreiMakros"] = [list(x) for x in alle]
            self.E.speichern()
            self._frei_makros_zeigen()

    # ---------- Seite für Bilder ----------
    def _frei_bildseite(self):
        teiler = QSplitter(Qt.Horizontal)
        teiler.setChildrenCollapsible(False)
        l = QWidget()
        v = QVBoxLayout(l)
        v.setContentsMargins(0, 2, 4, 0)
        self.sstvStand = QLabel("SSTV: wartet auf ein Bild")
        v.addWidget(self.sstvStand)
        self.sstvRx = Bildflaeche("Hier erscheint das empfangene Bild, Zeile für Zeile.\nDie Bildart wird von selbst erkannt.")
        self.sstvRx.setObjectName("sstvRx")
        v.addWidget(self.sstvRx, 1)
        z = QHBoxLayout()
        self.sstvHandArt = QComboBox()
        self.sstvHandArt.addItems([a.name for a in dxm_sstv.ARTEN])
        z.addWidget(self.sstvHandArt)
        b = QPushButton("Jetzt mitschreiben")
        b.setToolTip("Mitten im Bild eingestiegen und nichts erkannt: Bildart links wählen und sofort mitschreiben.")
        b.clicked.connect(lambda: self.frei.von_hand(self.sstvHandArt.currentText()))
        z.addWidget(b)
        b = QPushButton("Bild beenden")
        b.setToolTip("Dieses Bild abschließen und auf das nächste warten")
        b.clicked.connect(self.frei.abbrechen)
        z.addWidget(b)
        b = QPushButton("Ordner öffnen")
        b.setToolTip("Alle empfangenen Bilder werden dort von selbst gespeichert.")
        b.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(self._sstv_ordner())))
        z.addWidget(b)
        z.addStretch(1)
        v.addLayout(z)
        self.sstvListe = QListWidget()
        self.sstvListe.setViewMode(QListWidget.IconMode)
        self.sstvListe.setFlow(QListWidget.LeftToRight)
        self.sstvListe.setWrapping(False)
        self.sstvListe.setMovement(QListWidget.Static)
        self.sstvListe.setIconSize(QSize(80, 60))
        self.sstvListe.setFixedHeight(98)
        self.sstvListe.setToolTip("Zuletzt empfangene Bilder. Klick zeigt das Bild groß.")
        self.sstvListe.itemClicked.connect(self._sstv_liste_klick)
        v.addWidget(self.sstvListe)
        teiler.addWidget(l)
        r = QWidget()
        v = QVBoxLayout(r)
        v.setContentsMargins(4, 2, 0, 0)
        v.addWidget(QLabel("Bild zum Senden"))
        self.sstvTx = Bildflaeche()
        self.sstvTx.setObjectName("sstvTx")
        v.addWidget(self.sstvTx, 1)
        g = QGridLayout()
        b = QPushButton("Bild wählen …")
        b.clicked.connect(self._sstv_waehlen)
        g.addWidget(b, 0, 0)
        b = QPushButton("Empfangenes nehmen")
        b.setToolTip("Das links gezeigte Bild zum Senden übernehmen")
        b.clicked.connect(self._sstv_uebernehmen)
        g.addWidget(b, 0, 1)
        self.sstvOben = QLineEdit(str(self.E.m.get("SSTVOben", "CQ SSTV")))
        self.sstvOben.setPlaceholderText("Text oben im Bild")
        self.sstvUnten = QLineEdit(str(self.E.m.get("SSTVUnten", "")))
        self.sstvUnten.setPlaceholderText("Text unten (leer: dein Rufzeichen und Locator)")
        for i, e in enumerate((self.sstvOben, self.sstvUnten)):
            e.setMaxLength(60)
            e.textChanged.connect(self._sstv_vorschau)
            g.addWidget(e, 1 + i, 0, 1, 2)
        self.sstvArt = QComboBox()
        for a in dxm_sstv.ARTEN:
            self.sstvArt.addItem("%s  ·  %d × %d  ·  %d s" % (a.name, a.breite, a.hoehe, round(a.dauer)), a.name)
        self.sstvArt.setCurrentIndex(max(0, self.sstvArt.findData(self.E.m.get("SSTVArt", "Scottie S1"))))
        self.sstvArt.setToolTip("In Europa üblich: Martin M1 und Scottie S1. Robot 36 ist am schnellsten.")
        self.sstvArt.currentIndexChanged.connect(self._sstv_vorschau)
        g.addWidget(self.sstvArt, 3, 0, 1, 2)
        self.sstvSenden = QPushButton("Bild senden")
        self.sstvSenden.setStyleSheet(self.js8Knopf.styleSheet())
        self.sstvSenden.clicked.connect(self.sstv_senden)
        g.addWidget(self.sstvSenden, 4, 0)
        b = QPushButton("Stopp")
        b.setToolTip("Aussendung sofort beenden")
        b.clicked.connect(self.tx_anhalten)
        g.addWidget(b, 4, 1)
        self.sstvFortschritt = QProgressBar()
        self.sstvFortschritt.setRange(0, 1000)
        self.sstvFortschritt.setFormat("")
        g.addWidget(self.sstvFortschritt, 5, 0, 1, 2)
        v.addLayout(g)
        b = QPushButton("QSO loggen")
        b.setToolTip("QSO mit dem Rufzeichen aus „DX Call“ ins Logbuch, Rapport 595")
        b.clicked.connect(self.frei_loggen)
        g.addWidget(b, 6, 0, 1, 2)
        self.sstvWasserfall = QPushButton("Wasserfall-Bild …")
        self.sstvWasserfall.setToolTip("Ein Bild als Ton senden, sodass es im Wasserfall der Gegenstation erscheint.\n"
                                       "Erst ansehen, dann senden.")
        self.sstvWasserfall.clicked.connect(self.wf_bild)
        g.addWidget(self.sstvWasserfall, 7, 0, 1, 2)
        self.sstvKlang = QPushButton("Bild zu Klang …")
        self.sstvKlang.setToolTip("Ein Bild hörbar machen: anhören und als WAV speichern – mit Tonleiter,\n"
                                  "Harmonie-Raster und Stereo. Gesendet wird dabei nichts.")
        self.sstvKlang.clicked.connect(self.bild_klang)
        g.addWidget(self.sstvKlang, 8, 0, 1, 2)
        teiler.addWidget(r)
        teiler.setStretchFactor(0, 3)
        teiler.setStretchFactor(1, 2)
        teiler.setSizes([600, 400])
        return teiler

    # ---------- Wechsel der Betriebsart ----------
    def frei_bedienung(self, mode):
        """Beim Wechsel der Betriebsart: Fenster tauschen, Empfang umstellen, unpassende Felder sperren."""
        if getattr(self, "freiStapel", None) is None:
            return
        an = mode in dxm_modi.FREI
        if an and not self._frei_an:
            self._frei_tx_vorher = self.TxFreqSpinBox.value()
        elif not an and self._frei_an and getattr(self, "_frei_tx_vorher", None):
            self.TxFreqSpinBox.setValue(self._frei_tx_vorher)
        war, self._frei_an = self._frei_an, an
        self.decodes_splitter.setVisible(not an)
        self.freiStapel.setVisible(an)
        if an:
            self.freiStapel.setCurrentIndex(2 if mode == "CW" else 1 if mode == "SSTV" else 0)
            for w in (self.freiGueteText, self.freiGuete, self.freiSperreText, self.freiSperre, self.freiAfc):
                w.setVisible(mode != "JTTY")
            self.freiUmkehr.setVisible(mode == "RTTY")
            oli = mode in SPIELARTEN
            self.freiSpielart.setVisible(oli)
            if oli:
                # diese Empfänger suchen und ziehen selbst nach, jeder in seinem eigenen Bereich um die Rx-Frequenz;
                # in CW lässt sich das abschalten (dicht belegtes Band: genau auf der gewählten Station bleiben)
                self.freiAfc.setVisible(mode == "CW")
                self.freiSpielart.blockSignals(True)
                self.freiSpielart.clear()
                self.freiSpielart.addItems(list(SPIELARTEN[mode][0]))
                self.freiSpielart.setCurrentIndex(max(0, self.freiSpielart.findText(self.spielart(mode))))
                self.freiSpielart.blockSignals(False)
                if not war or getattr(self, "_frei_mode_vorher", "") not in SPIELARTEN:
                    self.RxFreqSpinBox.setValue(MITTE_JE_ART.get(mode, SIGNALMITTE))
                elif mode in MITTE_JE_ART and getattr(self, "_frei_mode_vorher", "") != mode:
                    self.RxFreqSpinBox.setValue(MITTE_JE_ART[mode])
                elif getattr(self, "_frei_mode_vorher", "") in MITTE_JE_ART and mode not in MITTE_JE_ART:
                    self.RxFreqSpinBox.setValue(SIGNALMITTE)
            self._frei_mode_vorher = mode
            self.freiText.setVisible(mode != "HELL")
            self.freiHell.setVisible(mode == "HELL")
            self.freiBild.setVisible(mode == "HELL")
            self.freiArt.blockSignals(True)
            self.freiArt.setCurrentIndex(max(0, self.freiArt.findText(mode)))
            self.freiArt.blockSignals(False)
            self.freiEingabe.setPlaceholderText(dxm_i18n.tr("Text eingeben – Enter sendet"))
            if mode == "CW":
                self.freiEingabe.setPlaceholderText(dxm_i18n.tr("Text eingeben – Enter gibt ihn in CW"))
            if mode == "HELL":
                self.freiHell.dunkel = bool(self.E.m.get("Dunkel", False))
                self.freiEingabe.setPlaceholderText(dxm_i18n.tr("Text eingeben – Enter sendet (Großbuchstaben, ohne Umlaute)"))
            elif mode != "SSTV":
                self.freiText.dunkel = bool(self.E.m.get("Dunkel", False))
                self.freiText.neue_zeile()
                name = "%s %s" % (mode, self.spielart(mode)) if oli else mode
                if mode == "CW":
                    name = "CW · " + dxm_i18n.tr("Geben mit %s") % self.spielart(mode)
                self.freiText.dazu("— %s %s —\n" % (time.strftime("%H:%M", time.gmtime(dxm_zeit.jetzt())), name), "kopf")
            else:
                self._sstv_liste_fuellen()
                self._sstv_vorschau()
        if an or war:
            self.frei_stil()
            tw = self.tabWidget
            jetzt = tw.currentIndex()
            for k in range(tw.count()):
                if tw.widget(k) is not self.js8Seite:
                    tw.setTabEnabled(k, not an and mode != "JS8")
            if not an:
                tw.setCurrentIndex(jetzt)
            for name in ("autoButton", "txFirstCheckBox", "cbAutoSeq", "houndButton"):
                b = getattr(self, name, None)
                if b is not None and (an or name == "autoButton" or mode not in ("JS8", "LQ8")):
                    b.setEnabled(not an)
        self._jtty_zeilen = {}
        if mode == "CW":
            self.cwFlaeche.betreten()
        else:
            self.cwFlaeche.verlassen()
        self.frei.betriebsart(mode)
        self._frei_einst()

    def frei_stil(self):
        """Rahmen wie bei den anderen Textfenstern."""
        import dxm_farben as F
        dunkel = bool(self.E.m.get("Dunkel", False))
        self.freiText.dunkel = dunkel
        self.freiHell.dunkel = dunkel
        self.freiHell.update()
        rand = F.d("rand") if dunkel else "#6b7280"
        for w in (self.freiText, self.freiEingabe, self.sstvRx, self.sstvTx):
            stil = "#%s {border: 1px solid %s;}" % (w.objectName(), rand)
            if w.styleSheet() != stil:
                w.setStyleSheet(stil)
        self.freiText.setFont(self.decodedTextBrowser.font())
        if self.cwFlaeche.aktiv:
            self.cwFlaeche.stil()

    def _frei_einst(self, *_):
        m = self.E.m
        m["FreiSperre"], m["FreiAFC"], m["RTTYUmkehr"] = self.freiSperre.value(), self.freiAfc.isChecked(), self.freiUmkehr.isChecked()
        dxm_paket.EIGENER_ORT = dxm_paket.locator_ort(self.cfg("MyGrid"))       # APRS: Entfernung und Richtung
        self.frei.einstellen(f=float(self.RxFreqSpinBox.value()), sperre=self.freiSperre.value(),
                             nachziehen=self.freiAfc.isChecked(), umkehr=self.freiUmkehr.isChecked(),
                             arten={k: self.spielart(k) for k in SPIELARTEN}, cw=self.cwFlaeche.regler())

    def spielart(self, mode=None):
        """Spielart (Olivia: Töne/Bandbreite, MT63: Bandbreite und Verschachtelung, MFSK/THOR/DominoEX:
        Geschwindigkeit); für andere Betriebsarten leer."""
        mode = mode or getattr(self, "mode", "")
        if mode not in SPIELARTEN:
            return ""
        return art_pruefen(mode, self.E.m.get(ART_SCHLUESSEL[mode]))

    def _frei_spielart_gewaehlt(self, _i=0):
        if self.mode not in SPIELARTEN:
            return
        self.E.m[ART_SCHLUESSEL[self.mode]] = self.freiSpielart.currentText()
        self.E.speichern()
        self.freiText.neue_zeile()
        name = "%s %s" % (self.mode, self.spielart())
        if self.mode == "CW":
            name = "CW · " + dxm_i18n.tr("Geben mit %s") % self.spielart()
        self.freiText.dazu("— %s %s —\n" % (time.strftime("%H:%M", time.gmtime(dxm_zeit.jetzt())), name), "kopf")
        self._frei_einst()

    def _frei_leeren(self):
        self.freiText.clear()
        self.freiHell.leeren()
        self._jtty_zeilen = {}

    # ---------- Ereignisse aus dem Empfang ----------
    def _frei_ereignis(self, e):
        if e[0] == "text":
            if not self._frei_an:
                return
            if getattr(self, "_frei_zuletzt", "rx") != "rx":
                self.freiText.neue_zeile()
            self._frei_zuletzt = "rx"
            self.freiText.dazu(e[1])
            if self.mode == "CW":
                self.cwFlaeche.empfangen(e[1])
        elif e[0] == "hell":
            if self.mode == "HELL" and self._frei_an:
                self.freiHell.dazu(e[1])
        elif e[0] == "jtty":
            if self.mode == "JTTY":
                self._jtty_zeile(*e[1:])
        elif e[0] == "sstv":
            self._sstv_meldung(e[1])
        elif e[0] == "cwinfo":
            self.status(e[1], 15000)
        elif e[0] == "fehler":
            self.status(e[1], 15000)

    def _jtty_zeile(self, nr, stand, hz, db, text):
        """Eine JTTY-Nachricht wächst Stück für Stück; mehrere Stationen gleichzeitig stehen in eigenen Zeilen."""
        if not text and nr not in self._jtty_zeilen:
            return
        t = self.freiText
        unten = t._unten()
        c = self._jtty_zeilen.get(nr)
        if c is None:
            t.neue_zeile()
            t.dazu("%s %5d Hz %+3d dB  " % (time.strftime("%H:%M:%S", time.gmtime(dxm_zeit.jetzt())), round(hz), db), "kopf")
            e = QTextCursor(t.document())
            e.movePosition(e.End)
            c = QTextCursor(t.document())
            c.setPosition(e.position())
            c.setKeepPositionOnInsert(True)
            self._jtty_zeilen[nr] = c
            t.dazu(text + "\n", "offen" if stand == 0 else "rx")
            self._frei_zuletzt = "rx"
        else:
            b = QTextCursor(t.document())
            b.setPosition(c.position())
            b.movePosition(b.EndOfBlock, b.KeepAnchor)
            b.insertText(text + (" …" if stand == 2 else ""), t._farbe("offen" if stand == 0 else "rx"))
            t._mit(unten)
        if stand:
            self._jtty_zeilen.pop(nr, None)

    def _frei_ruf(self, ruf):
        if ruf in (self.my_call, ""):
            return
        self.qso = None
        self.dxCallEntry.setText(ruf)
        self.dxGridEntry.setText("")
        self._frei_qso()
        self.status("%s übernommen." % ruf, 5000)

    def _frei_qso(self):
        self._qso_beginnen()
        if self.qso:
            self.qso["rst_sent"] = "595" if self.mode == "SSTV" else "599"
            if not self.qso.get("rst_rcvd"):
                self.qso["rst_rcvd"] = self.qso["rst_sent"]

    def frei_loggen(self):
        if not self.dxCallEntry.text().strip():
            self.status("Kein DX-Rufzeichen zum Loggen.", 8000)
            return
        if not self.qso or self.qso.get("call") != self.dxCallEntry.text().strip().upper() or not re.match(r"^\d{3}$", str(self.qso.get("rst_sent", ""))):
            self._frei_qso()
        self.qso_loggen(frage=True)

    # ---------- Senden ----------
    def _frei_darf(self, text):
        """Vor jeder Aussendung: Rufzeichen da, und gehört es auf diese Frequenz?"""
        if not self.my_call and not self.cb_bereich:
            self.status("Erst das eigene Rufzeichen eintragen (Einstellungen → Allgemein).", 10000)
            return False
        return not self.ruf_gesperrt(text)

    def frei_senden(self):
        if self.mode not in TEXTARTEN:
            return
        text = " ".join(self.freiEingabe.text().split())
        if not text or not self._frei_darf(text):
            return
        if self.mode == "HELL" and not dxm_hell.sendetext(text):
            self.status("Hellschreiber: In diesem Text ist kein Zeichen, das sich senden lässt.", 8000)
            return
        if self.mode == "CW" and not dxm_cw.sendetext(text):
            self.status("CW: In diesem Text ist kein Zeichen, das sich geben lässt.", 8000)
            return
        self.freiEingabe.clear()
        self._benutzer()
        if self._frei_sendet or self.sender.laeuft():
            self._frei_offen.append(text)
            self.status("Wird im Anschluss gesendet (%d Texte warten)." % len(self._frei_offen), 5000)
            return
        self._frei_text_raus(text)

    def _frei_text_raus(self, text):
        mode, umkehr = self.mode, self.freiUmkehr.isChecked()
        if mode == "CW" and self.cwFlaeche.funk_an():
            # das Funkgerät steht auf CW: der Keyer im Funkgerät gibt den Text, über die Soundkarte geht nichts hinaus
            if getattr(self, "cat", None) is not None:
                self.cat.tx_frequenz(0)
            self._frei_sendet = ["CW", text, None, 0.0]
            self.sender.senden_cw(text, self.cwFlaeche.tempo())
            return
        # gesendet wird genau dort, wo empfangen wird – sonst hört die Gegenstation nichts
        f = self.RxFreqSpinBox.value()
        if (self.freiAfc.isChecked() and mode != "JTTY" and mode not in SPIELARTEN
                and self.frei.guete >= self.freiSperre.value() and abs(self.frei.freq - f) <= 45):
            f = int(round(self.frei.freq))
        if (mode == "CW" and self.freiAfc.isChecked() and self.frei.wpm
                and abs(self.frei.freq - f) <= dxm_cw.FANG):
            f = int(round(self.frei.freq))          # CW: genau auf den Ton der Gegenstation (Schwebungsnull)
        art = self.spielart(mode)
        if mode == "APRS":
            # aus der Eingabe wird ein Paket: „!…“ = Standort, mit DX Call = Nachricht dorthin, sonst Status
            try:
                text = dxm_paket.eingabe(self.my_call, text, self.dxCallEntry.text().strip(), self.cfg("MyGrid"), art)
            except ValueError as ex:
                self.status(str(ex), 10000)
                return
        self.TxFreqSpinBox.setValue(f)
        ton = float(self._split_vorbereiten())
        if mode == "APRS" and art == "1200" and getattr(self, "cat", None) is not None:
            self.cat.tx_frequenz(0)                 # 1200 Baud auf FM: feste Töne, kein Versatz der Sendefrequenz
        self._frei_sendet = [mode, text, None, 0.0]
        self.sender.senden_welle(lambda: text_welle(mode, text, ton, umkehr, art))

    def hell_bild(self):
        """Hellschreiber: Knopf „Bild …“ – Bild wählen, Vorschau, und erst auf „Senden“ geht es hinaus."""
        if self.mode != "HELL":
            return
        d = HellBildDialog(self, self.my_call, bool(self.E.m.get("Dunkel", False)))
        if d.exec_() == QDialog.Accepted and d.raster is not None:
            self.hell_bild_senden(d.raster, os.path.basename(d.pfad), d.mit_ruf.isChecked())

    def hell_bild_senden(self, raster, name="", mit_ruf=True):
        """Ein Raster (Spalten × 14 Halbpunkte) in Hell senden. Rückgabe: ob es hinausgeht."""
        if self.mode != "HELL":
            return False
        r = np.asarray(raster, dtype=np.uint8).reshape(-1, dxm_hell.HALB)
        if not r.any():
            self.status("Hellschreiber: In diesem Bild ist nichts zu schreiben.", 8000)
            return False
        if dxm_hell.bild_dauer(len(r)) > dxm_hell.BILD_MAX_S:
            self.status("Hellschreiber: Das Bild ist zu lang (höchstens %d s)." % dxm_hell.BILD_MAX_S, 8000)
            return False
        if not self._frei_darf(("DE " + (self.my_call or "")) if mit_ruf else (self.my_call or "")):
            return False
        if self._frei_sendet or self.sender.laeuft():
            self.status("Es wird schon gesendet.", 5000)
            return False
        self._benutzer()
        f = self.RxFreqSpinBox.value()
        if self.freiAfc.isChecked() and self.frei.guete >= self.freiSperre.value() and abs(self.frei.freq - f) <= 45:
            f = int(round(self.frei.freq))
        self.TxFreqSpinBox.setValue(f)
        ton = float(self._split_vorbereiten())
        text = "Bild %s (%d Spalten)" % (name or "–", len(r)) + ((" DE " + self.my_call) if mit_ruf and self.my_call else "")
        self._hell_raster = r
        self._frei_sendet = ["HELL", text, None, 0.0]
        self.sender.senden_welle(lambda: (text, dxm_hell.raster_welle(r, ton)))
        return True

    def wf_bild(self):
        """SSTV-Fenster, Knopf „Wasserfall-Bild …“: Bild wählen, einstellen, Vorschau – erst auf „Senden“ geht es hinaus."""
        if self.mode != "SSTV":
            return
        d = WasserfallBildDialog(self, self.my_call, self.E.m.get("WfBild"))
        if d.exec_() == QDialog.Accepted and d.grau is not None:
            self.E.m["WfBild"] = d.einstellungen()
            self.E.speichern()
            self.wf_bild_senden(d.grau, d.dauer.value(), d.f_von.value(), d.f_bis.value(), d.umdrehen.isChecked(),
                                d.tauschen.isChecked(), os.path.basename(d.pfad))

    def bild_klang(self):
        """SSTV-Fenster, Knopf „Bild zu Klang …“: das Fenster zum Anhören und Speichern (gesendet wird dort nichts)."""
        f = getattr(self, "_klang_fenster", None)
        if f is None:
            import dxm_bildklang_fenster
            f = self._klang_fenster = dxm_bildklang_fenster.BildKlangFenster(self)
        f.show()
        f.raise_()
        f.activateWindow()
        return f

    def wf_bild_senden(self, grau, dauer, f_von, f_bis, umdrehen=False, tauschen=False, name=""):
        """Ein Bild (Feld Zeilen × Spalten, Helligkeit) als Wasserfall-Bild senden. Rückgabe: ob es hinausgeht."""
        if self.mode != "SSTV":
            return False
        grau = np.asarray(grau, dtype=np.float32)
        if (grau.ndim != 2 or not dxm_wfbild.pegel(grau, tauschen).any() or f_bis - f_von < dxm_wfbild.BREITE_MIN
                or not dxm_wfbild.F_MIN <= f_von < f_bis <= dxm_wfbild.F_MAX
                or not dxm_wfbild.DAUER_MIN <= dauer <= dxm_wfbild.DAUER_MAX):
            self.status("Wasserfall-Bild: Mit diesen Angaben gibt es nichts zu senden.", 8000)
            return False
        if self._frei_sendet or self.sender.laeuft():
            self.status("Es wird schon gesendet.", 5000)
            return False
        if not self._frei_darf(self.my_call or ""):
            return False
        self._benutzer()
        if getattr(self, "cat", None) is not None:
            self.cat.tx_frequenz(0)                 # feste Töne: kein Versatz der Sendefrequenz
        text = "Wasserfall-Bild %s (%d s, %d bis %d Hz)" % (name or "–", dauer, f_von, f_bis)
        self._frei_sendet = ["SSTV", text, None, 0.0]
        self.sender.senden_welle(lambda: (text, dxm_wfbild.welle(grau, float(dauer), float(f_von), float(f_bis), umdrehen, tauschen)))
        return True

    def sstv_senden(self):
        if self.mode != "SSTV":
            return
        if self._frei_sendet or self.sender.laeuft():
            self.status("Es wird schon gesendet.", 5000)
            return
        oben, unten = self._sstv_texte()
        if not self._frei_darf("%s %s" % (oben, unten)):
            return
        art = dxm_sstv.NACH_NAME[self.sstvArt.currentData()]
        bild = feld(sendebild(self._sstv_quelle, art, oben, unten))
        self._benutzer()
        if getattr(self, "cat", None) is not None:
            self.cat.tx_frequenz(0)                 # SSTV hat feste Töne: kein Versatz der Sendefrequenz
        self._frei_sendet = ["SSTV", art.name, None, 0.0]
        name = "SSTV-Bild %s" % art.name
        self.sender.senden_welle(lambda: (name, dxm_sstv.welle(bild, art)))

    def _frei_tx_beginn(self, gesendet):
        s = self._frei_sendet
        if s is None:
            return
        self.frei.stumm(True)
        s[2], s[3] = time.time(), self.sender.dauer
        if s[0] == "HELL" and getattr(self, "_hell_raster", None) is not None:
            self.freiHell.tx_raster(self._hell_raster)          # ein Bild: so, wie es hinausgeht
            self._hell_raster = None
        elif s[0] == "HELL":
            self.freiHell.tx(gesendet)
        elif s[0] != "SSTV":
            self.freiText.neue_zeile()
            self.freiText.dazu("%s Tx  " % time.strftime("%H:%M:%S", time.gmtime(dxm_zeit.jetzt())), "kopf")
            self.freiText.dazu(gesendet.strip() + "\n", "tx")
            self._frei_zuletzt = "tx"
        if s[0] == "CW":
            self.cwFlaeche.gesendet(gesendet)
        from dxmonitor import log
        log("%s Tx: %s" % (s[0], gesendet))

    def _frei_tx_ende(self, abgebrochen):
        self.frei.stumm(False)
        self._frei_sendet = None
        self.freiStand.setText("")
        self.sstvFortschritt.setValue(0)
        self.sstvFortschritt.setFormat("")
        if abgebrochen:
            if self._frei_offen:
                self.freiEingabe.setText(self._frei_offen[0])       # nicht Gesendetes steht wieder im Feld
            self._frei_offen = []
        elif self._frei_offen and self.mode in TEXTARTEN:
            text = self._frei_offen.pop(0)
            QTimer.singleShot(150, lambda: self._frei_weiter(text))

    def _frei_weiter(self, text):
        if self.mode in TEXTARTEN and not self.sender.laeuft() and self._frei_darf(text):
            self._frei_text_raus(text)

    def frei_abbrechen(self):
        self._frei_offen = []

    def _frei_takt(self):
        if not self._frei_an:
            return
        if self.mode == "CW":
            self.cwFlaeche.anzeigen()
        self.freiGuete.setValue(int(self.frei.guete))
        s = self._frei_sendet
        if s and s[2]:
            weg = time.time() - s[2]
            rest = max(0, int(round(s[3] - weg)))
            if s[0] == "SSTV":
                self.sstvFortschritt.setValue(int(1000 * min(1.0, weg / max(1.0, s[3]))))
                self.sstvFortschritt.setFormat("sendet, noch %d s" % rest)
            else:
                self.freiStand.setText("sendet, noch %d s" % rest)
        elif s:
            self.freiStand.setText("")
        elif self.mode == "JTTY":
            self.freiStand.setText("JTTY liest alles zwischen 200 und 2900 Hz mit")
        elif self.mode == "CW":
            f = self.frei.freq or self.RxFreqSpinBox.value()
            if self.frei.wpm:
                self.freiStand.setText("CW auf %d Hz · Gegenstation %d WpM" % (round(f), round(self.frei.wpm)))
            else:
                self.freiStand.setText("%s auf %d Hz" % ("CW", round(f)))
        elif self.mode in SPIELARTEN:
            self.freiStand.setText("%s %s auf %d Hz" % (self.mode, self.spielart(), self.RxFreqSpinBox.value()))
        elif self.mode in TEXTARTEN:
            f = self.frei.freq or self.RxFreqSpinBox.value()
            self.freiStand.setText("%s auf %d Hz" % (self.mode, round(f)))

    # ---------- SSTV ----------
    def _sstv_ordner(self):
        from dxmonitor import APPDATA
        p = os.path.join(APPDATA, "SSTV")
        os.makedirs(p, exist_ok=True)
        return p

    def _sstv_texte(self):
        unten = self.sstvUnten.text().strip() or ("%s  %s" % (self.my_call or "", (self.my_grid or "")[:6] if not self.cb_bereich else "")).strip()
        return self.sstvOben.text().strip(), unten

    def _sstv_vorschau(self, *_):
        m = self.E.m
        m["SSTVOben"], m["SSTVUnten"], m["SSTVArt"] = self.sstvOben.text(), self.sstvUnten.text(), self.sstvArt.currentData()
        if self.mode == "SSTV":
            self.sstvTx.zeigen(sendebild(self._sstv_quelle, dxm_sstv.NACH_NAME[self.sstvArt.currentData()], *self._sstv_texte()))

    def _sstv_waehlen(self):
        pfad, _ = QFileDialog.getOpenFileName(self, dxm_i18n.tr("Bild zum Senden"), str(self.E.m.get("SSTVPfad", "")),
                                              "Bilder (*.png *.jpg *.jpeg *.bmp *.gif *.webp)")
        if not pfad:
            return
        q = QImage(pfad)
        if q.isNull():
            self.status("Das Bild lässt sich nicht lesen: %s" % os.path.basename(pfad), 10000)
            return
        self.E.m["SSTVPfad"] = os.path.dirname(pfad)
        self._sstv_quelle = q
        self._sstv_vorschau()

    def _sstv_uebernehmen(self):
        if self.sstvRx.bild is None:
            self.status("Es ist noch kein Bild da.", 5000)
            return
        self._sstv_quelle = QImage(self.sstvRx.bild)
        self._sstv_vorschau()

    def _sstv_meldung(self, m):
        if m[0] == "beginn":
            self._sstv_art = m[1]
            self.sstvStand.setText("%s wird empfangen%s" % (m[1].name, "" if m[3] else " (Einstieg mitten im Bild)"))
            self.sstvRx.zeigen(qbild(np.zeros((m[1].hoehe, m[1].breite, 3), np.uint8)))
        elif m[0] == "zeilen":
            if self.mode == "SSTV":
                self.sstvRx.zeigen(qbild(m[2]))
                if self._sstv_art is not None:
                    self.sstvStand.setText("%s: Zeile %d von %d" % (self._sstv_art.name, m[1], self._sstv_art.hoehe))
        elif m[0] == "fertig":
            q = qbild(m[2])
            self.sstvRx.zeigen(q)
            self._sstv_art = None
            if not m[3] and not np.any(m[2][min(len(m[2]) - 1, 16)]):
                self.sstvStand.setText("SSTV: wartet auf ein Bild")
                return                              # nach ein paar Zeilen beendet: nichts zum Aufheben
            name = "%s_%s_%dkHz.png" % (time.strftime("%Y-%m-%d_%H%M%S", time.gmtime(dxm_zeit.jetzt())), m[1].name.replace(" ", ""),
                                        int(self.dial) // 1000)
            try:
                q.save(os.path.join(self._sstv_ordner(), name))
            except OSError:
                pass
            self.sstvStand.setText("%s %s – gespeichert" % (m[1].name, "vollständig" if m[3] else "abgebrochen"))
            self._sstv_liste_fuellen()

    def _sstv_liste_fuellen(self):
        self.sstvListe.clear()
        p = self._sstv_ordner()
        try:
            namen = sorted((n for n in os.listdir(p) if n.lower().endswith(".png")), reverse=True)[:30]
        except OSError:
            namen = []
        for n in namen:
            it = QListWidgetItem(QIcon(os.path.join(p, n)), n[11:13] + ":" + n[13:15])
            it.setToolTip(n)
            it.setData(Qt.UserRole, os.path.join(p, n))
            self.sstvListe.addItem(it)

    def _sstv_liste_klick(self, it):
        if self._sstv_art is None:                  # läuft gerade ein Bild ein, bleibt es stehen
            q = QImage(it.data(Qt.UserRole))
            if not q.isNull():
                self.sstvRx.zeigen(q)
                self.sstvStand.setText(it.toolTip())
