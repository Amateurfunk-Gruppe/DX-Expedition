# -*- coding: utf-8 -*-
"""Tempo aus dem Rhythmus der Tastung – eine zweite Meinung zum Tempo, das der CW-Decoder aus den Längen der
einzelnen Elemente lernt.

Der Decoder misst Punkte, Striche und Pausen an einer Schwelle. Bei schwachem Signal zerfallen die Elemente im
Rauschen, und aus den Bruchstücken lässt sich kein Tempo lernen; die Filterbank des Decoders schlägt dann leicht ein
viel zu langsames Tempo vor, weil lange Filter im Rauschen immer besser aussehen.

Hier wird keine Schwelle gesetzt. Eine Morse-Tastung besteht aus Stücken, deren Längen Vielfache einer Einheit (der
Punktlänge) sind. Wie ähnlich das Signal sich selbst ist, wenn man es um eine Zeit τ verschiebt, hängt deshalb nur vom
Verhältnis τ/Einheit ab: bei kleinen Verschiebungen sehr ähnlich, nach etwa einer Einheit nur noch so ähnlich wie
zwei beliebige Stellen. Das Rauschen dagegen ist schon nach wenigen Millisekunden sich selbst nicht mehr ähnlich und
fällt im Mittel über einige Sekunden heraus. Gemessen wird am Basisband (mit Phase), nicht am Betrag – so hebt das
Rauschen den Wert nicht an.

einheit() liefert die Punktlänge und drei Maße dafür, wie weit man ihr trauen darf."""
import math

import numpy as np

import dxm_cw_morse

RASTER = 0.05                  # Raster des Musters in Einheiten
MUSTER_BIS = 40.0              # … so weit reicht es (Einheiten)
GLATT = 4                      # Vorfilter: Mittel über so viele Werte (8 ms bei 500 Werten/s, Durchlass rund ±60 Hz)
AB_S = 0.012                   # erst ab dieser Verschiebung ist das Rauschen sich selbst nicht mehr ähnlich
BIS_S = 1.2                    # größte Verschiebung
U_VON, U_BIS = 0.022, 0.26     # gesuchte Einheit in s (rund 55 bis 4,6 WpM)
MIN_S = 2.5                    # so viele Sekunden Signal braucht eine Schätzung mindestens
# typischer Funkverkehr, nur als Vorlage für das Verhältnis von Punkten, Strichen und Pausen
MUSTER_TEXT = ("CQ CQ CQ DE DL1ABC DL1ABC PSE K DL1ABC DE OK2XYZ GM DR OM TNX FER CALL UR RST 599 5NN NAME PETR QTH "
               "BRNO HW? BK R TNX FB RPRT UR 579 NAME HANS QTH BAMBERG LOC JN59 PWR 100W ANT DIPOL WX SUNNY TEMP 12C "
               "RIG IC7300 ES VERTICAL HPE CU AGN 73 TU GL ES CUAGN SK CQ TEST DE F4XYZ F4XYZ TEST G3ABC 5NN 014 TU "
               "QRZ? DE LZ1KDP UP 2 R R VY 73 GB SP9QRS DE EA5AAA KN QSL VIA BURO MNI TNX QSO GE GA SRI QRM QSB AGN "
               "PSE RPT NR 1234567890 PA0XYZ/P UA3TT JA1NUT W1AW VK2DX ZS6BK 9A2AA YO6XLS OH8X SM0CMA LA4D IK4ABC")

_muster = None


def muster():
    """h(x): Selbstähnlichkeit einer fehlerfrei gegebenen Tastung ohne Gleichanteil, h(0) = 1; x = Verschiebung in
    Einheiten, Raster RASTER."""
    global _muster
    if _muster is None:
        je = int(round(1.0 / RASTER))
        teile = []

        def stueck(an, einheiten):
            teile.append(np.full(einheiten * je, 1.0 if an else 0.0))

        for wort in MUSTER_TEXT.split():
            for i, z in enumerate(wort):
                m = dxm_cw_morse.ZEICHEN.get(z)
                if not m:
                    continue
                for j, e in enumerate(m):
                    stueck(True, 1 if e == "." else 3)
                    if j < len(m) - 1:
                        stueck(False, 1)
                if i < len(wort) - 1:
                    stueck(False, 3)
            stueck(False, 7)
        k = np.concatenate(teile)
        k = k - k.mean()
        n = 1 << int(math.ceil(math.log2(2 * len(k))))
        f = np.fft.rfft(k, n)
        r = np.fft.irfft(f * np.conj(f))[:int(MUSTER_BIS / RASTER)]
        h = r / r[0]
        # Halbwert: bei so vielen Einheiten ist die Ähnlichkeit auf die Hälfte (über dem Sockel) gefallen
        sockel = float(np.mean(h[int(5 / RASTER):int(9 / RASTER)]))
        g = (h - sockel) / (1.0 - sockel)
        i = int(np.argmax(g < 0.5))
        halb = (i - 1 + (g[i - 1] - 0.5) / (g[i - 1] - g[i])) * RASTER
        _muster = (h, halb)
    return _muster


def selbst(z, fs, bis_s=BIS_S, glatt=GLATT):
    """Betrag der Selbstähnlichkeit |R(τ)| des Basisbands z (komplex, fs Werte je Sekunde) für τ = 0 … bis_s."""
    z = np.asarray(z, dtype=np.complex128)
    if glatt > 1:
        c = np.concatenate(([0j], np.cumsum(z)))
        z = (c[glatt:] - c[:-glatt]) / glatt
    n = 1 << int(math.ceil(math.log2(2 * len(z))))
    f = np.fft.fft(z, n)
    r = np.fft.ifft(f * np.conj(f))[:int(bis_s * fs) + 1]
    return np.abs(r) / max(1, len(z))


def einheit(z, fs=500.0):
    """Punktlänge aus dem Rhythmus. z: Basisband der letzten Sekunden (komplex, Ton bei 0 Hz, fs Werte je Sekunde).
    Rückgabe None (zu wenig Signal, kein getastetes Signal) oder ein dict:
      u       Einheit in Sekunden
      wpm     Tempo
      anteil  Anteil der Leistung, der sich über AB_S hinaus ähnlich bleibt (0 = nur Rauschen, 1 = nur Signal)
      tiefe   wie weit die Ähnlichkeit bis zum Sockel fällt (0 = Dauerton, rund 0,55 = getastet)
      passung wie gut der Abfall zum Muster passt (1 = genau)"""
    if len(z) < MIN_S * fs:
        return None
    r = selbst(z, fs)
    if len(r) < int(0.9 * fs) or r[0] <= 0.0:
        return None
    h, halb_x = muster()
    i0 = max(GLATT + 1, int(round(AB_S * fs)))
    # Wert bei τ = 0 ohne das Rauschen: aus den ersten Verschiebungen geradlinig zurück
    k = np.arange(i0, i0 + 4)
    r0 = float(np.polyval(np.polyfit(k, r[k], 1), 0))
    if r0 <= 0.0:
        return None
    a, b = int(0.5 * fs), int(0.8 * fs)
    u = sockel = None
    for _ in range(3):
        sockel = float(np.median(r[a:b]))
        if r0 <= 1.05 * sockel:
            return None                               # fällt nicht ab: Dauerton oder nur Rauschen
        g = (r - sockel) / (r0 - sockel)
        j = i0
        while j < len(g) and g[j] >= 0.5:
            j += 1
        if j >= len(g):
            return None
        if j == i0:                                   # schon bei der ersten Verschiebung unter der Hälfte
            t_halb = 0.5 * i0 / max(1e-9, 1.0 - g[i0])
        else:
            t_halb = j - 1 + (g[j - 1] - 0.5) / max(1e-9, g[j - 1] - g[j])
        u = min(U_BIS, max(U_VON, t_halb / fs / halb_x))
        a, b = int(min(len(r) - 8, 5 * u * fs)), int(min(len(r), 9 * u * fs))
        if b - a < 6:
            a, b = len(r) - 12, len(r)
    # Feinabgleich: das Muster an den Abfall legen (Verschiebungen bis 4 Einheiten), nur in der Nähe der Halbwertsbreite
    best = None
    stellen = np.arange(len(h))
    kand = u / 1.35
    while kand <= u * 1.35:
        i1 = min(len(r), int(4.0 * kand * fs) + 1)
        if i1 - i0 >= 6 and U_VON <= kand <= U_BIS:
            y = r[i0:i1]
            yz = y - y.mean()
            ss = float((yz * yz).sum())
            m = np.interp(np.arange(i0, i1) / fs / kand / RASTER, stellen, h, right=0.0)
            mz = m - m.mean()
            mm = float((mz * mz).sum())
            if ss > 0.0 and mm > 0.0:
                f = float((mz * yz).sum()) / mm
                rest = float(((yz - f * mz) ** 2).sum()) / ss if f > 0 else 1.0
                if best is None or rest < best[0]:
                    best = (rest, kand)
        kand *= 1.02
    if best is None:
        best = (1.0, u)
    return {"u": best[1], "wpm": 1.2 / best[1], "anteil": min(1.0, r0 / float(r[0])),
            "tiefe": (r0 - sockel) / r0, "passung": 1.0 - best[0]}
