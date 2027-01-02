# -*- coding: utf-8 -*-
"""Band-Spektrum mit Wasserfall: zeigt die Scope-Daten des Funkgeräts (wie auf dessen Bildschirm), groß am PC.
Ein Klick auf ein Signal stellt das Funkgerät darauf ab. Die Breite des Ausschnitts (SPAN) lässt sich hier wählen
und wird am Funkgerät eingestellt; das Tempo des Wasserfalls ist eine Sache der Anzeige am PC."""
import time

from PyQt5.QtCore import Qt, pyqtSignal, QRectF, QPointF, QTimer
from PyQt5.QtGui import QColor, QFont, QImage, QLinearGradient, QPainter, QPalette, QPen, QPixmap, QPolygonF, QBrush
from PyQt5.QtWidgets import QFrame, QComboBox, QStyledItemDelegate

try:
    import numpy as np
except ImportError:
    np = None

import cwk_wasserfall

PUNKTE = 475                   # so viele Pegelwerte hat eine Zeile des IC-7300
ZEILEN_WF = 260                # Tiefe des Wasserfalls
ZEILEN = ZEILEN_WF + 160       # gespeicherte Zeilen: Wasserfall und davor das räumliche Spektrum
FANG_DB = 10.0                 # so weit muss ein Signal über dem Grund liegen, damit der Klick darauf einrastet
FANG_PX = 7                    # … und so nah am Klick (Bildpunkte)
SPANNEN = (2500, 5000, 10000, 25000, 50000, 100000, 250000, 500000)       # ± Hz: die Stufen des Funkgeräts
# Tempo des Wasserfalls: Zeilen je Sekunde, gleichmäßig nach der Uhr. „geraet“: eine Zeile je Abtastung des Funkgeräts.
TEMPI = (("geraet", "wie das Gerät", 0.0), ("langsam", "langsam", 3.0), ("mittel", "mittel", 8.0), ("schnell", "schnell", 20.0))
ZEILEN_MAX = 8                 # so viele Zeilen auf einmal höchstens (nach einer Pause läuft das Bild nicht davon)
WAHL_STIL = ("QComboBox { background: #0a1724; color: #dce8f7; border: 1px solid #1d5d78; border-radius: 3px; "
             "padding: 0 6px; font-size: 8pt; } QComboBox:disabled { color: #5f7486; } "
             "QComboBox::drop-down { border: none; width: 16px; } "
             "QComboBox::down-arrow { image: none; width: 0; height: 0; border-left: 4px solid #0a1724; "
             "border-right: 4px solid #0a1724; border-top: 5px solid #8fb0c8; margin-right: 6px; } "
             "QComboBox QAbstractItemView { background: #0a1724; color: #dce8f7; border: 1px solid #1d5d78; outline: 0; "
             "selection-background-color: #1d5d78; selection-color: #ffffff; } "
             "QComboBox QAbstractItemView::item { min-height: 20px; padding: 0 6px; color: #dce8f7; background: #0a1724; } "
             "QComboBox QAbstractItemView::item:hover, QComboBox QAbstractItemView::item:selected "
             "{ background: #1d5d78; color: #ffffff; }")


def spanne_text(hz):
    return "± %s kHz" % ("%g" % (hz / 1000.0)).replace(".", ",")


def schritt_fuer(spanne_hz):
    """Abstand der Skalenstriche (Hz) für diese Spanne: 5 bis 10 Striche."""
    for s in (500, 1000, 2000, 5000, 10000, 20000, 50000, 100000, 200000):
        if spanne_hz / s <= 10:
            return s
    return 500000


def khz_text(hz, stellen=1):
    t = ("%.*f" % (stellen, hz / 1000.0)).replace(".", ",")
    kopf, _, rest = t.partition(",")
    if len(kopf) > 3:
        kopf = kopf[:-3] + "." + kopf[-3:]
    return kopf + ("," + rest if rest else "")


class Panorama(QFrame):
    frequenzGewaehlt = pyqtSignal(int)          # Hz: dorthin soll das Funkgerät
    geschoben = pyqtSignal(int, int)            # Mausrad: Rasten (+ vor, − zurück) und Schritt in Hz, wenn keine Stelle gewählt ist
    spanneGewaehlt = pyqtSignal(int)            # ± Hz: so breit soll das Funkgerät zeigen; 0 = seine festen Kanten
    tempoGewaehlt = pyqtSignal(str)             # Tempo des Wasserfalls (Schlüssel aus TEMPI) – zum Merken
    SKALA_H = 22

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(84)
        self.setCursor(Qt.CrossCursor)
        self.setMouseTracking(True)
        self.von = self.bis = None               # Kanten des Ausschnitts (Hz)
        self.mittel = None                       # geglättete Zeile für die Kurve
        self.grund = None                        # Rauschgrund (Median, geglättet)
        self.hist = None                         # Wasserfall: Zeilen × PUNKTE, Farbstufe 0..255, neueste oben
        self._netz_bild = None                   # fertig gezeichnetes räumliches Spektrum (wird nur bei neuen Zeilen erneuert)
        self._netz_schl = None
        self._netz_t = 0.0
        self.hz = None                           # wo das Funkgerät steht
        self.sendet = False
        self.aktiv = False
        self.text = ""                           # Hinweis statt Bild (z. B. warum keine Daten kommen)
        self.t_zeile = 0.0
        self.zeilen = 0                          # Abtastungen vom Funkgerät
        self.reihen = 0                          # Zeilen im Wasserfall
        self.abschnitte = []                     # [(von Hz, bis Hz, Farbe, Name)] – CW-Bereich, FT8-Fenster
        self.spots = []                          # [(Hz, Rufzeichen)] aus dem Reverse Beacon Network
        self._maus = -1
        self.drei_d = False                      # Spektrum räumlich statt als Kurve (siehe ansicht_setzen)
        self.lut = cwk_wasserfall.palette()
        self.lut_np = np.array(self.lut, dtype=np.uint32) if np is not None else None
        self.setToolTip("Band-Spektrum vom Funkgerät. Klick auf ein Signal: das Funkgerät geht dorthin.\n"
                        "Unten rechts: Breite des Ausschnitts (SPAN) und Tempo des Wasserfalls.")
        self.art = None                          # Betrieb des Scopes am Funkgerät: 0 Mitte ± Spanne, 1 feste Kanten
        self.tempo = "geraet"
        self._sammel = None                      # stärkster Pegel seit der letzten Wasserfall-Zeile
        self._rate = 0.0                         # gemessene Abtastungen je Sekunde (für die Zeitachse)
        self._t_reihe = 0.0
        self._wahl_bis = 0.0                     # kurz nach einer Wahl: Anzeige nicht von alten Zeilen zurückstellen
        self.w_spanne = QComboBox(self)
        for hz in SPANNEN:
            self.w_spanne.addItem("SPAN " + spanne_text(hz), hz)
        self.w_spanne.addItem("SPAN fest (FIX)", 0)
        self.w_spanne.setToolTip("Breite des Ausschnitts. Wird am Funkgerät eingestellt – dessen Bildschirm zeigt\n"
                                 "dann dasselbe. „± 25 kHz“: 25 kHz nach jeder Seite um die eingestellte Frequenz,\n"
                                 "das Bild wandert beim Abstimmen mit. „fest (FIX)“: die festen Bandkanten, die am\n"
                                 "Funkgerät hinterlegt sind.")
        self.w_tempo = QComboBox(self)
        for schl, name, _ in TEMPI:
            self.w_tempo.addItem("TEMPO " + name, schl)
        self.w_tempo.setToolTip("Wie schnell der Wasserfall läuft (nur die Anzeige am PC).\n"
                                "langsam: 3 Zeilen je Sekunde – lange Rückschau; mittel: 8; schnell: 20.\n"
                                "„wie das Gerät“: eine Zeile für jede Abtastung, die das Funkgerät schickt.")
        for wahl in (self.w_spanne, self.w_tempo):
            # Die Liste zeichnet sonst das Betriebssystem: unter Windows heller Balken unter der Maus, darauf die
            # helle Schrift – nicht zu lesen. Mit eigenem Zeichner gelten die Farben von hier.
            wahl.setItemDelegate(QStyledItemDelegate(wahl))
            pal = wahl.view().palette()
            for gruppe in (QPalette.Active, QPalette.Inactive):
                pal.setColor(gruppe, QPalette.Base, QColor("#0a1724"))
                pal.setColor(gruppe, QPalette.Text, QColor("#dce8f7"))
                pal.setColor(gruppe, QPalette.Highlight, QColor("#1d5d78"))
                pal.setColor(gruppe, QPalette.HighlightedText, QColor("#ffffff"))
            wahl.view().setPalette(pal)
            wahl.setStyleSheet(WAHL_STIL)
            wahl.setFocusPolicy(Qt.NoFocus)
            wahl.setCursor(Qt.ArrowCursor)
            wahl.setFixedHeight(20)
            wahl.setEnabled(False)
        self.w_spanne.setCurrentIndex(-1)
        self.w_spanne.setFixedWidth(132)
        self.w_tempo.setFixedWidth(164)
        self.w_spanne.activated.connect(self._spanne_gewaehlt)
        self.w_tempo.activated.connect(self._tempo_gewaehlt)
        self._wache = QTimer(self)               # „keine Daten mehr“ auch ohne neue Zeile bemerken
        self._wache.setInterval(1000)
        self._wache.timeout.connect(self.update)

    # ----- Wahl: Breite und Tempo -----
    def ansicht_setzen(self, drei_d):
        """Ansicht des Spektrums über dem Wasserfall: False = Kurve (normal), True = räumlich (die letzten Zeilen
        hintereinander, die neueste vorn – die Signale laufen nach vorn in den Wasserfall)."""
        self.drei_d = bool(drei_d)
        self.update()

    TIEFE_3D = 40                  # so viele Zeilen stehen in der räumlichen Ansicht hintereinander

    def _bild_3d(self, hoch):
        """Räumliches Spektrum als Bild (PUNKTE breit, hoch hoch): von hinten (alt) nach vorn (neu) gezeichnet,
        nach hinten schmaler, flacher und dunkler; die Farbe kommt aus der Palette des Wasserfalls.
        Damit aus dem Rauschen keine verstreuten Flecken werden, wird über einige Zeilen und Nachbarpunkte
        gemittelt, und die Höhe zählt ab dem Rauschpegel dieses Bildes (nicht ab einer festen Stufe): was nur kurz
        aufflackert, bleibt flach – was stehen bleibt, wird ein Rücken."""
        n = min(self.TIEFE_3D, len(self.hist))
        lut = self.lut_np
        bild = np.empty((hoch, PUNKTE), dtype=np.uint32)
        bild[:] = lut[0]
        roh = self.hist[:n + 4].astype(np.float32)
        # über 5 Zeilen (Zeit) und 3 Punkte (Frequenz) mitteln
        zeit = np.cumsum(np.vstack([np.zeros((1, PUNKTE), np.float32), roh]), axis=0)
        glatt = np.empty((n, PUNKTE), np.float32)
        for z in range(n):
            bis = min(len(roh), z + 5)
            glatt[z] = (zeit[bis] - zeit[z]) / float(bis - z)
        glatt[:, 1:-1] = (glatt[:, :-2] + glatt[:, 1:-1] + glatt[:, 2:]) / 3.0
        grund = float(np.median(glatt))
        streu = float(np.median(np.abs(glatt - grund))) * 1.4826 + 1.0
        ab = grund + 3.6 * streu                                 # darunter: Rauschen, keine Höhe
        spanne = max(30.0, float(np.percentile(glatt, 99.0)) - ab)   # ein starkes Signal füllt die Höhe; einzelne noch stärkere stoßen oben an
        ys = np.arange(hoch)[:, None]
        xo = np.arange(PUNKTE)
        hmax = hoch * 0.58
        for z in range(n - 1, -1, -1):
            t = 1.0 - z / float(max(1, n - 1))                   # 1 = vorn (neu), 0 = hinten (alt)
            fuss = int(hoch * 0.40 + t * (hoch * 0.60 - 2))
            breit = 0.80 + 0.20 * t
            quelle = np.rint((xo - PUNKTE / 2.0) / breit + PUNKTE / 2.0).astype(int)
            da = (quelle >= 0) & (quelle < PUNKTE)
            wert = np.where(da, glatt[z][np.clip(quelle, 0, PUNKTE - 1)], 0.0)
            hoehe = np.clip((wert - ab) / spanne, 0.0, 1.0)
            h = (hoehe * hmax * (0.6 + 0.4 * t)).astype(int)
            farbe = lut[np.clip(40 + hoehe * 215.0, 0, 255).astype(int)]
            hell = 0.35 + 0.65 * t
            rot = (((farbe >> 16) & 255) * hell).astype(np.uint32)
            gruen = (((farbe >> 8) & 255) * hell).astype(np.uint32)
            blau = ((farbe & 255) * hell).astype(np.uint32)
            farbe = np.uint32(0xff000000) | (rot << 16) | (gruen << 8) | blau
            maske = (ys <= fuss) & (ys >= fuss - h[None, :]) & da[None, :] & (h[None, :] > 0)
            bild = np.where(maske, farbe[None, :], bild)
        return bild

    TIEFE_NETZ = 160               # Zeitzeilen, die im räumlichen Spektrum hintereinander stehen
    HOEHE_DB = 40.0                # so viele dB über dem Rauschen füllen vorn die ganze Höhe
    # Farbe nach der Höhe über der Fläche (0 … 1): Grün am Fuß, dann Gelb, Orange, Rot an den Kämmen
    VERLAUF_3D = ((0.00, (40, 205, 95)), (0.10, (90, 220, 60)), (0.28, (225, 232, 55)),
                  (0.48, (250, 165, 45)), (0.70, (240, 70, 35)), (1.00, (220, 25, 30)))

    def _zeilen_3d(self):
        """So viele der neuesten Zeilen stehen im räumlichen Spektrum (neu hinten, alt vorn); der Wasserfall darunter
        beginnt mit der nächstälteren – die Zeilen wandern von hinten nach vorn und kippen in den Wasserfall."""
        if not (self.drei_d and np is not None and self.hist is not None):
            return 0
        return max(0, min(self.TIEFE_NETZ, len(self.hist) - 60))

    def _verlauf_3d(self):
        """Farbtabelle (256 Stufen, Höhe 0 … 1,2) als float-Array 256 × 3."""
        if getattr(self, "_verlauf_np", None) is None:
            st = np.linspace(0.0, 1.2, 256)
            pos = np.array([v[0] for v in self.VERLAUF_3D])
            rgb = np.array([v[1] for v in self.VERLAUF_3D], np.float32)
            self._verlauf_np = np.stack([np.interp(st, pos, rgb[:, k]) for k in range(3)], axis=1).astype(np.float32)
        return self._verlauf_np

    def _netz_3d(self, p, w, h):
        """Räumliches Spektrum als Höhenfeld, flach von vorn gesehen und echt perspektivisch gezeichnet: jede Zeitzeile
        ist ein Streifen der Fläche; nach hinten (neu) rücken die Zeilen zum Horizont zusammen, werden schmaler und
        niedriger. Die Fläche ist plan und weißblau gerippt, Signale stehen als schmale Grate darauf: Flanken
        weißlich beleuchtet, Farbe nach der Höhe (Grün am Fuß, Gelb, Orange, Rot am Kamm). Vorn schließt ein
        tiefblaues Band an, in dem die vorderste Zeile nach unten in den Wasserfall kippt.
        Gerastert wird mit numpy nach dem Horizont-Verfahren (von vorn nach hinten wird nur gezeichnet, was über
        allem Vorderen hervorschaut) – jeder Bildpunkt wird höchstens einmal berechnet."""
        n = self._zeilen_3d()
        if n < 3 or w < 16 or h < 24:
            return
        roh = self.hist[:n].astype(np.float32)
        # nicht glätten: schmale Signale bleiben schmale Grate, Sprache bleibt ein Gewirr einzelner Grate
        glatt = roh
        belegt = glatt[glatt > 0]
        grund = float(np.median(belegt)) if belegt.size else 50.0
        streu = float(np.median(np.abs(belegt - grund))) * 1.4826 if belegt.size else 5.0
        # Die Fläche bleibt plan wie ein Tisch: erst was deutlich aus dem Rauschen ragt (mind. 4 dB), wird ein Grat
        ab = grund + max(2.2 * streu, 12.0)
        hoehe = np.clip((glatt - ab) / max(28.0, grund + self.HOEHE_DB * 5.0 - ab) * 1.0, 0.0, 1.2) ** 0.8   # 1 = HOEHE_DB über dem Rauschen
        # feine Zeichnung der Fläche: Rauschen über einige Zeilen gemittelt, so entstehen Rillen in die Tiefe
        k = 6
        summe = np.cumsum(np.vstack([np.zeros((1, PUNKTE), np.float32), glatt]), axis=0)
        oben = np.minimum(np.arange(n) + k, n)
        zeitmittel = (summe[oben] - summe[np.arange(n)]) / (oben - np.arange(n))[:, None]
        rausch = np.clip((zeitmittel - grund) / (0.8 * streu + 6.0), -1.0, 1.0)

        # --- Abbildung: Zeile z (0 = hinten/neu) → Fußlinie, Breite, Höhenmaß ---
        band = max(6, int(round(h * 0.17)))                 # tiefblaues Band vorn
        y_vorn = h - band                                   # Fußlinie der vordersten Zeile
        y_hint = h * 0.36                                   # Fußlinie der hintersten Zeile
        hf = (y_vorn - h * 0.04) * 0.62                     # Bildpunkte für HOEHE_DB vorn
        tief = 1.0 - np.arange(n, dtype=np.float32) / float(n - 1)     # 1 hinten, 0 vorn
        sx = 1.0 / (1.0 + (1.0 / 0.72 - 1.0) * tief)        # Maßstab: hinten 72 % der Breite
        sy = sx                                             # dieselbe Perspektive für die Fußlinien (gerade Kanten)
        y_h = (y_hint - y_vorn * 0.72) / (1.0 - 0.72)
        yb = y_h + (y_vorn - y_h) * sy                      # Fußlinie jeder Zeile
        hpx = hf * sx                                       # Bildpunkte je Höheneinheit

        cx = w * 0.5
        xs = np.arange(w, dtype=np.float32) + 0.5
        spal = ((cx + (xs[None, :] - cx) / sx[:, None]) / w * PUNKTE - 0.5)      # Quelle je Bildpunkt (n × w)
        innen = (spal >= -0.5) & (spal <= PUNKTE - 0.5)
        spal = np.clip(spal, 0.0, PUNKTE - 1.0)
        i0 = spal.astype(np.int32)
        i1 = np.minimum(i0 + 1, PUNKTE - 1)
        f = spal - i0
        zi = np.arange(n)[:, None]
        hv = hoehe[zi, i0] * (1.0 - f) + hoehe[zi, i1] * f                      # Höhe je Zeile und Bildspalte
        rn = rausch[zi, i0] * (1.0 - f) + rausch[zi, i1] * f
        top = yb[:, None] - hv * hpx[:, None]
        ti = np.maximum(np.floor(top + 0.5), 0.0).astype(np.int32)

        # --- Horizont: von vorn nach hinten, was über dem Vorderen hervorschaut ---
        y0 = int(y_vorn)
        ti = np.where(innen, ti, y0)
        tv = ti[::-1]                                                            # Reihenfolge vorn → hinten
        hor = np.minimum.accumulate(np.vstack([np.full((1, w), y0, np.int32), tv]), axis=0)[:-1]
        lang = np.maximum(hor - tv, 0)
        jj, xx = np.nonzero(lang)
        bild = np.zeros((h, w), np.uint32)                                       # durchsichtig
        if jj.size:
            ls = lang[jj, xx]
            von = tv[jj, xx]
            anf = np.cumsum(ls) - ls
            j = np.repeat(jj, ls)
            x = np.repeat(xx, ls)
            y = np.repeat(von, ls) + (np.arange(int(ls.sum())) - np.repeat(anf, ls))
            z = n - 1 - j
            hk = hv[z, x]                                                       # Höhe des Kamms über diesem Punkt
            hp = (yb[z] - y) / hpx[z]                                            # Höhe dieses Bildpunkts
            unter = y - top[z, x]                                                # Abstand unter dem Kamm (px)
            d = tief[z]
            verlauf = self._verlauf_3d()
            # Seitenlicht: steigt die Flanke nach rechts, zeigt sie zum Licht (links oben)
            xl = np.maximum(x - 1, 0)
            xr = np.minimum(x + 1, w - 1)
            neig = (hv[z, xr] - hv[z, xl]) * hpx[z] * 0.5                         # px Höhe je px Breite
            licht = np.clip(0.55 + 0.25 * neig, 0.15, 1.0)
            # Fläche: Weißblau, fein gezeichnet durch das Rauschen; jede Zeile hat oben eine helle Kante
            r_ = rn[z, x]
            kante = (unter < 1.0).astype(np.float32)
            fl = np.empty((y.size, 3), np.float32)
            r_ = np.maximum(r_, -0.6)
            fl[:, 0] = 92.0 + 30.0 * r_ + 22.0 * kante - 45.0 * d
            fl[:, 1] = 140.0 + 24.0 * r_ + 18.0 * kante - 35.0 * d
            fl[:, 2] = 232.0 + 10.0 * r_ + 8.0 * kante - 14.0 * d
            # Grat: am Kamm die Farbe der Höhe, darunter weißliche Flanken, am Fuß Grün
            stufe_k = np.clip(hk * (255.0 / 1.2), 0, 255).astype(np.int32)
            stufe_p = np.clip(hp * (255.0 / 1.2), 0, 255).astype(np.int32)
            kamm = verlauf[stufe_p] * 0.6 + verlauf[stufe_k] * 0.4
            weiss = np.clip(0.10 + 0.42 * licht - 0.45 * np.clip(0.06 - hp, 0.0, 0.06) / 0.06, 0.0, 0.62)
            flanke = verlauf[stufe_p] * (1.0 - weiss)[:, None] + np.array([245.0, 240.0, 236.0], np.float32) * weiss[:, None]
            flanke *= (0.70 + 0.30 * licht)[:, None]
            flanke *= (1.0 - 0.16 * (z % 2))[:, None]               # feine Zeilenstreifung der Wände
            dicke = 0.8 + 1.0 * (1.0 - d)
            amkamm = (np.clip(1.0 - unter / dicke, 0.0, 1.0) * np.clip(0.55 + 0.65 * hk, 0.0, 1.0))[:, None]
            grat = kamm * amkamm + flanke * (1.0 - amkamm)
            mass = np.clip((hk - 0.005) / 0.04, 0.0, 1.0)[:, None]               # wie stark hier ein Grat steht
            farbe = np.clip(fl * (1.0 - mass) + grat * mass, 0, 255).astype(np.uint32)
            bild[y, x] = (np.uint32(0xff000000) | (farbe[:, 0] << 16) | (farbe[:, 1] << 8) | farbe[:, 2])
        # --- vorderes Band: die vorderste Zeile kippt nach unten in den Wasserfall ---
        if band > 0 and h - y0 > 0:
            vorne = self.hist[max(0, n - 2):n + 2].max(axis=0)
            spv = np.clip((xs / w * PUNKTE - 0.5).astype(np.int32), 0, PUNKTE - 1)
            c = self.lut_np[vorne[spv]]
            rgb = np.stack([(c >> 16) & 255, (c >> 8) & 255, c & 255], axis=1).astype(np.float32)
            # Grundton tiefblau, Signale behalten die Farbe des Wasserfalls
            stark = np.clip((vorne[spv].astype(np.float32) - grund - 15.0) / 60.0, 0.0, 1.0)[:, None]
            blau = np.array([18.0, 60.0, 215.0], np.float32)
            rgb = blau * (1.0 - stark) + rgb * stark
            yy = np.arange(h - y0, dtype=np.float32)[:, None, None] / max(1, h - y0 - 1)
            stufen = rgb[None, :, :] * (1.0 - 0.35 * yy)
            stufen[0] = np.minimum(255.0, stufen[0] * 0.5 + 120.0)                # helle Vorderkante der Fläche
            fb = np.clip(stufen, 0, 255).astype(np.uint32)
            bild[y0:h] = np.uint32(0xff000000) | (fb[..., 0] << 16) | (fb[..., 1] << 8) | fb[..., 2]
        self._netz_puffer = bild                                                # Speicher gehört dem QImage
        p.drawImage(0, 0, QImage(bild.data, w, h, w * 4, QImage.Format_ARGB32_Premultiplied))
        # --- dB-Achse links: Höhe über dem Rauschen, gemessen an der vordersten Zeile ---
        if h >= 60:
            p.save()
            p.fillRect(QRectF(0, 0, 30, h), QColor(2, 7, 11, 150))
            kl = QFont(p.font())
            kl.setPointSizeF(7.0)
            p.setFont(kl)
            for db in range(0, int(self.HOEHE_DB) + 1, 10):
                yt = y_vorn - db / self.HOEHE_DB * hf
                if yt < 6:
                    continue
                p.setPen(QColor(160, 190, 215))
                p.drawText(QRectF(1, yt - 7, 26, 14), Qt.AlignRight | Qt.AlignVCenter, "%+d" % db if db else "0")
            p.restore()

    def palette_setzen(self, name):
        """Andere Farben für den Wasserfall des Band-Spektrums (wirkt sofort auf das ganze Bild)."""
        self.lut = cwk_wasserfall.palette(name)
        self.lut_np = np.array(self.lut, dtype=np.uint32) if np is not None else None
        self.update()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        y = self.height() - 24
        self.w_tempo.move(self.width() - self.w_tempo.width() - 6, y)
        self.w_spanne.move(self.w_tempo.x() - self.w_spanne.width() - 6, y)

    def _spanne_gewaehlt(self, i):
        hz = self.w_spanne.itemData(i)
        if hz is None:
            return
        self._wahl_bis = time.time() + 1.5
        self.spanneGewaehlt.emit(int(hz))

    def _spanne_zeigen(self):
        """Die Auswahl zeigt, was das Funkgerät gerade liefert – auch wenn dort am Gerät umgestellt wurde."""
        if time.time() < self._wahl_bis or self.von is None:
            return
        if self.art in (1, 3):
            i = self.w_spanne.findData(0)
        else:
            i = self.w_spanne.findData(int(round((self.bis - self.von) / 2.0)))
        if i != self.w_spanne.currentIndex():
            self.w_spanne.setCurrentIndex(i)          # −1: eine Breite, die es in der Liste nicht gibt

    def tempo_setzen(self, schl):
        i = self.w_tempo.findData(schl)
        if i < 0:
            i, schl = 0, "geraet"
        self.tempo = schl
        self._sammel = None
        self._t_reihe = 0.0
        self.w_tempo.setCurrentIndex(i)

    def _tempo_gewaehlt(self, i):
        self.tempo_setzen(self.w_tempo.itemData(i))
        self.tempoGewaehlt.emit(self.tempo)

    # ----- Daten -----
    def einschalten(self, an, text=""):
        """an: das Funkgerät liefert. Sonst text = warum nicht (leer = einfach aus)."""
        self.aktiv = bool(an)
        self.text = text or ""
        self.w_spanne.setEnabled(self.aktiv)
        self.w_tempo.setEnabled(self.aktiv)
        if an:
            self.t_zeile = time.time()
            self._wache.start()
        else:
            self._wache.stop()
        self.update()

    def leeren(self):
        self.hist = None
        self._sammel = None
        self._t_reihe = 0.0
        self.mittel = None
        self.grund = None
        self.update()

    def hz_setzen(self, hz):
        if hz != self.hz:
            self.hz = hz or None
            self._abschnitte_neu()
            self.update()

    def spots_setzen(self, liste):
        """Rufzeichen aus dem Reverse Beacon Network: sie stehen im Bild an ihrer Frequenz."""
        self.spots = sorted(liste or [])
        self.update()

    def _abschnitte_neu(self):
        self.abschnitte = []
        if not self.hz:
            return
        try:
            import cwk_suchlauf
            b = cwk_suchlauf.bereich_fuer(self.hz)
            if b:
                self.abschnitte.append((b[0], b[1], "#39a0ff", "CW"))
                for a, e in cwk_suchlauf.gesperrt_in(b[0] - 300000, b[1] + 300000):
                    self.abschnitte.append((a, e, "#ffb927", "FT8"))
        except Exception:
            pass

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

    def zeile(self, von, bis, daten, art=None, jetzt=None):
        """Eine Zeile vom Funkgerät: Kanten in Hz, Pegel 0..160; art: Betrieb des Scopes (0 Mitte ± Spanne,
        1 feste Kanten). jetzt: Uhrzeit dieser Zeile (sonst die Uhr)."""
        if np is None or bis <= von:
            return
        jetzt = time.time() if jetzt is None else jetzt
        a = np.frombuffer(bytes(daten), dtype=np.uint8).astype(np.float32)
        if len(a) < 20:
            return
        if len(a) != PUNKTE:
            a = np.interp(np.linspace(0, len(a) - 1, PUNKTE), np.arange(len(a)), a).astype(np.float32)
        if self.hist is None:
            self.hist = np.zeros((ZEILEN, PUNKTE), dtype=np.uint8)
        if (von, bis) != (self.von, self.bis):
            if self.von is not None and (bis - von) == (self.bis - self.von):
                # gleiche Breite, nur verschoben (Abstimmen im CENTER-Betrieb): das Bild mitschieben
                dx = int(round((self.von - von) / float(bis - von) * PUNKTE))
                self.hist = self._verschoben(self.hist, dx)
                self._sammel = None
                if self.mittel is not None:
                    self.mittel = self._verschoben(self.mittel[None, :], dx, fuell=float(self.grund or 0))[0]
            else:
                self.hist[:] = 0
                self.mittel = None
                self._sammel = None
            self.von, self.bis = von, bis
        if art is not None:
            self.art = art
        self._spanne_zeigen()
        g = float(np.median(a))
        self.grund = g if self.grund is None else 0.9 * self.grund + 0.1 * g
        self.mittel = a if self.mittel is None else 0.55 * self.mittel + 0.45 * a
        farbe = np.clip((a - self.grund + 10.0) * 5.0, 0, 255).astype(np.uint8)
        je_s = dict((k, r) for k, _, r in TEMPI).get(self.tempo, 0.0)
        if je_s <= 0:
            n = 1                                     # eine Zeile je Abtastung
        else:
            # gleichmäßig nach der Uhr: mehrere Abtastungen fallen in eine Zeile (der stärkste Pegel zählt, ein
            # kurzes Zeichen geht nicht verloren); kommt das Funkgerät nicht nach, steht eine Abtastung mehrfach
            if self._sammel is not None:
                farbe = np.maximum(self._sammel, farbe)
            if not self._t_reihe or jetzt - self._t_reihe > 2.0 or jetzt < self._t_reihe:
                self._t_reihe = jetzt - 1.0 / je_s    # Anfang oder nach einer Pause: gleich eine Zeile
            n = min(ZEILEN_MAX, int((jetzt - self._t_reihe) * je_s + 1e-6))
            if n < 1:
                self._sammel = farbe
            else:
                self._sammel = None
                self._t_reihe = max(self._t_reihe + n / je_s, jetzt - 1.0 / je_s)
        if n >= 1:
            self.hist[n:] = self.hist[:-n]
            self.hist[:n] = farbe
            self.reihen += n
        jetzt_u = time.time()
        if self.t_zeile and 0.01 < jetzt_u - self.t_zeile < 2.0:
            dt = jetzt_u - self.t_zeile
            self._rate = 1.0 / dt if not self._rate else 0.9 * self._rate + 0.1 / dt
        self.t_zeile = jetzt_u
        self.zeilen += 1
        self.update()

    @staticmethod
    def _verschoben(feld, dx, fuell=0):
        if dx == 0:
            return feld
        neu = np.full_like(feld, fuell)
        if abs(dx) < feld.shape[1]:
            if dx > 0:
                neu[:, dx:] = feld[:, :-dx]
            else:
                neu[:, :dx] = feld[:, -dx:]
        return neu

    # ----- Umrechnen -----
    def x_von(self, hz):
        return (hz - self.von) / float(self.bis - self.von) * self.width()

    def hz_von_x(self, x):
        return self.von + x / float(max(1, self.width())) * (self.bis - self.von)

    def fang(self, x):
        """Frequenz für einen Klick bei x: rastet auf ein Signal in der Nähe ein (Gipfel, zwischen den Punkten
        gerechnet), sonst die Stelle selbst. Rückgabe (Hz auf 10 Hz, eingerastet?)."""
        if self.von is None:
            return None, False
        hz = self.hz_von_x(x)
        if self.mittel is not None and self.grund is not None:
            je_px = PUNKTE / float(max(1, self.width()))
            i = int(round(x * je_px))
            r = max(2, int(round(FANG_PX * je_px)))
            a, b = max(1, i - r), min(PUNKTE - 1, i + r + 1)
            if b > a:
                k = a + int(np.argmax(self.mittel[a:b]))
                if self.mittel[k] - self.grund >= FANG_DB and 1 <= k < PUNKTE - 1:
                    l, m, n = float(self.mittel[k - 1]), float(self.mittel[k]), float(self.mittel[k + 1])
                    nenner = l - 2 * m + n
                    d = 0.5 * (l - n) / nenner if nenner < 0 else 0.0
                    hz = self.von + (k + max(-0.5, min(0.5, d))) / (PUNKTE - 1.0) * (self.bis - self.von)
                    return int(round(hz / 10.0)) * 10, True
        return int(round(hz / 10.0)) * 10, False

    # ----- Maus -----
    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and self.aktiv and self.von is not None:
            hz, _ = self.fang(e.x())
            if hz:
                self.frequenzGewaehlt.emit(int(hz))
        e.accept()

    def mouseMoveEvent(self, e):
        self._maus = e.x()
        self.update()

    def wheelEvent(self, e):
        """Mausrad: das Funkgerät verstimmen, das Spektrum wandert mit (Rad vor: nach rechts, höher). Der Schritt je
        Raste ist die Stelle, die in der Frequenzanzeige mit dem Dreieck gewählt ist; ist keine gewählt, ein
        Zwanzigstel der gezeigten Breite (mit Umschalt-Taste 100 Hz)."""
        d = e.angleDelta().y()
        if self.aktiv and self.von is not None and d:
            rasten = int(round(d / 120.0)) or (1 if d > 0 else -1)
            fein = bool(e.modifiers() & Qt.ShiftModifier)
            schritt = 100 if fein else max(100, int(round((self.bis - self.von) / 20.0 / 100.0)) * 100)
            self.geschoben.emit(rasten, schritt)
        e.accept()

    def leaveEvent(self, e):
        self._maus = -1
        self.update()

    # ----- Malen -----
    def _zeitachse_und_skala(self, p, w, y_wf, hw, n, ab3=0):
        """Links im Wasserfall: wie lange her (5 s, 10 s …); rechts: Farbskala – wie weit ein Signal über dem Rauschen liegt."""
        je_s = dict((k, r) for k, _, r in TEMPI).get(self.tempo, 0.0) or self._rate
        if je_s <= 0 or hw < 60 or w < 480:
            return
        px_je_s = je_s * hw / float(n)                      # Bildpunkte je Sekunde
        sek = (5, 10, 15, 30, 60, 120)
        schritt = next((t for t in sek if t * px_je_s >= 46), sek[-1])
        p.save()
        t = schritt
        vor = ab3 / je_s                                    # so viele Sekunden stehen schon im räumlichen Spektrum
        while (t - vor) * px_je_s < hw - 10:
            if t - vor < 2.0:                               # ganz oben nichts hinschreiben
                t += schritt
                continue
            y = int(y_wf + (t - vor) * px_je_s)
            p.setPen(QPen(QColor(207, 232, 255, 70), 1, Qt.DashLine))
            p.drawLine(0, y, w, y)
            txt = "%d s" % t if t < 60 else "%d min" % (t // 60) if t % 60 == 0 else "%d s" % t
            p.setPen(QColor(0, 0, 0, 200))
            p.drawText(QRectF(7, y + 2, 60, 14), Qt.AlignLeft | Qt.AlignVCenter, txt)
            p.setPen(QColor("#dff4ff"))
            p.drawText(QRectF(6, y + 1, 60, 14), Qt.AlignLeft | Qt.AlignVCenter, txt)
            t += schritt
        if hw >= 110:
            hb = min(hw - 30, 150)
            x0, y0 = w - 52, y_wf + 22
            for i in range(hb):
                v = int(255 - 255.0 * i / max(1, hb - 1))
                p.fillRect(x0, y0 + i, 10, 1, QColor.fromRgb(int(self.lut[v])))
            p.setPen(QColor(155, 200, 230))
            p.drawRect(x0, y0, 10, hb)
            for db in (40, 30, 20, 10, 0):
                v = (db + 10) * 5.0
                y = int(y0 + (255 - min(255.0, v)) / 255.0 * (hb - 1))
                p.setPen(QColor(0, 0, 0, 200))
                p.drawText(QRectF(x0 + 15, y - 6, 36, 12), Qt.AlignLeft | Qt.AlignVCenter, "+%d" % db if db else "0")
                p.setPen(QColor("#dff4ff"))
                p.drawText(QRectF(x0 + 14, y - 7, 36, 12), Qt.AlignLeft | Qt.AlignVCenter, "+%d" % db if db else "0")
            p.setPen(QColor(155, 200, 230))
            p.drawText(QRectF(x0 - 4, y0 - 15, 60, 13), Qt.AlignLeft | Qt.AlignVCenter, "dB")
        p.restore()

    def paintEvent(self, _e):
        p = QPainter(self)
        w, h = self.width(), self.height()
        p.fillRect(0, 0, w, h, QColor("#02070b"))
        klein = QFont(self.font())
        klein.setPointSizeF(8.0)
        p.setFont(klein)
        alt = self.aktiv and time.time() - self.t_zeile > 2.5
        if not self.aktiv or self.von is None or self.hist is None or alt:
            t = self.text
            if not t:
                t = "Warte auf das Spektrum vom Funkgerät …" if self.aktiv else "Band-Spektrum ist aus."
                if alt and self.zeilen:
                    t = "Vom Funkgerät kommt kein Spektrum mehr (Scope am Gerät ausgeschaltet?)."
            p.setPen(QColor("#dce8f7"))
            gross = QFont(self.font())
            gross.setPointSizeF(10.0)
            p.setFont(gross)
            p.drawText(QRectF(20, 8, w - 40, h - 16), Qt.AlignCenter | Qt.TextWordWrap, t)
            p.end()
            return
        drei_d = self.drei_d and np is not None
        h_kurve = max(60, int(h * 0.45)) if drei_d else max(34, int(h * 0.30))
        y_skala = h_kurve
        y_wf = h_kurve + self.SKALA_H
        # Kurve
        m, g = self.mittel, self.grund
        oben = g + 70.0
        pts = [QPointF(0, h_kurve)]
        for i in range(PUNKTE):
            y = h_kurve - 2 - (float(m[i]) - (g - 6.0)) / (oben - (g - 6.0)) * (h_kurve - 6)
            pts.append(QPointF((i + 0.5) * w / PUNKTE, max(2.0, min(h_kurve, y))))
        pts.append(QPointF(w, h_kurve))
        if drei_d:
            jetzt_p = time.time()
            schl = (self.reihen, w, h_kurve, id(self.lut_np))
            if self._netz_bild is None or (schl != self._netz_schl and jetzt_p - self._netz_t >= 0.15) \
                    or self._netz_bild.width() != w or self._netz_bild.height() != h_kurve:
                bild3 = QPixmap(w, h_kurve)
                bild3.fill(Qt.transparent)
                q = QPainter(bild3)
                self._netz_3d(q, w, h_kurve)
                q.end()
                self._netz_bild, self._netz_schl, self._netz_t = bild3, schl, jetzt_p
            p.drawPixmap(0, 0, self._netz_bild)
        else:
            p.setRenderHint(QPainter.Antialiasing, True)
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(QColor(0, 140, 255, 70)))
            p.drawPolygon(QPolygonF(pts))
            p.setPen(QPen(QColor("#8fe36a"), 1.2))
            p.drawPolyline(QPolygonF(pts[1:-1]))
            p.setRenderHint(QPainter.Antialiasing, False)
        # Wasserfall
        hw = h - y_wf
        if hw > 4:
            ab3 = self._zeilen_3d() if drei_d else 0
            n = min(ZEILEN - ab3, ZEILEN_WF, max(1, hw))
            rgb = self.lut_np[self.hist[ab3:ab3 + n]]
            bild = QImage(rgb.tobytes(), PUNKTE, n, PUNKTE * 4, QImage.Format_RGB32)
            p.drawImage(QRectF(0, y_wf, w, hw), bild, QRectF(0, 0, PUNKTE, n))
            self._zeitachse_und_skala(p, w, y_wf, hw, n, ab3)
        # Skala
        p.fillRect(0, y_skala, w, self.SKALA_H, QColor("#0a1724"))
        for a, e, farbe, name in self.abschnitte:
            xa, xe = max(0.0, self.x_von(a)), min(float(w), self.x_von(e))
            if xe > xa:
                p.fillRect(QRectF(xa, y_skala, xe - xa, 4), QColor(farbe))
                if xe - xa > 26:
                    p.setPen(QColor(farbe))
                    p.drawText(QRectF(xa + 3, y_skala + 4, xe - xa - 4, self.SKALA_H - 4), Qt.AlignLeft | Qt.AlignVCenter, name)
        spanne = self.bis - self.von
        s = schritt_fuer(spanne)
        f = (int(self.von) // s + 1) * s
        while f < self.bis:
            x = self.x_von(f)
            p.setPen(QColor("#1d5d78"))
            p.drawLine(int(x), y_skala + 4, int(x), y_skala + 9)
            p.setPen(QColor(255, 255, 255, 26))
            p.drawLine(int(x), 0, int(x), h_kurve)
            if 30 < x < w - 30:
                p.setPen(QColor("#dce8f7"))
                p.drawText(QRectF(x - 40, y_skala + 7, 80, self.SKALA_H - 7), Qt.AlignHCenter | Qt.AlignVCenter,
                           khz_text(f, 0 if s >= 1000 else 1))
            f += s
        # Rufzeichen aus dem Reverse Beacon Network: in bis zu drei Reihen, damit sie sich nicht überdecken
        if self.spots:
            fm = p.fontMetrics()
            frei = [-1e9, -1e9, -1e9]
            for hz_s, call in self.spots:
                if not (self.von <= hz_s <= self.bis):
                    continue
                x = self.x_von(hz_s)
                br = fm.horizontalAdvance(call) + 6
                for reihe in range(3):
                    if x - br / 2.0 >= frei[reihe] + 3:
                        frei[reihe] = x + br / 2.0
                        y = 3 + reihe * 14
                        if y + 13 > h_kurve:
                            break
                        p.setPen(QPen(QColor(255, 225, 77, 110), 1))
                        p.drawLine(int(x), y + 13, int(x), h_kurve)
                        p.fillRect(QRectF(x - br / 2.0, y, br, 13), QColor(0, 0, 0, 170))
                        p.setPen(QColor("#ffe14d"))
                        p.drawText(QRectF(x - br / 2.0, y, br, 13), Qt.AlignCenter, call)
                        break
        # wo das Funkgerät steht
        if self.hz and self.von <= self.hz <= self.bis:
            x = int(self.x_von(self.hz))
            p.setPen(QPen(QColor("#ff5a4c" if self.sendet else "#ffe14d"), 1))
            p.drawLine(x, 0, x, h)
            p.setBrush(QColor("#ff5a4c" if self.sendet else "#ffe14d"))
            p.setPen(Qt.NoPen)
            p.drawPolygon(QPolygonF([QPointF(x - 5, y_skala), QPointF(x + 5, y_skala), QPointF(x, y_skala + 7)]))
        # Maus
        if 0 <= self._maus < w:
            hz, rast = self.fang(self._maus)
            if hz:
                x = int(self.x_von(hz)) if rast else self._maus
                p.setPen(QPen(QColor("#6dff7a" if rast else "#ffffff"), 1, Qt.DashLine))
                p.drawLine(x, 0, x, h)
                t = khz_text(hz, 2) + (" kHz  – Signal" if rast else " kHz")
                br = p.fontMetrics().horizontalAdvance(t) + 10
                xt = x + 8 if x + 8 + br < w else x - 8 - br
                p.fillRect(QRectF(xt, 4, br, 16), QColor(0, 0, 0, 190))
                p.setPen(QColor("#6dff7a" if rast else "#ffffff"))
                p.drawText(QRectF(xt, 4, br, 16), Qt.AlignCenter, t)
        # Ecke: Ausschnitt
        t = "%s – %s kHz" % (khz_text(self.von, 0), khz_text(self.bis, 0))
        br = p.fontMetrics().horizontalAdvance(t) + 10
        p.fillRect(QRectF(4, h - 20, br, 16), QColor(0, 0, 0, 150))
        p.setPen(QColor("#8fb0c8"))
        p.drawText(QRectF(4, h - 20, br, 16), Qt.AlignCenter, t)
        p.end()
