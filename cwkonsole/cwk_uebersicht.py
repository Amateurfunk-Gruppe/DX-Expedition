# -*- coding: utf-8 -*-
"""Reiter „Übersicht“ der Tastungs-Statistik: Kacheln mit Verlaufslinie, Kurven Maschine und Mensch je Tag,
Aufteilung nach Tastung. Zeigt keine Rufzeichen – das Bild kann so in einen Beitrag."""
import math
import os
import time

from PyQt5.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt5.QtGui import QColor, QFont, QFontInfo, QFontMetricsF, QLinearGradient, QPainter, QPainterPath, QPen
from PyQt5.QtWidgets import (QButtonGroup, QFileDialog, QFrame, QHBoxLayout, QLabel, QMessageBox, QPushButton,
                             QSizePolicy, QVBoxLayout, QWidget)

import cwk_farben as F
import cwk_sprache
import cwk_statistik as S

ZEITRAEUME = [("7 Tage", 7), ("30 Tage", 30), ("90 Tage", 90), ("1 Jahr", 365)]
WOCHENTAG = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
MONAT = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober",
         "November", "Dezember"]
MENSCH_TEXT = "Mensch (Paddle, Bug, Handtaste)"


def farben():
    """Kurvenfarben (Maschine, Mensch) passend zum hellen oder dunklen Thema."""
    return ("#e76624", "#338ced") if F.dunkel() else ("#f47230", "#257de0")


def datum_lang(t):
    g = time.gmtime(t)
    if cwk_sprache.englisch():
        return "%s, %d %s %d" % (cwk_sprache.t(WOCHENTAG[g.tm_wday]), g.tm_mday, cwk_sprache.t(MONAT[g.tm_mon - 1]), g.tm_year)
    return "%s, %d. %s %d" % (WOCHENTAG[g.tm_wday], g.tm_mday, MONAT[g.tm_mon - 1], g.tm_year)


def dauer_text(sek):
    m = int(round(sek / 60.0))
    if m < 60:
        return "%d min" % m
    return "%d h %02d min" % (m // 60, m % 60)


def glatte_linie(punkte):
    """Weiche Kurve durch alle Punkte (monoton: schießt nicht über die Werte hinaus, nie unter null)."""
    p = QPainterPath(QPointF(*punkte[0]))
    n = len(punkte)
    if n < 3:
        for x, y in punkte[1:]:
            p.lineTo(x, y)
        return p
    xs = [q[0] for q in punkte]
    ys = [q[1] for q in punkte]
    d = [(ys[i + 1] - ys[i]) / ((xs[i + 1] - xs[i]) or 1e-9) for i in range(n - 1)]
    m = [d[0]] + [0.0 if d[i - 1] * d[i] <= 0 else (d[i - 1] + d[i]) / 2 for i in range(1, n - 1)] + [d[-1]]
    for i in range(n - 1):
        if d[i] == 0:
            m[i] = m[i + 1] = 0.0
            continue
        a, b = m[i] / d[i], m[i + 1] / d[i]
        q = a * a + b * b
        if q > 9:
            t = 3 / math.sqrt(q)
            m[i], m[i + 1] = t * a * d[i], t * b * d[i]
    for i in range(n - 1):
        h = xs[i + 1] - xs[i]
        p.cubicTo(QPointF(xs[i] + h / 3, ys[i] + m[i] * h / 3), QPointF(xs[i + 1] - h / 3, ys[i + 1] - m[i + 1] * h / 3),
                  QPointF(xs[i + 1], ys[i + 1]))
    return p


def schritte(hoechst):
    """Runde Teilung der senkrechten Achse: (Schritt, Obergrenze), höchstens 5 Linien."""
    hoechst = max(1, hoechst)
    for s in (1, 2, 5, 10, 20, 25, 50, 100, 200, 500, 1000, 2000, 5000):
        if hoechst / s <= 5:
            return s, s * math.ceil(hoechst / s)
    return hoechst, hoechst


def _font(px, fett=False, basis=None):
    f = QFont(basis) if basis is not None else QFont()
    f.setPixelSize(max(7, int(px)))
    f.setBold(fett)
    return f


class Linie(QWidget):
    """Kleine Verlaufslinie unten in einer Kachel."""

    def __init__(self):
        super().__init__()
        self.werte, self.farbe = [], "#888888"
        self.setMinimumHeight(30)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def setzen(self, werte, farbe):
        self.werte, self.farbe = list(werte), farbe
        self.update()

    def paintEvent(self, _ev):
        if len(self.werte) < 2 or not any(self.werte):
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 3, -1, -2)
        hoch = max(self.werte)
        n = len(self.werte)
        pkt = [(r.left() + r.width() * i / (n - 1), r.bottom() - r.height() * v / hoch) for i, v in enumerate(self.werte)]
        p.setPen(QPen(QColor(self.farbe), 1.6))
        p.drawPath(glatte_linie(pkt) if n <= 120 else self._gerade(pkt))

    @staticmethod
    def _gerade(pkt):
        q = QPainterPath(QPointF(*pkt[0]))
        for x, y in pkt[1:]:
            q.lineTo(x, y)
        return q


class Kachel(QFrame):
    def __init__(self, titel):
        super().__init__()
        self.setObjectName("karte")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 8)
        lay.setSpacing(2)
        self.titel = QLabel(titel)
        self.titel.setObjectName("kachel_titel")
        self.wert = QLabel("–")
        self.wert.setObjectName("kachel_wert")
        self.zusatz = QLabel("")
        self.zusatz.setObjectName("kachel_zusatz")
        self.zusatz.setWordWrap(True)
        self.linie = Linie()
        for w in (self.titel, self.wert, self.zusatz):
            lay.addWidget(w)
        lay.addStretch(1)
        lay.addWidget(self.linie)

    def setzen(self, wert, zusatz, werte, farbe):
        self.wert.setText(wert)
        self.zusatz.setText(zusatz)
        self.linie.setzen(werte, farbe)


class Verlauf(QWidget):
    """Zwei weiche Kurven je Tag: Maschine und Mensch. Maus darüber zeigt die Zahlen des Tages."""

    def __init__(self):
        super().__init__()
        self.tage, self.maschine, self.mensch = [], [], []
        self.contests = []                   # je Tag die Namen der Conteste aus dem Contest-Kalender
        self.hover = None
        self._x = []
        self.setMouseTracking(True)
        self.setMinimumHeight(230)

    def setzen(self, tage, maschine, mensch, contests=None):
        self.tage, self.maschine, self.mensch = list(tage), list(maschine), list(mensch)
        self.contests = list(contests) if contests and len(contests) == len(self.tage) else [[] for _ in self.tage]
        if self.hover is not None and self.hover >= len(self.tage):
            self.hover = None
        self.update()

    def _flaeche(self):
        px = QFontInfo(self.font()).pixelSize()
        return QRectF(self.rect()).adjusted(px * 2.6, px * 2.4, -px * 1.0, -px * 2.0), px

    def mouseMoveEvent(self, ev):
        if not self._x:
            return
        x = ev.pos().x()
        i = min(range(len(self._x)), key=lambda k: abs(self._x[k] - x))
        if i != self.hover:
            self.hover = i
            self.update()

    def leaveEvent(self, _ev):
        if self.hover is not None:
            self.hover = None
            self.update()

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r, px = self._flaeche()
        text, mut, linie = QColor(F.f("text")), QColor(F.f("text_mut")), QColor(F.f("rand_mut"))
        f_ma, f_me = farben()
        # Legende oben links
        p.setFont(_font(px * 0.92, basis=self.font()))
        x = r.left() - px * 2.2
        for name, fb in (("Maschine", f_ma), (MENSCH_TEXT, f_me)):
            p.setPen(QPen(QColor(fb), 2.5))
            p.drawLine(QPointF(x, px * 0.9), QPointF(x + px * 1.1, px * 0.9))
            p.setPen(text)
            p.drawText(QPointF(x + px * 1.5, px * 1.25), name)
            x += px * 1.5 + QFontMetricsF(p.font()).width(name) + px * 1.6
        f_ct = QColor(F.f("text_mut"))          # neutral – Orange und Blau gehören den Kurven
        if any(self.contests):
            band = QColor(f_ct)
            band.setAlpha(45)
            p.setPen(Qt.NoPen)
            p.setBrush(band)
            p.drawRect(QRectF(x, px * 0.45, px * 1.1, px * 0.9))
            p.setPen(text)
            p.drawText(QPointF(x + px * 1.5, px * 1.25), "Contest-Tag")
        n = len(self.tage)
        if n < 2:
            return
        if not any(self.maschine) and not any(self.mensch):
            p.setPen(mut)
            p.drawText(r, Qt.AlignCenter, "In diesem Zeitraum noch keine Station sicher erkannt")
            self._x = []
            return
        schritt, oben = schritte(max(max(self.maschine), max(self.mensch)))
        y_von = lambda v: r.bottom() - r.height() * v / oben
        self._x = [r.left() + r.width() * i / (n - 1) for i in range(n)]
        # Gitter und Achsenbeschriftung (zurückhaltend)
        p.setFont(_font(px * 0.85, basis=self.font()))
        fm = QFontMetricsF(p.font())
        for k in range(0, int(oben) + 1, int(schritt)):
            y = y_von(k)
            p.setPen(QPen(linie, 1, Qt.SolidLine if k == 0 else Qt.DotLine))
            p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
            p.setPen(mut)
            p.drawText(QRectF(r.left() - px * 2.6, y - px, px * 2.2, px * 2), Qt.AlignRight | Qt.AlignVCenter, str(k))
        # Contest-Tage (aus dem Contest-Kalender): graues Band hinter den Kurven, oben „Contest“
        if any(self.contests):
            halb = (self._x[1] - self._x[0]) / 2.0
            band = QColor(f_ct)
            band.setAlpha(30)
            i = 0
            while i < n:
                if not self.contests[i]:
                    i += 1
                    continue
                j = i
                while j + 1 < n and self.contests[j + 1]:
                    j += 1
                a, b = max(r.left(), self._x[i] - halb), min(r.right(), self._x[j] + halb)
                p.fillRect(QRectF(a, r.top(), b - a, r.height()), band)
                p.setPen(f_ct)
                p.setFont(_font(px * 0.8, basis=self.font()))
                if QFontMetricsF(p.font()).width("Contest") + px * 0.6 < b - a:
                    p.drawText(QRectF(a, r.top() - px * 1.15, b - a, px * 1.1), Qt.AlignHCenter | Qt.AlignBottom, "Contest")
                i = j + 1
        jede = max(1, math.ceil(n / 8.0))
        for i in range(0, n, jede):
            g = time.strptime(self.tage[i], "%Y-%m-%d")
            t = "%02d.%02d." % (g.tm_mday, g.tm_mon)
            w = fm.width(t)
            x = min(max(self._x[i] - w / 2, r.left() - px), r.right() - w)
            p.drawText(QPointF(x, r.bottom() + px * 1.5), t)
        # Kurven: leichte Fläche, darauf die Linie
        for werte, fb in ((self.mensch, f_me), (self.maschine, f_ma)):
            pkt = [(self._x[i], y_von(v)) for i, v in enumerate(werte)]
            pfad = glatte_linie(pkt)
            unten = QPainterPath(pfad)
            unten.lineTo(self._x[-1], r.bottom())
            unten.lineTo(self._x[0], r.bottom())
            unten.closeSubpath()
            g = QLinearGradient(0, r.top(), 0, r.bottom())
            c1, c2 = QColor(fb), QColor(fb)
            c1.setAlpha(55)
            c2.setAlpha(0)
            g.setColorAt(0, c1)
            g.setColorAt(1, c2)
            p.fillPath(unten, g)
            p.setPen(QPen(QColor(fb), 2.2))
            p.drawPath(pfad)
        # Punkte je Tag (bis 31 Tage): Maschine groß, Mensch klein darüber – gleiche Werte bleiben beide sichtbar
        if n <= 31:
            for werte, fb, rad in ((self.maschine, f_ma, 5.0), (self.mensch, f_me, 3.2)):
                p.setPen(QPen(QColor(F.f("flaeche")), 1.5))
                p.setBrush(QColor(fb))
                for i, v in enumerate(werte):
                    if v:
                        p.drawEllipse(QPointF(self._x[i], y_von(v)), rad, rad)
        # Fadenkreuz und Tageswerte
        if self.hover is not None and self.hover < n:
            i = self.hover
            x = self._x[i]
            p.setPen(QPen(mut, 1, Qt.DashLine))
            p.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))
            for werte, fb in ((self.maschine, f_ma), (self.mensch, f_me)):
                p.setPen(QPen(QColor(F.f("flaeche")), 2))
                p.setBrush(QColor(fb))
                p.drawEllipse(QPointF(x, y_von(werte[i])), 5, 5)
            g = time.strptime(self.tage[i], "%Y-%m-%d")
            zeilen = [("%s, %02d.%02d.%d" % (cwk_sprache.t(WOCHENTAG[g.tm_wday])[:3 if cwk_sprache.englisch() else 2], g.tm_mday,
                                          g.tm_mon, g.tm_year), None),
                      ("Maschine  %d" % self.maschine[i], f_ma), ("Mensch  %d" % self.mensch[i], f_me)]
            zeilen += [("Contest: %s" % c, F.f("text_mut")) for c in self.contests[i][:3]]
            p.setFont(_font(px * 0.92, basis=self.font()))
            fm = QFontMetricsF(p.font())
            b = max(fm.width(z) for z, _f in zeilen) + px * 2.4
            h = fm.height() * len(zeilen) + px * 0.9
            bx = x + px if x + px + b < r.right() else x - px - b
            kasten = QRectF(bx, r.top(), b, h)
            p.setPen(QPen(linie, 1))
            p.setBrush(QColor(F.f("flaeche2")))
            p.drawRoundedRect(kasten, 6, 6)
            y = kasten.top() + px * 0.45
            for z, fb in zeilen:
                if fb:
                    p.setPen(Qt.NoPen)
                    p.setBrush(QColor(fb))
                    p.drawRoundedRect(QRectF(bx + px * 0.6, y + fm.height() / 2 - 4, 8, 8), 2, 2)
                p.setPen(text)
                p.drawText(QPointF(bx + px * (1.6 if fb else 0.6), y + fm.ascent()), z)
                y += fm.height()


class Uebersicht(QWidget):
    """Der ganze Reiter: Kopf mit Zeitraum, vier Kacheln, Verlauf und Tastung."""

    ablage = ""
    kalender = None                          # cwk_kalender.Kalender – markiert die Contest-Tage im Verlauf

    def __init__(self, statistik, mein_locator=""):
        super().__init__()
        self.s = statistik
        self.loc = mein_locator
        self.tage_n = 30
        self._land = {}
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(10)
        kopf = QHBoxLayout()
        links = QVBoxLayout()
        self.titel = QLabel("Übersicht")
        self.titel.setObjectName("ueb_titel")
        self.unter = QLabel("")
        self.unter.setObjectName("ueb_unter")
        links.addWidget(self.titel)
        links.addWidget(self.unter)
        kopf.addLayout(links)
        kopf.addStretch(1)
        self.gruppe = QButtonGroup(self)
        leiste = QFrame()
        leiste.setObjectName("leiste")
        ll = QHBoxLayout(leiste)
        ll.setContentsMargins(4, 4, 4, 4)
        ll.setSpacing(2)
        self.zeit_knoepfe = []
        for name, n in ZEITRAEUME:
            k = QPushButton(name)
            k.setObjectName("zeitknopf")
            k.setCheckable(True)
            k.setChecked(n == self.tage_n)
            k.clicked.connect(lambda _=False, n=n: self._zeitraum(n))
            self.gruppe.addButton(k)
            ll.addWidget(k)
            self.zeit_knoepfe.append(k)
        kopf.addWidget(leiste)
        kopf.addSpacing(10)
        self.k_bild = QPushButton("Bild speichern …")
        self.k_bild.setToolTip("Diese Übersicht als PNG-Bild speichern – sie enthält keine Rufzeichen")
        self.k_bild.clicked.connect(self._bild_speichern)
        kopf.addWidget(self.k_bild)
        lay.addLayout(kopf)
        reihe = QHBoxLayout()
        reihe.setSpacing(10)
        self.k_stationen = Kachel("Stationen")
        self.k_maschine = Kachel("Maschine")
        self.k_mensch = Kachel("Mensch")
        self.k_laufzeit = Kachel("Laufzeit")
        for k in (self.k_stationen, self.k_maschine, self.k_mensch, self.k_laufzeit):
            reihe.addWidget(k, 1)
        lay.addLayout(reihe)
        unten = QHBoxLayout()
        unten.setSpacing(10)
        karte = QFrame()
        karte.setObjectName("karte")
        kl = QVBoxLayout(karte)
        kl.setContentsMargins(14, 10, 14, 10)
        t = QLabel("Maschine und Mensch je Tag")
        t.setObjectName("karte_titel")
        kl.addWidget(t)
        self.verlauf = Verlauf()
        kl.addWidget(self.verlauf, 1)
        unten.addWidget(karte, 3)
        karte2 = QFrame()
        karte2.setObjectName("karte")
        kl2 = QVBoxLayout(karte2)
        kl2.setContentsMargins(14, 10, 14, 10)
        t2 = QLabel("Tastung")
        t2.setObjectName("karte_titel")
        kl2.addWidget(t2)
        self.diagramm = S.Diagramm()
        kl2.addWidget(self.diagramm, 1)
        self.hinweis = QLabel("")
        self.hinweis.setObjectName("kachel_zusatz")
        self.hinweis.setWordWrap(True)
        kl2.addWidget(self.hinweis)
        unten.addWidget(karte2, 2)
        lay.addLayout(unten, 1)
        self.aktualisieren()

    def _stil(self):
        flaeche, rand, text, mut = F.f("flaeche"), F.f("rand_mut"), F.f("text"), F.f("text_mut")
        self.setStyleSheet(
            "QFrame#karte { background: %s; border: 1px solid %s; border-radius: 12px; }"
            "QFrame#leiste { background: %s; border: 1px solid %s; border-radius: 10px; }"
            "QLabel { background: transparent; border: none; }"
            "QLabel#ueb_titel { font-size: 22px; font-weight: bold; color: %s; }"
            "QLabel#ueb_unter, QLabel#kachel_titel, QLabel#kachel_zusatz { color: %s; }"
            "QLabel#kachel_wert { font-size: 26px; font-weight: bold; color: %s; }"
            "QLabel#karte_titel { font-weight: bold; color: %s; }"
            "QPushButton#zeitknopf { border: none; border-radius: 7px; padding: 4px 10px; background: transparent;"
            " color: %s; }"
            "QPushButton#zeitknopf:checked { background: %s; color: %s; font-weight: bold; }"
            % (flaeche, rand, F.f("flaeche2"), rand, text, mut, text, text, mut, flaeche, text))

    def _zeitraum(self, n):
        self.tage_n = n
        self.aktualisieren()

    def _laender(self, calls):
        out = set()
        for c in calls:
            if c not in self._land:
                self._land[c] = S.land_info(self.s, c, self.loc)[0]
            if self._land[c]:
                out.add(self._land[c])
        return len(out)

    def aktualisieren(self, jetzt=None):
        jetzt = time.time() if jetzt is None else jetzt
        self._stil()
        u = self.s.uebersicht(self.tage_n, jetzt)
        name = dict((n, t) for t, n in ZEITRAEUME)[self.tage_n]
        self.unter.setText("%s · %s" % (datum_lang(jetzt), "letztes Jahr" if self.tage_n == 365
                                        else "letzte %s" % name))
        f_ma, f_me = farben()
        n, summen = u["n"], u["summen"]
        mensch = n - summen["maschine"]
        laender = self._laender(u["calls"])
        self.k_stationen.setzen(str(n), "%d %s · sicher erkannt" % (laender, "Land" if laender == 1 else "Länder"),
                                u["stationen"], F.f("rand"))
        anteil = lambda k: "%d %%" % round(100.0 * k / n) if n else "–"
        self.k_maschine.setzen(anteil(summen["maschine"]), "%d von %d · Computer oder Keyer-Speicher"
                               % (summen["maschine"], n), u["maschine"], f_ma)
        self.k_mensch.setzen(anteil(mensch), "Paddle %d · Bug %d · Handtaste %d"
                             % (summen["paddle"], summen["bug"], summen["hand"]), u["mensch"], f_me)
        lz = u["laufzeit"]
        tage_mit = sum(1 for v in lz if v > 0)
        self.k_laufzeit.setzen(dauer_text(sum(lz)) if sum(lz) else "–",
                               ("Ø %s je Tag mit Betrieb" % dauer_text(sum(lz) / tage_mit)) if tage_mit else
                               "Programm noch nicht gelaufen", [v / 60.0 for v in lz], F.f("rand"))
        contests = None
        if Uebersicht.kalender is not None:
            try:
                contests = Uebersicht.kalender.an_tagen(u["tage"])
            except Exception:
                contests = None
        self.verlauf.setzen(u["tage"], u["maschine"], u["mensch"], contests)
        self.diagramm.setzen(summen)
        nachgetragen = sum(1 for c in u["calls"] if S.ohne_call(c))
        self.hinweis.setText("Je Station zählt die zuletzt erkannte Tastung. Computer und Keyer-Speicher klingen "
                             "gleich. Gezählt wird nur, wessen Rufzeichen sicher gelesen wurde"
                             + (" – dazu %d von Hand nachgetragene %s ohne Rufzeichen." % (
                                 nachgetragen, "Station" if nachgetragen == 1 else "Stationen") if nachgetragen
                                else "."))
        self.k_bild.setEnabled(n > 0)

    def _bild_speichern(self):
        ordner = Uebersicht.ablage or S.StatistikFenster.ablage or next(
            (o for o in (os.path.join(os.path.expanduser("~"), d) for d in ("Pictures", "Bilder", "Desktop"))
             if os.path.isdir(o)), os.path.expanduser("~"))
        vorschlag = os.path.join(ordner, "Tastung Übersicht %s.png" % time.strftime("%Y-%m-%d"))
        pfad, _f = QFileDialog.getSaveFileName(self, "Übersicht als Bild speichern", vorschlag, "PNG-Bild (*.png)")
        if not pfad:
            return
        if not pfad.lower().endswith(".png"):
            pfad += ".png"
        alt = self.verlauf.hover
        self.verlauf.hover = None
        self.k_bild.hide()                      # der Knopf gehört nicht ins Bild
        self.layout().activate()
        bild = self.grab()
        self.k_bild.show()
        self.verlauf.hover = alt
        if bild.save(pfad, "PNG"):
            Uebersicht.ablage = os.path.dirname(pfad)
            self.k_bild.setText("Gespeichert")
            self.k_bild.setToolTip(pfad)
            QTimer.singleShot(2000, lambda: self.k_bild.setText("Bild speichern …"))
        else:
            QMessageBox.warning(self, "Bild speichern", "Das Bild ließ sich nicht speichern:\n%s" % pfad)
