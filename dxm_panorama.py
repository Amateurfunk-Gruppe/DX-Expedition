# -*- coding: utf-8 -*-
"""Wasserfall im neuen Look – aufgebaut wie das Panorama der CW-Konsole.

Zwei Bilder mit demselben Aufbau: oben das Spektrum (NORMAL als Kurve, 3D räumlich: die letzten Sekunden stehen
hintereinander und laufen nach vorn in den Wasserfall), darunter die Frequenzskala und der Wasserfall.
- TON: der Ton aus der Soundkarte mit den FT8-Signalen (ab Werk 0 … 3000 Hz). Klick setzt die Rx-Frequenz,
  Umschalt-, Strg- oder Rechtsklick die Tx-Frequenz, Doppelklick auf ein Rufzeichen beginnt das QSO.
- BAND: das Band-Spektrum vom Funkgerät (die Scope-Daten des IC-7300 und anderer Icom-Geräte, über Hamlib).
  Klick auf ein Signal stimmt das Funkgerät so ab, dass das Signal auf der Rx-Frequenz liegt (Umschalt+Klick:
  genau dorthin); SPAN stellt die Breite am Funkgerät ein.
Knöpfe: REF (AUTO oder ein fester Wert), NORMAL/3D, FARBE (Paletten und Farbe der Kurve), TEMPO, GROSS (eigenes
großes Fenster, F11: Vollbild), TON/BAND und ORIGINAL (zurück zum Wasserfall aus WSJT-X)."""
import time
from collections import deque

import dxm_zeit

from PyQt5.QtCore import QPointF, QRect, QRectF, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QBrush, QColor, QFont, QFontMetrics, QIcon, QImage, QPainter, QPalette, QPen, QPixmap, \
    QPolygonF
from PyQt5.QtWidgets import QApplication, QHBoxLayout, QWidgetAction, QComboBox, QLabel, QMenu, QPushButton, \
    QStackedWidget, QStyledItemDelegate, \
    QVBoxLayout, QWidget, QFrame

try:
    import numpy as np
except ImportError:
    np = None


def _t(s):
    try:
        import dxm_i18n
        return dxm_i18n.tr(s)
    except Exception:
        return s


def _englisch():
    try:
        import dxm_i18n
        return bool(dxm_i18n.aktiv())
    except Exception:
        return False


def _komma(text):
    """Dezimalkomma bei deutscher Oberfläche, Punkt bei englischer."""
    return text if _englisch() else text.replace(".", ",")


# ---------------------------------------------------------------------------
# Farben
# ---------------------------------------------------------------------------
# Paletten wie in der CW-Konsole: (Schlüssel, Name, Stufen); Stufe = (Wert 0 … 255, (Rot, Grün, Blau))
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
# Farbe der Kurve (Spektrum NORMAL): (Schlüssel, Name, Farbe)
KURVEN = (("gruen", "Grün", "#8fe36a"), ("gelb", "Gelb", "#ffe14d"), ("weiss", "Weiß", "#f2f6fa"),
          ("tuerkis", "Türkis", "#4fd8ff"), ("orange", "Orange", "#ffa040"))


def palette(name="klassisch", eigene=None):
    """256 Farbwerte: eine Palette der CW-Konsole (Schlüssel aus PALETTEN) oder eine aus WSJT-X (dxm_paletten)."""
    st = dict((k, s) for k, _n, s in PALETTEN).get(name)
    if st is None:
        try:
            import dxm_paletten
            if name in dxm_paletten.namen():
                return list(dxm_paletten.lut(name, eigene))
        except Exception:
            pass
        st = PALETTEN[0][2]
    out = []
    for v in range(256):
        k = 0
        while k < len(st) - 2 and v > st[k + 1][0]:
            k += 1
        (a, ca), (b, cb) = st[k], st[k + 1]
        t = min(1, max(0, (v - a) / float(b - a)))
        out.append(QColor(*[int(ca[j] + (cb[j] - ca[j]) * t) for j in range(3)]).rgb())
    return out


def kurven_farbe(schl):
    return dict((k, f) for k, _n, f in KURVEN).get(schl, KURVEN[0][2])


CHIP_STIL = ("QPushButton { background: rgba(10, 23, 36, 225); color: #dce8f7; border: 1px solid #1d5d78; "
             "border-radius: 3px; font-size: 8pt; font-weight: bold; padding: 0 3px; } "
             "QPushButton:hover { border-color: #4fb3d9; color: #ffffff; } "
             "QPushButton:checked { background: #1d5d78; color: #ffffff; border-color: #4fb3d9; } "
             "QPushButton:disabled { color: #5f7486; border-color: #2a3b48; }")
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

MENUE_STIL = ("QMenu { background: #0a1724; color: #dce8f7; border: 1px solid #1d5d78; font-size: 10pt; padding: 4px 0; } "
              "QMenu::item { padding: 6px 28px 6px 14px; } QMenu::item:selected { background: #1d5d78; color: #ffffff; } "
              "QMenu::item:checked { font-weight: bold; } "
              "QMenu::separator { height: 1px; background: #1d5d78; margin: 5px 10px; } "
              "QMenu::right-arrow { width: 0; height: 0; border-top: 5px solid #0a1724; border-bottom: 5px solid #0a1724; "
              "border-left: 6px solid #8fb0c8; margin-right: 8px; }")
STREIFEN_B, STREIFEN_H = 160, 20             # Farbverlauf einer Palette im Menü FARBE


def streifen_bild(lut, breite=STREIFEN_B, hoehe=STREIFEN_H):
    """Farbverlauf einer Palette als Bild (für das Menü FARBE)."""
    px = QPixmap(breite, hoehe)
    p = QPainter(px)
    for x in range(breite):
        p.setPen(QColor.fromRgb(int(lut[int(x * 255 / max(1, breite - 1))])))
        p.drawLine(x, 0, x, hoehe - 1)
    p.setPen(QColor("#8fb0c8"))
    p.drawRect(0, 0, breite - 1, hoehe - 1)
    p.end()
    return px


class MenueZeile(QWidget):
    """Eine Zeile im Menü FARBE: Haken, großer Farbstreifen (oder Farbfeld) und Name. Klick wählt."""
    geklickt = pyqtSignal()

    def __init__(self, bild, text, an):
        super().__init__()
        self.setAutoFillBackground(True)
        self.setCursor(Qt.PointingHandCursor)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 5, 22, 5)
        lay.setSpacing(12)
        haken = QLabel("✓" if an else "")
        haken.setFixedWidth(16)
        streifen = QLabel()
        streifen.setPixmap(bild)
        streifen.setFixedSize(bild.size())
        self.name = QLabel(text)
        stil = "color: %s; font-size: 10pt; background: transparent;%s"
        haken.setStyleSheet(stil % ("#6dff7a", " font-weight: bold;"))
        self.name.setStyleSheet(stil % ("#ffffff" if an else "#dce8f7", " font-weight: bold;" if an else ""))
        for w in (haken, streifen, self.name):
            lay.addWidget(w)
        lay.addStretch(1)
        self._hell(False)

    def _hell(self, an):
        pal = self.palette()
        pal.setColor(QPalette.Window, QColor("#1d5d78" if an else "#0a1724"))
        self.setPalette(pal)

    def enterEvent(self, e):
        self._hell(True)
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._hell(False)
        super().leaveEvent(e)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.rect().contains(e.pos()):
            self.geklickt.emit()


def _menues_zu():
    """Alle offenen Menüs schließen (auch das Untermenü, aus dem gewählt wurde)."""
    w = QApplication.activePopupWidget()
    while w is not None:
        w.close()
        neu = QApplication.activePopupWidget()
        w = neu if neu is not w else None


def menue_zeile(menue, bild, text, an, tun):
    wa = QWidgetAction(menue)
    z = MenueZeile(bild, text, an)
    z.geklickt.connect(lambda: (_menues_zu(), tun()))
    wa.setDefaultWidget(z)
    menue.addAction(wa)
    return z


TEMPI_TON = (("langsam", "langsam", 2.0), ("mittel", "mittel", 5.0), ("schnell", "schnell", 10.0))
TEMPI_BAND = (("geraet", "wie das Gerät", 0.0), ("langsam", "langsam", 3.0), ("mittel", "mittel", 8.0),
              ("schnell", "schnell", 20.0))
SPANNEN = (2500, 5000, 10000, 25000, 50000, 100000, 250000, 500000)     # ± Hz: die Stufen des IC-7300
BREITEN = (2500, 3000, 3500, 4000, 5000)                                # TON: Wasserfall bis … Hz
ZEILEN_MAX = 8                 # Band: so viele Zeilen auf einmal höchstens (nach einer Pause läuft das Bild nicht davon)
FANG_DB = 10.0                 # Band: so weit muss ein Signal über dem Grund liegen, damit der Klick darauf einrastet
FANG_PX = 7                    # … und so nah am Klick (Bildpunkte)


def chip(eltern, text, breite, tipp="", pruefbar=False):
    b = QPushButton(text, eltern)
    b.setStyleSheet(CHIP_STIL)
    b.setFocusPolicy(Qt.NoFocus)
    b.setCursor(Qt.PointingHandCursor)
    b.setFixedSize(breite, 22)
    b.setCheckable(pruefbar)
    if tipp:
        b.setToolTip(tipp)
    return b


def wahl(eltern, breite):
    """Auswahlliste im dunklen Stil des Panoramas (die Liste zeichnet ein eigener Zeichner: unter Windows wäre
    sonst die helle Schrift auf dem hellen Balken unter der Maus nicht zu lesen)."""
    w = QComboBox(eltern)
    w.setItemDelegate(QStyledItemDelegate(w))
    pal = w.view().palette()
    for gruppe in (QPalette.Active, QPalette.Inactive):
        pal.setColor(gruppe, QPalette.Base, QColor("#0a1724"))
        pal.setColor(gruppe, QPalette.Text, QColor("#dce8f7"))
        pal.setColor(gruppe, QPalette.Highlight, QColor("#1d5d78"))
        pal.setColor(gruppe, QPalette.HighlightedText, QColor("#ffffff"))
    w.view().setPalette(pal)
    w.setStyleSheet(WAHL_STIL)
    w.setFocusPolicy(Qt.NoFocus)
    w.setCursor(Qt.ArrowCursor)
    w.setFixedHeight(20)
    w.setFixedWidth(breite)
    return w


def spanne_text(hz):
    return _komma("± %s kHz" % ("%g" % (hz / 1000.0)))


def schritt_fuer(spanne_hz):
    """Abstand der Skalenstriche (Hz) für diese Spanne: 5 bis 10 Striche."""
    for s in (500, 1000, 2000, 5000, 10000, 20000, 50000, 100000, 200000):
        if spanne_hz / s <= 10:
            return s
    return 500000


def khz_text(hz, stellen=1):
    """28055000 Hz → „28.055“ (deutsch) bzw. „28,055“ (englisch); mit stellen Nachkommastellen in kHz."""
    t = "%.*f" % (stellen, hz / 1000.0)
    kopf, _, rest = t.partition(".")
    tausend, dez = (",", ".") if _englisch() else (".", ",")
    if len(kopf) > 3:
        kopf = kopf[:-3] + tausend + kopf[-3:]
    return kopf + (dez + rest if rest else "")


class RefAuto:
    """REF-Pegel des Band-Spektrums automatisch einstellen (wie in der CW-Konsole): der Rauschboden liegt immer auf
    etwa einem Fünftel der Anzeige (32 von 160 Stufen). Je Zeile die leisesten 20 % (das Rauschen zwischen den
    Signalen), über 8 Zeilen der Median; liegt der Boden mehr als 6 Stufen neben dem Ziel, wird REF in einem Schritt
    (höchstens 5 dB, in 0,5-dB-Stufen) nachgestellt, danach 2 s gewartet. Wie viele Stufen ein dB ausmacht (und in
    welche Richtung), wird aus jedem Schritt gelernt."""
    ZIEL, TOT, PAUSE, ANLAUF, ZEILEN, SCHRITT_MAX, RAND = 32.0, 6.0, 2.0, 1.0, 8, 5.0, 3.0
    REF_MIN, REF_MAX = -20.0, 20.0

    def __init__(self):
        self.k = 2.0
        self.boden = None
        self.neu(0.0)

    def neu(self, jetzt):
        self.zeilen = []
        self.ab = float(jetzt) + self.ANLAUF
        self.vorher = None

    def zeile(self, pegel, jetzt, ref):
        if ref is None or jetzt < self.ab or np is None:
            return None
        z = np.frombuffer(bytes(pegel), dtype=np.uint8)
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
                    self.k = -self.k
        fehler = self.ZIEL - boden
        if abs(fehler) <= self.TOT:
            self.vorher = None
            return None
        schritt = max(-self.SCHRITT_MAX, min(self.SCHRITT_MAX, fehler / self.k))
        schritt = round(schritt * 2.0) / 2.0
        if schritt == 0.0:
            schritt = 0.5 if (fehler > 0) == (self.k > 0) else -0.5
        neu = max(self.REF_MIN, min(self.REF_MAX, round((ref + schritt) * 2.0) / 2.0))
        if neu == ref:
            return None
        self.vorher = (boden, ref)
        self.ab = float(jetzt) + self.PAUSE
        return neu


class RefRegler(QWidget):
    """Schieberegler im Menü REF: −20 … +20 dB in Schritten von 0,5 dB. Die Wahl gilt beim Ziehen sofort
    (ans Funkgerät höchstens alle 0,2 s)."""
    gewaehlt = pyqtSignal(float)

    def __init__(self, wert):
        super().__init__()
        from PyQt5.QtWidgets import QSlider
        self.setMinimumWidth(300)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 6, 14, 6)
        lay.setSpacing(10)
        self.schieber = QSlider(Qt.Horizontal)
        self.schieber.setRange(-40, 40)
        self.schieber.setSingleStep(1)
        self.schieber.setPageStep(2)
        self.schieber.setValue(int(round(float(wert) * 2)))
        self.schieber.setStyleSheet(
            "QSlider::groove:horizontal { height: 6px; background: #1d5d78; border-radius: 3px; } "
            "QSlider::handle:horizontal { background: #dce8f7; width: 14px; margin: -6px 0; border-radius: 7px; } "
            "QSlider::sub-page:horizontal { background: #4fb3d9; border-radius: 3px; }")
        self.schieber.setToolTip(_t("REF in Schritten von 0,5 dB (auch mit den Pfeiltasten)"))
        self.anzeige = QLabel()
        self.anzeige.setFixedWidth(72)
        self.anzeige.setStyleSheet("color: #ffffff; font-size: 10pt; font-weight: bold; background: transparent;")
        lay.addWidget(self.schieber, 1)
        lay.addWidget(self.anzeige)
        self._beschriften(self.schieber.value())
        self._uhr = QTimer(self)
        self._uhr.setSingleShot(True)
        self._uhr.setInterval(200)
        self._uhr.timeout.connect(lambda: self.gewaehlt.emit(self.schieber.value() / 2.0))
        self.schieber.valueChanged.connect(self._geaendert)

    def _beschriften(self, v):
        self.anzeige.setText(_komma("%+.1f dB" % (v / 2.0)))

    def _geaendert(self, v):
        self._beschriften(v)
        if not self._uhr.isActive():
            self._uhr.start()


class RefKnopf(QPushButton):
    """Knopf REF oben links im Bild: Klick öffnet das Menü (AUTO, feste Werte), Mausrad ±0,5 dB."""
    rad = pyqtSignal(float)

    def __init__(self, parent):
        super().__init__("REF", parent)
        self.setStyleSheet(CHIP_STIL)
        self.setFocusPolicy(Qt.NoFocus)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(104, 22)

    def beschriften(self, wert, auto, band):
        zahl = "?" if wert is None else _komma("%+.1f" % wert)
        if band:
            self.setText(("AUTO %s" if auto else "REF %s") % zahl)
            self.setToolTip(_t("REF-Pegel des Band-Spektrums am Funkgerät: %s dB (−20 bis +20).") % zahl + "\n"
                            + (_t("AUTO hält den Rauschboden immer auf derselben Höhe.") + "\n" if auto else "")
                            + _t("Mausrad: ±0,5 dB (schaltet AUTO aus). Klick: AUTO oder ein fester Wert."))
        else:
            self.setText("AUTO" if auto else "REF %s" % zahl)
            self.setToolTip(_t("Helligkeit des Wasserfalls – der Rauschboden wird in jeder Zeile neu gemessen.") + "\n"
                            + _t("AUTO: 0 dB. Fester Wert: heller (+) oder dunkler (−) in dB.") + "\n"
                            + _t("Mausrad: ±0,5 dB (schaltet AUTO aus). Klick: AUTO oder ein fester Wert."))

    def wheelEvent(self, e):
        self.rad.emit(0.5 if e.angleDelta().y() > 0 else -0.5)
        e.accept()


class TrennRegler(QWidget):
    """Schmaler Regler am linken Rand: der Griff sitzt auf Höhe der Skala (gelbe Linie) und verschiebt die Grenze
    zwischen Spektrum und Wasserfall. Ziehen, Klick auf die Schiene oder Mausrad; Doppelklick: Grundeinstellung.
    Was er verschiebt, steht in _da/_griff/_nach/_rad/_fertig/_grund (der Wasserfall aus WSJT-X nimmt dafür „Spec %“)."""
    BREITE = 20

    def __init__(self, bild):
        super().__init__(bild)
        self.bild = bild
        self.setFixedWidth(self.BREITE)
        self.setCursor(Qt.SizeVerCursor)
        self.setMouseTracking(True)
        self._ueber = False
        self._zieht = False
        self.setToolTip(_t("Gelbe Linie verschieben: Grenze zwischen Spektrum und Wasserfall.") + "\n"
                        + _t("Griff ziehen, auf die Schiene klicken oder Mausrad.") + "\n"
                        + _t("Nach oben: mehr Wasserfall, nach unten: mehr Spektrum. Doppelklick: Grundeinstellung."))

    # ----- was verschoben wird -----
    def _da(self):
        return self.bild.bild_da

    def _griff(self):
        """Griff in eigenen Koordinaten: (oben, Höhe) – hier so hoch wie die Skala unter dem Spektrum."""
        return self.bild.h_kurve() - self.y() + 1.5, self.bild.SKALA_H - 3

    def _nach(self, y_lokal):
        self.bild.h_kurve_setzen(int(round(y_lokal + self.y() - self.bild.SKALA_H / 2.0)))

    def _rad(self, hoch):
        schritt = max(4, int(round(self.bild.height() * 0.03)))
        self.bild.h_kurve_setzen(self.bild.h_kurve() + (-schritt if hoch else schritt))

    def _fertig(self):
        self.bild.teil_merken()

    def _grund(self):
        self.bild.teil_grund()

    # ----- Malen und Maus -----
    def paintEvent(self, _e):
        if not self._da():
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        hell = self._ueber or self._zieht
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 80 if hell else 38))
        p.drawRoundedRect(QRectF(8.5, 3, 3, max(0, self.height() - 6)), 1.5, 1.5)
        oben, hoehe = self._griff()
        r = QRectF(1.5, oben, 17, hoehe)
        p.setBrush(QColor("#ffc94d") if hell else QColor("#ffb927"))
        p.setPen(QPen(QColor(0, 0, 0, 170), 1))
        p.drawRoundedRect(r, 3, 3)
        p.setPen(QPen(QColor(60, 38, 0), 1.2))
        for dy in (-3.5, 0.0, 3.5):
            yy = r.center().y() + dy
            p.drawLine(QPointF(5.5, yy), QPointF(14.5, yy))
        p.end()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._zieht = True
            self._nach(e.y())
        e.accept()

    def mouseMoveEvent(self, e):
        if self._zieht:
            self._nach(e.y())
        e.accept()

    def mouseReleaseEvent(self, e):
        if self._zieht:
            self._nach(e.y())
            self._zieht = False
            self._fertig()
            self.update()
        e.accept()

    def mouseDoubleClickEvent(self, e):
        self._zieht = False
        self._grund()
        e.accept()

    def wheelEvent(self, e):
        d = e.angleDelta().y()
        if d:
            self._rad(d > 0)
            self._fertig()
        e.accept()

    def enterEvent(self, e):
        self._ueber = True
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._ueber = False
        self.update()
        super().leaveEvent(e)


# ---------------------------------------------------------------------------
# Gemeinsamer Aufbau: Spektrum (Kurve oder 3D), Skala, Wasserfall
# ---------------------------------------------------------------------------
class Bild(QFrame):
    ansichtGewaehlt = pyqtSignal(bool)
    farbeGeklickt = pyqtSignal(object)
    refGeklickt = pyqtSignal(object)
    refRad = pyqtSignal(float)
    tempoGewaehlt = pyqtSignal(str)
    teilGewaehlt = pyqtSignal(object)            # [Anteil NORMAL, Anteil 3D] – Höhe des Spektrums
    SKALA_H = 22
    TEIL_GRUND = {False: 0.30, True: 0.45}       # Grundeinstellung: Anteil des Spektrums an der Bildhöhe
    hinweis = ""                                 # gelbe Hinweiszeile oben im Bild (unter den Knöpfen)
    TIEFE_NETZ = 160               # Zeitzeilen, die im räumlichen Spektrum hintereinander stehen
    HOEHE_DB = 20.0                # so viele dB über dem Rauschen füllen vorn die ganze Höhe
    WEICH = True                   # Wasserfall beim Vergrößern weich zeichnen
    FARB_NULL = 50.0               # Farbstufe des Rauschens (0 … 255)
    VERLAUF_3D = ((0.00, (40, 205, 95)), (0.10, (90, 220, 60)), (0.28, (225, 232, 55)),
                  (0.48, (250, 165, 45)), (0.70, (240, 70, 35)), (1.00, (220, 25, 30)))

    def __init__(self, punkte, zeilen_wf, tempi, parent=None):
        super().__init__(parent)
        self.PUNKTE = punkte
        self.ZEILEN_WF = zeilen_wf
        self.ZEILEN = zeilen_wf + self.TIEFE_NETZ
        self.TEMPI = tempi
        self.setMinimumHeight(110)
        self.setCursor(Qt.CrossCursor)
        self.setMouseTracking(True)
        self.hist = None                         # Zeilen × PUNKTE, Farbstufe 0 … 255, neueste oben
        self.amp = None                          # Zeilen × PUNKTE, Amplitude in dB über dem Rauschen (für 3D)
        self._spitze3d = None                    # Höhe der 3D-Skala (dB), folgt dem stärksten Signal
        self.mittel = None                       # geglättete Zeile für die Kurve (Stufen)
        self.grund = None                        # Rauschgrund (Stufen, geglättet)
        self.je_db = 2.0                         # Stufen je dB (Scope des IC-7300: 160 Stufen für 80 dB)
        self.drei_d = False
        self.lut = palette()
        self.lut_np = np.array(self.lut, dtype=np.uint32) if np is not None else None
        self.kurve = KURVEN[0][2]
        self.tempo = tempi[0][0]
        self.reihen = 0
        self._wf_cache = None
        self._netz_bild = None
        self._netz_schl = None
        self._netz_t = 0.0
        self._verlauf_np = None
        self._maus = -1
        self.rechts_frei = 6
        self.k_ref = RefKnopf(self)
        self.k_ref.move(6, 4)
        self.k_ref.clicked.connect(lambda: self.refGeklickt.emit(self.k_ref))
        self.k_ref.rad.connect(self.refRad.emit)
        self.k_ansicht = {}
        for d, text, breite, tipp in (
                (False, "NORMAL", 64, "Spektrum normal: oben die Kurve, darunter der Wasserfall."),
                (True, "3D", 34, "Spektrum räumlich: die letzten Sekunden stehen hintereinander,\n"
                                 "die Signale laufen nach vorn in den Wasserfall.")):
            b = chip(self, text, breite, tipp, True)
            b.clicked.connect(lambda _=False, d=d: self._ansicht_geklickt(d))
            self.k_ansicht[d] = b
        self.k_ansicht[False].setChecked(True)
        self.k_farbe = chip(self, "FARBE", 60, "Farben wählen: Palette des Wasserfalls und Farbe der Kurve.")
        self.k_farbe.clicked.connect(lambda: self.farbeGeklickt.emit(self.k_farbe))
        self.w_tempo = wahl(self, 156)
        for schl, name, _ in tempi:
            self.w_tempo.addItem("TEMPO " + name, schl)
        self.w_tempo.activated.connect(self._tempo_gewaehlt)
        self.teil = dict(self.TEIL_GRUND)
        self.bild_da = False
        self.trenner = TrennRegler(self)
        # Stationen im Bild (Ton und Band): Schilder mit Rufzeichen, Fahne und Land
        self.zeiten = deque()                    # Zeit (ms) jeder Zeile, Zeile 0 = neueste
        self.calls = []                          # (t_ms, Frequenz, Rufzeichen, Art, Land, Fahne)
        self._schilder = []                      # gemalte Schilder: (Rechteck, Rufzeichen, Frequenz)
        self.rufzeichen_an = True
        self.land_an = True
        self.periode_ms = 15000
        self._geo = (0, 0, 0, 0, 0, 0)

    # ----- Einstellungen -----
    def _ansicht_geklickt(self, d):
        self.ansicht_setzen(d)
        self.ansichtGewaehlt.emit(self.drei_d)

    def ansicht_setzen(self, drei_d):
        self.drei_d = bool(drei_d) and np is not None
        for d, b in self.k_ansicht.items():
            b.setChecked(d == self.drei_d)
        self._wf_cache = None
        self.knoepfe_setzen()
        self.update()

    # ----- Grenze zwischen Spektrum und Wasserfall (gelbe Linie) -----
    def _kurve_grenzen(self, h, drei_d):
        unten = 60 if drei_d else 34
        oben = max(unten, h - self.SKALA_H - 46)             # unten bleibt immer etwas Wasserfall
        return unten, oben

    def h_kurve(self, h=None, drei_d=None):
        h = self.height() if h is None else h
        drei_d = self.drei_d if drei_d is None else drei_d
        unten, oben = self._kurve_grenzen(h, drei_d)
        return int(min(oben, max(unten, round(h * self.teil[drei_d]))))

    def h_kurve_setzen(self, hk):
        h = max(1, self.height())
        unten, oben = self._kurve_grenzen(h, self.drei_d)
        hk = min(oben, max(unten, int(hk)))
        self.teil[self.drei_d] = hk / float(h)
        self.update()
        self.trenner.update()

    def teil_merken(self):
        self.teilGewaehlt.emit([round(self.teil[False], 4), round(self.teil[True], 4)])

    def teil_grund(self):
        self.teil[self.drei_d] = self.TEIL_GRUND[self.drei_d]
        self.update()
        self.trenner.update()
        self.teil_merken()

    def teil_setzen(self, werte):
        try:
            a, b = float(werte[0]), float(werte[1])
        except (TypeError, ValueError, IndexError, KeyError):
            a, b = self.TEIL_GRUND[False], self.TEIL_GRUND[True]
        self.teil = {False: min(0.9, max(0.05, a)), True: min(0.9, max(0.05, b))}
        self.update()
        self.trenner.update()

    def palette_setzen(self, lut):
        self.lut = list(lut)
        self.lut_np = np.array(self.lut, dtype=np.uint32) if np is not None else None
        self._wf_cache = None
        self._netz_bild = None
        self.update()

    def kurve_setzen(self, farbe):
        self.kurve = farbe
        self.update()

    def tempo_setzen(self, schl):
        i = self.w_tempo.findData(schl)
        if i < 0:
            i, schl = 0, self.TEMPI[0][0]
        self.tempo = schl
        self.w_tempo.setCurrentIndex(i)
        self._tempo_neu()

    def _tempo_neu(self):
        pass

    def _tempo_gewaehlt(self, i):
        self.tempo_setzen(self.w_tempo.itemData(i))
        self.tempoGewaehlt.emit(self.tempo)

    def je_s(self):
        return dict((k, r) for k, _, r in self.TEMPI).get(self.tempo, 0.0)

    # ----- Lage der Knöpfe -----
    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.knoepfe_setzen()

    def _wahl_unten(self):
        """Auswahllisten unten rechts, von rechts nach links."""
        return [self.w_tempo]

    def knoepfe_setzen(self):
        w, h = self.width(), self.height()
        x = w - self.rechts_frei
        links = self.k_ref.x() + self.k_ref.width() + 6
        for b, abstand in ((self.k_farbe, 0), (self.k_ansicht[True], 6), (self.k_ansicht[False], 0)):
            x -= b.width() + abstand
            b.move(x, 4)
            b.setVisible(x >= links)
            b.raise_()
        self.k_ref.raise_()
        x = w - 6
        for wl in self._wahl_unten():
            x -= wl.width()
            wl.move(x, h - 24)
            wl.setVisible(x >= 150 and h >= 90)
            wl.raise_()
            x -= 6
        unten, oben = self._kurve_grenzen(h, self.drei_d)
        self.trenner.setGeometry(0, unten - 3, TrennRegler.BREITE, oben - unten + self.SKALA_H + 6)
        self.trenner.setVisible(h >= 120)
        self.trenner.raise_()

    # ----- Zeilen -----
    def _reihe(self, farbe, n=1, weich=False, amp=None):
        """Neue Zeile(n) oben einfügen: farbe für den Wasserfall (0 … 255), amp die Amplitude in dB über dem
        Rauschen (für das 3D – genau die Werte der Kurve, nicht abgeschnitten). weich: füllt eine Messung mehrere
        Zeilen (das Funkgerät liefert langsamer, als das Bild läuft), gehen die Zeilen gleichmäßig ineinander über."""
        if self.hist is None:
            self.hist = np.zeros((self.ZEILEN, self.PUNKTE), dtype=np.uint8)
        if self.amp is None:
            self.amp = np.zeros((self.ZEILEN, self.PUNKTE), dtype=np.float32)
        if amp is None:
            amp = (np.asarray(farbe, np.float32) - self.FARB_NULL) / max(0.5, self.farb_je_db())
        n = max(1, min(n, self.ZEILEN))
        weich = weich and n > 1 and self.reihen
        vorher = self.hist[0].astype(np.float32) if weich else None
        vorher_a = self.amp[0].copy() if weich else None
        self.hist[n:] = self.hist[:-n]
        self.amp[n:] = self.amp[:-n]
        if not weich:
            self.hist[:n] = farbe
            self.amp[:n] = amp
        else:
            neu = np.asarray(farbe, np.float32)
            neu_a = np.asarray(amp, np.float32)
            for k in range(n):                       # k = 0: die neueste Zeile oben
                t = 1.0 - k / float(n)
                self.hist[k] = np.clip(vorher + (neu - vorher) * t + 0.5, 0, 255).astype(np.uint8)
                self.amp[k] = vorher_a + (neu_a - vorher_a) * t
        self.reihen += n

    def leeren_bild(self):
        self.hist = None
        self.amp = None
        self._spitze3d = None
        self.mittel = None
        self.grund = None
        self._wf_cache = None
        self._netz_bild = None
        self.update()

    # ----- Umrechnen (Unterklassen) -----
    def x_von(self, f):
        return 0.0

    def f_von_x(self, x):
        return 0.0

    def _kurve_grund(self):
        return self.grund

    # ----- räumliches Spektrum (wie in der CW-Konsole) -----
    def farb_je_db(self):
        """Farbstufen je dB über dem Rauschen (Band wie die CW-Konsole: 5 je Scope-Stufe)."""
        return 5.0 * self.je_db

    def zeilen_je_s(self):
        """Zeilen je Sekunde im Wasserfall (gewähltes Tempo, sonst gemessen)."""
        return self.je_s() or getattr(self, "_rate", 0.0) or 5.0

    def _zeilen_3d(self):
        """So viele Zeilen stehen im räumlichen Spektrum hintereinander (Band 160 wie die CW-Konsole, Ton 120):
        viele schmale Zeilen geben die feine, gerippte Fläche – wenige breite sähen glatt aus."""
        if not (self.drei_d and np is not None and self.hist is not None):
            return 0
        return max(0, min(self.TIEFE_NETZ, self.reihen))

    def _netz_quelle(self, n):
        """Amplituden für das räumliche Spektrum (hinten → vorn, dB über dem Rauschen) und die Farbzeilen, die vorn
        nach unten kippen: die neueste Zeile steht vorn, direkt über der neuesten Zeile des Wasserfalls."""
        return self.amp[:n][::-1], self.hist[0:3]

    def _wf_versatz(self, drei_d):
        """Der Wasserfall beginnt immer mit der neuesten Zeile – kein Warten, bis Zeilen durch das 3D gelaufen sind."""
        return 0

    def _verlauf_3d(self):
        if self._verlauf_np is None:
            st = np.linspace(0.0, 1.2, 256)
            pos = np.array([v[0] for v in self.VERLAUF_3D])
            rgb = np.array([v[1] for v in self.VERLAUF_3D], np.float32)
            self._verlauf_np = np.stack([np.interp(st, pos, rgb[:, k]) for k in range(3)], axis=1).astype(np.float32)
        return self._verlauf_np

    def _netz_3d(self, p, w, h):
        """Räumliches Spektrum als Höhenfeld, flach von vorn gesehen und perspektivisch gezeichnet: jede Zeitzeile
        ist ein Streifen der Fläche; nach hinten rücken die Zeilen zum Horizont zusammen. Die Fläche ist plan
        und weißblau gerippt, Signale stehen als Grate darauf (Farbe nach der Höhe: Grün am Fuß, Gelb, Orange, Rot
        am Kamm). Vorn kippt die vorderste Zeile in einem tiefblauen Band nach unten in den Wasserfall.
        Gerastert nach dem Horizont-Verfahren: jeder Bildpunkt wird höchstens einmal berechnet."""
        P = self.PUNKTE
        n = self._zeilen_3d()
        if n < 3 or w < 16 or h < 24:
            return
        glatt, vorne = self._netz_quelle(n)
        glatt = glatt.astype(np.float32)                          # dB über dem Rauschen – wie die Kurve
        grund = float(np.median(glatt))
        streu = float(np.median(np.abs(glatt - grund))) * 1.4826 + 0.3
        ab = grund + max(2.0 * streu, 2.0)                       # darunter: Rauschen (nur feines Relief)
        # Höhe der Skala: das stärkste Signal der letzten Zeilen (mindestens 15 dB über der Schwelle). Sie wächst
        # sofort mit und geht langsam zurück – ein starkes Signal wird nie abgeschnitten, es bleibt eine Glocke.
        ziel = max(ab + 15.0, float(np.percentile(glatt, 99.9)))
        if self._spitze3d is None or ziel > self._spitze3d:
            self._spitze3d = ziel
        else:
            self._spitze3d = 0.97 * self._spitze3d + 0.03 * ziel
        spitze = self._spitze3d
        hoehe = np.clip((glatt - ab) / max(3.0, spitze - ab), 0.0, 1.0)      # linear in dB wie die Kurve
        # Das Rauschen als feines Relief (kleine Hügel und Mulden, höchstens 6 % der Höhe): die Fläche ist nicht
        # glatt, sondern lebt wie ein echtes Spektrum. Die Farbe der Grate richtet sich nur nach den Signalen.
        relief = (np.clip((glatt - grund) / (2.5 * streu + 0.5), -1.0, 1.0) + 1.0) * 0.03
        geo = np.maximum(hoehe, relief)
        k = 6
        summe = np.cumsum(np.vstack([np.zeros((1, P), np.float32), glatt]), axis=0)
        oben = np.minimum(np.arange(n) + k, n)
        zeitmittel = (summe[oben] - summe[np.arange(n)]) / (oben - np.arange(n))[:, None]
        rausch = np.clip((zeitmittel - grund) / (0.8 * streu + 0.6), -1.0, 1.0)
        band = max(6, int(round(h * 0.17)))
        y_vorn = h - band
        y_hint = h * 0.36
        hf = (y_vorn - h * 0.04) * 0.62
        tief = 1.0 - np.arange(n, dtype=np.float32) / float(n - 1)
        sx = 1.0 / (1.0 + (1.0 / 0.72 - 1.0) * tief)
        y_h = (y_hint - y_vorn * 0.72) / (1.0 - 0.72)
        yb = y_h + (y_vorn - y_h) * sx
        hpx = hf * sx
        cx = w * 0.5
        xs = np.arange(w, dtype=np.float32) + 0.5
        spal = ((cx + (xs[None, :] - cx) / sx[:, None]) / w * P - 0.5)
        innen = (spal >= -0.5) & (spal <= P - 0.5)
        spal = np.clip(spal, 0.0, P - 1.0)
        i0 = spal.astype(np.int32)
        i1 = np.minimum(i0 + 1, P - 1)
        f = spal - i0
        zi = np.arange(n)[:, None]
        hv = geo[zi, i0] * (1.0 - f) + geo[zi, i1] * f            # Form (mit Relief)
        hs = hoehe[zi, i0] * (1.0 - f) + hoehe[zi, i1] * f        # Signal (für die Farbe)
        rn = rausch[zi, i0] * (1.0 - f) + rausch[zi, i1] * f
        top = yb[:, None] - hv * hpx[:, None]
        ti = np.maximum(np.floor(top + 0.5), 0.0).astype(np.int32)
        y0 = int(y_vorn)
        ti = np.where(innen, ti, y0)
        tv = ti[::-1]
        hor = np.minimum.accumulate(np.vstack([np.full((1, w), y0, np.int32), tv]), axis=0)[:-1]
        lang = np.maximum(hor - tv, 0)
        jj, xx = np.nonzero(lang)
        bild = np.zeros((h, w), np.uint32)
        if jj.size:
            ls = lang[jj, xx]
            von = tv[jj, xx]
            anf = np.cumsum(ls) - ls
            j = np.repeat(jj, ls)
            x = np.repeat(xx, ls)
            y = np.repeat(von, ls) + (np.arange(int(ls.sum())) - np.repeat(anf, ls))
            z = n - 1 - j
            hk = hs[z, x]
            hp = (yb[z] - y) / hpx[z]
            unter = y - top[z, x]
            d = tief[z]
            verlauf = self._verlauf_3d()
            xl = np.maximum(x - 1, 0)
            xr = np.minimum(x + 1, w - 1)
            neig = (hv[z, xr] - hv[z, xl]) * hpx[z] * 0.5
            licht = np.clip(0.55 + 0.25 * neig, 0.15, 1.0)
            r_ = np.maximum(rn[z, x], -0.6)
            kante = (unter < 1.0).astype(np.float32)
            fl = np.empty((y.size, 3), np.float32)
            fl[:, 0] = 92.0 + 30.0 * r_ + 22.0 * kante - 45.0 * d
            fl[:, 1] = 140.0 + 24.0 * r_ + 18.0 * kante - 35.0 * d
            fl[:, 2] = 232.0 + 10.0 * r_ + 8.0 * kante - 14.0 * d
            fl *= (0.78 + 0.40 * licht)[:, None]                  # Licht auf dem Relief: Hänge hell, Mulden dunkler
            stufe_k = np.clip(hk * (255.0 / 1.2), 0, 255).astype(np.int32)
            stufe_p = np.clip(np.minimum(hp, 1.0) * (255.0 / 1.2), 0, 255).astype(np.int32)
            kamm = verlauf[stufe_p] * 0.6 + verlauf[stufe_k] * 0.4
            weiss = np.clip(0.10 + 0.42 * licht - 0.45 * np.clip(0.06 - hp, 0.0, 0.06) / 0.06, 0.0, 0.62)
            flanke = verlauf[stufe_p] * (1.0 - weiss)[:, None] + np.array([245.0, 240.0, 236.0], np.float32) * weiss[:, None]
            flanke *= (0.70 + 0.30 * licht)[:, None]
            flanke *= (1.0 - 0.16 * (z % 2))[:, None]
            dicke = 0.8 + 1.0 * (1.0 - d)
            amkamm = (np.clip(1.0 - unter / dicke, 0.0, 1.0) * np.clip(0.55 + 0.65 * hk, 0.0, 1.0))[:, None]
            grat = kamm * amkamm + flanke * (1.0 - amkamm)
            mass = np.clip((hk - 0.005) / 0.04, 0.0, 1.0)[:, None]
            farbe = np.clip(fl * (1.0 - mass) + grat * mass, 0, 255).astype(np.uint32)
            bild[y, x] = (np.uint32(0xff000000) | (farbe[:, 0] << 16) | (farbe[:, 1] << 8) | farbe[:, 2])
        if band > 0 and h - y0 > 0:
            vorne = vorne.max(axis=0)
            spv = np.clip((xs / w * P - 0.5).astype(np.int32), 0, P - 1)
            c = self.lut_np[vorne[spv]]
            rgb = np.stack([(c >> 16) & 255, (c >> 8) & 255, c & 255], axis=1).astype(np.float32)
            stark = np.clip((vorne[spv].astype(np.float32) - self.FARB_NULL - 15.0) / 60.0, 0.0, 1.0)[:, None]
            blau = np.array([18.0, 60.0, 215.0], np.float32)
            rgb = blau * (1.0 - stark) + rgb * stark
            yy = np.arange(h - y0, dtype=np.float32)[:, None, None] / max(1, h - y0 - 1)
            stufen = rgb[None, :, :] * (1.0 - 0.35 * yy)
            stufen[0] = np.minimum(255.0, stufen[0] * 0.5 + 120.0)
            fb = np.clip(stufen, 0, 255).astype(np.uint32)
            bild[y0:h] = np.uint32(0xff000000) | (fb[..., 0] << 16) | (fb[..., 1] << 8) | fb[..., 2]
        self._netz_puffer = bild
        p.drawImage(0, 0, QImage(self._netz_puffer.data, w, h, w * 4, QImage.Format_ARGB32_Premultiplied))
        if h >= 60:
            p.save()
            p.fillRect(QRectF(0, 0, 40, h), QColor(2, 7, 11, 150))
            kl = QFont(p.font())
            kl.setPointSizeF(7.0)
            p.setFont(kl)
            schritt = 5 if spitze - grund <= 30 else 10
            for db in range(0, int(spitze - grund) + 1, schritt):
                hh = float(np.clip((grund + db - ab) / max(3.0, spitze - ab), 0.0, 1.0))
                if db and hh < 0.08:
                    continue                                    # unter der Schwelle: steht noch flach
                yt = y_vorn - hh * hf
                if yt < 30:                                     # oben steht der Knopf REF
                    continue
                p.setPen(QColor(160, 190, 215))
                p.drawText(QRectF(12, yt - 7, 25, 14), Qt.AlignRight | Qt.AlignVCenter, ("%+d" % db) if db else "0")
            p.restore()

    # ----- Malen -----
    def _ohne_bild(self):
        """Text statt Bild (keine Daten) – oder None."""
        return None

    def _farbskala(self, p, w, y_wf, hw):
        """Rechts im Wasserfall: wie weit ein Signal über dem Rauschen liegt (dB)."""
        hb = min(hw - 56, 150)                                  # unten stehen TEMPO und SPAN/BIS
        if hb < 60 or w < 480:
            return
        x0, y0 = w - 52, y_wf + 22
        for i in range(hb):
            v = int(255 - 255.0 * i / max(1, hb - 1))
            p.fillRect(x0, y0 + i, 10, 1, QColor.fromRgb(int(self.lut[v])))
        p.setPen(QColor(155, 200, 230))
        p.setBrush(Qt.NoBrush)
        p.drawRect(x0, y0, 10, hb)
        for db in (20, 15, 10, 5, 0):
            v = self.FARB_NULL + db * self.farb_je_db()
            if v > 255:
                continue
            y = int(y0 + (255 - v) / 255.0 * (hb - 1))
            t = ("+%g" % db) if db else "0"
            p.setPen(QColor(0, 0, 0, 200))
            p.drawText(QRectF(x0 + 15, y - 6, 36, 12), Qt.AlignLeft | Qt.AlignVCenter, t)
            p.setPen(QColor("#dff4ff"))
            p.drawText(QRectF(x0 + 14, y - 7, 36, 12), Qt.AlignLeft | Qt.AlignVCenter, t)
        p.setPen(QColor(155, 200, 230))
        p.drawText(QRectF(x0 - 4, y0 - 15, 60, 13), Qt.AlignLeft | Qt.AlignVCenter, "dB")

    def _wasserfall_bild(self, ab3, n):
        schl = (self.reihen, id(self.lut_np), ab3, n)
        if self._wf_cache is None or self._wf_cache[0] != schl:
            rgb = self.lut_np[self.hist[ab3:ab3 + n]]
            self._wf_cache = (schl, QImage(rgb.tobytes(), self.PUNKTE, n, self.PUNKTE * 4, QImage.Format_RGB32))
        return self._wf_cache[1]

    def paintEvent(self, _e):
        p = QPainter(self)
        w, h = self.width(), self.height()
        p.fillRect(0, 0, w, h, QColor("#02070b"))
        klein = QFont(self.font())
        klein.setPointSizeF(8.0)
        p.setFont(klein)
        text = self._ohne_bild()
        if text or np is None or self.hist is None or self.mittel is None:
            if np is None:
                text = _t("Für den neuen Wasserfall fehlt numpy (Installieren.bat noch einmal ausführen).")
            p.setPen(QColor("#dce8f7"))
            gross = QFont(self.font())
            gross.setPointSizeF(10.0)
            p.setFont(gross)
            p.drawText(QRectF(20, 30, w - 40, h - 60), Qt.AlignCenter | Qt.TextWordWrap, text or "")
            if self.hinweis:
                p.setFont(klein)
                self._hinweis_malen(p, w)
            p.end()
            if self.bild_da:
                self.bild_da = False
                self.trenner.update()
            return
        if not self.bild_da:
            self.bild_da = True
            self.trenner.update()
        drei_d = self.drei_d
        h_kurve = self.h_kurve(h, drei_d)
        y_skala = h_kurve
        y_wf = h_kurve + self.SKALA_H
        P = self.PUNKTE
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
            m, g = self.mittel, self._kurve_grund()
            unten, oben = g - 6.0, g + 70.0
            ys = np.clip(h_kurve - 2 - (m - unten) / (oben - unten) * (h_kurve - 6), 2.0, float(h_kurve))
            xs = (np.arange(P) + 0.5) * w / float(P)
            linie = [QPointF(float(xs[i]), float(ys[i])) for i in range(P)]
            fl = QColor(self.kurve)
            fl.setAlpha(60)
            p.setRenderHint(QPainter.Antialiasing, True)
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(fl))
            p.drawPolygon(QPolygonF([QPointF(0, h_kurve)] + linie + [QPointF(w, h_kurve)]))
            p.setPen(QPen(QColor(self.kurve), 1.2))
            p.drawPolyline(QPolygonF(linie))
            p.setRenderHint(QPainter.Antialiasing, False)
        hw = h - y_wf
        self._geo = (h_kurve, y_skala, y_wf, hw, 0, 0)
        if hw > 4:
            ab3 = self._wf_versatz(drei_d)
            n = min(self.ZEILEN - ab3, self._wf_zeilen(hw))
            # Ton weich gezeichnet (keine Klötzchen, keine verlorenen Zeilen); das Band scharf wie in der CW-Konsole
            p.setRenderHint(QPainter.SmoothPixmapTransform, self.WEICH)
            p.drawImage(QRectF(0, y_wf, w, hw), self._wasserfall_bild(ab3, n), QRectF(0, 0, P, n))
            p.setRenderHint(QPainter.SmoothPixmapTransform, False)
            self._geo = (h_kurve, y_skala, y_wf, hw, n, ab3)
            p.save()
            p.setClipRect(0, y_wf, w, hw)
            self._wasserfall_beschriften(p, w, y_wf, hw, n, ab3)
            self._farbskala(p, w, y_wf, hw)
            p.restore()
        p.fillRect(0, y_skala, w, self.SKALA_H, QColor("#0a1724"))
        self._skala(p, w, h, h_kurve, y_skala)
        if drei_d:
            self._ueber_3d(p, w, h_kurve)
        self._marken(p, w, h, h_kurve, y_skala, y_wf)
        if self.hinweis:
            self._hinweis_malen(p, w)
        t = self._ecke()
        if t:
            br = p.fontMetrics().horizontalAdvance(t) + 10
            p.fillRect(QRectF(4, h - 20, br, 16), QColor(0, 0, 0, 150))
            p.setPen(QColor("#8fb0c8"))
            p.drawText(QRectF(4, h - 20, br, 16), Qt.AlignCenter, t)
        p.end()

    # ----- Stationen: Schilder mit Rufzeichen, Fahne und Land (Ton und Band) -----
    RANG = {"me": 0, "dxe": 1, "land": 2, "cq": 3, "other": 4}       # im Band-Spektrum: die wichtigsten zuerst

    def _station_merken(self, t_ms, f, call, kat, land, fahne):
        """Eine dekodierte Station für die Schilder merken; was aus dem Bild gelaufen ist, entfällt. Das gilt auch,
        solange dieses Bild gar nicht läuft (z. B. der Ton-Wasserfall, während das Band-Spektrum gezeigt wird)."""
        self.calls = [c for c in self.calls if not (c[2] == call and c[0] == t_ms)] + [(t_ms, f, call, kat, land, fahne)]
        grenze = t_ms - 400000                                     # so weit reicht kein Wasserfall zurück
        if self.zeiten:
            grenze = max(grenze, self.zeiten[-1] - 15000)
        self.calls = [c for c in self.calls if c[0] >= grenze]
        self.update()

    def _zeile_fuer(self, t_ms):
        if not self.zeiten or t_ms < self.zeiten[-1]:
            return None
        for i, t in enumerate(self.zeiten):
            if t <= t_ms:
                return i
        return None

    def _y_zeile(self, i):
        """Bildzeile i (0 = neueste) → y im Wasserfall, None wenn nicht zu sehen."""
        h_kurve, y_skala, y_wf, hw, n, ab3 = self._geo
        if i is None or n <= 0 or i < ab3 or i - ab3 >= n:
            return None
        return y_wf + (i - ab3) * hw / float(n)

    def schild_bei(self, pos):
        for r, call, df in reversed(self._schilder):
            if r.contains(pos):
                return call, df
        return None

    def _rufzeichen_malen(self, p, w, y_wf, hw, y_von=None, x_von=None, dicht=False, mit_land=True, max_px=None,
                          rand=None):
        """Schilder mit Rufzeichen, Fahne und Land. y_von(t): wo die Schilder einer Periode beginnen (sonst unter
        ihrer Periodenlinie im Wasserfall); unten ist bei y_wf + hw Schluss.
        dicht (Band-Spektrum, dort liegen alle Stationen auf wenigen Bildpunkten): die wichtigsten zuerst – ruft mich,
        DX-Expedition, neues Land, CQ, übrige –, Stationen außerhalb des gezeigten Bereichs entfallen, und je Periode
        werden nur so viele Reihen gestapelt, wie in max_px Bildpunkte passen. mit_land: Land hinter dem Rufzeichen.
        rand (links, rechts): so viel Platz bleibt am Bildrand frei – ein Schild am Rand rückt ganz ins Bild."""
        farben = {"me": (QColor("#e11d2a"), QColor("#ffffff")), "dxe": (QColor("#b91c1c"), QColor("#ffffff")),
                  "land": (QColor("#facc15"), QColor("#000000")), "cq": (QColor("#4ade80"), QColor("#000000")),
                  "other": (QColor("#cbd5e1"), QColor("#000000"))}
        fett = QFont("Segoe UI", 8, QFont.Bold)
        duenn = QFont("Segoe UI", 8)
        p.setFont(fett)
        fm = p.fontMetrics()
        fm_land = QFontMetrics(duenn)
        h = fm.height() + 2
        fh = h - 4
        fb = int(round(fh * 4 / 3))
        max_reihen = None if max_px is None else max(1, int(max_px // (h + 1)))
        perioden = {}
        for c in self.calls:
            perioden.setdefault(c[0], []).append(c)
        for t, liste in perioden.items():
            y0 = y_von(t) if y_von is not None else self._y_zeile(self._zeile_fuer(t))
            if y0 is None:
                continue
            reihen = []
            folge = sorted(liste, key=(lambda c: (self.RANG.get(c[3], 4), c[1])) if dicht else (lambda c: c[1]))
            for _, df, call, kat, land, fahne in folge:
                if not self.land_an:
                    land, fahne = "", None
                if not mit_land:
                    land = ""
                if fahne is not None and fahne.isNull():
                    fahne = None
                b_call = fm.horizontalAdvance(call)
                b = b_call + 8 + ((fb + 4) if fahne is not None else 0) + ((fm_land.horizontalAdvance(land) + 5) if land else 0)
                if dicht and not 0 <= self.x_von(df + 25) <= w:
                    continue                                       # das Signal liegt außerhalb des gezeigten Bereichs
                x = int((x_von or self.x_von)(df + 25)) - b // 2
                if rand is not None:
                    x = max(rand[0], min(x, w - rand[1] - b))
                r = 0
                while r < len(reihen) and any(x < xe + 2 and x + b > xa - 2 for xa, xe in reihen[r]):
                    r += 1
                if max_reihen is not None and r >= max_reihen:
                    continue
                if r == len(reihen):
                    reihen.append([])
                reihen[r].append((x, x + b))
                y = int(y0) + 2 + r * (h + 1)
                if y + h > y_wf + hw:
                    continue
                bg, fg = farben.get(kat, farben["other"])
                p.setPen(Qt.NoPen)
                p.setBrush(bg)
                p.drawRect(x, y, b, h)
                xx = x + 4
                if fahne is not None:
                    ziel = QRect(xx, y + 2, fb, fh)
                    p.drawImage(ziel, fahne)
                    p.setPen(QPen(QColor(0, 0, 0, 90), 1))
                    p.setBrush(Qt.NoBrush)
                    p.drawRect(ziel.adjusted(0, 0, -1, -1))
                    xx += fb + 4
                p.setPen(fg)
                p.setFont(fett)
                p.drawText(QRect(xx, y, b_call, h), Qt.AlignVCenter | Qt.AlignLeft, call)
                if land:
                    p.setFont(duenn)
                    p.drawText(QRect(xx + b_call + 5, y, x + b - (xx + b_call + 5), h), Qt.AlignVCenter | Qt.AlignLeft, land)
                    p.setFont(fett)
                self._schilder.append((QRect(x, y, b, h), call, int(df)))
        p.setFont(QFont(self.font().family(), 8))

    def _rufzeichen_3d(self, p, w, h_kurve, **wie):
        """3D: die Rufzeichen der zuletzt dekodierten Periode stehen oben über den Graten (mit Fahne und Land)."""
        if not self.rufzeichen_an or not self.calls or not self.zeiten:
            return
        neu = max(c[0] for c in self.calls)
        if self.zeiten[0] - neu > 2 * max(1000, self.periode_ms):
            return                                                 # zu alt: nichts mehr anzeigen
        p.save()
        p.setClipRect(0, 28, w, max(0, h_kurve - 30))
        cx = w * 0.5                                               # hinten (am Horizont) ist die Fläche schmaler
        self._rufzeichen_malen(p, w, 0, h_kurve - 2, y_von=lambda t: 30 if t == neu else None,
                               x_von=lambda f: cx + (self.x_von(f) - cx) * 0.72, **wie)
        p.restore()

    def _hinweis_malen(self, p, w):
        fm = p.fontMetrics()
        br = min(w - 20, fm.horizontalAdvance(self.hinweis) + 20)
        r = QRectF((w - br) / 2.0, 30, br, 22)
        p.fillRect(r, QColor(60, 45, 0, 225))
        p.setPen(QColor("#ffd24d"))
        p.setBrush(Qt.NoBrush)
        p.drawRect(r)
        p.drawText(r, Qt.AlignCenter, fm.elidedText(self.hinweis, Qt.ElideRight, int(br) - 12))

    def _wasserfall_beschriften(self, p, w, y_wf, hw, n, ab3):
        pass

    def _ueber_3d(self, p, w, h_kurve):
        pass

    def _wf_zeilen(self, hw):
        """So viele Zeilen zeigt der Wasserfall auf hw Bildpunkten."""
        return min(self.ZEILEN_WF, max(1, hw))

    def _skala(self, p, w, h, h_kurve, y_skala):
        pass

    def _marken(self, p, w, h, h_kurve, y_skala, y_wf):
        pass

    def _ecke(self):
        return ""

    def mouseMoveEvent(self, e):
        self._maus = e.x()
        self.update()

    def leaveEvent(self, e):
        self._maus = -1
        self.update()
        super().leaveEvent(e)


# ---------------------------------------------------------------------------
# TON: der Ton aus der Soundkarte
# ---------------------------------------------------------------------------
class TonBild(Bild):
    """Ton-Wasserfall. Für ein ruhiges, sauberes Bild:
    - je Zeile werden mehrere FFTs gemittelt (alle 50 ms eine, 8192 Werte, Hann-Fenster) – das Rauschen wird glatt;
    - jede Zeile bekommt ihren eigenen Rauschboden, gemessen über die Breite (unteres Fünftel je 150 Hz, wie
      „Abflachen“ in WSJT-X): kein Streifen nach dem Senden. Abgeflacht wird nur der Durchlass des Empfängers,
      außerhalb der Filterkanten bleibt das Bild dunkel (siehe _boden);
    - Farbe: das Rauschen liegt dunkel auf Stufe 40, jedes dB darüber 8 Stufen – Signale leuchten heraus;
    - REF ist nur noch die Helligkeit (± dB); AUTO = 0 dB."""
    TIEFE_NETZ = 120               # räumlich: 120 Zeilen (24 s bei TEMPO mittel)
    FARB_NULL = 40.0               # Farbstufe des Rauschens: dunkel
    FARB_JE_DB = 8.0               # Farbstufen je dB über dem Rauschen
    rxClicked = pyqtSignal(int)
    txClicked = pyqtSignal(int)
    rufzeichenDoppelklick = pyqtSignal(str, int)
    bisGewaehlt = pyqtSignal(int)
    N, HOP, RATE = 8192, 600, 12000              # 8192 Werte (1,46 Hz je Bin), eine Rechnung je 50 ms

    def __init__(self, parent=None):
        super().__init__(1536, 600, TEMPI_TON, parent)
        self.fstart, self.fbis = 0, 3000
        self.buf = np.zeros(0, np.float32) if np is not None else None
        self.win = np.hanning(self.N).astype(np.float32) if np is not None else None
        self._summe = None
        self._anzahl = 0
        self._lang = None                        # Leistung je Bin, über etwa 45 s gemittelt (Knopf „Frei“)
        self.ref = 0.0                           # Helligkeit in dB (nur ohne AUTO)
        self.ref_auto = True
        self.rx, self.tx = 1500, 1500
        self.balken = True
        self.periode_ms = 15000
        self.zeiten = deque()                    # Zeit (ms) jeder Zeile, Zeile 0 = neueste
        self.linien = []                         # Beginn der Perioden (ms)
        self._letzte_per = None
        self.calls = []                          # (t_ms, Frequenz, Rufzeichen, Art, Land, Fahne)
        self._schilder = []
        self.zeitstempel = 2                     # 0 aus, 1 links, 2 rechts
        self.band = ""
        self.rufzeichen_an = True
        self.land_an = True
        self.w_bis = wahl(self, 132)
        for hz in BREITEN:
            self.w_bis.addItem(_t("BIS %s kHz") % _komma("%g" % (hz / 1000.0)), hz)
        self.w_bis.setToolTip("Bis zu welcher Frequenz der Wasserfall reicht (gilt auch für den Wasserfall aus WSJT-X).")
        self.w_bis.activated.connect(lambda i: self.bisGewaehlt.emit(int(self.w_bis.itemData(i))))
        self.w_tempo.setToolTip("Wie schnell der Wasserfall läuft: langsam 2 Zeilen je Sekunde (lange Rückschau),\n"
                                "mittel 5, schnell 10.")
        self.setToolTip("")
        self._spalten()
        self.ref_knopf()

    def _wahl_unten(self):
        return [self.w_tempo, self.w_bis]

    def ref_knopf(self):
        self.k_ref.beschriften(self.ref, self.ref_auto, False)

    def bereich_setzen(self, fstart, fbis):
        fstart, fbis = int(max(0, fstart)), int(fbis)
        if fbis <= fstart + 200:
            fbis = fstart + 3000
        i = self.w_bis.findData(fbis)
        self.w_bis.setCurrentIndex(i)
        if (fstart, fbis) == (self.fstart, self.fbis):
            return
        self.fstart, self.fbis = fstart, fbis
        self._spalten()
        self.leeren()

    def _spalten(self):
        """Welche FFT-Bins in welche Bildspalte fallen (der stärkste zählt)."""
        if np is None:
            return
        hz_bin = self.RATE / float(self.N)
        kanten = self.fstart + np.arange(self.PUNKTE + 1) * (self.fbis - self.fstart) / float(self.PUNKTE)
        k0 = np.clip(np.floor(kanten[:-1] / hz_bin).astype(np.int64), 0, self.N // 2)
        self._k0 = np.maximum.accumulate(k0)
        self._kmax = int(min(self.N // 2 + 1, max(self._k0[-1] + 1, np.ceil(kanten[-1] / hz_bin))))

    def _tempo_neu(self):
        self._summe = None
        self._anzahl = 0

    def _je_zeile(self):
        """So viele Rechnungen (je 50 ms) werden zu einer Zeile gemittelt."""
        je_s = self.je_s() or 5.0
        return max(1, int(round(self.RATE / float(self.HOP) / je_s)))

    def farb_je_db(self):
        return self.FARB_JE_DB

    def ref_setzen(self, wert=None, auto=None):
        """REF im Ton-Wasserfall: Helligkeit ± dB auf den Rauschboden, den jede Zeile selbst misst. AUTO: 0 dB."""
        if auto is not None:
            self.ref_auto = bool(auto)
        if wert is not None:
            self.ref_auto = False
            self.ref = max(-20.0, min(20.0, round(float(wert) * 2.0) / 2.0))
        self.ref_knopf()
        self._wf_cache = None
        self.update()

    def _versatz_db(self):
        return 0.0 if self.ref_auto else float(self.ref)

    def samples(self, pcm, t_ms):
        if np is None:
            return
        x = np.asarray(pcm, dtype=np.float32) / 32768.0
        self.buf = np.concatenate([self.buf, x]) if self.buf.size else x
        neu = False
        a = self.HOP / float(self.RATE) / 45.0
        while self.buf.size >= self.N:
            seg = self.buf[:self.N]
            self.buf = self.buf[self.HOP:]
            sp = np.abs(np.fft.rfft(seg * self.win)) ** 2
            self._lang = sp.copy() if self._lang is None else (1 - a) * self._lang + a * sp
            self._summe = sp if self._summe is None else self._summe + sp
            self._anzahl += 1
            if self._anzahl >= self._je_zeile():
                spek = self._summe / self._anzahl
                self._summe, self._anzahl = None, 0
                self._zeile(spek, t_ms)
                neu = True
        if self.buf.size > self.N * 4:
            self.buf = self.buf[-self.N:].copy()
        if neu:
            self.update()

    RAND_AB, RAND_BIS = 1.5, 8.0   # dB unter dem Rauschen im Durchlass: bis RAND_AB abflachen, ab RAND_BIS nicht mehr
    KERN = (300.0, 2400.0)         # Hz: hier liegt bei jedem üblichen SSB-Filter der Durchlass

    def _boden(self, db):
        """Rauschboden je Spalte (dB): unteres Fünftel in Abschnitten von etwa 150 Hz, dazwischen gerade
        verbunden, dazu der Abstand zum Median – so liegt das Rauschen im Durchlass des Empfängers überall gleich.

        Abgeflacht wird nur der Durchlass. Wo ein Abschnitt deutlich unter dessen Rauschen liegt (jenseits der
        Filterkante, unter dem Hochpass am Tonanfang), gilt das Rauschen des Durchlasses als Boden: dort bleibt das
        Bild dunkel, und die Kante ist als Kante zu sehen. Folgte der Boden dem steilen Abfall, läge er an der Kante
        zu tief – die Kante leuchtete wie ein starkes Signal, und der leere Bereich dahinter sähe aus wie Empfang."""
        P = len(db)
        hz_spalte = (self.fbis - self.fstart) / float(P)
        seg = max(16, int(150.0 / max(0.1, hz_spalte)))
        n = max(2, P // seg)
        teile = np.array_split(db, n)
        werte = np.array([np.percentile(t, 20) for t in teile], np.float32)
        grenzen = np.cumsum([0] + [len(t) for t in teile])
        mitten = ((grenzen[:-1] + grenzen[1:]) / 2.0).astype(np.float32)
        f_mitte = self.fstart + mitten * hz_spalte
        kern = werte[(f_mitte >= self.KERN[0]) & (f_mitte <= self.KERN[1])]
        if len(kern) < 4:
            kern = werte
        bezug = float(np.percentile(kern, 30))                  # Rauschen im Durchlass, breite Signale zählen nicht
        tiefer = np.maximum(bezug - werte, 0.0)
        k = np.clip((tiefer - self.RAND_AB) / (self.RAND_BIS - self.RAND_AB), 0.0, 1.0)
        spalten = np.arange(P)
        boden = np.interp(spalten, mitten, werte + k * tiefer).astype(np.float32)
        drin = np.interp(spalten, mitten, k) < 0.5              # Spalten im Durchlass
        if int(drin.sum()) < P // 10:
            drin = np.ones(P, bool)
        return boden + float(np.median((db - boden)[drin]))

    def _zeile(self, spek, t_ms):
        lin = spek[:self._kmax]
        enden = np.append(self._k0[1:], self._kmax)
        anzahl = np.maximum(enden - self._k0, 1)
        db = (10.0 * np.log10(np.add.reduceat(lin, self._k0) / anzahl + 1e-12)).astype(np.float32)
        ueber = db - self._boden(db)                               # dB über dem Rauschen dieser Zeile
        stufe = self.FARB_NULL + (ueber + self._versatz_db()) * self.FARB_JE_DB
        farbe = np.clip(stufe + 0.5, 0, 255).astype(np.uint8)
        u = ueber * 2.0                                            # Kurve: 2 Stufen je dB wie das Scope
        u[1:-1] = 0.25 * u[:-2] + 0.5 * u[1:-1] + 0.25 * u[2:]       # ruhige Kurve: Nachbarn etwas mitnehmen
        self.grund = 0.0
        self.mittel = u if self.mittel is None or len(self.mittel) != len(u) else 0.7 * self.mittel + 0.3 * u
        self._reihe(farbe, amp=ueber)
        self.zeiten.appendleft(t_ms)
        while len(self.zeiten) > self.ZEILEN:
            self.zeiten.pop()
        per = int(t_ms // max(1000, self.periode_ms))
        if self._letzte_per is not None and per != self._letzte_per:
            self.linien.append(per * self.periode_ms)
            self.linien = self.linien[-60:]
        self._letzte_per = per

    def belegung_db(self, f_von, f_bis, schritt=5):
        """Mittlere Belegung (dB, relativ) je Frequenz von f_von bis f_bis – wie beim Wasserfall aus WSJT-X
        (für den Knopf „Frei“). None ohne Daten."""
        if self._lang is None or np is None:
            return None
        hz_bin = self.RATE / float(self.N)
        db = 10 * np.log10(self._lang + 1e-12)
        f = np.arange(f_von, f_bis + 1, schritt)
        k = np.clip((f / hz_bin).astype(int), 0, len(db) - 1)
        return f, db[k] - float(np.median(db[int(200 / hz_bin):int(3000 / hz_bin)]))

    def _kurve_grund(self):
        return -2.0 * self._versatz_db()

    def _ueber_3d(self, p, w, h_kurve):
        self._rufzeichen_3d(p, w, h_kurve)

    def _wf_zeilen(self, hw):
        """Auch bei wenig Höhe immer mindestens drei Perioden (48 s) – mit ihren Rufzeichen."""
        return min(self.ZEILEN_WF, max(1, hw, int(48 * self.zeilen_je_s())))

    def leeren(self):
        self.leeren_bild()
        self.zeiten.clear()
        self.linien, self.calls = [], []
        self._summe, self._anzahl = None, 0

    # ----- Rufzeichen -----
    def rufzeichen(self, call, df, t_ms, kat, land="", fahne=None):
        self._station_merken(t_ms, df, call, kat, land, fahne)

    # ----- Umrechnen -----
    def hz_je_px(self):
        return (self.fbis - self.fstart) / float(max(1, self.width()))

    def x_von(self, f):
        return (f - self.fstart) / float(self.fbis - self.fstart) * self.width()

    def f_von_x(self, x):
        return self.fstart + x * self.hz_je_px()

    # ----- Malen -----
    def _ohne_bild(self):
        if self.hist is None or self.mittel is None:
            return _t("Warte auf den Ton aus der Soundkarte …")
        return None

    def _wasserfall_beschriften(self, p, w, y_wf, hw, n, ab3):
        fm = p.fontMetrics()
        for t in self.linien:
            y = self._y_zeile(self._zeile_fuer(t))
            if y is None:
                continue
            p.setPen(QPen(QColor(255, 255, 255, 120), 1))
            p.drawLine(0, int(y), w, int(y))
            if self.zeitstempel:
                text = time.strftime("%H:%M:%S", time.gmtime(t / 1000.0)) + ("   " + self.band if self.band else "")
                b = fm.horizontalAdvance(text) + 8
                x = TrennRegler.BREITE + 6 if self.zeitstempel == 1 else w - b - (64 if w >= 480 and hw >= 110 else 6)
                yy = int(y) + 13
                p.setPen(QColor(0, 0, 0, 200))
                p.drawText(x + 1, yy + 1, text)
                p.setPen(QColor(255, 255, 255))
                p.drawText(x, yy, text)
        self._schilder = []
        if self.rufzeichen_an:
            self._rufzeichen_malen(p, w, y_wf, hw)

    def _skala(self, p, w, h, h_kurve, y_skala):
        hz_px = self.hz_je_px()
        schritt = 500 if 500 / max(0.01, hz_px) >= 46 else 1000
        f = (int(self.fstart) // 100 + 1) * 100
        while f < self.fbis:
            x = int(self.x_von(f))
            gross = f % schritt == 0
            p.setPen(QColor("#1d5d78") if not gross else QColor("#4f8fb0"))
            p.drawLine(x, y_skala + self.SKALA_H - (9 if gross else 5), x, y_skala + self.SKALA_H)
            if gross:
                p.setPen(QColor(255, 255, 255, 22))
                p.drawLine(x, 0, x, h_kurve)
                if 20 < x < w - 20:
                    p.setPen(QColor("#dce8f7"))
                    p.drawText(QRectF(x - 30, y_skala + 2, 60, 13), Qt.AlignHCenter | Qt.AlignVCenter, str(f))
            f += 100
        # Rx (grün, oben) und Tx (rot, unten) wie in WSJT-X: Klammer über 50 Hz
        bw = 50.0 / max(0.01, hz_px)
        for freq, farbe, y, d in ((self.rx, QColor(0, 220, 0), y_skala + 2, 5), (self.tx, QColor(255, 40, 40),
                                                                                 y_skala + self.SKALA_H - 3, -5)):
            x = int(self.x_von(freq))
            p.setPen(QPen(farbe, 2))
            p.drawLine(x, y, x + int(bw), y)
            p.drawLine(x, y, x, y + d)
            p.drawLine(x + int(bw), y, x + int(bw), y + d)

    def _marken(self, p, w, h, h_kurve, y_skala, y_wf):
        bw = 50.0 / max(0.01, self.hz_je_px())
        if self.balken:
            for freq, farbe in ((self.rx, QColor(0, 255, 0, 150)), (self.tx, QColor(255, 60, 60, 150))):
                x = int(self.x_von(freq))
                p.setPen(QPen(farbe, 1))
                for xx in (x, x + int(bw)):
                    p.drawLine(xx, 0, xx, y_skala)
                    p.drawLine(xx, y_wf, xx, h)
        if 0 <= self._maus < w:
            f = int(self.f_von_x(self._maus))
            p.setPen(QPen(QColor(255, 255, 255, 190), 1, Qt.DashLine))
            p.drawLine(self._maus, 0, self._maus, h)
            p.drawLine(self._maus + int(bw), 0, self._maus + int(bw), h)
            t = "%d Hz" % f
            br = p.fontMetrics().horizontalAdvance(t) + 10
            xt = self._maus + 8 if self._maus + 8 + br < w - 130 else self._maus - 8 - br
            p.fillRect(QRectF(xt, 30, br, 16), QColor(0, 0, 0, 190))
            p.setPen(QColor("#ffffff"))
            p.drawText(QRectF(xt, 30, br, 16), Qt.AlignCenter, t)

    def _ecke(self):
        return "%d – %d Hz" % (self.fstart, self.fbis)

    # ----- Maus -----
    def mousePressEvent(self, e):
        treffer = self.schild_bei(e.pos()) if e.button() == Qt.LeftButton and not e.modifiers() else None
        if treffer:
            self.rxClicked.emit(int(treffer[1]))
            return
        f = int(round(self.f_von_x(e.x())))
        if e.modifiers() & (Qt.ShiftModifier | Qt.ControlModifier) or e.button() == Qt.RightButton:
            self.txClicked.emit(f)
        elif e.button() == Qt.LeftButton:
            self.rxClicked.emit(f)

    def mouseDoubleClickEvent(self, e):
        treffer = self.schild_bei(e.pos()) if e.button() == Qt.LeftButton else None
        if treffer:
            self.rufzeichenDoppelklick.emit(treffer[0], treffer[1])
            return
        super().mouseDoubleClickEvent(e)

    def mouseMoveEvent(self, e):
        treffer = self.schild_bei(e.pos())
        if treffer:
            self.setCursor(Qt.PointingHandCursor)
            self.setToolTip(_t("%s · %d Hz\nKlick: Rx dorthin · Doppelklick: QSO beginnen") % treffer)
        else:
            self.setCursor(Qt.CrossCursor)
            self.setToolTip(_t("Klick: Rx-Frequenz · Umschalt-, Strg- oder Rechtsklick: Tx-Frequenz"))
        super().mouseMoveEvent(e)


# ---------------------------------------------------------------------------
# BAND: das Band-Spektrum vom Funkgerät
# ---------------------------------------------------------------------------
class BandBild(Bild):
    WEICH = False                  # 475 Punkte vom Funkgerät: scharf vergrößern wie in der CW-Konsole
    frequenzGewaehlt = pyqtSignal(int, bool)     # Hz, genau (Umschalt): dorthin soll das Funkgerät
    geschoben = pyqtSignal(int, int)             # Mausrad: Rasten, Schritt in Hz
    spanneGewaehlt = pyqtSignal(int)             # ± Hz, 0 = feste Kanten (FIX)
    rxClicked = pyqtSignal(int)                  # Klick auf das Schild einer Station: Rx auf ihre Tonfrequenz
    rufzeichenDoppelklick = pyqtSignal(str, int)
    LAND_AB = 0.25                 # Bildpunkte je Hz: ab hier ist Platz für das Land hinter dem Rufzeichen

    def __init__(self, parent=None):
        super().__init__(475, 400, TEMPI_BAND, parent)
        self.von = self.bis = None
        self.art = None
        self.hz = None                           # wo das Funkgerät steht (Dial)
        self.sendet = False
        self.aktiv = False
        self.text = ""
        self.t_zeile = 0.0
        self.zeilen = 0
        self._sammel = None
        self._rate = 0.0
        self._t_reihe = 0.0
        self._wahl_bis = 0.0
        self.durchlass = (0, 3000)               # Hz über dem Dial: was der Ton-Wasserfall zeigt
        self.roh_breite = 0                      # Breite, die das Funkgerät schickt (für die Anzeige von SPAN)
        self.rate_geraet = None                  # gemessene Zeilen je Sekunde vom Funkgerät
        self.hinweis = ""                        # gelber Hinweis oben im Bild (z. B. zu wenige Zeilen)
        self.modus = "FT8"
        self.rx, self.tx = 1500, 1500
        self.ref_wert = None
        self.ref_auto = False
        self.w_spanne = wahl(self, 132)
        for hz in SPANNEN:
            self.w_spanne.addItem("SPAN " + spanne_text(hz), hz)
        self.w_spanne.addItem("SPAN fest (FIX)", 0)
        self.w_spanne.setToolTip("Breite des Ausschnitts. Wird am Funkgerät eingestellt – dessen Bildschirm zeigt\n"
                                 "dann dasselbe. „± 25 kHz“: 25 kHz nach jeder Seite um die eingestellte Frequenz,\n"
                                 "das Bild wandert beim Abstimmen mit. „fest (FIX)“: die festen Bandkanten, die am\n"
                                 "Funkgerät hinterlegt sind.")
        self.w_spanne.setCurrentIndex(-1)
        self.w_spanne.activated.connect(self._spanne_gewaehlt)
        self.w_tempo.setToolTip("Wie schnell der Wasserfall läuft (nur die Anzeige am PC).\n"
                                "langsam: 3 Zeilen je Sekunde – lange Rückschau; mittel: 8; schnell: 20.\n"
                                "„wie das Gerät“: eine Zeile für jede Abtastung, die das Funkgerät schickt.")
        for wl in (self.w_spanne, self.w_tempo):
            wl.setEnabled(False)
        self._tipp_band = _t("Band-Spektrum vom Funkgerät. Klick auf ein Signal: das Funkgerät stimmt so ab, dass es\n"
                             "auf deiner Rx-Frequenz liegt; Umschalt+Klick: genau dorthin. Mausrad: abstimmen.")
        self.setToolTip(self._tipp_band)
        self._wache = QTimer(self)
        self._wache.setInterval(1000)
        self._wache.timeout.connect(self.update)
        self.ref_knopf()

    def _wahl_unten(self):
        return [self.w_tempo, self.w_spanne]

    def ref_knopf(self):
        self.k_ref.beschriften(self.ref_wert, self.ref_auto, True)

    def _spanne_gewaehlt(self, i):
        hz = self.w_spanne.itemData(i)
        if hz is None:
            return
        self._wahl_bis = time.time() + 1.5
        self.spanneGewaehlt.emit(int(hz))

    def _spanne_zeigen(self):
        if time.time() < self._wahl_bis or self.von is None:
            return
        if self.art in (1, 3):
            i = self.w_spanne.findData(0)
        else:
            i = self.w_spanne.findData(int(round(self.roh_breite / 2.0)))
        if i != self.w_spanne.currentIndex():
            self.w_spanne.setCurrentIndex(i)

    def _tempo_neu(self):
        self._sammel = None
        self._t_reihe = 0.0

    def einschalten(self, an, text=""):
        self.aktiv = bool(an)
        self.text = text or ""
        for wl in (self.w_spanne, self.w_tempo):
            wl.setEnabled(self.aktiv)
        if an:
            self.t_zeile = time.time()
            self._wache.start()
        else:
            self._wache.stop()
        self.update()

    def leeren(self):
        self.leeren_bild()
        self.zeiten.clear()
        self._sammel = None
        self._t_reihe = 0.0

    def hz_setzen(self, hz):
        if hz != self.hz:
            self.hz = hz or None
            self.update()

    def zeile(self, von, bis, daten, art=None, jetzt=None, je_db=2.0):
        """Eine Zeile vom Funkgerät: Kanten in Hz, Pegel 0 … 160; art 0 Mitte ± Spanne, 1 feste Kanten."""
        if np is None or bis <= von:
            return
        uhr_ms = (dxm_zeit.jetzt() if jetzt is None else jetzt) * 1000.0     # Uhr der Dekodierungen (für die Schilder)
        jetzt = time.time() if jetzt is None else jetzt
        a = np.frombuffer(bytes(daten), dtype=np.uint8).astype(np.float32)
        if len(a) < 20:
            return
        P = self.PUNKTE
        self.roh_breite = bis - von
        if art in (0, 2, None):
            # Mitte ± Spanne: das Funkgerät zentriert auf seine Frequenz (den Träger). Der FT8-Bereich liegt darüber –
            # damit er immer in der Mitte steht, wird symmetrisch um seine Mitte ausgeschnitten.
            c = (von + bis) / 2.0 + (self.durchlass[0] + self.durchlass[1]) / 2.0
            halb = min(c - von, bis - c)
            if halb >= 500:
                f_roh = von + np.arange(len(a)) * (bis - von) / float(max(1, len(a) - 1))
                von, bis = int(round(c - halb)), int(round(c + halb))
                a = np.interp(np.linspace(von, bis, P), f_roh, a).astype(np.float32)
        if len(a) != P:
            a = np.interp(np.linspace(0, len(a) - 1, P), np.arange(len(a)), a).astype(np.float32)
        self.je_db = float(je_db or 2.0)
        if self.hist is None:
            self.hist = np.zeros((self.ZEILEN, P), dtype=np.uint8)
        if (von, bis) != (self.von, self.bis):
            if self.von is not None and (bis - von) == (self.bis - self.von):
                dx = int(round((self.von - von) / float(bis - von) * P))
                self.hist = self._verschoben(self.hist, dx)
                if self.amp is not None:
                    self.amp = self._verschoben(self.amp, dx)
                self._sammel = None
                if self.mittel is not None:
                    self.mittel = self._verschoben(self.mittel[None, :], dx, fuell=float(self.grund or 0))[0]
            else:
                self.hist[:] = 0
                if self.amp is not None:
                    self.amp[:] = 0
                self.mittel = None
                self._sammel = None
            self.von, self.bis = von, bis
            self._wf_cache = None
        if art is not None:
            self.art = art
        self._spanne_zeigen()
        g = float(np.median(a))
        self.grund = g if self.grund is None else 0.9 * self.grund + 0.1 * g
        self.mittel = a if self.mittel is None else 0.55 * self.mittel + 0.45 * a
        farbe = np.clip((a - self.grund + 10.0) * 5.0, 0, 255).astype(np.uint8)
        amp = (a - self.grund) / max(0.5, self.je_db)                # dB über dem Rauschen (für das 3D)
        je_s = self.je_s()
        if je_s <= 0:
            n = 1
        else:
            # gleichmäßig nach der Uhr: mehrere Abtastungen fallen in eine Zeile (der stärkste Pegel zählt)
            if self._sammel is not None:
                farbe = np.maximum(self._sammel, farbe)
                amp = np.maximum(self._sammel_amp, amp)
            if not self._t_reihe or jetzt - self._t_reihe > 2.0 or jetzt < self._t_reihe:
                self._t_reihe = jetzt - 1.0 / je_s
            n = min(ZEILEN_MAX, int((jetzt - self._t_reihe) * je_s + 1e-6))
            if n < 1:
                self._sammel = farbe
                self._sammel_amp = amp
            else:
                self._sammel = None
                self._t_reihe = max(self._t_reihe + n / je_s, jetzt - 1.0 / je_s)
        if n >= 1:
            self._reihe(farbe, n, weich=True, amp=amp)
            dt = 1000.0 / je_s if je_s > 0 else 0.0
            for k in range(n - 1, -1, -1):                           # die neueste Zeile steht vorn
                self.zeiten.appendleft(int(uhr_ms - k * dt))
            while len(self.zeiten) > self.ZEILEN:
                self.zeiten.pop()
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

    # ----- Stationen -----
    def rufzeichen(self, call, df, t_ms, kat, land="", fahne=None, dial=None):
        """Eine dekodierte Station: sie steht bei Dial + Tonfrequenz auf dem Band."""
        hz = int(dial or self.hz or 0)
        if hz:
            self._station_merken(t_ms, hz + int(df), call, kat, land, fahne)

    def _schilder_wie(self, hoehe=None, rand=(2, 2)):
        """Wie die Schilder im Band-Spektrum stehen: dicht gestapelt, das Land nur bei genug Platz (kleines SPAN)."""
        je_hz = self.width() / float(max(1, (self.bis or 0) - (self.von or 0)))
        return {"dicht": True, "mit_land": je_hz >= self.LAND_AB, "max_px": hoehe, "rand": rand}

    def _ueber_3d(self, p, w, h_kurve):
        if self.von is not None:                                   # links steht die dB-Skala des 3D-Bildes
            self._rufzeichen_3d(p, w, h_kurve, **self._schilder_wie(max(16, (h_kurve - 30) * 0.4), (42, 2)))

    # ----- Umrechnen -----
    def x_von(self, hz):
        return (hz - self.von) / float(self.bis - self.von) * self.width()

    def f_von_x(self, x):
        return self.von + x / float(max(1, self.width())) * (self.bis - self.von)

    def fang(self, x):
        """Frequenz für einen Klick bei x: rastet auf ein Signal in der Nähe ein, sonst die Stelle selbst."""
        if self.von is None:
            return None, False
        hz = self.f_von_x(x)
        P = self.PUNKTE
        if self.mittel is not None and self.grund is not None:
            je_px = P / float(max(1, self.width()))
            i = int(round(x * je_px))
            r = max(2, int(round(FANG_PX * je_px)))
            a, b = max(1, i - r), min(P - 1, i + r + 1)
            if b > a:
                k = a + int(np.argmax(self.mittel[a:b]))
                if self.mittel[k] - self.grund >= FANG_DB and 1 <= k < P - 1:
                    l, m, n = float(self.mittel[k - 1]), float(self.mittel[k]), float(self.mittel[k + 1])
                    nenner = l - 2 * m + n
                    d = 0.5 * (l - n) / nenner if nenner < 0 else 0.0
                    hz = self.von + (k + max(-0.5, min(0.5, d))) / (P - 1.0) * (self.bis - self.von)
                    return int(round(hz / 10.0)) * 10, True
        return int(round(hz / 10.0)) * 10, False

    # ----- Maus -----
    def _schild_ton(self, pos):
        """Schild einer Station unter der Maus: (Rufzeichen, Tonfrequenz über dem jetzigen Dial) – sonst None."""
        treffer = self.schild_bei(pos)
        if not treffer or not self.hz:
            return None
        df = int(treffer[1]) - int(self.hz)
        return (treffer[0], df) if 0 <= df <= 6000 else None

    def mousePressEvent(self, e):
        treffer = self._schild_ton(e.pos()) if e.button() == Qt.LeftButton and not e.modifiers() else None
        if treffer:
            self.rxClicked.emit(treffer[1])      # Schild einer Station: Rx dorthin – das Funkgerät bleibt, wo es ist
            e.accept()
            return
        if e.button() == Qt.LeftButton and self.aktiv and self.von is not None:
            hz, _ = self.fang(e.x())
            if hz:
                self.frequenzGewaehlt.emit(int(hz), bool(e.modifiers() & Qt.ShiftModifier))
        e.accept()

    def mouseDoubleClickEvent(self, e):
        treffer = self._schild_ton(e.pos()) if e.button() == Qt.LeftButton else None
        if treffer:
            self.rufzeichenDoppelklick.emit(treffer[0], treffer[1])
            e.accept()
            return
        super().mouseDoubleClickEvent(e)

    def mouseMoveEvent(self, e):
        treffer = self._schild_ton(e.pos())
        if treffer:
            self.setCursor(Qt.PointingHandCursor)
            self.setToolTip(_t("%s · %d Hz\nKlick: Rx dorthin · Doppelklick: QSO beginnen") % treffer)
        elif self.cursor().shape() != Qt.CrossCursor or self.toolTip() != self._tipp_band:
            self.setCursor(Qt.CrossCursor)
            self.setToolTip(self._tipp_band)
        super().mouseMoveEvent(e)

    def wheelEvent(self, e):
        d = e.angleDelta().y()
        if self.aktiv and self.von is not None and d:
            rasten = int(round(d / 120.0)) or (1 if d > 0 else -1)
            fein = bool(e.modifiers() & Qt.ShiftModifier)
            schritt = 100 if fein else max(100, int(round((self.bis - self.von) / 20.0 / 100.0)) * 100)
            self.geschoben.emit(rasten, schritt)
        e.accept()

    # ----- Malen -----
    def _ohne_bild(self):
        alt = self.aktiv and time.time() - self.t_zeile > 2.5
        if not self.aktiv or self.von is None or self.hist is None or alt:
            t = self.text
            if not t:
                t = _t("Warte auf das Spektrum vom Funkgerät …") if self.aktiv else _t("Band-Spektrum ist aus.")
                if alt and self.zeilen:
                    t = _t("Vom Funkgerät kommt kein Spektrum mehr (Scope am Gerät ausgeschaltet?).")
            return t
        return None

    def _wasserfall_beschriften(self, p, w, y_wf, hw, n, ab3):
        """Links im Wasserfall: wie lange her (5 s, 10 s …); an den Signalen die Stationen."""
        je_s = self.je_s() or self._rate
        self._zeitmarken(p, w, y_wf, hw, n, ab3, je_s)
        self._schilder = []
        if self.rufzeichen_an and self.calls and n > 0:
            # je Periode höchstens so hoch stapeln, wie bis zur nächsten Periode Platz ist
            hoehe = self.periode_ms / 1000.0 * je_s * hw / float(n) - 3 if je_s > 0 else None
            skala = min(hw - 56, 150) >= 60 and w >= 480             # rechts steht die Farbskala (dB)
            self._rufzeichen_malen(p, w, y_wf, hw, **self._schilder_wie(hoehe, (2, 58 if skala else 2)))

    def _zeitmarken(self, p, w, y_wf, hw, n, ab3, je_s):
        if je_s <= 0 or hw < 60 or w < 480:
            return
        px_je_s = je_s * hw / float(n)
        sek = (5, 10, 15, 30, 60, 120)
        schritt = next((t for t in sek if t * px_je_s >= 46), sek[-1])
        t = schritt
        vor = ab3 / je_s
        while (t - vor) * px_je_s < hw - 10:
            if t - vor < 2.0:
                t += schritt
                continue
            y = int(y_wf + (t - vor) * px_je_s)
            p.setPen(QPen(QColor(207, 232, 255, 70), 1, Qt.DashLine))
            p.drawLine(0, y, w, y)
            txt = "%d s" % t if t < 60 else ("%d min" % (t // 60) if t % 60 == 0 else "%d s" % t)
            p.setPen(QColor(0, 0, 0, 200))
            xl = TrennRegler.BREITE + 4
            p.drawText(QRectF(xl + 1, y + 2, 60, 14), Qt.AlignLeft | Qt.AlignVCenter, txt)
            p.setPen(QColor("#dff4ff"))
            p.drawText(QRectF(xl, y + 1, 60, 14), Qt.AlignLeft | Qt.AlignVCenter, txt)
            t += schritt

    def _skala(self, p, w, h, h_kurve, y_skala):
        spanne = self.bis - self.von
        s = schritt_fuer(spanne)
        fm = p.fontMetrics()
        striche = []                             # (x, Zahl) – die Zahl nur, wo sie ganz ins Bild passt
        f = (int(self.von) // s + 1) * s
        while f < self.bis:
            x = self.x_von(f)
            striche.append((x, khz_text(f, 0 if s >= 1000 else 1) if 30 < x < w - 30 else ""))
            f += s
        # Bereich der Betriebsart (Dial + 0 … höchstens 3000 Hz, siehe WasserfallNeu._durchlass): orange Leiste
        if self.hz:
            a, e = self.hz + self.durchlass[0], self.hz + self.durchlass[1]
            xa, xe = max(0.0, self.x_von(a)), min(float(w), self.x_von(e))
            if xe > xa:
                p.fillRect(QRectF(xa, y_skala, max(2.0, xe - xa), 4), QColor("#ffb927"))
                if xe - xa > 34:
                    # Die Aufschrift weicht den Zahlen der Skala aus: der Dial liegt meist genau auf einem Skalenstrich,
                    # am Anfang der Leiste stünde sie sonst auf der Zahl.
                    tb = fm.horizontalAdvance(self.modus)
                    xt = xa + 8
                    for x, zahl in striche:
                        halb = fm.horizontalAdvance(zahl) / 2.0 + 6 if zahl else 0
                        if halb and xt < x + halb and xt + tb > x - halb:
                            xt = x + halb
                    if xt + tb <= xe - 2:
                        p.setPen(QColor("#ffb927"))
                        p.drawText(QRectF(xt, y_skala + 4, tb + 4, self.SKALA_H - 4), Qt.AlignLeft | Qt.AlignVCenter,
                                   self.modus)
        for x, zahl in striche:
            p.setPen(QColor("#1d5d78"))
            p.drawLine(int(x), y_skala + 4, int(x), y_skala + 9)
            p.setPen(QColor(255, 255, 255, 26))
            p.drawLine(int(x), 0, int(x), h_kurve)
            if zahl:
                p.setPen(QColor("#dce8f7"))
                p.drawText(QRectF(x - 40, y_skala + 7, 80, self.SKALA_H - 7), Qt.AlignHCenter | Qt.AlignVCenter, zahl)

    def _marken_band(self, p, w, h, h_kurve, y_skala, y_wf):
        if self.hz:
            # Rx (grün) und Tx (rot) auf dem Band: Dial + Tonfrequenz
            for freq, farbe in ((self.hz + self.rx, QColor(0, 255, 0, 150)), (self.hz + self.tx, QColor(255, 60, 60, 150))):
                if self.von <= freq <= self.bis:
                    x = int(self.x_von(freq))
                    p.setPen(QPen(farbe, 1))
                    p.drawLine(x, 0, x, y_skala)
                    p.drawLine(x, y_wf, x, h)
            if self.von <= self.hz <= self.bis:
                # Dial: nur das Dreieck auf der Skala (gelb, beim Senden rot) – kein Strich durch das Bild, er stand
                # am Anfang der Leiste und sah aus wie ein Signal
                x = int(self.x_von(self.hz))
                farbe = QColor("#ff5a4c" if self.sendet else "#ffe14d")
                p.setBrush(farbe)
                p.setPen(Qt.NoPen)
                p.drawPolygon(QPolygonF([QPointF(x - 5, y_skala), QPointF(x + 5, y_skala), QPointF(x, y_skala + 7)]))
        if 0 <= self._maus < w:
            hz, rast = self.fang(self._maus)
            if hz:
                x = int(self.x_von(hz)) if rast else self._maus
                p.setPen(QPen(QColor("#6dff7a" if rast else "#ffffff"), 1, Qt.DashLine))
                p.drawLine(x, 0, x, h)
                t = khz_text(hz, 2) + (_t(" kHz  – Signal") if rast else " kHz")
                br = p.fontMetrics().horizontalAdvance(t) + 10
                xt = x + 8 if x + 8 + br < w else x - 8 - br
                p.fillRect(QRectF(xt, 30, br, 16), QColor(0, 0, 0, 190))
                p.setPen(QColor("#6dff7a" if rast else "#ffffff"))
                p.drawText(QRectF(xt, 30, br, 16), Qt.AlignCenter, t)

    def _ecke(self):
        t = "%s – %s kHz" % (khz_text(self.von, 0), khz_text(self.bis, 0))
        if self.rate_geraet is not None:
            t += _t("  ·  %s Zeilen/s vom Funkgerät") % _komma("%.1f" % self.rate_geraet)
        return t

    def rate_setzen(self, rate, tempo):
        """Gemessene Zeilen je Sekunde. Kommen bei Scope-Tempo MID/FAST weniger als 3 an, verliert Hamlib Zeilen –
        fast immer, weil am Funkgerät „CI-V USB Echo Back“ eingeschaltet ist."""
        self.rate_geraet = float(rate)
        if tempo in (1, 2) and rate < 3.0:
            self.hinweis = _t("Nur %s Zeilen/s vom Funkgerät – am IC-7300: MENU → SET → Connectors → CI-V → "
                              "„CI-V USB Echo Back“ auf OFF stellen, dann kommen alle an.") % _komma("%.1f" % rate)
        else:
            self.hinweis = ""
        self.update()

    def _marken(self, p, w, h, h_kurve, y_skala, y_wf):
        self._marken_band(p, w, h, h_kurve, y_skala, y_wf)


# ---------------------------------------------------------------------------
# Großes Fenster und Platzhalter
# ---------------------------------------------------------------------------
class GrossFenster(QWidget):
    """Eigenes großes Fenster (Knopf GROSS). F11: Vollbild, Esc: zurück. Schließen gibt das Bild zurück."""
    zu = pyqtSignal()

    def __init__(self, eltern, titel):
        super().__init__(eltern, Qt.Window)
        self.setWindowTitle(titel)
        self.setToolTip("")
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_F11:
            self.showNormal() if self.isFullScreen() else self.showFullScreen()
        elif e.key() == Qt.Key_Escape and self.isFullScreen():
            self.showNormal()
        else:
            super().keyPressEvent(e)

    def closeEvent(self, e):
        self.zu.emit()
        super().closeEvent(e)


class Platzhalter(QLabel):
    geklickt = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.setAlignment(Qt.AlignCenter)
        self.setWordWrap(True)
        self.setStyleSheet("QLabel { background: #02070b; color: #dce8f7; font-size: 10pt; }")
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(110)

    def mousePressEvent(self, e):
        self.geklickt.emit()


# ---------------------------------------------------------------------------
# Das Ganze: TON und BAND übereinander, Knöpfe in der Ecke
# ---------------------------------------------------------------------------
class WasserfallNeu(QWidget):
    bandWunsch = pyqtSignal(bool)                # Scope-Daten vom Funkgerät an/aus
    spanneWunsch = pyqtSignal(int)
    refWunsch = pyqtSignal(object)               # dB oder "lesen"
    abstimmen = pyqtSignal(int)                  # neue Dial-Frequenz (Hz)
    originalWunsch = pyqtSignal()

    def __init__(self, app):
        super().__init__()
        self.app = app
        m = app.E.m
        self.m = m
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.stapel = QStackedWidget()
        lay.addWidget(self.stapel)
        self.ton = TonBild()
        self.band = BandBild()
        self.leer = Platzhalter()
        self.leer.geklickt.connect(self.gross_zurueck)
        for w in (self.ton, self.band, self.leer):
            self.stapel.addWidget(w)
        self.k_pan = chip(self.stapel, "BAND", 58)
        self.k_pan.clicked.connect(self._pan_umschalten)
        self.k_gross = chip(self.stapel, "GROSS", 62, "Dieses Bild in einem eigenen, großen Fenster – beliebig groß zu ziehen,\n"
                                                    "auch auf einem zweiten Bildschirm (F11: Vollbild). Fenster schließen: zurück hierher.")
        self.k_gross.clicked.connect(self.gross)
        self.k_original = chip(self.stapel, "ORIGINAL", 76, "Zurück zum Wasserfall aus WSJT-X (mit allen Einstellungen von dort).\n"
                                                           "Wieder hierher: Knopf NEUER LOOK oben im Wasserfall oder Menü Ansicht.")
        self.k_original.clicked.connect(self.originalWunsch.emit)
        self.stapel.installEventFilter(self)
        self.gross_fenster = None
        self.gross_bild = None
        # BAND gewählt, aber kein Funkgerät verbunden: so lange läuft an derselben Stelle der Ton-Wasserfall mit
        # gelber Hinweiszeile. Die Wahl BAND bleibt – kommt das Funkgerät, erscheint das Band-Spektrum von selbst.
        self._kein_funk = False                  # Meldung vom CAT: nicht verbunden
        self._kein_funk_text = ""                # „Kein Funkgerät verbunden“ / „… eingestellt (…)“
        self._funk_text = ""                     # Grund vom CAT, z. B. „Icom IC-7300 an COM5: Access denied“
        self._ersatz = False
        self.refauto = RefAuto()
        self._band_gemeldet = None
        self._band_aus_uhr = QTimer(self)
        self._band_aus_uhr.setSingleShot(True)
        self._band_aus_uhr.timeout.connect(self._band_pruefen)
        # TON
        t = self.ton
        t.rxClicked.connect(self._rx_klick)
        t.txClicked.connect(lambda f: app.TxFreqSpinBox.setValue(f))
        t.rufzeichenDoppelklick.connect(lambda call, f: app.wasserfall_qso(call, f))
        t.bisGewaehlt.connect(self._bis_gewaehlt)
        t.refGeklickt.connect(lambda k: self._ref_menue(k, False))
        t.refRad.connect(lambda d: self._ref_rad(d, False))
        t.tempoGewaehlt.connect(lambda s: m.__setitem__("PanTonTempo", s))
        t.ansichtGewaehlt.connect(lambda d: m.__setitem__("PanTon3D", d))
        t.teilGewaehlt.connect(lambda v: m.__setitem__("PanTonTeil", v))
        t.farbeGeklickt.connect(self._farbe_menue)
        # BAND
        b = self.band
        b.frequenzGewaehlt.connect(self._band_klick)
        b.rxClicked.connect(self._rx_klick)
        b.rufzeichenDoppelklick.connect(lambda call, f: app.wasserfall_qso(call, f))
        b.geschoben.connect(lambda rasten, schritt: self.abstimmen.emit(max(0, int(app.dial) + rasten * schritt)))
        b.spanneGewaehlt.connect(self._spanne_gewaehlt)
        b.refGeklickt.connect(lambda k: self._ref_menue(k, True))
        b.refRad.connect(lambda d: self._ref_rad(d, True))
        b.tempoGewaehlt.connect(lambda s: m.__setitem__("PanBandTempo", s))
        b.ansichtGewaehlt.connect(lambda d: m.__setitem__("PanBand3D", d))
        b.teilGewaehlt.connect(lambda v: m.__setitem__("PanBandTeil", v))
        b.farbeGeklickt.connect(self._farbe_menue)
        # gespeicherte Einstellungen
        self._farben_anwenden()
        t.ansicht_setzen(bool(m.get("PanTon3D", False)))
        b.ansicht_setzen(bool(m.get("PanBand3D", False)))
        t.teil_setzen(m.get("PanTonTeil"))
        b.teil_setzen(m.get("PanBandTeil"))
        t.tempo_setzen(m.get("PanTonTempo", "mittel"))
        b.tempo_setzen(m.get("PanBandTempo", "geraet"))
        t.ref_auto = bool(m.get("PanTonRefAuto", True))
        try:
            t.ref = float(m.get("PanTonRef", 0.0) or 0.0)
        except (TypeError, ValueError):
            t.ref = 0.0
        t.ref_knopf()
        b.ref_auto = bool(m.get("PanBandRefAuto", False))
        b.ref_knopf()
        self.einstellungen_lesen()
        self.zeigt = m.get("PanZeigt", "ton") if m.get("PanZeigt") in ("ton", "band") else "ton"
        self._zeigen(self.zeigt)

    # ----- Einstellungen, die auch der Wasserfall aus WSJT-X hat -----
    def einstellungen_lesen(self):
        m = self.m
        t = self.ton
        try:
            bis = int(m.get("WfBis", 3000) or 3000)
            start = int(m.get("WfStart", 0) or 0)
        except (TypeError, ValueError):
            bis, start = 3000, 0
        t.bereich_setzen(start, bis)
        self.band.durchlass = self._durchlass()
        t.balken = bool(m.get("WfBalken", True))
        t.zeitstempel = int(m.get("WfZeit", 2) or 0)
        t.rufzeichen_an = bool(m.get("WfCalls", True))
        t.land_an = bool(m.get("WfLand", True))
        t.update()
        self.band.rufzeichen_an, self.band.land_an = t.rufzeichen_an, t.land_an       # dieselben Schilder im Band
        self.band.update()

    BAND_BIS = 3000                # Hz über dem Dial: so weit reicht die Leiste der Betriebsart im Band-Wasserfall

    def _durchlass(self):
        """Bereich der Betriebsart im Band-Wasserfall (orange Leiste, steht in der Mitte): vom Anfang des
        Ton-Wasserfalls bis höchstens 3 kHz über dem Dial. Zeigt der Ton-Wasserfall mehr (bis 5 kHz), bleiben Leiste
        und Ausschnitt, wo sie sind – sonst rutschte das Band-Bild mit jeder Wahl von „BIS“ und der Anfang der Leiste
        läge am Bildrand."""
        t = self.ton
        return (t.fstart, min(t.fbis, max(t.fstart + 500, self.BAND_BIS)))

    def _bis_gewaehlt(self, hz):
        self.m["WfBis"] = int(hz)
        self.m["WfBisAn"] = True
        self.ton.bereich_setzen(self.ton.fstart, hz)
        self.band.durchlass = self._durchlass()
        wide = getattr(self.app, "wide", None)                # der Wasserfall aus WSJT-X zeigt dieselbe Breite
        if wide is not None and hasattr(wide, "sbBis"):
            wide.sbBis.blockSignals(True)
            wide.cbBis.blockSignals(True)
            wide.sbBis.setValue(int(hz))
            wide.cbBis.setChecked(True)
            wide.sbBis.blockSignals(False)
            wide.cbBis.blockSignals(False)
            wide._bis(True)

    # ----- Farben -----
    def _farben_anwenden(self):
        lut = palette(self.m.get("PanPalette", "klassisch"), self.m.get("WfPaletteEigene"))
        farbe = kurven_farbe(self.m.get("PanKurve", "gruen"))
        for b in (self.ton, self.band):
            b.palette_setzen(lut)
            b.kurve_setzen(farbe)

    def farbe_menue_bauen(self):
        """Menü FARBE: jede Palette mit ihrem Farbverlauf als großer Streifen, dazu die Paletten aus WSJT-X und die
        Farbe der Kurve (dunkel wie das Panorama, Schrift 10 pt)."""
        m = QMenu(self)
        m.setStyleSheet(MENUE_STIL)
        jetzt = self.m.get("PanPalette", "klassisch")
        for schl, name, _st in PALETTEN:
            menue_zeile(m, streifen_bild(palette(schl)), name, schl == jetzt,
                        lambda s=schl: self._palette_setzen(s))
        try:
            import dxm_paletten
            u = m.addMenu(_t("Paletten aus WSJT-X"))
            u.setStyleSheet(MENUE_STIL)
            for name in dxm_paletten.namen():
                text = "User defined" if name == dxm_paletten.EIGENE and _englisch() else name
                menue_zeile(u, streifen_bild(palette(name, self.m.get("WfPaletteEigene"))), text, name == jetzt,
                            lambda s=name: self._palette_setzen(s))
        except Exception:
            pass
        m.addSeparator()
        k = m.addMenu(_t("Farbe der Kurve"))
        k.setStyleSheet(MENUE_STIL)
        for schl, name, farbe in KURVEN:
            px = QPixmap(STREIFEN_H, STREIFEN_H)
            px.fill(QColor(farbe))
            menue_zeile(k, px, name, schl == self.m.get("PanKurve", "gruen"), lambda s=schl: self._kurve_setzen(s))
        return m

    def _farbe_menue(self, knopf):
        self.farbe_menue_bauen().exec_(knopf.mapToGlobal(knopf.rect().bottomLeft()))

    def _palette_setzen(self, schl):
        self.m["PanPalette"] = schl
        self._farben_anwenden()

    def _kurve_setzen(self, schl):
        self.m["PanKurve"] = schl
        self._farben_anwenden()

    # ----- REF -----
    def _ref_menue(self, knopf, band):
        self.ref_menue_bauen(band).exec_(knopf.mapToGlobal(knopf.rect().bottomLeft()))

    def ref_menue_bauen(self, band):
        """Menü REF: AUTO, Schieberegler in 0,5-dB-Schritten, feste Werte von +10 bis −10 dB."""
        m = QMenu(self)
        m.setStyleSheet(MENUE_STIL)
        bild = self.band if band else self.ton
        a = m.addAction(_t("AUTO – Rauschboden immer auf derselben Höhe"))
        a.setCheckable(True)
        a.setChecked(bild.ref_auto)
        a.triggered.connect(lambda an: self._ref_auto(an, band))
        m.addSeparator()
        wert = (self.band.ref_wert if band else (0.0 if self.ton.ref_auto else self.ton.ref)) or 0.0
        regler = RefRegler(wert)
        regler.gewaehlt.connect(lambda db: self._ref_fest(db, band))
        wa = QWidgetAction(m)
        wa.setDefaultWidget(regler)
        m.addAction(wa)
        m.addSeparator()
        for db in (10.0, 5.0, 2.0, 1.0, 0.0, -1.0, -2.0, -5.0, -10.0):
            b = m.addAction(("%+.0f dB" % db) if db else "0 dB")
            b.setCheckable(True)
            b.setChecked(not bild.ref_auto and wert == db)
            b.triggered.connect(lambda _=False, db=db: self._ref_fest(db, band))
        if band:
            m.addSeparator()
            m.addAction(_t("Wert vom Funkgerät lesen")).triggered.connect(lambda: self.refWunsch.emit("lesen"))
        return m

    def _ref_auto(self, an, band):
        if band:
            self.band.ref_auto = bool(an)
            self.m["PanBandRefAuto"] = bool(an)
            self.refauto.neu(time.monotonic())
            self.band.ref_knopf()
            if an and self.band.ref_wert is None:
                self.refWunsch.emit("lesen")
        else:
            self.ton.ref_setzen(auto=bool(an))
            self.m["PanTonRefAuto"] = bool(an)

    def _ref_fest(self, db, band):
        if band:
            self._ref_auto(False, True)
            self.refWunsch.emit(float(db))
        else:
            self.ton.ref_setzen(wert=db)
            self.m["PanTonRef"] = self.ton.ref
            self.m["PanTonRefAuto"] = False

    def _ref_rad(self, d, band):
        if band:
            if self.band.ref_wert is None:
                return
            self._ref_auto(False, True)
            self.refWunsch.emit(max(-20.0, min(20.0, self.band.ref_wert + d)))
        else:
            self.ton.ref_setzen(wert=self.ton.ref + d)
            self.m["PanTonRef"] = self.ton.ref
            self.m["PanTonRefAuto"] = False

    def band_rate(self, rate, tempo):
        self.band.rate_setzen(rate, tempo)

    def ref_stand(self, db):
        """REF-Pegel am Funkgerät (gelesen oder gesetzt)."""
        self.band.ref_wert = float(db)
        self.band.ref_knopf()

    # ----- Umschalten, GROSS -----
    def eventFilter(self, obj, e):
        if obj is self.stapel and e.type() == e.Resize:
            self._knoepfe_setzen()
        return False

    def _knoepfe_setzen(self):
        w = self.stapel.width()
        x = w - 6
        for k in (self.k_pan, self.k_gross, self.k_original):
            x -= k.width()
            k.move(max(0, x), 4)
            k.raise_()
            x -= 6
        frei = w - x
        for b in (self.ton, self.band):
            if self.gross_bild != ("ton" if b is self.ton else "band"):
                b.rechts_frei = frei
                b.knoepfe_setzen()

    def _pan_umschalten(self):
        self._zeigen("ton" if self.zeigt == "band" else "band")

    def _gezeigt(self):
        """Welches Bild hier gerade steht – bei BAND ohne Funkgerät ersatzweise der Ton-Wasserfall."""
        return "ton" if (self.zeigt == "ton" or self._ersatz) else "band"

    def _zeigen(self, was):
        self.zeigt = was
        self.m["PanZeigt"] = was
        self._ersatz = was == "band" and self.gross_bild is None and self._kein_funk
        jetzt = self._gezeigt()
        bild = self.ton if jetzt == "ton" else self.band
        if self.gross_bild == jetzt:
            self.leer.setText(_t("Der Ton-Wasserfall steht im großen Fenster.") if jetzt == "ton" else
                              _t("Das Band-Spektrum steht im großen Fenster."))
            self.leer.setText(self.leer.text() + "\n" + _t("Klick hier: zurückholen"))
            self.stapel.setCurrentWidget(self.leer)
        else:
            self.stapel.setCurrentWidget(bild)
        self._ersatz_hinweis()
        self.k_pan.setText("TON" if was == "band" else "BAND")
        self.k_pan.setToolTip(_t("Zurück zum Wasserfall des Tons (die FT8-Signale).") if was == "band" else
                              _t("Band-Spektrum vom Funkgerät zeigen: das ganze Band wie auf dem Bildschirm des\n"
                                 "Funkgeräts (IC-7300, IC-705, IC-9700 …). Klick auf ein Signal stimmt das Funkgerät ab."))
        self._knoepfe_setzen()
        self._band_pruefen_bald()

    def gross(self):
        if self.gross_fenster is not None:
            if self.gross_fenster.isMinimized():
                self.gross_fenster.showNormal()
            self.gross_fenster.raise_()
            self.gross_fenster.activateWindow()
            return
        was = self._gezeigt()                # das Bild, das hier gerade zu sehen ist
        bild = self.ton if was == "ton" else self.band
        titel = _t("Wasserfall – DX Expedition") if was == "ton" else _t("Band-Spektrum – DX Expedition")
        fen = GrossFenster(self.app, titel)
        fen.zu.connect(self.gross_zurueck)
        self.stapel.removeWidget(bild)
        fen.layout().addWidget(bild)
        bild.rechts_frei = 6
        bild.show()
        self.gross_fenster, self.gross_bild = fen, was
        g = self.m.get("PanGrossGeo") or []
        if len(g) == 4 and g[2] >= 400 and g[3] >= 200:
            fen.setGeometry(int(g[0]), int(g[1]), int(g[2]), int(g[3]))
        else:
            fen.resize(max(900, self.app.width() - 120), max(460, int(self.app.height() * 0.6)))
        fen.show()
        bild.knoepfe_setzen()
        self._zeigen("ton")              # hier bleibt der Ton – steht der selbst im großen Fenster: der Platzhalter

    def gross_zurueck(self):
        fen = self.gross_fenster
        if fen is None:
            return
        was = self.gross_bild
        bild = self.ton if was == "ton" else self.band
        self.gross_fenster, self.gross_bild = None, None
        r = fen.normalGeometry() if fen.isFullScreen() else fen.geometry()
        self.m["PanGrossGeo"] = [r.x(), r.y(), r.width(), r.height()]
        fen.layout().removeWidget(bild)
        self.stapel.insertWidget(0 if was == "ton" else 1, bild)
        try:
            fen.zu.disconnect()
        except TypeError:
            pass
        fen.hide()
        fen.deleteLater()
        self._zeigen(was)

    # ----- Band-Spektrum an/aus (nur wenn es zu sehen ist) -----
    def band_sichtbar(self):
        # springt der Ton-Wasserfall für das Band-Spektrum ein, bleibt der Wunsch bestehen
        return self.band.isVisible() or (self._ersatz and self.ton.isVisible())

    def showEvent(self, e):
        super().showEvent(e)
        self._band_pruefen_bald()

    def hideEvent(self, e):
        super().hideEvent(e)
        self._band_pruefen_bald()

    def _band_pruefen_bald(self):
        QTimer.singleShot(0, self._band_pruefen_jetzt)

    def _band_pruefen_jetzt(self):
        if self.band_sichtbar():
            self._band_aus_uhr.stop()
            self._band_pruefen()
        elif self._band_gemeldet:
            self._band_aus_uhr.start(1500)          # erst etwas später aus: beim Umsetzen des Wasserfalls nicht flackern

    def _band_pruefen(self):
        an = self.band_sichtbar()
        if an != self._band_gemeldet:
            self._band_gemeldet = an
            if an:
                self.refauto.neu(time.monotonic())
                if self.band.text == "":
                    self.band.einschalten(False, _t("Band-Spektrum wird eingeschaltet …"))
            self.bandWunsch.emit(an)

    def band_stand(self, an, text):
        """Vom CAT: läuft das Band-Spektrum? Sonst der Grund."""
        self.band.einschalten(an, text)
        text = str(text or "")
        if an:
            self._kein_funk = False
        elif text.startswith("Kein Funkgerät"):
            self._kein_funk = True
            self._kein_funk_text = text.split(" – ")[0]
        elif text:
            self._kein_funk = False              # anderer Grund (z. B. über FLRig nicht möglich): steht im Band-Bild
        self._ersatz_pruefen()

    def funk_stand(self, ok, text):
        """Vom CAT: Funkgerät verbunden? Sonst der Grund (z. B. COM-Port von einem anderen Programm belegt)."""
        self._funk_text = "" if ok else str(text or "").split("\n")[0].strip()
        self._kein_funk = not ok
        if ok:
            self._kein_funk_text = ""
        self._ersatz_pruefen()

    def _ersatz_pruefen(self):
        soll = self.zeigt == "band" and self.gross_bild is None and self._kein_funk
        if soll != self._ersatz:
            self._zeigen(self.zeigt)             # stellt Bild, Hinweis und Knöpfe um
        else:
            self._ersatz_hinweis()

    def _ersatz_hinweis(self):
        """Gelbe Zeile im Ton-Wasserfall, solange er für das Band-Spektrum einspringt."""
        t = ""
        if self._ersatz:
            if self._funk_text.startswith("Kein Funkgerät"):
                grund = _t(self._funk_text)
            elif self._funk_text:
                geraet, an, rest = self._funk_text.partition(" an ")
                if an and ": " in rest:              # „Icom IC-7300 an COM5: Access denied“ – der Rest kommt von Hamlib
                    was = "%s %s %s" % (geraet, _t("an"), rest)
                else:
                    was = _t(self._funk_text)
                grund = "%s (%s)" % (_t("Kein Funkgerät verbunden"), was)
            else:
                grund = _t(self._kein_funk_text or "Kein Funkgerät verbunden")
            t = grund + " – " + _t("statt BAND läuft so lange der Ton-Wasserfall.")
        if self.ton.hinweis != t:
            self.ton.hinweis = t
            self.ton.update()

    def spektrum(self, zeilen):
        """Zeilen vom Funkgerät: [(von Hz, bis Hz, Pegel 0 … 160, Art, Stufen je dB)]."""
        if self._kein_funk and zeilen:
            self._kein_funk = False              # es kommen Zeilen: das Funkgerät ist da
            self._ersatz_pruefen()
        jetzt = time.monotonic()
        for von, bis, daten, art, je_db in zeilen:
            self.band.zeile(von, bis, daten, art, None, je_db)
            if self.band.ref_auto and not self.band.sendet:
                neu = self.refauto.zeile(daten, jetzt, self.band.ref_wert)
                if neu is not None:
                    self.refWunsch.emit(neu)

    def _spanne_gewaehlt(self, hz):
        self.refauto.neu(time.monotonic())
        self.spanneWunsch.emit(int(hz))

    def _band_klick(self, hz, genau):
        """Klick auf ein Signal im Band-Spektrum: so abstimmen, dass es auf der Rx-Frequenz liegt (genau: dorthin)."""
        if genau:
            dial = int(round(hz / 10.0)) * 10
        else:
            dial = int(round((hz - int(self.app.rx_freq)) / 100.0)) * 100
        self.refauto.neu(time.monotonic())
        self.abstimmen.emit(max(0, dial))

    def _rx_klick(self, f):
        app = self.app
        app.RxFreqSpinBox.setValue(f)
        if not app.cbHoldTxFreq.isChecked():
            app.TxFreqSpinBox.setValue(f)

    # ----- vom Hauptfenster -----
    def ton_sichtbar(self):
        if self.ton.isVisible():
            return True
        app = self.app
        return bool(getattr(app, "_wf_reiter_weg", False)) and self.stapel.currentWidget() is self.ton \
            and getattr(app, "wfHalter", None) is not None and app.wfHalter.currentWidget() is self

    def audio(self, d):
        """Ein Stück Ton vom Empfang (wie beim Wasserfall aus WSJT-X: base64, 16 Bit, 12 kHz)."""
        if np is None or not self.ton_sichtbar():
            return
        import base64
        pcm = np.frombuffer(base64.b64decode(d["pcm"]), dtype="<i2")
        self.ton.samples(pcm, d.get("t", 0))

    def marker(self, rx, tx):
        for b in (self.ton, self.band):
            b.rx, b.tx = int(rx), int(tx)
            b.update()

    def info(self, dial):
        from dxmonitor import band_of
        self.ton.band = band_of(int(dial))
        if self.band.hz != int(dial):
            self.refauto.neu(time.monotonic())
        self.band.hz_setzen(int(dial))

    def modus(self, mode):
        try:
            self.ton.periode_ms = int(float(getattr(self.app, "TRperiod", 15)) * 1000)
        except (TypeError, ValueError):
            self.ton.periode_ms = 15000
        self.band.periode_ms = self.ton.periode_ms
        self.band.modus = str(mode or "FT8")
        self.band.update()

    def rufzeichen(self, call, df, t_ms, kat, land="", fahne=None, dial=None):
        """Eine dekodierte Station für die Schilder: im Ton-Wasserfall bei ihrer Tonfrequenz, im Band-Spektrum bei
        Dial + Tonfrequenz (dial: worauf das Funkgerät beim Empfang stand)."""
        self.ton.rufzeichen(call, df, t_ms, kat, land, fahne)
        self.band.rufzeichen(call, df, t_ms, kat, land, fahne, dial)

    def leeren(self):
        self.ton.leeren()
        self.band.calls = []
        self.band.update()

    def sendet(self, an):
        self.band.sendet = bool(an)
        if an:
            self.refauto.neu(time.monotonic() + 1.0)
        self.band.update()

    def schliessen(self):
        """Beim Beenden: großes Fenster zurückholen (Lage merken)."""
        self.gross_zurueck()
