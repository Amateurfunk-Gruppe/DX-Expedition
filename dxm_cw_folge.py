# -*- coding: utf-8 -*-
"""Lesen als wahrscheinlichste Folge: drittes Leseverfahren des CW-Empfangs, gedacht für Schwund.

Der eigene Decoder entscheidet jeden Augenblick an einer Schwelle, ob der Ton an ist. Sinkt das Signal im Schwund
unter die Schwelle, fehlt ein Punkt oder ein Strich zerfällt – und damit kippt das ganze Zeichen. Hier wird ein ganzes
Stück Signal auf einmal betrachtet: Jede denkbare Zerlegung in Punkt, Strich und Pausen bekommt eine Bewertung, und die
beste gewinnt. In die Bewertung geht ein,
  * wie gut der Pegel jedes Augenblicks zu „Ton an“ oder „Ton aus“ passt – gemessen am Pegel der Station an dieser
    Stelle (er wird dem Schwund nachgeführt) und am Rauschen (es wird neben dem Ton gemessen, nicht in den Pausen),
  * wie gut die Längen zum Tempo passen (Punkt 1, Strich 3, Pausen 1 und 3 Einheiten, Wortpause länger).
Ein schwacher Punkt zwischen klaren Zeichen bleibt so erhalten, ein kurzer Einbruch zerlegt keinen Strich.

Die Rechnung nach Abschnitten (lesen) und die Anpassung an die Handschrift stammen aus der CW-Konsole (drittes
Leseverfahren dort). Neu sind das auf das Tempo abgestimmte Filter, das Rauschen neben dem Ton, die Bewertung nach
der Verteilung des Pegels mit und ohne Ton (statt einer Näherung), die Gewichtung nach der Zahl wirklich unabhängiger
Messwerte und die Freigabe eines Zeichens nach seiner Bewertung.

Eingang ist das Basisband des Decoders (komplex, Ton bei 0 Hz, 500 Werte je Sekunde)."""
import math

import numpy as np

import dxm_cw_morse

FS = 250.0                     # Werte je Sekunde, auf denen gelesen wird
FILTER_ANTEIL = 0.7            # Filterlänge als Teil der Punktlänge …
FILTER_MAX = 0.06              # … höchstens so viele Sekunden (länger verträgt keine Tonhöhe, die etwas daneben liegt)
BODEN = 3.6                    # der Pegel der Station gilt nie als kleiner als so viele σ des Rauschens
GRENZE = 12.0                  # Bewertung eines unabhängigen Messwerts höchstens ± so viel
PEGEL_FENSTER = 0.7            # erster Durchgang: Pegel der Station aus so vielen Sekunden ringsum …
PEGEL_ANTEIL = 88.0            # … als dieser Prozentwert (über den Pausen, unter den Rauschspitzen)
BEGINN = 2.5                   # Abzug für den Anfang einer Durchgabe aus der Stille (sonst entstehen Zeichen aus Rauschen)
ZEICHEN_MIN = 2.0              # ein Zeichen zählt nur, wenn seine Töne zusammen mindestens so viel Bewertung haben …
ELEMENT_MIN = 0.8              # … und im Mittel je Ton so viel
# Abschnittsarten: Länge in Punktlängen (Mitte, Streuung, kürzeste, längste)
ARTEN = {"punkt": (1.0, 0.30, 0.40, 1.80), "strich": (3.0, 0.55, 1.90, 4.60),
         "p1": (1.0, 0.35, 0.35, 1.95), "p3": (3.3, 1.00, 2.00, 5.20)}
WORT_AB = 5.2                  # ab so vielen Punktlängen ist eine Pause eine Wortpause (beliebig lang)
_NAMEN = ["punkt", "strich", "p1", "p3"]
_NR = {n: i for i, n in enumerate(_NAMEN)}
RUECK = {v: k for k, v in dxm_cw_morse.ZEICHEN.items() if len(k) == 1}
for _k, _v in getattr(dxm_cw_morse, "BETRIEB", {}).items():
    RUECK.setdefault(_v, _k)
RUECK["-...-"] = "="


def _log_i0(x):
    """ln I0(x) ohne Überlauf."""
    x = np.asarray(x, dtype=np.float64)
    klein = np.minimum(x, 30.0)
    gross = np.maximum(x, 30.0)
    return np.where(x <= 30.0, np.log(np.i0(klein)), gross - 0.5 * np.log(2.0 * math.pi * gross) + 1.0 / (8.0 * gross))


def filter_laenge(u, fs):
    """Länge des Filters in Werten des Basisbands."""
    return max(2, int(round(min(FILTER_ANTEIL * u, FILTER_MAX) * fs)))


def pegel(z, fs, u):
    """Pegel hinter dem Filter (FS Werte je Sekunde), σ des Rauschens je Anteil (Real-/Imaginärteil) hinter demselben
    Filter – gemessen auf beiden Seiten neben dem Ton, es gilt die ruhigere –, der Anteil eines unabhängigen Messwerts,
    der auf einen Wert entfällt, und der Versatz des ersten Werts in Werten des Basisbands."""
    z = np.asarray(z, dtype=np.complex128)
    L = filter_laenge(u, fs)
    schritt = max(1, int(round(fs / FS)))

    def mittel(v):
        c = np.concatenate(([0j], np.cumsum(v)))
        return np.abs(c[L:] - c[:-L]) / L

    a = mittel(z)
    k = np.arange(len(z))
    seiten = []
    for vz in (1.0, -1.0):
        dreh = np.exp(vz * 2j * math.pi * (2.0 / L) * k)          # zweite Nullstelle des Filters: dort steht nichts vom Ton
        seiten.append(float(np.median(mittel(z * dreh))) / 1.1774)
    sigma = max(1e-12, min(seiten))
    return a[::schritt], sigma, min(1.0, schritt / float(L)), (L - 1) / 2.0


def gleit_prozent(a, breite, prozent):
    b = max(3, int(breite)) | 1
    p = np.pad(a, b // 2, mode="edge")
    w = np.lib.stride_tricks.sliding_window_view(p, b)
    return np.percentile(w, prozent, axis=1)


def gleit_mittel(a, breite):
    b = max(1, int(breite)) | 1
    return np.convolve(np.pad(a, b // 2, mode="edge"), np.ones(b) / b, mode="valid")


def pegel_erst(a, sigma):
    """Pegel der Station im ersten Durchgang: ein hoher Prozentwert der Umgebung, geglättet."""
    hoch = gleit_prozent(a, PEGEL_FENSTER * FS, PEGEL_ANTEIL)
    return gleit_mittel(hoch, 0.4 * PEGEL_FENSTER * FS)


def bewertung(a, stark, sigma, frei):
    """Je Wert: wie viel spricht für „Ton an“ (positiv) oder „aus“ (negativ). a: Pegel, stark: Pegel der Station an
    dieser Stelle, sigma: Rauschen, frei: Anteil eines unabhängigen Messwerts je Wert."""
    A = np.maximum(np.asarray(stark, dtype=np.float64), BODEN * sigma)
    s2 = sigma * sigma
    l = -A * A / (2.0 * s2) + _log_i0(a * A / s2)
    return frei * np.clip(l, -GRENZE, GRENZE)


def lesen(l, D, arten=None, wort_ab=None):
    """Beste Zerlegung. l: Bewertung je Wert, D: Werte je Punktlänge. Rückgabe (Wert, [(Art, Beginn, Ende)]).
    arten/wort_ab: Längen dieser Handschrift aus einer früheren Lesung (sonst die Regel 1 : 3 : 1 : 3 : 7)."""
    arten = arten or ARTEN
    wort_ab = wort_ab or WORT_AB
    n = len(l)
    cum = np.concatenate(([0.0], np.cumsum(l)))
    NEG = -1e18
    sm = np.full(n + 1, NEG)             # beste Bewertung, wenn bei t ein Ton endet
    sg = np.full(n + 1, NEG)             # … wenn bei t eine Pause im Zeichen oder zwischen Zeichen endet
    sg[0] = 0.0
    bm = np.zeros((n + 1, 2), dtype=np.int32)    # Rückweg: (Art, Dauer)
    bg = np.zeros((n + 1, 2), dtype=np.int32)
    ruhe_ab = np.zeros(n + 1, dtype=np.int32)
    ruhe_w = np.full(n + 1, NEG)         # Wortpause oder Stille, die bis t reicht
    tab = {}
    for name, (mu, s, a, b) in arten.items():
        d = np.arange(max(1, int(round(a * D))), max(2, int(round(b * D))) + 1)
        tab[name] = (d, -0.5 * ((d - mu * D) / (s * D)) ** 2 - math.log(s * D))
    w0 = max(2, int(round(wort_ab * D)))
    r_wert, r_ab = 0.0, 0                # am Anfang ist Stille
    ruhe_w[0] = 0.0
    for t in range(1, n + 1):
        # Stille läuft weiter oder beginnt nach einem Ton (mindestens w0 lang)
        r_wert = r_wert - l[t - 1]
        if t - w0 >= 0 and sm[t - w0] > NEG / 2:
            neu = sm[t - w0] - (cum[t] - cum[t - w0])
            if neu > r_wert:
                r_wert, r_ab = neu, t - w0
        ruhe_w[t], ruhe_ab[t] = r_wert, r_ab
        # Ton endet bei t: davor eine Pause oder Stille (der Beginn aus der Stille kostet BEGINN)
        best, ba, bd = NEG, 0, 0
        for name in ("punkt", "strich"):
            d, lp = tab[name]
            d = d[d <= t]
            if not len(d):
                continue
            w = np.maximum(sg[t - d], ruhe_w[t - d] - BEGINN) + (cum[t] - cum[t - d]) + lp[:len(d)]
            i = int(np.argmax(w))
            if w[i] > best:
                best, ba, bd = w[i], _NR[name], int(d[i])
        sm[t], bm[t] = best, (ba, bd)
        # Pause im Zeichen oder zwischen Zeichen endet bei t
        best, ba, bd = NEG, 0, 0
        for name in ("p1", "p3"):
            d, lp = tab[name]
            d = d[d <= t]
            if not len(d):
                continue
            w = sm[t - d] - (cum[t] - cum[t - d]) + lp[:len(d)]
            i = int(np.argmax(w))
            if w[i] > best:
                best, ba, bd = w[i], _NR[name], int(d[i])
        sg[t], bg[t] = best, (ba, bd)
    wert, zustand = max(((ruhe_w[n], "ruhe"), (sm[n], "ton"), (sg[n], "pause")), key=lambda e: e[0])
    t = n
    aus = []
    while t > 0:
        if zustand == "ruhe":
            a = int(ruhe_ab[t])
            aus.append(("wort", a, t))
            if a == 0:
                break
            t, zustand = a, "ton"
        elif zustand == "ton":
            art, d = int(bm[t][0]), int(bm[t][1])
            if d <= 0:
                break
            aus.append((_NAMEN[art], t - d, t))
            t -= d
            zustand = "pause" if sg[t] >= ruhe_w[t] - BEGINN else "ruhe"
        else:
            art, d = int(bg[t][0]), int(bg[t][1])
            if d <= 0:
                break
            aus.append((_NAMEN[art], t - d, t))
            t -= d
            zustand = "ton"
    aus.reverse()
    return float(wert), aus


def pegel_aus(a, folge):
    """Pegelverlauf der Station aus einer ersten Lesung: jeder gelesene Ton nennt seinen eigenen Pegel, dazwischen wird
    geradlinig verbunden – so folgt die Bewertung dem Schwund von Zeichen zu Zeichen. None, wenn zu wenig gelesen ist."""
    orte, werte = [], []
    for art, b, e in folge:
        if art in ("punkt", "strich") and e - b >= 2:
            k = max(1, (e - b) // 5)
            orte.append(0.5 * (b + e))
            werte.append(float(np.median(a[b + k:e - k]) if e - b - 2 * k >= 1 else np.max(a[b:e])))
    if len(orte) < 3:
        return None
    w = np.array(werte)
    if len(w) >= 5:                                           # Ausreißer glätten (Median über 3 Töne)
        w = np.array([np.median(w[max(0, i - 1):i + 2]) for i in range(len(w))])
    return np.interp(np.arange(len(a)), np.array(orte), w)


def handschrift(folge, D, vorrat=None):
    """Längen, wie dieser Funker sie wirklich gibt (in Punktlängen): Mitte je Abschnittsart aus der ersten Lesung.
    Wer weite Zeichenabstände gibt, bekommt sie zugestanden – die Wortpause beginnt dann entsprechend später."""
    dauer = {}
    for art, b, e in folge:
        dauer.setdefault(art, []).append((e - b) / D)
    if vorrat is not None:                                    # laufender Betrieb: Längen aus früheren Fenstern dazu
        for art, d in dauer.items():
            if art in ARTEN:
                vorrat[art] = (vorrat.get(art, []) + d)[-80:]
        dauer = vorrat
    arten = dict(ARTEN)
    for name, (mu, s_, a, b) in ARTEN.items():
        d = dauer.get(name, [])
        if len(d) >= 5:
            m = float(np.median(d))
            m = min(max(m, 0.7 * mu), 1.6 * mu)
            arten[name] = (m, s_ * max(1.0, m / mu), a * min(1.0, m / mu), b * max(1.0, m / mu))
    # Punkt und Strich dürfen sich nicht überlappen, Pause im Zeichen und Zeichenpause auch nicht
    g = 0.5 * (arten["punkt"][0] + arten["strich"][0])
    arten["punkt"] = arten["punkt"][:3] + (min(arten["punkt"][3], g),)
    arten["strich"] = arten["strich"][:2] + (max(arten["strich"][2], g), arten["strich"][3])
    g = 0.5 * (arten["p1"][0] + arten["p3"][0])
    arten["p1"] = arten["p1"][:3] + (min(arten["p1"][3], g),)
    arten["p3"] = arten["p3"][:2] + (max(arten["p3"][2], g), arten["p3"][3])
    return arten, max(WORT_AB, arten["p3"][3])


def zeichen_aus(folge, l):
    """Zeichen mit ihren Zeiten und ihrer Bewertung: [(Zeichen oder " ", Beginn, Ende, Bewertung der Töne, Töne)] –
    ein Leerzeichen steht für eine Wortpause."""
    cum = np.concatenate(([0.0], np.cumsum(l)))
    aus, z, a0, wert, letztes = [], "", None, 0.0, 0

    def fertig():
        nonlocal z, a0, wert
        if z:
            aus.append((RUECK.get(z, "*"), a0, letztes, wert, len(z)))
        z, a0, wert = "", None, 0.0

    for art, b, e in folge:
        if art in ("punkt", "strich"):
            if a0 is None:
                a0 = b
            z += "." if art == "punkt" else "-"
            wert += float(cum[e] - cum[b])
            letztes = e
        elif art == "p3":
            fertig()
        elif art == "wort":
            fertig()
            if aus and aus[-1][0] != " ":
                aus.append((" ", b, e, 0.0, 0))
    fertig()
    return aus


def zaehlt(wert, toene):
    """Trägt die Bewertung ein Zeichen? (sonst war es ein Buckel im Rauschen)"""
    return toene > 0 and wert >= ZEICHEN_MIN and wert >= ELEMENT_MIN * toene


def auswerten(z, fs, u, vorrat=None):
    """Ein Stück Basisband lesen. Rückgabe: ([(Zeichen, Beginn s, Ende s, zählt?)], Pegel, σ) – Zeiten ab dem ersten
    Wert von z."""
    a, sigma, frei, versatz = pegel(z, fs, u)
    if len(a) < 8:
        return [], a, sigma
    D = u * FS
    l = bewertung(a, pegel_erst(a, sigma), sigma, frei)
    _w, folge = lesen(l, D)
    stark = pegel_aus(a, folge)
    if stark is not None:
        arten, wort_ab = handschrift(folge, D, vorrat)
        l = bewertung(a, stark, sigma, frei)
        _w, folge = lesen(l, D, arten, wort_ab)
    t0 = versatz / fs
    return [(c, t0 + b / FS, t0 + e / FS, c == " " or zaehlt(w, n)) for c, b, e, w, n in zeichen_aus(folge, l)], a, sigma


class Leser:
    """Das Verfahren im laufenden Betrieb: liest alle TAKT Sekunden die letzten FENSTER Sekunden und gibt die Zeichen
    frei, die mindestens RAND Sekunden zurückliegen (davor kann sich die Lesung noch ändern)."""
    FENSTER = 8.0
    TAKT = 1.0
    RAND = 1.2

    def __init__(self, fs=500.0):
        self.fs = float(fs)
        self.neu()

    def neu(self):
        self.stuecke = []                # Basisband der letzten FENSTER Sekunden
        self.laenge = 0                  # … Werte darin
        self.gesamt = 0                  # Werte seit neu()
        self.fertig_bis = 0.0            # bis zu dieser Zeit (s seit neu()) ist der Text freigegeben
        self.seit = 0                    # Werte seit der letzten Lesung
        self.vorrat = {}                 # Längen dieser Handschrift aus den bisherigen Fenstern
        self.offen = False               # das zuletzt freigegebene Zeichen war kein Leerzeichen

    def dazu(self, z):
        z = np.asarray(z)
        self.stuecke.append(z)
        self.laenge += len(z)
        self.gesamt += len(z)
        self.seit += len(z)
        grenze = int(self.FENSTER * self.fs)
        while self.stuecke and self.laenge - len(self.stuecke[0]) >= grenze:
            self.laenge -= len(self.stuecke.pop(0))

    def faellig(self):
        return self.seit >= self.TAKT * self.fs and self.laenge >= 2.5 * self.fs

    def lesen(self, u, alles=False):
        """Neue Zeichen: [(Zeichen, Beginn, Ende)] mit Zeiten in s seit neu(). alles=True: auch der Rand (Schluss)."""
        self.seit = 0
        if not self.laenge:
            return []
        z = np.concatenate(self.stuecke)
        anfang = (self.gesamt - self.laenge) / self.fs
        zeichen, _a, _s = auswerten(z, self.fs, u, self.vorrat)
        ende = self.gesamt / self.fs
        bis = ende if alles else ende - self.RAND
        aus = []
        for c, b, e, gilt in zeichen:
            b, e = anfang + b, anfang + e
            if e > bis:
                break
            if b < self.fertig_bis - 0.02:
                continue
            if c == " ":
                if self.offen:
                    aus.append((" ", b, e))
                    self.offen = False
                self.fertig_bis = max(self.fertig_bis, min(e, bis))
                continue
            if b < anfang + 0.25 and anfang > 0 and self.fertig_bis <= anfang:
                continue                              # am linken Rand angeschnittenes Zeichen
            self.fertig_bis = e
            if gilt:
                aus.append((c, b, e))
                self.offen = True
        return aus
