# -*- coding: utf-8 -*-
"""CW (Morsetelegrafie) als Schreib-Betriebsart.

Empfang: der Decoder der CW-Konsole (dxm_cw_decoder) liest das Signal auf der Rx-Frequenz. Mit „Frequenz nachziehen“
sucht er im Umkreis von FANG Hz um die Rx-Frequenz selbst die Station und folgt ihr; ohne bleibt er genau dort.
Das Tempo der Gegenstation (5 bis 50 WpM) erkennt er von selbst.

Senden: der Text wird als getasteter Ton gegeben – das Funkgerät bleibt in USB wie bei FT8. In der Luft ist das ein
getasteter Träger auf Arbeitsfrequenz + Ton, also ein gewöhnliches CW-Signal. Die Flanken sind weich (5 ms), damit
keine Tastklicks entstehen. Die Spielart ist das Gebetempo in Wörtern je Minute (PARIS).
Betriebszeichen stehen in spitzen Klammern: <AR>, <SK>, <KN>, <BT> …
"""
import numpy as np

import dxm_cw_decoder
import dxm_cw_morse

ARTEN = tuple("%d WpM" % n for n in (10, 12, 15, 18, 20, 22, 25, 28, 30, 35, 40))      # Gebetempo
VORGABE = "20 WpM"
MITTE = 700                     # üblicher Ton für CW (Hz): Arbeitsfrequenz + 700 Hz = Frequenz des Signals
FANG = 150                      # so weit neben der Rx-Frequenz sucht und folgt der Decoder (Hz)
UNTEN, OBEN = 250.0, 2850.0     # Grenzen der Suche im Ton
RATE_RX = 12000
RATE_TX = 48000
STUECK = 1200                   # der Decoder bekommt den Ton in Stücken zu 0,1 s
FLANKE_MS = 5.0
VORLAUF, NACHLAUF = 0.05, 0.15  # Stille vor und nach dem Text (s)


def tempo(art):
    """Spielart („20 WpM“) → Wörter je Minute."""
    try:
        return max(5, min(60, int(str(art).split()[0])))
    except (TypeError, ValueError, IndexError):
        return 20


def sendetext(text):
    """Was sich davon geben lässt: Großbuchstaben, Ziffern, Satz- und Betriebszeichen der Morsetabelle.
    „ß“ wird wie üblich als SS gegeben."""
    return dxm_cw_morse.normalisieren((text or "").replace("ß", "ss").replace("ẞ", "SS"))


def dauer(art, text):
    return VORLAUF + dxm_cw_morse.dauer_s(sendetext(text), tempo(art)) + NACHLAUF


def welle(art, text, f=MITTE):
    """(gegebener Text, Ton float32 bei 48000 Hz, Amplitude 1)"""
    t = sendetext(text)
    folge = dxm_cw_morse.tastung(t)
    w = np.asarray(dxm_cw_morse.ton(folge, tempo(art), pitch=float(f), rate=RATE_TX, flanke_ms=FLANKE_MS, pegel=1.0),
                   dtype=np.float32)
    return t, np.concatenate([np.zeros(int(VORLAUF * RATE_TX), dtype=np.float32), w,
                              np.zeros(int(NACHLAUF * RATE_TX), dtype=np.float32)])


def stufe(sperre):
    """Rauschsperre (0 … 100) → Empfindlichkeit des Decoders: 3 sehr empfindlich · 2 empfindlich · 1 normal · 0 robust."""
    s = float(sperre)
    return 3 if s < 10 else 2 if s < 25 else 1 if s < 60 else 0


class CwEmpfang:
    """Empfänger wie die anderen Schreib-Betriebsarten: ton() liefert den neu gelesenen Text."""

    def __init__(self, art, f, sperre, log=print):
        self.art = art
        self.log = log
        self.f = float(f)               # Tonhöhe, auf der gerade gelesen wird
        self.guete = 0.0
        self.wpm = 0.0                  # Tempo der Gegenstation (0 = noch nicht bekannt)
        self._soll = float(f)
        self._nachziehen = True
        self._sperre = None
        self._rest = np.zeros(0, dtype=np.int16)
        self.d = dxm_cw_decoder.Decoder(modus="eigen")
        self.sperre = sperre
        self._bereich()

    # ----- Einstellungen -----
    def _bereich(self):
        d = self.d
        von, bis = max(UNTEN, self._soll - FANG), min(OBEN, self._soll + FANG)
        if bis - von < 60.0:
            von, bis = max(UNTEN, min(von, OBEN - 60.0)), min(OBEN, max(bis, UNTEN + 60.0))
        d.bereiche_setzen(von, bis, d.wpm_min, d.wpm_max)
        d.mitte_setzen(self._soll)
        d.afc_setzen(self._nachziehen)

    @property
    def sperre(self):
        return self._sperre

    @sperre.setter
    def sperre(self, wert):
        if wert != self._sperre:
            self._sperre = wert
            self.d.empfindlichkeit_setzen(stufe(wert))

    @property
    def nachziehen(self):
        return self._nachziehen

    @nachziehen.setter
    def nachziehen(self, an):
        an = bool(an)
        if an != self._nachziehen:
            self._nachziehen = an
            self._bereich()
            if not an:
                self.d.pitch_setzen(self._soll, manuell=True)       # ohne Nachziehen: genau auf der Rx-Frequenz

    def frequenz(self, f):
        f = float(f)
        if abs(f - self._soll) < 0.5:
            return
        self._soll = f
        self._bereich()
        d = self.d
        if d.gefasst and d.anzahl_zeichen:
            # Die neue Station beginnt eine neue Zeile – vor dem, was gleich aus den letzten 2 s nachgelesen wird.
            # Ein Wort, das die bisherige Station in diesen 2 s erst angefangen hat, fällt weg (es bliebe ein Fetzen).
            jetzt = d.zz / dxm_cw_decoder.FS2
            ab = jetzt - len(d.roh) / float(dxm_cw_decoder.RATE)
            d.mischer.verwerfen_ab(ab, jetzt)
            d._ausgabe("\n", ab)
        # wie ein Klick in den Wasserfall: dorthin, die letzten 2 s werden gleich mit gelesen
        d.pitch_setzen(f, manuell=True)
        self.f = f

    # ----- Ton -----
    def ton(self, x):
        """Abtastwerte (int16, 12000 Hz) → neu gelesener Text."""
        if len(self._rest):
            x = np.concatenate((self._rest, np.asarray(x, dtype=np.int16)))
        else:
            x = np.asarray(x, dtype=np.int16)
        n = len(x) // STUECK * STUECK
        self._rest = x[n:].copy()
        if not n:
            return ""
        if not self._nachziehen and not self.d.gefasst:
            self.d.pitch_setzen(self._soll, manuell=True)
        aus = []
        for i in range(0, n, STUECK):
            aus.append(self.d.verarbeiten(x[i:i + STUECK]))
        z = self.d.zustand()
        self.f = float(z["pitch"]) if z["pitch"] else self._soll
        snr = z["snr"]
        self.guete = 0.0 if (snr is None or z["pitch"] is None) else float(max(0.0, min(100.0, 4.0 * snr)))
        self.wpm = float(z["wpm"] or 0.0)
        return "".join(aus)

    def schliessen(self):
        pass
