# -*- coding: utf-8 -*-
"""Wasserfall-Bild: ein Bild als Ton senden, sodass es im Wasserfall der Gegenstation erscheint.

Das Bild wird als Spektrogramm gedacht: jede Bildspalte ist ein Ton (links tief, rechts hoch), jede Bildzeile ein
Zeitabschnitt. Die Helligkeit eines Bildpunkts ist die Lautstärke seines Tons in diesem Abschnitt – hell = laut,
schwarz = still. Gesendet werden alle Töne zugleich; der Wasserfall der Gegenstation setzt daraus von selbst das Bild
zusammen, dekodiert wird nichts.

Die meisten Wasserfälle laufen von oben nach unten (die neueste Zeile steht oben). Damit das Bild dort aufrecht
steht, geht die unterste Bildzeile zuerst hinaus. Für Wasserfälle, die von unten nach oben laufen: umdrehen.

Auflösung: Zeilendauer mal Tonabstand muss mindestens 1,5 betragen, sonst verschmieren Zeilen und Spalten ineinander.
Daraus ergibt sich aus Sendezeit und Breite, wie viele Bildpunkte das Bild haben kann (plan()).
Helligkeit → Pegel: Wasserfälle zeigen Pegel in dB. Darum wird die Helligkeit gleichmäßig auf UMFANG dB verteilt
(weiß = 0 dB, mittleres Grau = −UMFANG/2, schwarz = kein Ton).

Sendesignal: float32 bei 48000 Hz, die Spitze liegt bei Amplitude 1. Viele Töne zugleich ergeben hohe Spitzen bei
kleiner mittlerer Leistung – ausgesteuert wird nach der Spitze, ohne ALC-Ausschlag."""
import numpy as np

RATE_TX = 48000
RATE_RECHNEN = 12000            # gerechnet wird bei 12 kHz (Töne bis 3 kHz), dann auf 48 kHz gebracht
UMFANG = 30.0                   # dB zwischen Weiß und dem dunkelsten Grau
GUETE = 1.5                     # Zeilendauer × Tonabstand mindestens
SPALTEN_MAX = 256
F_MIN, F_MAX = 300, 3000        # Hz: in diesem Bereich darf das Bild liegen
BREITE_MIN = 500                # Hz
DAUER_MIN, DAUER_MAX = 5.0, 60.0
RAMPE = 0.05                    # s: weiches An- und Abschwellen am Anfang und Ende


def plan(breite, hoehe, dauer, f_von, f_bis):
    """(Spalten, Zeilen) für ein Bild mit diesem Seitenverhältnis: so fein wie möglich, ohne dass Zeilen und Spalten
    ineinander verschmieren (Zeilendauer × Tonabstand ≥ GUETE)."""
    band = float(f_bis - f_von)
    verhaeltnis = float(breite) / max(1.0, float(hoehe))
    spalten = int(np.sqrt(dauer * band * verhaeltnis / GUETE))
    spalten = max(8, min(SPALTEN_MAX, int(breite), spalten))
    zeilen = max(4, int(round(spalten / verhaeltnis)))
    while zeilen > 4 and (dauer / zeilen) * (band / spalten) < GUETE:
        zeilen -= 1
    return spalten, zeilen


def pegel(grau, tauschen=False):
    """Helligkeit 0 … 255 → Amplitude 0 … 1 (gleichmäßig in dB, schwarz = 0)."""
    b = np.clip(np.asarray(grau, dtype=np.float64) / 255.0, 0.0, 1.0)
    if tauschen:
        b = 1.0 - b
    a = 10.0 ** ((b - 1.0) * UMFANG / 20.0)
    a[b < 0.04] = 0.0
    return a


def dauer_gesamt(dauer):
    return float(dauer) + 2 * RAMPE


def welle(grau, dauer, f_von, f_bis, umdrehen=False, tauschen=False, saat=1):
    """Bild → Sendesignal. grau: Feld Zeilen × Spalten (Helligkeit 0 … 255, Zeile 0 = oben, Spalte 0 = tiefster Ton).
    umdrehen: die oberste Zeile zuerst (Wasserfall läuft von unten nach oben)."""
    a = pegel(grau, tauschen)
    zeilen, spalten = a.shape
    if not umdrehen:
        a = a[::-1]                                 # unterste Bildzeile zuerst
    n = int(round(dauer * RATE_RECHNEN))
    rampe = int(round(RAMPE * RATE_RECHNEN))
    t = np.arange(n + 2 * rampe) / float(RATE_RECHNEN)
    # Stützstellen der Hüllkurven: Zeilenmitten, davor und dahinter Stille
    mitten = RAMPE + (np.arange(zeilen) + 0.5) * dauer / zeilen
    stellen = np.concatenate([[0.0], [RAMPE], mitten, [RAMPE + dauer], [dauer + 2 * RAMPE]])
    toene = f_von + (np.arange(spalten) + 0.5) * (f_bis - f_von) / float(spalten)
    phasen = np.random.default_rng(saat).uniform(0, 2 * np.pi, spalten)      # zufällige Phasen: kleinere Spitzen
    x = np.zeros(len(t), dtype=np.float64)
    for c in range(spalten):
        spalte = a[:, c]
        if not spalte.any():
            continue
        werte = np.concatenate([[0.0, 0.0], spalte, [0.0, 0.0]])
        x += np.interp(t, stellen, werte) * np.sin(2 * np.pi * toene[c] * t + phasen[c])
    spitze = float(np.abs(x).max())
    if spitze <= 0.0:
        return np.zeros(len(t) * (RATE_TX // RATE_RECHNEN), dtype=np.float32)
    x /= spitze
    # bandbegrenzt auf 48 kHz: Spektrum mit Nullen auffüllen
    faktor = RATE_TX // RATE_RECHNEN
    y = np.fft.irfft(np.fft.rfft(x), n=len(x) * faktor) * faktor
    y /= max(1.0, float(np.abs(y).max()))
    return y.astype(np.float32)


def spektrogramm(w, zeilen, spalten, dauer, f_von, f_bis, rate=RATE_TX):
    """So steht das Signal in einem Wasserfall: Feld Zeilen × Spalten (dB unter dem stärksten Punkt, Zeile 0 = der
    erste Zeitabschnitt). Zum Prüfen und für die Vorschau."""
    w = np.asarray(w, dtype=np.float64)
    ab = int(round(RAMPE * rate))
    je = dauer * rate / float(zeilen)
    n = int(je)
    fenster = np.hanning(n)
    aus = np.zeros((zeilen, spalten))
    f = np.fft.rfftfreq(n, 1.0 / rate)
    grenzen = np.searchsorted(f, f_von + np.arange(spalten + 1) * (f_bis - f_von) / float(spalten))
    for z in range(zeilen):
        i = ab + int(round(z * je))
        stueck = w[i:i + n]
        if len(stueck) < n:
            stueck = np.concatenate([stueck, np.zeros(n - len(stueck))])
        p = np.abs(np.fft.rfft(stueck * fenster)) ** 2
        for c in range(spalten):
            lo, hi = grenzen[c], max(grenzen[c] + 1, grenzen[c + 1])
            aus[z, c] = p[lo:hi].max()
    hoch = aus.max()
    return 10.0 * np.log10(np.maximum(aus, hoch * 1e-9) / hoch) if hoch > 0 else np.full((zeilen, spalten), -90.0)


def spitze_zu_mittel(w):
    """Verhältnis Spitzenleistung zu mittlerer Leistung in dB."""
    w = np.asarray(w, dtype=np.float64)
    mittel = float(np.mean(w * w))
    return 10.0 * np.log10(float(np.max(w * w)) / mittel) if mittel > 0 else 0.0
