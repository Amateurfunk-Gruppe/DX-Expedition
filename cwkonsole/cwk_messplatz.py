# -*- coding: utf-8 -*-
"""Messplatz-Optik: Punktmatrix-Schrift (5×7 aus Vierecken und Dreiecken), Gehäuse mit mattem Rand, Schrauben
und unscharfem Raumhintergrund. Wird nur im Thema „Messplatz“ benutzt."""
from PyQt5.QtCore import Qt, QPointF, QRectF
from PyQt5.QtGui import (QColor, QPainter, QPainterPath, QPixmap, QLinearGradient, QRadialGradient, QPolygonF,
                         QPalette, QFont)
from PyQt5.QtWidgets import QLabel, QWidget, QSizePolicy
from cwk_smeter import SMeter as _SMeter

GLYPHEN = {
'A':"01110 10001 10001 11111 10001 10001 10001",'B':"11110 10001 10001 11110 10001 10001 11110",
'C':"01110 10001 10000 10000 10000 10001 01110",'D':"11110 10001 10001 10001 10001 10001 11110",
'E':"11111 10000 10000 11110 10000 10000 11111",'F':"11111 10000 10000 11110 10000 10000 10000",
'G':"01110 10001 10000 10111 10001 10001 01111",'H':"10001 10001 10001 11111 10001 10001 10001",
'I':"01110 00100 00100 00100 00100 00100 01110",'J':"00111 00010 00010 00010 00010 10010 01100",
'K':"10001 10010 10100 11000 10100 10010 10001",'L':"10000 10000 10000 10000 10000 10000 11111",
'M':"10001 11011 10101 10101 10001 10001 10001",'N':"10001 11001 10101 10011 10001 10001 10001",
'O':"01110 10001 10001 10001 10001 10001 01110",'P':"11110 10001 10001 11110 10000 10000 10000",
'Q':"01110 10001 10001 10001 10101 10010 01101",'R':"11110 10001 10001 11110 10100 10010 10001",
'S':"01111 10000 10000 01110 00001 00001 11110",'T':"11111 00100 00100 00100 00100 00100 00100",
'U':"10001 10001 10001 10001 10001 10001 01110",'V':"10001 10001 10001 10001 10001 01010 00100",
'W':"10001 10001 10001 10101 10101 11011 10001",'X':"10001 10001 01010 00100 01010 10001 10001",
'Y':"10001 10001 01010 00100 00100 00100 00100",'Z':"11111 00001 00010 00100 01000 10000 11111",
'0':"a111b 10001 10001 10101 10001 10001 c111d",'1':"0a100 01100 00100 00100 00100 00100 01110",
'2':"a111b 10001 000ad 00ad0 0ad00 ad000 11111",'3':"a111b 10001 00001 00110 00001 10001 c111d",
'4':"00a10 0a110 ad010 10010 11111 00010 00010",'5':"11111 10000 1111b 00001 00001 10001 c111d",
'6':"a111b 10000 10000 1111b 10001 10001 c111d",'7':"11111 000ad 00ad0 0ad00 01000 01000 01000",
'8':"a111b 10001 10001 d111c 10001 10001 c111d",'9':"a111b 10001 10001 c1111 00001 00001 c111d",
' ':"00000 "*6+"00000",'.':"00000 00000 00000 00000 00000 11000 11000",':':"00000 11000 11000 00000 11000 11000 00000",
'-':"00000 00000 00000 11111 00000 00000 00000",'/':"00001 00010 00010 00100 01000 01000 10000",
'%':"11001 11010 00010 00100 01000 01011 10011",'?':"01110 10001 00001 00010 00100 00000 00100",'+':"00000 00100 00100 11111 00100 00100 00000",
    ',': "00000 00000 00000 00000 01100 00100 01000",
    '=': "00000 00000 11111 00000 11111 00000 00000",
    '*': "00000 00100 10101 01110 10101 00100 00000",
    '(': "00010 00100 01000 01000 01000 00100 00010",
    ')': "01000 00100 00010 00010 00010 00100 01000",
    '#': "01010 01010 11111 01010 11111 01010 01010",
    '!': "00100 00100 00100 00100 00100 00000 00100",
    '>': "10000 01000 00100 00010 00100 01000 10000",
    '<': "00001 00010 00100 01000 00100 00010 00001",
}


# Breite eines Zeichens in Punkten (Rasterbreite 5 + 1 Lücke); schmale Zeichen brauchen weniger
_BREIT = {":": 3, ".": 3, " ": 4, ",": 3, "!": 3, "(": 5, ")": 5}
_ERSATZ = {"–": "-", "—": "-", "°": "*", "·": ".", "▮": "#", "×": "X", "Ä": "A", "Ö": "O", "Ü": "U",
           "ä": "A", "ö": "O", "ü": "U", "ß": "S", "µ": "U"}


def _zeilen(zeichen):
    r = GLYPHEN.get(zeichen) or GLYPHEN["?"]
    return r.split()


def _aussen(g):
    """Zellen außerhalb des Zeichens (von außen erreichbar) – nur dort sitzen automatische Dreiecke."""
    R, C = len(g), 5
    H, W = R + 2, C + 2
    ex = [[False] * W for _ in range(H)]
    st = [(0, 0)]
    while st:
        a, b = st.pop()
        if not (0 <= a < H and 0 <= b < W) or ex[a][b]:
            continue
        if 1 <= a <= R and 1 <= b <= C and g[a - 1][b - 1]:
            continue
        ex[a][b] = True
        st += [(a + 1, b), (a - 1, b), (a, b + 1), (a, b - 1)]
    return ex


_DREIECKE = {}


def dreiecke(zeichen):
    """Dreiecke, die ein Zeichen rund machen: Liste (Zeile, Spalte, Form). Zeichen mit von Hand gesetzten
    Dreiecken (a b c d) bekommen keine zusätzlichen."""
    if zeichen in _DREIECKE:
        return _DREIECKE[zeichen]
    rows = _zeilen(zeichen)
    out = []
    if not any(ch in "".join(rows) for ch in "abcd"):
        g = [[c == "1" for c in r] for r in rows]
        R = len(g)
        ex = _aussen(g)

        def f(r, c):
            return 0 <= r < R and 0 <= c < 5 and g[r][c]
        for r in range(R):
            for c in range(5):
                if g[r][c] or not ex[r + 1][c + 1]:
                    continue
                u, d, l, rt = f(r - 1, c), f(r + 1, c), f(r, c - 1), f(r, c + 1)
                if u + d + l + rt != 2:
                    continue
                if rt and d and not f(r + 1, c + 1):
                    out.append((r, c, "a"))
                elif l and d and not f(r + 1, c - 1):
                    out.append((r, c, "b"))
                elif rt and u and not f(r - 1, c + 1):
                    out.append((r, c, "d"))
                elif l and u and not f(r - 1, c - 1):
                    out.append((r, c, "c"))
    _DREIECKE[zeichen] = out
    return out


def breite(text):
    """Breite von text in Rasterpunkten."""
    return sum(_BREIT.get(_norm(z), 6) for z in text)


def _norm(z):
    z = _ERSATZ.get(z, z)
    z = z.upper()
    return z if z in GLYPHEN else "?"


def _poly(form, x0, y0, x1, y1):
    if form == "a":          # unten rechts gefüllt
        p = [(x1, y0), (x1, y1), (x0, y1)]
    elif form == "b":        # unten links
        p = [(x0, y0), (x0, y1), (x1, y1)]
    elif form == "c":        # oben rechts
        p = [(x0, y0), (x1, y0), (x1, y1)]
    else:                    # d: oben links
        p = [(x0, y0), (x1, y0), (x0, y1)]
    return QPolygonF([QPointF(a, b) for a, b in p])


def punkte_zeichnen(p, text, x, y, zelle, farbe, lücke=1.0):
    """Zeichnet text als Punktschrift; (x, y) links oben, zelle = Kantenlänge eines Rasterpunkts in Pixeln."""
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(farbe))
    d = max(1.0, zelle - lücke)
    for ch in text:
        z = _norm(ch)
        for j, r in enumerate(_zeilen(z)):
            for i, c in enumerate(r):
                x0, y0 = x + i * zelle, y + j * zelle
                if c == "1":
                    p.drawRect(QRectF(x0, y0, d, d))
                elif c in "abcd":
                    p.drawPolygon(_poly(c, x0, y0, x0 + d, y0 + d))
        for r, c, form in dreiecke(z):
            x0, y0 = x + c * zelle, y + r * zelle
            p.drawPolygon(_poly(form, x0, y0, x0 + d, y0 + d))
        x += _BREIT.get(z, 6) * zelle
    return x


class PunktLabel(QLabel):
    """Wie QLabel, zeigt den Text aber als Punktschrift. Die Größe der Punkte richtet sich nach der Höhe und
    nach der Breite des Feldes."""

    def __init__(self, text="", parent=None, hoch=7):
        super().__init__(text, parent)
        self._hoch = hoch
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumHeight(14)

    def minimumSizeHint(self):
        return super().minimumSizeHint().expandedTo(self.sizeHint().boundedTo(self.maximumSize())) \
            if False else self.sizeHint() if False else super().minimumSizeHint()

    def zelle(self):
        t = self.text()
        h = max(1, self.height() - 2)
        w = max(1, self.width() - 2)
        n = max(1, breite(t) - 1)
        z = min(h / float(self._hoch), w / float(n))
        return max(1.0, z)

    def paintEvent(self, e):
        t = self.text()
        if not t:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        z = self.zelle()
        if z >= 3:
            z = float(int(z))              # ganze Pixel: scharfe Punkte
        tw = (breite(t) - 1) * z
        th = self._hoch * z
        al = self.alignment()
        if al & Qt.AlignLeft:
            x = 1
        elif al & Qt.AlignRight:
            x = self.width() - tw - 1
        else:
            x = (self.width() - tw) / 2.0
        y = (self.height() - th) / 2.0
        farbe = self.palette().color(QPalette.WindowText)
        punkte_zeichnen(p, t, x, y, z, farbe, 1.0 if z >= 3 else 0.6)


# ---------------------------------------------------------------------------------------- Gehäuse

RAND_AUSSEN = 14       # Abstand vom Fensterrand bis zum Rand des Geräts
RAND_BREIT = 13        # Breite des mattem Metallrands
INNEN = 20             # Luft zwischen Rand und Inhalt


def gehaeuse_abstand():
    return RAND_AUSSEN + RAND_BREIT + INNEN


class Gehaeuse(QWidget):
    """Zentrales Widget im Thema „Messplatz“: unscharfer Raum als Hintergrund, mattes Gehäuse mit Rand,
    Schrauben in den Ecken. Der Inhalt liegt in einem Layout mit dem Abstand gehaeuse_abstand()."""

    def __init__(self, grund="#e4e1d8", parent=None):
        super().__init__(parent)
        self._grund = QColor(grund)
        self._hint = None
        self._hint_groesse = None
        self.setAutoFillBackground(False)

    def _hintergrund(self, w, h):
        """Unscharfer Raum wie auf dem Foto des Geräts: heller, warmgrauer Raum, am Boden eine dunkle Tischkante.
        Die Farben stammen aus dem Foto; nichts Scharfes."""
        pm = QPixmap(w, h)
        pm.fill(QColor(168, 160, 156))
        q = QPainter(pm)
        q.setRenderHint(QPainter.Antialiasing, True)
        tisch = max(0.0, (h - RAND_AUSSEN - 3.0) / float(h))      # Tischkante beginnt knapp unter dem Gerät
        gr = QLinearGradient(0, 0, 0, h)
        gr.setColorAt(0.0, QColor(190, 184, 183))
        gr.setColorAt(max(0.01, tisch * 0.55), QColor(172, 164, 160))
        gr.setColorAt(max(0.02, tisch - 0.004), QColor(152, 145, 142))
        gr.setColorAt(min(0.999, tisch), QColor(66, 64, 68))
        gr.setColorAt(1.0, QColor(44, 43, 48))
        q.fillRect(0, 0, w, h, gr)
        flecken = [(0.12, 0.10, 0.30, "#fff6ea", 110), (0.88, 0.06, 0.28, "#ffffff", 90),
                   (0.01, 0.55, 0.20, "#8f877f", 70), (0.99, 0.55, 0.20, "#857d78", 70)]
        for fx, fy, fr, farbe, a in flecken:
            r = max(w, h) * fr
            rg = QRadialGradient(w * fx, h * fy, r)
            c0 = QColor(farbe)
            c0.setAlpha(a)
            c1 = QColor(farbe)
            c1.setAlpha(0)
            rg.setColorAt(0.0, c0)
            rg.setColorAt(1.0, c1)
            q.setBrush(rg)
            q.setPen(Qt.NoPen)
            q.drawEllipse(QPointF(w * fx, h * fy), r, r)
        q.end()
        return pm

    def paintEvent(self, e):
        w, h = self.width(), self.height()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        if self._hint is None or self._hint_groesse != (w, h):
            self._hint = self._hintergrund(w, h)
            self._hint_groesse = (w, h)
        p.drawPixmap(0, 0, self._hint)
        R = QRectF(RAND_AUSSEN, RAND_AUSSEN, w - 2 * RAND_AUSSEN, h - 2 * RAND_AUSSEN)
        # Schatten des Geräts: weicher Wurf nach unten und zu den Seiten, enger Kontaktschatten an der Unterkante
        p.setPen(Qt.NoPen)
        for i in range(14, 0, -1):
            p.setBrush(QColor(20, 18, 16, 9))
            p.drawRoundedRect(R.adjusted(-i * 0.8, -i * 0.3 + 6, i * 0.8, i + 8), 12 + i, 12 + i)
        for i in range(4, 0, -1):
            p.setBrush(QColor(10, 8, 8, 40))
            p.drawRoundedRect(R.adjusted(-i * 0.5, 1, i * 0.5, i + 2), 11 + i, 11 + i)
        # matter Rand: oben vom Licht getroffen, unten dunkler
        pfad = QPainterPath()
        pfad.addRoundedRect(R, 10, 10)
        gr = QLinearGradient(R.topLeft(), R.bottomLeft())
        gr.setColorAt(0.0, QColor(84, 98, 144))
        gr.setColorAt(0.5, QColor(62, 74, 116))
        gr.setColorAt(1.0, QColor(40, 48, 80))
        p.fillPath(pfad, gr)
        # Kantenlicht außen: oben/links hell, unten/rechts dunkel
        p.setBrush(Qt.NoBrush)
        lk = QLinearGradient(R.topLeft(), R.bottomRight())
        lk.setColorAt(0.0, QColor(190, 200, 230, 190))
        lk.setColorAt(0.5, QColor(120, 132, 170, 60))
        lk.setColorAt(1.0, QColor(10, 14, 30, 190))
        from PyQt5.QtGui import QPen
        p.setPen(QPen(lk, 1.6))
        p.drawRoundedRect(R.adjusted(0.8, 0.8, -0.8, -0.8), 9.5, 9.5)
        # Platte
        P = R.adjusted(RAND_BREIT, RAND_BREIT, -RAND_BREIT, -RAND_BREIT)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(18, 22, 32))
        p.drawRoundedRect(P.adjusted(-1.5, -1.5, 1.5, 1.5), 4, 4)
        pg = QLinearGradient(P.topLeft(), P.bottomLeft())
        pg.setColorAt(0.0, self._grund.lighter(106))
        pg.setColorAt(1.0, self._grund.darker(104))
        p.setBrush(pg)
        p.drawRoundedRect(P, 3, 3)
        # Schatten des Rands auf der Platte
        for i in range(5):
            p.setBrush(Qt.NoBrush)
            p.setPen(QColor(0, 0, 0, 34 - i * 7))
            p.drawRoundedRect(P.adjusted(i, i, -i, -i), 3, 3)
        # Schrauben
        for sx, sy in ((P.left() + 11, P.top() + 11), (P.right() - 11, P.top() + 11),
                       (P.left() + 11, P.bottom() - 11), (P.right() - 11, P.bottom() - 11),
                       (P.left() + 11, P.center().y()), (P.right() - 11, P.center().y())):
            self._schraube(p, sx, sy, 7.5)

    @staticmethod
    def _schraube(p, x, y, r):
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 60))
        p.drawEllipse(QPointF(x + 1.2, y + 1.6), r + 0.6, r + 0.6)
        rg = QRadialGradient(x - r * 0.35, y - r * 0.4, r * 1.5)
        rg.setColorAt(0.0, QColor(226, 214, 190))
        rg.setColorAt(0.55, QColor(150, 138, 114))
        rg.setColorAt(1.0, QColor(84, 76, 62))
        p.setBrush(rg)
        p.drawEllipse(QPointF(x, y), r, r)
        p.setPen(QColor(48, 42, 34, 230))
        k = r * 0.55
        p.drawLine(QPointF(x - k, y - k * 0.2), QPointF(x + k, y + k * 0.2))
        p.drawLine(QPointF(x - k * 0.2, y + k), QPointF(x + k * 0.2, y - k))


class Logo(QWidget):
    """Marke CWK: roter, schräger Block mit weißer Kursivschrift und zwei Balken darunter."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(140, 46)

    def paintEvent(self, ev):
        from PyQt5.QtGui import QPainter, QPolygonF, QFont, QColor, QPen
        from PyQt5.QtCore import QPointF, Qt
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        rot = QColor("#8d1c36")
        p.setPen(Qt.NoPen)
        p.setBrush(rot)
        p.drawPolygon(QPolygonF([QPointF(14, 4), QPointF(136, 4), QPointF(126, 34), QPointF(4, 34)]))
        f = QFont("Arial Black", 19)
        f.setItalic(True)
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor("#ffffff"))
        p.drawText(14, 4, 112, 30, Qt.AlignCenter, "CWK")
        p.setPen(Qt.NoPen)
        p.setBrush(rot)
        p.drawPolygon(QPolygonF([QPointF(8, 38), QPointF(50, 38), QPointF(48, 43), QPointF(6, 43)]))
        p.drawPolygon(QPolygonF([QPointF(56, 38), QPointF(98, 38), QPointF(96, 43), QPointF(54, 43)]))


class Tafel(QWidget):
    """Eine Tafel des Messplatzes: roter Titelstreifen mit Überschrift links und kleinem Hinweis rechts, darunter
    der Inhalt auf cremefarbener Fläche mit dunkelrotem Rand. Der Inhalt kommt in self.inhalt (ein QVBoxLayout)."""

    BAND = 24

    def __init__(self, titel, hinweis="", parent=None):
        super().__init__(parent)
        from PyQt5.QtWidgets import QVBoxLayout
        self._titel, self._hinweis = titel, hinweis
        self.inhalt = QVBoxLayout(self)
        self.inhalt.setContentsMargins(8, self.BAND + 4, 8, 6)
        self.inhalt.setSpacing(4)
        self.setStyleSheet("QFrame#tafel { border: none; background: transparent; }")

    def hinweis_setzen(self, t):
        self._hinweis = t
        self.update()

    def paintEvent(self, e):
        from PyQt5.QtGui import QPen
        w, h = self.width(), self.height()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        rot = QColor("#8d1c36")
        R = QRectF(0.75, 0.75, w - 1.5, h - 1.5)
        gr = QLinearGradient(0, 0, 0, h)
        gr.setColorAt(0.0, QColor("#f4f2ea"))
        gr.setColorAt(1.0, QColor("#dcd9cf"))
        p.setPen(QPen(rot, 1.5))
        p.setBrush(gr)
        p.drawRoundedRect(R, 4, 4)
        pfad = QPainterPath()
        pfad.addRoundedRect(QRectF(0.75, 0.75, w - 1.5, self.BAND), 4, 4)
        pfad.addRect(QRectF(0.75, self.BAND / 2.0, w - 1.5, self.BAND / 2.0))
        pfad.setFillRule(Qt.WindingFill)
        bg = QLinearGradient(0, 0, 0, self.BAND)
        bg.setColorAt(0.0, QColor("#a42642"))
        bg.setColorAt(1.0, QColor("#7a152d"))
        p.setPen(Qt.NoPen)
        p.fillPath(pfad, bg)
        f = QFont(self.font())
        f.setBold(True)
        f.setPixelSize(13)
        f.setLetterSpacing(QFont.AbsoluteSpacing, 1.4)
        p.setFont(f)
        p.setPen(QColor("#ffffff"))
        p.drawText(QRectF(10, 0, w - 20, self.BAND), Qt.AlignVCenter | Qt.AlignLeft, self._titel)
        if self._hinweis:
            f2 = QFont(self.font())
            f2.setBold(True)
            f2.setPixelSize(10)
            f2.setLetterSpacing(QFont.AbsoluteSpacing, 0.8)
            p.setFont(f2)
            p.setPen(QColor(255, 255, 255, 205))
            p.drawText(QRectF(10, 0, w - 20, self.BAND), Qt.AlignVCenter | Qt.AlignRight, self._hinweis)


class Oszilloskop(QWidget):
    """Grüne Röhre: oben das Signal, das in den Decoder läuft (Hüllkurve der letzten Zehntelsekunden),
    unten der Ton mit seiner Frequenz als Sinus. Die Abtastwerte kommen von samples()."""

    RATE = 12000

    def __init__(self, parent=None):
        super().__init__(parent)
        self.ton_hz = 600
        self._puffer = None
        self._anz = int(self.RATE * 0.6)
        self.setMinimumHeight(120)
        from PyQt5.QtCore import QTimer
        self._uhr = QTimer(self)
        self._uhr.timeout.connect(self.update)
        self._uhr.start(60)

    def samples(self, pcm):
        try:
            import numpy as np
        except Exception:
            return
        x = np.asarray(pcm, dtype=np.float32)
        if len(x) == 0:
            return
        if np.max(np.abs(x)) > 2.0:
            x = x / 32768.0
        if self._puffer is None:
            self._puffer = np.zeros(self._anz, dtype=np.float32)
        if len(x) >= self._anz:
            self._puffer = x[-self._anz:].copy()
        else:
            self._puffer = np.concatenate((self._puffer[len(x):], x))

    def paintEvent(self, e):
        from PyQt5.QtGui import QPen, QFont
        w, h = self.width(), self.height()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        Rg = QRectF(1, 1, w - 2, h - 2)
        p.setPen(QPen(QColor(24, 28, 26), 3))
        p.setBrush(QColor(8, 20, 14))
        p.drawRoundedRect(Rg, 8, 8)
        rg = QRadialGradient(w / 2.0, h / 2.0, max(w, h) * 0.65)
        rg.setColorAt(0.0, QColor(18, 52, 34))
        rg.setColorAt(1.0, QColor(5, 16, 10))
        p.setPen(Qt.NoPen)
        p.setBrush(rg)
        p.drawRoundedRect(Rg.adjusted(4, 4, -4, -4), 6, 6)
        sx0, sy0, sx1, sy1 = 14.0, 22.0, w - 14.0, h - 22.0
        p.setPen(QPen(QColor(60, 150, 100, 90), 1))
        for i in range(11):
            x = sx0 + (sx1 - sx0) * i / 10.0
            p.drawLine(QPointF(x, sy0), QPointF(x, sy1))
        for j in range(7):
            y = sy0 + (sy1 - sy0) * j / 6.0
            p.drawLine(QPointF(sx0, y), QPointF(sx1, y))
        hy = sy0 + (sy1 - sy0) * 0.27
        ty = sy0 + (sy1 - sy0) * 0.74
        f = QFont(self.font())
        f.setPixelSize(10)
        p.setFont(f)
        p.setPen(QColor(110, 220, 160, 190))
        p.drawText(QRectF(sx0, 4, 260, 16), Qt.AlignLeft | Qt.AlignVCenter, "CH1  DECODER-EINGANG · 100 ms/DIV")
        p.drawText(QRectF(sx0, sy1 + 4, 300, 16), Qt.AlignLeft | Qt.AlignVCenter,
                   "CH2  TON %d Hz · 0,5 ms/DIV" % self.ton_hz)
        # Signal: Betrag je Pixelspalte (wie der Tastenhub im Decoder)
        n = int(sx1 - sx0)
        gl = QPen(QColor(120, 255, 180), 1.6)
        try:
            import numpy as np
            if self._puffer is not None and n > 4:
                x = np.abs(self._puffer)
                seg = len(x) // n
                if seg > 0:
                    m = x[:seg * n].reshape(n, seg).max(axis=1)
                    top = max(0.02, float(m.max()))
                    m = m / top
                    amp = (sy1 - sy0) * 0.22
                    p.setPen(QPen(QColor(120, 255, 180, 60), 4))
                    for i in range(n):
                        a = float(m[i]) * amp
                        p.drawLine(QPointF(sx0 + i, hy - a), QPointF(sx0 + i, hy + a))
                    p.setPen(gl)
                    for i in range(n):
                        a = float(m[i]) * amp
                        p.drawLine(QPointF(sx0 + i, hy - a), QPointF(sx0 + i, hy + a))
        except Exception:
            pass
        p.setPen(QPen(QColor(120, 255, 180, 70), 1))
        p.drawLine(QPointF(sx0, hy), QPointF(sx1, hy))
        # Sinus des Tons, ruhig stehend
        import math
        amp2 = (sy1 - sy0) * 0.2
        zyk = max(2.0, min(8.0, self.ton_hz / 150.0))
        pf = QPainterPath()
        for i in range(int(sx1 - sx0) + 1):
            x = sx0 + i
            y = ty - amp2 * math.sin(2 * math.pi * zyk * i / (sx1 - sx0))
            if i == 0:
                pf.moveTo(x, y)
            else:
                pf.lineTo(x, y)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(120, 255, 180, 70), 4))
        p.drawPath(pf)
        p.setPen(QPen(QColor(150, 255, 200), 1.6))
        p.drawPath(pf)


class AutoLabel(QLabel):
    """Beschriftung, die nur dasteht, solange sie Text hat (sonst nimmt sie keine Zeile)."""

    def setText(self, t):
        super().setText(t)
        self.setVisible(bool(t))


class Kompakt(QWidget):
    """Behälter, der nicht größer sein will, als er mindestens sein muss – damit eine Rollfläche ihn auf die
    Höhe des Fensters bringt, statt ihn auf seine Wunschhöhe zu ziehen."""

    def sizeHint(self):
        return self.minimumSizeHint()

    def heightForWidth(self, w):
        l = self.layout()
        return l.minimumHeightForWidth(w) if l is not None else -1


class Platte(QWidget):
    """Dunkelrote Platte um ein orange Display, mit warmem Licht an den beiden Seiten. Das Display steht
    in self.inhalt; mit() baut Platte und Inhalt in einem Zug."""

    RAND = 8

    def __init__(self, parent=None):
        super().__init__(parent)
        from PyQt5.QtWidgets import QVBoxLayout
        self.inhalt = QVBoxLayout(self)
        self.inhalt.setContentsMargins(self.RAND, self.RAND, self.RAND, self.RAND)
        self.inhalt.setSpacing(0)

    @classmethod
    def mit(cls, widget, dehnen=1):
        p = cls()
        p.inhalt.addWidget(widget, dehnen)
        return p

    def paintEvent(self, e):
        w, h = self.width(), self.height()
        q = QPainter(self)
        q.setRenderHint(QPainter.Antialiasing, True)
        gr = QLinearGradient(0, 0, 0, h)
        gr.setColorAt(0.0, QColor("#8a1d36"))
        gr.setColorAt(1.0, QColor("#5e1226"))
        q.setPen(Qt.NoPen)
        q.setBrush(gr)
        q.drawRoundedRect(QRectF(0, 0, w, h), 7, 7)
        for x0, x1 in ((0.0, 24.0), (float(w), w - 24.0)):
            lg = QLinearGradient(x0, 0, x1, 0)
            lg.setColorAt(0.0, QColor(255, 150, 60, 130))
            lg.setColorAt(1.0, QColor(255, 150, 60, 0))
            q.setBrush(lg)
            q.drawRoundedRect(QRectF(0, 0, w, h), 7, 7)


class SMeterOrange(_SMeter):
    """Signalstärke als orange Anzeige: S-Wert in Punktschrift und ein Balken – dieselben Werte wie das Zeigerinstrument."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(120, 90)

    def sizeHint(self):
        from PyQt5.QtCore import QSize
        return QSize(220, 110)

    @staticmethod
    def _s_text(db):
        if db is None:
            return "S -"
        if db >= 0:
            return "S9+%d" % int(round(db)) if db >= 1 else "S9"
        s = int(round(9 + db / 6.0))
        return "S%d" % max(0, min(9, s))

    def paintEvent(self, e):
        from PyQt5.QtGui import QPen
        w, h = self.width(), self.height()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        gr = QLinearGradient(0, 0, 0, h)
        gr.setColorAt(0.0, QColor("#f88a22"))
        gr.setColorAt(1.0, QColor("#ee7c18"))
        p.setPen(QPen(QColor("#ece9e0"), 3))
        p.setBrush(gr)
        p.drawRoundedRect(QRectF(1.5, 1.5, w - 3, h - 3), 8, 8)
        braun = QColor("#4a1d07")
        if self.tx is not None or self.tx_aktiv:
            text = "TX"
        else:
            text = self._s_text(self.db)
        zeile = max(14, int(h * 0.52))
        zelle = max(2, int(min(zeile / 7.0, (w - 24) / float(max(6, breite(text))))))
        tw = breite(text) * zelle
        punkte_zeichnen(p, text, (w - tw) / 2.0, h * 0.14, zelle, braun)
        n = 22
        bx, bw = 14.0, w - 28.0
        sw = bw / n
        an = int(round(self.stand * n))
        by, bh = h - 24.0, 10.0
        for i in range(n):
            f = QColor(braun) if i < an else QColor(braun.red(), braun.green(), braun.blue(), 45)
            p.setPen(Qt.NoPen)
            p.setBrush(f)
            hh = bh * (0.45 + 0.55 * (i + 1) / n)
            p.drawRect(QRectF(bx + i * sw, by + (bh - hh), sw - 2.0, hh))

