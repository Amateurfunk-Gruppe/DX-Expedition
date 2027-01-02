# -*- coding: utf-8 -*-
"""Thema „Retro“: ein Röhrengerät. Das Gehäuse ist ein Bild (retro_leer.jpg, 2048 × 1152); darauf liegen die
lebenden Anzeigen an den Stellen, die im Bild leer geblieben sind. Alle Maße sind Bildpunkte dieses Bildes;
das Fenster rechnet sie auf seine Größe um."""
import math
import os

from PyQt5.QtCore import Qt, QRect, QRectF, QPointF, QSize, QTimer
from PyQt5.QtGui import QColor, QFont, QPainter, QPixmap, QPen, QBrush, QRadialGradient, QLinearGradient
from PyQt5.QtWidgets import QWidget

BW, BH = 2048, 1152
HOLZ = QColor(26, 15, 8)
BILD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "retro_leer.jpg")

KOPF_BIS = 126                  # bis hierher reicht die Kopfzeile des Geräts; darunter liegt die Seite


class Gehaeuse(QWidget):
    """Zentrales Widget: zeichnet das Gerät und ordnet seine Teile nach Bildpunkten an."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._bild = QPixmap(BILD)
        self._skal = None
        self._skal_groesse = None
        self._teile = []                       # (Widget, (x0, y0, x1, y1), nur_auf_Funken)
        self.bei_mass = []                     # Funktionen, die bei jeder Größenänderung den Maßstab bekommen (Schriften)
        self.setAutoFillBackground(False)

    def minimumSizeHint(self):
        return QSize(1100, 620)

    def sizeHint(self):
        return QSize(1500, 844)

    def mass(self):
        s = min(self.width() / float(BW), self.height() / float(BH))
        return s, (self.width() - BW * s) / 2.0, (self.height() - BH * s) / 2.0

    def rect_von(self, r):
        s, ox, oy = self.mass()
        return QRect(int(round(ox + r[0] * s)), int(round(oy + r[1] * s)),
                     int(round((r[2] - r[0]) * s)), int(round((r[3] - r[1]) * s)))

    def setzen(self, widget, r, funken=True):
        """Widget an die Bildstelle r = (x0, y0, x1, y1) setzen; funken: nur auf der Seite Funken sichtbar."""
        widget.setParent(self)
        self._teile.append((widget, r, funken))
        widget.setGeometry(self.rect_von(r))
        widget.show()

    def farbe_bei(self, x, y):
        """Farbe des Bildes an einer Bildstelle (für Flächen, die das Bild an dieser Stelle abdecken sollen)."""
        if getattr(self, "_img", None) is None:
            self._img = self._bild.toImage()
        c = self._img.pixelColor(int(x), int(y))
        return (c.red(), c.green(), c.blue(), 255)

    def funken_an(self, an):
        for w, _r, funken in self._teile:
            if funken:
                w.setVisible(bool(an))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        for w, r, _f in self._teile:
            w.setGeometry(self.rect_von(r))
        for fn in self.bei_mass:
            fn(self.mass()[0])

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), HOLZ)
        s, ox, oy = self.mass()
        ziel = QRect(int(round(ox)), int(round(oy)), int(round(BW * s)), int(round(BH * s)))
        if self._skal is None or self._skal_groesse != ziel.size():
            self._skal = self._bild.scaled(ziel.size(), Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
            self._skal_groesse = ziel.size()
        p.drawPixmap(ziel.topLeft(), self._skal)


def skala(w):
    """Maßstab eines Teils: Breite des Widgets geteilt durch seine Breite im Bild."""
    g = w.parentWidget()
    return g.mass()[0] if g is not None and hasattr(g, "mass") else 1.0


def _schrift(familie, px, fett=False):
    f = QFont(familie)
    f.setPixelSize(max(6, int(px)))
    f.setBold(fett)
    return f


class Glanz(QWidget):
    """Text, der wie eine Ziffernröhre leuchtet (orange, mit Schein)."""

    def __init__(self, quelle, einheit="", parent=None):
        super().__init__(parent)
        self._quelle = quelle                  # Funktion → Text
        self._einheit = einheit
        self._text = None
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self._t = QTimer(self)
        self._t.timeout.connect(self._pruefen)
        self._t.start(120)

    def _pruefen(self):
        t = self._quelle()
        if t != self._text:
            self._text = t
            self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w, h = self.width(), self.height()
        p.setBrush(QColor(12, 7, 3, 235))
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(QRectF(0, 0, w, h), h * 0.12, h * 0.12)
        t = self._text if self._text is not None else self._quelle()
        f = _schrift("DejaVu Sans Mono", h * 0.62, True)
        fe = _schrift("DejaVu Sans Mono", h * 0.30, True)
        p.setFont(f)
        br = p.fontMetrics().horizontalAdvance(t)
        p.setFont(fe)
        be = p.fontMetrics().horizontalAdvance(" " + self._einheit) if self._einheit else 0
        x = (w - br - be) / 2.0
        for off, a, farbe in ((4, 26, QColor(255, 110, 20)), (2, 60, QColor(255, 130, 30)), (1, 90, QColor(255, 160, 60))):
            for dx, dy in ((-off, 0), (off, 0), (0, -off), (0, off)):
                p.setPen(farbe if False else QColor(farbe.red(), farbe.green(), farbe.blue(), a))
                p.setFont(f)
                p.drawText(QRectF(x + dx, dy, br + 10, h), Qt.AlignVCenter | Qt.AlignLeft, t)
        p.setFont(f)
        p.setPen(QColor(255, 214, 150))
        p.drawText(QRectF(x, 0, br + 10, h), Qt.AlignVCenter | Qt.AlignLeft, t)
        if self._einheit:
            p.setFont(fe)
            p.setPen(QColor(255, 176, 80))
            p.drawText(QRectF(x + br, h * 0.18, be + 10, h * 0.7), Qt.AlignBottom | Qt.AlignLeft, " " + self._einheit)


class Schild(QWidget):
    """Kleines Schild mit Text aus einer Funktion (z. B. Betriebsart CW oder FIL 3)."""

    def __init__(self, quelle, dunkel=True, parent=None):
        super().__init__(parent)
        self._quelle = quelle
        self._dunkel = dunkel
        self._text = None
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self._t = QTimer(self)
        self._t.timeout.connect(self._pruefen)
        self._t.start(250)

    def _pruefen(self):
        t = self._quelle()
        if t != self._text:
            self._text = t
            self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w, h = self.width(), self.height()
        if self._dunkel:
            p.setBrush(QColor(22, 15, 6))
            p.setPen(QPen(QColor(70, 56, 30), 2))
            farbe = QColor(238, 228, 200)
        else:
            p.setBrush(QColor(224, 214, 186))
            p.setPen(QPen(QColor(120, 106, 70), 2))
            farbe = QColor(48, 38, 22)
        p.drawRoundedRect(QRectF(1, 1, w - 2, h - 2), 4, 4)
        p.setFont(_schrift("DejaVu Serif", h * (0.60 if self._dunkel else 0.52), True))
        p.setPen(farbe)
        p.drawText(QRectF(0, 0, w, h), Qt.AlignCenter, self._text if self._text is not None else self._quelle())


class Nadel(QWidget):
    """Zeiger eines Messinstruments: Drehpunkt und Länge in Bildpunkten, Winkel aus einer Funktion
    (Grad, 0 = senkrecht nach oben, rechts positiv). Das Widget deckt das ganze Instrument ab."""

    def __init__(self, drehpunkt, laenge, schwanz, winkel_fn, bereich, parent=None):
        super().__init__(parent)
        self._dp = drehpunkt
        self._l, self._sw = laenge, schwanz
        self._fn = winkel_fn
        self._bereich = bereich                # Bildrechteck dieses Widgets
        self._w = None
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self._t = QTimer(self)
        self._t.timeout.connect(self._tick)
        self._t.start(40)

    def _tick(self):
        w = round(self._fn(), 2)
        if w != self._w:
            self._w = w
            self.update()

    def paintEvent(self, e):
        s = skala(self)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        x0, y0 = self._bereich[0], self._bereich[1]
        cx, cy = (self._dp[0] - x0) * s, (self._dp[1] - y0) * s
        a = math.radians(self._w if self._w is not None else self._fn())
        dx, dy = math.sin(a), -math.cos(a)
        # weicher Schatten, dann der Zeiger
        for off, farbe, br in ((3.0 * s, QColor(0, 0, 0, 50), 5.0 * s), (0.0, QColor(16, 12, 10), 3.2 * s)):
            p.setPen(QPen(farbe, max(1.0, br), Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(cx - dx * self._sw * s + off, cy - dy * self._sw * s + off),
                       QPointF(cx + dx * self._l * s + off, cy + dy * self._l * s + off))


class Anzeige(QWidget):
    """Textfeld im Gerät: dunkel hinterlegt, Text aus einer Funktion (Zeilen mit \\n)."""

    def __init__(self, quelle, farbe=(255, 160, 60), parent=None, grund=(12, 7, 3, 235), px=0.5, glanz=True):
        super().__init__(parent)
        self._quelle, self._farbe, self._grund, self._px, self._glanz = quelle, farbe, grund, px, glanz
        self._text = None
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self._t = QTimer(self)
        self._t.timeout.connect(self._pruefen)
        self._t.start(250)

    def _pruefen(self):
        t = self._quelle()
        if t != self._text:
            self._text = t
            self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w, h = self.width(), self.height()
        if self._grund:
            p.setBrush(QColor(*self._grund))
            p.setPen(Qt.NoPen)
            p.drawRoundedRect(QRectF(0, 0, w, h), h * 0.12, h * 0.12)
        t = self._text if self._text is not None else self._quelle()
        p.setFont(_schrift("DejaVu Sans Mono", h * self._px, True))
        r = QRectF(0, 0, w, h)
        if self._glanz:
            for dx, dy in ((-2, 0), (2, 0), (0, -2), (0, 2)):
                p.setPen(QColor(self._farbe[0], self._farbe[1] // 2, 10, 55))
                p.drawText(r.translated(dx, dy), Qt.AlignCenter | Qt.TextWordWrap, t)
        if self._glanz:
            p.setPen(QColor(min(255, self._farbe[0] + 10), min(255, self._farbe[1] + 50), min(255, self._farbe[2] + 90)))
        else:
            p.setPen(QColor(*self._farbe))
        p.drawText(r, Qt.AlignCenter | Qt.TextWordWrap, t)


class Band(QWidget):
    """Über der Reihe der Bandknöpfe im Bild: nimmt Klicks an und lässt das aktive Band glühen."""
    MITTEN = [("160", 76), ("80", 112), ("40", 149), ("30", 187), ("20", 227), ("17", 266), ("15", 304),
              ("12", 340), ("10", 378), ("6", 416), ("2", 452), ("70", 490)]
    Y = 331
    R = 18

    def __init__(self, fenster, rect_bild, parent=None):
        super().__init__(parent)
        self._f = fenster
        self._r = rect_bild
        self._jetzt = None
        self.setMouseTracking(True)
        self._t = QTimer(self)
        self._t.timeout.connect(self._tick)
        self._t.start(200)

    def _tick(self):
        j = getattr(self._f, "band_jetzt", None)
        if j != self._jetzt:
            self._jetzt = j
            self.update()

    def _bei(self, pos):
        s = skala(self)
        for name, x in self.MITTEN:
            bx, by = (x - self._r[0]) * s, (self.Y - self._r[1]) * s
            if (pos.x() - bx) ** 2 + (pos.y() - by) ** 2 <= (self.R * s) ** 2:
                return name
        return None

    def mousePressEvent(self, ev):
        n = self._bei(ev.pos())
        if n is not None:
            k = self._f.band_knoepfe.get(n)
            if k is not None:
                k.click()

    def mouseMoveEvent(self, ev):
        self.setCursor(Qt.PointingHandCursor if self._bei(ev.pos()) else Qt.ArrowCursor)

    def paintEvent(self, e):
        s = skala(self)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        if str(self._jetzt) != "20":                     # im Bild trägt der Knopf an dieser Stelle noch die Zahl des Nachbarn
            cx, cy = (227 - self._r[0]) * s, (self.Y - self._r[1]) * s
            r = self.R * s
            g0 = QRadialGradient(cx - r * 0.3, cy - r * 0.3, r * 1.3)
            g0.setColorAt(0.0, QColor(233, 215, 155))
            g0.setColorAt(1.0, QColor(150, 124, 66))
            p.setBrush(QBrush(g0))
            p.setPen(Qt.NoPen)
            p.drawEllipse(QPointF(cx, cy), r * 0.80, r * 0.80)
            p.setPen(QColor(42, 32, 16))
            p.setFont(_schrift("DejaVu Sans", r * 0.80, True))
            p.drawText(QRectF(cx - r, cy - r, 2 * r, 2 * r), Qt.AlignCenter, "20")
        if self._jetzt is None:
            return
        for name, x in self.MITTEN:
            if str(name) != str(self._jetzt):
                continue
            cx, cy = (x - self._r[0]) * s, (self.Y - self._r[1]) * s
            r = self.R * s
            g = QRadialGradient(cx, cy, r * 2.0)
            g.setColorAt(0.0, QColor(255, 190, 80, 230))
            g.setColorAt(0.5, QColor(255, 140, 30, 120))
            g.setColorAt(1.0, QColor(255, 120, 20, 0))
            p.setBrush(QBrush(g))
            p.setPen(Qt.NoPen)
            p.drawEllipse(QPointF(cx, cy), r * 2.0, r * 2.0)
            g2 = QRadialGradient(cx - r * 0.3, cy - r * 0.3, r * 1.2)
            g2.setColorAt(0.0, QColor(255, 246, 205))
            g2.setColorAt(0.6, QColor(255, 178, 64))
            g2.setColorAt(1.0, QColor(214, 120, 24))
            p.setBrush(QBrush(g2))
            p.setPen(QPen(QColor(120, 70, 10), max(1.0, 1.5 * s)))
            p.drawEllipse(QPointF(cx, cy), r, r)
            p.setPen(QColor(48, 26, 4))
            p.setFont(_schrift("DejaVu Sans", r * 0.80, True))
            p.drawText(QRectF(cx - r, cy - r, 2 * r, 2 * r), Qt.AlignCenter, str(name))


class Lampe(QWidget):
    """Betriebslampe oben rechts: grün bei Verbindung, sonst dunkelrot."""

    def __init__(self, quelle, parent=None, rund_grund=(176, 160, 112)):
        super().__init__(parent)
        self._quelle = quelle
        self._grund = rund_grund
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self._t = QTimer(self)
        self._t.timeout.connect(self.update)
        self._t.start(500)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w = min(self.width(), self.height())
        c = QPointF(self.width() / 2.0, self.height() / 2.0)
        an = bool(self._quelle())
        g = QRadialGradient(c.x() - w * 0.08, c.y() - w * 0.1, w * 0.5)
        if an:
            g.setColorAt(0.0, QColor(210, 255, 200))
            g.setColorAt(0.5, QColor(60, 200, 60))
            g.setColorAt(1.0, QColor(20, 110, 30))
        else:
            g.setColorAt(0.0, QColor(150, 70, 60))
            g.setColorAt(0.6, QColor(110, 30, 26))
            g.setColorAt(1.0, QColor(60, 14, 12))
        p.setBrush(QColor(*self._grund))
        p.setPen(Qt.NoPen)
        p.drawEllipse(c, w * 0.5, w * 0.5)
        p.setBrush(QBrush(g))
        p.setPen(QPen(QColor(40, 34, 20), 1.5))
        p.drawEllipse(c, w * 0.38, w * 0.38)


class Klick(QWidget):
    """Unsichtbare Klickfläche über einem Bauteil im Bild (Knopf, Schalter): ruft eine Funktion auf."""

    def __init__(self, tat, rund=False, parent=None):
        super().__init__(parent)
        self._tat = tat
        self._rund = rund
        self._druck = False
        self.setCursor(Qt.PointingHandCursor)

    def mousePressEvent(self, ev):
        self._druck = True
        self.update()

    def mouseReleaseEvent(self, ev):
        was = self._druck
        self._druck = False
        self.update()
        if was and self.rect().contains(ev.pos()):
            self._tat()

    def paintEvent(self, e):
        if not self._druck:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setBrush(QColor(0, 0, 0, 60))
        p.setPen(Qt.NoPen)
        if self._rund:
            p.drawEllipse(self.rect().adjusted(2, 2, -2, -2))
        else:
            p.drawRoundedRect(QRectF(self.rect()), 6, 6)


class Dreher(Klick):
    """Drehknopf im Bild: Mausrad oder Ziehen nach oben/unten dreht (rad(+1/-1)), ein Klick ruft tat() auf."""

    def __init__(self, rad, tat=None, rund=True, parent=None):
        super().__init__(tat or (lambda: None), rund=rund, parent=parent)
        self._rad = rad
        self._y0 = None
        self._bewegt = False

    def mousePressEvent(self, ev):
        self._y0 = ev.pos().y()
        self._bewegt = False
        super().mousePressEvent(ev)

    def mouseMoveEvent(self, ev):
        if self._y0 is None:
            return
        d = self._y0 - ev.pos().y()
        while abs(d) >= 10:
            self._bewegt = True
            self._rad(1 if d > 0 else -1)
            self._y0 -= 10 if d > 0 else -10
            d = self._y0 - ev.pos().y()

    def mouseReleaseEvent(self, ev):
        if self._bewegt:
            self._druck = False
            self.update()
        else:
            super().mouseReleaseEvent(ev)
        self._y0 = None

    def wheelEvent(self, ev):
        d = ev.angleDelta().y()
        if d:
            self._rad(1 if d > 0 else -1)
            ev.accept()


class Taste(QWidget):
    """Eine F-Taste im Bild: Beschriftung aus dem Programm (Name des Bausteins), Klick sendet ihn."""
    MITTEN = [1408, 1458, 1510, 1560, 1611, 1661, 1712, 1762, 1813]

    def __init__(self, nr, name_fn, tat, parent=None):
        super().__init__(parent)
        self._nr, self._name_fn, self._tat = nr, name_fn, tat
        self._name = None
        self._druck = False
        self.setCursor(Qt.PointingHandCursor)
        self._t = QTimer(self)
        self._t.timeout.connect(self._pruefen)
        self._t.start(500)

    def _pruefen(self):
        n = self._name_fn()
        if n != self._name:
            self._name = n
            self.update()

    def mousePressEvent(self, ev):
        self._druck = True
        self.update()

    def mouseReleaseEvent(self, ev):
        was = self._druck
        self._druck = False
        self.update()
        if was and self.rect().contains(ev.pos()):
            self._tat(bool(ev.modifiers() & Qt.ShiftModifier))

    def paintEvent(self, e):
        s = skala(self)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w = self.width()
        name = self._name if self._name is not None else self._name_fn()
        # Schild über der Taste
        p.setBrush(QColor(226, 216, 188))
        p.setPen(QPen(QColor(176, 164, 130), 1))
        p.drawRoundedRect(QRectF(2 * s, 2 * s, w - 4 * s, 30 * s), 3, 3)
        p.setPen(QColor(48, 38, 22))
        p.setFont(_schrift("DejaVu Sans", 15 * s, True))
        p.drawText(QRectF(0, 2 * s, w, 30 * s), Qt.AlignCenter, "F%d" % self._nr)
        # Tastenkappe
        top = (34 if not self._druck else 38) * s
        g = QLinearGradient(0, top, 0, top + 54 * s)
        g.setColorAt(0.0, QColor(244, 230, 190))
        g.setColorAt(1.0, QColor(214, 192, 140))
        p.setBrush(QBrush(g))
        p.setPen(QPen(QColor(60, 44, 24), max(1.0, 3 * s)))
        p.drawRoundedRect(QRectF(5 * s, top, w - 10 * s, 54 * s), 5, 5)
        p.setPen(QColor(40, 30, 16))
        px = 12 * s
        while px > 6:
            f = _schrift("DejaVu Sans", px, True)
            p.setFont(f)
            if p.fontMetrics().horizontalAdvance(name) <= w - 12 * s:
                break
            px -= 0.5
        p.drawText(QRectF(3 * s, top, w - 6 * s, 54 * s), Qt.AlignCenter, name)


def _loc_pos(loc):
    """Maidenhead-Locator (4 oder 6 Zeichen) → (Breite, Länge) in Grad, Mitte des Feldes."""
    try:
        l = loc.strip().upper()
        lon = (ord(l[0]) - 65) * 20 - 180 + int(l[2]) * 2
        lat = (ord(l[1]) - 65) * 10 - 90 + int(l[3])
        if len(l) >= 6:
            lon += (ord(l[4]) - 65) * (2.0 / 24) + (1.0 / 24)
            lat += (ord(l[5]) - 65) * (1.0 / 24) + (1.0 / 48)
        else:
            lon += 1.0
            lat += 0.5
        return lat, lon
    except Exception:
        return None


def _ziel_pos(lat, lon, az, km):
    """Zielpunkt auf der Kugel: Start, Peilung (Grad) und Entfernung (km)."""
    d = km / 6371.0
    a = math.radians(az)
    p1, l1 = math.radians(lat), math.radians(lon)
    p2 = math.asin(math.sin(p1) * math.cos(d) + math.cos(p1) * math.sin(d) * math.cos(a))
    l2 = l1 + math.atan2(math.sin(a) * math.sin(d) * math.cos(p1), math.cos(d) - math.sin(p1) * math.sin(p2))
    return math.degrees(p2), (math.degrees(l2) + 540.0) % 360.0 - 180.0


class GegenKarte(QWidget):
    """Gegenstation im Kartenrahmen: Rufzeichen, Land, Entfernung und Richtung, dazu die Karte mit der Linie von
    der eigenen Station (Locator aus den Einstellungen) zur Gegenstation."""

    def __init__(self, tafel, mein_locator_fn, parent=None, nur_karte=False):
        super().__init__(parent)
        self._nur_karte = nur_karte
        self._tafel = tafel
        self._mein = mein_locator_fn
        self._st = None
        self._t = QTimer(self)
        self._t.timeout.connect(self._pruefen)
        self._t.start(400)

    def _zustand(self):
        d = getattr(self._tafel, "daten", None)
        return (d.get("call") if d else None, d.get("km") if d else None, getattr(self._tafel, "cq_an", False),
                self._mein(), self._tafel.fahne.pixmap().cacheKey() if self._tafel.fahne.pixmap() else 0)

    def _pruefen(self):
        z = self._zustand()
        if z != self._st:
            self._st = z
            self.update()

    def paintEvent(self, e):
        s = skala(self)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w, h = self.width(), self.height()
        g = QLinearGradient(0, 0, 0, h)
        g.setColorAt(0.0, QColor(26, 52, 84))
        g.setColorAt(1.0, QColor(14, 32, 54))
        p.fillRect(self.rect(), QBrush(g))
        d = getattr(self._tafel, "daten", None)
        mein = _loc_pos(self._mein() or "")
        ziel = None
        if d and mein and d.get("km") is not None:
            ziel = _ziel_pos(mein[0], mein[1], d["az"], d["km"])
        # Karte: Ausschnitt um beide Punkte (sonst Europa)
        try:
            import cwk_karte as K
            land = K.land_pfad()
            xy = K.xy
        except Exception:
            land, xy = None, None
        if land is not None and xy is not None:
            a = xy(*mein) if mein else xy(50.0, 10.0)
            b = xy(*ziel) if ziel else a
            cx, cy = (a.x() + b.x()) / 2.0, (a.y() + b.y()) / 2.0
            bx = max(abs(a.x() - b.x()) * 1.7, 0.10)
            by = max(abs(a.y() - b.y()) * 1.7, 0.10 * h / float(w))
            sk = min(w / bx, h / by) if ziel else w / 0.16
            p.save()
            p.translate(w * 0.55, h * 0.58)
            p.scale(sk, sk)
            p.translate(-cx, -cy)
            p.setBrush(QColor(201, 190, 150))
            p.setPen(QPen(QColor(120, 108, 74), 1.0 / sk))
            p.drawPath(land)
            if ziel:
                p.setPen(QPen(QColor(244, 214, 196), 2.2 / sk, Qt.DashLine))
                p.drawLine(a, b)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(224, 48, 48))
                p.drawEllipse(a, 5.0 / sk, 5.0 / sk)
                p.setBrush(QColor(255, 255, 255))
                p.drawEllipse(b, 6.0 / sk, 6.0 / sk)
            p.restore()
        if self._nur_karte:
            return
        # Text links oben, auf einem dunklen Schleier damit er lesbar bleibt
        sch = QLinearGradient(0, 0, w * 0.62, 0)
        sch.setColorAt(0.0, QColor(10, 24, 42, 225))
        sch.setColorAt(1.0, QColor(10, 24, 42, 0))
        p.fillRect(QRectF(0, 0, w * 0.62, h * 0.62), QBrush(sch))
        p.setPen(QColor(234, 223, 192))
        p.setFont(_schrift("DejaVu Sans", 17 * s, False))
        p.drawText(QRectF(12 * s, 6 * s, w, 30 * s), Qt.AlignLeft | Qt.AlignVCenter, "G E G E N S T A T I O N")
        if not d:
            p.setPen(QColor(190, 180, 150))
            p.setFont(_schrift("DejaVu Sans", 16 * s, False))
            p.drawText(QRectF(12 * s, 50 * s, w, 30 * s), Qt.AlignLeft | Qt.AlignVCenter, "noch keine Station gelesen")
            return
        pm = self._tafel.fahne.pixmap()
        x = 12 * s
        if pm is not None and not pm.isNull():
            p.drawPixmap(QRectF(x, 46 * s, 44 * s, 29 * s), pm, QRectF(pm.rect()))
            x += 54 * s
        p.setPen(QColor(255, 255, 255))
        p.setFont(_schrift("DejaVu Sans", 38 * s, True))
        p.drawText(QRectF(x, 40 * s, w, 44 * s), Qt.AlignLeft | Qt.AlignVCenter, d.get("call", ""))
        p.setPen(QColor(234, 223, 192))
        p.setFont(_schrift("DejaVu Sans", 17 * s, False))
        p.drawText(QRectF(12 * s, 90 * s, w, 24 * s), Qt.AlignLeft | Qt.AlignVCenter, d.get("land", ""))
        p.setFont(_schrift("DejaVu Sans", 12 * s, False))
        p.setPen(QColor(200, 190, 160))
        p.drawText(QRectF(12 * s, 122 * s, w, 20 * s), Qt.AlignLeft | Qt.AlignVCenter,
                   "%s · CQ-Zone %s · ITU-Zone %s" % (d.get("kontinent", ""), d.get("cq", ""), d.get("itu", "")))
        if d.get("km") is not None:
            p.setPen(QColor(255, 154, 58))
            p.setFont(_schrift("DejaVu Sans", 30 * s, True))
            km = format(int(round(d["km"])), ",").replace(",", ".")
            p.drawText(QRectF(12 * s, 148 * s, w, 40 * s), Qt.AlignLeft | Qt.AlignVCenter, km + " km")
            p.setPen(QColor(234, 223, 192))
            p.setFont(_schrift("DejaVu Sans", 20 * s, False))
            p.drawText(QRectF(12 * s, 190 * s, w, 28 * s), Qt.AlignLeft | Qt.AlignVCenter,
                       "→ %d°   langer Weg %d°" % (round(d["az"]), round(d.get("az_lang", 0))))
        if getattr(self._tafel, "cq_an", False):
            p.setPen(QColor(120, 240, 120))
            p.setBrush(QColor(20, 70, 30, 230))
            p.setPen(Qt.NoPen)
            p.drawRoundedRect(QRectF(w - 96 * s, 8 * s, 84 * s, 26 * s), 5, 5)
            p.setPen(QColor(150, 255, 150))
            p.setFont(_schrift("DejaVu Sans", 14 * s, True))
            p.drawText(QRectF(w - 96 * s, 8 * s, 84 * s, 26 * s), Qt.AlignCenter, "ruft CQ")


class Kurve(QWidget):
    """Kleiner Schirm mit der Hüllkurve des Tons, der in den Decoder läuft (Puffer des Oszilloskops)."""

    def __init__(self, oszi, parent=None):
        super().__init__(parent)
        self._oszi = oszi
        self._t = QTimer(self)
        self._t.timeout.connect(self.update)
        self._t.start(100)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w, h = self.width(), self.height()
        p.setBrush(QColor(4, 22, 10))
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(QRectF(0, 0, w, h), 5, 5)
        puf = getattr(self._oszi, "_puffer", None)
        if puf is None or len(puf) < 20:
            return
        try:
            import numpy as np
            n = int(w // 2)
            blk = np.array_split(np.abs(np.asarray(puf, dtype=np.float32)), n)
            hk = np.array([b.max() if len(b) else 0.0 for b in blk])
            top = max(float(hk.max()), 0.02)
            ys = h - 4 - (hk / top) * (h - 10)
        except Exception:
            return
        pfad = [QPointF(i * (w / float(n)), float(ys[i])) for i in range(len(ys))]
        p.setPen(QPen(QColor(110, 255, 140), 2.0))
        for i in range(1, len(pfad)):
            p.drawLine(pfad[i - 1], pfad[i])
