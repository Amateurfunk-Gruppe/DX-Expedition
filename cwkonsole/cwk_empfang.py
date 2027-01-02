# -*- coding: utf-8 -*-
"""Empfang der CW-Konsole: Ton von der Soundkarte des Funkgeräts lesen und dem Decoder geben.

Soundkarte, Geräteliste, Gerät nach Namen finden: übernommen aus WSJT-X DX Expedition (dxm_empfang.py) –
Windows winmm über ctypes, keine Zusatzpakete. Neu: fortlaufender Empfang statt FT8-Perioden, eigener
Thread mit Befehlswarteschlange, Testquelle mit den WAV-Dateien aus dem Ordner „Testdateien“ (spielt sie in
Echtzeit nacheinander ab – so lässt sich alles ohne Funkgerät ausprobieren)."""
import array
import ctypes
import glob
import math
import os
import queue
import threading
import time
import wave
from collections import deque

import numpy as np
from PyQt5.QtCore import QObject, pyqtSignal

RATE = 12000            # Abtastungen je Sekunde (wie WSJT-X)
BLOCK = RATE // 10      # 0,1 s pro Soundkarten-Puffer
HIER = os.path.dirname(os.path.abspath(__file__))
TESTQUELLE = "Testdateien (WAV, ohne Funkgerät)"
TF_FREI_S = 3.0         # so lange bleibt der Tonfilter nach dem Senden oder Abstimmen höchstens offen
# Zweite Stufe „automatisch“: ein ab so viel dB Schwund, aus darunter; nur bis zu diesem Tempo (WPM)
MIT_AUTO_EIN, MIT_AUTO_AUS, MIT_AUTO_WPM = 8.0, 5.0, 27.0


# ---------------------------------------------------------------------------
# Soundkarte (Windows winmm)
# ---------------------------------------------------------------------------
WAVE_FORMAT_PCM = 1
WHDR_DONE = 0x01
CALLBACK_NULL = 0


class WAVEFORMATEX(ctypes.Structure):
    _fields_ = [("wFormatTag", ctypes.c_ushort), ("nChannels", ctypes.c_ushort),
                ("nSamplesPerSec", ctypes.c_uint), ("nAvgBytesPerSec", ctypes.c_uint),
                ("nBlockAlign", ctypes.c_ushort), ("wBitsPerSample", ctypes.c_ushort), ("cbSize", ctypes.c_ushort)]


class WAVEHDR(ctypes.Structure):
    pass


WAVEHDR._fields_ = [("lpData", ctypes.c_void_p), ("dwBufferLength", ctypes.c_uint), ("dwBytesRecorded", ctypes.c_uint),
                    ("dwUser", ctypes.c_size_t), ("dwFlags", ctypes.c_uint), ("dwLoops", ctypes.c_uint),
                    ("lpNext", ctypes.POINTER(WAVEHDR)), ("reserved", ctypes.c_size_t)]


class WAVEINCAPSW(ctypes.Structure):
    _fields_ = [("wMid", ctypes.c_ushort), ("wPid", ctypes.c_ushort), ("vDriverVersion", ctypes.c_uint),
                ("szPname", ctypes.c_wchar * 32), ("dwFormats", ctypes.c_uint), ("wChannels", ctypes.c_ushort),
                ("wReserved1", ctypes.c_ushort)]


def _winmm():
    w = ctypes.WinDLL("winmm")
    w.waveInGetNumDevs.restype = ctypes.c_uint
    w.waveInGetDevCapsW.argtypes = [ctypes.c_size_t, ctypes.POINTER(WAVEINCAPSW), ctypes.c_uint]
    w.waveInOpen.argtypes = [ctypes.POINTER(ctypes.c_void_p), ctypes.c_uint, ctypes.POINTER(WAVEFORMATEX),
                             ctypes.c_size_t, ctypes.c_size_t, ctypes.c_uint]
    for f in ("waveInPrepareHeader", "waveInUnprepareHeader", "waveInAddBuffer"):
        getattr(w, f).argtypes = [ctypes.c_void_p, ctypes.POINTER(WAVEHDR), ctypes.c_uint]
    for f in ("waveInStart", "waveInStop", "waveInReset", "waveInClose"):
        getattr(w, f).argtypes = [ctypes.c_void_p]
    return w


def geraete():
    """Aufnahmegeräte als Liste von Namen (Reihenfolge = Gerätenummer)."""
    if os.name != "nt":
        import cwk_audio_sd
        return cwk_audio_sd.eingabe_geraete()
    w = _winmm()
    namen = []
    for i in range(w.waveInGetNumDevs()):
        caps = WAVEINCAPSW()
        if w.waveInGetDevCapsW(i, ctypes.byref(caps), ctypes.sizeof(caps)) == 0:
            namen.append(caps.szPname)
    return namen


class WAVEOUTCAPSW(ctypes.Structure):
    _fields_ = [("wMid", ctypes.c_ushort), ("wPid", ctypes.c_ushort), ("vDriverVersion", ctypes.c_uint),
                ("szPname", ctypes.c_wchar * 32), ("dwFormats", ctypes.c_uint), ("wChannels", ctypes.c_ushort),
                ("wReserved1", ctypes.c_ushort), ("dwSupport", ctypes.c_uint)]


def ausgabe_geraete():
    """Wiedergabegeräte (für Senden, Schritt 2) als Liste von Namen."""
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


def com_ports():
    """Serielle Schnittstellen: Windows aus der Registry (COMx), sonst über pyserial (/dev/ttyUSB0 …)."""
    if os.name != "nt":
        import cwk_audio_sd
        return cwk_audio_sd.com_ports()
    try:
        import winreg
        k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DEVICEMAP\SERIALCOMM")
    except OSError:
        return []
    ports, i = [], 0
    while True:
        try:
            ports.append(str(winreg.EnumValue(k, i)[1])); i += 1
        except OSError:
            break
    return sorted(set(ports), key=lambda x: (len(x), x))


def geraet_finden(name):
    """Nummer des Geräts zu einem Namen (Windows kürzt Namen auf 31 Zeichen)."""
    liste = geraete()
    if not liste:
        return None, liste
    if not name:
        return 0, liste
    if os.name != "nt":
        import cwk_audio_sd
        return cwk_audio_sd.geraet_index(name, liste), liste
    for i, n in enumerate(liste):
        if n == name or name.startswith(n.rstrip()) or n.startswith(name[:31].rstrip()):
            return i, liste
    low = name.lower()
    for i, n in enumerate(liste):
        if "usb audio codec" in low and "usb audio codec" in n.lower():
            return i, liste
    return None, liste


class WinMMQuelle:
    """Liest 16-Bit-Mono-Ton von einem Windows-Aufnahmegerät."""

    def __init__(self, index):
        self.index = index
        self.w = _winmm()
        self.h = ctypes.c_void_p()
        self.faktor = 1
        self.puffer, self.koepfe, self.naechster = [], [], 0

    def _oeffnen(self, rate):
        fmt = WAVEFORMATEX(WAVE_FORMAT_PCM, 1, rate, rate * 2, 2, 16, 0)
        return self.w.waveInOpen(ctypes.byref(self.h), self.index, ctypes.byref(fmt), 0, 0, CALLBACK_NULL)

    def start(self):
        err = self._oeffnen(RATE)
        if err != 0:                     # manche Treiber können keine 12 kHz: dann 48 kHz und selbst herunterteilen
            err = self._oeffnen(48000)
            self.faktor = 4
        if err != 0:
            raise OSError(f"Soundkarte lässt sich nicht öffnen (Fehler {err})")
        groesse = BLOCK * self.faktor * 2
        for _ in range(16):
            buf = ctypes.create_string_buffer(groesse)
            hdr = WAVEHDR()
            hdr.lpData = ctypes.cast(buf, ctypes.c_void_p)
            hdr.dwBufferLength = groesse
            self.w.waveInPrepareHeader(self.h, ctypes.byref(hdr), ctypes.sizeof(hdr))
            self.w.waveInAddBuffer(self.h, ctypes.byref(hdr), ctypes.sizeof(hdr))
            self.puffer.append(buf)
            self.koepfe.append(hdr)
        self.w.waveInStart(self.h)

    def lesen(self):
        """Alle fertigen Puffer der Reihe nach abholen und gleich wieder einreihen."""
        out = array.array("h")
        for _ in range(len(self.koepfe)):
            hdr = self.koepfe[self.naechster]
            if not hdr.dwFlags & WHDR_DONE:
                break
            daten = self.puffer[self.naechster].raw[:hdr.dwBytesRecorded]
            hdr.dwBytesRecorded = 0
            hdr.dwFlags &= ~WHDR_DONE
            self.w.waveInAddBuffer(self.h, ctypes.byref(hdr), ctypes.sizeof(hdr))
            self.naechster = (self.naechster + 1) % len(self.koepfe)
            a = array.array("h")
            a.frombytes(daten[:len(daten) // 2 * 2])
            if self.faktor > 1:          # 48 kHz -> 12 kHz (Mittelwert über 4 Werte)
                f = self.faktor
                a = array.array("h", (sum(a[i:i + f]) // f for i in range(0, len(a) - f + 1, f)))
            out.extend(a)
        return out

    def stop(self):
        try:
            self.w.waveInReset(self.h)
            for hdr in self.koepfe:
                self.w.waveInUnprepareHeader(self.h, ctypes.byref(hdr), ctypes.sizeof(hdr))
            self.w.waveInClose(self.h)
        except Exception:
            pass




def _quelle_fuer(idx, liste):
    """Aufnahmequelle: Windows winmm, sonst PortAudio (cwk_audio_sd)."""
    if os.name == "nt":
        return WinMMQuelle(idx)
    import cwk_audio_sd
    return cwk_audio_sd.SdQuelle(liste[idx])


class TestQuelle:
    """Spielt die WAV-Dateien eines Ordners in Echtzeit nacheinander ab (Schleife)."""

    def __init__(self, ordner):
        self.dateien = sorted(glob.glob(os.path.join(ordner, "*.wav")))
        self.daten = None
        self.nr = -1
        self.pos = 0
        self.t = None
        self.name = ""

    def start(self):
        if not self.dateien:
            raise OSError("Testquelle: keine WAV-Dateien im Ordner „Testdateien“ (einmal cwk_test.py starten)")
        self._naechste()
        self.t = time.time()

    def _naechste(self):
        self.nr = (self.nr + 1) % len(self.dateien)
        with wave.open(self.dateien[self.nr], "rb") as w:
            a = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
            r = w.getframerate()
        if r != RATE and r % RATE == 0:
            f = r // RATE
            a = a[:len(a) // f * f].reshape(-1, f).mean(axis=1).astype(np.int16)
        self.daten = a
        self.pos = 0
        self.name = os.path.basename(self.dateien[self.nr])

    def lesen(self):
        jetzt = time.time()
        n = int((jetzt - self.t) * RATE)
        if n <= 0:
            return array.array("h")
        self.t += n / float(RATE)
        out = []
        while n > 0:
            stueck = self.daten[self.pos:self.pos + n]
            out.append(stueck)
            self.pos += len(stueck)
            n -= len(stueck)
            if self.pos >= len(self.daten):
                self._naechste()
        a = array.array("h")
        a.frombytes(np.concatenate(out).astype(np.int16).tobytes())
        return a

    def stop(self):
        pass


def alle_geraete():
    """Aufnahmegeräte für die Auswahl – dazu die Testquelle."""
    try:
        liste = geraete()
    except Exception:
        liste = []
    return liste + [TESTQUELLE]


class Empfaenger(QObject):
    """Liest fortlaufend den Ton, gibt ihn dem Decoder und meldet Text, Zustand und Ton (für den Wasserfall).
    Alles, was den Decoder verändert, geht über befehl() – ausgeführt im Empfangs-Thread."""
    text = pyqtSignal(str)
    text_f = pyqtSignal(str, float, object)   # Text des Haupt-Decoders, sein Pitch dabei, Station (cwk_sprecher)
    mehrfach_text = pyqtSignal(list)    # [(Kanal, Frequenz, Text)] vom Mehrfach-Decoder
    zustand = pyqtSignal(dict)
    ton = pyqtSignal(object)            # numpy int16 (für Wasserfall)
    spur = pyqtSignal(int, object)      # Decoder-Signal für den Streifen im Wasserfall: so viele Abtastwerte vor dem
                                        # Ende des zuletzt gemeldeten Tons beginnt es, (Pegel, Schwelle, Ton an?)
    meldung = pyqtSignal(str)
    laeuft_sig = pyqtSignal(bool, str)  # läuft?, Gerätename oder Fehler
    mitschnitt_fertig = pyqtSignal(str, str)   # Pfad, Fehler

    MITSCHNITT_S = 120

    def __init__(self, decoder, log=print):
        super().__init__()
        self.decoder = decoder
        self.log = log
        self.q = queue.Queue()
        self.thread = None
        self.laeuft = False
        self.quelle = None
        self.name = ""
        self.pegel = -99.0
        self.stumm = False              # beim Senden: Decoder anhalten (eigenes Signal nicht dekodieren)
        # Drittes Leseverfahren (cwk_viterbi): liest mit; ist es an, gilt sein Text, der Decoder zeigt die Vorschau
        self.mit_an = False             # False, True oder "auto" (nur bei Schwund)
        self.mit_auto_an = False
        self.mit_auto_n = 0
        self.mit = None                 # (Mitleser, Zeit seines ersten Abtastwerts, Tonhöhe)
        self.mit_vor = []               # Vorschau: [(Zeit, Text des Decoders)], solange das Verfahren noch nicht so weit ist
        self.mit_auftrag = None         # Momentaufnahme für den Rechen-Thread
        self.mit_ergebnis = []          # [(Mitleser, Text, gelesen bis Abtastwert)]
        self.mit_rechnet = False
        self.mit_zuletzt = 0.0
        self.mit_antwort = 0.0
        self.mit_thread = None
        self.mit_ende = None            # (Mitleser, Vorschau, Frist): letzte Lesung nach dem Ende einer Sendung steht noch aus
        self.mit_hzwpm = (0.0, 0.0)
        self.dreh_bis = 0.0             # bis zu dieser Zeit wird am VFO gedreht: Decoder anhalten
        self.ring = np.zeros(RATE * self.MITSCHNITT_S, dtype=np.int16)   # die letzten 2 Minuten Ton
        self.ring_pos = 0
        self.ring_voll = False
        self.ring_text = deque(maxlen=4000)                    # (Zeit, Text) der letzten Zeit
        self.ring_mehr = deque(maxlen=4000)                    # (Zeit, Frequenz, Text) vom Mehrfach-Decoder
        self.mehrfach = None                                   # cwk_mehrfach.Mehrfach (alle Signale im Durchlass)
        import cwk_sprecher
        self.sprecher = cwk_sprecher.Sprecher()                # wer gibt gerade (Durchgänge im Haupt-Decoder)
        self.mehrfach_fehler = False
        # laufender Mitschnitt: alle 2 Minuten (wenn ein Signal da war) als WAV + TXT in einen eigenen Ordner,
        # die ältesten fallen weg
        self.auto_ordner = None
        self.auto_info = {}
        self.auto_max = 40
        self.auto_seit = 0                                     # Abtastwerte seit dem letzten laufenden Mitschnitt
        self.auto_aktiv = False                                # in diesen 2 Minuten ein Signal gehabt?
        self.pc_ton = None                                     # cwk_ton.Wiedergabe – Empfang am PC hören
        # Tonfilter für den Ton am PC (cwk_tonfilter): nur die Station am Empfangsbalken hören
        self.tonfilter = None
        self.tf_zusatz = {}         # Tonhöhe, Klarton, Angleichen, Störaustaster (cwk_tonfilter.Tonfilter.zusatz_setzen)
        self.tf_an = False
        self.tf_breite = 150
        self.tf_glatt = 0
        self._tf_frei = 0.0                                    # bis dahin bleibt der Filter nach Senden/Abstimmen offen
        self._tf_pitch = 0.0
        # Übungsbetrieb (Contest-Simulator): statt des Tons vom Funkgerät läuft eingespielter Ton durch Wasserfall,
        # Decoder und PC-Lautsprecher
        self._lock_zeit = 0.0                                  # wann der Decoder zuletzt ein Signal hatte
        self.uebung = False
        self._ueb_zeit = 0.0
        self._einspiel = []                                    # Stücke (np.int16), die noch zu spielen sind
        self._einspiel_schloss = threading.Lock()
        # Übung: Störgeräusche im Hintergrund (0 = nur leises Rauschen; 1 = wie auf dem Band)
        self.ueb_stoerung = 0
        self.ueb_pitch = 600.0                                 # Tonhöhe der gespielten Stationen (die Störer liegen daneben)
        self._ueb_knack = np.zeros(0)                          # Rest eines laufenden Knackens (QRN)
        self._ueb_qrm = np.zeros(0)                            # Rest einer Station, die daneben gibt (QRM)
        self._ueb_qrm_pause = 4.0                              # s bis zur nächsten
        # Übung: der Ton vom Funkgerät leise darunter (0 = aus … 1 = so laut, wie er ankommt) – nur für das Ohr
        self.ueb_funk = 0.0
        self._ueb_funk_puffer = np.zeros(0, dtype=np.int16)
        self._ueb_funk_g = 0.0                                 # Lautstärke, mit der er gerade läuft (gleitet zum Ziel)
        self._ueb_funk_laeuft = False                          # erst abspielen, wenn ein kleiner Vorrat da ist

    def uebung_setzen(self, an, stoerung=0):
        with self._einspiel_schloss:
            self._einspiel = []
        self._ueb_zeit = time.time()
        self.ueb_stoerung = int(stoerung)
        self._ueb_knack, self._ueb_qrm, self._ueb_qrm_pause = np.zeros(0), np.zeros(0), 4.0
        self.uebung = bool(an)

    def _ueb_mit_funk(self, x, funk):
        """Übung: unter den Übungston x den Ton vom Funkgerät mischen (funk: was die Soundkarte gerade geliefert hat).
        Nur für die Wiedergabe am PC – Decoder und Wasserfall bekommen ihn nicht, sonst läse die Übung fremde
        Stationen mit. Solange man selbst gibt, schweigt er: wie das Funkgerät, das beim Senden nichts empfängt."""
        n = len(x)
        if funk is not None and len(funk) and self.ueb_funk > 0:
            f = np.frombuffer(funk.tobytes() if hasattr(funk, "tobytes") else bytes(funk), dtype=np.int16)
            self._ueb_funk_puffer = np.concatenate((self._ueb_funk_puffer, f))[-RATE // 2:]      # höchstens 0,5 s Vorrat
        if self.ueb_funk <= 0 and self._ueb_funk_g <= 0:
            self._ueb_funk_puffer, self._ueb_funk_laeuft = np.zeros(0, dtype=np.int16), False
            return x
        if not self._ueb_funk_laeuft and len(self._ueb_funk_puffer) >= RATE // 10:
            self._ueb_funk_laeuft = True
        if not self._ueb_funk_laeuft or not n:
            return x
        stueck, self._ueb_funk_puffer = self._ueb_funk_puffer[:n], self._ueb_funk_puffer[n:]
        if len(stueck) < n:                            # Vorrat leer (Soundkarte hängt nach): Pause, bis wieder etwas da ist
            stueck = np.concatenate((stueck, np.zeros(n - len(stueck), dtype=np.int16)))
            self._ueb_funk_laeuft = False
        ziel = 0.0 if self.stumm else float(self.ueb_funk)
        g = np.linspace(self._ueb_funk_g, ziel, n)     # ohne Knack ein- und ausblenden
        self._ueb_funk_g = ziel
        return np.clip(x.astype(np.float64) + stueck * g, -32768, 32767).astype(np.int16)

    def einspielen(self, proben):
        """Ton (np.int16, 12 kHz) hinten an das Eingespielte anhängen."""
        with self._einspiel_schloss:
            self._einspiel.append(np.asarray(proben, dtype=np.int16))

    def einspiel_leeren(self):
        with self._einspiel_schloss:
            self._einspiel = []

    def einspiel_rest(self):
        """Sekunden eingespielter Ton, die noch nicht gelaufen sind."""
        with self._einspiel_schloss:
            return sum(len(p) for p in self._einspiel) / float(RATE)

    def _uebung_block(self, n):
        """Die nächsten n Abtastwerte des Übungstons: Eingespieltes, sonst Stille – mit leisem Rauschen darunter
        (nicht unter dem eigenen Ton)."""
        aus = np.zeros(n, dtype=np.float64)
        pos = 0
        with self._einspiel_schloss:
            while pos < n and self._einspiel:
                p = self._einspiel[0]
                k = min(len(p), n - pos)
                aus[pos:pos + k] = p[:k]
                pos += k
                if k == len(p):
                    self._einspiel.pop(0)
                else:
                    self._einspiel[0] = p[k:]
        if not self.stumm:                 # der eigene Mithörton ist sauber – wie am Funkgerät, das beim Senden nichts empfängt
            aus += np.random.normal(0.0, 45.0, n)
            if self.ueb_stoerung:
                aus += self._uebung_stoerung(n)
        return np.clip(aus, -32000, 32000).astype(np.int16)

    # Was die Stationen daneben geben: kurze Stücke ohne Rufzeichen, Rapport oder Nummer – der Decoder soll daraus
    # keine Gegenstation und keinen Austausch lesen können
    QRM_WORTE = ("VVV", "TEST", "CQ", "CQ CQ", "FB", "OM", "PSE", "BK", "HW", "WX", "TEST TEST", "VVV VVV")

    def _uebung_stoerung(self, n):
        """Übung, Störgeräusche wie auf dem Band: mehr Rauschen, ab und zu ein Knacken (QRN), und leise Stationen
        ein paar hundert Hertz daneben (QRM). Die gespielten Stationen bleiben deutlich stärker."""
        z = np.random
        aus = z.normal(0.0, 75.0, n)
        # Knacken: im Mittel alle 5 s, 30–250 ms breites Rauschen, schnell abklingend
        if not len(self._ueb_knack) and z.random() < n / float(RATE) / 5.0:
            k = int(z.uniform(0.03, 0.25) * RATE)
            self._ueb_knack = z.normal(0.0, z.uniform(350.0, 800.0), k) * np.exp(-np.arange(k) / (0.35 * k))
        if len(self._ueb_knack):
            k = min(n, len(self._ueb_knack))
            aus[:k] += self._ueb_knack[:k]
            self._ueb_knack = self._ueb_knack[k:]
        # Stationen daneben: im Mittel alle 8 s ein kurzes Stück, 250–500 Hz neben den gespielten Stationen
        if not len(self._ueb_qrm):
            self._ueb_qrm_pause -= n / float(RATE)
            if self._ueb_qrm_pause <= 0:
                self._ueb_qrm_pause = float(z.uniform(4.0, 12.0))
                try:
                    import cwk_morse
                    text = self.QRM_WORTE[int(z.randint(len(self.QRM_WORTE)))]
                    pitch = float(self.ueb_pitch or 600.0) + float(z.choice((-450, -360, -280, 270, 350, 460)))
                    pitch = pitch if 220.0 <= pitch <= 1150.0 else float(self.ueb_pitch or 600.0) + 300.0
                    ton = np.asarray(cwk_morse.ton(cwk_morse.tastung(text), int(z.randint(18, 33)), pitch=pitch,
                                                   rate=RATE, pegel=1.0), dtype=np.float64)
                    self._ueb_qrm = ton * float(z.uniform(350.0, 900.0))
                except Exception:
                    self._ueb_qrm = np.zeros(0)
        if len(self._ueb_qrm):
            k = min(n, len(self._ueb_qrm))
            aus[:k] += self._ueb_qrm[:k]
            self._ueb_qrm = self._ueb_qrm[k:]
        return aus

    def befehl_intern(self, name, *args):
        """Befehl an den Empfang selbst (nicht an den Decoder), ebenfalls im Empfangs-Thread ausgeführt."""
        self.q.put(("@" + name, args))

    def _sprecher_neu(self):
        self.sprecher.neu()

    def _ton_filter(self, an, breite=150, glaettung=0):
        """Tonfilter für den Ton am PC: ein/aus, Breite in Hz, Glättung 0…100."""
        self.tf_an = bool(an)
        self.tf_breite = int(breite)
        self.tf_glatt = int(glaettung)
        if self.tf_an and self.tonfilter is None:
            import cwk_tonfilter
            self.tonfilter = cwk_tonfilter.Tonfilter(RATE)
            self.tonfilter.zusatz_setzen(**self.tf_zusatz)
        if not self.tf_an:
            self.tonfilter = None

    def _ton_zusatz(self, z):
        """Tonfilter-Zusätze: Tonhöhe (Hz, 0 = wie empfangen), Klarton (%), Lautstärke angleichen, Störaustaster."""
        self.tf_zusatz = {"tonhoehe": int(z.get("tonhoehe") or 0), "klarton": int(z.get("klarton") or 0),
                          "angleichen": bool(z.get("angleichen")), "stoer": bool(z.get("stoer"))}
        if self.tonfilter is not None:
            self.tonfilter.zusatz_setzen(**self.tf_zusatz)
        if "empfindlich" in z:
            self.decoder.empfindlichkeit_setzen(z.get("empfindlich"))
        if "dec_breite" in z or "dec_glatt" in z:
            self.decoder.filter_setzen(z.get("dec_breite"), z.get("dec_glatt"))

    def _tonfilter_mitte(self):
        """Wohin der Tonfilter gehört: auf die Tonhöhe, auf der der Decoder gefasst ist. 0 = offen (alles hören):
        solange gesendet oder am VFO gedreht wird und danach, bis der Decoder wieder eine Station hat (höchstens
        TF_FREI_S) – so hört man einen Anrufer vom ersten Zeichen an, auch wenn er etwas daneben liegt."""
        d = self.decoder
        if not d.gefasst or not d.pitch:
            return 0.0
        jetzt = time.time()
        if self.stumm or jetzt < self.dreh_bis:
            self._tf_frei = jetzt + TF_FREI_S
            self._tf_pitch = d.pitch
            return 0.0
        if jetzt < self._tf_frei:
            if (d.marke and jetzt - self._lock_zeit < 0.5) or abs(d.pitch - self._tf_pitch) > 20.0:
                self._tf_frei = 0.0                 # Signal da, oder der Decoder ist auf ein anderes gegangen
            else:
                return 0.0
        return d.pitch

    def _ton_am_pc(self, x):
        """Ein Stück Empfang an die Wiedergabe am PC – mit eingeschaltetem Tonfilter gefiltert."""
        if self.tf_an and self.tonfilter is not None:
            try:
                self.tonfilter.setzen(self._tonfilter_mitte(), self.tf_breite, self.tf_glatt)
                x = self.tonfilter.filtern(x)
            except Exception as ex:
                self.log("Tonfilter: %s" % ex)
                self.tf_an = False
                self.meldung.emit("Tonfilter abgeschaltet: %s" % ex)
        if len(x):
            self.pc_ton.schreiben(x)

    def _pc_ton(self, an, name="", lautstaerke=0.5):
        """Empfang am PC hören: ein-/ausschalten, Gerät und Lautstärke (0…1)."""
        if not an:
            if self.pc_ton is not None:
                self.pc_ton.schliessen()
                self.pc_ton = None
            return
        if self.pc_ton is not None and getattr(self.pc_ton, "name", None) == name:
            self.pc_ton.lautstaerke = float(lautstaerke)
            return
        if self.pc_ton is not None:
            self.pc_ton.schliessen()
            self.pc_ton = None
        try:
            import cwk_ton
            self.pc_ton = cwk_ton.Wiedergabe(name)
            self.pc_ton.name = name
            self.pc_ton.lautstaerke = float(lautstaerke)
            self.meldung.emit("Ton am PC: %s" % (name or ("Windows-Standard" if os.name == "nt" else "Standardgerät")))
        except Exception as ex:
            self.pc_ton = None
            self.log("Ton am PC: %s" % ex)
            self.meldung.emit("Ton am PC geht nicht: %s" % ex)

    def _auto_mitschnitt(self, ordner, info, max_n=40):
        self.auto_ordner = ordner or None
        self.auto_info = dict(info or {})
        self.auto_max = max(5, int(max_n))
        self.auto_seit = 0

    def _auto_pruefen(self):
        """Alle 2 Minuten (Länge des Ringpuffers, lückenlos): war ein Signal da, still als Mitschnitt speichern."""
        if not self.auto_ordner or self.auto_seit < len(self.ring):
            return
        self.auto_seit = 0
        aktiv, self.auto_aktiv = self.auto_aktiv, False
        if not aktiv:
            return
        self._mitschnitt(self.auto_ordner, self.auto_info, still=True, vorsilbe="Auto")
        try:
            wavs = sorted(f for f in os.listdir(self.auto_ordner) if f.startswith("Auto_") and f.endswith(".wav"))
            behalten = max(1, int(math.ceil(self.auto_max * 60.0 / self.MITSCHNITT_S)))     # auto_max in Minuten
            for f in wavs[:max(0, len(wavs) - behalten)]:
                for endung in (".wav", ".txt"):
                    try:
                        os.remove(os.path.join(self.auto_ordner, f[:-4] + endung))
                    except OSError:
                        pass
        except OSError:
            pass

    def _ring_rein(self, x):
        n = len(x)
        self.auto_seit += n
        if n >= len(self.ring):
            self.ring[:] = x[-len(self.ring):]
            self.ring_pos, self.ring_voll = 0, True
            return
        ende = self.ring_pos + n
        if ende <= len(self.ring):
            self.ring[self.ring_pos:ende] = x
        else:
            k = len(self.ring) - self.ring_pos
            self.ring[self.ring_pos:] = x[:k]
            self.ring[:n - k] = x[k:]
            self.ring_voll = True
        self.ring_pos = ende % len(self.ring)
        if ende >= len(self.ring):
            self.ring_voll = True

    def _mitschnitt(self, ordner, info, still=False, vorsilbe="Mitschnitt"):
        """Ringpuffer als WAV (12 kHz, mono, 16 Bit) und den Text dieser Zeit als TXT speichern.
        still: laufender Mitschnitt – keine Meldung an die Oberfläche."""
        try:
            x = np.concatenate((self.ring[self.ring_pos:], self.ring[:self.ring_pos])) if self.ring_voll \
                else self.ring[:self.ring_pos].copy()
            if len(x) < RATE:
                raise ValueError("noch keine Sekunde Ton empfangen")
            os.makedirs(ordner, exist_ok=True)
            stempel = time.strftime("%Y%m%d_%H%M%S", time.gmtime())
            pfad = os.path.join(ordner, "%s_%s_UTC.wav" % (vorsilbe, stempel))
            with wave.open(pfad, "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(RATE)
                w.writeframes(x.astype("<i2").tobytes())
            ab = time.time() - len(x) / float(RATE)
            text = "".join(t for zeit, t in self.ring_text if zeit >= ab)
            z = {}
            try:
                z = self.decoder.zustand()
            except Exception:
                pass
            with open(pfad[:-4] + ".txt", "w", encoding="utf-8") as f:
                f.write("Mitschnitt %s UTC, %.1f s, Quelle: %s\n" % (stempel, len(x) / float(RATE), self.name))
                for k, v in info.items():
                    f.write("%s: %s\n" % (k, v))
                f.write("Zustand am Ende: Pitch %s Hz, WPM %s, SNR %s dB, Lock %s\n" % (
                    "%.0f" % z["pitch"] if z.get("pitch") else "–", "%.0f" % z["wpm"] if z.get("wpm") else "–",
                    "%.0f" % z["snr"] if z.get("snr") is not None else "–", z.get("lock", "–")))
                f.write("\nDekodierter Text in dieser Zeit:\n%s\n" % text)
                mehr = {}
                for zeit, fr, t in self.ring_mehr:
                    if zeit >= ab:
                        k = int(round(fr / 10.0)) * 10
                        mehr[k] = mehr.get(k, "") + t
                if mehr:
                    f.write("\nMehrfach-Decoder (je Signal):\n")
                    for k in sorted(mehr):
                        f.write("%5d Hz: %s\n" % (k, " ".join(mehr[k].split())))
            if not still:
                self.mitschnitt_fertig.emit(pfad, "")
        except Exception as e:
            if still:
                self.log("Laufender Mitschnitt: %s" % e)
                self.auto_ordner = None if isinstance(e, OSError) else self.auto_ordner
            else:
                self.mitschnitt_fertig.emit("", str(e))

    def befehl(self, name, *args):
        self.q.put((name, args))

    # ---------- Drittes Leseverfahren ----------
    def _mitleser_setzen(self, an):
        self.mit_an = "auto" if an == "auto" else bool(an)

    def _mit_auto(self, wpm):
        """Zweite Stufe „automatisch“: nur bei Schwund und zügigem, nicht zu schnellem Tempo. Dort liest sie deutlich
        besser (sie hält sich an den Takt der Station); bei gleichmäßig schwachen Signalen, Handtastung mit gedehnten
        Pausen und hohem Tempo ist der Decoder allein besser. Mit Abstand zwischen Ein und Aus, damit sie nicht
        mitten im Durchgang hin- und herschaltet."""
        try:
            db = self.decoder._schwund_db()
        except Exception:
            return False
        if self.mit_auto_an:
            self.mit_auto_an = db >= MIT_AUTO_AUS and wpm <= MIT_AUTO_WPM + 4
            self.mit_auto_n = 0
        else:
            # erst, wenn es zwei Sekunden lang so aussieht (das Tempo schwankt am Anfang eines Durchgangs)
            self.mit_auto_n = self.mit_auto_n + 1 if (db >= MIT_AUTO_EIN and wpm <= MIT_AUTO_WPM) else 0
            self.mit_auto_an = self.mit_auto_n >= 20
        return self.mit_auto_an

    def _mit_arbeit(self):
        """Rechen-Thread: liest die Momentaufnahmen, damit der Empfang (und der Ton am PC) nicht stockt."""
        while self.laeuft or self.mit_auftrag is not None:
            a, self.mit_auftrag = self.mit_auftrag, None
            if a is None:
                time.sleep(0.05)
                continue
            m, bild, anfang, hz, wpm, alles = a
            try:
                text = m.lesen(bild, anfang, hz, wpm, alles=alles)
                self.mit_ergebnis.append((m, text, anfang + len(bild) - (0 if alles else int(m.RAND * m.rate)), alles))
            except Exception as e:
                self.log("Mitleser: %s" % e)
            self.mit_rechnet = False

    def _mit_worte(self, m, text, schluss=False):
        """Text des dritten Verfahrens wortweise nachbearbeiten, wie es der Decoder mit seinem Text auch tut:
        zusammengeklebte Wörter trennen („CQCQDECE4OMQ“ → „CQ CQ DE CE4OMQ“ – wer schnell gibt, lässt die Wortpause
        oft so kurz wie die zwischen zwei Zeichen), Reihen aus E (Störungen in den Pausen) weglassen. Ein Wort, das
        am Ende des Textes noch nicht abgeschlossen ist, wartet auf seine Fortsetzung (schluss: nichts wartet)."""
        import cwk_decoder
        roh = getattr(m, "wort_rest", "") + (text or "")
        if schluss:
            fertig, m.wort_rest = roh, ""
        else:
            k = max(roh.rfind(" "), roh.rfind("\n"))
            fertig, m.wort_rest = roh[:k + 1], roh[k + 1:]
        if not fertig:
            return ""
        try:
            bek = self.decoder.mischer.bekannt()                  # Rufzeichen, die schon mehrmals kamen
        except Exception:
            bek = ()
        aus, wort = "", ""
        for c in fertig + "\0":
            if c in " \n\0":
                if wort:
                    neu = cwk_decoder.trennen(wort, bekannt=bek)
                    wort = ""
                    if not neu:                               # nur Störung: mit ihrem Leerzeichen weg
                        continue
                    aus += neu
                if c != "\0" and (c == "\n" or (aus and not aus.endswith((" ", "\n")))):
                    aus += c
            else:
                wort += c
        return aus

    def _mit_rest(self, m):
        """Das Verfahren wird verlassen: ein noch wartendes Wort geht nicht verloren."""
        return self._mit_worte(m, "", schluss=True) if m is not None and getattr(m, "wort_rest", "") else ""

    def _mit_unterbruch(self):
        """Senden oder Abstimmen beginnt: nicht auf das dritte Verfahren warten – die Vorschau des Decoders gilt sofort."""
        if self.mit is None and self.mit_ende is None:
            return
        m_alt = self.mit[0] if self.mit is not None else self.mit_ende[0]
        rest = self._mit_rest(m_alt) + "".join(x for _t, x in (self.mit_vor if self.mit is not None else self.mit_ende[1]))
        self.mit, self.mit_vor, self.mit_ergebnis, self.mit_ende, self.mit_auftrag = None, [], [], None, None
        if rest:
            self.ring_text.append((time.time(), rest))
            self.text.emit(rest)

    def _mitlesen(self, t, stueck):
        """t: neuer Text des Decoders, stueck: der Ton dazu. Rückgabe: Text, der jetzt endgültig gilt."""
        import cwk_viterbi
        jetzt = time.time()
        z = self.decoder.zustand()
        hz, wpm = z.get("pitch"), z.get("wpm")
        luecke = jetzt - self.mit_zuletzt > 0.6             # der Ton hängt nicht zusammen
        self.mit_zuletzt = jetzt
        aktiv = bool(self.mit_an) and bool(hz) and bool(wpm) and 8 <= wpm <= 45
        if self.mit_an == "auto":
            aktiv = aktiv and self._mit_auto(wpm)
        aus = ""
        # die letzte Lesung einer beendeten Sendung abholen (oder nach Ablauf der Frist die Vorschau nehmen)
        if self.mit_ende is not None:
            me, vor, frist = self.mit_ende
            for eintrag in list(self.mit_ergebnis):
                if eintrag[0] is me:
                    self.mit_ergebnis.remove(eintrag)
                    aus += self._mit_worte(me, eintrag[1], schluss=eintrag[3])
                    if eintrag[3]:
                        self.mit_ende = None
                        if any("\n" in x for _t, x in vor) and aus.strip():
                            aus = aus.rstrip(" ") + "\n"
            if self.mit_ende is not None and jetzt > frist:
                aus += self._mit_rest(me) + "".join(x for _t, x in vor)
                self.mit_ende = None
        if self.mit is not None and (luecke or not aktiv or abs(hz - self.mit[2]) > 30):
            m, _t0, _hz = self.mit
            lebt = self.mit_thread is not None and self.mit_thread.is_alive()
            if luecke or not lebt or self.mit_ende is not None or m.laenge < RATE:
                aus += self._mit_rest(m) + "".join(x for _t, x in self.mit_vor)     # ohne Schlusslesung: die Vorschau gilt
            else:
                bild, anfang = m.bild()                                 # Schlusslesung: auch der Rand wird freigegeben
                self.mit_ende = (m, list(self.mit_vor), jetzt + 3.0)
                self.mit_auftrag = (m, bild, anfang, self.mit_hzwpm[0], self.mit_hzwpm[1], True)
            self.mit, self.mit_vor = None, []
            self.mit_ergebnis = [e for e in self.mit_ergebnis if self.mit_ende is not None and e[0] is self.mit_ende[0]]
            return aus + (t or "")
        if not aktiv:
            return aus + (t or "")
        if self.mit is None:
            self.mit = (cwk_viterbi.Mitleser(RATE), jetzt, hz)
            self.mit_antwort = jetzt
            if self.mit_thread is None or not self.mit_thread.is_alive():
                self.mit_thread = threading.Thread(target=self._mit_arbeit, daemon=True, name="CW-Mitleser")
                self.mit_thread.start()
        m, t0, _hz = self.mit
        self.mit_hzwpm = (float(hz), float(wpm))
        m.ton(stueck)
        if t:
            if jetzt <= t0 + 1.0:
                aus += t                                    # gehört zum Ton vor dem Einsatz des Verfahrens: gilt gleich
            else:
                self.mit_vor.append((jetzt, t))
        for eintrag in list(self.mit_ergebnis):
            me, text, bis, _alles = eintrag
            if me is not m:
                continue
            self.mit_ergebnis.remove(eintrag)
            self.mit_antwort = jetzt
            grenze = t0 + bis / float(RATE) + 0.6           # bis hierher hat das Verfahren entschieden
            absatz = any("\n" in x for tv, x in self.mit_vor if tv <= grenze)
            self.mit_vor = [(tv, x) for tv, x in self.mit_vor if tv > grenze]
            aus += self._mit_worte(m, text, schluss=_alles)
            if absatz and aus.strip():
                aus = aus.rstrip(" ") + "\n"
        if jetzt - self.mit_antwort > 8.0:                  # das Verfahren kommt nicht nach: der Decoder gilt wieder
            self.log("Mitleser antwortet nicht – der Decoder gilt")
            aus += self._mit_rest(m) + "".join(x for _t, x in self.mit_vor)
            self.mit, self.mit_vor, self.mit_ergebnis = None, [], []
            return aus
        if m.faellig() and not self.mit_rechnet and self.mit_auftrag is None:
            bild, anfang = m.bild()
            self.mit_rechnet = True
            self.mit_auftrag = (m, bild, anfang, float(hz), float(wpm), False)
        return aus

    # ---------- Mehrfach-Decoder (Befehle laufen im Empfangs-Thread) ----------
    def _mehrfach_an(self, an):
        if self.mehrfach is not None:
            self.mehrfach.an = bool(an)
            if not an:
                self.mehrfach.neu()

    def _mehrfach_verschieben(self, df):
        """Funkgerät verstimmt (CAT): gemerkte Tonhöhen der Stationen mitnehmen."""
        self.sprecher.verschieben(float(df))
        if self.mehrfach is not None:
            self.mehrfach.verschieben(float(df))

    def _nach_sprecher(self, t, stuecke):
        """Ausgegebenen Text nach Stationen teilen: [(Text, Nr)]. Leerzeichen gehören zum folgenden Wort."""
        if "".join(x for x, _ in stuecke) != t:
            return [(t, None)]
        gruppen, vor = [], ""
        for text, merk in stuecke:
            if not text.strip():
                vor += text
                continue
            try:
                nr = self.sprecher.zuordnen(text, merk)
            except Exception as e:
                self.log("Stationen: %s" % e)
                nr = None
            if gruppen and gruppen[-1][1] == nr:
                gruppen[-1][0] += vor + text
            else:
                gruppen.append([vor + text, nr])
            vor = ""
        if vor:
            if gruppen:
                gruppen[-1][0] += vor
            else:
                gruppen.append([vor, self.sprecher.akt])
        return [(a, b) for a, b in gruppen]

    def _mehrfach_max(self, n):
        if self.mehrfach is not None:
            self.mehrfach.max_kanaele = int(n)
            self.mehrfach.gedrosselt = False
            self.mehrfach.kanaele = sorted(self.mehrfach.kanaele, key=lambda k: -k.pegel_db)[:int(n)]

    def _tempo_mitgeben(self, von_f, nach_f):
        """Der Haupt-Decoder geht auf eine Station, die der Mehrfach-Decoder schon liest: ihr Tempo gleich
        mitgeben (dann muss er es nicht neu lernen und der Anfang stimmt)."""
        if self.mehrfach is None:
            return
        k = self.mehrfach.kanal_bei(float(von_f))
        if k is not None and not k.d.lernen and k.d.marken_seit_start >= 10:
            import copy
            self.decoder.tempo_merk[round(float(nach_f))] = (copy.deepcopy(k.d.tempo), self.decoder.t)

    def _mehrfach_mein(self, call):
        if self.mehrfach is not None:
            self.mehrfach.mein = call or ""

    def _mehrfach_bereich(self, wpm_min, wpm_max):
        if self.mehrfach is not None:
            self.mehrfach.wpm_min, self.mehrfach.wpm_max = int(wpm_min), int(wpm_max)

    def starten(self, geraet):
        self.stoppen()
        try:
            if geraet == TESTQUELLE or os.environ.get("CWK_TESTAUDIO"):
                ordner = os.environ.get("CWK_TESTAUDIO") or os.path.join(HIER, "Testdateien")
                self.quelle = TestQuelle(ordner)
                self.name = TESTQUELLE
            else:
                idx, liste = geraet_finden(geraet)
                if idx is None:
                    if os.name != "nt" and not liste:
                        import cwk_audio_sd
                        cwk_audio_sd._sd()                  # wirft die Meldung, was zu installieren ist
                    raise OSError("Aufnahmegerät nicht gefunden: %s%s" % (geraet or "–", (" · vorhanden: " + ", ".join(liste)) if liste else ""))
                self.quelle = _quelle_fuer(idx, liste)
                self.name = liste[idx]
            self.quelle.start()
        except Exception as e:
            self.quelle = None
            self.laeuft_sig.emit(False, str(e))
            self.log("Empfang: %s" % e)
            return False
        self.laeuft = True
        self.thread = threading.Thread(target=self._schleife, daemon=True, name="CW-Empfang")
        self.thread.start()
        self.laeuft_sig.emit(True, self.name)
        self.log("Empfang läuft: %s" % self.name)
        return True

    def stoppen(self):
        if self.laeuft:
            self.laeuft = False
            if self.thread:
                self.thread.join(timeout=2)
            if self.quelle:
                q = self.quelle
                self._mit_frist(q.stop, 2.0)
            self.quelle = None
            if self.pc_ton is not None:
                t = self.pc_ton
                self.pc_ton = None
                self._mit_frist(t.schliessen, 1.0)
            self.laeuft_sig.emit(False, "gestoppt")

    def _befehle(self):
        while True:
            try:
                name, args = self.q.get_nowait()
            except queue.Empty:
                return
            try:
                if name.startswith("@"):
                    getattr(self, "_" + name[1:])(*args)
                else:
                    getattr(self.decoder, name)(*args)
            except Exception as e:
                self.log("Decoder-Befehl %s: %s" % (name, e))

    @staticmethod
    def _mit_frist(arbeit, frist):
        """arbeit() in einem eigenen Thread, höchstens frist Sekunden warten. Ein hängender Treiber hält so nie
        den Empfang oder das Schließen des Fensters fest. Rückgabe: Ergebnis oder None."""
        erg = []
        t = threading.Thread(target=lambda: erg.append(arbeit()), daemon=True)
        t.start()
        t.join(frist)
        return erg[0] if erg else None

    def _neu_oeffnen(self):
        """Soundkarte neu öffnen (nach dem Aus- und Einschalten des Funkgeräts bekommt sie oft eine neue Nummer)."""
        if self.name == TESTQUELLE:
            return False
        alt = self.quelle
        threading.Thread(target=lambda: alt.stop(), daemon=True).start()     # darf hängen – wird nicht abgewartet

        def oeffnen():
            idx, liste = geraet_finden(self.name)
            if idx is None:
                return None
            try:
                q = _quelle_fuer(idx, liste)
                q.start()
                return q
            except Exception:
                return None
        q = self._mit_frist(oeffnen, 2.0)
        if q is None:
            return False
        self.quelle = q
        return True

    def _schleife(self):
        puffer = np.zeros(0, dtype=np.int16)
        naechster_zustand = 0.0
        letzter_ton = time.time()
        stumm_gemeldet = False
        naechster_versuch = 0.0
        while self.laeuft:
            time.sleep(0.03)
            self._befehle()
            try:
                neu = self.quelle.lesen()
            except Exception as e:
                neu = None
                if time.time() - letzter_ton < 1.0:
                    letzter_ton = time.time() - 1.0
                self.log("Soundkarte: %s" % e)
            funk = None
            if self.uebung:
                # Übungsbetrieb: Decoder und Wasserfall bekommen den Übungston, die Uhr gibt den Takt. Der Ton vom
                # Funkgerät läuft höchstens leise unter der Wiedergabe am PC mit (siehe _ueb_mit_funk).
                funk = neu
                jetzt = time.time()
                if jetzt - self._ueb_zeit > 1.0:
                    self._ueb_zeit = jetzt - 0.03
                n = int((jetzt - self._ueb_zeit) * RATE)
                if n <= 0:
                    continue
                self._ueb_zeit += n / float(RATE)
                neu = self._uebung_block(n).tobytes()
            if not neu:
                # 4 s kein Ton: Soundkarte hängt (z. B. USB-Verbindung zum Funkgerät gestört) – melden, neu öffnen
                if time.time() - letzter_ton > 4.0:
                    if not stumm_gemeldet:
                        stumm_gemeldet = True
                        self.log("Empfang: keine Daten von %s" % self.name)
                        self.meldung.emit("Kein Ton von %s – Funkgerät aus oder USB-Verbindung gestört? "
                                          "Es wird laufend neu versucht." % self.name)
                    if time.time() >= naechster_versuch:
                        naechster_versuch = time.time() + 5.0
                        if self._neu_oeffnen():
                            self.log("Empfang: %s neu geöffnet" % self.name)
                continue
            letzter_ton = time.time()
            if stumm_gemeldet:
                stumm_gemeldet = False
                self.meldung.emit("Ton von %s ist wieder da." % self.name)
            x = np.frombuffer(neu.tobytes() if hasattr(neu, "tobytes") else bytes(neu), dtype=np.int16)
            try:
                self.ton.emit(x.copy())
            except RuntimeError:
                return
            if self.pc_ton is not None:
                try:
                    self._ton_am_pc(self._ueb_mit_funk(x, funk) if self.uebung else x)
                except Exception as ex:
                    self.log("Ton am PC: %s" % ex)
                    self.pc_ton = None
            q = x[::8].astype(np.float64)
            self.pegel = 10 * np.log10(float(np.mean(q * q)) / 32768.0 ** 2 + 1e-12) if len(q) else -99.0
            self._ring_rein(x)
            self._auto_pruefen()
            puffer = np.concatenate((puffer, x))
            while len(puffer) >= BLOCK:
                zurueck = len(puffer)
                stueck, puffer = puffer[:BLOCK], puffer[BLOCK:]
                if time.time() < self.dreh_bis:
                    # Am VFO wird gedreht: Träger und Stationen ziehen als Pfeifen durch den Durchlass – das gäbe
                    # nur Buchstabensalat. Solange sich die Frequenz ändert, bekommt der Decoder nichts.
                    self.sprecher.unterbrechung()
                    self._mit_unterbruch()
                    if not getattr(self, "_dreh_gemeldet", False):
                        self._dreh_gemeldet = True
                        try:
                            zw = self.decoder.unterbrechung()
                            if zw:
                                self.ring_text.append((time.time(), zw))
                                self.text.emit(zw)
                        except Exception as e:
                            self.log("Decoder: %s" % e)
                    continue
                self._dreh_gemeldet = False
                if self.stumm:
                    # Beim Senden bekommt der Decoder gar nichts. Stille (Nullen) ließe ihn das Rauschen danach
                    # für ein starkes Signal halten – daher kamen die Kürzel unter dem eigenen Text.
                    self.sprecher.unterbrechung()
                    self._mit_unterbruch()
                    continue
                try:
                    t = self.decoder.verarbeiten(stueck)
                except Exception as e:
                    self.log("Decoder: %s" % e)
                    t = ""
                try:
                    werte = self.decoder.spur_abholen()
                    if werte is not None:
                        self.spur.emit(zurueck, werte)
                except RuntimeError:
                    return
                except Exception:
                    pass
                try:
                    if self.decoder.zustand()["lock"] != "suche":
                        self._lock_zeit = time.time()
                except Exception:
                    pass
                if self.mit_an or self.mit is not None or self.mit_ende is not None:
                    try:
                        t = self._mitlesen(t, stueck)
                    except Exception as e:
                        self.log("Mitleser: %s" % e)
                        self.mit, self.mit_vor = None, []
                if t:
                    self.ring_text.append((time.time(), t))
                    self.text.emit(t)
                    # sucht der Decoder gerade ein Signal (Station hat aufgehört, nur Rauschen), ist der Text
                    # Rauschen – nicht anzeigen (im Mitschnitt bleibt er stehen)
                    try:
                        such = self.decoder.zustand()["lock"] == "suche"
                    except Exception:
                        such = False
                    if not such:
                        self._lock_zeit = time.time()
                    # Das letzte Wort einer Aussendung kommt oft erst, wenn der Decoder schon wieder sucht (im Contest
                    # ist das der Staat oder die Nummer) – kurz nach dem Signal zählt der Text deshalb noch.
                    if not such or t == "\n" or time.time() - self._lock_zeit < 2.0:
                        for teil, nr in self._nach_sprecher(t, getattr(self.decoder, "stuecke", [])):
                            z = self.sprecher.zustand()
                            z["sp"] = nr
                            self.text_f.emit(teil, float(self.decoder.pitch or 0.0), z)
                        if t.strip():
                            self.auto_aktiv = True
                m = self.mehrfach
                if m is not None and m.an:
                    try:
                        ev = m.verarbeiten(stueck, self.decoder.pitch if self.decoder.gefasst else None)
                    except Exception as e:
                        ev = []
                        if not self.mehrfach_fehler:
                            self.mehrfach_fehler = True
                            self.log("Mehrfach-Decoder: %s" % e)
                    if ev:
                        self.auto_aktiv = True
                        jetzt = time.time()
                        for kid, f, txt in ev:
                            self.ring_mehr.append((jetzt, f, txt))
                        self.mehrfach_text.emit(ev)
            if time.time() >= naechster_zustand:
                naechster_zustand = time.time() + 0.25
                z = self.decoder.zustand()
                z["pegel"] = self.pegel
                try:
                    z["offen"] = self.decoder.offenes_wort() if self.decoder.gefasst else ""
                    if self.mit_vor:                        # Vorschau des Decoders, bis das dritte Verfahren so weit ist
                        z["offen"] = "".join(x for _t, x in self.mit_vor).replace("\n", " ") + z["offen"]
                    if self.mehrfach is not None and self.mehrfach.an:
                        z["mehrfach"] = self.mehrfach.zustand(self.decoder.pitch if self.decoder.gefasst else None)
                except Exception as e:
                    self.log("Mehrfach-Zustand: %s" % e)
                z["quelle_name"] = getattr(self.quelle, "name", "") or self.name
                tf = self.tonfilter
                if self.tf_an and tf is not None and self.pc_ton is not None:
                    z["tf_mitte"] = tf.mitte if tf.h is not None else 0     # 0 = Filter gerade offen
                self.zustand.emit(z)
