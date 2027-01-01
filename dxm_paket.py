# -*- coding: utf-8 -*-
"""Packet Radio (AX.25) und APRS: Pakete empfangen, lesen und senden.

Packet Radio schickt Text in kurzen Paketen mit Prüfsumme: Ein Paket kommt ganz und fehlerfrei an oder gar nicht.
APRS nutzt solche Pakete für Standort, Status, Wetter und kurze Nachrichten.
– 1200 Baud (UKW, FM): zwei Töne, 1200 und 2200 Hz. In Europa auf 144,800 MHz und 432,500 MHz.
– 300 Baud (Kurzwelle, SSB): zwei Töne im Abstand von 200 Hz um die eingestellte Mitte (üblich 1700 Hz).

Empfang: Der Ton wird auf die beiden Tonhöhen verglichen. Bei FM kommen die Töne je nach Funkgerät ungleich laut an
(Höhenanhebung oder -absenkung). Deshalb entscheiden mehrere Vergleicher nebeneinander, jeder mit anderem Gewicht
des hohen Tons; ein Paket gilt, sobald einer von ihnen es mit richtiger Prüfsumme liest. Ein einzelner Fehler
(ein falsch erkannter Ton) wird über die Prüfsumme gefunden und berichtigt, wenn das Paket danach wie ein echtes
aussieht.
"""
import bisect
import math
import time

import numpy as np

RATE_RX = 12000
RATE_TX = 48000
ARTEN = ("1200", "300")
VORGABE = "1200"
MITTE = 1700                    # Mitte der beiden Töne (Hz)
ZIEL = "APZDXE"                 # Kennung des sendenden Programms (APZ…: Versuchsbetrieb)
PFAD = {"1200": ("WIDE1-1", "WIDE2-1"), "300": ()}
GEWICHTE = (0.4, 0.63, 1.0, 1.6, 2.5)       # Gewicht des hohen Tons in den Vergleichern
EIGENER_ORT = None              # (Breite, Länge) der eigenen Station – für Entfernung und Richtung


def art_pruefen(art):
    return art if art in ARTEN else VORGABE


def toene(art, f=MITTE):
    """(tiefer Ton = 1, hoher Ton = 0, Baud)"""
    if art_pruefen(art) == "300":
        return float(f) - 100.0, float(f) + 100.0, 300
    return 1200.0, 2200.0, 1200


# --------------------------------------------------------------------------- AX.25
def _tabelle():
    t = []
    for i in range(256):
        c = i
        for _ in range(8):
            c = (c >> 1) ^ 0x8408 if c & 1 else c >> 1
        t.append(c)
    return t


_CRC = _tabelle()


def crc(daten):
    """Prüfsumme nach X.25 (CRC-16-CCITT, gespiegelt)."""
    c = 0xFFFF
    for b in daten:
        c = (c >> 8) ^ _CRC[(c ^ b) & 0xFF]
    return c ^ 0xFFFF


def _adresse(ruf, letzte=False, h=False):
    name, _, ssid = ruf.upper().partition("-")
    name = (name + "      ")[:6]
    nr = int(ssid) if ssid.isdigit() else 0
    return bytes(ord(c) << 1 for c in name) + bytes([0x60 | ((nr & 15) << 1) | (0x80 if h else 0) | (1 if letzte else 0)])


def rahmen(quelle, ziel, pfad, info):
    """Ein UI-Paket (ohne Prüfsumme). info: Bytes oder Text."""
    if isinstance(info, str):
        info = info.encode("utf-8")
    pfad = [p for p in pfad if p][:8]
    a = _adresse(ziel) + _adresse(quelle, letzte=not pfad)
    for i, p in enumerate(pfad):
        a += _adresse(p.rstrip("*"), letzte=i == len(pfad) - 1, h=p.endswith("*"))
    return a + b"\x03\xf0" + info


def rahmen_lesen(daten):
    """Paket (ohne Prüfsumme) zerlegen: {"quelle", "ziel", "pfad": [Rufzeichen, mit * wenn weitergereicht], "info"}
    oder None, wenn es kein gültiges AX.25-Paket ist."""
    adr, i = [], 0
    while True:
        if i + 7 > len(daten) or len(adr) >= 10:
            return None
        f = daten[i:i + 7]
        name = "".join(chr(b >> 1) for b in f[:6]).rstrip()
        if not name or any(b & 1 for b in f[:6]) or not all(c.isalnum() and c == c.upper() for c in name):
            return None
        nr = (f[6] >> 1) & 15
        adr.append((name + ("-%d" % nr if nr else ""), bool(f[6] & 0x80)))
        i += 7
        if f[6] & 1:
            break
    if len(adr) < 2 or i >= len(daten):
        return None
    ctl = daten[i]
    pid = daten[i + 1] if (ctl & 0x03) != 0x01 and (ctl & 0xEF) == 0x03 and i + 1 < len(daten) else None
    return {"ziel": adr[0][0], "quelle": adr[1][0], "pfad": [r + ("*" if h else "") for r, h in adr[2:]],
            "ctl": ctl, "pid": pid, "info": bytes(daten[i + 2:]) if pid is not None else bytes(daten[i + 1:])}


def zeile(d):
    """Paket in der üblichen Schreibweise: QUELLE>ZIEL,PFAD:Inhalt"""
    return "%s>%s%s:%s" % (d["quelle"], d["ziel"], "".join("," + p for p in d["pfad"]), _text(d["info"]))


def _text(info):
    try:
        t = info.decode("utf-8")
    except UnicodeDecodeError:
        t = info.decode("latin-1")
    return "".join(c if c >= " " else "·" for c in t.rstrip("\r\n"))


def zeile_lesen(text):
    """QUELLE>ZIEL,PFAD:Inhalt → (quelle, ziel, [pfad], Inhalt)"""
    kopf, trenner, info = text.partition(":")
    quelle, pfeil, rest = kopf.partition(">")
    if not trenner or not pfeil or not quelle or not rest:
        raise ValueError("kein Paket: " + text[:40])
    teile = [t.strip() for t in rest.split(",")]
    return quelle.strip().upper(), teile[0].upper(), [t.upper() for t in teile[1:]], info


def _bits(daten):
    """Bitfolge eines Pakets auf der Leitung: niederwertiges Bit zuerst, nach fünf Einsen eine Null eingeschoben."""
    voll = bytes(daten) + crc(daten).to_bytes(2, "little")
    aus, einsen = [], 0
    for b in voll:
        for k in range(8):
            bit = (b >> k) & 1
            aus.append(bit)
            einsen = einsen + 1 if bit else 0
            if einsen == 5:
                aus.append(0)
                einsen = 0
    return aus


FLAGGE = [0, 1, 1, 1, 1, 1, 1, 0]


def welle_bits(bits, art, f=MITTE, rate=RATE_TX):
    """Bitfolge → Ton. NRZI: eine Null wechselt den Ton, eine Eins lässt ihn stehen. Die Phase läuft durch."""
    tief, hoch, baud = toene(art, f)
    n = int(round(len(bits) * rate / float(baud)))
    grenze = (np.arange(len(bits) + 1) * rate / float(baud)).round().astype(int)
    pegel, frq = 1, np.empty(n)
    for i, b in enumerate(bits):
        if not b:
            pegel ^= 1
        frq[grenze[i]:grenze[i + 1]] = tief if pegel else hoch
    phase = 2 * np.pi * np.cumsum(frq) / rate
    return np.sin(phase).astype(np.float32)


def welle(art, text, f=MITTE, vorlauf=0.35, nachlauf=0.05):
    """(Paket in üblicher Schreibweise, Ton float32 bei 48000 Hz). vorlauf: Sekunden Flaggen vor dem Paket – so
    lange braucht ein Funkgerät vom Tasten bis zur vollen Leistung und der Empfänger zum Öffnen."""
    quelle, ziel, pfad, info = zeile_lesen(text)
    r = rahmen(quelle, ziel, pfad, info)
    baud = toene(art, f)[2]
    bits = FLAGGE * max(2, int(vorlauf * baud / 8)) + _bits(r) + FLAGGE * max(2, int(nachlauf * baud / 8))
    w = welle_bits(bits, art, f)
    rampe = int(0.004 * RATE_TX)
    w[:rampe] *= np.linspace(0, 1, rampe)
    w[-rampe:] *= np.linspace(1, 0, rampe)
    return zeile(rahmen_lesen(r)), w


# --------------------------------------------------------------------------- ein falsches Bit berichtigen
_REST_GUT = 0xF0B8              # Rest der Prüfsumme über Paket samt Prüfsumme, wenn alles stimmt
_SYNDROM = {}                   # Rest eines einzelnen falschen Bits → Abstand zum Paketende
_SYNDROM2 = {}                  # Rest zweier falscher Bits nebeneinander → Abstand des hinteren zum Paketende


def _syndrome(nbits):
    """Jedes falsche Bit hinterlässt einen eigenen Rest – abhängig nur vom Abstand zum Paketende. Ein Fehler auf
    der Leitung (ein falsch erkannter Ton) gibt nach dem Entschlüsseln zwei falsche Bits nebeneinander, weil jedes
    Bit aus dem Vergleich zweier aufeinanderfolgender Töne entsteht."""
    if len(_SYNDROM) >= nbits:
        return
    wert, vorher = 0x8408, None                     # letztes Bit des Pakets
    for k in range(nbits):
        if k:
            wert = (wert >> 1) ^ 0x8408 if wert & 1 else wert >> 1
            _SYNDROM2.setdefault(wert ^ vorher, k - 1)
        _SYNDROM.setdefault(wert, k)
        vorher = wert


def _rest(daten):
    c = 0xFFFF
    for b in daten:
        c = (c >> 8) ^ _CRC[(c ^ b) & 0xFF]
    return c


def berichtigen(daten):
    """Paket samt Prüfsumme mit einem Fehler auf der Leitung (zwei falsche Bits nebeneinander) oder einem einzelnen
    falschen Bit → berichtigtes Paket (bytes) oder None."""
    _syndrome(8 * 340)
    s, n = _rest(daten) ^ _REST_GUT, 8 * len(daten)
    for tabelle, breite in ((_SYNDROM2, 2), (_SYNDROM, 1)):
        k = tabelle.get(s)
        if k is None or k + breite > n:
            continue
        neu = bytearray(daten)
        for j in range(breite):
            ort = n - 1 - k - j                     # Bit auf der Leitung, von vorn gezählt
            neu[ort // 8] ^= 1 << (ort % 8)
        if _rest(neu) == _REST_GUT:
            return bytes(neu)
    return None


def _glaubhaft(d):
    """Sieht ein berichtigtes Paket wie ein echtes aus? (Sonst entstünden aus Rauschen hin und wieder Pakete.)"""
    if d is None or d["ctl"] != 0x03 or d["pid"] != 0xF0 or not d["info"]:
        return False
    rufe = [d["quelle"], d["ziel"]] + [p.rstrip("*") for p in d["pfad"]]
    if not all(3 <= len(r.split("-")[0]) <= 6 for r in rufe):
        return False
    return all(32 <= b < 127 or b >= 0xA0 or b in (10, 13, 0x1C, 0x1D, 0x7F) for b in d["info"])


# --------------------------------------------------------------------------- Empfang
class _Vergleicher:
    """Ein Vergleicher: Takt aus den Tonwechseln, Bits, Flaggen, Pakete."""

    def __init__(self, T):
        self.T = T
        self.t = None                   # nächster Abtastzeitpunkt (Abtastwerte, durchgezählt)
        self.vorher = 0
        self.einsen = 0
        self.im_rahmen = False
        self.bits = []

    def lauf(self, zeichen, start, wechsel):
        """zeichen: 0/1 je Abtastwert ab start; wechsel: durchgezählte Orte der Tonwechsel (aufsteigend, auch
        kurz vor start). Zurück: Liste (Bytes samt Prüfsumme, Zeitpunkt)."""
        T, aus = self.T, []
        if self.t is None:
            self.t = start + T / 2.0
        ende = start + len(zeichen)
        t, vorher, einsen, im_rahmen, bits = self.t, self.vorher, self.einsen, self.im_rahmen, self.bits
        links = bisect.bisect_left
        while t < ende:
            i = int(t) - start
            if i < 0:
                i = 0
            pegel = zeichen[i]
            k = links(wechsel, t)
            if k and wechsel[k - 1] >= t - T:            # ein Tonwechsel im zurückliegenden Bit: Takt nachführen
                t += 0.25 * (wechsel[k - 1] - (t - T / 2.0))
            bit = 1 if pegel == vorher else 0
            vorher = pegel
            if bit:
                einsen += 1
                if einsen >= 7:
                    im_rahmen = False
                elif im_rahmen:
                    bits.append(1)
            else:
                if einsen == 6:                          # Flagge
                    if im_rahmen and len(bits) >= 7 + 8 * 17 and (len(bits) - 7) % 8 == 0:
                        aus.append((np.packbits(np.array(bits[:-7], dtype=np.uint8), bitorder="little").tobytes(), t))
                    im_rahmen, bits = True, []
                elif einsen != 5 and im_rahmen:          # nach fünf Einsen: eingeschobene Null, fällt weg
                    bits.append(0)
                    if len(bits) > 8 * 400:
                        im_rahmen = False
                einsen = 0
            t += T
        self.t, self.vorher, self.einsen, self.im_rahmen, self.bits = t, vorher, einsen, im_rahmen, bits
        return aus


class PaketEmpfang:
    """Empfänger für AX.25-Pakete. ton(int16 bei 12000 Hz) aufrufen, so oft etwas da ist; zurück kommt Text: je Paket
    eine Zeile. pakete: alle gelesenen Pakete als Verzeichnisse (neueste zuletzt)."""

    def __init__(self, art=VORGABE, f=MITTE, sperre=30, log=print):
        self.art = art_pruefen(art)
        self.f_soll = self.f = float(f)
        self.sperre = sperre            # ohne Wirkung: die Prüfsumme entscheidet
        self.nachziehen = False
        self.guete = 0.0
        self.log = log
        self.pakete = []
        self.berichtigt = 0
        self._einrichten()

    def _einrichten(self):
        tief, hoch, baud = toene(self.art, self.f_soll)
        self.T = RATE_RX / float(baud)
        n = int(round(self.T))
        k = np.arange(n)
        self._h_tief = np.exp(-2j * np.pi * tief * k / RATE_RX)[::-1]
        self._h_hoch = np.exp(-2j * np.pi * hoch * k / RATE_RX)[::-1]
        # Bandpass vor dem Vergleich: nur der Bereich der beiden Töne
        rand = 0.75 * baud
        m = np.arange(63) - 31
        unten, oben = max(100.0, tief - rand), hoch + rand
        self._bp = (2 * oben / RATE_RX * np.sinc(2 * oben / RATE_RX * m) - 2 * unten / RATE_RX * np.sinc(2 * unten / RATE_RX * m)) * np.hamming(63)
        self._rest = np.zeros(len(self._bp) - 1 + n - 1)
        self._ort = 0                   # durchgezählter Ort des nächsten Ausgangswerts
        self._v = [_Vergleicher(self.T) for _ in GEWICHTE]
        self._letzt = [0] * len(GEWICHTE)           # letztes Zeichen je Vergleicher (für Tonwechsel über Blockgrenzen)
        self._gesehen = {}              # Paket → Zeitpunkt (doppelte aus mehreren Vergleichern fallen weg)
        self._pegel = 0.0

    def frequenz(self, f):
        if self.art == "300" and abs(float(f) - self.f_soll) > 0.5:
            self.f_soll = self.f = float(f)
            self._einrichten()

    def schliessen(self):
        pass

    def ton(self, x):
        x = np.asarray(x, dtype=np.float64)
        if len(x) == 0:
            return ""
        z = np.concatenate([self._rest, x])
        self._rest = z[-len(self._rest):]
        y = np.convolve(z, self._bp, mode="valid")
        a = np.abs(np.convolve(y, self._h_tief, mode="valid"))
        b = np.abs(np.convolve(y, self._h_hoch, mode="valid"))
        start, self._ort = self._ort, self._ort + len(a)
        # Signalanzeige: Anteil der beiden Töne an allem, was im Band liegt
        ges = float(np.sqrt(np.mean(y ** 2))) * len(self._h_tief) / np.sqrt(2.0) + 1e-9
        self._pegel = 0.7 * self._pegel + 0.3 * float(np.mean(np.maximum(a, b))) / ges
        self.guete = float(min(100.0, max(0.0, (self._pegel - 0.45) * 250.0)))
        aus, funde = [], []
        for n, g in enumerate(GEWICHTE):
            zeichen = (a > g * b).astype(np.int8)
            vor = np.concatenate([[self._letzt[n]], zeichen])
            wechsel = (np.nonzero(vor[1:] != vor[:-1])[0] + start).tolist()
            self._letzt[n] = int(zeichen[-1])
            funde += self._v[n].lauf(zeichen.tolist(), start, wechsel)
        for daten, t in sorted(funde, key=lambda d: _rest(d[0]) != _REST_GUT):     # fehlerfrei gelesene zuerst
            self._paket(daten, t, aus)
        return "".join(aus)

    def _paket(self, daten, t, aus):
        gut = _rest(daten) == _REST_GUT
        d = None
        if gut:
            d = rahmen_lesen(daten[:-2])
        else:
            neu = berichtigen(daten)
            if neu is not None:
                d = rahmen_lesen(neu[:-2])
                if not _glaubhaft(d):
                    d = None
                else:
                    daten = neu
        if d is None:
            return
        for k in [k for k, zeit in self._gesehen.items() if t - zeit > 3 * RATE_RX]:
            del self._gesehen[k]
        if daten in self._gesehen:
            return
        self._gesehen[daten] = t
        if not gut:
            self.berichtigt += 1
        d["berichtigt"] = not gut
        self.pakete.append(d)
        del self.pakete[:-200]
        aus.append("%s  %s\n" % (time.strftime("%H:%M", time.gmtime()), anzeige(d)))


# --------------------------------------------------------------------------- Ort, Entfernung
def locator_ort(loc):
    """Mitte eines Locatorfelds (4 oder 6 Stellen) → (Breite, Länge) oder None."""
    loc = (loc or "").strip().upper()
    if len(loc) < 4 or not ("A" <= loc[0] <= "R" and "A" <= loc[1] <= "R" and loc[2:4].isdigit()):
        return None
    lon = (ord(loc[0]) - 65) * 20 - 180 + int(loc[2]) * 2
    lat = (ord(loc[1]) - 65) * 10 - 90 + int(loc[3])
    if len(loc) >= 6 and "A" <= loc[4] <= "X" and "A" <= loc[5] <= "X":
        return lat + (ord(loc[5]) - 65 + 0.5) / 24.0, lon + (ord(loc[4]) - 65 + 0.5) / 12.0
    return lat + 0.5, lon + 1.0


def ort_locator(lat, lon):
    lon, lat = lon + 180.0, lat + 90.0
    if not (0 <= lon < 360 and 0 <= lat < 180):
        return ""
    return (chr(65 + int(lon // 20)) + chr(65 + int(lat // 10)) + str(int(lon % 20 // 2)) + str(int(lat % 10))
            + chr(97 + int(lon % 2 * 12)) + chr(97 + int(lat % 1 * 24)))


def entfernung(a, b):
    """(Kilometer, Himmelsrichtung von a nach b)"""
    la1, lo1, la2, lo2 = (math.radians(v) for v in (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    km = 2 * 6371.0 * math.asin(min(1.0, math.sqrt(h)))
    w = math.degrees(math.atan2(math.sin(lo2 - lo1) * math.cos(la2),
                                math.cos(la1) * math.sin(la2) - math.sin(la1) * math.cos(la2) * math.cos(lo2 - lo1))) % 360
    return km, ("N", "NO", "O", "SO", "S", "SW", "W", "NW")[int((w + 22.5) // 45) % 8]


def _ort_text(lat, lon):
    t = ort_locator(lat, lon)
    if EIGENER_ORT:
        km, richtung = entfernung(EIGENER_ORT, (lat, lon))
        t += ", %d km %s" % (round(km), richtung) if km >= 1 else ", hier"
    return t


# --------------------------------------------------------------------------- APRS lesen
def _grad(text, breite):
    """„4958.12N“ bzw. „01040.33E“ → Grad; Leerzeichen (ungenaue Angabe) zählen als Null."""
    n = 2 if breite else 3
    z = text[:n + 5].replace(" ", "0")
    wert = int(z[:n]) + float(z[n:n + 5]) / 60.0
    return -wert if text[n + 5] in "SW" else wert


def _ort_lesen(t):
    """Standort am Anfang von t → (Breite, Länge, Zeichen, Rest) oder None. Kennt die Schreibweise mit Ziffern und
    die gepackte (Basis 91)."""
    try:
        if len(t) >= 19 and t[0].isdigit() and t[7] in "NS" and t[17] in "EW":
            return _grad(t[0:8], True), _grad(t[9:18], False), t[8] + t[18], t[19:]
        if len(t) >= 13 and (t[0] in "/\\" or t[0].isalpha() or t[0].isdigit()) and all(33 <= ord(c) <= 124 for c in t[1:9]):
            y = sum((ord(c) - 33) * 91 ** (3 - i) for i, c in enumerate(t[1:5]))
            x = sum((ord(c) - 33) * 91 ** (3 - i) for i, c in enumerate(t[5:9]))
            lat, lon = 90.0 - y / 380926.0, -180.0 + x / 190463.0
            if -90 <= lat <= 90 and -180 <= lon <= 180:
                return lat, lon, t[0] + t[9], t[13:]
    except (ValueError, IndexError):
        pass
    return None


def _zusatz(rest, zeichen):
    """Kurs/Geschwindigkeit, Höhe und Wetter aus dem Text hinter dem Standort → (Liste von Angaben, Kommentar)."""
    import re
    aus = []
    if zeichen[1:] == "_":                                  # Wetterstation
        m = re.match(r"(\d{3}|\.\.\.)/(\d{3}|\.\.\.)", rest)
        if m:
            rest = rest[7:]
            if m.group(2).isdigit():
                aus.append("Wind %d km/h%s" % (round(int(m.group(2)) * 1.609), " aus %s°" % m.group(1) if m.group(1).isdigit() else ""))
        m = re.search(r"t(-?\d{2,3})", rest)
        if m:
            aus.append("%.0f °C" % ((int(m.group(1)) - 32) / 1.8))
        m = re.search(r"h(\d\d)", rest)
        if m:
            aus.append("%d %% Feuchte" % (int(m.group(1)) or 100))
        m = re.search(r"b(\d{5})", rest)
        if m:
            aus.append("%.0f hPa" % (int(m.group(1)) / 10.0))
        return aus, ""
    m = re.match(r"(\d{3})/(\d{3})", rest)
    if m:
        rest = rest[7:]
        if int(m.group(2)):
            aus.append("%d km/h" % round(int(m.group(2)) * 1.852))
    m = re.search(r"/A=(-?\d{6})", rest)
    if m:
        aus.append("%d m hoch" % round(int(m.group(1)) * 0.3048))
        rest = rest.replace(m.group(0), "")
    return aus, rest.strip(" /")


def _mic_e(ziel, t):
    """Standort in der Kurzform der Handfunkgeräte (Mic-E): Breite im Zielfeld, Länge im Inhalt."""
    z = ziel.split("-")[0]
    if len(z) != 6 or len(t) < 9:
        return None
    ziffern = ""
    for c in z:
        if c.isdigit():
            ziffern += c
        elif "A" <= c <= "J":
            ziffern += chr(ord(c) - 17)
        elif "P" <= c <= "Y":
            ziffern += chr(ord(c) - 32)
        elif c in "KLZ":
            ziffern += "0"
        else:
            return None
    lat = int(ziffern[:2]) + (int(ziffern[2:4]) + int(ziffern[4:6]) / 100.0) / 60.0
    if not "P" <= z[3] <= "Z":
        lat = -lat
    g = ord(t[1]) - 28 + (100 if "P" <= z[4] <= "Z" else 0)
    g = g - 80 if 180 <= g <= 189 else g - 190 if 190 <= g <= 199 else g
    m = ord(t[2]) - 28
    m = m - 60 if m >= 60 else m
    lon = g + (m + (ord(t[3]) - 28) / 100.0) / 60.0
    if "P" <= z[5] <= "Z":
        lon = -lon
    sp, dc = ord(t[4]) - 28, ord(t[5]) - 28
    tempo = sp * 10 + dc // 10
    tempo = tempo - 800 if tempo >= 800 else tempo
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    rest = t[9:]
    return lat, lon, t[8] + t[7], (["%d km/h" % round(tempo * 1.852)] if tempo else []), rest.lstrip(">]`'\" ").rstrip("_ ")


def aprs_text(d):
    """Der Inhalt eines Pakets in Worten. Unbekanntes bleibt, wie es gesendet wurde."""
    t = _text(d["info"])
    if not t:
        return ""
    art = t[0]
    try:
        if art in "!=" or art in "/@":
            rumpf = t[8:] if art in "/@" else t[1:]
            o = _ort_lesen(rumpf)
            if o:
                mehr, kommentar = _zusatz(o[3], o[2])
                was = "Wetter" if o[2][1:] == "_" else "Standort"
                return " · ".join(["%s %s" % (was, _ort_text(o[0], o[1]))] + mehr + ([kommentar] if kommentar else []))
        elif art in "`'":
            o = _mic_e(d["ziel"], t)
            if o:
                return " · ".join(["Standort %s" % _ort_text(o[0], o[1])] + o[3] + ([o[4]] if o[4] else []))
        elif art == ":" and len(t) >= 11 and t[10] == ":":
            an, text = t[1:10].strip(), t[11:]
            text, _, nr = text.partition("{")
            if text[:3] in ("ack", "rej") and not nr:
                return "%s an %s: Nachricht %s %s" % (d["quelle"], an, text[3:], "bestätigt" if text[:3] == "ack" else "abgelehnt")
            return "Nachricht an %s: %s" % (an, text) + (" (Nr. %s)" % nr if nr else "")
        elif art == ">":
            return "Status: " + (t[8:] if len(t) > 8 and t[1:7].isdigit() and t[7] == "z" else t[1:])
        elif art == ";" and len(t) >= 31:
            o = _ort_lesen(t[18:])
            if o:
                mehr, kommentar = _zusatz(o[3], o[2])
                return " · ".join(["Objekt „%s“%s %s" % (t[1:10].strip(), " (gelöscht)" if t[10] == "_" else "", _ort_text(o[0], o[1]))]
                                  + mehr + ([kommentar] if kommentar else []))
        elif art == ")":
            k = min((i for i in (t.find("!"), t.find("_")) if i > 0), default=-1)
            o = _ort_lesen(t[k + 1:]) if 3 < k <= 10 else None
            if o:
                return "Objekt „%s“ %s" % (t[1:k], _ort_text(o[0], o[1])) + ((" · " + o[3].strip()) if o[3].strip() else "")
        elif art == "T" and t[1:2] == "#":
            return "Messwerte: " + t[2:]
        elif art == "}":
            q, z, p, info = zeile_lesen(t[1:])
            return "weitergereicht von %s: %s" % (q, aprs_text({"quelle": q, "ziel": z, "pfad": p, "info": info.encode("utf-8")}))
    except (ValueError, IndexError):
        pass
    return t


def anzeige(d):
    """Eine Zeile fürs Fenster: wer, über wen, was."""
    ueber = [p.rstrip("*") for p in d["pfad"] if p.endswith("*")]
    return "%s%s: %s%s" % (d["quelle"], " (über %s)" % ueber[-1] if ueber else "", aprs_text(d),
                           " [ein Fehler berichtigt]" if d.get("berichtigt") else "")


# --------------------------------------------------------------------------- APRS senden
_nummer = [0]


def ort_feld(lat, lon, zeichen="/-"):
    """Standort in der Schreibweise mit Ziffern, z. B. „4958.12N/01040.33E-“ (Zeichen /- = Haus)."""
    def teil(wert, stellen, plus, minus):
        w = abs(wert)
        return "%0*d%05.2f%s" % (stellen, int(w), (w - int(w)) * 60.0, plus if wert >= 0 else minus)
    return teil(lat, 2, "N", "S") + zeichen[0] + teil(lon, 3, "E", "W") + zeichen[1]


def eingabe(ruf, text, an="", locator="", art=VORGABE):
    """Aus der Eingabe im Schreibfenster wird ein Paket (übliche Schreibweise):
    „!“ am Anfang       → Standort aus dem eigenen Locator, der Rest ist der Kommentar
    Rufzeichen in „an“  → Nachricht an diese Station
    sonst               → Status (für alle)"""
    text = " ".join(text.split())
    kopf = "%s>%s%s:" % (ruf.upper(), ZIEL, "".join("," + p for p in PFAD[art_pruefen(art)]))
    if text.startswith("!"):
        ort = locator_ort(locator)
        if not ort:
            raise ValueError("Für den Standort fehlt der eigene Locator (Einstellungen → Allgemein).")
        return kopf + "!" + ort_feld(ort[0], ort[1]) + (text[1:].strip() or "DX Expedition")[:43]
    if an:
        _nummer[0] = _nummer[0] % 99 + 1
        return kopf + ":%-9s:%s{%d" % (an.upper()[:9], text[:67], _nummer[0])
    return kopf + ">" + text[:62]
