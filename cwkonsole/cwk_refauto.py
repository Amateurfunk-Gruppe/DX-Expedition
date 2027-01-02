# -*- coding: utf-8 -*-
"""REF-Pegel des Band-Spektrums (Scope des IC-7300) automatisch einstellen.

Ziel: der Rauschboden liegt immer auf derselben Höhe – auf etwa einem Fünftel der Anzeige (32 von 160 Stufen).
Dann sieht man schwache Signale über dem Rauschen, und starke laufen nicht oben an.

Gemessen wird an den Scope-Zeilen, die das Funkgerät ohnehin schickt: je Zeile die leisesten 20 % (das ist das
Rauschen zwischen den Signalen), über 8 Zeilen der Mittelwert (Median). Liegt der Boden mehr als 6 Stufen neben dem
Ziel, wird der REF-Pegel in einem Schritt (höchstens 5 dB, in 0,5-dB-Stufen) nachgestellt; danach wird 2 s gewartet,
bis die neuen Zeilen da sind. Wie viele Stufen ein dB ausmacht (und in welche Richtung), wird aus jedem Schritt
gelernt – stößt der Boden an den Rand der Anzeige (0 oder 160), zählt nur noch die Richtung."""

import numpy as np

REF_MIN, REF_MAX = -20.0, 20.0


class RefAuto:
    ZIEL = 32.0             # Rauschboden soll hier liegen (0 … 160)
    TOT = 6.0               # so weit daneben ist noch gut
    PAUSE = 2.0             # s Warten nach einem Schritt
    ANLAUF = 1.0            # s Warten nach dem Einschalten oder einem Neubeginn (Band gewechselt, gesendet)
    ZEILEN = 8              # so viele Zeilen ergeben eine Messung
    SCHRITT_MAX = 5.0       # dB je Schritt
    RAND = 3.0              # so nah an 0 oder 160 gilt der Boden als abgeschnitten

    def __init__(self):
        self.k = 2.0                         # Stufen je dB (gelernt; negativ, falls REF + die Anzeige senkt)
        self.boden = None                    # zuletzt gemessener Rauschboden (für Anzeige und Prüfung)
        self.neu(0.0)

    def neu(self, jetzt):
        """Von vorn messen (eingeschaltet, gesendet, Band oder Ausschnitt gewechselt)."""
        self.zeilen = []
        self.ab = float(jetzt) + self.ANLAUF
        self.vorher = None

    def zeile(self, pegel, jetzt, ref):
        """Eine Scope-Zeile (Pegel 0 … 160). ref: REF-Pegel, der gerade am Funkgerät steht (dB) oder None (noch nicht
        bekannt). Rückgabe: der neue REF-Pegel – oder None, wenn nichts zu tun ist."""
        if ref is None or jetzt < self.ab:
            return None
        z = np.frombuffer(bytes(pegel), dtype=np.uint8) if isinstance(pegel, (bytes, bytearray)) else np.asarray(pegel)
        if len(z) < 50:
            return None
        self.zeilen.append(float(np.percentile(z, 20)))
        if len(self.zeilen) < self.ZEILEN:
            return None
        boden = float(np.median(self.zeilen))
        self.zeilen = []
        self.boden = boden
        if self.vorher is not None:
            b0, r0 = self.vorher
            d_ref, d_boden = ref - r0, boden - b0
            if abs(d_ref) >= 0.5:
                geklemmt = min(b0, boden) <= self.RAND or max(b0, boden) >= 160 - self.RAND
                if not geklemmt and abs(d_ref) >= 1.0:
                    k = d_boden / d_ref
                    if 0.5 <= abs(k) <= 8.0:
                        self.k = k if (k > 0) != (self.k > 0) else 0.5 * self.k + 0.5 * k
                elif abs(d_boden) >= 2.0 and (d_boden > 0) != ((d_ref > 0) == (self.k > 0)):
                    self.k = -self.k                    # in die falsche Richtung gelaufen: REF wirkt andersherum
        fehler = self.ZIEL - boden
        if abs(fehler) <= self.TOT:
            self.vorher = None
            return None
        schritt = max(-self.SCHRITT_MAX, min(self.SCHRITT_MAX, fehler / self.k))
        schritt = round(schritt * 2.0) / 2.0
        if schritt == 0.0:
            schritt = 0.5 if (fehler > 0) == (self.k > 0) else -0.5
        neu = max(REF_MIN, min(REF_MAX, round((ref + schritt) * 2.0) / 2.0))
        if neu == ref:
            return None
        self.vorher = (boden, ref)
        self.ab = float(jetzt) + self.PAUSE
        return neu
