# -*- coding: utf-8 -*-
"""SSTV: Bilder empfangen und senden (Martin, Scottie, Robot, PD).

Ein Bild ist ein Ton zwischen 1500 Hz (schwarz) und 2300 Hz (weiß), Zeile für Zeile; vor jeder Zeile steht ein kurzer
Synchronimpuls bei 1200 Hz. Am Anfang sagt eine Kennung (VIS), welche Bildart kommt.

Empfang: Empfang.ton(int16-Werte bei 12000 Hz) → Liste von Meldungen, siehe dort.
Senden:  welle(Bildfeld, Art) → Ton bei 48000 Hz, der erst beim Abspielen entsteht (ein Bild dauert bis zu 4 Minuten).
"""
import numpy as np

RATE_RX = 12000
RATE_TX = 48000
SYNC, SCHWARZ, WEISS = 1200.0, 1500.0, 2300.0


class Art:
    """Aufbau einer Bildart. teile: (Kanal, Beginn gegenüber dem Synchronimpuls, Dauer) in Sekunden."""

    def __init__(self, name, vis, breite, hoehe, sync, takt, teile, farbe, je=1, bild_ab=0.0):
        self.name, self.vis, self.breite, self.hoehe = name, vis, breite, hoehe
        self.sync, self.takt, self.teile, self.farbe = sync, takt, teile, farbe
        self.je = je                            # Bildzeilen je Synchronimpuls
        self.bild_ab = bild_ab                  # erster Synchronimpuls nach dem Ende der Kennung
        self.takte = hoehe // je
        self.dauer = self.takt * self.takte + 0.91


def _martin(name, vis, punkt):
    k = punkt * 320
    s, p = 0.004862, 0.000572
    a = s + p
    return Art(name, vis, 320, 256, s, a + 3 * (k + p), [("G", a, k), ("B", a + k + p, k), ("R", a + 2 * (k + p), k)], "RGB")


def _scottie(name, vis, punkt):
    k = punkt * 320
    s, p = 0.009, 0.0015
    return Art(name, vis, 320, 256, s, s + 3 * (k + p), [("G", -2 * k - p, k), ("B", -k, k), ("R", s + p, k)], "RGB",
               bild_ab=0.009 + 2 * (p + k))


def _pd(name, vis, b, h, punkt):
    k = punkt * b
    a = 0.02 + 0.00208
    return Art(name, vis, b, h, 0.02, a + 4 * k, [("Y", a, k), ("V", a + k, k), ("U", a + 2 * k, k), ("Y2", a + 3 * k, k)], "YUV", je=2)


ARTEN = [
    _martin("Martin M1", 44, 0.0004576), _martin("Martin M2", 40, 0.0002288),
    _scottie("Scottie S1", 60, 0.000432), _scottie("Scottie S2", 56, 0.0002752), _scottie("Scottie DX", 76, 0.00108),
    Art("Robot 36", 8, 320, 240, 0.009, 0.15, [("Y", 0.012, 0.088), ("UV", 0.106, 0.044)], "YUV"),
    Art("Robot 72", 12, 320, 240, 0.009, 0.3, [("Y", 0.012, 0.138), ("V", 0.156, 0.069), ("U", 0.231, 0.069)], "YUV"),
    _pd("PD 50", 93, 320, 256, 0.000286), _pd("PD 90", 99, 320, 256, 0.000532), _pd("PD 120", 95, 640, 496, 0.00019),
    _pd("PD 160", 98, 512, 400, 0.000382), _pd("PD 180", 96, 640, 496, 0.000286), _pd("PD 240", 97, 640, 496, 0.000382)]
NACH_NAME = {a.name: a for a in ARTEN}
NACH_VIS = {a.vis: a for a in ARTEN}


def _farben(kanal, art):
    """Kanäle (0–255) eines Taktes → RGB-Zeilen."""
    if art.farbe == "RGB":
        return [np.stack([kanal["R"], kanal["G"], kanal["B"]], axis=1)]
    zeilen = []
    for y in ("Y", "Y2"):
        if y in kanal:
            c = 1.164383 * (kanal[y] - 16)
            v, u = kanal["V"] - 128, kanal["U"] - 128
            zeilen.append(np.stack([c + 1.596027 * v, c - 0.391762 * u - 0.812968 * v, c + 2.017232 * u], axis=1))
    return zeilen


# --------------------------------------------------------------------------- Empfang
class Empfang:
    """Meldungen von ton():
      ("beginn", Art, Verstimmung in Hz, mit Kennung?)   ein Bild fängt an
      ("zeilen", bis, Bildfeld)                          so viele Zeilen stehen im Bild (Bildfeld: Höhe × Breite × 3)
      ("fertig", Art, Bildfeld, vollständig?)            Bild zu Ende, mit dem genauen Zeilentakt neu gerechnet
    """
    STUFE = 24                          # Raster der Kennungssuche: 2 ms

    def __init__(self, ohne_kennung=True):
        n = 61
        t = np.arange(n) - n // 2
        h = np.sinc(2 * 800.0 / RATE_RX * t) * np.hamming(n)
        self._h = (h / h.sum()).astype(np.float32)
        self.ohne_kennung = ohne_kennung
        self._rest = np.zeros(n - 1, dtype=np.float32)
        self._n = 0                     # Werte seit dem Start
        self._leeren()

    def _leeren(self):
        self._z = np.zeros(1, dtype=np.complex64)
        self._ab = self._n              # Nummer des ersten Wertes in _z
        self._vis_bis = self._n
        self._such_bis = self._n
        self.art = None
        self.versatz = 0.0
        self.pegel = 0.0

    # ----- Eingang -----
    def ton(self, x):
        x = np.asarray(x, dtype=np.float32) / 32768.0
        if not len(x):
            return []
        y = np.concatenate([self._rest, x])
        self._rest = y[-(len(self._h) - 1):]
        nr = self._n - (len(self._h) - 1) + np.arange(len(y))
        # um 1750 Hz herunter und auf ±800 Hz begrenzen
        yy = y * np.exp(-2j * np.pi * 1750.0 / RATE_RX * (nr % (RATE_RX * 4))).astype(np.complex64)
        z = np.convolve(yy, self._h, "valid").astype(np.complex64)
        self._n += len(x)
        self._z = np.concatenate([self._z, z])
        self.pegel = float(np.mean(np.abs(z) ** 2))
        if self.art is None:
            m = self._kennung_suchen() or (self._takt_suchen() if self.ohne_kennung else None)
            if m:
                return [m] + self._bild()
            halten = 9 * RATE_RX
            if len(self._z) > halten + RATE_RX:
                self._kuerzen(len(self._z) - halten)
            return []
        return self._bild()

    def _kuerzen(self, weg):
        self._z = self._z[weg:]
        self._ab += weg

    def _freq(self, a, e):
        """Mittlere Frequenz zwischen zwei Stellen (Nummern in _z), aus der Phasendrehung von Wert zu Wert."""
        z = self._z[max(0, a):e]
        if len(z) < 3:
            return 0.0
        return float(np.angle(np.vdot(z[:-1], z[1:]))) * RATE_RX / (2 * np.pi) + 1750.0

    def _linie(self, a, e, um):
        """Frequenz eines Dauertons nahe `um` (±150 Hz) als Spitze im Spektrum – genau auch im Rauschen."""
        z = self._z[max(0, a):e]
        s = np.abs(np.fft.fft(z * np.hanning(len(z)), 32768))
        f = np.fft.fftfreq(32768, 1.0 / RATE_RX) + 1750.0
        return float(f[int(np.argmax(np.where(np.abs(f - um) <= 150, s, 0)))])

    # ----- Kennung (VIS) -----
    def _kennung_suchen(self):
        bit = int(0.03 * RATE_RX)
        i = max(int(0.25 * RATE_RX), self._vis_bis - self._ab)
        stellen = np.arange(i, len(self._z) - 11 * bit, self.STUFE)
        if len(stellen) < 5:
            return None
        # rasches Aussortieren: gleitende Frequenz über 10 ms
        p = np.concatenate([[0], np.cumsum(np.conj(self._z[:-1]) * self._z[1:])])
        w = int(0.01 * RATE_RX)

        def f(ab):
            a = np.clip(stellen + int(ab * RATE_RX), 0, len(p) - w - 1)
            return np.angle(p[a + w] - p[a]) * RATE_RX / (2 * np.pi) + 1750.0
        vor = np.median([f(-0.20), f(-0.15), f(-0.10), f(-0.06), f(-0.03)], axis=0)
        gut = np.abs(vor - 1900) < 130
        gut &= np.abs(f(0.010) - (vor - 700)) < 90
        gut &= np.abs(f(0.280) - (vor - 700)) < 110
        # die letzten 10 ms beim nächsten Mal noch einmal ansehen: dort kann die beste Stelle noch kommen
        self._vis_bis = self._ab + int(stellen[-1]) - 120
        beste = None
        for s in stellen[gut]:
            s = int(s)
            off = self._linie(s - int(0.25 * RATE_RX), s - int(0.02 * RATE_RX), 1900.0) - 1900.0
            rand = int(0.004 * RATE_RX)
            fr = [self._freq(s + k * bit + rand, s + (k + 1) * bit - rand) - off for k in range(10)]
            bits = [1 if x < 1200 else 0 for x in fr[1:9]]
            if sum(bits) % 2 or abs(fr[0] - 1200) > 60 or abs(fr[9] - 1200) > 60:
                continue
            fehler = sum(abs(x - (1100 if b else 1300)) for x, b in zip(fr[1:9], bits)) + abs(fr[0] - 1200) + abs(fr[9] - 1200)
            art = NACH_VIS.get(sum(b << k for k, b in enumerate(bits[:7])))
            if art and (beste is None or fehler < beste[0]):
                beste = (fehler, s, off, art)
        if not beste:
            return None
        _, s, off, art = beste
        return self._anfangen(art, s + 10 * bit + int(round(art.bild_ab * RATE_RX)), off, True, 0.012)

    # ----- ohne Kennung: der Zeilentakt verrät die Bildart -----
    def _sync_kurve(self, a, e, dauer):
        """Wie viel Synchronton (1200 Hz) steckt ab jeder Stelle in den nächsten `dauer` Sekunden (0–1)."""
        n = int(round(dauer * RATE_RX))
        z = self._z[max(0, a):e + n]
        if len(z) < n + 2:
            return np.zeros(0)
        t = np.arange(len(z))
        y = np.concatenate([[0], np.cumsum(z * np.exp(-2j * np.pi * (SYNC + self.versatz - 1750.0) / RATE_RX * t))])
        k = np.concatenate([[0], np.cumsum(np.abs(z).astype(np.float64) ** 2)])
        return np.abs(y[n:] - y[:-n]) ** 2 / (n * (k[n:] - k[:-n]) + 1e-12)

    def _takt_suchen(self):
        if self._n - self._such_bis < RATE_RX or len(self._z) < 8 * RATE_RX:
            return None
        self._such_bis = self._n
        bestes = None
        kurven = {}
        for art in sorted(ARTEN, key=lambda a: a.takt):
            if art.sync not in kurven:
                c = self._sync_kurve(0, len(self._z), art.sync)
                kurven[art.sync] = c[:len(c) // 6 * 6].reshape(-1, 6).max(axis=1)      # 0,5 ms
            c = kurven[art.sync]
            t = art.takt * RATE_RX / 6.0
            n = int(len(c) / t)
            if n < 6:
                continue
            idx = np.round(np.arange(n)[:, None] * t + np.arange(int(t))[None, :]).astype(int)
            v = np.sort(c[np.minimum(idx, len(c) - 1)], axis=0)
            m = v[max(1, n // 5):].mean(axis=0)
            k = int(np.argmax(m))
            wert = float(m[k] - np.median(m))
            # ein Vielfaches des Taktes passt auch: der zuerst gefundene bleibt, wenn er fast so gut ist
            if wert > 0.42 and m[k] > 0.6 and (bestes is None or wert > bestes[0] + 0.12):
                bestes = (wert, art, k * 6)
        if not bestes:
            return None
        return self._anfangen(bestes[1], bestes[2], 0.0, False, 0.004)

    def von_hand(self, name):
        """Ab jetzt in dieser Bildart mitschreiben (keine Kennung gehört)."""
        art = NACH_NAME[name]
        n = min(len(self._z) - 1, int(max(3.0, 5 * art.takt) * RATE_RX))
        c = self._sync_kurve(len(self._z) - n, len(self._z), art.sync)
        t = int(round(art.takt * RATE_RX))
        k = int(np.argmax(c[:len(c) // t * t].reshape(-1, t).mean(axis=0))) if len(c) > 2 * t else 0
        return self._anfangen(art, len(self._z) - n + k, 0.0, False, 0.01)

    def _anfangen(self, art, stelle, versatz, kennung, fenster):
        self.art, self.versatz = art, versatz
        self._erste = float(self._ab + stelle)      # Nummer des ersten Synchronimpulses
        self._takt = art.takt * RATE_RX
        self._zeile = 0
        self._messung = []                          # (Takt, Nummer, Güte)
        self._fenster = fenster
        self._kanal = {}
        self._soll = self._ist = 0.0                # Synchronton: wie weit von 1750 Hz er liegen soll und gemessen wird
        self.bild = np.zeros((art.hoehe, art.breite, 3), dtype=np.uint8)
        vor = int(-min(0.0, min(x[1] for x in art.teile)) * RATE_RX) + 400
        self._kuerzen(max(0, min(len(self._z) - 1, stelle - vor)))
        self.sync_guete = 0.0
        return ("beginn", art, versatz, kennung)

    def abbrechen(self):
        """Bild vorzeitig beenden. Liefert die Schlussmeldung oder None."""
        return None if self.art is None else self._schluss(False)

    # ----- Bild -----
    def _ort(self, k):
        return self._erste + k * self._takt

    def _bild(self):
        art, neu = self.art, False
        hinten = max(b + d for _, b, d in art.teile)
        while self._zeile < art.takte:
            if self._ort(self._zeile) + (hinten + 0.012) * RATE_RX > self._ab + len(self._z):
                break
            self._sync_messen(self._zeile)
            self._zeichnen(self._zeile)
            self._zeile += 1
            neu = True
        aus = [("zeilen", self._zeile * art.je, self.bild)] if neu else []
        if self._zeile >= art.takte:
            aus.append(self._schluss(True))
        return aus

    def _sync_messen(self, k):
        w = int(self._fenster * RATE_RX)
        a = int(round(self._ort(k) - self._ab)) - w
        if a < 0:
            return
        c = self._sync_kurve(a, a + 2 * w + 1, self.art.sync)
        if not len(c):
            return
        i = int(np.argmax(c))
        self.sync_guete += 0.15 * (float(c[i]) - self.sync_guete)
        if c[i] < 0.5 or i in (0, len(c) - 1):
            return
        # Schwerpunkt der Spitze: genauer als ein Abtastwert
        von, bis = max(0, i - 6), min(len(c), i + 7)
        g = np.maximum(c[von:bis] - c[von:bis].min(), 0) + 1e-9
        self._messung.append((k, self._ab + a + float((np.arange(von, bis) * g).sum() / g.sum()), float(c[i])))
        # Rauschen zieht jede gemessene Frequenz zur Mitte (1750 Hz) und macht das Bild flau. Wie stark, zeigt der
        # Synchronton, dessen Frequenz bekannt ist.
        rand = int(0.0008 * RATE_RX)
        d = int(self.art.sync * RATE_RX)
        z = self._z[a + i + rand:a + i + d - rand]
        if len(z) > 10:
            self._ist = 0.95 * self._ist + 0.05 * (np.angle(np.vdot(z[:-1], z[1:])) * RATE_RX / (2 * np.pi))
            self._soll = 0.95 * self._soll + 0.05 * (SYNC + self.versatz - 1750.0)
        n = len(self._messung)
        if n >= 3:
            self._anpassen(steigung=n >= 10)
            self._fenster = max(0.002, self._fenster * 0.8)

    def _anpassen(self, steigung):
        """Zeilentakt der Gegenstation aus allen bisher gemessenen Impulsen (Ausreißer zählen nicht)."""
        m = np.array(self._messung)
        k, p, g = m[:, 0], m[:, 1], m[:, 2]
        soll = self.art.takt * RATE_RX
        b = self._takt if steigung else soll
        a = float(np.median(p - k * b))
        for _ in range(4):
            r = np.abs(p - a - k * b)
            gut = r < max(4.0, 2.5 * float(np.median(r)))
            if gut.sum() < 3:
                break
            if steigung and np.ptp(k[gut]) >= 8:
                b, a = np.polyfit(k[gut], p[gut], 1, w=g[gut])
                if abs(b / soll - 1) > 0.004:       # so schief geht keine Soundkarte
                    b = soll
                    a = float(np.median(p[gut] - k[gut] * b))
            else:
                a = float(np.average(p[gut] - k[gut] * b, weights=g[gut]))
        self._erste, self._takt = float(a), float(b)

    def _zeichnen(self, k):
        art = self.art
        o = self._ort(k) - self._ab
        st = self._takt / (art.takt * RATE_RX)
        von = max(0, int(o + min(b for _, b, _ in art.teile) * RATE_RX) - 40)
        bis = min(len(self._z), int(o + max(b + d for _, b, d in art.teile) * RATE_RX) + 60)
        z = self._z[von:bis]
        if len(z) < 10:
            return
        # laufende Summe der Phasendrehungen; gedämpfter Betrag, damit nicht ein starker Augenblick die Farbe bestimmt
        d = np.conj(z[:-1]) * z[1:]
        p = np.concatenate([[0], np.cumsum(d / (np.abs(d) ** 0.5 + 1e-12))])
        nr = np.arange(len(p))
        mehr = max(1.0, min(1.8, self._soll / self._ist)) if self._ist < -100 else 1.0

        def teil(beginn, dauer, breite):
            """Helligkeiten (0–255) eines Kanals: je Bildpunkt die mittlere Frequenz."""
            x = o - von + (beginn + np.arange(breite + 1) * dauer / breite) * RATE_RX * st
            extra = max(0.0, (6.0 - dauer / breite * RATE_RX) / 2)      # sehr kurze Punkte: etwas breiter mitteln
            a, e = np.clip(x[:-1] - extra, 0, nr[-1]), np.clip(x[1:] + extra, 0, nr[-1])
            q = np.interp(e, nr, p.real) - np.interp(a, nr, p.real) + 1j * (np.interp(e, nr, p.imag) - np.interp(a, nr, p.imag))
            f = np.angle(q) * RATE_RX / (2 * np.pi) * mehr + 1750.0 - self.versatz
            return np.clip((f - SCHWARZ) / (WEISS - SCHWARZ) * 255.0, 0, 255)
        kanal = {}
        for name, b, dauer in art.teile:
            if name == "UV":                        # Robot 36: abwechselnd Rot- und Blauanteil
                kanal["V" if k % 2 == 0 else "U"] = np.repeat(teil(b, dauer, art.breite // 2), 2)
            elif art.name == "Robot 72" and name in "UV":
                kanal[name] = np.repeat(teil(b, dauer, art.breite // 2), 2)
            else:
                kanal[name] = teil(b, dauer, art.breite)
        if art.name == "Robot 36":
            self._kanal[k] = kanal
            # Farbe gilt für zwei Zeilen: mit der ungeraden Zeile werden beide fertig
            grau = np.full(art.breite, 128.0)
            v = self._kanal.get(k - k % 2, {}).get("V", grau)
            u = self._kanal.get(k - k % 2 + 1, {}).get("U", grau)
            for q in ((k - 1, k) if k % 2 else (k,)):
                if q in self._kanal:
                    self.bild[q] = np.clip(_farben({"Y": self._kanal[q]["Y"], "V": v, "U": u}, art)[0], 0, 255).astype(np.uint8)
            return
        for j, zeile in enumerate(_farben(kanal, art)):
            self.bild[k * art.je + j] = np.clip(zeile, 0, 255).astype(np.uint8)

    def _schluss(self, ganz):
        art, bis = self.art, self._zeile
        if len(self._messung) >= 10:
            self._anpassen(steigung=True)
            self._kanal = {}
            for k in range(bis):                    # noch einmal mit dem genauen Takt: das Bild steht gerade
                self._zeichnen(k)
        bild = self.bild
        self.syncs = len(self._messung)
        self._kuerzen(max(0, min(len(self._z) - 1, int(self._ort(bis) - self._ab))))
        z, ab = self._z, self._ab
        self._leeren()
        self._z, self._ab, self._vis_bis = z, ab, ab
        self._kanal, self.bild = {}, None
        return ("fertig", art, bild, bool(ganz))


# --------------------------------------------------------------------------- Senden
class Welle:
    """Ton aus Abschnitten fester Frequenz mit durchgehender Phase; gerechnet wird erst beim Abspielen."""

    def __init__(self, dauern, freq, rate=RATE_TX):
        self.rate = rate
        self.g = np.concatenate([[0.0], np.cumsum(np.asarray(dauern, dtype=np.float64))]) * rate
        self.f = np.asarray(freq, dtype=np.float64) / rate
        self.p = np.concatenate([[0.0], np.cumsum(np.diff(self.g) * self.f)])
        self.n = int(self.g[-1])

    def __len__(self):
        return self.n

    def __getitem__(self, k):
        a, e, _ = k.indices(self.n)
        x = np.arange(a, e, dtype=np.float64)
        i = np.clip(np.searchsorted(self.g, x, side="right") - 1, 0, len(self.f) - 1)
        w = np.sin(2 * np.pi * ((self.p[i] + (x - self.g[i]) * self.f[i]) % 1.0))
        r = self.rate * 0.005                       # weich beginnen und enden
        return (w * np.clip(np.minimum((x + 1) / r, (self.n - x) / r), 0, 1)).astype(np.float32)


def welle(bild, art, rate=RATE_TX):
    """Bild (Höhe × Breite × 3, 0–255) in der Größe der Bildart → Ton mit Kennung."""
    if isinstance(art, str):
        art = NACH_NAME[art]
    rgb = np.asarray(bild)[:, :, :3].astype(np.float64)
    if rgb.shape[:2] != (art.hoehe, art.breite):
        raise ValueError("Bild hat nicht die Größe %d × %d" % (art.breite, art.hoehe))
    d, f = [0.3, 0.01, 0.3, 0.03], [1900.0, 1200.0, 1900.0, 1200.0]
    bits = [(art.vis >> k) & 1 for k in range(7)]
    for b in bits + [sum(bits) % 2]:
        d.append(0.03)
        f.append(1100.0 if b else 1300.0)
    d.append(0.03)
    f.append(1200.0)
    dauern, freq = [np.array(d)], [np.array(f)]

    def ton(sek, hz):
        dauern.append(np.array([sek]))
        freq.append(np.array([hz]))

    def zeile(werte, sek):
        dauern.append(np.full(len(werte), sek / len(werte)))
        freq.append(SCHWARZ + np.clip(werte, 0, 255) / 255.0 * (WEISS - SCHWARZ))
    r, g, b = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]
    y = 16 + 0.256788 * r + 0.504129 * g + 0.097906 * b
    v = 128 + 0.439216 * r - 0.367788 * g - 0.071427 * b
    u = 128 - 0.148223 * r - 0.290993 * g + 0.439216 * b

    def halb(a):
        return (a[::2] + a[1::2]) / 2
    k = art.teile[0][2]
    if art.name.startswith("Martin"):
        for z in range(art.hoehe):
            ton(0.004862, SYNC)
            ton(0.000572, SCHWARZ)
            for c in (g, b, r):
                zeile(c[z], k)
                ton(0.000572, SCHWARZ)
    elif art.name.startswith("Scottie"):
        ton(0.009, SYNC)
        for z in range(art.hoehe):
            ton(0.0015, SCHWARZ)
            zeile(g[z], k)
            ton(0.0015, SCHWARZ)
            zeile(b[z], k)
            ton(0.009, SYNC)
            ton(0.0015, SCHWARZ)
            zeile(r[z], k)
    elif art.name == "Robot 36":
        for z in range(art.hoehe):
            q = z - z % 2
            ton(0.009, SYNC)
            ton(0.003, SCHWARZ)
            zeile(y[z], 0.088)
            ton(0.0045, WEISS if z % 2 else SCHWARZ)
            ton(0.0015, 1900.0)
            zeile(halb((u if z % 2 else v)[q:q + 2].mean(axis=0)), 0.044)
    elif art.name == "Robot 72":
        for z in range(art.hoehe):
            ton(0.009, SYNC)
            ton(0.003, SCHWARZ)
            zeile(y[z], 0.138)
            for i, c in enumerate((v, u)):
                ton(0.0045, WEISS if i else SCHWARZ)
                ton(0.0015, 1900.0)
                zeile(halb(c[z]), 0.069)
    else:                                           # PD: zwei Zeilen je Synchronimpuls, Farbe gemeinsam
        for z in range(0, art.hoehe, 2):
            ton(0.02, SYNC)
            ton(0.00208, SCHWARZ)
            zeile(y[z], k)
            zeile(v[z:z + 2].mean(axis=0), k)
            zeile(u[z:z + 2].mean(axis=0), k)
            zeile(y[z + 1], k)
    ton(0.3, 1900.0)
    return Welle(np.concatenate(dauern), np.concatenate(freq), rate)
