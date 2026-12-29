# -*- coding: utf-8 -*-
"""JS8: Nachrichten in Rahmen packen und Rahmen wieder lesen – so wie JS8Call (varicode.cpp, jsc.cpp, decodedtext.cpp).

Ein JS8-Rahmen trägt 72 Bit (12 Zeichen) und drei Bit „Rahmenart“ (erster / letzter Rahmen einer Nachricht, Datenrahmen).
Es gibt Rahmen für Heartbeat und CQ, für Rufzeichen mit Zusatz, für gerichtete Kommandos (SNR?, GRID?, MSG …) und für
freien Text. Freier Text wird mit einer Zeichentabelle oder mit dem JS8-Wörterbuch (262 144 Einträge, Datei
decoder/js8_woerter.dat) verdichtet. Eine Nachricht belegt so viele Rahmen wie nötig, je Periode einer.

Der Decoder selbst (Ton → Rahmen) ist decoder/dxm_js8.exe.
"""
import lzma
import threading
import os
import re
import struct

HIER = os.path.dirname(os.path.abspath(__file__))

ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ+-./?"
ALPHABET72 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz-+/?."
ALPHANUMERIC = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ /@"

# Rahmenart (drei Bit neben den 72 Bit)
ERSTER, LETZTER, DATEN = 1, 2, 4
# Art des Rahmeninhalts
HEARTBEAT, ZUSAMMEN, ZUSAMMEN_GERICHTET, GERICHTET, TEXT, UNBEKANNT = 0, 1, 2, 3, 4, 255

# Geschwindigkeiten: Buchstabe des Decoders, Periode (s), Tonbeginn (s), Abtastwerte je Symbol, Name, Nummer in JS8Call
TEMPO = {
    15.0: {"m": "A", "start": 0.5, "nsps": 1920, "name": "Normal", "nr": 0},
    10.0: {"m": "B", "start": 0.2, "nsps": 1200, "name": "Schnell", "nr": 1},
    6.0: {"m": "C", "start": 0.1, "nsps": 600, "name": "Turbo", "nr": 2},
    30.0: {"m": "E", "start": 0.5, "nsps": 3840, "name": "Langsam", "nr": 4},
}
PERIODEN = [15.0, 10.0, 6.0, 30.0]


def tempo(periode):
    return TEMPO.get(float(periode), TEMPO[15.0])


DIRECTED_CMDS = {
    ' HEARTBEAT': -1, ' HB': -1, ' CQ': -1, ' SNR?': 0, '?': 0, ' DIT DIT': 1, ' HEARING?': 3, ' GRID?': 4, '>': 5,
    ' STATUS?': 6, ' STATUS': 7, ' HEARING': 8, ' MSG': 9, ' MSG TO:': 10, ' QUERY': 11, ' QUERY MSGS': 12,
    ' QUERY MSGS?': 12, ' QUERY CALL': 13, ' GRID': 15, ' INFO?': 16, ' INFO': 17, ' FB': 18,
    ' HW CPY?': 19, ' SK': 20, ' RR': 21, ' QSL?': 22, ' QSL': 23, ' CMD': 24, ' SNR': 25, ' NO': 26, ' YES': 27,
    ' 73': 28, ' NACK': 2, ' ACK': 14, ' HEARTBEAT SNR': 29, ' AGN?': 30, '  ': 31, ' ': 31,
}
_CMD_NAME = {}
for _k in sorted(DIRECTED_CMDS):                   # wie QMap::key(): der erste Name in sortierter Reihenfolge
    _CMD_NAME.setdefault(DIRECTED_CMDS[_k], _k)
ERLAUBT = set(range(-1, 32))
MIT_PUFFER = {5, 9, 10, 11, 12, 13, 15, 24}
MIT_SNR = {25, 29}
MIT_PRUEFSUMME = {5: 16, 9: 16, 10: 16, 11: 16, 12: 16, 13: 16, 15: 0, 24: 16}

HUFF = {
    ' ': "01", 'E': "100", 'T': "1101", 'A': "0011", 'O': "11111", 'I': "11100", 'N': "10111", 'S': "10100",
    'H': "00011", 'R': "00000", 'D': "111011", 'L': "110011", 'C': "110001", 'U': "101101", 'M': "101011",
    'W': "001011", 'F': "001001", 'G': "000101", 'Y': "000011", 'P': "1111011", 'B': "1111001", '.': "1110100",
    'V': "1100101", 'K': "1100100", '-': "1100001", '+': "1100000", '?': "1011001", '!': "1011000", '"': "1010101",
    'X': "1010100", '0': "0010101", 'J': "0010100", '1': "0010001", 'Q': "0010000", '2': "0001001", 'Z': "0001000",
    '3': "0000101", '5': "0000100", '4': "11110101", '9': "11110100", '8': "11110001", '6': "11110000",
    '7': "11101011", '/': "11101010",
}
_HUFF_ZUR = {v: k for k, v in HUFF.items()}

NBASECALL = 37 * 36 * 10 * 27 * 27 * 27
NBASEGRID = 180 * 180
NUSERGRID = NBASEGRID + 10
NMAXGRID = (1 << 15) - 1
_GRUPPEN = {
    '<....>': 1, '@ALLCALL': 2, '@JS8NET': 3, '@DX/NA': 4, '@DX/SA': 5, '@DX/EU': 6, '@DX/AS': 7, '@DX/AF': 8,
    '@DX/OC': 9, '@DX/AN': 10, '@REGION/1': 11, '@REGION/2': 12, '@REGION/3': 13, '@GROUP/0': 14, '@GROUP/1': 15,
    '@GROUP/2': 16, '@GROUP/3': 17, '@GROUP/4': 18, '@GROUP/5': 19, '@GROUP/6': 20, '@GROUP/7': 21, '@GROUP/8': 22,
    '@GROUP/9': 23, '@COMMAND': 24, '@CONTROL': 25, '@NET': 26, '@NTS': 27, '@RESERVE/0': 28, '@RESERVE/1': 29,
    '@RESERVE/2': 30, '@RESERVE/3': 31, '@RESERVE/4': 32, '@APRSIS': 33, '@RAGCHEW': 34, '@JS8': 35, '@EMCOMM': 36,
    '@ARES': 37, '@MARS': 38, '@AMRRON': 39, '@RACES': 40, '@RAYNET': 41, '@RADAR': 42, '@SKYWARN': 43, '@CQ': 44,
    '@HB': 45, '@QSO': 46, '@QSOPARTY': 47, '@CONTEST': 48, '@FIELDDAY': 49, '@SOTA': 50, '@IOTA': 51, '@POTA': 52,
    '@QRP': 53, '@QRO': 54,
}
BASECALLS = {k: NBASECALL + v for k, v in _GRUPPEN.items()}
_BASECALL_NAME = {}
for _k in sorted(BASECALLS):
    _BASECALL_NAME.setdefault(BASECALLS[_k], _k)

CQS = {0: "CQ CQ CQ", 1: "CQ DX", 2: "CQ QRP", 3: "CQ CONTEST", 4: "CQ FIELD", 5: "CQ FD", 6: "CQ CQ", 7: "CQ"}
HBS = {i: "HB" for i in range(8)}

# ---- Muster (wie in JS8Call; \b und \w nur für ASCII) ----
_A = re.ASCII
GRID_PATTERN = r"(?P<grid>[A-X]{2}[0-9]{2}(?:[A-X]{2}(?:[0-9]{2})?)*)+"
BASE_CALLSIGN_PATTERN = r"(?P<callsign>\b(?P<base>([0-9A-Z])?([0-9A-Z])([0-9])([A-Z])?([A-Z])?([A-Z])?)(?P<portable>[/][P])?\b)"
COMPOUND_CALLSIGN_PATTERN = (r"(?P<callsign>(?:[@]?|\b)(?P<extended>[A-Z0-9\/@][A-Z0-9\/]{0,2}[\/]?[A-Z0-9\/]{0,3}[\/]?"
                             r"[A-Z0-9\/]{0,3})\b)")
PACK_CALLSIGN_PATTERN = r"([0-9A-Z ])([0-9A-Z])([0-9])([A-Z ])([A-Z ])([A-Z ])"
_CALLSIGN = r"(?P<callsign>[@]?[A-Z0-9/]+)"
_CMD = (r"(?P<cmd>\s?(?:AGN[?]|QSL[?]|HW CPY[?]|MSG TO[:]|SNR[?]|INFO[?]|GRID[?]|STATUS[?]|QUERY MSGS[?]|HEARING[?]|"
        r"(?:(?:STATUS|HEARING|QUERY CALL|QUERY MSGS|QUERY|CMD|MSG|NACK|ACK|73|YES|NO|HEARTBEAT SNR|SNR|QSL|RR|SK|FB|INFO|"
        r"GRID|DIT DIT)(?=[ ]|$))|[?> ]))?")
_GRID = r"(?P<grid>\s?[A-R]{2}[0-9]{2})?"
_NUM = r"(?P<num>(?<=SNR)\s?[-+]?(?:3[01]|[0-2]?[0-9]))?"
DIRECTED_RE = re.compile("^" + _CALLSIGN + _CMD + _NUM, _A)
HEARTBEAT_RE = re.compile(r"^\s*(?P<callsign>[@](?:ALLCALL|HB)\s+)?(?P<type>CQ CQ CQ|CQ DX|CQ QRP|CQ CONTEST|CQ FIELD|CQ FD|"
                          r"CQ CQ|CQ|HB|HEARTBEAT(?!\s+SNR))(?:\s(?P<grid>[A-R]{2}[0-9]{2}))?\b", _A)
COMPOUND_RE = re.compile(r"^\s*[`]" + _CALLSIGN + "(?P<extra>" + _GRID + _CMD + _NUM + ")", _A)
_GRID_RE = re.compile(GRID_PATTERN, _A)
_BASE_RE = re.compile(BASE_CALLSIGN_PATTERN, _A)
_COMPOUND_RE = re.compile(COMPOUND_CALLSIGN_PATTERN, _A)
_COMPOUND_ANFANG_RE = re.compile("^" + COMPOUND_CALLSIGN_PATTERN, _A)
_PACK_RE = re.compile(PACK_CALLSIGN_PATTERN, _A)
_ZIFFER_BUCHSTABE = re.compile(r"[0-9][A-Z]|[A-Z][0-9]", _A)


def cmd_name(nummer):
    return _CMD_NAME.get(nummer, "")


def ist_snr_kommando(cmd):
    return cmd in DIRECTED_CMDS and DIRECTED_CMDS[cmd] in MIT_SNR


def ist_erlaubt(cmd):
    return cmd in DIRECTED_CMDS and DIRECTED_CMDS[cmd] in ERLAUBT


def ist_gepuffert(cmd):
    return cmd in DIRECTED_CMDS and (" " in cmd or DIRECTED_CMDS[cmd] in MIT_PUFFER)


def pruefsummen_bits(cmd):
    return MIT_PRUEFSUMME.get(DIRECTED_CMDS.get(cmd, -99), 0)


def format_snr(snr):
    if snr < -60 or snr > 60:
        return ""
    return ("+%02d" % snr) if snr >= 0 else ("-%02d" % -snr)


# ---------------------------------------------------------------------------
# Prüfsummen (CRC-16/KERMIT und CRC-32/BZIP2 wie in JS8Call)
# ---------------------------------------------------------------------------
def _crc16_kermit(daten):
    crc = 0
    for b in daten:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0x8408 if crc & 1 else crc >> 1
    return crc & 0xFFFF


def _crc32_bzip2(daten):
    crc = 0xFFFFFFFF
    for b in daten:
        crc ^= b << 24
        for _ in range(8):
            crc = ((crc << 1) ^ 0x04C11DB7) if crc & 0x80000000 else (crc << 1)
            crc &= 0xFFFFFFFF
    return crc ^ 0xFFFFFFFF


def pack16bits(v):
    v &= 0xFFFF
    a = v // (41 * 41)
    b = (v - a * 41 * 41) // 41
    return ALPHABET[a] + ALPHABET[b] + ALPHABET[v % 41]


def unpack16bits(t):
    v = 41 * 41 * ALPHABET.find(t[0]) + 41 * ALPHABET.find(t[1]) + ALPHABET.find(t[2])
    return 0 if v > 0xFFFF else v & 0xFFFF


def pack32bits(v):
    return pack16bits((v >> 16) & 0xFFFF) + pack16bits(v & 0xFFFF)


def checksum16(text):
    return pack16bits(_crc16_kermit(text.encode("latin-1", "replace"))).ljust(3)


def checksum16_gueltig(pruef, text):
    return pack16bits(_crc16_kermit(text.encode("latin-1", "replace"))) == pruef


def checksum32(text):
    return pack32bits(_crc32_bzip2(text.encode("latin-1", "replace"))).ljust(6)


# ---------------------------------------------------------------------------
# 72 Bit <-> 12 Zeichen
# ---------------------------------------------------------------------------
def pack72bits(wert, rest):
    z = [""] * 12
    rem_high = ((wert & 15) << 2) | (rest >> 6)
    z[11] = ALPHABET72[rest & 63]
    z[10] = ALPHABET72[rem_high & 63]
    wert >>= 4
    for i in range(10):
        z[9 - i] = ALPHABET72[wert & 63]
        wert >>= 6
    return "".join(z)


def unpack72bits(text):
    wert = 0
    for i in range(10):
        wert |= ALPHABET72.index(text[i]) << (58 - 6 * i)
    hoch = ALPHABET72.index(text[10])
    wert |= hoch >> 2
    return wert, ((hoch & 3) << 6) | ALPHABET72.index(text[11])


def gueltiger_rahmen(text):
    return len(text) == 12 and all(c in ALPHABET72 for c in text)


def _bits(wert, n):
    return format(wert, "b").zfill(n) if n else format(wert, "b")


# ---------------------------------------------------------------------------
# Rufzeichen, Locator, Zahl, Kommando
# ---------------------------------------------------------------------------
def pack_alphanumeric50(text):
    w = re.sub(r"[^A-Z0-9 /@]", "", text)
    if len(w) > 3 and w[3] != "/":
        w = w[:3] + " " + w[3:]
    if len(w) > 7 and w[7] != "/":
        w = w[:7] + " " + w[7:]
    if len(w) < 11:
        w = w + " " * (11 - len(w))
    i = ALPHANUMERIC.find
    a = 38 * 38 * 38 * 2 * 38 * 38 * 38 * 2 * 38 * 38 * i(w[0])
    b = 38 * 38 * 38 * 2 * 38 * 38 * 38 * 2 * 38 * i(w[1])
    c = 38 * 38 * 38 * 2 * 38 * 38 * 38 * 2 * i(w[2])
    d = 38 * 38 * 38 * 2 * 38 * 38 * 38 * int(w[3] == "/")
    e = 38 * 38 * 38 * 2 * 38 * 38 * i(w[4])
    f = 38 * 38 * 38 * 2 * 38 * i(w[5])
    g = 38 * 38 * 38 * 2 * i(w[6])
    h = 38 * 38 * 38 * int(w[7] == "/")
    return (a + b + c + d + e + f + g + h + 38 * 38 * i(w[8]) + 38 * i(w[9]) + i(w[10])) & 0xFFFFFFFFFFFFFFFF


def unpack_alphanumeric50(p):
    w = [""] * 11
    for i, basis in ((10, 38), (9, 38), (8, 38), (7, 2), (6, 38), (5, 38), (4, 38), (3, 2), (2, 38), (1, 38), (0, 39)):
        r = p % basis
        p //= basis
        w[i] = ("/" if r else " ") if basis == 2 else ALPHANUMERIC[r]
    return "".join(w).replace(" ", "")


def pack_callsign(text):
    """(gepackt, portabel) – gepackt 0, wenn das Rufzeichen nicht in 28 Bit passt."""
    call = text.upper().strip()
    if call in BASECALLS:
        return BASECALLS[call], False
    portabel = False
    if call.endswith("/P"):
        call = call[:-2]
        portabel = True
    if call.startswith("3DA0"):
        call = "3D0" + call[4:]
    if call.startswith("3X") and len(call) > 2 and "A" <= call[2] <= "Z":
        call = "Q" + call[2:]
    n = len(call)
    if n < 2 or n > 6:
        return 0, portabel
    varianten = [call]
    if n == 2:
        varianten.append(" " + call + "   ")
    if n == 3:
        varianten += [" " + call + "  ", call + "   "]
    if n == 4:
        varianten += [" " + call + " ", call + "  "]
    if n == 5:
        varianten += [" " + call, call + " "]
    treffer = ""
    for v in varianten:
        m = _PACK_RE.search(v)
        if m:
            treffer = m.group(0)
    if len(treffer) < 6:
        return 0, portabel
    i = ALPHANUMERIC.find
    p = i(treffer[0])
    p = 36 * p + i(treffer[1])
    p = 10 * p + i(treffer[2])
    p = 27 * p + i(treffer[3]) - 10
    p = 27 * p + i(treffer[4]) - 10
    p = 27 * p + i(treffer[5]) - 10
    return p & 0xFFFFFFFF, portabel


def unpack_callsign(wert, portabel=False):
    if wert in _BASECALL_NAME:
        return _BASECALL_NAME[wert]
    w = [""] * 6
    try:
        w[5] = ALPHANUMERIC[wert % 27 + 10]; wert //= 27
        w[4] = ALPHANUMERIC[wert % 27 + 10]; wert //= 27
        w[3] = ALPHANUMERIC[wert % 27 + 10]; wert //= 27
        w[2] = ALPHANUMERIC[wert % 10]; wert //= 10
        w[1] = ALPHANUMERIC[wert % 36]; wert //= 36
        w[0] = ALPHANUMERIC[wert]
    except IndexError:
        return ""
    call = "".join(w)
    if call.startswith("3D0"):
        call = "3DA0" + call[3:]
    if call.startswith("Q") and "A" <= call[1] <= "Z":
        call = "3X" + call[1:]
    if portabel:
        call = call.strip() + "/P"
    return call.strip()


def deg2grid(dlong, dlat):
    if dlong < -180:
        dlong += 360
    if dlong > 180:
        dlong -= 360
    nlong = int(60.0 * (180.0 - dlong) / 5)
    n1 = nlong // 240
    n2 = (nlong - 240 * n1) // 24
    n3 = nlong - 240 * n1 - 24 * n2
    nlat = int(60.0 * (dlat + 90) / 2.5)
    m1 = nlat // 240
    m2 = (nlat - 240 * m1) // 24
    m3 = nlat - 240 * m1 - 24 * m2
    return chr(65 + n1) + chr(65 + m1) + chr(48 + n2) + chr(48 + m2) + chr(97 + n3) + chr(97 + m3)


def grid2deg(grid):
    g = grid
    if len(g) < 6:
        g = grid[:4] + "mm"
    g = g[:4].upper() + g[-2:].lower()
    nlong = 180 - 20 * (ord(g[0]) - 65)
    n20d = 2 * (ord(g[2]) - 48)
    xminlong = 5 * (ord(g[4]) - 97 + 0.5)
    dlong = nlong - n20d - xminlong / 60.0
    nlat = -90 + 10 * (ord(g[1]) - 65) + ord(g[3]) - 48
    xminlat = 2.5 * (ord(g[5]) - 97 + 0.5)
    return dlong, nlat + xminlat / 60.0


def pack_grid(text):
    grid = text.strip()
    if len(grid) < 4:
        return NMAXGRID
    dlong, dlat = grid2deg(grid[:4])
    ilong = int(dlong)                              # wie in C++: Nachkommastellen fallen weg (Richtung null)
    ilat = int(dlat + 90)
    return ((ilong + 180) // 2) * 180 + ilat


def unpack_grid(wert):
    if wert > NBASEGRID:
        return ""
    dlat = wert % 180 - 90
    dlong = wert // 180 * 2 - 180 + 2
    return deg2grid(dlong, dlat)[:4]


def pack_num(num):
    """(Wert, gültig) wie Varicode::packNum."""
    if not num:
        return 0, False
    m = re.fullmatch(r"\s*([-+]?\d+)\s*", num)
    if not m:
        return (max(-30, min(0, 31)) + 31) & 255, False
    return (max(-30, min(int(m.group(1)), 31)) + 31) & 255, True


def pack_cmd(cmd, num):
    """(Wert, Zahl ist mit drin)."""
    name = cmd_name(cmd)
    if ist_snr_kommando(name):
        wert = ((1 << 1) | int(name == " HEARTBEAT SNR")) << 6
        return (wert + (num & 63)) & 255, True
    return cmd & 127, False


def unpack_cmd(wert):
    """(Kommandonummer, Zahl)."""
    if wert & 128:
        num = wert & 63
        return (DIRECTED_CMDS[" HEARTBEAT SNR"] if wert & 64 else DIRECTED_CMDS[" SNR"]), num
    return wert & 127, 0


def _gueltig_zusammengesetzt(call):
    if len(call) - call.count("/") > 9:
        return False
    i = call.find("/")
    if i != -1:
        return call[:i] not in BASECALLS
    if call.startswith("@"):
        return True
    return len(call) > 2 and bool(_ZIFFER_BUCHSTABE.search(call))


def ist_rufzeichen(call):
    """(gültig, zusammengesetzt) wie Varicode::isValidCallsign."""
    if call in BASECALLS:
        return True, False
    m = _BASE_RE.search(call)
    if m and (m.end() - m.start()) == len(call):
        return (len(call) > 2 and bool(_ZIFFER_BUCHSTABE.search(call))), False
    m = _COMPOUND_ANFANG_RE.search(call)
    if m and (m.end() - m.start()) == len(call):
        ok = _gueltig_zusammengesetzt(m.group(0))
        return ok, ok
    return False, False


def ist_zusammengesetzt(call):
    if call in BASECALLS and not call.startswith("@"):
        return False
    m = _BASE_RE.search(call)
    if m and (m.end() - m.start()) == len(call):
        return False
    m = _COMPOUND_ANFANG_RE.search(call)
    if not m or (m.end() - m.start()) != len(call):
        return False
    return _gueltig_zusammengesetzt(m.group(0))


def rufzeichen_im_text(text):
    out = []
    for m in _COMPOUND_RE.finditer(text):
        call = (m.group("callsign") or "").strip()
        if not ist_rufzeichen(call)[0]:
            continue
        if _GRID_RE.search(call):
            continue
        out.append(call)
    return out


def beginnt_mit_cq(text):
    return any(text.startswith(c) for c in CQS.values())


def beginnt_mit_hb(text):
    return text.startswith("HB")


# ---------------------------------------------------------------------------
# Wörterbuch (JSC)
# ---------------------------------------------------------------------------
class _Woerterbuch:
    """Tabelle „map“ (Platz → Wort) und „list“ (Suchreihenfolge) aus JS8Call, samt der Längenangaben, wie sie dort stehen
    (zwei Einträge nennen eine andere Länge als ihr Wort hat – das gehört zum Verfahren)."""

    def __init__(self):
        self.geladen = False
        self.fehler = ""
        self._schloss = threading.Lock()

    def laden(self):
        if self.geladen:
            return True
        with self._schloss:                     # die vier JS8-Geschwindigkeiten werden gleichzeitig dekodiert
            return self.geladen or self._laden()

    def _laden(self):
        pfad = os.environ.get("DXM_JS8_WOERTER") or os.path.join(HIER, "decoder", "js8_woerter.dat")
        try:
            d = lzma.decompress(open(pfad, "rb").read())
            if d[:4] != b"JSC3":
                raise ValueError("unbekanntes Format")
            n, p = struct.unpack_from("<II", d, 4)
            pos = 12
            worte = []
            for _ in range(n):
                l = d[pos]
                worte.append(d[pos + 1:pos + 1 + l])
                pos += 1 + l
            groessen = d[pos:pos + n]
            pos += n
            plaetze = [d[pos + 3 * i] | (d[pos + 3 * i + 1] << 8) | (d[pos + 3 * i + 2] << 16) for i in range(n)]
            pos += 3 * n
            self.liste = list(zip(worte, groessen, plaetze))            # Suchreihenfolge: (Wort, Vergleichslänge, Platz)
            self.wort = [b""] * n                                        # Platz → Wort
            self.groesse = [0] * n                                       # Platz → Länge laut Tabelle
            for w, g, pl in self.liste:
                self.wort[pl] = w
                self.groesse[pl] = len(w)
            (k,) = struct.unpack_from("<I", d, pos)
            pos += 4
            for _ in range(k):
                i, g, _idx = struct.unpack_from("<IBI", d, pos)
                pos += 9
                self.groesse[i] = g
            self.vorsilben = []
            for _ in range(p):
                l = d[pos]
                s = d[pos + 1:pos + 1 + l]
                anz, idx = struct.unpack_from("<II", d, pos + 1 + l)
                pos += 9 + l
                self.vorsilben.append((s[0], anz, idx))
            self.n = n
            self.merker = {}
            self.geladen = True
        except Exception as e:                                           # Datei fehlt oder ist beschädigt
            self.fehler = "JS8-Wörterbuch nicht lesbar (%s): %s" % (pfad, e)
        return self.geladen

    def suchen(self, w):
        """Platz des ersten Eintrags der Suchreihenfolge, der am Anfang von w steht – oder None."""
        if w in self.merker:
            return self.merker[w]
        try:
            b = w.encode("latin-1")
        except UnicodeEncodeError:
            b = w.encode("latin-1", "replace")
        if not b:
            return None
        gefunden = None
        for zeichen, anzahl, index in self.vorsilben:
            if b[0] != zeichen:
                continue
            if anzahl == 1:
                gefunden = self.liste[index][2]
                break
            for i in range(index, min(index + anzahl, self.n)):
                wort, laenge, platz = self.liste[i]
                # wie strncmp(b, wort, laenge) == 0
                if b[:laenge] == wort[:laenge] and (len(wort) >= laenge or len(b) == len(wort)):
                    gefunden = platz
                    break
            break
        if gefunden is not None:
            self.merker[w] = gefunden
        return gefunden


JSC = _Woerterbuch()
_S, _C = 7, 9          # (s,c)-Code: 7 „letzte“ und 9 „weitere“ Werte je 4-Bit-Gruppe


def _jsc_codewort(index, trennen):
    teile = [_bits(((index % _S) << 1) + int(trennen), 5)]
    x = index // _S
    while x > 0:
        x -= 1
        teile.insert(0, _bits((x % _C) + _S, 4))
        x //= _C
    return "".join(teile)


def jsc_verdichten(text):
    """[(Bits, Anzahl Zeichen)] – wie JSC::compress."""
    if not JSC.laden():
        return []
    out = []
    worte = text.split(" ")
    for i, w in enumerate(worte):
        letztes = i == len(worte) - 1
        leerzeichen = False
        if not w and not letztes:
            w = " "
            leerzeichen = True
        while w:
            index = JSC.suchen(w)
            if index is None:
                break
            g = JSC.groesse[index]
            w = w[g:]
            ende = not w
            mit_leer = ende and not leerzeichen and not letztes
            out.append((_jsc_codewort(index, mit_leer), g + (1 if mit_leer else 0)))
    return out


def jsc_entpacken(bits):
    """Text aus der Bitfolge – wie JSC::decompress."""
    if not JSC.laden():
        return ""
    basis = [0, _S]
    for k in range(2, 8):
        basis.append(basis[-1] + _S * _C ** (k - 1))
    werte, trenner = [], []
    i, n = 0, len(bits)
    while i < n:
        b = bits[i:i + 4]
        if len(b) != 4:
            break
        v = int(b, 2)
        werte.append(v)
        i += 4
        if v < _S:
            if n - i > 0 and bits[i] == "1":
                trenner.append(len(werte) - 1)
            i += 1
    out = []
    start = 0
    while start < len(werte):
        k = j = 0
        while start + k < len(werte) and werte[start + k] >= _S:
            j = j * _C + (werte[start + k] - _S)
            k += 1
        if j >= JSC.n or start + k >= len(werte) or k > 7:
            break
        j = j * _S + werte[start + k] + basis[k]
        if j >= JSC.n:
            break
        out.append(JSC.wort[j].decode("latin-1"))
        if trenner and trenner[0] == start + k:
            out.append(" ")
            trenner.pop(0)
        start += k + 1
    return "".join(out)


# ---------------------------------------------------------------------------
# Zeichentabelle (Huffman)
# ---------------------------------------------------------------------------
def huff_entpacken(bits):
    out = []
    i, n = 0, len(bits)
    while i < n:
        for l in range(2, 9):
            z = _HUFF_ZUR.get(bits[i:i + l])
            if z is not None and i + l <= n:
                out.append(z)
                i += l
                break
        else:
            break
    return "".join(out)


# ---------------------------------------------------------------------------
# Rahmen packen
# ---------------------------------------------------------------------------
def pack_compound_frame(call, art, num, bits3):
    if art in (TEXT, GERICHTET):
        return ""
    p = pack_alphanumeric50(call)
    if p == 0:
        return ""
    p11 = (num & (((1 << 11) - 1) << 5)) >> 5
    p5 = num & 31
    bits = _bits(art, 3) + _bits(p, 50) + _bits(p11, 11)
    return pack72bits(int(bits, 2) & 0xFFFFFFFFFFFFFFFF, ((p5 << 3) | bits3) & 255)


def pack_heartbeat(text, call):
    """(Rahmen, verbrauchte Zeichen)."""
    m = HEARTBEAT_RE.search(text)
    if not m or not call:
        return "", 0
    feld = m.group("grid") or ""
    art = m.group("type") or ""
    alt = art.startswith("CQ")
    extra = NMAXGRID
    if len(feld) == 4 and _GRID_RE.search(feld):
        extra = pack_grid(feld)
    nummer = 0
    if alt:
        extra |= 1 << 15
        nummer = next((k for k in sorted(CQS) if CQS[k] == art), 0)
    rahmen = pack_compound_frame(call, HEARTBEAT, extra, nummer)
    if not rahmen:
        return "", 0
    return rahmen, len(m.group(0))


def pack_compound(text):
    """(Rahmen, verbrauchte Zeichen) für „`RUFZEICHEN …“."""
    m = COMPOUND_RE.search(text)
    if not m:
        return "", 0
    call, feld, cmd = m.group("callsign") or "", m.group("grid") or "", m.group("cmd") or ""
    num = (m.group("num") or "").strip()
    if not call:
        return "", 0
    art, extra = ZUSAMMEN, NMAXGRID
    if cmd and cmd in DIRECTED_CMDS and ist_erlaubt(cmd):
        inum, _ = pack_num(num)
        extra = NUSERGRID + pack_cmd(DIRECTED_CMDS[cmd], inum)[0]
        art = ZUSAMMEN_GERICHTET
    elif feld:
        extra = pack_grid(feld)
    return pack_compound_frame(call, art, extra, 0), len(m.group(0))


def pack_directed(text, mein_ruf):
    """(Rahmen, verbrauchte Zeichen, an, an_zusammengesetzt, Kommando, Zahl)."""
    leer = ("", 0, "", False, "", "")
    m = DIRECTED_RE.search(text)
    if not m:
        return leer
    von = mein_ruf
    if ist_zusammengesetzt(von):
        von = "<....>"
    an, cmd, num = m.group("callsign") or "", m.group("cmd") or "", m.group("num") or ""
    if not cmd:
        return leer
    gueltig, an_zus = ist_rufzeichen(an)
    if an == mein_ruf or not gueltig:
        return leer
    an_roh = an
    if an_zus:
        an = "<....>"
    if not ist_erlaubt(cmd) and not ist_erlaubt(cmd.strip()):
        return ("", 0, an_roh, an_zus, "", "")
    inum, num_ok = pack_num(num.strip())
    p_von, port_von = pack_callsign(von)
    p_an, port_an = pack_callsign(an)
    if p_von == 0 or p_an == 0:
        return ("", 0, an_roh, an_zus, "", num if num_ok else "")
    cmd_aus, p_cmd = "", 0
    if cmd in DIRECTED_CMDS:
        cmd_aus, p_cmd = cmd, DIRECTED_CMDS[cmd]
    if cmd.strip() in DIRECTED_CMDS:
        cmd_aus = cmd.strip()
        p_cmd = DIRECTED_CMDS[cmd_aus]
    extra = ((int(port_von) << 7) + (int(port_an) << 6) + inum) & 255
    bits = _bits(GERICHTET, 3) + _bits(p_von, 28) + _bits(p_an, 28) + _bits(p_cmd % 32, 5)
    return (pack72bits(int(bits, 2), extra), len(m.group(0)), an_roh, an_zus, cmd_aus, num if num_ok else "")


def _huff_rahmen(text, vorspann):
    for z in text:
        if z.upper() not in HUFF:
            return "", 0
    bits = vorspann
    n = 0
    for z in text:
        c = HUFF.get(z)
        if c is None:
            continue                                # Kleinbuchstaben: wie im Original übersprungen
        if len(bits) + len(c) < 72:
            bits += c
            n += 1
            continue
        break
    auf = 72 - len(bits)
    if auf:
        bits += "0" + "1" * (auf - 1)
    return pack72bits(int(bits[:64], 2), int(bits[64:72], 2)), n


def _jsc_rahmen(text, vorspann):
    bits = vorspann
    n = 0
    for c, zeichen in jsc_verdichten(text):
        if len(bits) + len(c) < 72:
            bits += c
            n += zeichen
            continue
        break
    auf = 72 - len(bits)
    if auf:
        bits += "0" + "1" * (auf - 1)
    return pack72bits(int(bits[:64], 2), int(bits[64:72], 2)), n


def pack_data(text):
    """Textrahmen für „Normal“: Zeichentabelle oder Wörterbuch, je nachdem, was mehr Zeichen fasst."""
    hr, hn = _huff_rahmen(text, "10")
    cr, cn = _jsc_rahmen(text, "11")
    return (hr, hn) if hn > cn else (cr, cn)


def pack_fast_data(text):
    """Textrahmen für die anderen Geschwindigkeiten: immer Wörterbuch (Rahmenart „Daten“)."""
    return _jsc_rahmen(text, "")


def unpack_data(rahmen):
    wert, rest = unpack72bits(rahmen)
    bits = _bits(wert, 64) + _bits(rest, 8)
    if bits[0] != "1":
        return ""
    bits = bits[1:]
    verdichtet = bits[0] == "1"
    n = bits.rfind("0")
    bits = bits[1:n] if n >= 1 else ""
    return jsc_entpacken(bits) if verdichtet else huff_entpacken(bits)


def unpack_fast_data(rahmen):
    wert, rest = unpack72bits(rahmen)
    bits = _bits(wert, 64) + _bits(rest, 8)
    n = bits.rfind("0")
    return jsc_entpacken(bits[:n] if n >= 0 else "")


# ---------------------------------------------------------------------------
# Rahmen lesen
# ---------------------------------------------------------------------------
def unpack_compound_frame(rahmen):
    """(Rufzeichen, Art, Zahl, bits3) oder None."""
    if len(rahmen) < 12 or " " in rahmen:
        return None
    wert, p8 = unpack72bits(rahmen)
    art = wert >> 61
    if art in (TEXT, GERICHTET) or art > 3:
        return None
    call = unpack_alphanumeric50((wert >> 11) & ((1 << 50) - 1))
    num = ((wert & 0x7FF) << 5) | (p8 >> 3)
    return call, art, num, p8 & 7


def unpack_heartbeat(rahmen):
    """([Rufzeichen, „“, Locator], CQ statt Heartbeat?, bits3) oder None."""
    t = unpack_compound_frame(rahmen)
    if not t or t[1] != HEARTBEAT:
        return None
    call, _art, num, bits3 = t
    return [call, "", unpack_grid(num & NMAXGRID)], bool(num & (1 << 15)), bits3


def unpack_compound(rahmen):
    """([Rufzeichen, „“, Zusatz …], Art) oder None."""
    t = unpack_compound_frame(rahmen)
    if not t or t[1] not in (ZUSAMMEN, ZUSAMMEN_GERICHTET):
        return None
    call, art, extra, _b = t
    teile = [call, ""]
    if extra <= NBASEGRID:
        teile.append(" " + unpack_grid(extra))
    elif NUSERGRID <= extra < NMAXGRID:
        cmd, num = unpack_cmd((extra - NUSERGRID) & 255)
        name = cmd_name(cmd)
        teile.append(name)
        if ist_snr_kommando(name):
            teile.append(format_snr(num - 31))
    return teile, art


def unpack_directed(rahmen):
    """[von, an, Kommando(, Zahl)] oder None."""
    if len(rahmen) < 12 or " " in rahmen:
        return None
    wert, extra = unpack72bits(rahmen)
    if wert >> 61 != GERICHTET:
        return None
    von = unpack_callsign((wert >> 33) & 0xFFFFFFF, bool((extra >> 7) & 1))
    an = unpack_callsign((wert >> 5) & 0xFFFFFFF, bool((extra >> 6) & 1))
    cmd = cmd_name((wert & 31) % 32)
    extra %= 64
    teile = [von, an, cmd]
    if extra != 0:
        teile.append(format_snr(extra - 31) if ist_snr_kommando(cmd) else "%d" % (extra - 31))
    return teile


def lesen(rahmen, bits):
    """Einen Rahmen in Text wandeln – wie DecodedText in JS8Call.
    Rückgabe: dict(art, text, gerichtet, heartbeat, cq, ruf, zusatz)."""
    r = {"art": UNBEKANNT, "text": rahmen, "gerichtet": [], "heartbeat": False, "cq": False, "ruf": "", "zusatz": ""}
    m = rahmen.strip()
    if not gueltiger_rahmen(m):
        return r
    daten = (bits & DATEN) == DATEN
    try:
        if daten:
            t = unpack_fast_data(m)
            if t:
                r.update(art=TEXT, text=t)
                return r
        else:
            t = unpack_data(m)
            if t:
                r.update(art=TEXT, text=t)
                return r
            hb = unpack_heartbeat(m)
            if hb:
                teile, cq, bits3 = hb
                ruf = "/".join(x for x in teile[:2] if x)
                text = ruf + ": " + ("@ALLCALL " + CQS.get(bits3, "") if cq else "@HB HEARTBEAT") + " " + teile[2] + " "
                r.update(art=HEARTBEAT, heartbeat=True, cq=cq, ruf=ruf, zusatz=teile[2], text=text)
                return r
        cp = unpack_compound(m)
        if cp and not daten:
            teile, art = cp
            ruf = "/".join(x for x in teile[:2] if x)
            zusatz = " ".join(teile[2:])
            if art == ZUSAMMEN:
                r.update(art=art, ruf=ruf, zusatz=zusatz, text=ruf + ": ")
            else:
                r.update(art=art, ruf=ruf, zusatz=zusatz, text=ruf + zusatz + " ", gerichtet=["<....>", ruf] + teile[2:])
            return r
        if not daten:
            d = unpack_directed(m)
            if d:
                if len(d) in (3, 4):
                    text = d[0] + ": " + d[1] + " ".join(d[2:]) + " "
                else:
                    text = "".join(d)
                r.update(art=GERICHTET, gerichtet=d, text=text)
                return r
    except (ValueError, IndexError):
        pass
    return r


# ---------------------------------------------------------------------------
# Nachricht in Rahmen zerlegen
# ---------------------------------------------------------------------------
ERLAUBTE_ZEICHEN = set(chr(c) for c in range(32, 127)) - set("abcdefghijklmnopqrstuvwxyz")


def text_saeubern(text):
    """Großbuchstaben, nur Zeichen, die JS8 übertragen kann; Umlaute ausgeschrieben."""
    t = str(text or "")
    for a, b in (("ä", "AE"), ("ö", "OE"), ("ü", "UE"), ("Ä", "AE"), ("Ö", "OE"), ("Ü", "UE"), ("ß", "SS"),
                 ("\r", " "), ("\n", " "), ("\t", " ")):
        t = t.replace(a, b)
    t = t.upper()
    return "".join(c for c in t if c in ERLAUBTE_ZEICHEN)


def rahmen_bauen(mein_ruf, mein_feld, gewaehlt, text, periode=15.0, kennung_erzwingen=True, nur_daten=False):
    """Nachricht in Rahmen zerlegen – wie Varicode::buildMessageFrames.
    Rückgabe: (Liste [(Rahmen, Rahmenart-Bits)], Angaben dict(an, kommando, zahl))."""
    normal = float(periode) == 15.0
    mein_zus = ist_zusammengesetzt(mein_ruf)
    angaben = {"an": "", "kommando": "", "zahl": ""}
    zeile = text
    rahmen = []
    hat_gerichtet = False
    hat_daten = False
    if nur_daten:
        kennung_erzwingen = False
        hat_daten = True
    if zeile.startswith(mein_ruf + ":") or zeile.startswith(mein_ruf + " "):
        zeile = zeile[len(mein_ruf) + 1:].lstrip()
    if gewaehlt and not zeile.startswith(gewaehlt) and not zeile.startswith("`") and not nur_daten:
        basis = zeile.startswith("@ALLCALL") or beginnt_mit_cq(zeile) or beginnt_mit_hb(zeile)
        rufe = rufzeichen_im_text(zeile)
        normaler_ruf = bool(rufe) and zeile.startswith(rufe[0]) and len(rufe[0]) > 3
        if not (basis or normaler_ruf):
            zeile = gewaehlt + ("" if zeile.startswith(" ") else " ") + zeile
    runden = 0
    while zeile:
        runden += 1
        if runden > 400:                           # Schutz: es geht nicht mehr voran
            break
        bcn, l = pack_heartbeat(zeile, mein_ruf)
        cmp_, o = pack_compound(zeile)
        dir_, n, dir_an, an_zus, dir_cmd, dir_num = pack_directed(zeile, mein_ruf)
        wahrscheinlich_daten = not rahmen and not gewaehlt and not dir_an and l == 0 and o == 0
        if kennung_erzwingen and wahrscheinlich_daten and mein_ruf not in zeile:
            zeile = "%s: %s" % (mein_ruf, zeile)
        if normal:
            dat, m = pack_data(zeile)
        else:
            dat, m = pack_fast_data(zeile)
        if not hat_gerichtet and not hat_daten and l > 0:
            rahmen.append([bcn, 0])
            zeile = zeile[l:]
        elif not hat_gerichtet and not hat_daten and o > 0:
            rahmen.append([cmp_, 0])
            zeile = zeile[o:]
        elif not hat_gerichtet and not hat_daten and n > 0:
            hat_gerichtet = True
            if mein_zus or an_zus:
                de = pack_compound("`%s %s" % (mein_ruf, mein_feld))[0]
                if de:
                    rahmen.append([de, 0])
                zu = pack_compound("`%s%s%s" % (dir_an, dir_cmd, dir_num))[0]
                if zu:
                    rahmen.append([zu, 0])
            else:
                rahmen.append([dir_, 0])
            zeile = zeile[n:]
            if ist_gepuffert(dir_cmd) and zeile:
                zeile = zeile.lstrip()
                gr = pruefsummen_bits(dir_cmd)
                if gr == 32:
                    zeile = zeile + " " + checksum32(zeile)
                elif gr == 16:
                    zeile = zeile + " " + checksum16(zeile)
            angaben.update(an=dir_an, kommando=dir_cmd, zahl=dir_num)
        elif m > 0:
            hat_daten = True
            rahmen.append([dat, 0 if normal else DATEN])
            zeile = zeile[m:]
        else:
            break                                   # nichts passt (Zeichen, das JS8 nicht kennt): Rest verwerfen
    if rahmen:
        rahmen[0][1] |= ERSTER
        rahmen[-1][1] |= LETZTER
    return [(r, b) for r, b in rahmen], angaben


def sendetext(rahmen):
    """Der Text, der aus den Rahmen beim Empfänger entsteht (zur Anzeige vor und nach dem Senden)."""
    return "".join(lesen(r, b)["text"] for r, b in rahmen)
