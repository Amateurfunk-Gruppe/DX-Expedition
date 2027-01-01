# -*- coding: utf-8 -*-
"""MT63: Sendesignal und Empfang.

MT63 (Pawel Jalocha, SP9VRC, 1998) verteilt jeden Buchstaben auf 64 Träger nebeneinander und über mehrere Sekunden
hintereinander. Fällt ein Teil des Bandes oder ein Stück der Zeit aus (Schwund, Knacken, ein Träger mittendrin),
bleibt der Text trotzdem lesbar. Dafür ist das Signal breit: 500, 1000 oder 2000 Hz. Es klingt wie Rauschen.
Die Gegenstation muss auf ein Achtel der Bandbreite genau abgestimmt sein (bei 500 Hz: ±62 Hz) – daneben liest
der Empfänger halbrichtige Zeichen.

Spielarten: Bandbreite und Verschachtelung – „1000L“ = 1000 Hz, lang. Schnell sind sie alle: 5 Zeichen je Sekunde
bei 500 Hz, 10 bei 1000 Hz, 20 bei 2000 Hz. „L“ (lang) verteilt jeden Buchstaben über doppelt so viel Zeit wie „S“
(kurz): sicherer bei Schwund, dafür erscheint der Text später (bei 1000L gut 6 Sekunden nach dem Senden).
Beide Seiten müssen dieselbe Spielart einstellen.

Gerechnet wird im Hilfsprogramm decoder/dxm_mt63 – es enthält den MT63-Kern von Pawel Jalocha so, wie er im
Quelltext von fldigi liegt, und stellt ihn ein wie fldigi. Hier stehen die Anbindung und die Rauschsperre.
"""
import os
import struct

import numpy as np

import dxm_modi
from dxm_hilfsmodem import HilfsEmpfang, hinauf, sendesignal, RATE

ARTEN = ("500S", "500L", "1000S", "1000L", "2000S", "2000L")
VORGABE = "500L"                # passt in die Abschnitte der Bandpläne für schmale Digimodes (500 Hz)
MITTE = 1500                    # Mitte des Signals im Ton (Hz): Arbeitsfrequenz + 1500 Hz
STARTTOENE = 2.0                # Sekunden: zwei Töne an den Rändern des Signals, daran stimmt die Gegenstation ab
TON_PEGEL = 0.8                 # Pegel der Starttöne, wie fldigi
VORLAUF_KURZ = 16               # Füllzeichen vor dem Text in den kurzen Spielarten (S), siehe vorlauf()

# Signalanzeige des Empfängers (Verhältnis Signal zu Rauschen nach der Fehlerkorrektur):
#   Rauschen allein 2,7 bis 3,3 (in einer Stunde nie über 3,31) · Text an der Grenze 4 bis 6 · guter Text über 10
# Der Empfänger gibt immer Zeichen aus, auch im Rauschen – ohne Rauschsperre läuft Zeichensalat durch.
SNR_RAUSCHEN = 3.0
SNR_SICHER = 5.0                # ab hier gilt auch ein einzelnes Zeichen zwischen Füllzeichen als Text


def exe():
    """Pfad des Hilfsprogramms oder leer, wenn es fehlt."""
    p = dxm_modi.programm("dxm_mt63")
    return p if p and os.path.isfile(p) else ""


def art_pruefen(art):
    return art if art in ARTEN else VORGABE


def _angaben(art):
    a = art_pruefen(art)
    return [a[:-1], "1" if a.endswith("L") else "0"]


def zeichen_je_sekunde(art):
    return int(art_pruefen(art)[:-1]) / 100.0


def verschachtelung(art):
    """So viele Zeichen lang ist jeder Buchstabe verteilt (32 kurz, 64 lang)."""
    return 64 if art_pruefen(art).endswith("L") else 32


def vorlauf(art):
    """So viele Füllzeichen gehen dem Text voraus. Der Empfänger braucht nach den Starttönen einige Zeichen lang
    Daten, bis er eingerastet ist. In den langen Spielarten (L) ist jeder Buchstabe über so viel Zeit verteilt,
    dass das nichts ausmacht. In den kurzen (S) gehen kurze Durchgänge sonst oft ganz verloren (gemessen bei
    1000S: „73“ kam ohne Vorlauf in 4 von 8 Fällen an, mit Vorlauf in 7 von 8). Füllzeichen zeigt kein Empfänger an."""
    return 0 if art_pruefen(art).endswith("L") else VORLAUF_KURZ


def schwelle(sperre):
    """Rauschsperre (0…90) → Schwelle der Signalanzeige. 0 = alles ausgeben. Ab Werk (30) gilt 3,6."""
    return 0.0 if sperre <= 0 else SNR_RAUSCHEN + sperre / 50.0


def guete(snr):
    """Signalanzeige 0…100 – passend zur Rauschsperre."""
    if not (snr == snr):
        return 0.0
    return float(min(100.0, max(0.0, (snr - SNR_RAUSCHEN) * 50.0)))


def sendetext(text):
    import dxm_textmodem
    t = " ".join(dxm_textmodem.ohne_umlaute(text).split())
    return "".join(c for c in t if 32 <= ord(c) < 127)


def dauer(art, text):
    """Sekunden Sendung für den Text: Starttöne, Text, Auslauf der Verschachtelung."""
    return STARTTOENE + (vorlauf(art) + len(sendetext(text)) + 1 + verschachtelung(art)) / zeichen_je_sekunde(art)


def welle(art, text, f0):
    """(gesendeter Text, Ton float32 bei 48000 Hz, Spitze 1). Vorweg zwei Sekunden Starttöne an den Rändern des
    Signals, wie fldigi sie sendet. Die Töne gehen mit 0,8 hinaus, die Daten bis zur Spitze 1 – ihr Mittelwert
    liegt trotzdem rund 13 dB darunter: 64 Träger zugleich, das ist bei MT63 so."""
    programm = exe()
    if not programm:
        raise RuntimeError("Senden in MT63 braucht decoder/dxm_mt63.exe")
    t = sendetext(text)
    x = sendesignal(programm, ["tx"] + _angaben(art) + ["%.1f" % float(f0), "%.1f" % STARTTOENE, str(vorlauf(art))],
                    t + "\n", "MT63")
    n_ton = int(RATE * STARTTOENE / 512) * 512          # so viele Werte lang sind die Starttöne
    daten = x[n_ton:]
    spitze = float(np.max(np.abs(daten))) if len(daten) else 0.0
    if spitze <= 0:
        raise RuntimeError("MT63: das Sendesignal ließ sich nicht erzeugen")
    y = hinauf(np.concatenate([x[:n_ton], daten / spitze]))
    return t, np.clip(y, -1.0, 1.0).astype(np.float32)


class Mt63Empfang(HilfsEmpfang):
    """Empfänger für MT63. f: Mitte des Signals im Ton (Hz). Der Empfänger findet ein Signal, das bis zu acht
    Trägerabstände daneben liegt (bei 1000 Hz sind das ±125 Hz), von selbst.

    Rauschsperre: Der Kern gibt zu jedem Zeichen an, wie deutlich es war. Gezeigt wird, was über der Schwelle
    liegt. Dazu kommen zwei Regeln aus dem Aufbau einer Sendung – vor und nach dem Text stehen Füllzeichen (0):
    – Anlauf: Öffnet die Sperre, werden die ersten Zeichen zurückgehalten. Folgt ein Füllzeichen, solange die
      Anzeige noch schwach ist, war es der Anlauf im Rauschen und fällt weg; kommen sechs Zeichen hintereinander
      oder ist die Anzeige deutlich, ist es Text und alles erscheint.
    – Nachlauf: Nach den Füllzeichen am Ende liest der Empfänger nur noch Rauschen, zeigt aber noch eine Weile ein
      Signal an, weil er mittelt. Fällt die Anzeige nach Füllzeichen, ist es der Nachlauf und wird verworfen.
      Bleibt sie stehen, macht die Gegenstation nur eine Schreibpause – dann geht es weiter."""

    name = "MT63"
    datei = "dxm_mt63"
    ANLAUF = 6                  # so viele Zeichen hintereinander gelten als Text
    NULLEN = 3                  # so viele Füllzeichen hintereinander gelten als Pause oder Ende

    def __init__(self, art=VORGABE, f=MITTE, sperre=30, log=print):
        super().__init__(log)
        self.art = art_pruefen(art)
        self.f_soll = self.f = float(f)
        self.sperre = int(sperre)
        self.snr = 0.0
        self.fest = False
        self._wartend = []
        self._zustand_neu()
        self._starten()

    def _zustand_neu(self):
        self._offen = False         # in dieser Öffnung ist schon Text erschienen
        self._gehalten = []         # Anlauf: Zeichen, die noch nicht gezeigt sind
        self._nullen = 0            # Füllzeichen hintereinander
        self._luecke = False        # nach Füllzeichen: Pause oder Ende?
        self._snr_text = 0.0        # Anzeige beim letzten gezeigten Zeichen
        self._nachlauf = False

    def _aufruf(self):
        programm = exe()
        return [programm, "rx"] + _angaben(self.art) + ["%.1f" % self.f_soll, "0"] if programm else None

    def _gestartet(self):
        self._wartend = []
        self._zustand_neu()

    def _zeile(self, t):
        if t[0] == b"Z" and len(t) == 2:
            self._wartend.append(int(t[1]))
        elif t[0] == b"S" and len(t) >= 5:
            snr, ablage, fest = float(t[1]), float(t[2]), t[4] == b"1"
            self.snr, self.fest = snr, fest
            self.guete = guete(snr)
            if fest and self.guete > 0:
                self.f = self.f_soll + ablage
            codes, self._wartend = self._wartend, []
            for c in codes:
                self._eines(c, snr)

    def _eines(self, c, snr):
        """Ein Zeichen mit der Signalanzeige dazu durch die Rauschsperre."""
        if self.sperre <= 0:
            if c >= 8:
                self._zeichen([c])
            return
        if not (snr == snr) or snr < schwelle(self.sperre):     # unter der Schwelle: zu
            self._zustand_neu()
            return
        if c == 0:
            self._nullen += 1
            if self._offen and self._nullen >= self.NULLEN:
                self._luecke = True
            if self._gehalten:                      # Anlauf: wenige Zeichen vor einem Füllzeichen
                if snr >= SNR_SICHER:
                    self._offen = True
                    self._zeigen(self._gehalten, snr)
                self._gehalten = []
            return
        if c < 8:
            return
        self._nullen = 0
        if self._luecke or self._nachlauf:
            # Die Anzeige fällt: Nachlauf. Bei starkem Signal schwankt sie von selbst um ein Fünftel – dort gilt
            # erst ein Abfall auf drei Fünftel.
            if snr < (0.85 if self._snr_text < 12.0 else 0.6) * self._snr_text:
                self._nachlauf = True
                self._luecke = False
                return
            self._luecke = self._nachlauf = False
        if self._offen:
            self._zeigen([c], snr)
            return
        self._gehalten.append(c)
        if len(self._gehalten) >= self.ANLAUF:
            self._offen = True
            self._zeigen(self._gehalten, snr)
            self._gehalten = []

    def _zeigen(self, codes, snr):
        self._snr_text = snr
        self._zeichen(codes)

    def frequenz(self, f):
        """Neue Mitte an das Hilfsprogramm geben."""
        if abs(float(f) - self.f_soll) > 0.05:
            self.f_soll = self.f = float(f)
            self._schreiben(struct.pack("<ii", -1, int(round(self.f_soll * 10))))
            self._zustand_neu()
