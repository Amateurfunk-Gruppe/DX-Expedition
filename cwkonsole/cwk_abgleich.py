# -*- coding: utf-8 -*-
"""Abgleich eines Rufzeichens mit dem empfangenen Signal.

Der Decoder liest Zeichen für Zeichen und weiß nicht, welche Rufzeichen überhaupt in Frage kommen. Hier ist es
umgekehrt: Für ein bekanntes Rufzeichen (aus dem RBN nahe der Frequenz, dem Logbuch, dem Empfang) wird die
Soll-Tastung gebildet und mit dem Pegelverlauf des Signals verglichen. Das ganze Rufzeichen zählt als ein Stück –
ein Punkt, der im Schwund untergeht, kippt dann kein Zeichen, sondern senkt nur die Übereinstimmung ein wenig.
So lässt sich sagen, welches von mehreren ähnlichen Rufzeichen am besten zu dem passt, was wirklich gesendet wurde."""
import numpy as np
import cwk_morse

DEHNUNG = (0.85, 0.9, 0.94, 0.97, 1.0, 1.03, 1.06, 1.1, 1.15)     # Tempo der Station gegenüber der Schätzung


def ausgleichen(pegel, fs):
    """Schwund ausgleichen: den Pegel auf seinen Verlauf beziehen (gleitender Höchstwert über 0,5 s, geglättet),
    nach unten begrenzt durch das Rauschen – sonst würde in einer Pause das Rauschen zum „Signal“."""
    e = np.asarray(pegel, dtype=float)
    if len(e) < 8:
        return e
    k = max(3, int(0.5 * fs)) | 1
    rand = np.pad(e, k // 2, mode="edge")
    hoch = np.lib.stride_tricks.sliding_window_view(rand, k).max(axis=1)
    g = max(3, int(0.3 * fs)) | 1
    hoch = np.convolve(np.pad(hoch, g // 2, mode="edge"), np.ones(g) / g, mode="valid")
    boden = float(np.percentile(e, 20))
    return np.sqrt(np.minimum(e / np.maximum(hoch, 2.5 * boden + 1e-12), 1.2))


def muster(text, wpm, fs, vor=3, nach=5):
    """Soll-Tastung eines Wortes als Folge 0/1 (fs Werte je Sekunde), mit Stille davor und danach (in Punktlängen).
    None, wenn ein Zeichen kein Morsezeichen hat."""
    u = 1.2 / max(1.0, wpm) * fs
    teile = [(0, vor)]
    for i, c in enumerate(text):
        z = cwk_morse.ZEICHEN.get(c)
        if not z:
            return None
        for j, el in enumerate(z):
            teile.append((1, 1 if el == "." else 3))
            if j < len(z) - 1:
                teile.append((0, 1))
        if i < len(text) - 1:
            teile.append((0, 3))
    teile.append((0, nach))
    grenzen = np.cumsum([0.0] + [d * u for _, d in teile])
    m = np.zeros(int(round(grenzen[-1])))
    for (an, _), a, b in zip(teile, grenzen[:-1], grenzen[1:]):
        if an:
            m[int(round(a)):int(round(b))] = 1.0
    return m


def guete(e, text, wpm, fs, dehnung=DEHNUNG):
    """Beste Übereinstimmung (−1 … 1) des Wortes mit dem (ausgeglichenen) Pegel e – über den Zeitversatz und das
    Tempo gesucht. Maß: Korrelation der Soll-Tastung mit dem Pegel im selben Fenster."""
    best = -1.0
    c1 = np.concatenate(([0.0], np.cumsum(e)))
    c2 = np.concatenate(([0.0], np.cumsum(e * e)))
    for d in dehnung:
        m = muster(text, wpm / d, fs)
        if m is None or len(m) < 8 or len(m) >= len(e):
            continue
        n = len(m)
        mz = m - m.mean()
        mn = float(np.sqrt((mz * mz).sum()))
        if mn <= 0.0:
            continue
        z = np.correlate(e, mz, mode="valid")
        s1 = c1[n:] - c1[:-n]
        s2 = c2[n:] - c2[:-n]
        en = np.sqrt(np.maximum(s2 - s1 * s1 / n, 1e-20))
        best = max(best, float(np.max(z / (en * mn))))
    return best


def vergleichen(pegel, fs, wpm, kandidaten):
    """{Rufzeichen: Übereinstimmung} für alle Kandidaten, die sich prüfen lassen."""
    e = ausgleichen(pegel, fs)
    aus = {}
    for c in kandidaten:
        g = guete(e, c, wpm, fs)
        if g > -1.0:
            aus[c] = g
    return aus
