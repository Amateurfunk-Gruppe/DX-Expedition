# -*- coding: utf-8 -*-
# Aus der CW-Konsole übernommen (Stand 1.0.178) – geändert sind nur die Namen der eingebundenen Module.
"""Tastung erkennen: Handtaste, Bug, elektronische Taste (Paddle) oder Maschine (Computer, Keyer-Speicher).

Grundlage sind die Zeiten, die der Decoder je Wort misst: Länge der Punkte und Striche, Pausen im Zeichen und
Pausen zwischen den Buchstaben – gerechnet in Einheiten (Punktlänge) der Station.

  Maschine     alles gleichmäßig: Punkte, Striche, Pausen im Zeichen und zwischen den Buchstaben
  Paddle       Punkte, Striche und Pausen im Zeichen gleichmäßig (macht der Keyer), die Pausen zwischen den
               Buchstaben schwanken (macht die Hand)
  Bug          Punkte gleichmäßig (mechanisch), Striche von Hand: schwankend, oft viel länger als 3 Punkte
  Handtaste    auch Punkte und Striche schwanken

Rauschen und Schwund verfälschen die gemessenen Längen. Deshalb zählen nur Wörter mit gutem Signal, und die
Grenzen sind so gelegt, dass ein sauber gesendetes Signal nicht als Handtaste gilt."""

import re
from collections import deque

import numpy as np

SNR_MIN = 12.0            # dB – darunter werden die Zeiten eines Wortes nicht verwendet
PEGEL_TIEF = 5.0          # dB unter dem Höchstpegel der Station: Wort im Schwund – Längen verfälscht, nicht verwenden
MINDEST = {"dit": 25, "dah": 12, "innen": 25, "zeichen": 10}
MIN_WOERTER = 6
VORLAEUFIG = 0.5          # Anteil der Mindestmengen für den ersten Eindruck („PADDLE?“)

# Grenzen für die Streuung (robust, wie Standardabweichung / Mittelwert)
ELEMENT_GLEICH = 0.10     # Punkte und Striche einer Maschine/eines Keyers
INNEN_GLEICH = 0.14       # Pausen im Zeichen
ZEICHEN_GLEICH = 0.12     # Pausen zwischen den Buchstaben (nur Maschine)
STRICH_HAND = 0.15        # Striche ab dieser Streuung „von Hand“

NAMEN = {"maschine": "Maschine (Computer/Speicher)", "paddle": "Elektronische Taste (Paddle)",
         "bug": "Bug (halbautomatisch)", "hand": "Handtaste"}
ARTEN = ("maschine", "paddle", "bug", "hand")
KURZ = {"hand": "HANDTASTE", "paddle": "PADDLE", "bug": "BUG", "maschine": "MASCHINE"}
FARBE = {"hand": "#17701a", "paddle": "#1f5fbf", "bug": "#6a4ce2", "maschine": "#b4531d"}
FARBE_HELL = {"hand": "#4cc552", "paddle": "#5b9bf5", "bug": "#a48ff5", "maschine": "#f08a4b"}   # Schrift auf dunklem Grund

# Wobei wurde so gegeben? Dieselbe Station gibt den CQ-Ruf oft aus dem Speicher und im QSO mit der Taste – darum
# wird die Tastung zusätzlich getrennt gemessen: je Durchgang nach seinem Text einem Betrieb zugeordnet.
BETRIEB = ("cq", "contest", "qso")
BETRIEB_NAME = {"cq": "CQ-Ruf / Anruf", "contest": "Contest", "qso": "QSO (Klartext)"}
_QSO_WORT = frozenset("RST UR NAME OP QTH WX RIG ANT PWR HR HW FER DR OM IS ES MY IN TEMP AGE YRS WATT WATTS WTTS CPY "
                      "SRI QSB QRM QRN INFO NICE FB VY HPE CUAGN CONDX TNX TKS".split())
_FUELL = frozenset(("K", "KN", "<KN>", "AR", "<AR>", "SK", "<SK>", "BK", "<BK>", "PSE", "DE", "?", "R", "TU", "E", "EE"))
_RAPPORT = re.compile(r"[5E][9N][9N]")           # 599, 5NN, ENN


def betrieb_von(woerter, calls=(), vorher=None):
    """Zu welchem Betrieb gehört ein Durchgang? woerter: seine Wörter; calls: die Rufzeichen darunter; vorher: der
    Betrieb des Durchgangs derselben Station kurz davor (für Bruchstücke ohne eigenes Merkmal).
    „contest“: TEST im Text oder ein kurzer Austausch mit 5NN; „cq“: CQ, QRZ oder ein Anruf nur mit Rufzeichen;
    „qso“: Klartext. None: zu kurz, um es zu sagen."""
    w = [str(x).upper() for x in woerter if x]
    if not w:
        return vorher
    menge = set(w)
    if menge & {"TEST", "CONTEST"}:
        return "contest"
    if menge & {"CQ", "QRZ", "QRZ?"}:
        return "cq"
    if menge & _QSO_WORT:
        return "qso"
    if any(_RAPPORT.fullmatch(x) for x in w) and len(w) <= 7:
        return "contest"                         # „W1AW 5NN 045“, „TU 5NN CT“
    rest = [x for x in w if x not in calls and x not in _FUELL]
    if not rest:
        if "TU" in menge and calls:
            return "contest"                     # „TU R4GM“: so endet ein Contest-QSO
        if calls:
            return vorher if vorher in ("contest", "qso") else "cq"      # Anruf: nur Rufzeichen
        return vorher
    if len(w) <= 2:
        return vorher                            # „R R“, „73 GL“: zu kurz für ein eigenes Urteil
    return "qso"


def streuung(werte):
    """Robuste relative Streuung: Quartilsabstand / Median, auf eine Standardabweichung umgerechnet."""
    if len(werte) < 3:
        return None
    a = np.asarray(werte, dtype=float)
    q1, med, q3 = np.percentile(a, [25, 50, 75])
    return float(0.7413 * (q3 - q1) / med) if med > 0 else None


class Tastung:
    def __init__(self):
        self.dit = deque(maxlen=150)
        self.dah = deque(maxlen=100)
        self.innen = deque(maxlen=150)
        self.zeichen = deque(maxlen=80)
        self.woerter = 0
        self.hoch = None                           # Höchstpegel der Station (dB), langsam fallend

    def hinzu(self, laeufe, einheit, snr=None, pegel=None):
        """laeufe: [(Taste an?, ms)] eines Wortes – Elemente und die Pausen dazwischen. pegel: dB des Wortes."""
        if not laeufe or not einheit or einheit <= 0:
            return
        if pegel is not None:
            self.hoch = pegel if self.hoch is None else max(pegel, self.hoch - 0.3)
            if pegel < self.hoch - PEGEL_TIEF:
                return                             # im Schwund gemessen
        if snr is not None and snr < SNR_MIN:
            return
        marken = [ms for an, ms in laeufe if an]
        if len(marken) < 2:
            return
        grenze = 2.0 * einheit                     # Punkt ~1, Strich ~3 Einheiten; Pause im Zeichen ~1, Buchstabe ~3
        for an, ms in laeufe:
            u = ms / einheit
            if an:
                (self.dit if ms < grenze else self.dah).append(u)
            elif ms < grenze:
                self.innen.append(u)
            elif u < 12:                           # längere Pausen mitten im Wort sind keine Buchstabenpausen
                self.zeichen.append(u)
        self.woerter += 1

    def zusammen(self, andere):
        """Messungen einer anderen Nummer derselben Station dazunehmen."""
        for name in ("dit", "dah", "innen", "zeichen"):
            getattr(self, name).extend(getattr(andere, name))
        self.woerter += andere.woerter

    def kennzahlen(self):
        k = {"n_dit": len(self.dit), "n_dah": len(self.dah), "n_innen": len(self.innen),
             "n_zeichen": len(self.zeichen), "woerter": self.woerter}
        for name in ("dit", "dah", "innen", "zeichen"):
            werte = getattr(self, name)
            k["s_" + name] = streuung(werte)
            k["m_" + name] = float(np.median(werte)) if werte else None
        if k["m_dit"] and k["m_dah"]:
            k["verhaeltnis"] = k["m_dah"] / k["m_dit"]
        if k["m_dit"] and k["m_zeichen"]:
            k["zeichenpause"] = k["m_zeichen"] / k["m_dit"]
        return k

    def genug(self, k=None, anteil=1.0):
        k = k or self.kennzahlen()
        return k["woerter"] >= MIN_WOERTER * anteil and all(k["n_" + n] >= m * anteil for n, m in MINDEST.items())

    def vorlaeufig(self):
        """Erster Eindruck schon nach der halben Messung (etwa 3 Wörter) – kann sich noch ändern."""
        return self.urteil(anteil=VORLAEUFIG)

    def urteil(self, anteil=1.0):
        """(Schlüssel, Name, Begründung) oder None, solange zu wenig gemessen ist."""
        k = self.kennzahlen()
        if not self.genug(k, anteil):
            return None
        sd, sa, si, sz = k["s_dit"], k["s_dah"], k["s_innen"], k["s_zeichen"]
        v = k.get("verhaeltnis") or 3.0
        # Entscheidend sind die langen Zeiten (Striche, Buchstabenpausen): Schwund und Rauschen verfälschen vor allem
        # die kurzen Punkte und Pausen im Zeichen, eine Hand macht aber auch Striche und Buchstabenpausen ungleich.
        if sa < ELEMENT_GLEICH and sz < ZEICHEN_GLEICH:
            art = "maschine"
        elif sa < ELEMENT_GLEICH:
            art = "paddle"                             # Elemente vom Keyer, Abstände von Hand
        elif sd < ELEMENT_GLEICH and (sa >= STRICH_HAND or v > 3.8):
            art = "bug"                                # Punkte mechanisch, Striche von Hand
        else:
            art = "hand"
        grund = ("Punkte ±%d %%, Striche ±%d %% (%.1f Punkte lang), Pausen im Zeichen ±%d %%, "
                 "zwischen Buchstaben ±%d %% – aus %d Wörtern" % (
                     round(100 * sd), round(100 * sa), v, round(100 * si), round(100 * sz), k["woerter"]))
        return art, NAMEN[art], grund
