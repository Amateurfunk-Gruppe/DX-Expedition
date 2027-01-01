# -*- coding: utf-8 -*-
"""Tastatur-Betriebsarten ohne Zeittakt: PSK31 und RTTY (Empfang und Sendesignal), dazu die Welle für JTTY.

Empfänger: ton(int16-Werte bei 12000 Hz) aufrufen, so oft etwas da ist; zurück kommt der Text, der dazugekommen ist.
Sendesignale: float32 bei 48000 Hz, Amplitude 1.

PSK31: 31,25 Baud, zweiphasig, Zeichen im Varicode (Peter Martinez, G3PLX). Phasensprung = 0, keiner = 1.
PSK63 und PSK125: dasselbe Verfahren mit doppeltem und vierfachem Tempo (62,5 und 125 Baud) – entsprechend
       breiter (etwa 125 und 250 Hz) und mit 3 bzw. 6 dB weniger Reichweite, dafür schreibt es schneller.
RTTY:  45,45 Baud, 170 Hz Shift, fünf Bit (Baudot/ITA2), ein Startbit, anderthalb Stoppbits. Im oberen Seitenband
       (USB) liegt der Ruheton (Mark) oben – so, wie es auf Kurzwelle üblich ist.
"""
import math

import numpy as np

RATE_RX = 12000
RATE_TX = 48000

# --------------------------------------------------------------------------- Varicode
_VARI = """1010101011 1011011011 1011101101 1101110111 1011101011 1101011111 1011101111 1011111101 1011111111 11101111
11101 1101101111 1011011101 11111 1101110101 1110101011 1011110111 1011110101 1110101101 1110101111 1101011011 1101101011
1101101101 1101010111 1101111011 1101111101 1110110111 1101010101 1101011101 1110111011 1011111011 1101111111 1 111111111
101011111 111110101 111011011 1011010101 1010111011 101111111 11111011 11110111 101101111 111011111 1110101 110101 1010111
110101111 10110111 10111101 11101101 11111111 101110111 101011011 101101011 110101101 110101011 110110111 11110101 110111101
111101101 1010101 111010111 1010101111 1010111101 1111101 11101011 10101101 10110101 1110111 11011011 11111101 101010101
1111111 111111101 101111101 11010111 10111011 11011101 10101011 11010101 111011101 10101111 1101111 1101101 101010111
110110101 101011101 101110101 101111011 1010101101 111110111 111101111 111111011 1010111111 101101101 1011011111 1011
1011111 101111 101101 11 111101 1011011 101011 1101 111101011 10111111 11011 111011 1111 111 111111 110111111 10101 10111
101 110111 1111011 1101011 11011111 1011101 111010101 1010110111 110111011 1010110101 1011010111 1110110101""".split()


def _erweitern(tabelle):
    """Die Zeichen 128 bis 255: die nächsten gültigen Folgen (Anfang und Ende 1, nie zwei Nullen) der Reihe nach."""
    da = set(tabelle)
    n = int("1110110101", 2)
    while len(tabelle) < 256:
        n += 1
        b = bin(n)[2:]
        if b.endswith("1") and "00" not in b and b not in da:
            tabelle.append(b)
    return tabelle


VARICODE = _erweitern(list(_VARI))
_VARI_ZURUECK = {b: i for i, b in enumerate(VARICODE)}

_ERSATZ = {"Ä": "Ae", "Ö": "Oe", "Ü": "Ue", "ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss", "–": "-", "—": "-", "„": '"', "“": '"',
           "”": '"', "’": "'", "‘": "'", "…": "...", "°": " deg", "€": "EUR", "\t": " ", "\r": ""}


def ohne_umlaute(text):
    text = "".join(_ERSATZ.get(c, c) for c in text)
    return "".join(c if c == "\n" or 32 <= ord(c) < 127 else "?" for c in text)


# --------------------------------------------------------------------------- gemeinsame Teile
class _Mischer:
    """Reeller Ton → komplexes Signal um die Mittenfrequenz, gefiltert und auf jeden schritt-ten Wert verdünnt."""

    def __init__(self, filter_, schritt):
        self.h = np.asarray(filter_, dtype=np.float32)
        self.schritt = int(schritt)
        self.rest = np.zeros(len(self.h) - 1, dtype=np.complex64)
        self.phase = 0.0

    def lauf(self, x, f):
        n = len(x)
        w = 2 * math.pi * f / RATE_RX
        z = x * np.exp(-1j * (self.phase + w * np.arange(n))).astype(np.complex64)
        self.phase = (self.phase + w * n) % (2 * math.pi)
        z = np.concatenate([self.rest, z])
        laenge = len(self.h)
        m = (len(z) - laenge) // self.schritt + 1 if len(z) >= laenge else 0
        if m <= 0:
            self.rest = z
            return np.zeros(0, dtype=np.complex64)
        fenster = np.lib.stride_tricks.sliding_window_view(z, laenge)[::self.schritt][:m]
        self.rest = z[m * self.schritt:]
        return fenster @ self.h


# --------------------------------------------------------------------------- PSK31
PSK_BAUD = 31.25
PSK_TEMPO = {"PSK31": 31.25, "PSK63": 62.5, "PSK125": 125.0}       # Betriebsart -> Baud
_PSK_SPS = 16                   # Werte je Zeichenschritt nach dem Verdünnen (PSK31: 500 Hz)


def _psk_filter(baud=PSK_BAUD):
    """Bestes Empfangsfilter für den Kosinus-Impuls: kleinstes Rauschen, ohne dass benachbarte Schritte stören."""
    t = RATE_RX / baud          # PSK31: 384 Werte je Schritt
    n = int(4 * t)
    zeit = (np.arange(n) - (n - 1) / 2.0) / t

    def impuls(x):
        return np.where(np.abs(x) < 1, 0.5 * (1 + np.cos(np.pi * x)), 0.0)
    c = np.array([impuls(zeit - k) for k in range(-2, 3)])
    e = np.zeros(5)
    e[2] = 1.0
    return c.T @ np.linalg.solve(c @ c.T, e)


class PskEmpfang:
    """PSK-Empfänger für ein Signal. f: Mittenfrequenz im Ton (Hz); baud: 31,25 (PSK31), 62,5 (PSK63) oder 125 (PSK125)."""

    def __init__(self, f=1500.0, nachziehen=True, sperre=30, baud=PSK_BAUD):
        self.f_soll = float(f)
        self.f = float(f)
        self.nachziehen = nachziehen
        self.sperre = sperre            # Rauschsperre 0–100 (Vergleich mit guete)
        self.guete = 0.0                # 0–100
        self.baud = float(baud)
        self._mal = int(round(self.baud / PSK_BAUD))    # 1, 2 oder 4: um so viel schneller und breiter als PSK31
        # Güte: über mehr Schritte mitteln, je schneller es geht – sonst öffnet die Rauschsperre bei doppelt und
        # viermal so vielen Schritten je Sekunde entsprechend öfter aus dem Rauschen heraus (PSK31: unverändert 0,05)
        self._glatt = 0.05 / self._mal ** 0.25
        self._m = _Mischer(_psk_filter(self.baud), RATE_RX // (int(self.baud * _PSK_SPS)))
        self._z = np.zeros(0, dtype=np.complex64)
        self._t = float(_PSK_SPS)       # Stelle des nächsten Zeichenschritts in _z
        self._takt = 0j
        self._alt = 0j
        self._q = 0.0
        self._pegel = 0.0               # mittlere Leistung der letzten Schritte
        self._tief = 0                  # Schritte in Folge mit eingebrochener Leistung
        self._bits = ""
        self._bytes = bytearray()
        self._wart = []                 # Zeichen, solange die Güte noch steigt
        self._suche = []
        self._offen = False
        self._zu_seit = 0

    def frequenz(self, f):
        if abs(f - self.f_soll) > 0.01:
            nz, sp = self.nachziehen, self.sperre
            self.__init__(f, nz, sp, self.baud)

    def ton(self, x):
        x = np.asarray(x, dtype=np.float32) / 32768.0
        aus = []
        for i in range(0, len(x), 1200):            # kurze Stücke, damit das Nachziehen gleich wirkt
            aus.append(self._stueck(x[i:i + 1200]))
        return "".join(aus)

    def _stueck(self, x):
        z = self._m.lauf(x, self.f)
        if not len(z):
            return ""
        if self.nachziehen and not self._offen:
            self._suchen(x)
        self._z = np.concatenate([self._z, z])
        aus = ""
        while self._t + 2 < len(self._z) and self._t >= 1:
            i = int(self._t)
            fr = self._t - i
            s = self._z[i] * (1 - fr) + self._z[i + 1] * fr
            # Takt: das Signal ist zwischen zwei Schritten mit Phasensprung am schwächsten
            von = i - _PSK_SPS + 1
            if von >= 0:
                e = np.abs(self._z[von:i + 1]) ** 2
                w = np.exp(-2j * np.pi * (np.arange(von, i + 1) - self._t) / _PSK_SPS)
                p = float(e.sum()) + 1e-20
                self._takt = 0.96 * self._takt + 0.04 * complex((e * w).sum()) / p
            schieben = np.angle(self._takt) / (2 * np.pi) * _PSK_SPS if abs(self._takt) > 0.02 else 0.0
            self._t += _PSK_SPS - max(-0.6, min(0.6, 0.12 * schieben))
            aus += self._schritt(s)
        weg = max(0, int(self._t) - 2 * _PSK_SPS)
        if weg:
            self._z = self._z[weg:]
            self._t -= weg
        return aus

    def _schritt(self, s):
        d = s * np.conj(self._alt)
        self._alt = s
        a = abs(d)
        if a < 1e-14:
            self._q *= 0.95
            return self._sperre_pruefen("")
        win = float(np.angle(d * d)) / 2.0          # Abweichung von 0 bzw. 180 Grad
        self._tief = self._tief + 1 if a < 0.05 * self._pegel else 0
        if self._tief >= 2:
            # Die Leistung bricht um mehr als 13 dB ein und bleibt unten: Die Sendung ist zu Ende. Güte rasch herunter –
            # sonst schreibt die noch offene Rauschsperre einige Zeichen aus dem Rauschen hinterher.
            self._q *= 0.75
        else:
            self._q = (1 - self._glatt) * self._q + self._glatt * math.cos(2 * win)
        self._pegel += (a - self._pegel) * (0.02 if a < self._pegel else 0.1)
        self.guete = max(0.0, min(100.0, 100.0 * self._q))
        if self.nachziehen and self._offen:
            ab = win / (2 * math.pi) * self.baud
            self.f = max(self.f_soll - 40, min(self.f_soll + 40, self.f + 0.03 * ab / self._mal))
        bit = "1" if d.real > 0 else "0"
        self._bits += bit
        neu = ""
        if self._bits.endswith("00"):
            wort = self._bits[:-2].lstrip("0")
            self._bits = ""
            if wort:
                neu = self._zeichen(wort)
        elif len(self._bits) > 16:
            self._bits = self._bits[-14:]
        return self._sperre_pruefen(neu)

    def _sperre_pruefen(self, neu):
        """Zeichen erst ausgeben, wenn die Güte stimmt; die letzten kurz davor kommen dann noch nach."""
        if self.guete >= self.sperre:
            self._offen, self._zu_seit = True, 0
            aus = "".join(self._wart) + neu
            self._wart = []
            return aus
        self._zu_seit += 1
        if self._zu_seit > 12:
            self._offen = False
        if neu and self.guete > 0.6 * self.sperre:
            self._wart = (self._wart + [neu])[-4:]
        if self._zu_seit > 60:
            self._wart = []
        return ""

    def _zeichen(self, wort):
        n = _VARI_ZURUECK.get(wort)
        if n is None:
            return ""
        if n >= 128:                                # Umlaute kommen als UTF-8 in zwei Zeichen
            self._bytes.append(n)
            try:
                t = self._bytes.decode("utf-8")
                self._bytes = bytearray()
                return t
            except UnicodeDecodeError:
                if len(self._bytes) > 3:
                    self._bytes = bytearray()
                return ""
        self._bytes = bytearray()
        if n in (10, 13):
            return "\n"
        if n == 8:
            return "\b"
        return chr(n) if n >= 32 and n != 127 else ""

    def _suchen(self, x):
        """Kein Signal gefasst: in ±30 Hz um die gewählte Stelle nach einem suchen. Quadriert steht ein zweiphasiges
        Signal als Linie bei der doppelten Frequenz."""
        self._suche.append(x)
        if len(self._suche) < 12:                   # 1,2 s
            return
        y = np.concatenate(self._suche)
        self._suche = self._suche[4:]
        n = np.arange(len(y))
        b = y * np.exp(-2j * np.pi * self.f_soll / RATE_RX * n)
        k = 60 // self._mal                         # PSK31: auf 200 Hz verdünnen; die schnelleren sind breiter
        rate = RATE_RX / float(k)
        b = b[:len(b) // k * k].reshape(-1, k).mean(axis=1)
        sp = np.fft.fft(b)
        fr = np.fft.fftfreq(len(b), 1 / rate)
        sp[np.abs(fr) > 25 + 30 * self._mal] = 0    # Signalbreite und die ±30 Hz, in denen gesucht wird
        q = np.fft.ifft(sp) ** 2
        s = np.abs(np.fft.fft(q * np.hanning(len(q)), 1024 * self._mal))
        fr = np.fft.fftfreq(1024 * self._mal, 1 / rate)
        nah = np.abs(fr) <= 60
        k = int(np.argmax(np.where(nah, s, 0)))
        if s[k] > 5.0 * np.median(s[nah]):
            df = fr[k] / 2.0
            if abs(df) <= 30:
                self.f = self.f_soll + float(df)


def psk_welle(text, f0, rate=RATE_TX, baud=PSK_BAUD):
    """Sendesignal PSK31/63/125: eine Sekunde Phasensprünge, der Text, eine Sekunde ruhiger Träger."""
    vor = int(round(32 * baud / PSK_BAUD))
    bits = "0" * vor + "".join(VARICODE[ord(c)] + "00" for c in ohne_umlaute(text)) + "1" * vor
    n = int(round(rate / baud))
    v = np.cumprod([1.0] + [-1.0 if b == "0" else 1.0 for b in bits])
    k = np.arange(n) / n
    hin = 0.5 * (1 - np.cos(np.pi * k))
    huelle = (v[:-1, None] * (1 - hin) + v[1:, None] * hin).ravel()
    huelle = np.concatenate([hin * v[0], huelle, (1 - hin) * v[-1]])
    t = np.arange(len(huelle))
    return (huelle * np.sin(2 * np.pi * f0 / rate * t)).astype(np.float32)


# --------------------------------------------------------------------------- RTTY
RTTY_BAUD = 45.45
RTTY_SHIFT = 170.0
_LTRS, _FIGS = 31, 27
_BUCHST = "\0E\nA SIU\rDRJNFCKTZLWHYPQOBG\0MXV\0"
_ZIFFERN = "\0003\n- \a87\r$4',!:(5\")2#6019?&\0./;\0"
assert len(_BUCHST) == 32 and len(_ZIFFERN) == 32


class RttyEmpfang:
    """RTTY-Empfänger für ein Signal. f: Mitte zwischen den beiden Tönen (Hz); umkehr: Ruheton unten statt oben."""

    BIT = 1000.0 / RTTY_BAUD            # Werte je Bit nach dem Verdünnen (1000 Hz)

    def __init__(self, f=1500.0, nachziehen=True, sperre=30, umkehr=False):
        self.f_soll = self.f = float(f)
        self.nachziehen, self.sperre, self.umkehr = nachziehen, sperre, umkehr
        self.guete = 0.0
        n = int(round(RATE_RX / RTTY_BAUD))
        h = np.ones(n) / n
        self._m = [_Mischer(h, RATE_RX // 1000) for _ in range(2)]
        self._neben = [_Mischer(h, RATE_RX // 1000) for _ in range(2)]      # knapp daneben: das Rauschen
        self._d = np.zeros(0)
        self._env = [1e-9, 1e-9]
        self._i = int(self.BIT) + 1     # ab hier wird das nächste Startbit gesucht
        self._ziffern = False
        self._sn = 0.0
        self._ls = self._lr = 1e-9
        self._wart = []
        self._suche = []

    def frequenz(self, f):
        if abs(f - self.f_soll) > 0.01:
            self.__init__(f, self.nachziehen, self.sperre, self.umkehr)

    def umkehren(self, an):
        if bool(an) != self.umkehr:
            self.__init__(self.f_soll, self.nachziehen, self.sperre, bool(an))

    def ton(self, x):
        x = np.asarray(x, dtype=np.float32) / 32768.0
        if not len(x):
            return ""
        if self.nachziehen:
            self._nachziehen(x)
        s = -1 if self.umkehr else 1
        m = np.abs(self._m[0].lauf(x, self.f + s * RTTY_SHIFT / 2))
        p = np.abs(self._m[1].lauf(x, self.f - s * RTTY_SHIFT / 2))
        r = np.abs(self._neben[0].lauf(x, self.f + RTTY_SHIFT / 2 + 110)) ** 2 + np.abs(self._neben[1].lauf(x, self.f - RTTY_SHIFT / 2 - 110)) ** 2
        if not len(m):
            return ""
        # Signal gegen Rauschen daneben (über etwa eine halbe Sekunde)
        a = min(1.0, len(m) / 500.0)
        self._ls += a * (float(np.mean(m ** 2 + p ** 2)) - self._ls)
        self._lr += a * (float(np.mean(r)) - self._lr)
        self._sn = self._ls / (self._lr + 1e-12)
        self.guete = max(0.0, min(100.0, 60.0 * math.log10(max(1e-6, self._sn)))) if self._ls > 1e-11 else 0.0
        # jeder Ton mit seiner eigenen Schwelle: wird einer durch Schwund schwächer, entscheidet trotzdem die Mitte
        d = np.empty(len(m))
        e0, e1 = self._env
        for i in range(len(m)):
            a0, a1 = m[i], p[i]
            e0 += (a0 - e0) * (0.08 if a0 > e0 else 0.004)
            e1 += (a1 - e1) * (0.08 if a1 > e1 else 0.004)
            g = max(e0, e1) + 1e-12
            k0, k1 = max(e0, 0.12 * g), max(e1, 0.12 * g)
            d[i] = ((min(a0, k0) - 0.5 * k0) * k0 - (min(a1, k1) - 0.5 * k1) * k1) / (g * g)
        self._env = [e0, e1]
        self._d = np.concatenate([self._d, d])
        return self._zeichen_suchen()

    def _zeichen_suchen(self):
        aus = ""
        b = self.BIT
        stellen = np.round(np.arange(1, 7) * b).astype(int)
        halb = int(b / 2)
        d = self._d
        while self._i + stellen[-1] + int(b) + halb + 1 < len(d):
            i = self._i
            if not (d[i] < 0 and d[i + stellen[5]] > 0 and d[i - halb] > d[i]):
                self._i += 1
                continue
            # Startbit gefunden: die Stelle nehmen, an der alle Bits am deutlichsten sind
            beste, wo = -9.0, i
            for j in range(i, i + int(b)):
                v = -d[j] + d[j + stellen[5]] + float(np.abs(d[j + stellen[:5]]).sum()) + 0.5 * d[j - int(b)]
                if v > beste:
                    beste, wo = v, j
            if d[wo] < 0 and d[wo + stellen[5]] > 0:
                n = sum(1 << k for k in range(5) if d[wo + stellen[k]] > 0)
                aus += self._baudot(n, beste)
                self._i = wo + int(round(6.6 * b))
            else:
                self._i = wo + 1
        weg = self._i - 3 * int(b)
        if weg > 0:
            self._d = d[weg:]
            self._i -= weg
        return aus

    def _baudot(self, n, _deutlich):
        if n == _LTRS:
            self._ziffern = False
            z = ""
        elif n == _FIGS:
            self._ziffern = True
            z = ""
        else:
            z = (_ZIFFERN if self._ziffern else _BUCHST)[n]
            if z == " ":
                self._ziffern = False               # nach einem Leerzeichen wieder Buchstaben (üblich auf Kurzwelle)
            if z in "\0\a":
                z = ""
            elif z == "\r":
                z = ""
        if self.guete >= self.sperre:
            aus = "".join(self._wart) + z
            self._wart = []
            return aus
        if z and self.guete > 0.6 * self.sperre:
            self._wart = (self._wart + [z])[-2:]
        return ""

    def _nachziehen(self, x):
        """Mitte der beiden Töne suchen (±45 Hz) und langsam dorthin gehen."""
        self._suche.append(x)
        if sum(len(y) for y in self._suche) < 12000:
            return
        y = np.concatenate(self._suche)
        self._suche = []
        s = np.abs(np.fft.rfft(y * np.hanning(len(y)), 16384)) ** 2
        df = RATE_RX / 16384.0
        breit = int(round(22 / df))
        s = np.convolve(s, np.hanning(2 * breit + 1), "same")
        h = int(round(RTTY_SHIFT / 2 / df))
        k0 = int(round(self.f_soll / df))
        w = int(round(45 / df))
        ks = np.arange(max(h + 1, k0 - w), min(len(s) - h - 1, k0 + w + 1))
        if len(ks) < 3:
            return
        v = np.sqrt(s[ks - h] * s[ks + h])          # beide Töne müssen da sein
        k = int(np.argmax(v))
        rand = np.median(s[max(0, k0 - 4 * h):k0 + 4 * h]) + 1e-12
        if v[k] > 6.0 * rand:
            self.f += 0.5 * (ks[k] * df - self.f)


def rtty_bits(text):
    """Text → Folge der Fünf-Bit-Zeichen mit Umschaltung."""
    t = ohne_umlaute(text).upper().replace("\n", "\r\n")
    codes = [_LTRS, _LTRS]
    ziffern = False
    for c in t:
        if c in " \r\n":
            codes.append(_BUCHST.index(c))
            if c == " ":
                ziffern = False
            continue
        if c in _BUCHST:
            if ziffern:
                codes.append(_LTRS)
                ziffern = False
            codes.append(_BUCHST.index(c))
        else:
            c = c if c in _ZIFFERN else {"%": "/", "@": "(", "=": "-", "+": "+", "[": "(", "]": ")"}.get(c, "?")
            if c == "+":                            # Plus gibt es in RTTY nicht
                for x in "PLUS ":
                    if ziffern:
                        codes.append(_LTRS)
                        ziffern = False
                    codes.append(_BUCHST.index(x))
                continue
            # nach einem Leerzeichen schaltet die Gegenseite auf Buchstaben: Umschaltung wiederholen
            if not ziffern:
                codes.append(_FIGS)
                ziffern = True
            codes.append(_ZIFFERN.index(c))
    return codes


def _fsk(frequenz, rate, rampe):
    """Frequenzverlauf → Ton mit durchgehender Phase und weichem Anfang und Ende."""
    w = np.sin(2 * np.pi * np.cumsum(frequenz, dtype=np.float64) / rate)
    r = 0.5 * (1 - np.cos(np.pi * np.arange(rampe) / rampe))
    w[:rampe] *= r
    w[-rampe:] *= r[::-1]
    return w.astype(np.float32)


def rtty_welle(text, f0, umkehr=False, rate=RATE_TX):
    """Sendesignal RTTY. f0: Mitte zwischen den beiden Tönen."""
    t = [(1, 0.35)]
    for c in rtty_bits(text):
        t.append((0, 1 / RTTY_BAUD))
        for k in range(5):
            t.append(((c >> k) & 1, 1 / RTTY_BAUD))
        t.append((1, 1.5 / RTTY_BAUD))
    t.append((1, 0.25))
    grenzen = np.round(np.cumsum([0.0] + [x[1] for x in t]) * rate).astype(int)
    mark = np.zeros(grenzen[-1], dtype=np.float32)
    for (b, _), a, e in zip(t, grenzen[:-1], grenzen[1:]):
        mark[a:e] = 1.0 if b else -1.0
    weich = np.hanning(int(rate * 0.004) | 1)       # Übergänge über 4 ms: schmaleres Signal
    mark = np.convolve(mark, weich / weich.sum(), "same")
    mark[:200] = mark[-200:] = 1.0
    return _fsk(f0 + (-1 if umkehr else 1) * mark * RTTY_SHIFT / 2, rate, int(rate * 0.01))


# --------------------------------------------------------------------------- JTTY
JTTY_BAUD = 31.25


def _gfsk_impuls(bt, t):
    k = math.pi * math.sqrt(2.0 / math.log(2.0))
    return 0.5 * (np.vectorize(math.erf)(k * bt * (t + 0.5)) - np.vectorize(math.erf)(k * bt * (t - 0.5)))


def jtty_welle(toene, f0, rate=RATE_TX):
    """Sendesignal JTTY aus der Tonfolge von decoder/dxm_jtty (4-GFSK, BT 2,0 – wie gen_ft8wave in WSJT-X).
    f0: unterster Ton."""
    toene = np.asarray(toene, dtype=np.float64)
    n = int(round(rate / JTTY_BAUD))
    impuls = _gfsk_impuls(2.0, (np.arange(3 * n) - 1.5 * n) / n)
    voll = np.concatenate([[toene[0]], toene, [toene[-1]]])
    v = np.zeros((len(voll) + 2) * n)
    for i, a in enumerate(voll):
        v[i * n:(i + 3) * n] += a * impuls
    v = v[2 * n:2 * n + len(toene) * n]
    return _fsk(f0 + v * JTTY_BAUD, rate, n // 8)
