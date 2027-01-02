# -*- coding: utf-8 -*-
"""Soundkarte außerhalb von Windows (Linux, macOS): Aufnahme und Wiedergabe über PortAudio (Paket sounddevice).

Gleiche Schnittstelle wie die Windows-Teile in cwk_empfang (Quelle) und cwk_ton (Wiedergabe): 12 kHz, mono, 16 Bit.
Kann eine Soundkarte 12 kHz nicht, wird mit 48 kHz (oder 44,1 kHz) gearbeitet und selbst umgerechnet.
Unter Linux braucht PortAudio das Systempaket libportaudio2 (sudo apt install libportaudio2)."""
import array
import threading
from collections import deque

import numpy as np

RATE = 12000
BLOCK = RATE // 10
_FEHLT = ("Soundkarten-Zugriff braucht das Paket „sounddevice“ und unter Linux das Systempaket libportaudio2 – "
          "Installieren.sh ausführen (oder: sudo apt install libportaudio2 und pip install sounddevice)")


def _sd():
    try:
        import sounddevice
        return sounddevice
    except (ImportError, OSError):
        raise OSError(_FEHLT)


def _liste(art):
    """Namen der Geräte mit Eingang ("max_input_channels") bzw. Ausgang ("max_output_channels") – nur die des
    Standard-Treibers, jeder Name einmal. Reihenfolge = Reihenfolge von PortAudio."""
    sd = _sd()
    try:
        api = sd.query_hostapis(sd.default.hostapi)["name"] if sd.default.hostapi is not None and sd.default.hostapi >= 0 else None
    except Exception:
        api = None
    namen = []
    for i, d in enumerate(sd.query_devices()):
        if d.get(art, 0) <= 0:
            continue
        if api is not None:
            try:
                if sd.query_hostapis(d["hostapi"])["name"] != api:
                    continue
            except Exception:
                pass
        if d["name"] not in namen:
            namen.append(d["name"])
    return namen


def eingabe_geraete():
    try:
        return _liste("max_input_channels")
    except OSError:
        return []


def ausgabe_geraete():
    try:
        return _liste("max_output_channels")
    except OSError:
        return []


def _nummer(name, art):
    """PortAudio-Gerätenummer zu einem Namen (None: Standardgerät)."""
    sd = _sd()
    if not name:
        return None
    ziel = None
    for i, d in enumerate(sd.query_devices()):
        if d.get(art, 0) > 0 and d["name"] == name:
            ziel = i
            break
    if ziel is None:
        raise OSError("Soundgerät „%s“ nicht gefunden" % name)
    return ziel


def geraet_index(name, liste):
    """Index in `liste` zu einem Namen: genau, dann Anfang, dann das Stichwort „usb audio codec“ (IC-7300)."""
    if not liste:
        return None
    if not name:
        return 0
    for i, n in enumerate(liste):
        if n == name:
            return i
    low = name.lower()
    for i, n in enumerate(liste):
        if n.lower().startswith(low) or low.startswith(n.lower()):
            return i
    for i, n in enumerate(liste):
        if "usb audio codec" in low and "usb audio codec" in n.lower():
            return i
    return None


class SdQuelle:
    """Liest 16-Bit-Mono-Ton von einem Aufnahmegerät (Schnittstelle wie WinMMQuelle)."""

    def __init__(self, name=""):
        self.name = name
        self.strom = None
        self.rate = RATE
        self.puffer = deque()
        self.sperre = threading.Lock()
        self.rest = np.zeros(0, dtype=np.float32)

    def _rueckruf(self, daten, frames, zeit, status):
        with self.sperre:
            self.puffer.append(bytes(daten))
            if len(self.puffer) > 200:                          # Leser hängt: Ältestes verwerfen
                self.puffer.popleft()

    def start(self):
        sd = _sd()
        nr = _nummer(self.name, "max_input_channels")
        letzter = None
        for rate in (RATE, 48000, 44100):
            try:
                sd.check_input_settings(device=nr, samplerate=rate, channels=1, dtype="int16")
                self.strom = sd.RawInputStream(device=nr, samplerate=rate, channels=1, dtype="int16",
                                               blocksize=int(rate * 0.1), callback=self._rueckruf)
                self.strom.start()
                self.rate = rate
                return
            except Exception as e:                              # nächste Rate versuchen
                letzter = e
                self.strom = None
        raise OSError("Soundkarte lässt sich nicht öffnen (%s)" % letzter)

    def lesen(self):
        with self.sperre:
            teile = list(self.puffer)
            self.puffer.clear()
        out = array.array("h")
        if not teile:
            return out
        a = np.frombuffer(b"".join(teile), dtype="<i2")
        if self.rate == RATE:
            out.frombytes(a.tobytes())
            return out
        if self.rate % RATE == 0:                               # 48 kHz -> 12 kHz: Mittelwert über 4 Werte
            f = self.rate // RATE
            x = np.concatenate((self.rest, a.astype(np.float32)))
            n = len(x) // f * f
            self.rest = x[n:]
            y = x[:n].reshape(-1, f).mean(axis=1)
        else:                                                   # 44,1 kHz: linear auf 12 kHz
            x = np.concatenate((self.rest, a.astype(np.float32)))
            schritt = self.rate / float(RATE)
            m = int((len(x) - 1) / schritt)
            pos = np.arange(m) * schritt
            y = np.interp(pos, np.arange(len(x)), x) if m > 0 else np.zeros(0, dtype=np.float32)
            self.rest = x[int(m * schritt):]
        out.frombytes(np.clip(y, -32768, 32767).astype("<i2").tobytes())
        return out

    def stop(self):
        try:
            if self.strom is not None:
                self.strom.stop()
                self.strom.close()
        except Exception:
            pass
        self.strom = None


class SdWiedergabe:
    """Spielt 12-kHz-Ton auf einem Wiedergabegerät (Schnittstelle wie cwk_ton.Wiedergabe)."""

    MAX_S = 0.5                                                 # so viel Ton höchstens in der Warteschlange

    def __init__(self, name=""):
        sd = _sd()
        nr = _nummer(name, "max_output_channels")
        self.lautstaerke = 0.5
        self.weggelassen = 0
        self.vorlauf = True
        self.puffer = bytearray()
        self.sperre = threading.Lock()
        self.strom = None
        letzter = None
        for rate in (RATE, 48000, 44100):
            try:
                sd.check_output_settings(device=nr, samplerate=rate, channels=1, dtype="int16")
                self.strom = sd.RawOutputStream(device=nr, samplerate=rate, channels=1, dtype="int16",
                                                blocksize=0, callback=self._rueckruf)
                self.strom.start()
                self.rate = rate
                break
            except Exception as e:
                letzter = e
                self.strom = None
        if self.strom is None:
            raise OSError("Wiedergabegerät lässt sich nicht öffnen (%s)" % letzter)

    def _rueckruf(self, daten, frames, zeit, status):
        n = frames * 2
        with self.sperre:
            stueck = bytes(self.puffer[:n])
            del self.puffer[:n]
        daten[:len(stueck)] = stueck
        if len(stueck) < n:
            daten[len(stueck):n] = bytes(n - len(stueck))       # Stille, wenn nichts da ist

    def schreiben(self, x):
        x = np.asarray(x, dtype=np.float32)
        if not len(x):
            return
        if self.vorlauf:
            self.vorlauf = False
            self.schreiben(np.zeros(int(RATE * 0.15), dtype=np.int16))
        y = x * float(self.lautstaerke)
        if self.rate != RATE:
            n = len(y)
            m = int(round(n * self.rate / float(RATE)))
            y = np.interp(np.arange(m) * (n / float(max(1, m))), np.arange(n), y)
        daten = np.clip(y, -32767, 32767).astype("<i2").tobytes()
        with self.sperre:
            if len(self.puffer) > self.MAX_S * self.rate * 2:   # Warteschlange voll – Stück weglassen
                self.weggelassen += 1
                return
            self.puffer.extend(daten)

    def schliessen(self):
        try:
            if self.strom is not None:
                self.strom.stop()
                self.strom.close()
        except Exception:
            pass
        self.strom = None


def com_ports():
    """Serielle Schnittstellen: unter Linux /dev/ttyUSB*, /dev/ttyACM* usw. (pyserial)."""
    try:
        from serial.tools import list_ports
    except ImportError:
        return []
    ports = [p.device for p in list_ports.comports()]
    return sorted(set(ports))
