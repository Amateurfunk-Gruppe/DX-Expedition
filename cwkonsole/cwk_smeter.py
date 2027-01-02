# -*- coding: utf-8 -*-
"""S-Meter wie bei ÄTHERWACHT: Zeigerinstrument, von unten warm beleuchtet.
Übernommen aus WSJT-X DX Expedition (dxm_smeter.py).

Die Werte kommen über CAT (Hamlib) direkt vom Funkgerät – beim IC-7300 das echte,
geeichte S-Meter („STRENGTH“ in dB über/unter S9). Beim Senden zeigt das Instrument
die ALC (mit Hinweis, ob sie im grünen Bereich ist), dazu Leistung und SWR.

Rote Nadel = aktueller Wert, blasse Nadel = Spitzenwert (hält 2 Sekunden).
Klick auf das Instrument: zwischen warm (Bernstein) und hell (reinweiß) wechseln.
"""
import math
import time

from PyQt5.QtCore import QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QBrush, QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient, QFontMetricsF
from PyQt5.QtWidgets import QSizePolicy, QWidget

try:
    from cwk_i18n import tr as _tr          # „S-meter“ bei englischer Oberfläche
except Exception:
    def _tr(s):
        return s

S9_ANTEIL = 0.60          # S9 sitzt bei 60 % des Bogens, darüber +10 … +60 dB
WINKEL_A, WINKEL_B = 132.0, 48.0      # Bogen von links (132°) nach rechts (48°)

THEMEN = {
    "warm": {"name": "warm (Bernstein)", "rand": "#2a1a08", "hell": "#fff1c4", "mitte": "#f4b860", "dunkel": "#b5651d",
             "tinte": "#1b1206", "rot": "#b3261e", "haube": "#120c06", "text": "#ffe8b0", "spitze": "#ffffff6e"},
    # hell: reinweiß wie der Programmhintergrund, ohne Verlauf und ohne Rand
    "hell": {"name": "hell (weiß)", "rand": "#ffffff", "hell": "#ffffff", "mitte": "#ffffff", "dunkel": "#ffffff",
             "tinte": "#111827", "rot": "#c81e1e", "haube": "#dde1e7", "text": "auto", "spitze": "#94a3b8"},
    # konsole: weißes Zeigerinstrument mit dunkelblauer Skala, roter Nadel und blauer Leistungsskala;
    # beim Senden zeigt die Nadel die Leistung. Feiner grauer Rand, kein farbiger Rahmen.
    "konsole": {"name": "Konsole (weiß, mit Leistungsskala)", "rand": "#c5ced9", "hell": "#ffffff", "mitte": "#f9fbfd",
                "dunkel": "#eef3f9", "tinte": "#16324f", "rot": "#d21f1f", "haube": "#1b2a3d", "haube_hell": "#62758d",
                "haube_rand": "#101b29", "text": "#16324f",
                "spitze": "#94a3b8", "blau": "#1f5fbf", "gruen": "#15803d", "stil": "konsole"},
    # dasselbe Instrument im dunklen Farbschema: Nachtblau, helle Skala
    "konsole_dunkel": {"name": "Konsole dunkel", "rand": "#1d5d78", "hell": "#0a1724", "mitte": "#0a1724",
                       "dunkel": "#071521", "tinte": "#dce8f7", "rot": "#ff5a4c", "haube": "#173a53", "haube_hell": "#245777",
                       "haube_rand": "#00b9f0", "text": "#dce8f7", "spitze": "#8fb0c8", "blau": "#5fb4ff", "gruen": "#9be63c",
                       "stil": "konsole"},
    # dasselbe Instrument auf Anthrazit: dunkle Anzeige mit blauem Schein, weiße Skala, roter Zeiger
    "konsole_blau": {"name": "Konsole Anthrazit", "rand": "#515a66", "hell": "#10151d", "mitte": "#14284a",
                     "dunkel": "#1d4e9e", "tinte": "#ffffff", "rot": "#ff3b3b", "haube": "#383e47", "haube_hell": "#667080",
                     "haube_rand": "#515a66", "text": "#ffffff", "spitze": "#c4cad3", "blau": "#4c9dff", "gruen": "#5be39a",
                     "stil": "konsole"},
    # flaches Zeigerinstrument für die Zeile oben: dunkle Anzeige mit blauem Schein, weiße Skala bis S9, blau darüber,
    # zweite Skala für die Leistung, roter Zeiger von unten
    "flach": {"name": "Zeiger flach", "rand": "#515a66", "hell": "#10151d", "mitte": "#14284a", "dunkel": "#1d4e9e",
              "tinte": "#ffffff", "rot": "#ff3b3b", "haube": "#383e47", "text": "#ffffff", "spitze": "#c4cad3",
              "blau": "#4c9dff", "gruen": "#5be39a", "stil": "flach"},
    # „hell“ im Dunkelmodus: dasselbe Blau wie der Programmhintergrund, helle Schrift
    "nacht": {"name": "hell (Dunkelmodus: schwarz)", "rand": "#0a1640", "hell": "#0a1640", "mitte": "#0a1640", "dunkel": "#0a1640",
              "tinte": "#e8eefc", "rot": "#f87171", "haube": "#1d3473", "text": "auto", "spitze": "#7c8db5",
              "gruen": "#4ade80"},
}


def s_text(db):
    """dB über S9 → „S7“ bzw. „S9+20“."""
    if db is None:
        return "–"
    if db >= 0:
        return "S9" if db < 5 else "S9+%d" % int(round(db / 10.0) * 10)
    s = 9 + int(math.floor(db / 6.0 + 0.5))
    return "S%d" % max(0, s)


def anteil(db):
    """dB über S9 → Stellung 0 … 1 auf dem Bogen."""
    if db is None:
        return 0.0
    if db <= 0:
        return max(0.0, (db + 54.0) / 54.0) * S9_ANTEIL
    return S9_ANTEIL + min(60.0, db) / 60.0 * (1.0 - S9_ANTEIL)


W_VON, W_BIS = 0.05, 0.95       # die Leistungsskala nimmt 90 % des Bogens ein


def leistung_anteil(rel):
    """Leistung 0…1 (1 = 100 W) → Stelle auf dem Bogen."""
    return W_VON + (W_BIS - W_VON) * max(0.0, min(1.0, rel))


class SwrMerker:
    """SWR beim Senden: die Werte kommen alle 0,3 s vom Funkgerät. Gezählt werden nur Messungen, bei denen das Gerät
    gerade Leistung abgibt – in den Tastpausen zeigt das IC-7300 SWR 1,0 bei 0 W, das wäre geschönt. Über eine
    Aussendung gilt der höchste Wert; er bleibt nach dem Senden stehen, mit Leistung und Uhrzeit."""
    PO_MIN = 0.03          # Anteil der vollen Leistung (100 W), ab dem eine Messung zählt (≈ 3 W)
    GUT, WARN, ROT = 1.5, 2.0, 3.0

    def __init__(self):
        self.tx = False
        self.live = None        # (swr, watt) der letzten gültigen Messung während des Sendens
        self.spitze = None      # (swr, watt) höchster Wert der laufenden Aussendung
        self.letzt = None       # (swr, watt, zeit) der letzten Aussendung mit gültigen Messungen

    @staticmethod
    def watt(w):
        if w.get("po") is not None:
            return float(w["po"])
        if w.get("po_rel") is not None:
            return float(w["po_rel"]) * 100.0
        return None

    def senden(self, an, jetzt=None):
        """Aussendung beginnt/endet. Rückgabe beim Ende: (swr, watt, zeit) der eben beendeten Aussendung oder None."""
        if an and not self.tx:
            self.tx, self.live, self.spitze = True, None, None
            return None
        if not an and self.tx:
            self.tx = False
            if self.spitze:
                self.letzt = (self.spitze[0], self.spitze[1], jetzt if jetzt is not None else time.time())
                return self.letzt
        return None

    def messung(self, w):
        """Ein Satz Messwerte vom Gerät. True, wenn er als SWR-Messung gezählt hat."""
        if not w.get("tx") or w.get("swr") is None:
            return False
        watt = self.watt(w)
        if watt is None or watt < self.PO_MIN * 100.0:
            return False
        swr = float(w["swr"])
        self.tx = True
        self.live = (swr, watt)
        if self.spitze is None or swr > self.spitze[0]:
            self.spitze = (swr, watt)
        return True

    @classmethod
    def zustand(cls, swr):
        """Kachelzustand: gut (≤ 1,5), "" (bis 2,0), warn (bis 3,0), rot (darüber)."""
        if swr is None:
            return ""
        if swr <= cls.GUT:
            return "gut"
        if swr <= cls.WARN:
            return ""
        return "warn" if swr <= cls.ROT else "rot"

    def anzeige(self):
        """(Wert, Unterzeile, Zustand) für die Kachel."""
        if self.tx and self.live:
            swr, watt = self.live
            return "%.1f" % swr, "ca. %d W · sendet" % round(watt), self.zustand(self.spitze[0])
        if self.letzt:
            swr, watt, t = self.letzt
            if swr > self.ROT:
                unter = "zu hoch – Antenne prüfen"
            elif swr > self.WARN:
                unter = "hoch · ca. %d W · %s" % (round(watt), time.strftime("%H:%M", time.localtime(t)))
            else:
                unter = "ca. %d W · %s" % (round(watt), time.strftime("%H:%M", time.localtime(t)))
            return "%.1f" % swr, unter, self.zustand(swr)
        return "–", "beim Senden", ""


class SMeter(QWidget):
    geklickt = pyqtSignal()
    menue = pyqtSignal(object)          # Rechtsklick: globale Position
    schliessen = pyqtSignal()           # ✕ oben rechts: S-Meter ausschalten
    docken = pyqtSignal()               # Knopf links neben ✕: an- bzw. abdocken

    def __init__(self, parent=None, thema="warm"):
        super().__init__(parent)
        self.thema = thema if thema in THEMEN else "warm"
        self.setMinimumSize(260, 128)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.setCursor(Qt.PointingHandCursor)
        self._tipp = ("S-Meter vom Funkgerät (CAT). Beim Senden: ALC, Leistung und SWR.\n"
                      "Klick: Beleuchtung wechseln (warm / hell). Rechtsklick: Menü.\n"
                      "Oben rechts: Knopf zum An-/Abdocken und ✕ zum Ausschalten (wieder holen: Ansicht → S-Meter).")
        self.setToolTip(self._tipp)
        self.db = None            # Empfang: dB über S9
        self.tx = None            # Senden: dict alc/swr/po
        self.ziel = 0.0
        self.stand = 0.0
        self.spitze = 0.0
        self.spitze_t = 0.0
        self.letzt = 0.0
        self.tx_aktiv = False
        self.alc_zone = 0.30            # grüne ALC-Zone = Ziel der Auto-ALC
        self.schwebend = False          # im rahmenlosen Fenster: ziehen = verschieben, Ecke = Größe
        self.knoepfe = True             # oben rechts Abdocken und ✕ zeigen (in der CW-Konsole aus)
        self.klickbar = True            # Hand-Zeiger nur, wenn ein Klick auch etwas bewirkt
        self._druck = None
        self.setMouseTracking(True)
        self.takt = QTimer(self)
        self.takt.timeout.connect(self._schritt)
        self.takt.start(40)

    def sizeHint(self):
        from PyQt5.QtCore import QSize
        return QSize(420, 150)

    # ---------- Werte ----------
    def setzen(self, w):
        self.letzt = time.time()
        if self.tx_aktiv and not w.get("tx"):
            return                      # noch Senden: Empfangswerte erst nach dem Umschalten zeigen
        if w.get("tx"):
            self.tx = w
            alc = w.get("alc")
            self.ziel = max(0.0, min(1.0, alc)) if alc is not None else 0.0
            if self.thema in ("konsole", "konsole_dunkel", "konsole_blau", "flach"):  # Leistungsskala 0…100 W
                po = w.get("po")
                rel = po / 100.0 if po is not None else w.get("po_rel")
                self.ziel = leistung_anteil(rel) if rel is not None else 0.0
        else:
            self.tx = None
            self.db = w.get("s")
            self.ziel = anteil(self.db)
        self.update()                   # Zahlen neu zeichnen, auch wenn der Zeiger still am Anschlag steht (S0)

    def senden(self, an):
        """Vom eigenen Sender: Aussendung beginnt/endet – Anzeige sofort umschalten, auch ohne Werte vom Gerät."""
        self.letzt = time.time()
        self.tx_aktiv = bool(an)
        if an:
            self.tx = self.tx or {"tx": True}
            self.ziel = 0.0
        else:
            self.tx = None
            self.ziel = anteil(self.db)
        self.update()

    def _schritt(self):
        if self.letzt and time.time() - self.letzt > 3:          # nichts mehr vom Gerät
            if self.db is not None or self.tx is not None:
                self.update()                                     # „kein Signal vom Gerät“ zeigen
            self.ziel, self.db, self.tx = 0.0, None, None
        d = self.ziel - self.stand
        self.stand += d * (0.55 if d > 0 else 0.18)               # schnell hoch, langsam zurück
        if self.stand >= self.spitze or time.time() - self.spitze_t > 2.0:
            if self.stand >= self.spitze:
                self.spitze, self.spitze_t = self.stand, time.time()
            else:
                self.spitze = max(self.stand, self.spitze - 0.02)
        if abs(d) > 0.001 or self.spitze > self.stand + 0.001:
            self.update()

    ECKE = 18
    ZU = 22                             # Kantenlänge des ✕-Felds oben rechts

    def _zu_rect(self):
        return QRectF(self.width() - self.ZU - 5, 5, self.ZU, self.ZU)

    def _auf_zu(self, pos):
        return self._zu_rect().contains(QPointF(pos))

    def _dock_rect(self):
        return self._zu_rect().translated(-self.ZU - 4, 0)

    def _knopf_bei(self, pos):
        if not self.knoepfe:
            return None
        if self._zu_rect().contains(QPointF(pos)):
            return "zu"
        if self._dock_rect().contains(QPointF(pos)):
            return "dock"
        return None

    TIPPS = {"zu": "S-Meter ausschalten (wieder holen: Ansicht → S-Meter)"}

    def _in_ecke(self, pos):
        return self.schwebend and pos.x() > self.width() - self.ECKE and pos.y() > self.height() - self.ECKE

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        self._druck = (e.globalPos(), self.window().geometry(), self._in_ecke(e.pos()), False)

    def mouseMoveEvent(self, e):
        if self._druck is None:
            self.setCursor(Qt.SizeFDiagCursor if self._in_ecke(e.pos())
                           else Qt.PointingHandCursor if self.klickbar else Qt.ArrowCursor)
            ueber = self._knopf_bei(e.pos())
            if ueber != getattr(self, "_hover", None):
                self._hover = ueber
                tipp = {"zu": self.TIPPS["zu"],
                        "dock": "Wieder unten andocken" if self.schwebend else "Abdocken: als eigenes, frei verschiebbares Fenster"}
                self.setToolTip(tipp.get(ueber, self._tipp))
                self.update()
            return
        start, geo, ecke, bewegt = self._druck
        d = e.globalPos() - start
        if not bewegt and d.manhattanLength() < 5:
            return
        self._druck = (start, geo, ecke, True)
        if not self.schwebend:
            return
        w = self.window()
        if ecke:
            breite = max(220, geo.width() + d.x())
            w.resize(breite, max(100, int(breite * 0.43) if e.modifiers() & Qt.ShiftModifier else geo.height() + d.y()))
        else:
            w.move(geo.topLeft() + d)

    def mouseReleaseEvent(self, e):
        druck, self._druck = self._druck, None
        knopf = self._knopf_bei(e.pos()) if druck and not druck[3] and e.button() == Qt.LeftButton else None
        if knopf:
            self._hover = None
            (self.schliessen if knopf == "zu" else self.docken).emit()
            self.update()
            return
        if druck and not druck[3] and e.button() == Qt.LeftButton:
            if not getattr(self, "nur_weiss", False):
                self.thema = "hell" if self.thema == "warm" else "warm"
            self.geklickt.emit()
            self.update()

    def leaveEvent(self, e):
        if getattr(self, "_hover", None):
            self._hover = None
            self.setToolTip(self._tipp)
            self.update()

    def contextMenuEvent(self, e):
        self.menue.emit(e.globalPos())

    def _programm_farben(self, T):
        """„hell“: Fläche und Haube in den Farben des Programms (Fensterfarbe / Knopffarbe aus der
        aktuellen Palette) – hell wie dunkel passt das S-Meter dann genau zum Rest."""
        from PyQt5.QtGui import QPalette
        from PyQt5.QtWidgets import QApplication
        app = QApplication.instance()
        if app is None:
            return T
        pal = app.palette()
        fenster = pal.color(QPalette.Window)
        dunkel = fenster.lightness() < 128
        T = dict(T)
        f = fenster.name()
        T["hell"] = T["mitte"] = T["dunkel"] = T["rand"] = f
        T["haube"] = f                  # keine Haube mehr – nur die Zahlen (Schriftfarbe nach der Fläche)
        T["ohne_haube"] = True
        T["text"] = "auto"
        return T

    @staticmethod
    def _schrift(T):
        """Schriftfarbe auf der Haube: fest aus dem Thema oder – bei "auto" – nach Helligkeit der Haube
        (relative Leuchtdichte nach WCAG), damit sie auf Grau wie auf Schwarz gut lesbar ist."""
        if T.get("text", "auto") != "auto":
            return QColor(T["text"])
        c = QColor(T["haube"])

        def lin(v):
            v /= 255.0
            return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
        L = 0.2126 * lin(c.red()) + 0.7152 * lin(c.green()) + 0.0722 * lin(c.blue())
        return QColor("#0f172a") if L > 0.18 else QColor("#f1f5f9")

    @staticmethod
    def _farbe(text):
        """#rrggbb oder #rrggbbaa (Alpha hinten) → QColor."""
        if len(text) == 9:
            c = QColor(text[:7])
            c.setAlpha(int(text[7:], 16))
            return c
        return QColor(text)

    # ---------- Zeichnen ----------
    def paintEvent(self, _):
        if self.thema == "hell" and getattr(self, "nacht", False):
            import cwk_farben as F                  # Dunkelmodus: Grund wie das Programm
            T = dict(THEMEN["nacht"], rand=F.f("flaeche"), hell=F.f("flaeche"), mitte=F.f("flaeche"), dunkel=F.f("flaeche"),
                     tinte=F.f("text"), haube=F.f("kachel"), spitze=F.f("text_mut"))
        else:
            T = THEMEN[self.thema]
        if self.thema == "hell":
            T = self._programm_farben(T)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        W, H = self.width(), self.height()
        if T.get("stil") == "flach":
            self._flach(p, T, W, H)
            return
        r = QRectF(1, 1, W - 2, H - 2)
        rahmen = QPainterPath()
        rahmen.addRoundedRect(r, 9, 9)
        p.fillPath(rahmen, QColor(T["rand"]))
        ks = T.get("stil") == "konsole"
        rb = 1.5 if T["hell"] == T["dunkel"] or ks else 4      # einfarbiges Instrument: nur feiner Rand
        innen = r.adjusted(rb, rb, -rb, -rb)
        g = QRadialGradient(QPointF(innen.center().x(), innen.bottom() + innen.height() * 0.15), innen.width() * 0.62)
        g.setColorAt(0.0, QColor(T["hell"]))
        g.setColorAt(0.45, QColor(T["mitte"]))
        g.setColorAt(1.0, QColor(T["dunkel"]))
        flaeche = QPainterPath()
        flaeche.addRoundedRect(innen, 7, 7)
        p.fillPath(flaeche, QBrush(g))
        p.setClipPath(flaeche)

        # Bogen: Drehpunkt unter dem Instrument
        cx = innen.center().x()
        rad = min(innen.width() * 0.62, innen.height() * 1.55)
        cy = innen.top() + 10 + rad
        tx = self.tx is not None
        wa, wb = WINKEL_A, WINKEL_B
        r1 = rad * 0.88
        if ks:
            # Stil „konsole“: der Drehpunkt der Nadel ist die blaue Kappe unten in der Mitte. Die Skalen sind
            # Kreisbögen um diesen Punkt – so steht die Nadel überall senkrecht auf der Skala. Je höher das
            # Instrument, desto größer der Bogen; die Breite begrenzt, wie weit er sich öffnet.
            hh, ww = innen.height(), innen.width()
            kappe_b = max(24.0, ww * 0.085)
            cy = innen.bottom() + kappe_b * 0.45                     # knapp unter dem Rand, von der Kappe verdeckt
            r1 = min(hh * 0.873 + kappe_b * 0.45 - 18, ww * 0.58)   # oben bleibt Platz für die Ziffern
            rad = r1 / 0.88
            # halbe Öffnung des Bogens: so weit, dass die äußerste Zahl („+60“) noch ganz ins Instrument passt
            fz = QFont("Segoe UI", max(8, int(H / 11)))
            fz.setBold(True)
            br = QFontMetricsF(fz).tightBoundingRect("+60")
            auf = 60.0
            while auf > 38.0:
                sn, cs = math.sin(math.radians(auf)), math.cos(math.radians(auf))
                if (r1 + 12 + 2.5 + sn * br.width() / 2.0 + cs * br.height() / 2.0) * sn + br.width() / 2.0 <= ww / 2.0 - 8:
                    break
                auf -= 1.0
            wa, wb = 90.0 + auf, 90.0 - auf

        def punkt(a, rr):
            w = math.radians(wa + (wb - wa) * a)
            return QPointF(cx + rr * math.cos(w), cy - rr * math.sin(w))

        def bogen(a0, a1, rr, farbe, breite):
            pfad = QPainterPath()
            n = 40
            for i in range(n + 1):
                q = punkt(a0 + (a1 - a0) * i / n, rr)
                pfad.moveTo(q) if i == 0 else pfad.lineTo(q)
            p.setPen(QPen(QColor(farbe), breite, Qt.SolidLine, Qt.FlatCap))
            p.drawPath(pfad)

        f = QFont("Segoe UI", max(8, int(H / 13)))
        f.setBold(True)
        p.setFont(f)
        if ks:
            self._konsole(p, T, innen, punkt, bogen, rad, r1, tx, H)
            p.setClipping(False)
            p.end()
            return
        if not tx:
            bogen(0.0, S9_ANTEIL, r1, T["tinte"], 2.2)
            bogen(S9_ANTEIL, 1.0, r1, T["rot"], 4.0)
            bogen(S9_ANTEIL, 1.0, r1 - 5, T["rot"], 1.4)
            for s in range(0, 10):
                a = s / 9.0 * S9_ANTEIL
                lang = s % 2 == 1
                p.setPen(QPen(QColor(T["tinte"]), 2.0 if lang else 1.2))
                p.drawLine(punkt(a, r1), punkt(a, r1 + (10 if lang else 6)))
                if lang:
                    self._text(p, punkt(a, r1 + 20), str(s), T["tinte"])
            for z in (10, 20, 30, 40, 50, 60):
                a = anteil(z)
                p.setPen(QPen(QColor(T["rot"]), 2.0 if z % 20 == 0 else 1.2))
                p.drawLine(punkt(a, r1), punkt(a, r1 + (10 if z % 20 == 0 else 6)))
                if z % 20 == 0:
                    self._text(p, punkt(a, r1 + 21), "+%d" % z, T["rot"])
            p.setPen(QColor(T["tinte"]))
            fs = QFont("Segoe UI", max(7, int(H / 22)))       # klein, damit es nicht in die Skala ragt
            fs.setBold(True)
            p.setFont(fs)
            p.drawText(QRectF(innen.left() + 7, innen.top() + 3, 160, 18), Qt.AlignLeft | Qt.AlignVCenter, _tr("S-Meter"))
            p.setFont(f)
            # innere dB-Skala
            f2 = QFont("Segoe UI", max(7, int(H / 17)))
            p.setFont(f2)
            r2 = rad * 0.765
            bogen(0.0, 1.0, r2, T["tinte"], 1.0)
            for db in (-36, -24, -12, 0, 20, 40):
                a = anteil(db)
                p.setPen(QPen(QColor(T["tinte"]), 1.0))
                p.drawLine(punkt(a, r2), punkt(a, r2 - 5))
                self._text(p, punkt(a, r2 - 13), ("%+d" % db) if db else "0", T["tinte"], f2)
        else:
            # Senden: ALC-Skala, grüner Bereich wie am IC-7300 (für FT8: möglichst wenig ALC)
            bogen(0.0, 1.0, r1, T["tinte"], 2.2)
            bogen(0.0, self.alc_zone, r1 - 4, T.get("gruen", "#15803d"), 5.0)
            for i in range(0, 11):
                a = i / 10.0
                lang = i % 5 == 0
                p.setPen(QPen(QColor(T["tinte"]), 2.0 if lang else 1.1))
                p.drawLine(punkt(a, r1), punkt(a, r1 + (10 if lang else 6)))
            p.setPen(QColor(T["tinte"]))
            p.drawText(QRectF(innen.left() + 8, innen.top() + 4, 60, 24), Qt.AlignLeft | Qt.AlignVCenter, "ALC")
            # Beschriftung oben links unter „ALC“ – frei von Bogen und Nadel
            fz = QFont("Segoe UI", max(7, int(H / 19)))
            fz.setBold(True)
            p.setFont(fz)
            p.setPen(QColor(T.get("gruen", "#15803d")))
            p.drawText(QRectF(innen.left() + 8, innen.top() + 26, 160, 18), Qt.AlignLeft | Qt.AlignVCenter,
                       "Ziel: bis %d %%" % round(self.alc_zone * 100))

        # Haube unten (Nadelabdeckung) mit den Werten
        hh = innen.height() * 0.30
        haube = QPainterPath()
        haube.addEllipse(QPointF(cx, innen.bottom() + hh * 0.35), innen.width() * 0.48, hh * 1.15)
        if not T.get("ohne_haube"):
            p.fillPath(haube, QColor(T["haube"]))

        # Nadeln: Spitzenwert blass, aktueller Wert rot
        for wert, farbe, breite in ((self.spitze, self._farbe(T.get("spitze", "#ffffff6e")), 2.0), (self.stand, QColor(T["rot"]), 2.4)):
            p.setPen(QPen(farbe, breite, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(punkt(wert, rad * (0.70 if T.get("ohne_haube") else 0.30)), punkt(wert, r1 + 6))
        if not T.get("ohne_haube"):
            p.fillPath(haube, QColor(T["haube"]))

        # Werte auf der Haube
        f3 = QFont("Consolas", max(8, int(H / 12)))
        f3.setBold(True)
        p.setFont(f3)
        p.setPen(self._schrift(T))
        if tx:
            t = self.tx
            teile = []
            if t.get("alc") is not None:
                teile.append("ALC %d %%" % round(t["alc"] * 100))
            if t.get("po") is not None:
                teile.append("%.0f W" % t["po"])
            elif t.get("po_rel") is not None:
                teile.append("Po %d %%" % round(t["po_rel"] * 100))
            if t.get("swr") is not None:
                teile.append("SWR %.1f" % t["swr"])
            zeile = "  ".join(teile) or "Senden"
        elif self.db is None:
            zeile = "kein Signal vom Gerät"
        else:
            zeile = "%s   %+d dB" % (s_text(self.db), self.db)
        # Text passend machen: beim Senden (längere Zeile) kleiner, nie breiter als die Haube oben
        groesse = max(7, int(H / (15 if tx else 12)))
        while groesse > 7:
            f3.setPointSize(groesse)
            p.setFont(f3)
            if p.fontMetrics().horizontalAdvance(zeile) <= innen.width() * (0.55 if tx else 0.6):
                break
            groesse -= 1
        hoch = hh * (1.15 if T.get("ohne_haube") else 0.75)     # ohne Haube: Zahlen etwas höher
        p.drawText(QRectF(innen.left(), innen.bottom() - hoch, innen.width(), hh * 0.7), Qt.AlignCenter, zeile)
        p.setClipping(False)
        if not self.knoepfe:
            p.end()
            return
        # ✕ oben rechts: S-Meter ausschalten
        zr = self._zu_rect()
        hover = getattr(self, "_hover", None) == "zu"
        if hover:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(T["rot"]))
            p.drawRoundedRect(zr, 4, 4)
        p.setPen(QPen(QColor("#ffffff" if hover else T["tinte"]), 1.8))
        k = zr.adjusted(6.5, 6.5, -6.5, -6.5)
        p.drawLine(k.topLeft(), k.bottomRight())
        p.drawLine(k.topRight(), k.bottomLeft())
        # An-/Abdocken: Kästchen mit Pfeil hinaus (abdocken) bzw. hinein (andocken)
        dr = self._dock_rect()
        dh = getattr(self, "_hover", None) == "dock"
        if dh:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#2563eb"))
            p.drawRoundedRect(dr, 4, 4)
        farbe = QColor("#ffffff" if dh else T["tinte"])
        p.setPen(QPen(farbe, 1.5))
        p.setBrush(Qt.NoBrush)
        q = dr.adjusted(5, 8, -9, -5)                        # Kästchen unten links
        p.drawRect(q)
        a, b = QPointF(q.center().x(), q.center().y()), QPointF(dr.right() - 5, dr.top() + 5)
        if self.schwebend:
            a, b = b, a                                      # Pfeil zeigt hinein = andocken
        p.drawLine(a, b)
        wi = math.atan2(b.y() - a.y(), b.x() - a.x())
        for d in (0.45, -0.45):
            p.drawLine(b, QPointF(b.x() - 5 * math.cos(wi + d), b.y() - 5 * math.sin(wi + d)))
        if self.schwebend:                                   # Griff zum Größerziehen
            p.setPen(QPen(QColor(T["spitze"][:7]) if T["hell"] == T["dunkel"] else self._schrift(T), 1.2))
            for i in (5, 9, 13):
                p.drawLine(QPointF(W - 4, H - 4 - i), QPointF(W - 4 - i, H - 4))
        p.end()

    def _flach(self, p, T, W, H):
        """Flaches Zeigerinstrument: ein flacher Bogen über die ganze Breite. Obere Skala S1 … S9 (weiß) und
        +20 … +60 dB (blau), untere Skala die Leistung 0 … 100 W; der rote Zeiger kommt von unten.
        Rechts unten der Messwert als Zahl, rechts oben der Spitzenwert."""
        from PyQt5.QtGui import QRadialGradient
        r = QRectF(0.5, 0.5, W - 1, H - 1)
        weg = QPainterPath()
        weg.addRoundedRect(r, 9, 9)
        g = QRadialGradient(QPointF(W / 2.0, H * 1.25), max(W * 0.62, H * 1.2))
        g.setColorAt(0.0, QColor(T["dunkel"]))
        g.setColorAt(0.45, QColor(T["mitte"]))
        g.setColorAt(1.0, QColor(T["hell"]))
        p.fillPath(weg, g)
        p.setPen(QPen(QColor(T["rand"]), 1))
        p.setBrush(Qt.NoBrush)
        p.drawPath(weg)
        p.setClipPath(weg)
        halb = 22.0                                          # Bogen von −22° bis +22° um die Senkrechte
        b_halb = W / 2.0 - 24.0                              # halbe Sehne
        ra = b_halb / math.sin(math.radians(halb))
        cx, cy = W / 2.0, 28.0 + ra                          # Scheitel des Bogens 28 Punkte unter dem oberen Rand

        def pt(w, rr):
            a = math.radians(w - 90.0)
            return QPointF(cx + rr * math.cos(a), cy + rr * math.sin(a))

        def bogen(w0, w1, rr, farbe, breite):
            p.setPen(QPen(QColor(farbe), breite, Qt.SolidLine, Qt.FlatCap))
            p.drawArc(QRectF(cx - rr, cy - rr, 2 * rr, 2 * rr), int(round((90.0 - w0) * 16)), int(round(-(w1 - w0) * 16)))

        def winkel(x):                                       # Stellung 0 … 1 → Winkel
            return -halb + 2 * halb * max(0.0, min(1.0, x))
        tx = self.tx is not None
        f = QFont(self.font())
        f.setBold(True)
        f.setPixelSize(max(9, int(H * 0.115)))
        p.setFont(f)
        fm = QFontMetricsF(f)
        w9 = winkel(S9_ANTEIL)
        hell_s, hell_w = (0.45, 1.0) if tx else (1.0, 0.75)   # beim Senden tritt die Leistungsskala hervor
        p.setOpacity(hell_s)
        bogen(-halb, w9, ra, T["tinte"], 2.2)
        bogen(w9, halb, ra, T["blau"], 2.2)
        for text, db in (("1", -48), ("3", -36), ("5", -24), ("7", -12), ("9", 0), ("+20", 20), ("+40", 40), ("+60", 60)):
            w = winkel(anteil(db))
            farbe = QColor(T["blau"] if db > 0 else T["tinte"])
            p.setPen(QPen(farbe, 1.6))
            p.drawLine(pt(w, ra), pt(w, ra + 6))
            m = pt(w, ra + 8 + fm.height() / 2.0)
            p.drawText(QRectF(m.x() - 30, m.y() - fm.height() / 2.0, 60, fm.height()), Qt.AlignCenter, text)
        p.setOpacity(hell_w)
        ri = ra - 15
        bogen(-halb, halb, ri, T["spitze"], 1.4)
        f2 = QFont(f)
        f2.setBold(False)
        f2.setPixelSize(max(8, int(H * 0.095)))
        p.setFont(f2)
        fm2 = QFontMetricsF(f2)
        for watt in (0, 25, 50, 75, 100):
            w = winkel(leistung_anteil(watt / 100.0))
            p.setPen(QPen(QColor(T["spitze"]), 1.3))
            p.drawLine(pt(w, ri), pt(w, ri - 5))
            m = pt(w, ri - 7 - fm2.height() / 2.0)
            p.drawText(QRectF(m.x() - 30, m.y() - fm2.height() / 2.0, 60, fm2.height()), Qt.AlignCenter,
                       "%d W" % watt if watt == 100 else str(watt))
        p.setOpacity(1.0)
        if self.spitze > self.stand + 0.01 and not tx:        # Spitzenwert als kleine Marke auf dem Bogen
            w = winkel(self.spitze)
            p.setPen(QPen(QColor(T["blau"]), 2))
            p.drawLine(pt(w, ra - 4), pt(w, ra + 4))
        w = winkel(self.stand)                                # Zeiger: von unten bis knapp über den Bogen
        p.setPen(QPen(QColor(T["rot"]), 2.6, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(pt(w * 0.8, ra - (H - 22.0)), pt(w, ra + 4))
        p.setClipping(False)
        f3 = QFont(f)
        f3.setPixelSize(max(9, int(H * 0.12)))
        p.setFont(f3)
        if tx:
            po = self.tx.get("po")
            text = "SENDEN" + (" · %d W" % round(po) if po is not None else "")
            swr = self.tx.get("swr")
            if swr:
                text += " · SWR %.1f" % swr
        elif self.db is None:
            text = "kein Signal"
        else:
            text = "%s · %+d dB" % (s_text(self.db), round(self.db))
        p.setPen(QColor(T["tinte"]))
        p.drawText(QRectF(8, H - 8 - fm.height(), W - 16, fm.height() + 2), Qt.AlignRight | Qt.AlignVCenter, text)
        p.setFont(f2)
        p.setPen(QColor(T["spitze"]))
        p.drawText(QRectF(8, 4, 30, fm2.height()), Qt.AlignLeft | Qt.AlignVCenter, "S")
        if not tx and self.db is not None:
            sp_db = (self.spitze / S9_ANTEIL) * 54.0 - 54.0 if self.spitze <= S9_ANTEIL else (self.spitze - S9_ANTEIL) / (1.0 - S9_ANTEIL) * 60.0
            p.drawText(QRectF(W - 128, 4, 120, fm2.height()), Qt.AlignRight | Qt.AlignVCenter, "PEAK " + s_text(sp_db))

    def _konsole(self, p, T, innen, punkt, bogen, rad, r1, tx, H):
        """Stil „konsole“: S-Skala außen (dunkelblau, über S9 rot), innen die blaue Leistungsskala. Beim Empfang
        zeigt die Nadel den S-Wert, beim Senden die Leistung – die jeweils andere Skala tritt zurück."""
        def blass(farbe, an):
            c = QColor(farbe)
            if not an:
                c.setAlpha(70)
            return c
        tinte, rot, blau = blass(T["tinte"], not tx), blass(T["rot"], not tx), blass(T["blau"], tx or True)
        f = QFont("Segoe UI", max(8, int(H / 11)))
        f.setBold(True)
        p.setFont(f)
        mitte = punkt(0.0, 0.0)

        def zahl(a, rr, text, farbe, nach_aussen=True, luft=2.5):
            """Beschriftung an der Stelle a der Skala: zwischen Teilstrich (Ende bei rr) und Schrift bleibt überall
            derselbe Abstand – gemessen an der Ecke der Ziffern, die dem Bogen am nächsten kommt. (Säße nur die
            Mitte der Schrift auf einem Kreis, rückten breite Zahlen wie „+40“ und „+60“ an den Bogen heran.)"""
            q = punkt(a, rr)
            lang = math.hypot(q.x() - mitte.x(), q.y() - mitte.y()) or 1.0
            ex, ey = (q.x() - mitte.x()) / lang, (q.y() - mitte.y()) / lang          # Richtung nach außen
            b = p.fontMetrics().tightBoundingRect(text)
            halb = abs(ex) * b.width() / 2.0 + abs(ey) * b.height() / 2.0           # halbe Ausdehnung in dieser Richtung
            weg = (luft + halb) * (1 if nach_aussen else -1)
            m = QPointF(q.x() + ex * weg, q.y() + ey * weg)                          # Mitte der Ziffern
            p.setPen(QColor(farbe))
            p.drawText(QPointF(m.x() - b.x() - b.width() / 2.0, m.y() - b.y() - b.height() / 2.0), text)
        bogen(0.0, S9_ANTEIL, r1, tinte, 3.0)
        bogen(S9_ANTEIL, 1.0, r1, rot, 6.0)
        for s in range(1, 10):
            a = s / 9.0 * S9_ANTEIL
            lang = s % 2 == 1
            p.setPen(QPen(tinte, 2.6 if lang else 1.6))
            p.drawLine(punkt(a, r1), punkt(a, r1 + (12 if lang else 7)))
            if lang:
                zahl(a, r1 + 12, str(s), tinte)
        for z in (10, 20, 30, 40, 50, 60):
            a = anteil(z)
            p.setPen(QPen(rot, 2.6 if z % 20 == 0 else 1.6))
            p.drawLine(punkt(a, r1), punkt(a, r1 + (12 if z % 20 == 0 else 7)))
            if z % 20 == 0:
                zahl(a, r1 + 12, "+%d" % z, rot)
        fs = QFont("Segoe UI", max(7, int(H / 20)))
        fs.setBold(True)
        p.setFont(fs)
        p.setPen(tinte)
        p.drawText(QRectF(innen.left() + 9, innen.top() + 4, 80, 18), Qt.AlignLeft | Qt.AlignVCenter, "S")
        p.setPen(rot)
        p.drawText(QRectF(innen.right() - 89, innen.top() + 4, 80, 18), Qt.AlignRight | Qt.AlignVCenter, "dB")
        # innen: Leistung 0 … 100 W
        r2 = r1 * 0.80
        bogen(W_VON, W_BIS, r2, blau, 2.4 if tx else 1.4)
        f2 = QFont("Segoe UI", max(7, int(H / 19)))
        f2.setBold(bool(tx))
        for watt in (0, 25, 50, 75, 100):
            a = leistung_anteil(watt / 100.0)
            p.setPen(QPen(blau, 1.6 if tx else 1.2))
            p.drawLine(punkt(a, r2), punkt(a, r2 - 6))
            p.setFont(f2)
            zahl(a, r2 - 6, "%d W" % watt if watt == 100 else str(watt), blau, nach_aussen=False, luft=4.0)
        # Nadel: ihr Drehpunkt ist die blaue Kappe (zugleich der Mittelpunkt der Bögen). Sie kommt immer aus der
        # Kappe und steht senkrecht auf der Skala wie die Teilstriche – beim Empfang zeigt sie auf der S-Skala,
        # beim Senden auf der Leistungsskala; die Spitze reicht knapp über den äußeren Bogen.
        achse = punkt(0.0, 0.0)
        kappe_b = max(24.0, innen.width() * 0.085)
        kappe_h = kappe_b * 0.8
        spitze = punkt(self.spitze, r1 + 8)
        p.setPen(QPen(self._farbe(T.get("spitze", "#94a3b8")), 2.0, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(achse, spitze)
        ende = punkt(self.stand, r1 + 8)
        p.setPen(QPen(QColor(0, 0, 0, 55), 4.0, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(achse + QPointF(3, 3), ende + QPointF(3, 3))
        p.setPen(QPen(QColor(T["rot"]), 2.8, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(achse, ende)
        km = QPointF(innen.center().x(), innen.bottom() + 1)
        glanz = QRadialGradient(QPointF(km.x() - kappe_b * 0.35, km.y() - kappe_h * 0.75), kappe_b * 1.25)
        glanz.setColorAt(0.0, QColor(T.get("haube_hell", T["haube"])))
        glanz.setColorAt(1.0, QColor(T["haube"]))
        p.setPen(QPen(QColor(T.get("haube_rand", T["haube"])), 1.0))
        p.setBrush(QBrush(glanz))
        p.drawEllipse(km, kappe_b, kappe_h)
        # Werte unten in den Ecken, links und rechts neben dem Bereich, den die Nadel überstreicht
        if tx:
            t = self.tx
            links = "%.0f W" % t["po"] if t.get("po") is not None else \
                "%d %%" % round(t["po_rel"] * 100) if t.get("po_rel") is not None else "Senden"
            rechts = "SWR %.1f" % t["swr"] if t.get("swr") is not None else ""
        elif self.db is None:
            links, rechts = "kein Signal", ""
        else:
            links, rechts = s_text(self.db), "%+d dB" % self.db
        f3 = QFont("Segoe UI", 8)
        f3.setBold(True)
        p0, p1 = punkt(0.0, r1), punkt(1.0, r1)
        groesse = max(8, int(H / 9))
        while True:
            f3.setPointSize(groesse)
            p.setFont(f3)
            fm = p.fontMetrics()
            hoch = fm.height()
            oben = innen.bottom() - hoch - 6
            teil = (achse.y() - oben) / max(1.0, achse.y() - p0.y())
            frei_l = achse.x() + (p0.x() - achse.x()) * teil - 10 - (innen.left() + 12)
            frei_r = (innen.right() - 12) - (achse.x() + (p1.x() - achse.x()) * teil + 10)
            if groesse <= 7 or (fm.horizontalAdvance(links) <= frei_l and fm.horizontalAdvance(rechts) <= frei_r):
                break
            groesse -= 1
        p.setPen(QColor(T["text"]))
        p.drawText(QRectF(innen.left() + 12, oben, max(frei_l, 10) + 6, hoch + 2), Qt.AlignLeft | Qt.AlignVCenter, links)
        if rechts:
            b_r = max(frei_r, 10) + 6
            p.drawText(QRectF(innen.right() - 12 - b_r, oben, b_r, hoch + 2), Qt.AlignRight | Qt.AlignVCenter, rechts)

    def _text(self, p, q, text, farbe, font=None):
        if font:
            p.setFont(font)
        p.setPen(QColor(farbe))
        fm = p.fontMetrics()
        b = fm.horizontalAdvance(text)
        p.drawText(QRectF(q.x() - b / 2 - 2, q.y() - fm.height() / 2, b + 4, fm.height()), Qt.AlignCenter, text)
