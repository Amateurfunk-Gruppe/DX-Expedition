# -*- coding: utf-8 -*-
"""Olivia und Contestia: Sendesignal und Empfang.

Olivia (Pawel Jalocha, 2003/2004) ist ein Schreibverfahren für sehr schwache und gestörte Signale: Ein Ton aus 4 bis 32
springt im Takt. Ein Block aus 64 Tonschritten (bei 8/250 rund zwei Sekunden) trägt wenige Zeichen, gesichert mit
einem Walsh-Hadamard-Code. Gelesen wird noch deutlich unter dem Rauschen – dafür ist es langsam, und der Text
erscheint erst einige Sekunden, nachdem er gesendet wurde. Contestia ist die schnellere Abwandlung (Nick Fedoseev,
UT2UZ): halb so lange Blöcke, nur Großbuchstaben, gut doppelt so schnell, dafür einige dB weniger Reichweite.

Die Spielart nennt Töne und Bandbreite: „8/250“ = 8 Töne in 250 Hz. Beide Seiten müssen dieselbe einstellen.

Gerechnet wird im Hilfsprogramm decoder/dxm_olivia – es enthält die Bibliothek von Pawel Jalocha so, wie sie im
Quelltext von fldigi liegt, und stellt sie ein wie fldigi. Hier stehen nur die Anbindung und das Umsetzen der
Abtastrate (das Hilfsprogramm arbeitet mit 8000 Hz, der Empfang liefert 12000 Hz, gesendet wird mit 48000 Hz).
"""
import os
import struct
import subprocess
import threading
import time

import numpy as np

import dxm_modi

RATE_RX = 12000
RATE_TX = 48000
RATE = 8000                     # Abtastrate des Hilfsprogramms

ARTEN = {"OLIVIA": ("4/125", "4/250", "8/250", "8/500", "16/500", "16/1000", "32/1000"),
         "CONTESTIA": ("4/125", "4/250", "8/250", "4/500", "8/500", "16/500", "8/1000", "16/1000", "32/1000")}
VORGABE = {"OLIVIA": "8/250", "CONTESTIA": "4/250"}
MITTE = 1500                    # übliche Mitte des Signals im Ton (Hz): Arbeitsfrequenz + 1500 Hz

# Signalanzeige des Empfängers (Verhältnis Signal zu Rauschen nach der Blockauswertung):
#   Rauschen allein rund 2,8 · lesbares Signal 4 bis 11, gleich wie stark es ist
#   Ausreißer im Rauschen: sehr große Werte oder keine Zahl – was dabei herauskommt, ist Zeichensalat
SNR_HOECHST = 15.0


def exe():
    """Pfad des Hilfsprogramms oder leer, wenn es fehlt."""
    p = dxm_modi.programm("dxm_olivia")
    return p if p and os.path.isfile(p) else ""


def art_pruefen(mode, art):
    """Spielart, die es für die Betriebsart gibt (sonst die Vorgabe)."""
    return art if art in ARTEN.get(mode, ()) else VORGABE.get(mode, "8/250")


def _angaben(mode, art):
    toene, breite = art_pruefen(mode, art).split("/")
    return ["contestia" if mode == "CONTESTIA" else "olivia", toene, breite]


def schwelle(sperre):
    """Rauschsperre (0…90) → Schwelle des Empfängers. 0 = alles ausgeben. Ab Werk (30) gilt 3,4: gemessen kam
    damit in 20 Minuten Rauschen kein Zeichen, bei 3,3 kamen einzelne, bei 3,2 über hundert."""
    return 0.0 if sperre <= 0 else 3.0 + sperre / 75.0


def guete(snr):
    """Signalanzeige 0…100 aus dem Verhältnis Signal zu Rauschen – passend zur Rauschsperre."""
    if not (snr == snr) or snr > SNR_HOECHST:       # keine Zahl oder Ausreißer
        return 0.0
    return float(min(100.0, max(0.0, (snr - 3.0) * 75.0)))


def sendetext(mode, text):
    """Der Text, wie er hinausgeht. Contestia kennt nur Großbuchstaben."""
    import dxm_textmodem
    t = " ".join(dxm_textmodem.ohne_umlaute(text).split())
    t = "".join(c for c in t if 32 <= ord(c) < 127)
    return t.upper() if mode == "CONTESTIA" else t


# --------------------------------------------------------------------------- Abtastraten
def _tiefpass(grenze, rate, laenge, gewinn=1.0):
    n = np.arange(laenge) - (laenge - 1) / 2.0
    h = np.sinc(2.0 * grenze / rate * n) * np.blackman(laenge)
    return h / h.sum() * gewinn


class Herab:
    """12000 → 8000 Hz für fortlaufenden Ton: auf 24000 Hz (Nullen dazwischen), Tiefpass, jeder dritte Wert."""

    def __init__(self):
        self.h = _tiefpass(3600.0, 24000.0, 95, 2.0)
        self.rest = np.zeros(len(self.h) - 1)
        self.ab = 0                                 # Ort des nächsten Werts im laufenden Stück

    def lauf(self, x):
        if len(x) == 0:
            return np.zeros(0)
        u = np.zeros(2 * len(x))
        u[::2] = x
        z = np.concatenate([self.rest, u])
        y = np.convolve(z, self.h, mode="valid")
        self.rest = z[-(len(self.h) - 1):]
        aus = y[self.ab::3]
        self.ab = (self.ab - len(y)) % 3
        return aus


def hinauf(x, mal=6):
    """8000 → 48000 Hz für ein ganzes Sendesignal (im Frequenzbereich: nichts kommt dazu, nichts geht verloren)."""
    n = len(x)
    if n == 0:
        return np.zeros(0, np.float32)
    lang = 1 << int(np.ceil(np.log2(n + 512)))      # mit Stille auffüllen: schnelle Transformation, kein Umlauf
    spektrum = np.fft.rfft(np.concatenate([x, np.zeros(lang - n)]))
    voll = np.zeros(lang * mal // 2 + 1, dtype=complex)
    voll[:len(spektrum)] = spektrum
    return (np.fft.irfft(voll, lang * mal)[:n * mal] * mal).astype(np.float32)


# --------------------------------------------------------------------------- Senden
def welle(mode, art, text, f0):
    """(gesendeter Text, Ton float32 bei 48000 Hz, Amplitude 1). Vor und nach dem Text je eine Sekunde Start- und
    Endtöne an den Rändern des Signals, wie fldigi sie sendet – daran stimmt die Gegenstation ab."""
    programm = exe()
    if not programm:
        raise RuntimeError("Senden in %s braucht decoder/dxm_olivia.exe" % mode)
    t = sendetext(mode, text)
    ende = "\r" if mode == "CONTESTIA" else "\n"    # Contestia überträgt nur den Wagenrücklauf
    r = subprocess.run([programm, "tx"] + _angaben(mode, art) + ["%.1f" % float(f0), "1"], input=(t + ende).encode("latin-1"),
                       capture_output=True, timeout=120, creationflags=0x08000000 if os.name == "nt" else 0)
    x = np.frombuffer(r.stdout, dtype="<f4").astype(np.float64)
    if r.returncode or len(x) < RATE:
        raise RuntimeError("%s: das Sendesignal ließ sich nicht erzeugen" % mode)
    y = hinauf(x)
    spitze = float(np.max(np.abs(y)))
    return t, (y / spitze).astype(np.float32) if spitze > 0 else y


# --------------------------------------------------------------------------- Empfang
class OliviaEmpfang:
    """Empfänger für Olivia oder Contestia. ton(int16 bei 12000 Hz) aufrufen, so oft etwas da ist; zurück kommt der
    Text, der dazugekommen ist. f: Mitte des Signals im Ton (Hz). Der Empfänger findet ein Signal, das bis zu acht
    Tonabstände daneben liegt, von selbst."""

    def __init__(self, mode, art, f=MITTE, sperre=30, log=print):
        self.mode, self.art = mode, art_pruefen(mode, art)
        self.f_soll = self.f = float(f)
        self.sperre = int(sperre)
        self.nachziehen = False
        self.guete = 0.0
        self.snr = 0.0
        self.log = log
        self._herab = Herab()
        self._proc = None
        self._sperre_gesendet = None
        self._text = []
        self._schloss = threading.Lock()
        self._flucht = False                        # das nächste Zeichen gehört in die obere Hälfte (8 Bit)
        self._ende = False                          # zuletzt kam ein Block mit Füllzeichen: Ende oder Schreibpause
        toene, breite = (int(v) for v in self.art.split("/"))
        self._blockdauer = (32 if mode == "CONTESTIA" else 64) * toene / float(breite)      # Sekunden je Block
        self._ruhe = 1e9                            # Sekunden Ton seit dem letzten angenommenen Block
        self._gehalten = None                       # erster Block nach einer Pause, noch nicht gezeigt
        self._snr_vorher = 0.0
        self._cr = False
        self._pause_bis = 0.0
        self._gemeldet = False
        self._starten()

    # ----- Hilfsprogramm -----
    def _starten(self):
        programm = exe()
        if not programm or not os.path.isfile(programm):
            if not self._gemeldet:
                self._gemeldet = True
                self.log("%s: decoder/dxm_olivia fehlt – kein Empfang." % self.mode)
            return
        try:
            self._proc = subprocess.Popen([programm, "rx"] + _angaben(self.mode, self.art)
                                          + ["%.1f" % self.f_soll, "%.2f" % schwelle(self.sperre)],
                                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                          creationflags=0x08000000 if os.name == "nt" else 0)
        except OSError as ex:
            self._proc = None
            self.log("%s: der Empfänger startet nicht (%s)." % (self.mode, ex))
            self._pause_bis = time.time() + 30
            return
        self._sperre_gesendet = self.sperre
        threading.Thread(target=self._lesen, args=(self._proc,), daemon=True).start()

    def _schreiben(self, daten):
        p = self._proc
        if p is None:
            if time.time() >= self._pause_bis:
                self._pause_bis = time.time() + 5   # nicht in jedem Augenblick neu versuchen
                self._starten()
            return
        try:
            p.stdin.write(daten)
            p.stdin.flush()
        except (OSError, ValueError):
            self._proc = None
            self._pause_bis = time.time() + 1
            self.log("%s: der Empfänger wurde beendet, neuer Start" % self.mode)

    def _lesen(self, p):
        """Zeilen des Hilfsprogramms: „Z Code“ je Zeichen, danach „S Signal/Rauschen Ablage Abtastwerte“. Ein Schub
        Zeichen gilt nur, wenn die Signalanzeige dazu glaubwürdig ist."""
        wartend = []
        try:
            for z in p.stdout or ():
                t = z.split()
                if len(t) == 2 and t[0] == b"Z":
                    wartend.append(int(t[1]))
                elif len(t) >= 3 and t[0] == b"S":
                    try:
                        snr, ablage = float(t[1]), float(t[2])
                    except ValueError:
                        continue
                    if p is not self._proc:
                        return
                    self.snr = snr
                    self.guete = guete(snr)
                    gut = snr == snr and snr <= SNR_HOECHST
                    if gut and self.guete > 0:
                        self.f = self.f_soll + ablage
                    if wartend:
                        self._schub(wartend, snr, gut)
                        wartend = []
                    else:
                        self._ruhe += 0.5               # eine Zustandszeile ohne Zeichen = eine halbe Sekunde Ton
                        if self._gehalten is not None and self._ruhe >= 2.5 * self._blockdauer:
                            self._zeichen(self._gehalten)       # es kam nichts mehr nach: zeigen
                            self._gehalten = None
        except (OSError, ValueError, RuntimeError):
            pass

    def _schub(self, codes, snr, gut):
        """Ein Block Zeichen mit der Signalanzeige dazu. Verworfen wird
        – was unter der Rauschsperre liegt oder bei einem Ausreißer der Anzeige entstand (Zeichensalat im Rauschen),
        – der Nachlauf einer Sendung: Nach ihrem Ende zeigt der Empfänger noch einige Blöcke lang ein Signal an, weil
          er über mehrere Blöcke mittelt, und liest in dieser Zeit nur Rauschen. Das Ende erkennt man am Füllzeichen
          (0) im letzten Block; fällt die Anzeige danach von Block zu Block, ist es der Nachlauf. Bleibt sie stehen,
          macht die Gegenstation nur eine Schreibpause – dann geht es weiter. Füllt der Text den letzten Block
          genau aus, fehlt das Füllzeichen; dann verrät sich der Nachlauf durch Steuerzeichen, die in einem Text
          nicht vorkommen, bei fallender Anzeige."""
        if self.sperre <= 0:
            self._zeichen(codes)
            return
        annehmen = gut and snr >= schwelle(self.sperre)
        faellt = snr < 0.93 * self._snr_vorher
        if annehmen and faellt and any(0 < c < 32 and c not in (8, 9, 10, 13) for c in codes):
            self._ende = True
        if annehmen and self._ende:
            if faellt:
                annehmen = False
            else:
                self._ende = False
        if annehmen:
            # Anfang einer Sendung: fldigi und dieses Programm schicken ein Füllzeichen voraus. Der Block davor
            # ist der Anlauf des Empfängers im Rauschen – er wird zurückgehalten und fällt weg, wenn der nächste
            # mit dem Füllzeichen beginnt. Sonst erscheint er einen Block später.
            if self._gehalten is not None:
                if codes[0] != 0:
                    self._zeichen(self._gehalten)
                self._gehalten = None
                self._zeichen(codes)
            elif self._ruhe >= 2.5 * self._blockdauer and codes[0] != 0:
                self._gehalten = list(codes)
            else:
                self._zeichen(codes)
            self._ruhe = 0.0
            if codes[-1] == 0:
                self._ende = True
        if gut:
            self._snr_vorher = snr

    def _zeichen(self, codes):
        """Wie fldigi: 127 kündigt ein Zeichen der oberen Hälfte an; Steuerzeichen fallen weg, Zeilenenden bleiben."""
        aus = []
        for c in codes:
            if self._flucht:
                c, self._flucht = c + 128, False
            elif c == 127:
                self._flucht = True
                continue
            if c in (10, 13):
                if not (c == 10 and self._cr):
                    aus.append("\n")
                self._cr = c == 13
                continue
            self._cr = False
            if c >= 32:
                aus.append(bytes([c]).decode("latin-1"))
        if aus:
            with self._schloss:
                self._text.append("".join(aus))

    # ----- vom Programm -----
    def frequenz(self, f):
        """Neue Mitte und/oder neue Rauschsperre an das Hilfsprogramm geben."""
        neu = abs(float(f) - self.f_soll) > 0.05
        if neu:
            self.f_soll = self.f = float(f)
        if neu or self.sperre != self._sperre_gesendet:
            self._sperre_gesendet = self.sperre
            self._schreiben(struct.pack("<iii", -1, int(round(self.f_soll * 10)), int(round(schwelle(self.sperre) * 10))))

    def ton(self, x):
        y = self._herab.lauf(np.asarray(x, dtype=np.float64))
        if len(y):
            w = np.clip(np.round(y), -32767, 32767).astype("<i2")
            self._schreiben(struct.pack("<i", len(w)) + w.tobytes())
        with self._schloss:
            t, self._text = "".join(self._text), []
        return t

    def schliessen(self):
        p, self._proc = self._proc, None
        if p is not None:
            try:
                p.stdin.write(struct.pack("<i", 0))
                p.stdin.close()
                p.wait(timeout=2)
            except (OSError, ValueError, subprocess.TimeoutExpired):
                try:
                    p.kill()
                except OSError:
                    pass
