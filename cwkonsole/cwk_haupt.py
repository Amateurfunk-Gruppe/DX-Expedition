# -*- coding: utf-8 -*-
"""Hauptfenster der CW-Konsole.

Oben: Kopfzeile (Rufzeichen, Frequenz, Verbindung, UTC) und die Kacheln LOCK, ZUSTAND, PITCH, WPM, SNR,
AFC, BK-IN, KEYER. Darunter der Wasserfall mit S-Meter, darunter die Felder der anderen Stationen
(Mehrfach-Decoder). Links das Gespräch auf der Empfangsfrequenz, rechts was gesendet wird und die Gegenstation.
Unten: Eingabe mit SENDEN/STOP, Textbausteine und die QSO-Felder.

Farben im Empfang: Zielstation (Rufzeichen im Feld CALL) magenta, Station im Filter grün, andere in Textfarbe,
selbst Gesendetes auf gelbem Grund, das Wort, das gerade gelesen wird, kursiv."""
import html
import re
import time

from PyQt5.QtCore import QEvent, QObject, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, QUrl, pyqtSignal
from PyQt5.QtGui import (QColor, QFont, QFontMetricsF, QIcon, QKeyEvent, QKeySequence, QPainter, QPainterPath, QPen, QPixmap, QPolygonF,
                         QStandardItem, QStandardItemModel, QTextCursor)
from PyQt5.QtWidgets import (QApplication, QFrame, QGridLayout, QHBoxLayout, QLabel, QLayout, QScrollArea, QLineEdit, QListWidget,
                             QListWidgetItem, QMainWindow, QPushButton, QShortcut, QSizePolicy, QSplitter,
                             QTextBrowser, QVBoxLayout, QWidget, QStyleFactory, QCheckBox, QComboBox, QCompleter,
                             QStyle, QStyledItemDelegate, QDialog, QSlider, QSpinBox, QStackedWidget, QTabBar, QTabWidget)

import os

import cwk_qrzseite  # lädt die Web-Ansicht von Qt; muss vor dem Anlegen der QApplication geschehen
import cwk_cty
import cwk_farben as F
import cwk_messplatz
import cwk_retro
import cwk_bausteine
import cwk_text
import cwk_baender
import cwk_klartext
import cwk_qrz
import cwk_bandplan
import cwk_ampel
import cwk_statistik
from PyQt5.QtGui import QDesktopServices
from PyQt5.QtCore import QUrl
import cwk_vfo
import cwk_panorama
import cwk_baken
import cwk_deutsch
import cwk_englisch
import cwk_auto
import cwk_contest
import cwk_sprache
import cwk_tastung
from cwk_smeter import SMeter, SwrMerker
import cwk_wasserfall
from cwk_wasserfall import Wasserfall

try:
    from version import VERSION
except Exception:
    VERSION = "?"

BETRIEBSZEICHEN = re.compile(r"(&lt;[A-Z]{2,3}&gt;|=|\?)")
WORT = re.compile(r"(\s+)")

# Farben der Rollen im Empfangstext und in den Stationsfeldern: cwk_farben.rolle() (passend zum Thema);
# auf dem Wasserfall gelten die Farben aus cwk_wasserfall.ROLLE_WF
ICH_GRUND, ICH_TEXT = "#fff1a6", "#4d3d00"


class Mitlaufen:
    """Hält ein Textfeld beim neuesten Text unten – auch wenn das Feld den Text erst nach dem Setzen fertig
    anordnet oder selbst nach oben springt. Hat man selbst hochgerollt (Mausrad, Rollbalken), um etwas
    nachzulesen, bleibt die Stelle stehen, bis man wieder ganz nach unten rollt."""

    def __init__(self, feld):
        self.feld = feld
        self.folgen = True
        self.selbst = False                  # das Programm rollt gerade selbst
        self.hand = False                    # die nächste Änderung kommt vom Mausrad oder Rollbalken
        r = feld.verticalScrollBar()
        r.actionTriggered.connect(self._aktion)
        r.valueChanged.connect(self._gerollt)
        r.rangeChanged.connect(self._bereich)

    def _aktion(self, _art):
        self.hand = True                     # kommt vor der Änderung des Werts
        QTimer.singleShot(0, self._aktion_fertig)

    def _aktion_fertig(self):
        """Nach Mausrad/Rollbalken: ob man jetzt unten ist, entscheidet, ob mitgelaufen wird. Hat sich nichts bewegt
        (schon ganz unten und Rad nach unten), darf die Merke „von Hand“ nicht stehen bleiben – sonst hielte das
        Programm den nächsten Sprung des Feldes für Hochrollen und liefe nicht mehr mit."""
        self.hand = False
        r = self.feld.verticalScrollBar()
        self.folgen = r.value() >= r.maximum() - 4

    def _unten(self):
        r = self.feld.verticalScrollBar()
        self.selbst = True
        r.setValue(r.maximum())
        self.selbst = False

    def _gerollt(self, wert):
        if self.selbst:
            return
        r = self.feld.verticalScrollBar()
        if self.hand or r.isSliderDown():
            self.hand = False
            self.folgen = wert >= r.maximum() - 4
        elif self.folgen and wert < r.maximum():
            self._unten()                    # das Feld ist von selbst weggesprungen

    def _bereich(self, _von, _bis):
        if self.folgen:
            self._unten()

    def _nachholen(self):
        """Nach dem Markieren mit der Maus: den Inhalt setzen, der inzwischen gewartet hat."""
        text = getattr(self, "wartet", None)
        if text is None:
            return
        if self._maus_markiert():
            QTimer.singleShot(250, self._nachholen)
            return
        self.html(text)

    def _maus_markiert(self):
        """Wird gerade mit gedrückter linker Maustaste im Feld markiert?"""
        return bool(QApplication.mouseButtons() & Qt.LeftButton) and self.feld.viewport().underMouse()

    def html(self, text):
        """Neuen Inhalt setzen. Eine Markierung bleibt dabei erhalten (sonst wäre sie mit jedem neu empfangenen
        Zeichen weg, und „Kopieren“ nähme das ganze Feld). Solange mit gedrückter Maustaste markiert wird, wartet
        der neue Inhalt, bis die Taste losgelassen ist."""
        f = self.feld
        if self._maus_markiert():
            neu = getattr(self, "wartet", None) is None
            self.wartet = text
            if neu:
                QTimer.singleShot(250, self._nachholen)
            return
        self.wartet = None
        r = f.verticalScrollBar()
        alt = r.value()
        c = f.textCursor()
        auswahl = (c.anchor(), c.position()) if c.hasSelection() else None
        self.selbst = True
        try:
            f.setHtml(text)
            if auswahl:
                ende = max(0, f.document().characterCount() - 1)
                a, p = min(auswahl[0], ende), min(auswahl[1], ende)
                if a != p:
                    c = f.textCursor()
                    c.setPosition(a)
                    c.setPosition(p, QTextCursor.KeepAnchor)
                    f.setTextCursor(c)
            r.setValue(r.maximum() if self.folgen else alt)
        finally:
            self.selbst = False

def ist_call(w):
    w = w.strip().upper()
    if not cwk_cty.ist_rufzeichen(w):
        return False
    try:
        return cwk_cty.laden().lookup(w) is not None
    except Exception:
        return True


# ---------------------------------------------------------------------------
# Bausteine der Oberfläche
# ---------------------------------------------------------------------------
SUCH_AB = 200          # Hz: ab so viel Verstimmen gilt es als Suche nach einer anderen Station (Empfang wird geleert)


class Kurzschild(QLabel):
    """Schild, das seinen Text mit „…“ kürzt, statt das Fenster breiter zu machen. Der volle Text steht im Tooltip."""

    def __init__(self, text=""):
        super().__init__()
        self._voll = ""
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
        self.setText(text)

    def setText(self, text):
        self._voll = text or ""
        self.setToolTip(self._voll)
        self.updateGeometry()
        self._kuerzen()

    def text(self):
        return self._voll

    def _kuerzen(self):
        QLabel.setText(self, self.fontMetrics().elidedText(self._voll, Qt.ElideRight, max(20, self.width())))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._kuerzen()

    def sizeHint(self):
        g = super().sizeHint()
        return QSize(self.fontMetrics().horizontalAdvance(self._voll) + 8, g.height())

    def minimumSizeHint(self):
        return QSize(60, super().minimumSizeHint().height())


class _VorschlagZeile(QStyledItemDelegate):
    """Eine Zeile der Wortvorschläge: links die Wendung (das schon Getippte fett), rechts das CW dazu als Schild."""
    HOEHE = 34

    def sizeHint(self, opt, index):
        return QSize(200, self.HOEHE)

    def paint(self, p, opt, index):
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(opt.rect)
        gewaehlt = bool(opt.state & QStyle.State_Selected) or bool(opt.state & QStyle.State_MouseOver)
        if gewaehlt:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(F.f("flaeche2")))
            p.drawRoundedRect(r.adjusted(3, 2, -3, -2), 6, 6)
        wendung, cw = index.data(Qt.DisplayRole) or "", index.data(Qt.UserRole + 1) or ""
        getippt = int(index.data(Qt.UserRole + 3) or 0)
        f = QFont(opt.font)
        fett = QFont(f)
        fett.setBold(True)
        x = r.left() + 34
        for text, font, farbe in ((wendung[:getippt], fett, F.f("text")), (wendung[getippt:], fett, F.f("text_mut"))):
            if text:
                p.setFont(font)
                p.setPen(QColor(farbe))
                w = QFontMetricsF(font).width(text)
                p.drawText(QRectF(x, r.top(), w + 2, r.height()), Qt.AlignVCenter | Qt.AlignLeft, text)
                x += w
        mono = QFont("Consolas")
        mono.setStyleHint(QFont.Monospace)
        mono.setBold(True)
        mono.setPixelSize(max(11, opt.font.pixelSize() if opt.font.pixelSize() > 0 else 13))
        if bool(opt.state & QStyle.State_Selected):
            p.setFont(fett)
            p.setPen(QColor(F.f("rand")))
            p.drawText(QRectF(r.left() + 12, r.top(), 18, r.height()), Qt.AlignVCenter | Qt.AlignLeft, "✓")
        bw = QFontMetricsF(mono).width(cw) + 18
        schild = QRectF(r.right() - bw - 10, r.top() + 5, bw, r.height() - 10)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(ICH_GRUND))
        p.drawRoundedRect(schild, 5, 5)
        p.setFont(mono)
        p.setPen(QColor(ICH_TEXT))
        p.drawText(schild, Qt.AlignCenter, cw)
        p.restore()


class VorschlagFenster(QFrame):
    """Wortvorschläge als kleine Karte über dem Eingabefeld: Kopfzeile mit Schließen-Knopf, darunter die
    Wendungen mit dem CW dazu. Nimmt keinen Tastaturfokus – getippt wird weiter im Eingabefeld, das die Tasten
    ↓ ↑ Enter Tab Esc an die Karte weitergibt (siehe eventFilter)."""
    gewaehlt = pyqtSignal(str)
    BREITE = 440

    def __init__(self, feld):
        super().__init__(feld.window(), Qt.ToolTip | Qt.FramelessWindowHint)
        self.feld = feld
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setObjectName("vorschlaege")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 6, 8, 8)
        lay.setSpacing(4)
        kopf = QHBoxLayout()
        self.titel = QLabel("VORSCHLÄGE")
        self.titel.setObjectName("vs_titel")
        kopf.addWidget(self.titel)
        self.tipp = QLabel("↓ wählen · Enter übernimmt")
        self.tipp.setObjectName("vs_tipp")
        kopf.addStretch(1)
        kopf.addWidget(self.tipp)
        self.zu = QPushButton("×")
        self.zu.setObjectName("vs_zu")
        self.zu.setFixedSize(26, 26)
        self.zu.setFocusPolicy(Qt.NoFocus)
        self.zu.setToolTip("Vorschläge schließen (Esc)")
        self.zu.clicked.connect(self.hide)
        kopf.addWidget(self.zu)
        lay.addLayout(kopf)
        self.liste = QListWidget()
        self.liste.setObjectName("vs_liste")
        self.liste.setFocusPolicy(Qt.NoFocus)
        self.liste.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.liste.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.liste.setMouseTracking(True)
        self.liste.setItemDelegate(_VorschlagZeile(self.liste))
        self.liste.itemClicked.connect(lambda it: self.gewaehlt.emit(it.text()))
        lay.addWidget(self.liste)
        feld.installEventFilter(self)

    def _stil(self):
        self.setStyleSheet(
            "QFrame#vorschlaege { background: %s; border: 1px solid %s; border-radius: 10px; }"
            "QLabel#vs_titel { color: %s; font-weight: bold; letter-spacing: 1px; background: transparent; }"
            "QLabel#vs_tipp { color: %s; font-size: 8pt; background: transparent; }"
            "QPushButton#vs_zu { border: none; border-radius: 13px; background: %s; color: %s; font-weight: bold; "
            "font-size: 13pt; padding: 0 0 2px 0; }"
            "QPushButton#vs_zu:hover { background: %s; color: #ffffff; }"
            "QListWidget#vs_liste { background: transparent; border: none; outline: none; }"
            % (F.f("flaeche"), F.f("rand"), F.f("text_mut"), F.f("text_mut"), F.f("flaeche2"), F.f("text"), F.f("rand")))

    def zeigen(self, vorschlaege, woerter):
        """vorschlaege: [(Wendung, CW, Zahl der getippten Wörter)], woerter: die getippten Wörter vor der Marke."""
        self.liste.clear()
        for k, cw, n in vorschlaege:
            z = QListWidgetItem(k)
            z.setData(Qt.UserRole + 1, cw)
            z.setData(Qt.UserRole + 3, len(" ".join(woerter[-n:])))       # so viele Zeichen sind schon getippt
            self.liste.addItem(z)
        self.liste.setCurrentRow(-1)                # nichts vorgewählt: Enter sendet weiter
        self._stil()
        h_liste = len(vorschlaege) * _VorschlagZeile.HOEHE + 4
        self.liste.setFixedHeight(h_liste)
        self.layout().activate()
        hoehe = self.layout().minimumSize().height()
        breite = min(self.BREITE, max(260, self.feld.width()))
        self.setFixedSize(breite, hoehe)
        self.move(self.feld.mapToGlobal(QPoint(0, -hoehe - 6)))
        self.show()

    def auswahl(self):
        it = self.liste.currentItem()
        return it.text() if it is not None and self.liste.currentRow() >= 0 else None

    def eventFilter(self, feld, ev):
        if ev.type() == QEvent.FocusOut:
            self.hide()
        elif ev.type() == QEvent.KeyPress and self.isVisible():
            taste = ev.key()
            n = self.liste.count()
            if taste in (Qt.Key_Down, Qt.Key_Up) and n:
                r = self.liste.currentRow()
                r = (r + 1) % n if taste == Qt.Key_Down else (n - 1 if r <= 0 else r - 1)
                self.liste.setCurrentRow(r)
                return True
            if taste in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Tab) and self.auswahl():
                self.gewaehlt.emit(self.auswahl())
                return True                         # dieses Enter galt dem Vorschlag, nicht dem Senden
            if taste == Qt.Key_Escape:
                self.hide()
                return True
        return False


class BandFenster(QWidget):
    """Eigenes Fenster für das Band-Spektrum (Knopf GROSS). Schließen gibt es an das Hauptfenster zurück."""
    zu = pyqtSignal()

    def __init__(self, eltern):
        super().__init__(eltern, Qt.Window)
        self.setWindowTitle("Band-Spektrum – CW-Konsole")
        self.setToolTip("F11: Vollbild, Esc: zurück")
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)

    def vollbild_umschalten(self):
        """F11 oder Doppelklick auf das Spektrum: das Fenster füllt den ganzen Bildschirm, noch einmal: zurück."""
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_F11:
            self.vollbild_umschalten()
        elif e.key() == Qt.Key_Escape and self.isFullScreen():
            self.showNormal()
        else:
            super().keyPressEvent(e)

    def closeEvent(self, e):
        self.zu.emit()
        super().closeEvent(e)


SMETER_B, SMETER_H = 300, 100              # S-Meter oben rechts neben den Kacheln


class Kachel(QFrame):
    geklickt = pyqtSignal()
    rad = pyqtSignal(int)

    def __init__(self, titel, wert="–", unter="", tipp=""):
        super().__init__()
        self.setObjectName("kachel")
        self.setMinimumWidth(104)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 1, 6, 2)
        lay.setSpacing(0)
        self.setFixedHeight(66 if F.thema() == "messplatz" else 48)                  # zwei Reihen Kacheln sind so hoch wie das S-Meter daneben
        self.t = QLabel(titel)
        self.t.setObjectName("kachel_titel")
        if F.thema() == "messplatz":
            self.w = cwk_messplatz.PunktLabel(wert)
        else:
            self.w = QLabel(wert)
        self.w.setObjectName("kachel_wert")
        self.u = QLabel(unter)
        self.u.setObjectName("kachel_unter")
        for l in (self.t, self.w, self.u):
            l.setAlignment(Qt.AlignCenter)
            lay.addWidget(l)
        if tipp:
            self.setToolTip(tipp)

    def setzen(self, wert=None, unter=None, zustand=None, farbe=None):
        if wert is not None:
            self.w.setText(str(wert))
        if unter is not None:
            self.u.setText(str(unter))
        if zustand is not None and self.property("zustand") != zustand:
            self.setProperty("zustand", zustand)
            self.style().unpolish(self)
            self.style().polish(self)
        self.w.setStyleSheet("color: %s;" % farbe if farbe else "")

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.geklickt.emit()

    def wheelEvent(self, e):
        self.rad.emit(1 if e.angleDelta().y() > 0 else -1)


class StationTafel(QFrame):
    uebernehmen = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.setObjectName("tafel")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 10)
        lay.setSpacing(4)
        mp = F.thema() == "messplatz"
        if mp:
            # Im Messplatz stehen Fahne, Rufzeichen, Land und Angaben in einem orangen Display auf dunkelroter Platte;
            # die Knöpfe darunter.
            anzeige = QFrame()
            anzeige.setObjectName("kachel")
            anzeige.setStyleSheet("QLabel { color: #2a1004; background: transparent; }")
            ziel = QVBoxLayout(anzeige)
            ziel.setContentsMargins(10, 6, 10, 6)
            ziel.setSpacing(3)
            self._anzeige_platte = cwk_messplatz.Platte.mit(anzeige)
        else:
            ziel = lay
        kopf = QHBoxLayout()
        t = QLabel("GEGENSTATION")
        t.setObjectName("tafel_titel")
        kopf.addWidget(t)
        kopf.addStretch(1)
        self.cq = QLabel("")
        kopf.addWidget(self.cq)
        if mp:
            t.hide()
        ziel.addLayout(kopf)
        r = QHBoxLayout()
        self.fahne = QLabel()
        self.fahne.setFixedSize(QSize(54, 36))
        self.fahne.setScaledContents(True)
        r.addWidget(self.fahne)
        if mp:
            self.call = cwk_messplatz.PunktLabel("–")
            self.call.setFixedHeight(46)
            self.call.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        else:
            self.call = QLabel("–")
            f = QFont()
            f.setPointSize(22)
            f.setBold(True)
            self.call.setFont(f)
        r.addWidget(self.call, 1)
        # Tastung der Station (Hand/Paddle/Bug/Maschine) – aus den gemessenen Zeiten, siehe cwk_tastung
        self.tastung = QLabel("")
        self.tastung.setTextFormat(Qt.RichText)
        self.tastung.setVisible(False)
        r.addWidget(self.tastung, 0, Qt.AlignVCenter)
        ziel.addLayout(r)
        # Rufzeichen-Abgleich: liest der Decoder ein Rufzeichen, das sich nur wenig von einem bekannten unterscheidet
        # (RBN nahe der Frequenz, öfter gelesen, Logbuch), steht hier „Meinst du …?“ – ein Klick übernimmt es
        self.abgleich = QLabel("")
        self.abgleich.setObjectName("abgleich")
        self.abgleich.setTextFormat(Qt.RichText)
        self.abgleich.setWordWrap(True)
        self.abgleich.setTextInteractionFlags(Qt.LinksAccessibleByMouse)
        self.abgleich.setStyleSheet("QLabel#abgleich { background: %s; color: %s; border-radius: 3px; padding: 2px 6px; }"
                                    % (("#4a3b06", "#ffe58a") if F.dunkel() else ("#fde68a", "#78350f")))
        self.abgleich.setToolTip("Das gelesene Rufzeichen weicht nur in einem Zeichen (oder einem Punkt/Strich) von einem\n"
                                 "bekannten ab: vom Reverse Beacon Network nahe deiner Frequenz, öfter im Empfang gelesen\n"
                                 "oder im Logbuch. Klick auf das Rufzeichen: in das Feld CALL übernehmen.\n"
                                 "Von selbst wird nichts geändert – entscheiden musst du.\n\n"
                                 "„passt besser zum Signal“: Die Tastung dieses Rufzeichens stimmt mit dem empfangenen\n"
                                 "Signal besser überein als die des gelesenen. „Passt zum Signal“: Es wurde noch kein\n"
                                 "Rufzeichen gelesen, aber eine RBN-Station auf dieser Frequenz stimmt mit dem Signal überein.")
        self.abgleich.linkActivated.connect(lambda c: self.uebernehmen.emit(c))
        self.abgleich.setVisible(False)
        ziel.addWidget(self.abgleich)
        self.abgleich_pruefer = None           # Funktion(call) → [(Rufzeichen, Quelle, Angabe)] (höchstens zwei)
        if mp:
            self.land = cwk_messplatz.PunktLabel("")
            self.land.setFixedHeight(26)
            self.land.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        else:
            self.land = QLabel("")
            f2 = QFont()
            f2.setPointSize(12)
            f2.setBold(True)
            self.land.setFont(f2)
        ziel.addWidget(self.land)
        self.details = QLabel("")
        self.details.setTextFormat(Qt.RichText)
        self.details.setWordWrap(True)
        ziel.addWidget(self.details)
        # schon gearbeitet? Im Contest: DUPE (rot) – sonst, wann zuletzt (grün)
        self.schon = QLabel("")
        self.schon.setObjectName("schon")
        self.schon.setTextFormat(Qt.RichText)
        self.schon.setWordWrap(True)
        self.schon.setVisible(False)
        ziel.addWidget(self.schon)
        self.schon_pruefer = None              # Funktion(call) → (Art „dupe“/„vorher“/None, Text, Tooltip)
        self.qrz_zeile = QLabel("")
        self.qrz_zeile.setTextFormat(Qt.RichText)
        self.qrz_zeile.setWordWrap(True)
        self.qrz_zeile.setVisible(False)
        ziel.addWidget(self.qrz_zeile)
        if mp:
            lay.addWidget(self._anzeige_platte, 1)
        r2 = QHBoxLayout()
        self.knopf = QPushButton("Übernehmen")
        self.knopf.setToolTip("Rufzeichen in das Feld CALL übernehmen (für {CALL} in den Textbausteinen);\n"
                              "mit QRZ-Zugang auch Name und QTH in die leeren Felder NAME und QTH")
        self.knopf.clicked.connect(lambda: self.uebernehmen.emit(self._call))
        r2.addWidget(self.knopf)
        self.k_qrz = QPushButton("QRZ")
        self.k_qrz.setToolTip("Seite dieser Station bei QRZ.com im Browser öffnen")
        self.k_qrz.clicked.connect(lambda: cwk_qrz.seite_oeffnen(self._call))
        r2.addWidget(self.k_qrz)
        r2.addStretch(1)
        lay.addLayout(r2)
        self._call = ""
        self.daten = None
        self.cq_an = False

    TASTUNG_FARBE = cwk_tastung.FARBE
    TASTUNG_KURZ = cwk_tastung.KURZ

    def tastung_zeigen(self, urteil, woerter, vor=None):
        """Schild neben dem Rufzeichen: HANDTASTE / PADDLE / BUG / MASCHINE, solange zu wenig gemessen „misst …“.
        vor: erster Eindruck nach der halben Messung – als Schild mit Fragezeichen und nur umrandet."""
        if urteil is None and not woerter:
            self.tastung.setVisible(False)
            return
        if urteil is None and vor:
            art, name, grund = vor
            farbe = cwk_tastung.FARBE_HELL[art] if F.dunkel() else self.TASTUNG_FARBE[art]
            self.tastung.setText("<span style='color:%s; font-weight:bold; font-size:10pt'>%s?</span>"
                                 % (farbe, self.TASTUNG_KURZ[art]))
            self.tastung.setToolTip("Erster Eindruck: %s\n%s\n\nDas kann sich noch ändern – sicher ist es nach etwa "
                                    "6 Wörtern mit gutem Signal (bisher %d). Vor allem Maschine und Paddle lassen sich "
                                    "so früh schwer trennen." % (name, grund, woerter))
        elif urteil is None:
            self.tastung.setText("<span style='color:%s; font-size:9pt'>Tastung: misst …</span>" % F.f("text_mut"))
            self.tastung.setToolTip("Hand oder Maschine? Es braucht etwa 6 Wörter mit gutem Signal "
                                    "(bisher %d). Bei Schwund und Rauschen zählen die Wörter nicht." % woerter)
        else:
            art, name, grund = urteil
            self.tastung.setText("<span style='background:%s; color:#ffffff; font-weight:bold; font-size:10pt'>"
                                 "&nbsp;%s&nbsp;</span>" % (self.TASTUNG_FARBE[art], self.TASTUNG_KURZ[art]))
            self.tastung.setToolTip("%s\n%s\n\nMaschine: alles gleichmäßig. Paddle: Punkte und Striche vom Keyer, "
                                    "Abstände von Hand. Bug: Punkte mechanisch, Striche von Hand. Handtaste: auch "
                                    "Punkte und Striche schwanken." % (name, grund))
        self.tastung.setVisible(True)

    def qrz_zeigen(self, d):
        """Daten von QRZ.com (oder Fehler) in einer Zeile unter Land und Entfernung."""
        if not d:
            self.qrz_zeile.setVisible(False)
            return
        if "fehler" in d:
            self.qrz_zeile.setText("<span style='color:%s'>QRZ: %s</span>" % (F.f("text_mut"), html.escape(d["fehler"])))
            self.qrz_zeile.setVisible(True)
            return
        name = " ".join(x for x in (d.get("nickname") and "„%s“" % d["nickname"], d.get("fname"), d.get("name")) if x)
        ort = ", ".join(x for x in (d.get("addr2"), d.get("state")) if x)
        teile = []
        if name:
            teile.append("<b>%s</b>" % html.escape(name.title()))
        if ort:
            teile.append(html.escape(ort.title() if ort.isupper() else ort))
        if d.get("grid"):
            teile.append("Locator %s" % html.escape(d["grid"].upper()))
        text = " · ".join(teile) or "keine Angaben"
        self.qrz_zeile.setText("<span style='color:%s'>QRZ:</span> %s" % (F.f("text_mut"), text))
        tipp = []
        if d.get("abo", "").lower().startswith("non"):
            tipp.append("Ohne QRZ-Abo liefert QRZ.com nur einen Teil der Daten.")
        if d.get("hinweis"):
            tipp.append(d["hinweis"])
        self.qrz_zeile.setToolTip("\n".join(tipp))
        self.qrz_zeile.setVisible(True)

    def leer(self):
        """Keine Gegenstation mehr (Frequenz gewechselt): Tafel wie beim Start."""
        self._call = ""
        self.daten = None
        self.cq_an = False
        self.call.setText("–")
        self.land.setText("")
        self.details.setText("")
        self.cq.setText("")
        self.fahne.clear()
        self.tastung.setVisible(False)
        self.qrz_zeile.setVisible(False)
        self.schon.setVisible(False)
        self.abgleich.setVisible(False)

    def abgleich_neu(self, *_):
        """Zeile „Meinst du …?“ für die gezeigte Station neu bestimmen (neue RBN-Meldungen, neuer Empfang)."""
        liste = []
        if self.abgleich_pruefer is not None:
            try:
                liste = self.abgleich_pruefer(self._call) or []
            except Exception:
                liste = []
        if not liste:
            self.abgleich.setVisible(False)
            return
        teile = ["<a href='%s' style='color:%s; font-weight:bold'>%s</a> (%s)" % (html.escape(c), "#fff3b0" if F.dunkel() else "#7c2d12",
                                                                                      html.escape(c), html.escape(info))
                 for c, _q, info in liste]
        # ohne gelesenes Rufzeichen: eine RBN-Station auf dieser Frequenz, deren Rufzeichen zum Signal passt
        text = ("Meinst du %s?" if self._call else "Passt zum Signal: %s") % " oder ".join(teile)
        if text != self.abgleich.text():
            self.abgleich.setText(text)
        self.abgleich.setVisible(True)

    def schon_neu(self):
        """Zeile „schon gearbeitet“ (oder DUPE) für die gezeigte Station neu bestimmen."""
        art, text, tipp = (None, "", "")
        if self._call and self.schon_pruefer is not None:
            try:
                art, text, tipp = self.schon_pruefer(self._call)
            except Exception:
                art, text, tipp = (None, "", "")
        if art == "dupe":
            self.schon.setText("<span style='background:#c81e1e; color:#ffffff; font-weight:bold'>&nbsp;DUPE&nbsp;</span>"
                               " <b style='color:#c81e1e'>%s</b>" % html.escape(text))
        elif art == "vorher":
            self.schon.setText("<b style='color:#15803d'>✔ %s</b>" % html.escape(text))
        self.schon.setToolTip(tipp)
        self.schon.setVisible(bool(art))

    def zeigen(self, d, cq=False):
        if not d:
            return
        if d["call"] != self._call:
            self.qrz_zeile.setVisible(False)
            self.tastung.setVisible(False)
        self._call = d["call"]
        self.daten = d
        self.cq_an = bool(cq)
        self.call.setText(d["call"])
        self.land.setText(d["land"])
        pm = QPixmap()
        b = cwk_cty.flag_bytes(d["fahne"]) if d.get("fahne") else None
        if b and pm.loadFromData(b):
            self.fahne.setPixmap(pm)
        else:
            self.fahne.clear()
        zeilen = ["%s · CQ-Zone %s · ITU-Zone %s" % (d["kontinent"], d["cq"], d["itu"])]
        if d.get("km") is not None:
            zeilen.append("<b style='font-size:15pt'>%s km</b> &nbsp; Richtung <b style='font-size:15pt'>%d°</b>"
                          % (format(int(round(d["km"])), ",").replace(",", "."), round(d["az"])))
            zeilen.append("langer Weg %d° · %s" % (round(d["az_lang"]),
                                                   ("Locator %s (CALL3)" % d["locator"]) if d.get("genau")
                                                   else "Landesmitte"))
        self.details.setText("<br>".join(zeilen))
        self.cq.setText("ruft CQ" if cq else "")
        self.cq.setStyleSheet("color: %s; font-weight: bold;" % F.f("cq"))
        self.schon_neu()
        self.abgleich_neu()


class BandKnopf(QPushButton):
    """Bandknopf mit einem grünen Punkt unter der Zahl, wenn die eingestellte Lizenzklasse auf dem Band senden darf."""

    def __init__(self, text):
        super().__init__(text)
        self.erlaubt = False

    def erlaubt_setzen(self, an):
        if bool(an) != self.erlaubt:
            self.erlaubt = bool(an)
            self.update()

    def paintEvent(self, ev):
        super().paintEvent(ev)
        if not self.erlaubt:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(F.f("gruen_rand")))
        p.drawEllipse(QPointF(self.width() / 2.0, self.height() - 3.5), 2.0, 2.0)
        p.end()


class TonKnopf(QPushButton):
    """Knopf TON: Empfang am PC hören (an/aus), Mausrad stellt die Lautstärke (in 10er-Schritten)."""
    lautstaerke_neu = pyqtSignal(int)

    def __init__(self, prozent=50):
        super().__init__("TON")
        self.setCheckable(True)
        self.prozent = int(prozent)
        self.setToolTip("Empfang über Lautsprecher oder Kopfhörer am PC hören.\n"
                        "Mausrad: Lautstärke. Gerät unter Einstellungen → Empfang.")
        self.toggled.connect(lambda _: self._beschriften())
        self._beschriften()

    def _beschriften(self):
        self.setText("TON %d %%" % self.prozent if self.isChecked() else "TON")

    def wheelEvent(self, e):
        schritt = 10 if e.angleDelta().y() > 0 else -10
        self.prozent = max(0, min(100, self.prozent + schritt))
        self._beschriften()
        self.lautstaerke_neu.emit(self.prozent)
        e.accept()


class RefKnopf(QPushButton):
    """Knopf REF im Band-Spektrum: REF-Pegel des Scopes am Funkgerät. Mausrad ±0,5 dB, Klick: Menü mit AUTO und
    festen Werten. Er sitzt im Band-Spektrum selbst und geht mit ihm ins große Fenster (Knopf GROSS)."""
    rad = pyqtSignal(float)                     # ±0,5 dB

    def __init__(self, parent):
        super().__init__("REF", parent)
        self.setProperty("art", "chip")
        self.setFocusPolicy(Qt.NoFocus)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(104, 22)
        self.wert = None                        # dB am Funkgerät, None = noch nicht gelesen
        self.auto = False
        self.beschriften()

    def beschriften(self):
        import cwk_sprache
        if self.wert is None:
            zahl = "?"
        else:
            zahl = ("%+.1f" % self.wert) if cwk_sprache.englisch() else ("%+.1f" % self.wert).replace(".", ",")
        self.setText(("AUTO %s" if self.auto else "REF %s") % zahl)
        self.setToolTip(("REF-Pegel des Band-Spektrums am Funkgerät: %s dB – AUTO hält den Rauschboden auf einem\n"
                         "Fünftel der Höhe.\n" % zahl if self.auto else
                         "REF-Pegel des Band-Spektrums am Funkgerät: %s dB (−20 bis +20).\n" % zahl)
                        + "Mausrad: ±0,5 dB (schaltet AUTO aus). Klick: AUTO oder ein fester Wert.")

    def wheelEvent(self, e):
        self.rad.emit(0.5 if e.angleDelta().y() > 0 else -0.5)
        e.accept()


def frequenz_text(hz):
    """Frequenz, wie sie am Funkgerät steht: MHz.kHz.10 Hz – 28055000 Hz → „28.055.00“."""
    hz = int(round(hz / 10.0)) * 10
    return "%d.%03d.%02d" % (hz // 1000000, hz % 1000000 // 1000, hz % 1000 // 10)


class ChipReihe(QWidget):
    """Reihe kleiner Knöpfe (GEHÖRT), die nie Platz erzwingt: gezeigt wird, was in die vorhandene Breite passt –
    das Fenster wird durch gehörte Rufzeichen nicht breiter. Die Höhe steht fest (eine Textzeile und etwas Rand)."""

    def __init__(self, titel):
        super().__init__()
        self.reihe = QHBoxLayout(self)
        self.reihe.setContentsMargins(0, 0, 0, 0)
        self.reihe.setSpacing(4)
        self.reihe.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.reihe.addWidget(titel)
        self.hoehe = self.fontMetrics().height() + 4
        self.setFixedHeight(self.hoehe)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)

    def minimumSizeHint(self):
        return QSize(0, self.hoehe)

    def sizeHint(self):
        return QSize(0, self.hoehe)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.einpassen()

    def einpassen(self):
        """Titel und Knöpfe von links: zeigen, solange sie ganz hineinpassen."""
        frei = self.width()
        passt = True
        for i in range(self.reihe.count()):
            w = self.reihe.itemAt(i).widget()
            if w is None:
                continue
            b = w.sizeHint().width()
            passt = passt and b <= frei
            w.setVisible(passt)
            frei -= b + self.reihe.spacing()


def google_vorbereiten(text):
    """Funkabkürzungen durch deutsche Wörter ersetzen, bevor der Text an einen Übersetzer geht: der kennt „POTENZA“,
    aber nicht „TNX“ oder „HW“. Rufzeichen, Zahlen und alles Unbekannte bleiben stehen."""
    aus = []
    for w in text.split():
        kern = w.rstrip("?.,")
        ende = w[len(kern):]
        if kern == "=":
            aus.append("." + ende)
            continue
        if kern.startswith("<") and kern.endswith(">"):
            continue                                        # Betriebszeichen wie <AR>, <SK>
        b = None
        if kern and kern == kern.upper() and not kern.isdigit() and not cwk_text._ist_rufzeichen(kern):
            b = cwk_text.bedeutung(kern)
        if b:
            b = b.split("(")[0].split(",")[0].split(" / ")[0].strip()
        aus.append((b or kern) + ende)
    return " ".join(aus)


EMPF_KURZ = ["robust", "normal", "empfindl.", "sehr empf."]
BREITE_KURZ = ["s. breit", "breit", "autom.", "schmal", "s. schmal"]
GLATT_KURZ = ["aus", "leicht", "mittel", "stark"]


class FilterFenster(QDialog):
    """Kleines Fenster zum Einstellen des Tonfilters (Ton am PC): ein/aus, Breite, Glättung, Lautstärke, dazu
    Tonhöhe, Klarton, Lautstärke angleichen und Störaustaster.
    Es lässt sich verschieben, bleibt über dem Hauptfenster und kann offen bleiben – jede Änderung gilt sofort."""
    geaendert = pyqtSignal(bool, int, int)          # ein, Breite in Hz, Glättung in %
    lautstaerke_neu = pyqtSignal(int)
    zusatz_neu = pyqtSignal(object)                 # {"tonhoehe": Hz oder 0, "klarton": %, "angleichen": bool, "stoer": bool}

    def __init__(self, an, breite, glaettung, lautstaerke, parent=None, zusatz=None):
        super().__init__(parent)
        self.setWindowTitle("Tonfilter")
        # eigener Kopf statt der Titelleiste des Systems: Titel in den Farben des Programms, rotes Kreuz zum Schließen
        self.setWindowFlags(Qt.Tool | Qt.FramelessWindowHint)
        self.setModal(False)
        self._zieh = None
        self.setFixedWidth(420)
        aussen = QVBoxLayout(self)
        aussen.setContentsMargins(0, 0, 0, 0)
        aussen.setSpacing(0)
        rahmen = QFrame()
        rahmen.setObjectName("filter_rahmen")
        aussen.addWidget(rahmen)
        v = QVBoxLayout(rahmen)
        v.setContentsMargins(2, 2, 2, 2)
        v.setSpacing(0)
        self.kopf = QFrame()
        self.kopf.setObjectName("filter_kopf")
        self.kopf.setFixedHeight(30)
        self.kopf.setToolTip("Hier anfassen, um das Fenster zu verschieben.")
        kh = QHBoxLayout(self.kopf)
        kh.setContentsMargins(12, 0, 5, 0)
        titel = QLabel("TONFILTER")
        titel.setObjectName("filter_titel")
        self.k_zu = QPushButton("\u2715")
        self.k_zu.setObjectName("filter_zu")
        self.k_zu.setFixedSize(30, 22)
        self.k_zu.setFocusPolicy(Qt.NoFocus)
        self.k_zu.setCursor(Qt.PointingHandCursor)
        self.k_zu.setToolTip("Fenster schließen – der Filter bleibt, wie er eingestellt ist.")
        self.k_zu.clicked.connect(lambda: (self._zurueck(), self.close()))
        kh.addWidget(titel)
        kh.addStretch(1)
        kh.addWidget(self.k_zu)
        v.addWidget(self.kopf)
        g = QGridLayout()
        g.setContentsMargins(12, 10, 12, 10)
        g.setHorizontalSpacing(10)
        g.setVerticalSpacing(7)
        v.addLayout(g)
        self.k_an = QCheckBox("Filter ein")
        self.k_an.setChecked(bool(an))
        self.k_an.setToolTip("Nur die Station am Empfangsbalken hören – alles daneben wird ausgeblendet.")
        g.addWidget(self.k_an, 0, 0, 1, 3)

        def regler(zeile, name, von, bis, wert, schritt, tipp):
            l = QLabel(name)
            r = QSlider(Qt.Horizontal)
            r.setRange(von, bis)
            r.setSingleStep(1)
            r.setPageStep(schritt)
            r.setValue(wert)
            r.setMinimumWidth(190)
            r.setFocusPolicy(Qt.NoFocus)                    # Bedienung mit der Maus – die Tastatur bleibt beim Funken
            r.sliderReleased.connect(self._zurueck)
            r.setToolTip(tipp)
            l.setToolTip(tipp)
            z = QLabel("")
            z.setObjectName("filter_wert")
            z.setMinimumWidth(52)
            z.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            g.addWidget(l, zeile, 0)
            g.addWidget(r, zeile, 1)
            g.addWidget(z, zeile, 2)
            return r, z

        self.r_breite, self.z_breite = regler(
            1, "Breite", 5, 50, max(5, min(50, int(round(breite / 10.0)))), 5,
            "Wie schmal der Filter um die Station ist (50 bis 500 Hz).\n"
            "Schmal: Nachbarn und Rauschen weg. Breit: auch hören, wer etwas daneben ruft.")
        self.r_glatt, self.z_glatt = regler(
            2, "Glättung", 0, 20, max(0, min(20, int(round(glaettung / 5.0)))), 2,
            "Dämpft das Rauschen zwischen den Punkten, Strichen und Wörtern einer Station –\n"
            "die Zeichen selbst bleiben, wie sie sind. Kommt einige Sekunden nichts, kehrt das\n"
            "Rauschen langsam zurück. Folgt auf eine laute Station gleich eine leise, ist die\n"
            "leise in den ersten Sekunden mit gedämpft – dann die Glättung zurücknehmen.")
        self.r_laut, self.z_laut = regler(
            3, "Lautstärke", 0, 20, max(0, min(20, int(round(lautstaerke / 5.0)))), 2,
            "Lautstärke des Tons am PC (wie das Mausrad auf dem Knopf TON).")
        z = dict(zusatz or {})
        th = int(z.get("tonhoehe") or 0)
        self.r_hoehe, self.z_hoehe = regler(
            4, "Tonhöhe", 0, 14, 0 if not th else max(1, min(14, int(round((th - 300) / 50.0)))), 2,
            "Jede Station in deiner Wunsch-Tonhöhe hören (350 bis 1000 Hz) – gleich, wo sie im Durchlass liegt.\n"
            "Ganz links: so, wie sie empfangen wird. Gesendet wird davon unberührt.")
        self.r_klar, self.z_klar = regler(
            5, "Klarton", 0, 10, max(0, min(10, int(round(int(z.get("klarton") or 0) / 10.0)))), 2,
            "Im Takt der Zeichen, die der Filter hört, wird ein sauberer Ton neu erzeugt – zwischen den Zeichen\n"
            "ist Stille, das Rauschen ist weg. 100 %: nur der saubere Ton. Weniger: mit dem Originalton gemischt.\n"
            "Das Ohr hört dann, was der Filter für Zeichen hält – bei sehr schwachen Stationen lieber mischen.")
        self.k_angleich = QCheckBox("Lautstärke angleichen")
        self.k_angleich.setChecked(bool(z.get("angleichen")))
        self.k_angleich.setToolTip("Leise und laute Stationen klingen gleich laut: keine laute Station schreckt auf,\n"
                                   "eine leise wird hochgezogen (bis +40 dB). Rauschen allein wird nicht lauter gemacht.")
        self.k_stoer = QCheckBox("Störaustaster")
        self.k_stoer.setChecked(bool(z.get("stoer")))
        self.k_stoer.setToolTip("Knacken und Prasseln (Gewitter, Weidezaun, Schaltnetzteile) wird ausgetastet:\n"
                                "kurze Spitzen ab 16 dB über dem Pegel davor, höchstens 6 ms lang. Zeichen bleiben.")
        for k in (self.k_angleich, self.k_stoer):
            k.setFocusPolicy(Qt.NoFocus)
            k.clicked.connect(lambda _: self._zurueck())
            k.toggled.connect(lambda _: self._zusatz_melden())
        zh = QHBoxLayout()
        zh.setSpacing(16)
        zh.addWidget(self.k_angleich)
        zh.addWidget(self.k_stoer)
        zh.addStretch(1)
        g.addLayout(zh, 6, 0, 1, 3)
        self.r_empf, self.z_empf = regler(
            7, "Decoder", 0, 3, max(0, min(3, int(z.get("empfindlich", 1)))), 1,
            "Empfindlichkeit des Decoders – zum Eingreifen, wenn er eine Station schlecht liest:\n"
            "empfindlich: leise Stationen und Schwund (QSB) besser, die Schwelle darf näher ans Rauschen.\n"
            "Dafür eher falsche Zeichen, und leise Anrufer neben einer lauten Station gehen leichter verloren.\n"
            "robust: nur klare Zeichen. Wirkt sofort, auch bei ausgeschaltetem Tonfilter.")
        self.r_dbreite, self.z_dbreite = regler(
            8, "Dec.-Breite", 0, 4, max(0, min(4, int(z.get("dec_breite", 2)))), 1,
            "Wie schmal der Decoder um die Station herum hört (sein eigenes Filter, nicht der Ton am PC).\n"
            "schmal: weniger Rauschen und Nachbarn im Decoder – aber kurze Punkte und Pausen laufen ineinander,\n"
            "bei schnellen Stationen zurücknehmen. breit: schärfere Zeichen, dafür mehr Rauschen.\n"
            "automatisch: der Decoder wählt nach Tempo und Signal. Die Wirkung zeigt der Streifen „Decoder“\n"
            "unter dem Wasserfall.")
        self.r_dglatt, self.z_dglatt = regler(
            9, "Dec.-Glätte", 0, 3, max(0, min(3, int(z.get("dec_glatt", 0)))), 1,
            "Beruhigt den Pegel hinter dem Decoder-Filter: ausgefranste, zerhackte Zeichen werden glatt.\n"
            "Zu viel verschleift Punkte und Pausen. Die Wirkung zeigt der Streifen „Decoder“ unter dem Wasserfall.")
        self.lage = QLabel("")
        self.lage.setObjectName("filter_lage")
        self.lage.setWordWrap(True)
        self.lage.setMinimumHeight(max(44, self.lage.fontMetrics().lineSpacing() * 3 + 22))  # drei Zeilen Platz (mit Rand)
        self.lage.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        g.addWidget(self.lage, 10, 0, 1, 3)
        g.setColumnStretch(1, 1)
        self.k_an.setFocusPolicy(Qt.NoFocus)
        self.k_an.clicked.connect(lambda _: self._zurueck())
        self.k_an.toggled.connect(lambda _: self._melden())
        self.r_breite.valueChanged.connect(lambda _: self._melden())
        self.r_glatt.valueChanged.connect(lambda _: self._melden())
        self.r_laut.valueChanged.connect(self._laut)
        self.r_hoehe.valueChanged.connect(lambda _: self._zusatz_melden())
        self.r_klar.valueChanged.connect(lambda _: self._zusatz_melden())
        self.r_empf.valueChanged.connect(lambda _: self._zusatz_melden())
        self.r_dbreite.valueChanged.connect(lambda _: self._zusatz_melden())
        self.r_dglatt.valueChanged.connect(lambda _: self._zusatz_melden())
        self._beschriften()
        self.lage_setzen(None, True)

    def werte(self):
        return self.k_an.isChecked(), self.r_breite.value() * 10, self.r_glatt.value() * 5

    def zusatz(self):
        h = self.r_hoehe.value()
        return {"tonhoehe": 300 + 50 * h if h else 0, "klarton": self.r_klar.value() * 10,
                "angleichen": self.k_angleich.isChecked(), "stoer": self.k_stoer.isChecked(),
                "empfindlich": self.r_empf.value(), "dec_breite": self.r_dbreite.value(),
                "dec_glatt": self.r_dglatt.value()}

    def _zusatz_melden(self):
        self._beschriften()
        self.zusatz_neu.emit(self.zusatz())

    def _zurueck(self):
        """Die Tastatur wieder ans Hauptfenster geben: F-Tasten, Enter und Esc sollen weiter das Funken bedienen,
        auch wenn dieses Fenster offen bleibt."""
        h = self.parent()
        if h is not None and self.isActiveWindow():
            h.activateWindow()

    def leaveEvent(self, e):
        self._zurueck()
        super().leaveEvent(e)

    # ---- verschieben: am Kopf oder an einer freien Stelle anfassen ------------------------------------------------
    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._zieh = e.globalPos() - self.frameGeometry().topLeft()
            e.accept()
        else:
            super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._zieh is not None and e.buttons() & Qt.LeftButton:
            self.move(e.globalPos() - self._zieh)
            e.accept()
        else:
            super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self._zieh is not None:
            self._zieh = None
            self._zurueck()
            e.accept()
        else:
            super().mouseReleaseEvent(e)

    def _lage_farbe(self, zustand):
        """Farbiger Streifen links an der untersten Zeile: grün = Filter liegt auf der Station, orange = offen,
        grau = aus."""
        if self.lage.property("zustand") != zustand:
            self.lage.setProperty("zustand", zustand)
            self.lage.style().unpolish(self.lage)
            self.lage.style().polish(self.lage)

    def keyPressEvent(self, e):
        """Tasten, die hier ankommen, gehören dem Hauptfenster: F-Tasten (Bausteine), Esc (Senden abbrechen),
        Bild auf/ab (Tempo) – alles andere geht an das Feld, in dem dort gerade geschrieben wird."""
        h = self.parent()
        if h is None:
            return super().keyPressEvent(e)
        k = e.key()
        h.activateWindow()
        if Qt.Key_F1 <= k <= Qt.Key_F12:
            h.baustein(k - Qt.Key_F1, False)
        elif k == Qt.Key_Escape:
            h._esc()
        elif k == Qt.Key_PageUp:
            h._keyer_rad(1)
        elif k == Qt.Key_PageDown:
            h._keyer_rad(-1)
        else:
            ziel = h.focusWidget()
            if ziel is not None:
                QApplication.sendEvent(ziel, QKeyEvent(e.type(), k, e.modifiers(), e.text()))
        e.accept()

    def _beschriften(self):
        an, breite, glatt = self.werte()
        self.z_breite.setText("%d Hz" % breite)
        self.z_glatt.setText("%d %%" % glatt if glatt else "aus")
        self.z_laut.setText("%d %%" % (self.r_laut.value() * 5))
        zs = self.zusatz()
        self.z_hoehe.setText("%d Hz" % zs["tonhoehe"] if zs["tonhoehe"] else "aus")
        self.z_klar.setText("%d %%" % zs["klarton"] if zs["klarton"] else "aus")
        self.z_empf.setText(cwk_sprache.t(EMPF_KURZ[zs["empfindlich"]]))
        self.z_dbreite.setText(cwk_sprache.t(BREITE_KURZ[zs["dec_breite"]]))
        self.z_dglatt.setText(cwk_sprache.t(GLATT_KURZ[zs["dec_glatt"]]))
        for w in (self.r_breite, self.r_glatt, self.r_hoehe, self.r_klar, self.k_angleich, self.k_stoer):
            w.setEnabled(an)

    def _melden(self):
        self._beschriften()
        self.geaendert.emit(*self.werte())

    def _laut(self, _wert):
        self._beschriften()
        self.lautstaerke_neu.emit(self.r_laut.value() * 5)

    def lautstaerke_setzen(self, prozent):
        """Lautstärke wurde woanders verstellt (Mausrad auf TON): Regler nachziehen, ohne es zurückzumelden."""
        self.r_laut.blockSignals(True)
        self.r_laut.setValue(max(0, min(20, int(round(prozent / 5.0)))))
        self.r_laut.blockSignals(False)
        self._beschriften()

    def hinweis(self, text, sekunden=8.0):
        """Einen Hinweis in die unterste Zeile, der einige Sekunden stehen bleibt."""
        self._hinweis_bis = time.time() + sekunden
        self.lage.setText(text)
        self._lage_farbe("hinweis")

    def lage_setzen(self, mitte, ton_an):
        """Unterste Zeile: wo der Filter gerade liegt. mitte: Hz, 0 = offen, None = unbekannt/aus."""
        if time.time() < getattr(self, "_hinweis_bis", 0.0):
            return
        if not ton_an:
            t, z = "Der Knopf TON ist aus – der Filter wirkt nur auf den Ton am PC.", "aus"
        elif not self.k_an.isChecked():
            t, z = "Filter aus: du hörst alles, was das Funkgerät durchlässt.", "aus"
        elif mitte:
            t, z = "Filter liegt auf %d Hz – auf der Station am Empfangsbalken." % round(mitte), "gut"
        elif mitte == 0:
            t, z = "Filter offen: beim Senden, beim Abstimmen und bis der Decoder eine Station hat.", "offen"
        else:
            t, z = "Der Filter folgt der Station am Empfangsbalken.", "gut"
        if t != self.lage.text():
            self.lage.setText(t)
        self._lage_farbe(z)


class StationsFeld(QFrame):
    """Eine Zeile der Stationsliste (Mehrfach-Decoder): Punkt für den Stand (gelb gewählt, rot gearbeitet, grün noch
    zu arbeiten), Fahne, Nummer, Rufzeichen, Frequenz, Tempo, der Text und ×.
    Klick auf das Rufzeichen: Zielstation. Klick auf den Text: Empfang dorthin (Gespräch zeigen, abstimmen)."""
    ziel = pyqtSignal(str, int)
    hin = pyqtSignal(int)
    weg = pyqtSignal(str)
    STAND_FARBE = {"gewaehlt": "#facc15", "gearbeitet": "#d9434b", "offen": "#22a559"}
    STAND_TEXT = {"gewaehlt": "ausgewählt", "gearbeitet": "schon gearbeitet", "offen": "noch zu arbeiten"}

    def __init__(self):
        super().__init__()
        self.setObjectName("stationszeile")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        k = QHBoxLayout(self)
        k.setContentsMargins(8, 3, 4, 3)
        k.setSpacing(7)
        self.punkt = QLabel("")
        self.punkt.setFixedSize(9, 9)
        k.addWidget(self.punkt, 0, Qt.AlignVCenter)
        self.fahne = QLabel("")
        self.fahne.setFixedSize(24, 16)
        self.fahne.setScaledContents(True)
        k.addWidget(self.fahne, 0, Qt.AlignVCenter)
        self.kopf = QLabel("")
        self.kopf.setTextFormat(Qt.RichText)
        self.kopf.setCursor(Qt.PointingHandCursor)
        self.kopf.setToolTip("Klick: diese Station wird Zielstation (Rufzeichen ins Feld CALL)")
        self.kopf.linkActivated.connect(lambda _: self.ziel.emit(self.call, int(round(self.f))) if self.call else None)
        k.addWidget(self.kopf, 0)
        self.text = Kurztext("")
        self.text.setTextFormat(Qt.RichText)
        self.text.setCursor(Qt.PointingHandCursor)
        self.text.setToolTip("Klick: Empfang auf diese Station (Gespräch zeigen, mit CAT abstimmen)")
        k.addWidget(self.text, 1)
        self.x = QPushButton("×")
        self.x.setFixedSize(22, 20)
        self.x.setProperty("art", "chip")
        self.x.setToolTip("Diese Zeile ausblenden")
        self.x.clicked.connect(lambda: self.weg.emit(self.kid))
        k.addWidget(self.x)
        self.kid, self.call, self.f, self.stand = "", "", 0.0, "offen"
        self._fahne_code = None

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and self.f:
            self.hin.emit(int(round(self.f)))

    def setzen(self, st, rolle, stand="offen"):
        self.kid, self.call, self.f = st["id"], st.get("call") or "", st["f"]
        self.stand = stand if stand in self.STAND_FARBE else "offen"
        self.punkt.setStyleSheet("background: %s; border-radius: 4px;" % self.STAND_FARBE[self.stand])
        self.punkt.setToolTip(self.STAND_TEXT[self.stand])
        self.setProperty("gewaehlt", self.stand == "gewaehlt")
        self.style().unpolish(self)
        self.style().polish(self)
        code = ""
        if self.call:
            try:
                info = cwk_cty.info(self.call, "")
                code = (info or {}).get("fahne") or ""
            except Exception:
                code = ""
        if code != self._fahne_code:
            self._fahne_code = code
            pm = QPixmap()
            b = cwk_cty.flag_bytes(code) if code else None
            if b and pm.loadFromData(b):
                self.fahne.setPixmap(pm)
            else:
                self.fahne.clear()
        farbe = F.rolle(rolle, st.get("nr"))
        ruf_farbe = F.f("rufzeichen") if self.stand == "gewaehlt" else F.f("text")
        nr = "<span style='background:%s; color:%s; font-weight:bold'>&nbsp;%s&nbsp;</span>" % (
            farbe, F.f("dekoder_grund"), st.get("nr") or "")
        call = ("<a href='ziel' style='color:%s; font-weight:bold; text-decoration:none'>%s</a>" % (ruf_farbe, html.escape(self.call))
                if self.call else "<span style='color:%s'>?</span>" % F.f("text_mut"))
        self.kopf.setText("%s %s <span style='color:%s'>%d Hz%s</span>" % (
            nr, call, F.f("text_mut"), round(self.f), (" · %d WPM" % round(st["wpm"])) if st.get("wpm") else ""))
        t = html.escape(st.get("text_lang") or st.get("text") or "")
        o = html.escape(st.get("offen") or "")
        schrift = F.schriften()[1][0]
        self.text.setText("<span style='font-family:%s; color:%s'>%s%s</span>" % (
            schrift, farbe, t[-110:], (" <i>%s</i>" % o) if o else ""))


class FilterKurve(QWidget):
    """Zeigt, was der Decoder bekommt: der Durchlass seines Filters als Trapez um die Tonhöhe, darunter das
    Spektrum des Tons als helle Fläche. Oben links „Lock“, unten die Breite und die Tonhöhe."""
    SPANNE = 160.0                          # gezeigt werden ± so viele Hz um die Tonhöhe

    def __init__(self):
        super().__init__()
        self.setFixedHeight(64)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.db, self.hz_bin = None, 1.0
        self.pitch, self.halb, self.lock, self.afc = 700.0, None, False, True
        self.setToolTip("Durchlass des Decoder-Filters um die Tonhöhe (Trapez) und das Signal darin (helle Fläche).\n"
                        "Die Regler Breite und Glätte darunter verändern, was der Decoder bekommt.")

    def setzen(self, db, hz_bin, pitch, halb, lock, afc):
        self.db, self.hz_bin = db, float(hz_bin or 1.0)
        self.pitch, self.halb, self.lock, self.afc = float(pitch or 700.0), halb, bool(lock), bool(afc)
        self.update()

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#171b21"))
        p.drawRoundedRect(QRectF(0, 0, w, h), 7, 7)
        oben, unten, m = 20.0, h - 15.0, w / 2.0
        je_hz = (w / 2.0 - 6) / self.SPANNE
        halb = float(self.halb) if self.halb else 60.0
        flanke = max(8.0, halb * 0.5)
        p.setPen(QPen(QColor("#667080"), 1))
        p.drawLine(QPointF(0, unten), QPointF(w, unten))
        for k in range(-6, 7):                               # Strichskala: alle 25 Hz
            x = m + k * 25.0 * je_hz
            p.setPen(QPen(QColor(F.f("akzent") if k == 0 else "#667080"), 1.2))
            p.drawLine(QPointF(x, unten), QPointF(x, unten + (5 if k == 0 else 3)))
        if self.db is not None and len(self.db) > 4:         # Spektrum um die Tonhöhe als helle Fläche
            try:
                import numpy as np
                f = self.pitch + np.linspace(-self.SPANNE, self.SPANNE, 121)
                werte = np.interp(f / self.hz_bin, np.arange(len(self.db)), self.db)
                grund = float(np.percentile(werte, 20))
                hoch = np.clip((werte - grund) / 36.0, 0.0, 1.0) * (unten - oben - 2) + 2
                pfad = QPainterPath()
                pfad.moveTo(m - self.SPANNE * je_hz, unten)
                for fx, hy in zip(f, hoch):
                    pfad.lineTo(m + (fx - self.pitch) * je_hz, unten - hy)
                pfad.lineTo(m + self.SPANNE * je_hz, unten)
                pfad.closeSubpath()
                p.setPen(QPen(QColor(255, 255, 255, 230), 1))
                p.setBrush(QColor(255, 255, 255, 120))
                p.drawPath(pfad)
            except Exception:
                pass
        a = QColor(F.f("akzent"))
        trapez = QPolygonF([QPointF(m - (halb + flanke) * je_hz, unten), QPointF(m - halb * je_hz, oben),
                            QPointF(m + halb * je_hz, oben), QPointF(m + (halb + flanke) * je_hz, unten)])
        p.setPen(QPen(a, 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(QColor(a.red(), a.green(), a.blue(), 50))
        p.drawPolygon(trapez)
        f = QFont(self.font())
        f.setPixelSize(10)
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor("#c4cad3"))
        p.drawText(QRectF(8, h - 14, w / 2.0, 13), Qt.AlignLeft | Qt.AlignVCenter,
                   cwk_sprache.t("BREITE") + (" ±%d Hz" % round(halb) if self.halb else " –"))
        p.drawText(QRectF(w / 2.0, h - 14, w / 2.0 - 8, 13), Qt.AlignRight | Qt.AlignVCenter,
                   cwk_sprache.t("TON") + " %d Hz" % round(self.pitch))
        p.drawText(QRectF(w / 2.0, 3, w / 2.0 - 8, 14), Qt.AlignRight | Qt.AlignVCenter, "AFC" if self.afc else cwk_sprache.t("AFC aus"))
        farbe = QColor("#5be39a" if self.lock else "#8d97a5")
        p.setPen(Qt.NoPen)
        p.setBrush(farbe)
        p.drawEllipse(QPointF(12, 10), 3.5, 3.5)
        p.setPen(farbe)
        p.drawText(QRectF(20, 3, 100, 14), Qt.AlignLeft | Qt.AlignVCenter, "Lock" if self.lock else cwk_sprache.t("Suche"))


class Sammelreihe:
    """Nimmt Bauteile an wie eine Reihe, legt sie aber nicht selbst aus (die Anordnung macht der Aufrufer)."""

    def __init__(self):
        self.w = []

    def addWidget(self, x, *_a):
        self.w.append(x)

    def addSpacing(self, _n):
        pass

    def addStretch(self, _n=0):
        pass


class Umbruchreihe(QLayout):
    """Reihe von Knöpfen, die in die nächste Zeile umbricht, wenn die Breite nicht reicht. Abstände und Dehnung
    (addSpacing, addStretch) gibt es hier nicht – die Aufrufe werden angenommen und haben keine Wirkung."""

    def __init__(self, abstand=6):
        super().__init__()
        self._teile = []
        self._abstand = abstand
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, it):
        self._teile.append(it)

    def addSpacing(self, _n):
        pass

    def addStretch(self, _n=0):
        pass

    def count(self):
        return len(self._teile)

    def itemAt(self, i):
        return self._teile[i] if 0 <= i < len(self._teile) else None

    def takeAt(self, i):
        return self._teile.pop(i) if 0 <= i < len(self._teile) else None

    def expandingDirections(self):
        return Qt.Orientations(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, breite):
        return self._legen(QRect(0, 0, breite, 0), False)

    def setGeometry(self, r):
        super().setGeometry(r)
        self._legen(r, True)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        b = h = 0
        for it in self._teile:
            if it.widget() is not None and it.widget().isHidden():
                continue
            g = it.sizeHint()
            b, h = max(b, g.width()), max(h, g.height())
        return QSize(b, h)

    def _legen(self, r, setzen):
        """Teile der Reihe nach setzen; was nicht mehr in die Zeile passt, beginnt eine neue. In jeder Zeile stehen
        die Teile senkrecht mittig. Rückgabe: die Höhe."""
        zeilen, zeile, x = [], [], r.x()
        for it in self._teile:
            if it.widget() is not None and it.widget().isHidden():
                continue
            g = it.sizeHint()
            if zeile and x + g.width() > r.right() + 1:
                zeilen.append(zeile)
                zeile, x = [], r.x()
            zeile.append((it, x, g))
            x += g.width() + self._abstand
        if zeile:
            zeilen.append(zeile)
        y = r.y()
        for zeile in zeilen:
            hoch = max(g.height() for _it, _x, g in zeile)
            if setzen:
                for it, x, g in zeile:
                    it.setGeometry(QRect(QPoint(x, y + (hoch - g.height()) // 2), g))
            y += hoch + self._abstand
        return max(0, y - self._abstand - r.y())


class Kurztext(QLabel):
    """Einzeilige Beschriftung, die sich beliebig schmal machen lässt – gezeigt wird das Ende des Textes
    (bei laufendem Empfang das Neueste)."""

    def __init__(self, text=""):
        super().__init__(text)
        self.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)

    def minimumSizeHint(self):
        return QSize(20, super().minimumSizeHint().height())


class StationsLeiste(QFrame):
    """Stationsliste: die Stationen des Mehrfach-Decoders untereinander (ohne die auf dem Empfangsbalken), jede
    mit Fahne und einem Punkt für ihren Stand."""
    ziel = pyqtSignal(str, int)
    hin = pyqtSignal(int)
    ZEILEN = 8

    def __init__(self):
        super().__init__()
        self.setObjectName("tafel")
        self.setMinimumWidth(280)
        v = QVBoxLayout(self)
        v.setContentsMargins(4, 8, 4, 6)
        v.setSpacing(2)
        kopf = QHBoxLayout()
        kopf.setContentsMargins(6, 0, 6, 2)
        self.titel = QLabel("STATIONEN")
        self.titel.setObjectName("tafel_titel")
        kopf.addWidget(self.titel)
        kopf.addStretch(1)
        legende = QLabel("".join("<span style='color:%s'>■</span> %s &nbsp;" % (StationsFeld.STAND_FARBE[k], t) for k, t in
                                 (("gewaehlt", "gewählt"), ("gearbeitet", "gearbeitet"), ("offen", "offen"))))
        legende.setTextFormat(Qt.RichText)
        legende.setStyleSheet("color: %s; font-size: 8pt;" % F.f("text_mut"))
        kopf.addWidget(legende)
        v.addLayout(kopf)
        self.felder = []
        for _ in range(self.ZEILEN):
            fe = StationsFeld()
            fe.ziel.connect(self.ziel.emit)
            fe.hin.connect(self.hin.emit)
            fe.weg.connect(self._weg)
            fe.hide()
            v.addWidget(fe)
            self.felder.append(fe)
        self.leer = QLabel("Mehrfach-Decoder: noch keine weitere Station im Durchlass.")
        self.leer.setWordWrap(True)
        self.leer.setContentsMargins(6, 4, 6, 0)
        self.leer.setStyleSheet("color: %s;" % F.f("text_mut"))
        v.addWidget(self.leer)
        v.addStretch(1)
        self.versteckt = set()
        self.stand_pruefer = None              # Funktion(Rufzeichen) → "gewaehlt", "gearbeitet" oder "offen"

    def _weg(self, kid):
        self.versteckt.add(kid)
        for fe in self.felder:
            if fe.kid == kid:
                fe.hide()

    def setzen(self, liste):
        """liste: [(station, rolle)] – schon sortiert."""
        liste = [(st, r) for st, r in liste if st["id"] not in self.versteckt][:self.ZEILEN]
        for i, fe in enumerate(self.felder):
            if i < len(liste):
                st, rolle = liste[i]
                stand = "offen"
                if rolle == "ziel":
                    stand = "gewaehlt"
                elif self.stand_pruefer and st.get("call"):
                    try:
                        stand = self.stand_pruefer(st["call"]) or "offen"
                    except Exception:
                        stand = "offen"
                fe.setzen(st, rolle, stand)
                fe.show()
            else:
                fe.hide()
        self.leer.setVisible(not liste)
        n = len(liste)
        self.titel.setText("STATIONEN" if not n else "%d STATION%s" % (n, "" if n == 1 else "EN"))


class Eingabefeld(QLineEdit):
    """Eingabefeld, das weiß, ob sein Text gerade vom Programm gesetzt wird (setText, clear) oder getippt ist –
    nur Getipptes geht beim Schreiben hinaus."""
    vom_programm = False

    def setText(self, text):
        self.vom_programm = True
        try:
            super().setText(text)
        finally:
            self.vom_programm = False

    def clear(self):
        self.vom_programm = True
        try:
            super().clear()
        finally:
            self.vom_programm = False


# ---------------------------------------------------------------------------
# Hauptfenster
# ---------------------------------------------------------------------------
class Hauptfenster(QMainWindow):
    senden_wunsch = pyqtSignal(str)          # Text (Platzhalter schon ersetzt)
    tipp_wunsch = pyqtSignal(str)            # beim Tippen mitsenden: das neu Getippte
    tipp_zurueck = pyqtSignal(int)           # … so viele zuletzt getippte Zeichen wieder gelöscht
    tipp_ende = pyqtSignal()                 # … getippter Durchgang abgeschlossen (Enter, Esc oder Feld geleert)
    contest_log_wunsch = pyqtSignal(str)     # Contest-Reihe: QSO loggen, empfangener Austausch (Staat oder Nummer)
    ueben_wunsch = pyqtSignal(bool)          # Knopf ÜBEN: Contest-Simulator ein/aus
    ueben_einstellung = pyqtSignal(str, bool, bool)      # Übung: Stufe, Gebefehler, Störgeräusche geändert
    ueben_funk = pyqtSignal(bool, int)       # Übung: Ton vom Funkgerät im Hintergrund an/aus, Lautstärke in %
    gehoert_neu = pyqtSignal(list)           # die Liste GEHÖRT hat sich geändert (neuestes Rufzeichen zuerst)
    betrieb_neu = pyqtSignal(str)            # Betrieb gewechselt: „qso“ oder „contest“
    contest_reset_wunsch = pyqtSignal()      # Contest: QSO abgebrochen (Knopf RESET)
    autoqso_wunsch = pyqtSignal()            # SEMI-QSO gedrückt (bzw. Enter bei leerem Eingabefeld)
    autoqso_art_wunsch = pyqtSignal(str, str)  # Betrieb (qso/contest), Sprache (de/en)
    stop_wunsch = pyqtSignal()
    reacquire_wunsch = pyqtSignal()
    pitch_wunsch = pyqtSignal(int)
    band_wunsch = pyqtSignal(str)           # Bandknopf gedrückt (Knopf-Name, z. B. "10")
    auto_wunsch = pyqtSignal(bool)
    afc_wunsch = pyqtSignal(bool)
    keyer_wunsch = pyqtSignal(int)
    einstellungen_wunsch = pyqtSignal()
    log_wunsch = pyqtSignal(dict)
    mitschnitt_wunsch = pyqtSignal()
    mehrfach_wunsch = pyqtSignal(bool)
    vfo_wunsch = pyqtSignal(int)                # Drehregler oder Mausrad auf der Frequenzanzeige: um so viele Hz verstellen
    such_wunsch = pyqtSignal()                  # Knopf SUCHLAUF: starten bzw. stoppen
    panorama_schieben = pyqtSignal(int, int)    # Mausrad im Band-Spektrum oder Wasserfall: Rasten, Schritt in Hz ohne gewählte Stelle
    panorama_wunsch = pyqtSignal(bool)          # Band-Spektrum ein/aus (Knopf in der Ecke des Wasserfalls, Alt+P)
    panorama_frequenz = pyqtSignal(int)         # Klick im Band-Spektrum: das Funkgerät soll auf diese Frequenz (Hz)
    ref_wunsch = pyqtSignal(object)             # REF-Pegel: Zahl (dB), "auto" oder "lesen"
    such_weiter_wunsch = pyqtSignal()           # Suchlauf: von dieser Station aus weitersuchen (Knopf WEITER, Alt+W)
    such_liste_wunsch = pyqtSignal()            # Fenster mit der Liste der gefundenen Stationen zeigen
    ton_wunsch = pyqtSignal(bool, int)          # Empfang am PC hören: an/aus, Lautstärke in %
    filter_wunsch = pyqtSignal(bool, int, int)  # Tonfilter am PC: an/aus, Breite in Hz, Glättung in %
    zusatz_wunsch = pyqtSignal(object)          # Tonfilter: Tonhöhe, Klarton, Angleichen, Störaustaster
    schliessen_wunsch = pyqtSignal()

    def __init__(self, einst):
        super().__init__()
        if F.thema() == "nachtblau":         # Nachtblau: Contest- und rosa Tasten in Nachtfarben
            self.CONTEST_FARBE, self.EIGEN_FARBE = self.CONTEST_FARBE_DUNKEL, self.EIGEN_FARBE_DUNKEL
        else:                                # Anthrazit und Hell: „ich rufe CQ“ blau wie die Bedienung, der Rest ruhig grau
            grau = (F.f("text_mut"), F.f("knopf_oben"), F.f("knopf_hover"))
            self.CONTEST_FARBE = {"cq": (F.f("haupt_hover") if F.dunkel() else F.f("akzent"), F.f("an_grund"), F.f("auswahl")),
                                  "ruf": (F.f("text_mut"), F.f("flaeche2"), F.f("knopf_hover"))}
            self.EIGEN_FARBE = grau
        self.e = einst
        self.setWindowTitle("CW-Konsole %s – %s" % (VERSION, einst["MeinRufzeichen"]))
        self.resize(1400, 860)
        self.segmente = []                    # (art, text): rx, tx, info
        self.seg_meta = []                    # je Segment: {"quelle": haupt/Kanal/tx, "f": Hz}
        self.offen = ""                       # Wort, das der Haupt-Decoder gerade liest
        self.nummern = {}                     # Kanal → Nummer (Wasserfall und Stationsfelder)
        self.sp_calls, self.sp_alias = {}, {}  # Stationen im Haupt-Decoder (cwk_sprecher): Rufzeichen, Zusammenlegungen
        self.sp_farbe = {}                    # Station im Haupt-Decoder → Farbnummer
        self.sp_f = {}                        # Station im Haupt-Decoder → Tonhöhe (Hz)
        self.sp_tastung = {}                  # Station → ((Art, Name, Begründung) oder None, Zahl der Wörter)
        self.sp_tastung_je = {}               # Station → {Betrieb (CQ-Ruf, Contest, QSO): dasselbe, getrennt gemessen}
        self.sp_reaktion = {}                 # Station → [(lfd. Nr, ms, Betrieb)]: gemessene Reaktionszeiten
        self._reak_gesehen = set()            # laufende Nummern, die schon in der Statistik stehen
        self.sp_tastung_vor = {}              # Station → erster Eindruck (Art, Name, Begründung) oder None
        self.tastung_vor_merk = {}
        self.tastung_merk = {}                # Rufzeichen → letztes Urteil (bleibt die Sitzung über)
        self.statistik = cwk_statistik.Statistik()  # wer mit Maschine, Paddle, Bug oder Hand gibt – über alle Tage
        self.stat_fenster = None
        self.baken = cwk_baken.Baken()        # gehörte Baken – wohin das Band offen ist
        self.baken_fenster = None
        self.rig_hz = None                    # Frequenz des Funkgeräts (CAT)
        self._snr_jetzt = None
        self._stat_neu, self._stat_zeit = False, 0.0
        self._lauf_zeit = time.time()
        self.haupt_sp = None                  # die Station, die der Haupt-Decoder vor allem liest
        self._bezug_calls = set()             # mehrmals empfangene Rufzeichen (für BERICHTIGEN)
        self.mz = None                        # letzter Zustand des Mehrfach-Decoders
        self.gehoert = []                     # zuletzt gehörte Rufzeichen
        self.bausteine = cwk_bausteine.laden()
        self._texte_umstellen(einst)
        self.keyer_wpm = int(einst["KeyerWpm"])
        if F.thema() == "messplatz":
            zentral = cwk_messplatz.Gehaeuse(F.f("grund"))
        elif F.thema() == "retro":
            zentral = cwk_retro.Gehaeuse()
        else:
            zentral = QWidget()
        self.setCentralWidget(zentral)
        if F.thema() == "retro":
            self._aufbau_retro(zentral, einst)
            return
        v = QVBoxLayout(zentral)
        if F.thema() == "messplatz":
            a = cwk_messplatz.gehaeuse_abstand()
            v.setContentsMargins(a, a, a, a - 2)
        else:
            v.setContentsMargins(8, 8, 8, 6)
        v.setSpacing(6)
        self.tx_liste = []                    # gesendete Texte: dict(utc, text, status, n, m, wartend)
        self.gebefehler = {}                  # Übung: verfälschte Aussendung → was gemeint war
        v.addWidget(self._kopf())
        # Reiter: die Seite „Funken“ ist alles, was es bisher gab; weitere Seiten (Logbuch, Karte) kommen dazu.
        # Die Reiterleiste sitzt in der Kopfzeile – das Fenster wird durch sie nicht höher.
        self.seiten = QStackedWidget()
        funken = QWidget()
        seite = QVBoxLayout(funken)
        seite.setContentsMargins(0, 0, 0, 0)
        seite.setSpacing(6)
        self.seiten.addWidget(funken)
        v.addWidget(self.seiten, 1)
        v = seite
        # oben Frequenz, Kacheln und S-Meter, darunter die Bandknöpfe, dann der Wasserfall über die ganze Breite;
        # unten links Empfang, rechts Gesendetes
        kacheln = self._kacheln()
        oben = self._oben()
        if F.thema() == "messplatz":
            self.senkrecht = QSplitter(Qt.Vertical)            # im Messplatz ohne Funktion (die Höhen liegen im Raster)
            self.leiste = StationsLeiste()
            self.leiste.ziel.connect(self._ziel_gewaehlt)
            self.leiste.hin.connect(self.pitch_wunsch.emit)
            self.leiste.stand_pruefer = self._stations_stand
            self.leiste.setVisible(bool(einst.get("Mehrfach", True)))
            self._funken_messplatz(v, kacheln, oben)
            self.oben_hoehe = 240
            self.statusBar().showMessage("Bereit.")
            self._tasten()
            self.uhr = QTimer(self)
            self.uhr.timeout.connect(self._uhr)
            self.uhr.start(500)
            self._uhr()
            return
        v.addWidget(self._zeile_oben(kacheln))
        senkrecht = QSplitter(Qt.Vertical)
        senkrecht.setChildrenCollapsible(False)
        senkrecht.addWidget(oben)
        self.leiste = StationsLeiste()
        self.leiste.ziel.connect(self._ziel_gewaehlt)
        self.leiste.hin.connect(self.pitch_wunsch.emit)
        self.leiste.stand_pruefer = self._stations_stand
        self.leiste.setVisible(bool(einst.get("Mehrfach", True)))
        # unten drei Spalten: links Empfang und Senden, in der Mitte die Stationsliste, rechts Gegenstation,
        # Decoder/Funkgerät und das Gesendete
        mitte = QSplitter(Qt.Horizontal)
        mitte.setChildrenCollapsible(False)
        links = QWidget()
        lv = QVBoxLayout(links)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.setSpacing(6)
        lv.addWidget(self._dekoderbereich(), 1)
        rechts = self._rechts()
        lv.addWidget(self._sendebereich(), 0)
        mitte.addWidget(links)
        # mittlere Spalte: die Stationsliste, darunter die vier Kacheln zum Funkgerät
        spalte = QWidget()
        sv = QVBoxLayout(spalte)
        sv.setContentsMargins(0, 0, 0, 0)
        sv.setSpacing(6)
        sv.addWidget(self.leiste, 2)
        sv.addWidget(self.gesendet_teil, 1)
        geraet = QHBoxLayout()
        geraet.setSpacing(4)
        for kachel in (self.k_zustand, self.k_bk, self.k_swr, self.k_keyer):
            geraet.addWidget(kachel)
        sv.addLayout(geraet)
        mitte.addWidget(spalte)
        # rechte Spalte rollt, wenn das Fenster niedrig ist – so wird das Fenster durch sie nicht höher
        rollen = QScrollArea()
        rollen.setWidgetResizable(True)
        rollen.setFrameShape(QFrame.NoFrame)
        rollen.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        rollen.setMinimumWidth(rechts.minimumWidth() + 4)
        rollen.setMinimumHeight(180)
        rollen.setWidget(rechts)
        rollen.setStyleSheet("QScrollArea { background: transparent; } QScrollArea > QWidget > QWidget { background: transparent; }")
        self.rechts_rollen = rollen
        mitte.addWidget(rollen)
        mitte.setStretchFactor(0, 5)
        mitte.setStretchFactor(1, 2)
        mitte.setStretchFactor(2, 2)
        mitte.setSizes([900, 400, 380])
        self.unten_teiler = mitte
        senkrecht.addWidget(mitte)
        senkrecht.setStretchFactor(0, 0)
        senkrecht.setStretchFactor(1, 1)
        # Höhe von Wasserfall und Band-Spektrum: an der Trennlinie ziehen; die Höhe bleibt gespeichert
        self.oben_hoehe = max(110, min(1200, int(self.e.get("HoeheOben", 240) or 240)))
        senkrecht.setSizes([self.oben_hoehe, 480])
        senkrecht.setHandleWidth(7)
        senkrecht.setStyleSheet("QSplitter::handle:vertical { background: rgba(127, 140, 160, 70); margin: 2px 0px; "
                                "border-radius: 1px; } QSplitter::handle:vertical:hover { background: rgba(70, 160, 220, 200); }")
        for i in (1,):
            senkrecht.handle(i).setToolTip("Ziehen: Wasserfall und Band-Spektrum höher oder niedriger.\n"
                                           "Die Höhe bleibt gespeichert. Ganz groß in einem eigenen Fenster: Knopf GROSS.")
        self._oben_merken_uhr = QTimer(self)
        self._oben_merken_uhr.setSingleShot(True)
        self._oben_merken_uhr.timeout.connect(self._oben_hoehe_merken)
        senkrecht.splitterMoved.connect(lambda *_: self._oben_merken_uhr.start(600))
        self.senkrecht = senkrecht
        v.addWidget(senkrecht, 1)
        self.statusBar().showMessage("Bereit.")
        self._tasten()
        self.uhr = QTimer(self)
        self.uhr.timeout.connect(self._uhr)
        self.uhr.start(500)
        self._uhr()

    def _aufbau_retro(self, zentral, einst):
        """Thema Retro: das Gerät ist ein Bild (cwk_retro); darauf liegen Kopfzeile, Anzeigen und die Seiten."""
        import cwk_messplatz as M
        R = cwk_retro
        self.tx_liste = []
        self.gebefehler = {}
        kopf = self._kopf()                               # legt Reiter, Betrieb, Verbindung und Uhr an
        kopf.setParent(zentral)
        kopf.hide()
        # weitere Seiten (Logbuch, Karte, …) liegen unter der Kopfzeile; die Seite Funken ist das Bild selbst
        self.seiten = QStackedWidget()
        self.seiten.setObjectName("retroseiten")
        self.seiten.setStyleSheet("QStackedWidget#retroseiten { background: %s; }" % F.f("grund"))
        self.seiten.addWidget(QWidget())
        zentral.setzen(self.seiten, (0, R.KOPF_BIS, R.BW, R.BH), False)
        self.seiten.setVisible(False)
        self.seiten.currentChanged.connect(lambda i: (self.seiten.setVisible(i != 0), zentral.funken_an(i == 0)))
        # Kopfzeile: Reiter und Betrieb in der Leiste, Verbindung und Uhr auf dem Messingschild
        self.reiter.setStyleSheet("QTabBar#kopfreiter::tab { background: transparent; color: #2b2113; border: none; "
                                  "border-bottom: 2px solid transparent; padding: 4px 7px; margin-right: 1px; font-weight: bold; }"
                                  "QTabBar#kopfreiter::tab:selected { border-bottom: 2px solid #2b2113; }"
                                  "QTabBar#kopfreiter::tab:hover:!selected { color: #8a4a08; }")
        zentral.setzen(self.reiter, (594, 30, 1452, 72), False)
        zentral.setzen(self.k_art["qso"], (1458, 34, 1540, 62), False)
        zentral.setzen(self.k_art["contest"], (1458, 66, 1540, 94), False)
        self.verbindung.setStyleSheet("color: #2a2010; font-weight: bold; background: transparent;")
        self.utc.setStyleSheet("color: #2a2010; font-weight: bold; background: transparent;")
        for k in self.k_art.values():
            k.setStyleSheet("QPushButton { padding: 1px 2px; font-size: 11px; font-weight: bold; }")
        zentral.setzen(R.Anzeige(lambda: "S-METER", (42, 32, 16), grund=zentral.farbe_bei(1290, 372), px=0.62, glanz=False),
                       (1296, 342, 1372, 368))
        zentral.setzen(self.verbindung, (1566, 50, 1722, 72), False)
        zentral.setzen(self.utc, (1566, 74, 1716, 98), False)
        zentral.setzen(R.Lampe(lambda: "Nicht" not in self.verbindung.text()), (1722, 47, 1756, 81), False)
        # die Bauteile der Seite Funken: wie in den anderen Themen angelegt, hier nur auf dem Bild angeordnet
        kacheln = self._kacheln()
        oben = self._oben()
        self.senkrecht = QSplitter(Qt.Vertical)
        self.leiste = StationsLeiste()
        self.leiste.ziel.connect(self._ziel_gewaehlt)
        self.leiste.hin.connect(self.pitch_wunsch.emit)
        self.leiste.stand_pruefer = self._stations_stand
        self.leiste.setVisible(bool(einst.get("Mehrfach", True)))
        rest = QWidget(zentral)                           # trägt, was auf dem Bild (noch) keinen Platz hat
        rest.hide()
        rl = QVBoxLayout(rest)
        deko = self._dekoderbereich()
        rechts = self._rechts()
        senden = self._sendebereich()
        oben.setMinimumHeight(380)                        # Wasserfall und Panorama brauchen Höhe
        for w in (oben, deko, rechts, senden, self.leiste, self.gesendet_teil):
            rl.addWidget(w)
        self._retro_rest = rest
        # was auf dem Gerätebild keinen Platz hat (Wasserfall, Panorama, Auto-CQ, Mehrfach, Mitschnitt …), liegt auf
        # der Seite „Werkzeug“ gleich neben „Funken“
        blatt = QScrollArea()
        blatt.setWidgetResizable(True)
        blatt.setFrameShape(QFrame.NoFrame)
        blatt.setWidget(rest)
        rest.show()
        self.seite_hinzu("Werkzeug", blatt, "Wasserfall, Panorama, Auto-CQ, Mehrfach, Mitschnitt und alle weiteren Knöpfe, "
                                          "die auf dem Gerätebild keinen Platz haben")
        self.oszi = M.Oszilloskop()
        zentral.setzen(self.oszi, (600, 130, 1130, 540))
        zentral.setzen(R.Glanz(lambda: ("%d.%03d.%02d" % (self.vfo.hz // 1000000, (self.vfo.hz // 1000) % 1000,
                                                          (self.vfo.hz % 1000) // 10)) if self.vfo.hz else "- - -", "MHz"),
                       (148, 180, 492, 254))
        zentral.setzen(R.Schild(lambda: self.vfo.art or "–"), (58, 194, 120, 236))
        zentral.setzen(R.Schild(lambda: ("FIL %d" % self.vfo.fil) if self.vfo.fil else "FIL –", dunkel=False), (58, 247, 120, 273))
        zentral.setzen(R.Band(self, (52, 306, 520, 358)), (52, 306, 520, 358))
        st = [0.0]

        def winkel_s():
            z = max(0.0, min(1.0, float(getattr(self.smeter, "ziel", 0.0) or 0.0)))
            st[0] += (z - st[0]) * (0.5 if z > st[0] else 0.15)
            return -35.0 + 64.0 * st[0]
        zentral.setzen(R.Nadel((1334, 314), 112, 22, winkel_s, (1232, 160, 1440, 424)), (1232, 160, 1440, 424))
        # Gegenstation im Kartenrahmen, Zustand der Station, Sendeerlaubnis, Decoder-Kurve, Paddle-Zeiger
        zentral.setzen(R.GegenKarte(self.tafel, lambda: self.e.get("MeinLocator", "")), (1494, 132, 1984, 622))
        zentral.setzen(R.Klick(self.tafel.knopf.click), (1500, 585, 1630, 620))
        zentral.setzen(R.Klick(self.tafel.k_qrz.click), (1636, 585, 1700, 620))
        zentral.setzen(R.Anzeige(lambda: "WPM %s · SNR %s\nQSO: %s" % (
            self.k_wpm.w.text(), self.k_snr.w.text(), self.k_qso.w.text()),
            (48, 38, 22), grund=zentral.farbe_bei(1236, 100), px=0.24, glanz=False), (1232, 94, 1500, 160))

        def erlaubt():
            import cwk_bandplan
            return cwk_bandplan.sendeerlaubnis(self.vfo.hz, self.e.get("Lizenzklasse", "N"))
        zentral.setzen(R.Lampe(lambda: erlaubt()[0], rund_grund=zentral.farbe_bei(372, 470)[:3]), (424, 360, 468, 404))
        zentral.setzen(R.Anzeige(lambda: ("SENDEN FREI\n%s" if erlaubt()[0] else "SENDET GESPERRT\n%s") % erlaubt()[1],
                                 (48, 38, 22), grund=zentral.farbe_bei(372, 470), px=0.19, glanz=False), (376, 406, 522, 468))
        zentral.setzen(R.Kurve(self.oszi), (1504, 690, 1972, 754))
        zentral.setzen(R.Anzeige(lambda: "%s\n%s" % (self.k_lock.w.text(), self.k_pitch.w.text()),
                                 (48, 38, 22), grund=zentral.farbe_bei(1770, 800), px=0.24, glanz=False), (1784, 764, 1894, 826))
        art_winkel = {"MASCHINE": 95.0, "PADDLE": 30.0, "BUG": -35.0, "HANDTASTE": -90.0, "HAND": -90.0}
        zentral.setzen(R.Nadel((149, 700), 82, 20,
                               lambda: art_winkel.get(self.k_tastung.w.text().strip().upper().rstrip("?").strip(), -127.0),
                               (45, 605, 255, 810)), (45, 605, 255, 810))
        zentral.setzen(R.Glanz(lambda: (self.k_wpm.w.text() if self.k_wpm.w.text() not in ("", "–") else "--"), ""),
                       (350, 676, 437, 728))
        zentral.setzen(R.Anzeige(lambda: "%s\nSNR %s" % (self.k_wpm.u.text() or "automatisch", self.k_snr.w.text()),
                                 (48, 38, 22), grund=None, px=0.26, glanz=False), (338, 738, 462, 800))
        stil_d = ("QTextBrowser#dekoder { background: #0b1a0c; color: #8dff9c; border: none; padding: 2px 8px; "
                  "font-family: 'DejaVu Sans Mono', monospace; font-size: %dpx; font-weight: bold; }")
        stil_k = ("QTextBrowser { background: transparent; color: #2b2113; border: none; "
                  "font-family: 'DejaVu Sans Mono', monospace; font-size: %dpx; }")
        zentral.setzen(self.dekoder, (100, 862, 436, 914))
        zentral.setzen(self.klartext, (722, 758, 1192, 985))
        # Eingabe auf dem Papier, Felder CALL und RST, Knöpfe und F-Tasten über den Bauteilen im Bild
        self.eingabe.setStyleSheet("QLineEdit { background: transparent; color: #2b2113; border: none; "
                                   "border-bottom: 1px solid #8a7a52; font-family: 'DejaVu Sans Mono', monospace; font-size: 15px; }")
        zentral.setzen(self.eingabe, (738, 1050, 1186, 1088))
        feld_stil = ("QLineEdit { background: #1c1a16; color: #f0e6c8; border: 1px solid #5a5240; border-radius: 3px; "
                     "font-family: 'DejaVu Sans Mono', monospace; font-weight: bold; font-size: 13px; padding: 0 4px; }")
        for f, r in ((self.f_call, (586, 1006, 646, 1032)), (self.f_rst_s, (594, 1036, 646, 1060)),
                     (self.f_rst_r, (594, 1066, 646, 1090))):
            f.setStyleSheet(feld_stil)
            f.setMinimumWidth(10)
            f.setMaximumWidth(16777215)
            zentral.setzen(f, r)
        zentral.setzen(R.Klick(self.k_stop.click, rund=True), (1257, 868, 1352, 968))
        zentral.setzen(R.Klick(self.k_neu.click), (1311, 1024, 1436, 1088))
        zentral.setzen(R.Klick(self.k_auto_qso.click), (1462, 1024, 1578, 1088))
        zentral.setzen(R.Klick(self.k_senden.click), (1824, 882, 1864, 968))

        # Knöpfe und Schalter, die im Bild aufgedruckt sind: jeder ruft die Funktion des Programms auf
        def klick(tat, r, tipp, rund=False):
            k = R.Klick(tat, rund=rund)
            k.setToolTip(tipp)
            zentral.setzen(k, r)

        def dreher(rad, tat, r, tipp):
            k = R.Dreher(rad, tat)
            k.setToolTip(tipp)
            zentral.setzen(k, r)

        def abstimmen(richtung):
            st = self.vfo.stelle if self.vfo.stelle is not None else 2
            if self.vfo.hz:
                self.vfo.schritt.emit(richtung * 10 ** min(st, 4))

        def lauter(richtung):
            self.k_ton.prozent = max(0, min(100, self.k_ton.prozent + 5 * richtung))
            self.k_ton._beschriften()
            self.k_ton.lautstaerke_neu.emit(self.k_ton.prozent)
            self.statusBar().showMessage("Ton %d %%" % self.k_ton.prozent, 2000)

        def tempo(richtung):
            self.k_keyer.rad.emit(richtung)
            self.statusBar().showMessage("Geber: %d WPM" % self.keyer_wpm, 2000)

        def hinweis(text):
            return lambda: self.statusBar().showMessage(text, 6000)
        dreher(abstimmen, self.vfo.druck, (80, 458, 196, 566),
               "Abstimmung: Mausrad oder Ziehen stellt die Frequenz. Klick wechselt die Stelle (10 Hz, 100 Hz, 1 kHz …).")
        dreher(lauter, self.k_ton.click, (268, 484, 344, 552), "Lautstärke des Mithörtons: Mausrad. Klick schaltet den Ton an oder aus.")
        klick(self.k_filter.click, (411, 488, 477, 552), "Filter des Mithörtons", rund=True)
        klick(self.k_such.click, (70, 382, 114, 428), "Suchlauf ein/aus", rund=True)
        klick(self.k_afc.geklickt.emit, (306, 386, 338, 426), "AFC ein/aus: folgt dem stärksten CW-Signal")
        klick(hinweis("WPM und SNR stehen im Gerät rechts neben der Frequenz und im Messfeld."), (167, 382, 211, 428),
              "WPM/SNR", rund=True)
        klick(self.k_clear.click, (118, 948, 184, 976), "Empfangstext löschen")
        klick(self.k_kopieren.click, (225, 948, 291, 976), "Empfangstext kopieren")
        klick(self.k_uebersetzen.click, (333, 948, 399, 976), "Klartext übersetzen ein/aus")
        klick(self.k_auto.click, (1500, 783, 1558, 825), "Decoder: AUTO (Filter und Schwelle selbst nachführen)")
        klick(self.k_reacq.click, (1582, 783, 1654, 825), "Signal neu fassen")
        klick(hinweis("Tonhöhe: im Wasserfall oder Oszilloskop auf das Signal klicken."), (1680, 783, 1762, 825),
              "Frequenz des Tons")
        klick(self.k_afc.geklickt.emit, (1920, 783, 1980, 825), "AFC ein/aus")
        klick(self.k_berichtigen.click, (1112, 724, 1170, 748), "Berichtigen")
        klick(self.k_google.click, (1006, 724, 1090, 748), "Deutung (Google)")
        klick(self.k_sprache.click, (1590, 1036, 1676, 1080), "Sprache der Textbausteine")
        klick(self.k_betrieb.click, (1676, 1036, 1744, 1080), "Betrieb: QSO / Contest")
        klick(self.k_empfang.click, (1756, 1036, 1842, 1080), "Feld EMPFANG zeigen/verbergen")
        klick(self.k_ton.click, (1850, 1040, 1880, 1076), "Ton an/aus")
        klick(self.k_filter.click, (1886, 1040, 1920, 1076), "Filter")
        dreher(tempo, hinweis("Tempo des Gebers: Mausrad auf dem Tastenhebel"), (500, 860, 664, 952),
               "Tastenhebel: Mausrad stellt das Geber-Tempo.")

        def f_name(i):
            if getattr(self, "auto_betrieb", "qso") == "contest":
                t = getattr(self, "CONTEST_TASTEN", [])
                return t[i][0] if i < len(t) else ""
            return self.bausteine[i].get("name", "") if i < len(self.bausteine) else ""
        for i, cx in enumerate(R.Taste.MITTEN):
            zentral.setzen(R.Taste(i + 1, lambda i=i: f_name(i),
                                   lambda shift, i=i: self.baustein(i, shift)), (cx - 25, 870, cx + 25, 964))

        def schriften(s):
            for w in (self.verbindung, self.utc):
                ft = w.font()
                ft.setPixelSize(max(8, int(12 * s)))
                ft.setBold(True)
                w.setFont(ft)
            self.dekoder.setStyleSheet(stil_d % max(8, int(15 * s)))
            self.klartext.setStyleSheet(stil_k % max(9, int(19 * s)))
            self.reiter.setStyleSheet(self.reiter.styleSheet().split("padding:")[0]
                                      + "padding: 4px %dpx; margin-right: 1px; font-weight: bold; font-size: %dpx; }"
                                      "QTabBar#kopfreiter::tab:selected { border-bottom: 2px solid #2b2113; }"
                                      "QTabBar#kopfreiter::tab:hover:!selected { color: #8a4a08; }" % (max(3, int(8 * s)), max(8, int(14 * s))))
        zentral.bei_mass.append(schriften)
        schriften(zentral.mass()[0])
        self.oben_hoehe = 240
        self.statusBar().showMessage("Bereit.")
        self._tasten()
        self.uhr = QTimer(self)
        self.uhr.timeout.connect(self._uhr)
        self.uhr.start(500)
        self._uhr()
        zentral.funken_an(True)

    # ---------- Kopf ----------
    def _kopf(self):
        k = QFrame()
        k.setObjectName("kopf")
        h = QHBoxLayout(k)
        h.setContentsMargins(12, 4, 12, 4)
        if F.thema() == "messplatz":
            t = cwk_messplatz.Logo()                        # Marke statt Schriftzug
        else:
            t = QLabel("CW-KONSOLE")
            t.setObjectName("titel")
        h.addWidget(t)
        self.reiter = QTabBar()
        self.reiter.setExpanding(False)
        self.reiter.setDrawBase(False)
        self.reiter.setUsesScrollButtons(False)             # alle Reiter immer ganz zeigen
        self.reiter.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Preferred)
        self.reiter.setFocusPolicy(Qt.NoFocus)
        self.reiter.setObjectName("kopfreiter")
        # der gewählte Reiter ist deutlich grau hinterlegt, die anderen bleiben hell
        if F.thema() != "nachtblau":
            self.reiter.setStyleSheet(
                "QTabBar#kopfreiter::tab { background: transparent; color: %s; border: none; border-bottom: 2px solid transparent; "
                "padding: 6px 9px; margin-right: 2px; }"
                "QTabBar#kopfreiter::tab:selected { color: %s; border-bottom: 2px solid %s; }"
                "QTabBar#kopfreiter::tab:hover:!selected { color: %s; }"
                % (F.f("text_mut"), F.f("text"), F.f("akzent"), F.f("text")))
        elif F.dunkel():
            self.reiter.setStyleSheet("QTabBar#kopfreiter::tab { background: #0e2233; color: #8fb0c8; border-color: #1d5d78; "
                                      "padding: 6px 10px; }"
                                      "QTabBar#kopfreiter::tab:selected { background: #1d5d78; color: #ffffff; border-color: #00b9f0; }"
                                      "QTabBar#kopfreiter::tab:hover:!selected { background: #173a53; color: #dce8f7; }")
        else:
            self.reiter.setStyleSheet("QTabBar#kopfreiter::tab { background: #f4f7fa; color: #5b6878; padding: 6px 11px; }"
                                      "QTabBar#kopfreiter::tab:selected { background: #c3cdd9; color: #10233a; border-color: #5d7189; }"
                                      "QTabBar#kopfreiter::tab:hover:!selected { background: #e6ecf2; }")
        self.reiter.addTab("Funken")
        self.reiter.setTabToolTip(0, "Empfang, Senden, Wasserfall – die Konsole wie bisher")
        self.reiter.currentChanged.connect(self._seite_gewaehlt)
        h.addSpacing(10)
        h.addWidget(self.reiter)
        h.addSpacing(10)
        # Rufzeichen, Locator und Empfangsgerät stehen nicht mehr in der Kopfzeile (die Reihe gehört den Reitern);
        # sie stehen im Hinweis, wenn die Maus über „Verbunden“ steht. Das Schild bleibt als Träger des Textes.
        self.station = Kurzschild("%s · %s" % (self.e["MeinRufzeichen"], self.e["MeinLocator"]))
        self.station.hide()
        # Betrieb QSO oder CONTEST: zwei Knöpfe gleich neben den Reitern (dasselbe wie der Knopf unten rechts)
        self.k_art = {}
        for art, text, tipp in (("qso", "QSO", "Normales QSO: Tasten und SEMI-QSO für das Gespräch mit einer Station."),
                                ("contest", "CONTEST", "Contest: Tasten für Rapport und Nummer, Dupe-Prüfung, laufende Nummer.\n"
                                                       "Welcher Contest: Einstellungen → QSO-Baukasten → Contest")):
            b = QPushButton(text)
            b.setCheckable(True)
            b.setFocusPolicy(Qt.NoFocus)
            b.setProperty("art", "betrieb")
            b.setToolTip(tipp)
            b.clicked.connect(lambda _=False, art=art: self._art_geklickt(art))
            self.k_art[art] = b
            h.addWidget(b)
        self.k_art["qso"].setChecked(True)
        if os.environ.get("CWK_DX"):
            # aus DX Expedition gestartet: ein Knopf führt dorthin zurück (das Fenster schließt, DX Expedition übernimmt
            # Funkgerät und Soundkarte wieder)
            self.k_dx = QPushButton("◀ DX EXPEDITION")
            self.k_dx.setFocusPolicy(Qt.NoFocus)
            self.k_dx.setProperty("art", "betrieb")
            self.k_dx.setToolTip("Zurück zu DX Expedition: die CW-Konsole gibt Funkgerät und Soundkarte frei.")
            self.k_dx.clicked.connect(self.close)
            h.addSpacing(8)
            h.addWidget(self.k_dx)
        h.addStretch(1)
        # rechts von den Reitern: Frequenz mit Betriebsart, „Verbunden“ und die Uhr
        self.frequenz = QLabel("")
        self.frequenz.setObjectName("frequenz")
        self.frequenz.setToolTip("Frequenz vom Funkgerät (CAT), geschrieben wie dort: MHz.kHz.10 Hz")
        self.frequenz.setStyleSheet("font-family: Orbitron, Consolas, 'DejaVu Sans Mono', monospace; font-size: 30px; "
                                    "font-weight: bold; color: %s; background: transparent;" % ("#7fd6ff" if F.thema() == "nachtblau" else F.f("text")))
        self.betriebsart = QLabel("")
        self.betriebsart.setStyleSheet("font-weight: bold; padding: 2px 6px;")
        self.verbindung = QLabel("○ Nicht verbunden")
        self.utc = QLabel("UTC --:--:--")
        self.utc.setStyleSheet("font-weight: bold;")
        h.addWidget(self.verbindung)
        h.addWidget(self.utc)
        self.k_stat = QPushButton("Statistik")
        self.k_stat.setToolTip("Tastungs-Statistik: welche Stationen mit Maschine, Paddle, Bug oder Handtaste geben")
        self.k_stat.clicked.connect(self._statistik_oeffnen)
        self.k_baken = QPushButton("Baken")
        self.k_baken.clicked.connect(self._baken_oeffnen)
        self._baken_knopf()
        self.k_ueben = QPushButton("Üben")
        self.k_ueben.setCheckable(True)
        self.k_ueben.setToolTip("Contest-Simulator: ausgedachte Stationen antworten, du übst den Ablauf mit den Contest-Tasten.\n"
                                "Solange ÜBEN läuft, wird NICHTS gesendet und nichts ins Logbuch geschrieben –\n"
                                "du hörst deine Zeichen und die der Stationen am PC-Lautsprecher.")
        self.k_ueben.clicked.connect(lambda an: self.ueben_wunsch.emit(bool(an)))
        self.k_log = QPushButton("Loggen")
        self.k_log.setToolTip("Das laufende QSO von Hand ins Logbuch eintragen.\nAlle QSOs ansehen, exportieren und "
                              "hochladen: Reiter „Logbuch“.")
        self.k_log.clicked.connect(self._log_oeffnen)
        self.k_einst = QPushButton("Einstellungen")
        self.k_einst.clicked.connect(self.einstellungen_wunsch.emit)
        # Statistik, Baken, Üben, Loggen und Einstellungen sind Reiter geworden (siehe reiter_fertig); die Knöpfe
        # bleiben unsichtbar als Träger von Zustand und Hinweistext.
        self._tat_reiter = {}
        return k

    def _bereich_zeigen(self, hz):
        """Hinweis unter der Frequenz: Band und ob dort gesendet werden darf (grüner oder roter Punkt)."""
        lab = getattr(self, "bereich_hinweis", None)
        if lab is None:
            return
        if not hz:
            lab.setText("")
            return
        knopf = cwk_baender.band_von(hz)
        band = cwk_baender.name(knopf) if knopf else ""
        ok, grund = cwk_bandplan.sendeerlaubnis(hz, self.e.get("Lizenzklasse", "N"))
        if ok:
            text = "<span style='color:%s'>●</span> %s · im CW-Bereich" % (F.f("gruen_rand"), band)
        else:
            text = "<span style='color:%s'>●</span> %s%s · Senden gesperrt" % (F.f("rot_rand"), (band + " · ") if band else "", html.escape(grund))
        lab.setText(text)

    def _art_geklickt(self, art):
        """Umschalter QSO/CONTEST in der Kopfzeile."""
        self._art_zeigen()                                  # der Knopf wechselt erst, wenn der Betrieb gewechselt hat
        if art != getattr(self, "auto_betrieb", "qso"):
            self.autoqso_art_wunsch.emit(art, getattr(self, "auto_sprache", "de"))

    def _art_zeigen(self):
        jetzt = getattr(self, "auto_betrieb", "qso")
        for art, b in self.k_art.items():
            b.setChecked(art == jetzt)

    def _zeile_oben(self, kacheln):
        """Zeile unter dem Kopf: links die Frequenz (zum Anklicken für den Drehregler) mit dem Hinweis darunter,
        daneben die Bandknöpfe, dann die vier Werte der Station (Tempo, Signal, Tastung, QSO?) und rechts das S-Meter."""
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(8)
        links = QVBoxLayout()
        links.setContentsMargins(0, 0, 0, 0)
        links.setSpacing(2)
        links.addWidget(self.vfo, 0)
        self.bereich_hinweis = QLabel("")
        self.bereich_hinweis.setTextFormat(Qt.RichText)
        self.bereich_hinweis.setContentsMargins(10, 0, 0, 0)
        self.bereich_hinweis.setStyleSheet("color: %s;" % F.f("text_mut"))
        links.addWidget(self.bereich_hinweis, 0)
        links.addStretch(1)
        h.addLayout(links, 0)
        for alt in (self.frequenz, self.betriebsart):       # die Frequenz steht in der Anzeige zum Anklicken; die
            alt.setParent(w)                                # beiden Felder bleiben unsichtbar als Träger des Textes
            alt.hide()
        band = QVBoxLayout()
        band.setContentsMargins(0, 6, 0, 0)
        band.setSpacing(3)
        band.addLayout(self.baender_reihe)
        band.addLayout(self.such_reihe)
        band.addStretch(1)
        h.addLayout(band, 0)
        h.addStretch(1)
        for k in (self.k_wpm, self.k_snr, self.k_tastung, self.k_qso):
            k.setObjectName("wert")
            k.setFixedHeight(SMETER_H - 8)
            k.setMinimumWidth(84)
            k.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
            h.addWidget(k, 0, Qt.AlignVCenter)
        h.addWidget(self.smeter_stapel, 0)
        return w

    def _funken_messplatz(self, v, kacheln, oben):
        """Die Seite „Funken“ im Thema Messplatz: Tafeln in einem Raster – links Oszilloskop und Spektrum, in der
        Mitte Frequenz, Klartext und Decoder, rechts Tempo, Signal, Gegenstation und Logbuch, unten das Senden.
        Es sind dieselben Bauteile wie in den anderen Themen, nur anders angeordnet."""
        import cwk_messplatz as M
        raster = QGridLayout()
        raster.setContentsMargins(0, 0, 4, 0)
        raster.setHorizontalSpacing(8)
        raster.setVerticalSpacing(8)
        # Ist das Fenster niedriger als das Raster, rollt die Seite (das Fenster wird dadurch nicht höher)
        inhalt = M.Kompakt()
        inhalt.setLayout(raster)
        rolle = QScrollArea()
        rolle.setWidgetResizable(True)
        rolle.setFrameShape(QFrame.NoFrame)
        rolle.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        rolle.setWidget(inhalt)
        rolle.setStyleSheet("QScrollArea { background: transparent; } QScrollArea > QWidget > QWidget { background: transparent; }")
        self.seite_rolle = rolle
        v.addWidget(rolle, 1)
        # Oszilloskop: Signal, das in den Decoder läuft
        self.oszi = M.Oszilloskop()
        t_osz = M.Tafel("OSZILLOSKOP", "DECODER-EINGANG · NF")
        t_osz.inhalt.addWidget(self.oszi, 1)
        # Spektrum und Wasserfall
        t_spek = M.Tafel("SPEKTRUM · WASSERFALL", "IC-7300 SCOPE · KLICK = ABSTIMMEN")
        t_spek.inhalt.addWidget(oben, 1)
        t_spek.inhalt.addWidget(self._auswahlzeile())
        # Frequenz: große Anzeige, darunter Bandknöpfe, Suche und die vier Kacheln zum Funkgerät
        self.bereich_hinweis = M.AutoLabel("")
        self.bereich_hinweis.setTextFormat(Qt.RichText)
        self.bereich_hinweis.setStyleSheet("color: %s;" % F.f("text_mut"))
        self.bereich_hinweis.hide()
        for alt in (self.frequenz, self.betriebsart):
            alt.setParent(self)
            alt.hide()
        self.vfo.setMinimumSize(360, 66)
        self.vfo.setMaximumSize(16777215, 120)
        self.vfo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        t_frq = M.Tafel("FREQUENZ", "EMPFANG · CW")
        t_frq.inhalt.addWidget(M.Platte.mit(self.vfo), 1)
        t_frq.inhalt.addLayout(self.baender_reihe)
        t_frq.inhalt.addLayout(self.such_reihe)
        t_frq.inhalt.addWidget(self.bereich_hinweis)
        geraet = QHBoxLayout()
        geraet.setSpacing(4)
        for kachel in (self.k_zustand, self.k_bk, self.k_swr, self.k_keyer):
            kachel.setFixedHeight(52)
            geraet.addWidget(kachel)
        t_frq.inhalt.addLayout(geraet)
        # Geschwindigkeit
        t_wpm = M.Tafel("GESCHWINDIGKEIT", "WPM")
        self.k_wpm.setMinimumHeight(60)
        self.k_wpm.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)
        t_wpm.inhalt.addWidget(M.Platte.mit(self.k_wpm), 1)
        for k in (self.k_tastung, self.k_qso):
            k.setObjectName("wert")
            k.setFixedHeight(52)
            t_wpm.inhalt.addWidget(k)
        # Signal
        t_sig = M.Tafel("SIGNAL", "S-METER")
        self.smeter_stapel.setMinimumSize(SMETER_B // 2, 90)
        self.smeter_stapel.setMaximumSize(16777215, 16777215)
        self.smeter.setMinimumSize(SMETER_B // 2, 90)
        self.smeter.setMaximumSize(16777215, 16777215)
        t_sig.inhalt.addWidget(M.Platte.mit(self.smeter_stapel), 1)
        self.k_snr.setObjectName("wert")
        self.k_snr.setFixedHeight(52)
        t_sig.inhalt.addWidget(self.k_snr)
        # Klartext: Empfang und Klartext; Stationen und Gesendetes in eigenen Reitern
        deko = self._dekoderbereich()
        rechts = self._rechts()
        gegen = self.tafel
        karte = rechts.layout().itemAt(1).widget()
        reiter = QTabWidget()
        reiter.setDocumentMode(True)
        reiter.addTab(deko, "KLARTEXT")
        reiter.addTab(self.gesendet_teil, "GESENDET")
        t_klar = M.Tafel("KLARTEXT", "DEUTUNG")
        t_klar.inhalt.addWidget(reiter, 1)
        # Decoder und NF-Filter (die Karte mit Filterkurve, Reglern und Schaltern)
        t_dec = M.Tafel("DECODER · NF-FILTER", "DEEPCW → VITERBI")
        karte.setObjectName("leer")
        for lab in karte.findChildren(QLabel):
            if lab.objectName() == "tafel_titel" and lab.text() == "DECODER":
                lab.hide()
        # Filterkurve links, Regler rechts daneben – spart Höhe
        vl = karte.layout()
        vl.setContentsMargins(0, 0, 0, 0)
        vl.setSpacing(3)
        for tx in (self.dekoder, self.klartext):
            tx.setMinimumHeight(50)
        teile = [vl.takeAt(0) for _ in range(vl.count())]       # Kopf, Kurve, Regler, Schalter, Kacheln
        teile[0].layout().removeWidget(self.k_reacq)
        oberste = QHBoxLayout()
        oberste.setSpacing(10)
        oberste.addWidget(self.filterkurve, 1)
        rv = QVBoxLayout()
        rv.setSpacing(4)
        rv.addLayout(teile[2].layout())
        rv.addWidget(self.k_reacq)
        oberste.addLayout(rv, 1)
        vl.addLayout(oberste)
        # die sechs Schalter in einer Reihe, Lock, Tonhöhe und AFC unter dem Oszilloskop
        schalter = QHBoxLayout()
        schalter.setSpacing(4)
        for b in (self.k_auto, self.k_mehr, self.k_berichtigen, self.k_mitschnitt, self.k_ton, self.k_filter):
            b.setFixedHeight(26)
            schalter.addWidget(b)
        vl.addLayout(schalter)
        vl.addStretch(1)
        lk = QHBoxLayout()
        lk.setSpacing(4)
        for kachel in (self.k_lock, self.k_pitch, self.k_afc):
            kachel.setFixedHeight(52)
            lk.addWidget(kachel)
        t_osz.inhalt.addLayout(lk)
        t_dec.inhalt.addWidget(karte, 1)
        # Gegenstation
        t_geg = M.Tafel("GEGENSTATION", "QTH · RICHTUNG")
        gegen.setObjectName("leer")
        for lab in gegen.findChildren(QLabel):
            if lab.objectName() == "tafel_titel" and lab.text() == "GEGENSTATION":
                lab.hide()
        t_geg.inhalt.addWidget(gegen, 0)
        karte_w = cwk_retro.GegenKarte(self.tafel, lambda: self.e.get("MeinLocator", ""), nur_karte=True)
        karte_w.setMinimumHeight(70)
        karte_w.setMaximumHeight(150)
        t_geg.inhalt.addWidget(karte_w, 1)
        t_geg.inhalt.addWidget(self.leiste, 1)            # die Stationsliste gehört zur Gegenstation
        # Senden
        senden = self._sendebereich()
        senden.setObjectName("leer")
        t_snd = M.Tafel("SENDEN", "ENTER SENDET · ESC BRICHT AB · F-TASTEN = BAUSTEINE")
        t_snd.inhalt.addWidget(senden, 1)
        # Logbuch
        t_log = M.Tafel("LOGBUCH", "QSO")
        t_log.inhalt.addWidget(self.logbuch_widget, 1)
        self._tafeln = (t_osz, t_spek, t_frq, t_wpm, t_sig, t_klar, t_dec, t_geg, t_snd, t_log)
        # Raster: 12 Spalten (links 5, Mitte 4, rechts 3 – Tempo und Signal je 1,5)
        raster.addWidget(t_osz, 0, 0, 1, 5)
        raster.addWidget(t_spek, 1, 0, 2, 5)
        raster.addWidget(t_frq, 0, 5, 1, 4)
        raster.addWidget(t_wpm, 0, 9, 1, 2)
        raster.addWidget(t_sig, 0, 11, 1, 2)
        raster.addWidget(t_klar, 1, 5, 1, 4)
        raster.addWidget(t_dec, 2, 5, 1, 4)
        raster.addWidget(t_geg, 1, 9, 2, 4)
        raster.addWidget(t_snd, 3, 0, 1, 9)
        raster.addWidget(t_log, 3, 9, 1, 4)
        for c in range(13):
            raster.setColumnStretch(c, 1)
        raster.setRowStretch(0, 3)
        raster.setRowStretch(1, 3)
        raster.setRowStretch(2, 2)
        raster.setRowStretch(3, 0)

    def _auswahlzeile(self):
        """Messplatz: Auswahlzeile unter dem Spektrum – Ansicht, Span, Referenz, Tempo, Palette und ein Menü MEHR.
        Es sind dieselben Schalter wie die Knöpfe im Bild; die Zeile ersetzt sie."""
        from PyQt5.QtWidgets import QMenu
        zeile = QWidget()
        h = QHBoxLayout(zeile)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(6)

        def feld(titel, inhalt):
            k = QFrame()
            k.setObjectName("auswahl")
            k.setStyleSheet("QFrame#auswahl { background: #f1eee4; border: 1px solid #9a927e; border-bottom: 3px solid #6c6554; "
                            "border-radius: 3px; } QLabel { color: #6a5f4c; font-size: 7pt; font-weight: bold; "
                            "background: transparent; } QComboBox, QPushButton { border: none; background: transparent; "
                            "font-weight: bold; padding: 0px 2px; text-align: left; }")
            v = QVBoxLayout(k)
            v.setContentsMargins(6, 2, 4, 2)
            v.setSpacing(0)
            v.addWidget(QLabel(titel))
            v.addWidget(inhalt)
            return k

        # Ansicht
        self.w_ansicht = QComboBox()
        self.w_ansicht.addItem("2D", False)
        self.w_ansicht.addItem("3D", True)
        self.w_ansicht.activated.connect(lambda i: self.ansicht_setzen(bool(self.w_ansicht.itemData(i))))
        h.addWidget(feld("ANSICHT", self.w_ansicht), 1)
        # Span und Tempo: spiegeln die Auswahlen im Band-Spektrum
        pan = self.panorama
        self.w_span2 = QComboBox()
        for i in range(pan.w_spanne.count()):
            self.w_span2.addItem(pan.w_spanne.itemText(i).replace("SPAN ", ""), pan.w_spanne.itemData(i))
        self.w_span2.activated.connect(lambda i: (pan.w_spanne.setCurrentIndex(i), pan._spanne_gewaehlt(i)))
        h.addWidget(feld("SPAN", self.w_span2), 1)
        self.w_tempo2 = QComboBox()
        for i in range(pan.w_tempo.count()):
            self.w_tempo2.addItem(pan.w_tempo.itemText(i).replace("TEMPO ", ""), pan.w_tempo.itemData(i))
        self.w_tempo2.activated.connect(lambda i: (pan.w_tempo.setCurrentIndex(i), pan._tempo_gewaehlt(i)))
        h.addWidget(feld("TEMPO", self.w_tempo2), 1)
        # Referenzpegel
        self.k_ref2 = QPushButton("AUTO")
        self.k_ref2.setCursor(Qt.PointingHandCursor)
        self.k_ref2.clicked.connect(self._ref_menue2)
        h.addWidget(feld("REF", self.k_ref2), 1)
        # Palette
        self.k_pal2 = QPushButton("Palette")
        self.k_pal2.setCursor(Qt.PointingHandCursor)
        self.k_pal2.clicked.connect(self._farbe_menue2)
        h.addWidget(feld("PALETTE", self.k_pal2), 1)
        # Mehr
        self.k_mehr2 = QPushButton("Menü")
        self.k_mehr2.setCursor(Qt.PointingHandCursor)
        self.k_mehr2.setStyleSheet("QPushButton { color: #ffffff; }")
        self.k_mehr2.clicked.connect(self._mehr_menue)
        k = feld("MEHR", self.k_mehr2)
        k.setStyleSheet(k.styleSheet() + " QFrame#auswahl { background: #f88a22; border-color: #b85e10; border-bottom-color: #8a4308; } "
                        "QLabel { color: #4a1d07; } QPushButton { color: #2a1004; }")
        h.addWidget(k, 1)
        self._auswahl_uhr = QTimer(self)
        self._auswahl_uhr.timeout.connect(self._auswahl_nachziehen)
        self._auswahl_uhr.start(500)
        return zeile

    def _auswahl_nachziehen(self):
        """Die Felder zeigen, was im Band-Spektrum und im Funkgerät gerade gilt."""
        pan = self.panorama
        for mein, orig in ((self.w_span2, pan.w_spanne), (self.w_tempo2, pan.w_tempo)):
            if mein.currentIndex() != orig.currentIndex() and not mein.view().isVisible():
                mein.setCurrentIndex(orig.currentIndex())
        self.w_ansicht.setCurrentIndex(1 if self.ansicht_3d else 0)
        wert = getattr(self.k_ref, "wert", None)
        if getattr(self.k_ref, "auto", False):
            self.k_ref2.setText("AUTO")
        elif wert is not None:
            self.k_ref2.setText("%+.0f dB" % wert)
        else:
            self.k_ref2.setText("–")
        self.k_pal2.setText(dict((a, b) for a, b, _c in cwk_wasserfall.PALETTEN).get(
            getattr(self, "wf_palette", cwk_wasserfall.PALETTEN_NAMEN[0]), "Palette"))

    def _ref_menue2(self):
        self._menue_unter = self.k_ref2
        self._ref_menue()

    def _farbe_menue2(self):
        self._menue_unter = self.k_pal2
        self._farbe_menue()

    def _mehr_menue(self):
        from PyQt5.QtWidgets import QMenu
        m = QMenu(self)
        m.addAction("Groß (Bild vergrößern)").triggered.connect(self._band_gross)
        m.addAction("Band-Spektrum / Wasserfall des Tons umschalten").triggered.connect(self._panorama_umschalten)
        m.addSeparator()
        a = m.addAction("Suchlauf")
        a.setCheckable(True)
        a.setChecked(self.k_such.isChecked())
        a.triggered.connect(lambda: self.k_such.click())
        m.addAction("Weiter zur nächsten Station").triggered.connect(lambda: self.k_weiter.click())
        m.addAction("Stationsliste der Suche").triggered.connect(lambda: self.k_such_liste.click())
        m.exec_(self.k_mehr2.mapToGlobal(self.k_mehr2.rect().topLeft()))

    def _kacheln(self):
        h = QHBoxLayout()
        h.setSpacing(6)
        self.k_lock = Kachel("LOCK", "SUCHE", "kein Signal", "Hat der Decoder ein Signal sicher gefasst?")
        self.k_zustand = Kachel("ZUSTAND", "EMPFANG", "", "Empfang oder Senden")
        self.k_pitch = Kachel("PITCH", "– Hz", "", "Tonhöhe des dekodierten Signals. Klick im Wasserfall stellt sie ein.")
        self.k_wpm = Kachel("WPM", "–", "automatisch", "Erkanntes Tempo (Wörter je Minute)")
        self.k_snr = Kachel("SNR", "– dB", "", "Signal über Rauschen im Filter des Decoders")
        self.k_afc = Kachel("AFC", "EIN", "300–1200 Hz", "Klick: AFC ein/aus. Sie sucht das stärkste CW-Signal und folgt ihm.")
        self.k_bk = Kachel("BK-IN", "–", "vom Funkgerät", "Break-in am Funkgerät (Semi / Full)")
        self.k_swr = Kachel("SWR", "–", "beim Senden",
                            "Stehwellenverhältnis vom Funkgerät, gemessen beim Senden (nur solange Leistung abgegeben\n"
                            "wird – nicht in den Tastpausen). Über eine Aussendung zählt der höchste Wert; er bleibt\n"
                            "danach mit Leistung und Uhrzeit stehen.\n"
                            "Grün bis 1,5 · ohne Farbe bis 2,0 · orange bis 3,0 · rot darüber: Antenne prüfen.")
        self.swr_merker = SwrMerker()
        self.k_keyer = Kachel("KEYER", "%d" % self.keyer_wpm, "WPM · Mausrad ±1",
                              "Sendetempo des Keyers im Funkgerät. Mausrad oder Bild↑/Bild↓ ändern es.")
        self.k_tastung = Kachel("TASTUNG", "–", "", "Womit gibt die Station, die gerade zu hören ist? Maschine, "
                                "Paddle, Bug oder Handtaste – gemessen an Punkten, Strichen und Pausen, auch ohne "
                                "Rufzeichen. Mit „?“: erster Eindruck nach etwa 3 Wörtern, kann sich noch ändern.")
        self.k_qso = Kachel("QSO?", "–", "", "Klappt ein QSO mit der Station, die gerade zu hören ist? Eingeschätzt "
                            "aus Signal, Tastung, Tempo und daraus, wie sauber der Decoder sie liest.")
        self.k_afc.geklickt.connect(self._afc_umschalten)
        self.k_keyer.rad.connect(self._keyer_rad)
        self.kacheln = [self.k_lock, self.k_zustand, self.k_pitch, self.k_wpm, self.k_snr, self.k_tastung, self.k_qso,
                        self.k_afc, self.k_bk, self.k_swr, self.k_keyer]
        self.k_afc.setzen(zustand="an")
        return self.kacheln

    # ---------- Dekoder ----------
    def _dekoderbereich(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)
        # links der Empfang, rechts daneben (bei ÜBERSETZEN) der Klartext – jedes Feld rollt für sich
        self.empf_teiler = QSplitter(Qt.Horizontal)
        self.empf_teiler.setChildrenCollapsible(False)
        links = self.empf_box = QWidget()
        lv = QVBoxLayout(links)
        lv.setContentsMargins(0, 0, 0, 0)
        titel = QLabel("EMPFANG")
        titel.setObjectName("tafel_titel")
        titel.setToolTip("Was der Decoder hört")
        # in derselben Zeile: GEHÖRT mit den zuletzt erkannten Rufzeichen. Sie nehmen nur den Platz, der in der
        # Zeile frei ist – das Fenster wird durch gehörte Rufzeichen nicht breiter. Die Zeile ist 4 Pixel höher
        # als der Titel allein, dafür ist der Abstand zum Textfeld 4 Pixel kleiner: das Feld bleibt, wo es war.
        t = QLabel("GEHÖRT")
        t.setObjectName("tafel_titel")
        t.setToolTip("Zuletzt erkannte Rufzeichen – Klick übernimmt das Rufzeichen")
        self.gehoert_feld = ChipReihe(t)
        self.gehoert_reihe = self.gehoert_feld.reihe
        lv.setSpacing(2)
        kopf = QHBoxLayout()
        kopf.setContentsMargins(0, 0, 0, 0)
        kopf.setSpacing(28)
        kopf.addWidget(titel, 0, Qt.AlignTop)
        kopf.addWidget(self.gehoert_feld, 1)
        self.empf_kopf = kopf
        lv.addLayout(kopf)
        self.dekoder = QTextBrowser()
        self.dekoder.setObjectName("dekoder")
        self.dekoder.setOpenLinks(False)
        self.dekoder.anchorClicked.connect(self._link)
        self.dekoder_rollen = Mitlaufen(self.dekoder)
        lv.addWidget(cwk_messplatz.Platte.mit(self.dekoder) if F.thema() == "messplatz" else self.dekoder, 1)
        self.empf_teiler.addWidget(links)
        self.klar_box = QWidget()
        kv = QVBoxLayout(self.klar_box)
        kv.setContentsMargins(0, 0, 0, 0)
        kv.setSpacing(6)
        kt = QLabel("KLARTEXT")
        kt.setObjectName("tafel_titel")
        kt.setToolTip("Jeder Durchgang als deutscher Satz – in der Farbe der Station wie im Empfang")
        kzeile = QHBoxLayout()
        kzeile.setContentsMargins(0, 0, 0, 0)
        kzeile.setSpacing(28)
        kzeile.addWidget(kt)
        kzeile.addStretch(1)
        self.klar_kopf = kzeile
        self.k_google = QPushButton("GOOGLE")
        self.k_google.setProperty("art", "chip")
        self.k_google.setFocusPolicy(Qt.NoFocus)
        self.k_google.setCursor(Qt.PointingHandCursor)
        self.k_google.setToolTip("Den empfangenen Text bei Google Übersetzer öffnen – Sprache wird erkannt, Ziel ist Deutsch.\n"
                                 "Ist im Empfang etwas markiert, geht nur das Markierte hinüber, sonst der Text der letzten Minuten.\n"
                                 "Öffnet den Browser; der Text wird dabei an Google übertragen.")
        self.k_google.clicked.connect(self._google)
        kzeile.addWidget(self.k_google)
        kv.addLayout(kzeile)
        self.klartext = QTextBrowser()
        self.klartext.setObjectName("dekoder")
        self.klartext.setOpenLinks(False)
        self.klartext_rollen = Mitlaufen(self.klartext)
        kv.addWidget(cwk_messplatz.Platte.mit(self.klartext) if F.thema() == "messplatz" else self.klartext, 1)
        self.empf_teiler.addWidget(self.klar_box)
        self.empf_teiler.setStretchFactor(0, 3)
        self.empf_teiler.setStretchFactor(1, 2)
        self._schrift_setzen()
        v.addWidget(self.empf_teiler, 1)
        h = QHBoxLayout()
        self.k_clear = QPushButton("CLEAR")
        self.k_clear.setToolTip("Empfang, Klartext und GESENDET leeren")
        self.k_clear.clicked.connect(lambda: self.leeren())
        self.k_reacq = QPushButton("REACQUIRE")
        self.k_reacq.setToolTip("Neu suchen: stärkstes CW-Signal im AFC-Bereich fassen, Tempo neu lernen")
        self.k_reacq.clicked.connect(self.reacquire_wunsch.emit)
        self.k_auto = QPushButton("AUTO")
        self.k_auto.setCheckable(True)
        self.k_auto.setChecked(bool(self.e["AutoTempo"]))
        self.k_auto.setToolTip("Tempo automatisch erkennen und nachführen.\nAus: Tempo bleibt fest (hilft bei schwachen Signalen, wenn das Tempo stimmt).")
        self.k_auto.toggled.connect(self.auto_wunsch.emit)
        self.k_mehr = QPushButton("MEHRFACH")
        self.k_mehr.setCheckable(True)
        self.k_mehr.setChecked(bool(self.e.get("Mehrfach", True)))
        self.k_mehr.setToolTip("Alle CW-Signale im Durchlass gleichzeitig lesen: Text an jeder Spur im Wasserfall\n"
                               "und in den Feldern darunter. Klick auf ein Rufzeichen macht es zur Zielstation.")
        self.k_mehr.toggled.connect(self._mehrfach_umschalten)
        self.k_mitschnitt = QPushButton("MITSCHNITT")
        self.k_mitschnitt.setToolTip("Die letzten 2 Minuten Empfang als WAV-Datei speichern (Ordner „Mitschnitte“),\n"
                                     "mit dem dekodierten Text dazu – z. B. wenn der Decoder etwas falsch liest.")
        self.k_mitschnitt.clicked.connect(self.mitschnitt_wunsch.emit)
        self.k_kopieren = QPushButton("KOPIEREN")
        self.k_kopieren.setToolTip("Den Empfangstext in die Zwischenablage kopieren (markierter Text, sonst alles)\n"
                                   "– zum Einfügen in eine Nachricht oder ein anderes Programm.")
        self.k_kopieren.clicked.connect(self.kopieren)
        self.k_berichtigen = QPushButton("BERICHTIGEN")
        self.k_berichtigen.setCheckable(True)
        self.k_berichtigen.setChecked(bool(self.e.get("Berichtigen", True)))
        self.k_berichtigen.setToolTip("Wiederholte Wörter vergleichen: kommt ein Wort mehrmals (CQ CQ CQ, ein Rufzeichen,\n"
                                      "TEST TEST) und ist eines davon knapp daneben gelesen („CQ CQ FQ“, „DL5ÇM“ statt\n"
                                      "„DL5KIM“), wird es angeglichen und hinterlegt. Aus: der Text, wie er gelesen wurde.")
        self.k_berichtigen.toggled.connect(lambda an: self._anzeige_schalter("Berichtigen", an))
        self.k_uebersetzen = QPushButton("ÜBERSETZEN")
        self.k_uebersetzen.setCheckable(True)
        self.k_uebersetzen.setChecked(bool(self.e.get("Uebersetzen", False)))
        self.k_uebersetzen.setToolTip("Feld KLARTEXT neben dem Empfang: jeder Durchgang als deutscher Satz\n"
                                      "(CQ, Q-Gruppen, Abkürzungen wie TNX, PSE, 73 …).")
        self.k_uebersetzen.toggled.connect(lambda an: self._felder_schalter("Uebersetzen", an))
        self.k_empfang = QPushButton("EMPFANG")
        self.k_empfang.setCheckable(True)
        self.k_empfang.setChecked(bool(self.e.get("EmpfangFeld", True)) or not self.k_uebersetzen.isChecked())
        self.k_empfang.setToolTip("Feld EMPFANG zeigen. Aus: nur der KLARTEXT, über die ganze Breite\n"
                                  "(GEHÖRT steht dann über dem Klartext). Eines der beiden Felder bleibt immer offen.")
        self.k_empfang.toggled.connect(lambda an: self._felder_schalter("EmpfangFeld", an))
        self.k_empfang.setFocusPolicy(Qt.NoFocus)
        self.k_empfang.setProperty("art", "chip")
        self.k_empfang.setCursor(Qt.PointingHandCursor)
        # sitzt in der Kopfzeile des Klartexts (links von GOOGLE): gebraucht wird er nur, wenn der Klartext offen ist,
        # und die Knopfzeile unter dem Empfang wird nicht breiter
        self.klar_kopf.insertWidget(self.klar_kopf.indexOf(self.k_google), self.k_empfang)
        self._felder_zeigen()
        self.k_ton = TonKnopf(int(self.e.get("TonLautstaerke", 50)))
        self.k_ton.setChecked(bool(self.e.get("TonAn", False)))
        self.k_ton.toggled.connect(lambda an: self.ton_wunsch.emit(an, self.k_ton.prozent))
        self.k_ton.toggled.connect(lambda _: self._filter_knopf() if hasattr(self, "k_filter") else None)
        self.k_ton.lautstaerke_neu.connect(lambda p: self.ton_wunsch.emit(self.k_ton.isChecked(), p))
        self.k_ton.lautstaerke_neu.connect(
            lambda p: self.filter_fenster.lautstaerke_setzen(p) if self.filter_fenster is not None else None)
        self.k_filter = QPushButton("FILTER")
        self.k_filter.clicked.connect(self._filter_fenster)
        self.filter_fenster = None
        self.filter_an = bool(self.e.get("TonFilterAn", False))
        self.filter_breite = int(self.e.get("TonFilterBreite", 150) or 150)
        self.filter_glatt = int(self.e.get("TonGlaettung", 30) or 0)
        self._filter_knopf()
        for b in (self.k_clear, self.k_kopieren, self.k_reacq, self.k_auto, self.k_mehr, self.k_berichtigen,
                  self.k_uebersetzen, self.k_mitschnitt, self.k_ton, self.k_filter):
            h.addWidget(b)
        h.addStretch(1)
        v.addLayout(h)
        return w

    # ---- Antenne drehen: Signalpegel statt S-Meter -----------------------------------------------------------
    def peilen_umschalten(self):
        """Leertaste oder Klick auf das S-Meter: an seiner Stelle den Verlauf des Signalpegels zeigen (zum Drehen
        der Richtantenne) – noch einmal: zurück zum S-Meter."""
        an = self.smeter_stapel.currentIndex() == 0
        if an:
            self.peil.neu()
        self.smeter_stapel.setCurrentIndex(1 if an else 0)
        self.statusBar().showMessage("Antenne drehen: der Pegel wird mitgeschrieben – grüne Linie = bisheriges Maximum. "
                                     "Leertaste: zurück zum S-Meter." if an else "S-Meter.", 8000 if an else 2000)

    def _leertaste_peilt(self, feld):
        """Im leeren Eingabefeld und in den Feldern für Rufzeichen und Contest-Austausch hat ein Leerzeichen keinen
        Sinn – dort schaltet die Leertaste die Anzeige zum Drehen der Antenne."""
        if feld is self.eingabe:
            # (wer gerade mitsendend tippt, meint mit der Leertaste den Wortabstand – auch wenn das Feld sich nach
            # dem letzten Wort schon wieder geleert hat)
            return not self.eingabe.text() and time.time() - getattr(self, "_tipp_zeit", 0.0) > 8.0
        return feld in (self.f_call, getattr(self, "f_austausch", None))

    # ---- Reiter ---------------------------------------------------------------------------------------------
    def seite_hinzu(self, name, widget, tipp=""):
        """Eine weitere Seite mit Reiter anfügen (Logbuch, Karte). Rückgabe: ihre Nummer."""
        rahmen = QWidget()
        lay = QVBoxLayout(rahmen)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(widget)
        rahmen.setMinimumSize(0, 0)
        nr = self.seiten.addWidget(rahmen)
        self.reiter.addTab(name)
        if tipp:
            self.reiter.setTabToolTip(nr, tipp)
        self.reiter.setMinimumWidth(self.reiter.sizeHint().width())
        return nr

    def _verbindung_hinweis(self):
        self.verbindung.setToolTip("%s\n%s" % (getattr(self, "_verbindung_text", ""), self.station.text()))

    def reiter_fertig(self):
        """Nach den Seiten kommen die Reiter, die etwas auslösen: Statistik und Baken (eigene Fenster), Üben
        (ein/aus), Loggen (QSO eintragen) und Einstellungen. Nach dem Klick steht wieder die vorige Seite vorn."""
        for name, knopf in (("Statistik", self.k_stat), ("Baken", self.k_baken), ("Üben", self.k_ueben),
                            ("Loggen", self.k_log), ("Einstellungen", self.k_einst)):
            nr = self.reiter.addTab(name)
            self._tat_reiter[nr] = knopf
            self.reiter.setTabToolTip(nr, knopf.toolTip())
        self.reiter.setMinimumWidth(self.reiter.sizeHint().width())
        self._reiter_zustand()

    def _roter_punkt(self):
        if getattr(self, "_punkt_bild", None) is None:
            bild = QPixmap(14, 14)
            bild.fill(Qt.transparent)
            p = QPainter(bild)
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#d21f1f"))
            p.drawEllipse(1, 1, 12, 12)
            p.end()
            self._punkt_bild = QIcon(bild)
        return self._punkt_bild

    def _reiter_zustand(self):
        """Beschriftung der Reiter nachziehen: „Baken (3)“; solange geübt wird „ÜBEN“ mit rotem Punkt."""
        for nr, knopf in self._tat_reiter.items():
            if knopf is self.k_baken:
                self.reiter.setTabText(nr, knopf.text())
                self.reiter.setTabToolTip(nr, knopf.toolTip())
                self.reiter.setTabTextColor(nr, QColor("#2e8b3d") if "10 m offen" in knopf.text() else QColor())
            elif knopf is self.k_ueben:
                an = knopf.isChecked()
                self.reiter.setTabText(nr, "ÜBEN" if an else "Üben")
                self.reiter.setTabIcon(nr, self._roter_punkt() if an else QIcon())      # roter Punkt: es wird geübt
        self.reiter.setMinimumWidth(self.reiter.sizeHint().width())

    def _seite_gewaehlt(self, nr):
        knopf = self._tat_reiter.get(nr)
        if knopf is not None:
            # kein eigener Inhalt: vorige Seite wieder nach vorn, dann auslösen
            self.reiter.blockSignals(True)
            self.reiter.setCurrentIndex(self.seiten.currentIndex())
            self.reiter.blockSignals(False)
            QTimer.singleShot(0, knopf.click)
            return
        if 0 <= nr < self.seiten.count():
            self.seiten.setCurrentIndex(nr)
        if nr == 0:
            self.eingabe.setFocus()

    def auf_funken(self):
        """Steht eine andere Seite vorn, zurück auf „Funken“ wechseln. Rückgabe True, wenn gewechselt wurde –
        gesendet wird dann noch nichts: erst sehen, dann senden."""
        if self.seiten.currentIndex() == 0:
            return False
        self.reiter.setCurrentIndex(0)
        self.statusBar().showMessage("Zurück auf „Funken“ – die Taste noch einmal drücken, um zu senden.", 8000)
        return True

    # ---- Tonfilter (Ton am PC) ------------------------------------------------------------------------------
    def _filter_zusatz_text(self):
        """Was vom Tonfilter sonst noch eingeschaltet ist – für den Hinweis am Knopf FILTER."""
        if not self.filter_an:
            return ""
        z, teile = self.filter_zusatz(), []
        if z["tonhoehe"]:
            teile.append("Tonhöhe %d Hz" % z["tonhoehe"])
        if z["klarton"]:
            teile.append("Klarton %d %%" % z["klarton"])
        if z["angleichen"]:
            teile.append("Lautstärke angleichen")
        if z["stoer"]:
            teile.append("Störaustaster")
        return ("\n" + " · ".join(teile)) if teile else ""

    def _filter_knopf(self):
        """Knopf FILTER: grün, wenn der Filter läuft; der Text bleibt gleich (der Knopf wird nicht breiter)."""
        k = self.k_filter
        k.setProperty("art", "gruen" if self.filter_an else "schalter")
        k.style().unpolish(k)
        k.style().polish(k)
        k.setToolTip("Tonfilter für den Ton am PC: nur die Station am Empfangsbalken hören.\n"
                     + ("Ein – Breite %d Hz, Glättung %s." % (self.filter_breite, "%d %%" % self.filter_glatt
                                                               if self.filter_glatt else "aus")
                        if self.filter_an else "Aus.")
                     + self._filter_zusatz_text()
                     + "\nKlick: Fenster mit den Reglern öffnen oder schließen.")
        wf = getattr(self, "wasserfall", None)
        if wf is not None:
            wf.filter_breite = self.filter_breite if self.filter_an and self.k_ton.isChecked() else 0
            wf.update()

    def _filter_fenster(self):
        """Fenster mit den Reglern auf- oder zumachen. Es merkt sich, wohin es geschoben wurde."""
        fe = self.filter_fenster
        if fe is not None and fe.isVisible():
            fe.close()
            return
        if fe is None:
            fe = self.filter_fenster = FilterFenster(self.filter_an, self.filter_breite, self.filter_glatt,
                                                     self.k_ton.prozent, self, zusatz=self.filter_zusatz())
            fe.geaendert.connect(self._filter_geaendert)
            fe.zusatz_neu.connect(self.zusatz_wunsch.emit)
            fe.lautstaerke_neu.connect(self._filter_lautstaerke)
            fe.adjustSize()
            pos = self.e.get("FilterFensterPos")
            # beim ersten Mal: oben rechts im Empfangsfeld – dort steht am seltensten Text, den man gerade liest
            ort = QPoint(int(pos[0]), int(pos[1])) if isinstance(pos, (list, tuple)) and len(pos) == 2 else \
                self.dekoder.mapToGlobal(QPoint(self.dekoder.width() - fe.width() - 14, 10))
            schirm = QApplication.screenAt(ort) or QApplication.primaryScreen()
            if schirm is not None:                          # nie außerhalb des Bildschirms aufgehen
                r = schirm.availableGeometry()
                ort.setX(max(r.left(), min(ort.x(), r.right() - fe.width() - 8)))
                ort.setY(max(r.top(), min(ort.y(), r.bottom() - fe.height() - 40)))
            fe.move(ort)
        fe.lautstaerke_setzen(self.k_ton.prozent)
        z = getattr(self, "_letzter_z", None) or {}
        fe.lage_setzen(z.get("tf_mitte"), self.k_ton.isChecked())
        fe.show()
        fe.raise_()

    def _filter_geaendert(self, an, breite, glatt):
        neu_an = an and not self.filter_an
        self.filter_an, self.filter_breite, self.filter_glatt = bool(an), int(breite), int(glatt)
        ton_dazu = neu_an and not self.k_ton.isChecked()
        if ton_dazu:
            # der Filter wirkt nur auf den Ton am PC – ohne TON wäre nichts davon zu hören
            self.k_ton.setChecked(True)
        self._filter_knopf()
        self.filter_wunsch.emit(self.filter_an, self.filter_breite, self.filter_glatt)
        if self.filter_fenster is not None:
            if ton_dazu:
                self.filter_fenster.hinweis("TON wurde mit eingeschaltet: der Filter wirkt auf den Ton am PC "
                                            "(Lautsprecher oder Kopfhörer am Rechner).")
            else:
                self.filter_fenster.lage_setzen(None if an else 0, self.k_ton.isChecked())

    def filter_zusatz(self):
        """Tonhöhe, Klarton, Angleichen und Störaustaster aus den Einstellungen."""
        e = self.e
        return {"tonhoehe": int(e.get("TonHoehe", 0) or 0), "klarton": int(e.get("TonKlarton", 0) or 0),
                "angleichen": bool(e.get("TonAngleichen", False)), "stoer": bool(e.get("TonStoer", False)),
                "empfindlich": max(0, min(3, int(e.get("DecoderEmpf", 1)))),
                "dec_breite": max(0, min(4, int(e.get("DecoderBreite", 2)))),
                "dec_glatt": max(0, min(3, int(e.get("DecoderGlatt", 0))))}

    def _filter_lautstaerke(self, prozent):
        self.k_ton.prozent = int(prozent)
        self.k_ton._beschriften()
        self.ton_wunsch.emit(self.k_ton.isChecked(), int(prozent))

    def _schrift_setzen(self):
        f = QFont()
        f.setFamilies(F.schriften()[1]) if hasattr(f, "setFamilies") else f.setFamily("Consolas")
        f.setPointSize(int(self.e["Schrift"]) + (4 if F.thema() == "messplatz" else 0))
        self.dekoder.setFont(f)
        if hasattr(self, "tx_text"):
            self.tx_text.setFont(f)
        if hasattr(self, "klartext"):
            k = QFont()
            k.setFamilies(F.schriften()[0]) if hasattr(k, "setFamilies") else k.setFamily("Segoe UI")
            k.setPointSize(max(10, int(self.e["Schrift"]) - 3))
            self.klartext.setFont(k)

    def _baender(self):
        """Bandknöpfe über die ganze Breite: Klick stellt das Funkgerät auf das Band und auf CW."""
        h = QHBoxLayout()
        h.setSpacing(2)
        self.band_knoepfe = {}
        self.band_jetzt = None
        for knopf, band, _von, _bis, _vorgabe in cwk_baender.BAENDER:
            k = BandKnopf(str(knopf))                      # nur die Zahl: 160, 80 … 2, 70 (Name und Frequenz im Tipp)
            k.setProperty("art", "band")
            k.setCheckable(True)
            k.setFocusPolicy(Qt.NoFocus)
            k.setFixedSize(33, 30)
            k.clicked.connect(lambda _=False, n=knopf: self._band_geklickt(n))
            self.band_knoepfe[knopf] = k
            h.addWidget(k, 0)
        baender = h
        # darunter der Suchlauf: läuft den CW-Bereich des Bandes ab und hält auf jeder Station
        h = QHBoxLayout()
        h.setSpacing(4)
        self.such_reihe = h
        self.k_such = QPushButton("SUCHLAUF")
        self.k_such.setCheckable(True)
        self.k_such.setToolTip("Suchlauf: das Funkgerät läuft den Telegrafie-Bereich des Bandes (10 m: 28.000–28.070 kHz)\n"
                               "von der jetzigen Frequenz aufwärts ab,\n"
                               "hält auf jeder CW-Station an und führt eine Liste (Knopf LISTE). Noch ein Klick: Stopp.\n"
                               "Der Suchlauf sendet nie – anrufen musst du selbst. Wer sendet oder am VFO dreht, hält ihn an.\n"
                               "Im Contest gilt damit die Klasse „Unlimited“ (wie mit MEHRFACH).")
        self.k_such.clicked.connect(lambda _=False: self.such_wunsch.emit())
        self.k_weiter = QPushButton("WEITER ▶")
        self.k_weiter.setToolTip("Suchlauf: von dieser Station aus weitersuchen (Alt+W)")
        self.k_weiter.setEnabled(False)
        self.k_weiter.clicked.connect(lambda _=False: self.such_weiter_wunsch.emit())
        self.k_such_liste = QPushButton("LISTE")
        self.k_such_liste.setToolTip("Suchlauf: die Liste der gefundenen Stationen zeigen – Klick auf eine Zeile\n"
                                     "stellt das Funkgerät auf diese Station. Dort wird auch gewählt, ob der Suchlauf\n"
                                     "auf Tastendruck oder von selbst (nach dem Rufzeichen) weiterläuft.")
        self.k_such_liste.clicked.connect(lambda _=False: self.such_liste_wunsch.emit())
        for k in (self.k_such, self.k_weiter, self.k_such_liste):
            k.setProperty("art", "chip")
            k.setFixedHeight(24)
            k.setFocusPolicy(Qt.NoFocus)
            k.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
            h.addWidget(k, 0)
        h.addStretch(1)
        self.baender_einrichten()
        return baender

    def _vfo_stelle(self, stelle):
        self.e["VfoStelle"] = int(stelle or 0)
        self.e.speichern()

    def _vfo_einstellung(self, name, an):
        d = dict(self.e.get("Drehregler") or {})
        d[name] = bool(an)
        self.e["Drehregler"] = d
        self.e.speichern()
        self._vfo_tasten()
        if name == "an":
            self.statusBar().showMessage("Drehregler als VFO: %s." % ("ein" if an else "aus"), 6000)

    def _vfo_tasten(self):
        """Welche Tasten des Drehreglers gelten: F13/F14/F15 immer (wenn er eingeschaltet ist), die Lautstärketasten
        nur auf Wunsch."""
        for kurz, medien in getattr(self, "_vfo_kurz", []):
            kurz.setEnabled(self.vfo.an and (self.vfo.medien or not medien))

    def suchlauf_anzeigen(self, d):
        """Zustand des Suchlaufs an den Knöpfen zeigen: SUCHLAUF grün, solange er läuft; WEITER nur, wenn er steht."""
        z = (d or {}).get("zustand", "aus")
        self.k_such.setChecked(z != "aus")
        self.k_weiter.setEnabled(z in ("steht", "halt", "pruefen"))

    def baender_einrichten(self):
        """Welche Bänder das Funkgerät hat und was in den Tipps steht (nach den Einstellungen neu)."""
        hat = cwk_baender.verfuegbar(self.e.get("Funkgeraet", ""))
        klasse = self.e.get("Lizenzklasse", "N")
        darf = cwk_bandplan.KLASSEN.get(klasse, cwk_bandplan.KLASSEN["N"])
        gemerkt = self.e.get("BandFrequenz") or {}
        for knopf, band, _von, _bis, _vorgabe in cwk_baender.BAENDER:
            k = self.band_knoepfe[knopf]
            name = cwk_baender.name(knopf)
            k.erlaubt_setzen(band in darf)
            if knopf not in hat:
                k.setEnabled(False)
                k.setToolTip("%s: hat das Funkgerät (%s) nicht." % (name, self.e.get("Funkgeraet", ""))
                             + ("\nGrüner Punkt: Klasse %s darf auf diesem Band senden." % klasse if band in darf else ""))
                continue
            k.setEnabled(True)
            hz = cwk_baender.ziel(knopf, gemerkt)
            t = "%s: %s in CW" % (name, cwk_bandplan._khz(hz / 1000.0))
            t += " (zuletzt benutzt)" if knopf in gemerkt and hz == int(gemerkt[knopf]) else ""
            if band not in darf:
                t += "\nNur Empfang – Klasse %s sendet hier nicht." % klasse
            else:
                t += "\nGrüner Punkt: Klasse %s darf auf diesem Band senden." % klasse
            k.setToolTip(t)

    def _band_geklickt(self, knopf):
        self._band_markieren(self.band_jetzt)      # grün wird es erst, wenn das Funkgerät dort ist
        self.band_wunsch.emit(knopf)

    def _band_markieren(self, knopf):
        for n, k in self.band_knoepfe.items():
            k.setChecked(n == knopf)

    def band_anzeigen(self, hz):
        knopf = cwk_baender.band_von(hz)
        if knopf != self.band_jetzt:
            self.band_jetzt = knopf
            self._band_markieren(knopf)

    def _oben(self):
        """Der Wasserfall über die ganze Breite. Bandknöpfe (self.baender_reihe), S-Meter (self.smeter_stapel) und die
        Frequenz zum Anklicken (self.vfo) entstehen hier und kommen in die Zeilen darüber."""
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(6)
        links = QVBoxLayout()
        links.setContentsMargins(0, 0, 0, 0)
        links.setSpacing(4)
        self.wasserfall = Wasserfall()
        self.wasserfall.ausrichtung_setzen(self.e.get("Wasserfall", "waagerecht") == "waagerecht")
        self.wasserfall.bereich_automatisch(self.e.get("WasserfallFilter", True))
        self.wasserfall.setMinimumHeight(84)
        self.wasserfall.pitchGewaehlt.connect(self.pitch_wunsch.emit)
        self.wasserfall.geschoben.connect(self.panorama_schieben.emit)
        # Wasserfall des Tons und Band-Spektrum des Funkgeräts liegen übereinander; der Knopf in der Ecke schaltet um
        self.panorama = cwk_panorama.Panorama()
        self.panorama.frequenzGewaehlt.connect(self.panorama_frequenz.emit)
        self.panorama.geschoben.connect(self.panorama_schieben.emit)
        # REF-Pegel des Scopes: Knopf oben links im Band-Spektrum (wandert mit ihm ins große Fenster)
        self.k_ref = RefKnopf(self.panorama)
        self.k_ref.move(6, 4)
        self.k_ref.auto = bool(self.e.get("RefAuto", False))
        self.k_ref.beschriften()
        self.k_ref.clicked.connect(self._ref_menue)
        self.k_ref.rad.connect(lambda d: self.ref_wunsch.emit(
            None if self.k_ref.wert is None else max(-20.0, min(20.0, self.k_ref.wert + d))))
        self.wf_stapel = QStackedWidget()
        self.wf_stapel.addWidget(self.wasserfall)
        self.wf_stapel.addWidget(self.panorama)
        self.k_pan = QPushButton("BAND", self.wf_stapel)
        self.k_pan.setProperty("art", "chip")
        self.k_pan.setFocusPolicy(Qt.NoFocus)
        self.k_pan.setCursor(Qt.PointingHandCursor)
        self.k_pan.setFixedSize(58, 22)
        self.k_pan.clicked.connect(self._panorama_umschalten)
        self.k_gross = QPushButton("GROSS", self.wf_stapel)
        self.k_gross.setProperty("art", "chip")
        self.k_gross.setFocusPolicy(Qt.NoFocus)
        self.k_gross.setCursor(Qt.PointingHandCursor)
        self.k_gross.setFixedSize(62, 22)
        self.k_gross.clicked.connect(self._band_gross)
        # Farben des Wasserfalls (Ton und Band): Knopf neben GROSS, die Wahl bleibt gespeichert
        self.k_farbe = QPushButton("FARBE", self.wf_stapel)
        self.k_farbe.setProperty("art", "chip")
        self.k_farbe.setFocusPolicy(Qt.NoFocus)
        self.k_farbe.setCursor(Qt.PointingHandCursor)
        self.k_farbe.setFixedSize(62, 22)
        self.k_farbe.setToolTip("Farben des Wasserfalls wählen – gilt für den Wasserfall des Tons und das Band-Spektrum.")
        self.k_farbe.clicked.connect(self._farbe_menue)
        # Ansicht des Band-Spektrums: NORMAL (Kurve) oder 3D (räumlich) – zwei Knöpfe links neben FARBE
        self.k_ansicht = {}
        for drei_d, text, tipp in ((False, "NORMAL", "Band-Spektrum normal: oben das Spektrum als Kurve, darunter der Wasserfall."),
                                   (True, "3D", "Band-Spektrum räumlich: die letzten Sekunden stehen hintereinander,\n"
                                                "die Signale laufen nach vorn in den Wasserfall.")):
            b = QPushButton(text, self.wf_stapel)
            b.setProperty("art", "chip")
            b.setCheckable(True)
            b.setFocusPolicy(Qt.NoFocus)
            b.setCursor(Qt.PointingHandCursor)
            b.setFixedSize(78 if not drei_d else 40, 22)
            b.setToolTip(tipp)
            b.clicked.connect(lambda _=False, d=drei_d: self.ansicht_setzen(d))
            self.k_ansicht[drei_d] = b
        self.ansicht_3d = False
        self.k_ansicht[False].setChecked(True)
        self.band_fenster = None                  # das Band-Spektrum in einem eigenen, großen Fenster (Knopf GROSS)
        self.wf_stapel.installEventFilter(self)
        self._pan_knopf_text()
        links.addWidget(self.wf_stapel, 1)
        self.baender_reihe = self._baender()
        h.addLayout(links, 1)
        self.smeter = cwk_messplatz.SMeterOrange() if F.thema() == "messplatz" else SMeter()
        self.smeter.setFixedWidth(SMETER_B)
        self.smeter.setFixedHeight(SMETER_H)
        spalte = QVBoxLayout()
        spalte.setContentsMargins(0, 0, 0, 0)
        spalte.setSpacing(4)
        # An der Stelle des S-Meters steht auf Wunsch (Leertaste oder Klick) die Anzeige zum Drehen der Antenne
        import cwk_peilen
        self.peil = cwk_peilen.Peilanzeige()
        self.peil.setMinimumHeight(80)
        self.peil.geklickt.connect(self.peilen_umschalten)
        self.smeter.geklickt.connect(self.peilen_umschalten)
        self.smeter_stapel = QStackedWidget()
        self.smeter_stapel.setFixedSize(SMETER_B, SMETER_H)
        self.smeter_stapel.addWidget(self.smeter)
        self.smeter_stapel.addWidget(self.peil)

        # … darunter die Frequenz zum Anklicken: der USB-Drehregler verstellt die gewählte Stelle (siehe cwk_vfo)
        dr = self.e.get("Drehregler") or {}
        self.vfo = cwk_vfo.FrequenzAnzeige(self.e.get("VfoStelle", 2), dr.get("an", True), dr.get("umkehren", False),
                                           dr.get("medien", False))
        self.vfo.setFixedSize(320, 58)
        self.vfo.schritt.connect(self.vfo_wunsch.emit)
        self.vfo.stelle_neu.connect(self._vfo_stelle)
        self.vfo.einstellung.connect(self._vfo_einstellung)
        self.vfo.hinweis.connect(lambda t: self.statusBar().showMessage(t, 6000))
        self.wasserfall.zielGewaehlt.connect(self._ziel_gewaehlt)
        return w

    def _rechts(self):
        """Rechte Spalte: die Gegenstation und die Karte „Decoder“. Das Gesendete (mit Fortschritt) und in der Übung
        Stufe und Übungslog entstehen hier als self.gesendet_teil und stehen in der mittleren Spalte."""
        w = QWidget()
        w.setMinimumWidth(306)
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)
        self.gesendet_teil = QWidget()
        gv = QVBoxLayout(self.gesendet_teil)
        gv.setContentsMargins(0, 0, 0, 0)
        gv.setSpacing(4)
        r = QHBoxLayout()
        titel = QLabel("GESENDET")
        titel.setObjectName("tafel_titel")
        titel.setToolTip("Was du sendest – grau: schon gegeben, rot: gerade, schwarz: kommt noch")
        r.addWidget(titel)
        self.tx_titel = titel
        r.addStretch(1)
        self.restzeit = QLabel("")
        self.restzeit.setStyleSheet("font-weight: bold;")
        r.addWidget(self.restzeit)
        gv.addLayout(r)
        self.tx_text = QTextBrowser()
        self.tx_text.setObjectName("dekoder")
        self.tx_text.setOpenLinks(False)
        self.tx_text.setMinimumHeight(40)
        self.tx_rollen = Mitlaufen(self.tx_text)
        self._schrift_setzen()
        gv.addWidget(self.tx_text, 1)
        # in der Übung: Stufe, Gebefehler, Störgeräusche – darunter das Übungslog (neueste Wertung oben)
        self.ueb_wahl = QWidget()
        uv = QVBoxLayout(self.ueb_wahl)
        uv.setContentsMargins(0, 0, 0, 0)
        uv.setSpacing(4)
        uw = QHBoxLayout()
        uw.setSpacing(8)
        uv.addLayout(uw)
        # zweite Zeile: der Ton vom Funkgerät als Hintergrund
        uf = QHBoxLayout()
        uf.setSpacing(8)
        uv.addLayout(uf)
        self.ueb_funk = QCheckBox("Funkgerät im Hintergrund")
        self._ueb_funk_tipp = ("Unter die Übung läuft leise der Ton, der gerade vom Funkgerät kommt – das Band, wie es wirklich ist.\n"
                               "Solange du gibst, schweigt er (wie am Funkgerät beim Senden). Nur zum Hören: Decoder und\n"
                               "Wasserfall bleiben bei der Übung. Wer den Ton des Funkgeräts schon anders am PC abspielt\n"
                               "(Windows „Abhören“), schaltet das dort aus – sonst ist er doppelt.")
        self.ueb_funk.setToolTip(self._ueb_funk_tipp)
        self.ueb_funk_laut = QSpinBox()
        self.ueb_funk_laut.setRange(10, 200)
        self.ueb_funk_laut.setSingleStep(10)
        self.ueb_funk_laut.setSuffix(" %")
        self.ueb_funk_laut.setToolTip("Lautstärke des Funkgeräts unter der Übung (100 % = so laut, wie es ankommt).")
        uf.addWidget(self.ueb_funk)
        uf.addWidget(self.ueb_funk_laut)
        uf.addStretch(1)
        self.ueb_funk.toggled.connect(lambda _=False: self._ueben_funk_geaendert())
        self.ueb_funk_laut.valueChanged.connect(lambda _=0: self._ueben_funk_geaendert())
        self.ueb_stufe = QComboBox()
        for name, wert in (("Leicht", "leicht"), ("Normal", "normal"), ("Sehr real", "real")):
            self.ueb_stufe.addItem(name, wert)
        self.ueb_stufe.setToolTip("Leicht: nichts geht schief.\nNormal: ab und zu wirst du nicht verstanden oder verstehst nicht.\n"
                                  "Sehr real: viel mehr Störungen – dein Rufzeichen kommt falsch oder lückenhaft zurück, "
                                  "Stationen brechen ab,\ndu musst öfter nachfragen.")
        self.ueb_gebe = QCheckBox("Gebefehler")
        self.ueb_gebe.setToolTip("Ab und zu geht dein eigenes Rufzeichen oder deine Nummer fehlerhaft hinaus (ein paar Punkte zu "
                                 "viel, ein Zeichen daneben).\nDie Station fragt mit dem zurück, was sie gehört hat – du gibst es "
                                 "noch einmal. Nur in der Übung, nicht auf Stufe „Leicht“.")
        self.ueb_stoer = QCheckBox("Störgeräusche")
        self.ueb_stoer.setToolTip("Im Hintergrund wie auf dem Band: mehr Rauschen, Knacken, leise Stationen daneben.\n"
                                  "Nicht auf Stufe „Leicht“.")
        for x in (self.ueb_stufe, self.ueb_gebe, self.ueb_stoer):
            uw.addWidget(x)
        uw.addStretch(1)
        self.ueb_stufe.currentIndexChanged.connect(lambda _=0: self._ueben_wahl_geaendert())
        self.ueb_gebe.toggled.connect(lambda _=False: self._ueben_wahl_geaendert())
        self.ueb_stoer.toggled.connect(lambda _=False: self._ueben_wahl_geaendert())
        self.ueb_wahl.hide()
        gv.addWidget(self.ueb_wahl)
        self.ueb_log_feld = QTextBrowser()
        self.ueb_log_feld.setObjectName("dekoder")
        self.ueb_log_feld.setOpenLinks(False)
        self.ueb_log_feld.hide()
        self._ueb_log = []
        gv.addWidget(self.ueb_log_feld, 1)
        self.tafel = StationTafel()
        self.tafel.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.tafel.uebernehmen.connect(self.call_uebernehmen)
        self.tafel.schon_pruefer = self._schon_gearbeitet
        self.tafel.abgleich_pruefer = self._rufzeichen_abgleich
        self.rbn_quelle = None                # Funktion() → RBN-Stationen [(Rufzeichen, Skimmer, kHz, Zeit)]
        self.signal_quelle = None             # Funktion(gelesen, [Rufzeichen]) → {Rufzeichen: Übereinstimmung mit dem Signal}
        self.logcalls_quelle = None           # Funktion() → Rufzeichen im Logbuch (frozenset)
        self.qrz = cwk_qrz.Qrz(self.e, "CW-Konsole %s" % VERSION)
        self.qrz.daten.connect(self._qrz_da)
        v.insertWidget(0, self.tafel)
        v.insertWidget(1, self._geraet_karte())
        v.addStretch(1)
        return w

    def _geraet_karte(self):
        """Karte „Decoder“: REACQUIRE, die Filterkurve, die drei Regler des Decoders (Empfindlichkeit, Breite,
        Glätte – dieselben wie im Fenster FILTER), die Schalter im Raster und darunter die Kacheln Lock, Tonhöhe
        und AFC. (Zustand, BK-IN, SWR und Keyer stehen unter der Stationsliste.)"""
        k = QFrame()
        k.setObjectName("tafel")
        v = QVBoxLayout(k)
        v.setContentsMargins(8, 6, 8, 8)
        v.setSpacing(5)
        kopf = QHBoxLayout()
        t = QLabel("DECODER")
        t.setObjectName("tafel_titel")
        kopf.addWidget(t)
        kopf.addStretch(1)
        self.k_reacq.setProperty("art", "chip")
        self.k_reacq.setFixedHeight(24)
        kopf.addWidget(self.k_reacq)
        v.addLayout(kopf)
        self.filterkurve = FilterKurve()
        v.addWidget(self.filterkurve)
        self.dec_regler = {}
        g = QGridLayout()
        g.setContentsMargins(0, 0, 0, 0)
        g.setHorizontalSpacing(8)
        g.setVerticalSpacing(2)
        z = self.filter_zusatz()
        for zeile, (schluessel, name, namen, tipp) in enumerate((
                ("empfindlich", "Empfindlichkeit", EMPF_KURZ, "Wie leise Signale der Decoder noch als Zeichen wertet."),
                ("dec_breite", "Breite", BREITE_KURZ, "Breite des Decoder-Filters: schmal trennt besser, breit folgt schnellem Geben."),
                ("dec_glatt", "Glätte", GLATT_KURZ, "Glättet das Signal vor dem Decoder: hilft bei Knistern und flatterndem Signal."))):
            lab = QLabel(name)
            reg = QSlider(Qt.Horizontal)
            reg.setRange(0, len(namen) - 1)
            reg.setPageStep(1)
            reg.setValue(max(0, min(len(namen) - 1, int(z.get(schluessel, 0)))))
            reg.setToolTip(tipp)
            wert = QLabel(namen[reg.value()])
            wert.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            wert.setMinimumWidth(70)
            wert.setStyleSheet("color: %s;" % F.f("eigenes"))
            reg.valueChanged.connect(lambda _w, s_=schluessel: self._dec_regler_bewegt(s_))
            g.addWidget(lab, zeile, 0)
            g.addWidget(reg, zeile, 1)
            g.addWidget(wert, zeile, 2)
            self.dec_regler[schluessel] = (reg, wert, namen)
        g.setColumnStretch(1, 1)
        v.addLayout(g)
        self.zusatz_wunsch.connect(self._dec_regler_zeigen)
        raster = QGridLayout()
        raster.setContentsMargins(0, 2, 0, 0)
        raster.setSpacing(4)
        for i, b in enumerate((self.k_auto, self.k_mehr, self.k_berichtigen, self.k_mitschnitt, self.k_ton, self.k_filter)):
            b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            b.setProperty("art", "schalter")
            b.setProperty("klein", True)
            raster.addWidget(b, i // 3, i % 3)
        v.addLayout(raster)
        g = QGridLayout()
        g.setContentsMargins(0, 2, 0, 0)
        g.setHorizontalSpacing(4)
        g.setVerticalSpacing(4)
        for i, kachel in enumerate((self.k_lock, self.k_pitch, self.k_afc)):
            g.addWidget(kachel, 0, i)
        for kachel in (self.k_lock, self.k_pitch, self.k_afc, self.k_zustand, self.k_bk, self.k_swr, self.k_keyer):
            kachel.setProperty("klein", True)
            kachel.setMinimumWidth(70)
            kachel.setFixedHeight(52 if F.thema() == "messplatz" else 42)
        v.addLayout(g)
        self._kurve_uhr = QTimer(self)
        self._kurve_uhr.timeout.connect(self._filterkurve_zeigen)
        self._kurve_uhr.start(200)
        return k

    def _dec_regler_bewegt(self, schluessel):
        """Regler in der Karte „Decoder“: wirkt wie derselbe Regler im Fenster FILTER."""
        reg, wert, namen = self.dec_regler[schluessel]
        wert.setText(cwk_sprache.t(namen[reg.value()]))
        z = self.filter_zusatz()
        if int(z.get(schluessel, -1)) == reg.value():
            return
        z[schluessel] = reg.value()
        self.zusatz_wunsch.emit(z)
        fe = getattr(self, "filter_fenster", None)           # das offene Fenster FILTER zeigt denselben Wert
        r_ = {"empfindlich": "r_empf", "dec_breite": "r_dbreite", "dec_glatt": "r_dglatt"}[schluessel]
        if fe is not None and hasattr(fe, r_):
            getattr(fe, r_).blockSignals(True)
            getattr(fe, r_).setValue(reg.value())
            getattr(fe, r_).blockSignals(False)
            if hasattr(fe, "_zeigen"):
                try:
                    fe._zeigen()
                except Exception:
                    pass

    def _dec_regler_zeigen(self, z):
        """Die Regler der Karte folgen dem, was im Fenster FILTER eingestellt wird."""
        for schluessel, (reg, wert, namen) in getattr(self, "dec_regler", {}).items():
            if schluessel in z and int(z[schluessel]) != reg.value():
                reg.blockSignals(True)
                reg.setValue(max(0, min(len(namen) - 1, int(z[schluessel]))))
                reg.blockSignals(False)
                wert.setText(cwk_sprache.t(namen[reg.value()]))

    def _filterkurve_zeigen(self):
        if not self.filterkurve.isVisible():
            return
        wf = self.wasserfall
        lang = getattr(wf, "lang", None)
        db = None
        if lang is not None:
            try:
                import numpy as np
                db = 10.0 * np.log10(np.asarray(lang, dtype=float) + 1e-12)
            except Exception:
                db = None
        self.filterkurve.setzen(db, cwk_wasserfall.RATE / float(wf.NFFT), wf.pitch, wf.dec_hz,
                                self.k_lock.w.text() == "LOCK", self.k_afc.w.text() != "AUS")

    # ---------- Senden ----------
    def _sendebereich(self):
        w = QFrame()
        w.setObjectName("tafel")
        v = QVBoxLayout(w)
        v.setContentsMargins(10, 8, 10, 8)
        v.setSpacing(6)
        if F.thema() == "messplatz":
            # Im Messplatz sitzen die Felder des QSOs und ihre Knöpfe in einer eigenen Tafel „Logbuch“
            self.logbuch_widget = QWidget()
            qso_ziel = QVBoxLayout(self.logbuch_widget)
            qso_ziel.setContentsMargins(0, 0, 0, 0)
            qso_ziel.setSpacing(8)
        else:
            qso_ziel = v
        # Vorschau: so geht der Text hinaus (Deutsch → CW umgesetzt, Platzhalter eingesetzt, Unbekanntes markiert)
        r0 = QHBoxLayout()
        self.vorschau = QLabel()
        self.vorschau.setObjectName("vorschau")
        self.vorschau.setTextFormat(Qt.RichText)
        self.vorschau.setTextInteractionFlags(Qt.LinksAccessibleByMouse)   # roter Vorschlag: anklicken = übernehmen
        self.vorschau.setFocusPolicy(Qt.NoFocus)
        self.vorschau.linkActivated.connect(self._vorschau_link)
        self.vorschau.setMinimumHeight(32)
        self.vorschau.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        r0.addWidget(self.vorschau, 1)
        self.k_klartext = QPushButton("KLARTEXT → CW")
        self.k_klartext.setCheckable(True)
        self.k_klartext.setChecked(bool(self.e.get("Klartext", True)))
        self.k_klartext.setMinimumWidth(170)
        self.k_klartext.setToolTip("Ein: Klartext, den du tippst, wird in CW-Abkürzungen umgesetzt\n"
                                   "(„Hallo Peter, wie ist mein Rapport?“ → „HI PETER HW RST?“).\n"
                                   "CW, das du selbst tippst, bleibt so. Aus: du schreibst selbst in CW-Abkürzungen – nur Großbuchstaben.")
        self.k_klartext.toggled.connect(self._klartext_schalter)
        r0.addWidget(self.k_klartext)

        v.addLayout(r0)
        r1 = QHBoxLayout()
        self.eingabe = Eingabefeld()
        self.eingabe.setObjectName("eingabe")
        self.eingabe.returnPressed.connect(self._senden)
        # beim Tippen mitsenden (Haken „sofort senden“): was vom Feld schon hinausgegeben ist
        self.tipp_pruefer = None              # Funktion(text) → angenommen? (ohne: Signal tipp_wunsch)
        self._tipp_text, self._tipp_sperre, self._tipp_offen = "", False, False
        self._tipp_uhr = QTimer(self)
        self._tipp_uhr.setSingleShot(True)
        self._tipp_uhr.timeout.connect(self._tipp_aufraeumen)
        self.eingabe.textChanged.connect(self._tipp_feld)
        self.eingabe.textEdited.connect(self._tipp_getippt)
        self.stop_wunsch.connect(self._tipp_abbruch)
        # Wortvorschläge beim Tippen: bekannte Wendungen des Übersetzers (↓ wählt, Enter oder Tab übernimmt)
        self.vs_fenster = VorschlagFenster(self.eingabe)
        self.vs_fenster.gewaehlt.connect(self._vorschlag_nehmen)
        self.vs_liste = {}
        self.eingabe.textEdited.connect(self._vorschlag_zeigen)
        self.eingabe.textChanged.connect(self._vorschau)
        r1.addWidget(self.eingabe, 1)
        self.k_senden = QPushButton("SENDEN")
        self.k_senden.setProperty("art", "gruen")
        self.k_senden.setMinimumWidth(120)
        self.k_senden.clicked.connect(self._senden)
        self.k_stop = QPushButton("STOP")
        self.k_stop.setProperty("art", "rot")
        self.k_stop.setMinimumWidth(110)
        self.k_stop.setToolTip("Senden sofort abbrechen (Esc)")
        self.k_stop.clicked.connect(self.stop_wunsch.emit)
        r1.addWidget(self.k_senden)
        r1.addWidget(self.k_stop)
        # Automatisch CQ (F12, nur im Betrieb CONTEST): CQ wiederholen, bis jemand antwortet – das QSO führt man selbst
        self.k_autocq = QPushButton()
        self.k_autocq.setCheckable(True)
        self.k_autocq.setObjectName("autocq")
        farbe, flaeche, gedrueckt = self.CONTEST_FARBE["cq"]
        self.k_autocq.setStyleSheet("QPushButton { color: %s; background: %s; border: 1px solid %s; border-radius: 6px; "
                                    "padding: 4px 7px; font-weight: bold; } QPushButton:hover { background: %s; } "
                                    "QPushButton:checked { color: #ffffff; background: %s; }" % (farbe, flaeche, farbe, gedrueckt, farbe))
        self.k_autocq.clicked.connect(lambda an: self.autocq_umschalten(bool(an)))
        self.k_autocq.installEventFilter(self)              # Mausrad: Pause zwischen den CQ
        self.k_autocq.hide()
        r1.addWidget(self.k_autocq)
        self.autocq_an = False
        self._autocq_uhr = QTimer(self)
        self._autocq_uhr.setInterval(200)
        self._autocq_uhr.timeout.connect(self._autocq_takt)
        self.stop_wunsch.connect(lambda: self.autocq_aus("STOP"))
        # Automatisch anrufen (Umschalt+F4): eine Station, die CQ ruft – nach jedem ihrer CQ das eigene Rufzeichen
        self.k_autoruf = QPushButton()
        self.k_autoruf.setCheckable(True)
        self.k_autoruf.setObjectName("autoruf")
        farbe, flaeche, gedrueckt = self.CONTEST_FARBE["ruf"]
        self.k_autoruf.setStyleSheet("QPushButton { color: %s; background: %s; border: 1px solid %s; border-radius: 6px; "
                                     "padding: 4px 7px; font-weight: bold; } QPushButton:hover { background: %s; } "
                                     "QPushButton:checked { color: #ffffff; background: %s; }" % (farbe, flaeche, farbe, gedrueckt, farbe))
        self.k_autoruf.clicked.connect(lambda an: self.autoruf_umschalten(bool(an)))
        self.k_autoruf.hide()
        r1.addWidget(self.k_autoruf)
        self.autoruf_an = False
        self._autoruf_uhr = QTimer(self)
        self._autoruf_uhr.setInterval(200)
        self._autoruf_uhr.timeout.connect(self._autoruf_takt)
        self.stop_wunsch.connect(lambda: self.autoruf_aus("STOP"))
        self.eingabereihe = Umbruchreihe()    # im Betrieb CONTEST stehen hier AUTO-CQ, AUTO-RUF und die eigenen Texte
        r1.removeWidget(self.k_autocq)
        r1.removeWidget(self.k_autoruf)
        self.eingabereihe.addWidget(self.k_autocq)
        self.eingabereihe.addWidget(self.k_autoruf)
        v.addLayout(r1)
        v.addLayout(self.eingabereihe)
        self.dupe_pruefer = None              # Funktion(call) → früherer Logeintrag im Contest oder None
        self.gearbeitet_pruefer = None        # Funktion(call) → alle früheren QSOs mit diesem Rufzeichen (Logbuch)
        self._eingabe_hinweis()
        self._contest_felder()
        self.bausteinreihe = Umbruchreihe()
        v.addLayout(self.bausteinreihe)
        self._bausteine_knoepfe()
        r3 = Sammelreihe() if F.thema() == "messplatz" else QHBoxLayout()
        self.f_call = self._feld(r3, "CALL", 130)
        self.f_rst_s = self._feld(r3, "RST ges.", 60, "599")
        self.f_rst_r = self._feld(r3, "RST empf.", 60, "599")
        self.f_name = self._feld(r3, "NAME", 120)
        self.f_qth = self._feld(r3, "QTH", 150)
        self.f_call.textChanged.connect(self._call_feld)
        self.f_call.textChanged.connect(self._contest_call_neu)
        self.f_call.textChanged.connect(self._austausch_pruefen)       # anderes Rufzeichen: anderer gültiger Austausch
        self.f_call.textEdited.connect(lambda _t: setattr(self, "_call_auto", False))
        for feld in (self.f_call, self.f_rst_s, self.f_name, self.f_qth):
            feld.textChanged.connect(self._vorschau)
        self._vorschau()
        self.f_call.setToolTip("Rufzeichen der Gegenstation = Zielstation (im Empfang und im Wasserfall magenta)")
        # RST selbst ermitteln: gesendeten aus dem Signal der Gegenstation, empfangenen aus ihrem Text.
        # Wer selbst etwas einträgt, behält es bis zum nächsten QSO.
        self.rst = cwk_text.RstSchaetzer()
        self.rst_s_hand = self.rst_r_hand = False
        self.f_rst_s.textEdited.connect(lambda _: setattr(self, "rst_s_hand", True))
        self.f_rst_r.textEdited.connect(lambda _: setattr(self, "rst_r_hand", True))
        self.f_rst_s.setToolTip("RST für die Gegenstation – ermittelt das Programm selbst aus ihrem Signal\n"
                                "(S-Meter und Abstand zum Rauschen). Selbst eintippen überschreibt es bis zum nächsten QSO.")
        self.f_rst_r.setToolTip("RST, den dir die Gegenstation gibt – wird aus ihrem Text übernommen („UR RST 579“,\n"
                                "„UR 5NN“, „DN9REH 5NN 123“). Selbst eintippen überschreibt es bis zum nächsten QSO.")
        r3.addStretch(1)
        if F.thema() == "messplatz":
            self._logbuch_felder = r3
        else:
            qso_ziel.addLayout(r3)           # die Felder des QSOs in einer Zeile, die Knöpfe dazu in der nächsten
        r3 = Sammelreihe() if F.thema() == "messplatz" else QHBoxLayout()
        self.k_neu = QPushButton("Neues QSO")
        self.k_neu.setToolTip("QSO-Felder leeren")
        self.k_neu.clicked.connect(self.qso_leeren)
        self.k_loggen = QPushButton("LOGGEN")
        self.k_loggen.setProperty("art", "gruen")
        self.k_loggen.clicked.connect(self._loggen)
        r3.addWidget(self.k_neu)
        r3.addWidget(self.k_loggen)
        r3.addSpacing(8)
        self.auto_aktiv = False
        self.k_auto_qso = QPushButton("SEMI-QSO")
        self.k_auto_qso.setMinimumWidth(130)
        self.k_auto_qso.setProperty("art", "gruen")
        self.k_auto_qso.setToolTip(
            "SEMI-QSO: Feld CALL leer = CQ rufen (höchstens 3×). Antwortet jemand, steht sein Rufzeichen im Feld\n"
            "CALL – mit Enter oder diesem Knopf bestätigen, dann läuft das QSO mit Rapport und Verabschiedung\n"
            "von selbst und wird nach der Verabschiedung ins Logbuch eingetragen.\n"
            "Steht ein Rufzeichen im Feld CALL, wird diese Station angerufen.\n"
            "Contest: Enter = Rapport mit laufender Nummer, Enter = TU und loggen.\n"
            "STOP oder Esc bricht ab. Texte: Einstellungen → QSO-Baukasten.")
        self.k_auto_qso.clicked.connect(self.autoqso_wunsch.emit)
        # Sprache der QSO-Texte und Betrieb (QSO oder Contest) – je ein Knopf zum Umschalten
        self.auto_sprache, self.auto_betrieb = "de", "qso"
        self.k_sprache = QPushButton("TEXTE: DE")
        self.k_sprache.setMinimumWidth(100)
        self.k_sprache.clicked.connect(lambda: self.autoqso_art_wunsch.emit(
            self.auto_betrieb, "en" if self.auto_sprache == "de" else "de"))
        self.k_betrieb = QPushButton("QSO")
        self.k_betrieb.setMinimumWidth(150)
        self.k_betrieb.clicked.connect(lambda: self.autoqso_art_wunsch.emit(
            "contest" if self.auto_betrieb == "qso" else "qso", self.auto_sprache))
        self.auto_nr = QLabel("")
        self.auto_nr.setToolTip("Laufende Nummer, die im Contest als nächstes gegeben wird")
        r3.addWidget(self.k_auto_qso)
        r3.addWidget(self.k_sprache)
        r3.addWidget(self.k_betrieb)
        r3.addWidget(self.auto_nr)
        if F.thema() == "messplatz":
            self._logbuch_raster(qso_ziel, self._logbuch_felder.w, r3.w)
        else:
            qso_ziel.addLayout(r3)
        return w

    def _logbuch_raster(self, ziel, felder, knoepfe):
        """Tafel „Logbuch“ im Messplatz: vier feste Zeilen – Rufzeichen und Rapporte, Name und Ort,
        die Knöpfe des QSOs, Sprache und Betrieb."""
        g = QGridLayout()
        g.setContentsMargins(0, 0, 0, 0)
        g.setHorizontalSpacing(6)
        g.setVerticalSpacing(5)
        lab = felder[0::2]
        ed = felder[1::2]
        ort = [(0, 0), (0, 2), (0, 4), (1, 0), (1, 2)]
        for i, (l, e) in enumerate(zip(lab, ed)):
            r, c = ort[i]
            e.setMinimumWidth(52 if i in (1, 2) else 90)
            e.setMaximumWidth(16777215)
            e.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            g.addWidget(l, r, c)
            g.addWidget(e, r, c + 1) if i != 4 else g.addWidget(e, r, c + 1, 1, 3)
        g.setColumnStretch(1, 3)
        g.setColumnStretch(3, 1)
        g.setColumnStretch(5, 1)
        for i, x in enumerate(knoepfe):
            x.setMinimumWidth(80)
            x.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            g.addWidget(x, 2 + i // 3, (i % 3) * 2, 1, 2)
        ziel.addLayout(g)

    def _feld(self, lay, titel, breite, wert=""):
        l = QLabel(titel)
        l.setStyleSheet("color: %s; font-weight: bold;" % F.f("text_mut"))
        lay.addWidget(l)
        le = QLineEdit(wert)
        le.setFixedWidth(breite)
        lay.addWidget(le)
        lay.addSpacing(8)
        return le

    # Contest-Tasten in der Reihenfolge, in der man sie drückt: (Name, Text, Hilfe, Gruppe, Schritt).
    # Gruppe "cq": du rufst selbst CQ (blau, Schritte 1–3) · "ruf": du rufst eine Station an (orange, Schritte 1–2)
    CONTEST_TASTEN = [("CQ TEST", "cq", "du rufst CQ", "cq", 1),
                      ("Call 5NN Nr", "rapport", "Rapport und Nummer an den Anrufer – sein Rufzeichen aus dem Feld CALL", "cq", 2),
                      ("TU", "tu", "QSO beenden und gleich weiter CQ", "cq", 3),
                      ("Ruf", "sp_anruf", "eine Station anrufen: nur das eigene Rufzeichen", "ruf", 1),
                      ("TU 5NN Nr", "sp_rapport", "Rapport und Nummer an die Station, die du angerufen hast", "ruf", 2),
                      ("Nr?", "NR?", "Austausch noch einmal erbitten: „NR?“ – an USA, Kanada und Mexiko „QTH?“ (sie geben Staat oder Provinz)", "", 0),
                      ("Bitte wdh.", "AGN", "bitte alles noch einmal", "", 0),
                      ("QRL?", "QRL?", "fragen, ob die Frequenz frei ist – vor dem ersten CQ, bis zu dreimal, dazwischen hören", "", 0)]
    CONTEST_FARBE = {"cq": ("#1f5fbf", "#e3edfb", "#cfe0f8"), "ruf": ("#b4531d", "#fbeadf", "#f6d9c6")}   # Schrift/Rand, Fläche, gedrückt
    CONTEST_FARBE_DUNKEL = {"cq": ("#5fb4ff", "#0f2a47", "#17406b"), "ruf": ("#ffa040", "#3a220c", "#5a3512")}
    CONTEST_TITEL = {"cq": "ICH RUFE CQ", "ruf": "ICH RUFE AN"}
    # drei Knöpfe für eigenen Text (Einstellungen → Eigene Texte): gehören zu keinem Ablauf, darum rosa
    EIGEN_FARBE = ("#a61e63", "#fde3ee", "#f8c9de")          # Schrift/Rand, Fläche, gedrückt
    EIGEN_FARBE_DUNKEL = ("#ff8cc6", "#3a1428", "#5a1f3d")
    EIGEN_ANZAHL = 3

    def eigene_texte(self):
        """Die eigenen Texte der rosa Knöpfe: immer drei Einträge {"name", "text"} (leer: noch nicht belegt)."""
        roh = self.e.get("EigeneTexte") or []
        out = []
        for j in range(self.EIGEN_ANZAHL):
            x = roh[j] if j < len(roh) and isinstance(roh[j], dict) else {}
            out.append({"name": str(x.get("name") or "").strip(), "text": str(x.get("text") or "").strip()})
        return out

    def _eigene_knoepfe(self, ab, reihe):
        """Die rosa Knöpfe setzen. ab: Nummer der ersten F-Taste (F9 nach acht Tasten). reihe: im Betrieb QSO die
        Tastenreihe (rechts neben den Bausteinen); im Betrieb CONTEST ist sie voll – dort stehen die drei in der
        Zeile des Eingabefelds, rechts neben STOP."""
        farbe, flaeche, gedrueckt = self.EIGEN_FARBE
        sofort = bool(self.e.get("SofortSenden", True))
        self.eigen_knopf = []
        for j, t in enumerate(self.eigene_texte()):
            nr = ab + j
            taste = "F%d" % nr if nr <= 12 else ""
            k = QPushButton(("%s  %s" % (taste, t["name"] or "Text %d" % (j + 1))).strip())
            k.setProperty("art", "baustein")
            k.setObjectName("eigen%d" % (j + 1))
            k.setStyleSheet("QPushButton { color: %s; background: %s; border: 1px solid %s; border-radius: 6px; "
                            "padding: 4px %dpx; font-weight: bold; } QPushButton:hover { background: %s; } "
                            "QPushButton:pressed { background: %s; }" % (farbe, flaeche, farbe, 7, gedrueckt, gedrueckt))
            if t["text"]:
                k.setToolTip("%s\n\nEigener Text %d – zu ändern unter Einstellungen → Eigene Texte.\n%s" % (
                    t["text"], j + 1, ("Klick%s: senden · Umschalt+Klick: ins Eingabefeld" % (" oder " + taste if taste else "")
                                       if sofort else "Klick%s: ins Eingabefeld, Enter sendet" % (" oder " + taste if taste else ""))))
            else:
                k.setToolTip("Eigener Text %d – noch leer.\nKlick öffnet die Einstellungen (Reiter „Eigene Texte“): "
                             "dort Namen und Text eintragen." % (j + 1))
            k.clicked.connect(lambda _=False, j=j: self.eigener_text(j, QApplication.keyboardModifiers() & Qt.ShiftModifier))
            reihe.addWidget(k)
            self.eigen_knopf.append(k)

    def eigener_text(self, j, nur_einfuegen=False):
        """Rosa Knopf j (0 … 2): den eigenen Text senden – oder, mit Umschalt bzw. ohne „sofort“, ins Eingabefeld."""
        if self.auf_funken():
            return
        if not (0 <= j < self.EIGEN_ANZAHL):
            return
        t = self.eigene_texte()[j]
        if not t["text"]:
            self.einst_reiter = "Eigene Texte"        # die Einstellungen gehen gleich mit diesem Reiter auf
            self.einstellungen_wunsch.emit()
            return
        text = cwk_klartext.gross(cwk_bausteine.einsetzen(t["text"], self.werte()))
        fehlt = cwk_bausteine.fehlende(text)
        if nur_einfuegen or not self.e.get("SofortSenden", True) or fehlt:
            self.eingabe.setText(text)
            self.eingabe.setFocus()
            if fehlt:
                self.statusBar().showMessage("Noch leer: %s – bitte ausfüllen, dann Enter." % ", ".join(fehlt), 8000)
            return
        self._hand_senden(text)

    def _contest_felder(self):
        """Feld für den empfangenen Austausch, Knopf LOG und die laufende Nummer – stehen im Betrieb CONTEST in der
        Tastenreihe."""
        self.l_austausch = QLabel("EMPF.")
        self.l_austausch.setStyleSheet("color: %s; font-weight: bold;" % F.f("text_mut"))
        self.f_austausch = QLineEdit()
        self.f_austausch.setFixedWidth(80)
        self._austausch_tipp = ("Was die Gegenstation nach dem 5NN gibt – im ARRL-10-m-Contest Staat oder Provinz (CT, ON,\n"
                                "JAL …) bei USA, Kanada und Mexiko, sonst die laufende Nummer; im 9A DX Contest die ITU-Zone\n"
                                "bzw. der Bezirk (welcher Contest: Einstellungen → QSO-Baukasten). Enter in diesem Feld loggt\n"
                                "das QSO. Rot: kein gültiger Austausch für diese Station – nachfragen oder berichtigen.")
        self.f_austausch.setToolTip(self._austausch_tipp)
        self.f_austausch.returnPressed.connect(self._contest_log)
        self.f_austausch.textEdited.connect(self._austausch_getippt)
        self.f_austausch.textChanged.connect(lambda _t: self._contest_lage())
        self.f_austausch.textChanged.connect(self._austausch_pruefen)
        self.k_contest_log = QPushButton("LOG")
        self.k_contest_log.setProperty("art", "gruen")
        self.k_contest_log.setToolTip("QSO ins Logbuch (Rufzeichen aus CALL, 5NN, eigene Nummer, empfangener Austausch),\n"
                                      "Nummer weiterzählen, Felder leeren.\n"
                                      "Nötig ist der Knopf selten: ein vollständiges QSO kommt von selbst ins Logbuch.")
        self.k_contest_log.clicked.connect(self._contest_log)
        self.contest_nr = QLabel("")
        self.contest_nr.setStyleSheet("font-weight: bold;")
        self.contest_nr.setToolTip("Laufende Nummer, die als nächstes gegeben wird (ändern: Einstellungen → QSO-Baukasten)")
        self.k_contest_reset = QPushButton("RESET")
        self.k_contest_reset.setToolTip("QSO abbrechen (Station weg, keine Antwort mehr): Rufzeichen und Austausch leeren,\n"
                                        "nichts blinkt mehr, nichts wird geloggt, die Nummer bleibt. Danach F1 (CQ) oder weiterdrehen.")
        self.k_contest_reset.clicked.connect(self.contest_reset)
        self._contest_fest = (self.l_austausch, self.f_austausch, self.k_contest_log, self.k_contest_reset)   # Nummer: im Knopf CONTEST
        for w in self._contest_fest + (self.contest_nr,):
            w.hide()
        self._contest_nr_zeigen()

    # Die Tasten des Ablaufs. Welche als nächste dran ist (blinkt rot), entscheidet _contest_lage() – erst wenn die
    # Gegenstation ihren Teil gegeben hat und ihr Austausch gelesen ist.
    CONTEST_STUFEN = ("cq", "rapport", "tu", "sp_anruf", "sp_rapport")
    CONTEST_RUHE_S = 2.5          # so lange nichts Neues gelesen: die Gegenstation ist mit ihrer Aussendung fertig
    CONTEST_STILLE_S = 6.0        # so lange gar keine Antwort: noch einmal geben
    CONTEST_LOG_S = 4.0           # Anruf-Ablauf: so lange nach dem eigenen Rapport keine Nachfrage – das QSO ist fertig
    CONTEST_LOG_MAX_S = 8.0       # … und spätestens dann, auch wenn auf der Frequenz ununterbrochen weitergegeben wird
    BLINK_STIL = ("QPushButton { color: white; background: #c62828; border: 1px solid #8e0000; border-radius: 6px; "
                  "padding: 4px 10px; font-weight: bold; }")

    def _contest_weiter(self, art):
        """Den Knopf, der als nächster dran ist, rot blinken lassen (art None: nichts blinkt)."""
        if not hasattr(self, "_blink_uhr"):
            self._blink_uhr = QTimer(self)
            self._blink_uhr.setInterval(450)
            self._blink_uhr.timeout.connect(self._contest_blinken)
            self._blink_an = False
        alt = getattr(self, "_contest_naechst", None)
        if alt and alt in getattr(self, "contest_knopf", {}):
            k, stil = self.contest_knopf[alt]
            k.setStyleSheet(stil)
        self._contest_naechst = art if art in getattr(self, "contest_knopf", {}) else None
        self._blink_an = False
        if self._contest_naechst:
            self._contest_blinken()
            self._blink_uhr.start()
        else:
            self._blink_uhr.stop()
        if getattr(self, "ueben_an", False):
            self._vorschau()                          # Übung: „Senden: F…“ über dem Eingabefeld

    def _contest_blinken(self):
        art = getattr(self, "_contest_naechst", None)
        if not art or art not in self.contest_knopf:
            return
        k, stil = self.contest_knopf[art]
        self._blink_an = not self._blink_an
        k.setStyleSheet(self.BLINK_STIL if self._blink_an else stil)

    def _contest_schritt(self, art):
        """Eine Contest-Taste wurde gedrückt. „Nr?“ und „Bitte wdh.“ ändern die Stelle im Ablauf nicht."""
        jetzt = time.time()
        self._tx_ende_zeit = jetzt                    # ab jetzt gebe ich selbst: „keine Antwort“ gilt erst danach wieder
        if art in self.CONTEST_STUFEN:
            # Ab jetzt zählt nur, was nach dieser Aussendung kommt. (Sonst gälte ein „TU“, das die Station vorher
            # einer anderen gab, als Bestätigung des eigenen Rapports – und das QSO stünde zu Unrecht im Log.)
            if getattr(self, "_rx_contest", ""):
                self._rx_vor_tx, self._rx_vor_tx_t = self._rx_contest, jetzt     # ihr Austausch kann über meine Taste
            self._rx_contest = self._rx_ruf = ""
            self._rx_austausch_da = False
            self._ohne_nr_gemeldet = False
            if (art == "rapport" and getattr(self, "_contest_letzte", None) != art) or art == "sp_anruf":
                # ein neues QSO – oder ich rufe noch einmal an (dann hat sie mir noch nichts gegeben): was im Feld
                # EMPF. steht, gehört nicht dazu
                self.f_austausch.setText("")
                self._austausch_hand = False
            if art == "tu" and not self.f_call.text().strip():
                art = "cq"                                # das QSO steht schon im Log: mit dem TU rufe ich weiter CQ
            self._contest_letzte = art
            self._contest_gefragt = False
            self._contest_abgebrochen = False
            self._schritt_zeit = jetzt                    # was vorher ins Feld EMPF. getippt wurde, gilt als fertig
        else:
            self._contest_gefragt = True                  # „Nr?“/„Bitte wdh.“: als Antwort kommt der Austausch allein
        self._contest_lage()

    def _contest_call_neu(self, _text):
        self._contest_lage()

    def _austausch_getippt(self, _text=""):
        self._austausch_hand = True
        self._tipp_zeit = time.time()

    def _austausch_von_hand(self):
        """Hat der Benutzer selbst etwas ins Feld EMPF. getippt (dann wird es nicht überschrieben)?"""
        return bool(getattr(self, "_austausch_hand", False) or self.f_austausch.isModified())

    def _tippt_noch(self):
        """Wird im Feld EMPF. gerade getippt – nach der letzten Taste des Ablaufs? Dann loggt erst Enter (sonst
        stünde ein halb getippter Austausch im Log). Was vor F3 bzw. F5 getippt wurde, gilt als fertig."""
        return (self._austausch_von_hand()
                and getattr(self, "_tipp_zeit", 0.0) > getattr(self, "_schritt_zeit", 0.0))

    def _contest_art(self, call):
        """Was gibt diese Station im gewählten Contest? Siehe cwk_text.contest_art."""
        return cwk_text.contest_art(call)

    def _austausch_pruefen(self, _t=""):
        """Feld EMPF.: rot, wenn darin kein gültiger Austausch für die Station im Feld CALL steht (kein Staat/keine
        Provinz der ARRL-Liste bei USA/Kanada/Mexiko, keine Nummer bei allen anderen)."""
        ok = cwk_text.austausch_gueltig(self.f_austausch.text(), self.f_call.text())
        self._austausch_falsch = not ok
        self.f_austausch.setStyleSheet("" if ok else "QLineEdit { color: #c62828; font-weight: bold; border: 2px solid #c62828; }")
        if cwk_contest.ist_arrl10():
            regel = ("USA, Kanada und Mexiko geben ihren Staat bzw.\nihre Provinz (Kürzel der ARRL-Liste), alle anderen "
                     "eine Nummer.")
        else:
            regel = "%s:\n%s" % (cwk_contest.profil()["name"], cwk_contest.profil()["hinweis"])
        self.f_austausch.setToolTip(self._austausch_tipp if ok else
                                    "Kein gültiger Austausch für diese Station: %s Bitte nachfragen (AGN?)\n"
                                    "oder berichtigen. Geloggt wird trotzdem, was im Feld steht." % regel)

    def _ist_mein(self, w):
        """Ist das mein Rufzeichen – auch wenn der Decoder vorn oder hinten ein Zeichen verloren oder angehängt hat
        („N9REH“, „DN9RE“, „TDN9REH“) oder einzelne Zeichen nicht lesen konnte („DN9?EH“)? Ein Zeichen MITTEN DRIN
        anders („DN9RES“) zählt nicht: so hat die Station mich falsch aufgenommen – das muss berichtigt werden."""
        mein = (self.e["MeinRufzeichen"] or "").upper()
        w = (w or "").upper()
        if not mein or not w:
            return False
        if w == mein:
            return True
        if len(w) == len(mein) - 1 and len(w) >= 4:
            return mein.startswith(w) or mein.endswith(w)
        if len(w) == len(mein) + 1:
            return w.startswith(mein) or w.endswith(mein)
        w = w.replace("·", "?")                      # „·“: unsicheres Zeichen (Schalter in den Einstellungen)
        return "?" in w and len(w) == len(mein) and all(a == "?" or a == b for a, b in zip(w, mein))

    def _contest_gemeint(self):
        """Anruf-Ablauf: gilt der Rapport der angerufenen Station mir? Ja, wenn mein Rufzeichen dabei war, wenn der
        Austausch in ihrer letzten Aussendung stand und kein anderes Rufzeichen dabei war, oder wenn ich den Austausch
        selbst eingetragen habe. (Ein Austausch, der noch von vorher im Feld steht, zählt nicht.)"""
        if self._austausch_von_hand():
            return True
        mein = (self.e["MeinRufzeichen"] or "").upper()
        call = self.f_call.text().strip().upper()
        w_rx = " ".join(getattr(self, "_rx_contest", "").split()).upper().split()
        if mein and any(self._ist_mein(x) for x in w_rx):
            return True
        fremde = [x for x in w_rx if ist_call(x) and not self._ist_mein(x) and x != call]
        return bool(getattr(self, "_rx_austausch_da", False)) and not fremde

    def _sendet_gerade(self):
        return bool(self.tx_liste) and self.tx_liste[-1]["status"] == "laeuft"

    def _contest_lage(self):
        """Welche Contest-Taste ist jetzt dran? Sie blinkt rot. Ein vollständiges QSO kommt von selbst ins Logbuch.
          nach CQ:            ② Call 5NN Nr, sobald ein Rufzeichen im Feld CALL steht
          nach ② Call 5NN Nr: ③ TU – aber erst, wenn der Austausch der Gegenstation im Feld EMPF. steht
          nach ① Ruf:         ② TU 5NN Nr – erst, wenn die Station mir geantwortet hat und ihr Austausch im Feld steht
          nach ③ TU:          das QSO wird geloggt
          nach ② TU 5NN Nr:   das QSO wird geloggt, sobald die Station bestätigt („TU“) oder nichts mehr nachfragt
        Hat die Gegenstation gegeben und der Austausch fehlt, blinkt „Nr?“. Kam gar nichts, blinkt die eigene Taste
        noch einmal (erneut rufen bzw. den Rapport wiederholen). Der Knopf LOG blinkt nie."""
        if getattr(self, "auto_betrieb", "qso") != "contest" or not getattr(self, "contest_knopf", None):
            if getattr(self, "_contest_naechst", None):
                self._contest_weiter(None)
            return
        stufe = getattr(self, "_contest_letzte", None)
        hat = bool(self.f_austausch.text().strip())
        rx = " ".join(getattr(self, "_rx_contest", "").split())
        jetzt, sendet = time.time(), self._sendet_gerade()
        zuletzt = max(getattr(self, "_rx_zeit", 0.0), getattr(self, "_offen_zeit", 0.0))     # zuletzt etwas von ihr
        tx_ende = getattr(self, "_tx_ende_zeit", jetzt)
        fertig = bool(rx) and not sendet and jetzt - zuletzt > self.CONTEST_RUHE_S
        stille = not rx and not sendet and jetzt - tx_ende > self.CONTEST_STILLE_S
        ziel, hinweis = None, ""
        call = self.f_call.text().strip().upper()
        tippt = self._tippt_noch()
        # die Gegenstation fragt nach („NR?“, „AGN“, „?“): sie hat meine Nummer nicht – noch einmal geben
        fragt = cwk_text.contest_fragt_nach(rx) and not cwk_text.contest_bestaetigt(rx)
        # (eine Nachfrage kommt gleich nach der eigenen Aussendung – läuft danach pausenlos Text weiter, gilt sie trotzdem)
        fragt_nach = fragt and (fertig or (not sendet and jetzt - tx_ende > 3.0))
        # Das QSO ist komplett: von selbst ins Logbuch. Nach dem eigenen TU sofort. Im orangen Ablauf, sobald die
        # angerufene Station bestätigt hat („TU“) – oder wenn sie nach meinem Rapport nichts mehr nachfragt.
        # (Wird im Feld EMPF. gerade getippt, loggt erst Enter – sonst stünde ein halber Austausch im Log.)
        if hat and not call and stufe == "sp_rapport" and not sendet and not getattr(self, "_ohne_call_gemeldet", False):
            self._ohne_call_gemeldet = True
            self.statusBar().showMessage("QSO fertig, aber das Rufzeichen der Station fehlt im Feld CALL: eintippen und Enter "
                                         "– oder warten, bis sie wieder CQ ruft, dann wird es nachgetragen.", 20000)
        if hat and call and not getattr(self, "_loggt", False) and not tippt:
            if stufe == "tu":
                self._contest_log()
                return
            if stufe == "sp_rapport" and not sendet and not getattr(self, "_contest_abgebrochen", False):
                if cwk_text.contest_bestaetigt(getattr(self, "_rx_ruf", "")):
                    self._contest_log()
                    return
                if not fragt and ((rx and fertig)
                                  or (not rx and jetzt - max(tx_ende, zuletzt) > self.CONTEST_LOG_S)
                                  or jetzt - tx_ende > self.CONTEST_LOG_MAX_S):
                    self._contest_log()
                    return
        # Erst wenn die Gegenstation ausgeredet hat (kurz nichts Neues gelesen) – nicht in ihre Aussendung hinein.
        ausgeredet = not sendet and jetzt - zuletzt > 0.9
        w_rx = rx.upper().split()
        if stufe is None:
            if call and call == getattr(self, "_contest_fremd", None) and not getattr(self, "_contest_fremd_dupe", False) \
                    and ausgeredet:
                ziel = "sp_anruf"                     # sie ruft CQ: anrufen
        elif stufe == "cq":
            if call and ausgeredet:
                alt = self._contest_dupe(call)
                if alt:                               # der Anrufer steht schon im Log: F2 ist gesperrt, also blinkt es nicht
                    hinweis = ("DUPE: %s ist in diesem Contest schon im Log (%s UTC, Nr. %s). Weiter mit F1 – "
                               "Umschalt+Klick auf F2 holt den Rapport trotzdem ins Eingabefeld." % (
                                   call, alt.get("TIME_ON", "")[:4], alt.get("STX", "–")))
                else:
                    ziel = "rapport"
            elif fertig and not call and any(len(x) >= 2 for x in w_rx):      # etwas kam, aber kein Rufzeichen
                ziel, hinweis = "AGN", "Rufzeichen des Anrufers nicht gelesen – mit F7 nachfragen."
        elif stufe == "rapport":
            if hat:
                ziel = "tu"
            elif fragt_nach:
                ziel, hinweis = "rapport", "Die Station fragt nach – Rapport und Nummer noch einmal geben (F2)."
            elif fertig:
                ziel, hinweis = "NR?", "Austausch nicht gelesen – mit F6 „Nr?“ nachfragen."
            elif stille:
                ziel, hinweis = "rapport", "Keine Antwort – Rapport noch einmal geben (F2)."
        elif stufe == "sp_anruf":
            mein = (self.e["MeinRufzeichen"] or "").upper()
            # Rapport an ein anderes Rufzeichen als meines: sie hat mich falsch verstanden oder jemand anderen gemeint
            fremde = [x for x in w_rx if ist_call(x) and not self._ist_mein(x) and x != call]
            mein_da = any(self._ist_mein(x) for x in w_rx)       # auch „N9REH“: vorn ein Zeichen nicht gelesen
            # (Rapport an jemand anderen: ihr Austausch steht seit 1.0.117 nicht mehr im Feld EMPF. – darum hier der
            # Rapport im Gelesenen, nicht das Feld)
            rapport_da = hat or any(cwk_text.ist_contest_rapport(x) for x in w_rx)
            if hat and not sendet and self._contest_gemeint():
                ziel = "sp_rapport"
            elif rapport_da and fremde and not mein_da:     # mein Rufzeichen da: sie meint mich
                if fertig:
                    f0 = fremde[-1]
                    if len(f0) == len(mein) and sum(a != b for a, b in zip(f0, mein)) <= 2:
                        ziel, hinweis = "sp_anruf", "Dein Rufzeichen kam falsch zurück (%s) – noch einmal rufen (F4)." % f0
                    else:
                        ziel, hinweis = "sp_anruf", "Die Station hat %s geantwortet, nicht dir – neu rufen (F4)." % f0
            elif not hat and fertig and mein_da and any(cwk_text.ist_contest_rapport(w) for w in rx.split()):
                ziel, hinweis = "NR?", "Rapport gelesen, aber Staat oder Nummer fehlt – mit F6 „Nr?“ nachfragen."
            elif fertig and self._fragt_nach_mir(rx):
                ziel, hinweis = "sp_anruf", ("Die Station fragt nach deinem Rufzeichen – F4 gibt es zweimal und etwas "
                                             "langsamer (%d WPM)." % self.langsamer_wpm(self.keyer_wpm))
            elif fertig or stille:
                ziel, hinweis = "sp_anruf", "Die Station hat dir noch nicht geantwortet – noch einmal rufen (F4)."
        elif stufe in ("tu", "sp_rapport"):
            if stufe == "sp_rapport" and fragt_nach:
                ziel, hinweis = "sp_rapport", "Die Station fragt nach – Rapport und Nummer noch einmal geben (F5)."
            elif stufe == "sp_rapport" and getattr(self, "_contest_abgebrochen", False) and not sendet:
                ziel, hinweis = "sp_rapport", "Der Rapport ging nicht ganz hinaus – noch einmal geben (F5). Geloggt ist noch nichts."
            elif hat:
                if tippt:                             # geloggt wird von selbst – nur beim Tippen wartet es auf Enter
                    hinweis = "Austausch getippt – Enter loggt das QSO."
            elif stufe == "sp_rapport" and call and cwk_text.contest_bestaetigt(getattr(self, "_rx_ruf", "")) \
                    and not getattr(self, "_contest_gefragt", False):
                # Sie hat bestätigt (TU) und arbeitet weiter – ihre Nummer war aber nicht lesbar. Was jetzt kommt,
                # gehört zu ihrem nächsten QSO: nichts mehr von selbst übernehmen. Nachfragen oder selbst eintragen.
                ziel = "NR?"
                hinweis = ("%s hat bestätigt, ihre Nummer fehlt aber – F6 „Nr?“ oder ins Feld EMPF. tippen und Enter "
                           "(loggt das QSO)." % call)
                if not getattr(self, "_ohne_nr_gemeldet", False) and not sendet:
                    self._ohne_nr_gemeldet = True
                    QTimer.singleShot(0, lambda c=call: self.text_anhaengen(
                        "NOCH NICHT GELOGGT: %s hat „TU“ gegeben, ihre Nummer war aber nicht lesbar. Mit F6 „Nr?“ "
                        "nachfragen oder die Nummer ins Feld EMPF. tippen und Enter." % c, "info"))
            else:
                ziel, hinweis = "NR?", "Der Austausch fehlt noch – mit F6 „Nr?“ nachfragen oder ins Feld EMPF. tippen."
        if ziel != getattr(self, "_contest_naechst", None):
            self._contest_weiter(ziel)
        alt_hinweis = getattr(self, "_contest_hinweis", "")
        if hinweis != alt_hinweis:
            self._contest_hinweis = hinweis
            if hinweis:
                self.statusBar().showMessage(hinweis, 12000)
            elif self.statusBar().currentMessage() in (alt_hinweis, cwk_sprache.t(alt_hinweis)):
                self.statusBar().clearMessage()       # der Hinweis stimmt nicht mehr: nicht stehen lassen

    def _contest_dupe(self, call):
        """Früherer Logeintrag dieses Rufzeichens im Contest oder None. Gemerkt, bis sich das Log ändert – die Lage
        wird zweimal je Sekunde geprüft, das Log soll dafür nicht jedes Mal gelesen werden."""
        if not self.dupe_pruefer or not call:
            return None
        merk = getattr(self, "_dupe_merk", None)
        if not merk or merk[0] != call:
            merk = self._dupe_merk = (call, self.dupe_pruefer(call))
        return merk[1]

    def _contest_nr_zeigen(self, nr=None):
        if nr is None:
            nr = cwk_auto.baukasten(self.e).get("nr", 1)
        self.contest_nr.setText(cwk_contest.anzeige(None, nr, self.e["MeinRufzeichen"]))

    def contest_taste(self, art, nur_einfuegen=False):
        """Knopf der Contest-Reihe: Text senden (oder mit Umschalt ins Eingabefeld)."""
        if art == "NR?":
            # USA, Kanada und Mexiko geben keine Nummer, sondern Staat oder Provinz – dort fragt man nach dem QTH
            text = cwk_contest.frage(self._contest_art(self.f_call.text()))
        elif art in ("AGN", "QRL?"):
            text = art
        else:
            text = cwk_auto.text(cwk_auto.baukasten(self.e), "contest_" + art, self.werte())
        self._tempo_einmal = tempo = None
        if art == "sp_anruf" and getattr(self, "_contest_letzte", None) == "sp_anruf" and self._fragt_nach_mir():
            # Die Station fragt nach meinem Rufzeichen („?“, „AGN“, „DN9?“): zweimal und etwas langsamer geben
            mein = (self.e["MeinRufzeichen"] or "").upper()
            if mein and text.upper().split().count(mein) == 1:
                text = text.replace(mein, mein + " " + mein, 1) if mein in text else text
            tempo = self.langsamer_wpm(self.keyer_wpm)
            self.statusBar().showMessage("Die Station fragt nach deinem Rufzeichen: zweimal, mit %d statt %d WPM."
                                         % (tempo, self.keyer_wpm), 10000)
        if art == "QRL?":
            # „Ist die Frequenz frei?“ gehört zu keinem QSO: senden (oder ins Eingabefeld), am Ablauf ändert sich nichts
            if nur_einfuegen or not self.e.get("SofortSenden", True):
                self.eingabe.setText(text)
                self.eingabe.setFocus()
            elif not self._contest_senden(text):
                grund = self.statusBar().currentMessage() or "das Funkgerät hat den Text nicht angenommen"
                self.text_anhaengen("NICHT GESENDET – %s" % grund, "info")
            return
        if art in ("cq", "sp_anruf") and not nur_einfuegen and self._contest_ohne_call():
            self.text_anhaengen("NICHT GELOGGT: QSO ohne Rufzeichen (empfangen %s, gegeben %s) – bitte von Hand nachtragen "
                                "(LOGGEN oder Logbuch)." % (self.f_austausch.text().strip(), cwk_contest.anzeige(
                                    None, cwk_auto.baukasten(self.e).get("nr", 1), self.e["MeinRufzeichen"])), "info")
        if art in ("cq", "sp_anruf") and not nur_einfuegen:
            self._ohne_call_gemeldet = False
        if art in ("cq", "sp_anruf") and not nur_einfuegen and self._qso_offen():
            # Es geht weiter zur nächsten Station: das fertige QSO kommt vorher ins Log – es geht nie verloren.
            self._contest_log()
            if art == "sp_anruf":
                self._contest_ruf_lesen()                 # die Station, die jetzt ruft, ins Feld CALL
        if art == "cq" and not nur_einfuegen:
            # ein neuer Ruf ist ein neuer Anfang: was vom letzten QSO noch dasteht (Rufzeichen, Austausch,
            # Gegenstation rechts), verschwindet
            self._contest_letzte = None
            self.qso_leeren()
            self._station_weg()
        call = self.f_call.text().strip().upper()
        if art in ("sp_anruf", "rapport") and call and self.dupe_pruefer and not nur_einfuegen:
            alt = self.dupe_pruefer(call)
            if alt:
                self.statusBar().showMessage("DUPE: %s ist in diesem Contest schon im Log (%s UTC, Nr. %s) – nicht noch "
                                             "einmal. Umschalt+Klick holt den Text trotzdem ins Eingabefeld." % (
                                                 call, alt.get("TIME_ON", "")[:4], alt.get("STX", "–")), 12000)
                if not getattr(self, "ueben_an", False):       # Übung: im Empfang steht nur „Richtig“ oder „Falsch“
                    self.text_anhaengen("DUPE: %s schon gearbeitet" % call, "info")
                return
        if nur_einfuegen or not self.e.get("SofortSenden", True) or cwk_bausteine.fehlende(text):
            self.eingabe.setText(text)
            self.eingabe.setFocus()
            fehlt = cwk_bausteine.fehlende(text)
            if fehlt:
                self.statusBar().showMessage("Noch leer: %s – erst eine Station ins Feld CALL übernehmen." % ", ".join(fehlt), 8000)
            else:
                self._contest_schritt(art)
            return
        # Im orangen Ablauf: gilt der Rapport der Station überhaupt mir? (vor dem Senden prüfen – danach ist geleert)
        # (nur beim ersten Rapport an diese Station – ein wiederholtes F5 nach „NR?“ gilt ihr ohnehin)
        gemeint = (art != "sp_rapport" or getattr(self, "_contest_letzte", None) != "sp_anruf"
                   or not self.f_austausch.text().strip() or self._contest_gemeint())
        self._tempo_einmal = tempo                   # nur für diese Aussendung (siehe cwk_main._senden_pruefen)
        angenommen = self._contest_senden(text)
        self._tempo_einmal = None
        if not angenommen:
            # Abgelehnt (Funkgerät nicht verbunden, nicht in CW, Sendesperre): der Ablauf bleibt, wo er war –
            # nichts wird weitergezählt und nichts geloggt.
            grund = self.statusBar().currentMessage() or "das Funkgerät hat den Text nicht angenommen"
            self.text_anhaengen("NICHT GESENDET – %s" % grund, "info")
            self._contest_abgebrochen = False             # (die Ablehnung trägt tx_ende ein – der Ablauf bleibt, wie er war)
            self._contest_lage()
            return
        if not gemeint:
            # Die Station hat einer anderen geantwortet: es bleibt beim Anrufen, geloggt wird nichts.
            self._contest_schritt("sp_anruf")
            self.statusBar().showMessage("Die Station hat nicht dir geantwortet – nichts geloggt. Neu rufen (F4), "
                                         "sobald sie fertig ist.", 12000)
            return
        self._contest_schritt(art)

    @staticmethod
    def langsamer_wpm(wpm):
        """Tempo für das Rufzeichen auf Nachfrage: etwa 15 % langsamer, mindestens 2 WPM, nicht unter 10."""
        wpm = int(wpm or 20)
        return max(min(10, wpm), min(wpm - 2, int(round(wpm * 0.85))))

    def _fragt_nach_mir(self, rx=None):
        """Fragt die angerufene Station nach meinem Rufzeichen – seit meinem letzten Anruf? „?“, „AGN“, „QRZ?“,
        „CL?“ oder ein Teil meines Rufzeichens mit Fragezeichen („DN9?“, „REH?“, „DN9REH?“)."""
        mein = (self.e["MeinRufzeichen"] or "").upper()
        rx = " ".join((getattr(self, "_rx_contest", "") if rx is None else rx).split()).upper()
        for w in rx.split():
            if w in ("?", "AGN", "AGN?", "QRZ?", "CL?", "CALL?", "PSE?"):
                return True
            k = w.rstrip("?")
            if w.endswith("?") and mein and len(k) >= 2 and k in mein:
                return True
        return False

    def _contest_senden(self, text):
        """Text senden. Rückgabe: ob er angenommen wurde (False: nicht verbunden, nicht in CW, Sendesperre)."""
        pruefer = getattr(self, "senden_pruefer", None)
        if pruefer is None:
            self.senden_wunsch.emit(text)
            return True
        return bool(pruefer(text))

    def _qso_offen(self):
        """Steht ein vollständiges QSO da, das noch nicht geloggt ist (Rapport gegeben, Austausch im Feld EMPF.)?"""
        return (getattr(self, "_contest_letzte", None) in ("tu", "sp_rapport") and not getattr(self, "_loggt", False)
                and bool(self.f_call.text().strip()) and bool(self.f_austausch.text().strip()))

    def _contest_log(self):
        if self.f_call.text().strip() and not self.f_austausch.text().strip():
            self.statusBar().showMessage("Feld EMPF. ist leer: Staat oder Nummer der Gegenstation eintragen – oder mit "
                                         "F6 „Nr?“ nachfragen. Ohne Austausch zählt das QSO nicht.", 12000)
            self.f_austausch.setFocus()
            return
        self._log_stufe = getattr(self, "_contest_letzte", None)
        self._loggt = True
        try:
            self.contest_log_wunsch.emit(self.f_austausch.text())
        finally:
            self._loggt = False

    def _station_weg(self):
        """Gegenstation rechts leeren (das QSO ist zu Ende oder abgebrochen)."""
        self.tafel.leer()                             # (_tafel_call bleibt: aus altem Text soll sie nicht wieder auftauchen)

    def contest_reset(self):
        """Knopf RESET: das angefangene QSO verwerfen – nichts geloggt, Nummer bleibt, nichts blinkt mehr."""
        war = self.f_call.text().strip().upper()
        self._contest_letzte = None
        self.qso_leeren()
        self._station_weg()
        self._rx_contest = self._rx_ruf = ""
        self._rx_austausch_da, self._contest_gefragt, self._dupe_merk = False, False, None
        self.eingabe.clear()
        self._contest_weiter(None)
        self.statusBar().showMessage(("QSO mit %s abgebrochen" % war if war else "Zurückgesetzt")
                                     + " – nichts geloggt, die Nummer bleibt. Weiter mit F1 (CQ) oder der nächsten Station.", 10000)
        self.contest_reset_wunsch.emit()

    def contest_nach_log(self):
        self._ohne_call_gemeldet = False
        self.f_austausch.setText("")
        self._rx_contest, self._austausch_hand = "", False
        self._contest_nr_zeigen()
        # nach dem eigenen „TU … TEST“ rufe ich weiter CQ: der nächste Anrufer bekommt wieder ② Call 5NN Nr
        self._contest_letzte = "cq" if getattr(self, "_log_stufe", None) == "tu" else None
        self._log_stufe = None
        self._contest_fremd = None
        self._dupe_merk = None                        # das Log hat sich geändert
        self._rx_austausch_da, self._contest_gefragt = False, False
        self._station_weg()                           # das QSO ist im Log: die Gegenstation rechts verschwindet
        self._contest_lage()

    def _bausteine_knoepfe(self):
        """Die Tastenreihe F1 … – im Betrieb QSO die Textbausteine, im Betrieb CONTEST die kurzen Contest-Texte mit
        Feld EMPF., LOG und laufender Nummer."""
        while self.bausteinreihe.count():
            it = self.bausteinreihe.takeAt(0)
            if it.widget():
                it.widget().hide()
                if it.widget() not in self._contest_fest:
                    it.widget().deleteLater()
        for k in getattr(self, "eigen_knopf", []):    # die rosa Knöpfe können auch in der Zeile des Eingabefelds stehen
            self.eingabereihe.removeWidget(k)
            k.hide()
            k.deleteLater()
        self.eigen_knopf = []
        sofort = bool(self.e.get("SofortSenden", True))
        contest = getattr(self, "auto_betrieb", "qso") == "contest"
        if contest:
            bk = cwk_auto.baukasten(self.e)
            beispiel = dict(self.werte(), CALL=self.f_call.text().strip().upper() or "W1AW")
            gruppe_davor = None
            self.contest_knopf = {"log": (self.k_contest_log, "")}
            for i, (name, art, hilfe, gruppe, schritt) in enumerate(self.CONTEST_TASTEN):
                if gruppe != gruppe_davor:
                    if gruppe_davor is not None:
                        self.bausteinreihe.addSpacing(8)
                    if gruppe:
                        t = QLabel(self.CONTEST_TITEL[gruppe])
                        t.setStyleSheet("color: %s; font-weight: bold;" % self.CONTEST_FARBE[gruppe][0])
                        self.bausteinreihe.addWidget(t)
                    gruppe_davor = gruppe
                k = QPushButton(("%s  F%d  %s" % ("①②③"[schritt - 1], i + 1, name)) if schritt else "F%d  %s" % (i + 1, name))
                k.setProperty("art", "baustein")
                if gruppe:
                    farbe, flaeche, gedrueckt = self.CONTEST_FARBE[gruppe]
                    k.setStyleSheet("QPushButton { color: %s; background: %s; border: 1px solid %s; border-radius: 6px; "
                                    "padding: 4px 5px; font-weight: bold; } QPushButton:hover { background: %s; } "
                                    "QPushButton:pressed { background: %s; }" % (farbe, flaeche, farbe, gedrueckt, gedrueckt))
                else:
                    k.setStyleSheet("QPushButton { padding-left: 5px; padding-right: 5px; }")     # schmal: die Reihe ist voll
                self.contest_knopf[art] = (k, k.styleSheet())
                text = art if art in ("NR?", "AGN", "QRL?") else cwk_auto.text(bk, "contest_" + art, beispiel)
                k.setToolTip("%s\n%s\n\nKlick oder F%d: senden · Umschalt+Klick: ins Eingabefeld" % (text, hilfe, i + 1))
                k.clicked.connect(lambda _=False, i=i: self.baustein(i, QApplication.keyboardModifiers() & Qt.ShiftModifier))
                self.bausteinreihe.addWidget(k)
            self.bausteinreihe.addSpacing(8)
            self._eigene_knoepfe(len(self.CONTEST_TASTEN) + 1, self.eingabereihe)
            for w in self._contest_fest:
                self.bausteinreihe.addWidget(w)
                w.show()
            self._contest_weiter(getattr(self, "_contest_naechst", None))
        else:
            self.contest_knopf = {}
            self._contest_weiter(None)
            for i, b in enumerate(self.bausteine[:12]):
                k = QPushButton("F%d  %s" % (i + 1, b.get("name", "")))
                k.setProperty("art", "baustein")
                k.setToolTip(b.get("text", "") + ("\n\nKlick oder F%d: senden · Umschalt+Klick: ins Eingabefeld" % (i + 1)
                                                  if sofort else "\n\nKlick oder F%d: ins Eingabefeld, Enter sendet" % (i + 1)))
                k.clicked.connect(lambda _=False, i=i: self.baustein(i, QApplication.keyboardModifiers() & Qt.ShiftModifier))
                self.bausteinreihe.addWidget(k)
            self.bausteinreihe.addSpacing(8)
            self._eigene_knoepfe(len(self.bausteine[:12]) + 1, self.bausteinreihe)
            self.bausteinreihe.addSpacing(8)
            ruf = QPushButton("+ RUFZEICHEN")
            ruf.setToolTip("Setzt vor den Text im Eingabefeld „<Rufzeichen aus CALL> DE <dein Rufzeichen>“ und ans Ende „K“.\n"
                           "Gesendet wird erst mit Enter – vorher kannst du den Text noch ändern.")
            ruf.clicked.connect(self.rufzeichen_hinzu)
            self.bausteinreihe.addWidget(ruf)
        self.k_sofort = QCheckBox("sofort" if contest else "sofort senden")       # im Contest kurz: die Reihe ist voll
        self.k_sofort.setChecked(sofort)
        self.k_sofort.setToolTip("Haken gesetzt: F1–F12 und die Knöpfe senden den Text sofort – und was du ins Eingabefeld\n"
                                 "tippst, geht schon beim Schreiben hinaus (nur ohne KLARTEXT → CW).\n"
                                 "Haken raus: der Text kommt ins Eingabefeld, du kannst ihn ändern, Enter sendet.")
        self.k_sofort.toggled.connect(self._sofort_schalter)
        self.bausteinreihe.addWidget(self.k_sofort)
        self.bausteinreihe.addStretch(1)
        mehr = QPushButton("Bausteine …")
        if contest:
            # die Contest-Texte stehen im QSO-Baukasten der Einstellungen: der Knopf führt gleich dorthin
            mehr.setStyleSheet("QPushButton { padding-left: 5px; padding-right: 5px; }")
            mehr.setToolTip("Contest-Texte ansehen und ändern: CQ, Rapport mit Nummer, TU, Anruf – und die laufende Nummer\n"
                            "(Einstellungen → QSO-Baukasten). Die drei rosa Knöpfe stehen im Reiter „Eigene Texte“ daneben.")
            mehr.clicked.connect(self._contest_bausteine)
        else:
            mehr.setToolTip("Die Texte der Tasten F1 … ansehen, ändern, neue anlegen.\n"
                            "Die drei rosa Knöpfe: Einstellungen → Eigene Texte.")
            mehr.clicked.connect(self._bausteine_bearbeiten)
        self.k_bausteine = mehr
        self.bausteinreihe.addWidget(mehr)
        if hasattr(self, "k_autocq"):
            # AUTO-CQ (F12) nur im Betrieb CONTEST – ganz rechts, nach den rosa Knöpfen F9 … F11
            self.eingabereihe.removeWidget(self.k_autocq)
            self.eingabereihe.addWidget(self.k_autocq)
            self.k_autocq.setVisible(contest)
            if not contest:
                self.autocq_aus("")
            self._autocq_knopf()
            self.eingabereihe.removeWidget(self.k_autoruf)
            self.eingabereihe.addWidget(self.k_autoruf)
            self.k_autoruf.setVisible(contest)
            if not contest:
                self.autoruf_aus("")
            self._autoruf_knopf()

    def _tasten(self):
        QShortcut(QKeySequence(Qt.Key_Escape), self, activated=self._esc)
        for i in range(12):
            QShortcut(QKeySequence(Qt.Key_F1 + i), self, activated=lambda i=i: self.baustein(i, False))
        QShortcut(QKeySequence("Shift+F4"), self, activated=lambda: self.autoruf_umschalten(not self.autoruf_an))
        QShortcut(QKeySequence(Qt.Key_PageUp), self, activated=lambda: self._keyer_rad(1))
        QShortcut(QKeySequence(Qt.Key_PageDown), self, activated=lambda: self._keyer_rad(-1))
        QShortcut(QKeySequence(Qt.Key_Space), self, activated=self.peilen_umschalten)
        QShortcut(QKeySequence("Alt+W"), self, activated=self.such_weiter_wunsch.emit)
        QShortcut(QKeySequence("Alt+P"), self, activated=self._panorama_umschalten)
        # USB-Drehregler als VFO: F13 links, F14 rechts, F15 Druck (PowerToys) – auf Wunsch die Lautstärketasten.
        # Gilt in jedem Fenster der CW-Konsole, solange sie vorn ist.
        self._vfo_kurz = []
        for taste, tat, medien in ((Qt.Key_F13, lambda: self.vfo.drehen(-1), False), (Qt.Key_F14, lambda: self.vfo.drehen(1), False),
                                   (Qt.Key_F15, lambda: self.vfo.druck(), False),
                                   (Qt.Key_VolumeDown, lambda: self.vfo.drehen(-1), True),
                                   (Qt.Key_VolumeUp, lambda: self.vfo.drehen(1), True),
                                   (Qt.Key_VolumeMute, lambda: self.vfo.druck(), True)):
            kurz = QShortcut(QKeySequence(taste), self, activated=tat)
            kurz.setContext(Qt.ApplicationShortcut)
            self._vfo_kurz.append((kurz, medien))
        self._vfo_tasten()
        for feld in (self.eingabe, self.f_call, getattr(self, "f_austausch", None)):
            if feld is not None:
                feld.installEventFilter(self)

    def eventFilter(self, feld, ev):
        if feld is getattr(self, "k_autocq", None) and ev.type() == QEvent.Wheel:
            schritt = 1 if ev.angleDelta().y() > 0 else -1
            self.e["AutoCqPause"] = max(2, min(15, self.autocq_pause() + schritt))
            self.e.speichern()
            self._autocq_knopf()
            self.statusBar().showMessage("AUTO-CQ: %d s hören zwischen den CQ." % self.autocq_pause(), 4000)
            return True
        if feld is getattr(self, "wf_stapel", None):
            if ev.type() == QEvent.Resize:                  # Knopf BAND/TON bleibt in der rechten oberen Ecke
                self._pan_knopf_text()
            return False
        if (ev.type() == QEvent.KeyPress and ev.key() == Qt.Key_Space and not ev.modifiers()
                and self._leertaste_peilt(feld)):
            self.peilen_umschalten()
            return True
        return super().eventFilter(feld, ev)

    # ---------- Werte für Platzhalter ----------
    def _texte_umstellen(self, einst):
        """Einmalig: gespeicherte Texte (F-Tasten und QSO-Baukasten) auf den knappen Stil bringen – Rapport, Name und
        QTH nur einmal, „RST 539“ statt „= UR RST 539“, „OP“ statt „NAME“; in der Verabschiedung stehen die
        Rufzeichen nur noch am Ende. Danach gilt wieder, was in den Texten steht – wer es anders will, trägt es
        dort ein."""
        try:
            stand = int(einst["TexteStand"])
        except (KeyError, TypeError, ValueError):
            stand = 1
        if stand >= 7:
            return
        bk = einst.get("Baukasten") if hasattr(einst, "get") else None
        if stand < 6:
            def neu(t):
                if stand < 2:
                    t = cwk_auto.einfach(t)
                return cwk_auto.kurz(t) if stand < 3 else t

            anders = False
            for b in self.bausteine:
                n = neu(b.get("text", ""))
                if n in cwk_bausteine.RAPPORT_ALT:
                    n = cwk_bausteine.VORGABE[2]["text"]          # Taste „Rapport“: die kurze Fassung
                if n != b.get("text", ""):
                    b["text"], anders = n, True
            if anders:
                cwk_bausteine.speichern(self.bausteine)
            if isinstance(bk, dict) and isinstance(bk.get("texte"), dict):
                for spr, t in bk["texte"].items():
                    if isinstance(t, dict):
                        for k, v in list(t.items()):
                            if isinstance(v, str):
                                t[k] = neu(v)
                                if t[k] == cwk_auto.TEXTE_ALT.get(spr, {}).get(k):
                                    t[k] = cwk_auto.TEXTE[spr][k]       # SEMI-QSO: die kurze Fassung
        # Stand 7: Verabschiedung – die Rufzeichen nur noch am Ende (wer den Text selbst geändert hat, behält ihn)
        if isinstance(bk, dict) and isinstance(bk.get("texte"), dict):
            for spr, t in bk["texte"].items():
                if isinstance(t, dict) and t.get("abschied") == cwk_auto.ABSCHIED_ALT.get(spr):
                    t["abschied"] = cwk_auto.TEXTE[spr]["abschied"]
            einst["Baukasten"] = bk
        einst["TexteStand"] = 7
        try:
            einst.speichern()
        except Exception:
            pass

    def werte(self):
        return {"MYCALL": self.e["MeinRufzeichen"], "MYNAME": self.e["MeinName"], "MYQTH": self.e["MeinQTH"],
                "MYLOC": self.e["MeinLocator"], "CALL": self.f_call.text(), "RST": self.f_rst_s.text(),
                "NAME": self.f_name.text(), "QTH": self.f_qth.text(),
                "GM": cwk_auto.gruss_jetzt(self.f_call.text(), "en", eigen=cwk_auto.gruss_eigen(self.e))}

    def baustein(self, i, nur_einfuegen=False):
        if self.auf_funken():
            return
        if getattr(self, "auto_betrieb", "qso") == "contest":
            if i == 11:
                self.autocq_umschalten(not self.autocq_an)          # F12: automatisch CQ an/aus
            elif 0 <= i < len(self.CONTEST_TASTEN):
                if self.autocq_an and not getattr(self, "_autocq_selbst", False):
                    self.autocq_aus("eine Taste gedrückt")         # wer selbst eine Taste drückt, übernimmt
                if self.autoruf_an and not getattr(self, "_autoruf_selbst", False):
                    self.autoruf_aus("eine Taste gedrückt")
                self.contest_taste(self.CONTEST_TASTEN[i][1], bool(nur_einfuegen))
            else:
                self.eigener_text(i - len(self.CONTEST_TASTEN), nur_einfuegen)     # F9 … F11: die rosa Knöpfe
            return
        n = len(self.bausteine[:12])
        if n <= i < n + self.EIGEN_ANZAHL:
            return self.eigener_text(i - n, nur_einfuegen)                         # nach den Bausteinen: die rosa Knöpfe
        if not (0 <= i < len(self.bausteine)):
            return
        text = cwk_bausteine.einsetzen(self.bausteine[i].get("text", ""), self.werte())
        if nur_einfuegen or not self.e.get("SofortSenden", True) or cwk_bausteine.fehlende(text):
            self.eingabe.setText(text)
            self.eingabe.setFocus()
            fehlt = cwk_bausteine.fehlende(text)
            if fehlt:
                self.statusBar().showMessage("Noch leer: %s – bitte ausfüllen, dann Enter." % ", ".join(fehlt), 8000)
            return
        self.senden_wunsch.emit(text)

    def _umgesetzt(self):
        """Eingabe → (Text, wie er gesendet wird, Stücke für die Vorschau)."""
        text = cwk_bausteine.einsetzen(self.eingabe.text().strip(), self.werte())
        w = self.werte()
        bekannt = [w.get(k, "") for k in ("MYNAME", "MYQTH", "NAME", "QTH", "CALL", "MYCALL")]
        for x in list(bekannt):
            bekannt.extend(x.split())
        return cwk_klartext.umsetzen(text, self.k_klartext.isChecked(), bekannt)

    def rufzeichen_hinzu(self):
        """Knopf „+ RUFZEICHEN“: setzt vor den Text im Eingabefeld „<CALL> DE <eigenes Rufzeichen>“ und ans Ende
        „K“ – zum Ansehen und Ändern, gesendet wird erst mit Enter."""
        call, mein = self.f_call.text().strip().upper(), (self.e["MeinRufzeichen"] or "").strip().upper()
        if not call:
            self.statusBar().showMessage("Feld CALL ist leer – erst eine Station übernehmen (Klick auf ihr Rufzeichen "
                                         "oder „Übernehmen“).", 8000)
            return
        if not mein:
            self.statusBar().showMessage("Eigenes Rufzeichen fehlt (Einstellungen → Station).", 8000)
            return
        text = self.eingabe.text().strip()
        vorn = "%s DE %s" % (call, mein)
        if not text.upper().startswith(vorn):
            text = (vorn + " " + text).strip()
        w = text.upper().split()
        if len(w) > 3 and w[-1] not in ("K", "KN", "<KN>", "BK", "<AR>", "<SK>", "SK"):
            text += " K"
        self.eingabe.setText(text + ("" if len(w) > 3 else " "))
        self.eingabe.setFocus()
        self.eingabe.setCursorPosition(len(self.eingabe.text()) if len(w) <= 3 else len(text) - (2 if text.endswith(" K") else 0))

    def _sofort_schalter(self, an):
        self.e["SofortSenden"] = bool(an)
        self.e.speichern()
        self._bausteine_knoepfe()
        self._eingabe_hinweis()

    # ---------- beim Tippen mitsenden ----------
    def _tipp_moeglich(self):
        """Geht Getipptes gleich hinaus? Nur mit dem Haken „sofort senden“ und ohne KLARTEXT → CW – der Übersetzer
        braucht den ganzen Satz, dort sendet weiter erst Enter."""
        return bool(self.e.get("SofortSenden", True)) and not self.k_klartext.isChecked()

    def _eingabe_hinweis(self):
        if not hasattr(self, "eingabe"):
            return
        if self._tipp_moeglich():
            t = "Tippen sendet sofort mit – Enter schließt ab, Esc bricht ab. Platzhalter wie {CALL} gehen auch."
        elif self.e.get("SofortSenden", True):
            t = ("Text eingeben – Enter sendet, Esc bricht ab. Beim Tippen mitsenden: KLARTEXT → CW ausschalten.")
        else:
            t = "Text eingeben – Enter sendet, Esc bricht ab. Platzhalter wie {CALL} gehen auch."
        self.eingabe.setPlaceholderText(t)

    def _tipp_feld(self, text):
        """Das Feld wurde vom Programm gesetzt (Taste mit fehlendem Platzhalter, „+ RUFZEICHEN“, geleert): solchen
        Text sendet erst Enter – er soll noch geändert werden können."""
        if not self.eingabe.vom_programm:
            return                                    # selbst getippt: siehe _tipp_getippt
        self._tipp_text = ""
        self._tipp_sperre = bool(text)

    @staticmethod
    def _tipp_reif(rest):
        """Der Teil von rest, der schon hinaus kann: ein angefangener Platzhalter „{CA“ oder ein angefangenes
        Betriebszeichen „<A“ wartet, bis die Klammer zu ist."""
        for auf, zu in (("{", "}"), ("<", ">")):
            i = rest.rfind(auf)
            if i >= 0 and zu not in rest[i:]:
                rest = rest[:i]
        return rest

    def _tipp_senden(self, text):
        pruefer = getattr(self, "tipp_pruefer", None)
        if pruefer is None:
            self.tipp_wunsch.emit(text)
            return True
        return bool(pruefer(text))

    def _tipp_getippt(self, text):
        self._tipp_uhr.stop()
        self._tipp_zeit = time.time()
        if not text:
            if self._tipp_text:
                self.tipp_zurueck.emit(len(self._tipp_text))
            self._tipp_text, self._tipp_sperre = "", False
            return
        if self._tipp_sperre or not self._tipp_moeglich():
            return
        alt = self._tipp_text
        if text.startswith(alt):
            stueck = self._tipp_reif(text[len(alt):])
            if not stueck:
                return
            cw = cwk_klartext.gross(cwk_bausteine.einsetzen(stueck, self.werte()))
            fehlt = cwk_bausteine.fehlende(cw)
            if fehlt:
                self.statusBar().showMessage("Noch leer: %s – bitte ausfüllen, dann weiter." % ", ".join(fehlt), 8000)
                return
            self._tipp_offen = True
            if self._tipp_senden(cw):
                self._tipp_text = alt + stueck
            else:
                self._tipp_sperre = True              # nicht angenommen (Sendesperre, kein Funkgerät): Rest mit Enter
                self._tipp_offen = bool(alt)
        elif alt.startswith(text):
            self.tipp_zurueck.emit(len(alt) - len(text))      # hinten gelöscht: zurücknehmen, was noch nicht gegeben ist
            self._tipp_text = text
        else:
            self._tipp_text = text                    # mitten im schon Gegebenen geändert: nichts wird neu gesendet

    def _tipp_schluss(self):
        war = self._tipp_offen
        self._tipp_uhr.stop()
        self._tipp_text, self._tipp_offen = "", False
        if war:
            self.tipp_ende.emit()

    def _tipp_abbruch(self):
        """STOP oder Esc: was vom Getippten noch im Feld steht, ist erledigt."""
        if self._tipp_text or self._tipp_offen:
            self.eingabe.clear()
            self._tipp_schluss()

    def _tipp_aufraeumen(self):
        """Eine Weile nach dem letzten Zeichen: ist alles Getippte gegeben, wird das Feld leer für den nächsten Text."""
        if self._tipp_text and self.eingabe.text() == self._tipp_text \
                and not any(t["status"] == "laeuft" for t in self.tx_liste):
            self.eingabe.clear()
            self._tipp_schluss()

    def _klartext_schalter(self, an):
        self.e["Klartext"] = bool(an)
        self.e.speichern()
        self._vorschau()
        self._eingabe_hinweis()

    def _vorschau(self, *_):
        if not hasattr(self, "vorschau"):
            return
        cw, stuecke = self._umgesetzt()
        mut, rot, warn = F.f("text_mut"), F.f("rot"), "#b35c00"
        if not cw:
            dran = self._ueben_hinweis()
            if dran:
                self.vorschau.setText("<b style='color:%s'>▶ %s</b>" % (rot, html.escape(dran)))
            else:
                self.vorschau.setText("<span style='color:%s'>Vorschau – hier steht, was gesendet wird</span>" % mut)
            self.vorschau.setToolTip("")
            return
        teile, unbekannt = [], []
        self._vs_ersatz = []                          # (getippt, Vorschlag) – zum Anklicken in der Vorschau
        for c, o, art in stuecke:
            if not c:
                continue
            t = html.escape(c)
            if re.search(r"\{[A-Za-z]+\}", c):
                t = "<b style='color:%s'>%s</b>" % (rot, t)
            elif art == "unbekannt":
                v = cwk_klartext.vorschlag(o)
                unbekannt.append(o + (" (%s?)" % v if v else ""))
                t = "<b style='color:%s'>%s</b>" % (rot if v else warn, t)
                if v:
                    self._vs_ersatz.append((o, v))
                    t += (" <a href='v:%d' style='text-decoration:none'><span style='color:%s; text-decoration:underline'>"
                          "(%s?)</span></a>" % (len(self._vs_ersatz) - 1, rot, html.escape(v)))
            teile.append(t)
        fehlt = cwk_klartext.nicht_sendbar(cw)
        zusatz = ""
        if fehlt:
            zusatz = "<span style='color:%s'>&nbsp;&nbsp;nicht sendbar: %s</span>" % (rot, html.escape(" ".join(fehlt)))
        self.vorschau.setText("<span style='color:%s'>Wird gesendet:&nbsp;</span><b>%s</b>%s" % (
            mut, " ".join(teile), zusatz))
        tipp = "So geht der Text hinaus."
        if unbekannt:
            tipp += "\nNicht im Wörterbuch (Name, Ort – oder ein Tippfehler?): " + ", ".join(unbekannt)
        if self._vs_ersatz:
            tipp += "\nKlick auf den roten Vorschlag in Klammern: das Wort im Eingabefeld wird ersetzt."
        self.vorschau.setToolTip(tipp)

    def _vorschau_link(self, ziel):
        """Roten Vorschlag in der Vorschau angeklickt: das getippte Wort im Eingabefeld durch den Vorschlag ersetzen."""
        try:
            o, v = self._vs_ersatz[int(str(ziel).split(":", 1)[1])]
        except (ValueError, IndexError, AttributeError):
            return
        alt = self.eingabe.text()
        m = re.search(r"(?<![\w])%s(?![\w])" % re.escape(o), alt)
        if not m:
            return
        neu = alt[:m.start()] + v + alt[m.end():]
        self.eingabe.setText(neu)
        self.eingabe.setCursorPosition(m.start() + len(v))
        self.eingabe.setFocus()

    def _esc(self):
        """Esc: eine offene Vorschlagsliste schließen – sonst das Senden abbrechen."""
        if self.vs_fenster.isVisible():
            self.vs_fenster.hide()
        else:
            self.stop_wunsch.emit()

    def _vorschlag_zeigen(self, _text=""):
        """Über dem Eingabefeld die Wendungen zeigen, die mit dem gerade Getippten beginnen (nur bei
        KLARTEXT → CW). Ohne Auswahl ändert sich nichts – Enter sendet wie immer."""
        vor = self.eingabe.text()[:self.eingabe.cursorPosition()]
        v = cwk_klartext.vorschlaege(vor) if self.k_klartext.isChecked() else []
        if not v:
            self.vs_fenster.hide()
            return
        self.vs_liste = {k: (k, n) for k, cw, n in v}
        self.vs_fenster.zeigen(v, vor.split())

    def _vorschlag_nehmen(self, zeile):
        """Gewählten Vorschlag einsetzen: ersetzt die zuletzt getippten Wörter, die dazu gehören."""
        if zeile not in self.vs_liste:
            return
        wendung, n = self.vs_liste[zeile]
        text, pos = self.eingabe.text(), self.eingabe.cursorPosition()
        vor, nach = text[:pos], text[pos:]
        woerter = vor.split()
        anfang = " ".join(woerter[:-n])
        neu = (anfang + " " if anfang else "") + wendung + " "
        self.eingabe.setText(neu + nach.lstrip())
        self.eingabe.setCursorPosition(len(neu))
        self.vs_fenster.hide()

    def _senden(self):
        self.vs_fenster.hide()
        if self._tipp_text:
            return self._tipp_enter()
        text = self._umgesetzt()[0]
        if not text:
            if self.auto_aktiv:
                self.autoqso_wunsch.emit()        # Enter bei leerem Feld: SEMI-QSO weiter (bestätigen)
            return
        fehlt = cwk_bausteine.fehlende(text)
        if fehlt:
            self.statusBar().showMessage("Noch leer: %s – bitte ausfüllen." % ", ".join(fehlt), 8000)
            return
        self.eingabe.clear()
        self._hand_senden(text)

    def _hand_senden(self, text):
        """Einen Text senden, der zu keiner Taste des Ablaufs gehört (Eingabefeld, rosa Knöpfe)."""
        if self._contest_schluss_von_hand(text):
            # Im Contest statt F3 ein Gruß von Hand („TU 73“, „CU 55 XMAS“): damit ist das QSO zu Ende wie mit F3 –
            # es kommt genauso ins Log, sonst ginge es mit dem nächsten CQ verloren.
            if self._contest_senden(text):
                self._contest_schritt("tu")
            else:
                grund = self.statusBar().currentMessage() or "das Funkgerät hat den Text nicht angenommen"
                self.text_anhaengen("NICHT GESENDET – %s" % grund, "info")
            return
        self.senden_wunsch.emit(text)

    def _tipp_enter(self):
        """Enter nach mitgesendetem Text: der Rest geht noch hinaus, dann ist der Durchgang abgeschlossen."""
        feld = self.eingabe.text()
        rest = feld[len(self._tipp_text):] if feld.startswith(self._tipp_text) else ""
        if rest.strip():
            cw = cwk_klartext.gross(cwk_bausteine.einsetzen(rest, self.werte()))
            fehlt = cwk_bausteine.fehlende(cw)
            if fehlt:
                self.statusBar().showMessage("Noch leer: %s – bitte ausfüllen." % ", ".join(fehlt), 8000)
                return
            if not self._tipp_senden(cw):
                return
        ganz = " ".join(cwk_klartext.gross(cwk_bausteine.einsetzen(feld, self.werte())).split())
        schluss = self._contest_schluss_von_hand(ganz)
        self.eingabe.clear()
        self._tipp_schluss()
        if schluss:
            self._contest_schritt("tu")               # ein Gruß von Hand beendet das Contest-QSO wie F3

    def _contest_schluss_von_hand(self, text):
        """Ist dieser von Hand gegebene Text der Schluss des laufenden Contest-QSOs? Der Anrufer hat seinen Austausch
        gegeben (F3 wäre dran), und der Text ist ein Dank oder Gruß ohne Rapport."""
        if getattr(self, "auto_betrieb", "qso") != "contest" or getattr(self, "_contest_letzte", None) != "rapport":
            return False
        if not self.f_call.text().strip() or not self.f_austausch.text().strip():
            return False
        w = text.upper().replace("<", " ").replace(">", " ").split()
        if any(cwk_text.ist_contest_rapport(x) for x in w) or any(x.endswith("?") or x == "AGN" for x in w):
            return False
        return any(x in ("TU", "TNX", "TKS") or x in cwk_text._GRUSSWORT for x in w)

    def _contest_bausteine(self):
        """Knopf „Bausteine …“ im Betrieb CONTEST: die Einstellungen beim QSO-Baukasten öffnen, dort bei den
        Contest-Texten."""
        self.einst_reiter = "QSO-Baukasten"
        self.einstellungen_wunsch.emit()

    def _bausteine_bearbeiten(self):
        d = cwk_bausteine.BausteineDialog(self.bausteine, self.werte(), self.keyer_wpm, self)
        if d.exec_():
            self.bausteine = cwk_bausteine.laden()
            self._bausteine_knoepfe()

    # ---------- Anzeige ----------
    def _uhr(self):
        self.utc.setText(time.strftime("UTC %H:%M:%S", time.gmtime()))
        self._contest_lage()
        jetzt = time.time()
        # offenes Statistik-Fenster höchstens alle 2 s neu füllen, die Datei höchstens alle 30 s schreiben
        if self._stat_neu and self.stat_fenster is not None and self.stat_fenster.isVisible() \
                and jetzt - self._stat_zeit >= 2.0:
            self.stat_fenster.aktualisieren()
            self._stat_neu, self._stat_zeit = False, jetzt
        # Laufzeit des Programms für die Übersicht (Sprünge über 5 s, z. B. nach Ruhezustand, zählen nicht)
        dt = jetzt - self._lauf_zeit
        self._lauf_zeit = jetzt
        if 0 < dt < 5:
            self.statistik.laufzeit_hinzu(dt, jetzt)
        if self.stat_fenster is not None and self.stat_fenster.isVisible() and jetzt - self._stat_zeit >= 60.0:
            self.stat_fenster.aktualisieren()       # Laufzeit-Kachel einmal je Minute nachziehen
            self._stat_zeit = jetzt
        if self.statistik.schmutzig and jetzt - self.statistik.gespeichert >= 30.0:
            self.statistik.speichern()
        if self.baken.schmutzig and jetzt - self.baken.gespeichert >= 30.0:
            self.baken.speichern()
        if int(jetzt) % 60 == 0:
            self._baken_knopf()

    # ----- Google Übersetzer -----
    def google_adresse(self):
        """Adresse für Google Übersetzer mit dem empfangenen Text (Markierung im Empfang, sonst die letzten 1500
        Zeichen); leer, wenn es nichts zu übersetzen gibt."""
        text = self.dekoder.textCursor().selectedText().replace("\u2029", " ")
        if not text.strip():
            text = self.dekoder.toPlainText()[-1500:]
        text = " ".join(text.replace("\u258c", " ").split())[-1500:]      # ohne die Schreibmarke des Empfangs
        text = google_vorbereiten(text)
        if len(text) > 1500:                                # nach dem Ausschreiben wieder kürzen, am Wortanfang
            text = text[-1500:].split(" ", 1)[-1]
        if not text:
            return ""
        from urllib.parse import quote
        return "https://translate.google.com/?sl=auto&tl=%s&op=translate&text=%s" % (
            "en" if cwk_sprache.englisch() else "de", quote(text, safe=""))

    def _google(self):
        adresse = self.google_adresse()
        if not adresse:
            self.statusBar().showMessage("Google Übersetzer: im Empfang steht noch kein Text.", 5000)
            return
        QDesktopServices.openUrl(QUrl(adresse))
        self.statusBar().showMessage("Google Übersetzer im Browser geöffnet.", 5000)

    # ----- Band-Spektrum -----
    def _ref_menue(self):
        """Knopf REF: AUTO ein/aus oder ein fester REF-Pegel."""
        from PyQt5.QtWidgets import QMenu
        m = QMenu(self)
        a = m.addAction("AUTO – Rauschboden immer auf derselben Höhe")
        a.setCheckable(True)
        a.setChecked(self.k_ref.auto)
        a.triggered.connect(lambda an: self.ref_wunsch.emit("auto" if an else "hand"))
        m.addSeparator()
        for db in (10.0, 5.0, 0.0, -5.0, -10.0):
            b = m.addAction(("%+.0f dB" % db) if db else "0 dB")
            b.triggered.connect(lambda _=False, db=db: self.ref_wunsch.emit(db))
        m.addSeparator()
        m.addAction("Wert vom Funkgerät lesen").triggered.connect(lambda: self.ref_wunsch.emit("lesen"))
        un = getattr(self, "_menue_unter", None) or self.k_ref
        self._menue_unter = None
        m.exec_(un.mapToGlobal(un.rect().bottomLeft()))

    def ansicht_setzen(self, drei_d, merken=True):
        """Band-Spektrum normal oder räumlich (3D); merken: in den Einstellungen festhalten."""
        self.ansicht_3d = bool(drei_d)
        for d, b in self.k_ansicht.items():
            b.setChecked(d == self.ansicht_3d)
        self.panorama.ansicht_setzen(self.ansicht_3d)
        if merken:
            self.e["Wasserfall3D"] = self.ansicht_3d

    def palette_setzen(self, name, merken=True):
        """Farbpalette für beide Wasserfälle (Ton und Band-Spektrum); merken: in den Einstellungen festhalten."""
        if name not in cwk_wasserfall.PALETTEN_NAMEN:
            name = cwk_wasserfall.PALETTEN_NAMEN[0]
        self.wf_palette = name
        self.wasserfall.palette_setzen(name)
        self.panorama.palette_setzen(name)
        if merken:
            self.e["WasserfallPalette"] = name

    def _farbe_menue(self):
        """Knopf FARBE: Liste der Paletten, jede mit ihrem Farbverlauf als Streifen."""
        from PyQt5.QtGui import QIcon, QImage
        from PyQt5.QtWidgets import QMenu
        m = QMenu(self)
        jetzt = getattr(self, "wf_palette", cwk_wasserfall.PALETTEN_NAMEN[0])
        for schluessel, name, _stufen in cwk_wasserfall.PALETTEN:
            lut = cwk_wasserfall.palette(schluessel)
            bild = QImage(96, 12, QImage.Format_RGB32)
            for x in range(96):
                for y in range(12):
                    bild.setPixel(x, y, lut[int(x * 255 / 95)])
            a = m.addAction(QIcon(QPixmap.fromImage(bild)), name)
            a.setCheckable(True)
            a.setChecked(schluessel == jetzt)
            a.triggered.connect(lambda _=False, s=schluessel: self.palette_setzen(s))
        m.setStyleSheet("QMenu { icon-size: 96px; }")
        un = getattr(self, "_menue_unter", None) or self.k_farbe
        self._menue_unter = None
        m.exec_(un.mapToGlobal(un.rect().bottomLeft()))

    def ref_anzeige(self, wert=None, auto=None):
        """REF-Knopf beschriften: Wert vom Funkgerät (dB) und ob AUTO läuft."""
        if wert is not None:
            self.k_ref.wert = float(wert)
        if auto is not None:
            self.k_ref.auto = bool(auto)
        self.k_ref.beschriften()
        self.k_ref.raise_()

    def _pan_knopf_text(self):
        band = self.wf_stapel.currentIndex() == 1 and getattr(self, "band_fenster", None) is None
        self.k_pan.setText("TON" if band else "BAND")
        self.k_pan.setToolTip(("Zurück zum Wasserfall des Tons (Alt+P)." if band else
                               "Band-Spektrum vom Funkgerät zeigen: das ganze Band wie auf dem Bildschirm des\n"
                               "Funkgeräts, groß am PC. Klick auf ein Signal stellt das Funkgerät darauf ab (Alt+P)."))
        self.k_pan.move(max(0, self.wf_stapel.width() - self.k_pan.width() - 6), 4)
        self.k_pan.raise_()
        k = getattr(self, "k_gross", None)
        if k is not None:
            k.setToolTip("Band-Spektrum in einem eigenen, großen Fenster – beliebig groß zu ziehen, auch auf einem\n"
                         "zweiten Bildschirm. Hier bleibt der Wasserfall des Tons. Fenster schließen: zurück hierher.")
            k.move(max(0, self.k_pan.x() - k.width() - 6), 4)
            k.raise_()
        kf = getattr(self, "k_farbe", None)
        if F.thema() == "messplatz":
            for b in list(self.k_ansicht.values()) + [kf]:
                if b is not None:
                    b.hide()
            for wahl in (self.panorama.w_spanne, self.panorama.w_tempo):
                wahl.hide()
            kf = None
        if kf is not None:
            links = k if (k is not None and k.isVisibleTo(self.wf_stapel)) else self.k_pan
            kf.move(max(0, links.x() - kf.width() - 6), 4)
            kf.raise_()
            x = kf.x()
            for d in (True, False):                          # 3D und NORMAL links neben FARBE – nur beim Band-Spektrum
                b = self.k_ansicht[d]
                x -= b.width() + (6 if d else 0)
                b.move(max(0, x), 4)
                b.setVisible(band)
                b.raise_()

    def _schalter_schatten(self):
        """Messplatz: jeder Taster wirft einen weichen Schatten nach unten."""
        if F.thema() != "messplatz":
            return
        from PyQt5.QtWidgets import QGraphicsDropShadowEffect
        for b in self.findChildren(QPushButton):
            if b.graphicsEffect() is None and not b.property("schatten"):
                ef = QGraphicsDropShadowEffect(b)
                ef.setBlurRadius(7)
                ef.setOffset(0, 3)
                ef.setColor(QColor(30, 24, 14, 110))
                b.setGraphicsEffect(ef)
                b.setProperty("schatten", True)

    def showEvent(self, e):
        super().showEvent(e)
        if not getattr(self, "_oben_gesetzt", False):
            # Erst jetzt hat das Fenster seine Größe: die gespeicherte Höhe genau so setzen (vorher würde Qt sie
            # beim ersten Anpassen anteilig verschieben)
            self._oben_gesetzt = True
            QTimer.singleShot(0, self._oben_hoehe_setzen)
            QTimer.singleShot(50, self._schalter_schatten)

    def _oben_hoehe_setzen(self):
        s = self.senkrecht.sizes()
        if not s:
            return
        ges = sum(s)
        h = min(self.oben_hoehe, max(110, ges - 300))
        if ges > 0 and abs(s[0] - h) > 2:
            self.senkrecht.setSizes([h, ges - h])

    # ---------- Automatisch CQ (F12) ----------
    AUTOCQ_MAX = 40            # so oft höchstens hintereinander ohne Antwort, dann Schluss (der Operator muss dabei sein)
    AUTOCQ_BELEGT = 25.0       # so lange höchstens auf Ruhe warten – wird die ganze Zeit gesendet, ist die Frequenz belegt

    def autocq_pause(self):
        try:
            return max(2, min(15, int(self.e.get("AutoCqPause", 4) or 4)))
        except (TypeError, ValueError):
            return 4

    def _autocq_knopf(self):
        k = getattr(self, "k_autocq", None)
        if k is None:
            return
        k.blockSignals(True)
        k.setChecked(self.autocq_an)
        k.blockSignals(False)
        k.setText("F12  AUTO-CQ %d s%s" % (self.autocq_pause(), (" · %d" % self._autocq_n) if self.autocq_an else ""))
        k.setToolTip("Automatisch CQ (F12): ruft CQ, hört %d s, ruft wieder – bis eine Station antwortet. Dann hört es\n"
                     "auf, ihr Rufzeichen steht im Feld CALL, und du gibst selbst F2 (Rapport und Nummer).\n"
                     "Es hört auch auf bei: F12, STOP oder Esc, einer anderen Taste, Tippen, verstellter Frequenz,\n"
                     "Sendesperre – und nach %d× CQ ohne Antwort. Solange jemand auf der Frequenz sendet, wartet es.\n"
                     "Mausrad auf dem Knopf: Pause 2 bis 15 s. Bleib am Gerät: das QSO führst du selbst."
                     % (self.autocq_pause(), self.AUTOCQ_MAX))

    def autocq_umschalten(self, an):
        if not an:
            self.autocq_aus("aus")
            return
        if cwk_bandplan.notfall_aktiv():
            self.statusBar().showMessage("Im Notfall-Modus ist AUTO-CQ aus.", 8000)
            self._autocq_knopf()
            return
        if getattr(self, "auto_betrieb", "qso") != "contest" or self.auf_funken():
            self._autocq_knopf()
            return
        if self.auto_aktiv:
            self.statusBar().showMessage("SEMI-QSO läuft – erst beenden, dann AUTO-CQ.", 6000)
            self._autocq_knopf()
            return
        if not self.e.get("SofortSenden", True):
            self.statusBar().showMessage("AUTO-CQ braucht den Haken „sofort“ (die Tasten senden gleich).", 8000)
            self._autocq_knopf()
            return
        if self.f_call.text().strip() and getattr(self, "_contest_letzte", None) not in (None, "cq", "tu"):
            self.statusBar().showMessage("Ein QSO läuft noch (%s) – erst zu Ende führen oder RESET." % self.f_call.text().strip(), 8000)
            self._autocq_knopf()
            return
        self.autocq_an = True
        self._autocq_n = 0
        self._autocq_rx = 0.0
        self._autocq_seit = time.time()
        self._autocq_vorher = self.tx_liste[-1] if self.tx_liste else None
        if not getattr(self, "_autocq_erklaert", False):
            self._autocq_erklaert = True
            self.text_anhaengen("AUTO-CQ an: CQ wird wiederholt, bis eine Station antwortet. Dann gibst du selbst F2 – "
                                "jedes QSO beginnst du selbst (so verlangen es die Contest-Regeln). F12 oder Esc beendet es.", "info")
        self._autocq_uhr.start()
        self._autocq_cq()

    # ---------- Notfall-Modus ----------
    def _notfall_leiste(self):
        """Rote Anzeige unten rechts, solange der Notfall-Modus gilt – mit Knopf zum Beenden."""
        if getattr(self, "_nf_uhr", None) is not None:
            return
        self._nf_text = QLabel("")
        self._nf_text.setStyleSheet("QLabel{background:#b91c1c; color:white; font-weight:bold; padding:2px 8px}")
        self._nf_ende = QPushButton("Notfall beenden")
        self._nf_ende.setStyleSheet("QPushButton{background:#fef2f2; color:#7f1d1d; padding:1px 8px}")
        self._nf_ende.clicked.connect(self.notfall_beenden)
        for w in (self._nf_text, self._nf_ende):
            w.hide()
            self.statusBar().addPermanentWidget(w)
        self._nf_uhr = QTimer(self)
        self._nf_uhr.setInterval(1000)
        self._nf_uhr.timeout.connect(self._notfall_takt)

    def _notfall_log(self, text):
        import sys
        for n in ("cwk_main", "__main__"):
            f = getattr(sys.modules.get(n), "log", None)
            if f:
                f(text)
                break
        try:
            self.statusBar().showMessage(text, 20000)
        except Exception:
            pass

    def notfall_dialog(self, eltern=None):
        """Notfall-Modus auf Wunsch einschalten: nur nach ausdrücklicher Bestätigung, zeitlich begrenzt."""
        from PyQt5.QtWidgets import QInputDialog
        self._notfall_leiste()
        if cwk_bandplan.notfall_aktiv():
            self.statusBar().showMessage("Der Notfall-Modus ist schon eingeschaltet.", 6000)
            return
        text = ("NUR bei Gefahr für Leben oder Gesundheit, wenn es keinen anderen Weg gibt.\n\n"
                "Zuerst den Notruf 112 wählen.\n\n"
                "Der Notfall-Modus hebt für %d Minuten die Sendesperren der CW-Konsole auf: Lizenzklasse, Bandplan, "
                "Bakenbereiche. Die Verantwortung liegt bei dir. Außerhalb eines echten Notfalls ist Senden "
                "außerhalb deiner Zulassung nicht erlaubt.\n\n"
                "AUTO-CQ bleibt aus. Zum Einschalten NOTFALL eintippen:" % cwk_bandplan.NOTFALL_MINUTEN)
        wort, ok = QInputDialog.getText(eltern or self, "Notfall-Modus", text)
        if not ok or wort.strip().upper() != "NOTFALL":
            if ok:
                self.statusBar().showMessage("Notfall-Modus nicht eingeschaltet (Bestätigung stimmt nicht).", 8000)
            return
        cwk_bandplan.notfall_an()
        if getattr(self, "autocq_an", False):
            self.autocq_aus("Notfall-Modus")
        self._notfall_log("NOTFALL-MODUS EIN – Sendesperren aufgehoben für %d Minuten (%s UTC)" % (
            cwk_bandplan.NOTFALL_MINUTEN, time.strftime("%H:%M", time.gmtime())))
        self._nf_text.show()
        self._nf_ende.show()
        self._nf_uhr.start()
        self._notfall_takt()

    def notfall_beenden(self):
        self._notfall_leiste()
        if cwk_bandplan.notfall_aktiv():
            cwk_bandplan.notfall_aus()
            self._notfall_log("NOTFALL-MODUS AUS – Sendesperren gelten wieder (%s UTC)" % time.strftime("%H:%M", time.gmtime()))
        self._nf_uhr.stop()
        self._nf_text.hide()
        self._nf_ende.hide()

    def _notfall_takt(self):
        rest = cwk_bandplan.notfall_rest()
        if rest <= 0:
            self.notfall_beenden()
            self.statusBar().showMessage("Notfall-Modus beendet – die Sendesperren gelten wieder.", 15000)
            return
        self._nf_text.setText("NOTFALL-MODUS – noch %d:%02d" % (rest // 60, rest % 60))

    def autocq_aus(self, grund=""):
        if not getattr(self, "autocq_an", False):
            self._autocq_knopf()
            return
        self.autocq_an = False
        self._autocq_uhr.stop()
        self._autocq_knopf()
        if grund:
            self.statusBar().showMessage("AUTO-CQ aus – %s." % grund, 10000)

    def _autocq_cq(self):
        """Ein CQ senden (über die Taste F1 – mit allen Prüfungen: Funkgerät, CW, Bandgrenzen der Lizenzklasse)."""
        if self._autocq_n >= self.AUTOCQ_MAX:
            self.autocq_aus("%d× CQ ohne Antwort" % self.AUTOCQ_MAX)
            return
        self._autocq_n += 1
        self._autocq_vorher = self.tx_liste[-1] if self.tx_liste else None      # die Liste rechts wird gekürzt: Eintrag merken
        self._autocq_selbst = True
        try:
            self.contest_taste("cq")
        finally:
            self._autocq_selbst = False
        self._autocq_gesendet = time.time()
        self._autocq_knopf()
        t = self._autocq_neu()
        if t is not None and t["status"] not in ("laeuft", "fertig"):   # nicht verbunden, nicht in CW, Sendesperre …
            self.autocq_aus("nicht gesendet: %s" % t["status"])

    def _autocq_neu(self):
        """Der Eintrag rechts zum letzten AUTO-CQ – None, solange das Senden noch nicht begonnen hat."""
        t = self.tx_liste[-1] if self.tx_liste else None
        return None if t is None or t is self._autocq_vorher else t

    def _autocq_takt(self):
        if not self.autocq_an:
            self._autocq_uhr.stop()
            return
        if cwk_bandplan.notfall_aktiv():
            self.autocq_aus("Notfall-Modus")
            return
        if getattr(self, "auto_betrieb", "qso") != "contest" or self.auto_aktiv:
            self.autocq_aus("Betrieb gewechselt")
            return
        if self._sendet_gerade():
            return
        jetzt = time.time()
        t = self._autocq_neu()
        if t is not None and t["status"] not in ("fertig", "laeuft"):
            self.autocq_aus("Senden %s" % t["status"])                      # abgebrochen, Sendesperre …
            return
        if t is None:
            if jetzt - self._autocq_gesendet > 8.0:
                self.autocq_aus("das Funkgerät hat das CQ nicht gesendet")
            return                                    # das CQ ist noch nicht angelaufen
        call = self.f_call.text().strip()
        if call:
            self.autocq_aus("%s ruft – jetzt F2 (Rapport und Nummer)" % call)
            return
        if self.eingabe.text().strip():
            self.autocq_aus("Text im Eingabefeld")
            return
        ende = getattr(self, "_tx_ende_zeit", 0.0) or 0.0
        pause = self.autocq_pause()
        if jetzt - ende < pause or jetzt - getattr(self, "_autocq_rx", 0.0) < pause:
            if jetzt - ende > self.AUTOCQ_BELEGT:
                self.autocq_aus("auf der Frequenz wird gesendet – belegt?")
            return
        self._autocq_cq()

    # ---------- Automatisch anrufen (Umschalt+F4) ----------
    AUTORUF_MAX = 15           # so oft höchstens anrufen, dann Schluss
    AUTORUF_OHNE_CQ = 60.0     # ruft die Station so lange kein CQ mehr, hört es auf

    def _autoruf_knopf(self):
        k = getattr(self, "k_autoruf", None)
        if k is None:
            return
        k.blockSignals(True)
        k.setChecked(self.autoruf_an)
        k.blockSignals(False)
        k.setText("⇧F4  AUTO-RUF%s" % ((" %s · %d" % (self._autoruf_call, self._autoruf_n)) if self.autoruf_an else ""))
        k.setToolTip("Automatisch anrufen (Umschalt+F4): die Station im Feld CALL ruft CQ – nach jedem ihrer CQ geht\n"
                     "dein Rufzeichen hinaus (wie F4), bis sie dir antwortet. Dann hört es auf, und Rapport und Nummer\n"
                     "gibst du selbst mit F5. Arbeitet sie zwischendurch eine andere Station, wartet es auf ihr nächstes CQ.\n"
                     "Es hört auch auf bei: Umschalt+F4, STOP oder Esc, einer anderen Taste, Tippen, verstellter Frequenz,\n"
                     "Sendesperre, %d× anrufen ohne Antwort – und wenn sie %d s lang kein CQ mehr ruft."
                     % (self.AUTORUF_MAX, int(self.AUTORUF_OHNE_CQ)))

    def autoruf_umschalten(self, an):
        if not an:
            self.autoruf_aus("aus")
            return
        if getattr(self, "auto_betrieb", "qso") != "contest" or self.auf_funken():
            self._autoruf_knopf()
            return
        call = self.f_call.text().strip().upper()
        grund = None
        if not call:
            grund = "erst die Station, die CQ ruft, ins Feld CALL (Klick auf ihr Rufzeichen oder eintippen)"
        elif self.auto_aktiv:
            grund = "SEMI-QSO läuft – erst beenden"
        elif not self.e.get("SofortSenden", True):
            grund = "braucht den Haken „sofort“"
        elif self.dupe_pruefer and self.dupe_pruefer(call):
            grund = "%s steht in diesem Contest schon im Log (DUPE)" % call
        elif getattr(self, "_contest_letzte", None) not in (None, "sp_anruf"):
            grund = "ein QSO läuft noch – erst zu Ende führen oder RESET"
        if grund:
            self.statusBar().showMessage("AUTO-RUF: %s." % grund, 10000)
            self._autoruf_knopf()
            return
        if self.autocq_an:
            self.autocq_aus("AUTO-RUF")
        self.autoruf_an = True
        self._autoruf_call = call
        self._autoruf_n = 0
        self._autoruf_cq = time.time()                # zuletzt ein CQ von ihr (der Start zählt wie eins)
        self._autoruf_vorher = self.tx_liste[-1] if self.tx_liste else None
        self._autoruf_gesendet = 0.0
        self._autoruf_bereit = True                   # sie hat gerade CQ gerufen: gleich anrufen, sobald sie fertig ist
        if not getattr(self, "_autoruf_erklaert", False):
            self._autoruf_erklaert = True
            self.text_anhaengen("AUTO-RUF an: nach jedem CQ von %s geht dein Rufzeichen hinaus, bis sie dir antwortet. "
                                "Dann gibst du selbst F5 (so verlangen es die Contest-Regeln). Umschalt+F4 oder Esc beendet es." % call, "info")
        self._autoruf_uhr.start()
        self._autoruf_knopf()

    def autoruf_aus(self, grund=""):
        if not getattr(self, "autoruf_an", False):
            self._autoruf_knopf()
            return
        self.autoruf_an = False
        self._autoruf_uhr.stop()
        self._autoruf_knopf()
        if grund:
            self.statusBar().showMessage("AUTO-RUF aus – %s." % grund, 10000)
            if grund not in ("aus", "STOP", "eine Taste gedrückt"):
                self.text_anhaengen("AUTO-RUF aus – %s." % grund, "info")       # bleibt stehen (die Statuszeile wechselt)

    def _autoruf_antwort(self, woerter):
        """Hat die Station mir geantwortet – mit meinem Rufzeichen oder einem Teil davon („DN9?“, „?REH“)?"""
        mein = (self.e["MeinRufzeichen"] or "").upper()
        if not mein:
            return False
        for w in woerter:
            if w == mein or self._ist_mein(w):
                return True
            if "?" in w:
                vorn, hinten = w.split("?")[0], w.split("?")[-1]
                if (len(vorn) >= 2 and mein.startswith(vorn)) or (len(hinten) >= 2 and mein.endswith(hinten)):
                    return True
        return False

    def _autoruf_takt(self):
        if not self.autoruf_an:
            self._autoruf_uhr.stop()
            return
        if getattr(self, "auto_betrieb", "qso") != "contest" or self.auto_aktiv:
            self.autoruf_aus("Betrieb gewechselt")
            return
        jetzt = time.time()
        if self.f_call.text().strip().upper() != self._autoruf_call:
            self.autoruf_aus("Feld CALL geändert")
            return
        if self.eingabe.text().strip():
            self.autoruf_aus("Text im Eingabefeld")
            return
        if self._sendet_gerade():
            return
        t = self.tx_liste[-1] if self.tx_liste else None
        if t is not None and t is not self._autoruf_vorher and t["status"] not in ("fertig", "laeuft"):
            self.autoruf_aus("nicht gesendet: %s" % t["status"])
            return
        w = " ".join(getattr(self, "_rx_ruf", "").split()).upper().split()
        if self._autoruf_n and self._autoruf_antwort(w):
            self.autoruf_aus("%s antwortet dir – jetzt F5 (Rapport und Nummer)" % self._autoruf_call)
            return
        # ein neues CQ von ihr (seit meinem letzten Anruf): „CQ …“, „TEST …“ oder „TU <ihr Rufzeichen>“
        if self._autoruf_call in w and any(x in w for x in ("CQ", "TEST", "TU")):
            self._autoruf_bereit = True
            self._autoruf_cq = jetzt
        if jetzt - self._autoruf_cq > self.AUTORUF_OHNE_CQ:
            self.autoruf_aus("%s ruft seit %d s kein CQ mehr" % (self._autoruf_call, int(self.AUTORUF_OHNE_CQ)))
            return
        if not self._autoruf_bereit:
            return
        # erst, wenn sie fertig ist (kurz nichts mehr gelesen) – nicht in ihr CQ hinein
        if jetzt - getattr(self, "_autocq_rx", 0.0) < 0.8 or jetzt - getattr(self, "_tx_ende_zeit", 0.0) < 0.8:
            return
        if self._autoruf_n >= self.AUTORUF_MAX:
            self.autoruf_aus("%d× angerufen ohne Antwort" % self.AUTORUF_MAX)
            return
        self._autoruf_n += 1
        self._autoruf_bereit = False
        self._autoruf_vorher = self.tx_liste[-1] if self.tx_liste else None
        self._autoruf_selbst = True
        try:
            self.contest_taste("sp_anruf")
        finally:
            self._autoruf_selbst = False
        self._autoruf_gesendet = jetzt
        self._autoruf_knopf()
        t = self.tx_liste[-1] if self.tx_liste else None
        if t is not None and t is not self._autoruf_vorher and t["status"] not in ("fertig", "laeuft"):
            self.autoruf_aus("nicht gesendet: %s" % t["status"])

    def _stations_stand(self, call):
        """Für die Stationsliste: „gearbeitet“ (im Contest: Dupe; sonst: steht schon im Logbuch) oder „offen“."""
        try:
            art, _text, _tipp = self._schon_gearbeitet(call)
        except Exception:
            art = None
        return "gearbeitet" if art in ("dupe", "vorher") else "offen"

    def _schon_gearbeitet(self, call):
        """Für die Tafel GEGENSTATION: (Art, Text, Tooltip). Im Contest ein DUPE (in diesem Contest auf diesem Band
        schon gearbeitet) – sonst, ob und wann diese Station schon einmal im Logbuch steht."""
        call = (call or "").upper()
        if not call:
            return None, "", ""
        if getattr(self, "auto_betrieb", "qso") == "contest" and self.dupe_pruefer:
            alt = self.dupe_pruefer(call)
            if alt:
                zeit = (alt.get("TIME_ON", "") + "0000")[:4]
                wann = ("%s:%s UTC, " % (zeit[:2], zeit[2:])) if alt.get("TIME_ON") else ""
                nr = str(alt.get("STX") or "–")
                nr = "%03d" % int(nr) if nr.isdigit() else nr
                if not alt.get("STX") and alt.get("STX_STRING"):
                    nr = alt["STX_STRING"]               # Contest mit Zone: was du damals gegeben hast
                return ("dupe", "in diesem Contest schon gearbeitet (%sNr. %s) – nicht noch einmal" % (wann, nr),
                        "Ein zweites QSO mit derselben Station auf demselben Band zählt im Contest nicht.")
        recs = self.gearbeitet_pruefer(call) if self.gearbeitet_pruefer else []
        if not recs:
            return None, "", ""
        schl = lambda q: q.get("QSO_DATE", "") + (q.get("TIME_ON", "") + "000000")[:6]
        q = max(recs, key=schl)
        d, z = q.get("QSO_DATE", ""), (q.get("TIME_ON", "") + "0000")[:4]
        datum = "%s.%s.%s" % (d[6:8], d[4:6], d[:4]) if len(d) == 8 else d
        baender = sorted({(x.get("BAND") or "").lower() for x in recs if x.get("BAND")}, key=lambda b: (len(b), b))
        text = "schon gearbeitet: %d× · zuletzt %s %s:%s UTC%s" % (len(recs), datum, z[:2], z[2:],
                                                                     (", " + (q.get("BAND") or "").lower()) if q.get("BAND") else "")
        tipp = "Bänder: %s" % ", ".join(baender) if baender else ""
        return "vorher", text, tipp

    def band_an(self):
        """Wird das Band-Spektrum gerade gezeigt (hier oder im eigenen Fenster)?"""
        return self.band_fenster is not None or self.wf_stapel.currentIndex() == 1

    def _band_gross(self):
        """Knopf GROSS: das Band-Spektrum in ein eigenes Fenster. Hier bleibt der Wasserfall des Tons."""
        if self.band_fenster is not None:
            self.band_fenster.showNormal() if self.band_fenster.isMinimized() else None
            self.band_fenster.raise_()
            self.band_fenster.activateWindow()
            return
        war_an = self.band_an()
        fen = BandFenster(self)
        fen.zu.connect(self._band_fenster_zu)
        self.wf_stapel.removeWidget(self.panorama)
        fen.layout().addWidget(self.panorama)
        self.panorama.show()
        self.band_fenster = fen
        self.wf_stapel.setCurrentIndex(0)
        g = self.e.get("BandFenster") or []
        if len(g) == 4 and g[2] >= 400 and g[3] >= 200:
            fen.setGeometry(int(g[0]), int(g[1]), int(g[2]), int(g[3]))
        else:
            fen.resize(max(900, self.width() - 120), max(420, int(self.height() * 0.6)))
        fen.show()
        if not war_an:
            self.panorama_wunsch.emit(True)
        self._pan_knopf_text()

    def _band_zurueck(self):
        """Band-Spektrum aus dem eigenen Fenster zurück in den Platz über den Bändern."""
        fen = self.band_fenster
        if fen is None:
            return
        self.band_fenster = None
        r = fen.normalGeometry() if fen.isFullScreen() else fen.geometry()
        self.e["BandFenster"] = [r.x(), r.y(), r.width(), r.height()]
        self.e.speichern()
        fen.layout().removeWidget(self.panorama)
        self.wf_stapel.insertWidget(1, self.panorama)
        fen.zu.disconnect()
        fen.hide()
        fen.deleteLater()

    def _band_fenster_zu(self):
        """Das große Fenster wurde geschlossen: das Band-Spektrum kommt zurück und bleibt an."""
        self._band_zurueck()
        self.panorama_zeigen(True)

    def _oben_hoehe_merken(self):
        if not self.senkrecht.sizes():
            return
        h = self.senkrecht.sizes()[0]
        if h >= 110 and h != self.e.get("HoeheOben"):
            self.e["HoeheOben"] = int(h)
            self.e.speichern()
        self.oben_hoehe = h

    def _panorama_umschalten(self):
        if self.band_fenster is not None:              # BAND, während es im großen Fenster steht: zurück hierher
            self._band_zurueck()
            self.panorama_zeigen(True)
            return
        an = self.wf_stapel.currentIndex() == 0
        self.panorama_zeigen(an)
        self.panorama_wunsch.emit(an)

    def panorama_zeigen(self, an):
        """Zwischen Ton-Wasserfall und Band-Spektrum umschalten (nur die Anzeige). Aus: auch das große Fenster zu."""
        if not an and self.band_fenster is not None:
            self._band_zurueck()
        self.wf_stapel.setCurrentIndex(1 if an and self.band_fenster is None else 0)
        self._pan_knopf_text()

    def frequenz_setzen(self, hz, mode=""):
        if self.autocq_an and hz and getattr(self, "rig_hz", None) and abs(hz - self.rig_hz) > 50:
            self.autocq_aus("Frequenz verstellt")
        if self.autoruf_an and hz and getattr(self, "rig_hz", None) and abs(hz - self.rig_hz) > 50:
            self.autoruf_aus("Frequenz verstellt")
        self.rig_hz = hz or None
        self.band_anzeigen(hz)
        self.vfo.setzen(hz)
        self.vfo.art_zeigen(mode if hz else "")
        self.panorama.hz_setzen(hz)
        if not hz:
            self.frequenz.setText("")
        else:
            self.frequenz.setText(frequenz_text(hz))
        self.betriebsart.setText(mode)
        self._bereich_zeigen(hz)
        ok = mode.upper().startswith("CW")
        self.betriebsart.setStyleSheet("font-weight: bold; padding: 2px 6px; border-radius: 4px; color: %s; border: 1px solid %s;"
                                       % (F.f("gruen") if ok else F.f("orange"), F.f("gruen_rand") if ok else F.f("orange")))

    def verbindung_setzen(self, ok, text):
        """Kurz im Kopf (erster Satz), der ganze Text als Hinweis beim Darüberfahren."""
        self.verbindung.setText("● Verbunden" if ok else "○ Nicht verbunden")
        self._verbindung_text = text
        self.verbindung.setToolTip("%s\n%s" % (text, self.station.text()))
        self.verbindung.setStyleSheet("color: %s; font-weight: bold; padding: 0 8px;" % (F.f("gruen") if ok else F.f("orange")))

    def zustand(self, d):
        """Kacheln aus dem Decoder: lock (suche/lock/schwach), pitch, dpitch, wpm, snr, afc."""
        self._letzter_z = d
        if self.filter_fenster is not None and self.filter_fenster.isVisible():
            self.filter_fenster.lage_setzen(d.get("tf_mitte"), self.k_ton.isChecked())
        lock = d.get("lock", "suche")
        if lock == "lock":
            self.k_lock.setzen("LOCK", "Signal gefasst", "gut", F.f("gruen"))
        elif lock == "schwach":
            self.k_lock.setzen("SCHWACH", "Signal unsicher", "warn", F.f("orange"))
        else:
            self.k_lock.setzen("SUCHE", "kein Signal", None, F.f("text_mut"))
            self.k_lock.setProperty("zustand", "")
        self.wasserfall.dec_hz = d.get("filter_hz")
        if d.get("pitch"):
            self.k_pitch.setzen("%d Hz" % round(d["pitch"]), "AFC %+d Hz" % round(d.get("dpitch", 0)) if self.k_afc.property("zustand") == "an" else "fest")
            self.wasserfall.pitch = d["pitch"]
            if hasattr(self, "oszi"):
                self.oszi.ton_hz = float(d["pitch"])
        if lock == "suche":
            # ohne gefasstes Signal sind Tempo und SNR nur Rauschen – nichts Falsches anzeigen
            self.k_wpm.setzen("–", "automatisch" if self.k_auto.isChecked() else "fest")
            self.k_snr.setzen("– dB", "·", "")
        else:
            if d.get("wpm"):
                self.k_wpm.setzen("%d" % round(d["wpm"]), "automatisch" if self.k_auto.isChecked() else "fest")
            if d.get("snr") is not None:
                s = max(-20.0, min(60.0, d["snr"]))
                self.k_snr.setzen("%d dB" % round(s), "▮" * max(0, min(10, int(s / 3))) or "·",
                                  "gut" if s >= 10 else ("warn" if s >= 4 else ""))
        self.wasserfall.update()

    def senden_zustand(self, an):
        if an:
            self.k_zustand.setzen("SENDEN", "Esc = Stopp", "rot", F.f("rot"))
        else:
            self.k_zustand.setzen("EMPFANG", "", "", None)
        self.smeter.senden(an)
        fertig = self.swr_merker.senden(an)
        self._swr_zeigen()
        if fertig and fertig[0] > SwrMerker.WARN:
            t = "SWR %.1f beim letzten Senden (ca. %d W) – Antenne und Kabel prüfen" % (fertig[0], round(fertig[1]))
            self.statusBar().showMessage(t, 15000)
            protokoll = getattr(self, "protokoll", None)            # vom Programm gesetzt: Zeile ins Protokoll
            if protokoll:
                protokoll(t)

    def swr_messung(self, w):
        """Messwerte vom Funkgerät (beim Senden mit SWR und Leistung) – für die Kachel SWR."""
        if self.swr_merker.messung(w):
            self._swr_zeigen()

    def _swr_zeigen(self):
        wert, unter, zustand = self.swr_merker.anzeige()
        farbe = {"rot": F.f("rot"), "warn": F.f("orange"), "gut": F.f("gruen")}.get(zustand)
        self.k_swr.setzen(wert, unter, zustand, farbe)

    def bk_setzen(self, art):
        self.k_bk.setzen({"semi": "SEMI", "full": "FULL", "aus": "AUS"}.get(art, "–"), "vom Funkgerät",
                         "an" if art in ("semi", "full") else "")

    def keyer_setzen(self, wpm):
        self.keyer_wpm = int(wpm)
        self.k_keyer.setzen("%d" % self.keyer_wpm)

    def _keyer_rad(self, d):
        self.keyer_setzen(max(6, min(48, self.keyer_wpm + d)))
        self.keyer_wunsch.emit(self.keyer_wpm)

    def _afc_umschalten(self):
        an = self.k_afc.property("zustand") != "an"
        self.k_afc.setzen("EIN" if an else "AUS", "%d–%d Hz" % (self.e["AfcVon"], self.e["AfcBis"]) if an else "Pitch fest",
                          "an" if an else "")
        self.wasserfall.afc_an = an
        self.wasserfall.update()
        self.afc_wunsch.emit(an)

    # ---------- Gesendet (rechts) ----------
    def tx_beginnen(self, text, tipp=False):
        """Eine Aussendung beginnt: neuer Eintrag rechts; links beginnt die Antwort in einer neuen Zeile.
        tipp: beim Tippen mitgesendet – der Text wächst noch (tx_text_setzen), und wer langsam tippt, bekommt
        trotzdem eine Zeile: das nächste Stück desselben Durchgangs kommt an den Eintrag davor."""
        self._tipp_uhr.stop()
        t = self.tx_liste[-1] if self.tx_liste else None
        if tipp and t is not None and t.get("tipp") and t["status"] == "fertig" and self._tipp_offen:
            t["basis"] = len(t["text"])
            t.update(text=t["text"] + text, status="laeuft", n=t["basis"], m=t["basis"], wartend=text)
        else:
            t = {"utc": time.strftime("%H:%M:%S", time.gmtime()), "text": text, "status": "laeuft",
                 "n": 0, "m": 0, "wartend": text, "tipp": bool(tipp), "basis": 0, "seg": None, "seg_ab": 0}
            self.tx_liste.append(t)
            del self.tx_liste[:-200]
        self._tx_segment(t)
        self._tx_zeichnen()

    def _tx_segment(self, t):
        """Die Aussendung links im Empfang zeigen – so weit, wie sie gegeben ist: die Zeile baut sich mit dem Geben
        auf (bis zum Zeichen, das gerade läuft), am Ende steht der ganze Text, nach einem Abbruch nur das Gegebene.
        Steht inzwischen etwas anderes darunter, geht es in einer neuen Zeile weiter."""
        if t["status"] == "fertig":
            grenze = len(t["text"])
        else:
            grenze = t["m"] if t["status"] == "laeuft" else t["n"]
        alt = t.get("seg")
        if alt is not None and not (self.segmente and self.segmente[-1] == ("tx", alt)):
            t["seg_ab"] += len(alt)                   # inzwischen steht anderes darunter
            alt = t["seg"] = None
        sicht = t["text"][t["seg_ab"]:max(grenze, t["seg_ab"])]
        if alt is None:
            if sicht or not t.get("seg_da"):          # der Anfang zeigt sich sofort (leere Zeile „▶“), später nur mit Text
                t["seg"], t["seg_da"] = sicht, True
                self.text_anhaengen(sicht, "tx")
        elif sicht != alt:
            t["seg"] = sicht
            self.segmente[-1] = ("tx", sicht)
            self._zeichnen()

    def tx_text_setzen(self, text):
        """Getippte Aussendung: ihr Text ist gewachsen (oder hinten gekürzt)."""
        t = self.tx_liste[-1] if self.tx_liste else None
        if t is None or not t.get("tipp") or t["status"] != "laeuft":
            return
        t["text"] = t["text"][:t["basis"]] + text
        t["seg_ab"] = min(t["seg_ab"], len(t["text"]))
        self._tx_segment(t)
        self._tx_zeichnen()

    def sende_fortschritt(self, gesendet, aktuell, wartend, rest_s=None):
        if not self.tx_liste or self.tx_liste[-1]["status"] != "laeuft":
            return
        t = self.tx_liste[-1]
        b = t.get("basis", 0)
        t["n"], t["m"], t["wartend"] = b + len(gesendet), b + len(gesendet) + len(aktuell), wartend
        if "seg_ab" in t:
            self._tx_segment(t)                       # links im Empfang wächst die Zeile mit
        self.restzeit.setText("" if not rest_s else "noch %.1f s" % rest_s)
        self._tx_zeichnen()

    def tx_ende(self, text, wie):
        for t in reversed(self.tx_liste):
            if t["status"] == "laeuft":
                t["status"] = wie
                t["n"] = t["m"] = len(t["text"]) if wie == "fertig" else t["n"]
                if "seg_ab" in t:
                    self._tx_segment(t)               # fertig: der ganze Text; abgebrochen: nur was gegeben ist
                break
        else:
            self.tx_liste.append({"utc": time.strftime("%H:%M:%S", time.gmtime()), "text": text, "status": wie,
                                  "n": 0, "m": 0, "wartend": ""})
        self.restzeit.setText("")
        self._tx_zeichnen()
        self._tx_ende_zeit = time.time()
        if self._tipp_text and wie == "fertig":
            self._tipp_uhr.start(2500)                # alles Getippte gegeben: gleich ist das Feld wieder leer
        if wie != "fertig" and getattr(self, "_contest_letzte", None) == "sp_rapport":
            self._contest_abgebrochen = True          # abgebrochen oder gescheitert: das QSO gilt noch nicht als fertig
        self._contest_lage()

    def tx_leeren(self):
        self.tx_liste = []
        self.gebefehler = {}                 # Übung: verfälschte Aussendung → was gemeint war
        self._tx_zeichnen()

    def _tx_zeichnen(self):
        e = html.escape
        teile = []
        for t in self.tx_liste:
            zeit = "<span style='color:%s; font-size:80%%'>%s</span>&nbsp; " % (F.f("text_mut"), t["utc"])
            text = t["text"]
            if t["status"] == "laeuft":
                rest = t["wartend"][len(text) - t["m"]:] if len(t["wartend"]) > len(text) - t["m"] else ""
                inhalt = ("<span style='color:%s'>%s</span><span style='color:%s; background:%s; font-weight:bold'>%s</span>"
                          "<b style='color:%s'>%s</b><span style='color:%s'>%s</span>" % (
                              F.f("gesendet"), e(text[:t["n"]]), F.f("aktuell"), F.f("auswahl"), e(text[t["n"]:t["m"]]),
                              F.f("wartend"), e(text[t["m"]:]), F.f("gesendet"), e(rest)))
            elif t["status"] == "fertig":
                inhalt = "<span style='color:%s'>%s</span>" % (F.f("text"), e(text))
            elif t["status"] == "abgebrochen":
                inhalt = ("<span style='color:%s'>%s</span><span style='color:%s; text-decoration:line-through'>%s</span>"
                          " <span style='color:%s'>%s</span>" % (
                              F.f("text"), e(text[:t["n"]]), F.f("wartend"), e(text[t["n"]:]), F.f("rot"),
                              e(cwk_sprache.t("✕ abgebrochen"))))
            else:
                inhalt = ("<span style='color:%s'>%s</span><br><span style='color:%s; font-size:80%%'>✕ %s</span>"
                          % (F.f("wartend"), e(text), F.f("rot"), e(cwk_sprache.t(t["status"]))))
            teile.append("<div style='margin-bottom:6px'>%s%s</div>" % (zeit, inhalt))
        self.tx_rollen.html("<div style='line-height:140%%'>%s</div>" % "".join(teile))

    # ---------- Text ----------
    def text_anhaengen(self, text, art="rx", quelle=None, f=None, st=None):
        """Text in den Empfang. art: rx (gehört), tx (selbst gesendet), info. quelle: "haupt" (Haupt-Decoder),
        Kanal des Mehrfach-Decoders oder "tx"; f: Frequenz (Hz Ton) für die Farbe der Rolle; st: welche Station
        im Haupt-Decoder gibt (cwk_sprecher: Nummer, Rufzeichen je Nummer) – jeder Durchgang eine eigene Zeile."""
        quelle = quelle or ("tx" if art == "tx" else "haupt")
        if art not in ("rx", "tx"):
            text = cwk_sprache.t(text)                # Hinweise in der Sprache der Oberfläche
        if art == "rx" and quelle == "haupt":
            self._contest_rx(text)
        elif art == "tx":
            if getattr(self, "_rx_contest", ""):
                self._rx_vor_tx, self._rx_vor_tx_t = self._rx_contest, time.time()     # hinweg ankommen
            self._rx_contest = self._rx_ruf = ""      # es zählt, was nach der eigenen Aussendung kommt
        if f is None:
            f = self.wasserfall.pitch
        sp = None
        if st:
            sp = st.get("sp")
            self.sp_calls = st.get("calls") or {}
            self.sp_alias = st.get("alias") or {}
            self.sp_f = st.get("f") or {}
            self.sp_tastung = st.get("tastung") or {}
            self.sp_tastung_je = st.get("tastung_je") or {}
            self.sp_reaktion = st.get("reaktion") or {}
            self.sp_tastung_vor = st.get("tastung_vor") or {}
            if art == "rx" and quelle == "haupt":
                self._tastung_kachel(sp)
            self._tastung_tafel()
            self._tastung_sammeln()
        if self.segmente and self.segmente[-1][0] == art and self.seg_meta[-1]["quelle"] == quelle \
                and art not in ("tx", "info", "gut", "schlecht") and abs(self.seg_meta[-1]["f"] - f) <= 30 \
                and self.seg_meta[-1].get("sp") == sp:
            self.segmente[-1] = (art, self.segmente[-1][1] + text)
            self.seg_meta[-1]["f"] = f
        else:
            if art == "rx" and not text.strip() and (not self.segmente or self.segmente[-1][0] != "rx"):
                return
            if sp is not None and self.seg_meta and self.seg_meta[-1].get("sp") is not None:
                text = text.lstrip(" ")              # neuer Durchgang: beginnt auf einer neuen Zeile
            self.segmente.append((art, text))
            self.seg_meta.append({"quelle": quelle, "f": float(f), "nr": self._nummer(quelle), "sp": sp})
        gesamt = sum(len(t) for _, t in self.segmente)
        while gesamt > 8000 and len(self.segmente) > 1:
            gesamt -= len(self.segmente.pop(0)[1])
            self.seg_meta.pop(0)
        if art == "rx" and quelle == "haupt":
            # das kursiv gezeigte Wort ist jetzt fertig angekommen – nicht doppelt zeigen
            if self.offen and self.offen.strip() in text.split():
                self.offen = ""
            self._rufzeichen_suchen()
            self._rst_empfangen()
        self._zeichnen()

    def kopieren(self):
        """Empfangstext in die Zwischenablage: die Markierung, sonst den ganzen Text."""
        c = self.dekoder.textCursor()
        text = c.selectedText().replace("\u2029", "\n") if c.hasSelection() else self.dekoder.toPlainText()
        text = text.replace("▌", "").strip()
        QApplication.clipboard().setText(text)
        n = len(text)
        self.statusBar().showMessage("%s kopiert (%d Zeichen) – mit Strg+V einfügen." % (
            "Markierter Text" if c.hasSelection() else "Empfangstext", n), 6000)
        self.knopf_melden(self.k_kopieren, "KOPIERT ✓", True)

    def knopf_melden(self, knopf, text, gut=True, ms=3000):
        """Kurze, gut sichtbare Rückmeldung direkt auf dem Knopf (grün bzw. rot), danach wieder wie vorher.
        Folgt eine zweite Meldung, bevor die erste abgelaufen ist („SPEICHERT …“, gleich darauf „GESPEICHERT ✓“),
        räumt nur die letzte auf – sonst stünde der Knopf am Ende ohne Beschriftung da."""
        if getattr(knopf, "_alt_text", None) is None:
            knopf._alt_text = knopf.text()
        knopf._meldung = nr = getattr(knopf, "_meldung", 0) + 1
        knopf.setText(text)
        knopf.setStyleSheet("background:%s; color:white; font-weight:bold;" % ("#1f9d3a" if gut else "#c62828"))

        def zurueck():
            if knopf._meldung != nr or knopf._alt_text is None:
                return                                # eine neuere Meldung steht noch auf dem Knopf
            knopf.setText(knopf._alt_text)
            knopf._alt_text = None
            knopf.setStyleSheet("")
        QTimer.singleShot(ms, zurueck)

    def frequenz_gewechselt(self, hz):
        """Funkgerät verstimmt. Wer weiter als SUCH_AB wegdreht, sucht eine andere Station: Empfang, Klartext,
        die Liste GESENDET und die Gegenstation (Tafel, CALL, NAME, QTH) werden geleert. Kleines Nachstimmen bleibt ohne Folgen.
        Nicht während einer Aussendung oder SEMI-QSO. Rückgabe: ob geleert wurde."""
        if not hz:
            self._hz_bezug = None
            return False
        if getattr(self, "_hz_bezug", None) is None:
            self._hz_bezug = hz
            return False
        if abs(hz - self._hz_bezug) < SUCH_AB:
            return False
        self._hz_bezug = hz
        laeuft = bool(self.tx_liste) and self.tx_liste[-1]["status"] == "laeuft"
        if laeuft or getattr(self, "auto_aktiv", False):
            return False
        self.leeren()                        # Empfang, Klartext und GESENDET
        self.tafel.leer()
        self.qso_leeren()
        self.k_tastung.setzen("–", "")
        self.k_qso.setzen("–", "", farbe=None)
        self._ampel_zeit = 0
        self.sp_calls, self.sp_alias, self.sp_tastung, self.sp_tastung_vor = {}, {}, {}, {}
        self.sp_tastung_je, self.sp_reaktion = {}, {}
        self.haupt_sp = None
        self.wasserfall.beschriftung([], None, "")
        return True

    def leeren(self, gesendet=True):
        """CLEAR: Empfang, Klartext und die Liste GESENDET werden geleert. Läuft gerade eine Aussendung, bleibt
        nur sie stehen (rechts mit Fortschritt, links als gelbe Zeile). gesendet=False: die Liste bleibt."""
        laeuft = bool(self.tx_liste) and self.tx_liste[-1]["status"] == "laeuft"
        if gesendet:
            self.tx_liste = self.tx_liste[-1:] if laeuft else []
        letzte_tx = max((i for i, s in enumerate(self.segmente) if s[0] == "tx"), default=None)
        if laeuft and letzte_tx is not None:
            self.segmente, self.seg_meta = [self.segmente[letzte_tx]], [self.seg_meta[letzte_tx]]
        else:
            self.segmente, self.seg_meta = [], []
        self.offen = ""
        self._zeichnen()
        self._tx_zeichnen()

    def gespraech_zeigen(self, eintraege, f, call=None):
        """Mitschrift einer Frequenz zeigen (Klick auf eine Spur oder ein Stationsfeld)."""
        self.segmente, self.seg_meta = [], []
        kopf = "Mitschrift auf %d Hz%s" % (round(f), (" – %s" % call) if call else "")
        if not eintraege:
            kopf += " – noch nichts gelesen"
        self.segmente.append(("info", kopf))
        self.seg_meta.append({"quelle": "info", "f": float(f)})
        for e in eintraege[-60:]:
            art = "tx" if e["quelle"] == "tx" else "rx"
            self.segmente.append((art, e["text"].strip() + ("\n" if art == "rx" else "")))
            self.seg_meta.append({"quelle": e["quelle"], "f": float(e["f"]), "call": e.get("call"),
                                  "nr": self._nummer(e["quelle"])})
        self.offen = ""
        self._zeichnen()

    def verschieben(self, df):
        """Funkgerät verstimmt: alle Frequenzen im Empfangstext liegen jetzt um df Hz anders."""
        for m in self.seg_meta:
            if m["quelle"] != "tx":
                m["f"] += df

    def ziel(self):
        return self.f_call.text().strip().upper()

    def _ziel_gewaehlt(self, call, f):
        if call:
            self.call_uebernehmen(call)
            self.statusBar().showMessage("Zielstation: %s (%d Hz)" % (call, f), 5000)

    def _sender(self, zeile, meta):
        """Wer hat diese Zeile gesendet? Rufzeichen aus dem Text, sonst das der Station auf dieser Frequenz."""
        import cwk_mehrfach
        mein = self.e["MeinRufzeichen"].upper()
        c = meta.get("call") or cwk_mehrfach.rufzeichen_von(zeile, mein)[0]
        if not c and mein and mein in zeile.upper().split() and self.ziel():
            c = self.ziel()                           # an mich gerichtet: kommt von der Zielstation
        return c

    def _nummer(self, quelle):
        """Nummer (und damit Farbe) einer Station des Mehrfach-Decoders – dieselbe wie im Wasserfall und
        im Stationsfeld. Haupt-Decoder und eigenes Senden haben keine (0)."""
        if quelle in (None, "haupt", "tx", "info"):
            return 0
        if quelle not in self.nummern:
            frei = [n for n in range(1, 10) if n not in self.nummern.values()]
            if not frei:
                return 1 + sum(map(ord, str(quelle))) % len(F.STATIONEN["hell"])
            self.nummern[quelle] = frei[0]
        return self.nummern[quelle]

    def _sp_bei(self, f, breite=6.0):
        """Station des Haupt-Decoders mit dieser Tonhöhe (± breite Hz) oder None."""
        kand = [(abs(hz - f), self._sp_wurzel(k)) for k, hz in self.sp_f.items() if hz and abs(hz - f) <= breite]
        return min(kand)[1] if kand else None

    def _sp_wurzel(self, sp):
        n = 0
        while sp in self.sp_alias and n < 20:
            sp, n = self.sp_alias[sp], n + 1
        return sp

    def _sp_nummer(self, sp):
        """Farbnummer einer Station im Haupt-Decoder – eine, die gerade keine Station des Mehrfach-Decoders hat."""
        if sp not in self.sp_farbe:
            belegt = set(self.nummern.values()) | set(self.sp_farbe.values())
            frei = [n for n in range(1, 7) if n not in belegt]
            self.sp_farbe[sp] = frei[0] if frei else 1 + len(self.sp_farbe) % 6
        return self.sp_farbe[sp]

    def _rolle(self, zeile, meta, haupt_sp=None):
        """(Rolle, Farbnummer): ziel (Magenta), filter (Grün: die Station, die der Haupt-Decoder vor allem liest)
        oder andere – dann hat jede Station ihre eigene Farbe: jede des Mehrfach-Decoders nach ihrer Nummer, jede
        weitere auf dem Empfangsbalken (Pile-up, Gegenstation im QSO) nach ihrem Durchgang."""
        ziel = self.ziel()
        sp = meta.get("sp")
        if meta.get("quelle") == "haupt" and sp is not None:
            sp = self._sp_wurzel(sp)
            c = self.sp_calls.get(sp) or self.sp_calls.get(str(sp))
            if not c:
                import cwk_mehrfach
                c, punkte = cwk_mehrfach.rufzeichen_von(zeile, self.e["MeinRufzeichen"])
                c = c if punkte >= 2 else None
            if ziel and c == ziel:
                return "ziel", 0
            if sp == haupt_sp:
                return "filter", 0
            return "andere", self._sp_nummer(sp)
        c = self._sender(zeile, meta)
        if ziel and c == ziel:
            return "ziel", 0
        if meta.get("quelle") == "haupt":
            return "filter", 0
        return "andere", meta.get("nr")

    def _uebersetzung(self, zeile, eigen=False):
        """ÜBERSETZEN: der Durchgang als deutscher Satz (für das Feld KLARTEXT), sonst leer.
        eigen: die eigene Aussendung – sie wird weder berichtigt noch gekürzt."""
        if not self.k_uebersetzen.isChecked():
            return ""
        woerter = zeile.split()
        if eigen:
            return cwk_englisch.durchgang(woerter, eigen=True)
        if self.k_berichtigen.isChecked():
            woerter = cwk_text.berichtigen(woerter, self._bezug_calls)
        # Deutscher Fließtext (Plauder-QSO): als Satz zeigen. Läuft das Gespräch schon auf Deutsch, gilt das auch für
        # eine kurze Zeile – sonst fehlte sie im KLARTEXT.
        de = cwk_deutsch.klartext([x.upper() for x in woerter], locker=getattr(self, "_klar_deutsch", False))
        if de:
            self._klar_deutsch = True
            return de
        if len(woerter) >= 8:
            self._klar_deutsch = False
        return cwk_englisch.durchgang(woerter)

    def auto_anzeige(self, knopf=None, aktiv=None, betrieb=None, sprache=None, nr=None):
        """SEMI-QSO: Beschriftung des Knopfs, ob es läuft, gewählte Art und laufende Nummer."""
        if aktiv is not None:
            self.auto_aktiv = bool(aktiv)
            self.k_auto_qso.setProperty("art", "rot" if aktiv else "gruen")
            self.k_auto_qso.style().unpolish(self.k_auto_qso)
            self.k_auto_qso.style().polish(self.k_auto_qso)
            if not aktiv:
                knopf = knopf or "SEMI-QSO"
        if knopf:
            self.k_auto_qso.setText(knopf)
        if betrieb is not None and betrieb != self.auto_betrieb:
            self.auto_betrieb = betrieb
            self._bausteine_knoepfe()            # Tastenreihe: Textbausteine oder Contest-Tasten
            self.betrieb_neu.emit(betrieb)
        if sprache is not None:
            self.auto_sprache = sprache
        self.k_sprache.setText("TEXTE: EN" if self.auto_sprache == "en" else "TEXTE: DE")
        self.k_sprache.setToolTip("Sprache der QSO-Texte von SEMI-QSO: %s.\nKlick: auf %s umschalten." % (
            "Englisch" if self.auto_sprache == "en" else "Deutsch", "Deutsch" if self.auto_sprache == "en" else "Englisch"))
        if nr is not None:
            self._auto_nr = int(nr)
        pr = cwk_contest.profil()
        gibt = cwk_contest.anzeige(pr["id"], getattr(self, "_auto_nr", 1), self.e["MeinRufzeichen"])
        self.k_betrieb.setText("CONTEST  " + gibt if self.auto_betrieb == "contest" else "QSO")
        self._art_zeigen()
        self.k_betrieb.setToolTip("SEMI-QSO fährt: %s.\nKlick: auf %s umschalten.\n(Welcher Contest: Einstellungen → QSO-Baukasten → Contest)" % (
            "%s – %s" % (pr["name"], pr["hinweis"]) if self.auto_betrieb == "contest"
            else "QSO mit Rapport, Name, QTH und Verabschiedung",
            "QSO" if self.auto_betrieb == "contest" else pr["name"]))
        self.k_sprache.setEnabled(self.auto_betrieb != "contest")
        if nr is not None:
            self.auto_nr.setText(cwk_contest.anzeige(None, nr, self.e["MeinRufzeichen"]))
            self._contest_nr_zeigen(nr)
        self.auto_nr.setVisible(False)                # die Nummer steht im Knopf CONTEST

    def _anzeige_schalter(self, name, an):
        self.e[name] = bool(an)
        self.e.speichern()
        self._zeichnen()

    def _felder_schalter(self, name, an):
        """EMPFANG und ÜBERSETZEN: jedes Feld lässt sich schließen, eines bleibt immer offen – wird das letzte
        geschlossen, geht das andere auf."""
        if not an:
            anderer = self.k_uebersetzen if name == "EmpfangFeld" else self.k_empfang
            if not anderer.isChecked():
                anderer.setChecked(True)
        self._felder_zeigen()
        self._anzeige_schalter(name, an)

    def _felder_zeigen(self):
        empfang = self.k_empfang.isChecked()
        self.empf_box.setVisible(empfang)
        self.klar_box.setVisible(self.k_uebersetzen.isChecked())
        # GEHÖRT gehört in die Kopfzeile des Empfangs; ist der zu, steht es über dem Klartext
        ziel = self.empf_kopf if empfang else self.klar_kopf
        if ziel.indexOf(self.gehoert_feld) < 0:
            (self.klar_kopf if empfang else self.empf_kopf).removeWidget(self.gehoert_feld)
            ziel.insertWidget(1, self.gehoert_feld, 1)
            self.klar_kopf.setStretch(self.klar_kopf.count() - 3, 1 if empfang else 0)

    def _zeile_html(self, zeile, farbe):
        mein = self.e["MeinRufzeichen"].upper()
        stuecke = [w for w in WORT.split(zeile) if w]
        woerter = [w for w in stuecke if not w.isspace()]
        neu = cwk_text.berichtigen(woerter, self._bezug_calls) if self.k_berichtigen.isChecked() else woerter
        paare = iter(zip(woerter, neu))
        teile = []
        for stueck in stuecke:
            if stueck.isspace():
                teile.append(" ")
                continue
            gelesen, wort = next(paare)
            w = wort.upper()
            if w == mein:
                t = "<b style='color:%s; text-decoration:underline'>%s</b>" % (farbe, html.escape(wort))
            elif ist_call(w):
                t = ("<a href='call:%s' style='color:%s; text-decoration:none; font-weight:bold'>%s</a>"
                     % (html.escape(w), farbe, html.escape(wort)))
            else:
                t = "<span style='color:%s'>%s</span>" % (farbe, BETRIEBSZEICHEN.sub(
                    lambda m: "<b>%s</b>" % m.group(1), html.escape(wort)))
            if wort != gelesen:                   # berichtigt: hinterlegt (aus = so wie gelesen)
                t = "<span style='background:%s'>%s</span>" % (F.f("auswahl"), t)
            teile.append(t)
        return "".join(teile)

    def _zeichnen(self):
        teile = []
        normal = F.f("dekoder_text")
        letzte_farbe = normal
        # die Station, die der Haupt-Decoder vor allem liest (meiste Zeichen): grün
        menge = {}
        for (art, text), meta in zip(self.segmente, self.seg_meta):
            if art == "rx" and meta["quelle"] == "haupt" and meta.get("sp") is not None:
                k = self._sp_wurzel(meta["sp"])
                menge[k] = menge.get(k, 0) + len(text.strip())
        haupt_sp = max(menge, key=menge.get) if menge else None
        self.haupt_sp = haupt_sp
        # Rufzeichen, die im Empfang mindestens zweimal kamen: Bezug für BERICHTIGEN über die Zeile hinaus
        zahl = {}
        for (art, text), meta in zip(self.segmente, self.seg_meta):
            if art == "rx":
                for w in text.upper().split():
                    if ist_call(w):
                        zahl[w] = zahl.get(w, 0) + 1
        self._bezug_calls = {c for c, n in zahl.items() if n >= 2}
        klar = []                                 # (Farbe oder "tx", Satz) für das Feld KLARTEXT
        self._klar_deutsch = False                # wird beim Durchgehen der Zeilen gesetzt (deutscher Fließtext)
        vor_sp = None
        for (art, text), meta in zip(self.segmente, self.seg_meta):
            sp = self._sp_wurzel(meta["sp"]) if meta.get("sp") is not None and meta["quelle"] == "haupt" else None
            if art == "rx" and sp is not None and vor_sp is not None and sp != vor_sp and teile \
                    and not teile[-1].endswith("<br>"):
                teile.append("<br>")                  # anderer Durchgang: neue Zeile
            if art == "rx" and meta["quelle"] == "haupt":
                vor_sp = sp if sp is not None else vor_sp
            if art == "tx":
                # eigene Zeile, aber ohne Leerzeile davor (weder ganz oben noch nach einer Zeile, die schon endet)
                neu = "<br>" if teile and not teile[-1].endswith("<br>") else ""
                teile.append("%s<span style='background:%s; color:%s; font-weight:bold'>&nbsp;▶ %s&nbsp;</span><br>"
                             % (neu, ICH_GRUND, ICH_TEXT, html.escape(text.strip())))
                ueb = self._uebersetzung(text.strip(), eigen=True)
                gewollt = self.gebefehler.get(text.strip())
                if gewollt:
                    # Übung: der Trainer hat die Aussendung absichtlich verfälscht – sonst sähe es nach einem Fehler
                    # des Programms aus
                    ueb = (ueb or text.strip()) + "  " + cwk_sprache.t(
                        "(Gebefehler der Übung: gemeint war %s – bitte wiederholen)") % gewollt
                if ueb:
                    klar.append(("tx", ueb))
                continue
            if art == "info":
                teile.append("<br><span style='color:%s; font-style:italic'>%s</span><br>" % (F.f("text_mut"), html.escape(text.strip())))
                continue
            if art in ("gut", "schlecht"):            # Übung: nur „Richtig ✓“ (grün) oder „Falsch“ (rot)
                neu = "<br>" if teile and not teile[-1].endswith("<br>") else ""
                teile.append("%s<b style='color:%s'>%s</b><br>" % (neu, F.f("gruen") if art == "gut" else F.f("rot"),
                                                                   html.escape(text.strip())))
                continue
            zeilen = text.split("\n")
            for i, zeile in enumerate(zeilen):
                if i:
                    teile.append("<br>")
                if not zeile.strip():
                    continue
                farbe = F.rolle(*self._rolle(zeile, meta, haupt_sp))
                letzte_farbe = farbe
                if meta["quelle"] != "haupt" and (i == 0 or not zeilen[i - 1].strip()):
                    teile.append("<a href='f:%d' style='color:%s; text-decoration:none; font-size:75%%'>%d&nbsp;Hz&nbsp;</a>"
                                 % (round(meta["f"]), F.f("text_mut"), round(meta["f"])))
                teile.append(self._zeile_html(zeile, farbe))
                ueb = self._uebersetzung(zeile)
                if ueb:
                    klar.append((farbe, ueb))
        if self.offen and self.segmente and self.seg_meta[-1]["quelle"] == "haupt":
            luecke = " " if self.segmente[-1][1][-1:] not in (" ", "\n", "") else ""
            teile.append("%s<i style='color:%s'>%s</i>" % (luecke, letzte_farbe, html.escape(self.offen)))
        self.dekoder_rollen.html("<div style='line-height:150%%'>%s<span style='color:%s'>▌</span></div>"
                                 % ("".join(teile), F.f("rand")))
        self._klartext_zeichnen(klar)

    def _klartext_zeichnen(self, klar):
        self.klar_box.setVisible(self.k_uebersetzen.isChecked())
        if not self.k_uebersetzen.isChecked():
            return
        absaetze = []
        for farbe, satz in klar:
            if farbe == "tx":
                absaetze.append("<p style='margin:0 0 8px 0'><span style='background:%s; color:%s'>&nbsp;▶ %s&nbsp;</span></p>"
                                % (ICH_GRUND, ICH_TEXT, html.escape(satz)))
            else:
                absaetze.append("<p style='margin:0 0 8px 0; color:%s'>%s</p>" % (farbe, html.escape(satz)))
        if not absaetze:
            absaetze.append("<p style='color:%s'>%s</p>" % (F.f("text_mut"), html.escape(
                cwk_sprache.t("Hier steht jeder Durchgang als deutscher Satz."))))
        self.klartext_rollen.html("<div style='line-height:135%%'>%s</div>" % "".join(absaetze))

    def offen_setzen(self, wort):
        if (wort or "").strip():
            self._offen_zeit = time.time()            # die Station gibt gerade (ein Wort ist in Arbeit)
        wort = wort or ""
        if wort != self.offen:
            self.offen = wort
            self._zeichnen()

    # ---------- Mehrfach-Decoder ----------
    def _mehrfach_umschalten(self, an):
        self.leiste.setVisible(bool(an))
        if not an:
            self.mz = None
            self.wasserfall.beschriftung([], None, "")
        self.mehrfach_wunsch.emit(bool(an))

    def _haupt_call(self):
        """Rufzeichen der Station auf dem Empfangsbalken (aus dem, was der Haupt-Decoder zuletzt las)."""
        import cwk_mehrfach
        rx = " ".join(t for (a, t), m in zip(self.segmente[-8:], self.seg_meta[-8:]) if a == "rx" and m["quelle"] == "haupt")
        return cwk_mehrfach.rufzeichen_von(rx[-400:], self.e["MeinRufzeichen"])[0]

    def _sp_jetzt(self):
        """Die Station, die der Haupt-Decoder zuletzt las (wer gerade gibt)."""
        for (art, _t), m in zip(reversed(self.segmente[-6:]), reversed(self.seg_meta[-6:])):
            if art == "rx" and m["quelle"] == "haupt" and m.get("sp") is not None:
                return self._sp_wurzel(m["sp"])
        return None

    def _calls_mit_balken(self):
        """Rufzeichen je Station wie aus der Stationstrennung – dazu für die Station, die gerade gibt und dort
        noch keines hat, das Rufzeichen vom Schild im Wasserfall (aus dem gelesenen Text). So zeigen Wasserfall,
        Gegenstation, Kachel und Statistik dasselbe."""
        calls = dict(self.sp_calls)
        sp = self._sp_jetzt()
        if sp is not None and not (calls.get(sp) or calls.get(str(sp))):
            c = self._haupt_call()
            if c and c not in calls.values():
                calls[sp] = c
        return calls

    def _balken_call(self):
        """Rufzeichen der Station, die gerade auf dem Empfangsbalken gibt: aus der Stationstrennung (auch von
        der Gegenstation gerufen), sonst aus dem zuletzt gelesenen Text."""
        sp = self._sp_jetzt()
        if sp is not None:
            c = self.sp_calls.get(sp) or self.sp_calls.get(str(sp))
            if c:
                return c
        return self._haupt_call()

    def _balken_schild(self, z, call, ziel):
        """Text für das Schild an der grünen Linie im Wasserfall: Rufzeichen · Tempo · Tastung."""
        wpm = z.get("wpm")
        if z.get("lock") not in ("lock", "schwach") or not (call or wpm):
            return None
        teile = [call or "?"] + (["%d WPM" % round(wpm)] if wpm else [])
        sp = self._sp_jetzt()
        if sp is not None:
            u, _n = self.sp_tastung.get(sp) or self.sp_tastung.get(str(sp)) or (None, 0)
            vor = self.sp_tastung_vor.get(sp) or self.sp_tastung_vor.get(str(sp))
            if u:
                teile.append(cwk_tastung.KURZ[u[0]])
            elif vor:
                teile.append(cwk_tastung.KURZ[vor[0]] + "?")
        if ziel and call == ziel:
            teile.append("Ziel")
        return " · ".join(teile), "ziel" if ziel and call == ziel else "filter"

    def stationen_setzen(self, mz, z):
        """Zustand des Mehrfach-Decoders und des Haupt-Decoders → Wasserfall-Kästchen und Stationsfelder."""
        self.mz = mz
        if not mz or not self.k_mehr.isChecked():
            # ohne MEHRFACH: Rufzeichen, Tempo und Tastung der Station auf dem Empfangsbalken an die grüne Linie
            self.wasserfall.beschriftung([], self._balken_schild(z, self._balken_call(), self.ziel()), "")
            self._tastung_nachziehen()
            return
        ziel = self.ziel()
        h_call = self._balken_call()
        h_wpm = z.get("wpm")
        da = {k["id"] for k in mz["kanaele"]}
        for kid in list(self.nummern):
            if kid not in da:
                del self.nummern[kid]
        stationen, felder = [], []
        for k in mz["kanaele"]:
            if not (k.get("je_gezeigt") or k.get("ueberlagert") or k.get("unter_balken")):
                continue
            if k["id"] not in self.nummern:
                frei = [n for n in range(1, 10) if n not in self.nummern.values()]
                if not frei:
                    continue
                self.nummern[k["id"]] = frei[0]
            st = dict(k)
            st["nr"] = self.nummern[k["id"]]
            if k.get("unter_balken") and k.get("ueberlagert"):
                st["unter_balken"] = False
            elif k.get("unter_balken"):
                st["call"] = h_call or k.get("call")
                st["wpm"] = h_wpm or k.get("wpm")
                # nur was der Haupt-Decoder auf dieser Spur las (nach einem Sprung nicht die andere Station)
                rx = "".join(t for (a, t), m in zip(self.segmente[-10:], self.seg_meta[-10:])
                             if a == "rx" and m["quelle"] == "haupt" and abs(m["f"] - k["f"]) <= 25)
                st["text"] = " ".join(rx.split())[-60:]
                st["offen"] = self.offen
                # liegen mehrere Stationen unter dem Balken: der Spur die Station zuordnen, die dort gibt
                sp = self._sp_bei(k["f"])
                if sp is not None:
                    rx = " ".join(t for (a, t), m in zip(self.segmente[-30:], self.seg_meta[-30:])
                                  if a == "rx" and m["quelle"] == "haupt" and m.get("sp") is not None
                                  and self._sp_wurzel(m["sp"]) == sp)
                    st["text"] = " ".join(rx.split())[-60:]
                    st["call"] = self.sp_calls.get(sp) or (h_call if sp == self.haupt_sp else None)
                    if sp != self.haupt_sp:
                        st["offen"] = ""
                        st["sp_farbe"] = self._sp_nummer(sp)
            if ziel and st.get("call") == ziel:
                rolle = "ziel"
            elif st.get("sp_farbe"):
                rolle = "andere"                  # weitere Station unter dem Balken: Farbe wie im Empfangstext
            elif st.get("unter_balken"):
                rolle = "filter"                  # die Station, die der Haupt-Decoder liest
            else:
                rolle = "andere"
            st["rolle"] = rolle
            stationen.append(st)
            if not st.get("unter_balken") and k.get("je_gezeigt") and not k.get("ueberlagert"):
                felder.append((st, rolle))
        felder.sort(key=lambda sr: sr[0]["nr"])
        self.leiste.setzen(felder)
        balken = self._balken_schild(z, h_call, ziel)
        hinweis = ""
        if mz.get("hinweis"):
            a, b = sorted(mz["hinweis"])
            hinweis = "⚠ 2 Stationen im Filter (%d / %d Hz)" % (round(a), round(b))
        self.wasserfall.beschriftung(stationen, balken, hinweis)
        self._tastung_nachziehen()

    def _rufzeichen_suchen(self):
        """Gegenstation: wer zuletzt CQ ruft („CQ TEST YU4W“, „CQ DE DL1ABC“) oder sich mit „DE <Rufzeichen>“
        meldet. „Gehört“: jedes Rufzeichen, das mindestens zweimal kam oder nach CQ/DE stand."""
        rx = " ".join(t for a, t in self.segmente[-6:] if a == "rx")[-500:].upper()
        mein = self.e["MeinRufzeichen"].upper()
        woerter = [(m.start(), m.group(0)) for m in re.finditer(r"[A-Z0-9/?<>=]+", rx)]
        zaehl = {}
        for _, w in woerter:
            zaehl[w] = zaehl.get(w, 0) + 1
        fuell = {"CQ", "TEST", "DX", "DE", "POTA", "SOTA", "WFF", "IOTA", "NA", "EU", "AS", "AF", "OC", "SA", "QRP", "FD"}
        letzte, sicher = None, set()
        for i, (pos, w) in enumerate(woerter):
            if w == "CQ" or w == "DE":
                for _, w2 in woerter[i + 1:i + 5]:
                    if w2 in fuell:
                        continue
                    if w2 != mein and ist_call(w2):
                        letzte = (pos, w2, w == "CQ" or any(x == "CQ" for _, x in woerter[max(0, i - 4):i]))
                        sicher.add(w2)
                    break
        neu = []
        for _, w in reversed(woerter):
            if w not in neu and w != mein and (w in sicher or zaehl.get(w, 0) >= 2) and ist_call(w):
                neu.append(w)
        liste = (neu + [c for c in self.gehoert if c not in neu])[:20]
        if liste != self.gehoert:
            self.gehoert = liste
            self._chips()
        gezeigt = False
        if letzte:
            _, call, cq = letzte
            d = cwk_cty.info(call, self.e["MeinLocator"])
            if d and (call != getattr(self, "_tafel_call", None) or cq != getattr(self, "_tafel_cq", None)):
                self._tafel_call, self._tafel_cq = call, cq
                self.tafel.zeigen(d, cq)
                self._tastung_tafel()
                self.qrz.abfragen(call)
                gezeigt = True
        if not gezeigt and time.time() - getattr(self, "_abgleich_t", 0.0) >= (0.5 if self.tafel._call else 1.5):
            self._abgleich_t = time.time()    # dieselbe Station: vielleicht ist ein Rufzeichen inzwischen öfter gelesen
            self.tafel.abgleich_neu()
        self._bake_pruefen(rx)

    ABGLEICH_HZ = 1000                        # RBN-Meldungen bis 1 kHz neben der eigenen Frequenz zählen
    ABGLEICH_ALTER = 600                      # … und höchstens 10 Minuten alt

    def _rx_woerter_zaehlen(self):
        """Wie oft kam jedes Wort im Empfang der letzten Zeit vor (dieselben Segmente wie bei der Rufzeichensuche)?"""
        rx = " ".join(t for a, t in self.segmente[-6:] if a == "rx")[-500:].upper()
        zaehl = {}
        for m in re.finditer(r"[A-Z0-9/?]+", rx):
            zaehl[m.group(0)] = zaehl.get(m.group(0), 0) + 1
        return zaehl

    def _rufzeichen_abgleich(self, call):
        """Für die Tafel: bekannte Rufzeichen, die dem gelesenen sehr ähnlich sind (siehe cwk_text.rufzeichen_vorschlag).
        Das RBN zählt nur nahe der eigenen Frequenz – dort sitzt die Station, die der Decoder gerade liest."""
        mein = (self.e.get("MeinRufzeichen", "") or "").upper()
        rbn = []
        hz = self.rig_hz
        if hz and self.rbn_quelle is not None:
            jetzt = time.time()
            for c, n, khz, t in self.rbn_quelle():
                if abs(khz * 1000.0 - hz) <= self.ABGLEICH_HZ and jetzt - t <= self.ABGLEICH_ALTER:
                    rbn.append((c, n, khz, jetzt - t))
        signal = getattr(self, "signal_quelle", None)
        if not call:
            # Noch kein Rufzeichen gelesen (schwaches Signal, Schwund): Passt eine der RBN-Stationen auf dieser Frequenz
            # zu dem, was gerade gesendet wird?
            if signal is None or not rbn:
                return []
            try:
                kand = cwk_text.abgleich_kandidaten("", rbn, None, (), mein)
                return cwk_text.signal_stationen(signal("", sorted(kand)), kand)
            except Exception:
                return []
        log = self.logcalls_quelle() if self.logcalls_quelle is not None else frozenset()
        zaehl = self._rx_woerter_zaehlen()
        vor = cwk_text.rufzeichen_vorschlag(call, rbn, zaehl, log, mein)
        if signal is None:
            return vor
        try:
            kand = cwk_text.abgleich_kandidaten(call, rbn, zaehl, log, mein)
            if not kand:
                return vor
            return cwk_text.rufzeichen_vorschlag_signal(call, vor, signal(call.upper(), [call.upper()] + sorted(kand)), kand)
        except Exception:
            return vor

    def _contest_rx(self, text):
        """Contest: was vom Haupt-Decoder kommt, auswerten –
          · den Austausch der Gegenstation (Staat oder Nummer nach dem 5NN) ins Feld EMPF.,
          · wer ruft: ein Anrufer auf das eigene CQ oder eine Station, die selbst CQ ruft, kommt ins Feld CALL,
          · danach entscheidet _contest_lage(), welche Taste dran ist.
        Es zählt nur, was seit der letzten eigenen Aussendung gelesen wurde; selbst Eingetragenes bleibt."""
        if getattr(self, "auto_betrieb", "qso") != "contest":
            return
        if text.strip():
            self._autocq_rx = time.time()             # es wird gesendet: AUTO-CQ wartet, bis es still ist
        self._rx_contest = (getattr(self, "_rx_contest", "") + text)[-400:]      # für den Austausch (auch bei LOG geleert)
        self._rx_ruf = (getattr(self, "_rx_ruf", "") + text)[-400:]              # für „wer ruft?“ und die Bestätigung
        if text.strip():
            self._rx_zeit = time.time()
        if not self._austausch_von_hand():
            stufe = getattr(self, "_contest_letzte", None)
            call = self.f_call.text().strip().upper()
            # „zweimal dasselbe“ und der Austausch ohne Rapport zählen nur, wenn gerade ein Austausch zu erwarten ist
            gefragt = bool(getattr(self, "_contest_gefragt", False))      # ich habe mit „Nr?“/„Bitte wdh.“ nachgefragt
            quelle = self._rx_contest.replace("\n", " ")
            if stufe == "sp_anruf" and not gefragt:
                # Ich habe eine Station angerufen (und nicht mit „Nr?“ nachgefragt): ein Austausch zählt nur, wenn sie MIR antwortet (mein Rufzeichen
                # davor – auch „N9REH“, vorn abgeschnitten). „AK1O 5NN 145“ an eine andere Station ist nicht meiner – sonst stünde 145 im Log.
                quelle = self._meiner_kuerzen(self._ab_mein(quelle), call)
            elif stufe == "sp_rapport" and not gefragt and not self.f_austausch.text().strip():
                quelle = self._sp_rapport_quelle(quelle, call)
            elif stufe in ("sp_anruf", "sp_rapport") and gefragt:
                # nach meinem „Nr?“ zählt auch die Nummer allein – aber nicht die, die sie einem anderen gibt
                # („HB9ARF 5NN 491“); was danach kommt („489 489“), zählt wieder
                roh, weg = self._rx_contest, getattr(self, "_rx_fremd", "")
                if weg and roh.startswith(weg):
                    quelle = roh[len(weg):].replace("\n", " ")
                ohne = self._ohne_fremde(quelle, call)
                if ohne and self._ab_mein(ohne):
                    ohne = self._meiner_kuerzen(ohne, call)
                elif self._fremd_davor(ohne, call):
                    ohne = ""                         # „KIABE 5NN 490“: verstümmelt, aber ein anderes Rufzeichen
                if not ohne and quelle.strip():
                    self._rx_fremd = roh
                quelle = ohne
            a = cwk_text.austausch(quelle, art=self._contest_art(call),
                                   doppelt=gefragt or stufe in ("rapport", "sp_anruf", "tu", "sp_rapport"),
                                   locker=gefragt or stufe == "rapport",
                                   kein=(call, self.e["MeinRufzeichen"]))
            if a:
                self._rx_austausch_da = True              # der Austausch stand in dem, was sie zuletzt gab
                if call.endswith("/MM") and a.isdigit():
                    a = str(int(a))                       # Seefunk gibt die ITU-Region (1–3), keine laufende Nummer
            if a and stufe == "sp_rapport" and self.f_austausch.text().strip() and not gefragt:
                # Nach meinem F5 steht ihr Austausch schon da. Was jetzt kommt („TU GA5WT 5NN 96“), ist ihr nächstes
                # QSO – das darf die Nummer nicht überschreiben (sonst stünde 096 statt 095 im Log).
                a = None
            if a and a != self.f_austausch.text():
                self.f_austausch.setText(a)
                self.f_austausch.setToolTip("Aus dem Empfang gelesen – bitte prüfen. Selbst eintippen überschreibt es.")
                art_ = self._contest_art(call)
                if a.isalpha() and art_ in ("text", "itu_text"):
                    self.statusBar().showMessage("Austausch gelesen: %s (%s) – steht im Feld EMPF." % (
                        a, "Bezirk" if art_ == "text" else "Kürzel"), 10000)
                elif a.isdigit() and art_ in ("itu", "cq", "itu_text"):
                    self.statusBar().showMessage("Austausch gelesen: Zone %s – steht im Feld EMPF." % a, 10000)
                elif a.isalpha():
                    self.statusBar().showMessage("Austausch gelesen: %s (Staat/Provinz) – steht im Feld EMPF." % a, 10000)
                    if not getattr(self, "_staat_erklaert", False) and not getattr(self, "ueben_an", False):
                        self._staat_erklaert = True
                        QTimer.singleShot(0, lambda a=a: self.text_anhaengen(
                            "„%s“ ist der Austausch: Stationen aus USA und Kanada geben ihren Staat oder ihre Provinz "
                            "statt einer Nummer. Er steht schon im Feld EMPF." % a, "info"))
                else:
                    self.statusBar().showMessage("Austausch gelesen: Nummer %s – steht im Feld EMPF." % a, 10000)
        self._contest_ruf_lesen()
        self._contest_call_nachtragen()
        self._contest_lage()

    def _ab_mein(self, text):
        """Der Text ab dem letzten Wort, das mein Rufzeichen ist (siehe _ist_mein) – sonst leer."""
        start = -1
        for m in re.finditer(r"\S+", text or ""):
            if self._ist_mein(m.group(0)):
                start = m.start()
        return text[start:] if start >= 0 else ""

    def _ohne_fremde(self, text, call):
        """Steht ein anderes Rufzeichen im Text (nicht meins, nicht das der Gegenstation), gehört ein Austausch dahinter
        jemand anderem: dann nur ab meinem Rufzeichen, sonst gar nichts."""
        ab = self._ab_mein(text)
        if ab:
            return ab
        if any(ist_call(x) and not self._ist_mein(x) and x.upper() != call for x in text.split()):
            return ""
        return text

    def _sp_rapport_quelle(self, quelle, call):
        """Oranger Ablauf, nach meinem F5, ihre Nummer fehlt noch: was darf noch als ihr Austausch gelten?
          · Kam ihr Austausch über meine Taste hinweg („DN9REH 5NN“ – ich gebe F5 – „489“), gehört der Anfang davor dazu.
          · Was nach ihrer Bestätigung (TU, CQ, TEST) kommt, ist ihr nächstes QSO.
          · Ein Austausch hinter einem anderen Rufzeichen („HB9ARF 5NN 491“) ist nicht meiner – sonst stünde 491 im Log."""
        w = quelle.split()
        for i, x in enumerate(w):
            if x.upper() in ("TU", "TNX", "TKS", "QSL", "CQ", "TEST"):
                w = w[:i]
                break
        vorher = ""
        if abs(getattr(self, "_rx_vor_tx_t", 0.0) - getattr(self, "_schritt_zeit", 0.0)) < 2.0:      # bis zu meinem F5
            vorher = self._ab_mein(getattr(self, "_rx_vor_tx", "").replace("\n", " "))
        text = " ".join(w)
        ab = self._ab_mein(text)
        if ab:
            return self._meiner_kuerzen(ab, call)     # sie gibt es mir (noch einmal) mit meinem Rufzeichen
        if vorher and not cwk_text.austausch(vorher, kein=(call, self.e["MeinRufzeichen"])) \
                and any(cwk_text.ist_contest_rapport(x) for x in vorher.split()):
            anfang = []
            for x in w[:2]:                           # „DN9REH 5NN“ + „489“ – nur der Anfang, bis ein Rufzeichen kommt
                if ist_call(x) or cwk_text.ist_contest_rapport(x):
                    break                             # ein neuer Rapport („5NN 490“) beginnt den Austausch an den Nächsten
                anfang.append(x)
            if anfang:
                return " ".join(vorher.split() + anfang)
        if any(ist_call(x) and not self._ist_mein(x) and x.upper() != call for x in w):
            return ""
        if any(cwk_text.ist_contest_rapport(x) for x in w) or self._fremd_davor(text, call):
            # „5NN 490“ ohne mein Rufzeichen nach meinem F5: so gibt sie es dem Nächsten (sein Rufzeichen nicht
            # gelesen) – mir hätte sie es mit meinem Rufzeichen oder nur die Nummer auf „Nr?“ gegeben
            return ""
        return text

    # Wörter, die im Contest vor einem Austausch stehen dürfen, ohne ein fremdes Rufzeichen zu sein
    _CONTEST_WOERTER = frozenset(("TU", "TNX", "TKS", "QSL", "NR", "NR?", "AGN", "AGN?", "TEST", "CQ", "DE", "QRZ",
                                  "QRZ?", "PSE", "UP", "BK", "SRI", "CFM", "RPT", "ALL", "QSO", "GL", "73"))

    def _meiner_kuerzen(self, text, call):
        """Text ab meinem Rufzeichen: nur MEIN Austausch, nicht was danach an den Nächsten geht. Schluss ist bei
        CQ/TEST, bei einem fremden Rufzeichen, beim zweiten Rapport („DN9REH 5NN · K1ABC 5NN 490“) und bei
        TU/TNX/QSL, sobald schon ein Rapport oder eine Zahl kam („DN9REH 5NN TU …“ – „DN9REH TU 5NN 032“ bleibt ganz)."""
        w = (text or "").split()
        if not w:
            return ""
        aus, rapporte, austausch = [w[0]], 0, False
        for x in w[1:]:
            g = x.upper()
            if g in ("CQ", "TEST", "QRZ", "QRZ?"):
                break
            if cwk_text.ist_contest_rapport(g):
                rapporte += 1
                if rapporte >= 2:
                    break
            if g in ("TU", "TNX", "TKS", "QSL") and austausch:
                break
            if ist_call(g) and not self._ist_mein(g) and g != call:
                break
            if cwk_text.ist_contest_rapport(g) or any(c.isdigit() for c in g):
                austausch = True
            aus.append(x)
        return " ".join(aus)

    def _fremd_davor(self, text, call):
        """Steht vor dem Austausch ein Wort, das wie ein anderes Rufzeichen aussieht – auch verstümmelt („KIABE“,
        „K1ABE“) –, nicht meins (oder meinem ähnlich) und nicht das der Gegenstation?"""
        mein = (self.e["MeinRufzeichen"] or "").upper()
        for x in (text or "").upper().split():
            if cwk_text.ist_contest_rapport(x) or x.isdigit():
                return False
            if len(x) < 3 or x in self._CONTEST_WOERTER or x == call or self._ist_mein(x):
                continue
            if (mein and cwk_text.rufzeichen_aehnlich(x, mein)) or (call and cwk_text.rufzeichen_aehnlich(x, call)):
                continue
            if ist_call(x) or (any(c.isdigit() for c in x) and any(c.isalpha() for c in x)) or (x.isalpha() and len(x) >= 4):
                return True
        return False

    def _contest_ohne_call(self):
        """Ein QSO ist fertig (Austausch im Feld EMPF., eigener Rapport gegeben), aber im Feld CALL steht nichts."""
        return (getattr(self, "_contest_letzte", None) == "sp_rapport" and not self.f_call.text().strip()
                and bool(self.f_austausch.text().strip()))

    def _contest_call_nachtragen(self):
        """Orangener Ablauf: die Station hatte ihr Rufzeichen nicht lesbar gegeben – das Feld CALL ist leer, das QSO
        wäre sonst verloren. Ruft sie danach wieder CQ (mit Rufzeichen), ist das ihres: eintragen. Dann kommt das QSO
        von selbst ins Logbuch (mit dem Austausch, den sie mir gegeben hat)."""
        if not self._contest_ohne_call() or self._sendet_gerade():
            return
        if time.time() - getattr(self, "_tx_ende_zeit", 0.0) > 180.0:
            return
        r = cwk_text.contest_ruf(" ".join(getattr(self, "_rx_ruf", "").split()), self.e["MeinRufzeichen"])
        if r and r[0] == "cq":
            self.text_anhaengen("Rufzeichen nachgetragen: %s – sie ruft wieder CQ. Das QSO (Nr. %s) kommt ins Log; "
                                "stimmt das Rufzeichen nicht: Logbuch → Bearbeiten." % (r[1], self.f_austausch.text().strip()), "info")
            self.call_uebernehmen(r[1])
            self._call_auto = True

    def _contest_ruf_lesen(self):
        """Rufzeichen des Anrufers (nach dem eigenen CQ) bzw. einer Station, die CQ ruft, ins Feld CALL – wenn dort
        nichts steht oder das Tool es selbst eingetragen hat. Ein von Hand gewähltes Rufzeichen bleibt."""
        stufe = getattr(self, "_contest_letzte", None)
        if stufe not in (None, "cq") or self.auto_aktiv or self._sendet_gerade():
            return
        gelesen = " ".join(getattr(self, "_rx_ruf", "").split())
        r = cwk_text.contest_ruf(gelesen, self.e["MeinRufzeichen"])
        if not r and stufe == "cq":
            # zwei Anrufer zugleich: den ersten nehmen, der andere kommt danach dran
            mehrere = cwk_text.contest_anrufer(gelesen, self.e["MeinRufzeichen"])
            if mehrere:
                r = ("anrufer", mehrere[0])
                if self.f_call.text().strip().upper() != mehrere[0]:
                    self.statusBar().showMessage("Zwei Anrufer: %s zuerst – %s wartet noch." % (
                        mehrere[0], ", ".join(mehrere[1:])), 12000)
        if not r:
            return
        art, call = r
        if art == "anrufer" and stufe != "cq":
            return                                    # ein einzelnes Rufzeichen ohne eigenes CQ sagt nichts
        steht = self.f_call.text().strip().upper()
        if steht and steht != call and not getattr(self, "_call_auto", False):
            return
        if steht != call:
            self.call_uebernehmen(call)
            self._call_auto = True
        if art == "cq":
            self._contest_letzte = None               # sie ruft – dann rufe ich sie an (oranger Ablauf)
            if getattr(self, "_contest_fremd", None) != call:
                self._contest_fremd = call
                self._contest_fremd_dupe = bool(self.dupe_pruefer(call)) if self.dupe_pruefer else False
                if self._contest_fremd_dupe:
                    self.statusBar().showMessage("DUPE: %s ist in diesem Contest schon im Log – weiterdrehen." % call, 12000)
        else:
            self._contest_fremd = None

    def _bake_pruefen(self, rx):
        """Gehörte Bake in die Bakenliste (siehe cwk_baken). Baken ohne „DE“ (die 18 weltweiten auf 28.200 kHz
        senden nur ihr Rufzeichen) kommen so auch auf die Tafel."""
        t = cwk_baken.erkennen(rx, self.rig_hz, self.e.get("MeinRufzeichen", ""))
        if not t:
            return
        was = self.baken.gehoert(t, self.rig_hz, self._snr_jetzt)
        if t["call"] != getattr(self, "_tafel_call", None):
            d = cwk_cty.info(t["call"], self.e["MeinLocator"])
            if d:
                self._tafel_call, self._tafel_cq = t["call"], False
                self.tafel.zeigen(d, False)
        if was:
            self._baken_knopf()
            if self.baken_fenster is not None and self.baken_fenster.isVisible():
                self.baken_fenster.aktualisieren()

    def ueben_anzeige(self, an):
        self.k_ueben.setChecked(bool(an))
        self.k_ueben.setText("Üben")
        self.k_ueben.setStyleSheet("QPushButton { color: white; background: #c62828; border: 1px solid #8e0000; "
                                   "border-radius: 6px; padding: 4px 12px; font-weight: bold; }" if an else "")
        self.setWindowTitle(self.windowTitle().replace("  –  ÜBUNG (kein Senden)", "") + ("  –  ÜBUNG (kein Senden)" if an else ""))
        self.ueben_an = bool(an)
        self._ueb_tipp = ""
        self._reiter_zustand()
        self._vorschau()
        # rechts: in der Übung das Übungslog statt der Liste GESENDET
        self.tx_titel.setText("ÜBUNGSLOG" if an else "GESENDET")
        self.tx_titel.setToolTip("Was du in dieser Übung geloggt hast, neueste Wertung oben – alles im Reiter „Übungslog“" if an
                                 else "Was du sendest – grau: schon gegeben, rot: gerade, schwarz: kommt noch")
        self.tx_text.setVisible(not an)
        self.ueb_wahl.setVisible(bool(an))
        self.ueb_log_feld.setVisible(bool(an))
        if an:
            self._ueb_log = []
            self._ueb_log_zeichnen()

    def ueben_einstellung_zeigen(self, stufe, gebe, stoer):
        """Übung: Stufe und Häkchen so anzeigen, wie sie gelten (ohne dass daraus eine Änderung wird)."""
        self._ueb_wahl_still = True
        i = self.ueb_stufe.findData(stufe)
        self.ueb_stufe.setCurrentIndex(i if i >= 0 else 2)
        self.ueb_gebe.setChecked(bool(gebe))
        self.ueb_stoer.setChecked(bool(stoer))
        self._ueb_wahl_still = False
        self._ueben_wahl_grau()

    def ueben_funk_zeigen(self, an, prozent, moeglich=True, quelle=""):
        """Übung: Häkchen „Funkgerät im Hintergrund“ und seine Lautstärke so anzeigen, wie sie gelten.
        moeglich False: der Empfang kommt nicht vom Funkgerät (Testquelle, Mikrofon des PCs) – dann ist beides grau,
        und der Hinweis am Häkchen sagt, warum."""
        self._ueb_wahl_still = True
        self.ueb_funk.setToolTip(self._ueb_funk_tipp if moeglich else
                                 "Geht gerade nicht: der Empfang kommt von „%s“, nicht vom USB Audio CODEC des Funkgeräts.\n"
                                 "Unter Einstellungen → Empfang die Soundkarte des Funkgeräts wählen." % (quelle or "–"))
        self.ueb_funk.setChecked(bool(an))
        self.ueb_funk_laut.setValue(max(10, min(200, int(prozent))))
        self.ueb_funk.setEnabled(bool(moeglich))
        self.ueb_funk_laut.setEnabled(bool(an) and bool(moeglich))
        self._ueb_wahl_still = False

    def _ueben_funk_geaendert(self):
        self.ueb_funk_laut.setEnabled(self.ueb_funk.isChecked() and self.ueb_funk.isEnabled())
        if getattr(self, "_ueb_wahl_still", False):
            return
        self.ueben_funk.emit(self.ueb_funk.isChecked(), self.ueb_funk_laut.value())

    def _ueben_wahl_grau(self):
        leicht = self.ueb_stufe.currentData() == "leicht"
        self.ueb_gebe.setEnabled(not leicht)
        self.ueb_stoer.setEnabled(not leicht)

    def _ueben_wahl_geaendert(self):
        self._ueben_wahl_grau()
        if getattr(self, "_ueb_wahl_still", False):
            return
        self.ueben_einstellung.emit(self.ueb_stufe.currentData(), self.ueb_gebe.isChecked(), self.ueb_stoer.isChecked())

    def ueben_log_zeile(self, e):
        """Übung: eine Wertung (Ereignis des Simulators) in das Übungslog rechts – die neueste steht oben."""
        self._ueb_log.insert(0, dict(e))
        del self._ueb_log[60:]
        self._ueb_log_zeichnen()

    def _ueb_log_zeichnen(self):
        gruen, rot, orange, mut = F.f("gruen"), F.f("rot"), F.f("orange"), F.f("text_mut")
        qso = [e for e in self._ueb_log if e.get("art") == "qso"]
        gut = sum(1 for e in qso if e.get("ok"))
        t_ = cwk_sprache.t                              # Anzeige in der Sprache der Oberfläche
        teile = ["<div style='color:%s; font-size:80%%'>%s</div>"
                 % (mut, t_("%d geloggt · %d richtig · %d falsch") % (len(qso), gut, len(qso) - gut))]
        for e in self._ueb_log:
            art, call = e.get("art"), html.escape(e.get("call") or "–")
            zeit = time.strftime("%H:%M", time.gmtime(e.get("t", time.time())))
            if art == "qso" and e.get("ok"):
                z = "<b style='color:%s'>✔</b> %s <b>%s</b> · %s" % (gruen, zeit, call, html.escape(e.get("soll", "")))
            elif art == "qso":
                z = ("<b style='color:%s'>✘ %s %s</b><br><span style='color:%s; font-size:80%%'>%s</span>"
                     % (rot, zeit, call, rot, html.escape(t_(e.get("grund", "")))))
            elif art == "verloren":
                z = "<b style='color:%s'>✘ %s %s %s</b>" % (rot, zeit, call, t_("verloren"))
            elif art == "nicht_geloggt":
                z = "<b style='color:%s'>✘ %s %s %s</b>" % (rot, zeit, call, t_("nicht geloggt"))
            elif art == "info":
                z = "<span style='color:%s; font-size:80%%'>%s: %s</span>" % (mut, zeit, html.escape(t_(e.get("grund", ""))))
            else:
                z = "<span style='color:%s; font-size:80%%'>%s %s: %s</span>" % (orange, t_("Tipp"), zeit, html.escape(t_(e.get("grund", ""))))
            teile.append("<div style='margin-top:3px'>%s</div>" % z)
        if not self._ueb_log:
            teile.append("<div style='color:%s; margin-top:6px'>%s</div>" % (mut, html.escape(t_("Hier steht jede Wertung dieser Übung."))))
        self.ueb_log_feld.setHtml("".join(teile))

    # Übung: über dem Eingabefeld steht kurz, was jetzt zu senden ist – die Taste, die auch blinkt
    DRAN = {"cq": "F1", "rapport": "F2", "tu": "F3", "sp_anruf": "F4", "sp_rapport": "F5", "NR?": "F6", "AGN": "F7"}

    def ueben_tipp(self, text, nebenbei=False):
        """Übung: kurzer Tipp nach einer Aussendung, die an dieser Stelle nicht passte („“ = keiner).
        nebenbei: nur ein Hinweis ohne Wertung – er weicht, sobald eine Taste dran ist („Senden: F4“)."""
        self._ueb_tipp = text or ""
        self._ueb_tipp_nebenbei = bool(nebenbei)
        self._vorschau()

    def _ueben_hinweis(self):
        """Der Hinweis für die Zeile über dem Eingabefeld – oder „“."""
        if not getattr(self, "ueben_an", False):
            return ""
        dran = getattr(self, "_contest_naechst", None)
        if getattr(self, "_ueb_tipp", "") and not (getattr(self, "_ueb_tipp_nebenbei", False) and dran in self.DRAN):
            return self._ueb_tipp
        return "Senden: %s" % self.DRAN[dran] if dran in self.DRAN else ""

    def _baken_knopf(self):
        n = self.baken.anzahl(3600)
        liste = self.baken.liste(3600, self.e.get("MeinLocator", ""))
        z, j = cwk_baken.zehn_meter(liste)
        text = "Baken (%d)" % n if n else "Baken"
        if z:
            text += " · 10 m offen"
        self.k_baken.setText(text)
        self.k_baken.setStyleSheet("font-weight: bold; color: #2e8b3d;" if z else "")
        tip = ("Gehörte Baken: wohin ist das Band offen?\n"
               + ("In der letzten Stunde %d Bake%s gehört." % (n, "" if n == 1 else "n") if n
                  else "In der letzten Stunde keine Bake gehört – 10 m: 28.190 bis 28.300 kHz absuchen."))
        if z:
            tip += "\n10 m ist offen: %d Bake%s aus der Ferne in der letzten Stunde, zuletzt %s (%s)." % (
                z, "" if z == 1 else "n", j.get("anzeige") or j["call"], cwk_baken._alter_text(j["alter"]))
        elif n:
            tip += "\nAuf 10 m war in der letzten Stunde keine Bake aus der Ferne zu hören."
        self.k_baken.setToolTip(tip)
        if getattr(self, "_tat_reiter", None):
            self._reiter_zustand()

    def _baken_oeffnen(self):
        if self.baken_fenster is None:
            self.baken_fenster = cwk_baken.BakenFenster(self.baken, self.e.get("MeinLocator", ""), self)
        self.baken_fenster.loc = self.e.get("MeinLocator", "")
        self.baken_fenster.aktualisieren()
        self.baken_fenster.show()
        self.baken_fenster.raise_()
        self.baken_fenster.activateWindow()

    def _gehoert(self, call, d=None):
        if self.gehoert and self.gehoert[0] == call:
            return
        if call in self.gehoert:
            self.gehoert.remove(call)
        self.gehoert.insert(0, call)
        self.gehoert = self.gehoert[:20]
        self._chips()

    def _chips(self):
        self.gehoert_neu.emit(list(self.gehoert))           # die Karte zeigt, wen man hört
        while self.gehoert_reihe.count() > 1:               # an erster Stelle steht der Titel „GEHÖRT“
            it = self.gehoert_reihe.takeAt(1)
            if it.widget():
                it.widget().hide()
                it.widget().deleteLater()
        from PyQt5.QtGui import QIcon
        self._chip_knoepfe = {}
        for c in self.gehoert[:7]:
            info = cwk_cty.info(c, self.e["MeinLocator"])
            k = QPushButton(c)
            k.setProperty("art", "chip")
            k.setFixedHeight(self.gehoert_feld.hoehe)
            tipp = "%s%s – Klick übernimmt das Rufzeichen" % (info["land"] if info else "?",
                                                            (", %d km" % info["km"]) if info and info.get("km") else "")
            self._chip_knoepfe[c] = (k, tipp)
            self._chip_tipp(c)
            pm = QPixmap()
            b = cwk_cty.flag_bytes(info["fahne"]) if info and info.get("fahne") else None
            if b and pm.loadFromData(b):
                k.setIcon(QIcon(pm))
            k.clicked.connect(lambda _=False, c=c: self.call_uebernehmen(c))
            self.gehoert_reihe.addWidget(k)
        self.gehoert_feld.einpassen()

    def _link(self, url):
        s = url.toString()
        if s.startswith("call:"):
            self.call_uebernehmen(s[5:])
        elif s.startswith("f:"):
            try:
                self.pitch_wunsch.emit(int(s[2:]))
            except ValueError:
                pass

    def call_uebernehmen(self, call):
        if not call:
            return
        self._call_auto = False                       # von Hand gewählt (das Tool setzt den Merker selbst wieder)
        self.f_call.setText(call.upper())
        d = cwk_cty.info(call, self.e["MeinLocator"])
        if d:
            self.tafel.zeigen(d, False)
            self._tastung_tafel()
        self.qrz.abfragen(call)                # Antwort (auch aus dem Speicher) füllt NAME und QTH

    def tastung_von(self, call):
        """Tastung der Station mit diesem Rufzeichen (aus der Stationstrennung): (Urteil oder None, Wörter)."""
        call = (call or "").upper()
        bestes = (None, 0)
        for sp, c in self._calls_mit_balken().items():
            if c and c.upper() == call:
                u, n = self.sp_tastung.get(sp) or self.sp_tastung.get(str(sp)) or (None, 0)
                if (u is not None, n) > (bestes[0] is not None, bestes[1]):
                    bestes = (u, n)
        # gemerkt für die ganze Sitzung: die Stationstrennung fängt nach CLEAR oder Bandwechsel neu an
        if bestes[0] is not None:
            self.tastung_merk[call] = bestes
        elif call in self.tastung_merk:
            return self.tastung_merk[call]
        return bestes

    def _tastung_sammeln(self):
        """Jede Station mit Rufzeichen und sicherem Urteil in die Tastungs-Statistik (eigenes Rufzeichen nicht)."""
        mein = cwk_qrz.grundrufzeichen(self.e.get("MeinRufzeichen", ""))
        band = cwk_baender.name(self.band_jetzt) if getattr(self, "band_jetzt", None) else ""
        for sp, c in self._calls_mit_balken().items():
            if not c or sp in self.sp_alias or str(sp) in self.sp_alias:
                continue
            u, n = self.sp_tastung.get(sp) or self.sp_tastung.get(str(sp)) or (None, 0)
            if not u or cwk_qrz.grundrufzeichen(c) == mein:
                continue
            if cwk_baken.grund(c) in self.baken.b or cwk_baken.bereich(self.rig_hz):
                continue                       # Baken sind keine Funker – nicht in die Tastungs-Statistik
            if self.statistik.eintragen(c, u[0], n, band, u[2] if len(u) > 2 else ""):
                self._stat_neu = True
            je = self.sp_tastung_je.get(sp) or self.sp_tastung_je.get(str(sp)) or {}
            for betrieb, (ub, _nb) in je.items():      # dazu getrennt: wie gibt sie im CQ-Ruf, im Contest, im QSO?
                if ub and self.statistik.eintragen_betrieb(c, betrieb, ub[0]):
                    self._stat_neu = True
            # … und wie schnell sie auf ihre Gegenstation antwortet (jede Messung einmal, an ihrer laufenden Nummer)
            neu = [x for x in (self.sp_reaktion.get(sp) or self.sp_reaktion.get(str(sp)) or [])
                   if x[0] not in self._reak_gesehen]
            if neu:
                self._reak_gesehen.update(x[0] for x in neu)
                if self.statistik.reaktion_hinzu(c, [(x[1], x[2]) for x in neu]):
                    self._stat_neu = True
        if len(self._reak_gesehen) > 4000:             # nur behalten, was die Stationstrennung noch kennt
            da = {x[0] for werte in self.sp_reaktion.values() for x in werte}
            self._reak_gesehen &= da

    def _statistik_oeffnen(self):
        if self.stat_fenster is None:
            self.stat_fenster = cwk_statistik.StatistikFenster(self.statistik, self.e.get("MeinLocator", ""), self,
                                                               self.e.get("MeinRufzeichen", ""))
            self.stat_fenster.uebernehmen.connect(self.call_uebernehmen)
        self.stat_fenster.aktualisieren()
        self._stat_neu, self._stat_zeit = False, time.time()
        self.stat_fenster.show()
        self.stat_fenster.raise_()
        self.stat_fenster.activateWindow()

    AMPEL_FARBE = {"gut": ("#17701a", "#4cc552"), "mittel": ("#9a6700", "#e3a008"), "schlecht": ("#b3261e", "#f2706a"),
                   }

    def qso_ampel(self, z, senden_ok=True, senden_grund=""):
        """Kachel „QSO?“: Einschätzung für die Station, die gerade gibt (siehe cwk_ampel)."""
        self._snr_jetzt = z.get("snr")
        sp = self._sp_jetzt()
        if z.get("lock") not in ("lock", "schwach") or sp is None:
            # nichts gefasst: letzte Einschätzung noch 20 s stehen lassen (Pause zwischen den Durchgängen)
            if time.time() - getattr(self, "_ampel_zeit", 0) > 20:
                self.k_qso.setzen("–", "", farbe=None)
                self.k_qso.setToolTip("Klappt ein QSO mit der Station, die gerade zu hören ist?")
            return None
        woerter = " ".join(t for (a, t), m in zip(self.segmente[-40:], self.seg_meta[-40:])
                           if a == "rx" and m["quelle"] == "haupt" and m.get("sp") is not None
                           and self._sp_wurzel(m["sp"]) == sp).split()
        u, _n = self.sp_tastung.get(sp) or self.sp_tastung.get(str(sp)) or (None, 0)
        calls = self._calls_mit_balken()
        call = calls.get(sp) or calls.get(str(sp)) or ""
        stufe, wort, kurz, gruende = cwk_ampel.bewerten(woerter, z.get("snr"), u[0] if u else None, z.get("wpm"),
                                                        call, senden_ok, senden_grund)
        farbe = self.AMPEL_FARBE.get(stufe)
        self.k_qso.setzen(wort, kurz if len(kurz) <= 34 else kurz[:33] + "…",
                          farbe=(farbe[1] if F.dunkel() else farbe[0]) if farbe else None)
        self.k_qso.setToolTip("%s%s\n\n%s" % (("%s: " % call) if call else "", {
            "gut": "Ein QSO sollte klappen.", "mittel": "Ein QSO ist möglich, aber es wird holprig.",
            "schlecht": "Mit dieser Station lieber noch nicht – such dir eine, die sauberer ankommt.",
            "warten": "Noch zu wenig gehört."}[stufe], "\n".join(gruende)))
        self._ampel_zeit = time.time()
        return stufe

    def _tastung_nachziehen(self):
        """Mit dem Schild im Wasserfall auch Kachel, Gegenstation und Statistik auf denselben Stand bringen."""
        sp = self._sp_jetzt()
        if sp is not None:
            self._tastung_kachel(sp)
        self._tastung_tafel()
        self._tastung_sammeln()

    def _tastung_kachel(self, sp):
        """Kachel TASTUNG: die Station, die gerade gibt – sofort, auch wenn ihr Rufzeichen noch fehlt."""
        if sp is None:
            return
        k = self._sp_wurzel(sp)
        u, n = self.sp_tastung.get(k) or self.sp_tastung.get(str(k)) or (None, 0)
        vor = self.sp_tastung_vor.get(k) or self.sp_tastung_vor.get(str(k))
        calls = self._calls_mit_balken()
        call = calls.get(k) or calls.get(str(k)) or ""
        wer = call or "Rufzeichen fehlt noch"
        if u:
            self.k_tastung.setzen(cwk_tastung.KURZ[u[0]], wer, farbe=cwk_tastung.FARBE_HELL[u[0]] if F.dunkel()
                                  else cwk_tastung.FARBE[u[0]])
        elif vor:
            self.k_tastung.setzen(cwk_tastung.KURZ[vor[0]] + "?", "erster Eindruck · %s" % wer,
                                  farbe=cwk_tastung.FARBE_HELL[vor[0]] if F.dunkel() else cwk_tastung.FARBE[vor[0]])
        else:
            self.k_tastung.setzen("misst …", "%d von %d Wörtern" % (min(n, cwk_tastung.MIN_WOERTER),
                                                                  cwk_tastung.MIN_WOERTER))

    def tastung_vor_von(self, call):
        call = (call or "").upper()
        for sp, c in self._calls_mit_balken().items():
            if c and c.upper() == call:
                v = self.sp_tastung_vor.get(sp) or self.sp_tastung_vor.get(str(sp))
                if v:
                    self.tastung_vor_merk[call] = v
                    return v
        return self.tastung_vor_merk.get(call)

    def _tastung_tafel(self):
        if getattr(self, "tafel", None) is not None and self.tafel._call:
            self.tafel.tastung_zeigen(*self.tastung_von(self.tafel._call),
                                      vor=self.tastung_vor_von(self.tafel._call))
        for c in list(getattr(self, "_chip_knoepfe", {})):
            self._chip_tipp(c)

    def _chip_tipp(self, c):
        """Tipp am Knopf unter GEHÖRT: Land, Entfernung und – sobald gemessen – die Tastung."""
        k, tipp = self._chip_knoepfe[c]
        u, _n = self.tastung_von(c)
        try:
            k.setToolTip(tipp + ("\nTastung: %s" % u[1] if u else ""))
        except RuntimeError:
            self._chip_knoepfe.pop(c, None)          # Knopf schon gelöscht

    def _qrz_da(self, call, d):
        """Antwort von QRZ.com: in der Tafel zeigen, wenn sie diese Station zeigt; zur Station im Feld CALL
        Name und QTH eintragen, wenn die Felder leer sind."""
        if cwk_qrz.grundrufzeichen(self.tafel._call) == call:
            self.tafel.qrz_zeigen(d)
        if "fehler" in d or cwk_qrz.grundrufzeichen(self.f_call.text()) != call:
            return
        name = cwk_qrz.name_kurz(d)
        if name and not self.f_name.text().strip():
            self.f_name.setText(name)
        ort = (d.get("addr2") or "").strip().upper()
        if ort and not self.f_qth.text().strip():
            self.f_qth.setText(ort)

    def _call_feld(self, text):
        """Neue Zielstation: Farben im Empfang und im Wasserfall gleich anpassen, RST neu ermitteln."""
        self.rst.leeren()
        self._zeichnen()
        if self.mz is not None:
            self.stationen_setzen(self.mz, getattr(self, "_letzter_z", {}))
        self._vorschau()                      # MIT RUFZEICHEN: die Vorschau hängt am Feld CALL

    def qso_leeren(self):
        for f in (self.f_call, self.f_name, self.f_qth):
            f.clear()
        self.f_rst_s.setText("599")
        self.f_rst_r.setText("599")
        self.rst_s_hand = self.rst_r_hand = False
        self.rst.leeren()
        if getattr(self, "_contest_letzte", None) != "cq":
            self._contest_letzte = None
            self._contest_weiter(None)                # neues QSO: im Contest blinkt nichts mehr
        if hasattr(self, "f_austausch"):
            self.f_austausch.setText("")
            self._rx_contest, self._austausch_hand = "", False
            self._call_auto, self._contest_fremd = False, None

    def _sender_jetzt(self):
        """Rufzeichen der Station, die zuletzt auf dem Empfangsbalken gab (soweit bekannt)."""
        for (art, text), meta in zip(reversed(self.segmente), reversed(self.seg_meta)):
            if art == "rx" and meta["quelle"] == "haupt":
                if meta.get("sp") is None:
                    return None
                return self.sp_calls.get(self._sp_wurzel(meta["sp"])) or None
        return None

    def rst_probe(self, z, s_db):
        """Alle 0,25 s vom Empfang: Signal der Station auf dem Empfangsbalken für den RST mitzählen."""
        if z.get("lock") not in ("lock", "schwach"):
            return
        ziel, sender = self.ziel(), self._sender_jetzt()
        if ziel and sender and sender != ziel:
            return                                # gerade gibt eine andere Station (z. B. im Pile-up)
        self.rst.probe(time.time(), s_db, z.get("snr"))
        w = self.rst.wert()
        if w and not self.rst_s_hand:
            if self.f_rst_s.text() != w[0]:
                self.f_rst_s.setText(w[0])
            self.f_rst_s.setToolTip("RST für die Gegenstation, selbst ermittelt: %s\n"
                                    "Selbst eintippen überschreibt es bis zum nächsten QSO." % w[1])

    def _rst_empfangen(self):
        """Gibt mir die Gegenstation im laufenden Durchgang einen Rapport? Dann ins Feld RST empf."""
        if self.rst_r_hand or not self.segmente or self.segmente[-1][0] != "rx" \
                or self.seg_meta[-1]["quelle"] != "haupt":
            return
        text = self.segmente[-1][1][-160:]
        mein = self.e["MeinRufzeichen"].upper()
        woerter = text.upper().split()
        ziel, sender = self.ziel(), self._sender_jetzt()
        an_mich = bool(mein) and mein in woerter
        if not an_mich and ziel and sender == ziel:
            fremde = [w for w in woerter if ist_call(w) and w not in (ziel, mein)]
            an_mich = not fremde                  # die Zielstation, und sie spricht niemand anderen an
        if not an_mich:
            return
        r = cwk_text.rapport_an_mich(text, mein)
        if r and self.f_rst_r.text() != r:
            self.f_rst_r.setText(r)

    def _loggen(self):
        self.log_wunsch.emit({"CALL": self.f_call.text(), "RST_SENT": self.f_rst_s.text(), "RST_RCVD": self.f_rst_r.text(),
                              "NAME": self.f_name.text(), "QTH": self.f_qth.text()})

    def _log_oeffnen(self):
        self._loggen()

    def moveEvent(self, ev):
        self.vs_fenster.hide()                 # die Vorschlagskarte hängt am Eingabefeld – nicht stehen lassen
        super().moveEvent(ev)

    def closeEvent(self, ev):
        self.vs_fenster.hide()
        if self.statistik.schmutzig:
            self.statistik.speichern()
        if self.stat_fenster is not None:
            self.stat_fenster.close()
        if self.baken.schmutzig:
            self.baken.speichern()
        if self.baken_fenster is not None:
            self.baken_fenster.close()
        if self.filter_fenster is not None:                 # merken, wohin das Filterfenster geschoben wurde
            self.e["FilterFensterPos"] = [self.filter_fenster.x(), self.filter_fenster.y()]
            self.filter_fenster.close()
        self.schliessen_wunsch.emit()
        super().closeEvent(ev)

    def thema_setzen(self, name="hell"):
        """Farbschema hell oder dunkel (Einstellungen → Darstellung). Vieles wird beim Bau des Fensters gefärbt –
        ein Wechsel wirkt darum ganz erst nach einem Neustart."""
        F.setzen(name if name in F.NAMEN else "hell")
        app = QApplication.instance()
        app.setPalette(F.palette())
        app.setStyleSheet(F.stylesheet())
        self.wasserfall.farben(F.f("flaeche"), F.f("text"), F.f("rand_mut"))
        self.smeter.thema = "konsole_dunkel" if F.thema() == "nachtblau" else "flach"
        self.smeter.nur_weiss = True
        self.smeter.nacht = False
        self.smeter.knoepfe = False             # kein Abdocken/✕ – das S-Meter gehört fest ins Fenster
        self.smeter.klickbar = True             # Klick: Anzeige zum Drehen der Antenne
        self.smeter.setToolTip("S-Meter vom Funkgerät. Beim Senden zeigt die Nadel die Leistung (blaue Skala).\n"
                               "Klick oder Leertaste: Anzeige zum Drehen der Antenne – der Signalpegel als Verlauf,\n"
                               "mit „besser/schlechter“ und dem Maximum.")
        self.smeter.setCursor(Qt.ArrowCursor)
        self.smeter.setToolTip("S-Meter vom Funkgerät (CAT). Beim Senden: ALC, Leistung und SWR.")
        self._schrift_setzen()                  # nach dem Stylesheet: sonst fallen die Textfelder im Teiler auf die
        self._zeichnen()                        # Grundschrift zurück


def app_vorbereiten(argv, thema="hell"):
    if QApplication.instance() is None:
        try:
            cwk_qrzseite.start_vorbereiten()       # Grafik-Einstellung für die Web-Ansicht (Reiter QRZ), Schutz vor Absturz
        except Exception:
            try:
                QApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
            except Exception:
                pass
    app = QApplication.instance() or QApplication(argv)
    app.setStyle(QStyleFactory.create("Fusion"))
    f = QFont()
    if hasattr(f, "setFamilies"):
        f.setFamilies(F.schriften()[0])
    f.setPointSize(10)
    app.setFont(f)
    F.setzen(thema if thema in F.NAMEN else "hell")
    F.schrift_laden()
    app.setPalette(F.palette())
    app.setStyleSheet(F.stylesheet())
    return app
