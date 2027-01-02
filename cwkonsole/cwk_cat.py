# -*- coding: utf-8 -*-
"""Verbindung zum Funkgerät (CAT) und CW senden.

Zwei Wege zum Funkgerät:
  „civ“      CI-V direkt über den USB-COM-Port (pyserial). Der Port gehört dann allein der CW-Konsole.
  „rigctld“  Hamlib rigctld über TCP (Vorgabe localhost:4532). rigctld hält den COM-Port; andere Programme
             (z. B. WSJT-X DX Expedition mit „Hamlib NET rigctl“) können gleichzeitig darauf zugreifen.
             Läuft kein rigctld, wird er aus der WS-/WSJT-X-Installation gestartet (dort wird nichts verändert).

Gesendet wird
  „civ“  mit dem Keyer im Funkgerät: CI-V 0x17, Stücke zu höchstens 30 Zeichen, STOP = 0x17 0xFF
         (bei rigctld: send_morse / stop_morse);
  „dtr“/„rts“  durch Tasten der Steuerleitung des COM-Ports (IC-7300-Menü „USB Keying (CW)“), Takt aus dem PC.
Tempo des Keyers: CI-V 0x14 0x0C (0000 = 6 WPM … 0255 = 48 WPM), Break-in: CI-V 0x16 0x47.

Die ganze Arbeit läuft in einem eigenen Thread; das Fenster bekommt Signale."""
import glob
import json
import os
import queue
import re
import socket
import shutil
import subprocess
import threading
import time

from PyQt5.QtCore import QObject, pyqtSignal

import cwk_morse

# CI-V-Adresse und Hamlib-Modellnummer
MODELLE = {"Icom IC-7300": (0x94, 3073), "Icom IC-7610": (0x98, 3078), "Icom IC-705": (0xA4, 3085),
           "Icom IC-9700": (0xA2, 3081)}
# Yaesu: nur über Hamlib (rigctld), Modellnummern nach „rigctl -l“ (Hamlib 4.5). Mit eigenem CAT-Protokoll nicht umgesetzt.
YAESU = {"Yaesu FT-991A": 1035, "Yaesu FT-891": 1036, "Yaesu FT-710": 1049, "Yaesu FTDX-10": 1042,
         "Yaesu FTDX-101D": 1040, "Yaesu FTDX-101MP": 1044, "Yaesu FT-950": 1028, "Yaesu FT-450D": 1046,
         "Yaesu FTDX-3000": 1037}
for _n, _m in YAESU.items():
    MODELLE[_n] = (0, _m)


FLRIG = "FLRig (laufendes Programm, über Hamlib)"     # Hamlib-Modell 4: spricht mit dem laufenden FLRig
FLRIG_MODELL = 4
HAMLIB_VORSATZ = "Hamlib: "


def hamlib_name(nr, mfg, modell):
    return "%s%s %s [%d]" % (HAMLIB_VORSATZ, mfg, modell, nr)


def modell_von(name):
    """Hamlib-Modellnummer zu einem Namen der Geräteliste (Icom und Yaesu fest, FLRig, „Hamlib: … [Nr]“) oder None."""
    if name in MODELLE:
        return MODELLE[name][1]
    if name == FLRIG:
        return FLRIG_MODELL
    m = re.search(r"\[(\d+)\]\s*$", name or "")
    return int(m.group(1)) if name and name.startswith(HAMLIB_VORSATZ) and m else None


def nur_hamlib(name):
    """Alles außer den Icom-Geräten mit eigenem CI-V läuft über Hamlib – und ist nicht am Gerät geprüft."""
    return name in YAESU or name == FLRIG or bool(name and name.startswith(HAMLIB_VORSATZ))


ist_yaesu = nur_hamlib          # frühere Bezeichnung


_hamlib_cache = []


_daten_cache = {}


def _hamlib_daten():
    """Eigenschaften je Hamlib-Modell aus der mitgelieferten Datei (hamlib_modelle.json): {Nr: {…}}."""
    if not _daten_cache:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "hamlib_modelle.json"), encoding="utf-8") as f:
            for x in json.load(f)["modelle"]:
                _daten_cache[x["nr"]] = x
    return _daten_cache


def empfehlung(name):
    """(Text, empfohlene Baudrate oder None) zur Einstellung des gewählten Geräts. Die Angaben zu Hamlib-Geräten kommen
    aus Hamlib selbst (Baudraten, Format, Handshake, was das Gerät über Hamlib kann); nichts davon ist am Gerät geprüft."""
    nr = modell_von(name)
    try:
        x = _hamlib_daten().get(nr)
    except (OSError, ValueError, KeyError, TypeError):
        x = None
    if name in MODELLE and MODELLE[name][0]:
        adr = "%02X" % MODELLE[name][0]
        return ("Empfehlung: CI-V direkt (schnell, ohne rigctld). Im Funkgerät die CI-V-Adresse %sh einstellen (Vorgabe des "
                "Geräts), die CI-V-Baudrate gleich der Baudrate hier (115200 ist üblich) und den COM-Port des USB-Anschlusses "
                "wählen. Soundkarte: die USB-Audio des Geräts." % adr, 115200)
    if name == FLRIG:
        return ("Empfehlung: FLRig starten, dort das Funkgerät einrichten und die Verbindung prüfen. Der XML-RPC-Server von "
                "FLRig läuft in der Vorgabe auf Port 12345. COM-Port und Baudrate stellt man in FLRig ein, nicht hier. "
                "Soundkarte: die USB-Audio des Geräts oder des DigiRig.", None)
    if not x:
        return ("", None)
    t = ["Empfehlung (aus Hamlib, nicht am Gerät geprüft):"]
    baud = None
    if x["baud"]:
        lo, hi = x["baud"]
        baud = hi
        t.append("Serielle Anbindung, Baudrate %d bis %d (%s%s). Im Funkgerät die gleiche Baudrate einstellen wie hier – "
                 "die höchste (%d) gibt die schnellste Anzeige." % (lo, hi, x["format"], ", " + x["handshake"] if x["handshake"] else "", hi))
    elif x["port"] == "Network link":
        t.append("Netzanbindung statt COM-Port.")
    t.append("Über Hamlib verfügbar: Frequenz und Betriebsart%s%s%s." % (
        ", S-Meter" if x["smeter"] else " – <b>kein S-Meter</b>", ", SWR" if x["swr"] else "",
        ", Sendeleistung" if x["leistung"] else ""))
    t.append("CW senden über Hamlib: %s." % ("ja" if x["morse"] else "nein – dann Tastung über DTR/RTS (Einstellungen → Tastung)"))
    if x["status"] and x["status"] != "Stable":
        t.append("Status in Hamlib: %s (weniger erprobt)." % x["status"])
    t.append("DigiRig oder SignaLink: COM-Port der Schnittstelle eintragen, Soundkarte = deren USB-Audio.")
    return (" ".join(t), baud)


def hamlib_modelle(neu=False):
    """Alle Funkgeräte, die Hamlib kennt: [(Nr, Hersteller, Modell, Status)]. Zuerst aus dem installierten rigctld
    („rigctld -l“, passt zur Version dort), sonst aus der mitgelieferten Liste hamlib_modelle.json."""
    if _hamlib_cache and not neu:
        return _hamlib_cache
    liste = []
    exe = rigctld_finden()
    for programm in ([exe] if exe else []) + ["rigctld"]:
        try:
            out = subprocess.run([programm, "-l"], capture_output=True, timeout=8, text=True, errors="replace",
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.splitlines()
        except (OSError, subprocess.SubprocessError):
            continue
        if not out or "Mfg" not in out[0]:
            continue
        k = out[0]
        c = [k.index("Mfg"), k.index("Model"), k.index("Version"), k.index("Status")]
        for z in out[1:]:
            try:
                nr = int(z[:c[0]].strip())
            except ValueError:
                continue
            ende = z.find("RIG_MODEL")
            liste.append((nr, z[c[0]:c[1]].strip(), z[c[1]:c[2]].strip(), z[c[3]:ende if ende > 0 else len(z)].strip()))
        if liste:
            break
    if not liste:
        try:
            liste = [(x["nr"], x["mfg"], x["modell"], x["status"]) for x in _hamlib_daten().values()]
        except (OSError, ValueError, KeyError, TypeError):
            liste = []
    _hamlib_cache[:] = liste
    return _hamlib_cache


def geraeteliste():
    """Auswahlliste für die Einstellungen: Icom (CI-V), FLRig, Yaesu, dann alle weiteren Hamlib-Geräte."""
    fest = ["Icom IC-7300", "Icom IC-7610", "Icom IC-705", "Icom IC-9700", FLRIG] + sorted(YAESU)
    belegt = {modell_von(n) for n in fest}
    # Hamlib-Pseudo-Geräte (Dummy, NET rigctl, FLRig) und Doppelte weglassen
    rest = sorted((hamlib_name(nr, mfg, mod) for nr, mfg, mod, _ in hamlib_modelle()
                   if nr not in belegt and nr not in (1, 2)), key=str.lower)
    return fest + rest
BETRIEBSARTEN = {0x00: "LSB", 0x01: "USB", 0x02: "AM", 0x03: "CW", 0x04: "RTTY", 0x05: "FM", 0x06: "WFM",
                 0x07: "CW-R", 0x08: "RTTY-R", 0x17: "DV"}

# ---------------------------------------------------------------------------
# Text für den Keyer im Funkgerät (CI-V 0x17)
# ---------------------------------------------------------------------------
CIV_ERLAUBT = set("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789/?.-,:'()=+\"@ ")
# „^“ gibt die beiden folgenden Zeichen ohne Pause – so entstehen Umlaute und Betriebszeichen
CIV_ERSATZ = {"Ä": "^AA", "Ö": "^OE", "Ü": "^UT", "ß": "^SZ", "É": "^UI", "È": "^AU", "À": "^WA", "Ñ": "^GM",
              "Ç": "^CE", "<AR>": "^AR", "<SK>": "^SK", "<KN>": "^KN", "<AS>": "^AS", "<BT>": "=", "<SN>": "^SN",
              "<VE>": "^SN", "<KA>": "^KA", "<CT>": "^KA", "<HH>": "^HH", "<BK>": "^BK", "<CL>": "^CL",
              "<AA>": "^AA", "<CH>": "^MM"}
MAX_STUECK = 30


def _zeichen(text):
    """Text → Liste (Index im Text, Zeichen bzw. Betriebszeichen)."""
    out = []
    # zeichenweise groß (ß bliebe sonst nicht ß, sondern würde „SS“)
    s = "".join(c.upper() if len(c.upper()) == 1 else c for c in (text or ""))
    i = 0
    while i < len(s):
        if s[i] == "<":
            j = s.find(">", i)
            if j > i and s[i:j + 1] in CIV_ERSATZ:
                out.append((i, s[i:j + 1]))
                i = j + 1
                continue
        out.append((i, s[i]))
        i += 1
    return out


def civ_text(text):
    """Text → (Zeichenkette für CI-V 0x17, Liste der Zeichen, die das Funkgerät nicht geben kann)."""
    teile, fehlt = [], []
    for _, z in _zeichen(text):
        if z in CIV_ERSATZ:
            teile.append(CIV_ERSATZ[z])
        elif z in CIV_ERLAUBT:
            teile.append(z)
        elif z.isspace():
            teile.append(" ")
        else:
            fehlt.append(z)
    return re.sub(" +", " ", "".join(teile)).strip(), fehlt


def stuecke(text, laenge=MAX_STUECK):
    """Text in Stücke für 0x17 zerlegen: [(von, bis, civ)] – von/bis sind Stellen im Originaltext, getrennt
    wird an Wortgrenzen; ein Betriebszeichen („^AR“) wird nie zerrissen."""
    s = text or ""
    woerter = [(m.start(), m.end()) for m in re.finditer(r"\S+", s)]
    out = []
    akt_von, akt_bis, akt = None, None, ""
    for von, bis in woerter:
        c, _ = civ_text(s[von:bis])
        if not c:
            continue
        if len(c) > laenge:                  # überlanges Wort: zeichenweise teilen
            if akt:
                out.append((akt_von, akt_bis, akt))
                akt = ""
            teil, t_von = "", von
            for i, z in _zeichen(s[von:bis]):
                zc, _ = civ_text(z)
                if teil and len(teil) + len(zc) > laenge:
                    out.append((t_von, von + i, teil))
                    teil, t_von = "", von + i
                teil += zc
            if teil:
                out.append((t_von, bis, teil))
            continue
        if not akt:
            akt_von, akt_bis, akt = von, bis, c
        elif len(akt) + 1 + len(c) <= laenge:
            akt_bis, akt = bis, akt + " " + c
        else:
            out.append((akt_von, akt_bis, akt))
            akt_von, akt_bis, akt = von, bis, c
    if akt:
        out.append((akt_von, akt_bis, akt))
    return out


def keyer_wert(wpm):
    """WPM → Wert 0 … 255 für CI-V 0x14 0x0C (6 … 48 WPM)."""
    wpm = max(6, min(48, int(round(wpm))))
    return int(round((wpm - 6) * 255.0 / 42.0))


def _bcd2(wert):
    """0 … 9999 → zwei Bytes BCD (z. B. 128 → 01 28)."""
    s = "%04d" % wert
    return bytes([int(s[0]) * 16 + int(s[1]), int(s[2]) * 16 + int(s[3])])


def _von_bcd2(b):
    if len(b) < 2:
        return None
    return (b[0] >> 4) * 1000 + (b[0] & 15) * 100 + (b[1] >> 4) * 10 + (b[1] & 15)


SCOPE_SPANNEN = (2500, 5000, 10000, 25000, 50000, 100000, 250000, 500000)   # ± Hz, die Stufen des IC-7300


def frequenz_bcd(hz):
    """Hz → 5 Bytes BCD, niedrigste Stelle zuerst (CI-V)."""
    s = "%010d" % int(hz)
    out = []
    for i in range(5):
        paar = s[8 - 2 * i:10 - 2 * i]
        out.append(int(paar[0]) * 16 + int(paar[1]))
    return bytes(out)


def frequenz_von_bcd(b):
    if len(b) < 5:
        return None
    hz = 0
    for i in range(4, -1, -1):
        hz = hz * 100 + (b[i] >> 4) * 10 + (b[i] & 15)
    return hz


def s_db(wert):
    """IC-7300-S-Meter (0000 = S0, 0120 = S9, 0241 = S9+60) → dB über S9."""
    if wert is None:
        return None
    if wert <= 120:
        return wert / 120.0 * 54.0 - 54.0
    return (wert - 120) / 121.0 * 60.0


# Po-Anzeige des IC-7300 (CI-V 15 11): Rohwert → Anteil der vollen Leistung. Die Anzeige ist nicht linear: laut
# CI-V-Tabelle sind 143 = 50 % und 213 = 100 %; bei eingestellten 10 % liefert das Gerät etwa 40.
PO_KURVE = [(0, 0.0), (40, 0.10), (143, 0.50), (213, 1.00)]


def po_anteil(roh):
    """Rohwert der Po-Anzeige → Anteil der vollen Leistung (0…1,2), zwischen den Stützpunkten geradlinig."""
    if roh is None:
        return None
    roh = max(0.0, float(roh))
    for (x0, y0), (x1, y1) in zip(PO_KURVE, PO_KURVE[1:]):
        if roh <= x1:
            return y0 + (y1 - y0) * (roh - x0) / (x1 - x0)
    (x0, y0), (x1, y1) = PO_KURVE[-2:]
    return min(1.2, y1 + (y1 - y0) * (roh - x1) / (x1 - x0))


def swr_wert(wert):
    """IC-7300-SWR-Anzeige (0000 = 1,0, 0048 = 1,5, 0080 = 2,0, 0120 = 3,0)."""
    pkt = [(0, 1.0), (48, 1.5), (80, 2.0), (120, 3.0), (255, 6.0)]
    for (x0, y0), (x1, y1) in zip(pkt, pkt[1:]):
        if wert <= x1:
            return y0 + (y1 - y0) * (wert - x0) / float(x1 - x0)
    return 6.0


FRQ_TAKT = 0.33        # s: Abstand der Frequenzabfragen im Empfang


class CatFehler(Exception):
    pass


HAENGT = ("%s antwortet nicht (Windows: Zeitlimit überschritten). Meist hängt dann die USB-Verbindung zum Funkgerät – "
          "Funkgerät aus- und wieder einschalten oder USB-Kabel neu stecken, die CW-Konsole verbindet sich danach von "
          "selbst.")


# Wird beim Abbruch noch geschlossen? (Der Treiber kann beim Schließen hängen – dann hält die CW-Konsole den Port
# selbst noch fest, und „belegt“ wäre die falsche Erklärung.)
_SCHLIESSEN_HAENGT = {"an": False}


def _haengt(text):
    t = str(text).lower()
    return any(k in t for k in ("121", "semaphore", "zeitlimit", "write timeout", "ein an das system angeschlossenes",
                                "device does not recognize", "gerät erkennt den befehl nicht", "errno 31", "(31"))


# ---------------------------------------------------------------------------
# CI-V direkt
# ---------------------------------------------------------------------------
class CivPort:
    """CI-V über den COM-Port. DTR und RTS werden schon vor dem Öffnen auf „aus“ gestellt – steht im IC-7300
    „USB Keying (CW)“ auf DTR oder RTS, würde der Sender sonst beim Öffnen tasten."""
    art = "civ"

    def __init__(self, port, baud, adresse=0x94, serial_fabrik=None):
        self.port_name, self.baud = port, int(baud)
        self.adr, self.ctrl = adresse, 0xE0
        self.fabrik = serial_fabrik
        self.s = None
        self.lock = threading.Lock()
        self.puffer = bytearray()
        self.name = "CI-V %s" % port
        self._scope = None                       # Scope-Zeile, die gerade aus Teilstücken zusammengesetzt wird
        self.scope_zeilen = []                   # fertige Zeilen: (von Hz, bis Hz, Pegel 0..160 als bytes)

    def oeffnen(self):
        if not self.port_name:
            raise CatFehler("Kein COM-Port eingestellt (Einstellungen → Funkgerät)")
        if self.fabrik:
            self.s = self.fabrik()
        else:
            try:
                import serial
            except ImportError:
                raise CatFehler("pyserial fehlt – bitte Installieren.bat noch einmal ausführen")
            s = serial.Serial()
            s.port = self.port_name
            s.baudrate = self.baud
            s.timeout = 0.02
            s.write_timeout = 1.0
            s.dtr = False
            s.rts = False
            try:
                s.open()
            except Exception as e:
                t = str(e)
                if "Zugriff" in t or "Access" in t or "denied" in t.lower() or "PermissionError" in t:
                    if _SCHLIESSEN_HAENGT["an"]:
                        raise CatFehler(HAENGT % self.port_name)
                    raise CatFehler("%s ist belegt – läuft noch ein anderes Programm (z. B. WSJT-X, FLRig) oder rigctld?" % self.port_name)
                if _haengt(t):
                    raise CatFehler(HAENGT % self.port_name)
                if "FileNotFound" in t or "nicht finden" in t or "cannot find" in t.lower():
                    raise CatFehler("%s gibt es nicht – Funkgerät aus oder USB-Kabel ab?" % self.port_name)
                raise CatFehler("%s: %s" % (self.port_name, t))
            self.s = s
        self.puffer = bytearray()
        f = self.frequenz()
        if f is None:
            self.schliessen()
            raise CatFehler("%s offen, aber keine Antwort vom Funkgerät (Baudrate %d, CI-V-Adresse %02X?)"
                            % (self.port_name, self.baud, self.adr))

    def schliessen(self):
        s, self.s = self.s, None
        if s is None:
            return

        def zu():
            try:
                s.dtr = False
                s.rts = False
            except Exception:
                pass
            try:
                s.close()
            except Exception:
                pass
            _SCHLIESSEN_HAENGT["an"] = False
        # bei gestörter USB-Verbindung kann das Schließen im Treiber hängen – dann nicht darauf warten
        t = threading.Thread(target=zu, daemon=True)
        t.start()
        t.join(1.5)
        if t.is_alive():
            _SCHLIESSEN_HAENGT["an"] = True

    def linie(self, welche, an):
        """DTR oder RTS setzen (Tastung)."""
        if welche == "dtr":
            self.s.dtr = bool(an)
        else:
            self.s.rts = bool(an)

    # ----- Rahmen -----
    def _rahmen(self, daten):
        return bytes([0xFE, 0xFE, self.adr, self.ctrl]) + bytes(daten) + b"\xFD"

    def _naechster_rahmen(self, bis):
        """Einen vollständigen Rahmen (ziel, quelle, inhalt) lesen oder None bei Zeitablauf."""
        while True:
            a = self.puffer.find(b"\xFE\xFE")
            if a >= 0:
                e = self.puffer.find(b"\xFD", a + 2)
                if e >= 0:
                    r = bytes(self.puffer[a + 2:e])
                    del self.puffer[:e + 1]
                    while r[:1] == b"\xFE":
                        r = r[1:]
                    if len(r) >= 2:
                        return r[0], r[1], r[2:]
                    continue
            elif len(self.puffer) > 1:
                del self.puffer[:-1]
            if time.perf_counter() >= bis:
                return None
            neu = self.s.read(max(64, min(4096, getattr(self.s, "in_waiting", 0) or 0)))
            if neu:
                self.puffer.extend(neu)

    def befehl(self, daten, timeout=0.4):
        """Befehl senden, auf die Antwort warten. Rückgabe (ok, nutzdaten): ok True (FB oder Daten), False (FA = NG),
        None (keine Antwort). Das Echo des eigenen Befehls (USB-Echo) wird übergangen."""
        daten = bytes(daten)
        with self.lock:
            if self.s is None:
                raise CatFehler("nicht verbunden")
            self.s.write(self._rahmen(daten))
            bis = time.perf_counter() + timeout
            while True:
                r = self._naechster_rahmen(bis)
                if r is None:
                    return None, b""
                ziel, quelle, inhalt = r
                if quelle == self.adr and inhalt[:2] == b"\x27\x00" and daten[:2] != b"\x27\x00":
                    self._scope_teil(inhalt)     # Scope-Daten laufen von selbst ein – einsortieren, weiter warten
                    continue
                if quelle == self.ctrl or ziel != self.ctrl or quelle != self.adr:
                    continue                 # Echo, Transceive-Meldung oder fremder Teilnehmer
                if inhalt == b"\xFB":
                    return True, b""
                if inhalt == b"\xFA":
                    return False, b""
                if inhalt[:len(daten)] == daten:
                    return True, inhalt[len(daten):]
                if inhalt[:1] == daten[:1]:
                    return True, inhalt[len(daten):]

    # ----- Spektrum: die Scope-Daten des Funkgeräts (wie auf seinem Bildschirm) -----
    def _scope_teil(self, inhalt):
        """Ein Teilstück der Scope-Daten (27 00) einsortieren. Eine Zeile kommt über USB in 11 Stücken: das erste
        nennt Betriebsart des Scopes und Frequenzen, die folgenden tragen zusammen 475 Pegelwerte (0 bis 160)."""
        d = inhalt[2:]
        if len(d) < 3:
            return
        nr, anzahl = (d[1] >> 4) * 10 + (d[1] & 15), (d[2] >> 4) * 10 + (d[2] & 15)
        rest = d[3:]
        if nr == 1:
            if len(rest) < 12:
                self._scope = None
                return
            self._scope = {"art": rest[0], "f1": frequenz_von_bcd(rest[1:6]), "f2": frequenz_von_bcd(rest[6:11]),
                           "aussen": rest[11], "daten": bytearray(rest[12:]), "nr": 1}
        elif self._scope is not None and nr == self._scope["nr"] + 1:
            self._scope["daten"].extend(rest)
            self._scope["nr"] = nr
        else:
            self._scope = None                   # Stück verloren: diese Zeile verwerfen
            return
        if nr >= anzahl:
            z, self._scope = self._scope, None
            if z["art"] in (0, 2):               # Mitte und Spanne (±)
                von, bis = z["f1"] - z["f2"], z["f1"] + z["f2"]
            else:                                # feste Kanten
                von, bis = z["f1"], z["f2"]
            if len(z["daten"]) >= 50 and bis > von and not z["aussen"]:
                self.scope_zeilen.append((int(von), int(bis), bytes(z["daten"]), int(z["art"])))
                del self.scope_zeilen[:-6]

    def scope_ausgabe(self, an):
        """Ausgabe der Scope-Daten ein- oder ausschalten. True = angenommen, False = vom Funkgerät abgelehnt
        (dort steht „CI-V USB Port“ nicht auf „Unlink from [REMOTE]“ oder die Baudrate nicht auf 115200)."""
        ok, _ = self.befehl([0x27, 0x11, 1 if an else 0])
        if not an:
            self._scope = None
            self.scope_zeilen = []
        return ok

    def scope_ref(self, db=None):
        """REF-Pegel des Scopes (−20,0 … +20,0 dB in 0,5-dB-Schritten) setzen – oder lesen (db None).
        Rückgabe: der Wert in dB, None = nicht angenommen oder keine Antwort."""
        if db is None:
            ok, d = self.befehl([0x27, 0x19, 0x00])
            if not ok or len(d) < 3:
                return None
            v = (d[0] >> 4) * 10 + (d[0] & 15) + (d[1] >> 4) / 10.0
            return -v if d[2] == 1 else v
        v = max(-20.0, min(20.0, round(float(db) * 2.0) / 2.0))
        b = abs(v)
        ganz, zehntel = int(b), int(round((b - int(b)) * 10))
        ok, _ = self.befehl([0x27, 0x19, 0x00, (ganz // 10) * 16 + ganz % 10, zehntel * 16, 1 if v < 0 else 0])
        return v if ok else None

    def scope_spanne(self, hz):
        """Breite des Ausschnitts am Funkgerät einstellen. hz = ± um die eingestellte Frequenz (CENTER-Betrieb,
        eine der Stufen SCOPE_SPANNEN); 0 = die festen Kanten des Funkgeräts (FIX-Betrieb). True = angenommen."""
        hz = int(hz or 0)
        if not hz:
            ok, _ = self.befehl([0x27, 0x14, 0x00, 0x01])
            return bool(ok)
        if hz not in SCOPE_SPANNEN:
            return False
        ok, _ = self.befehl([0x27, 0x14, 0x00, 0x00])
        ok2, _ = self.befehl(bytes([0x27, 0x15, 0x00]) + frequenz_bcd(hz))
        return bool(ok) and bool(ok2)

    def scope_lesen(self):
        """Eingelaufene Scope-Daten abholen, ohne zu warten. Rückgabe: fertige Zeilen (älteste zuerst)."""
        with self.lock:
            if self.s is None:
                return []
            n = getattr(self.s, "in_waiting", 0) or 0
            if n:
                self.puffer.extend(self.s.read(min(n, 8192)))
            while True:
                r = self._naechster_rahmen(0.0)
                if r is None:
                    break
                if r[1] == self.adr and r[2][:2] == b"\x27\x00":
                    self._scope_teil(r[2])
            z, self.scope_zeilen = self.scope_zeilen, []
            return z

    # ----- Befehle -----
    def frequenz(self):
        ok, d = self.befehl([0x03])
        return frequenz_von_bcd(d) if ok else None

    def frequenz_setzen(self, hz):
        ok, _ = self.befehl(b"\x05" + frequenz_bcd(hz))
        return bool(ok)

    def betriebsart(self):
        ok, d = self.befehl([0x04])
        return BETRIEBSARTEN.get(d[0], "?") if ok and d else None

    def cw_einstellen(self):
        """Auf CW schalten (CW-R bleibt CW-R), das Filter (FIL1/2/3) bleibt. Rückgabe: ob das Funkgerät jetzt in CW
        ist."""
        ok, d = self.befehl([0x04])
        if ok and d and d[0] in (0x03, 0x07):
            return True
        fil = d[1] if ok and d and len(d) > 1 and d[1] in (1, 2, 3) else None
        ok, _ = self.befehl(bytes([0x06, 0x03] + ([fil] if fil else [])))
        return bool(ok)

    def art_filter(self):
        """(Betriebsart, Filter 1/2/3) – Filter None, wenn das Funkgerät keines meldet."""
        ok, d = self.befehl([0x04])
        if not ok or not d:
            return None, None
        return BETRIEBSARTEN.get(d[0], "?"), (d[1] if len(d) > 1 and d[1] in (1, 2, 3) else None)

    def art_setzen(self, art, fil=None):
        """Betriebsart (CW, USB, LSB, AM …) und Filter (1/2/3) einstellen. fil None: das Filter bleibt."""
        code = {v: k for k, v in BETRIEBSARTEN.items()}.get(art)
        if code is None:
            return False
        if fil not in (1, 2, 3):
            fil = self.art_filter()[1]
        ok, _ = self.befehl(bytes([0x06, code] + ([fil] if fil in (1, 2, 3) else [])))
        return bool(ok)

    def keyer(self, wpm):
        ok, _ = self.befehl(b"\x14\x0C" + _bcd2(keyer_wert(wpm)))
        return bool(ok)

    def breakin(self, art):
        ok, _ = self.befehl(bytes([0x16, 0x47, {"aus": 0, "semi": 1, "full": 2}.get(art, 1)]))
        return bool(ok)

    def breakin_lesen(self):
        ok, d = self.befehl([0x16, 0x47])
        return {0: "aus", 1: "semi", 2: "full"}.get(d[0]) if ok and d else None

    def cw_pitch(self):
        """CW-Pitch des Funkgeräts (CI-V 0x14 0x09: 0000 = 300 Hz … 0255 = 900 Hz)."""
        ok, d = self.befehl([0x14, 0x09])
        v = _von_bcd2(d) if ok else None
        return int(round((300 + v * 600.0 / 255.0) / 5.0) * 5) if v is not None else None

    def cw(self, civ):
        ok, _ = self.befehl(b"\x17" + civ.encode("ascii"), timeout=0.6)
        return ok

    def cw_stop(self):
        ok, _ = self.befehl(b"\x17\xFF")
        return bool(ok)

    def _messwert(self, unter):
        ok, d = self.befehl([0x15, unter])
        return _von_bcd2(d) if ok else None

    def smeter(self):
        return s_db(self._messwert(0x02))

    def sende_werte(self):
        po, swr, alc = self._messwert(0x11), self._messwert(0x12), self._messwert(0x13)
        w = {"tx": True}
        if alc is not None:
            w["alc"] = min(1.0, alc / 400.0)
        if po is not None:
            w["po_rel"] = po_anteil(po)
        if swr is not None:
            w["swr"] = swr_wert(swr)
        return w

    def sendet(self):
        ok, d = self.befehl([0x1C, 0x00])
        return bool(d[0]) if ok and d else None


# ---------------------------------------------------------------------------
# Nur Tastung über den COM-Port (ohne CAT), z. B. DigiRig
# ---------------------------------------------------------------------------
class TastPort:
    """Das Funkgerät hat kein CAT (oder es wird nicht gebraucht): Der COM-Port dient nur zum Tasten über DTR oder RTS.
    Frequenz und Betriebsart kennt das Programm dann nicht vom Gerät: Die Frequenz ist ein Wert im Programm (Einstellungen
    oder Bandknopf) und bestimmt, ob gesendet werden darf – sie muss mit dem Funkgerät übereinstimmen. DTR und RTS bleiben
    beim Öffnen und Schließen aus."""
    art = "taste"

    def __init__(self, port, frequenz_hz=28025000, serial_fabrik=None):
        self.port_name = port
        self.hz = int(frequenz_hz or 28025000)
        self.fabrik = serial_fabrik
        self.s = None
        self.name = "nur Tastung %s" % port

    def oeffnen(self):
        if not self.port_name:
            raise CatFehler("Kein COM-Port eingestellt (Einstellungen → Funkgerät)")
        if self.fabrik:
            self.s = self.fabrik()
            return
        try:
            import serial
        except ImportError:
            raise CatFehler("pyserial fehlt – bitte Installieren.bat noch einmal ausführen")
        s = serial.Serial()
        s.port = self.port_name
        s.baudrate = 9600
        s.dtr = False
        s.rts = False
        try:
            s.open()
        except Exception as e:
            t = str(e)
            if "Zugriff" in t or "Access" in t or "denied" in t.lower() or "PermissionError" in t:
                raise CatFehler("%s ist belegt – läuft noch ein anderes Programm am COM-Port?" % self.port_name)
            if "FileNotFound" in t or "nicht finden" in t or "cannot find" in t.lower():
                raise CatFehler("%s gibt es nicht – Schnittstelle nicht angesteckt?" % self.port_name)
            raise CatFehler("%s: %s" % (self.port_name, t))
        self.s = s

    def schliessen(self):
        s, self.s = self.s, None
        if s is None:
            return
        for n in ("dtr", "rts"):
            try:
                setattr(s, n, False)
            except Exception:
                pass
        try:
            s.close()
        except Exception:
            pass

    def linie(self, welche, an):
        if welche == "dtr":
            self.s.dtr = bool(an)
        else:
            self.s.rts = bool(an)

    # Das Gerät meldet nichts: feste Werte
    def frequenz(self):
        return self.hz

    def frequenz_setzen(self, hz):
        self.hz = int(hz)
        return True

    def betriebsart(self):
        return "CW"

    def art_filter(self):
        return "CW", None

    def cw_einstellen(self):
        return True

    def art_setzen(self, art, fil=None):
        return art == "CW"

    def keyer(self, wpm):
        return True

    def breakin(self, art):
        return True

    def breakin_lesen(self):
        return None

    def cw_pitch(self):
        return None

    def smeter(self):
        return None

    def sende_werte(self):
        return {"tx": True}

    def sendet(self):
        return None


# ---------------------------------------------------------------------------
# Hamlib rigctld (TCP)
# ---------------------------------------------------------------------------
def rigctld_finden():
    """rigctld suchen: Windows in einer WS-/WSJT-X- oder Hamlib-Installation, überall sonst im Suchpfad (Linux:
    Paket libhamlib-utils) und in den üblichen Ordnern. Es wird nur gelesen."""
    muster = [r"C:\WS\*\bin\rigctld*.exe", r"C:\WS\bin\rigctld*.exe", r"C:\WSJT\*\bin\rigctld*.exe",
              r"C:\Program Files\wsjtx\bin\rigctld*.exe", r"C:\Program Files\hamlib*\bin\rigctld.exe",
              r"C:\Program Files (x86)\hamlib*\bin\rigctld.exe"]
    for m in muster:
        treffer = sorted(glob.glob(m), reverse=True)
        if treffer:
            return treffer[0]
    gefunden = shutil.which("rigctld")
    if gefunden:
        return gefunden
    for p in ("/usr/bin/rigctld", "/usr/local/bin/rigctld", "/opt/homebrew/bin/rigctld", "/opt/local/bin/rigctld"):
        if os.path.isfile(p) and os.access(p, os.X_OK):
            return p
    return None


class Rigctld:
    art = "rigctld"

    def __init__(self, adresse, com_port, baud, modell=3073, starten=True, geraet=None):
        """geraet: Adresse statt COM-Port (FLRig, z. B. localhost:12345)."""
        self.geraet = geraet
        a = (adresse or "localhost:4532").strip()
        self.host, _, p = a.rpartition(":") if ":" in a else (a, "", "4532")
        self.host = self.host or "localhost"
        self.port = int(p or 4532)
        self.com_port, self.baud, self.modell = com_port, int(baud), modell
        self.starten = starten
        self.sock = None
        self.lock = threading.Lock()
        self.rest = b""
        self.prozess = None
        self.name = "rigctld %s:%d" % (self.host, self.port)

    def _verbinden(self):
        s = socket.create_connection((self.host, self.port), timeout=1.5)
        s.settimeout(2.0)
        self.sock = s
        self.rest = b""

    def oeffnen(self):
        try:
            self._verbinden()
        except OSError:
            if not self.starten or self.host not in ("localhost", "127.0.0.1"):
                raise CatFehler("rigctld unter %s:%d antwortet nicht" % (self.host, self.port))
            exe = rigctld_finden()
            if not exe:
                raise CatFehler("rigctld läuft nicht und wurde nicht gefunden – unter Linux: sudo apt install libhamlib-utils; "
                                "unter Windows: WSJT-X oder Hamlib installieren. Oder Einstellungen → Funkgerät → „CI-V direkt“")
            if not self.com_port and not self.geraet:
                raise CatFehler("Kein COM-Port eingestellt (Einstellungen → Funkgerät)")
            args = [exe, "-m", str(self.modell), "-r", self.geraet or self.com_port, "-T", "127.0.0.1", "-t", str(self.port)]
            if not self.geraet:
                args[5:5] = ["-s", str(self.baud)]
            try:
                self.prozess = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except OSError as e:
                raise CatFehler("rigctld ließ sich nicht starten: %s" % e)
            ende = time.time() + 6
            while True:
                time.sleep(0.4)
                try:
                    self._verbinden()
                    break
                except OSError:
                    if self.prozess.poll() is not None:
                        raise CatFehler("rigctld hat sofort beendet – ist %s belegt?" % self.com_port)
                    if time.time() > ende:
                        raise CatFehler("rigctld startet nicht")
        try:
            hz = self.frequenz()
        except OSError:
            hz = None
        if hz is None:
            self.schliessen()
            if self.geraet:
                raise CatFehler("FLRig unter %s antwortet nicht – läuft FLRig, ist das Funkgerät dort verbunden und stimmt "
                                "die Adresse (Einstellungen → Funkgerät)?" % self.geraet)
            raise CatFehler("rigctld antwortet, aber das Funkgerät nicht")

    def schliessen(self):
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
        self.sock = None
        if self.prozess is not None and self.prozess.poll() is None:
            try:
                self.prozess.terminate()
            except OSError:
                pass
        self.prozess = None

    def befehl(self, zeile, timeout=2.5):
        """Befehl im erweiterten Format („+“) – Rückgabe (rprt, Zeilen davor)."""
        with self.lock:
            if self.sock is None:
                raise CatFehler("nicht verbunden")
            self.sock.sendall(("+" + zeile + "\n").encode("latin-1"))
            zeilen = []
            bis = time.time() + timeout
            while time.time() < bis:
                while b"\n" in self.rest:
                    z, self.rest = self.rest.split(b"\n", 1)
                    z = z.decode("latin-1", "replace").strip()
                    if z.startswith("RPRT"):
                        try:
                            return int(z.split()[1]), zeilen
                        except (IndexError, ValueError):
                            return -1, zeilen
                    zeilen.append(z)
                try:
                    neu = self.sock.recv(4096)
                except socket.timeout:
                    continue
                if not neu:
                    raise CatFehler("rigctld hat die Verbindung beendet")
                self.rest += neu
            raise CatFehler("rigctld antwortet nicht")

    @staticmethod
    def _zahl(zeilen):
        for z in reversed(zeilen):
            m = re.search(r"(-?\d+(?:\.\d+)?)\s*$", z)
            if m:
                return float(m.group(1))
        return None

    def frequenz(self):
        r, z = self.befehl("f")
        f = self._zahl([x for x in z if x.lower().startswith("frequency")] or z)
        return int(f) if r == 0 and f is not None else None

    def frequenz_setzen(self, hz):
        return self.befehl("F %d" % int(hz))[0] == 0

    def betriebsart(self):
        r, z = self.befehl("m")
        for x in z:
            if x.lower().startswith("mode:"):
                m = x.split(":", 1)[1].strip().upper()
                return {"CWR": "CW-R", "PKTUSB": "USB-D", "PKTLSB": "LSB-D"}.get(m, m)
        return None

    def cw_einstellen(self):
        if (self.betriebsart() or "").startswith("CW"):
            return True
        return self.befehl("M CW 0")[0] == 0

    def art_filter(self):
        """Über rigctld: nur die Betriebsart – die Filter 1/2/3 kennt Hamlib nicht als solche."""
        return self.betriebsart(), None

    def art_setzen(self, art, fil=None):
        return self.befehl("M %s 0" % {"CW-R": "CWR"}.get(art, art))[0] == 0

    def keyer(self, wpm):
        return self.befehl("L KEYSPD %d" % max(6, min(48, int(round(wpm)))))[0] == 0

    def breakin(self, art):
        ok1 = self.befehl("U FBKIN %d" % (1 if art == "full" else 0))[0] == 0
        ok2 = self.befehl("U SBKIN %d" % (1 if art == "semi" else 0))[0] == 0
        return ok1 or ok2

    def breakin_lesen(self):
        return None

    def cw_pitch(self):
        r, z = self.befehl("l CWPITCH")
        v = self._zahl(z) if r == 0 else None
        return int(v) if v else None

    def cw(self, civ):
        return self.befehl("b %s" % civ)[0] == 0

    def cw_stop(self):
        return self.befehl("\\stop_morse")[0] == 0

    def smeter(self):
        r, z = self.befehl("l STRENGTH")
        return self._zahl(z) if r == 0 else None

    def sende_werte(self):
        w = {"tx": True}
        r, z = self.befehl("l SWR")
        if r == 0 and self._zahl(z) is not None:
            w["swr"] = self._zahl(z)
        r, z = self.befehl("l RFPOWER_METER")
        if r == 0 and self._zahl(z) is not None:
            w["po_rel"] = self._zahl(z)
        r, z = self.befehl("l ALC")
        if r == 0 and self._zahl(z) is not None:
            w["alc"] = min(1.0, self._zahl(z))
        return w

    def sendet(self):
        r, z = self.befehl("t")
        v = self._zahl(z)
        return bool(v) if r == 0 and v is not None else None


# ---------------------------------------------------------------------------
# Steuerung im eigenen Thread
# ---------------------------------------------------------------------------
class _Tipp(str):
    """Text, der beim Tippen mitgesendet wird: eine solche Aussendung wächst, solange weitergeschrieben wird."""


class _Tempo(str):
    """Text, der mit eigenem Tempo hinausgeht (z. B. das Rufzeichen langsamer, wenn die Station nachfragt). Danach
    gilt wieder das eingestellte Keyer-Tempo."""
    wpm = None


UNENDLICH = float("inf")


class Funkgeraet(QObject):
    verbunden = pyqtSignal(bool, str)            # verbunden?, Text für die Anzeige
    frequenz = pyqtSignal(int, str)              # Hz, Betriebsart
    messwerte = pyqtSignal(dict)                 # für das S-Meter
    sendet = pyqtSignal(bool)
    fortschritt = pyqtSignal(str, str, str, float)   # gesendet, aktuell, wartend, Restzeit (s)
    fertig = pyqtSignal(str, str)                # Text, „fertig“ / „abgebrochen“ / Fehlertext
    begonnen = pyqtSignal(str)                   # Text, dessen Aussendung jetzt beginnt
    tipp_begonnen = pyqtSignal(str)              # dasselbe für eine getippte Aussendung (sie wächst noch)
    tipp_stand = pyqtSignal(str)                 # getippte Aussendung: ihr ganzer Text nach Anhängen oder Kürzen
    breakin_sig = pyqtSignal(str)
    pitch_sig = pyqtSignal(int)                  # CW-Pitch am Funkgerät (Hz)
    filter_sig = pyqtSignal(int)                 # Filter am Funkgerät: 1, 2, 3 – 0 unbekannt (z. B. über rigctld)
    spektrum = pyqtSignal(object)                # Zeile des Band-Spektrums: (von Hz, bis Hz, Pegel 0..160)
    panorama_stand = pyqtSignal(bool, str)       # Band-Spektrum läuft?, sonst Text, warum nicht
    ref_stand = pyqtSignal(float)                # REF-Pegel des Scopes am Funkgerät (dB), gelesen oder gesetzt
    meldung = pyqtSignal(str)

    def __init__(self, log=print, verbindung_fabrik=None):
        super().__init__()
        self.log = log
        self.fabrik = verbindung_fabrik          # für Tests: liefert ein Verbindungsobjekt
        self.q = queue.Queue()
        self.stop_ev = threading.Event()
        self.thread = None
        self.laeuft = False
        self.v = None
        self.einst = {}
        self.hz = None
        self.art = ""
        self.job = None
        self.warteschlange = []
        self.wpm = 22
        self.bk = "semi"
        self.taster = None                       # Thread für DTR/RTS-Tastung
        self.nachlauf = None                     # nach dem Senden: warten, bis das Funkgerät wirklich auf Empfang ist
        self.letztes_ende = None                 # wann das letzte Zeichen der vorigen Aussendung gegeben war
        self.letzter_schluss_leer = False        # … und ob ihr Text mit einem Leerzeichen aufhörte
        self.tipp_vor = ""                       # getipptes Leerzeichen, solange nichts lief: Wortabstand davor
        self.pan_wunsch = False                  # Band-Spektrum gewünscht (bleibt über eine neue Verbindung hinweg)
        self.pan_an = False                      # … und das Funkgerät liefert
        self.t_pan = 0.0

    # ----- vom Fenster aus (beliebiger Thread) -----
    def starten(self, einst):
        self.beenden()
        self.einst = dict(einst)
        self.wpm = int(einst.get("KeyerWpm", 22))
        self.bk = einst.get("BreakIn", "semi")
        if einst.get("Verbindung") == "keine":
            self.verbunden.emit(False, "Funkgerät: keine Verbindung eingestellt")
            return
        self.laeuft = True
        self.thread = threading.Thread(target=self._schleife, daemon=True, name="CW-CAT")
        self.thread.start()

    def beenden(self):
        if self.laeuft:
            self.stop()
            self.laeuft = False
            if self.thread:
                self.thread.join(timeout=3)
        self.thread = None

    def yaesu_gesperrt(self):
        """Geräte über Hamlib/FLRig sind ungetestet: gesendet wird erst, wenn es in den Einstellungen freigegeben ist."""
        return ist_yaesu(self.einst.get("Funkgeraet", "")) and not self.einst.get("GeraetSenden", self.einst.get("YaesuSenden", False))

    def senden(self, text, wpm=None):
        """wpm: nur für diese Aussendung ein anderes Tempo (danach wieder das eingestellte)."""
        if self.yaesu_gesperrt():
            self.fertig.emit(str(text), "Senden mit diesem Gerät nicht freigegeben (Einstellungen → Funkgerät)")
            return
        if wpm:
            t = _Tempo(text)
            t.wpm = int(wpm)
            text = t
        self.q.put(("senden", text))

    def tippen(self, text):
        """Beim Tippen mitsenden: der Text kommt an die laufende getippte Aussendung (oder beginnt eine)."""
        if self.yaesu_gesperrt():
            return
        self.q.put(("tippen", text))

    def tipp_zurueck(self, n):
        """Die letzten n getippten Zeichen zurücknehmen – soweit sie noch nicht ans Funkgerät gegangen sind."""
        self.q.put(("tipp_zurueck", int(n)))

    def stop(self):
        """Sofort abbrechen – auch was noch in der Warteschlange steht. Der Stopp-Befehl (0x17 0xFF) geht gleich
        hinaus, ohne auf den Arbeits-Thread zu warten."""
        self.stop_ev.set()
        self.q.put(("stop",))
        j, v = self.job, self.v
        if j and v is not None and j.get("tastung") == "civ":
            threading.Thread(target=self._stop_sofort, args=(v,), daemon=True).start()

    @staticmethod
    def _stop_sofort(v):
        try:
            v.cw_stop()
        except Exception:
            pass

    def keyer(self, wpm):
        self.q.put(("keyer", int(wpm)))

    def breakin(self, art):
        self.q.put(("breakin", art))

    def abstimmen(self, hz):
        self.q.put(("abstimmen", int(hz)))

    def art_setzen(self, art, fil=None):
        """Betriebsart (CW, USB, LSB, AM) und/oder Filter (1, 2, 3) am Funkgerät einstellen – nicht, solange gesendet
        wird. art None: die Betriebsart bleibt (nur das Filter wechseln)."""
        self.q.put(("art", art, fil))

    def panorama(self, an):
        """Band-Spektrum (Scope-Daten des Funkgeräts) ein- oder ausschalten."""
        self.q.put(("panorama", bool(an)))

    def panorama_spanne(self, hz):
        """Breite des Band-Spektrums: ± hz um die Frequenz, 0 = feste Kanten des Funkgeräts."""
        self.q.put(("pan_spanne", int(hz or 0)))

    def panorama_ref(self, db=None):
        """REF-Pegel des Scopes am Funkgerät setzen (dB) oder lesen (None). Das Ergebnis kommt über ref_stand."""
        self.q.put(("pan_ref", None if db is None else float(db)))

    def _panorama_schalten(self):
        v = self.v
        if v is None:
            return
        if not self.pan_wunsch:
            if self.pan_an:
                self.pan_an = False
                try:
                    v.scope_ausgabe(False)
                except Exception:
                    pass
            self.panorama_stand.emit(False, "")
            return
        if not hasattr(v, "scope_ausgabe"):
            self.panorama_stand.emit(False, "Das Band-Spektrum gibt es nur mit der direkten Verbindung zum Funkgerät "
                                            "(Einstellungen → Funkgerät → Verbindung: CI-V über den COM-Port).")
            return
        if int(getattr(v, "baud", 0)) != 115200:
            self.panorama_stand.emit(False, "Das Funkgerät gibt das Spektrum nur bei 115200 Baud aus. Am IC-7300: "
                                            "MENU → SET → Connectors → CI-V → „CI-V USB Baud Rate“ auf 115200, "
                                            "dann hier in den Einstellungen dieselbe Baudrate wählen.")
            return
        ok = v.scope_ausgabe(True)
        if ok:
            self.pan_an = True
            self.panorama_stand.emit(True, "")
            self._ref_lesen()
        else:
            self.pan_an = False
            self.panorama_stand.emit(False, "Das Funkgerät gibt das Spektrum nicht aus. Am IC-7300: MENU → SET → "
                                            "Connectors → CI-V → „CI-V USB Port“ auf „Unlink from [REMOTE]“ stellen "
                                            "(und „CI-V USB Baud Rate“ auf 115200).")

    def _ref_lesen(self):
        v = self.v
        if v is None or not hasattr(v, "scope_ref"):
            return
        try:
            r = v.scope_ref()
        except CatFehler:
            r = None
        if r is not None:
            self.ref_stand.emit(float(r))

    def band(self, hz):
        """Bandknopf: Frequenz setzen und auf CW schalten."""
        self.q.put(("band", int(hz)))

    @property
    def bereit(self):
        return self.v is not None

    # ----- Thread -----
    def _verbindung_bauen(self):
        e = self.einst
        if self.fabrik:
            return self.fabrik(e)
        adr, modell = MODELLE.get(e.get("Funkgeraet", ""), (0x94, 3073))
        modell = modell_von(e.get("Funkgeraet", "")) or modell
        try:
            adr = int(str(e.get("CivAdresse", "") or "%02X" % adr), 16)
        except ValueError:
            pass
        if e.get("Verbindung") == "taste":
            return TastPort(e.get("ComPort", ""), int(float(e.get("TastFrequenzKhz", 28025) or 28025) * 1000))
        if e.get("Verbindung") == "civ" and not ist_yaesu(e.get("Funkgeraet", "")):
            return CivPort(e.get("ComPort", ""), e.get("Baud", 115200), adr)
        return Rigctld(e.get("RigctldAdresse", "localhost:4532"), e.get("ComPort", ""), e.get("Baud", 115200), modell,
                       geraet=e.get("FlrigAdresse", "localhost:12345") if modell == FLRIG_MODELL else None)

    def _schleife(self):
        naechster_versuch = 0.0
        letzte_meldung = ""
        t_frq = t_s = 0.0
        while self.laeuft:
            jetzt = time.perf_counter()
            if self.v is None:
                if jetzt >= naechster_versuch:
                    v = self._verbindung_bauen()
                    try:
                        v.oeffnen()
                        self.v = v
                        self._nach_verbinden()
                        letzte_meldung = ""
                    except Exception as ex:
                        try:
                            v.schliessen()
                        except Exception:
                            pass
                        t = str(ex)
                        if t != letzte_meldung:
                            self.log("Funkgerät: %s" % t)
                            letzte_meldung = t
                        self.verbunden.emit(False, "Funkgerät: %s" % t)
                        naechster_versuch = jetzt + 5.0
                if self.nachlauf:
                    self.nachlauf = None
                    self.sendet.emit(False)
                self._auftraege(ohne_geraet=True)
                time.sleep(0.05)
                continue
            try:
                self._auftraege()
                if self.job:
                    self._job_schritt()
                elif self.nachlauf:
                    self._nachlauf_schritt()
                jetzt = time.perf_counter()
                if self.pan_an:                             # Scope-Daten laufend abholen, die neueste Zeile zeigen
                    zeilen = self.v.scope_lesen()
                    if zeilen and jetzt >= self.t_pan:
                        self.t_pan = jetzt + 0.05
                        self.spektrum.emit(zeilen[-1])
                eilig = self._tipp_eilig()
                if jetzt >= t_frq and not eilig:
                    # Frequenz 3-mal je Sekunde (beim Drehen am VFO hält der Decoder an – das muss schnell
                    # bemerkt werden), Betriebsart einmal je Sekunde, CW-Pitch alle 5 s; beim Senden wie bisher 1/s
                    t_frq = jetzt + (1.0 if self.job else FRQ_TAKT)
                    self.zaehler_frq = getattr(self, "zaehler_frq", 0) + 1
                    je_s = 1 if self.job else max(1, int(round(1.0 / FRQ_TAKT)))
                    if self.zaehler_frq % (5 * je_s) == 0 and not self.job:
                        p = self.v.cw_pitch()
                        if p and p != getattr(self, "pitch_gelesen", None):
                            self.pitch_gelesen = p
                            self.pitch_sig.emit(int(p))
                    hz = self.v.frequenz()
                    if self.zaehler_frq % je_s == 0:
                        art, fil = self.v.art_filter()
                        if fil and fil != getattr(self, "fil", None):
                            self.fil = fil
                            self.filter_sig.emit(int(fil))
                    else:
                        art = self.art
                    if hz is None:
                        raise CatFehler("keine Antwort mehr vom Funkgerät")
                    if hz != self.hz or (art and art != self.art):
                        self.hz, self.art = hz, art or self.art
                        self.frequenz.emit(int(hz), self.art or "")
                if jetzt >= t_s and not eilig:
                    t_s = jetzt + (0.3 if self.job else 0.25)
                    if self.job or self.nachlauf:          # Funkgerät sendet (auch der Rest aus dem Keyer-Puffer)
                        self.messwerte.emit(self.v.sende_werte())
                    else:
                        db = self.v.smeter()
                        if db is not None:
                            self.messwerte.emit({"s": db})
            except Exception as ex:
                self.log("Funkgerät: Verbindung verloren (%s)" % ex)
                if _haengt(ex):
                    self.meldung.emit(HAENGT % self.einst.get("ComPort", "der COM-Port"))
                self._job_ende("Verbindung zum Funkgerät verloren")
                try:
                    self.v.schliessen()
                except Exception:
                    pass
                self.v = None
                self.hz = None
                self.pan_an = False
                self.verbunden.emit(False, "Funkgerät: Verbindung verloren – neuer Versuch …")
                naechster_versuch = time.perf_counter() + 3.0
                continue
            time.sleep(0.004 if self._tipp_eilig() else 0.02)
        # Ende: nichts mehr senden, Port freigeben
        if self.v is not None:
            try:
                if self.job:
                    self._abbrechen()
            except Exception:
                pass
            if self.pan_an:                                 # Datenstrom am Funkgerät wieder abstellen
                self.pan_an = False
                try:
                    self.v.scope_ausgabe(False)
                except Exception:
                    pass
            try:
                self.v.schliessen()
            except Exception:
                pass
            self.v = None
        self.verbunden.emit(False, "Funkgerät getrennt")

    def _nach_verbinden(self):
        v = self.v
        hz, (art, fil) = v.frequenz(), v.art_filter()
        if art and not art.startswith("CW"):
            # beim Start der CW-Konsole steht das Funkgerät auf CW (CW-R bleibt CW-R, das Filter bleibt)
            vorher = art
            if v.cw_einstellen():
                art, fil = v.art_filter()
                self.log("Funkgerät von %s auf %s gestellt" % (vorher, art))
                self.meldung.emit("Funkgerät stand auf %s – beim Start auf %s gestellt." % (vorher, art))
        self.hz, self.art = hz, art or ""
        self.fil = fil
        self.filter_sig.emit(int(fil or 0))
        v.keyer(self.wpm)
        if self.einst.get("Tastung", "civ") == "civ":
            v.breakin(self.bk)
        bk = v.breakin_lesen() or self.bk
        self.breakin_sig.emit(bk)
        self.pitch_gelesen = v.cw_pitch()
        if self.pitch_gelesen:
            self.pitch_sig.emit(int(self.pitch_gelesen))
        self.verbunden.emit(True, "%s · %s" % (self.einst.get("Funkgeraet", "Funkgerät"), v.name))
        if hz:
            self.frequenz.emit(int(hz), self.art)
        self.log("Funkgerät verbunden: %s, %.3f kHz %s" % (v.name, (hz or 0) / 1000.0, self.art))
        if self.art and not self.art.startswith("CW"):
            self.meldung.emit("Funkgerät steht auf %s – zum Senden bitte CW einstellen." % self.art)
        if self.pan_wunsch:
            self._panorama_schalten()

    def _auftraege(self, ohne_geraet=False):
        while True:
            try:
                a = self.q.get_nowait()
            except queue.Empty:
                return
            name = a[0]
            if name == "panorama":
                self.pan_wunsch = a[1]
                if ohne_geraet:
                    if not a[1]:
                        self.panorama_stand.emit(False, "")
                    else:
                        self.panorama_stand.emit(False, "Kein Funkgerät verbunden – das Band-Spektrum kommt vom Funkgerät.")
                else:
                    self._panorama_schalten()
            elif name == "pan_spanne":
                if ohne_geraet or not hasattr(self.v, "scope_spanne"):
                    self.meldung.emit("Die Breite des Band-Spektrums lässt sich nur mit verbundenem Funkgerät ändern.")
                else:
                    try:
                        ok = self.v.scope_spanne(a[1])
                    except CatFehler:
                        ok = False
                    if ok:
                        self.log("Band-Spektrum: %s" % ("feste Kanten (FIX)" if not a[1] else "± %g kHz" % (a[1] / 1000.0)))
                    else:
                        self.meldung.emit("Das Funkgerät hat die Breite des Band-Spektrums nicht angenommen.")
            elif name == "pan_ref":
                if ohne_geraet or not hasattr(self.v, "scope_ref"):
                    if a[1] is not None:
                        self.meldung.emit("Den REF-Pegel gibt es nur mit der direkten Verbindung zum Funkgerät (CI-V).")
                elif a[1] is None:
                    self._ref_lesen()
                else:
                    try:
                        r = self.v.scope_ref(a[1])
                    except CatFehler:
                        r = None
                    if r is None:
                        self.meldung.emit("Das Funkgerät hat den REF-Pegel nicht angenommen.")
                        self._ref_lesen()
                    else:
                        self.ref_stand.emit(float(r))
            elif name == "stop":
                self.warteschlange = []
                self.tipp_vor = ""
                if self.job:
                    self._abbrechen()
                self.stop_ev.clear()
            elif name == "tippen":
                if ohne_geraet:
                    self.fertig.emit(a[1], "kein Funkgerät verbunden")
                    continue
                self.stop_ev.clear()
                self._tippen(a[1])
            elif name == "tipp_zurueck":
                if not ohne_geraet:
                    self._tipp_kuerzen(a[1])
            elif name == "senden":
                if ohne_geraet:
                    self.fertig.emit(a[1], "kein Funkgerät verbunden")
                    continue
                self.stop_ev.clear()
                self.warteschlange.append(a[1])
                if not self.job:
                    self._job_beginnen()
            elif name == "keyer":
                self.wpm = a[1]
                if not ohne_geraet and not self.job:
                    self.v.keyer(self.wpm)
            elif name == "breakin":
                self.bk = a[1]
                if not ohne_geraet:
                    self.v.breakin(self.bk)
                    self.breakin_sig.emit(self.bk)
            elif name == "art":
                if ohne_geraet:
                    self.meldung.emit("Betriebsart und Filter gehen nur mit verbundenem Funkgerät.")
                    continue
                if self.job or self.nachlauf or self.warteschlange:
                    self.meldung.emit("Betriebsart und Filter lassen sich nicht wechseln, solange gesendet wird.")
                    continue
                art_alt, fil_alt = self.v.art_filter()
                ok = self.v.art_setzen(a[1] or art_alt or "CW", a[2])
                art, fil = self.v.art_filter()
                self.art = art or self.art
                self.filter_sig.emit(int(fil or 0))
                self.frequenz.emit(int(self.hz or 0), self.art or "")
                if not ok or (a[1] and art and art != a[1]) or (a[2] and fil and fil != a[2]):
                    self.meldung.emit("Das Funkgerät hat %s nicht angenommen." % (
                        a[1] if a[1] and art != a[1] else "FIL%d" % a[2] if a[2] else "die Einstellung"))
                elif a[1] and a[1] != art_alt:
                    self.meldung.emit("Funkgerät auf %s gestellt%s." % (
                        art, "" if art.startswith("CW") else " – gesendet wird nur in CW"))
            elif name == "abstimmen":
                if ohne_geraet or self.job:
                    self.meldung.emit("Abstimmen geht nur ohne laufende Aussendung und mit Funkgerät.")
                    continue
                if self.v.frequenz_setzen(a[1]):
                    self.hz = a[1]
                    self.frequenz.emit(int(a[1]), self.art)
                else:
                    self.meldung.emit("Funkgerät hat die Frequenz nicht angenommen.")
            elif name == "band":
                if ohne_geraet:
                    self.meldung.emit("Bandwechsel geht nur mit verbundenem Funkgerät.")
                    continue
                if self.job or self.nachlauf or self.warteschlange:
                    self.meldung.emit("Bandwechsel geht nicht, solange gesendet wird.")
                    continue
                if not self.v.frequenz_setzen(a[1]):
                    self.meldung.emit("Funkgerät hat die Frequenz %.3f MHz nicht angenommen." % (a[1] / 1e6))
                    continue
                cw = self.v.cw_einstellen()
                hz, art = self.v.frequenz() or a[1], self.v.betriebsart()
                self.hz, self.art = hz, art or self.art
                self.frequenz.emit(int(hz), self.art or "")
                if not cw:
                    self.meldung.emit("Funkgerät hat nicht auf CW umgeschaltet.")

    # ----- Aussendung -----
    def _job_beginnen(self):
        self.nachlauf = None
        text = self.warteschlange.pop(0)
        tastung = self.einst.get("Tastung", "civ")
        tipp = isinstance(text, _Tipp) and tastung == "civ"
        eigenes_tempo = getattr(text, "wpm", None)
        text = str(text)
        if not tipp:
            self.tipp_vor = ""
        civ, fehlt = civ_text(text)
        if fehlt and tastung == "civ":
            self.meldung.emit("Nicht sendbar und weggelassen: %s" % " ".join(sorted(set(fehlt))))
        if not civ:
            if not tipp:
                self.fertig.emit(text, "nichts Sendbares im Text")
            if self.warteschlange:
                self._job_beginnen()
            return
        if tastung == "civ" and getattr(self.v, "art", "") == "taste":
            self.fertig.emit(text, "Bei „Nur Tastung“ bitte DTR oder RTS wählen (Einstellungen → Tastung)")
            self.warteschlange = []
            return
        if tastung in ("dtr", "rts") and getattr(self.v, "art", "") not in ("civ", "taste"):
            self.fertig.emit(text, "DTR/RTS-Tastung braucht „CI-V direkt“ (Einstellungen → Funkgerät)")
            self.warteschlange = []
            return
        wpm = int(eigenes_tempo or self.wpm)
        if tastung == "civ":
            self.v.keyer(wpm)
        self.tempo_zurueck = bool(eigenes_tempo) and tastung == "civ"     # am Ende wieder das eingestellte Tempo
        # Folgt die Aussendung dicht auf die vorige, bleibt dazwischen ein Wortabstand (bei Getipptem mitten im Wort
        # ein Zeichenabstand) – sonst liefen das letzte und das erste Zeichen ineinander.
        frueh = 0.0
        if tastung == "civ" and self.letztes_ende is not None:
            n = 3 if tipp and not (text[:1].isspace() or self.letzter_schluss_leer) else 7
            frueh = self.letztes_ende + n * 1.2 / wpm
        if tipp:
            self.job = {"text": text, "tastung": tastung, "wpm": wpm, "t0": None, "k": 0, "tipp": True,
                        "stuecke": [], "bis": 0, "ende": {}, "gesamt": 0.0, "start_ab": frueh,
                        "naechstes": 0.0, "ng_bis": None, "letzte_anzeige": 0.0}
            self._tipp_teilen()
            self.sendet.emit(True)
            self.tipp_begonnen.emit(text)
            return
        zeiten = cwk_morse.zeichen_zeiten(text, wpm)
        ende_zeit = {i: t for i, t in zeiten}
        self.job = {"text": text, "tastung": tastung, "wpm": wpm, "t0": None, "k": 0,
                    "stuecke": stuecke(text) if tastung == "civ" else [(0, len(text), civ)],
                    "ende": ende_zeit, "gesamt": max(ende_zeit.values()) if ende_zeit else 0.0,
                    "naechstes": frueh, "ng_bis": None, "letzte_anzeige": 0.0}
        self.sendet.emit(True)
        self.begonnen.emit(text)
        if tastung in ("dtr", "rts"):
            self.job["t0"] = time.perf_counter() + 0.02
            self.taster = threading.Thread(target=self._tasten, args=(text, wpm, tastung, self.job["t0"]),
                                           daemon=True, name="CW-Tastung")
            self.taster.start()
            self.job["k"] = 1

    # ----- beim Tippen mitsenden -----
    def _tippen(self, neu):
        j = self.job
        if j and j.get("tipp"):
            j["text"] += neu
            _, fehlt = civ_text(neu)
            if fehlt:
                self.meldung.emit("Nicht sendbar und weggelassen: %s" % " ".join(sorted(set(fehlt))))
            self._tipp_teilen()
            self.tipp_stand.emit(j["text"])
        elif j or self.warteschlange:
            # es läuft noch etwas anderes: das Getippte wartet dahinter und wächst dort weiter
            if self.warteschlange and isinstance(self.warteschlange[-1], _Tipp):
                self.warteschlange[-1] = _Tipp(self.warteschlange[-1] + neu)
            else:
                self.warteschlange.append(_Tipp(neu))
        elif not neu.strip():
            self.tipp_vor = " "
        else:
            self.warteschlange.append(_Tipp(self.tipp_vor + neu))
            self.tipp_vor = ""
            self._job_beginnen()

    def _tipp_kuerzen(self, n):
        j = self.job
        if j and j.get("tipp"):
            k = min(int(n), len(j["text"]) - j["bis"])       # nur was noch nicht ans Funkgerät gegangen ist
            if k > 0:
                j["text"] = j["text"][:-k]
                self._tipp_teilen()
                self.tipp_stand.emit(j["text"])
        elif self.warteschlange and isinstance(self.warteschlange[-1], _Tipp):
            rest = self.warteschlange[-1][:max(0, len(self.warteschlange[-1]) - int(n))]
            if rest.strip():
                self.warteschlange[-1] = _Tipp(rest)
            else:
                self.warteschlange.pop()

    def _tipp_teilen(self):
        """Den Text, der noch nicht ans Funkgerät gegangen ist, neu in Stücke teilen (er ist gewachsen oder
        gekürzt). Was schon gegeben wird, bleibt unberührt."""
        j = self.job
        g = j["bis"]
        j["stuecke"] = j["stuecke"][:j["k"]] + [(von + g, bis + g, c) for von, bis, c in stuecke(j["text"][g:])]
        for i in [i for i in j["ende"] if i >= g]:
            del j["ende"][i]
        for i in range(g, len(j["text"])):
            j["ende"][i] = UNENDLICH                      # noch nicht gegeben: zählt in der Anzeige als wartend

    def _tipp_frueh(self):
        """Wann das nächste wartende Stück frühestens ans Funkgerät darf – None: es wartet keines."""
        j = self.job
        if not j or not j.get("tipp") or j["k"] >= len(j["stuecke"]):
            return None
        if j["t0"] is None:
            return max(j["start_ab"], j["naechstes"])
        von = j["stuecke"][j["k"]][0]
        # das Funkgerät gibt ein Stück am Stück; das nächste folgt, wenn es fertig ist – mit Zeichenabstand,
        # wenn mitten im Wort weitergeschrieben wurde, sonst mit Wortabstand
        abstand = (7 if von > j["bis"] else 3) * 1.2 / j["wpm"]
        return max(j["t0"] + j["gesamt"] + abstand, j["naechstes"])

    def _tipp_eilig(self):
        """Steht das nächste getippte Stück kurz bevor? Dann hat es Vorrang vor den Abfragen des Funkgeräts –
        sonst würden die Abstände zwischen den Zeichen ungleich."""
        frueh = self._tipp_frueh()
        return frueh is not None and frueh - time.perf_counter() < 0.2

    def _tipp_schritt(self):
        j = self.job
        jetzt = time.perf_counter()
        if self.stop_ev.is_set():
            return
        frueh = self._tipp_frueh()
        if frueh is not None and jetzt >= frueh:
            von, bis, civ = j["stuecke"][j["k"]]
            t_vor = time.perf_counter()
            ok = self.v.cw(civ)
            if ok:
                if j["t0"] is None:
                    j["t0"] = t_vor
                basis = t_vor - j["t0"]
                for i in range(j["bis"], von):               # Leerzeichen davor: fertig mit dem Wort davor
                    j["ende"][i] = j["gesamt"]
                for i, z in cwk_morse.zeichen_zeiten(j["text"][von:bis], j["wpm"]):
                    j["ende"][von + i] = basis + z
                j["gesamt"] = max([basis] + [j["ende"][i] for i in range(von, bis)])
                j["bis"] = bis
                j["k"] += 1
                j["ng_bis"] = None
            elif ok is False:
                if j["ng_bis"] is None:
                    j["ng_bis"] = jetzt + 3.0
                if jetzt > j["ng_bis"]:
                    self._abbrechen("Funkgerät nimmt den Text nicht an (CW-Betrieb und Break-in eingestellt?)")
                    return
                j["naechstes"] = jetzt + 0.1
            else:
                self._abbrechen("keine Antwort vom Funkgerät auf den Sendebefehl")
                return
        if j["t0"] is None:
            if not j["stuecke"]:
                self._job_ende("fertig")                     # alles wieder zurückgenommen, bevor etwas hinausging
            return
        verstrichen = jetzt - j["t0"]
        if jetzt - j["letzte_anzeige"] >= 0.05:
            j["letzte_anzeige"] = jetzt
            self._anzeigen(verstrichen)
        if j["k"] >= len(j["stuecke"]) and verstrichen >= j["gesamt"] + 0.05:
            self._job_ende("fertig")

    def _t_stueck_ende(self, k):
        j = self.job
        von, bis, _ = j["stuecke"][k]
        t = 0.0
        for i in range(von, bis):
            t = max(t, j["ende"].get(i, 0.0))
        return t

    def _job_schritt(self):
        j = self.job
        if j.get("tipp"):
            return self._tipp_schritt()
        jetzt = time.perf_counter()
        if self.stop_ev.is_set():
            return
        dit = 1.2 / j["wpm"]
        if j["tastung"] == "civ" and j["k"] < len(j["stuecke"]) and jetzt >= j["naechstes"]:
            ok = self.v.cw(j["stuecke"][j["k"]][2])
            if ok:
                if j["t0"] is None:
                    j["t0"] = time.perf_counter()
                # nächstes Stück, wenn dieses gegeben ist – plus Wortpause (7 Einheiten)
                j["naechstes"] = j["t0"] + self._t_stueck_ende(j["k"]) + 7 * dit
                j["k"] += 1
                j["ng_bis"] = None
            elif ok is False:
                # Funkgerät noch beschäftigt (NG): gleich noch einmal, höchstens 3 s lang
                if j["ng_bis"] is None:
                    j["ng_bis"] = jetzt + 3.0
                if jetzt > j["ng_bis"]:
                    self._abbrechen("Funkgerät nimmt den Text nicht an (CW-Betrieb und Break-in eingestellt?)")
                    return
                j["naechstes"] = jetzt + 0.1
            else:
                self._abbrechen("keine Antwort vom Funkgerät auf den Sendebefehl")
                return
        if j["t0"] is None:
            return
        verstrichen = jetzt - j["t0"]
        if jetzt - j["letzte_anzeige"] >= 0.05:
            j["letzte_anzeige"] = jetzt
            self._anzeigen(verstrichen)
        if j["k"] >= len(j["stuecke"]) and verstrichen >= j["gesamt"] + 0.05:
            self._job_ende("fertig")

    def _anzeigen(self, verstrichen):
        j = self.job
        text = j["text"]
        n = 0
        while n < len(text) and j["ende"].get(n, 0.0) <= verstrichen:
            n += 1
        # das gerade laufende Zeichen (bei Betriebszeichen der ganze <..>-Block)
        m = n
        if m < len(text):
            if text[m] == "<" and ">" in text[m:]:
                m = text.index(">", m) + 1
            else:
                m += 1
        wartend = text[m:]
        if self.warteschlange:
            wartend += "  ·  " + "  ·  ".join(self.warteschlange)
        rest = max(0.0, j["gesamt"] - verstrichen) + sum(cwk_morse.dauer_s(t, j["wpm"]) + 7 * 1.2 / j["wpm"]
                                                         for t in self.warteschlange)
        if j.get("tipp") and j["bis"] < len(text):
            rest += cwk_morse.dauer_s(text[j["bis"]:], j["wpm"])
        self.fortschritt.emit(text[:n], text[n:m], wartend, rest)

    def _job_ende(self, wie):
        j = self.job
        if not j:
            return
        self.job = None
        gegeben = wie == "fertig" and j.get("t0") is not None and j["tastung"] == "civ"
        self.letztes_ende = j["t0"] + j["gesamt"] if gegeben else None
        self.letzter_schluss_leer = j["text"][-1:].isspace()
        if j.get("t0") is not None and wie == "fertig":
            self.fortschritt.emit(j["text"], "", "", 0.0)
        self.fertig.emit(j["text"], wie)
        if self.warteschlange and wie == "fertig" and self.v is not None:
            self._job_beginnen()
        else:
            self.warteschlange = []
            if wie != "fertig":
                self._tempo_zuruecksetzen()
            # Das Funkgerät gibt die letzten Zeichen oft noch, wenn die errechnete Zeit um ist (Keyer-Puffer,
            # Break-in-Nachlauf). Erst „Empfang“ melden, wenn es selbst nicht mehr sendet – sonst liest der
            # Decoder das Ende des eigenen Textes („… DN9REH K“ → „I“, „K“).
            jetzt = time.perf_counter()
            # Empfang erst, wenn es länger auf Empfang ist als eine Wortpause (7 Einheiten) – bei Semi-Break-in
            # fällt das Funkgerät in jeder Wortpause kurz auf Empfang, obwohl noch Text im Puffer ist.
            ruhe = max(0.4, 8 * 1.2 / max(5, self.wpm or 20))
            self.nachlauf = {"start": jetzt, "bis": jetzt + 4.0, "naechste": jetzt, "rx_seit": None, "ruhe": ruhe}

    def _nachlauf_schritt(self):
        n = self.nachlauf
        jetzt = time.perf_counter()
        if jetzt < n["naechste"]:
            return
        n["naechste"] = jetzt + 0.1
        try:
            tx = self.v.sendet() if self.v is not None else None
        except Exception:
            tx = None
        if tx is None:
            fertig = jetzt - n["start"] >= 1.2          # Funkgerät meldet den Sendezustand nicht: Zeit lassen
        else:
            if tx:
                n["rx_seit"] = None
            elif n["rx_seit"] is None:
                n["rx_seit"] = jetzt
            fertig = n["rx_seit"] is not None and jetzt - n["rx_seit"] >= n["ruhe"]   # am Stück auf Empfang
        if fertig or jetzt >= n["bis"]:
            self.nachlauf = None
            self._tempo_zuruecksetzen()
            self.sendet.emit(False)

    def _tempo_zuruecksetzen(self):
        """Nach einer Aussendung mit eigenem Tempo: am Funkgerät wieder das eingestellte (auch für das Paddle)."""
        if getattr(self, "tempo_zurueck", False) and self.v is not None and not self.job:
            self.tempo_zurueck = False
            try:
                self.v.keyer(self.wpm)
            except Exception:
                pass

    def _abbrechen(self, grund="abgebrochen"):
        j = self.job
        if not j:
            return
        self.stop_ev.set()
        try:
            if j["tastung"] == "civ":
                self.v.cw_stop()
            else:
                self.v.linie(j["tastung"], False)
        except Exception:
            pass
        if self.taster is not None:
            self.taster.join(timeout=1.0)
            self.taster = None
        self.warteschlange = []
        self._job_ende(grund)

    def _tasten(self, text, wpm, linie, t0):
        """Tastung über DTR/RTS mit genauem Takt (Windows: Zeitgeber auf 1 ms)."""
        winmm = None
        if os.name == "nt":
            try:
                import ctypes
                winmm = ctypes.WinDLL("winmm")
                winmm.timeBeginPeriod(1)
            except Exception:
                winmm = None
        try:
            dit = 1.2 / wpm
            t = t0
            self._warten_bis(t)
            for an, einheiten in cwk_morse.tastung(text):
                if self.stop_ev.is_set():
                    break
                self.v.linie(linie, an)
                t += einheiten * dit
                if not self._warten_bis(t):
                    break
        finally:
            try:
                self.v.linie(linie, False)
            except Exception:
                pass
            if winmm is not None:
                try:
                    winmm.timeEndPeriod(1)
                except Exception:
                    pass

    def _warten_bis(self, t):
        while True:
            if self.stop_ev.is_set():
                return False
            rest = t - time.perf_counter()
            if rest <= 0:
                return True
            if rest > 0.004:
                time.sleep(min(rest - 0.002, 0.02))
