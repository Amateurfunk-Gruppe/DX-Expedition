# -*- coding: utf-8 -*-
"""Wasserfall für CW – nach dem Wasserfall aus WSJT-X DX Expedition (widgets/plotter.py, CPlotter):
gleiche Palette, gleiche Bildzeilen-Technik, aber für CW eingerichtet:
- schmaler Bereich (ab Werk 200 … 1400 Hz), kurze FFT, damit Punkte und Striche sichtbar sind
- grüne Linie = Pitch des Decoders, blasser Streifen = Suchbereich der AFC
- Klick auf ein Signal stellt den Pitch ein (Signal pitchGewaehlt).
- Mehrfach-Decoder: an jeder Spur ein Kästchen mit Nummer, Rufzeichen, Tempo und dem zuletzt Gelesenen; unter dem
  Empfangsbalken Rufzeichen und Tempo der Station, auf der der Decoder steht; Hinweis bei zwei Stationen im Filter.
  Klick auf die Kopfzeile eines Kästchens macht die Station zur Zielstation (zielGewaehlt).
- zwei Ausrichtungen: waagerecht (Frequenz senkrecht, Zeit läuft von rechts nach links – Vorgabe) oder senkrecht
  (Frequenz waagerecht, Zeit läuft von oben nach unten)."""
import time

from PyQt5.QtCore import QPoint, QRectF, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QImage, QPainter, QPen, QPolygon
from PyQt5.QtWidgets import QFrame

import cwk_farben as F

try:
    import numpy as np
except ImportError:
    np = None

RATE = 12000


# Farbpaletten des Wasserfalls: (Schlüssel, Name, Stufen). Stufe = (Wert 0…255, (Rot, Grün, Blau)).
# „klassisch“ sind die Farbstufen wie in WSJT-X DX Expedition (plotter.palette).
PALETTEN = [
    ("klassisch", "Blau klassisch", [(0, (0, 0, 40)), (60, (0, 0, 160)), (110, (0, 140, 255)), (160, (0, 255, 160)),
                                     (200, (255, 255, 0)), (255, (255, 60, 0))]),
    ("regenbogen", "Regenbogen", [(0, (4, 6, 12)), (30, (10, 20, 64)), (76, (20, 90, 200)), (128, (30, 200, 190)),
                                  (174, (120, 220, 60)), (210, (250, 220, 40)), (255, (255, 60, 40))]),
    ("geraet", "IC-7300", [(0, (6, 14, 48)), (38, (10, 28, 90)), (90, (40, 110, 210)), (140, (150, 210, 255)),
                           (178, (255, 255, 255)), (216, (255, 220, 60)), (255, (255, 70, 50))]),
    ("gruen", "Grün", [(0, (3, 8, 6)), (38, (6, 40, 22)), (102, (20, 130, 70)), (166, (52, 209, 122)),
                       (216, (200, 245, 120)), (255, (255, 255, 230))]),
    ("eis", "Eis", [(0, (2, 6, 14)), (50, (10, 40, 70)), (110, (30, 120, 180)), (170, (100, 200, 240)),
                    (220, (210, 240, 255)), (255, (255, 255, 255))]),
    ("glut", "Glut", [(0, (5, 3, 2)), (50, (60, 10, 6)), (110, (160, 32, 10)), (170, (240, 100, 20)),
                      (220, (250, 200, 60)), (255, (255, 255, 220))]),
    ("tuerkis", "Türkis", [(0, (2, 8, 10)), (50, (6, 50, 60)), (110, (10, 130, 130)), (170, (40, 210, 180)),
                           (220, (180, 245, 220)), (255, (255, 255, 255))]),
    ("grau", "Graustufen", [(0, (0, 0, 0)), (64, (60, 60, 60)), (128, (140, 140, 140)), (200, (220, 220, 220)),
                            (255, (255, 255, 255))]),
    ("nacht", "Nacht (rot)", [(0, (0, 0, 0)), (64, (40, 0, 0)), (128, (120, 0, 0)), (200, (200, 20, 20)),
                              (255, (255, 90, 70))]),
    ("kontrast", "Kontrast stark", [(0, (0, 0, 0)), (50, (0, 0, 160)), (110, (0, 200, 200)), (170, (255, 255, 0)),
                                    (220, (255, 0, 0)), (255, (255, 255, 255))]),
]
PALETTEN_NAMEN = [k for k, _n, _s in PALETTEN]


def palette(name="klassisch"):
    """256 Farbwerte der Palette mit diesem Schlüssel (unbekannt: „klassisch“)."""
    st = dict((k, s) for k, _n, s in PALETTEN).get(name) or PALETTEN[0][2]
    out = []
    for v in range(256):
        k = 0
        while k < len(st) - 2 and v > st[k + 1][0]:
            k += 1
        (a, ca), (b, cb) = st[k], st[k + 1]
        t = min(1, max(0, (v - a) / (b - a)))
        out.append(QColor(*[int(ca[j] + (cb[j] - ca[j]) * t) for j in range(3)]).rgb())
    return out


# Farben der Rollen auf dem dunklen Wasserfall
ROLLE_WF = {"ziel": "#facc15", "filter": "#6dff7a", "andere": "#ffffff", "ich": "#8db8ff"}


LINIE = QColor(255, 255, 255)            # Pitch-Linie und Ränder des Tonfilters: weiß …
LINIE_RAND = QColor(0, 0, 0, 170)       # … mit dunklem Rand, hebt sich von jeder Farbe des Wasserfalls ab


class Wasserfall(QFrame):
    pitchGewaehlt = pyqtSignal(int)
    geschoben = pyqtSignal(int, int)          # Mausrad: Rasten (+ vor, − zurück), Schritt in Hz ohne gewählte Stelle
    zielGewaehlt = pyqtSignal(str, int)       # Rufzeichen, Frequenz
    SKALA_H = 22

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(84)
        self.setCursor(Qt.CrossCursor)
        self.f_von, self.f_bis = 200.0, 1400.0
        self.afc_von, self.afc_bis = 300.0, 1200.0
        self.pitch = 700.0
        self.mitte = 600.0                 # CW-Pitch des Funkgeräts (kleine Marke in der Skala)
        self.afc_an = True
        self.filter_breite = 0             # Tonfilter am PC: Breite in Hz (0 = aus) – Ränder am Empfangsbalken
        # 2048 Werte (171 ms, 5,9 Hz je Bin), mit Nullen auf 8192 aufgefüllt und auf jede Bildspalte
        # umgerechnet – so gibt es keine breiten Klötzchen mehr; eine Zeile je 25 ms
        self.N, self.NFFT, self.hop = 2048, 8192, 300
        self.scharf = False                     # kurzes Fenster: Punkte und Striche stehen einzeln da (siehe schaerfe_setzen)
        self.spur_an = False                    # waagerecht: unten der Streifen mit dem Signal, das in den Decoder läuft
        self.t_ein = 0                          # Abtastwerte bisher (Zeitmaß für den Streifen)
        self.sp_t = None                        # Zeit (Abtastwert) in der Mitte der neuesten Spalte
        self.sp_db = self.sp_schw = self.sp_ton = None      # je Spalte: Pegel, Schwelle (dB über Rauschen), Ton an?
        self.sp_warte = []                      # Decoder-Werte, deren Spalte es noch nicht gibt
        self.dec_hz = None                      # halbe Breite des Decoder-Filters (steht links am Streifen)
        self.verstaerkung = 0.0                 # dB, verschiebt die Helligkeit
        self.lut = palette()
        self.lut_np = np.array(self.lut, dtype=np.uint32) if np is not None else None
        self.buf = None
        self.win = None
        self.img = None
        self.grund = None
        self.skala_farben = ("#0a1724", "#dce8f7", "#1d5d78")
        self.setMouseTracking(True)
        self._maus = -1
        self.stationen = []                     # [{f, nr, call, wpm, text, offen, rolle, ueberlagert}]
        self.balken_info = None                 # (Text, Rolle) unter dem Empfangsbalken
        self.hinweis = ""                       # z. B. „2 Stationen im Filter (600 / 618 Hz)“
        self.sendet = False                     # beim Senden steht der Wasserfall (eigenes Signal nicht zeigen)
        self.waagerecht = True                  # Zeit läuft von rechts nach links, Frequenz von unten nach oben
        self.auto_bereich = True                # Frequenzbereich folgt dem Filter des Funkgeräts
        self.ring = None                        # waagerecht: Bild als Ring (Zeilen = Frequenz, Spalten = Zeit)
        self.kopf = 0                           # nächste Spalte im Ring
        self._felder = []                       # [(QRectF Kopf, QRectF ganz, f, call)] für Klicks
        self.setToolTip(self._tipp())

    def palette_setzen(self, name):
        """Andere Farben für den Wasserfall. Was schon gezeichnet ist, behält seine Farben und läuft heraus."""
        self.lut = palette(name)
        self.lut_np = np.array(self.lut, dtype=np.uint32) if np is not None else None
        self.update()

    def farben(self, grund, text, linie):
        self.skala_farben = (grund, text, linie)
        self.update()

    def _dpr(self):
        try:
            return max(1.0, float(self.devicePixelRatioF()))
        except Exception:
            return 1.0

    def x_von(self, f):
        return int((f - self.f_von) / (self.f_bis - self.f_von) * max(1, self.width()))

    def f_von_x(self, x):
        return self.f_von + x / float(max(1, self.width())) * (self.f_bis - self.f_von)

    SKALA_W = 46                             # waagerecht: Breite der Frequenzskala links
    SPUR_H = 46                              # waagerecht: Höhe des Streifens „Decoder“ unten
    SPUR_VERZUG = 240                        # so viele Abtastwerte läuft das Signal durch das Decoder-Filter
    SPUR_DB = (-4.0, 30.0)                   # Streifen: Pegel von … bis mindestens … dB über dem Rauschen

    def _bh(self):
        """Höhe des Wasserfall-Bildes (waagerecht: ohne den Streifen „Decoder“)."""
        if self.waagerecht and self.spur_an:
            # niedriger Wasserfall: der Streifen wird schmaler, damit vom Bild genug bleibt
            return max(40, self.height() - (self.SPUR_H if self.height() >= 170 else 34))
        return self.height()

    def schaerfe_setzen(self, scharf):
        """scharf: kurzes Fenster (32 ms, eine Spalte je 12,5 ms) – Punkte und Striche stehen einzeln da, wie man
        sie hört; die Spuren werden dafür breiter und sehr leise Signale blasser. Sonst das lange Fenster
        (171 ms, eine Spalte je 25 ms): schmale Spuren, auch leise Signale, aber die Zeichen verschmieren."""
        scharf = bool(scharf)
        if scharf == self.scharf:
            return
        self.scharf = scharf
        self.N, self.hop = (384, 150) if scharf else (2048, 300)
        self.buf = self.win = None
        self.lang = None
        self.tx_buf = self.tx_fen = None
        self._spur_leeren()
        self.setToolTip(self._tipp())

    def spur_zeigen(self, an):
        an = bool(an)
        if an == self.spur_an:
            return
        self.spur_an = an
        self.setToolTip(self._tipp())
        if self.waagerecht:
            self.ring, self.kopf = None, 0
            self._neu_aufbauen()
        self.update()

    def _spur_leeren(self):
        if np is None or self.ring is None or self.ring is True:
            self.sp_db = None
            return
        w = self.ring.shape[1]
        self.sp_db = np.full(w, np.nan)
        self.sp_schw = np.full(w, np.nan)
        self.sp_ton = np.zeros(w, dtype=bool)
        self.sp_warte = []

    def spur(self, zurueck, werte):
        """Vom Decoder: je 2 ms der Pegel hinter seinem Filter und die Schwelle „Ton an“ (dB über dem Rauschen)
        und ob er Ton an wertet. Das Stück beginnt zurueck Abtastwerte vor dem Ende des Tons, der hier zuletzt
        ankam."""
        if np is None or not self.spur_an or not self.waagerecht or werte is None:
            return
        db, schw, ton = werte
        t = self.t_ein - zurueck + 24.0 * np.arange(len(db)) - self.SPUR_VERZUG
        self.sp_warte.append((t, np.asarray(db, dtype=np.float64), np.asarray(schw, dtype=np.float64),
                              np.asarray(ton, dtype=bool)))
        self._spur_einsortieren()
        self.update()

    def _spur_einsortieren(self):
        if self.sp_db is None or self.sp_t is None or not self.sp_warte:
            return
        w = len(self.sp_db)
        rest = []
        for t, db, schw, ton in self.sp_warte:
            zurueck = np.round((self.sp_t - t) / float(self.hop)).astype(int)
            spaeter = zurueck < 0
            if spaeter.any() and t[-1] - self.sp_t < 2 * RATE:
                rest.append((t[spaeter], db[spaeter], schw[spaeter], ton[spaeter]))
            gut = (zurueck >= 0) & (zurueck < w)
            if not gut.any():
                continue
            idx = (self.kopf - 1 - zurueck[gut]) % w
            alt = np.where(np.isnan(self.sp_db[idx]), -99.0, self.sp_db[idx])
            self.sp_db[idx] = alt                           # Spalten, die jetzt Werte bekommen
            np.maximum.at(self.sp_db, idx, db[gut])         # kurze Punkte bleiben sichtbar: der höchste Wert zählt
            self.sp_schw[idx] = schw[gut]
            np.logical_or.at(self.sp_ton, idx, ton[gut])
        self.sp_warte = rest

    def _spalte_neu(self, t_mitte):
        """waagerecht: gleich wird die Spalte bei self.kopf geschrieben – ihren Platz im Streifen frei machen."""
        self.sp_t = t_mitte
        if self.sp_db is not None and self.kopf < len(self.sp_db):
            self.sp_db[self.kopf] = np.nan
            self.sp_schw[self.kopf] = np.nan
            self.sp_ton[self.kopf] = False

    def y_von(self, f):
        """waagerecht: Bildschirm-y einer Frequenz (oben die hohen)."""
        return int((self.f_bis - f) / (self.f_bis - self.f_von) * max(1, self._bh()))

    def f_von_y(self, y):
        return self.f_bis - y / float(max(1, self._bh())) * (self.f_bis - self.f_von)

    def ausrichtung_setzen(self, waagerecht):
        waagerecht = bool(waagerecht)
        if waagerecht == self.waagerecht:
            return
        self.waagerecht = waagerecht
        self.img, self.ring, self.kopf = None, None, 0
        self.setToolTip(self._tipp())
        self._neu_aufbauen()
        self.update()

    def _tipp(self):
        if self.waagerecht:
            t = ("Wasserfall: die Zeit läuft von rechts nach links, die Frequenz von unten nach oben.\n"
                 "Klick auf ein Signal stellt den Pitch des Decoders ein. Grüne Linie = Pitch,\n"
                 "heller Streifen in der Skala = Suchbereich der AFC, gelbe Punkte und Striche = selbst gesendet.")
            if self.spur_an:
                t += ("\nStreifen unten: das Signal, wie es hinter dem Decoder-Filter in den Decoder läuft –\n"
                      "weiße Linie = Schwelle „Ton an“, grüne Balken = was der Decoder als Zeichen wertet.\n"
                      "Mit den Reglern Decoder, Dec.-Breite und Dec.-Glätte im Fenster FILTER einstellen.")
            return t
        return ("Wasserfall: Klick auf ein Signal stellt den Pitch des Decoders ein.\n"
                "Grüne Linie = Pitch, heller Streifen oben = Suchbereich der AFC.")

    def resizeEvent(self, e):
        self._neu_aufbauen()
        super().resizeEvent(e)

    def _neu_aufbauen(self):
        # Bild in echten Bildschirmpunkten (bei Windows-Skalierung 125/150 % sonst vergrößert und pixelig)
        dpr = self._dpr()
        if self.waagerecht:
            self._ring_aufbauen(dpr)
            return
        w = max(1, int(round(self.width() * dpr)))
        h = max(1, int(round((self.height() - self.SKALA_H) * dpr)))
        img = QImage(w, h, QImage.Format_RGB32)
        img.fill(QColor(0, 0, 40))
        if self.img is not None:
            alt = QImage(self.img)
            alt.setDevicePixelRatio(1.0)
            p = QPainter(img)
            p.drawImage(0, 0, alt.scaled(w, alt.height(), Qt.IgnoreAspectRatio, Qt.SmoothTransformation))
            p.end()
        img.setDevicePixelRatio(dpr)
        self.img = img

    def _ring_aufbauen(self, dpr):
        """waagerecht: Ring neu anlegen; das bisherige Bild wird auf die neue Größe gebracht."""
        if np is None:
            return
        w = max(1, int(round((self.width() - self.SKALA_W) * dpr)))
        h = max(1, int(round(self._bh() * dpr)))
        neu = np.full((h, w), self.lut_np[0], dtype=np.uint32)
        if self.ring is not None and self.ring.size:
            alt = np.ascontiguousarray(np.concatenate((self.ring[:, self.kopf:], self.ring[:, :self.kopf]), axis=1))
            q = QImage(alt.data, alt.shape[1], alt.shape[0], alt.shape[1] * 4, QImage.Format_RGB32)
            q = q.scaled(alt.shape[1], h, Qt.IgnoreAspectRatio, Qt.SmoothTransformation).convertToFormat(QImage.Format_RGB32)
            ptr = q.constBits()
            ptr.setsize(q.sizeInBytes() if hasattr(q, "sizeInBytes") else q.byteCount())
            bild = np.frombuffer(ptr, dtype=np.uint32).reshape(q.height(), q.bytesPerLine() // 4)[:, :q.width()]
            n = min(w, bild.shape[1])
            neu[:, w - n:] = bild[:, bild.shape[1] - n:]       # rechts bündig: das Neueste bleibt rechts
        self.ring, self.kopf, self.img = neu, 0, True
        self._spur_leeren()
        self.dpr_ring = dpr

    def leeren(self):
        if self.waagerecht:
            if self.ring is not None:
                self.ring[:] = self.lut_np[0]
        elif self.img is not None:
            self.img.fill(QColor(0, 0, 40))
        self.update()

    def senden(self, an):
        """Beim Senden kommt über USB das eigene Signal (Mithörton, Tastklicks) – roh gezeigt füllt es den
        Wasserfall mit breiten roten Streifen. Stattdessen laufen die eigenen Punkte und Striche sauber in Gelb auf
        dem CW-Pitch mit, im Takt der Tastung, wie jedes andere Signal. Der Helligkeitsabgleich ruht so lange."""
        an = bool(an)
        if an == self.sendet:
            return
        self.sendet = an
        self.buf = None
        self.tx_buf = None
        self.update()

    def _schieben(self, n):
        """senkrecht: Bild um n Zeilen nach unten schieben (oben wird frei)."""
        w, h = self.img.width(), self.img.height()
        alt = self.img.copy(0, 0, w, h - n)
        alt.setDevicePixelRatio(1.0)
        dpr = self.img.devicePixelRatio()
        self.img.setDevicePixelRatio(1.0)
        p = QPainter(self.img)
        p.drawImage(0, n, alt)
        p.end()
        self.img.setDevicePixelRatio(dpr)

    def _tx_ton(self, x):
        """Beim Senden: je 25 ms, ob auf dem CW-Pitch getastet ist (Leistung auf dieser Frequenz im Vergleich
        zum Stärksten der letzten Sekunden), und daraus eine Spalte bzw. Zeile mit Punkt/Strich in Gelb."""
        self.tx_buf = x if getattr(self, "tx_buf", None) is None else np.concatenate((self.tx_buf, x))
        n = self.hop
        if getattr(self, "tx_fen", None) is None or len(self.tx_fen) != n:
            t = np.arange(n) / float(RATE)
            self.tx_fen = (np.hanning(n) * np.exp(-2j * np.pi * self.mitte * t)).astype(np.complex64)
            self.tx_fen_f = self.mitte
        if self.tx_fen_f != self.mitte:
            self.tx_fen = None
            return self._tx_ton(np.zeros(0, np.float32))
        neu = 0
        while len(self.tx_buf) >= n:
            st, self.tx_buf = self.tx_buf[:n], self.tx_buf[n:]
            p = abs(complex(np.dot(st, self.tx_fen))) ** 2
            self.tx_max = max(p, getattr(self, "tx_max", 0.0) * 0.99)
            getastet = p > 0.05 * self.tx_max and p > 1e-6
            self._tx_marke(getastet)
            neu += 1
        if neu:
            self.update()

    def _tx_marke(self, getastet):
        gelb, dunkel = 0xFFFFD400, 0xFF5A4A00
        if self.waagerecht:
            h, w = self.ring.shape
            spalte = np.full(h, self.lut_np[8], dtype=np.uint32)
            y = int((self.f_bis - self.mitte) / (self.f_bis - self.f_von) * h)
            d = max(1, int(round(3 * getattr(self, "dpr_ring", 1.0)))) if getastet else 0
            spalte[max(0, y - d):min(h, y + d + 1)] = gelb if getastet else dunkel
            self._spalte_neu((self.sp_t or 0) + self.hop)
            self.ring[:, self.kopf] = spalte
            self.kopf = (self.kopf + 1) % w
            return
        w, h = self.img.width(), self.img.height()
        self._schieben(1)
        zeile = np.full(w, self.lut_np[8], dtype=np.uint32)
        x = int((self.mitte - self.f_von) / (self.f_bis - self.f_von) * w)
        d = max(1, int(round(3 * self.img.devicePixelRatio()))) if getastet else 0
        zeile[max(0, x - d):min(w, x + d + 1)] = gelb if getastet else dunkel
        ptr = self.img.scanLine(0)
        ptr.setsize(w * 4)
        np.frombuffer(ptr, dtype=np.uint32)[:] = zeile

    # ---------- Sparbetrieb: seltener neu zeichnen ----------
    bild_abstand = 0.0                       # Sekunden zwischen zwei Bildern (0: jedes Mal zeichnen)

    def update(self, *a):
        """Wie QWidget.update – im Sparbetrieb aber höchstens ein Bild je bild_abstand. Das Zeichnen kostet die meiste
        Rechenzeit; eine ausgelassene Anforderung wird nachgeholt, damit das letzte Bild immer stimmt."""
        ab = self.bild_abstand
        if ab > 0.0 and not a:
            t = time.monotonic()
            if t - getattr(self, "_bild_zuletzt", 0.0) < ab:
                if not getattr(self, "_bild_offen", False):
                    self._bild_offen = True
                    QTimer.singleShot(int(ab * 1000), self._bild_nachholen)
                return
            self._bild_zuletzt = t
        QFrame.update(self, *a)

    def _bild_nachholen(self):
        self._bild_offen = False
        self._bild_zuletzt = time.monotonic()
        QFrame.update(self)

    def samples(self, pcm):
        """Neue Abtastwerte (int16 oder float, 12 kHz) – erzeugt neue Bildzeilen."""
        if np is None:
            return
        if self.img is None:
            self.t_ein += len(pcm)
            return
        x = np.asarray(pcm, dtype=np.float32)
        if x.dtype != np.float32 or (len(x) and np.max(np.abs(x)) > 2.0):
            x = x / 32768.0
        self.t_ein += len(x)
        if self.sendet:
            self._tx_ton(x)                       # eigene Punkte und Striche (gelb)
            return
        self.buf = x if self.buf is None else np.concatenate((self.buf, x))
        if self.win is None:
            self.win = np.hanning(self.N).astype(np.float32)
        neu = 0
        while len(self.buf) >= self.N:
            sp = np.abs(np.fft.rfft(self.buf[:self.N] * self.win, self.NFFT)) ** 2
            self.buf = self.buf[self.hop:]
            if self.waagerecht:
                self._spalte_neu(self.t_ein - len(self.buf) - self.hop + self.N // 2)
                self._spalte(10 * np.log10(sp + 1e-12))
            else:
                self._zeile(10 * np.log10(sp + 1e-12))
            neu += 1
        if neu:
            self._spur_einsortieren()
            self.update()

    def _farben(self, db, f):
        """Spektrum (dB je Bin) → Farbwerte an den Frequenzen f (Helligkeit nach dem Grundpegel)."""
        hz_bin = RATE / float(self.NFFT)
        werte = np.interp(f / hz_bin, np.arange(len(db)), db)
        # Sparbetrieb: den Grundpegel nicht in jeder Spalte neu messen (er ändert sich langsam)
        jede = max(1, int(getattr(self, "grund_jede", 1)))
        self._grund_n = getattr(self, "_grund_n", 0) + 1
        if jede == 1 or self.grund is None or self._grund_n % jede == 0:
            self._grund_messen(db, jede)
        v = np.clip((werte - self.grund) * 7.5 + 20 + self.verstaerkung * 4, 0, 255).astype(int)
        return self.lut_np[v]

    def _grund_messen(self, db, mal=1):
        """Grundpegel im Durchlassbereich des Funkgeräts (schmales CW-Filter: außerhalb ist fast Stille – sonst
        würde das ganze Filter rot). Das Langzeitspektrum zeigt, wo das Filter durchlässt; es folgt einem
        Filterwechsel am Funkgerät in etwa einer Viertelsekunde, und ein Sprung im Grundpegel (andere Bandbreite,
        Regelung) wird sofort übernommen – sonst stünde nach dem Umschalten sekundenlang eine rote Fläche da."""
        hz_bin = RATE / float(self.NFFT)
        p = 10 ** (db / 10.0)
        self.lang = p if getattr(self, "lang", None) is None or len(self.lang) != len(p) else (1.0 - min(1.0, mal * 0.1 * self.hop / 300.0)) * self.lang + min(1.0, mal * 0.1 * self.hop / 300.0) * p
        a, b = int(200 / hz_bin), int(2800 / hz_bin)
        # Durchlass in dieser Zeile selbst: alles bis 25 dB unter den stärksten 5 % (außerhalb des Filters ist es
        # viel leiser) – so stimmt der Grundpegel sofort, auch gleich nach einem Filterwechsel
        zeile = db[a:b]
        maske = zeile >= float(np.percentile(zeile, 95)) - 25.0
        grund = float(np.median(zeile[maske])) if maske.sum() >= 8 else float(np.median(zeile))
        if self.grund is None or abs(grund - self.grund) > 6.0:
            self.grund = grund
        else:
            k = min(1.0, mal * 0.03 * self.hop / 300.0)
            self.grund = (1.0 - k) * self.grund + k * grund
        self._zaehler_bereich = getattr(self, "_zaehler_bereich", 0) + mal
        if self._zaehler_bereich >= 6000 // self.hop:
            self._zaehler_bereich = 0
            if self.auto_bereich:
                self._bereich_pruefen()

    # ---------- Frequenzbereich an das Filter des Funkgeräts anpassen ----------
    MIN_SPANNE = 300.0

    def bereich_automatisch(self, an):
        """an: Bereich folgt dem Filter; aus: fester Bereich 200–1400 Hz."""
        self.auto_bereich = bool(an)
        self._bereich_vorschlag = None
        if not an and (self.f_von, self.f_bis) != (200.0, 1400.0):
            self._bereich_setzen(200.0, 1400.0)

    def _bereich_pruefen(self):
        """Wo lässt das Filter des Funkgeräts durch? Der Wasserfall zeigt genau diesen Bereich (mit etwas Rand),
        so füllt auch ein schmales Filter (250 Hz) die ganze Breite. Gewechselt wird erst, wenn der neue Bereich
        eine Sekunde lang deutlich anders ist."""
        hz_bin = RATE / float(self.NFFT)
        a, b = int(100 / hz_bin), int(3000 / hz_bin)
        k = max(1, int(20 / hz_bin))
        glatt = np.convolve(self.lang[a:b], np.ones(k) / k, mode="same")
        ref = float(np.percentile(glatt, 95))
        drin = np.nonzero(glatt >= ref * 0.1)[0]
        if len(drin) < 3:
            return
        lo, hi = (a + drin[0]) * hz_bin, (a + drin[-1]) * hz_bin
        rand = max(30.0, 0.12 * (hi - lo))
        von, bis = max(50.0, lo - rand), min(3200.0, hi + rand)
        if bis - von < self.MIN_SPANNE:
            m = (von + bis) / 2.0
            von, bis = m - self.MIN_SPANNE / 2.0, m + self.MIN_SPANNE / 2.0
        spanne = self.f_bis - self.f_von
        anders = abs(von - self.f_von) > 0.12 * spanne or abs(bis - self.f_bis) > 0.12 * spanne
        if not anders:
            self._bereich_vorschlag = None
            return
        alt = getattr(self, "_bereich_vorschlag", None)
        if alt and abs(alt[0] - von) < 0.08 * (bis - von) and abs(alt[1] - bis) < 0.08 * (bis - von):
            self._bereich_vorschlag = None
            self._bereich_setzen(round(von / 10.0) * 10.0, round(bis / 10.0) * 10.0)
        else:
            self._bereich_vorschlag = (von, bis)

    def _bereich_setzen(self, von, bis):
        """Neuer Frequenzbereich – das bisherige Bild wird auf den neuen Bereich umgerechnet."""
        alt_von, alt_bis = self.f_von, self.f_bis
        self.f_von, self.f_bis = float(von), float(bis)
        if self.waagerecht and self.ring is not None:
            h = self.ring.shape[0]
            fz = self.f_bis - (np.arange(h) + 0.5) * (self.f_bis - self.f_von) / h
            idx = np.round((alt_bis - fz) / (alt_bis - alt_von) * h - 0.5).astype(int)
            gut = (idx >= 0) & (idx < h)
            neu = np.full_like(self.ring, self.lut_np[0])
            neu[gut] = self.ring[idx[gut]]
            self.ring = neu
        elif not self.waagerecht and isinstance(self.img, QImage):
            w, h = self.img.width(), self.img.height()
            ptr = self.img.bits()
            ptr.setsize(self.img.bytesPerLine() * h)
            bild = np.frombuffer(ptr, dtype=np.uint32).reshape(h, self.img.bytesPerLine() // 4)[:, :w]
            fs = self.f_von + (np.arange(w) + 0.5) * (self.f_bis - self.f_von) / w
            idx = np.round((fs - alt_von) / (alt_bis - alt_von) * w - 0.5).astype(int)
            gut = (idx >= 0) & (idx < w)
            neu = np.full((h, w), self.lut_np[0], dtype=np.uint32)
            neu[:, gut] = bild[:, idx[gut]]
            bild[:, :] = neu
        self.update()

    def _spalte(self, db):
        """waagerecht: neue Spalte rechts (im Ring), die Frequenz von unten nach oben."""
        h, w = self.ring.shape
        f = self.f_bis - (np.arange(h) + 0.5) * (self.f_bis - self.f_von) / h
        self.ring[:, self.kopf] = self._farben(db, f)
        self.kopf = (self.kopf + 1) % w

    def _zeile(self, db):
        w, h = self.img.width(), self.img.height()
        hz_bin = RATE / float(self.NFFT)
        f = self.f_von + (np.arange(w) + 0.5) * (self.f_bis - self.f_von) / w
        werte = np.interp(f / hz_bin, np.arange(len(db)), db)      # je Bildspalte ein eigener Wert
        self._grund_messen(db)
        v = np.clip((werte - self.grund) * 7.5 + 20 + self.verstaerkung * 4, 0, 255).astype(int)
        alt = self.img.copy(0, 0, w, h - 1)
        alt.setDevicePixelRatio(1.0)
        dpr = self.img.devicePixelRatio()
        self.img.setDevicePixelRatio(1.0)
        p = QPainter(self.img)
        p.drawImage(0, 1, alt)
        p.end()
        self.img.setDevicePixelRatio(dpr)
        zeile = self.lut_np[v]
        ptr = self.img.scanLine(0)
        ptr.setsize(w * 4)
        np.frombuffer(ptr, dtype=np.uint32)[:] = zeile

    def paintEvent(self, e):
        if self.waagerecht:
            super().paintEvent(e)
            self._malen_waagerecht()
            return
        super().paintEvent(e)
        p = QPainter(self)
        w = self.width()
        hg, tx, li = (QColor(c) for c in self.skala_farben)
        p.fillRect(0, 0, w, self.SKALA_H, hg)
        # AFC-Suchbereich
        if self.afc_an:
            c = QColor(tx)
            c.setAlpha(40)
            p.fillRect(self.x_von(self.afc_von), 0, self.x_von(self.afc_bis) - self.x_von(self.afc_von), self.SKALA_H, c)
        font = QFont(self.font())
        font.setPointSizeF(7.5)
        p.setFont(font)
        p.setPen(QPen(tx))
        f = int(self.f_von // 100 * 100)
        while f <= self.f_bis:
            x = self.x_von(f)
            if f % 200 == 0:
                p.drawLine(x, self.SKALA_H - 7, x, self.SKALA_H)
                if 18 <= x <= w - 18:
                    p.drawText(x - 18, 1, 36, 12, Qt.AlignCenter, str(f))
            else:
                p.drawLine(x, self.SKALA_H - 4, x, self.SKALA_H)
            f += 100
        p.setPen(QPen(li))
        p.drawLine(0, self.SKALA_H - 1, w, self.SKALA_H - 1)
        if self.mitte and self.f_von <= self.mitte <= self.f_bis:
            xm = self.x_von(self.mitte)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(tx))
            p.drawPolygon(QPolygon([QPoint(xm - 4, self.SKALA_H - 7), QPoint(xm + 4, self.SKALA_H - 7),
                                    QPoint(xm, self.SKALA_H - 2)]))
            p.setBrush(Qt.NoBrush)
        if self.img is not None:
            p.drawImage(0, self.SKALA_H, self.img)
        # Pitch
        x = self.x_von(self.pitch)
        gruen = QColor("#4dff4d")
        # weiß mit dunklem Rand: Grün ging im Rauschen des Wasserfalls (blau bis grün) unter
        p.setPen(QPen(LINIE_RAND, 3))
        p.drawLine(x, self.SKALA_H, x, self.height())
        p.setPen(QPen(LINIE, 1))
        p.drawLine(x, self.SKALA_H, x, self.height())
        p.setPen(QPen(QColor(gruen), 1))
        p.drawLine(x - 6, self.SKALA_H - 1, x + 6, self.SKALA_H - 1)
        if self.filter_breite:
            # Durchlass des Tonfilters: zwei feine Linien links und rechts vom Empfangsbalken
            for rand in (self.pitch - self.filter_breite / 2.0, self.pitch + self.filter_breite / 2.0):
                xr = self.x_von(rand)
                p.setPen(QPen(LINIE_RAND, 3))
                p.drawLine(xr, self.SKALA_H, xr, self.height())
                p.setPen(QPen(LINIE, 1, Qt.DashLine))
                p.drawLine(xr, self.SKALA_H, xr, self.height())
        self._beschriften(p)
        if self._maus >= 0:
            p.setPen(QPen(QColor(255, 255, 255, 140), 1, Qt.DashLine))
            p.drawLine(self._maus, self.SKALA_H, self._maus, self.height())
            p.setPen(QPen(QColor("#ffffff")))
            p.drawText(min(w - 60, self._maus + 4), self.SKALA_H + 2, 56, 14, Qt.AlignLeft,
                       "%d Hz" % self.f_von_x(self._maus))
        p.end()

    def _beschriften(self, p):
        """Kästchen an den Spuren (Mehrfach-Decoder), Rufzeichen/Tempo unter dem Balken, Hinweis."""
        self._felder = []
        if self.sendet or (not self.stationen and not self.balken_info and not self.hinweis):
            return                                # beim Senden keine Kästchen (der Empfang ruht)
        p.setRenderHint(QPainter.Antialiasing)
        fk = QFont(self.font())
        fk.setPointSizeF(8.0)
        fk.setBold(True)
        ft = QFont("Consolas")
        ft.setStyleHint(QFont.Monospace)
        ft.setPointSizeF(8.0)
        fi = QFont(ft)
        fi.setItalic(True)
        p.setFont(fk)
        mk = p.fontMetrics()
        p.setFont(ft)
        mt = p.fontMetrics()
        hoch = self.height() - self.SKALA_H
        mit_text = hoch >= 120                   # niedriger Wasserfall: nur Nummern und Rufzeichen
        zeile_h = 34 if mit_text else 18
        belegt = []
        for st in sorted(self.stationen, key=lambda s: s["f"]):
            if not self.f_von <= st["f"] <= self.f_bis:
                continue
            x = self.x_von(st["f"])
            if st.get("rolle") in ("ziel", "filter"):
                farbe = QColor(ROLLE_WF[st["rolle"]])
            else:                                 # jede weitere Station in der Farbe ihrer Nummer
                nr = st.get("sp_farbe") or st.get("nr")
                farbe = QColor(F.station(nr, "dunkel") if nr else ROLLE_WF["andere"])
            kopf = "%s  %s%s" % (st.get("nr") or "", st.get("call") or "%d Hz" % round(st["f"]),
                                 ("  %d WPM" % round(st["wpm"])) if st.get("wpm") and not st.get("ueberlagert") else "")
            text = "überlagert" if st.get("ueberlagert") else (st.get("text") or "").strip()
            offen = "" if st.get("ueberlagert") else (st.get("offen") or "").strip()
            w = mk.horizontalAdvance(kopf) + 10
            if mit_text:
                w = max(w, min(230, mt.horizontalAdvance(text + (" " + offen if offen else "")) + 10))
            w = min(w, 240)
            # vom Text nur das Ende, das ins Kästchen passt (das offene Wort steht immer dahinter)
            platz = w - 10 - (mt.horizontalAdvance(" " + offen) if offen else 0)
            while text and mt.horizontalAdvance(text) > platz:
                text = text[1:]
            x1 = min(max(2, x - 8), self.width() - w - 2)
            reihe = 0
            while any(r == reihe and not (x1 + w + 3 < a or x1 > b + 3) for a, b, r in belegt):
                reihe += 1
            if self.SKALA_H + 4 + (reihe + 1) * (zeile_h + 3) > self.height() - 50:
                continue                          # kein Platz mehr
            belegt.append((x1, x1 + w, reihe))
            y = self.SKALA_H + 4 + reihe * (zeile_h + 3)
            ganz = QRectF(x1, y, w, zeile_h)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, 180))
            p.drawRoundedRect(ganz, 4, 4)
            p.setPen(QPen(farbe, 1.4))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(ganz, 4, 4)
            p.drawLine(x, int(y + zeile_h), x, int(y + zeile_h + 6))
            p.setFont(fk)
            p.drawText(int(x1 + 5), int(y + 13), kopf)
            if mit_text:
                p.setFont(fi if st.get("ueberlagert") else ft)
                p.drawText(int(x1 + 5), int(y + 28), text)
                if offen:
                    p.setFont(fi)
                    p.drawText(int(x1 + 5 + mt.horizontalAdvance(text + " " if text else "")), int(y + 28), offen)
            self._felder.append((QRectF(x1, y, w, 16), ganz, st["f"], st.get("call") or ""))
        xb = self.x_von(self.pitch)
        if self.balken_info:
            s, rolle = self.balken_info
            w = mk.horizontalAdvance(s) + 12
            r = QRectF(min(max(2, xb - w / 2), self.width() - w - 2), self.height() - 22, w, 18)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, 190))
            p.drawRoundedRect(r, 4, 4)
            p.setFont(fk)
            p.setPen(QPen(QColor(ROLLE_WF.get(rolle, "#6dff7a"))))
            p.drawText(r, Qt.AlignCenter, s)
        if self.hinweis:
            w = mk.horizontalAdvance(self.hinweis) + 14
            r = QRectF(min(max(2, xb - w / 2), self.width() - w - 2), self.height() - 44, w, 18)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#ffb927"))
            p.drawRoundedRect(r, 4, 4)
            p.setFont(fk)
            p.setPen(QPen(QColor("#1a1000")))
            p.drawText(r, Qt.AlignCenter, self.hinweis)

    # ---------- waagerecht ----------
    def _malen_waagerecht(self):
        p = QPainter(self)
        w, h = self.width(), self._bh()
        sw = self.SKALA_W
        hg, tx, li = (QColor(c) for c in self.skala_farben)
        if self.spur_an:
            self._spur_malen(p, h)
            p.setClipRect(0, 0, w, h)
        # Bild: älteste Spalte links, neueste rechts
        if self.ring is not None and self.ring.size:
            rh, rw = self.ring.shape
            q = QImage(self.ring.data, rw, rh, rw * 4, QImage.Format_RGB32)
            dpr = getattr(self, "dpr_ring", 1.0)
            k = self.kopf
            if k < rw:
                p.drawImage(QRectF(sw, 0, (rw - k) / dpr, h), q, QRectF(k, 0, rw - k, rh))
            if k > 0:
                p.drawImage(QRectF(sw + (rw - k) / dpr, 0, k / dpr, h), q, QRectF(0, 0, k, rh))
        # Skala links
        p.fillRect(0, 0, sw, h, hg)
        if self.afc_an:
            c = QColor(tx)
            c.setAlpha(40)
            p.fillRect(QRectF(0, self.y_von(self.afc_bis), sw, self.y_von(self.afc_von) - self.y_von(self.afc_bis)), c)
        font = QFont(self.font())
        font.setPointSizeF(7.5)
        p.setFont(font)
        p.setPen(QPen(tx))
        fr = int(self.f_von // 100 * 100)
        # Beschriftung so weit auseinander, dass sich die Zahlen nicht überdecken
        schritt = next((st for st in (200, 400, 1000) if st * h / max(1.0, self.f_bis - self.f_von) >= 13), 2000)
        while fr <= self.f_bis:
            y = self.y_von(fr)
            if fr % schritt == 0:
                p.drawLine(sw - 7, y, sw, y)
                if 7 <= y <= h - 7:
                    p.drawText(QRectF(0, y - 7, sw - 9, 14), Qt.AlignRight | Qt.AlignVCenter, str(fr))
            else:
                p.drawLine(sw - 4, y, sw, y)
            fr += 100
        p.setPen(QPen(li))
        p.drawLine(sw - 1, 0, sw - 1, h)
        if self.mitte and self.f_von <= self.mitte <= self.f_bis:
            ym = self.y_von(self.mitte)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(tx))
            p.drawPolygon(QPolygon([QPoint(sw - 7, ym - 4), QPoint(sw - 7, ym + 4), QPoint(sw - 2, ym)]))
            p.setBrush(Qt.NoBrush)
        # Pitch
        y = self.y_von(self.pitch)
        gruen = QColor("#4dff4d")
        p.setPen(QPen(LINIE_RAND, 3))
        p.drawLine(sw, y, w, y)
        p.setPen(QPen(LINIE, 1))
        p.drawLine(sw, y, w, y)
        p.setPen(QPen(QColor(gruen), 1))
        p.drawLine(sw - 6, y, sw, y)
        if self.filter_breite:
            # Durchlass des Tonfilters: zwei feine Linien über und unter dem Empfangsbalken
            for rand in (self.pitch - self.filter_breite / 2.0, self.pitch + self.filter_breite / 2.0):
                yr = self.y_von(rand)
                if 0 <= yr <= h:
                    p.setPen(QPen(LINIE_RAND, 3))
                    p.drawLine(sw, yr, w, yr)
                    p.setPen(QPen(LINIE, 1, Qt.DashLine))
                    p.drawLine(sw, yr, w, yr)
        self._beschriften_waagerecht(p)
        if 0 <= self._maus < h:
            p.setPen(QPen(QColor(255, 255, 255, 140), 1, Qt.DashLine))
            p.drawLine(sw, self._maus, w, self._maus)
            p.setPen(QPen(QColor("#ffffff")))
            p.drawText(sw + 4, max(0, min(h - 14, self._maus - 15)), 60, 14, Qt.AlignLeft,
                       "%d Hz" % self.f_von_y(self._maus))
        p.end()

    def spur_bild(self, hoch):
        """Streifen „Decoder“ als Farbfeld (hoch × Spalten, älteste Spalte links): der Pegel hinter dem
        Decoder-Filter als Säule in den Farben des Wasserfalls, die Schwelle „Ton an“ als weiße Linie, darunter
        grüne Balken, wo der Decoder Ton an wertet."""
        w = len(self.sp_db)
        k = self.kopf
        db = np.concatenate((self.sp_db[k:], self.sp_db[:k]))
        schw = np.concatenate((self.sp_schw[k:], self.sp_schw[:k]))
        ton = np.concatenate((self.sp_ton[k:], self.sp_ton[:k]))
        balken = max(4, hoch // 6)
        hk = hoch - balken - 2
        von, bis = self.SPUR_DB
        da = ~np.isnan(db)
        if da.any():
            # starke Station: die Skala wächst mit, damit die Zeichen nicht oben anstoßen
            bis = max(bis, float(np.max(db[da])) + 3.0)
            if not np.all(np.isnan(schw)):
                bis = max(bis, float(np.nanmax(schw)) + 3.0)
        px = np.where(da, np.clip((db - von) / (bis - von), 0.0, 1.0) * hk, 0.0)
        farbe = self.lut_np[np.clip((np.where(da, db, von) - von) / (bis - von) * 235.0 + 20, 0, 255).astype(int)]
        zeilen = (hk - 1 - np.arange(hk))[:, None]
        bild = np.full((hoch, w), 0xFF000014, dtype=np.uint32)
        oben = bild[:hk]
        np.copyto(oben, np.broadcast_to(farbe, (hk, w)), where=zeilen < px[None, :])
        sy = np.where(np.isnan(schw), -1, hk - 1 - np.round(np.clip((schw - von) / (bis - von), 0.0, 1.0) * (hk - 1))).astype(int)
        gut = np.nonzero(sy >= 0)[0]
        oben[sy[gut], gut] = 0xFFFFFFFF
        bild[hk:hk + 2] = 0xFF000000
        bild[hk + 2:] = np.where(ton, 0xFF4DFF4D, 0xFF10202C)[None, :]
        return bild

    def _spur_malen(self, p, y0):
        w, sh, sw = self.width(), self.height() - y0, self.SKALA_W
        hg, tx, li = (QColor(c) for c in self.skala_farben)
        p.fillRect(QRectF(sw, y0, w - sw, sh), QColor(0, 0, 20))
        if self.sp_db is not None and len(self.sp_db):
            dpr = getattr(self, "dpr_ring", 1.0)
            bild = np.ascontiguousarray(self.spur_bild(max(8, int(round(sh * dpr)))))
            q = QImage(bild.data, bild.shape[1], bild.shape[0], bild.shape[1] * 4, QImage.Format_RGB32)
            p.drawImage(QRectF(sw, y0, bild.shape[1] / dpr, sh), q, QRectF(0, 0, bild.shape[1], bild.shape[0]))
        p.fillRect(QRectF(0, y0, sw, sh), hg)
        p.setPen(QPen(li))
        p.drawLine(0, y0, w, y0)
        p.drawLine(sw - 1, y0, sw - 1, y0 + sh)
        font = QFont(self.font())
        font.setPointSizeF(7.5)
        p.setFont(font)
        p.setPen(QPen(tx))
        hz = getattr(self, "dec_hz", None)
        if hz:
            p.drawText(QRectF(0, y0 + 4, sw - 4, sh / 2.0 - 4), Qt.AlignRight | Qt.AlignVCenter, "Decoder")
            p.drawText(QRectF(0, y0 + sh / 2.0, sw - 4, sh / 2.0 - 4), Qt.AlignRight | Qt.AlignVCenter, "\u00b1%d Hz" % round(hz))
        else:
            p.drawText(QRectF(0, y0, sw - 4, sh), Qt.AlignRight | Qt.AlignVCenter, "Decoder")

    def _beschriften_waagerecht(self, p):
        """Kästchen an den Spuren: links im Bild (ältere Zeit), auf der Höhe der Spur – rechts bleibt das
        Neueste frei. Rufzeichen/Tempo der Station auf dem Balken und Hinweis rechts an der grünen Linie."""
        self._felder = []
        if self.sendet or (not self.stationen and not self.balken_info and not self.hinweis):
            return
        p.setRenderHint(QPainter.Antialiasing)
        fk = QFont(self.font())
        fk.setPointSizeF(8.0)
        fk.setBold(True)
        ft = QFont("Consolas")
        ft.setStyleHint(QFont.Monospace)
        ft.setPointSizeF(8.0)
        fi = QFont(ft)
        fi.setItalic(True)
        p.setFont(fk)
        mk = p.fontMetrics()
        p.setFont(ft)
        mt = p.fontMetrics()
        sw, W, H = self.SKALA_W, self.width(), self._bh()
        mit_text = W - sw >= 520
        zeile_h = 34 if mit_text else 18
        breit_max = 240
        belegt = []                               # (Spur, y1, y2)
        for st in sorted(self.stationen, key=lambda s: -s["f"]):
            if not self.f_von <= st["f"] <= self.f_bis:
                continue
            yf = self.y_von(st["f"])
            if st.get("rolle") in ("ziel", "filter"):
                farbe = QColor(ROLLE_WF[st["rolle"]])
            else:
                nr = st.get("sp_farbe") or st.get("nr")
                farbe = QColor(F.station(nr, "dunkel") if nr else ROLLE_WF["andere"])
            kopf = "%s  %s%s" % (st.get("nr") or "", st.get("call") or "%d Hz" % round(st["f"]),
                                 ("  %d WPM" % round(st["wpm"])) if st.get("wpm") and not st.get("ueberlagert") else "")
            text = "überlagert" if st.get("ueberlagert") else (st.get("text") or "").strip()
            offen = "" if st.get("ueberlagert") else (st.get("offen") or "").strip()
            bw = mk.horizontalAdvance(kopf) + 10
            if mit_text:
                bw = max(bw, min(breit_max - 10, mt.horizontalAdvance(text + (" " + offen if offen else "")) + 10))
            bw = min(bw, breit_max)
            platz = bw - 10 - (mt.horizontalAdvance(" " + offen) if offen else 0)
            while text and mt.horizontalAdvance(text) > platz:
                text = text[1:]
            y1 = min(max(2, yf - zeile_h // 2), H - zeile_h - 2)
            spur = 0
            while any(s_ == spur and not (y1 + zeile_h + 3 < a or y1 > b + 3) for s_, a, b in belegt):
                spur += 1
            x1 = sw + 6 + spur * (breit_max + 6)
            if x1 + bw > W - 160:
                continue                          # kein Platz mehr (rechts bleibt das Neueste frei)
            belegt.append((spur, y1, y1 + zeile_h))
            ganz = QRectF(x1, y1, bw, zeile_h)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, 180))
            p.drawRoundedRect(ganz, 4, 4)
            p.setPen(QPen(farbe, 1.4))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(ganz, 4, 4)
            p.drawLine(int(x1 + bw), yf, int(x1 + bw + 8), yf)
            p.setFont(fk)
            p.drawText(int(x1 + 5), int(y1 + 13), kopf)
            if mit_text:
                p.setFont(fi if st.get("ueberlagert") else ft)
                p.drawText(int(x1 + 5), int(y1 + 28), text)
                if offen:
                    p.setFont(fi)
                    p.drawText(int(x1 + 5 + mt.horizontalAdvance(text + " " if text else "")), int(y1 + 28), offen)
            self._felder.append((QRectF(x1, y1, bw, 16), ganz, st["f"], st.get("call") or ""))
        yb = self.y_von(self.pitch)
        unten = yb + 4 if yb + 26 < H else yb - 22
        if self.balken_info:
            s, rolle = self.balken_info
            bw = mk.horizontalAdvance(s) + 12
            r = QRectF(W - bw - 8, unten, bw, 18)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, 190))
            p.drawRoundedRect(r, 4, 4)
            p.setFont(fk)
            p.setPen(QPen(QColor(ROLLE_WF.get(rolle, "#6dff7a"))))
            p.drawText(r, Qt.AlignCenter, s)
        if self.hinweis:
            bw = mk.horizontalAdvance(self.hinweis) + 14
            r = QRectF(W - bw - 8, yb - 24 if unten > yb else yb - 46, bw, 18)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#ffb927"))
            p.drawRoundedRect(r, 4, 4)
            p.setFont(fk)
            p.setPen(QPen(QColor("#1a1000")))
            p.drawText(r, Qt.AlignCenter, self.hinweis)

    def beschriftung(self, stationen, balken_info=None, hinweis=""):
        self.stationen = stationen or []
        self.balken_info = balken_info
        self.hinweis = hinweis or ""
        self.update()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            pos = e.pos()
            for kopf, ganz, f, call in reversed(self._felder):
                if ganz.contains(pos.x(), pos.y()):
                    if call and kopf.contains(pos.x(), pos.y()):
                        self.zielGewaehlt.emit(call, int(round(f)))
                    else:
                        self.pitchGewaehlt.emit(int(round(f)))
                    return
            if self.waagerecht:
                if e.pos().y() >= self._bh():
                    return                              # Streifen „Decoder“: dort gibt es nichts zu wählen
                self.pitchGewaehlt.emit(int(round(self.f_von_y(e.pos().y()))))
            else:
                self.pitchGewaehlt.emit(int(round(self.f_von_x(e.pos().x()))))

    def wheelEvent(self, e):
        """Mausrad: die Frequenz des Funkgeräts ändern (Rad vor: höher) – je Raste um die Stelle, die in der
        Frequenzanzeige mit dem Dreieck gewählt ist; ist keine gewählt, um 100 Hz."""
        d = e.angleDelta().y()
        if d:
            self.geschoben.emit(int(round(d / 120.0)) or (1 if d > 0 else -1), 100)
        e.accept()

    def mouseMoveEvent(self, e):
        self._maus = e.pos().y() if self.waagerecht else e.pos().x()
        self.update()

    def leaveEvent(self, e):
        self._maus = -1
        self.update()
