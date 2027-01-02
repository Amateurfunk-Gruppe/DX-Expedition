# -*- coding: utf-8 -*-
"""Anzeige zum Ausrichten der Antenne: Signalpegel beim Drehen. Zeigt, ob das Signal gerade besser oder schlechter
wird, den Verlauf der letzten Minute, das bisherige Maximum und wie weit der Pegel jetzt darunter liegt.
Sie nimmt den Platz des S-Meters ein, solange sie eingeschaltet ist (Leertaste oder Klick auf das S-Meter)."""
import time
from collections import deque

from PyQt5.QtCore import QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PyQt5.QtWidgets import QSizePolicy, QWidget

from cwk_smeter import s_text

VERLAUF_S = 60.0        # so viel Vergangenheit zeigt das Bild
HUELLE_S = 0.8          # CW tastet: gewertet wird der höchste Pegel der letzten 0,8 s (nicht die Pausen)
TREND_S = 2.5           # „besser/schlechter“: Vergleich mit dem Pegel vor so vielen Sekunden
TREND_DB = 1.5          # ab diesem Unterschied gilt es als besser oder schlechter


class Peilanzeige(QWidget):
    geklickt = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.setMinimumSize(260, 128)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("Signalpegel beim Drehen der Antenne: oben der Pegel jetzt und ob er besser oder schlechter wird,\n"
                        "darunter der Verlauf der letzten Minute mit dem Maximum.\n"
                        "Leertaste oder Klick: zurück zum S-Meter.")
        self.roh = deque()              # (Zeit, dB über S9) vom Funkgerät
        self.huelle = deque()           # (Zeit, Pegel) – höchster Wert der letzten 0,8 s
        self.max_db, self.max_t = None, 0.0
        self.sendet = False
        self.uhr = QTimer(self)
        self.uhr.timeout.connect(self.update)

    def neu(self):
        """Messung von vorn beginnen (beim Einschalten)."""
        self.roh.clear()
        self.huelle.clear()
        self.max_db, self.max_t = None, 0.0
        self.update()

    def showEvent(self, e):
        self.uhr.start(200)
        super().showEvent(e)

    def hideEvent(self, e):
        self.uhr.stop()
        super().hideEvent(e)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.geklickt.emit()

    def setzen(self, w, jetzt=None):
        """Messwerte vom Funkgerät (wie beim S-Meter): w["s"] = dB über S9. Beim Senden wird nichts gewertet."""
        jetzt = time.time() if jetzt is None else jetzt
        self.sendet = bool(w.get("tx"))
        db = w.get("s")
        if self.sendet or db is None:
            return
        self.roh.append((jetzt, float(db)))
        while self.roh and self.roh[0][0] < jetzt - HUELLE_S:
            self.roh.popleft()
        h = max(v for _, v in self.roh)
        self.huelle.append((jetzt, h))
        while self.huelle and self.huelle[0][0] < jetzt - VERLAUF_S:
            self.huelle.popleft()
        if self.max_db is None or h > self.max_db:
            self.max_db, self.max_t = h, jetzt

    def stand(self, jetzt=None):
        """(Pegel jetzt, Trend in dB gegen vor 2,5 s, Maximum, Sekunden seit dem Maximum) – None ohne Messwerte."""
        jetzt = time.time() if jetzt is None else jetzt
        if not self.huelle or jetzt - self.huelle[-1][0] > 3.0:
            return None
        h = self.huelle[-1][1]
        frueher = [v for t, v in self.huelle if t <= jetzt - TREND_S]
        trend = h - frueher[-1] if frueher else 0.0
        return h, trend, self.max_db, jetzt - self.max_t

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        W, H = self.width(), self.height()
        r = QRectF(1, 1, W - 2, H - 2)
        p.setPen(QPen(QColor("#c5ced9"), 1))
        p.setBrush(QColor("#ffffff"))
        p.drawRoundedRect(r, 9, 9)
        tinte, gruen, rot, blau = QColor("#16324f"), QColor("#15803d"), QColor("#d21f1f"), QColor("#1f5fbf")
        f = QFont("Segoe UI", max(7, int(H / 22)))
        f.setBold(True)
        p.setFont(f)
        p.setPen(tinte)
        p.drawText(QRectF(10, 4, W - 20, 18), Qt.AlignLeft | Qt.AlignVCenter, "ANTENNE DREHEN – Signalpegel")
        p.setPen(QColor("#6b7a8c"))
        p.drawText(QRectF(10, 4, W - 20, 18), Qt.AlignRight | Qt.AlignVCenter, "Leertaste: zurück")
        jetzt = time.time()
        st = self.stand(jetzt)
        oben = 24
        kopf_h = max(30.0, H * 0.24)
        fg = QFont("Segoe UI", max(10, int(H / 8.5)))
        fg.setBold(True)
        p.setFont(fg)
        if st is None:
            p.setPen(QColor("#6b7a8c"))
            p.drawText(QRectF(12, oben, W - 24, kopf_h), Qt.AlignLeft | Qt.AlignVCenter,
                       "Senden …" if self.sendet else "kein Signal vom Gerät")
        else:
            h, trend, mx, seit = st
            p.setPen(tinte)
            text = "%s %+d dB" % (s_text(h), round(h))
            p.drawText(QRectF(12, oben, W * 0.5, kopf_h), Qt.AlignLeft | Qt.AlignVCenter, text)
            if trend >= TREND_DB:
                farbe, wort = gruen, "▲ besser"
            elif trend <= -TREND_DB:
                farbe, wort = rot, "▼ schlechter"
            else:
                farbe, wort = QColor("#6b7a8c"), "● gleich"
            p.setPen(farbe)
            p.drawText(QRectF(W * 0.42, oben, W * 0.58 - 12, kopf_h), Qt.AlignRight | Qt.AlignVCenter, wort)
        # Verlauf
        bild = QRectF(12, oben + kopf_h + 2, W - 24, H - oben - kopf_h - 26)
        p.setPen(QPen(QColor("#dfe6ee"), 1))
        p.setBrush(QColor("#f6f9fc"))
        p.drawRect(bild)
        f2 = QFont("Segoe UI", max(7, int(H / 22)))
        p.setFont(f2)
        if len(self.huelle) >= 2 and bild.height() > 20:
            werte = [v for _, v in self.huelle]
            lo, hi = min(werte), max(max(werte), self.max_db if self.max_db is not None else -99)
            lo, hi = lo - 2.0, hi + 2.0
            if hi - lo < 12.0:
                lo = hi - 12.0

            def ort(t, v):
                return QPointF(bild.right() - (jetzt - t) / VERLAUF_S * bild.width(),
                               bild.bottom() - (v - lo) / (hi - lo) * bild.height())
            # Hilfslinien bei den S-Stufen
            p.setPen(QPen(QColor("#e3e9f0"), 1))
            for s in range(-54, 61, 6):
                if lo < s < hi:
                    y = ort(jetzt, s).y()
                    p.drawLine(QPointF(bild.left(), y), QPointF(bild.right(), y))
                    p.setPen(QColor("#8a97a6"))
                    p.drawText(QRectF(bild.left() + 3, y - 12, 60, 12), Qt.AlignLeft | Qt.AlignVCenter, s_text(s) if s <= 0 else "+%d" % s)
                    p.setPen(QPen(QColor("#e3e9f0"), 1))
            pfad = QPainterPath()
            erster = True
            for t, v in self.huelle:
                q = ort(t, v)
                if q.x() < bild.left():
                    continue
                pfad.moveTo(q) if erster else pfad.lineTo(q)
                erster = False
            flaeche = QPainterPath(pfad)
            letzter = ort(*self.huelle[-1])
            flaeche.lineTo(QPointF(letzter.x(), bild.bottom()))
            flaeche.lineTo(QPointF(max(bild.left(), ort(*self.huelle[0]).x()), bild.bottom()))
            flaeche.closeSubpath()
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(31, 95, 191, 40))
            p.drawPath(flaeche)
            p.setPen(QPen(blau, 2.0))
            p.setBrush(Qt.NoBrush)
            p.drawPath(pfad)
            if self.max_db is not None:
                y = ort(jetzt, self.max_db).y()
                p.setPen(QPen(gruen, 1.4, Qt.DashLine))
                p.drawLine(QPointF(bild.left(), y), QPointF(bild.right(), y))
                xm = ort(self.max_t, self.max_db)
                if xm.x() >= bild.left():
                    p.setPen(Qt.NoPen)
                    p.setBrush(gruen)
                    p.drawEllipse(xm, 4.0, 4.0)
            p.setPen(QPen(QColor("#ffffff"), 1.5))
            p.setBrush(rot)
            p.drawEllipse(letzter, 4.5, 4.5)
        # unterste Zeile: Maximum und Abstand dazu
        f3 = QFont("Segoe UI", max(7, int(H / 20)))
        f3.setBold(True)
        p.setFont(f3)
        unten = QRectF(12, H - 22, W - 24, 18)
        if st is not None and st[2] is not None:
            h, trend, mx, seit = st
            p.setPen(gruen)
            p.drawText(unten, Qt.AlignLeft | Qt.AlignVCenter, "Maximum %s %+d dB vor %d s" % (s_text(mx), round(mx), int(seit)))
            fehlt = mx - h
            p.setPen(gruen if fehlt < 1.0 else rot)
            p.drawText(unten, Qt.AlignRight | Qt.AlignVCenter, "im Maximum" if fehlt < 1.0 else "%d dB darunter" % round(fehlt))
        p.end()
