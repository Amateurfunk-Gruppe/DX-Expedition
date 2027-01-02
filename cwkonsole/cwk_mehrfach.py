# -*- coding: utf-8 -*-
"""Mehrfach-Decoder: liest alle CW-Signale im Durchlass gleichzeitig.

Ablauf je 0,1 s Ton:
- Ein gemeinsames Spektrum (4096 Werte, Hann) – daraus die Spuren: Frequenzen, an denen in den letzten 4 s
  deutlich etwas über dem Rauschen lag. Eine Spur gilt erst, wenn sie in 3 von 5 Prüfungen da war.
- Jede Spur bekommt einen eigenen Decoder (fester Pitch, Feinnachführung ±6 Hz, Tempo je Station). Er wertet beim
  Anlegen die letzten 2 s gleich mit aus, damit der Anfang nicht fehlt.
- Sicherungen:
  * Spuren, die nur Seitenbänder oder Tastklicks einer stärkeren Station daneben sind (gleicher Pegelverlauf),
    zählen nicht.
  * Liegt eine stärkere Station weniger als 30 Hz daneben, ist die Spur „überlagert“: ihr Decoder liest dann
    meist den Text der starken Station – der wird nicht gezeigt.
  * Text erscheint erst, wenn der Decoder das Signal gefasst hat (Tempo gelernt, SNR ≥ 8 dB). Schwache Spuren
    knapp über dem Rauschen bekommen gar keinen Decoder.
- Liegen zwei Spuren im Filter des Haupt-Decoders (±40 Hz um seinen Pitch), wird das gemeldet.

Ohne Qt – im Empfangs-Thread aufgerufen; die Oberfläche holt sich zustand() und die Mitschriften."""
import math
import re
import time

import numpy as np

import cwk_decoder as D

RATE = D.RATE
NFFT = D.NFFT
HZ = RATE / float(NFFT)

SCHWELLE_DB = 10.0          # Spur: so weit über dem Rauschen (90-%-Wert der letzten 4 s je Bin gegen den
                            # typischen 90-%-Wert im Durchlass – so stört die Regelung (AGC) des Funkgeräts nicht)
FENSTER = 40                # Spektren (je 0,1 s) für den Spur-Pegel
NAH_FILTER = 40.0           # Hz: so weit um den Pitch des Haupt-Decoders liegt eine Spur „im Filter“
NAH_UEBERLAGERT = 30.0      # Hz: stärkere Station näher als das → Spur überlagert
SEITENBAND = 220.0          # Hz: darin werden schwächere Spuren mit gleichem Pegelverlauf verworfen
UNTER_BALKEN = 25.0         # Hz: diese Spur liest schon der Haupt-Decoder


WOERTER = {"CQ", "DE", "TEST", "TU", "TNX", "TKS", "5NN", "599", "579", "589", "559", "RST", "UR", "NAME", "OP", "QTH",
           "FB", "73", "GM", "GA", "GE", "GN", "ES", "HR", "PSE", "KN", "BK", "AGN", "QRZ", "NR", "DR", "OM", "YL", "HW",
           "CPY", "RIG", "ANT", "WX", "PWR", "W", "TEMP", "GL", "CUAGN", "CUL", "SRI", "QSL", "QRL", "QRS", "QRQ", "QSB",
           "QRM", "QRN", "QSY", "UP", "<AR>", "<SK>", "<KN>", "<BK>", "<BT>", "ALL", "MY",
           "THE", "AND", "FOR", "MNI", "VY", "GD", "DX", "QRP", "QRO", "FER", "CALL", "TIME"}


def lesbar(text):
    """Ist das Text oder Rauschen? Rauschen liefert fast nur einzelne kurze Zeichen (E, T, I …) und kaum Wörter,
    die es im Funkverkehr gibt. Rückgabe: Anteil erkannter Wörter (0…1) der letzten 12 Wörter."""
    w = re.findall(r"\S+", (text or "").upper())[-12:]
    if len(w) < 2:
        return 0.0
    gut = 0
    for x in w:
        if x in WOERTER or (x.isdigit() and len(x) >= 2) or (len(x) >= 4 and D._ist_call(x)):
            gut += 1
    return gut / float(len(w)) if gut >= 2 else 0.0


SCHROTT_AUSNAHMEN = {"ES", "HI", "SS", "IS", "IT", "TT"}


def ist_schrott(wort):
    """Ein Wort, wie es Rauschen in den Pausen ergibt: nur aus E, I, T, S, H und höchstens 3 Zeichen."""
    return len(wort) <= 3 and all(c in "EITSH" for c in wort) and wort not in SCHROTT_AUSNAHMEN


class SchrottFilter:
    """Läufe von Rauschwörtern („E E E TE EE“) – wenn eine Station aufhört und die Regelung des Funkgeräts das
    Rauschen hochzieht – fallen weg. Ein einzelnes solches Wort zwischen echten Wörtern bleibt stehen."""

    def __init__(self):
        self.halt = []

    def filtern(self, text):
        if not text:
            return text
        aus = []
        for teil in re.findall(r"\n|[^\s]+", text):
            if teil == "\n":
                self.halt = []
                aus.append("\n")
                continue
            if ist_schrott(teil):
                self.halt.append(teil)
                continue
            if len(self.halt) == 1:
                aus.append(self.halt[0])
            self.halt = []
            aus.append(teil)
        if not aus:
            return ""
        erg = ""
        for i, t in enumerate(aus):
            if t == "\n":
                erg += "\n"
            else:
                erg += (" " if (i or text[:1].isspace()) and not erg.endswith("\n") else "") + t
        return erg


def rufzeichen_von(text, mein=""):
    """Wer sendet diesen Text? Rufzeichen nach DE, nach CQ/TEST, „TU <Call> TEST“, doppelt gegeben – das eigene
    Rufzeichen zählt nicht (das steht beim Gegenüber). Rückgabe: (Rufzeichen, Punkte) oder (None, 0)."""
    mein = (mein or "").upper()
    w = re.findall(r"[A-Z0-9/]+", (text or "").upper())
    punkte = {}
    for i, x in enumerate(w):
        if len(x) < 3 or not any(c.isdigit() for c in x) or not any(c.isalpha() for c in x):
            continue
        basis = x.split("/")[0] if len(x.split("/")[0]) >= 3 else x
        if mein and (x == mein or basis == mein.split("/")[0]):
            continue
        if not D._ist_call(x):
            continue
        vor = w[i - 1] if i else ""
        vor2 = w[i - 2] if i > 1 else ""
        nach = w[i + 1] if i + 1 < len(w) else ""
        p = 0.5
        if vor == "DE":
            p = 3.0
        elif vor in ("CQ", "TEST") or vor2 == "CQ":
            p = 3.0
        elif vor == "TU" and nach in ("TEST", "CQ", "UP", ""):
            p = 2.0
        if vor == x:
            p = max(p, 2.0)
        punkte[x] = punkte.get(x, 0.0) + p
    if not punkte:
        return None, 0.0
    c = max(punkte, key=punkte.get)
    return (c, punkte[c]) if punkte[c] >= 2.0 else (None, punkte[c])


# Wie stark können Seitenbänder / Tastklicks einer Station in df Hz Abstand höchstens sein (dB unter ihr)?
# Gemessen an getasteter CW mit 5 ms Flanken bei 35 WPM (95-%-Spektrum, 0,34-s-Fenster), mit Reserve.
_SB = [(0, 0.0), (20, -9.0), (40, -20.0), (60, -26.0), (80, -28.0), (100, -33.0), (120, -38.0), (160, -44.0),
       (200, -48.0), (240, -50.0)]


def t_alter(k, t):
    return t - k.angelegt


def seitenband_db(df):
    return float(np.interp(df, [a for a, _ in _SB], [b for _, b in _SB]))


class Kanal:
    """Ein Signal im Durchlass mit eigenem Decoder."""
    nummer = 0

    def __init__(self, f, wpm_min, wpm_max, roh, t, spek=None):
        Kanal.nummer += 1
        self.id = "k%d" % Kanal.nummer
        self.d = D.Decoder(wpm_min=wpm_min, wpm_max=wpm_max, modus="eigen", deepcw=None)
        self.d.afc_setzen(False)
        self.d.fein = False
        self.d.spek_fremd = True
        self.d.auto_setzen(True)
        if spek is not None:
            self.d.spek, self.d.spek_lang = spek.copy(), spek.copy()
        self.d.roh = roh
        self.d.t = len(roh)
        self.d.pitch_setzen(float(f), manuell=True, nachrechnen=True)
        self.angelegt = t
        self.zuletzt_spur = t           # zuletzt im Spektrum gesehen
        self.zuletzt_text = t           # zuletzt Zeichen geliefert
        self.pegel_db = 0.0
        self.ueberlagert = False
        self.gesamt = ""                # alles Gelesene (gekürzt) – für Rufzeichen und Anzeige
        self.wartet = ""                # Text, bevor das Signal gefasst war
        self.call = None
        self.call_punkte = 0.0
        self.filter = SchrottFilter()
        self.anzeige = ""               # was gezeigt wurde (ohne Rauschwörter) – für Kästchen und Felder
        self.zeigt = False              # Text wird gerade gezeigt (Signal gefasst und lesbar)
        self.je_gezeigt = False
        self.f0 = float(f)

    @property
    def f(self):
        return self.d.pitch

    def gefasst(self):
        z = self.d.zustand()
        return z["lock"] == "lock"

    def wpm(self):
        return self.d.tempo.wpm() if not self.d.lernen else None


class Mehrfach:
    def __init__(self, wpm_min=5, wpm_max=50, max_kanaele=6, f_von=250.0, f_bis=1350.0, mein=""):
        self.wpm_min, self.wpm_max = wpm_min, wpm_max
        self.max_kanaele = int(max_kanaele)
        self.f_von, self.f_bis = float(f_von), float(f_bis)
        self.mein = mein
        self.hann = np.hanning(NFFT).astype(np.float32)
        self.an = True
        self.neu()

    def neu(self):
        self.buf = np.zeros(NFFT, dtype=np.float32)
        self.roh = np.zeros(0, dtype=np.float32)        # letzte 2 s Ton für neue Kanäle
        self.t = 0.0                                     # Sekunden Ton seit Beginn
        self.k0, self.k1 = int(self.f_von / HZ), int(self.f_bis / HZ) + 1
        self.verlauf = np.zeros((FENSTER, self.k1 - self.k0), dtype=np.float32)   # Leistung je Spektrum
        self.vi = 0
        self.gefuellt = 0
        self.lang = None
        self.kanaele = []
        self.spuren = []                 # [(f, db_über_boden)] der letzten Prüfung
        self.kandidaten = []             # [(f, Treffer-Liste)] noch nicht bestätigt
        self.pruef_takt = 0
        self.hinweis = None              # (f1, f2) – zwei Stationen im Filter des Haupt-Decoders
        self.bewiesen = []               # [(f, t)] Spuren, die schon allein (ohne stärkeren Nachbarn) zu hören waren
        self.abgelehnt = []
        self.last = 0.0                  # Rechenzeit / Tonzeit (gleitend)
        self.gedrosselt = False

    # ------------------------------------------------------------------
    def verarbeiten(self, x, haupt_pitch=None):
        """x: neue Abtastwerte (int16 oder float, 12 kHz, üblich 0,1 s). Rückgabe: [(kanal_id, f, text)]."""
        start = time.perf_counter()
        x = np.asarray(x)
        x = x.astype(np.float32) / 32768.0 if x.dtype == np.int16 else x.astype(np.float32)
        n = len(x)
        if not n:
            return []
        self.buf = np.concatenate((self.buf[n:], x)) if n < NFFT else x[-NFFT:].copy()
        self.roh = np.concatenate((self.roh, x))[-2 * RATE:]
        self.t += n / float(RATE)
        p = np.abs(np.fft.rfft(self.buf * self.hann)) ** 2
        self.lang = p if self.lang is None else 0.97 * self.lang + 0.03 * p
        self.verlauf[self.vi] = p[self.k0:self.k1]
        self.vi = (self.vi + 1) % FENSTER
        self.gefuellt = min(FENSTER, self.gefuellt + 1)
        self.pruef_takt += 1
        if self.pruef_takt >= 2 and self.gefuellt >= 10:
            self.pruef_takt = 0
            self._spuren_pruefen(haupt_pitch)
        aus = []
        for k in self.kanaele:
            k.d.spek_einspeisen(p)
            try:
                txt = k.d.verarbeiten(x)
            except Exception:
                txt = ""
            if txt:
                aus.extend(self._text(k, txt))
        self._last_messen(time.perf_counter() - start, n / float(RATE))
        return aus

    def _text(self, k, txt):
        """Text eines Kanals: erst zeigen, wenn das Signal gefasst ist; überlagerte Spuren nie."""
        k.zuletzt_text = self.t
        k.gesamt = (k.gesamt + txt)[-600:]
        if k.ueberlagert:
            return []
        # kein Text, wenn die Spur gerade nicht zu sehen ist (Station hat aufgehört, Rauschen in der Pause)
        if self.t - k.zuletzt_spur > 2.5:
            return []
        if not k.gefasst() or (not k.zeigt and lesbar(k.gesamt) < 0.3) or (k.zeigt and lesbar(k.gesamt) < 0.12):
            k.wartet = (k.wartet + txt)[-200:]
            k.zeigt = False
            return []
        k.zeigt = True
        k.je_gezeigt = True
        if k.wartet:
            # was vor dem Fassen kam: nur die letzten vollständigen Wörter (der Anfang ist oft Rauschen)
            vorher = " ".join(k.wartet.split()[-4:])
            k.wartet = ""
            txt = (" " + vorher + " " + txt.lstrip()) if vorher else txt
        c, pkt = rufzeichen_von(k.gesamt, self.mein)
        if c:
            k.call, k.call_punkte = c, pkt
        txt = k.filter.filtern(txt)
        if not txt.strip():
            return []
        k.anzeige = (k.anzeige + txt)[-600:]
        return [(k.id, k.f, txt)]

    def _last_messen(self, rechen_s, ton_s):
        self.last = 0.95 * self.last + 0.05 * (rechen_s / max(1e-3, ton_s))
        # zu viel Rechenzeit (Ton käme sonst verspätet): schwächsten Kanal abgeben, Höchstzahl senken
        if self.last > 0.6 and len(self.kanaele) > 1:
            schwach = min(self.kanaele, key=lambda k: k.pegel_db)
            self.kanaele.remove(schwach)
            self.max_kanaele = max(1, len(self.kanaele))
            self.gedrosselt = True
            self.last = 0.45

    # ------------------------------------------------------------------
    def _spuren_pruefen(self, haupt_pitch):
        v = self.verlauf[:self.gefuellt]
        q = int(0.9 * (len(v) - 1))
        hoch = np.partition(v, q, axis=0)[q]
        g = np.convolve(hoch, np.ones(3) / 3.0, mode="same")
        # Rauschen: typischer 90-%-Wert im Durchlass (nur Bins, die das Filter des Funkgeräts durchlässt)
        ref = float(np.percentile(g, 90))
        durch = g[g >= ref * 0.01]
        boden = float(np.median(durch if len(durch) >= 8 else g)) + 1e-20
        db = 10.0 * np.log10(np.maximum(g, 1e-30) / boden)
        roh = []
        for i in range(3, len(db) - 3):
            if db[i] < SCHWELLE_DB or db[i] < db[i - 1] or db[i] < db[i + 1]:
                continue
            if db[i] < np.max(db[i - 3:i + 4]):
                continue
            a, b, c = db[i - 1], db[i], db[i + 1]
            dd = 0.5 * (a - c) / (a - 2 * b + c) if (a - 2 * b + c) != 0 else 0.0
            roh.append([(self.k0 + i + max(-0.5, min(0.5, dd))) * HZ, float(db[i]), i])
        roh.sort(key=lambda s: -s[1])
        # Seitenbänder / Tastklicks einer stärkeren Station daneben sind keine eigene Station. Eigene Station heißt:
        # sie war (in den letzten 10 s) auch da, während die stärkere schwieg – oder sie ist deutlich lauter als
        # Seitenbänder in diesem Abstand je sein können. Zwei Spuren ohne Senke dazwischen (≥ 2 dB) sind ein Signal.
        ldb = 10.0 * np.log10(v / boden + 1e-12)
        spuren, self.abgelehnt = [], []
        for f, d, i in roh:
            nah = [(f2, d2, i2) for f2, d2, i2 in spuren if abs(f - f2) <= SEITENBAND]
            eigen = True
            for f2, d2, i2 in nah:
                lo, hi = sorted((i, i2))
                if min(d, d2) - float(np.min(db[lo:hi + 1])) < 2.0:
                    eigen = False
            if eigen and nah and not self._bewiesen(f):
                # höchstmögliches Seitenband hier: Summe über alle stärkeren Spuren in der Nähe (je 0,1 s und im 95-%-Wert)
                sb_lin = sum(10 ** ((ldb[:, i2] + seitenband_db(abs(f - f2))) / 10.0) for f2, d2, i2 in nah)
                sb_95 = 10.0 * np.log10(sum(10 ** ((d2 + seitenband_db(abs(f - f2))) / 10.0) for f2, d2, i2 in nah))
                allein = (ldb[:, i] > 10.0 * np.log10(sb_lin + 1e-12) + 10.0) & (ldb[:, i] > 10.0)
                if d > sb_95 + 8.0 or int(np.sum(allein)) >= 4:
                    self.bewiesen.append((f, self.t))
                else:
                    eigen = False
            if eigen:
                spuren.append((f, d, i))
            else:
                self.abgelehnt.append(f)
        spuren += self._versteckte(spuren, ldb)
        self.spuren = [(f, d) for f, d, _ in spuren]
        self._kanaele_abgleichen(haupt_pitch)
        # zwei Stationen im Filter des Haupt-Decoders? (bestätigte Kanäle, nicht einzelne Spektren)
        self.hinweis = None
        if haupt_pitch:
            im = sorted((k.f for k in self.kanaele if abs(k.f - haupt_pitch) <= NAH_FILTER
                         and t_alter(k, self.t) >= 1.0 and self.t - k.zuletzt_spur < 10.0
                         and (k.je_gezeigt or k.ueberlagert or abs(k.f - haupt_pitch) <= UNTER_BALKEN)),
                        key=lambda f: abs(f - haupt_pitch))
            if len(im) >= 2:
                self.hinweis = (im[0], im[1])

    def _versteckte(self, spuren, ldb):
        """Station dicht neben einer stärkeren (10–40 Hz), im Spektrum ohne eigene Spitze: zu erkennen, wenn sie
        sendet, während die stärkere gerade schweigt – und zwar lauter, als Seitenbänder aller Spuren dort sein
        könnten."""
        neu = []
        if not spuren:
            return neu
        b0, b1 = int(10.0 / HZ), int(40.0 / HZ)
        fb = (self.k0 + np.arange(ldb.shape[1])) * HZ
        sb = np.zeros(ldb.shape)
        for f2, d2, i2 in spuren:
            hub = np.array([seitenband_db(abs(x - f2)) for x in fb])
            sb += 10 ** ((ldb[:, i2][:, None] + hub[None, :]) / 10.0)
        ueber = ldb - 10.0 * np.log10(sb + 1e-12)
        for f, d, i in spuren:
            aus = np.where(ldb[:, i] < d - 15.0)[0]
            if len(aus) < 3:
                continue
            for seite in (-1, 1):
                lo, hi = (i + b0, i + b1 + 1) if seite > 0 else (i - b1, i - b0 + 1)
                if lo < 0 or hi > ldb.shape[1]:
                    continue
                band = np.where(ldb[aus, lo:hi] > 15.0, ueber[aus, lo:hi], -99.0)
                pos = np.argmax(band, axis=1)
                wert = band[np.arange(len(aus)), pos]
                da = wert > 10.0
                if int(np.sum(da)) < 3:
                    continue
                j = lo + int(np.median(pos[da]))
                fv = (self.k0 + j) * HZ
                if any(abs(fv - g) < 8.0 for g, _, _ in spuren + neu):
                    continue
                neu.append((fv, float(np.percentile(ldb[aus, j][da], 90)), j))
        return neu

    def _bewiesen(self, f):
        self.bewiesen = [(g, t) for g, t in self.bewiesen if self.t - t <= 10.0]
        return any(abs(g - f) <= 10.0 for g, _ in self.bewiesen)

    def _kanaele_abgleichen(self, haupt_pitch):
        t = self.t
        frei = []
        for f, d in self.spuren:
            k = min(self.kanaele, key=lambda k: abs(k.f - f), default=None)
            if k is not None and abs(k.f - f) <= 15.0:
                k.zuletzt_spur = t
                k.pegel_db = d
                # Station driftet oder der Kanal wurde etwas daneben angelegt: nachziehen, wenn es 3 Prüfungen so bleibt
                if 2.0 < abs(f - k.f) <= 8.0 and abs(f - k.f0) <= 20.0:
                    k.ablage = getattr(k, "ablage", []) + [f - k.f]
                    if len(k.ablage) >= 3 and all(abs(a) > 2.0 and a * k.ablage[-1] > 0 for a in k.ablage[-3:]):
                        k.d.pitch_verschieben(0.7 * float(np.median(k.ablage[-3:])), nur_pitch=True)
                        k.ablage = []
                else:
                    k.ablage = []
            else:
                frei.append((f, d))
        # überlagert: stärkere Spur weniger als 30 Hz daneben
        for k in self.kanaele:
            staerker = [d for f, d in self.spuren if 8.0 <= abs(f - k.f) < NAH_UEBERLAGERT and d >= k.pegel_db + 6.0]
            k.ueberlagert = bool(staerker)
        # Kandidaten: 3 von 5 Prüfungen da
        neu_kand = []
        for f, d in frei:
            alt = next((c for c in self.kandidaten if abs(c[0] - f) <= 12.0), None)
            treffer = (alt[1] if alt else []) + [t]
            neu_kand.append((f, [x for x in treffer if t - x <= 1.05]))
        self.kandidaten = [c for c in neu_kand]
        for f, treffer in list(self.kandidaten):
            if len(treffer) >= 3 and len(self.kanaele) < self.max_kanaele:
                self.kanaele.append(Kanal(f, self.wpm_min, self.wpm_max, self.roh.copy(), t, self.lang))
                self.kandidaten = [c for c in self.kandidaten if c[0] != f]
                self.kanaele[-1].pegel_db = next((d for ff, d in self.spuren if ff == f), 0.0)
        # doppelte Kanäle (zusammengelaufen) und verstummte Kanäle entfernen
        bleiben = []
        for k in sorted(self.kanaele, key=lambda k: k.angelegt):
            if any(abs(k.f - b.f) < 12.0 for b in bleiben):
                continue
            if any(abs(k.f - a) <= 8.0 for a in getattr(self, "abgelehnt", [])) and \
                    not any(abs(k.f - f) <= 15.0 for f, _ in self.spuren):
                k.seitenband = getattr(k, "seitenband", 0) + 1
                if k.seitenband >= 3:
                    continue
            else:
                k.seitenband = 0
            weg_spur = t - k.zuletzt_spur
            weg_text = t - k.zuletzt_text
            if weg_spur > 90.0 or (weg_spur > 20.0 and weg_text > 45.0) or (weg_spur > 8.0 and not k.je_gezeigt):
                continue
            bleiben.append(k)
        self.kanaele = bleiben

    # ------------------------------------------------------------------
    def verschieben(self, df):
        """Funkgerät verstimmt: alle Töne liegen jetzt um df Hz anders."""
        for k in self.kanaele:
            k.d.pitch_verschieben(df)
        self.kandidaten = []
        self.verlauf[:] = 0.0
        self.gefuellt = 0
        self.lang = None
        self.spuren = [(f + df, d) for f, d in self.spuren]
        self.hinweis = None

    def kanal_bei(self, f, breite=UNTER_BALKEN):
        k = min(self.kanaele, key=lambda k: abs(k.f - f), default=None)
        return k if k is not None and abs(k.f - f) <= breite else None

    def zustand(self, haupt_pitch=None):
        """Für die Oberfläche: je Kanal Frequenz, Rufzeichen, Tempo, Zustand, letzter Text, offenes Wort."""
        aus = []
        for k in sorted(self.kanaele, key=lambda k: k.f):
            gef = k.gefasst()
            aus.append({"id": k.id, "f": k.f, "call": k.call, "wpm": k.wpm() if gef else None,
                        "gefasst": gef, "ueberlagert": k.ueberlagert, "pegel": k.pegel_db,
                        "text": "" if k.ueberlagert or not k.zeigt else " ".join(k.anzeige.split())[-60:],
                        "text_lang": "" if k.ueberlagert or not k.zeigt else " ".join(k.anzeige.split())[-160:],
                        "offen": "" if k.ueberlagert or not k.zeigt else k.d.offenes_wort(),
                        "zeigt": k.zeigt, "je_gezeigt": k.je_gezeigt,
                        "unter_balken": bool(haupt_pitch and abs(k.f - haupt_pitch) <= UNTER_BALKEN)})
        return {"kanaele": aus, "hinweis": self.hinweis, "last": self.last, "gedrosselt": self.gedrosselt,
                "spuren": list(self.spuren)}


class Mitschriften:
    """Mitschrift je Frequenz: Einträge (Beginn, Ende, Frequenz, Quelle, Text). Quelle: "haupt" (Haupt-Decoder),
    Kanal-Kennung des Mehrfach-Decoders oder "tx" (selbst gesendet). Ein Eintrag wächst, solange dieselbe Quelle
    weiterschreibt und niemand dazwischen auf derselben Frequenz kam."""

    def __init__(self, max_eintraege=1500):
        self.e = []
        self.max = max_eintraege

    def hinzu(self, quelle, f, text, t=None, call=None):
        t = time.time() if t is None else t
        if not text:
            return
        for e in reversed(self.e[-30:]):
            if e["quelle"] == quelle:
                dazwischen = any(x is not e and x["t1"] > e["t1"] and (x["quelle"] == "tx" or abs(x["f"] - f) <= 40.0)
                                 for x in self.e[-30:])
                if quelle != "tx" and not dazwischen and abs(e["f"] - f) <= 30.0 and t - e["t1"] < 6.0 \
                        and "\n" not in text[:1]:
                    e["text"] += text
                    e["t1"] = t
                    e["f"] = f
                    if call:
                        e["call"] = call
                    return
                break
        text = text.lstrip("\n")
        if not text.strip():
            return
        self.e.append({"t0": t, "t1": t, "f": float(f), "quelle": quelle, "text": text.lstrip(), "call": call})
        if len(self.e) > self.max:
            del self.e[:len(self.e) - self.max]

    def verschieben(self, df):
        for e in self.e:
            if e["quelle"] != "tx":
                e["f"] += df

    def gespraech(self, f, breite=40.0, seit=None):
        """Alles auf dieser Frequenz (±breite Hz), dazu was selbst gesendet wurde – zeitlich sortiert."""
        sel = [e for e in self.e if (e["quelle"] == "tx" or abs(e["f"] - f) <= breite)
               and (seit is None or e["t1"] >= seit)]
        # Gesendetes vor dem ersten Empfang auf dieser Frequenz gehört nicht zum Gespräch
        rx = [e for e in sel if e["quelle"] != "tx"]
        if not rx:
            return []
        t0 = rx[0]["t0"] - 30.0
        return [e for e in sel if e["t1"] >= t0]

    def leeren(self):
        """CLEAR: Empfangenes vergessen, selbst Gesendetes behalten."""
        self.e = [x for x in self.e if x.get("quelle") == "tx"]
