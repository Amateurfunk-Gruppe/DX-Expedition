# -*- coding: utf-8 -*-
"""Bild zu Klang: ein Bild hörbar machen – zum Anhören am PC und als WAV-Datei. Gesendet wird von hier nichts.

Das Bild wird als Notenblatt gelesen: von links nach rechts läuft die Zeit, von unten nach oben steigen die Töne. Die
Helligkeit eines Bildpunkts ist die Lautstärke seines Tons in diesem Augenblick – hell = laut, schwarz = still. Alle
Töne klingen zugleich. (Für das Bild im Wasserfall der Gegenstation gibt es dxm_wfbild – dort steht die Zeit senkrecht.
Hier lässt sich dieselbe Lesart wählen: „Zeit läuft von oben nach unten“.)

Tonleiter:
* gleichmäßig – die Töne liegen in gleichen Abständen in Hz (so zeigt sie ein Wasserfall),
* musikalisch – in gleichen Abständen in Halbtönen: unten liegen sie dichter, wie auf einer Klaviatur.

Harmonie-Raster: Jeder Ton rastet auf den nächsten Ton einer Tonart ein (Halbtöne, Dur, Moll, Pentatonik, Dur- und
Moll-Akkord) oder auf die Obertonreihe des Grundtons. Bildzeilen, die auf denselben Ton fallen, werden zu einem Ton
zusammengelegt (Leistungen addiert). So klingt ein Bild nach Akkorden und Läufen statt nach Rauschen.

Stereo: Jeder Ton bekommt einen festen Platz zwischen links und rechts (gleiche Leistung in der Summe); die Breite
ist einstellbar, 0 = Mono. Die Plätze hängen nur von der Nummer des Tons ab – dasselbe Bild klingt immer gleich.

Qualität: „schnell“ rechnet mit weniger Tönen und halber Abtastrate (zum Probehören), „fein“ mit allen.

Helligkeit → Lautstärke: gleichmäßig in dB über den eingestellten Umfang (weiß = voll, schwarz = still).
Ergebnis: float32, Spitze bei 0,89 (−1 dB), Anfang und Ende schwellen weich an und ab; als WAV 16 Bit."""
import wave

import numpy as np

QUALITAET = {"schnell": (24000, 64), "fein": (48000, 256)}     # Abtastrate in Hz, höchste Zahl der Töne
F_MIN, F_MAX = 40, 10000        # Hz
BREITE_MIN = 100                # Hz zwischen tiefstem und höchstem Ton
DAUER_MIN, DAUER_MAX = 2, 60    # Sekunden
UMFANG_MIN, UMFANG_MAX = 20, 60 # dB
ZEIT_MAX = 600                  # höchste Zahl der Zeitschritte
RAMPE = 0.02                    # s: An- und Abschwellen
SPITZE = 0.89                   # −1 dB unter Vollaussteuerung
A4 = 440.0

SKALEN = ("gleich", "musik")
# Halbtonschritte über dem Grundton; "ober" = Obertonreihe des Grundtons
RASTER = {"aus": None, "halb": tuple(range(12)), "dur": (0, 2, 4, 5, 7, 9, 11), "moll": (0, 2, 3, 5, 7, 8, 10),
          "penta": (0, 2, 4, 7, 9), "durakkord": (0, 4, 7), "mollakkord": (0, 3, 7), "ober": "ober"}
GRUNDTOENE = ("C", "Cis", "D", "Dis", "E", "F", "Fis", "G", "Gis", "A", "Ais", "H")

VORGABE = {"dauer": 8, "von": 80, "bis": 6000, "skala": "musik", "raster": "aus", "grundton": 0, "stereo": 60,
           "umfang": 40, "tauschen": False, "senkrecht": False, "qualitaet": "schnell"}

# Mitgelieferte Vorlagen (eigene Namen und Werte)
VORLAGEN = (
    ("Schlicht – wie im Wasserfall", {"dauer": 15, "von": 300, "bis": 3000, "skala": "gleich", "raster": "aus",
                                      "stereo": 0, "umfang": 30, "senkrecht": True}),
    ("Glockenspiel (Pentatonik)", {"dauer": 8, "von": 260, "bis": 6000, "skala": "musik", "raster": "penta",
                                   "grundton": 0, "stereo": 70, "umfang": 36}),
    ("Orgel (Dur)", {"dauer": 10, "von": 65, "bis": 2100, "skala": "musik", "raster": "dur", "grundton": 0,
                     "stereo": 40, "umfang": 40}),
    ("Fläche (Moll)", {"dauer": 12, "von": 110, "bis": 4200, "skala": "musik", "raster": "moll", "grundton": 9,
                       "stereo": 85, "umfang": 44}),
    ("Akkord (Dur-Dreiklang)", {"dauer": 8, "von": 130, "bis": 4200, "skala": "musik", "raster": "durakkord",
                                "grundton": 7, "stereo": 60, "umfang": 40}),
    ("Bass mit Obertönen", {"dauer": 8, "von": 55, "bis": 3000, "skala": "gleich", "raster": "ober", "grundton": 9,
                            "stereo": 30, "umfang": 40}),
    ("Wind und Rauschen", {"dauer": 12, "von": 100, "bis": 10000, "skala": "musik", "raster": "aus", "stereo": 100,
                           "umfang": 50}),
)


def einstellungen(e=None):
    """Vollständige, gültige Einstellungen aus einem (auch unvollständigen oder fremden) dict."""
    e = e if isinstance(e, dict) else {}
    aus = dict(VORGABE)

    def zahl(name, von, bis):
        try:
            aus[name] = int(max(von, min(bis, int(round(float(e.get(name, VORGABE[name])))))))
        except (TypeError, ValueError):
            aus[name] = VORGABE[name]

    zahl("dauer", DAUER_MIN, DAUER_MAX)
    zahl("von", F_MIN, F_MAX - BREITE_MIN)
    zahl("bis", F_MIN + BREITE_MIN, F_MAX)
    if aus["bis"] - aus["von"] < BREITE_MIN:
        aus["bis"] = min(F_MAX, aus["von"] + BREITE_MIN)
        aus["von"] = aus["bis"] - BREITE_MIN
    zahl("grundton", 0, 11)
    zahl("stereo", 0, 100)
    zahl("umfang", UMFANG_MIN, UMFANG_MAX)
    aus["skala"] = e.get("skala") if e.get("skala") in SKALEN else VORGABE["skala"]
    aus["raster"] = e.get("raster") if e.get("raster") in RASTER else VORGABE["raster"]
    aus["qualitaet"] = e.get("qualitaet") if e.get("qualitaet") in QUALITAET else VORGABE["qualitaet"]
    aus["tauschen"] = bool(e.get("tauschen", False))
    aus["senkrecht"] = bool(e.get("senkrecht", False))
    return aus


def rate(e):
    return QUALITAET[e["qualitaet"]][0]


def plan(breite, hoehe, e):
    """(Töne, Zeitschritte) für ein Bild mit breite × hoehe Punkten: höchstens so fein wie das Bild, die Töne
    höchstens so viele, wie die Qualität zulässt. Bei „senkrecht“ läuft die Zeit über die Bildhöhe."""
    if e["senkrecht"]:
        breite, hoehe = hoehe, breite
    toene = max(2, min(QUALITAET[e["qualitaet"]][1], int(hoehe)))
    zeit = max(2, min(ZEIT_MAX, int(breite), int(e["dauer"] * 40)))          # höchstens 40 Schritte je Sekunde
    return toene, zeit


def _note(f):
    return 69.0 + 12.0 * np.log2(np.asarray(f, dtype=np.float64) / A4)


def _hz(note):
    return A4 * 2.0 ** ((np.asarray(note, dtype=np.float64) - 69.0) / 12.0)


def leiter(e):
    """Die Töne, auf die das Raster einrastet (Hz, aufsteigend, innerhalb des Tonbereichs) – None ohne Raster.
    Liegt kein Ton der Leiter im Tonbereich (sehr schmaler Bereich), gilt der eine, der seiner Mitte am nächsten ist."""
    art = RASTER[e["raster"]]
    if art is None:
        return None
    von, bis = float(e["von"]), float(e["bis"])

    def drin(f):
        return f[(f >= von * 0.999) & (f <= bis * 1.001)]

    if art == "ober":
        # Grundton: die höchste Oktave des gewählten Tons, die nicht über dem tiefsten Ton liegt – so klingt das Bild
        # wie EIN Ton mit seinen Obertönen. Trifft keiner den Bereich, eine Oktave tiefer (dichtere Reihe).
        grund = float(_hz(e["grundton"] + 12))                      # Oktave ab C0
        while grund * 2 <= von:
            grund *= 2
        alle = grund * np.arange(1, int(bis / grund) + 2)
        while not len(drin(alle)) and grund > 20.0:
            grund /= 2
            alle = grund * np.arange(1, int(bis / grund) + 2)
    else:
        noten = np.arange(int(np.floor(_note(von))) - 13, int(np.ceil(_note(bis))) + 14)
        alle = _hz(noten[np.isin((noten - e["grundton"]) % 12, art)])
    f = drin(alle)
    if not len(f):
        mitte = np.sqrt(von * bis)
        f = alle[[int(np.abs(np.log2(alle / mitte)).argmin())]]
    return f


def toene(e, n):
    """n Bildzeilen (unten → oben) → (Frequenzen der verschiedenen Töne aufsteigend, Nummer des Tons je Zeile).
    Ohne Raster hat jede Zeile ihren eigenen Ton."""
    von, bis = float(e["von"]), float(e["bis"])
    x = (np.arange(n) + 0.5) / float(n)
    f = von + x * (bis - von) if e["skala"] == "gleich" else von * (bis / von) ** x
    stufen = leiter(e)
    if stufen is None:
        return f, np.arange(n)
    # nächster Ton der Leiter – der Abstand zählt in Halbtönen (so hört das Ohr)
    i = np.abs(np.log2(f[:, None] / stufen[None, :])).argmin(axis=1)
    genutzt, nummer = np.unique(i, return_inverse=True)
    return stufen[genutzt], nummer


def pegel(grau, umfang, tauschen=False):
    """Helligkeit 0 … 255 → Amplitude 0 … 1 (gleichmäßig in dB über umfang, schwarz = 0)."""
    b = np.clip(np.asarray(grau, dtype=np.float64) / 255.0, 0.0, 1.0)
    if tauschen:
        b = 1.0 - b
    a = 10.0 ** ((b - 1.0) * float(umfang) / 20.0)
    a[b < 0.04] = 0.0
    return a


def huellen(grau, e):
    """grau: Feld Töne × Zeitschritte (Zeile 0 = höchster Ton, Spalte 0 = Anfang), Helligkeit 0 … 255.
    Liefert (Frequenzen, Hüllkurven je Ton × Zeitschritt, Nummer des Tons je Bildzeile von unten)."""
    a = pegel(grau, e["umfang"], e["tauschen"])[::-1]              # Zeile 0 = tiefster Ton
    f, nummer = toene(e, a.shape[0])
    h = np.zeros((len(f), a.shape[1]))
    np.add.at(h, nummer, a * a)                                     # Zeilen desselben Tons: Leistungen addieren
    return f, np.sqrt(h), nummer


def plaetze(n, breite):
    """Platz jedes Tons zwischen links (−1) und rechts (+1), breite 0 … 100 %. Fest je Nummer (goldener Schnitt):
    Nachbartöne liegen weit auseinander, die Summe ist ausgewogen."""
    p = ((np.arange(n) * 0.6180339887498949) % 1.0) * 2.0 - 1.0
    return p * (float(breite) / 100.0)


def klang(grau, e, fortschritt=None, abbruch=None):
    """Bild → Klang. grau wie bei huellen(). Liefert float32: bei Stereo Feld n × 2, sonst n.
    fortschritt(0 … 100) wird zwischendurch gerufen; abbruch() → True bricht ab (Rückgabe None)."""
    e = einstellungen(e)
    sr = rate(e)
    f, h, _ = huellen(grau, e)
    n = int(round(e["dauer"] * sr))
    schritte = h.shape[1]
    t = np.arange(n) / float(sr)
    mitten = (np.arange(schritte) + 0.5) * e["dauer"] / float(schritte)
    stereo = e["stereo"] > 0
    ort = plaetze(len(f), e["stereo"])
    links = np.zeros(n)
    rechts = np.zeros(n) if stereo else None
    phasen = np.random.default_rng(1).uniform(0, 2 * np.pi, len(f))       # fest: dasselbe Bild klingt immer gleich
    dran = [k for k in range(len(f)) if h[k].any() and f[k] < 0.45 * sr]
    for nr, k in enumerate(dran):
        if abbruch is not None and abbruch():
            return None
        ton = np.interp(t, mitten, h[k]) * np.sin(2 * np.pi * f[k] * t + phasen[k])
        if stereo:
            w = (ort[k] + 1.0) * np.pi / 4.0
            links += np.cos(w) * ton
            rechts += np.sin(w) * ton
        else:
            links += ton
        if fortschritt is not None:
            fortschritt(int(100 * (nr + 1) / len(dran)))
    x = np.stack([links, rechts], axis=1) if stereo else links
    r = int(round(RAMPE * sr))
    if r > 0 and n > 2 * r:
        rampe = 0.5 - 0.5 * np.cos(np.pi * np.arange(r) / r)
        if stereo:
            x[:r] *= rampe[:, None]
            x[-r:] *= rampe[::-1][:, None]
        else:
            x[:r] *= rampe
            x[-r:] *= rampe[::-1]
    spitze = float(np.abs(x).max()) if len(x) else 0.0
    if spitze > 0.0:
        x *= SPITZE / spitze
    return x.astype(np.float32)


def vorschau(grau, e):
    """So klingt das Bild: Feld Töne × Zeitschritte (Zeile 0 = höchster Ton) mit Helligkeit 0 … 255. Zeilen, die das
    Raster auf denselben Ton legt, zeigen denselben Verlauf – man sieht die Stufen der Tonart."""
    e = einstellungen(e)
    _, h, nummer = huellen(grau, e)
    hoch = float(h.max())
    if hoch <= 0.0:
        return np.zeros(np.asarray(grau).shape, dtype=np.uint8)
    db = 20.0 * np.log10(np.maximum(h / hoch, 1e-6))
    hell = np.where(h > 0, np.clip(1.0 + db / float(e["umfang"]), 0.0, 1.0), 0.0)
    return (hell[nummer][::-1] * 255).astype(np.uint8)


def wav_schreiben(pfad, x, sr):
    """float32 (n oder n × 2) als WAV mit 16 Bit schreiben."""
    x = np.asarray(x, dtype=np.float32)
    kanaele = 1 if x.ndim == 1 else x.shape[1]
    pcm = np.clip(np.round(x * 32767.0), -32768, 32767).astype("<i2")
    with wave.open(pfad, "wb") as w:
        w.setnchannels(kanaele)
        w.setsampwidth(2)
        w.setframerate(int(sr))
        w.writeframes(pcm.tobytes())
    return pfad


def beschreibung(e, n_toene, n_zeit, verschiedene):
    """Angaben für die Zeile unter der Vorschau: (Töne im Bild, verschiedene Töne, Zeitschritte, Rate, Kanäle)."""
    e = einstellungen(e)
    return {"zeilen": int(n_toene), "toene": int(verschiedene), "zeit": int(n_zeit), "rate": rate(e),
            "kanaele": 2 if e["stereo"] > 0 else 1, "dauer": e["dauer"]}
