# -*- coding: utf-8 -*-
"""Hellschreiber (Feld-Hell): Sendesignal und Empfang.

Das Verfahren von Rudolf Hell (1929): Jedes Zeichen wird als Raster aus Punkten gesendet – Spalte für Spalte von
links nach rechts, jede Spalte von unten nach oben. Ein Ton wird dazu ein- und ausgetastet. Der Empfänger dekodiert
nichts: er schreibt die Helligkeit des Tons als Bildstreifen mit, gelesen wird mit dem Auge. Jede Spalte wird
zweimal übereinander geschrieben – so ist immer eine Zeile vollständig lesbar, auch wenn Sender und Empfänger nicht
im gleichen Takt laufen.

Maße (Feld-Hell):  17,5 Spalten je Sekunde · Spalte = 7 Punkte = 14 Halbpunkte · 122,5 Punkte je Sekunde
                   kürzestes Element: 1 Punkt = 2 Halbpunkte (8,16 ms) · Zeichen 5 Punkte hoch, bis 5 Spalten breit,
                   davor und dahinter eine leere Spalte (2,5 Zeichen je Sekunde)

Empfänger: ton(int16-Werte bei 12000 Hz) aufrufen, so oft etwas da ist; zurück kommen die neuen Spalten des
           Bildstreifens (Feld Spalten × ZEILEN, 0 = Papier, 255 = volle Schwärze, Zeile 0 = unten).
Sendesignal: float32 bei 48000 Hz, Amplitude 1.

Bilder: Weil der Empfänger nur mitschreibt, lässt sich statt Schrift jede Grafik senden, die in den Streifen passt –
ein Logo, ein Schriftzug, ein Symbol. Ein Bild belegt 12 der 14 Halbpunkte einer Spalte (unten und oben bleibt je
einer frei, so trennt sich das Bild von seiner zweiten Abschrift), es ist schwarz-weiß, und kein Element ist kürzer
als ein Punkt (2 Halbpunkte) – damit bleibt das Signal so schmal wie bei Schrift.
"""
import numpy as np

RATE_RX = 12000
RATE_TX = 48000
SPALTEN = 17.5                  # Spalten je Sekunde
HALB = 14                       # Halbpunkte je Spalte
ZEILEN = 28                     # Abtastungen je Spalte im Empfänger (Viertelpunkte)
TAKT = SPALTEN * HALB           # 245 Halbpunkte je Sekunde
BREITE = 200.0                  # Empfangsfilter für das Bild (Hz, ganze Breite)
WEIT = 800.0                    # breites Filter: Vergleichsrauschen für die Güte, Frequenz nachziehen
BILD_HOEHE = 12                 # Halbpunkte, die ein Bild in der Spalte belegt (= 6 Punkte)
BILD_MAX_S = 60.0               # längste Sendung eines Bildes (Sekunden)

# --------------------------------------------------------------------------- Schrift
# Fünf Punkte hoch, bis fünf Spalten breit; „#“ = Punkt. Kleinbuchstaben werden groß gesendet.
_SCHRIFT = """
A .###. #...# ##### #...# #...#
B ####. #...# ####. #...# ####.
C .#### #.... #.... #.... .####
D ####. #...# #...# #...# ####.
E ##### #.... ###.. #.... #####
F ##### #.... ###.. #.... #....
G .#### #.... #.### #...# .###.
H #...# #...# ##### #...# #...#
I ### .#. .#. .#. ###
J ..### ...#. ...#. #..#. .##..
K #...# #..#. ###.. #..#. #...#
L #.... #.... #.... #.... #####
M #...# ##.## #.#.# #...# #...#
N #...# ##..# #.#.# #..## #...#
O .###. #...# #...# #...# .###.
P ####. #...# ####. #.... #....
Q .###. #...# #.#.# #..#. .##.#
R ####. #...# ####. #..#. #...#
S .#### #.... .###. ....# ####.
T ##### ..#.. ..#.. ..#.. ..#..
U #...# #...# #...# #...# .###.
V #...# #...# #...# .#.#. ..#..
W #...# #...# #.#.# ##.## #...#
X #...# .#.#. ..#.. .#.#. #...#
Y #...# .#.#. ..#.. ..#.. ..#..
Z ##### ...#. ..#.. .#... #####
0 .###. #..## #.#.# ##..# .###.
1 .#. ##. .#. .#. ###
2 ####. ....# .###. #.... #####
3 ####. ....# .###. ....# ####.
4 #..#. #..#. ##### ...#. ...#.
5 ##### #.... ####. ....# ####.
6 .###. #.... ####. #...# .###.
7 ##### ....# ...#. ..#.. ..#..
8 .###. #...# .###. #...# .###.
9 .###. #...# .#### ....# .###.
. .. .. .. .. ##
, .. .. .. .# #.
? .###. #...# ..##. ..... ..#..
! # # # . #
/ ....# ...#. ..#.. .#... #....
- .... .... #### .... ....
+ ..#.. ..#.. ##### ..#.. ..#..
= .... #### .... #### ....
: . # . # .
; .. .# .. .# #.
( .# #. #. #. .#
) #. .# .# .# #.
' # # . . .
" #.# #.# ... ... ...
@ .###. #.### #.#.# #.### .##..
& .#... #.#.. .#.#. #..#. .##.#
_ ..... ..... ..... ..... #####
* ..... #.#.# .###. #.#.# .....
% ##..# ##.#. ..#.. .#.## #..##
# .#.#. ##### .#.#. ##### .#.#.
< ..# .#. #.. .#. ..#
> #.. .#. ..# .#. #..
"""
_UMLAUTE = {"Ä": "AE", "Ö": "OE", "Ü": "UE", "ä": "AE", "ö": "OE", "ü": "UE", "ß": "SS"}


def _schrift_lesen():
    zeichen = {}
    for zeile in _SCHRIFT.strip().splitlines():
        teile = zeile.split()
        c, reihen = teile[0], teile[1:]
        breite = len(reihen[0])
        # Spalten von links nach rechts, in jeder Spalte die fünf Punkte von unten nach oben
        zeichen[c] = [[1 if reihen[4 - p][s] == "#" else 0 for p in range(5)] for s in range(breite)]
    return zeichen


ZEICHEN = _schrift_lesen()


def sendetext(text):
    """Der Text, wie er hinausgeht: Großbuchstaben, Umlaute umschrieben, Unbekanntes als Leerzeichen."""
    t = "".join(_UMLAUTE.get(c, c) for c in text).upper()
    return " ".join("".join(c if c in ZEICHEN or c == " " else " " for c in t).split())


def raster(text):
    """Text → Feld Spalten × 14 Halbpunkte (1 = Ton an). Spalte: unten ein Punkt Rand, fünf Punkte Zeichen, oben ein Punkt Rand."""
    spalten = []
    leer = [0] * HALB
    for c in sendetext(text):
        spalten.append(leer)
        if c == " ":
            spalten += [leer] * 3
        else:
            for s in ZEICHEN[c]:
                spalten.append([0, 0] + [p for punkt in s for p in (punkt, punkt)] + [0, 0])
        spalten.append(leer)
    return np.array(spalten, dtype=np.uint8).reshape(-1, HALB)


def dauer(text):
    """Sendezeit in Sekunden."""
    return (len(raster(text)) + 6) / SPALTEN


def hell_welle(text, f0, rate=RATE_TX):
    """Sendesignal für einen Text."""
    return raster_welle(raster(text), f0, rate)


def bild_spalten(breite, hoehe):
    """So viele Spalten bekommt ein Bild dieser Größe: Es ist 6 Punkte hoch, eine Spalte ist einen Punkt breit."""
    return max(1, int(round(float(breite) / max(1, hoehe) * BILD_HOEHE / 2.0)))


def bild_dauer(spalten):
    """Sendezeit eines Rasters mit so vielen Spalten (Sekunden)."""
    return (int(spalten) + 6) / SPALTEN


def schwelle_von(grau):
    """Helligkeit, die Dunkel von Hell am besten trennt (Verfahren nach Otsu), 1 … 254."""
    g = np.clip(np.asarray(grau, dtype=np.float64), 0, 255).reshape(-1)
    h = np.bincount(g.astype(np.int64), minlength=256).astype(np.float64)
    if h.sum() == 0:
        return 128
    w = np.cumsum(h)
    m = np.cumsum(h * np.arange(256))
    gesamt, summe = w[-1], m[-1]
    with np.errstate(divide="ignore", invalid="ignore"):
        zw = (summe * w - m * gesamt) ** 2 / (w * (gesamt - w))
    zw[~np.isfinite(zw)] = -1.0
    return int(max(1, min(254, int(np.argmax(zw)) + 1)))


def kurze_weg(r):
    """Kein Element kürzer als ein Punkt: ein einzelner Halbpunkt „an“ wird auf zwei verlängert (innerhalb des Bildes),
    eine Lücke von einem Halbpunkt geschlossen. r: Feld Spalten × 14."""
    r = np.array(r, dtype=np.uint8).reshape(-1, HALB)
    unten, oben = 1, BILD_HOEHE                     # Halbpunkte 1 … 12 gehören dem Bild
    for s in r:
        for h in range(unten, oben + 1):
            if s[h] and not s[h - 1] and not s[h + 1]:
                s[h + 1 if h < oben else h - 1] = 1
        for h in range(unten + 1, oben):
            if not s[h] and s[h - 1] and s[h + 1]:
                s[h] = 1
    return r


def bild_raster(grau, schwelle=None, umkehren=False):
    """Bild → Raster (Spalten × 14 Halbpunkte, 1 = Ton an). grau: Feld mit BILD_HOEHE Zeilen (Zeile 0 = oben) und
    so vielen Spalten, wie gesendet werden; Helligkeit 0 … 255. Dunkel wird geschrieben – mit umkehren das Helle."""
    g = np.asarray(grau, dtype=np.float32)
    if g.ndim != 2 or g.shape[0] != BILD_HOEHE:
        raise ValueError("Bild muss %d Zeilen haben" % BILD_HOEHE)
    s = schwelle_von(g) if schwelle is None else float(schwelle)
    an = (g < s) != bool(umkehren)
    r = np.zeros((g.shape[1], HALB), dtype=np.uint8)
    r[:, 1:1 + BILD_HOEHE] = an[::-1, :].T          # die Spalte läuft von unten nach oben
    return kurze_weg(r)


def mit_text(r, text):
    """Raster, dahinter (nach drei leeren Spalten) ein Text in Schrift – z. B. „DE“ und das Rufzeichen."""
    t = raster(text)
    if not len(t):
        return np.asarray(r, dtype=np.uint8).reshape(-1, HALB)
    return np.concatenate([np.asarray(r, dtype=np.uint8).reshape(-1, HALB), np.zeros((3, HALB), np.uint8), t])


def raster_welle(r, f0, rate=RATE_TX):
    """Sendesignal: der Ton f0, im Takt des Rasters getastet. Die Flanken sind weich (4 ms), damit das Signal
    schmal bleibt. Vorweg und danach drei leere Spalten."""
    r = np.asarray(r, dtype=np.uint8).reshape(-1, HALB)
    halb = np.concatenate([np.zeros(3 * HALB, np.uint8), r.reshape(-1), np.zeros(3 * HALB, np.uint8)])
    grenzen = np.round(np.arange(len(halb) + 1) * (rate / TAKT)).astype(int)
    huelle = np.repeat(halb.astype(np.float32), np.diff(grenzen))
    n = max(3, int(round(0.004 * rate)))
    fenster = np.hanning(n + 2)[1:-1]
    huelle = np.convolve(huelle, fenster / fenster.sum(), mode="same")
    t = np.arange(len(huelle))
    return (huelle * np.sin(2 * np.pi * f0 / rate * t)).astype(np.float32)


# --------------------------------------------------------------------------- Empfang
def _tiefpass(grenze, rate, laenge):
    n = np.arange(laenge) - (laenge - 1) / 2.0
    h = np.sinc(2.0 * grenze / rate * n) * np.blackman(laenge)
    return (h / h.sum()).astype(np.float64)


class HellEmpfang:
    """Feld-Hell-Empfänger für ein Signal. f: Frequenz des Tons (Hz).

    Weg: Ton → herabmischen → Tiefpass (200 Hz breit) → Betrag (Helligkeit) → 28 Werte je Spalte.
    Die Helligkeit wird auf den Bereich zwischen Rauschen und Signalspitze gespreizt. guete (0–100) sagt, wie weit
    die Leistung im schmalen Filter über dem Rauschen daneben liegt (breites Filter); liegt sie unter der
    Rauschsperre, wird nichts geschrieben. Öffnet die Sperre, kommen die letzten anderthalb Sekunden nach –
    so fehlt der Anfang einer Sendung nicht."""
    UNTER = 6                       # 12000 Hz → 2000 Hz
    RATE = RATE_RX // UNTER
    STUECK = 114                    # Verarbeitung in Stücken von rund einer Spalte (2000 / 17,5)

    def __init__(self, f=1000.0, nachziehen=True, sperre=30):
        self.f_soll = float(f)
        self.f = float(f)
        self.nachziehen = bool(nachziehen)
        self.sperre = int(sperre)
        self.guete = 0.0
        self._phase = 0.0
        self._rest = np.zeros(0, np.float64)            # Abtastwerte, die noch keine volle Sechsergruppe füllen
        self._filter = _tiefpass(BREITE / 2.0, self.RATE, 127)
        self._weit = _tiefpass(WEIT / 2.0, self.RATE, 127)              # gleiche Länge: beide Zweige laufen zeitgleich
        self._fz = np.zeros(len(self._filter) - 1, np.complex128)
        # Rauschen allein: Leistung schmal / Leistung breit = Verhältnis der Filter (Summe der Quadrate)
        self._anteil = float(np.sum(self._filter ** 2) / np.sum(self._weit ** 2))
        self._fenster = []                              # je Stück: Zahl der Werte, Leistung schmal, Leistung breit
        self._stau = []                                 # Spalten bei geschlossener Sperre (die letzten anderthalb Sekunden)
        self._letzt = 0.0                               # letzter Betrag des vorigen Stücks (zum Zwischenrechnen)
        self._zletzt = 0j
        self._stelle = 0.0                              # Ort der nächsten Abtastung im Betrag (in 2000-Hz-Schritten)
        self._spalte = []                               # angefangene Spalte
        self._spitze = 1e-9
        self._boden = 0.0
        self._offen = 0                                 # Spalten, die nach dem Ende des Signals noch geschrieben werden
        self._anlauf = 0                                # Spalten, die nach dem Öffnen der Sperre noch gesammelt werden

    def frequenz(self, f):
        if abs(float(f) - self.f_soll) > 0.5:
            self.f_soll = self.f = float(f)

    def ton(self, x):
        """Neue Abtastwerte → Feld neuer Spalten (n × ZEILEN, uint8); leer, wenn nichts zu schreiben ist."""
        x = np.concatenate([self._rest, np.asarray(x, dtype=np.float64) / 32768.0])
        n = len(x) // self.UNTER * self.UNTER
        self._rest = x[n:]
        if n == 0:
            return np.zeros((0, ZEILEN), np.uint8)
        x = x[:n]
        w = 2 * np.pi * self.f / RATE_RX
        z = x * np.exp(-1j * (self._phase + w * np.arange(n)))
        self._phase = (self._phase + w * n) % (2 * np.pi)
        z = z.reshape(-1, self.UNTER).mean(axis=1)                      # auf 2000 Hz
        zz = np.concatenate([self._fz, z])
        z = np.convolve(zz, self._filter, mode="valid")
        zw = np.convolve(zz, self._weit, mode="valid")
        self._fz = zz[-(len(self._filter) - 1):]
        a = np.abs(z)
        # In Stücken von der Länge einer Spalte weiter: so hängt nichts davon ab, wie der Ton gestückelt ankommt,
        # und die Güte läuft den Spalten nicht voraus.
        fertig = []
        for k in range(0, len(a), self.STUECK):
            fertig += self._stueck(a[k:k + self.STUECK], zw[k:k + self.STUECK])
        if not fertig:
            return np.zeros((0, ZEILEN), np.uint8)
        return np.array(fertig, dtype=np.uint8)

    def _stueck(self, a, zw):
        self._guete(a, zw)
        self._frequenz_nachziehen(zw, a)
        self._zletzt = zw[-1]
        # 28 Werte je Spalte: Betrag an gleichmäßig verteilten Stellen (zwischen den Abtastwerten gerechnet)
        schritt = self.RATE / (SPALTEN * ZEILEN)
        aa = np.concatenate([[self._letzt], a])                         # aa[0] ist der letzte Wert des vorigen Stücks
        stellen = np.arange(self._stelle, len(a) + 1e-9, schritt)
        stellen = stellen[stellen <= len(a)]
        werte = np.interp(stellen, np.arange(len(aa)), aa)
        self._stelle = (stellen[-1] + schritt - len(a)) if len(stellen) else self._stelle - len(a)
        self._letzt = a[-1]
        fertig = []
        for v in werte:
            self._spalte.append(v)
            if len(self._spalte) == ZEILEN:
                fertig += self._schreiben(np.array(self._spalte))
                self._spalte = []
        return fertig

    def _guete(self, a, zw):
        """Leistung im schmalen Filter gegen das Rauschen daneben. Rauschen allein: 0 dB. Ein getastetes Signal
        hebt die Leistung im schmalen Filter, daneben ändert sich nichts."""
        self._fenster.append((len(a), float(np.sum(a ** 2)), float(np.sum(np.abs(zw) ** 2))))
        while len(self._fenster) > 1 and sum(x[0] for x in self._fenster[1:]) >= self.RATE:
            self._fenster.pop(0)                                        # Mittel über die letzte Sekunde
        n = float(sum(x[0] for x in self._fenster))
        if n < 0.8 * self.RATE:                                         # erst messen, wenn das Fenster gefüllt ist
            self.guete = 0.0
            return
        ps, pw = sum(x[1] for x in self._fenster) / n, sum(x[2] for x in self._fenster) / n
        still = 3e-12                                                   # Grundrauschen der 16-Bit-Abtastung
        daneben = max(pw - ps, 0.0) * self._anteil / (1.0 - self._anteil) + still
        db = 10 * np.log10((ps + still) / daneben)
        # 0,8 dB Abstand zum Rauschen (dort schwankt der Wert um ±0,3 dB); ab rund 6 dB voll
        self.guete = float(np.clip((db - 0.8) * 20.0, 0.0, 100.0))

    def _frequenz_nachziehen(self, zw, a):
        if not self.nachziehen or self.guete < max(40, self.sperre):
            return
        zz = np.concatenate([[self._zletzt], zw])
        stark = a > 0.5 * self._spitze                                  # nur bei getastetem Ton messen
        if stark.sum() < 8:
            return
        dreh = np.sum((zz[1:] * np.conj(zz[:-1]))[stark])
        ab = float(np.angle(dreh)) * self.RATE / (2 * np.pi)
        self.f = float(np.clip(self.f + 0.03 * ab, self.f_soll - 50.0, self.f_soll + 50.0))

    def _schwaerze(self, s):
        """Helligkeit einer Spalte → Schwärze 0…255, gespreizt zwischen Rauschen und Signalspitze."""
        unten = min(1.6 * self._boden, 0.5 * self._spitze)
        v = np.clip((s - unten) / max(self._spitze - unten, 1e-12), 0.0, 1.0)
        return np.round(255.0 * v ** 0.8)

    def _schreiben(self, s):
        """Eine Spalte Helligkeit verarbeiten. Liefert die Spalten, die jetzt zu schreiben sind: keine bei
        geschlossener Rauschsperre, mehrere, wenn sie gerade aufgeht (Nachtrag)."""
        tief, hoch = np.percentile(s, [30, 100])
        self._spitze = max(hoch, self._spitze * 0.985)
        self._boden += 0.1 * (tief - self._boden) if self._boden else tief
        if self.sperre <= 0:
            return [self._schwaerze(s)]
        if self.guete >= self.sperre:
            if self._offen <= 0:
                self._anlauf = 3                                        # geht gerade auf: erst die Spitze des Signals abwarten
            self._offen = 18                                            # rund eine Sekunde nachlaufen
        elif self._offen > 0:
            self._offen -= 1
        if self._offen <= 0:
            self._anlauf = 0
            self._stau = (self._stau + [s])[-26:]                       # roh aufheben: die letzten anderthalb Sekunden
            return []
        if self._anlauf > 0:
            self._anlauf -= 1
            self._stau.append(s)
            return []
        if not self._stau:
            return [self._schwaerze(s)]
        # Die Sperre geht auf: nachtragen, was seit dem Beginn der Sendung liegen blieb – mit der Helligkeit von
        # jetzt (das Signal bestimmt die Spreizung, nicht mehr das Rauschen davor) und ohne das Rauschen davor.
        stau, self._stau = self._stau + [s], []
        erste = next((i for i, x in enumerate(stau) if x.max() >= 0.5 * self._spitze), len(stau) - 1)
        return [self._schwaerze(x) for x in stau[max(0, erste - 2):]]
