# -*- coding: utf-8 -*-
"""Drittes Leseverfahren: wahrscheinlichste Folge von Punkten, Strichen und Pausen (Viterbi über Abschnitte).
Statt jeden Augenblick einzeln an einer Schwelle zu entscheiden, wird ein ganzes Stück Signal betrachtet: jede
denkbare Zerlegung in Punkt/Strich/Pausen bekommt eine Bewertung aus dem Pegelverlauf und aus den Längen, die
zum Tempo passen – die beste gewinnt. Ein schwacher Punkt zwischen klaren Zeichen bleibt so erhalten, ein kurzer
Einbruch zerlegt keinen Strich."""
import math

import numpy as np

import cwk_morse

FS = 250.0                     # Abtastungen der Hüllkurve je Sekunde
# Abschnittsarten: Länge in Punktlängen (Mitte, Streuung, kürzeste, längste)
ARTEN = {"punkt": (1.0, 0.30, 0.40, 1.80), "strich": (3.0, 0.55, 1.90, 4.60),
         "p1": (1.0, 0.35, 0.35, 1.95), "p3": (3.3, 1.00, 2.00, 5.20)}
WORT_AB = 5.2                  # ab so vielen Punktlängen ist eine Pause eine Wortpause (beliebig lang)
LLR_GRENZE = 6.0
STILLE_SIGMA = 4.0             # ein Zeichen, das nirgends so viele σ erreicht, ist Rauschen
BODEN = 4.5                    # der Signalpegel gilt nie als kleiner als so viele σ des Rauschens


def _tabelle():
    for name in ("CODE", "MORSE", "ZEICHEN", "TABELLE"):
        t = getattr(cwk_morse, name, None)
        if isinstance(t, dict) and "A" in t:
            return {v: k for k, v in t.items() if len(k) == 1 or k.startswith("<")}
    return {}


RUECK = _tabelle()


GLATT_MS = 20.0


def huellkurve(x, hz, rate=12000):
    """Betrag des Signals bei hz, FS Werte je Sekunde. Geglättet über GLATT_MS (rund 50 Hz Bandbreite) – so schmal
    wie ein gutes CW-Filter, aber kurz genug für Punkte bis 40 WPM."""
    x = np.asarray(x, dtype=np.float64)
    n = int(rate / FS)
    t = np.arange(len(x)) / float(rate)
    z = x * np.exp(-2j * np.pi * hz * t)
    g = max(2, int(rate * GLATT_MS / 1000.0))
    z = np.convolve(z, np.ones(g) / g, mode="same")
    z = np.convolve(z, np.ones(g // 2) / (g // 2), mode="same")
    return np.abs(z[::n])


def _gleitend(a, breite, art):
    """Gleitendes Maximum oder Mittel über „breite“ Werte (mittig)."""
    b = max(1, int(breite))
    if art == "mittel":
        return np.convolve(np.pad(a, (b // 2, b - 1 - b // 2), mode="edge"), np.ones(b) / b, mode="valid")
    p = np.pad(a, (b // 2, b - 1 - b // 2), mode="edge")
    from numpy.lib.stride_tricks import sliding_window_view
    w = sliding_window_view(p, b)
    return w.max(axis=1) if art == "max" else np.percentile(w[::max(1, b // 50) or 1], 15, axis=1)


def llr(amp):
    """Je Abtastung: wie viel spricht für „Ton an“ (positiv) oder „aus“ (negativ). Der Signalpegel wird örtlich
    geschätzt (gleitendes Maximum über 0,7 s), das Rauschen aus den leisen Stellen."""
    amp = np.asarray(amp, dtype=np.float64)
    sigma = max(1e-9, float(np.percentile(amp, 20)) / 0.67)
    pegel = _gleitend(_gleitend(amp, 0.7 * FS, "max"), 0.4 * FS, "mittel")
    pegel = np.maximum(pegel, BODEN * sigma)
    l = (amp - 0.5 * pegel) * pegel / (sigma * sigma)
    l = l / np.maximum(1.0, pegel / (2.5 * sigma))             # starke Signale nicht überbewerten
    return np.clip(l, -LLR_GRENZE, LLR_GRENZE), pegel, sigma


def lesen(l, wpm, arten=None, wort_ab=None):
    """Beste Zerlegung für dieses Tempo. Rückgabe (Bewertung, [(Art, Beginn, Ende)]).
    arten/wort_ab: Längen dieser Handschrift aus einer früheren Lesung (sonst die Regel 1 : 3 : 1 : 3 : 7)."""
    D = 1.2 / wpm * FS
    arten = arten or ARTEN
    wort_ab = wort_ab or WORT_AB
    n = len(l)
    cum = np.concatenate(([0.0], np.cumsum(l)))
    NEG = -1e18
    sm = np.full(n + 1, NEG)             # beste Bewertung, wenn bei t ein Ton endet
    sg = np.full(n + 1, NEG)             # … wenn bei t eine Pause endet
    sg[0] = 0.0
    bm = np.zeros((n + 1, 2), dtype=np.int32)    # Rückweg: (Art, Dauer)
    bg = np.zeros((n + 1, 2), dtype=np.int32)
    ruhe = NEG                           # Wortpause/Stille, die bis t reicht
    ruhe_ab = np.zeros(n + 1, dtype=np.int32)
    ruhe_w = np.full(n + 1, NEG)
    art_nr = {"punkt": 0, "strich": 1, "p1": 2, "p3": 3}
    tab = {}
    for name, (mu, s, a, b) in arten.items():
        d = np.arange(max(1, int(round(a * D))), max(2, int(round(b * D))) + 1)
        lp = -0.5 * ((d - mu * D) / (s * D)) ** 2 - math.log(s * D)
        tab[name] = (d, lp)
    w0 = max(2, int(round(wort_ab * D)))
    start_ruhe = 0.0                     # am Anfang ist Stille
    r_wert, r_ab = 0.0, 0
    for t in range(1, n + 1):
        # Stille läuft weiter oder beginnt nach einem Ton (mindestens w0 lang)
        r_wert = r_wert - l[t - 1]
        if t - w0 >= 0 and sm[t - w0] > NEG / 2:
            neu = sm[t - w0] - (cum[t] - cum[t - w0]) - 1.0
            if neu > r_wert:
                r_wert, r_ab = neu, t - w0
        ruhe_w[t], ruhe_ab[t] = r_wert, r_ab
        # Ton endet bei t
        best, ba, bd = NEG, 0, 0
        for name in ("punkt", "strich"):
            d, lp = tab[name]
            d = d[d <= t]
            if len(d) == 0:
                continue
            vor = np.maximum(sg[t - d], ruhe_w[t - d] if t - d[-1] >= 0 else NEG)
            w = vor + (cum[t] - cum[t - d]) + lp[:len(d)]
            i = int(np.argmax(w))
            if w[i] > best:
                best, ba, bd = w[i], art_nr[name], int(d[i])
        sm[t], bm[t] = best, (ba, bd)
        # Pause (Element- oder Zeichenpause) endet bei t
        best, ba, bd = NEG, 0, 0
        for name in ("p1", "p3"):
            d, lp = tab[name]
            d = d[d <= t]
            if len(d) == 0:
                continue
            w = sm[t - d] - (cum[t] - cum[t - d]) + lp[:len(d)]
            i = int(np.argmax(w))
            if w[i] > best:
                best, ba, bd = w[i], art_nr[name], int(d[i])
        sg[t], bg[t] = best, (ba, bd)
    # Rückweg vom besten Ende
    enden = [(ruhe_w[n], "ruhe"), (sm[n], "ton"), (sg[n], "pause")]
    wert, zustand = max(enden, key=lambda e: e[0])
    t = n
    aus = []
    namen = ["punkt", "strich", "p1", "p3"]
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
            aus.append((namen[art], t - d, t))
            t -= d
            zustand = "pause" if sg[t] >= ruhe_w[t] else "ruhe"
        else:
            art, d = int(bg[t][0]), int(bg[t][1])
            if d <= 0:
                break
            aus.append((namen[art], t - d, t))
            t -= d
            zustand = "ton"
    aus.reverse()
    return float(wert), aus


def text_aus(folge):
    aus, z = [], ""
    def fertig():
        nonlocal z
        if z:
            aus.append(RUECK.get(z, "*"))
            z = ""
    for art, _a, _e in folge:
        if art == "punkt":
            z += "."
        elif art == "strich":
            z += "-"
        elif art == "p3":
            fertig()
        elif art == "wort":
            fertig()
            if aus and aus[-1] != " ":
                aus.append(" ")
    fertig()
    return "".join(aus).strip()


def llr_aus(amp, pegel, sigma):
    pegel = np.maximum(pegel, BODEN * sigma)
    l = (amp - 0.5 * pegel) * pegel / (sigma * sigma)
    l = l / np.maximum(1.0, pegel / (2.5 * sigma))
    return np.clip(l, -LLR_GRENZE, LLR_GRENZE)


def pegel_aus(amp, folge):
    """Pegelverlauf und Rauschen aus einer ersten Lesung: jeder gelesene Ton nennt seinen eigenen Pegel, dazwischen
    wird geradlinig verbunden – so folgt die Bewertung dem Schwund von Zeichen zu Zeichen."""
    orte, werte, leise = [], [], []
    for art, a, e in folge:
        if e - a < 2:
            continue
        if art in ("punkt", "strich"):
            k = max(1, (e - a) // 5)
            orte.append(0.5 * (a + e))
            werte.append(float(np.median(amp[a + k:e - k]) if e - a - 2 * k >= 1 else np.max(amp[a:e])))
        elif e - a >= 6:
            k = (e - a) // 4
            leise.append(amp[a + k:e - k])
    if len(orte) < 3:
        return None, None
    w = np.array(werte)
    if len(w) >= 5:                                           # Ausreißer glätten (Median über 3 Töne)
        w = np.array([np.median(w[max(0, i - 1):i + 2]) for i in range(len(w))])
    pegel = np.interp(np.arange(len(amp)), np.array(orte), w)
    sigma = float(np.median(np.concatenate(leise))) / 1.18 if leise else None
    return pegel, sigma


def handschrift(folge, D, vorrat=None):
    """Längen, wie dieser Funker sie wirklich gibt (in Punktlängen D): Mitte je Abschnittsart aus der ersten Lesung.
    Wer weite Zeichenabstände gibt, bekommt sie zugestanden – die Wortpause beginnt dann entsprechend später."""
    dauer = {}
    for art, a, e in folge:
        dauer.setdefault(art, []).append((e - a) / D)
    if vorrat is not None:                                    # laufender Betrieb: Längen aus früheren Fenstern dazu
        for art, d in dauer.items():
            if art in ARTEN:
                vorrat.setdefault(art, [])
                vorrat[art] = (vorrat[art] + d)[-80:]
        dauer = vorrat
    arten = dict(ARTEN)
    for name, (mu, s_, a, b) in ARTEN.items():
        d = dauer.get(name, [])
        if len(d) >= 5:
            m = float(np.median(d))
            m = min(max(m, 0.7 * mu), 1.6 * mu)
            arten[name] = (m, s_ * max(1.0, m / mu), a * min(1.0, m / mu), b * max(1.0, m / mu))
    # Punkt und Strich dürfen sich nicht überlappen, Element- und Zeichenpause auch nicht
    g = 0.5 * (arten["punkt"][0] + arten["strich"][0])
    arten["punkt"] = arten["punkt"][:3] + (min(arten["punkt"][3], g),)
    arten["strich"] = arten["strich"][:2] + (max(arten["strich"][2], g), arten["strich"][3])
    g = 0.5 * (arten["p1"][0] + arten["p3"][0])
    arten["p1"] = arten["p1"][:3] + (min(arten["p1"][3], g),)
    arten["p3"] = arten["p3"][:2] + (max(arten["p3"][2], g), arten["p3"][3])
    return arten, max(WORT_AB, arten["p3"][3])


def dekodieren(x, hz, wpm, rate=12000, suche=(0.92, 1.0, 1.08), durchgaenge=2):
    """Text aus Tonaufnahme x bei Tonhöhe hz; wpm ist ein Anhalt, das genaue Tempo wird in der Nähe gesucht.
    Nach der ersten Lesung wird der Pegel aus den gelesenen Tönen selbst bestimmt und noch einmal gelesen."""
    amp = huellkurve(x, hz, rate)
    l, _pegel, sigma = llr(amp)
    best = None
    for f in suche:
        w, folge = lesen(l, wpm * f)
        w /= max(1, len(folge))                               # je Abschnitt – sonst gewinnt immer das schnellere Tempo
        if best is None or w > best[0]:
            best = (w, folge, wpm * f)
    folge, tempo = best[1], best[2]
    for _ in range(durchgaenge):
        pegel, s2 = pegel_aus(amp, folge)
        if pegel is None:
            break
        arten, wort_ab = handschrift(folge, 1.2 / tempo * FS)
        _w, folge = lesen(llr_aus(amp, pegel, max(1e-9, s2 or sigma)), tempo, arten, wort_ab)
    return text_aus(folge), tempo


def zeichen_aus(folge):
    """Zeichen mit ihren Zeiten: [(Zeichen oder " ", Beginn, Ende)] – ein Leerzeichen steht für eine Wortpause."""
    aus, z, a0 = [], "", None
    def fertig(ende):
        nonlocal z, a0
        if z:
            aus.append((RUECK.get(z, "*"), a0, ende))
        z, a0 = "", None
    letztes = 0
    for art, a, e in folge:
        if art in ("punkt", "strich"):
            if a0 is None:
                a0 = a
            z += "." if art == "punkt" else "-"
            letztes = e
        elif art == "p3":
            fertig(letztes)
        elif art == "wort":
            fertig(letztes)
            if aus and aus[-1][0] != " ":
                aus.append((" ", a, e))
    fertig(letztes)
    return aus


class Mitleser:
    """Das Abschnitts-Viterbi-Verfahren im laufenden Betrieb: liest alle TAKT Sekunden die letzten FENSTER Sekunden
    und gibt die Zeichen frei, die mindestens RAND Sekunden zurückliegen (davor kann sich die Lesung noch ändern).
    Reine Rechnung; wer sie aufruft, entscheidet, in welchem Thread."""
    FENSTER = 8.0
    TAKT = 1.5
    RAND = 1.2

    def __init__(self, rate=12000):
        self.rate = rate
        self.neu()

    def neu(self):
        self.stuecke = []                # Ton der letzten FENSTER Sekunden
        self.laenge = 0                  # … Abtastwerte darin
        self.gesamt = 0                  # Abtastwerte seit neu()
        self.fertig_bis = 0              # bis zu diesem Abtastwert ist der Text freigegeben
        self.seit = 0                    # Abtastwerte seit der letzten Lesung
        self.hz = None
        self.vorrat = {}                 # Längen dieser Handschrift aus den bisherigen Fenstern

    def ton(self, x):
        x = np.asarray(x)
        self.stuecke.append(x)
        self.laenge += len(x)
        self.gesamt += len(x)
        self.seit += len(x)
        grenze = int(self.FENSTER * self.rate)
        while self.stuecke and self.laenge - len(self.stuecke[0]) >= grenze:
            self.laenge -= len(self.stuecke.pop(0))

    def faellig(self):
        return self.seit >= self.TAKT * self.rate and self.laenge >= 2.5 * self.rate

    def bild(self):
        """Momentaufnahme für eine Lesung (darf danach in einem anderen Thread gerechnet werden)."""
        self.seit = 0
        return np.concatenate(self.stuecke), self.gesamt - self.laenge

    def lesen(self, x, anfang, hz, wpm, alles=False):
        """Zeichen dieser Momentaufnahme, die jetzt freigegeben werden. alles=True: auch den Rand (Schluss)."""
        skala = self.rate / FS
        amp = huellkurve(x, hz, self.rate)
        l, _p, sigma = llr(amp)
        _w, folge = lesen(l, wpm)
        pegel, s2 = pegel_aus(amp, folge)
        rausch = max(1e-9, s2 or 0.0, sigma)                # aus den Pausen und aus den leisesten Stellen: der größere Wert
        if pegel is not None:
            arten, wort_ab = handschrift(folge, 1.2 / wpm * FS, self.vorrat)
            _w, folge = lesen(llr_aus(amp, pegel, max(1e-9, s2 or sigma)), wpm, arten, wort_ab)
        ende = anfang + len(x)
        bis = ende if alles else ende - int(self.RAND * self.rate)
        aus = ""
        for z, a, e in zeichen_aus(folge):
            a_abs, e_abs = anfang + int(a * skala), anfang + int(e * skala)
            if e_abs > bis:
                break
            if a_abs < self.fertig_bis - int(0.02 * self.rate):
                continue
            if z != " " and float(np.max(amp[a:max(a + 1, e)])) < STILLE_SIGMA * rausch:
                continue                          # nur ein Buckel im Rauschen, kein Zeichen
            if z == " ":
                if aus and not aus.endswith(" "):
                    aus += " "
                elif not aus:
                    aus = " "
                self.fertig_bis = max(self.fertig_bis, min(e_abs, bis))
                continue
            if a_abs < anfang + int(0.25 * self.rate) and anfang > 0 and self.fertig_bis <= anfang:
                continue                          # am linken Rand angeschnittenes Zeichen
            aus += z
            self.fertig_bis = e_abs
        return aus
