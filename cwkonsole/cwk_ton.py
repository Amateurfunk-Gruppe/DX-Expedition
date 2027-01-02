# -*- coding: utf-8 -*-
"""Wiedergabe des Empfangs am PC (Lautsprecher oder Kopfhörer) – Windows winmm über ctypes, keine Zusatzpakete.

Der Ton vom Funkgerät (12 kHz, mono, 16 Bit) wird in kleinen Stücken an ein Wiedergabegerät gegeben. Ist die
Warteschlange voll (das Wiedergabegerät läuft etwas langsamer als die Soundkarte des Funkgeräts), wird ein Stück
weggelassen – so bleibt die Verzögerung klein (unter etwa 0,5 s)."""
import ctypes
import os

import numpy as np

RATE = 12000
WAVE_MAPPER = 0xFFFFFFFF          # das Standard-Wiedergabegerät von Windows
WAVE_FORMAT_PCM = 1
CALLBACK_NULL = 0
WHDR_DONE = 0x1
STUECKE = 10                      # Warteschlange: so viele Stücke
STUECK_MAX = RATE * 4 * 2 // 2    # Platz je Stück (Bytes): 0,5 s bei 48 kHz, 16 Bit


class WAVEFORMATEX(ctypes.Structure):
    _fields_ = [("wFormatTag", ctypes.c_ushort), ("nChannels", ctypes.c_ushort),
                ("nSamplesPerSec", ctypes.c_uint), ("nAvgBytesPerSec", ctypes.c_uint),
                ("nBlockAlign", ctypes.c_ushort), ("wBitsPerSample", ctypes.c_ushort), ("cbSize", ctypes.c_ushort)]


class WAVEHDR(ctypes.Structure):
    pass


WAVEHDR._fields_ = [("lpData", ctypes.c_void_p), ("dwBufferLength", ctypes.c_uint), ("dwBytesRecorded", ctypes.c_uint),
                    ("dwUser", ctypes.c_size_t), ("dwFlags", ctypes.c_uint), ("dwLoops", ctypes.c_uint),
                    ("lpNext", ctypes.POINTER(WAVEHDR)), ("reserved", ctypes.c_size_t)]


class WAVEOUTCAPSW(ctypes.Structure):
    _fields_ = [("wMid", ctypes.c_ushort), ("wPid", ctypes.c_ushort), ("vDriverVersion", ctypes.c_uint),
                ("szPname", ctypes.c_wchar * 32), ("dwFormats", ctypes.c_uint), ("wChannels", ctypes.c_ushort),
                ("wReserved1", ctypes.c_ushort), ("dwSupport", ctypes.c_uint)]


def _winmm():
    w = ctypes.WinDLL("winmm")
    w.waveOutGetNumDevs.restype = ctypes.c_uint
    w.waveOutGetDevCapsW.argtypes = [ctypes.c_size_t, ctypes.POINTER(WAVEOUTCAPSW), ctypes.c_uint]
    w.waveOutOpen.argtypes = [ctypes.POINTER(ctypes.c_void_p), ctypes.c_uint, ctypes.POINTER(WAVEFORMATEX),
                              ctypes.c_size_t, ctypes.c_size_t, ctypes.c_uint]
    for f in ("waveOutPrepareHeader", "waveOutUnprepareHeader", "waveOutWrite"):
        getattr(w, f).argtypes = [ctypes.c_void_p, ctypes.POINTER(WAVEHDR), ctypes.c_uint]
    for f in ("waveOutReset", "waveOutClose"):
        getattr(w, f).argtypes = [ctypes.c_void_p]
    return w


def geraete():
    """Wiedergabegeräte als Liste von Namen (Reihenfolge = Gerätenummer)."""
    if os.name != "nt":
        import cwk_audio_sd
        return cwk_audio_sd.ausgabe_geraete()
    w = _winmm()
    namen = []
    for i in range(w.waveOutGetNumDevs()):
        caps = WAVEOUTCAPSW()
        if w.waveOutGetDevCapsW(i, ctypes.byref(caps), ctypes.sizeof(caps)) == 0:
            namen.append(caps.szPname)
    return namen


def ist_funkgeraet(name):
    """Der USB-Ton des Funkgeräts (IC-7300: „USB Audio CODEC“) ist dessen Modulationseingang – dorthin nie."""
    return "usb audio codec" in (name or "").lower()


class Wiedergabe:
    """Spielt 12-kHz-Ton auf einem Wiedergabegerät. name: Gerätename oder "" für den Windows-Standard."""

    def __new__(cls, name=""):
        if os.name != "nt":                       # Linux, macOS: PortAudio
            if ist_funkgeraet(name):
                raise OSError("„%s“ ist der Toneingang des Funkgeräts – bitte Lautsprecher oder Kopfhörer wählen" % name)
            import cwk_audio_sd
            return cwk_audio_sd.SdWiedergabe(name)
        return object.__new__(cls)

    def __init__(self, name=""):
        if ist_funkgeraet(name):
            raise OSError("„%s“ ist der Toneingang des Funkgeräts – bitte Lautsprecher oder Kopfhörer wählen" % name)
        self.w = _winmm()
        self.h = ctypes.c_void_p()
        nummer = WAVE_MAPPER
        if name:
            liste = geraete()
            if name not in liste:
                raise OSError("Wiedergabegerät „%s“ nicht gefunden" % name)
            nummer = liste.index(name)
        self.faktor = 1
        if self._oeffnen(nummer, RATE) != 0:          # manche Geräte können keine 12 kHz: dann 48 kHz
            self.faktor = 4
            err = self._oeffnen(nummer, RATE * 4)
            if err != 0:
                raise OSError("Wiedergabegerät lässt sich nicht öffnen (Fehler %d)" % err)
        self.puffer, self.koepfe = [], []
        for _ in range(STUECKE):
            buf = ctypes.create_string_buffer(STUECK_MAX)
            hdr = WAVEHDR()
            hdr.lpData = ctypes.cast(buf, ctypes.c_void_p)
            hdr.dwBufferLength = STUECK_MAX
            self.w.waveOutPrepareHeader(self.h, ctypes.byref(hdr), ctypes.sizeof(hdr))
            hdr.dwFlags |= WHDR_DONE                    # frei
            self.puffer.append(buf)
            self.koepfe.append(hdr)
        self.naechster = 0
        self.lautstaerke = 0.5
        self.weggelassen = 0
        self.vorlauf = True

    def _oeffnen(self, nummer, rate):
        fmt = WAVEFORMATEX(WAVE_FORMAT_PCM, 1, rate, rate * 2, 2, 16, 0)
        return self.w.waveOutOpen(ctypes.byref(self.h), nummer, ctypes.byref(fmt), 0, 0, CALLBACK_NULL)

    def _frei(self):
        return sum(1 for k in self.koepfe if k.dwFlags & WHDR_DONE)

    def schreiben(self, x):
        """x: int16-Werte (12 kHz). Lautstärke anwenden, ggf. auf 48 kHz bringen, in die Warteschlange."""
        x = np.asarray(x, dtype=np.float32)
        if not len(x):
            return
        if self.vorlauf:                                # einmal etwas Stille vorweg, damit es nicht stottert
            self.vorlauf = False
            self.schreiben(np.zeros(int(RATE * 0.15), dtype=np.int16))
        y = x * float(self.lautstaerke)
        if self.faktor > 1:
            n = len(y)
            y = np.interp(np.arange(n * self.faktor) / float(self.faktor), np.arange(n), y)
        daten = np.clip(y, -32767, 32767).astype("<i2").tobytes()
        for i in range(0, len(daten), STUECK_MAX):
            teil = daten[i:i + STUECK_MAX]
            hdr = self.koepfe[self.naechster]
            if not hdr.dwFlags & WHDR_DONE:
                self.weggelassen += 1                   # Warteschlange voll – Stück weglassen
                return
            ctypes.memmove(self.puffer[self.naechster], teil, len(teil))
            hdr.dwBufferLength = len(teil)
            hdr.dwFlags &= ~WHDR_DONE
            self.w.waveOutWrite(self.h, ctypes.byref(hdr), ctypes.sizeof(hdr))
            self.naechster = (self.naechster + 1) % len(self.koepfe)

    def schliessen(self):
        try:
            self.w.waveOutReset(self.h)
            for hdr in self.koepfe:
                self.w.waveOutUnprepareHeader(self.h, ctypes.byref(hdr), ctypes.sizeof(hdr))
            self.w.waveOutClose(self.h)
        except Exception:
            pass
