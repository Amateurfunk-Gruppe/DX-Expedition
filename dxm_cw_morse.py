# -*- coding: utf-8 -*-
"""Aus der CW-Konsole übernommen (unverändert bis auf diese Zeile).
Morsezeichen: vollständige Tabelle (ITU, dazu Umlaute und Betriebszeichen), Text → Tastung,
Tastung → Ton (WAV) für Mithörton und Testdateien.

Zeitmaß nach PARIS: ein Punkt dauert 1,2 / WPM Sekunden. Strich = 3 Punkte, Pause im Zeichen = 1,
zwischen Zeichen = 3, zwischen Wörtern = 7 Punkte.
Betriebszeichen werden in spitzen Klammern geschrieben (<AR>, <SK>, <KN> …) und ohne Pause gegeben.
„=“ ist <BT>, „+“ ist <AR>.
"""
import math
import os
import struct
import wave

# ---------------------------------------------------------------------------
# Tabelle
# ---------------------------------------------------------------------------
ZEICHEN = {
    "A": ".-", "B": "-...", "C": "-.-.", "D": "-..", "E": ".", "F": "..-.", "G": "--.", "H": "....",
    "I": "..", "J": ".---", "K": "-.-", "L": ".-..", "M": "--", "N": "-.", "O": "---", "P": ".--.",
    "Q": "--.-", "R": ".-.", "S": "...", "T": "-", "U": "..-", "V": "...-", "W": ".--", "X": "-..-",
    "Y": "-.--", "Z": "--..",
    "0": "-----", "1": ".----", "2": "..---", "3": "...--", "4": "....-", "5": ".....", "6": "-....",
    "7": "--...", "8": "---..", "9": "----.",
    ".": ".-.-.-", ",": "--..--", "?": "..--..", "'": ".----.", "!": "-.-.--", "/": "-..-.",
    "(": "-.--.", ")": "-.--.-", "&": ".-...", ":": "---...", ";": "-.-.-.", "=": "-...-",
    "+": ".-.-.", "-": "-....-", "_": "..--.-", '"': ".-..-.", "$": "...-..-", "@": ".--.-.",
    # deutsche und weitere Sonderzeichen
    "Ä": ".-.-", "Ö": "---.", "Ü": "..--", "ß": "...--..", "É": "..-..", "È": ".-..-", "À": ".--.-",
    "Ñ": "--.--", "Ç": "-.-..",
}
# „CH“ (----) wird als eigenes Zeichen gegeben
ZEICHEN["CH"] = "----"

BETRIEB = {
    "<AR>": ".-.-.",      # Ende der Nachricht
    "<SK>": "...-.-",     # Ende der Verbindung
    "<KN>": "-.--.",      # nur die gerufene Station antworten
    "<BT>": "-...-",      # Trennung (wird als „=“ angezeigt)
    "<AS>": ".-...",      # bitte warten
    "<SN>": "...-.",      # verstanden (auch <VE>)
    "<KA>": "-.-.-",      # Spruchanfang (auch <CT>)
    "<HH>": "........",   # Irrung
    "<SOS>": "...---...",
    "<CL>": "-.-..-..",   # Station schließt
    "<BK>": "-...-.-",    # Unterbrechung (Break)
}
# „CH“ als ein Zeichen nur in spitzen Klammern (<CH>) – sonst C und H einzeln (Rufzeichen!)
ALIAS = {"<VE>": "<SN>", "<CT>": "<KA>", "<AA>": "Ä", "<CH>": "CH"}

# Rückwärts: Muster → Anzeige. Betriebszeichen gehen vor gleichlautenden Satzzeichen:
# .-.-. = <AR> (statt +), -.--. = <KN> (statt Klammer auf), -...- = „=“ (BT), .-... = <AS> (statt &)
DEKODIER = {}
for _z, _m in ZEICHEN.items():
    DEKODIER.setdefault(_m, _z)
for _z, _m in BETRIEB.items():
    DEKODIER[_m] = "=" if _z == "<BT>" else _z
DEKODIER["-...-"] = "="
DEKODIER["..--"] = "Ü"
DEKODIER["---."] = "Ö"
DEKODIER[".-.-"] = "Ä"


def zeichen_zu_muster(z):
    """Ein Zeichen (oder Betriebszeichen in <>) → Muster aus . und -; None, wenn unbekannt."""
    z = z.upper() if not z.startswith("<") else z.upper()
    if z in ALIAS:
        z = ALIAS[z]
    if z in BETRIEB:
        return BETRIEB[z]
    return ZEICHEN.get(z)


def muster_zu_zeichen(m):
    return DEKODIER.get(m)


def zerlegen(text):
    """Text → Liste von Wörtern, jedes eine Liste von Zeichen ("A", "CH", "<AR>" …).
    Unbekannte Zeichen fallen weg. Kleinbuchstaben werden groß."""
    woerter, wort = [], []
    t = (text or "").replace("\n", " ").replace("\t", " ")
    i = 0
    while i < len(t):
        c = t[i]
        if c == " ":
            if wort:
                woerter.append(wort)
                wort = []
            i += 1
            continue
        if c == "<":
            j = t.find(">", i)
            if j > i:
                tok = t[i:j + 1].upper()
                if zeichen_zu_muster(tok):
                    wort.append(ALIAS.get(tok, tok))
                    i = j + 1
                    continue
        if c.upper() in ZEICHEN or c in ZEICHEN:
            wort.append(c.upper() if c.upper() in ZEICHEN else c)
        i += 1
    if wort:
        woerter.append(wort)
    return woerter


def normalisieren(text):
    """Für Vergleiche: Großbuchstaben, ein Leerzeichen zwischen Wörtern, nur bekannte Zeichen."""
    return " ".join("".join(w) for w in zerlegen(text))


# ---------------------------------------------------------------------------
# Tastung: Liste von (an?, Dauer in Punkten)
# ---------------------------------------------------------------------------
def tastung(text, farnsworth=None):
    """Text → [(True/False, Einheiten)]. farnsworth: Faktor > 1 dehnt Zeichen- und Wortpausen."""
    f = max(1.0, float(farnsworth or 1.0))
    folge = []
    woerter = zerlegen(text)
    for wi, wort in enumerate(woerter):
        for zi, z in enumerate(wort):
            m = zeichen_zu_muster(z) or ""
            for ei, e in enumerate(m):
                folge.append((True, 1.0 if e == "." else 3.0))
                if ei < len(m) - 1:
                    folge.append((False, 1.0))
            if zi < len(wort) - 1:
                folge.append((False, 3.0 * f))
        if wi < len(woerter) - 1:
            folge.append((False, 7.0 * f))
    return folge


def dauer_s(text, wpm, farnsworth=None):
    """Spieldauer eines Textes in Sekunden bei wpm (PARIS)."""
    punkt = 1.2 / max(1.0, float(wpm))
    return sum(d for _, d in tastung(text, farnsworth)) * punkt


def zeichen_zeiten(text, wpm):
    """Für die Fortschrittsanzeige beim Senden: für jedes Zeichen von text (Index im Text) die Zeit in
    Sekunden ab Beginn, zu der es fertig gegeben ist. Leerzeichen bekommen die Zeit des Wortendes."""
    punkt = 1.2 / max(1.0, float(wpm))
    zeiten = []
    t = 0.0
    i = 0
    s = text or ""
    erstes = True
    while i < len(s):
        c = s[i]
        if c == " ":
            if not erstes:
                t += 4 * punkt            # 7 statt 3 Einheiten
            zeiten.append((i, t))
            i += 1
            while i < len(s) and s[i] == " ":
                zeiten.append((i, t))
                i += 1
            continue
        tok, laenge = c, 1
        if c == "<":
            j = s.find(">", i)
            if j > i and zeichen_zu_muster(s[i:j + 1]):
                tok, laenge = s[i:j + 1], j + 1 - i
        m = zeichen_zu_muster(tok)
        if m:
            if not erstes:
                t += 3 * punkt
            t += sum(1 if e == "." else 3 for e in m) * punkt + (len(m) - 1) * punkt
            erstes = False
        for k in range(laenge):
            zeiten.append((i + k, t))
        i += laenge
    return zeiten


# ---------------------------------------------------------------------------
# Ton erzeugen (nach dem Muster von dxe_ton_erzeugen aus WSJT-X DX Expedition)
# ---------------------------------------------------------------------------
def ton(folge, wpm, pitch=700.0, rate=12000, flanke_ms=5.0, pegel=0.5, punkt_s=None):
    """Tastung → Abtastwerte (Liste float −1 … 1). Weiche Flanken (Raised Cosine) gegen Tastklicks."""
    try:
        import numpy as np
    except ImportError:
        np = None
    punkt = punkt_s or 1.2 / max(1.0, float(wpm))
    n_ges = int(sum(d for _, d in folge) * punkt * rate) + 1
    if np is not None:
        hk = np.zeros(n_ges, dtype=np.float64)
        pos = 0.0
        for an, d in folge:
            a, b = int(pos * rate), int((pos + d * punkt) * rate)
            if an:
                hk[a:b] = 1.0
            pos += d * punkt
        r = max(1, int(rate * flanke_ms / 1000.0))
        kern = np.hanning(2 * r + 1)
        kern /= kern.sum()
        hk = np.convolve(hk, kern, mode="same")
        t = np.arange(n_ges) / rate
        return (pegel * hk * np.sin(2 * math.pi * pitch * t)).astype(np.float32)
    proben = []
    for an, d in folge:
        n = int(rate * d * punkt)
        rampe = max(1, int(rate * flanke_ms / 1000.0))
        for i in range(n):
            if an:
                h = min(1.0, i / rampe, (n - 1 - i) / rampe)
                proben.append(pegel * h * math.sin(2 * math.pi * pitch * (len(proben)) / rate))
            else:
                proben.append(0.0)
    return proben


def wav_schreiben(pfad, proben, rate=12000):
    """Float-Abtastwerte (−1 … 1) als 16-Bit-Mono-WAV."""
    ordner = os.path.dirname(os.path.abspath(pfad))
    os.makedirs(ordner, exist_ok=True)
    try:
        import numpy as np
        daten = (np.clip(np.asarray(proben, dtype=np.float64), -1, 1) * 32767).astype("<i2").tobytes()
    except ImportError:
        daten = struct.pack("<%dh" % len(proben), *[int(max(-1, min(1, x)) * 32767) for x in proben])
    with wave.open(pfad, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(daten)


def text_als_wav(pfad, text, wpm=20, pitch=700.0, rate=12000):
    """Text direkt als WAV (z. B. Mithörton oder Hinweiston)."""
    wav_schreiben(pfad, ton(tastung(text), wpm, pitch, rate), rate)
