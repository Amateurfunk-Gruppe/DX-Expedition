# -*- coding: utf-8 -*-
"""CW-Bedienfläche: in der Betriebsart CW steht sie an der Stelle von Bandaktivität und Rx-Frequenz, der untere Block
des Hauptfensters (Frequenz, DX Call, Tx-Felder, Automatik) macht ihr Platz. Aufbau wie in der CW-Konsole:

  Kopf     Frequenz mit den Feldern CW und FIL, darunter der Zustand des Funkgeräts; Kacheln WPM, SNR, Tastung und
           „QSO?“ der Station, die gerade zu hören ist; das S-Meter.
  links    Empfang (gehört) und Klartext nebeneinander; darunter Senden: Vorschau, Eingabe, F1 … F11, QSO-Felder.
  Mitte    Gesendet; Kacheln Zustand, BK-IN, SWR, Keyer.
  rechts   Gegenstation; Decoder mit Filterbild, den Reglern Empfindlichkeit, Breite und Glätte und den Kacheln Lock,
           Tonhöhe und AFC.
  unten    die Betriebsarten (der Knopfblock des Hauptfensters ist in CW nicht zu sehen).

Gegeben wird über die Tastung des Funkgeräts (Feld „CW“: das Funkgerät steht auf CW, der Keyer im Funkgerät gibt den
Text) oder wie bisher als Ton über die Soundkarte (Feld „USB“). Die Fläche selbst sendet nie von sich aus – nur auf
einen Knopf, eine F-Taste oder Enter."""
import os
import re
import time
from urllib.parse import quote

from PyQt5.QtCore import QEvent, QPointF, QRectF, Qt, QUrl, pyqtSignal
from PyQt5.QtGui import QColor, QDesktopServices, QPainter, QPen, QPolygonF
from PyQt5.QtWidgets import (QApplication, QDialog, QDialogButtonBox, QFormLayout, QFrame, QGridLayout, QHBoxLayout,
                             QLabel, QLineEdit, QMenu, QPlainTextEdit, QPushButton, QSizePolicy, QSlider, QVBoxLayout,
                             QWidget)

import dxm_cw
import dxm_cw_ampel
import dxm_cw_deepcw
import dxm_cw_deutsch
import dxm_cw_einst
import dxm_cw_englisch
import dxm_cw_klartext
import dxm_cw_nachziehen
import dxm_cw_seite
import dxm_cw_tastung
import dxm_cw_text
import dxm_cw_woerter
import dxm_frequenzen
import dxm_i18n
import dxm_ordner
import dxm_zeit

TASTEN = [("CQ", "CQ CQ CQ DE {MYCALL} {MYCALL} {MYCALL} K"), ("Antwort", "{CALL} DE {MYCALL} {MYCALL} K"),
          ("Rapport", "{CALL} {GM} RST {RST} BK"), ("599", "{CALL} {RST} TU"), ("Name/QTH", "OP {MYNAME} QTH {MYQTH}"),
          ("Bitte wdh.", "PSE AGN"), ("QRZ?", "QRZ? DE {MYCALL} K"), ("73", "{CALL} DE {MYCALL} TNX FER QSO 73 <SK> E E"),
          ("Nr?", "NR?"), ("Rufzeichen", "{MYCALL}"), ("Tschüss", "73 TU <SK>")]
PLATZHALTER = "{MYCALL} {CALL} {RST} {NAME} {QTH} {MYNAME} {MYQTH} {MYLOC} {GM}   <AR> <SK> <KN> <BT>"
EMPF_KURZ = ["robust", "normal", "empfindl.", "sehr empf."]
BREITE_KURZ = ["s. breit", "breit", "autom.", "schmal", "s. schmal"]
GLATT_KURZ = ["aus", "leicht", "mittel", "stark"]
REGLER = {"empf": 1, "breite": 2, "glatt": 0, "auto": True, "deep": True, "folge": False}
BK_FOLGE = ["semi", "full", "aus"]
BK_NAME = {"semi": "SEMI", "full": "FULL", "aus": "AUS"}
LOCK_NAME = {"lock": "LOCK", "schwach": "SCHWACH", "suche": "SUCHE"}
MITSCHNITT_S = 60                   # so viele Sekunden hält der Mitschnitt fest
RUF_STUECK = re.compile(r"[A-Z0-9/]{3,12}")
_NAME = re.compile(r"\b(?:NAME|OP)\s+(?:IS\s+|HR\s+)?([A-Z]{2,12})\b")
_QTH = re.compile(r"\bQTH\s+(?:IS\s+|HR\s+|NR\s+)?([A-Z]{2,20})\b")
_KEIN_NAME = {"IS", "HR", "ES", "QTH", "NAME", "OP", "RST", "UR", "DE", "BK", "KN", "AGN", "PSE"}


def _t(text):
    return dxm_i18n.tr(text)


def einsetzen(text, werte):
    """Platzhalter ersetzen. Fehlt ein Wert, bleibt der Platzhalter stehen (fehlende() sagt welcher) – so geht nie
    versehentlich „{CALL}“ als Buchstaben hinaus."""
    def ers(m):
        v = (werte.get(m.group(1).upper()) or "").strip().upper()
        return v if v else m.group(0)
    return re.sub(r"\{([A-Za-z]+)\}", ers, text or "")


def fehlende(text):
    return sorted(set(re.findall(r"\{[A-Za-z]+\}", text or "")))


def gruss(stunde=None):
    """GM, GA oder GE nach der eigenen Uhrzeit."""
    h = time.localtime().tm_hour if stunde is None else int(stunde)
    return "GM" if 4 <= h < 12 else "GA" if 12 <= h < 18 else "GE"


def gegenstation(text, mein=""):
    """Das Rufzeichen, das im gehörten Text am ehesten die Gegenstation ist: was nach „DE“ steht, zählt dreifach, sonst
    das häufigste – bei Gleichstand das zuletzt gehörte. '' wenn keines zu finden ist."""
    mein = (mein or "").upper()
    w = [x.strip(",.?=") for x in (text or "").upper().split()]
    punkte, zuletzt = {}, {}
    for i, x in enumerate(w):
        if not x or x == mein or not RUF_STUECK.fullmatch(x) or not dxm_cw_woerter.ist_rufzeichen(x):
            continue
        punkte[x] = punkte.get(x, 0) + (3 if i and w[i - 1] == "DE" else 1)
        zuletzt[x] = i
    if not punkte:
        return ""
    return max(punkte, key=lambda k: (punkte[k], zuletzt[k]))


def angaben(text, mein=""):
    """Was die Gegenstation über sich gesagt hat: {"rst": Rapport an mich, "name": …, "qth": …} – nur was zu finden ist."""
    t = " ".join(x for x in (text or "").upper().split() if x not in ("=", "<BT>"))
    aus = {}
    r = dxm_cw_text.rapport_an_mich(t, mein)
    if r:
        aus["rst"] = r
    m = _NAME.findall(t)
    m = [x for x in m if x not in _KEIN_NAME]
    if m:
        aus["name"] = m[-1].capitalize()
    q = [x for x in _QTH.findall(t) if x not in _KEIN_NAME]
    if q:
        aus["qth"] = q[-1].capitalize()
    return aus


def google_adresse(text, ziel="de"):
    """Adresse, mit der Google den gehörten Text übersetzt (die letzten 1500 Zeichen)."""
    t = " ".join((text or "").split())
    if len(t) > 1500:
        t = t[-1500:].split(" ", 1)[-1]
    return "https://translate.google.com/?sl=auto&tl=%s&op=translate&text=%s" % (ziel, quote(t, safe="")) if t else ""


class Kachel(QFrame):
    """Kleine Anzeige: Titel, großer Wert, eine Zeile darunter. Manche lassen sich anklicken."""
    geklickt = pyqtSignal()

    def __init__(self, titel, tipp="", klickbar=False, hoch=False):
        super().__init__()
        self.setObjectName("cwKachel")
        self.klickbar = klickbar
        v = QVBoxLayout(self)
        v.setContentsMargins(6, 4, 6, 4)
        v.setSpacing(0)
        self.t, self.wert, self.u = QLabel(titel), QLabel("–"), QLabel("")
        for lab, name in ((self.t, "cwKachelTitel"), (self.wert, "cwKachelWert"), (self.u, "cwKachelUnter")):
            lab.setObjectName(name)
            lab.setAlignment(Qt.AlignCenter)
            v.addWidget(lab)
        self.setToolTip(tipp)
        if klickbar:
            self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding if hoch else QSizePolicy.Fixed)

    def setzen(self, wert, unter="", farbe=None):
        if self.wert.text() != wert:
            self.wert.setText(wert)
        if self.u.text() != unter:
            self.u.setText(unter)
        stil = "color: %s;" % farbe if farbe else ""
        if self.wert.styleSheet() != stil:
            self.wert.setStyleSheet(stil)

    def mouseReleaseEvent(self, e):
        if self.klickbar and e.button() == Qt.LeftButton and self.rect().contains(e.pos()):
            self.geklickt.emit()
        super().mouseReleaseEvent(e)


class FilterBild(QWidget):
    """Das Spektrum um die Tonhöhe, darin der Ton der Station und die Breite des Decoder-Filters."""

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(84)
        self.daten, self.pitch, self.halb, self.lock, self.afc = None, 0.0, None, "suche", True

    def zeigen(self, daten, pitch, halb, lock, afc):
        self.daten, self.pitch, self.halb, self.lock, self.afc = daten, float(pitch or 0), halb, lock, bool(afc)
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        b, h = self.width(), self.height()
        p.fillRect(self.rect(), QColor("#0b1d3f"))
        f = p.font()
        f.setPixelSize(11)
        f.setBold(True)
        p.setFont(f)
        oben, unten = 16, 16
        p.setPen(QColor({"lock": "#7CFC9A", "schwach": "#ffd84a"}.get(self.lock, "#dbe7ff")))
        p.drawText(QRectF(6, 1, b - 12, oben), Qt.AlignLeft | Qt.AlignVCenter, LOCK_NAME.get(self.lock, "SUCHE"))
        p.setPen(QColor("#dbe7ff"))
        p.drawText(QRectF(6, 1, b - 12, oben), Qt.AlignRight | Qt.AlignVCenter, "AFC" if self.afc else _t("AFC AUS"))
        feld = QRectF(6, oben, b - 12, h - oben - unten)
        p.setPen(QPen(QColor("#5b7bb8"), 1))
        p.drawLine(QPointF(feld.left(), feld.bottom()), QPointF(feld.right(), feld.bottom()))
        if self.daten:
            fr, y = self.daten
            f0, f1 = fr[0], fr[-1]
            x = lambda hz: feld.left() + (hz - f0) / max(1.0, f1 - f0) * feld.width()
            if self.halb and self.pitch:
                x1, x2 = max(feld.left(), x(self.pitch - self.halb)), min(feld.right(), x(self.pitch + self.halb))
                if x2 > x1:
                    p.fillRect(QRectF(x1, feld.top(), x2 - x1, feld.height()), QColor(42, 111, 232, 110))
            p.setPen(QPen(QColor("#8fd0ff"), 1.4))
            p.drawPolyline(QPolygonF([QPointF(x(a), feld.bottom() - min(1.0, v) * (feld.height() - 2)) for a, v in zip(fr, y)]))
            if self.pitch and f0 <= self.pitch <= f1:
                p.setPen(QPen(QColor("#ffe36b"), 2))
                p.drawLine(QPointF(x(self.pitch), feld.top()), QPointF(x(self.pitch), feld.bottom()))
        p.setPen(QColor("#dbe7ff"))
        fuss = QRectF(6, h - unten, b - 12, unten)
        p.drawText(fuss, Qt.AlignLeft | Qt.AlignVCenter, (_t("BREITE ±%d Hz") % round(self.halb)) if self.halb else _t("BREITE –"))
        p.drawText(fuss, Qt.AlignRight | Qt.AlignVCenter, (_t("TON %d Hz") % round(self.pitch)) if self.pitch else _t("TON –"))
        p.end()


class Eingabe(QLineEdit):
    """Sendezeile: Enter sendet, Esc bricht ab, F1 … F11 geben die Textknöpfe – auch wenn das Hauptfenster diese
    Tasten sonst selbst belegt."""
    taste = pyqtSignal(int)             # 1 … 11 = F-Taste, 0 = Esc

    def event(self, e):
        if e.type() == QEvent.ShortcutOverride and (Qt.Key_F1 <= e.key() <= Qt.Key_F11 or e.key() == Qt.Key_Escape):
            e.accept()
            return True
        return super().event(e)

    def keyPressEvent(self, e):
        if Qt.Key_F1 <= e.key() <= Qt.Key_F11 and not e.modifiers() & (Qt.ControlModifier | Qt.AltModifier):
            self.taste.emit(e.key() - Qt.Key_F1 + 1)
            return
        if e.key() == Qt.Key_Escape:
            self.taste.emit(0)
            return
        super().keyPressEvent(e)


class CwFlaeche(QWidget):
    deep_gemeldet = False               # der Hinweis, dass DeepCW nicht eingerichtet ist, kam in diesem Programmlauf schon

    def __init__(self, w, lesefenster):
        super().__init__()
        self.w = w
        self.setObjectName("cwFlaeche")
        self.aktiv = False
        self.funk = {"an": False, "grund": "", "fil": 0, "breite": 0, "pitch": 0, "bk": "semi", "wpm": 0}
        self.funk_wunsch = False            # das Funkgerät soll auf CW stehen
        self.zeilen = [""]                  # gehörte Zeilen, die letzte läuft noch
        self._klar = {}                     # Zeile → Klartext
        self._klar_gezeigt = None
        self._deutsch = False
        self._swr = None
        self._dial = None
        self._freq_platz = None             # wo die Frequenzanzeige im Hauptfenster sitzt
        self._versteckt = []
        self._station = ""
        self._ton_alt = None
        self.nachziehen = dxm_cw_nachziehen.Nachziehen()
        self._laedt = True                  # beim Aufbau: gesetzte Schalter sind keine Eingabe
        self._bauen(lesefenster)
        self._laedt = False
        self._regler_zeigen()
        self._tasten_zeigen()
        w.cat.cw_stand.connect(self._funk_stand)
        w.cat.messwerte.connect(self._messwerte)
        w.cat.verbindung.connect(lambda *_: self._funk_zeigen())
        w.sender.fehler.connect(self._sende_fehler)

    # ------------------------------------------------------------------ Aufbau
    def _karte(self, titel=None):
        k = QFrame()
        k.setObjectName("cwKarte")
        v = QVBoxLayout(k)
        v.setContentsMargins(8, 6, 8, 8)
        v.setSpacing(5)
        if titel:
            v.addWidget(self._titel(titel))
        return k, v

    @staticmethod
    def _titel(text):
        lab = QLabel(text)
        lab.setObjectName("cwTitel")
        return lab

    def _knopf(self, text, tipp, fn=None, schalter=False, name="cwKnopf"):
        b = QPushButton(text)
        b.setObjectName(name)
        b.setToolTip(tipp)
        b.setCheckable(schalter)
        b.setFocusPolicy(Qt.NoFocus)
        b.setCursor(Qt.PointingHandCursor)
        if fn is not None:
            (b.toggled if schalter else b.clicked).connect(fn)
        return b

    def _bauen(self, lesefenster):
        m = self.w.E.m
        haupt = QVBoxLayout(self)
        haupt.setContentsMargins(0, 2, 0, 0)
        haupt.setSpacing(6)

        # ----- Kopf: Frequenz, Kacheln der Station, S-Meter
        kopf = QHBoxLayout()
        kopf.setSpacing(6)
        fk, fv = self._karte()
        zeile = QHBoxLayout()
        zeile.setSpacing(8)
        self.k_art = self._knopf("CW", "", self._art_umschalten, name="cwFeld")
        self.freqPlatz = QHBoxLayout()
        self.freqPlatz.setContentsMargins(0, 0, 0, 0)
        self.k_fil = self._knopf("FIL1", "", self._filter_weiter, name="cwFeld")
        zeile.addWidget(self.k_art, 0, Qt.AlignVCenter)
        zeile.addLayout(self.freqPlatz, 1)
        zeile.addWidget(self.k_fil, 0, Qt.AlignVCenter)
        fv.addLayout(zeile)
        self.stand = QLabel("")
        self.stand.setObjectName("cwStand")
        self.stand.setTextFormat(Qt.RichText)
        fv.addWidget(self.stand)
        kopf.addWidget(fk, 5)
        self.k_wpm = Kachel("WPM", _t("Erkanntes Tempo der Station (Wörter je Minute)."), hoch=True)
        self.k_snr = Kachel("SNR", _t("Signal der Station über dem Rauschen."), hoch=True)
        self.k_tastung = Kachel(_t("TASTUNG"), _t("Womit gibt die Station, die gerade zu hören ist? Maschine, Paddle, Bug "
                                                 "oder Handtaste – aus den gemessenen Zeiten."), hoch=True)
        self.k_qso = Kachel("QSO?", _t("Klappt ein QSO mit der Station, die gerade zu hören ist? Eingeschätzt aus "
                                       "Signal, Tastung, Tempo und wie sauber sie sich lesen lässt."), hoch=True)
        for k in (self.k_wpm, self.k_snr, self.k_tastung, self.k_qso):
            kopf.addWidget(k, 2)
        self.smeterPlatz = QHBoxLayout()
        self.smeterPlatz.setContentsMargins(0, 0, 0, 0)
        kopf.addLayout(self.smeterPlatz, 0)
        haupt.addLayout(kopf)

        # ----- Arbeitsbereich: drei Spalten
        mitte = QHBoxLayout()
        mitte.setSpacing(6)
        links = QVBoxLayout()
        links.setSpacing(6)
        # Empfang und Klartext
        ek, ev = self._karte()
        paar = QHBoxLayout()
        paar.setSpacing(8)
        a = QVBoxLayout()
        a.setSpacing(4)
        a.addWidget(self._titel(_t("EMPFANG · GEHÖRT")))
        self.rx = lesefenster()
        self.rx.setObjectName("cwText")
        self.rx.setToolTip(_t("Was der Decoder liest. Doppelklick auf ein Rufzeichen: es kommt ins Feld CALL."))
        self.rx.gewaehlt.connect(self._ruf_gewaehlt)
        a.addWidget(self.rx, 1)
        paar.addLayout(a, 1)
        b = QVBoxLayout()
        b.setSpacing(4)
        bk = QHBoxLayout()
        bk.addWidget(self._titel(_t("KLARTEXT")), 1)
        self.k_google = self._knopf("GOOGLE", _t("Den gehörten Text im Browser von Google übersetzen lassen."), self._google,
                                    name="cwKlein")
        bk.addWidget(self.k_google)
        b.addLayout(bk)
        self.klar = QPlainTextEdit()
        self.klar.setObjectName("cwText")
        self.klar.setReadOnly(True)
        self.klar.setToolTip(_t("Der gehörte Text als Satz: Abkürzungen und Q-Gruppen ausgeschrieben."))
        b.addWidget(self.klar, 1)
        paar.addLayout(b, 1)
        ev.addLayout(paar, 1)
        r = QHBoxLayout()
        r.addWidget(self._knopf("CLEAR", _t("Empfang und Klartext leeren."), self.leeren))
        r.addWidget(self._knopf(_t("KOPIEREN"), _t("Den gehörten Text in die Zwischenablage."), self._kopieren))
        self.k_uebersetzen = self._knopf(_t("ÜBERSETZEN"), _t("Klartext ein oder aus."), self._schalter_geaendert, schalter=True)
        self.k_uebersetzen.setChecked(bool(m.get("CwUebersetzen", True)))
        r.addWidget(self.k_uebersetzen)
        r.addStretch(1)
        ev.addLayout(r)
        links.addWidget(ek, 3)
        # Senden
        sk, sv = self._karte()
        r = QHBoxLayout()
        self.vorschau = QLabel("")
        self.vorschau.setObjectName("cwVorschau")
        self.vorschau.setWordWrap(True)
        self.vorschau.setToolTip(_t("So geht der Text hinaus."))
        r.addWidget(self.vorschau, 1)
        self.k_klartext = self._knopf(_t("KLARTEXT → CW"), _t("Deutsch geschriebenen Text in die üblichen Abkürzungen setzen "
                                                             "(„danke für den Anruf“ → TNX FER CALL). Die Vorschau zeigt, "
                                                             "was hinausgeht."), self._schalter_geaendert, schalter=True)
        self.k_klartext.setChecked(bool(m.get("CwKlartextCw", False)))
        r.addWidget(self.k_klartext, 0, Qt.AlignTop)
        sv.addLayout(r)
        r = QHBoxLayout()
        self.eingabe = Eingabe()
        self.eingabe.setObjectName("cwEingabe")
        self.eingabe.setPlaceholderText(_t("Text eingeben – Enter sendet, Esc bricht ab"))
        self.eingabe.returnPressed.connect(self.senden_eingabe)
        self.eingabe.textChanged.connect(lambda *_: self._vorschau())
        self.eingabe.taste.connect(self._taste)
        r.addWidget(self.eingabe, 1)
        self.k_senden = self._knopf(_t("SENDEN"), _t("Den Text geben (Enter)."), self.senden_eingabe, name="cwSenden")
        self.k_stop = self._knopf("STOP", _t("Sofort aufhören (Esc)."), lambda: self.w.tx_anhalten(), name="cwStop")
        r.addWidget(self.k_senden)
        r.addWidget(self.k_stop)
        sv.addLayout(r)
        r = QHBoxLayout()
        r.setSpacing(4)
        self.k_tasten = []
        for i in range(len(TASTEN)):
            kn = self._knopf("", "", lambda _=False, n=i: self.taste(n), name="cwTaste")
            kn.setContextMenuPolicy(Qt.CustomContextMenu)
            kn.customContextMenuRequested.connect(lambda _p, n=i: self._taste_aendern(n))
            self.k_tasten.append(kn)
            r.addWidget(kn, 1)
        sv.addLayout(r)
        g = QGridLayout()
        g.setHorizontalSpacing(6)
        g.setVerticalSpacing(2)
        self.felder = {}
        for i, (name, titel, breit, tipp) in enumerate((
                ("call", "CALL", 3, _t("Rufzeichen der Gegenstation ({CALL} in den Textknöpfen).")),
                ("rst_ges", _t("RST ges."), 2, _t("Rapport, den du gibst ({RST}).")),
                ("rst_empf", _t("RST empf."), 2, _t("Rapport, den du bekommen hast.")),
                ("name", "NAME", 3, _t("Name der Gegenstation ({NAME}).")),
                ("qth", "QTH", 3, _t("Standort der Gegenstation ({QTH}).")))):
            g.addWidget(self._titel(titel), 0, i)
            e = QLineEdit()
            e.setObjectName("cwFeldEingabe")
            e.setToolTip(tipp)
            e.textChanged.connect(lambda *_: self._vorschau())
            g.addWidget(e, 1, i)
            g.setColumnStretch(i, breit)
            self.felder[name] = e
        self.felder["rst_ges"].setText("599")
        sv.addLayout(g)
        r = QHBoxLayout()
        r.addWidget(self._knopf(_t("Neues QSO"), _t("Die QSO-Felder leeren."), self.neues_qso), 1)
        r.addWidget(self._knopf(_t("LOGGEN"), _t("Das QSO mit den Feldern oben ins Logbuch schreiben."), self.loggen,
                                name="cwSenden"), 1)
        r.addWidget(self._knopf(_t("Meine Angaben"), _t("Eigener Name und Standort für die Textknöpfe ({MYNAME}, {MYQTH})."),
                                self._meine_angaben), 1)
        sv.addLayout(r)
        links.addWidget(sk, 0)
        mitte.addLayout(links, 6)

        # Mitte: Gesendet und Kacheln des Senders
        ms = QVBoxLayout()
        ms.setSpacing(6)
        gk, gv = self._karte(_t("GESENDET"))
        self.tx = QPlainTextEdit()
        self.tx.setObjectName("cwGesendet")
        self.tx.setReadOnly(True)
        self.tx.setMaximumBlockCount(500)
        gv.addWidget(self.tx, 1)
        ms.addWidget(gk, 1)
        kg = QGridLayout()
        kg.setSpacing(6)
        self.k_zustand = Kachel(_t("ZUSTAND"), _t("Empfang oder Senden."))
        self.k_bk = Kachel("BK-IN", _t("Break-in des Funkgeräts. Klick: SEMI → FULL → AUS.\nOhne BK-IN gibt das Funkgerät "
                                       "den Text nur als Mithörton."), klickbar=True)
        self.k_swr = Kachel("SWR", _t("Stehwellenverhältnis der letzten Aussendung (vom Funkgerät gemessen)."))
        self.k_keyer = Kachel("KEYER", _t("Tempo, mit dem du gibst. Klick: wählen."), klickbar=True)
        self.k_bk.geklickt.connect(self._bk_weiter)
        self.k_keyer.geklickt.connect(self._tempo_waehlen)
        for i, k in enumerate((self.k_zustand, self.k_bk, self.k_swr, self.k_keyer)):
            kg.addWidget(k, i // 2, i % 2)
        ms.addLayout(kg)
        mitte.addLayout(ms, 2)

        # rechts: Gegenstation und Decoder
        rs = QVBoxLayout()
        rs.setSpacing(6)
        sk2, sv2 = self._karte(_t("GEGENSTATION"))
        self.station = QLabel("–")
        self.station.setObjectName("cwStation")
        sv2.addWidget(self.station)
        r = QHBoxLayout()
        r.addWidget(self._knopf(_t("Übernehmen"), _t("Rufzeichen und, was die Station über sich gesagt hat (Rapport, Name, "
                                                     "QTH), in die QSO-Felder."), self.uebernehmen), 2)
        r.addWidget(self._knopf("QRZ", _t("Die Station bei qrz.com nachschlagen."), self._qrz), 1)
        sv2.addLayout(r)
        rs.addWidget(sk2)
        dk, dv = self._karte()
        r = QHBoxLayout()
        r.addWidget(self._titel("DECODER"), 1)
        r.addWidget(self._knopf("REACQUIRE", _t("Tonhöhe, Tempo und Schwellen neu bestimmen."),
                                lambda: self.w.frei.cw_befehl("suchen"), name="cwKlein"))
        dv.addLayout(r)
        self.bild = FilterBild()
        dv.addWidget(self.bild)
        rg = QGridLayout()
        rg.setHorizontalSpacing(6)
        rg.setVerticalSpacing(3)
        self.regler_teile = {}
        for i, (name, titel, namen, tipp) in enumerate((
                ("empf", _t("Empfindlichkeit"), EMPF_KURZ, _t("Wie leise ein Signal sein darf: robust liest nur kräftige "
                                                             "Signale, sehr empfindlich auch schwache – mit mehr Fehlzeichen.")),
                ("breite", _t("Breite"), BREITE_KURZ, _t("Breite des Decoder-Filters: automatisch wählt nach Tempo und Signal, "
                                                         "schmal hilft bei Nachbarstationen, breit bei schnellem Geben.")),
                ("glatt", _t("Glätte"), GLATT_KURZ, _t("Glättet das Signal vor dem Lesen – hilft bei Prasseln und Schwund.")))):
            rg.addWidget(QLabel(titel), i, 0)
            s = QSlider(Qt.Horizontal)
            s.setRange(0, len(namen) - 1)
            s.setPageStep(1)
            s.setToolTip(tipp)
            s.setFocusPolicy(Qt.NoFocus)
            lab = QLabel("")
            lab.setObjectName("cwReglerWert")
            lab.setMinimumWidth(62)
            s.valueChanged.connect(lambda _v, n=name: self._regler_geaendert(n))
            rg.addWidget(s, i, 1)
            rg.addWidget(lab, i, 2)
            self.regler_teile[name] = (s, lab, namen)
        rg.setColumnStretch(1, 1)
        dv.addLayout(rg)
        r = QHBoxLayout()
        r.setSpacing(4)
        self.k_auto = self._knopf("AUTO", _t("Das Tempo der Station selbst nachführen. Aus: das Tempo von jetzt bleibt fest "
                                             "(hilft bei schwachen Signalen)."), lambda _an: self._regler_geaendert("auto"),
                                  schalter=True)
        # Der zweite Decoder DeepCW: den Schalter gibt es nur, wenn Modell und onnxruntime da sind
        self.deep_da, self.deep_fehlt = dxm_cw_deepcw.vorhanden()
        self.k_deep = self._knopf("DEEPCW", _t("Ein zweiter Decoder liest mit: DeepCW, ein trainiertes neuronales Netz. Je "
                                               "nach Signal gilt der bessere – bei schwachen und schwankenden Signalen "
                                               "meist DeepCW. Aus: nur der eigene Decoder."),
                                  lambda _an: self._regler_geaendert("deep"), schalter=True)
        self.k_deep.setVisible(self.deep_da)
        self.k_folge = self._knopf(_t("FOLGE"), _t("Für Schwund: Der Text wird als wahrscheinlichste Folge aus Punkten, Strichen und "
                                                  "Pausen gelesen statt an einer Schwelle. Ein Punkt, der im Schwund fast "
                                                  "untergeht, kippt dann nicht das ganze Zeichen. Der Text kommt rund 1,5 "
                                                  "Sekunden später."), lambda _an: self._regler_geaendert("folge"), schalter=True)
        self.k_berichtigen = self._knopf(_t("BERICHTIGEN"), _t("Im Klartext ein einzelnes verlesenes Wort durch das ersetzen, "
                                                               "das daneben mehrmals sauber kam (CQ CQ CQ, ein Rufzeichen "
                                                               "zweimal)."), self._schalter_geaendert, schalter=True)
        self.k_berichtigen.setChecked(bool(m.get("CwBerichtigen", True)))
        self.k_mitschnitt = self._knopf(_t("MITSCHNITT"), _t("Die letzten %d Sekunden Ton als WAV-Datei sichern.") % MITSCHNITT_S,
                                        self._mitschnitt)
        for k in (self.k_auto, self.k_deep, self.k_folge, self.k_berichtigen, self.k_mitschnitt):
            r.addWidget(k, 1)
        dv.addLayout(r)
        r = QHBoxLayout()
        r.setSpacing(6)
        self.k_lock = Kachel("LOCK", _t("Hat der Decoder eine Station gefasst? Mit DeepCW steht darunter, welcher Decoder "
                                        "gerade gilt.") if self.deep_da else _t("Hat der Decoder eine Station gefasst?"))
        self.k_pitch = Kachel("PITCH", _t("Tonhöhe der Station. Klick: das Funkgerät so nachziehen, dass die Station genau auf "
                                          "dem CW-Ton liegt – dann sendest du genau auf ihrer Frequenz."), klickbar=True)
        self.k_afc = Kachel("AFC", _t("Der Decoder folgt der Tonhöhe der Station (±150 Hz). Klick: ein oder aus."), klickbar=True)
        self.k_pitch.geklickt.connect(self._abstimmen)
        self.k_afc.geklickt.connect(lambda: self.w.freiAfc.setChecked(not self.w.freiAfc.isChecked()))
        for k in (self.k_lock, self.k_pitch, self.k_afc):
            r.addWidget(k, 1)
        dv.addLayout(r)
        dv.addStretch(1)
        rs.addWidget(dk, 1)
        mitte.addLayout(rs, 2)
        haupt.addLayout(mitte, 1)

        # ----- unten: Betriebsarten – alle Knöpfe des Hauptfensters, in einer Zeile oder (schmales Fenster) in zweien
        r = QHBoxLayout()
        r.setSpacing(4)
        r.addWidget(self._titel(_t("BETRIEBSART")))
        self.modiGitter = QGridLayout()
        self.modiGitter.setSpacing(4)
        self.k_modi = {}
        for mode, name in list(self.w.MODUS_KNOPF.items()) + ([] if "CW" in self.w.MODUS_KNOPF else [("CW", "")]):
            alt = getattr(self.w, name, None) if name else None
            if name and alt is None:
                continue
            kn = self._knopf(alt.text() if alt is not None else "CW",
                             (_t("Zur Betriebsart %s wechseln.") % mode) if mode != "CW" else _t("CW ist gewählt."),
                             lambda _=False, mo=mode: self.w.modus_setzen(mo), name="cwModus")
            kn.setProperty("an", mode == "CW")
            self.k_modi[mode] = kn
        self._modi_zeilen = 0
        r.addLayout(self.modiGitter, 1)
        haupt.addLayout(r)
        self._modi_ordnen()

    MODUS_PLATZ = 58                    # so viele Bildpunkte braucht ein Betriebsarten-Knopf in der Zeile

    def _modi_ordnen(self):
        """Die Betriebsarten in eine Zeile, wenn die Breite reicht – sonst in zwei."""
        n = len(self.k_modi)
        zeilen = 1 if self.width() >= n * self.MODUS_PLATZ + 110 else 2
        if zeilen == self._modi_zeilen:
            return
        self._modi_zeilen = zeilen
        je = (n + zeilen - 1) // zeilen
        for kn in self.k_modi.values():
            self.modiGitter.removeWidget(kn)
        for i, kn in enumerate(self.k_modi.values()):
            self.modiGitter.addWidget(kn, i // je, i % je)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._modi_ordnen()

    # ------------------------------------------------------------------ Aussehen
    def stil(self):
        dunkel = bool(self.w.E.m.get("Dunkel", False))
        if dunkel:
            karte, rand, schrift, matt, feld, blau, blau_hg = "#1b2430", "#3b4a5a", "#e6edf3", "#9fb0c2", "#111923", "#6cb0ff", "#1f3a5f"
        else:
            karte, rand, schrift, matt, feld, blau, blau_hg = "#ffffff", "#c9d3df", "#14202e", "#4a5a6c", "#fbfcfd", "#1d5fd0", "#e3edff"
        self.rx.dunkel = dunkel
        self.setStyleSheet("""
#cwKarte, #cwKachel {background: %(karte)s; border: 1px solid %(rand)s; border-radius: 8px;}
#cwFlaeche QLabel {color: %(schrift)s; background: transparent; border: none;}
#cwTitel, #cwKachelTitel {color: %(matt)s; font-size: 11px; font-weight: bold;}
#cwKachelWert {font-size: 18px; font-weight: bold;}
#cwKachelUnter, #cwStand {color: %(matt)s; font-size: 11px;}
#cwStation {font-size: 20px; font-weight: bold;}
#cwReglerWert {color: %(blau)s; font-weight: bold;}
#cwVorschau {border: 1px dashed %(rand)s; border-radius: 5px; padding: 5px 7px; color: %(matt)s;}
#cwText, #cwGesendet {background: %(feld)s; color: %(schrift)s; border: 1px solid %(rand)s; border-radius: 6px; font-size: 14px;}
#cwGesendet {color: %(rot)s;}
#cwEingabe {min-height: 30px; font-size: 14px; border: 1px solid %(rand)s; border-radius: 5px; padding: 0 6px;
            background: %(feld)s; color: %(schrift)s;}
#cwFeldEingabe {min-height: 24px; border: 1px solid %(rand)s; border-radius: 5px; padding: 0 5px; background: %(feld)s;
                color: %(schrift)s;}
#cwKnopf, #cwTaste, #cwKlein, #cwModus {background: %(karte)s; color: %(schrift)s; border: 1px solid %(rand)s;
            border-radius: 5px; padding: 4px 8px; font-weight: bold;}
#cwKlein {padding: 2px 8px; font-size: 11px;}
#cwTaste {padding: 4px 2px;}
#cwModus {padding: 3px 2px; font-weight: normal;}
#cwModus[an="true"] {background: #00ff00; color: #000000; font-weight: bold;}
#cwKnopf:checked {background: %(blau_hg)s; border: 1px solid %(blau)s;}
#cwKnopf:hover, #cwTaste:hover, #cwKlein:hover, #cwModus:hover {border: 1px solid %(blau)s;}
#cwFeld {background: %(karte)s; color: %(schrift)s; border: 2px solid %(schrift)s; border-radius: 5px; padding: 5px 10px;
         font-weight: bold; font-size: 14px;}
#cwFeld[an="true"] {border: 2px solid #1f8f4a; color: %(gruen)s;}
#cwSenden {background: %(blau)s; color: #ffffff; border: 1px solid %(blau)s; border-radius: 5px; padding: 5px 14px; font-weight: bold;}
#cwStop {background: %(stop_hg)s; color: %(stop)s; border: 1px solid %(stop_rand)s; border-radius: 5px; padding: 5px 14px;
         font-weight: bold;}
""" % {"karte": karte, "rand": rand, "schrift": schrift, "matt": matt, "feld": feld, "blau": blau, "blau_hg": blau_hg,
       "rot": "#fca5a5" if dunkel else "#9b1c1c", "gruen": "#4ade80" if dunkel else "#14683a",
       "stop_hg": "#4a1f1f" if dunkel else "#fde8e8", "stop": "#fca5a5" if dunkel else "#9b1c1c",
       "stop_rand": "#8a3a3a" if dunkel else "#e08a8a"})
        f = self.w.decodedTextBrowser.font()
        groesse = dxm_cw_einst.lesen(self.w.E.m)["schrift"]
        for t in (self.rx, self.tx):
            t.setFont(f)
            # die Schriftgröße aus den Einstellungen (Reiter „CW“) geht über die Vorgabe der Oberfläche
            t.setStyleSheet("font-size: %dpt;" % groesse if groesse else "")

    # ------------------------------------------------------------------ Kommen und Gehen
    def betreten(self):
        """CW ist gewählt: Frequenzanzeige holen, unteren Block wegräumen, Funkgerät auf CW."""
        if self.aktiv:
            return
        self.aktiv = True
        w = self.w
        self._dial = None
        lp = w.lower_panel_widget
        self._versteckt = [k for k in lp.findChildren(QWidget, options=Qt.FindDirectChildrenOnly)
                           if not self._bleibt(k) and not k.isHidden()]
        for k in self._versteckt:
            k.hide()
        gl = next((g for g in w.findChildren(QGridLayout) if g.indexOf(w.labDialFreq) >= 0), None)
        if gl is not None:
            self._freq_platz = (gl,) + tuple(gl.getItemPosition(gl.indexOf(w.labDialFreq)))
            gl.removeWidget(w.labDialFreq)
            self.freqPlatz.addWidget(w.labDialFreq)
            w.labDialFreq.show()
        self.stil()
        self._funk_waehlen(bool(w.E.m.get("CwFunk", True)), beim_betreten=True)
        self._regler_zeigen()
        if not self.deep_da and not CwFlaeche.deep_gemeldet:
            CwFlaeche.deep_gemeldet = True              # einmal je Programmlauf sagen, warum der Schalter DEEPCW fehlt
            w.status(_t("DeepCW (der zweite CW-Decoder) ist nicht eingerichtet: %s") % _t(self.deep_fehlt), 15000)
        self._tasten_zeigen()
        self._vorschau()
        self.anzeigen()
        w.smeter_zeigen()
        self.eingabe.setFocus()

    def verlassen(self):
        if not self.aktiv:
            return
        self.aktiv = False
        w = self.w
        self.nachziehen.abbrechen()
        if self._freq_platz:
            gl, r, c, rs, cs = self._freq_platz
            self.freqPlatz.removeWidget(w.labDialFreq)
            gl.addWidget(w.labDialFreq, r, c, rs, cs)
            self._freq_platz = None
        for k in self._versteckt:
            k.show()
        self._versteckt = []
        if self.funk_wunsch:
            self.funk_wunsch = False
            w.cat.cw_betrieb(False)
        dxm_frequenzen.CW_ZUSATZ = 0
        self.funk["an"] = False
        w.smeter_zeigen()

    @staticmethod
    def _bleibt(k):
        """Bandknöpfe und die Knopfzeile darunter bleiben im CW-Betrieb stehen."""
        n = k.objectName()
        return bool(re.fullmatch(r"pb\d+G?", n)) or n in (
            "cbBypass", "logQSOButton", "stopButton", "monitorButton", "EraseButton", "ClrAvgButton", "sbEchoAvg",
            "DecodeButton", "autoButton", "stopTxButton", "tuneButton", "cbMenus", "sbNB", "echoButton")

    # ------------------------------------------------------------------ Funkgerät: CW oder Ton über USB
    def funk_an(self):
        """Wird über die Tastung des Funkgeräts gegeben (das Funkgerät steht auf CW)?"""
        return bool(self.aktiv and self.funk_wunsch)

    def _funk_moeglich(self):
        """Leer, wenn das Funkgerät CW tasten kann – sonst der Grund."""
        import dxm_cat
        c = self.w.cat
        if not c.aktiv():
            return _t("kein Funkgerät eingestellt (Einstellungen → Funkgerät)")
        if (c.c.get("Rig") or "") == dxm_cat.HRD:
            return _t("über Ham Radio Deluxe lässt sich CW nicht tasten")
        return ""

    def _funk_waehlen(self, an, beim_betreten=False):
        w = self.w
        grund = self._funk_moeglich() if an else ""
        if an and grund:
            an = False
            if not beim_betreten:
                w.status(_t("CW über das Funkgerät geht nicht: %s.") % grund, 12000)
        war = self.funk_wunsch
        self.funk_wunsch = an
        dxm_frequenzen.CW_ZUSATZ = dxm_cw.MITTE if an else 0
        if not beim_betreten:
            if an != war and w.dial:
                w.setze_dial(w.dial + (dxm_cw.MITTE if an else -dxm_cw.MITTE))     # die Station bleibt, wo sie ist
            w.E.m["CwFunk"] = bool(an)
            w.E.speichern()
        if an:
            m = w.E.m
            w.cat.cw_betrieb(True, int(m.get("CwFilter", 1) or 1), m.get("CwBk", "semi"), self.tempo(), m.get("CwVorher"))
            w.RxFreqSpinBox.setValue(int(self.funk.get("pitch") or m.get("CwPitch") or dxm_cw.PITCH_VORGABE))
        else:
            if war:
                w.cat.cw_betrieb(False)
            self.funk["an"] = False
            w.RxFreqSpinBox.setValue(dxm_cw.MITTE)
        try:
            w._bandliste_fuellen()
        except Exception:
            pass
        self._funk_zeigen()

    def _art_umschalten(self):
        if self.w.sender.laeuft():
            self.w.status(_t("Erst die Aussendung beenden."), 5000)
            return
        self._funk_waehlen(not self.funk_wunsch)

    def _funk_stand(self, d):
        """Meldung der Funkgeräte-Steuerung: steht das Funkgerät auf CW, mit welchem Filter, welchem CW-Ton …"""
        w = self.w
        self.funk.update(d)
        if not self.aktiv:
            return
        if d.get("vorher"):
            w.E.m["CwVorher"] = list(d["vorher"])
        if self.funk_wunsch and d.get("grund"):
            # das Funkgerät nimmt CW nicht an: weiter wie bisher mit dem Ton über die Soundkarte
            self.funk_wunsch = False
            dxm_frequenzen.CW_ZUSATZ = 0
            w.cat.cw_betrieb(False)
            if w.dial:
                w.setze_dial(w.dial - dxm_cw.MITTE)
            w.RxFreqSpinBox.setValue(dxm_cw.MITTE)
            w.status(_t("CW über das Funkgerät geht nicht: %s. Gegeben wird als Ton über die Soundkarte.") % d["grund"], 20000)
            try:
                w._bandliste_fuellen()
            except Exception:
                pass
        elif self.funk_wunsch and d.get("an"):
            if d.get("pitch"):
                w.E.m["CwPitch"] = int(d["pitch"])
                if w.RxFreqSpinBox.value() != int(d["pitch"]):
                    w.RxFreqSpinBox.setValue(int(d["pitch"]))
        self._funk_zeigen()

    def _funk_zeigen(self):
        an = self.funk_an()
        self.k_art.setText("CW" if an else "USB")
        self.k_art.setProperty("an", an)
        self.k_art.setToolTip(_t("CW: das Funkgerät steht auf CW, der Keyer im Funkgerät gibt den Text.\n"
                                 "USB: das Funkgerät bleibt in USB, gegeben wird als Ton über die Soundkarte.\nKlick: umschalten."))
        fil = int(self.funk.get("fil") or 0)
        self.k_fil.setText("FIL%d" % fil if an and fil else "FIL")
        self.k_fil.setEnabled(an)
        breite = self.funk.get("breite") or 0
        self.k_fil.setToolTip((_t("Filter des Funkgeräts in CW. Klick: FIL1 → FIL2 → FIL3.") +
                               ("\n" + _t("Jetzt %d Hz breit.") % breite if an and breite else ""))
                              if an else _t("Das Filter lässt sich hier wählen, wenn das Funkgerät auf CW steht."))
        for k in (self.k_art, self.k_fil):
            k.style().unpolish(k)
            k.style().polish(k)
        self.k_bk.setzen(BK_NAME.get(self.funk.get("bk"), "–") if an else "–", "" if an else _t("nur in CW"))
        self.k_keyer.setzen("%d WpM" % self.tempo(), _t("Funkgerät") if an else _t("Ton"))
        self.anzeigen()

    def _sende_fehler(self, text):
        """Kann das Funkgerät über die Steuerung kein CW geben, geht es ohne Umweg weiter mit dem Ton über USB."""
        if self.funk_an() and "kein CW geben" in (text or ""):
            self._funk_waehlen(False)
            self.w.status(_t("Dieses Funkgerät kann über die Steuerung kein CW geben – gegeben wird ab jetzt als Ton "
                             "über die Soundkarte (Feld „USB“)."), 20000)

    def _filter_weiter(self):
        if not self.funk_an():
            return
        n = int(self.funk.get("fil") or 0) % 3 + 1
        self.w.E.m["CwFilter"] = n
        self.w.E.speichern()
        self.w.cat.cw_filter(n)

    def _bk_weiter(self):
        if not self.funk_an():
            self.w.status(_t("BK-IN gibt es nur, wenn das Funkgerät auf CW steht (Feld links neben der Frequenz)."), 8000)
            return
        alt = self.funk.get("bk") if self.funk.get("bk") in BK_FOLGE else "semi"
        neu = BK_FOLGE[(BK_FOLGE.index(alt) + 1) % len(BK_FOLGE)]
        self.w.E.m["CwBk"] = neu
        self.w.E.speichern()
        self.w.cat.cw_breakin(neu)
        if neu == "aus":
            self.w.status(_t("BK-IN aus: das Funkgerät gibt den Text nur als Mithörton, es sendet nicht."), 10000)

    def tempo(self):
        return dxm_cw.tempo(self.w.spielart("CW"))

    def _tempo_waehlen(self):
        menue = QMenu(self)
        jetzt = self.w.spielart("CW")
        for art in dxm_cw.ARTEN:
            a = menue.addAction(art)
            a.setCheckable(True)
            a.setChecked(art == jetzt)
        a = menue.exec_(self.k_keyer.mapToGlobal(self.k_keyer.rect().bottomLeft()))
        if a is None or a.text() == jetzt:
            return
        self.w.E.m["CwTempo"] = a.text()
        self.w.E.speichern()
        self.w._frei_einst()
        if self.funk_an():
            self.w.cat.cw_tempo(self.tempo())
        self._funk_zeigen()

    def _messwerte(self, d):
        if not self.aktiv or not d.get("tx"):
            return
        try:
            v = float(d.get("swr"))
        except (TypeError, ValueError):
            return
        if 1.0 <= v < 100:
            self._swr = v

    # ------------------------------------------------------------------ Decoder
    def regler(self):
        m = self.w.E.m.get("CwRegler")
        aus = dict(REGLER)
        if isinstance(m, dict):
            for k in ("empf", "breite", "glatt"):
                try:
                    aus[k] = max(0, min(len(self.regler_teile[k][2]) - 1, int(m.get(k, aus[k]))))
                except (TypeError, ValueError):
                    pass
            aus["auto"] = bool(m.get("auto", True))
            aus["deep"] = bool(m.get("deep", True))
            aus["folge"] = bool(m.get("folge", False))
        aus["deep"] = aus["deep"] and self.deep_da
        # aus dem Reiter „CW“ der Einstellungen: welcher Decoder bei DEEPCW gilt, Tempo-Bereich, festes Tempo, unsichere Zeichen
        e = dxm_cw_einst.lesen(self.w.E.m)
        aus["nur_deep"] = e["decoder"] == "deepcw"
        aus["wpm"] = (e["wpm_von"], e["wpm_bis"])
        aus["streng"], aus["unsicher"] = e["streng"], e["unsicher"]
        return aus

    def einstellungen_neu(self):
        """Nach „OK“ in den Einstellungen: Schalter, Schrift und Decoder neu stellen."""
        self._regler_zeigen()
        self.stil()
        self.w._frei_einst()

    def _regler_zeigen(self):
        r = self.regler()
        self._laedt = True
        try:
            for k, (s, lab, namen) in self.regler_teile.items():
                s.setValue(r[k])
                lab.setText(_t(namen[r[k]]))
            self.k_auto.setChecked(r["auto"])
            self.k_deep.setChecked(r["deep"])
            self.k_folge.setChecked(r["folge"])
        finally:
            self._laedt = False

    def _regler_geaendert(self, _name):
        if self._laedt:
            return
        r = {k: s.value() for k, (s, _lab, _n) in self.regler_teile.items()}
        r["auto"] = self.k_auto.isChecked()
        r["folge"] = self.k_folge.isChecked()
        alt = self.w.E.m.get("CwRegler")
        # ohne DeepCW bleibt die gespeicherte Wahl stehen (der Schalter ist dann nicht zu sehen)
        r["deep"] = self.k_deep.isChecked() if self.deep_da else bool(alt.get("deep", True) if isinstance(alt, dict) else True)
        for k, (s, lab, namen) in self.regler_teile.items():
            lab.setText(_t(namen[s.value()]))
        self.w.E.m["CwRegler"] = r
        self.w.E.speichern()
        self.w._frei_einst()

    def _schalter_geaendert(self, *_):
        if self._laedt:
            return
        m = self.w.E.m
        m["CwUebersetzen"], m["CwKlartextCw"] = self.k_uebersetzen.isChecked(), self.k_klartext.isChecked()
        m["CwBerichtigen"] = self.k_berichtigen.isChecked()
        self.w.E.speichern()
        self._klar = {}
        self._klar_gezeigt = None
        self._klartext_zeigen()
        self._vorschau()

    def _mitschnitt(self):
        ordner = os.path.join(dxm_ordner.daten_ordner(), "CW-Mitschnitte")
        name = "CW_%s_%s.wav" % (time.strftime("%Y%m%d_%H%M%S", time.gmtime(dxm_zeit.jetzt())),
                                 ("%.3f" % (self.w.dial / 1e6)).replace(".", "_") if self.w.dial else "0")
        self.w.frei.cw_befehl("mitschnitt", os.path.join(ordner, name))

    def _abstimmen(self):
        """Kachel PITCH: das Funkgerät auf die gefasste Station nachziehen."""
        w, cw = self.w, getattr(self.w.frei, "cw", {}) or {}
        ton = cw.get("pitch")
        if cw.get("lock") not in ("lock", "schwach") or not ton:
            w.status(_t("Keine Station gefasst – nichts zum Nachziehen."), 6000)
            return
        if not self.funk_an():
            w.RxFreqSpinBox.setValue(int(round(ton)))       # Ton über USB: die Rx-Frequenz wandert auf die Station
            w.status(_t("Rx-Frequenz auf %d Hz gestellt.") % round(ton), 6000)
            return
        if not w.dial or w.sender.laeuft():
            return
        dxm_cw_seite.setzen(w.E.m.get("CwSeite") or "lsb")
        self.nachziehen.start(int(w.dial), time.time())
        w.status(_t("Ziehe das Funkgerät auf die Station nach …"), 6000)

    def _nachziehen_takt(self):
        w, cw = self.w, getattr(self.w.frei, "cw", {}) or {}
        soll = int(self.funk.get("pitch") or dxm_cw.PITCH_VORGABE)
        for was, wert in self.nachziehen.schritt(time.time(), int(w.dial or 0), "CW", cw.get("lock"), cw.get("pitch"),
                                                 soll, w.sender.laeuft()):
            if was == "abstimmen":
                self._dial = int(wert)                          # eigenes Drehen: kein „Unterbrechung“ nötig
                w.setze_dial(int(wert))
                w.frei.cw_befehl("bruch")
            elif was == "seite":
                w.E.m["CwSeite"] = wert
                w.E.speichern()
            elif was == "fertig":
                w.status(_t("Nachziehen: %s") % _t(wert), 8000)

    # ------------------------------------------------------------------ Empfang
    def empfangen(self, text):
        """Neu gelesener Text vom Decoder („\\b“ nimmt das letzte Zeichen zurück, „\\n“ beginnt eine neue Zeile)."""
        self.rx.dazu(text)
        for z in text:
            if z == "\b":
                self.zeilen[-1] = self.zeilen[-1][:-1]
            elif z == "\n":
                if self.zeilen[-1].strip():
                    self.zeilen.append("")
            else:
                self.zeilen[-1] += z
        if len(self.zeilen) > 200:
            self.zeilen = self.zeilen[-150:]

    def gehoert(self, zeichen=600):
        """Die zuletzt gehörten Zeichen als eine Zeile."""
        return " ".join(" ".join(self.zeilen[-6:]).split())[-zeichen:]

    def _uebersetzung(self, zeile):
        woerter = zeile.split()
        if not woerter:
            return ""
        if self.k_berichtigen.isChecked():
            woerter = dxm_cw_text.berichtigen(woerter, ())
        de = dxm_cw_deutsch.klartext([x.upper() for x in woerter], locker=self._deutsch)
        if de:
            self._deutsch = True
            return de
        if len(woerter) >= 8:
            self._deutsch = False
        return dxm_cw_englisch.durchgang(woerter)

    def _klartext_zeigen(self):
        if not self.k_uebersetzen.isChecked():
            text = _t("(ÜBERSETZEN ist aus)")
        else:
            teile = []
            for z in self.zeilen[-40:]:
                z = " ".join(z.split())
                if not z:
                    continue
                if z not in self._klar:
                    try:
                        self._klar[z] = self._uebersetzung(z)
                    except Exception:
                        self._klar[z] = ""
                if self._klar[z]:
                    teile.append(self._klar[z])
            if len(self._klar) > 400:
                self._klar = {}
            text = "\n\n".join(teile)
        if text != self._klar_gezeigt:
            self._klar_gezeigt = text
            leiste = self.klar.verticalScrollBar()
            unten = leiste.value() >= leiste.maximum() - 4
            self.klar.setPlainText(text)
            if unten:
                leiste.setValue(leiste.maximum())

    def leeren(self):
        self.rx.clear()
        self.zeilen = [""]
        self._klar = {}
        self._klartext_zeigen()
        self._station = ""
        self.station.setText("–")

    def _kopieren(self):
        QApplication.clipboard().setText(self.rx.toPlainText())
        self.w.status(_t("Der gehörte Text liegt in der Zwischenablage."), 5000)

    def _google(self):
        adresse = google_adresse(self.rx.toPlainText(), "en" if dxm_cw_text.englisch() else "de")
        if not adresse:
            self.w.status(_t("Noch nichts gehört."), 5000)
            return
        QDesktopServices.openUrl(QUrl(adresse))

    # ------------------------------------------------------------------ Gegenstation und QSO-Felder
    def _ruf_gewaehlt(self, ruf):
        self.felder["call"].setText(ruf)
        self.w.status(_t("%s übernommen.") % ruf, 5000)

    def uebernehmen(self):
        ruf = self._station or gegenstation(self.gehoert(), self.w.my_call)
        if not ruf:
            self.w.status(_t("Noch kein Rufzeichen gehört."), 6000)
            return
        self.felder["call"].setText(ruf)
        a = angaben(self.gehoert(1200), self.w.my_call)
        for k, feld in (("rst", "rst_empf"), ("name", "name"), ("qth", "qth")):
            if a.get(k) and not self.felder[feld].text().strip():
                self.felder[feld].setText(a[k])
        self.w.status(_t("%s übernommen.") % ruf, 5000)

    def _qrz(self):
        ruf = self.felder["call"].text().strip().upper() or self._station
        if not ruf:
            self.w.status(_t("Noch kein Rufzeichen gehört."), 6000)
            return
        QDesktopServices.openUrl(QUrl("https://www.qrz.com/db/" + ruf))

    def neues_qso(self):
        for k, e in self.felder.items():
            e.setText("599" if k == "rst_ges" else "")
        self.w.qso = None
        self.eingabe.setFocus()

    def loggen(self):
        w = self.w
        ruf = self.felder["call"].text().strip().upper()
        if not ruf:
            w.status(_t("Kein Rufzeichen zum Loggen (Feld CALL)."), 8000)
            return
        w.dxCallEntry.setText(ruf)
        w.dxGridEntry.setText("")
        w.qso = None
        w._qso_beginnen()
        if not w.qso:
            return
        w.qso["rst_sent"] = self.felder["rst_ges"].text().strip().upper() or "599"
        w.qso["rst_rcvd"] = self.felder["rst_empf"].text().strip().upper()
        w.qso["name"] = self.felder["name"].text().strip()
        qth = self.felder["qth"].text().strip()
        w.qso["comment"] = ("QTH " + qth) if qth else ""
        w.qso["cw_funk"] = self.funk_an()                   # Funkgerät in CW: die Anzeige ist die Sendefrequenz
        if not self.funk_an():
            w.qso["tx"] = int(w.RxFreqSpinBox.value())
        w.qso_loggen(frage=True)

    def _meine_angaben(self):
        m = self.w.E.m
        d = QDialog(self)
        d.setWindowTitle(_t("Meine Angaben"))
        f = QFormLayout(d)
        name, qth = QLineEdit(m.get("CwMeinName", "")), QLineEdit(m.get("CwMeinQth", ""))
        name.setMinimumWidth(260)
        f.addRow(_t("Name ({MYNAME})"), name)
        f.addRow(_t("Standort ({MYQTH})"), qth)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(d.accept)
        bb.rejected.connect(d.reject)
        f.addRow(bb)
        if d.exec_() == QDialog.Accepted:
            m["CwMeinName"], m["CwMeinQth"] = name.text().strip()[:20], qth.text().strip()[:30]
            self.w.E.speichern()
            self._tasten_zeigen()
            self._vorschau()

    # ------------------------------------------------------------------ Senden
    def werte(self):
        w, m = self.w, self.w.E.m
        return {"MYCALL": w.my_call or "", "MYNAME": m.get("CwMeinName", ""), "MYQTH": m.get("CwMeinQth", ""),
                "MYLOC": (w.my_grid or "")[:6], "CALL": self.felder["call"].text(),
                "RST": self.felder["rst_ges"].text() or "599", "NAME": self.felder["name"].text(),
                "QTH": self.felder["qth"].text(), "GM": gruss()}

    def tasten(self):
        g = self.w.E.m.get("CwTasten")
        if isinstance(g, list) and len(g) == len(TASTEN) and all(isinstance(x, list) and len(x) == 2 for x in g):
            return [(str(a), str(b)) for a, b in g]
        return list(TASTEN)

    def _tasten_zeigen(self):
        for i, (kn, (name, text)) in enumerate(zip(self.k_tasten, self.tasten())):
            kn.setText("F%d %s" % (i + 1, name.replace("&", "&&")))
            kn.setToolTip("%s\n\n%s" % (einsetzen(text, self.werte()),
                                        _t("Klick oder F-Taste: der Text geht sofort hinaus. Rechte Maustaste: Knopf ändern.")))

    def _taste_aendern(self, i):
        alle = self.tasten()
        d = QDialog(self)
        d.setWindowTitle(_t("Knopf ändern"))
        f = QFormLayout(d)
        n, t = QLineEdit(alle[i][0]), QLineEdit(alle[i][1])
        t.setMinimumWidth(460)
        f.addRow(_t("Aufschrift"), n)
        f.addRow(_t("Text"), t)
        f.addRow(QLabel(_t("Platzhalter: %s") % PLATZHALTER))
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel | QDialogButtonBox.RestoreDefaults)
        bb.accepted.connect(d.accept)
        bb.rejected.connect(d.reject)
        bb.button(QDialogButtonBox.RestoreDefaults).clicked.connect(lambda: (n.setText(TASTEN[i][0]), t.setText(TASTEN[i][1])))
        f.addRow(bb)
        if d.exec_() == QDialog.Accepted and n.text().strip():
            alle[i] = (n.text().strip()[:12], t.text()[:200])
            self.w.E.m["CwTasten"] = [list(x) for x in alle]
            self.w.E.speichern()
            self._tasten_zeigen()

    def _taste(self, n):
        if n == 0:
            self.w.tx_anhalten()
        elif n <= len(self.k_tasten):
            self.taste(n - 1)

    def taste(self, i):
        self.senden(self.tasten()[i][1], klartext=False)

    def umgesetzt(self, roh, klartext=None):
        """Eingabe → Text, wie er gegeben wird (Platzhalter eingesetzt, auf Wunsch Klartext in Abkürzungen)."""
        text = einsetzen(" ".join((roh or "").split()), self.werte())
        if self.k_klartext.isChecked() if klartext is None else klartext:
            w = self.werte()
            bekannt = [w.get(k, "") for k in ("MYNAME", "MYQTH", "NAME", "QTH", "CALL", "MYCALL")]
            for x in list(bekannt):
                bekannt.extend(x.split())
            try:
                text = dxm_cw_klartext.umsetzen(text, True, bekannt)[0]
            except Exception:
                pass
        return dxm_cw_klartext.gross(text)

    def _vorschau(self):
        roh = self.eingabe.text()
        if not roh.strip():
            self.vorschau.setText(_t("Vorschau: so geht der Text hinaus."))
            return
        text = self.umgesetzt(roh)
        self.vorschau.setText(text.replace("<", "&lt;") if text else "–")

    def senden_eingabe(self):
        if self.senden(self.eingabe.text()):
            self.eingabe.clear()

    def senden(self, roh, klartext=None):
        """Text geben. Rückgabe: ob er angenommen ist (gesendet wird oder wartet)."""
        w = self.w
        if w.mode != "CW":
            return False
        text = self.umgesetzt(roh, klartext)
        if not text:
            return False
        offen = fehlende(text)
        if offen:
            wo = {"{CALL}": _t("Feld CALL"), "{NAME}": _t("Feld NAME"), "{QTH}": _t("Feld QTH"),
                  "{MYNAME}": _t("„Meine Angaben“"), "{MYQTH}": _t("„Meine Angaben“"),
                  "{MYCALL}": _t("Einstellungen → Allgemein"), "{MYLOC}": _t("Einstellungen → Allgemein")}
            w.status(_t("Nicht gesendet – es fehlt: %s.") % ", ".join("%s (%s)" % (p, wo.get(p, "?")) for p in offen), 12000)
            return False
        if not w._frei_darf(text):
            return False
        if self.funk_an():
            tast, fehlt = dxm_cw.civ_text(text)
            if not tast:
                w.status(_t("CW: In diesem Text ist kein Zeichen, das sich geben lässt."), 8000)
                return False
            if fehlt:
                w.status(_t("Nicht sendbar und weggelassen: %s") % " ".join(sorted(set(fehlt))), 8000)
        elif not dxm_cw.sendetext(text):
            w.status(_t("CW: In diesem Text ist kein Zeichen, das sich geben lässt."), 8000)
            return False
        w._benutzer()
        if w._frei_sendet or w.sender.laeuft():
            w._frei_offen.append(text)
            w.status(_t("Wird im Anschluss gesendet (%d Texte warten).") % len(w._frei_offen), 5000)
            return True
        w._frei_text_raus(text)
        return True

    def gesendet(self, text):
        """Eine Aussendung hat begonnen."""
        self.tx.appendPlainText("%s  %s" % (time.strftime("%H:%M", time.gmtime(dxm_zeit.jetzt())), text.strip()))
        self.tx.verticalScrollBar().setValue(self.tx.verticalScrollBar().maximum())
        if self.zeilen[-1].strip():
            self.zeilen.append("")                       # danach beginnt die Gegenstation eine neue Zeile
            self.rx.neue_zeile()

    # ------------------------------------------------------------------ Anzeige im Takt
    def anzeigen(self):
        """Viermal je Sekunde: Kacheln, Filterbild, Klartext, Gegenstation."""
        if not self.aktiv:
            return
        w = self.w
        fr = w.frei
        cw = getattr(fr, "cw", {}) or {}
        lock, snr, wpm = cw.get("lock", "suche"), cw.get("snr"), fr.wpm
        gefasst = lock in ("lock", "schwach")
        self.k_wpm.setzen("%d" % round(wpm) if wpm and gefasst else "–",
                          _t("automatisch") if self.k_auto.isChecked() else _t("fest"))
        self.k_snr.setzen("%+d dB" % round(snr) if snr is not None and gefasst else "–", LOCK_NAME.get(lock, ""))
        t = cw.get("tastung")
        u = t.urteil() if t is not None else None
        vor = t.vorlaeufig() if t is not None and u is None else None
        dunkel = bool(w.E.m.get("Dunkel", False))
        farben = dxm_cw_tastung.FARBE_HELL if dunkel else dxm_cw_tastung.FARBE
        if u:
            self.k_tastung.setzen(_t(dxm_cw_tastung.KURZ[u[0]]), "", farben[u[0]])
            self.k_tastung.setToolTip("%s\n%s" % (_t(u[1]), u[2]))
        elif vor:
            self.k_tastung.setzen(_t(dxm_cw_tastung.KURZ[vor[0]]) + "?", _t("erster Eindruck"), farben[vor[0]])
        else:
            n = t.woerter if t is not None else 0
            self.k_tastung.setzen(_t("misst …") if gefasst and n else "–",
                                  (_t("%d von %d Wörtern") % (min(n, dxm_cw_tastung.MIN_WOERTER), dxm_cw_tastung.MIN_WOERTER))
                                  if gefasst and n else "")
        # Gegenstation und „QSO?“
        gehoert = self.gehoert()
        ruf = gegenstation(gehoert, w.my_call)
        if ruf != self._station:
            self._station = ruf
            self.station.setText(ruf or "–")
        try:
            stufe, wort, kurz, gruende = dxm_cw_ampel.bewerten(self.zeilen[-1].split() or gehoert.split()[-30:], snr,
                                                               u[0] if u else None, wpm or None, ruf)
        except Exception:
            stufe, wort, kurz, gruende = "warten", "–", "", []
        ampel = {"gut": "#4ade80" if dunkel else "#14683a", "mittel": "#facc15" if dunkel else "#9a6700",
                 "schlecht": "#fca5a5" if dunkel else "#9b1c1c"}
        self.k_qso.setzen(_t(wort) if gefasst or stufe != "warten" else "–", _t(kurz) if gefasst else "", ampel.get(stufe))
        self.k_qso.setToolTip("\n".join(gruende) or _t("Klappt ein QSO mit der Station, die gerade zu hören ist?"))
        # Decoder
        ton = cw.get("pitch")
        quelle = cw.get("quelle") if gefasst else ""
        self.k_lock.setzen(LOCK_NAME.get(lock, "SUCHE"), {"DeepCW": "DeepCW", "eigener": _t("eigener")}.get(quelle, ""),
                           {"lock": ampel["gut"], "schwach": ampel["mittel"]}.get(lock))
        self.k_pitch.setzen("%d Hz" % round(ton) if ton else "–", _t("Soll %d Hz") % w.RxFreqSpinBox.value())
        afc = w.freiAfc.isChecked()
        self.k_afc.setzen(_t("EIN") if afc else _t("AUS"))
        self.bild.zeigen(getattr(fr, "cw_spek", None), ton or w.RxFreqSpinBox.value(), cw.get("filter_hz"), lock, afc)
        # Sender
        s = w._frei_sendet
        if s and s[2]:
            rest = max(0, int(round(s[3] - (time.time() - s[2]))))
            self.k_zustand.setzen(_t("SENDEN"), _t("noch %d s") % rest, ampel["schlecht"])
        else:
            self.k_zustand.setzen(_t("EMPFANG"), (_t("%d warten") % len(w._frei_offen)) if w._frei_offen else "", ampel["gut"])
        self.k_swr.setzen(("%.1f" % self._swr).replace(".", ",") if self._swr else "–")
        # Zeile unter der Frequenz
        verbunden = bool(getattr(w.cat, "verbunden", False))
        teile = []
        if w.dial:
            import dxmonitor
            f = int(w.dial)
            teile.append("%s · %d.%03d,%02d kHz" % (dxmonitor.band_of(f), f // 1000000, (f // 1000) % 1000, (f % 1000) // 10))
        if self.funk_an():
            if self.funk.get("an"):
                teile.append(_t("Funkgerät in CW"))
                if self.funk.get("breite"):
                    teile.append(_t("Filter %d Hz") % self.funk["breite"])
            else:
                teile.append(_t("Funkgerät wird auf CW gestellt …") if verbunden else _t("Funkgerät nicht verbunden"))
        else:
            teile.append(_t("Ton über USB (Funkgerät bleibt in USB)"))
        punkt = "#1f8f4a" if (self.funk.get("an") if self.funk_an() else verbunden) else "#d97706"
        self.stand.setText("<span style='color:%s'>●</span> %s" % (punkt, " · ".join(teile)))
        # am Funkgerät gedreht: was zur alten Frequenz gehört, verwirft der Decoder
        if self._dial is not None and w.dial != self._dial and not self.nachziehen.aktiv:
            fr.cw_befehl("bruch")
        self._dial = w.dial
        if self.nachziehen.aktiv:
            self._nachziehen_takt()
        self._klartext_zeigen()
