# -*- coding: utf-8 -*-
"""MFSK, THOR und DominoEX: Sendesignal und Empfang.

Alle drei senden immer nur einen Ton, der im Takt zwischen vielen eng benachbarten Tonhöhen springt.
– MFSK16 (Murray Greenman ZL1BPU, 1999): 16 Töne in rund 320 Hz, dazu eine Fehlerkorrektur. Sehr sicher bei
  Schwund und Echo auf Kurzwelle, verlangt aber genaues Abstimmen (wenige Hz).
– DominoEX (ZL1BPU, 2005): 18 Töne; die Nachricht steckt im Abstand zum vorigen Ton, nicht in der Tonhöhe selbst.
  Deshalb verzeiht es Abstimmfehler und Drift. Ohne Fehlerkorrektur.
– THOR (2008): DominoEX mit Fehlerkorrektur – die Abstimm-Gutmütigkeit von DominoEX, die Sicherheit von MFSK.
Die Zahl hinter dem Namen ist die Geschwindigkeit (Tonschritte je Sekunde); beide Seiten müssen dieselbe einstellen.

Gerechnet wird im Hilfsprogramm decoder/dxm_fldigi – es enthält die Betriebsarten so, wie sie im Quelltext von
fldigi stehen. Eingebaut sind die Spielarten, die fldigi mit 8000 Hz rechnet; die mit 11025 Hz (5, 11, 22) fehlen.
Hier stehen die Anbindung und die Rauschsperre.
"""
import os
import struct

import numpy as np

import dxm_modi
from dxm_hilfsmodem import HilfsEmpfang, hinauf, sendesignal

ARTEN = {"MFSK": ("8", "16", "32", "64"), "THOR": ("4", "8", "16"), "DOMINOEX": ("4", "8", "16")}
VORGABE = {"MFSK": "16", "THOR": "16", "DOMINOEX": "16"}
MITTE = 1500                    # Mitte des Signals im Ton (Hz): Arbeitsfrequenz + 1500 Hz
STX, EOT = 2, 4                 # fldigi und dieses Programm rahmen jede Sendung: Anfangszeichen … Endezeichen

# Signalanzeige (0…100, wie in fldigi) – gemessen:
#   MFSK:     Rauschen bis 20 · Text an der Grenze ab 25
#   THOR:     Rauschen im Mittel 20, einzelne Ausschläge bis 55 · Text an der Grenze ab 25
#   DominoEX: Rauschen meist 0, einzelne Ausschläge bis 75 · Text ab 5, am Anfang einer Sendung auch bei starkem
#             Signal nur 5 bis 20 (die Anzeige steigt langsam)
# Daraus je Familie drei Schwellen als Anteil der Rauschsperre:
#   tief – gilt innerhalb einer Sendung (nach dem Anfangszeichen)
#   hoch – muss einige Sekunden gehalten werden, wenn das Anfangszeichen fehlt
#   vor  – ab hier wird vorgemerkt, was vor dem Öffnen kam (DominoEX: der Anfang einer Sendung mit schwacher Anzeige)
_SCHWELLEN = {"MFSK": (0.8, 0.8, 0.8), "THOR": (0.83, 1.5, 0.83), "DOMINOEX": (0.2, 0.2, 0.07)}


def exe():
    """Pfad des Hilfsprogramms oder leer, wenn es fehlt."""
    p = dxm_modi.programm("dxm_fldigi")
    return p if p and os.path.isfile(p) else ""


def art_pruefen(mode, art):
    return art if art in ARTEN.get(mode, ()) else VORGABE.get(mode, "16")


def schwellen(mode, sperre):
    """Rauschsperre (0…90) → (tief, hoch, vor) der Signalanzeige. 0 = alles ausgeben."""
    tief, hoch, vor = _SCHWELLEN.get(mode, (0.8, 0.8, 0.8))
    return (0.0, 0.0, 0.0) if sperre <= 0 else (tief * sperre, min(95.0, hoch * sperre), vor * sperre)


def sendetext(text):
    import dxm_textmodem
    t = " ".join(dxm_textmodem.ohne_umlaute(text).split())
    return "".join(c for c in t if 32 <= ord(c) < 127)


def welle(mode, art, text, f0):
    """(gesendeter Text, Ton float32 bei 48000 Hz, Amplitude 1). fldigi setzt Vorlauf, Anfangs- und Endezeichen
    selbst davor und dahinter."""
    programm = exe()
    if not programm:
        raise RuntimeError("Senden in %s braucht decoder/dxm_fldigi.exe" % mode)
    t = sendetext(text)
    # DominoEX hat keine Fehlerkorrektur, und jeder Empfänger braucht am Anfang einer Sendung einen Augenblick,
    # bis er im Tritt ist: Die ersten Zeichen kommen oft falsch an. Drei Leerzeichen fangen das ab.
    vorweg = "   " if mode == "DOMINOEX" else ""
    x = sendesignal(programm, ["tx", mode + art_pruefen(mode, art), "%.1f" % float(f0)], vorweg + t, mode)
    y = hinauf(x)
    spitze = float(np.max(np.abs(y)))
    return t, (y / spitze).astype(np.float32) if spitze > 0 else y


class FldigiEmpfang(HilfsEmpfang):
    """Empfänger für MFSK, THOR oder DominoEX. f: Mitte des Signals im Ton (Hz).

    Rauschsperre: Diese Empfänger geben immer Zeichen aus, auch im Rauschen. Gezeigt wird
    – was zwischen Anfangs- und Endezeichen einer Sendung steht; der Zeichensalat davor (Anlauf) und danach
      (Nachlauf) fällt weg. In den ersten Sekunden nach dem Anfangszeichen zählt die Signalanzeige nicht (sie
      steigt bei DominoEX nur langsam), danach muss sie über der Schwelle bleiben;
    – ohne Anfangszeichen (mitten in eine Sendung geraten, oder es ging verloren): Text, sobald die Anzeige vier
      Sekunden und zwölf Zeichen lang deutlich war. Er erscheint dann mit dieser Verspätung samt dem, was
      unmittelbar davor vorgemerkt wurde. Kommt vorher schon das Endezeichen, erscheint das Gesammelte sofort.
    DominoEX hat keine Fehlerkorrektur: Dort entsteht das Anfangszeichen auch im Rauschen öfter zufällig und gilt
    deshalb nur, wenn der Wagenrücklauf davor steht, mit dem jede Sendung beginnt."""

    datei = "dxm_fldigi"
    HALTEN_S = 4.0
    HALTEN_Z = 12
    ABRISS = 6                  # so viele Zeichen hintereinander unter der Schwelle: die Sendung ist weg
    ENDE_Z = 5                  # so viele deutliche Zeichen vor einem Endezeichen gelten als Text
    RUHE_S = 1.5                # so lange nach einem Endezeichen gilt kein Anfangszeichen (Zeichensalat im Nachlauf)
    GNADE_S = 6.0               # so lange nach dem Anfangszeichen zählt die Anzeige nicht
    MERKEN = 80                 # höchstens so viele Zeichen werden vorgemerkt

    def __init__(self, mode, art, f=MITTE, sperre=30, log=print):
        super().__init__(log)
        self.mode = self.name = mode
        self.art = art_pruefen(mode, art)
        self.f_soll = self.f = float(f)
        self.sperre = int(sperre)
        self.anzeige = 0.0
        self._wartend = []
        self._zustand_neu()
        self._starten()

    def _zustand_neu(self):
        self._zustand = "zu"        # zu · rahmen (nach Anfangszeichen) · offen (ohne) · nachlauf (nach Endezeichen)
        self._gehalten = []         # vorgemerkt: saubere Zeichen mit wenigstens schwacher Anzeige
        self._stark = 0             # davon zuletzt hintereinander mit deutlicher Anzeige
        self._seit = 0.0            # Zeit des ersten deutlichen Zeichens
        self._anfang = -1e9         # Zeit des Anfangszeichens
        self._unter = 0
        self._hoch = None           # erstes Byte eines Zwei-Byte-Zeichens (UTF-8)
        self._vorher = 0            # das Zeichen davor
        self._ende_zeit = getattr(self, "_ende_zeit", -1e9)      # Zeit des letzten Endezeichens

    def _aufruf(self):
        programm = exe()
        return [programm, "rx", self.mode + self.art, "%.1f" % self.f_soll] if programm else None

    def _gestartet(self):
        self._wartend = []
        self._zustand_neu()

    def _zeile(self, t):
        if t[0] == b"Z" and len(t) == 2:
            self._wartend.append(int(t[1]))
        elif t[0] == b"S" and len(t) >= 4:
            g, f, zeit = float(t[1]), float(t[2]), float(t[3]) / 8000.0
            self.anzeige = g
            tief, hoch, vor = schwellen(self.mode, self.sperre)
            # Anzeige passend zur Rauschsperre: bei „tief“ steht sie auf dem Wert des Reglers
            self.guete = float(min(100.0, g * self.sperre / tief)) if tief > 0 else float(min(100.0, g))
            if g >= max(tief, 1.0):
                self.f = f
            codes, self._wartend = self._wartend, []
            for c in codes:
                self._eines(c, g, zeit, tief, hoch, vor)

    def _eines(self, c, g, zeit, tief, hoch, vor):
        if self.sperre <= 0:
            self._zeigen([c])
            return
        z = self._zustand
        vorher, self._vorher = self._vorher, c
        if (c == STX and g >= tief and (self.mode != "DOMINOEX" or vorher == 13)
                and zeit - self._ende_zeit >= self.RUHE_S):
            self._zustand_neu()
            self._zustand, self._anfang, self._vorher = "rahmen", zeit, c
            return
        if z in ("rahmen", "offen"):
            if c == EOT:
                self._zustand_neu()
                self._zustand, self._ende_zeit = "nachlauf", zeit
                return
            if g < tief and zeit - self._anfang > self.GNADE_S:
                self._unter += 1
                if self._unter >= self.ABRISS:
                    self._zustand_neu()
                return
            self._unter = 0
            self._zeigen([c])
            return
        if z == "nachlauf":
            if g < tief:
                self._zustand_neu()
            return
        # zu: ohne Anfangszeichen nur, was sich einige Sekunden lang deutlich hält und nach Text aussieht
        if c == EOT and vorher == 13 and self._stark > self.ENDE_Z and g >= tief:
            self._zeigen(self._gehalten)            # Endezeichen nach sauberem Text: kurze Sendung, Anfang verpasst
            self._zustand_neu()
            self._zustand, self._ende_zeit = "nachlauf", zeit
            return
        if g < vor or not (32 <= c < 127 or c in (10, 13)):
            self._gehalten, self._stark = [], 0
            return
        self._gehalten = (self._gehalten + [c])[-self.MERKEN:]
        if g >= hoch:
            if self._stark == 0:
                self._seit = zeit
            self._stark += 1
            if self._stark >= self.HALTEN_Z and zeit - self._seit >= self.HALTEN_S:
                self._zustand = "offen"
                self._zeigen(self._gehalten)
                self._gehalten, self._stark, self._unter = [], 0, 0
        else:
            self._stark = 0

    def _zeigen(self, codes):
        """Zeichen über 127 kommen von fldigi als UTF-8 (zwei Bytes für Umlaute); einzelne hohe Bytes sind Salat."""
        aus = []
        for c in codes:
            if self._hoch is not None:
                erst, self._hoch = self._hoch, None
                if 0x80 <= c <= 0xBF:
                    aus.append(((erst & 0x1F) << 6) | (c & 0x3F))
                    continue
            if 0xC2 <= c <= 0xC3:               # Anfang eines Zeichens bis U+00FF
                self._hoch = c
            elif c < 127:
                aus.append(c)
        self._zeichen(aus, flucht=False)

    def frequenz(self, f):
        """Neue Mitte an das Hilfsprogramm geben."""
        if abs(float(f) - self.f_soll) > 0.05:
            self.f_soll = self.f = float(f)
            self._schreiben(struct.pack("<ii", -1, int(round(self.f_soll * 10))))
            self._zustand_neu()
