# -*- coding: utf-8 -*-
# Aus der CW-Konsole übernommen (Stand 1.0.178) – geändert sind nur die Namen der eingebundenen Module.
"""Klappt ein QSO mit dieser Station? Einschätzung aus dem, was gerade zu hören ist: Signal, Tastung, Tempo und
wie sauber der Decoder die Station liest. Drei Stufen – „GUT“, „SCHWIERIG“, „EHER NICHT“ – mit Begründung."""
import re

import dxm_cw_decoder as cwk_decoder
import dxm_cw_text as cwk_text

MIN_WOERTER = 6          # so viele Wörter der Station braucht die Einschätzung
FENSTER = 30             # die letzten Wörter der Station zählen
LESBAR_GUT, LESBAR_MITTEL = 0.80, 0.60
SNR_GUT, SNR_MITTEL = 15.0, 8.0
WPM_SCHNELL = 30

_WORT = re.compile(r"[A-Z]{2,10}")
_VOKAL = re.compile(r"[AEIOUY]")
_ZAHL = re.compile(r"[0-9]{1,4}[A-Z]{0,2}|[1-5][1-9AENT][1-9NT]")
_ALLEIN = {"R", "K", "=", "?", "U", "A", "I", "O", "N", "C"}        # einzelne Zeichen, die in QSOs wirklich vorkommen


def lesbar(wort):
    """Sieht das Wort nach echtem Text aus (Abkürzung, Rufzeichen, Zahl, Name) – oder nach Zeichensalat?"""
    w = wort.strip().upper().rstrip(",.=-")
    if not w:
        return True
    k = w[:-1] if w.endswith("?") and len(w) > 1 else w
    if _ZAHL.fullmatch(k):
        return True
    if (cwk_text._bekannt_wort(w) or k in cwk_text.ABKUERZUNGEN or k in cwk_text.Q_GRUPPEN
            or k in cwk_decoder.LEXIKON or w in ("<AR>", "<SK>", "<KN>", "<BT>", "<AS>", "<BK>")):
        return True
    if len(w) == 1:
        return w in _ALLEIN
    if cwk_decoder._CALL_STRENG.fullmatch(k) and cwk_decoder._ist_call(k):
        return True
    if _ZAHL.fullmatch(k):
        return True
    if not _WORT.fullmatch(k) or not _VOKAL.search(k):
        return False                                   # Sonderzeichen, Ziffern mitten im Wort, kein Vokal
    if re.search(r"(.)\1\1", k) or re.search(r"[^AEIOUY]{5}", k):
        return False                                   # EEE, fünf Konsonanten am Stück
    return True


def anteil_lesbar(woerter):
    w = [x for x in woerter if x.strip()][-FENSTER:]
    if not w:
        return None, 0
    return sum(1 for x in w if lesbar(x)) / float(len(w)), len(w)


def bewerten(woerter, snr=None, tastung=None, wpm=None, call="", senden_ok=True, senden_grund=""):
    """→ (Stufe, Wort für die Kachel, Kurzbegründung, [alle Gründe]).
    Stufe: "gut", "mittel", "schlecht" oder "warten" (noch zu wenig gehört). Darf hier nicht gesendet werden
    (Sendesperre), bleibt die Einschätzung der Station stehen – mit dem Zusatz „nur hören“."""
    stufe, wort, kurz, gruende = _station(woerter, snr, tastung, wpm, call)
    if not senden_ok:
        grund = senden_grund or "hier darfst du nicht senden"
        return stufe, wort, "nur hören: %s" % grund, ["✘ Sendesperre: %s – hier nur zuhören" % grund] + gruende
    return stufe, wort, kurz, gruende


def _station(woerter, snr, tastung, wpm, call):
    anteil, n = anteil_lesbar(woerter)
    if n < MIN_WOERTER:
        return "warten", "hört zu …", "%d von %d Wörtern" % (n, MIN_WOERTER), [
            "Noch zu wenig von der Station gehört (%d von %d Wörtern)." % (n, MIN_WOERTER)]
    gut, mittel, schlecht = [], [], []
    p = round(100 * anteil)
    if anteil >= LESBAR_GUT:
        gut.append("Text sauber lesbar (%d %%)" % p)
    elif anteil >= LESBAR_MITTEL:
        mittel.append("Text lückenhaft (%d %% lesbar)" % p)
    else:
        schlecht.append("viel Zeichensalat (nur %d %% lesbar)" % p)
    if snr is not None:
        if snr >= SNR_GUT:
            gut.append("Signal kräftig (%d dB)" % round(snr))
        elif snr >= SNR_MITTEL:
            mittel.append("Signal mäßig (%d dB)" % round(snr))
        else:
            schlecht.append("Signal schwach (%d dB)" % round(snr))
    if tastung in ("maschine", "paddle"):
        gut.append("gleichmäßige Tastung (%s)" % ("Maschine" if tastung == "maschine" else "Paddle"))
    elif tastung in ("hand", "bug"):
        mittel.append("Handschrift (%s) – liest sich schwerer" % ("Handtaste" if tastung == "hand" else "Bug"))
    if wpm and wpm > WPM_SCHNELL:
        mittel.append("schnell (%d WPM)" % round(wpm))
    elif wpm:
        gut.append("%d WPM" % round(wpm))
    if not call:
        mittel.append("Rufzeichen noch nicht gelesen")
    gruende = (["✘ " + g for g in schlecht] + ["• " + g for g in mittel] + ["✔ " + g for g in gut])
    if schlecht:
        return "schlecht", "EHER NICHT", schlecht[0], gruende
    if len(mittel) >= 2:
        return "mittel", "SCHWIERIG", mittel[0], gruende
    return "gut", "GUT", (mittel[0] if mittel else gut[0]), gruende
