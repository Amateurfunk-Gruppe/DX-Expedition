# -*- coding: utf-8 -*-
"""Gemeinsames für Schreib-Betriebsarten, die ein Hilfsprogramm aus dem Ordner decoder rechnen lässt.

Das Hilfsprogramm läuft beim Empfang mit: Es bekommt den Ton in Rahmen (int32 Anzahl, danach so viele Abtastwerte
int16 bei 8000 Hz; Anzahl 0 = Ende, negative Anzahl = Einstellung) und meldet zeilenweise Zeichen („Z Code“) und
seinen Zustand („S …“). Hier steht, was dabei immer gleich ist: starten, füttern, mitlesen, neu starten, wenn es
stirbt, und das Umsetzen der Zeichen in Text.
"""
import os
import struct
import subprocess
import threading
import time

import numpy as np

from dxm_olivia import Herab, hinauf, RATE       # Abtastraten: 12000 → 8000 Hz (Empfang), 8000 → 48000 Hz (Senden)

KEIN_FENSTER = 0x08000000 if os.name == "nt" else 0


def sendesignal(programm, angaben, text, name, frist=120):
    """Das Hilfsprogramm einmal laufen lassen: Text hinein, Ton (float bei 8000 Hz) heraus."""
    r = subprocess.run([programm] + list(angaben), input=text.encode("latin-1", "replace"), capture_output=True,
                       timeout=frist, creationflags=KEIN_FENSTER)
    x = np.frombuffer(r.stdout[:len(r.stdout) // 4 * 4], dtype="<f4").astype(np.float64)
    if r.returncode or len(x) < RATE // 2:
        raise RuntimeError("%s: das Sendesignal ließ sich nicht erzeugen" % name)
    return x


class HilfsEmpfang:
    """Empfänger, der ein Hilfsprogramm mitlaufen lässt. ton(int16 bei 12000 Hz) aufrufen, so oft etwas da ist;
    zurück kommt der Text, der dazugekommen ist. Die Unterklasse liefert _aufruf() (Programm und Angaben) und
    _zeile(Felder) für jede Zeile des Hilfsprogramms."""

    name = "?"
    datei = "?"                                     # Name des Hilfsprogramms (für die Meldung, wenn es fehlt)

    def __init__(self, log=print):
        self.log = log
        self.guete = 0.0
        self.nachziehen = False
        self._herab = Herab()
        self._proc = None
        self._text = []
        self._schloss = threading.Lock()
        self._flucht = False                        # das nächste Zeichen gehört in die obere Hälfte (8 Bit)
        self._cr = 0                                # letztes Zeilenende-Zeichen (10 oder 13), sonst 0
        self._pause_bis = 0.0
        self._gemeldet = False

    # ----- von der Unterklasse -----
    def _aufruf(self):
        """[Programm, Angaben …] oder None, wenn das Hilfsprogramm fehlt."""
        raise NotImplementedError

    def _zeile(self, felder):
        raise NotImplementedError

    def _gestartet(self):
        """Nach jedem (Neu-)Start: Zustand des Mitlesens zurücksetzen."""

    # ----- Hilfsprogramm -----
    def _starten(self):
        aufruf = self._aufruf()
        if not aufruf or not os.path.isfile(aufruf[0]):
            if not self._gemeldet:
                self._gemeldet = True
                self.log("%s: decoder/%s fehlt – kein Empfang." % (self.name, self.datei))
            return
        try:
            self._proc = subprocess.Popen(aufruf, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                          stderr=subprocess.DEVNULL, creationflags=KEIN_FENSTER)
        except OSError as ex:
            self._proc = None
            self.log("%s: der Empfänger startet nicht (%s)." % (self.name, ex))
            self._pause_bis = time.time() + 30
            return
        self._gestartet()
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
            self.log("%s: der Empfänger wurde beendet, neuer Start" % self.name)

    def _lesen(self, p):
        try:
            for z in p.stdout or ():
                if p is not self._proc:
                    return
                t = z.split()
                if t:
                    try:
                        self._zeile(t)
                    except (ValueError, IndexError):
                        pass
        except (OSError, ValueError, RuntimeError):
            pass

    def _zeichen(self, codes, flucht=True):
        """Zeichen in Text umsetzen: Steuerzeichen fallen weg, Zeilenenden bleiben. flucht: wie fldigi bei MT63 und
        Olivia kündigt 127 ein Zeichen der oberen Hälfte an."""
        aus = []
        for c in codes:
            if flucht:
                if self._flucht:
                    c, self._flucht = (c & 127) + 128, False
                elif c == 127:
                    self._flucht = True
                    continue
            if c in (10, 13):                   # Zeilenende; das zweite Zeichen eines Paars (CR LF, LF CR) zählt nicht
                if self._cr and self._cr != c:
                    self._cr = 0
                else:
                    aus.append("\n")
                    self._cr = c
                continue
            self._cr = 0
            if 32 <= c < 256 and c != 127:
                aus.append(bytes([c]).decode("latin-1"))
        if aus:
            with self._schloss:
                self._text.append("".join(aus))

    # ----- vom Programm -----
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
