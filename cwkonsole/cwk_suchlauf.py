# -*- coding: utf-8 -*-
"""Suchlauf: das Funkgerät läuft den Telegrafie-Bereich des Bandes ab (10 m: 28.000–28.070 kHz), hält auf jeder
CW-Station an und führt eine Liste der gehörten Stationen.

Ablauf: Das Funkgerät wird schrittweise weitergestellt, jeder Schritt so breit wie der Durchlass des Empfängers.
Nach jedem Schritt wird ein halbes Sekündchen gehört (Lauscher): gibt es im Durchlass ein schmales, getastetes
Signal, wird die Station auf den CW-Pitch gestimmt und der Decoder liest mit. Kommt lesbarer Text oder wird dort
mehrmals deutlich getastet, steht der Suchlauf auf dieser Station und sie kommt in die Liste; sonst (Träger,
Störung, Station hat aufgehört) geht es weiter. Weiter geht es auf Tastendruck oder – wählbar – von selbst, sobald das Rufzeichen gelesen ist.

Gesendet wird dabei nie: der Suchlauf kennt nur „abstimmen“. Beginnt der Operator selbst zu senden, bleibt der
Suchlauf stehen, bis „Weiter“ gedrückt wird. Wird am Funkgerät gedreht, endet er.

Die FT8- und FT4-Fenster des Bandplans werden übersprungen. Der Suchlauf liest Rufzeichen selbst mit – im Contest
ist das ein Hilfsmittel wie der Mehrfach-Decoder (Klasse „Unlimited“)."""
import re
import time

import numpy as np
from PyQt5.QtCore import QObject, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QKeySequence
from PyQt5.QtWidgets import (QAbstractItemView, QDialog, QHBoxLayout, QHeaderView, QLabel, QProgressBar, QPushButton,
                             QRadioButton, QShortcut, QTableWidget, QTableWidgetItem, QVBoxLayout)

import cwk_baender
import cwk_seite
import cwk_bandplan
import cwk_mehrfach
from cwk_smeter import s_text

RATE = 12000
N_FFT = 512                # 43 ms je Rahmen, 23,4 Hz je Linie
SCHRITT = 128              # 10,7 ms von Rahmen zu Rahmen

EINSCHWINGEN = 0.40        # s nach dem Umstellen der Frequenz: der Ton vom alten Platz ist noch unterwegs
                           # (die Soundkarte liefert in Stücken von 0,1 s, dazu USB und das Filter des Funkgeräts)
HOEREN = 0.50              # s Hörfenster je Schritt – länger als die Wortpause einer Station ab etwa 17 WPM
SCHWELLE_DB = 12.0         # so weit muss eine Linie über dem Rauschen liegen
MIN_RAHMEN = 6             # … in so vielen Rahmen eines Fensters (ein Punkt bei 20 WPM)
TRAEGER_ANTEIL = 0.97      # ohne Lücke im ganzen Fenster: Träger, keine Tastung
LUECKE = 3.0               # Rahmen, in dem die Linie höchstens so weit über dem Rauschen liegt: Tastpause
LUECKE_TIEF = 30.0         # … oder 15 dB unter dem Pegel des Tons (bei starken Stationen füllen die Flanken die Pause)
KLAR_DB = 15.0             # „deutlich getastet“: im Ton mindestens so kräftig …
KLAR_LUECKE = 0.1          # … und mindestens dieser Anteil Pausen
KLAR_FENSTER = 3           # so viele solche Hörfenster auf dem Pitch: Station, auch wenn der Decoder noch nichts liest
STOSS = 4.0                # Rahmen, in dem der ganze Durchlass so viel lauter ist als sonst: Knack, zählt nicht
STOSS_SPITZE = 30.0        # … es sei denn, eine Linie ragt so weit (15 dB) über die anderen: das ist eine Station
NEBEN_HZ = 95.0            # näher an einem stärkeren Signal: dieselbe Station
NEBEN_WEIT_HZ = 280.0      # … bis hierher, wenn 28 dB schwächer: Tastklicks der starken Station
NEBEN_WEIT_DB = 28.0
RAND = 40.0                # Hz: so viel vom gemessenen Durchlass bleibt an jeder Flanke ungenutzt
UEBERLAPP = 30.0           # Hz: so weit überlappen sich zwei Schritte
ABSTAND = 150.0            # Hz: so weit hinter einer Station geht die Suche weiter
PRUEF_S = 6.0              # s: so lange wird auf einem Signal auf lesbaren Text gewartet
PRUEF_MAX = 10.0           # … höchstens, wenn dort bis zuletzt getastet wird
TAUB_MAL, TAUB_S, TAUB_HZ = 2, 600.0, 60.0   # nach 2 vergeblichen Prüfungen wird eine Frequenz 10 min lang übergangen
NACH_CALL = 2.5            # s: so lange nach dem Rufzeichen steht der Suchlauf noch (Weiter „nach Rufzeichen“)
OHNE_CALL = 20.0           # s: kommt so lange kein Rufzeichen, geht es dann auch weiter
OHNE_ANTWORT = 2.5         # s: so lange darf das Funkgerät für eine neue Frequenz brauchen
OHNE_TON = 3.0             # s: so lange darf ein Hörfenster ausbleiben
DURCHLASS_VORGABE = 200.0  # Hz Breite, solange der Durchlass noch nicht gemessen ist
SPERR_RAND = 200.0         # Hz Abstand zu den FT8/FT4-Fenstern

ZUSTAND_TEXT = {"aus": "aus", "sprung": "läuft", "hoeren": "läuft", "pruefen": "prüft ein Signal",
                "steht": "steht auf einer Station", "halt": "angehalten"}


def khz_text(hz):
    return cwk_bandplan._khz(hz / 1000.0)


# Abgesucht wird der Teil jedes Bandes, der im IARU-Region-1-Bandplan allein der Telegrafie gehört – dort ist der
# CW-Betrieb. Darüber (10 m: ab 28.070 kHz) beginnen die Digitalbetriebsarten. (von kHz, bis kHz)
SUCH_BEREICHE = {
    "160m": (1810.0, 1838.0), "80m": (3500.0, 3570.0), "40m": (7000.0, 7040.0), "30m": (10100.0, 10130.0),
    "20m": (14000.0, 14070.0), "17m": (18068.0, 18095.0), "15m": (21000.0, 21070.0), "12m": (24890.0, 24915.0),
    "10m": (28000.0, 28070.0), "6m": (50000.0, 50100.0), "2m": (144025.0, 144150.0), "70cm": (432000.0, 432100.0),
}


def bereich_fuer(hz):
    """Suchbereich (von Hz, bis Hz, Band) des Bandes, auf dem das Funkgerät steht – oder None."""
    knopf = cwk_baender.band_von(hz) if hz else None
    if not knopf:
        return None
    band = cwk_baender.BAND[knopf][1]
    if band not in SUCH_BEREICHE:
        return None
    a, b = SUCH_BEREICHE[band]
    return int(a * 1000), int(b * 1000), band


def gesperrt_in(a, b):
    """FT8/FT4-Fenster des Bandplans, die in [a, b] Hz liegen: [(von Hz, bis Hz)] mit Sicherheitsabstand."""
    out = []
    for ga, gb, _was in cwk_bandplan.GESPERRT:
        ga, gb = ga * 1000.0 - SPERR_RAND, gb * 1000.0 + SPERR_RAND
        if gb > a and ga < b:
            out.append((ga, gb))
    return sorted(out)


class Lauscher:
    """Wertet ein Hörfenster aus: wie breit ist der Durchlass des Empfängers, und wo darin liegt ein schmales,
    getastetes Signal? Arbeitet nur auf dem Ton (12 kHz, int16 oder float)."""

    def __init__(self):
        self.fenster = np.hanning(N_FFT).astype(np.float32)
        self.f = np.arange(N_FFT // 2 + 1) * (RATE / float(N_FFT))
        self.rausch = None            # geglättetes Rauschspektrum (mittlere Leistung je Linie)
        self.durchlass = None         # (von Hz, bis Hz), gemessen am Rauschen

    def neu(self):
        self.rausch, self.durchlass = None, None

    def _spektren(self, x):
        x = np.asarray(x)
        x = x.astype(np.float32) / 32768.0 if x.dtype == np.int16 else x.astype(np.float32)
        n = (len(x) - N_FFT) // SCHRITT + 1
        if n < 8:
            return None
        idx = np.arange(N_FFT)[None, :] + SCHRITT * np.arange(n)[:, None]
        s = np.fft.rfft(x[idx] * self.fenster[None, :], axis=1)
        return (s.real ** 2 + s.imag ** 2).astype(np.float64) + 1e-20

    @staticmethod
    def _median_glatt(v, breite):
        h = breite // 2
        r = np.pad(v, h, mode="edge")
        return np.median(np.stack([r[i:i + len(v)] for i in range(breite)]), axis=0)

    def _durchlass_messen(self):
        """Wo das Rauschen höchstens 10 dB unter seinem üblichen Wert im offenen Teil liegt, ist der Empfänger
        offen. Der übliche Wert ist der mittlere der lauten Linien – eine einzelne Station hebt ihn nicht."""
        db = 10 * np.log10(self.rausch)
        lo, hi = int(np.searchsorted(self.f, 100.0)), int(np.searchsorted(self.f, 3000.0))
        teil = np.convolve(db, np.ones(3) / 3.0, mode="same")[lo:hi]
        grenze = float(np.median(teil[teil >= np.max(teil) - 25.0])) - 10.0
        offen = teil >= grenze
        a = b = beste = -1
        i = 0
        while i < len(offen):                      # das längste zusammenhängende Stück
            if offen[i]:
                j = i
                while j + 1 < len(offen) and offen[j + 1]:
                    j += 1
                if j - i > beste:
                    a, b, beste = i, j, j - i
                i = j + 1
            else:
                i += 1
        if a < 0:
            return None
        von, bis = float(self.f[lo + a]), float(self.f[lo + b])
        von, bis = max(von, 150.0), min(bis, 2400.0)
        return (von, bis) if bis - von >= 50.0 else None

    def auswerten(self, x):
        """Rückgabe: {"durchlass": (von, bis) oder None, "signale": [{"f", "db", "anteil", "traeger"}]} – oder
        None, wenn das Stück zu kurz ist oder kein Ton anliegt."""
        p = self._spektren(x)
        if p is None:
            return None
        if float(np.max(p)) < 1e-15:                       # digitale Stille: kein Empfang
            return None
        # mittlere Rauschleistung je Linie aus dem untersten Zehntel der Rahmen (dort liegt auch bei einer starken
        # Station gerade eine Tastpause), über die Nachbarlinien geglättet
        r = self._median_glatt(np.percentile(p, 10, axis=0) / 0.1054, 9)
        self.rausch = r if self.rausch is None else 0.7 * self.rausch + 0.3 * r
        d = self._durchlass_messen()
        if d is not None:
            self.durchlass = d
        if self.durchlass is None:
            return {"durchlass": None, "signale": []}
        a, b = int(np.searchsorted(self.f, self.durchlass[0])), int(np.searchsorted(self.f, self.durchlass[1])) + 1
        a, b = max(a - 2, 1), min(b + 2, len(self.f) - 1)
        rel = p[:, a:b] / np.maximum(self.rausch[a:b], r[a:b])[None, :]
        # Knackser heben den ganzen Durchlass gleichmäßig an – die zählen nicht. Eine starke Station hebt mit ihren
        # Flanken zwar auch viele Linien, ragt aber selbst weit heraus.
        mitte = np.median(rel, axis=1)
        gut = (mitte < STOSS) | (np.max(rel, axis=1) > mitte * STOSS_SPITZE)
        n_gut = int(np.sum(gut))
        if n_gut < 8:
            return {"durchlass": self.durchlass, "signale": []}
        rel = rel[gut]
        ueber = rel > 10 ** (SCHWELLE_DB / 10.0)
        breit = ueber.copy()
        breit[:, 1:] |= ueber[:, :-1]
        breit[:, :-1] |= ueber[:, 1:]
        zahl = breit.sum(axis=0)
        energie = (rel * ueber).sum(axis=0)
        eg = np.convolve(energie, np.ones(3), mode="same")
        signale = []
        for k in range(len(eg)):
            if zahl[k] < MIN_RAHMEN or eg[k] <= 0:
                continue
            if (k > 0 and eg[k - 1] > eg[k]) or (k + 1 < len(eg) and eg[k + 1] >= eg[k]):
                continue
            i0, i1 = max(0, k - 2), min(len(eg), k + 3)
            w = energie[i0:i1]
            f = float(np.sum(self.f[a + i0:a + i1] * w) / np.sum(w))
            nah = rel[:, max(0, k - 1):k + 2].max(axis=1)
            an = nah > 10 ** (SCHWELLE_DB / 10.0)
            staerke = float(np.mean(rel[:, k][an])) if an.any() else 0.0
            signale.append({"f": f, "db": 10 * np.log10(max(staerke, 1e-9)), "anteil": float(np.mean(an)),
                            "luecke": float(np.mean(nah < max(LUECKE, staerke / LUECKE_TIEF))), "e": float(eg[k])})
        signale.sort(key=lambda s: -s["e"])
        bleibt = []
        for s in signale:
            weg = False
            for st in bleibt:
                df = abs(s["f"] - st["f"])
                if df < NEBEN_HZ or (df < NEBEN_WEIT_HZ and s["db"] < st["db"] - NEBEN_WEIT_DB):
                    weg = True
                    break
            if not weg:
                bleibt.append(s)
        for s in bleibt:
            s["traeger"] = s["anteil"] >= TRAEGER_ANTEIL
            # deutlich getastet: kräftig, wenn der Ton da ist, und dazwischen echte Pausen (ein schwacher Träger,
            # der um die Schwelle flackert, hat beides nicht)
            s["klar"] = (not s["traeger"]) and s["db"] >= KLAR_DB and s["luecke"] >= KLAR_LUECKE
            del s["e"]
        bleibt.sort(key=lambda s: s["f"])
        return {"durchlass": self.durchlass, "signale": bleibt}


def lesbar(text):
    """Hat der Decoder etwas Lesbares geliefert? Ein Wort mit drei Zeichen oder zwei Wörter mit je zwei –
    einzelne Buchstaben („E T E“) liest er auch aus Rauschen."""
    w = ["".join(c for c in x if c.isalnum()) for x in (text or "").split()]
    return any(len(x) >= 3 for x in w) or sum(1 for x in w if len(x) >= 2) >= 2


class Suchlauf(QObject):
    abstimmen = pyqtSignal(int)          # Wunsch: Funkgerät auf diese Frequenz (Hz)
    station = pyqtSignal(int)            # das Funkgerät steht jetzt auf einem Signal (Hz): Decoder auf den CW-Pitch
    stand = pyqtSignal(dict)             # für die Anzeige
    liste_neu = pyqtSignal()
    meldung = pyqtSignal(str)
    beendet = pyqtSignal(str)            # Grund (kann leer sein)

    def __init__(self, mein="", uhr=time.monotonic, parent=None):
        super().__init__(parent)
        self.uhr = uhr
        self.mein = (mein or "").upper()
        self.lauscher = Lauscher()
        self.zustand = "aus"
        self.weiter_art = "taste"        # "taste": steht bis „Weiter“; "call": weiter, sobald das Rufzeichen gelesen ist
        self.liste = []                  # [{"hz", "call", "zeit", "s", "n"}]
        self.bereich = None              # (von Hz, bis Hz)
        self.band = ""
        self.art, self.pitch = "CW", 600.0
        self.p = self.p0 = 0.0           # bis hierher ist das Band abgesucht / hier hat der Durchlauf begonnen
        self.runde = False               # über das obere Ende hinaus wieder unten angefangen
        self.fenster = (0.0, 0.0)        # Stück des Bandes, das gerade gehört wird
        self.soll = None                 # zuletzt gewünschte Frequenz
        self.soll_alt = []               # [(Zeit, Hz)] – späte Bestätigungen früherer Wünsche
        self.bestaetigt = False
        self.t_sprung = self.t_ruhe = self.t_fenster = 0.0
        self.puffer, self.puffer_n = [], 0
        self.kandidat = None             # Frequenz des Signals, das geprüft wird
        self.eintrag = None              # Listeneintrag der Station, auf der der Suchlauf steht
        self.text = ""
        self.t_pruef = self.t_steht = self.t_call = 0.0
        self.t_signal = None
        self.klar_n = 0                  # Prüfung: so viele Hörfenster mit deutlicher Tastung auf dem Pitch
        self.besucht = []                # in diesem Durchlauf schon behandelte Frequenzen
        self.taub = []                   # [Hz, wie oft, wann zuletzt]: dort war ein Signal, aber nie eine Station
        self.fremd = False               # angehalten auf einer Frequenz, die nicht aus dem Durchlauf stammt (Klick)
        self.wiederholt = None           # Stelle, die wegen geänderter Durchlassbreite schon einmal neu gehört wurde
        self.t_stand = 0.0

    # ----- Rechnen zwischen Ton und Frequenz -----
    def _hf(self, ton, dial=None):
        """Frequenz einer Station, die bei dieser Abstimmung mit diesem Ton zu hören ist."""
        dial = self.soll if dial is None else dial
        d = ton - self.pitch
        return dial + cwk_seite.faktor(self.art) * d

    def _nutzbar(self):
        d = self.lauscher.durchlass
        if d is None:
            return self.pitch - DURCHLASS_VORGABE / 2, self.pitch + DURCHLASS_VORGABE / 2
        a, b = d[0] + RAND, d[1] - RAND
        if b - a < 80.0:
            m = (d[0] + d[1]) / 2.0
            a, b = m - 40.0, m + 40.0
        return a, b

    def schrittweite(self):
        a, b = self._nutzbar()
        return max(50.0, (b - a) - UEBERLAPP)

    def dauer_s(self):
        """Geschätzte Dauer eines ganzen Durchlaufs ohne Halt."""
        if not self.bereich:
            return None
        return (self.bereich[1] - self.bereich[0]) / self.schrittweite() * (EINSCHWINGEN + HOEREN + 0.08)

    def anteil(self):
        if not self.bereich or self.zustand == "aus":
            return 0.0
        a, b = self.bereich
        weg = (self.p - self.p0) if not self.runde else (b - self.p0) + (self.p - a)
        return max(0.0, min(1.0, weg / float(b - a)))

    # ----- Bedienung -----
    @property
    def aktiv(self):
        return self.zustand != "aus"

    def start(self, hz, art, pitch, bereich=None):
        """Suchlauf beginnen, von der jetzigen Frequenz aufwärts. Rückgabe: Fehlertext oder ""."""
        if self.aktiv:
            return ""
        if not hz:
            return "Suchlauf: kein Funkgerät verbunden."
        if art not in ("CW", "CW-R"):
            return "Suchlauf: das Funkgerät steht nicht auf CW."
        b = bereich_fuer(hz)
        if bereich is not None:
            self.bereich, self.band = (int(bereich[0]), int(bereich[1])), (b[2] if b else "")
        elif b is None:
            return "Suchlauf: für dieses Band ist kein CW-Bereich hinterlegt."
        else:
            self.bereich, self.band = (b[0], b[1]), b[2]
        self.art, self.pitch = art, float(pitch or 600)
        von, bis = self.bereich
        self.p0 = float(hz) + ABSTAND if von <= hz < bis - 500 else float(von)
        self.p = self.p0
        self.runde = False
        self.besucht = []
        self.kandidat, self.eintrag, self.fremd, self.wiederholt = None, None, False, None
        self.soll, self.soll_alt, self.bestaetigt = int(hz), [], True
        self.lauscher.neu()
        self.zustand = "sprung"
        self._naechstes_fenster()
        return ""

    def stop(self, grund=""):
        if not self.aktiv:
            return
        self.zustand = "aus"
        self.kandidat, self.eintrag = None, None
        self.puffer, self.puffer_n = [], 0
        self.beendet.emit(grund or "")
        self._stand_melden()

    def weiter(self):
        """Von der Station (oder dem Halt) aus weitersuchen."""
        if self.zustand not in ("steht", "halt", "pruefen"):
            return
        f = self.eintrag["hz"] if self.eintrag is not None else self.kandidat
        if f is not None and not self.fremd:
            self.besucht.append(float(f))
            self.p = max(self.p, float(f) + ABSTAND) if self._vor(f) else self.p
        self.kandidat, self.eintrag, self.fremd = None, None, False
        self._naechstes_fenster()

    def _vor(self, f):
        """Liegt f im Stück, das gerade abgesucht wird (nicht hinter dem Zeiger aus einer früheren Runde)?"""
        return self.fenster[0] - 50.0 <= f <= self.fenster[1] + ABSTAND

    def springen(self, hz):
        """Klick auf einen Listeneintrag: dorthin abstimmen. Läuft der Suchlauf, bleibt er dort stehen."""
        hz = int(hz)
        if self.aktiv:
            self.zustand = "halt"
            self.fremd = True
            self.kandidat = None
            self.eintrag = self._eintrag_bei(hz)
            self.text = ""
            self._stimme(hz)
            self._stand_melden()
        else:
            self.abstimmen.emit(hz)
        self.station.emit(hz)

    def weiter_art_setzen(self, art):
        self.weiter_art = "call" if art == "call" else "taste"
        if self.zustand == "steht":
            self.t_steht = self.uhr()
            self.t_call = self.uhr()

    def liste_leeren(self):
        self.liste = []
        self.eintrag = None
        self.liste_neu.emit()

    # ----- Ablauf -----
    def _stimme(self, hz):
        hz = int(round(hz))
        jetzt = self.uhr()
        if self.soll is not None:
            self.soll_alt.append((jetzt, self.soll))
        self.soll_alt = [(t, f) for t, f in self.soll_alt if jetzt - t < 2.0]
        gleich = hz == self.soll and self.bestaetigt
        self.soll = hz
        self.t_sprung = jetzt
        self.puffer, self.puffer_n = [], 0
        if gleich:                                # das Funkgerät steht schon dort: es kommt keine neue Meldung
            self.t_ruhe = jetzt
            return True
        self.bestaetigt = False
        self.abstimmen.emit(hz)
        return False

    def _naechstes_fenster(self):
        von, bis = self.bereich
        for _ in range(8):
            for ga, gb in gesperrt_in(von, bis):
                if ga <= self.p < gb:
                    self.p = gb
            if self.p >= bis - 100.0:
                if self.runde:
                    return self._fertig()
                self.p, self.runde = float(von), True
                continue
            break
        if self.runde and self.p >= self.p0 - 1.0:
            return self._fertig()
        a, b = self._nutzbar()
        dial = self.p - (a - self.pitch) if cwk_seite.faktor(self.art) > 0 else self.p + (b - self.pitch)
        dial = int(round(dial / 10.0) * 10)
        self.zustand = "sprung"
        self._stimme(dial)
        self.fenster = (self.p, min(self.p + (b - a), float(bis)))

    def _fertig(self):
        n = len(self.liste)
        self.stop("Suchlauf: Durchlauf fertig – %d Station%s in der Liste." % (n, "" if n == 1 else "en"))

    def frequenz(self, hz, art=""):
        """Meldung des Funkgeräts: es steht auf hz."""
        if not self.aktiv or not hz:
            return
        if art and art not in ("CW", "CW-R"):
            return self.stop("Suchlauf beendet: das Funkgerät steht nicht mehr auf CW.")
        jetzt = self.uhr()
        if int(hz) == self.soll:
            if not self.bestaetigt:
                self.bestaetigt = True
                self.t_ruhe = jetzt + EINSCHWINGEN
                self.puffer, self.puffer_n = [], 0
                if self.zustand == "pruefen":
                    self.station.emit(int(hz))
            return
        if any(int(hz) == f for t, f in self.soll_alt if jetzt - t < 2.0):
            return                                  # späte Meldung eines früheren Schritts
        # am Funkgerät gedreht (oder Bandwechsel)
        if self.zustand in ("steht", "halt"):
            if self.eintrag is not None and abs(hz - self.eintrag["hz"]) <= 300:
                self.eintrag["hz"] = int(hz)        # nachgestimmt: der Eintrag geht mit
                self.liste_neu.emit()
            else:
                self.eintrag = None
            self.zustand = "halt"
            self.soll, self.bestaetigt = int(hz), True
            self._stand_melden()
            return
        self.stop("Suchlauf beendet: am Funkgerät wurde gedreht.")

    def sendet(self, an):
        """Der Operator sendet: der Suchlauf bleibt stehen, bis „Weiter“ gedrückt wird."""
        if not an or self.zustand in ("aus", "halt"):
            return
        if self.zustand != "steht":
            self.eintrag = None
            if self.zustand != "pruefen":
                self.kandidat = None
        self.zustand = "halt"
        self.meldung.emit("Suchlauf angehalten, weil gesendet wird – WEITER (Alt+W) läuft weiter.")
        self._stand_melden()

    def ton(self, x):
        """Empfangston (12 kHz). Gesammelt wird nur, wenn gerade gehört wird."""
        if self.zustand not in ("hoeren", "pruefen") or not self.bestaetigt:
            return
        if self.uhr() < self.t_ruhe:
            return
        self.puffer.append(np.asarray(x))
        self.puffer_n += len(x)
        if self.puffer_n < int(HOEREN * RATE):
            return
        stueck = np.concatenate(self.puffer)
        self.puffer, self.puffer_n = [], 0
        e = self.lauscher.auswerten(stueck)
        if e is None:
            return
        self.t_fenster = self.uhr()
        if self.zustand == "hoeren":
            self._gehoert(e)
        else:
            da = [s for s in e["signale"] if abs(s["f"] - self.pitch) <= 80.0]
            if da:
                self.t_signal = self.uhr()
            if any(s["klar"] for s in da):
                # Der Decoder braucht bei manchen Stationen lange, bis er liest. Ist auf dem Pitch mehrmals deutlich
                # getastet worden, ist das eine Station – auch ohne Text.
                self.klar_n += 1
                if self.klar_n >= KLAR_FENSTER:
                    self._bestaetigt()

    def _gehoert(self, e):
        von, bis = self.bereich
        a, b = self._nutzbar()
        if (abs((b - a) - (self.fenster[1] - self.fenster[0])) > 60.0 and self.fenster[1] < bis - 1.0
                and self.wiederholt != self.p):
            # Der Durchlass ist jetzt gemessen (oder am Funkgerät geändert): dieses Stück mit der richtigen Breite
            # hören – aber nur einmal je Stelle, sonst käme der Suchlauf bei unruhigem Rauschen nicht vom Fleck.
            self.wiederholt = self.p
            return self._naechstes_fenster()
        sperre = gesperrt_in(von, bis)
        kand = []
        for s in e["signale"]:
            if s["traeger"] or not (a - 10.0 <= s["f"] <= b + 10.0):
                continue
            hf = self._hf(s["f"])
            if not (self.fenster[0] - 20.0 <= hf <= self.fenster[1] + 20.0) or not (von <= hf <= bis):
                continue
            if any(ga <= hf <= gb for ga, gb in sperre):
                continue
            if any(abs(hf - f) < ABSTAND for f in self.besucht):
                continue
            if any(abs(hf - t[0]) < TAUB_HZ and t[1] >= TAUB_MAL and self.uhr() - t[2] < TAUB_S for t in self.taub):
                continue                            # schwacher Träger o. Ä.: dort wurde schon zweimal vergeblich geprüft
            kand.append((hf, s))
        if not kand:
            self.p = self.fenster[1] - (UEBERLAPP if self.fenster[1] < bis - 1.0 else 0.0)
            return self._naechstes_fenster()
        hf, s = min(kand, key=lambda k: k[0])
        self.kandidat = float(int(round(hf / 10.0) * 10))
        self.eintrag = None
        self.text = ""
        self.t_signal = None
        self.klar_n = 0
        self.zustand = "pruefen"
        self.t_pruef = self.uhr()
        if self._stimme(self.kandidat):
            self.station.emit(int(self.kandidat))
        self._stand_melden()

    def text_neu(self, t):
        """Text des Haupt-Decoders (so, wie er im Empfang erscheint)."""
        if self.zustand not in ("pruefen", "steht", "halt") or not t:
            return
        if self.zustand == "pruefen" and (not self.bestaetigt or self.uhr() < self.t_ruhe):
            return
        self.text = (self.text + t)[-600:]
        if self.zustand == "pruefen":
            if lesbar(self.text):
                self._bestaetigt()
            return
        if self.eintrag is None:
            return
        # In die Liste kommt ein Rufzeichen erst, wenn es zweimal gleich gelesen wurde – ein einzelner Lesefehler
        # („G3RXS“ statt „G3RXF“) stünde sonst für immer dort.
        call, _punkte = cwk_mehrfach.rufzeichen_von(self.text, self.mein)
        if call and re.findall(r"[A-Z0-9/]+", self.text.upper()).count(call) < 2:
            call = None
        if call and call != self.eintrag.get("call"):
            self.liste = [x for x in self.liste if x is self.eintrag or x.get("call") != call]
            self.eintrag["call"] = call
            self.eintrag["zeit"] = time.time()
            self.t_call = self.uhr()
            self.liste_neu.emit()
            self._stand_melden()

    def smeter(self, db):
        if db is None or self.zustand not in ("steht", "halt") or self.eintrag is None:
            return
        if self.eintrag.get("s") is None or db > self.eintrag["s"]:
            self.eintrag["s"] = float(db)

    def _eintrag_bei(self, hz):
        for x in self.liste:
            if abs(x["hz"] - hz) < ABSTAND:
                return x
        return None

    def _bestaetigt(self):
        hz = int(self.kandidat)
        e = self._eintrag_bei(hz)
        if e is None:
            e = {"hz": hz, "call": "", "zeit": time.time(), "s": None, "n": 0}
            self.liste.append(e)
            self.liste.sort(key=lambda x: x["hz"])
        e["hz"], e["zeit"], e["n"] = hz, time.time(), e.get("n", 0) + 1
        self.eintrag = e
        self.zustand = "steht"
        self.t_steht = self.t_call = self.uhr()
        self.liste_neu.emit()
        self.meldung.emit("Suchlauf steht auf %s – WEITER (Alt+W) läuft weiter." % khz_text(hz))
        self._stand_melden()
        self.text_neu(" ")                          # steht das Rufzeichen schon im gelesenen Text?

    def _verworfen(self):
        f = self.kandidat
        jetzt = self.uhr()
        self.taub = [t for t in self.taub if jetzt - t[2] < TAUB_S]
        for t in self.taub:
            if abs(t[0] - f) < TAUB_HZ:
                t[1], t[2] = t[1] + 1, jetzt
                break
        else:
            self.taub.append([float(f), 1, jetzt])
        self.besucht.append(float(f))
        if self._vor(f):
            self.p = max(self.p, float(f) + ABSTAND)
        self.kandidat = None
        self._naechstes_fenster()

    def tick(self):
        """Etwa 20-mal je Sekunde: Fristen und der Übergang vom Umstellen zum Hören."""
        if not self.aktiv:
            return
        jetzt = self.uhr()
        z = self.zustand
        if z in ("sprung", "pruefen") and not self.bestaetigt:
            if jetzt - self.t_sprung > OHNE_ANTWORT:
                return self.stop("Suchlauf beendet: das Funkgerät hat die Frequenz nicht übernommen.")
        elif z == "sprung":
            if jetzt >= self.t_ruhe:
                self.zustand = "hoeren"
                self.t_fenster = jetzt
                self.puffer, self.puffer_n = [], 0
        elif z == "hoeren":
            if jetzt - self.t_fenster > OHNE_TON:
                return self.stop("Suchlauf beendet: es kommt kein Ton vom Empfänger.")
        elif z == "pruefen":
            dauer = jetzt - self.t_pruef
            noch = self.t_signal is not None and jetzt - self.t_signal < 2.0
            if dauer > PRUEF_MAX or (dauer > PRUEF_S and not noch):
                self._verworfen()
        elif z == "steht" and self.weiter_art == "call":
            if self.eintrag is not None and self.eintrag.get("call"):
                if jetzt - self.t_call >= NACH_CALL:
                    self.weiter()
            elif jetzt - self.t_steht >= OHNE_CALL:
                self.weiter()
        if jetzt - self.t_stand >= 0.3:
            self._stand_melden()

    def _stand_melden(self):
        self.t_stand = self.uhr()
        d = self.lauscher.durchlass
        e = self.eintrag
        self.stand.emit({"zustand": self.zustand, "hz": self.soll, "anteil": self.anteil(), "bereich": self.bereich,
                         "band": self.band, "durchlass": (d[1] - d[0]) if d else None, "dauer": self.dauer_s(),
                         "call": e.get("call", "") if e else "", "eintrag_hz": e["hz"] if e else None,
                         "kandidat": self.kandidat, "weiter": self.weiter_art, "stationen": len(self.liste)})


class SuchlaufFenster(QDialog):
    """Liste der gefundenen Stationen und die Bedienung des Suchlaufs."""
    start_wunsch = pyqtSignal(bool)
    weiter_wunsch = pyqtSignal()
    art_wunsch = pyqtSignal(str)
    SPALTEN = ["Frequenz", "Rufzeichen", "Land", "Signal", "Gehört (UTC)", "Im Log"]

    def __init__(self, suchlauf, parent=None, land_von=None, im_log=None):
        super().__init__(parent)
        self.s = suchlauf
        self.land_von = land_von or (lambda call: "")
        self.im_log = im_log or (lambda call: False)
        self._log_merk = {}
        self.setWindowTitle("Suchlauf – CW-Konsole")
        self.setModal(False)
        # Das Fenster nimmt dem Hauptfenster die Tastatur nicht weg: F1–F12 und Alt+W sollen dort weiter gelten.
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        QShortcut(QKeySequence("Alt+W"), self, activated=self.weiter_wunsch.emit)
        self.resize(640, 520)
        v = QVBoxLayout(self)
        r = QHBoxLayout()
        self.k_start = QPushButton("SUCHLAUF STARTEN")
        self.k_start.setToolTip("Den CW-Bereich des Bandes von der jetzigen Frequenz aufwärts absuchen.\n"
                                "Der Suchlauf sendet nie.")
        self.k_start.clicked.connect(lambda: (self.start_wunsch.emit(not self.s.aktiv), self._zurueck()))
        self.k_weiter = QPushButton("WEITER ▶")
        self.k_weiter.setToolTip("Von dieser Station aus weitersuchen (Alt+W)")
        self.k_weiter.clicked.connect(lambda: (self.weiter_wunsch.emit(), self._zurueck()))
        self.k_weiter.setEnabled(False)
        r.addWidget(self.k_start)
        r.addWidget(self.k_weiter)
        r.addSpacing(16)
        r.addWidget(QLabel("Weiter:"))
        self.w_taste = QRadioButton("auf Tastendruck")
        self.w_taste.setToolTip("Der Suchlauf bleibt auf jeder Station stehen, bis WEITER gedrückt wird.")
        self.w_call = QRadioButton("nach Rufzeichen")
        self.w_call.setToolTip("Sobald das Rufzeichen gelesen ist, läuft der Suchlauf nach %s s von selbst weiter –\n"
                               "ohne Rufzeichen nach %d s. Wer sendet, hält ihn an." % (
                                   ("%.1f" % NACH_CALL).replace(".", ","), int(OHNE_CALL)))
        (self.w_call if self.s.weiter_art == "call" else self.w_taste).setChecked(True)
        self.w_taste.toggled.connect(lambda an: self.art_wunsch.emit("taste") if an else None)
        self.w_call.toggled.connect(lambda an: self.art_wunsch.emit("call") if an else None)
        r.addWidget(self.w_taste)
        r.addWidget(self.w_call)
        r.addStretch(1)
        v.addLayout(r)
        self.status = QLabel("Suchlauf aus.")
        self.status.setWordWrap(True)
        self.status.setStyleSheet("font-weight: bold;")
        v.addWidget(self.status)
        self.balken = QProgressBar()
        self.balken.setRange(0, 1000)
        self.balken.setTextVisible(False)
        self.balken.setFixedHeight(8)
        v.addWidget(self.balken)
        self.tabelle = QTableWidget(0, len(self.SPALTEN))
        self.tabelle.setHorizontalHeaderLabels(self.SPALTEN)
        self.tabelle.verticalHeader().setVisible(False)
        self.tabelle.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tabelle.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tabelle.setSelectionMode(QAbstractItemView.SingleSelection)
        self.tabelle.setAlternatingRowColors(True)
        kopf = self.tabelle.horizontalHeader()
        kopf.setSectionResizeMode(QHeaderView.ResizeToContents)
        kopf.setSectionResizeMode(2, QHeaderView.Stretch)
        self.tabelle.setToolTip("Klick auf eine Zeile: das Funkgerät geht auf diese Station.")
        self.tabelle.cellClicked.connect(self._klick)
        v.addWidget(self.tabelle, 1)
        u = QHBoxLayout()
        self.hinweis = QLabel("Der Suchlauf sendet nie – anrufen musst du selbst. Weil er Rufzeichen mitliest, gilt im "
                              "Contest die Klasse „Unlimited“. Ein breites Filter am Funkgerät (FIL1) macht ihn schneller.")
        self.hinweis.setWordWrap(True)
        u.addWidget(self.hinweis, 1)
        self.k_leeren = QPushButton("Liste leeren")
        self.k_leeren.clicked.connect(self.s.liste_leeren)
        u.addWidget(self.k_leeren, 0, Qt.AlignBottom)
        v.addLayout(u)
        self.s.stand.connect(self.stand_zeigen)
        self.s.liste_neu.connect(self.liste_zeigen)
        self.s.beendet.connect(self._beendet)
        self.liste_zeigen()

    def _zurueck(self):
        """Nach einem Klick in diesem Fenster gehört die Tastatur wieder dem Hauptfenster (F-Tasten, Alt+W)."""
        p = self.parent()
        if p is not None:
            p.activateWindow()

    def _klick(self, zeile, _spalte):
        it = self.tabelle.item(zeile, 0)
        if it is not None:
            self.s.springen(int(it.data(Qt.UserRole)))
        self._zurueck()

    def _beendet(self, grund):
        self.status.setText(grund or "Suchlauf aus.")
        self.k_start.setText("SUCHLAUF STARTEN")
        self.k_weiter.setEnabled(False)
        self.balken.setValue(0)
        self._log_merk = {}

    def stand_zeigen(self, d):
        z = d["zustand"]
        if z == "aus":
            return
        self.k_start.setText("SUCHLAUF STOPPEN")
        self.k_weiter.setEnabled(z in ("steht", "halt", "pruefen"))
        self.balken.setValue(int(round(1000 * d["anteil"])))
        wo = khz_text(d["hz"]) if d.get("hz") else "–"
        if z in ("sprung", "hoeren"):
            t = "Läuft: %s" % wo
            if d.get("durchlass"):
                t += " · Durchlass %d Hz" % int(round(d["durchlass"] / 10.0) * 10)
                if d.get("dauer"):
                    t += " · ein Durchlauf dauert etwa %d min (ohne Halt)" % max(1, int(round(d["dauer"] / 60.0)))
        elif z == "pruefen":
            t = "Signal auf %s – lese mit …" % wo
        elif z == "steht":
            t = "Steht auf %s%s" % (wo, (" – %s" % d["call"]) if d.get("call") else " – Rufzeichen noch nicht gelesen")
            t += " · WEITER (Alt+W)" if d.get("weiter") == "taste" else " · läuft gleich weiter"
        else:
            t = "Angehalten auf %s%s · WEITER (Alt+W) läuft weiter" % (wo, (" – %s" % d["call"]) if d.get("call") else "")
        self.status.setText(t)

    def liste_zeigen(self):
        tb = self.tabelle
        liste = sorted(self.s.liste, key=lambda x: x["hz"])
        tb.setRowCount(len(liste))
        for i, e in enumerate(liste):
            call = e.get("call") or ""
            if call and call not in self._log_merk:
                try:
                    self._log_merk[call] = bool(self.im_log(call))
                except Exception:
                    self._log_merk[call] = False
            im_log = self._log_merk.get(call, False)
            try:
                land = self.land_von(call) if call else ""
            except Exception:
                land = ""
            werte = [khz_text(e["hz"]), call or "?", land or "", s_text(e.get("s")) if e.get("s") is not None else "–",
                     time.strftime("%H:%M", time.gmtime(e.get("zeit", 0))), "✓" if im_log else ""]
            for j, w in enumerate(werte):
                it = QTableWidgetItem(w)
                if j == 0:
                    it.setData(Qt.UserRole, int(e["hz"]))
                if j in (0, 3, 4, 5):
                    it.setTextAlignment(Qt.AlignCenter)
                if im_log:
                    it.setForeground(QColor("#8a94a0"))
                tb.setItem(i, j, it)
            if e is self.s.eintrag:
                tb.selectRow(i)

    def log_neu(self):
        """Nach einem neuen Logeintrag: Spalte „Im Log“ neu bestimmen."""
        self._log_merk = {}
        self.liste_zeigen()
