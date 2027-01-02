# -*- coding: utf-8 -*-
"""Reverse Beacon Network: weltweit verteilte Skimmer melden, welche Station sie gerade in CW hören.
Die Meldungen kommen als Textzeilen über eine Telnet-Verbindung (telnet.reversebeacon.net, Port 7000):

    DX de DL8TG-#:    14014.0  UD4D           CW    13 dB  31 WPM  CQ      1135Z

Hier wird nur gelesen – das Programm meldet selbst nichts dorthin."""
import os
import re
import socket
import threading
import time

from PyQt5.QtCore import QObject, pyqtSignal

ADRESSE = "telnet.reversebeacon.net:7000"
MUSTER = re.compile(r"^DX de\s+(\S+?):\s+(\d+(?:\.\d+)?)\s+(\S+)\s+(\S+)\s+(-?\d+)\s*dB\s+(\d+)\s*(?:WPM|BPS)\s*(.*?)\s*(\d{4})Z")
STILLE = 180.0             # s ohne eine Zeile: Verbindung neu aufbauen
PAUSE = 30.0               # s bis zum nächsten Versuch nach einem Fehler


def ohne_zusatz(call):
    """DL8TG-# → DL8TG, W3OA-1-# → W3OA; DN9REH/P → DN9REH (für den Vergleich mit dem eigenen Rufzeichen)."""
    c = (call or "").upper().strip()
    c = re.sub(r"(-\d+)?-#$", "", c)
    return c


def stamm(call):
    teile = [t for t in ohne_zusatz(call).split("/") if t]
    return max(teile, key=len) if teile else ""


def spot_auswerten(zeile):
    """Eine Meldungszeile → {spotter, khz, call, mode, db, wpm, art} oder None."""
    m = MUSTER.match((zeile or "").strip())
    if not m:
        return None
    try:
        return {"spotter": ohne_zusatz(m.group(1)), "khz": float(m.group(2)), "call": m.group(3).upper(),
                "mode": m.group(4).upper(), "db": int(m.group(5)), "wpm": int(m.group(6)),
                "art": m.group(7).strip().upper(), "t": time.time()}
    except ValueError:
        return None


class Rbn(QObject):
    neu = pyqtSignal(list)               # neue Meldungen (schon gefiltert), alle 2 s gebündelt
    stand = pyqtSignal(str)              # "verbunden", "getrennt", oder Fehlertext

    def __init__(self, rufzeichen):
        super().__init__()
        self.rufzeichen = rufzeichen     # Funktion, die das eigene Rufzeichen liefert
        self.ein = False
        self.bereich = None              # (von kHz, bis kHz): nur dieses Band wird behalten
        self.thread = None
        self.sock = None
        self.zeilen = 0

    def bereich_setzen(self, von_khz, bis_khz):
        self.bereich = (float(von_khz), float(bis_khz)) if von_khz and bis_khz else None

    def an(self, ein):
        ein = bool(ein)
        if ein == self.ein:
            return
        self.ein = ein
        if ein:
            self.thread = threading.Thread(target=self._lauf, daemon=True, name="CW-RBN")
            self.thread.start()
        else:
            s = self.sock
            if s is not None:
                try:
                    s.close()
                except Exception:
                    pass
            self.stand.emit("getrennt")

    def _behalten(self, sp, mein):
        if sp["mode"] != "CW":
            return False
        if mein and stamm(sp["call"]) == mein:
            return True
        b = self.bereich
        return b is not None and b[0] <= sp["khz"] <= b[1]

    def _lauf(self):
        ich = threading.current_thread()
        while self.ein and self.thread is ich:
            call = (self.rufzeichen() or "").strip().upper()
            if not call:
                self.stand.emit("Kein eigenes Rufzeichen eingestellt")
                self._warten(PAUSE, ich)
                continue
            mein = stamm(call)
            try:
                host, _, port = os.environ.get("CWK_RBN", ADRESSE).partition(":")
                s = socket.create_connection((host, int(port or 7000)), timeout=20)
                self.sock = s
                s.settimeout(2.0)
                puffer = b""
                t0 = time.time()
                angemeldet = False
                letzte = time.time()
                sammel, t_sammel = [], time.time()
                while self.ein and self.thread is ich:
                    try:
                        d = s.recv(8192)
                        if not d:
                            raise OSError("Verbindung vom Server beendet")
                        puffer += d
                        letzte = time.time()
                    except socket.timeout:
                        pass
                    if not angemeldet and (b"call" in puffer.lower() or b"login" in puffer.lower() or time.time() - t0 > 4):
                        s.sendall(call.encode("ascii", "replace") + b"\r\n")
                        angemeldet = True
                        self.stand.emit("verbunden")
                    while b"\n" in puffer:
                        zeile, _, puffer = puffer.partition(b"\n")
                        sp = spot_auswerten(zeile.decode("latin-1", "replace"))
                        if sp is not None:
                            self.zeilen += 1
                            if self._behalten(sp, mein):
                                sammel.append(sp)
                    if len(puffer) > 4096 and b"\n" not in puffer:
                        puffer = puffer[-200:]
                    if sammel and time.time() - t_sammel >= 2.0:
                        self.neu.emit(sammel)
                        sammel, t_sammel = [], time.time()
                    if time.time() - letzte > STILLE:
                        raise OSError("keine Daten mehr")
            except Exception as e:
                if self.ein and self.thread is ich:
                    self.stand.emit("RBN: %s" % e)
            finally:
                s, self.sock = self.sock, None
                if s is not None:
                    try:
                        s.close()
                    except Exception:
                        pass
            self._warten(PAUSE, ich)

    def _warten(self, sekunden, ich):
        bis = time.time() + sekunden
        while self.ein and self.thread is ich and time.time() < bis:
            time.sleep(0.2)
