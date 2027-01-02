# -*- coding: utf-8 -*-
"""CW-Decoder der CW-Konsole – für DX Expedition übernommen (Stand der CW-Konsole 1.0.178, Dateien vom 29.12.2026).
Geändert sind nur die Namen der eingebundenen Module (dxm_cw_morse, dxm_cw_woerter statt cwk_morse, cwk_cty, cwk_text).
Der zweite Decoder DeepCW (dxm_cw_deepcw) liest mit, wenn er eingeschaltet und vorhanden ist (modus="auto"); sonst
arbeitet der eigene Decoder allein (modus="eigen"). Dazugekommen ist das Tempo aus dem Rhythmus (dxm_cw_rhythmus).

Ablauf (12 000 Abtastungen je Sekunde von der Soundkarte):
1. AFC-Suche: gemitteltes Spektrum (4096er FFT); das stärkste Signal im Suchbereich (ab Werk 300–1200 Hz)
   wird gefasst. „REACQUIRE“ sucht neu; geht das Signal verloren, sucht der Decoder von selbst neu.
2. Bandpass auf den Pitch: Mischen auf 0 Hz und Tiefpass (wirkt wie ein gleitender Goertzel-Filter auf der
   Tonhöhe), dann auf 500 Abtastungen/s heruntergeteilt. Die Filterlänge folgt dem Tempo: langsam = schmaler.
3. Feinnachführung (AFC): aus dem Phasenlauf während der Striche wird die Tonhöhe auf etwa 1 Hz nachgeführt.
4. Hüllkurve und adaptive Schwelle: Rauschboden und Signalpegel werden laufend gemessen (gleitendes Fenster,
   Zweiklassen-Trennung), Schaltschwelle mit Hysterese. So folgt die Schwelle dem QSB.
5. Entprellung: Lücken und Spitzen kürzer als etwa ein Drittel Punkt werden überbrückt.
6. Tempo: Striche/Punkte und die drei Pausenarten werden laufend in Gruppen geteilt (gewichtet, neuere zählen
   mehr). Das erkennt 5–50 WPM, Tempowechsel, Handtastung mit ungleichen Längen und „Gewicht“ (verlängerte
   Elemente, verkürzte Pausen) sowie gedehnte Pausen (Farnsworth).
7. Zeichen: Muster → Morsetabelle (cwk_morse). Unbekannte Muster werden an der längsten inneren Pause
   versuchsweise in zwei bekannte Zeichen geteilt, sonst „*“.

Ausgabe: verarbeiten(pcm) liefert den neu dekodierten Text; zustand() die Werte für die Kacheln."""
import copy
import math
import re
from collections import deque

import numpy as np

import dxm_cw_morse as cwk_morse
import dxm_cw_folge
import dxm_cw_rhythmus

RATE = 12000
DEZ = 24                       # 12 000 → 500 Abtastungen/s
FS2 = RATE / DEZ               # 500 Hz
MS = 1000.0 / FS2              # 2 ms je Abtastung nach dem Herunterteilen
TAPS = 241
NFFT = 4096
BANK = [5, 9, 14, 20, 30, 45, 68]      # Filterlängen (Abtastungen à 2 ms) für die Tempo-Plausibilität
HIST = 192
# Schneller Schwund: die Schwelle richtet sich nach dem Pegel der letzten zwei Sekunden. Fällt das Signal schneller,
# läge sie noch oben und schwächere Elemente blieben darunter (ein Punkt fehlt, ein Strich zerfällt). Deshalb liegt
# sie nie höher als ein fester Anteil vom Gipfel des zuletzt gelesenen Elements. In einer längeren Pause klingt
# dieser Gipfel ab – nie tiefer als ein fester Abstand über dem Rauschen und ein Zehntel des Signals (ein
# schwächerer Sender auf derselben Frequenz füllt so die Pausen des stärkeren nicht).
GIPFEL_ANTEIL = 0.35           # Schwelle „an“ höchstens dieser Anteil vom Gipfel des letzten Elements (−9 dB)
GIPFEL_S = 1.0                 # Abklingen in einer längeren Pause (Zeitkonstante in s, rund 9 dB je Sekunde)
GIPFEL_PAUSE = 1.5             # … beginnt nach so vielen Strichlängen ohne Element
GIPFEL_SIGMA = 4.0             # nie tiefer als so viele σ des Rauschens
GIPFEL_SIGNAL = 0.1            # … und nie tiefer als dieser Anteil des gemerkten Signalpegels
GIPFEL_SIGMA_LEISE = 2.0       # … ist im Tal noch Signal da, darf sie bis auf so viele σ sinken
GIPFEL_LEISE_ANTEIL = 0.30     # … „Signal da“: so viele der Abtastungen der letzten GIPFEL_LEISE_S Sekunden
LOK_ANTEIL = 0.15              # Schwund-Nachführung nach lokalem Spitzenpegel: so viele der Abtastungen der letzten
#                                GIPFEL_LEISE_S Sekunden müssen über dem Rauschen liegen (Signal ist da)
LOK_SIGMA = 6.0                # … der Spitzenpegel muss mindestens so viele σ über dem Rauschen liegen
LOK_DB = 8.0                   # … und die Elemente der letzten 6 s schwanken um mindestens so viele dB (Schwund)
LOK_FENSTER_MIN = 100          # Fenster des Spitzenpegels: eine Strichlänge, mindestens so viele Abtastungen (0,2 s)
GIPFEL_LEISE_S = 0.4           #   über dieser Grenze
TAL_S = 3.0                    # … und nur im Tal: Elemente höchstens TAL_ANTEIL vom lautesten der letzten TAL_S s
TAL_ANTEIL = 0.5
SCHNELL_DB = 30.0              # … und nicht bei schnellem Schwund: Pegel der Elemente ändert sich so viele dB/s
# Empfindlichkeit, vom Funker einstellbar (wie ein Regler am Funkgerät): wie nah die Schwelle bei Schwund ans Rauschen
# darf. Je Stufe: (TAL_ANTEIL, GIPFEL_SIGMA, SCHNELL_DB). Empfindlicher liest leise und schwankende Stationen besser,
# bringt dafür eher falsche Zeichen aus dem Rauschen und verliert leise Anrufer neben einer lauten Station.
EMPFINDLICHKEIT = [(0.0, 5.0, SCHNELL_DB), (TAL_ANTEIL, GIPFEL_SIGMA, SCHNELL_DB), (0.75, GIPFEL_SIGMA, SCHNELL_DB),
                   (1.0, 2.5, 99.0)]
EMPF_NAMEN = ["robust", "normal", "empfindlich", "sehr empfindlich"]
# Von Hand: Breite des Decoder-Filters als Faktor auf die Mittelungslänge, die der Decoder selbst wählen würde
# (länger = schmaler: weniger Rauschen und Nachbarn, aber kurze Punkte und Pausen laufen ineinander) …
BREITE = [0.5, 0.7, 1.0, 1.4, 2.0]
BREITE_NAMEN = ["sehr breit", "breit", "automatisch", "schmal", "sehr schmal"]
# … und Glätten: der Pegel hinter dem Filter wird zusätzlich über diesen Teil eines Punktes gemittelt (macht das
# Filter nicht schmaler, beruhigt aber den Pegel – ausgefranste Zeichen werden glatt, zu viel verschleift sie)
GLAETTEN = [0.0, 0.2, 0.4, 0.7]
GLAETTEN_NAMEN = ["aus", "leicht", "mittel", "stark"]
LEER_MARKEN = 3                # so wenige Elemente in der Lernzeit: dort war wohl nur Rauschen
VERSATZ_HZ = (4.0, 45.0)       # nach der Lernzeit: Tonhöhe nachstellen, wenn der Träger so weit daneben liegt
SPUR_N = 3000                  # so viele Abtastungen (6 s) hält der Abgriff für die Anzeige höchstens vor
SCHNELL_HALBE = 6              # … in den letzten so vielen halben Sekunden
PEGEL_N = 3                    # Pegel der letzten Elemente = Median der Gipfel so vieler Elemente
SPERRE_PEGEL = 1.0             # Sperre: auch das Trennmaß des Pegels relativ zu den letzten Elementen zählt (Schwund)
SPERRE_PEGEL_SIGMA = 8.0       # … wenn die letzten Elemente so viele σ über dem Rauschen lagen
SPERRE_Q_HALTEN = 4.5          # dq so hoch: das Signal steht klar über dem Rauschen nebenan …
SPERRE_Q_MERK = 2.5            # … ein kurzes Absinken von dq schließt nicht, wenn es so viele s vorher noch oben war
SPERRE_Q_DP = 5.0              # … und das Trennmaß im 2-s-Fenster mindestens so hoch ist
# Zweite Meinung zum Tempo: die Punktlänge aus dem Rhythmus der letzten Sekunden (dxm_cw_rhythmus). Ihr wird nur getraut,
# wenn der Abfall der Selbstähnlichkeit klar zum Muster einer Tastung passt (Rauschen: unter 0,35; Dauerton: 0,4).
RH_FENSTER = 6.0               # so viele Sekunden Basisband werden dafür vorgehalten
RH_PASSUNG = 0.80              # Passung zum Muster mindestens
RH_ANTEIL = 0.25               # Anteil des Signals an der Leistung mindestens
RH_TIEFE = (0.35, 0.85)        # Tasttiefe: darunter Dauerton, darüber nur einzelne Zeichen in langer Stille
RH_FAKTOR = 1.6                # das gelernte Tempo gilt als falsch, wenn es um mehr als diesen Faktor abweicht
RH_BANK = 1.5                  # die Filterbank darf kein Tempo vorschlagen, das um mehr als diesen Faktor langsamer ist


def _tiefpass(fc, taps=TAPS, fs=RATE):
    n = np.arange(taps) - (taps - 1) / 2.0
    h = np.sinc(2 * fc / fs * n) * np.blackman(taps)
    return (h / h.sum()).astype(np.complex128)


def durchlass_boden(p, hz, f_von=200.0, f_bis=2800.0):
    """Rauschboden im Durchlassbereich des Funkgeräts. Ist am IC-7300 ein schmales CW-Filter eingestellt, kommt
    außerhalb fast nichts an – der Median über 200–2800 Hz läge dann in der Stille und jedes Rauschen im
    Filter sähe wie ein Signal aus. Gerechnet wird deshalb nur über die Bins, die höchstens 20 dB unter dem
    90-%-Wert liegen (ohne Filter sind das praktisch alle)."""
    band = p[int(f_von / hz):int(f_bis / hz)]
    if not len(band):
        return float(np.median(p))
    ref = float(np.percentile(band, 90))
    durch = band[band >= ref * 0.01]
    return float(np.median(durch if len(durch) >= 8 else band))


_CALL_MERK = {}


def _ist_call(w):
    if w in _CALL_MERK:
        return _CALL_MERK[w]
    try:
        import dxm_cw_woerter as cwk_cty
        ja = len(w) >= 3 and cwk_cty.ist_rufzeichen(w) and cwk_cty.laden().lookup(w) is not None
    except Exception:
        ja = False
    if len(_CALL_MERK) > 20000:
        _CALL_MERK.clear()
    _CALL_MERK[w] = ja
    return ja


KURZWOERTER = ("TEST", "5NN", "599", "579", "57N", "559", "55N", "589", "58N", "QRZ", "CQ", "DE", "TU", "73", "NR",
               "UP", "CFM", "TNX", "PSE", "AGN", "RST", "UR", "FB", "GM", "GA", "GE", "BK", "KN", "OM")
RAPPORTE = ("5NN", "599", "579", "57N", "559", "55N", "589", "58N")
# Wörter, in die ein zusammengeklebtes Wort zerlegt werden darf (dazu Rufzeichen, Rapporte, Q-Gruppen, Zahlen).
# Keine Wörter, die oft in deutschen oder englischen Wörtern stecken (AND, ALL, R …): sonst würde „LAND“ zu „L AND“.
LEXIKON = set(KURZWOERTER) | {
    "POTA", "SOTA", "WWFF", "IOTA", "TKS", "FER", "FR", "YL", "GN", "GD", "SK", "AR", "BT", "AS", "HH", "RR",
    "72", "88", "QSO", "NAME", "OP", "HR", "HW", "ES", "DR", "GL", "HPE", "CU", "CUL", "SRI", "NIL", "DX", "EE",
    "CIAO", "MNI", "VY", "CUAGN", "ANT", "PWR", "WX", "UTC", "GMT", "HI", "OK", "CALL", "QRZ", "TEMP", "LOC", "BCNU",
    "MY", "IS", "NW", "HW?", "AWDH", "CONDX", "=", "+"}
# Wörter, die in QSOs oft vorkommen – mit ihnen trennt der Decoder zusammengelaufene Wörter, wenn der Sender die
# Wortabstände zu kurz macht („FERNICEQSO“ → „FER NICE QSO“, „MYBEST“ → „MY BEST“)
QSO_WOERTER = {
    "NICE", "BEST", "INFO", "GOOD", "GUD", "HERE", "THERE", "VERY", "MANY", "THANKS", "THX", "REPORT", "SIGS", "SIG",
    "COPY", "CPY", "SOLID", "AGN", "PSE", "ABT", "AGE", "YRS", "WATTS", "WATT", "BEAM", "YAGI", "DIPOL", "DIPOLE",
    "VERTICAL", "VERT", "LOOP", "WIRE", "SUNNY", "CLOUDY", "RAIN", "SNOW", "COLD", "WARM", "WINDY", "MERRY", "XMAS",
    "HAPPY", "NEW", "YEAR", "HNY", "QRP", "QRO", "LUCK", "AND", "THE", "FOR", "ALL", "YOUR", "YOU", "URS", "BURO",
    "BUREAU", "LOTW", "EQSL", "DIRECT", "VIA", "RIG", "HOPE", "SEE", "AGAIN", "SOON", "FINE", "GREAT", "FRIEND", "DEAR",
    "SORRY", "RETIRED", "SINCE", "TODAY", "WEEKEND", "RST", "QTH", "TNX", "GM", "GA", "GE", "UR", "TU", "OM", "BK", "KN",
    "GB", "GUD", "CFM", "RPT", "WKD", "PSE", "QSL", "AGE",
    "DANKE", "FUER", "BERICHT", "HIER", "IST", "UND", "VIELEN", "DANK", "GRUSS", "GRUESSE", "BIS", "ZUM", "NAECHSTEN",
    "GUTE", "GUTEN", "MORGEN", "ABEND", "WETTER", "SONNE", "REGEN", "SCHNEE", "KALT", "GRAD", "ANTENNE", "LEISTUNG",
    "FROHE", "WEIHNACHTEN", "ALLES", "JAHR", "NEUES", "VERBINDUNG"}
LEXIKON |= QSO_WOERTER
_EINHEIT = re.compile(r"<[A-Z]{2,3}>|.")
_RAPPORT = re.compile(r"[1-5][1-9AN][1-9NT]")
_QGRUPPE = re.compile(r"Q[RST][A-Z]")
_ZAHL = re.compile(r"[0-9]{1,4}")
_EE = re.compile(r"E{2,}")
# Rufzeichen beim Zerlegen: Präfix (1–2 Buchstaben, oder Buchstabe und Ziffer), Ziffer, 1–3 Buchstaben, ggf. /P …
_CALL_UEBLICH = re.compile(r"(?:[A-Z]{1,2}|[A-Z][0-9]|[0-9][A-Z])[0-9][A-Z]{1,3}(?:/[A-Z0-9]{1,4})?")
# Sonderrufzeichen mit mehrstelliger Zahl und bis zu vier Buchstaben: „DA100LH“, „DL75DARC“, „DL2025W“
_CALL_SONDER = re.compile(r"(?:[A-Z]{1,2}|[A-Z][0-9]|[0-9][A-Z])([0-9]{2,4})[A-Z]{1,4}(?:/[A-Z0-9]{1,4})?")
_WIE_RAPPORT = re.compile(r"[3-5][1-9]9")


class _RufForm:
    """Form eines Rufzeichens: die übliche (Präfix, eine Ziffer, bis drei Buchstaben) oder die eines
    Sonderrufzeichens mit mehrstelliger Zahl. Steht dort ein Rapport („UR599FB“), ist es keines."""

    @staticmethod
    def fullmatch(w):
        m = _CALL_UEBLICH.fullmatch(w)
        if m:
            return m
        m = _CALL_SONDER.fullmatch(w)
        if m and not (len(m.group(1)) == 3 and _WIE_RAPPORT.fullmatch(m.group(1))):
            return m
        return None


_CALL_STRENG = _RufForm()
# Rufzeichen mit nur einem Buchstaben nach der Ziffer („G3P“, „EA3X“): gültig, aber oft nur der Anfang eines längeren,
# dessen Rest nach einer zu langen Zeichenpause als eigenes Wort kommt („G3P“ + „QD“ = G3PQD)
_CALL_KURZ = re.compile(r"(?:[A-Z]{1,2}|[A-Z][0-9]|[0-9][A-Z])[0-9][A-Z]")
_VOR_RAPPORT = ("UR", "GM", "GA", "GE", "GN", "RST", "FB", "TU", "ES", "BT", "NR", "RR", "TNX", "BK")


_ANRUF_KOPF = re.compile(r"(V{3,5})?((?:CQ)+)((?:DX)*)")


def _wort_bekannt(w):
    """Ein übliches Kurzwort des Funkbetriebs (OP, ES, HR …)? Solche Wörter sind nie der Rest eines Rufzeichens."""
    if w in LEXIKON:
        return True
    try:
        import dxm_cw_woerter as cwk_text
        return w in cwk_text.ABKUERZUNGEN or w in cwk_text.Q_GRUPPEN
    except Exception:
        return False


def _art(t, am_ende, bekannt):
    """Was ist dieses Stück? wort, rapport, zahl, ee, call – oder None (unbekannt)."""
    if t in LEXIKON or _QGRUPPE.fullmatch(t) or (t.startswith("<") and t.endswith(">")):
        return "wort"
    if t == "K" and am_ende:
        return "wort"
    if _RAPPORT.fullmatch(t):
        return "rapport"
    if _ZAHL.fullmatch(t):
        return "zahl"
    if _EE.fullmatch(t):
        return "ee"
    if t in bekannt or (_CALL_STRENG.fullmatch(t) and _ist_call(t)):
        return "call"
    return None


def _zerlegen(wort, bekannt=()):
    """Bestmögliche Zerlegung eines Wortes in bekannte Stücke: Liste [(Stück, Art)], Art None = unbekannt.
    Höchstens drei Zeichen am Stück dürfen unbekannt sein, zwei unbekannte Stücke nicht nebeneinander."""
    e = _EINHEIT.findall(wort)
    n = len(e)
    # Zustand: (Kosten, Stücke) je Position und ob das letzte Stück unbekannt war
    best = [[None, None] for _ in range(n + 1)]
    best[0][0] = (0, [])
    for i in range(n):
        for vor_unb in (0, 1):
            zu = best[i][vor_unb]
            if zu is None:
                continue
            for j in range(i + 1, min(n, i + 12) + 1):
                t = "".join(e[i:j])
                art = _art(t, j == n, bekannt)
                if art is None:
                    if j - i > 3 or vor_unb:
                        continue
                    kosten = zu[0] + 10 * (j - i) + 1
                else:
                    # ein Rapport kostet weniger als eine beliebige Zahl: „RST599599“ ist „RST 599 599“ und nicht
                    # „RST 59 9599“, „59914“ ist „599 14“;
                    # ein unbekanntes Rufzeichen kostet mehr als Kurzwort und Rapport: „FB5NN5NN“ ist „FB 5NN 5NN“;
                    # eines in der seltenen Form der Sonderrufzeichen noch etwas mehr: „S57RTS57RT“ ist zweimal
                    # S57RT und nicht „S57R“ + „TS57RT“
                    kosten = zu[0] + ((0.8 if t in bekannt else 2.1 if _CALL_UEBLICH.fullmatch(t) else 2.7)
                                      if art == "call" else 0.4 if t in RAPPORTE else 1)
                    if art == "call" and t not in bekannt and re.search(r"[0-9]{3}", t):
                        # drei und mehr Ziffern am Stück gibt es fast nur bei Sonderrufzeichen: „MYBEST7373GR“ ist
                        # „MY BEST 7373 GR“ und nicht „MY B ES T7373GR“
                        kosten += 10
                neu = (kosten, zu[1] + [(t, art)])
                k = 1 if art is None else 0
                if best[j][k] is None or kosten < best[j][k][0]:
                    best[j][k] = neu
    kand = [b for b in best[n] if b is not None]
    return min(kand)[1] if kand else [(wort, None)]


def _annehmen(teile):
    """Ist die Zerlegung glaubwürdig genug, um das Wort zu trennen?"""
    if len(teile) < 2:
        return False
    unb = [t for t, a in teile if a is None]
    bek = [(t, a) for t, a in teile if a is not None]
    if len(unb) > 1 or sum(len(t) for t in unb) > 2 or len(bek) < 2:
        return False
    if unb:
        # mit einem unbekannten Rest nur, wenn ein starkes Stück dabei ist (Rufzeichen, Rapport, Zahl, langes Wort)
        return any(a in ("call", "rapport") or (a == "zahl" and len(t) >= 2)
                   or (a == "wort" and len(t) >= 3 and not t.startswith("<")) for t, a in bek)
    return True


def zerlegt(wort, bekannt=()):
    """Wie trennen(), aber als Liste [(Stück, Art)] – für den Mischer (Rufzeichen über eine Wortpause hinweg)."""
    teile = _zerlegen(wort, bekannt)
    return teile if _annehmen(teile) else [(wort, _art(wort, True, bekannt))]


def trennen(wort, tiefe=0, bekannt=()):
    """Zusammengeklebte Wörter trennen, wenn die Wortpause zu kurz war: „TESTCQ“ → „TEST CQ“, „YU4WCQ“ → „YU4W CQ“,
    „CQPOTADEDG8WA“ → „CQ POTA DE DG8WA“, „BKENCFM7344TUEE“ → „BK EN CFM 73 44 TU EE“. Getrennt wird nur in
    bekannte Kurzwörter, Q-Gruppen, Rapporte, Zahlen und Rufzeichen (höchstens ein kurzer unbekannter Rest).
    Reihen aus drei und mehr E (Störungen in den Pausen) fallen weg. bekannt: zuletzt gelesene Rufzeichen."""
    if _EE.fullmatch(wort) and len(wort) >= 3:
        return ""
    if len(wort) < 3:
        return wort
    # Anruf ohne Wortpausen gegeben: der Anfang „VVV CQ CQ CQ DX DX“ ist eindeutig, auch wenn der Rest noch
    # verstümmelt ist („CQCQCQDXDXTEE“ → „CQ CQ CQ DX DX TEE“, „VVVCQCQC7LN“ → „VVV CQ CQ C7LN“)
    if tiefe == 0:
        m = _ANRUF_KOPF.match(wort)
        if m and (m.group(1) or m.group(3) or len(m.group(2)) >= 4) and m.end() >= 4:
            kopf = ([m.group(1)] if m.group(1) else []) + ["CQ"] * (len(m.group(2)) // 2) \
                + ["DX"] * (len(m.group(3)) // 2)
            rest = wort[m.end():]
            if rest.startswith("DE") and len(rest) >= 5:
                kopf.append("DE")
                rest = rest[2:]
            if len(kopf) >= 2 and not (rest and len(rest) < 2 and rest != "K"):
                hinten = trennen(rest, 1, bekannt) if rest else ""
                return " ".join(kopf + ([hinten] if hinten else []))
    # dasselbe Rufzeichen mehrmals ohne Pause: „HA3GUHA3GU“ → „HA3GU HA3GU“, auch wenn das letzte noch nicht
    # fertig ist: „F5NIBF5NI“ → „F5NIB F5NI“
    if tiefe < 4:
        for k in range(4, len(wort) - 2):
            c, rest = wort[:k], wort[k:]
            if rest[:3] == c[:3] and c.startswith(rest[:len(c)]) and _ist_call(c):
                return c + " " + trennen(rest, tiefe + 1, bekannt)
    # „UR5NN“, „GM599“ sind kein Rufzeichen, sondern Wort und Rapport
    for v in _VOR_RAPPORT:
        if wort.startswith(v) and _RAPPORT.fullmatch(wort[len(v):]):
            return v + " " + wort[len(v):]
    art = _art(wort, True, bekannt)
    if art is not None and art != "call":
        return wort
    if art == "call":
        # Rufzeichen mit angehängtem CQ, TEST oder Rapport (Contest): „YU4WCQ“ → „YU4W CQ“
        for k in ("CQ", "TEST") + RAPPORTE:
            if wort.endswith(k) and _art(wort[:-len(k)], False, bekannt) == "call":
                return wort[:-len(k)] + " " + k
        # ein Rufzeichen, das schon öfter kam, mit angehängtem Kurzwort: „DG8WAK“ → „DG8WA K“, „DG8WABT“ → „DG8WA BT“
        for c in sorted(bekannt, key=len, reverse=True):
            if wort != c and wort.startswith(c):
                rest = _zerlegen(wort[len(c):], bekannt)
                if all(a is not None for _, a in rest):
                    return " ".join([c] + [t for t, _ in rest])
        return wort
    if "/" in wort:
        return wort                                   # Rufzeichen mit /P, Brüche: nicht zerlegen
    teile = _zerlegen(wort, bekannt)
    if not _annehmen(teile):
        return wort
    return " ".join(t for t, a in teile if not (a == "ee" and len(t) >= 3))


def _gewichtete_gruppen(werte, gewichte, k, start):
    """k-Mittelwerte im Logarithmus (Dauern), gewichtet. Liefert (Mitten, Gewicht je Gruppe)."""
    x = np.log(np.asarray(werte, dtype=float))
    w = np.asarray(gewichte, dtype=float)
    c = np.log(np.asarray(start, dtype=float))
    for _ in range(12):
        zu = np.argmin(np.abs(x[:, None] - c[None, :]), axis=1)
        neu = c.copy()
        for j in range(k):
            m = zu == j
            if w[m].sum() > 0:
                neu[j] = (x[m] * w[m]).sum() / w[m].sum()
        if np.allclose(neu, c):
            break
        c = neu
    zu = np.argmin(np.abs(x[:, None] - c[None, :]), axis=1)
    return np.exp(c), np.array([w[zu == j].sum() for j in range(k)])


UNSICHER = "·"               # steht für ein Zeichen, dessen Lesart auf der Kippe stand (Schalter, aus: nie)
# Gemessen an den Testdateien mit Rauschen, Schwund und Handtastung: so markiert, waren 4 von 5 „·“ wirklich falsch
# gelesene Zeichen; bei sauberen Signalen kommt keiner.
UNSICHER_ELEMENT = 1.16      # Punkt oder Strich: Länge näher als dieser Faktor an der Grenze zwischen beiden
UNSICHER_KURZ = 0.5          # Element kürzer als dieser Teil eines Punktes (Störung oder abgeschnitten)
UNSICHER_LANG = 1.5          # Element länger als so viele Striche (zwei Elemente zusammengelaufen)
UNSICHER_SCHWACH = 0.5       # Element schwächer als dieser Teil des üblichen Pegels im Wort
UNSICHER_PAUSE = 1.0         # Zeichenpause kürzer als dieser Faktor über der Grenze zur Pause im Zeichen (1,0: Regel aus –
                             # an echten Aufnahmen verdeckte sie überwiegend richtig gelesene Zeichen)
WORT_ANTEIL = 0.5            # Wortschwelle zwischen Zeichen- und Wortpause (0,5 = Mitte, logarithmisch)
LANG_N = 40                  # so viele Zeichen- und Wortpausen merken (eigenes Gedächtnis, ohne die Pausen im Zeichen)
LANG_GEDAECHTNIS = 0.93      # Gewicht der älteren Zeichen-/Wortpausen (je Pause zurück)


class Tempo:
    """Lernt aus den Längen von Elementen (an) und Pausen (aus): Punkt, Strich, Pausenarten."""

    def __init__(self, wpm=26.0, wpm_min=5, wpm_max=50):
        self.p_min, self.p_max = 1200.0 / wpm_max, 1200.0 / wpm_min
        self.zuruecksetzen(wpm)

    def zuruecksetzen(self, wpm=26.0):
        e = min(self.p_max, max(self.p_min, 1200.0 / wpm))
        self.punkt, self.strich = e, 3 * e
        self.luecke = e                       # Pause im Zeichen
        self.zg, self.wg = 3 * e, 7 * e       # Zeichen-, Wortpause (Mitten)
        self.an = deque(maxlen=24)
        self.aus = deque(maxlen=40)
        self.lang = deque(maxlen=LANG_N)      # nur Zeichen- und Wortpausen – bei Handtastung streuen sie weit
        self.letzte = deque(maxlen=8)
        self.vorbehalt = deque(maxlen=8)
        self.roh_an = deque(maxlen=12)        # alle Elemente, auch Ausreißer (für das Wiederfinden des Takts)
        self.begrenzen = False
        self.schw_strich = 2 * e
        self.schw_zeichen = 2 * e
        self.schw_wort = 5 * e

    def einheit(self):
        return (self.punkt + self.luecke) / 2.0

    def wpm(self):
        return 1200.0 / max(1.0, self.einheit())

    fest = False
    streng = False                           # fest = wirklich fest: auch der Takt wird nicht neu gefunden

    def element(self, ms):
        """Element lernen. Ausreißer (Bruchstücke im Rauschen, sehr lange Töne) zählen erst, wenn mehrere
        hintereinander kommen – dann hat sich wirklich das Tempo geändert."""
        # Takt wiederfinden geht auch bei festem Tempo (AUTO aus): zeigen die letzten Elemente klar Punkte und Striche
        # in einem ganz anderen Tempo, war das feste Tempo falsch – sonst würde jeder Strich als Punkt gelesen
        self.roh_an.append(ms)
        g = self.gefuege()
        if g is not None and not (self.fest and self.streng) and abs(math.log(g[0] / self.punkt)) > math.log(1.45):
            self._neu_takten(*g)
            return
        if self.fest:
            return
        kurz, lang = ms < 0.45 * self.punkt, ms > 1.7 * self.strich
        self.letzte.append("k" if kurz else ("l" if lang else "n"))
        if kurz or lang:
            self.vorbehalt.append(ms)
            art = "k" if kurz else "l"
            if list(self.letzte)[-6:].count(art) < 4:
                return
            # Tempowechsel: die Ausreißer der letzten Zeit als neue Grundlage nehmen
            self.an.clear()
            for x in list(self.vorbehalt)[-7:-1]:
                self.an.append(x)
        else:
            self.vorbehalt.append(ms)
        self.an.append(ms)
        alt = self.punkt
        self._marken()
        # höchstens 30 % je Element (außer beim Tempowechsel und in der Lernzeit)
        if not (kurz or lang) and self.begrenzen:
            self.punkt = min(1.3 * alt, max(alt / 1.3, self.punkt))
            self.schw_strich = math.sqrt(self.punkt * self.strich)

    def gefuege(self):
        """Bilden die letzten Elemente ein klares Muster aus Punkten und Strichen (zwei enge Gruppen, Strich etwa
        2,2- bis 4,5-mal so lang)? Dann (Punkt, Strich), sonst None. Rauschfetzen streuen viel stärker."""
        a = list(self.roh_an)
        if len(a) < 8:
            return None
        x = np.log(np.asarray(a, dtype=float))
        (c1, c2), (g1, g2) = _gewichtete_gruppen(a, [1.0] * len(a), 2, [min(a), max(max(a), min(a) * 1.01)])
        if not (2.2 <= c2 / c1 <= 4.5) or g1 < 3 or g2 < 2:
            return None
        grenze = math.log(math.sqrt(c1 * c2))
        u, o = x[x < grenze], x[x >= grenze]
        if u.std() > 0.3 or o.std() > 0.3:
            return None
        return float(c1), float(c2)

    def passt(self):
        """Passt das gelernte Tempo zu den letzten Elementen (Punkte und Striche klar erkennbar)?"""
        g = self.gefuege()
        return g is not None and abs(math.log(g[0] / self.punkt)) < math.log(1.35)

    def _neu_takten(self, punkt, strich):
        """Takt verloren (z. B. nach einem Sprung oder einer Fehlmessung): aus dem Muster der letzten Elemente
        neu ansetzen. Pausen werden im selben Verhältnis umgerechnet."""
        f = punkt / self.punkt
        self.punkt, self.strich = punkt, strich
        self.luecke *= f
        self.zg *= f
        self.wg *= f
        self.an.clear()
        self.an.extend(self.roh_an)
        self.letzte.clear()
        self.vorbehalt.clear()
        self.aus = deque((x * f for x in self.aus), maxlen=40)
        self.lang = deque((x * f for x in self.lang), maxlen=LANG_N)
        if not 0.5 * punkt <= self.luecke <= 1.8 * punkt:
            # Die umgerechnete Pause im Zeichen passt nicht zum neuen Punkt (sie ist bei jeder Tastung etwa so lang
            # wie er): Der alte Takt stammte nicht von dieser Station (gemerkt von einer anderen auf fast derselben
            # Tonhöhe, oder aus Rauschen gelernt). Dann die Pausen neu lernen – sonst gelten Zeichenpausen als Pausen
            # im Zeichen, und die ersten Zeichen kommen erst Sekunden später oder gar nicht.
            self.luecke = punkt
            self.zg, self.wg = 3 * punkt, 7 * punkt
            self.aus.clear()
            self.lang.clear()
        self.schw_strich = math.sqrt(self.punkt * self.strich)
        self._schwellen()

    def pausen_neu(self):
        """Zeichen- und Wortpausen neu lernen (Element-Takt bleibt). Nach einem Sprung zurück zu einer Station:
        die Pausen zwischen den Durchgängen sollen nicht als Wortpausen weiterwirken."""
        e = self.einheit()
        self.aus.clear()
        self.lang.clear()
        self.zg, self.wg = 3 * e, 7 * e
        self._schwellen()

    def pause(self, ms):
        # auch bei festem Tempo (AUTO aus) werden die Pausen gelernt: wie lang ein Sender die Wortpause macht
        # (oft nur 5 statt 7 Einheiten), hängt nicht vom Tempo ab – sonst fehlen alle Wortabstände
        if ms < 0.4 * self.luecke:
            return
        # lange Pausen (Durchgangsende, Pause bis zur nächsten Station) nicht lernen: höchstens 12 Einheiten
        # oder knapp das Doppelte der bisherigen Wortpause (so wächst sie bei Farnsworth mit)
        if ms < min(max(12 * self.einheit(), 1.8 * self.wg), 25 * self.einheit(), 3000.0):
            self.aus.append(ms)
            if ms >= self._grenze():
                self.lang.append(ms)
            self._pausen()

    def _grenze(self):
        """Unter dieser Länge ist eine Pause eine Pause im Zeichen."""
        return max(1.6 * self.punkt, (self.punkt + 3 * self.luecke) / 2.0) if self.luecke else 2 * self.punkt

    def _gewichte(self, n):
        return [0.88 ** (n - 1 - i) for i in range(n)]

    def _marken(self):
        a = list(self.an)
        if len(a) < 3:
            return
        w = self._gewichte(len(a))
        lo, hi = np.percentile(a, 15), np.percentile(a, 85)
        (c1, c2), (g1, g2) = _gewichtete_gruppen(a, w, 2, [lo, max(hi, lo * 1.01)])
        # Zwei Gruppen schon ab 1,5 : 1 – Handtasten und halbautomatische Tasten geben oft Striche von nur 2 Punkten;
        # bei 1,9 galt das als „nur eine Sorte“ und der Strich wurde fest als 3 Punkte angenommen (alles wurde zu Punkten)
        if c2 / c1 >= 1.5 and g1 > 0.3 and g2 > 0.3:
            self.punkt, self.strich = c1, c2
        else:
            # nur eine Sorte zu sehen: Punkt oder Strich? Vergleich mit der Pause im Zeichen
            m = math.sqrt(c1 * c2)
            if self.luecke and m < 1.9 * self.luecke:
                self.punkt, self.strich = m, max(3 * m, self.strich if self.strich > 2.2 * m else 3 * m)
            elif self.luecke and m > 2.2 * self.luecke:
                self.strich, self.punkt = m, min(m / 3.0, self.punkt if self.punkt < m / 2.2 else m / 3.0)
            else:
                if abs(math.log(m / self.punkt)) < abs(math.log(m / self.strich)):
                    self.punkt = 0.7 * self.punkt + 0.3 * m
                else:
                    self.strich = 0.7 * self.strich + 0.3 * m
        self.punkt = min(self.p_max, max(self.p_min * 0.85, self.punkt))
        self.strich = min(self.p_max * 4.5, max(self.punkt * 1.9, self.strich))
        self.schw_strich = math.sqrt(self.punkt * self.strich)
        self._pausen()

    def _pausen(self):
        a = [x for x in self.aus]
        if len(a) < 3:
            self._schwellen()
            return
        w = self._gewichte(len(a))
        # Pause im Zeichen: alles unter der vorläufigen Zeichenschwelle
        grenze = self._grenze()
        kurz = [(x, g) for x, g in zip(a, w) if x < grenze]
        if len(kurz) >= 2:
            s = sum(g for _, g in kurz)
            self.luecke = math.exp(sum(math.log(x) * g for x, g in kurz) / s)
        lang = [(x, g) for x, g in zip(a, w) if x >= grenze]
        if len(self.lang) > len(lang):
            # Zeichen- und Wortpausen aus dem längeren eigenen Gedächtnis: unter den letzten 40 Pausen sind nur etwa
            # 13 Zeichen- oder Wortpausen – bei Handtastung (Zeichenpausen 2–7, Wortpausen 7–15 Einheiten) springen
            # die gelernten Werte damit hin und her, und Wörter werden zerrissen („H O R ST“)
            n = len(self.lang)
            lang = [(x, LANG_GEDAECHTNIS ** (n - 1 - i)) for i, x in enumerate(self.lang) if x >= grenze]
        if len(lang) >= 8:
            # lange Pausen (Ende eines CQ-Rufs, Tastpause) dürfen die Wortpause nicht hochziehen – sonst rutschen die
            # Wortpausen zu den Zeichenpausen und die Wörter kleben zusammen. Drei Gruppen: gibt es oben eine kleine,
            # deutlich abgesetzte Gruppe (≥ 10 Einheiten), bleibt sie draußen; der Rest wie bisher.
            xs, gs = zip(*lang)
            (d1, d2, d3), _ = _gewichtete_gruppen(xs, gs, 3, [min(xs), float(np.median(xs)),
                                                              max(max(xs), min(xs) * 1.02)])
            g23 = math.sqrt(d2 * d3)
            n3 = sum(1 for x in xs if x >= g23)
            if d3 / d2 >= 1.8 and d2 / d1 >= 1.3 and n3 <= 2 and d3 >= 10.0 * self.einheit() \
                    and d2 <= 6.5 * self.einheit():
                lang = [(x, g) for x, g in lang if x < g23]
        if len(lang) >= 2:
            xs, gs = zip(*lang)
            (c1, c2), (g1, g2) = _gewichtete_gruppen(xs, gs, 2, [min(xs), max(max(xs), min(xs) * 1.01)])
            # zwei Gruppen auch bei kleinerem Abstand, wenn zwischen ihnen eine echte Lücke liegt (Handtastung:
            # Zeichenpausen 2,3–3,5, Wortpausen 4–6 Einheiten)
            gr = math.sqrt(c1 * c2)
            unten, oben = [x for x in xs if x < gr], [x for x in xs if x >= gr]
            e = self.einheit()
            getrennt = (len(unten) >= 3 and len(oben) >= 3 and c2 / c1 >= 1.35
                        and min(oben) / max(unten) >= 1.12 and c1 <= 3.4 * e and c2 >= 4.2 * e)
            if (c2 / c1 >= 1.6 or getrennt) and g1 > 0.2 and g2 > 0.2:
                self.zg, self.wg = c1, c2
            else:
                m = math.sqrt(c1 * c2)
                # nur eine Gruppe: Zeichenpausen oder Wortpausen? Zeichenpausen sind viel häufiger
                # (etwa 40 % aller Pausen, Wortpausen nur etwa 8 %) – das unterscheidet auch Farnsworth.
                anteil = len(lang) / float(len(a))
                if m < 4.6 * self.einheit() or anteil > 0.22:
                    self.zg = m
                    self.wg = max(self.wg, 2.2 * m)
                else:
                    self.wg = m
        self._schwellen()

    def _schwellen(self):
        T = self.einheit()
        w = (self.punkt - self.luecke) / 2.0           # „Gewicht“: Elemente länger, Pausen kürzer
        self.schw_zeichen = max(math.sqrt(max(self.luecke, 1) * max(self.zg, 1)), (self.punkt + 3 * self.luecke) / 2.0 * 0.85)
        self.schw_zeichen = min(self.schw_zeichen, 2.6 * T)
        std_wort = 5 * T - w
        if self.wg > 1.3 * self.zg:
            # nicht genau in der Mitte, sondern näher an der Wortpause: Bei Handtastung streuen die Zeichenpausen weit
            # nach oben (3–7 Einheiten). Ein zu kurz geratener Wortabstand lässt zwei Wörter zusammenkleben, die das
            # Zerlegen (trennen) wieder auseinandernimmt – ein zerrissenes Wort („H O R ST“) bleibt dagegen zerrissen.
            self.schw_wort = self.zg ** (1.0 - WORT_ANTEIL) * self.wg ** WORT_ANTEIL
        else:
            self.schw_wort = max(std_wort, 1.6 * self.zg)
        self.schw_wort = max(self.schw_wort, 1.5 * self.schw_zeichen)


def _merkmal_zusammen(a, b):
    """Merkmale zweier Wortteile, die zu einem Wort verbunden werden."""
    if not a or not b:
        return a or b
    n = a["n"] + b["n"]
    m = dict(b)
    m["von"], m["n"] = a["von"], n
    m["pegel"] = (a["pegel"] * a["n"] + b["pegel"] * b["n"]) / n
    if a.get("f") is not None and b.get("f") is not None:
        m["f"] = (a["f"] * a["fn"] + b["f"] * b["fn"]) / (a["fn"] + b["fn"])
        m["fn"] = a["fn"] + b["fn"]
    else:
        m["f"] = a.get("f") if b.get("f") is None else b["f"]
    return m


HUELL_S = 40                         # so viele Sekunden Pegelverlauf merkt sich der Decoder (Abgleich mit Rufzeichen)
PAUSE_SCHRITT = True                 # schweigt die Station, DeepCW gleich auswerten statt auf den nächsten Takt zu warten
PAUSE_S = 0.6                        # … nach so vielen Sekunden ohne Element
PAUSE_EINHEITEN = 12                 # … mindestens aber so vielen Punktlängen (langsame Stationen)
PAUSE_RAND = 0.25                    # … Rand am Ende des Fensters dabei (sonst 1,2 s)
FUSION = True                        # Wörter beider Decoder abgleichen (für Messungen abschaltbar)


class Mischer:
    """Führt die Ausgaben beider Decoder zusammen – wortweise. Für jeden Zeitabschnitt ist festgelegt,
    welcher Decoder gilt ("e" eigener, "d" DeepCW, "x" kein Signal). Ein Wort wird von dem Decoder genommen,
    der zu seinem Beginn gilt; Wörter, die zeitlich ein schon genommenes Wort überdecken, fallen weg (so gibt es
    beim Wechsel weder doppelte noch abgeschnittene Wörter). DeepCW liefert etwa 2–3 s später – solange ein
    DeepCW-Abschnitt offen ist, wird bis dorthin zurückgehalten, damit die Reihenfolge stimmt."""

    def __init__(self, modus="auto"):
        self.modus = modus
        self.wahl = [(0.0, "e")]
        self.deep_bis = 0.0
        self.wortzeiten = deque(maxlen=160)  # (Wort, Beginn, Ende) der zuletzt ausgegebenen Wörter
        self.ruhe_bis = -1e9                 # bis hierher hat DeepCW ausgewertet, und danach schwieg die Station
        self.woerter = []                    # (Beginn, Ende, Text, Quelle, Merkmal) – fertige Wörter
        self.merk = None                     # Merkmal des Wortes, das der eigene Decoder gerade abschließt
        self.merk_vor = None                 # Merkmal eines früheren Wortteils, der mit dem laufenden Wort verbunden wurde
        self.stuecke = []                    # ausgegebene Stücke mit Merkmal: [(Text, Merkmal oder None)]
        self.offen = {"e": None, "d": None}  # [Beginn, Ende, Text] – Wort im Aufbau
        self.genommen_bis = -1e9
        self.letztes = "\n"
        self.halt = None                     # (Text, Ende, Roh, Merkmal, Beginn) – möglicher Rufzeichen-Anfang, wartet auf den Rest
        self.vorrang = []                    # [(von, bis, Quelle)] – in dieser Zeit gilt die Quelle, was auch gewählt ist
        self.calls = deque(maxlen=60)        # zuletzt ausgegebene Rufzeichen (für die Worttrennung)
        self.luecke = None                   # letzte Wortpause des eigenen Decoders: (Pause, Wortschwelle, Wortpause) in Einheiten
        self.luecke_vor = {}                 # Beginn eines Wortes → Wortpause davor
        self.versatz = deque([0.45], maxlen=9)  # Zeitversatz DeepCW − eigen (s), aus Wortpaaren mit gleichem Text
        self.d_frisch = deque(maxlen=30)     # Beginn der zuletzt gesehenen DeepCW-Wörter
        self.fusion_n = [0, 0]               # ersetzte / nachgetragene Wörter (Zähler für Messungen)

    def bekannt(self):
        """Rufzeichen, die mindestens zweimal kamen – mit denen wird zusammengeklebter Text getrennt."""
        z = {}
        for c in self.calls:
            z[c] = z.get(c, 0) + 1
        return {c for c, n in z.items() if n >= 2}

    def merkmal(self, m):
        """Der eigene Decoder meldet die Merkmale des Wortes, das er gleich abschließt."""
        self.merk = m

    def stuecke_abholen(self):
        s, self.stuecke = self.stuecke, []
        return s

    @staticmethod
    def _halten(roh, text):
        """Könnte das Ende dieses Wortes der Anfang eines Rufzeichens sein, dessen Rest im nächsten Wort kommt?"""
        teile = text.split()
        if not teile:
            return False
        letzt = teile[-1]
        if len(roh) <= 10 and _CALL_KURZ.fullmatch(letzt) and _ist_call(letzt):
            return True                                     # „G3P“ – wartet auf „QD“
        if _ist_call(letzt) and _CALL_STRENG.fullmatch(letzt):
            return False
        if len(roh) <= 10 and re.fullmatch(r"[A-Z0-9/]*[A-Z][A-Z0-9/]*[0-9]", letzt) and not letzt.endswith(("73", "88")) \
                and not letzt.isdigit():
            return True                                     # „HA3“, „DL5“
        # ein, zwei Buchstaben, die kein Kurzwort sind: „CQ POTA DE D“ (+ „G8WA“)
        return re.fullmatch(r"[A-Z]{1,2}", letzt) is not None and letzt not in LEXIKON and letzt not in ("R", "K", "E", "T")

    @staticmethod
    def _bruchstueck(w):
        """Ein, zwei, drei, vier Buchstaben, die kein bekanntes Wort sind – bei Handtastung oft der Teil eines Wortes,
        dessen Zeichenpause zu lang geriet („H“ „OR“ „ST“, „HAN“ „N“ „OVER“)."""
        return (w.isalpha() and 1 <= len(w) <= 4 and w not in LEXIKON and w not in ("R", "K")
                and _art(w, False, ()) is None)

    @staticmethod
    def _unsicher(info):
        """War die Pause vor einem Wort nur knapp eine Wortpause (näher an der Schwelle als an der Wortpause)?"""
        if not info:
            return False
        p, schwelle, wort = info
        return p < math.sqrt(schwelle * max(wort, 1.05 * schwelle))

    @staticmethod
    def _verbinden(a, b, bekannt):
        """Zwei Wörter zusammen lesen, wenn dabei über die Wortpause hinweg ein Rufzeichen entsteht. Ist das
        zweite Wort schon allein ein Rufzeichen, nur wenn das zusammengesetzte schon öfter kam."""
        if _art(b, True, bekannt) not in (None, "call"):
            return None                                   # „DL“ + „5NN“ bleibt getrennt
        if _CALL_KURZ.search(a) and _CALL_KURZ.fullmatch(_CALL_KURZ.search(a).group(0)) and a.endswith(
                _CALL_KURZ.search(a).group(0)) and _ist_call(_CALL_KURZ.search(a).group(0)):
            # das erste Wort endet schon mit einem (kurzen) Rufzeichen: nur ein kurzes, unbekanntes Stück anhängen –
            # „EA3X“ + „OP“ oder „EA3X“ + „K“ bleiben getrennt
            if not (b.isalpha() and 2 <= len(b) <= 3) or _wort_bekannt(b):
                return None
        zus = a + b
        teile = zerlegt(zus, bekannt)
        pos = 0
        for t, art in teile:
            von, pos = pos, pos + len(t)
            if art == "call" and von < len(a) < pos:
                # steckt im zweiten Wort schon ein Rufzeichen („G8WA“, „DL3NM?“), nur mit einem bekannten verbinden
                if t not in bekannt and any(y == "call" for _, y in zerlegt(b.rstrip("?"), bekannt)):
                    return None
                return " ".join(x for x, y in teile if not (y == "ee" and len(x) >= 3))
        return None

    def waehlen(self, t, q):
        if self.wahl[-1][1] != q:
            self.wahl.append((t, q))
            if len(self.wahl) > 400:
                del self.wahl[:200]

    def waehlen_ab(self, t0, q):
        """Die Wahl gilt schon seit t0 (der Durchgang hat dort begonnen, entschieden wird erst jetzt): was seither
        gewählt war, entfällt."""
        while len(self.wahl) > 1 and self.wahl[-1][0] >= t0:
            self.wahl.pop()
        if self.wahl[-1][0] >= t0:
            self.wahl[-1] = (self.wahl[-1][0], q)
        else:
            self.waehlen(t0, q)

    def quelle(self, t):
        for a, b, q in reversed(self.vorrang):
            if a <= t <= b:
                return q
        for ts, q in reversed(self.wahl):
            if ts <= t:
                return q
        return self.wahl[0][1]

    def _zeichen(self, quelle, t, z):
        w = self.offen[quelle]
        if z in (" ", "\n"):
            if w:
                merk = None
                if quelle == "e":
                    merk = _merkmal_zusammen(self.merk_vor, self.merk) if self.merk_vor else self.merk
                self.woerter.append((w[0], w[1], w[2], quelle, merk))
                self.offen[quelle] = None
            if quelle == "e":
                self.merk = None
                self.merk_vor = None
            if z == "\n" and quelle == "e":
                self.woerter.append((t, t, "\n", quelle, None))
            return
        if w is None:
            self.offen[quelle] = [t, t, z]
            if quelle == "e" and self.luecke is not None:
                self.luecke_vor[t] = self.luecke
                self.luecke = None
                if len(self.luecke_vor) > 200:
                    for k in sorted(self.luecke_vor)[:100]:
                        del self.luecke_vor[k]
        else:
            w[1] = t
            w[2] += z

    def eigen(self, t, s):
        for z in s:
            self._zeichen("e", t, z)

    def verwerfen_ab(self, t0, bis):
        """Der Empfang springt auf ein anderes Signal, das seit t0 klar stärker war. Was die Decoder ab da noch am
        alten Platz gelesen haben, stammt von dem neuen Signal (es liegt nah genug, um durch den Filter zu kommen) –
        der neue Kanal liest diese Zeit gleich noch einmal richtig. Verworfen wird nur, was erst ab t0 begann; ein
        Wort, das die alte Station vorher angefangen hat, bleibt. Rückgabe: die verworfenen Stücke."""
        weg = []
        for q in ("e", "d"):
            w = self.offen[q]
            if w and w[0] >= t0:
                weg.append(w[2])
                self.offen[q] = None
        bleibt = []
        for w in self.woerter:
            if w[2] != "\n" and w[0] >= t0:
                weg.append(w[2])
            else:
                bleibt.append(w)
        self.woerter = bleibt
        if self.halt and len(self.halt) > 4 and self.halt[4] >= t0:
            weg.append(self.halt[0])
            self.halt = None
        # in dieser Zeit gilt nur noch der eigene Decoder: er rechnet sie am neuen Platz nach, das zweite Verfahren
        # hat sie nur am alten Platz gehört
        self.vorrang.append((t0, bis, "e"))
        del self.vorrang[:-12]
        self.versatz.clear()
        self.versatz.append(0.45)
        return weg

    def eigen_verbinden(self, ende):
        """Der eigene Decoder nimmt eine Wortgrenze zurück: Das Wort, das zur Zeit „ende“ aufhörte, und das gerade
        laufende gehören zusammen – die Pause dazwischen war nur für den Takt von vorher eine Wortpause. Geht nur,
        solange das frühere Wort noch nicht ausgegeben ist (es wartet als Bruchstück auf seinen Rest oder ist eben
        erst fertig geworden). Rückgabe: ob verbunden wurde."""
        w = self.offen["e"]
        if not w:
            return False
        for i, v in enumerate(self.woerter):
            if v[3] == "e" and v[2] != "\n" and abs(v[1] - ende) < 0.02:
                del self.woerter[i]
                self.offen["e"] = [v[0], w[1], v[2] + w[2]]
                self.merk_vor = _merkmal_zusammen(v[4], self.merk_vor) if self.merk_vor else v[4]
                return True
        h = self.halt
        if h and len(h) > 4 and abs(h[1] - ende) < 0.02 and (self.modus == "eigen" or self.quelle(h[4]) == "e"):
            self.halt = None
            self.offen["e"] = [h[4], w[1], h[2] + w[2]]
            self.merk_vor = _merkmal_zusammen(h[3], self.merk_vor) if self.merk_vor else h[3]
            return True
        return False

    def deep(self, liste, bis, ruhe=None):
        for t, z in liste:
            self._zeichen("d", t, z)
        self.deep_bis = max(self.deep_bis, bis)
        if ruhe is not None:
            self.ruhe_bis = max(self.ruhe_bis, ruhe)

    def wartet(self):
        """Liegt etwas, das auf DeepCW wartet (fertige Wörter oder ein offenes DeepCW-Wort)?"""
        return bool(self.offen["d"]) or any(w[2] != "\n" for w in self.woerter)

    def _offen_d(self, jetzt):
        for i, (ts, q) in enumerate(self.wahl):
            if q == "d":
                ende = self.wahl[i + 1][0] if i + 1 < len(self.wahl) else jetzt + 99
                if ende > self.deep_bis:
                    return True
        return False

    @staticmethod
    def _glaubwuerdig(text, bekannt):
        """Besteht das Wort nur aus Stücken, die im Funkbetrieb vorkommen (Kurzwort, Rapport, Zahl, Rufzeichen)?"""
        teile = text.split()
        if not teile:
            return False
        for t in teile:
            if t == "K" or _art(t.rstrip("?"), True, bekannt) in ("wort", "rapport", "zahl", "call"):
                continue
            return False
        return True

    def _fusion(self, bereit, bek):
        """Wörter beider Decoder, die im selben Zeitabschnitt liegen, in dem DeepCW gilt, werden gepaart (DeepCW
        stempelt im Mittel 0,5 s später; der Versatz wird aus Paaren mit gleichem Text nachgeführt). Weichen sie ab,
        gilt das Wort, das im Funkbetrieb vorkommt – ein Wort, das nur der eigene Decoder gelesen hat und das
        glaubwürdig ist, wird nachgetragen (DeepCW verliert gern den Anfang)."""
        ew = [w for w in bereit if w[3] == "e" and w[2] != "\n" and self.quelle(w[0]) == "d"]
        dw = [w for w in bereit if w[3] == "d" and w[2] != "\n" and self.quelle(w[0]) == "d"]
        if not ew:
            return bereit
        vers = min(1.0, max(0.15, sorted(self.versatz)[len(self.versatz) // 2]))   # nie weiter weg als gemessen
        frei = list(ew)
        paare = []
        for d in dw:
            beste, abst = None, 1e9
            for e in frei:
                diff = d[0] - e[0]                      # Beginn gegen Beginn: die Länge des Wortes spielt keine Rolle
                if -0.3 <= diff <= 1.5 and abs(diff - vers) < abst:
                    beste, abst = e, abs(diff - vers)
            if beste is not None and abst <= 0.7:
                frei.remove(beste)
                paare.append((d, beste))
        ersatz = {}
        for d, e in paare:
            if d[2] == e[2]:
                self.versatz.append(d[0] - e[0])
            elif self._glaubwuerdig(e[2], bek) and not self._glaubwuerdig(d[2], bek):
                ersatz[id(d)] = (d[0], d[1], e[2], "d", e[4])
                self.fusion_n[0] += 1
        neu = []
        for w in bereit:
            neu.append(ersatz.get(id(w), w))
        self.d_frisch.extend(d[0] for d in dw)
        for e in frei:
            if (self._glaubwuerdig(e[2], bek) and len(e[2]) >= 2 and (e[1] + 1.5 <= self.deep_bis or e[1] <= self.ruhe_bis)
                    and not any(-0.3 <= t - e[0] <= 1.6 for t in self.d_frisch)):
                neu.append((e[0] + vers, e[1] + vers, e[2], "d", e[4]))
                self.fusion_n[1] += 1
        return sorted(neu, key=lambda w: (w[0], w[3]))

    def freigeben(self, jetzt, ende=False):
        if ende:
            for q in ("e", "d"):
                if self.offen[q]:
                    w = self.offen[q]
                    self.woerter.append((w[0], w[1], w[2], q, None))
                    self.offen[q] = None
            grenze = 1e18
        elif self.modus == "eigen":
            grenze = jetzt
        elif self.modus == "deepcw":
            grenze = self.deep_bis
        else:
            grenze = min(jetzt, self.deep_bis) if self._offen_d(jetzt) else jetzt
        bereit = sorted((w for w in self.woerter if w[1] <= grenze), key=lambda w: (w[0], w[3]))
        self.woerter = [w for w in self.woerter if w[1] > grenze]
        if self.modus == "auto" and not ende and bereit and FUSION:
            # Wörter des eigenen Decoders in einem DeepCW-Abschnitt warten, bis ihr DeepCW-Gegenstück fertig sein kann
            od = self.offen["d"]
            warten = [w for w in bereit if w[3] == "e" and w[2] != "\n" and self.quelle(w[0]) == "d"
                      and ((w[1] + 1.5 > self.deep_bis and w[1] > self.ruhe_bis)
                           or (od and od[0] <= (w[0] + w[1]) / 2.0 + 1.4))]
            if warten:
                # Was nach dem ersten wartenden Wort begann, wartet mit: sonst überholt ein späteres Wort das wartende,
                # und das wartende fiele danach als „schon ausgegeben“ ganz weg.
                ab = min(w[0] for w in warten)
                warten = [w for w in bereit if w[0] > ab or any(w is x for x in warten)]
                self.woerter.extend(warten)
                bereit = [w for w in bereit if not any(w is x for x in warten)]
            bereit = self._fusion(bereit, self.bekannt()) if bereit else bereit
        out = []

        def ausgeben(text, e, merk=None, b=None):
            if not text:
                return
            for wort in text.split():
                self.wortzeiten.append((wort, e if b is None else b, e))
            if self.letztes not in ("\n", " ", ""):
                out.append(" ")
                self.stuecke.append((" ", None))
            out.append(text)
            self.stuecke.append((text, merk))
            self.letztes = text[-1]
            self.letztes_wort = text.split()[-1] if text.split() else ""
            self.genommen_bis = max(self.genommen_bis, e)
            for t in text.split():
                if _CALL_STRENG.fullmatch(t) and _ist_call(t):
                    self.calls.append(t)

        def halt_los():
            if self.halt:
                ausgeben(self.halt[0], self.halt[1], self.halt[3], self.halt[4] if len(self.halt) > 4 else None)
                self.halt = None

        for b, e, text, q, merk in bereit:
            gilt = self.quelle(b)
            if self.modus == "eigen":
                ok = q == "e"
            elif self.modus == "deepcw":
                ok = q == "d" and gilt != "x"
            else:
                ok = q == gilt or (text == "\n" and q == "e")
                if not ok and text != "\n" and {q, gilt} == {"e", "d"}:
                    # Wechsel zwischen den Decodern mitten im Text. Ein Wort gehört dem, der bei seinem Beginn galt –
                    # reicht ein Wort des einen über den Wechsel hinaus, fehlte sonst ein Stück: sein Wort fällt weg
                    # (es begann zur Zeit des anderen), und die Wörter des anderen ab dem Wechsel auch.
                    andere = self.offen[gilt] if gilt == "e" else self.offen["d"]
                    if q == "e" and andere and andere[0] <= b and self.quelle(andere[0]) == "e":
                        # DeepCW hängt noch an einem Wort, das vor dem Wechsel begann und deshalb wegfallen wird:
                        # solange gilt weiter der eigene Decoder
                        ok = True
                    elif self.quelle(e) == q:
                        # dieses Wort reicht über den Wechsel: bis zu seinem Ende gilt weiter, wer vorher galt
                        ts = next((t for t, x in self.wahl if b < t <= e and x == q), b)
                        self.vorrang.append((ts, e, gilt))
                        del self.vorrang[:-12]
            if not ok or (text != "\n" and b < self.genommen_bis - 0.15):
                continue
            if text == "\n":
                halt_los()
                if self.letztes != "\n":
                    out.append("\n")
                    self.stuecke.append(("\n", None))
                    self.letztes = "\n"
                continue
            roh = text
            bek = self.bekannt()
            text = trennen(roh, bekannt=bek)
            # Rufzeichen mit zu langer Pause in der Mitte: „HA3“ + „GU“ → „HA3GU“, „CQ POTA DE D“ + „G8WA“ →
            # „CQ POTA DE DG8WA“. Ein Wort, dessen Ende wie der Anfang eines Rufzeichens aussieht, wartet kurz auf
            # das nächste.
            luecke = self.luecke_vor.pop(b, None) if q == "e" else None
            if self.halt and len(self.halt) > 4 and b < self.halt[4] - 0.05:
                # Dieses Wort begann vor dem zurückgehaltenen (DeepCW liefert später): es kommt zuerst. Reicht es
                # über das zurückgehaltene hinweg, steckt jenes schon darin und fällt weg.
                h, self.halt = self.halt, None
                ausgeben(text, e, merk, b)
                if e <= h[4] - 0.15:
                    self.halt = h
                continue
            if self.halt:
                if b - self.halt[1] < 1.5 and len(roh) <= 8:
                    neu = self._verbinden(self.halt[2], roh, bek)
                    if neu:
                        merk = _merkmal_zusammen(self.halt[3], merk)
                        b0 = self.halt[4] if len(self.halt) > 4 else b
                        self.halt = None
                        ausgeben(neu, e, merk, b0)
                        continue
                # Bruchstück + unbekanntes Stück nach knapper Wortpause: ein Wort („H“ + „ORST“ → HORST)
                if (self._bruchstueck(self.halt[2]) and roh.isalpha() and _art(roh, True, bek) is None
                        and self._unsicher(luecke) and len(self.halt[2] + roh) <= 12):
                    roh = self.halt[2] + roh
                    merk = _merkmal_zusammen(self.halt[3], merk)
                    if len(self.halt) > 4:
                        b = min(b, self.halt[4])
                    self.halt = None
                    text = trennen(roh, bekannt=bek)
                else:
                    halt_los()
                    if b < self.genommen_bis - 0.15:
                        continue              # dasselbe Stück noch einmal vom anderen Decoder (Wechsel mitten im Wort)
            # Nach einem Rapport („5NN“) kommt im Contest der Staat oder die Provinz („ON“, „NS“) – das ist kein
            # Bruchstück, auf dessen Rest man warten müsste, sondern das letzte Wort der Aussendung: sofort zeigen.
            nach_rapport = getattr(self, "letztes_wort", "") in RAPPORTE and roh.isalpha() and 2 <= len(roh) <= 3
            if not ende and not nach_rapport and (self._halten(roh, text) or self._bruchstueck(roh)):
                self.halt = (text, e, roh, merk, b)
                continue
            ausgeben(text, e, merk, b)
        if self.halt and (ende or (jetzt - self.halt[1] > 2.5 and not self.offen["e"] and not self.offen["d"])):
            halt_los()
        return "".join(out)


class Decoder:
    def __init__(self, afc_von=300, afc_bis=1200, wpm_min=5, wpm_max=50, modus="auto", deepcw=None):
        """modus: "auto" (je nach Signal der bessere), "eigen" (nur eigener Decoder), "deepcw" (nur DeepCW)."""
        self.afc_von, self.afc_bis = float(afc_von), float(afc_bis)
        self.wpm_min, self.wpm_max = wpm_min, wpm_max
        self.modus = modus
        self.deep = deepcw
        if self.deep is None and modus != "eigen":
            try:
                import dxm_cw_deepcw as cwk_deepcw
                self.deep = cwk_deepcw.DeepCw()
            except Exception:
                self.deep = None
        if self.deep is not None and not self.deep.verfuegbar:
            self.deep_fehler = self.deep.fehler
            self.deep = None
        if self.deep is None:
            self.modus = "eigen"
        self.deep_fehler = getattr(self, "deep_fehler", "")
        self.empfindlichkeit_setzen(1)
        self.filter_setzen(2, 0)
        self.spur_ruht = False
        self.spur = deque(maxlen=SPUR_N)     # Abgriff für die Anzeige: (Pegel hinter dem Filter, Schwelle „an“, Ton an?)
        self.h = _tiefpass(170.0)[::-1].copy()
        self.h_deep = _tiefpass(110.0).real.copy()
        self.hann = np.hanning(NFFT).astype(np.float32)
        self.afc_an = True
        self.auto = True
        self.manuell = False                 # Pitch per Klick gewählt: nicht von selbst wegspringen
        self.mitte = None                    # CW-Pitch des Funkgeräts (Hz), wird bei der AFC-Suche bevorzugt
        self.pitch = 0.0
        self.fein = False                    # Feinnachführung auch bei AFC aus (Mehrfach-Decoder: fester Kanal)
        self.unsicher_an = False             # Zeichen, deren Lesart auf der Kippe stand, als „·“ zeigen
        self.spek_fremd = False              # Spektrum kommt von außen (spek_einspeisen), nicht selbst rechnen
        self.alles_neu()

    # ------------------------------------------------------------------
    def alles_neu(self):
        self.spek = None
        self.spek_lang = None
        self.nachbarn = []
        self.tempo_merk = {}                 # Tempo je Station (Pitch), damit nach einem Sprung zurück nicht neu gelernt wird
        self.spek_buf = np.zeros(NFFT, dtype=np.float32)
        self.spek_takt = 0
        self.t = 0                           # Abtastungen gesamt (12 kHz)
        self.roh = np.zeros(0, dtype=np.float32)   # die letzten 2 s Ton (für einen Sprung auf ein anderes Signal)
        self.besser_seit = 0.0
        self.zz = 0                          # verarbeitete Abtastungen nach dem Herunterteilen (Zeitbasis)
        self.huell = np.zeros(int(HUELL_S * FS2), dtype=np.float32)    # Pegel des gefassten Signals, Platz = zz
        self.mischer = Mischer(self.modus)
        self.stuecke = []                    # zuletzt ausgegeben: [(Text, Merkmal)] (siehe Mischer)
        self.wahl = "e"
        self.phase700 = 0.0
        self.bb_deep = np.zeros(TAPS - 1, dtype=np.complex128)
        if self.deep is not None:
            self.deep.zuruecksetzen()
        self.pitch = 0.0
        self.pitch_start = 0.0
        self.gefasst = False
        self._kanal_neu()

    def _kanal_neu(self):
        self.phase = 0.0
        self.bb = np.zeros(TAPS - 1, dtype=np.complex128)
        self.next_out = TAPS - 1
        self.z_hist = np.zeros(HIST, dtype=np.complex128)
        self.bank_fen = [np.zeros(0) for _ in BANK]
        self.bank_d = [0.0 for _ in BANK]
        self.bank_takt = 0
        self.bank_folge = 0
        self.langsam_folge = 0
        self.rh_z = deque()                  # Basisband der letzten RH_FENSTER Sekunden (für das Tempo aus dem Rhythmus)
        self.rh_n = 0
        self.rh_vor = None                   # Punktlänge (ms) der vorigen Schätzung, wenn ihr zu trauen war
        # Lesen als Folge (dxm_cw_folge): liest mit, sobald das Tempo steht; ist es eingeschaltet, gilt sein Text an
        # der Stelle des Textes aus der Schwelle
        self.folge = dxm_cw_folge.Leser(FS2)
        self.folge_t0 = None                 # Zeit (s, Zeitbasis des Decoders) des ersten Werts im Leser
        self.folge_u = None                  # Punktlänge (ms) für das Lesen als Folge
        self.rh_folge = 0                    # so viele Schätzungen hintereinander sagen dasselbe
        self.q_sig = 0.0                     # typischer Abstand der Elemente zum Rauschen nebenan
        self.q_abfall = math.exp(-1.0 / (8.0 * FS2))
        self.rn_rest = np.zeros(0)
        self.sig_merk = 0.0
        self.tempo = Tempo(wpm_min=self.wpm_min, wpm_max=self.wpm_max)
        self.tempo.fest = not getattr(self, "tempo_auto", True)
        self.tempo.streng = getattr(self, "fest_streng", False)
        if self.tempo.fest and getattr(self, "fest_takt", None):
            self.tempo.punkt, self.tempo.strich = self.fest_takt
            self.tempo.luecke = self.tempo.punkt
            self.tempo.zg, self.tempo.wg = 3 * self.tempo.punkt, 7 * self.tempo.punkt
            self.tempo.schw_strich = math.sqrt(self.tempo.punkt * self.tempo.strich)
            self.tempo._schwellen()
        self.lernen = True
        self.lern_z = []
        self.lern_start = self.z_hist.copy()
        self.lern_abt = 0
        self.lern_marken = 0
        self.lern_laeufe = []                # Elemente und Pausen der Lernzeit (an?, ms)
        self.zz = int(round(self.t / float(DEZ)))       # Zeit wie im Ton (auch nach REACQUIRE)
        self.lern_zz = self.zz
        self.text = []
        self.anzahl_zeichen = 0
        self.letztes = "\n"
        self._takt_neu()

    def _takt_neu(self):
        """Zustand der Schwelle und der Zeichenerkennung (Tempo bleibt)."""
        self.fenster = deque(maxlen=int(2.0 * FS2))        # Pegel für die Schwelle
        self.rausch_fenster = deque(maxlen=int(4.0 * FS2))
        self.q_fenster = deque(maxlen=int(3.0 * FS2))    # Pegel geteilt durch Rauschen nebenan (AGC-fest)
        self.amp_hist = deque(maxlen=150)                   # letzte Pegel (für den Anfang eines Elements)
        self.wort_laeufe = []                               # Elemente und Pausen des laufenden Wortes (ms)
        self.laeufe_fertig = []                             # die des eben fertigen Wortes
        self.wort_gipfel = []                               # Pegel je Element des laufenden Wortes
        self.gipfel_fertig = []                             # die des eben fertigen Wortes
        self.wort_text = ""                                 # schon erkannte Zeichen dieses Wortes
        self.wort_arten = ""                                # so wurden seine Elemente gelesen („.“ / „-“)
        self.wort_nr = 0                                    # Wörter seit der letzten langen Pause (0: erstes Wort)
        self.grenzen = []                                   # die letzten Wortgrenzen dieser Zeile (zum Nachprüfen)
        self.dq = 0.0
        self.q_gut_zz = -10 ** 9                            # zuletzt war dq klar über dem von Rauschen
        self.zaehler = 0
        self.schw_an = self.schw_aus = 1e9
        self.an = self.aus = 1e9                            # Schwellen dieses Augenblicks (mit Schwund-Nachführung)
        self.gipfel = 0.0                                   # Gipfel des zuletzt gelesenen Elements
        self.lauf_gipfel = 0.0                              # Gipfel des laufenden Elements
        self.gipfel_zeit = deque(maxlen=64)                 # (Abtastung, Gipfel) der letzten Elemente
        self.fenster_n = deque(maxlen=int(2.0 * FS2))      # Pegel geteilt durch den Pegel der letzten Elemente
        self.dp_n = 0.0                                     # Trennmaß davon (bleibt bei Schwund oben)
        self.pegel_jetzt = 0.0                              # Pegel der letzten Elemente (Median ihrer Gipfel)
        self.lok_max = deque()               # gleitendes Maximum des Pegels (Abtastung, Wert)
        self.lok_an = False                  # Schwund erkannt: Schwelle folgt dem Spitzenpegel
        self.ueber = deque(maxlen=int(GIPFEL_LEISE_S * FS2))  # je Abtastung: über GIPFEL_SIGMA_LEISE·σ?
        self.ueber_n = 0
        self.tal = False                                    # Pegel der letzten Elemente weit unter dem der letzten s
        self.schnell = False                                # schneller, tiefer Schwund (je halbe Sekunde bestimmt)
        self.signal = 0.0
        self.sigma = 1e-9
        self.snr = None
        self.snr_glatt = None
        self.dp = 0.0
        self.dp_lang = 0.0
        self.offen_zu = False
        self.marke = False
        self.lauf = 0                        # Länge des offenen Laufs (Abtastungen 500 Hz)
        self.offen = None                    # (marke?, dauer) – fertiger Lauf, wartet auf Entprell-Prüfung
        self.muster = ""
        self.zeichen_t = None                # Zeit, zu der das laufende Zeichen begann
        self.innen = []                      # Pausen im Zeichen (ms), für Teilungsversuche
        self.ausgegeben = {"zeichen": False, "wort": False, "zeile": False}
        self.ohne_marke = 0.0                # Sekunden ohne Element
        self.durchgang_ab = None             # Zeit, zu der nach einer Pause der laufende Durchgang begann
        self.gut_seit = self.schwach_seit = 0.0
        self.marken_seit_start = 0
        self.pegel_summe, self.pegel_n = 0.0, 0
        self.pegel_zu = False                # in dieser halben Sekunde war nur Rauschen da (Sperre zu, Trennmaß unten)
        self.pegel_verlauf = deque(maxlen=12)   # je halbe Sekunde: Pegel der Elemente; 0 = keine; −1 = keine, nur Rauschen
        self.pause_klar = False              # vor dem laufenden Durchgang war wirklich Pause (nur Rauschen)
        self.phase_summe = 0.0
        self.phase_n = 0
        self.letzte_y = None
        self._wm_neu()

    def _wm_neu(self):
        """Merkmale des laufenden Wortes: Pegel, Tonhöhe und Elementlängen – daran erkennt die Anzeige, ob
        eine andere Station gibt (Durchgang), auch auf derselben Frequenz."""
        self.wm_amp, self.wm_n = 0.0, 0
        self.wm_f, self.wm_fn = 0.0, 0
        self.wm_marken = []
        self.wm_von = None

    # ------------------------------------------------------------------
    # Bedienung
    def reacquire(self):
        self.manuell = False
        p = self.pitch
        self.alles_neu()
        self.pitch = 0.0
        return p

    def unterbrechung(self):
        """Der Ton hängt nicht mehr zusammen (am VFO gedreht): angefangenes Zeichen und Wort, Tonhöhe, Schwellen und
        der 2-s-Puffer gehören zur alten Frequenz und werden verworfen – sonst steht ein Bruchstück der alten Station
        vor der neuen. Rückgabe: Zeilenwechsel, wenn eine Station gefasst war."""
        war = self.gefasst
        self.reacquire()
        return "\n" if war else ""

    def pitch_setzen(self, hz, manuell=True, nachrechnen=True):
        """Pitch von Hand (Klick in den Wasserfall): die letzten 2 s werden gleich mit ausgewertet. Nach dem
        Abstimmen des Funkgeräts (nachrechnen=False) nicht – da lag die Station im alten Ton noch woanders."""
        self.gefasst = True
        if not nachrechnen:
            self.roh = np.zeros(0, dtype=np.float32)
        self._springen(hz)
        self.manuell = manuell
        self.klick_t = self.t

    def unsicher_setzen(self, an):
        """Schalter „Unsichere Zeichen als ·“ (Einstellungen → Decoder)."""
        self.unsicher_an = bool(an)

    def afc_setzen(self, an):
        self.afc_an = bool(an)

    def auto_setzen(self, an):
        """AUTO aus: Tempo bleibt fest (hilft bei schwachen Signalen, wenn das Tempo bekannt ist) – und zwar das Tempo
        von jetzt, auch nach einem Sprung auf ein anderes Signal."""
        self.tempo_auto = bool(an)
        self.tempo.fest = not self.tempo_auto
        self.fest_takt = None if self.tempo_auto else (self.tempo.punkt, self.tempo.strich)

    def streng_setzen(self, an):
        """Festes Tempo (AUTO aus) streng: auch das Wiederfinden des Takts bei ganz anderem Muster ist aus. Die Pausen
        werden weiter gelernt. Aus (Vorgabe): ein klar anderes Muster der letzten Elemente korrigiert das feste Tempo."""
        self.fest_streng = bool(an)
        self.tempo.streng = self.fest_streng

    def modus_setzen(self, modus):
        """"auto", "eigen" oder "deepcw" – im laufenden Betrieb umschaltbar."""
        if modus != "eigen" and self.deep is None:
            try:
                import dxm_cw_deepcw as cwk_deepcw
                d = cwk_deepcw.DeepCw()
                self.deep = d if d.verfuegbar else None
            except Exception:
                self.deep = None
        alt_modus = self.modus
        self.modus = modus if (modus == "eigen" or self.deep is not None) else "eigen"
        self.mischer.modus = self.modus
        if self.deep is not None and alt_modus == "eigen" and self.modus != "eigen":
            # DeepCW bekam im Modus „eigen“ keinen Ton: sein Puffer stammt noch von früher
            self.deep.zuruecksetzen()

    def bereiche_setzen(self, afc_von, afc_bis, wpm_min, wpm_max):
        self.afc_von, self.afc_bis = float(afc_von), float(afc_bis)
        self.wpm_min, self.wpm_max = int(wpm_min), int(wpm_max)

    # ------------------------------------------------------------------
    def zustand(self):
        lock = "suche"
        if self.gefasst and self.snr_glatt is not None:
            if self.snr_glatt >= 8 and not self.lernen and self.ohne_marke < 4:
                lock = "lock"
            elif self.snr_glatt >= 4.5:
                lock = "schwach"
        return {"lock": lock, "pitch": self.pitch if self.gefasst else None,
                "dpitch": self.pitch - self.pitch_start if self.gefasst else 0.0,
                "wpm": self.tempo.wpm() if self.gefasst and not self.lernen else None,
                "snr": self.snr_glatt, "afc": self.afc_an, "zeichen": self.anzahl_zeichen,
                "quelle": ("DeepCW" if self.wahl == "d" else "eigener") if self.modus == "auto"
                else ("DeepCW" if self.modus == "deepcw" else "eigener"),
                "modus": self.modus, "deepcw": self.deep is not None, "deepcw_fehler": self.deep_fehler,
                "filter_hz": self.filter_hz(),
                "deepcw_bereit": bool(self.deep is not None and getattr(self.deep, "bereit", False))}

    # ------------------------------------------------------------------
    def verarbeiten(self, pcm):
        """Neue Abtastwerte (int16 oder float, 12 kHz). Rückgabe: neu dekodierter Text."""
        x = np.asarray(pcm)
        if x.dtype == np.int16:
            x = x.astype(np.float32) / 32768.0
        else:
            x = x.astype(np.float32)
        if not len(x):
            return ""
        self.text = []
        if not self.spek_fremd:
            self._spektrum(x)
        if self.gefasst:
            self._kanal(x)
        self.t += len(x)
        self.roh = np.concatenate((self.roh, x))[-2 * RATE:]
        t = self.mischer.freigeben(self.zz / FS2)
        self.stuecke = self.mischer.stuecke_abholen()
        return t

    def pegelverlauf(self, von, bis):
        """Pegel des gefassten Signals zwischen zwei Zeiten (Sekunden, Zeitbasis des Decoders) – FS2 Werte je
        Sekunde, höchstens die letzten HUELL_S Sekunden. None, wenn dort (noch) nichts liegt."""
        n = len(self.huell)
        zz = self.zz
        a = max(int(von * FS2), zz - n + 1, 1)
        b = min(int(bis * FS2), zz)
        if b - a < int(0.3 * FS2):
            return None
        return self.huell[np.arange(a, b + 1) % n].astype(float)

    def signal_guete(self, gelesen, kandidaten, sekunden=15.0):
        """Wie gut passen die Rufzeichen zu dem Signal, aus dem „gelesen“ stammt? {Rufzeichen: −1 … 1} oder None,
        wenn das Wort nicht (mehr) zu finden ist. Ohne „gelesen“: zum Signal der letzten „sekunden“ (irgendwo darin).
        Darf aus einem anderen Thread gerufen werden (liest nur)."""
        import cwk_abgleich
        if not gelesen:
            jetzt = self.zz / FS2
            pegel = self.pegelverlauf(jetzt - sekunden, jetzt)
            if pegel is None or self.lernen or not self.gefasst or self.ohne_marke > sekunden - 3.0:
                return None             # nur Rauschen: darin fände sich immer irgendein Muster
            halb = pegel[:len(pegel) // 2 * 2].reshape(-1, 2).mean(axis=1)
            return cwk_abgleich.vergleichen(halb, FS2 / 2.0, self.tempo.wpm(), kandidaten)
        z = None
        for _ in range(3):
            try:
                woerter = list(self.mischer.wortzeiten)
                break
            except RuntimeError:               # wird gerade ergänzt
                woerter = []
        for w, b, e in reversed(woerter):
            if w == gelesen:
                z = (b, e)
                break
        jetzt = self.zz / FS2
        if z is None or jetzt - z[1] > HUELL_S - 8:
            return None
        wpm = self.tempo.wpm()
        u = 1.2 / max(5.0, wpm)
        # Die Zeiten sind die Anfänge des ersten und des letzten Zeichens (DeepCW stempelt rund 0,5 s später):
        # davor Luft für den Versatz, danach für das letzte Zeichen (eine Ziffer dauert bis zu 19 Punktlängen)
        pegel = self.pegelverlauf(z[0] - 1.0 - 4 * u, z[1] + 24 * u + 0.6)
        if pegel is None:
            return None
        halb = pegel[:len(pegel) // 2 * 2].reshape(-1, 2).mean(axis=1)          # 250 Werte je Sekunde genügen
        return cwk_abgleich.vergleichen(halb, FS2 / 2.0, wpm, kandidaten)

    def ende(self):
        """Am Dateiende: alles Offene ausgeben (auch was DeepCW noch zurückhält)."""
        if getattr(self, "folge_an", False) and self.folge_t0 is not None and not self.lernen:
            self._folge_lesen(alles=True)
            self.mischer.eigen(self.zz / FS2, " ")
        if self.deep is not None and self.gefasst and self.modus != "eigen":
            self.mischer.deep(self.deep.schritt(ende=True), 1e18)
        t = self.mischer.freigeben(self.zz / FS2, ende=True)
        self.stuecke = self.mischer.stuecke_abholen()
        return t

    # ---------- 1. AFC-Suche ----------
    def _spektrum(self, x):
        n = len(x)
        if n >= NFFT:
            self.spek_buf = x[-NFFT:].copy()
        else:
            self.spek_buf = np.concatenate((self.spek_buf[n:], x))
        self.spek_takt += n
        if self.spek_takt < 1200:
            return
        self.spek_takt = 0
        p = np.abs(np.fft.rfft(self.spek_buf * self.hann)) ** 2
        self.spek = p if self.spek is None else 0.8 * self.spek + 0.2 * p
        self.spek_lang = p if self.spek_lang is None else 0.97 * self.spek_lang + 0.03 * p
        hz = RATE / NFFT
        if self.gefasst:
            self._nachbarn_suchen(hz)
            self._spitze_hier(hz)
        if not self.afc_an and self.gefasst:
            return
        k0, k1 = int(self.afc_von / hz), int(self.afc_bis / hz)
        boden = durchlass_boden(self.spek, hz) + 1e-20
        glatt = np.convolve(self.spek, np.ones(3) / 3.0, mode="same")
        db = 10.0 * np.log10(np.maximum(glatt, 1e-30) / boden)
        wert = db - self._abzug(np.arange(len(glatt)) * hz)
        k = k0 + int(np.argmax(wert[k0:k1]))
        verh = glatt[k] / boden
        if 1 <= k < len(glatt) - 1:
            a, b, c = glatt[k - 1], glatt[k], glatt[k + 1]
            d = 0.5 * (a - c) / (a - 2 * b + c) if (a - 2 * b + c) != 0 else 0.0
            f = (k + max(-0.5, min(0.5, d))) * hz
        else:
            f = k * hz
        self.kandidat = (f, verh)
        if not self.gefasst:
            if verh > (4.0 if self.t > 2 * RATE else 6.0) and self.t > RATE * 0.6:
                self.gefasst = True
                self._springen(f)
            return
        # Umspringen nur, wenn woanders klar mehr los ist als hier – gerechnet mit Abzug für den Abstand zur Mitte
        # (CW-Pitch des Funkgeräts: dort liegt die Station, auf die abgestimmt ist) und mit Vorrang für das
        # gefasste Signal, solange es sendet. So bleibt der Decoder bei Contest-Betrieb auf der Station und
        # springt nicht in jeder Pause zum Nachbarn; antwortet die Gegenstation etwas daneben, wird sie gefunden.
        kp = int(round(self.pitch / hz))
        hier = float(np.max(db[max(0, kp - 2):kp + 3])) if 0 <= kp < len(db) else 0.0
        hier -= float(self._abzug(np.array([self.pitch]))[0])
        if self.ohne_marke < 0.6:
            hier += 6.0
        if verh > 6.0 and abs(f - self.pitch) > 20 and wert[k] > hier + 3.0:
            self.besser_seit += 0.1
        else:
            self.besser_seit = 0.0
        # Auf Rauschen gefasst und dort noch kein Zeichen gesehen, und jetzt kommt woanders ein klares Signal:
        # sofort dorthin (es steht noch kein Text da, der verloren ginge) – die letzten 2 s liest der neue Kanal
        # gleich mit, also auch den Anfang dieses Signals.
        if (self.afc_an and not self.manuell and self.lernen and self.lern_marken < LEER_MARKEN
                and self.besser_seit >= 0.1 and abs(f - self.pitch) > 20):
            self._springen(f)
            return
        # von Hand gewählt: mindestens 3 s dort bleiben, danach nur weg, wenn dort nichts kommt
        seit_klick = (self.t - getattr(self, "klick_t", -10 ** 9)) / float(RATE)
        frei = not self.manuell or seit_klick > 3.0 and (
            self.ohne_marke > 3.0 or (self.snr_glatt is not None and self.snr_glatt < 4.0))
        if not self.afc_an or not frei or abs(f - self.pitch) <= 20:
            return
        if self.besser_seit >= 0.8 or self.ohne_marke > 5.0 and verh > 4.0:
            self.manuell = False
            jetzt = self.zz / FS2
            if self.besser_seit >= 0.8:
                # Das andere Signal ist schon eine Weile klar stärker. Liegt es nah daneben, kamen seine ersten
                # Zeichen durch den Filter und stehen als Fetzen am alten Platz („TEST T“ vor dem Anrufer) – weg damit,
                # der neue Kanal liest die letzten 2 s gleich selbst.
                ab = jetzt - self.besser_seit - 0.35
                self.mischer.verwerfen_ab(ab, jetzt)
            else:
                ab = jetzt - len(self.roh) / float(RATE)
            # Der Zeilenwechsel gehört vor das, was der neue Kanal gleich aus den letzten 2 s liest. Mit der Zeit von
            # jetzt stünde er mitten im ersten Wort der neuen Station („D“, Zeilenwechsel, „L1N“).
            self._ausgabe("\n", ab)
            self._springen(f)

    def spek_einspeisen(self, p):
        """Spektrum (|rfft|² über NFFT Werte mit Hann-Fenster) von außen – der Mehrfach-Decoder rechnet es einmal
        für alle Kanäle. Wirkung wie _spektrum bei AFC aus."""
        self.spek = p if self.spek is None else 0.8 * self.spek + 0.2 * p
        self.spek_lang = p if self.spek_lang is None else 0.97 * self.spek_lang + 0.03 * p
        if self.gefasst:
            hz = RATE / NFFT
            self._nachbarn_suchen(hz)
            self._spitze_hier(hz)

    def pitch_verschieben(self, df, nur_pitch=False):
        """Alle Tonhöhen um df Hz verschieben (Funkgerät wurde verstimmt) – ohne Neubeginn, Tempo bleibt.
        nur_pitch: nur den eigenen Kanal nachziehen (Station driftet), Nachbarn und Spektrum bleiben."""
        if not self.gefasst or not self.pitch:
            return
        self.pitch += df
        self.pitch_start += df
        if getattr(self, "spitze", None) is not None:
            self.spitze += df
        if nur_pitch:
            return
        self.nachbarn = [f + df for f in getattr(self, "nachbarn", [])]
        self.spek = self.spek_lang = None
        self.roh = np.zeros(0, dtype=np.float32)

    def offenes_wort(self):
        """Das Wort, das gerade gelesen wird (noch ohne Wortpause dahinter)."""
        w = self.mischer.offen.get("d" if self.modus == "deepcw" else "e")
        return w[2] if w else ""

    def _spitze_hier(self, hz):
        """Wo liegt das Maximum im Spektrum dicht am Pitch (±25 Hz)? Daran hält sich die Feinnachführung – sie darf
        nicht weiter als 6 Hz davon weglaufen (sonst ziehen Nachbarn oder Rauschen den Pitch weg)."""
        g = np.convolve(self.spek, np.ones(3) / 3.0, mode="same")
        k0, k1 = int((self.pitch - 25.0) / hz), int((self.pitch + 25.0) / hz) + 1
        if k0 < 1 or k1 >= len(g) - 1:
            return
        k = k0 + int(np.argmax(g[k0:k1]))
        if g[k] > 4.0 * durchlass_boden(self.spek, hz):
            a, b, c = g[k - 1], g[k], g[k + 1]
            d = 0.5 * (a - c) / (a - 2 * b + c) if (a - 2 * b + c) != 0 else 0.0
            self.spitze = (k + max(-0.5, min(0.5, d))) * hz

    def _abzug(self, f):
        """dB-Abzug je nach Abstand zur Mitte: 6 dB je 50 Hz, höchstens 15 dB (ohne eingestellte Mitte: keiner).
        Die Mitte entscheidet zwischen ähnlich starken Signalen – eine klare Station weiter weg wird trotzdem
        gefunden, auch wenn das Funkgerät nicht genau auf sie abgestimmt ist."""
        if not self.mitte:
            return np.zeros(len(f))
        return np.minimum(15.0, 6.0 * np.abs(np.asarray(f, dtype=float) - self.mitte) / 50.0)

    def mitte_setzen(self, hz):
        """CW-Pitch des Funkgeräts (Hz) – dort liegt die Station, auf die abgestimmt ist. None/0: keine Mitte."""
        self.mitte = float(hz) if hz else None

    def _nachbarn_suchen(self, hz):
        """Andere Stationen dicht neben dem gefassten Signal (18–165 Hz daneben) finden. Ab 40 Hz werden sie im
        Kanal ausgeblendet (Nullstelle) – sonst kommen sie in den Pausen durch, besonders wenn die AGC des
        Funkgeräts sie dort hochregelt."""
        g = np.convolve(self.spek_lang, np.ones(3) / 3.0, mode="same")
        boden = durchlass_boden(self.spek_lang, hz) + 1e-20
        kp = int(round(self.pitch / hz))
        if not 0 <= kp < len(g):
            self.nachbarn = []
            return
        eigen = float(np.max(g[max(0, kp - 2):kp + 3]))
        kand = []
        for k in range(max(5, kp - int(165 / hz)), min(len(g) - 5, kp + int(165 / hz) + 1)):
            if abs(k - kp) * hz < 18.0:
                continue
            v = g[k]
            if v < 10.0 * boden or v < eigen * 10 ** (-2.5) or v < g[k - 1] or v < g[k + 1]:
                continue
            if v < 2.0 * g[k - 4] or v < 2.0 * g[k + 4]:
                continue
            a, b, c = g[k - 1], g[k], g[k + 1]
            d = 0.5 * (a - c) / (a - 2 * b + c) if (a - 2 * b + c) != 0 else 0.0
            kand.append((v, (k + max(-0.5, min(0.5, d))) * hz))
        kand.sort(reverse=True)
        self.nachbarn = [f for _, f in kand[:3]]

    def _ausblenden(self, z):
        """Nullstellen bei den Nachbarstationen (Basisband, 500 Hz), Verstärkung beim Signal selbst = 1."""
        for fn in getattr(self, "nachbarn", []):
            d = fn - self.pitch
            if not 40.0 <= abs(d) <= 170.0:
                continue
            c = np.exp(2j * math.pi * d / FS2)
            vor = np.concatenate((z[:1], z[:-1]))
            z = (z - c * vor) / (1.0 - c)
        return z

    def _springen(self, f):
        """Auf ein anderes Signal gehen und die letzten 2 s Ton gleich mit dem neuen Pitch auswerten –
        so geht der Anfang des neuen Durchgangs nicht verloren."""
        if self.gefasst and self.pitch and not self.lernen and self.marken_seit_start >= 10:
            self.tempo_merk[round(self.pitch)] = (copy.deepcopy(self.tempo), self.t)
        alt = self.pitch
        self.pitch = float(f)
        self.spitze = float(f)
        # Nachbarn gleich für den neuen Pitch bestimmen – die eben verlassene Station gehört sicher dazu (sonst käme
        # ihr Ende beim Nachrechnen der letzten 2 s als Fetzen durch)
        if self.spek_lang is not None:
            self._nachbarn_suchen(RATE / NFFT)
        if alt and 40.0 <= abs(alt - self.pitch) <= 170.0 and all(abs(fn - alt) > 10 for fn in self.nachbarn):
            self.nachbarn = [alt] + self.nachbarn[:2]
        self.pitch_start = float(f)
        self.besser_seit = 0.0
        rest = self.roh
        t_jetzt = self.t
        self.t = t_jetzt - len(rest)
        self._kanal_neu()
        # diese Station war schon einmal dran (z. B. Contest: Station und Anrufer wechseln sich ab)? Dann ihr Tempo
        merk = [(abs(p - f), p) for p, (_, t) in self.tempo_merk.items() if abs(p - f) <= 15 and t_jetzt - t < 120 * RATE]
        if merk:
            alt = self.tempo_merk[min(merk)[1]][0]
            self.tempo = copy.deepcopy(alt)
            self.tempo.fest = not getattr(self, "tempo_auto", True)
            self.tempo.streng = getattr(self, "fest_streng", False)
            self.tempo.pausen_neu()
            # nur Startwert: ein anderer Anrufer auf fast derselben Tonhöhe kann ein ganz anderes Tempo haben,
            # deshalb bleibt die Lernzeit (sie prüft das Muster gegen diesen Startwert und korrigiert ihn)
            self.lernen = True
        if len(rest):
            self._kanal(rest, deep=False)
            # Der Pegelverlauf beginnt hier neu: In den nachgerechneten 2 s steckt noch das Ende der vorigen Station
            # (durch den Filter gedämpft) – neben der neuen sähe das aus wie tiefer Schwund.
            self.pegel_verlauf.clear()
            self.pegel_summe, self.pegel_n, self.pegel_zu = 0.0, 0, False
            self.schnell = False
        self.t = t_jetzt

    # ---------- 2.–7. Kanal ----------
    def filter_setzen(self, breite=None, glaetten=None):
        """Eingriff von Hand: breite 0 sehr breit … 2 automatisch … 4 sehr schmal (siehe BREITE),
        glaetten 0 aus … 3 stark (siehe GLAETTEN)."""
        def stufe(w, n, vor):
            try:
                return max(0, min(n - 1, int(w)))
            except (TypeError, ValueError):
                return vor
        if breite is not None:
            self.f_breite = stufe(breite, len(BREITE), 2)
        if glaetten is not None:
            self.f_glatt = stufe(glaetten, len(GLAETTEN), 0)

    def _filterlaenge(self):
        """Mittelungslänge in Abtastungen (2 ms), wie sie gerade gilt: die selbst gewählte Länge, von Hand
        breiter oder schmaler gestellt, dazu das Glätten. Der kohärente Teil (das eigentliche Filter) steht
        danach in self.l_ko."""
        L = self._filterlaenge_auto()
        f = BREITE[self.f_breite]
        if f != 1.0:
            L = int(round(min(120.0, max(3.0, L * f))))
        self.l_ko = min(L, 20)
        g = GLAETTEN[self.f_glatt]
        if g > 0.0:
            p = (self.tempo.punkt / MS) if not self.lernen else 23.0
            L += max(1, int(round(g * p)))
        return min(L, HIST - 20)

    def filter_hz(self):
        """Halbe Breite des Decoder-Filters in Hz (bis zur ersten Nullstelle), zum Anzeigen."""
        try:
            self._filterlaenge()
            return FS2 / float(max(1, self.l_ko)) if self.gefasst else None
        except Exception:
            return None

    def _filterlaenge_auto(self):
        """Mittelungslänge in Abtastungen (2 ms): die Bank-Länge, bei der sich Signal und Rauschen am besten
        trennen – aber nur zwischen 0,3 und 0,95 Punkt (kürzer: unnötig viel Rauschen, länger: verschmiert).
        Bis 40 ms wird kohärent (auf der Phase) gemittelt, darüber der Betrag."""
        if self.lernen:
            von, bis = 5, 30
        else:
            p = min(self.tempo.punkt, 1.2 * self.tempo.luecke) / MS      # kürzestes Element oder Pause
            von, bis = max(5, 0.3 * p), max(6, 0.95 * p)
        # Nachbarstation dicht daneben (20–40 Hz, zu nah zum Ausblenden): Filter so lang, dass sie in die erste
        # Nullstelle fällt
        nah = [abs(fn - self.pitch) for fn in getattr(self, "nachbarn", []) if 18.0 <= abs(fn - self.pitch) < 40.0]
        if nah:
            von = max(von, min(bis, FS2 / min(nah)))
        kand = [(L, d) for d, L in zip(self.bank_d, BANK) if von <= L <= bis]
        if kand and max(d for _, d in kand) > 0:
            beste = max(d for _, d in kand)
            # starkes Signal: die kürzeste Länge, die schon reicht (schärfere Kanten)
            genug = 8.0 if beste >= 9.0 else beste
            return min(L for L, d in kand if d >= genug)
        return int(round(min(max(0.45 * (self.tempo.punkt / MS if not self.lernen else 23), von), bis)))

    @staticmethod
    def _tor(L):
        """Ab welchem Trennmaß d' ist ein Signal da? Reines Rauschen liegt bei 3,3 (mit Streuung je Länge)."""
        return 3.3 + 3.2 * max(0.09, 0.035 * math.sqrt(L))

    @staticmethod
    def _amplituden(alle, n, L, Lc=None):
        """Betrag des über L Werte gemittelten Basisbands für die letzten n Werte (dazu der kohärente Wert).
        Lc: Länge des kohärenten Teils (ohne Angabe: L, höchstens 20)."""
        Lc = min(L, 20) if Lc is None else max(1, min(int(Lc), L))
        cs = np.concatenate(([0j], np.cumsum(alle)))
        y = (cs[Lc:] - cs[:-Lc]) / Lc
        a = np.abs(y)
        if L > Lc:
            k = L - Lc + 1
            c2 = np.concatenate(([0.0], np.cumsum(a)))
            a = (c2[k:] - c2[:-k]) / k
        return a[-n:], y[-n:]

    def _kanal(self, x, deep=True):
        n = len(x)
        w = 2 * math.pi * self.pitch / RATE
        ph = self.phase + w * np.arange(n)
        bb_neu = x * np.exp(-1j * ph)
        self.phase = float((self.phase + w * n) % (2 * math.pi))
        bb = np.concatenate((self.bb, bb_neu))
        idx = np.arange(self.next_out, len(bb), DEZ)
        if len(idx):
            fen = np.lib.stride_tricks.sliding_window_view(bb, TAPS)
            z = fen[idx - (TAPS - 1)] @ self.h
            nxt = int(idx[-1]) + DEZ
        else:
            z = np.zeros(0, dtype=np.complex128)
            nxt = self.next_out
        schnitt = nxt - (TAPS - 1)
        self.bb = bb[schnitt:]
        self.next_out = nxt - schnitt
        if not len(z):
            return
        if deep and self.deep is not None and self.modus != "eigen":
            self._fuer_deepcw(bb_neu)
        alle = np.concatenate((self.z_hist, z))
        self._bank(alle, len(z))
        if self.lernen:
            self.lern_z.append(z)
            self.lern_abt += len(z)
        self._hauptkanal(alle, len(z))
        if self.lernen and (self.lern_abt >= 3.5 * FS2 and self.lern_marken >= 3
                            or self.lern_abt >= 1.5 * FS2 and self.lern_marken >= 8):
            self._lernen_fertig()
        self._auswahl()
        if self.marke:
            self.pause_schritt = False
        if self.deep is not None and self.modus != "eigen" and self.deep.faellig():
            bis = self.deep.t_ende - 1.2
            self.mischer.deep(self.deep.schritt(), bis)
        elif (PAUSE_SCHRITT and self.deep is not None and self.modus != "eigen" and not self.marke and not self.lernen
              and not getattr(self, "pause_schritt", False) and self.mischer.wartet()
              and max(PAUSE_S, PAUSE_EINHEITEN * self.tempo.einheit() / 1000.0, 2.0 * self.tempo.schw_wort / 1000.0)
              <= self.ohne_marke < 2.5):
            # Ende einer Aussendung: Das letzte Wort (im Contest die Nummer) soll nicht zwei bis drei Sekunden auf den
            # nächsten Takt von DeepCW und dessen Rand warten – nach der Stille kommt nichts mehr, was es noch ändert.
            self.pause_schritt = True
            liste = self.deep.schritt(pause=PAUSE_RAND, still=self.ohne_marke)
            if getattr(self.deep, "pause_ok", False):
                bis = self.deep.t_ende - PAUSE_RAND
                self.mischer.deep(liste, bis, ruhe=bis)
            else:
                self.mischer.deep(liste, self.deep.t_ende - 1.2)

    def _schwund_db(self):
        """Wie stark schwankt der Pegel der Elemente (QSB)? dB zwischen stärkstem und schwächstem halbsekündigen
        Mittel der letzten 6 s – nur Abschnitte, in denen Elemente zu sehen waren.
        Eine Pause zwischen zwei Durchgängen ist kein Schwund: War mitten im Verlauf mindestens 1,5 s lang kein
        Element da und dabei nur noch Rauschen (Sperre zu oder Trennmaß unten – bei Schwund bleibt beides oben),
        zählt nur, was danach kam. Sonst gälte im Contest jeder Durchgang nach einer Pause als tiefer Schwund, und
        zwei verschieden starke Stationen im Wechsel auch."""
        v = list(self.pegel_verlauf)
        while v and v[-1] <= 0:
            v.pop()                           # die laufende Pause am Ende zählt nicht
        i = len(v) - 1
        while i >= 0:
            if v[i] <= 0:
                j = i
                while j >= 0 and v[j] <= 0:
                    j -= 1
                if i - j >= 3 and any(x < 0 for x in v[j + 1:i + 1]):
                    v = v[i + 1:]             # echte Pause: nur der Durchgang danach
                    break
                i = j
            else:
                i -= 1
        w = [x for x in v if x > 0]
        if len(w) < 4:
            return 0.0
        db = 20 * math.log10(max(w) / max(1e-12, min(w)))
        # Aussetzer mitten im Durchgang (halbe Sekunden ohne Element zwischen solchen mit Elementen) zählen
        # bei zügigem Tempo als tiefer Schwund – so lange Pausen gibt es dort sonst nicht.
        if self.tempo.wpm() >= 12:
            i0 = next(i for i, x in enumerate(v) if x > 0)
            luecken = sum(1 for x in v[i0:] if x <= 0)
            if luecken >= 3:
                db = max(db, 12.0 + luecken)
        return db

    def _fuer_deepcw(self, bb_neu):
        """Nur das gefasste Signal, schmal gefiltert und auf 700 Hz gesetzt, an DeepCW geben (ein Modell mit schmalem
        Ausschnitt nennt seine eigene Tonlage)."""
        n = len(bb_neu)
        alle = np.concatenate((self.bb_deep, bb_neu))
        gef = np.convolve(alle, self.h_deep, mode="valid")[-n:]
        self.bb_deep = alle[-(TAPS - 1):]
        w = 2 * math.pi * float(getattr(self.deep, "ton_hz", 700.0)) / RATE
        ph = self.phase700 + w * np.arange(n)
        self.phase700 = float((self.phase700 + w * n) % (2 * math.pi))
        self.deep.zufuegen(np.real(gef * np.exp(1j * ph)).astype(np.float32), (self.t + n) / float(RATE))

    def _deep_pruefen(self):
        """DeepCW ausgefallen (z. B. Dienst beendet)? Dann nur noch der eigene Decoder – und nichts zurückhalten."""
        if self.deep is not None and not self.deep.verfuegbar:
            self.deep_fehler = self.deep.fehler or "DeepCW ausgefallen"
            self.deep = None
            self.modus = "eigen"
            self.mischer.modus = "eigen"
            self.mischer.deep_bis = 1e18

    def _auswahl(self):
        """Welcher Decoder gilt gerade? Eigener bei klarem Signal, DeepCW bei schwachem oder schwindendem."""
        self._deep_pruefen()
        t = self.zz / FS2
        seit = None
        da = self.offen_zu or (max(self.bank_d) if self.bank_d else 0.0) >= 3.8
        if not da and self.ohne_marke > 1.5:
            q = "x"
        elif self.modus == "auto" and self.lernen:
            q = self.wahl                     # in der Lernzeit sind die Messwerte noch unsicher
        elif self.modus == "auto":
            m = min(self.dp, self.dp_lang) if self.dp_lang else self.dp
            schwund = self._schwund_db()
            # schneller Schwund (Pegel ändert sich rasch): DeepCW liest ihn besser als der eigene Decoder
            gut = m >= 6.0 and schwund <= 7.0 and not self.schnell
            self.gut_seit = (getattr(self, "gut_seit", 0.0) + 0.1) if gut else 0.0
            # „Schwach“ ist ein Signal, das gerade gibt. Nach dem Ende eines Durchgangs fällt das Trennmaß von selbst
            # ins Rauschen, während die Filterbank ihn noch 3 s in ihren Fenstern hat – das ist kein Grund für DeepCW
            # (sonst läse es den Anfang des nächsten Durchgangs, und der käme 2–3 s später in die Anzeige). Sieht die
            # Bank danach immer noch etwas, ist wirklich ein schwaches Signal da (ein leiser Anrufer in der Pause).
            # Und erst, wenn es eine halbe Sekunde anhält: am Anfang eines Durchgangs sind die Fenster noch fast leer.
            schwach = m < 5.0 and (self.ohne_marke < 1.0 or self.ohne_marke > 3.5)
            self.schwach_seit = (getattr(self, "schwach_seit", 0.0) + 0.1) if schwach else 0.0
            ab = getattr(self, "durchgang_ab", None)
            jung = ab is not None and 0.0 <= t - ab < 1.0             # ein Durchgang hat eben begonnen
            # Mit dem Lesen als Folge ist Schwund allein kein Grund für DeepCW – das Folge-Verfahren führt den Pegel
            # der Station nach und liest Schwund bei gutem Signal besser. Es bleibt das schwache Signal.
            mit_folge = getattr(self, "folge_an", False)
            if self.wahl != "d" and (self.schwach_seit >= 0.5 or ((schwund > 8.0 or self.schnell) and not mit_folge)):
                q = "d"
                if self.schwach_seit >= 0.5:
                    seit = t - self.schwach_seit                      # gilt von Beginn der schwachen Strecke an
            elif self.wahl == "d" and jung and self.pause_klar and self.dp >= 6.0 and schwund <= 7.0:
                q, seit = "e", ab             # neuer Durchgang nach echter Pause, sofort klar: von Anfang an der eigene
            elif self.wahl == "d" and self.gut_seit < 2.0:
                q = "d"                       # zurück zum eigenen erst nach 2 s ruhigem, klarem Signal
            else:
                q = "e"
        else:
            q = "d" if self.modus == "deepcw" else "e"
        if q != "x":
            self.wahl = q
            if seit is None and self.mischer.wahl[-1][1] == "x" and getattr(self, "durchgang_ab", None) is not None \
                    and 0.0 <= t - self.durchgang_ab < 1.0:
                seit = self.durchgang_ab      # der Durchgang begann, als noch „kein Signal“ galt: er gehört ganz dazu
        if seit is not None:
            self.mischer.waehlen_ab(seit, q)
        else:
            self.mischer.waehlen(t, q)

    def _hauptkanal(self, alle, n):
        self.z_hist = alle[-HIST:]
        L = self._filterlaenge()
        Lc = self.l_ko
        amp, y = self._amplituden(self._ausblenden(alle), n, L, Lc)
        rn = self._rauschen_nebenan(alle, n, L, Lc)
        for i in range(n):
            self._abtastung(float(amp[i]), y[i], float(rn[i]))
            if not self.spur_ruht:
                self.spur.append((float(amp[i]), self.an, self.marke))

    def spur_abholen(self):
        """Für die Anzeige: was seit dem letzten Abholen in den Decoder lief – je Abtastung (2 ms) der Pegel hinter
        dem Filter und die Schwelle „Ton an“, beide in dB über dem Rauschen, und ob der Decoder Ton an wertet."""
        if not self.spur:
            return None
        a = np.array(self.spur, dtype=np.float64)
        self.spur.clear()
        s = max(self.sigma, 1e-12)
        an = np.where(a[:, 1] < 1e8, a[:, 1], np.nan)
        with np.errstate(divide="ignore", invalid="ignore"):
            return (20.0 * np.log10(np.maximum(a[:, 0], 1e-12) / s), 20.0 * np.log10(an / s), a[:, 2] > 0.5)

    def _rauschen_nebenan(self, alle, n, L, Lc=None):
        """Rauschleistung gleich neben dem Signal, Abtastung für Abtastung: dieselbe Mittelung auf Nachbarfrequenzen,
        die genau in den Nullstellen des Filters liegen (dort kommt vom Signal selbst nichts an). Die Regelung (AGC)
        des Funkgeräts hebt das Rauschen in jeder Pause an – hier wird das sofort sichtbar. Von den Nachbarkanälen
        zählt nur die ruhigere Hälfte, damit andere Stationen nicht als Rauschen gelten."""
        Lc = min(L, 20) if Lc is None else Lc
        basis = FS2 / float(Lc)
        versatz = [k * basis for k in range(1, 8) if 35.0 <= k * basis <= 140.0]
        if not versatz:
            return np.zeros(n)
        k = np.arange(len(alle))
        werte = []
        for v in versatz:
            for vz in (-1.0, 1.0):
                f = vz * v
                a, _ = self._amplituden(alle * np.exp(-2j * math.pi * f * k / FS2), n, L, Lc)
                werte.append(a * a / self._fir_gewinn(f))
        w = np.sort(np.array(werte), axis=0)
        m = max(1, len(werte) // 2)
        roh = w[:m].mean(axis=0) * self._fir_korrektur(len(werte), m)
        # über 50 ms glätten (gleitend, mit dem Rest des vorigen Blocks)
        alt = getattr(self, "rn_rest", np.zeros(0))
        kette = np.concatenate((alt, roh))
        g = 25
        cs = np.concatenate(([0.0], np.cumsum(kette)))
        aus = np.empty(len(kette))
        for i in range(len(kette)):
            j = max(0, i - g + 1)
            aus[i] = (cs[i + 1] - cs[j]) / (i + 1 - j)
        self.rn_rest = kette[-(g - 1):]
        return aus[-n:]

    def _fir_gewinn(self, f):
        """Leistungsdurchlass des Tiefpasses vor dem Herunterteilen bei f Hz neben dem Pitch."""
        c = getattr(self, "_fir_cache", None)
        if c is None:
            c = self._fir_cache = {}
        key = round(f, 1)
        if key not in c:
            k = np.arange(len(self.h))
            g = abs(np.sum(self.h * np.exp(-2j * math.pi * f * k / RATE))) / abs(np.sum(self.h))
            c[key] = max(1e-3, g * g)
        return c[key]

    @staticmethod
    def _fir_korrektur(m_alle, m):
        """Die ruhigere Hälfte von m_alle Rauschwerten liegt im Mittel unter dem wahren Wert – Faktor zum Ausgleich
        (Erwartungswerte geordneter Exponentialverteilungen)."""
        e = [sum(1.0 / j for j in range(m_alle - i, m_alle + 1)) for i in range(m)]
        return 1.0 / (sum(e) / m)

    @staticmethod
    def _quantil(s, p):
        """Perzentil p (0…100) einer aufsteigend sortierten Reihe, lineare Interpolation wie np.percentile."""
        x = p / 100.0 * (len(s) - 1)
        i = int(x)
        if i >= len(s) - 1:
            return float(s[-1])
        return float(s[i] + (s[i + 1] - s[i]) * (x - i))

    @staticmethod
    def _p_schnell(a, p):
        """np.percentile(a, p) ohne dessen Verwaltungsaufwand (teilweise Sortierung, gleiche Interpolation)."""
        x = p / 100.0 * (len(a) - 1)
        i = int(x)
        if i >= len(a) - 1:
            return float(np.max(a))
        t = np.partition(a, (i, i + 1))
        return float(t[i] + (t[i + 1] - t[i]) * (x - i))

    @staticmethod
    def _trennung(a):
        """Zwei Gruppen (Rauschen / Signal) im Pegel: Schwelle, Mittel beider Gruppen, Trennmaß d'.
        Einmal sortiert, danach nur noch Summen – die Gruppen sind dann einfach vorderer und hinterer Teil."""
        n = len(a)
        if n < 40:
            return None
        s = np.sort(a)
        cs = np.cumsum(s)
        gesamt = float(cs[-1])
        t = 0.5 * (Decoder._quantil(s, 10) + Decoder._quantil(s, 98))
        k = n
        for _ in range(10):
            k = int(np.searchsorted(s, t, side="left"))      # Anzahl < t
            if k == 0 or k == n:
                break
            mu = float(cs[k - 1]) / k
            mo = (gesamt - float(cs[k - 1])) / (n - k)
            neu = 0.5 * (mu + mo)
            if abs(neu - t) < 1e-12:
                break
            t = neu
        if k == 0 or k == n:
            return None
        u = s[:k]
        mu = float(cs[k - 1]) / k
        mo = (gesamt - float(cs[k - 1])) / (n - k)
        return t, mu, mo, (mo - mu) / (float(u.std()) + 1e-12)

    def _bank(self, alle, n):
        """Mehrere Filterlängen nebenher: wo trennt sich Signal vom Rauschen am besten? Bei schwachen Signalen
        liegt das Maximum etwa bei der Punktlänge – so kann das Tempo nicht ins Rauschen „davonlaufen“."""
        alle = self._ausblenden(alle)
        self.rh_z.append(alle[-n:].copy())
        self.rh_n += n
        while self.rh_n - len(self.rh_z[0]) >= RH_FENSTER * FS2:
            self.rh_n -= len(self.rh_z.popleft())
        if getattr(self, "folge_an", False):
            if self.folge_t0 is None:
                self.folge_t0 = self.zz / FS2
            self.folge.dazu(self.rh_z[-1])
            if self.folge.faellig():
                if self.lernen:
                    self.folge.seit = 0
                else:
                    self._folge_lesen()
        for i, L in enumerate(BANK):
            a, _ = self._amplituden(alle, n, L)
            self.bank_fen[i] = np.concatenate((self.bank_fen[i], a))[-int(3.0 * FS2):]
        self.bank_takt += n
        if self.bank_takt < FS2 / 2 or len(self.bank_fen[0]) < FS2:
            return
        self.bank_takt = 0
        self.bank_d = [(r[3] if r else 0.0) for r in (self._trennung(f) for f in self.bank_fen)]
        if self.lernen or not self.gefasst:
            return
        i = int(np.argmax(self.bank_d))
        t_bank = BANK[i] * MS
        # Zweite Meinung: die Punktlänge aus dem Rhythmus. Zählt erst, wenn zwei Schätzungen hintereinander dasselbe sagen.
        rh = self._rhythmus()
        if rh and self.rh_vor and abs(math.log(rh / self.rh_vor)) < math.log(1.2):
            self.rh_folge += 1
        else:
            self.rh_folge = 1 if rh else 0
        self.rh_vor = rh
        if rh:                                # Tempo für das Lesen als Folge: nur aus dem Rhythmus, träge nachgeführt
            fu = getattr(self, "folge_u", None)
            self.folge_u = rh if fu is None or abs(math.log(rh / fu)) > math.log(1.15) else 0.7 * fu + 0.3 * rh
        # nur bei schwachem Signal: ist schon der kürzeste Filter klar getrennt, stimmt das Tempo aus den Längen
        # (ein Nachbarsignal ließe sonst die langen Filter besser aussehen)
        schwach = self.snr_glatt is None or self.snr_glatt < 14.0
        vorschlag = (schwach and self.bank_d[0] < 5.5 and self.bank_d[i] > self._tor(BANK[i]) + 0.3
                     and t_bank > 1.8 * self.tempo.punkt and self.bank_d[i] > 1.15 * self.dp and self.ohne_marke < 2.0
                     and not self.tempo.passt())
        # Im Rauschen trennt der längste Filter immer am besten – auch wenn die Station viel schneller gibt. Sagt der
        # Rhythmus klar ein schnelleres Tempo, gilt der Vorschlag der Bank nicht (sonst: Tempo 6 WpM statt 22, das
        # Filter wird 25 Hz schmal, verschleift alle Punkte, und der Decoder findet nicht mehr heraus).
        if vorschlag and rh and t_bank > RH_BANK * rh:
            vorschlag = False
        # erst wenn die Bank 1,5 s lang dasselbe sagt (ein Nachbarsignal oder die Regelung des Funkgeräts
        # lässt sonst kurz die langen Filter besser aussehen)
        self.bank_folge = (self.bank_folge + 1) if vorschlag and i == getattr(self, "bank_i", -1) else (1 if vorschlag else 0)
        self.bank_i = i
        if self.bank_folge >= 3 and not self.tempo.fest:
            self.bank_folge = 0
            self.tempo.zuruecksetzen(1200.0 / t_bank)
            self.tempo.begrenzen = True
        # Umgekehrt: starkes, schnelles Signal, aber das Tempo steht viel zu langsam (vorher lief eine langsame Station
        # auf derselben Tonhöhe). Mit dem langen Filter verschmieren die kurzen Punkte und Pausen, der Decoder sieht dann
        # nur lange Elemente und fände nie heraus. Der kürzeste Filter der Bank zeigt die echten Längen.
        g = self._zu_langsam()
        self.langsam_folge = (self.langsam_folge + 1) if g else 0
        if g and self.langsam_folge >= 2:
            self.langsam_folge = 0
            an = g[2]
            self.tempo.roh_an = deque(an[-12:], maxlen=12)
            self.tempo._neu_takten(g[0], g[1])
            return
        # Dasselbe bei schwachem Signal, wo der kurze Filter nichts mehr trennt: Der Rhythmus sagt zweimal hintereinander
        # klar ein anderes Tempo, und die gelesenen Elemente zeigen kein Muster, das zum gelernten Tempo passt.
        if (rh and self.rh_folge >= 2 and not self.tempo.fest and not self.tempo.passt()
                and abs(math.log(rh / self.tempo.punkt)) > math.log(RH_FAKTOR)):
            self.rh_folge = 0
            self.tempo.zuruecksetzen(1200.0 / rh)
            self.tempo.begrenzen = True

    def folge_setzen(self, an):
        """Lesen als Folge ein oder aus. Ein: der Text kommt aus dem Folge-Verfahren (rund 1,5 s später als aus der
        Schwelle), die Schwelle liefert weiter Tempo, Tonhöhe, Sperre und die Anzeige."""
        an = bool(an)
        if an != getattr(self, "folge_an", False):
            self.folge_an = an
            self.folge.neu()
            self.folge_t0 = None

    def _folge_lesen(self, alles=False):
        u = getattr(self, "folge_u", None)
        if u is None:                         # noch kein Rhythmus erkannt: es gibt nichts zu lesen
            self.folge.seit = 0
            return
        try:
            zeichen = self.folge.lesen(u / 1000.0, alles)
        except Exception:
            return
        for c, b, _e in zeichen:
            self.mischer.eigen(self.folge_t0 + b, c)

    def _rhythmus(self):
        """Punktlänge (ms) aus dem Rhythmus der letzten Sekunden, wenn ihr zu trauen ist – sonst None."""
        if self.rh_n < dxm_cw_rhythmus.MIN_S * FS2:
            return None
        try:
            e = dxm_cw_rhythmus.einheit(np.concatenate(self.rh_z), FS2)
        except Exception:
            return None
        if (e is None or e["passung"] < RH_PASSUNG or e["anteil"] < RH_ANTEIL
                or not RH_TIEFE[0] <= e["tiefe"] <= RH_TIEFE[1]):
            return None
        return min(self.tempo.p_max, max(self.tempo.p_min * 0.85, 1000.0 * e["u"]))

    def _zu_langsam(self):
        """(Punkt, Strich, Elemente in ms), wenn der kürzeste Filter der Bank klar Punkte und Striche zeigt, die viel
        kürzer sind als das gelernte Tempo – sonst None. Nur bei starkem Signal (dort trennt auch der kurze Filter sauber)."""
        if self.snr_glatt is None or self.snr_glatt < 12.0 or self.bank_d[0] < 8.0:
            return None
        a = np.asarray(self.bank_fen[0], dtype=float)
        erg = self._trennung(a)
        if erg is None:
            return None
        oben = a > erg[0]
        wechsel = np.flatnonzero(np.diff(oben.astype(np.int8))) + 1
        if len(wechsel) < 17:
            return None
        laengen = np.diff(wechsel) * MS                    # ohne die angeschnittenen Läufe am Rand
        an = [float(x) for x in laengen[oben[wechsel[:-1]]] if x >= 2 * MS]
        if len(an) < 8:
            return None
        (c1, c2), (g1, g2) = _gewichtete_gruppen(an, [1.0] * len(an), 2, [min(an), max(max(an), min(an) * 1.01)])
        if not (2.2 <= c2 / c1 <= 4.5) or g1 < 3 or g2 < 2 or c1 >= 0.6 * self.tempo.punkt:
            return None
        x = np.log(np.asarray(an))
        grenze = math.log(math.sqrt(c1 * c2))
        u, o = x[x < grenze], x[x >= grenze]
        if u.std() > 0.3 or o.std() > 0.3:
            return None
        return float(c1), float(c2), an

    def _bank_tempo(self):
        i = int(np.argmax(self.bank_d))
        return BANK[i] * MS, self.bank_d[i], min(self.bank_d)

    def _schwelle(self):
        a = np.fromiter(self.fenster, dtype=float)
        r = np.fromiter(self.rausch_fenster, dtype=float)
        erg = self._trennung(a)
        if erg is None:
            return
        t, unten, oben, dp = erg
        self.dp = dp
        self.dp_n = 0.0
        if len(self.fenster_n) >= self.fenster_n.maxlen // 2:
            rn_ = self._trennung(np.fromiter(self.fenster_n, dtype=float))
            self.dp_n = rn_[3] if rn_ else 0.0
        self.signal = oben
        # Rauschen: Rayleigh-Verteilung, 5-%-Punkt = 0,320·σ (liegt sicher in den Pausen)
        self.sigma = max(1e-12, self._p_schnell(r, 5.0) / 0.3203)
        snr_lin = max(1e-6, (self.signal ** 2 - 2 * self.sigma ** 2) / (2 * self.sigma ** 2))
        self.snr = 10 * math.log10(snr_lin)
        self.snr_glatt = self.snr if self.snr_glatt is None else 0.85 * self.snr_glatt + 0.15 * self.snr
        hyst = 0.08 * (oben - t)
        self.schw_an = t + hyst
        self.schw_aus = t - hyst
        # Sperre: über 4 s gemessen (ruhiger als 2 s), mit Hysterese
        lang = self._trennung(r)
        dl = lang[3] if lang else 0.0
        self.dp_lang = dl
        if len(self.q_fenster) >= 100:
            rq = self._trennung(np.fromiter(self.q_fenster, dtype=float))
            self.dq = rq[3] if rq else 0.0
        tor = self._tor(self._filterlaenge())
        # Reines Rauschen liegt bei d' ≈ 3,4 (Median) – zu wird spätestens darunter, nicht erst bei tor − 0,4.
        # Zusätzlich zählt das Trennmaß des Pegels geteilt durch das Rauschen gleich nebenan (dq): das bleibt bei
        # reinem Rauschen auch dann bei 3,4, wenn die AGC des Funkgeräts das Rauschen auf und ab regelt.
        zu_ab = max(tor - 0.4, 3.55)
        q_da = len(self.q_fenster) >= 100
        if q_da and self.dq >= SPERRE_Q_HALTEN:
            self.q_gut_zz = self.zz
        if self.offen_zu:
            # dq unter 3,6 schließt nur, wenn es nicht eben noch klar oben war: bei kräftigem Signal mit Schwund sinkt
            # es kurz ab (das Rauschen nebenan steigt mit dem Signal), bei Rauschen mit AGC-Pumpen war es nie oben
            q_gut = (self.zz - self.q_gut_zz) < SPERRE_Q_MERK * FS2 and dp >= SPERRE_Q_DP
            # Schwund: Im 2-s-Fenster liegen dann laute und leise Elemente nebeneinander, die leisen zählen zur unteren
            # Gruppe und das Trennmaß fällt, obwohl das Signal klar über dem Rauschen steht. Darum zählt zusätzlich
            # das Trennmaß des Pegels geteilt durch den Pegel der letzten Elemente (dp_n): zu erst, wenn beide unten sind.
            # Nur bei Elementen weit über dem Rauschen: sonst springt der Pegel der letzten „Elemente“ (Rauschspitzen)
            # hin und her, und das bereinigte Fenster sähe nach zwei Gruppen aus.
            n_gilt = SPERRE_PEGEL and self.pegel_jetzt >= SPERRE_PEGEL_SIGMA * self.sigma
            zu = (dp < zu_ab and (not n_gilt or self.dp_n < zu_ab)) or (q_da and self.dq < 3.6 and not q_gut)
            self.offen_zu = not zu
        else:
            # Das lange Fenster (4 s) zählt beim Öffnen nur, solange sein Signal noch da ist. Zwei bis vier Sekunden
            # nach dem Ende eines Durchgangs steht dort noch die alte Aussendung, im kurzen Fenster aber nur Rauschen
            # (Pegel der oberen Gruppe weit darunter) – sonst ginge die Sperre in dieser Zeit im Rauschen auf und zu,
            # und vor dem nächsten Durchgang stünde ein einzelnes „E“ oder „T“ oder ein Element zu viel im ersten Wort.
            lang_da = dl >= tor and (lang is None or oben >= 0.5 * lang[2])
            self.offen_zu = ((lang_da and dp >= tor - 0.4) or dp >= tor + 0.5) and (not q_da or self.dq >= 3.85)
        # Signal hört auf: Schwelle nicht sofort ins Rauschen fallen lassen (Signalpegel klingt mit ~1,5 s ab)
        merk = getattr(self, "sig_merk", 0.0) * math.exp(-25.0 / FS2 / 1.5)
        self.sig_merk = max(merk, oben if self.offen_zu else merk)
        boden = 0.33 * self.sig_merk
        if self.schw_an < boden:
            self.schw_an, self.schw_aus = boden * 1.08, boden * 0.92

    def empfindlichkeit_setzen(self, stufe):
        """0 robust · 1 normal · 2 empfindlich · 3 sehr empfindlich (siehe EMPFINDLICHKEIT)."""
        try:
            stufe = max(0, min(len(EMPFINDLICHKEIT) - 1, int(stufe)))
        except (TypeError, ValueError):
            stufe = 1
        self.empfindlich = stufe
        self.e_tal, self.e_sigma, self.e_schnell = EMPFINDLICHKEIT[stufe]

    def _boden_sigma(self):
        """Wie tief (in σ des Rauschens) die Schwelle bei Schwund höchstens sinken darf: Ist im Tal noch Signal da
        (viele Abtastungen deutlich über dem Rauschen), tiefer – sonst bliebe ein Signal knapp über dem Rauschen
        stumm, das ohne Schwund sauber gelesen wird."""
        if self.ueber_n >= GIPFEL_LEISE_ANTEIL * self.ueber.maxlen and self.tal and not self.schnell:
            return GIPFEL_SIGMA_LEISE
        return self.e_sigma

    def _schwund_schnell(self):
        """Ändert sich der Pegel der Elemente in den letzten Sekunden schnell (schneller, tiefer Schwund)? Dann ändert
        er sich auch innerhalb eines Zeichens: Eine tiefere Schwelle fände dort nur Bruchstücke der Elemente (aus einem
        Zeichen würden mehrere falsche) – lieber nichts als Unsinn."""
        v = [(i, 20 * math.log10(x)) for i, x in enumerate(list(self.pegel_verlauf)[-SCHNELL_HALBE:]) if x > 0]
        for k, (i, a) in enumerate(v):
            for j, b in v[k + 1:]:
                if abs(a - b) >= self.e_schnell * 0.5 * (j - i):
                    return True
        return False

    def _abtastung(self, amp, y, rn=0.0):
        self.zz += 1
        self.huell[self.zz % len(self.huell)] = amp
        if self.marke:
            self.pegel_summe += amp
            self.pegel_n += 1
            self.wm_amp += amp
            self.wm_n += 1
            if self.wm_von is None:
                self.wm_von = self.zz / FS2
            if self.letzte_y is not None and amp > self.an:
                d = y * np.conj(self.letzte_y)
                self.wm_f += self.pitch + math.atan2(d.imag, d.real) * FS2 / (2 * math.pi)
                self.wm_fn += 1
        if not self.offen_zu or self.dp < 4.5:
            self.pegel_zu = True              # nur noch Rauschen: Sperre zu, oder das Trennmaß ist dort angekommen
        if self.zz % int(FS2 / 2) == 0:
            self.pegel_verlauf.append(self.pegel_summe / self.pegel_n if self.pegel_n >= 10
                                      else (-1.0 if self.pegel_zu else 0.0))
            self.pegel_summe, self.pegel_n, self.pegel_zu = 0.0, 0, False
            self.schnell = self._schwund_schnell()
            w = [x for x in list(self.pegel_verlauf)[-12:] if x > 0]
            self.lok_an = len(w) >= 4 and 20 * math.log10(max(w) / max(1e-12, min(w))) >= LOK_DB
        self.fenster.append(amp)
        self.rausch_fenster.append(amp)
        # gleitendes Maximum des Pegels über eine Strichlänge, unabhängig davon, ob ein Element erkannt wurde: so folgt
        # die Schwelle auch einem schnellen Schwund, in dem Elemente ausfallen (sie kannte sonst nur erkannte Elemente
        # und sank zu langsam)
        lw = max(LOK_FENSTER_MIN, int(self.tempo.strich / MS))
        mx = self.lok_max
        while mx and mx[-1][1] <= amp:
            mx.pop()
        mx.append((self.zz, amp))
        while mx[0][0] <= self.zz - lw:
            mx.popleft()
        # Liegt gerade (letzte GIPFEL_LEISE_S Sekunden) noch Signal über dem Rauschen? Anteil der Abtastungen über
        # GIPFEL_SIGMA_LEISE·σ – bei Rauschen allein gut 0,1 %, bei einem Signal im Tal des Schwunds ein Drittel und mehr.
        u = 1 if amp > GIPFEL_SIGMA_LEISE * self.sigma else 0
        if len(self.ueber) == self.ueber.maxlen:
            self.ueber_n -= self.ueber[0]
        self.ueber.append(u)
        self.ueber_n += u
        if self.pegel_jetzt > 0.0:
            self.fenster_n.append(amp / self.pegel_jetzt)
        self.zaehler += 1
        # bei geschlossener Sperre öfter prüfen (alle 10 ms statt 50 ms) – sonst fehlt am Anfang eines Durchgangs
        # ein Stück des ersten Elements („CQ“ wurde „FQ“)
        if self.zaehler % (25 if self.offen_zu else 5) == 0 or self.zaehler < 60:
            self._schwelle()
        # Schwund: nicht höher als ein fester Anteil vom Gipfel des letzten Elements (nur nach unten, nie ins Rauschen)
        an, aus = self.schw_an, self.schw_aus
        if an < 1e8 and self.gipfel > 0.0:
            g = self.gipfel
            lang = self.ohne_marke - GIPFEL_PAUSE * self.tempo.strich / 1000.0
            if lang > 0.0:
                g *= math.exp(-lang / GIPFEL_S)
            if self.lok_an and self.ueber_n >= LOK_ANTEIL * self.ueber.maxlen and mx[0][1] > LOK_SIGMA * self.sigma:
                g = min(g, mx[0][1])          # Signal ist da, aber unter der Schwelle: dem Pegel folgen
            nach = max(self._boden_sigma() * self.sigma, GIPFEL_SIGNAL * getattr(self, "sig_merk", 0.0), GIPFEL_ANTEIL * g)
            if nach < an:
                an, aus = nach, aus * nach / an
        self.an, self.aus = an, aus
        # die ersten 0,3 s eines neuen Kanals: nur die Schwelle einschwingen lassen (beim Nachrechnen nach einem
        # Sprung liegt dort noch das Ende der vorigen Station)
        sperre_offen = self.offen_zu and self.zaehler >= 150
        # Abstand zum Rauschen gleich nebenan (unabhängig von der AGC des Funkgeräts, die das Rauschen in jeder
        # Pause anhebt): ein Element muss sich davon so abheben wie die Elemente der letzten Zeit – bei starkem
        # Signal mindestens 9,5 dB, bei schwachem nur 3 dB.
        if rn > 0:
            self.q_fenster.append(amp / math.sqrt(rn))
        q = amp / math.sqrt(rn) if rn > 0 and not self.lernen else 1e9
        k_q = min(3.0, max(1.41, 0.35 * self.q_sig))
        nah = q > (0.5 * k_q if self.marke else k_q) or self.q_sig < 6.0     # schwaches Signal: keine Sperre
        if self.marke and q < 1e8:
            self.q_sig = math.exp(0.98 * math.log(max(self.q_sig, 1e-3)) + 0.02 * math.log(max(q, 1e-3)))
        else:
            self.q_sig *= self.q_abfall
        if self.marke:
            neu = amp > self.aus and sperre_offen and nah
        else:
            neu = amp > self.an and sperre_offen and nah
        # Feinnachführung: Phasenlauf während deutlicher Elemente
        if neu and self.letzte_y is not None and amp > self.an:
            d = y * np.conj(self.letzte_y)
            self.phase_summe += math.atan2(d.imag, d.real)
            self.phase_n += 1
        self.letzte_y = y
        if neu and amp > self.lauf_gipfel:
            self.lauf_gipfel = amp
        if neu != self.marke:
            vorlauf = 0
            if neu:
                # Element beginnt: lag der Pegel schon vorher über der Schwelle (Sperre war noch zu oder hat erst
                # geprüft), gehören diese Abtastungen zum Element – nicht zur Pause davor
                for a in reversed(self.amp_hist):
                    if a <= self.an:
                        break
                    vorlauf += 1
                vorlauf = min(vorlauf, max(0, self.lauf - 1), int(1.5 * self.tempo.strich / MS))
                if self.ohne_marke > 1.5:
                    # nach einer Pause: hier beginnt ein Durchgang. War in der Pause nur noch Rauschen da (Sperre zu
                    # oder Trennmaß unten), hatte die Station wirklich aufgehört – bei Schwund bleibt beides oben.
                    self.durchgang_ab = (self.zz - vorlauf) / FS2 - 0.05
                    leer = []
                    for x in reversed(self.pegel_verlauf):
                        if x > 0:
                            break
                        leer.append(x)
                    self.pause_klar = self.pegel_zu or any(x < 0 for x in leer)
            self._wechsel(neu, vorlauf)
        else:
            self.lauf += 1
        self.amp_hist.append(amp)
        self._offen_pruefen()
        if not self.marke:
            self.ohne_marke += 1.0 / FS2
            self._pause_laeuft()
        else:
            self.ohne_marke = 0.0

    # ---------- 5. Entprellung ----------
    def _glitch(self):
        """Kürzer als das ist eine Störung: bei gutem Signal ein Drittel Punkt, bei schwachem bis zur Hälfte."""
        snr = self.snr_glatt if self.snr_glatt is not None else 20.0
        f = 0.33 if snr >= 12 else (0.5 if snr <= 6 else 0.33 + (12 - snr) / 6.0 * 0.17)
        return max(3, int(round(f * min(self.tempo.punkt, self.tempo.luecke * 1.3) / MS)))

    def _wechsel(self, neu, vorlauf=0):
        fertig = (self.marke, self.lauf - vorlauf)
        self.marke = neu
        self.lauf = 1 + vorlauf
        if self.offen is not None and fertig[1] < self._glitch():
            # kurzer Lauf: war eine Störung – mit dem Lauf davor zusammenlegen, der jetzt weiterläuft
            vor = self.offen
            self.offen = None
            self.lauf = vor[1] + fertig[1] + 1 + vorlauf
            return
        if self.offen is not None:
            self._lauf_fertig(*self.offen)
        self.offen = fertig

    def _offen_pruefen(self):
        """Der aktuelle Lauf ist länger als eine Störung: dann ist der Lauf davor endgültig."""
        if self.offen is not None and self.lauf >= self._glitch():
            self._lauf_fertig(*self.offen)
            self.offen = None
            if not self.marke:
                self.ausgegeben = {"zeichen": False, "wort": False, "zeile": False}

    # ---------- 6./7. Tempo und Zeichen ----------
    def _lauf_fertig(self, marke, n):
        ms = n * MS
        if marke:
            self.gipfel, self.lauf_gipfel = self.lauf_gipfel, 0.0
            if self.gipfel > 0.0:
                self.gipfel_zeit.append((self.zz, self.gipfel))
                letzte = sorted(x for _, x in list(self.gipfel_zeit)[-PEGEL_N:])
                self.pegel_jetzt = letzte[len(letzte) // 2]
                # im Tal des Schwunds: die letzten Elemente deutlich leiser als die lautesten der letzten Sekunden
                ab = self.zz - TAL_S * FS2
                spitze = max(x for z, x in self.gipfel_zeit if z > ab)
                self.tal = self.pegel_jetzt <= self.e_tal * spitze
        # Pausen vor dem ersten Element und Durchgangspausen sind keine Wort- oder Zeichenpausen
        lernbar = ms < max(2500.0, 20 * self.tempo.einheit())
        if self.lernen:
            if marke:
                self.tempo.element(ms)
                self.lern_marken += 1
            elif self.lern_marken and lernbar:
                self.tempo.pause(ms)
            self.lern_laeufe.append((marke, ms))
            return
        if marke:
            self.marken_seit_start += 1
            self.wm_marken.append(ms)
            self.tempo.element(ms)
            self.wort_laeufe.append((True, ms))
            self.wort_gipfel.append(self.gipfel)
            self._element(ms)
            self._phase_anwenden()
        else:
            t = self.tempo
            if ms >= t.schw_wort and self.marken_seit_start:
                e = t.einheit()
                self.mischer.luecke = (ms / e, t.schw_wort / e, t.wg / e)
            # erst entscheiden (Zeichen- oder Wortpause), dann lernen – sonst zieht die Pause die Schwelle unter
            # sich selbst und wird zur Wortpause („I S“, „O R“)
            self._pause_fertig(ms)
            if self.grenzen and self.grenzen[-1]["pause"] is None:
                self.grenzen[-1]["pause"] = ms
            if lernbar and self.marken_seit_start:
                self.tempo.pause(ms)
            if self.wort_laeufe:
                self.wort_laeufe.append((False, ms))

    def _lernen_fertig(self):
        """Lernzeit vorbei: Tempo festlegen und die ganze Lernzeit mit passendem Filter noch einmal dekodieren."""
        t_lauf = self.tempo.punkt
        t_bank, d_best, d_min = self._bank_tempo()
        # Tempo aus der Filterbank nur bei schwachem Signal und wenn die gelernten Elemente kein klares Muster
        # zeigen – bei starkem Signal mit Nachbarn und AGC sähen sonst die langen Filter besser aus
        schwach = self.snr_glatt is None or self.snr_glatt < 14.0
        rh = self._rhythmus()
        bank = (schwach and self.bank_d[0] < 5.5 and d_best > self._tor(t_bank / MS) + 0.3 and t_bank > 1.6 * t_lauf
                and not self.tempo.passt() and not self.tempo.fest)
        if bank and rh and t_bank > RH_BANK * rh:
            bank = False                      # der Rhythmus sagt klar ein schnelleres Tempo (siehe _bank)
        if bank:
            self.tempo.zuruecksetzen(1200.0 / t_bank)
            self.tempo.begrenzen = True
        else:
            alt = self.tempo
            g = None if alt.fest else self._lern_muster()
            if rh and not g and not alt.fest and abs(math.log(rh / alt.punkt)) > math.log(RH_FAKTOR):
                # kein klares Muster in den Elementen der Lernzeit, aber ein klarer Rhythmus: der gilt
                alt.punkt, alt.strich, alt.luecke = rh, 3.0 * rh, rh
            if g and (abs(math.log(g[0] / alt.punkt)) > math.log(1.25) or abs(math.log(g[1] / alt.strich)) > math.log(1.25)
                      or not 0.5 * g[0] <= alt.luecke <= 1.8 * g[0]):
                # Die Elemente der Lernzeit zeigen klar Punkte und Striche, das laufend mitgelernte Tempo liegt aber
                # daneben (vor dem ersten Zeichen stand ein Rauschfetzen, oder die Zeichenpausen wurden für Pausen im
                # Zeichen gehalten) – dann gilt das Muster.
                alt.punkt, alt.strich, alt.luecke = g
            self.tempo = Tempo(wpm_min=self.wpm_min, wpm_max=self.wpm_max)
            self.tempo.fest = alt.fest
            self.tempo.streng = alt.streng
            self.tempo.zuruecksetzen(1200.0 / alt.punkt)
            self.tempo.strich = alt.strich
            self.tempo.luecke = alt.luecke
            self.tempo._schwellen()
        self.lernen = False
        self.tempo.begrenzen = True
        z = np.concatenate(self.lern_z) if self.lern_z else np.zeros(0, dtype=np.complex128)
        self.lern_z = []
        self._takt_neu()
        self.zz = self.lern_zz
        df = self._lern_versatz(z)
        if df:
            # Beim Fassen lag die Tonhöhe daneben (aus den ersten Zehntelsekunden geschätzt). Die Lernzeit zeigt den
            # Träger genau: alles Gelernte auf die richtige Tonhöhe drehen und von dort weiterlesen. Gedreht wird
            # um den jetzigen Zeitpunkt, damit es nahtlos weitergeht.
            n = len(self.lern_start) + len(z)
            dreh = np.exp(-2j * np.pi * df * (np.arange(n) - n) / FS2)
            self.lern_start = self.lern_start * dreh[:len(self.lern_start)]
            z = z * dreh[len(self.lern_start):]
            m = len(self.bb)
            self.bb = self.bb * np.exp(-2j * np.pi * df * (np.arange(m) - m) / float(RATE))
            self.pitch += df
            self.pitch_start += df
        if len(z):
            self.spur_ruht = True             # Anzeige: die Lernzeit ist dort schon gezeigt, nicht noch einmal
            try:
                self._hauptkanal(np.concatenate((self.lern_start, z)), len(z))
            finally:
                self.spur_ruht = False

    def _lern_versatz(self, z):
        """Liegt der Träger in der Lernzeit neben der gefassten Tonhöhe? Rückgabe: Versatz in Hz (0 = passt).
        Nur wenn dort klar mehr steht als auf der gefassten Tonhöhe – die Seitenlinien der Tastung liegen im
        Abstand der Punktfrequenz und sind höchstens 0,4-mal so stark wie der Träger."""
        if not self.afc_an or len(z) < int(1.2 * FS2):
            return 0.0
        n = 8192
        p = np.abs(np.fft.fft(z * np.hanning(len(z)), n)) ** 2
        f = np.fft.fftfreq(n, 1.0 / FS2)
        bis = 20.0 if self.manuell else VERSATZ_HZ[1]
        nah = np.abs(f) <= bis
        k = int(np.argmax(np.where(nah, p, 0.0)))
        df = float(f[k])
        if not VERSATZ_HZ[0] <= abs(df) <= bis:
            return 0.0
        if p[k] < float(np.max(p[np.abs(f) <= 150.0])):
            return 0.0                    # der Träger liegt weiter weg – das hier wäre nur eine Seitenlinie
        hier = float(np.max(p[np.abs(f) <= 3.0]))
        boden = float(np.median(p[np.abs(f) <= 150.0]))
        if p[k] < 2.0 * hier or p[k] < 8.0 * boden:
            return 0.0
        return df

    @staticmethod
    def _zwei_gruppen(marken):
        """Liegen die Elemente sauber in zwei Gruppen (Punkte und Striche, Maschinentastung)? Dann (Punkt, Strich)."""
        m = sorted(marken)
        if len(m) < 5:
            return None
        i = max(range(1, len(m)), key=lambda k: m[k] / m[k - 1])
        unten, oben = m[:i], m[i:]
        if len(unten) < 2 or len(oben) < 2 or oben[0] < 1.8 * unten[-1]:
            return None
        if unten[-1] > 1.5 * unten[0] or oben[-1] > 1.5 * oben[0]:
            return None
        punkt, strich = float(np.median(unten)), float(np.median(oben))
        if not 2.2 <= strich / punkt <= 4.5:
            return None
        return punkt, strich

    def _lern_muster(self):
        """Punkt, Strich und Pause im Zeichen aus den Elementen der Lernzeit – wenn sie ein klares Muster zeigen.
        Steht vor dem ersten Zeichen ein Rauschfetzen (die Sperre ist in der Lernzeit noch offen), zählt nur, was
        nach der letzten langen Pause kam."""
        L = self.lern_laeufe
        teile = [L]
        for i in range(len(L) - 1, -1, -1):
            if not L[i][0] and L[i][1] >= 400.0:
                teile.append(L[i + 1:])
                break
        for teil in teile:
            g = self._zwei_gruppen([ms for an, ms in teil if an])
            if g:
                innen = [ms for an, ms in teil if not an and ms < 1.6 * g[0]]
                luecke = float(np.median(innen)) if len(innen) >= 2 else g[0]
                return g[0], g[1], min(1.5 * g[0], max(0.6 * g[0], luecke))
        return None

    def _element(self, ms):
        if len(self.muster) >= 9:
            self._zeichen_fertig()
        if not self.muster:
            self.zeichen_t = self.zz / FS2 - (ms + self.lauf * MS) / 1000.0
        art = "." if ms < self.tempo.schw_strich else "-"
        self.muster += art
        self.wort_arten += art

    def _pause_fertig(self, ms):
        t = self.tempo
        if not self.muster:
            if ms >= t.schw_wort and not self.ausgegeben["wort"]:
                self._leer()
            return
        if ms < t.schw_zeichen:
            self.innen.append(ms)
            return
        if not self.ausgegeben["zeichen"]:
            self._zeichen_fertig()
        if ms >= t.schw_wort and not self.ausgegeben["wort"]:
            self._leer()

    def _pause_laeuft(self):
        """Während einer laufenden Pause: Zeichen und Wortabstand schon ausgeben, sobald sicher."""
        if self.lernen or self.offen is not None:
            return
        ms = self.lauf * MS
        t = self.tempo
        if self.muster and ms >= t.schw_zeichen and not self.ausgegeben["zeichen"]:
            self._zeichen_fertig()
            self.ausgegeben["zeichen"] = True
        if ms >= t.schw_wort and not self.ausgegeben["wort"]:
            self._leer()
            self.ausgegeben["wort"] = True
        if ms >= max(2500.0, 20 * t.einheit()) and not self.ausgegeben["zeile"]:
            self.ausgegeben["zeile"] = True
            self.wort_nr = 0
            self.grenzen = []
            if self.letztes not in ("\n", ""):
                self._ausgabe("\n")

    def _leer(self):
        self._wort_pruefen()
        if self.unsicher_an:
            self._unsicher_markieren()
        self._grenzen_pruefen()
        if self.letztes not in (" ", "\n"):
            o = self.mischer.offen.get("e")
            if o is not None:
                # diese Wortgrenze merken: Schwelle, mit der sie entschieden wurde; die Länge der Pause kommt nach
                self.grenzen.append({"ende": o[1], "schw": self.tempo.schw_wort, "nr": self.wort_nr, "pause": None})
                del self.grenzen[:-3]
            self._ausgabe(" ")
        self.ausgegeben["wort"] = True

    def _grenzen_pruefen(self):
        """Am Wortende: War die Pause vor diesem Wort wirklich eine Wortpause? Nach einer langen Pause oder dem
        Einstellen auf eine Station stammt die Wortschwelle noch von vorher (andere Station, anderes Tempo, oder erst
        aus wenigen Elementen gelernt). Ist sie inzwischen deutlich gewachsen und die Pause danach nur eine
        Zeichenpause, gehören die Stücke zusammen („D“ + „F7DJ“, „E“ + „A“ + „3X“). Nur bei den ersten Wörtern einer
        Zeile und nur, solange das frühere Stück noch nicht in der Anzeige steht."""
        t = self.tempo
        while self.grenzen:
            g = self.grenzen[-1]
            p = g["pause"]
            if (p is None or t.fest or g["nr"] > 3 or not t.schw_zeichen <= p < 0.85 * t.schw_wort
                    or t.schw_wort < 1.3 * g["schw"] or not self.mischer.eigen_verbinden(g["ende"])):
                break
            self.grenzen.pop()

    @staticmethod
    def _wort_wert(w):
        """Wie plausibel ist ein Wort? Bekannte Kurzwörter, Rufzeichen, Zahlen und Rapporte zählen viel,
        unbekannte Muster („*“) kosten."""
        if not w:
            return -9
        teile = trennen(w).split()
        wert = 0
        for t in teile:
            if t in KURZWOERTER or _ist_call(t) or t.isdigit() or t in ("5NN", "ENN", "TU", "R", "K"):
                wert += 10
            if "*" in t:
                wert -= 5
        return wert - (len(teile) - 1)

    def _wort_pruefen(self):
        """Am Wortende: das Wort noch einmal mit seinem eigenen Takt lesen (Punkt und Strich aus den Längen dieses
        Wortes). Die neue Lesart gilt,
        – wenn sie plausibler ist und das Wort deutlich schneller kam als der Rest (im Contest „TEST“ mit 60 WPM vor
          dem Rufzeichen mit 36 WPM), das erste Wort nach einer langen Pause oder nach dem Einstellen auf die Station
          ist, oder der gelernte Takt gerade nicht zu den letzten Elementen passt (andere Station, anderes Tempo) –
          in den beiden letzten Fällen stammen die Schwellen noch von vorher;
        – oder wenn ein Element anders gelesen wurde, als es zu den übrigen des Wortes passt, die Längen im Wort
          sauber in zwei Gruppen liegen und die neue Lesart nicht weniger plausibel ist.
        Das Wort ist noch nicht ausgegeben – die Anzeige zeigt ganze Wörter."""
        laeufe, alt, arten = self.wort_laeufe, self.wort_text, self.wort_arten
        self.wort_laeufe, self.wort_text, self.wort_arten = [], "", ""
        self.laeufe_fertig = laeufe           # für die Merkmale des Wortes (Tastung)
        self.gipfel_fertig, self.wort_gipfel = self.wort_gipfel, []
        erstes = self.wort_nr == 0
        self.wort_nr += 1
        marken = [ms for m, ms in laeufe if m]
        if len(marken) < 2 or not alt or self.tempo.fest:
            return
        if self._wort_wert(alt) >= 10:
            return                           # schon ein bekanntes Wort, Rufzeichen oder eine Zahl
        kurz = min(marken)
        punkt = float(np.median([x for x in marken if x < 1.5 * kurz]))
        # nur wenn das Wort in sich Punkte und Striche zeigt – ein Wort nur aus Strichen („OM“) würde sonst als
        # lauter Punkte gelesen
        if max(marken) < 2.2 * punkt:
            return
        strich = float(np.median([x for x in marken if x >= 2.2 * punkt]))
        schneller = not (punkt > 0.9 * self.tempo.punkt and strich > 0.8 * self.tempo.strich)
        unsicher = erstes or not self.tempo.passt()
        grenze = 2.0 * punkt
        # Pausen: zwei Einheiten dieses Wortes (Punkt + Pause im Zeichen – stimmt auch bei schwerer oder leichter
        # Tastung, bei der die Punkte länger oder kürzer sind als die Pausen dazwischen)
        innen = [ms for m, ms in laeufe if not m and ms < 1.6 * punkt]
        grenze_p = punkt + (float(np.median(innen)) if innen else punkt)
        neu, m, arten_neu = "", "", ""
        for an, ms in laeufe:
            if an:
                m += "." if ms < grenze else "-"
                arten_neu += m[-1]
            elif ms >= grenze_p:
                neu += cwk_morse.muster_zu_zeichen(m) or "*"
                m = ""
        if m:
            neu += cwk_morse.muster_zu_zeichen(m) or "*"
        offen = self.mischer.offen.get("e")
        if neu == alt or offen is None or offen[2] != alt:
            return
        w_neu, w_alt = self._wort_wert(neu), self._wort_wert(alt)
        besser = w_neu > w_alt and (schneller or unsicher) and len(marken) >= 3
        if not besser and w_neu >= w_alt and "*" not in neu and len(arten) == len(arten_neu) and arten != arten_neu:
            # ein Element wurde anders gelesen, als es zu den übrigen des Wortes passt („M“ für „A“: Punkt 34 ms und
            # Strich 100 ms beide als Strich). Nur wenn die Längen sauber in zwei Gruppen liegen (Maschinentastung) –
            # bei Handtastung streuen sie, da bleibt es bei der alten Lesart.
            # Und nur, wenn auch die Pausen im Wort zu diesem Punkt passen: ein Rauschfetzen vor lauter Punkten
            # („H“) sähe sonst aus wie ein Punkt vor Strichen („J“).
            kurze = [x for x in marken if x < grenze]
            lange = [x for x in marken if x >= grenze]
            pausen = [ms for an, ms in laeufe if not an]
            besser = (all(0.7 * punkt <= x <= 1.4 * punkt for x in kurze)
                      and all(0.75 * strich <= x <= 1.35 * strich for x in lange) and 2.4 <= strich / punkt <= 4.2
                      and bool(pausen) and 0.5 * punkt <= min(pausen) <= 1.6 * punkt)
        if besser:
            offen[2] = neu

    def unsichere_zeichen(self, laeufe, text, gipfel=None):
        """Welche Zeichen des Wortes standen auf der Kippe? Die Elemente und Pausen des Wortes (laeufe) werden mit den
        jetzigen Schwellen noch einmal zu Zeichen zusammengesetzt; ergibt das nicht genau den Text, bleibt alles, wie
        es ist (None). Sonst eine Liste: je Zeichen des Textes, ob es unsicher ist –
        – ein Element lag nahe an der Grenze zwischen Punkt und Strich, war viel kürzer als ein Punkt oder viel länger
          als ein Strich, oder deutlich schwächer als die anderen im Wort (gipfel: Pegel je Element),
        – die Zeichenpause danach war kaum länger als eine Pause im Zeichen,
        – das Muster war kein Zeichen (geteilt oder „*“)."""
        t = self.tempo
        ke = math.log(UNSICHER_ELEMENT)
        g = list(gipfel or [])
        g_mitte = float(np.median([x for x in g if x > 0])) if any(x > 0 for x in g) else 0.0
        teile, cur, k = [], None, 0
        for an, ms in laeufe:
            if an:
                if cur is None:
                    cur = {"m": "", "innen": [], "kippe": False}
                cur["m"] += "." if ms < t.schw_strich else "-"
                pegel = g[k] if k < len(g) else 0.0
                k += 1
                if (abs(math.log(max(ms, 1.0) / t.schw_strich)) < ke or ms < UNSICHER_KURZ * t.punkt
                        or ms > UNSICHER_LANG * t.strich or (g_mitte > 0 and 0 < pegel < UNSICHER_SCHWACH * g_mitte)):
                    cur["kippe"] = True
            elif cur is not None:
                if ms < t.schw_zeichen:
                    cur["innen"].append(ms)
                else:
                    cur["kippe"] = cur["kippe"] or ms < UNSICHER_PAUSE * t.schw_zeichen
                    teile.append(cur)
                    cur = None
        if cur is not None:
            teile.append(cur)
        neu, flags = "", []
        for z in teile:
            c = cwk_morse.muster_zu_zeichen(z["m"])
            kippe = z["kippe"]
            if c is None:
                c, kippe = self._teilen(z["m"], z["innen"]) or "*", True
            neu += c
            flags += [kippe] * len(c)
        return flags if neu == text else None

    def _unsicher_markieren(self):
        """Am Wortende (Schalter „Unsichere Zeichen als ·“): Zeichen, deren Lesart auf der Kippe stand, durch „·“
        ersetzen – statt eines geratenen Buchstabens. Bekannte Wörter, Rufzeichen und Zahlen bleiben, wie sie sind."""
        offen = self.mischer.offen.get("e")
        if offen is None or not offen[2] or not self.laeufe_fertig:
            return
        text = offen[2]
        if self._wort_wert(text) >= 10 or _wort_bekannt(text):
            return
        flags = self.unsichere_zeichen(self.laeufe_fertig, text, self.gipfel_fertig)
        if flags:
            # Läuft das Wort in bekannte Stücke auseinander („FERNICEQSO“ → FER NICE QSO, „CUAGN==“), bleiben diese
            # Stücke stehen – sonst könnte der Mischer das Wort danach nicht mehr trennen
            teile = zerlegt(text, self.mischer.bekannt())
            if len(teile) > 1 and "".join(t for t, _ in teile) == text:
                pos = 0
                for t, art in teile:
                    if art is not None:
                        flags[pos:pos + len(t)] = [False] * len(t)
                    pos += len(t)
        if flags and any(flags) and not all(flags):
            offen[2] = "".join(UNSICHER if f else c for c, f in zip(text, flags))

    def _zeichen_fertig(self):
        m = self.muster
        self.muster = ""
        innen = self.innen
        self.innen = []
        if not m:
            return
        z = cwk_morse.muster_zu_zeichen(m)
        if z is None:
            z = self._teilen(m, innen) or "*"
        self._ausgabe(z, self.zeichen_t)
        self.anzahl_zeichen += 1

    def _teilen(self, m, innen):
        """Unbekanntes Muster: an der längsten inneren Pause in zwei bekannte Zeichen teilen."""
        if len(innen) != len(m) - 1 or not innen:
            kand = range(1, len(m))
        else:
            kand = sorted(range(1, len(m)), key=lambda i: -innen[i - 1])
        for i in kand:
            a, b = cwk_morse.muster_zu_zeichen(m[:i]), cwk_morse.muster_zu_zeichen(m[i:])
            if a and b:
                return a + b
        return None

    def wort_merkmal(self):
        """Pegel (dB), Tonhöhe (Hz) und Punktlänge (ms) des eben fertigen Wortes; None ohne genug Messung."""
        if self.wm_n < 8:
            return None
        m = sorted(self.wm_marken)
        punkt = None
        if m:
            kurz = [x for x in m if x < 2.0 * m[0]]
            punkt = float(np.median(kurz))
            if m[0] > 1.8 * self.tempo.punkt and len(kurz) == len(m):
                punkt /= 3.0                              # nur Striche im Wort
        return {"von": self.wm_von, "bis": self.zz / FS2, "n": self.wm_n,
                "pegel": 20 * math.log10(self.wm_amp / self.wm_n + 1e-12),
                "f": self.wm_f / self.wm_fn if self.wm_fn >= 5 else None, "fn": self.wm_fn,
                "punkt": punkt, "elemente": len(m),
                # Zeiten des Wortes (Elemente und Pausen darin) für die Erkennung der Tastung (Hand/Maschine)
                "laeufe": list(self.wort_laeufe or self.laeufe_fertig), "einheit": self.tempo.einheit(),
                "snr": self.snr_glatt}

    def _ausgabe(self, s, t=None):
        folge = getattr(self, "folge_an", False)
        if s and s not in (" ", "\n"):
            self.wort_text += s
        elif s:
            if self.wm_n and not folge:
                self.mischer.merkmal(self.wort_merkmal())
            self._wm_neu()
            self.wort_laeufe, self.wort_text, self.wort_arten = [], "", ""
            self.laeufe_fertig = []
            self.wort_gipfel = []
        self.text.append(s)
        self.letztes = s[-1:] if s else self.letztes
        if folge and s != "\n":
            return                            # der Text kommt aus dem Folge-Verfahren; nur der Zeilenwechsel gilt von hier
        self.mischer.eigen(t if t is not None else self.zz / FS2, s)

    def _phase_anwenden(self):
        """Feinnachführung: mittlerer Phasenlauf eines Elements → Frequenzfehler, langsam nachstellen."""
        if not (self.afc_an or self.fein) or self.phase_n < 3:
            self.phase_summe, self.phase_n = 0.0, 0
            return
        df = self.phase_summe / self.phase_n * FS2 / (2 * math.pi)
        self.phase_summe, self.phase_n = 0.0, 0
        # Die gemeldete SNR liegt wegen der Rauschschätzung einige dB unter dem wahren Wert; das Tor entsprechend tief
        if self.snr_glatt is not None and self.snr_glatt > 2:
            df = max(-6.0, min(6.0, df))
            self.pitch += 0.25 * df
            if abs(self.pitch - self.pitch_start) > 150:     # nicht davonlaufen
                self.pitch = self.pitch_start + math.copysign(150, self.pitch - self.pitch_start)
            sp = getattr(self, "spitze", None)
            if sp is not None and abs(sp - self.pitch_start) < 60:
                self.pitch = min(sp + 6.0, max(sp - 6.0, self.pitch))


def datei_dekodieren(pfad, block=1200, decoder=None):
    """Eine WAV-Datei (12 kHz, mono, 16 Bit) wie im Betrieb in Stücken zu 0,1 s dekodieren."""
    import wave
    with wave.open(pfad, "rb") as w:
        rate = w.getframerate()
        daten = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
        if w.getnchannels() > 1:
            daten = daten[::w.getnchannels()]
    if rate != RATE:
        if rate % RATE == 0:
            f = rate // RATE
            daten = daten[:len(daten) // f * f].reshape(-1, f).mean(axis=1).astype(np.int16)
        else:
            raise ValueError("WAV braucht 12 000 Hz (oder ein Vielfaches)")
    d = decoder or Decoder()
    out = []
    for i in range(0, len(daten), block):
        out.append(d.verarbeiten(daten[i:i + block]))
    # Ende: noch offenes Zeichen ausgeben (kurzes Rauschen in Höhe des Dateirauschens hinterher)
    rest = np.random.default_rng(0).normal(0, max(1.0, float(np.std(daten[-RATE // 2:]))), RATE * 2)
    for i in range(0, len(rest), block):
        out.append(d.verarbeiten(np.clip(rest[i:i + block], -32768, 32767).astype(np.int16)))
    out.append(d.ende())
    return "".join(out), d
