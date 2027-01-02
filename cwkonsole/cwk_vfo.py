# -*- coding: utf-8 -*-
"""Frequenzanzeige unter dem S-Meter und der USB-Drehregler als VFO.

Die Anzeige zeigt die Frequenz des Funkgeräts wie dort: MHz.kHz.10 Hz. Ein Klick auf eine Ziffer wählt diese
Stelle (kleines Dreieck darüber), noch ein Klick auf dieselbe Ziffer hebt die Wahl auf. Der Drehregler verstellt
dann genau diese Stelle, ein Druck auf den Regler springt eine Stelle nach rechts. Das Mausrad über einer Ziffer
verstellt deren Stelle ebenfalls.

Der Drehregler ist ein USB-Lautstärkeknopf. Er meldet sich als Tastatur: mit der Umbelegung in PowerToys als
F13 (links), F14 (rechts) und F15 (Druck); wahlweise werden die Lautstärketasten direkt genommen (dann ändert sich
die Lautstärke von Windows mit). Die Tasten kommen nur an, solange ein Fenster der CW-Konsole vorn ist.

Verstellt wird nur die Empfangsfrequenz – gesendet wird dadurch nichts; ob auf einer Frequenz gesendet werden darf,
prüft weiter der Bandplan vor jeder Aussendung.

Links neben der Frequenz steht die Betriebsart des Funkgeräts (CW), rechts das Filter (FIL1/2/3). Ein Klick darauf
öffnet eine Auswahl: CW, USB, LSB, AM bzw. FIL1, FIL2, FIL3 – das Funkgerät wird umgestellt."""
import time
import cwk_messplatz

from PyQt5.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPen, QPolygonF
from PyQt5.QtWidgets import QAction, QMenu, QSizePolicy, QWidget

STELLEN = {1: "10 Hz", 2: "100 Hz", 3: "1 kHz", 4: "10 kHz", 5: "100 kHz", 6: "1 MHz", 7: "10 MHz", 8: "100 MHz"}
HALTEN_S = 0.7            # so lange nach dem letzten eigenen Schritt gilt die gewünschte Frequenz, nicht die gemeldete
FARBEN = {"hell": ("#f6f9fc", "#a9bccc", "#16324f", "#a9bccc"),      # helle Karte wie das S-Meter darüber
          "dunkel": ("#0a1724", "#1d5d78", "#dce8f7", "#3d6a85")}    # Nachtblau wie der Rest im dunklen Schema
GRUND, RAND, SCHRIFT, MATT = FARBEN["hell"]


def _farben():
    import cwk_farben as F
    if F.thema() == "dunkel":                 # Anthrazit: ohne Kasten, die Frequenz steht frei auf dem Grund
        return (F.f("grund"), F.f("grund"), F.f("text"), F.f("rand"))
    if F.thema() == "messplatz":              # Messplatz: orange Anzeige, Punktschrift
        return ("#f6851f", "#e9e6dc", "#4a1d07", "#a8672a")
    return FARBEN["dunkel" if F.dunkel() else "hell"]


def _messplatz():
    import cwk_farben as F
    return F.thema() == "messplatz"


def _ziffern_schrift():
    """Schrift der Ziffern: die Anzeigeschrift Orbitron, wenn sie geladen ist – sonst wie bisher."""
    from PyQt5.QtGui import QFontDatabase
    try:
        return (["Orbitron"] if "Orbitron" in QFontDatabase().families() else []) + SCHRIFTEN
    except Exception:
        return SCHRIFTEN
SCHRIFTEN = ["Arial", "Helvetica", "Liberation Sans", "DejaVu Sans"]        # fette Arial, Ziffern alle gleich breit


def ziffern_text(hz):
    """28305000 → „28.305.00“ (auf 10 Hz genau, wie am Funkgerät)."""
    hz = int(round(hz / 10.0)) * 10
    return "%d.%03d.%02d" % (hz // 1000000, hz % 1000000 // 1000, hz % 1000 // 10)


class FrequenzAnzeige(QWidget):
    schritt = pyqtSignal(int)             # Wunsch: Frequenz um so viele Hz ändern
    stelle_neu = pyqtSignal(object)       # gewählte Stelle (Zehnerpotenz in Hz: 1 = 10 Hz … 7 = 10 MHz) oder None
    einstellung = pyqtSignal(str, bool)   # aus dem Menü: "an", "umkehren", "medien"
    hinweis = pyqtSignal(str)             # Text für die Statuszeile
    art_wahl = pyqtSignal(str)            # Wunsch: Betriebsart (CW, USB, LSB, AM)
    filter_wahl = pyqtSignal(int)         # Wunsch: Filter 1, 2, 3

    def __init__(self, stelle=2, an=True, umkehren=False, medien=False):
        super().__init__()
        self.hz = None
        self.stelle = stelle if stelle in STELLEN else None
        self.an, self.umkehren, self.medien = bool(an), bool(umkehren), bool(medien)
        self._ziel, self._t_ziel = None, 0.0
        self._felder = []                 # [(Rechteck, Stelle)] der gezeichneten Ziffern
        self.art = ""                     # Betriebsart am Funkgerät („CW“, „USB“ …), leer: unbekannt
        self.fil = 0                      # Filter am Funkgerät (1, 2, 3), 0: unbekannt
        self._r_art = self._r_fil = None  # Rechtecke der beiden Schilder (zum Anklicken)
        self.setFixedHeight(54)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setCursor(Qt.PointingHandCursor)
        self.setContextMenuPolicy(Qt.DefaultContextMenu)
        self._tipp()

    def _tipp(self):
        self.setToolTip("Frequenz des Funkgeräts (MHz.kHz.10 Hz).\n"
                        "Klick auf eine Ziffer: der Drehregler stellt diese Stelle (Dreieck darüber) – noch ein Klick: aus.\n"
                        "Druck auf den Regler: eine Stelle nach rechts. Mausrad über einer Ziffer verstellt sie ebenfalls.\n"
                        "Rechte Maustaste: Drehregler ein/aus, Drehrichtung, Lautstärketasten direkt.\n"
                        "Links die Betriebsart, rechts das Filter des Funkgeräts – Klick darauf: umstellen\n"
                        "(CW, USB, LSB, AM bzw. FIL1, FIL2, FIL3). Gesendet wird nur in CW.\n"
                        "Der Regler wirkt nur, solange die CW-Konsole vorn ist.%s"
                        % ("" if self.an else "\nDer Drehregler ist ausgeschaltet."))

    # ----- Zustand -----
    def art_zeigen(self, art):
        art = (art or "").upper()
        if art != self.art:
            self.art = art
            self.update()

    def filter_zeigen(self, fil):
        fil = int(fil or 0)
        if fil != self.fil:
            self.fil = fil
            self.update()

    def setzen(self, hz, sicher=False):
        """Frequenz vom Funkgerät. Kurz nach einem eigenen Schritt gilt weiter das Ziel – sonst spränge die Anzeige
        beim schnellen Drehen auf Zwischenwerte zurück. sicher=True: ohne diese Rücksicht."""
        hz = int(hz) if hz else None
        if self._ziel is not None:
            if not sicher and hz is not None and hz != self._ziel and time.monotonic() - self._t_ziel < HALTEN_S:
                return
            self._ziel = None
        if hz != self.hz:
            self.hz = hz
            self.update()

    def ziel_zeigen(self, hz):
        """Gewünschte Frequenz sofort zeigen (das Funkgerät folgt gleich)."""
        self._ziel, self._t_ziel = int(hz), time.monotonic()
        self.hz = int(hz)
        self.update()

    def _hoechste(self):
        return len(ziffern_text(self.hz).replace(".", "")) if self.hz else 7

    def stelle_setzen(self, stelle, melden=True):
        stelle = stelle if stelle in STELLEN else None
        if stelle == self.stelle:
            return
        self.stelle = stelle
        self.update()
        self.stelle_neu.emit(stelle)
        if melden:
            self.hinweis.emit("Drehregler: Ziffernwahl aus – der Regler verstellt jetzt nichts." if stelle is None
                              else "Drehregler stellt jetzt die %s-Stelle (noch ein Klick auf die Ziffer: aus)." % STELLEN[stelle])

    # ----- Drehregler -----
    def drehen(self, richtung):
        """richtung: -1 (links) oder +1 (rechts). Rückgabe: ob verstellt wird."""
        if not self.an:
            return False
        if self.stelle is None:
            self.hinweis.emit("Drehregler: erst eine Ziffer der Frequenz unter dem S-Meter anklicken.")
            return False
        if not self.hz:
            self.hinweis.emit("Drehregler: kein Funkgerät verbunden.")
            return False
        d = int(richtung) * (-1 if self.umkehren else 1)
        self.schritt.emit(d * 10 ** min(self.stelle, self._hoechste()))
        return True

    def druck(self):
        """Druck auf den Regler: eine Stelle nach rechts, von der letzten wieder zur ersten."""
        if not self.an:
            return
        if self.stelle is None:
            self.stelle_setzen(2)
        else:
            s = min(self.stelle, self._hoechste())
            self.stelle_setzen(s - 1 if s > 1 else self._hoechste())

    # ----- Maus -----
    def _stelle_bei(self, x):
        for r, s in self._felder:
            if r.left() <= x < r.right():
                return s
        return None

    def _auswahl(self, rect, eintraege, aktuell, signal):
        """Kleine Auswahl unter dem Schild: [(Text, Wert)]; der aktuelle Eintrag ist angehakt."""
        m = QMenu(self)
        for text, wert in eintraege:
            act = QAction(text, m)
            act.setCheckable(True)
            act.setChecked(wert == aktuell)
            act.triggered.connect(lambda _=False, w=wert: signal.emit(w))
            m.addAction(act)
        m.popup(self.mapToGlobal(rect.bottomLeft().toPoint()))
        self._menue = m                   # für Tests: das zuletzt geöffnete Menü

    def mousePressEvent(self, ev):
        if ev.button() != Qt.LeftButton:
            return super().mousePressEvent(ev)
        if self._r_art is not None and self._r_art.contains(QPointF(ev.pos())):
            self._auswahl(self._r_art, [("CW", "CW"), ("USB", "USB"), ("LSB", "LSB"), ("AM", "AM")],
                          "CW" if self.art.startswith("CW") else self.art, self.art_wahl)
            return
        if self._r_fil is not None and self._r_fil.contains(QPointF(ev.pos())):
            self._auswahl(self._r_fil, [("FIL1", 1), ("FIL2", 2), ("FIL3", 3)], self.fil, self.filter_wahl)
            return
        s = self._stelle_bei(ev.pos().x())
        if s is not None:
            self.stelle_setzen(None if s == self.stelle else s)

    def wheelEvent(self, ev):
        """Mausrad über der Anzeige: stellt die Stelle mit dem Dreieck – gleich, über welcher Ziffer die Maus steht.
        Ist keine Stelle gewählt, gilt die Ziffer unter der Maus. Rad vor: höher."""
        s = min(self.stelle, self._hoechste()) if self.stelle is not None else self._stelle_bei(ev.pos().x())
        d = ev.angleDelta().y()
        if s is None or not d or not self.hz:
            return
        self.schritt.emit((1 if d > 0 else -1) * 10 ** s)
        ev.accept()

    def contextMenuEvent(self, ev):
        m = QMenu(self)
        for name, text, wert in (("an", "Drehregler als VFO verwenden (F13 / F14 / F15)", self.an),
                                 ("umkehren", "Drehrichtung umkehren", self.umkehren),
                                 ("medien", "Lautstärketasten direkt verwenden, ohne PowerToys "
                                            "(die Lautstärke von Windows ändert sich dann mit)", self.medien)):
            a = QAction(text, m)
            a.setCheckable(True)
            a.setChecked(wert)
            a.toggled.connect(lambda an, n=name: self.einstellung_setzen(n, an))
            m.addAction(a)
        m.exec_(ev.globalPos())

    def einstellung_setzen(self, name, an):
        if name not in ("an", "umkehren", "medien"):
            return
        setattr(self, name, bool(an))
        self._tipp()
        self.update()
        self.einstellung.emit(name, bool(an))

    # ----- Zeichnen -----
    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        GRUND, RAND, SCHRIFT, MATT = _farben()
        p.setPen(QPen(QColor(RAND), 1.2))
        p.setBrush(QColor(GRUND))
        p.drawRoundedRect(QRectF(0.6, 0.6, w - 1.2, h - 1.2), 8, 8)
        # links die Betriebsart, rechts das Filter – je ein Schild zum Anklicken
        sf = QFont()
        sf.setFamilies(SCHRIFTEN) if hasattr(sf, "setFamilies") else sf.setFamily(SCHRIFTEN[0])
        sf.setBold(True)
        sf.setPixelSize(15)
        p.setFont(sf)
        schild_b = 58.0
        self._r_art = QRectF(8.0, (h - 26) / 2.0, schild_b, 26.0)
        self._r_fil = QRectF(w - 8.0 - schild_b, (h - 26) / 2.0, schild_b, 26.0)
        cw = self.art.startswith("CW")
        for r, t, farbe in ((self._r_art, self.art or "–", "#2e9e5b" if cw else ("#e07b00" if self.art else MATT)),
                            (self._r_fil, ("FIL%d" % self.fil) if self.fil else "FIL –", SCHRIFT if self.fil else MATT)):
            p.setPen(QPen(QColor(farbe), 1.4))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(r, 5, 5)
            p.drawText(r, Qt.AlignHCenter | Qt.AlignVCenter, t)
        links = self._r_art.right() + 6.0
        rechts = self._r_fil.left() - 6.0
        text = ziffern_text(self.hz) if self.hz else "--.---.--"
        f = QFont()
        zs = _ziffern_schrift()
        f.setFamilies(zs) if hasattr(f, "setFamilies") else f.setFamily(zs[0])
        f.setBold(True)
        f.setPixelSize(int(h * (0.62 if zs[0] == "Orbitron" else 0.80)))

        def masse():
            fm = QFontMetricsF(f)
            bz = max(fm.horizontalAdvance(c) for c in "0123456789") + 1.0
            bp = fm.horizontalAdvance(".") + 1.0
            return bz, bp, sum(bp if c == "." else bz for c in text)
        bz, bp, breite = masse()
        if _messplatz():
            zz = float(int(min((h - 12) / 7.0, (rechts - links - 8) / (6.0 * len(text.replace(".", "")) + 3.0 * text.count(".")))))
            zz = max(2.0, zz)
            bz, bp = 6 * zz, 3 * zz
            breite = sum(bp if c == "." else bz for c in text)
        platz = rechts - links - 4
        if breite > platz:                                # schmale Anzeige: Schrift so weit verkleinern, dass alles passt
            f.setPixelSize(max(10, int(f.pixelSize() * platz / breite)))
            bz, bp, breite = masse()
        p.setFont(f)
        x = links + (rechts - links - breite) / 2.0
        oben = 8.0                                        # Platz für das Dreieck
        self._felder = []
        n = sum(1 for c in text if c != ".")
        i = 0
        for c in text:
            b = bp if c == "." else bz
            r = QRectF(x, oben, b, h - oben - 1)
            if c != ".":
                stelle = n - i                            # ganz rechts: 1 (10 Hz)
                i += 1
                if self.hz:
                    self._felder.append((r, stelle))
            p.setPen(QColor(SCHRIFT if self.hz else MATT))
            if _messplatz():
                z = min((r.height() - 4) / 7.0, r.width() / 6.0)
                z = float(int(z)) if z >= 3 else z
                zb = cwk_messplatz.breite(c) * z
                cwk_messplatz.punkte_zeichnen(p, c, r.x() + (r.width() - zb + z) / 2.0, r.y() + (r.height() - 7 * z) / 2.0,
                                              z, QColor(SCHRIFT if self.hz else "#a8672a"), 1.0 if z >= 3 else 0.6)
                p.setPen(Qt.NoPen)
            else:
                p.drawText(r, Qt.AlignHCenter | Qt.AlignVCenter, c)
            x += b
        if self.hz and self.stelle is not None:
            s = min(self.stelle, n)
            for r, stelle in self._felder:
                if stelle == s:
                    m = r.center().x()
                    p.setPen(Qt.NoPen)
                    p.setBrush(QColor(SCHRIFT if self.an else MATT))
                    p.drawPolygon(QPolygonF([QPointF(m - 6, 3.0), QPointF(m + 6, 3.0), QPointF(m, 10.0)]))
        p.end()
