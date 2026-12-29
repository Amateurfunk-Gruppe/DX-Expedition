# -*- coding: utf-8 -*-
"""JS8 im Hauptfenster: Nachrichten zusammensetzen, Chat-Seite, Senden Rahmen für Rahmen.

Ein JS8-Signal trägt einen Rahmen mit rund zwölf Zeichen. Eine längere Nachricht geht in mehreren Rahmen hinaus, in
jeder Periode einer, alle auf derselben Frequenz. Der Zusammensetzer fügt die Rahmen einer Station wieder zur
Nachricht zusammen:
  * Rahmen gehören zusammen, wenn sie in derselben Geschwindigkeit kommen und höchstens 10 Hz auseinander liegen.
  * Fehlt dazwischen ein Rahmen (Schwund), steht an der Stelle „…“.
  * Der letzte Rahmen trägt ein Ende-Kennzeichen: Damit ist die Nachricht sofort abgeschlossen. Fehlt es, schließen
    zwei Perioden ohne Rahmen die Nachricht ab – ebenso eine neue Nachricht auf derselben Frequenz.
Js8Steuerung ist der JS8-Teil des Hauptfensters: die Seite „JS8“ neben den Tx-Feldern mit Verlauf, Eingabefeld und
den Knöpfen für die üblichen Meldungen, dazu das Senden der Rahmen im Takt der gewählten Geschwindigkeit. Gesendet
wird nur, was abgeschickt wurde – es gibt keine Bake und keine selbsttätigen Antworten.
"""
import html
import re
import time

from PyQt5.QtCore import Qt, QTimer, pyqtSignal
from PyQt5.QtWidgets import (QAbstractItemView, QHBoxLayout, QHeaderView, QLabel, QMenu, QPlainTextEdit, QPushButton, QTableWidget,
                             QTableWidgetItem, QTextBrowser, QVBoxLayout, QWidget)

import dxm_cty
import dxm_i18n
import dxm_js8
import dxm_modi
import dxm_zeit

FANG_HZ = 10            # so weit dürfen die Rahmen einer Nachricht in der Frequenz auseinander liegen
STILLE = 2              # so viele Perioden ohne Rahmen schließen eine Nachricht ab
LUECKE = "\u2026"       # „…“: hier fehlt ein Rahmen bzw. der Anfang
ABSENDER_RE = re.compile(r"^\s*([A-Z0-9/]{3,13}):(?:\s|$)")
FELD_RE = re.compile(r"\bGRID\s+([A-R]{2}[0-9]{2}(?:[A-X]{2})?)\b")
FELD4_RE = re.compile(r"^[A-R]{2}[0-9]{2}(?:[A-X]{2})?$")
NAMEN = {15.0: "Normal", 10.0: "Schnell", 6.0: "Turbo", 30.0: "Langsam"}


def grundruf(call):
    """DL1ABC/P → DL1ABC (zum Vergleichen)."""
    teile = [t for t in (call or "").upper().split("/") if t]
    return max(teile, key=len) if teile else ""


class Nachricht:
    """Eine JS8-Nachricht, wie sie Rahmen für Rahmen entsteht."""

    def __init__(self, nr, tempo, per, df, ts):
        self.nr = nr
        self.tempo = tempo              # Periodenlänge in Sekunden (15, 10, 6, 30)
        self.per = per                  # Periode des zuletzt gehörten Rahmens
        self.df = df                    # Frequenz des zuletzt gehörten Rahmens
        self.ts = ts                    # Beginn (ms)
        self.von = ""
        self.an = ""
        self.kommando = ""
        self.zahl = ""
        self.feld = ""
        self.text = ""
        self.snr = None
        self.rahmen = 0
        self.fertig = False             # abgeschlossen (Ende-Kennzeichen, Stille oder neue Nachricht)
        self.vollstaendig = True        # ohne Lücke und mit Ende-Kennzeichen
        self.kopflos = False            # der Anfang wurde nicht gehört

    def inhalt(self):
        """Der Text ohne Absender und Empfänger davor."""
        t = self.text
        if self.von and t.lstrip().startswith(self.von + ":"):
            t = t.lstrip()[len(self.von) + 1:]
        t = t.strip()
        if self.an and t.startswith(self.an):
            t = t[len(self.an):]
        return " ".join(t.split())


class Zusammensetzer:
    """Setzt die Rahmen je Frequenz und Geschwindigkeit zu Nachrichten zusammen."""

    def __init__(self):
        self.offen = []                 # Nachrichten, an die noch ein Rahmen kommen kann
        self.letzte = []                # die letzten Nachrichten (auch abgeschlossene), neueste hinten
        self.nr = 0
        self._gesehen = {}              # (Geschwindigkeit, Periode, Rahmen) → Frequenz: doppelt Dekodiertes erkennen

    # ---- Abschluss durch Stille ----
    def aufraeumen(self, tempo, per):
        """Nachrichten dieser Geschwindigkeit abschließen, zu denen STILLE Perioden lang kein Rahmen mehr kam."""
        zu, bleibt = [], []
        for m in self.offen:
            if m.tempo == tempo and per - m.per > STILLE:
                m.fertig, m.vollstaendig = True, False
                zu.append(m)
            else:
                bleibt.append(m)
        self.offen = bleibt
        return zu

    def aufraeumen_zeit(self, jetzt):
        """Dasselbe nach der Uhr (wenn gar nichts mehr dekodiert wird). Eine Periode Zugabe für das Dekodieren."""
        zu = []
        for tempo in set(m.tempo for m in self.offen):
            zu += self.aufraeumen(tempo, int(jetzt // tempo) - 1)
        return zu

    def _passend(self, tempo, df, per):
        beste = None
        for m in self.offen:
            if m.tempo != tempo or m.per >= per or abs(m.df - df) > FANG_HZ:
                continue
            if beste is None or abs(m.df - df) < abs(beste.df - df):
                beste = m
        return beste

    def tempo_fuer(self, call, df=None):
        """Geschwindigkeit, in der diese Station (bzw. diese Frequenz) zuletzt gehört wurde – oder None."""
        call = (call or "").upper()
        for m in reversed(self.letzte):
            if call and m.von == call:
                return m.tempo
        if df is not None:
            for m in reversed(self.letzte):
                if abs(m.df - df) <= FANG_HZ:
                    return m.tempo
        return None

    # ---- ein Rahmen ----
    def rahmen(self, d):
        """Einen dekodierten Rahmen einordnen. d: Dekodierung mit d["js8"] (rahmen, bits, art, text, ruf, gerichtet …).
        Rückgabe: dict(m Nachricht, neu, zeile Text für die Bandaktivität, geschlossen [Nachrichten], doppelt)."""
        j = d.get("js8") or {}
        tempo = float(d.get("tempo") or 15.0)
        per = int(round(d["ts"] / 1000.0 / tempo))
        df = float(d.get("df", 0))
        bits = int(j.get("bits", 0) or 0)
        art = j.get("art")
        roh = j.get("text", "") or ""
        geschlossen = self.aufraeumen(tempo, per)
        marke = (tempo, per, j.get("rahmen", roh))
        if marke in self._gesehen and abs(self._gesehen[marke] - df) <= 2 * FANG_HZ:
            return {"m": None, "neu": False, "zeile": "", "geschlossen": geschlossen, "doppelt": True}
        self._gesehen[marke] = df
        if len(self._gesehen) > 600:
            for k in sorted(self._gesehen, key=lambda k: k[1] * k[0])[:300]:
                del self._gesehen[k]
        erster = bool(bits & dxm_js8.ERSTER)
        letzter = bool(bits & dxm_js8.LETZTER)
        kopf = art in (dxm_js8.HEARTBEAT, dxm_js8.ZUSAMMEN, dxm_js8.GERICHTET)     # Rahmen, die den Absender tragen
        g = list(j.get("gerichtet") or [])
        m = None if (erster or kopf) else self._passend(tempo, df, per)
        neu = m is None
        if neu:
            alt = self._passend(tempo, df, per)
            if alt is not None:             # auf dieser Frequenz beginnt etwas Neues: das Alte ist damit zu Ende
                alt.fertig, alt.vollstaendig = True, False
                self.offen.remove(alt)
                geschlossen.append(alt)
            self.nr += 1
            m = Nachricht(self.nr, tempo, per, df, d["ts"])
            m.kopflos = not (erster or kopf)
            m.vollstaendig = not m.kopflos
            if art == dxm_js8.HEARTBEAT:
                m.von = j.get("ruf", "")
                m.an = "@ALLCALL" if j.get("cq") else "@HB"
                m.feld = (j.get("zusatz") or "").strip()
            elif art == dxm_js8.ZUSAMMEN:
                m.von = j.get("ruf", "")
                z = (j.get("zusatz") or "").strip()
                m.feld = z if FELD4_RE.match(z) else ""
            elif art == dxm_js8.GERICHTET and len(g) >= 3:
                m.von, m.an, m.kommando = g[0], g[1], g[2].strip()
                m.zahl = g[3].strip() if len(g) > 3 else ""
            elif art == dxm_js8.ZUSAMMEN_GERICHTET and len(g) >= 2:
                m.an = g[1]
                m.kommando = g[2].strip() if len(g) > 2 else ""
                m.zahl = g[3].strip() if len(g) > 3 else ""
            m.text = roh
            self.offen.append(m)
            self.letzte.append(m)
            del self.letzte[:-300]
        else:
            if per - m.per > 1:             # dazwischen fehlt ein Rahmen
                m.text = m.text.rstrip() + " " + LUECKE + " "
                m.vollstaendig = False
            if art == dxm_js8.ZUSAMMEN_GERICHTET and len(g) >= 2 and not m.an:
                m.an = g[1]
                m.kommando = g[2].strip() if len(g) > 2 else ""
                m.zahl = g[3].strip() if len(g) > 3 else ""
            m.text += roh
            m.per, m.df = per, df
        m.rahmen += 1
        m.snr = d.get("snr")
        if not m.von and not m.kopflos:
            x = ABSENDER_RE.match(m.text)   # freier Text ohne Empfänger beginnt mit „RUFZEICHEN: “
            if x and any(c.isdigit() for c in x.group(1)):
                m.von = x.group(1)
        if not m.feld:
            x = FELD_RE.search(m.text)
            if x:
                m.feld = x.group(1)
        if letzter:
            m.fertig = True
            if m in self.offen:
                self.offen.remove(m)
        stueck = " ".join(roh.split())
        if neu and not m.kopflos:
            zeile = stueck
        elif m.von:
            zeile = "%s: %s %s" % (m.von, LUECKE, stueck)
        else:
            zeile = "%s %s" % (LUECKE, stueck)
        return {"m": m, "neu": neu, "zeile": zeile, "geschlossen": geschlossen, "doppelt": False}


class Eingabefeld(QPlainTextEdit):
    """Mehrzeiliges Textfeld: Enter sendet, lange Texte brechen um. Zeilenumbrüche gibt es in JS8 nicht."""
    returnPressed = pyqtSignal()
    HOECHSTENS = 400

    def text(self):
        return " ".join(self.toPlainText().split("\n"))

    def setText(self, text):
        self.setPlainText(text[:self.HOECHSTENS])
        self.moveCursor(self.textCursor().End)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.returnPressed.emit()
        elif e.key() == Qt.Key_Tab:
            self.focusNextChild()
        elif e.text() and e.text().isprintable() and len(self.toPlainText()) >= self.HOECHSTENS and not self.textCursor().hasSelection():
            return
        else:
            super().keyPressEvent(e)

    def insertFromMimeData(self, quelle):
        frei = self.HOECHSTENS - len(self.toPlainText()) + len(self.textCursor().selectedText())
        self.insertPlainText(" ".join(quelle.text().split())[:max(0, frei)])


class Rang(QTableWidgetItem):
    """Sortiert nach der Zahl; „alle“ bleibt immer oben."""
    def __lt__(self, o):
        a, b = self.data(Qt.UserRole), o.data(Qt.UserRole)
        auf = self.tableWidget().horizontalHeader().sortIndicatorOrder() == Qt.AscendingOrder
        oben = self.data(Qt.UserRole + 1), o.data(Qt.UserRole + 1)
        if oben[0] or oben[1]:
            return bool(oben[0]) == auf
        return a < b


class Rufliste(QTableWidget):
    """Liste der gehörten Rufzeichen. Spalten: Breite am Rand ziehen, Reihenfolge am Kopf ziehen, rechte Maustaste auf
    dem Kopf blendet sie ein und aus. Sie füllen immer genau die ganze Breite: Wird eine breiter, geben die Spalten
    rechts davon nach; wird das Feld breiter, wachsen alle im Verhältnis."""
    geaendert = pyqtSignal(dict)
    SPALTEN = ["Rufzeichen", "Alter", "dB", "Hz", "Locator", "km"]
    ANTEIL = [27.0, 16.0, 12.0, 14.0, 17.0, 14.0]
    MINDEST = 28

    def __init__(self):
        super().__init__(0, len(self.SPALTEN))
        self.setHorizontalHeaderLabels(self.SPALTEN)
        self._anteil, self._still = list(self.ANTEIL), False
        k = self.horizontalHeader()
        k.setSectionResizeMode(QHeaderView.Interactive)
        k.setMinimumSectionSize(self.MINDEST)
        k.setSectionsMovable(True)
        k.setStretchLastSection(False)
        k.setToolTip("Breite: am Spaltenrand ziehen. Reihenfolge: Spaltenkopf ziehen.\nRechte Maustaste: Spalten ein- und ausblenden.")
        k.setContextMenuPolicy(Qt.CustomContextMenu)
        k.customContextMenuRequested.connect(self._menue_auf)    # keine Lambda mit k: Kreis, den Python wegräumt
        k.sectionResized.connect(self._gezogen)
        k.sectionMoved.connect(self._verschoben)
        k.sortIndicatorChanged.connect(self._sortiert)

    def _sichtbar(self):
        """Sichtbare Spalten von links nach rechts."""
        k = self.horizontalHeader()
        return [k.logicalIndex(v) for v in range(k.count()) if not k.isSectionHidden(k.logicalIndex(v))]

    def _verteilen(self):
        """Breiten aus den Anteilen berechnen, zusammen genau so breit wie das Feld."""
        ganz, da = self.viewport().width(), self._sichtbar()
        if ganz < self.MINDEST * len(da):
            return
        k, rest, summe = self.horizontalHeader(), ganz, sum(self._anteil[i] for i in da)
        war, self._still = self._still, True
        for n, i in enumerate(da):
            spaeter = self.MINDEST * (len(da) - n - 1)
            b = rest if n == len(da) - 1 else int(round(rest * self._anteil[i] / summe)) if summe > 0 else self.MINDEST
            b = max(self.MINDEST, min(b, rest - spaeter))
            k.resizeSection(i, b)
            rest -= b
            summe -= self._anteil[i]
        self._still = war

    def _gezogen(self, i, alt, neu):
        """Spalte i wurde mit der Maus verbreitert oder verschmälert: die Spalten rechts davon gleichen es aus."""
        if self._still:
            return
        k, da = self.horizontalHeader(), self._sichtbar()
        if i not in da:
            return
        self._still = True
        rechts = da[da.index(i) + 1:]
        fehlt = sum(k.sectionSize(j) for j in da) - self.viewport().width()     # > 0: zu breit
        for j in rechts:
            b = max(self.MINDEST, k.sectionSize(j) - fehlt)
            fehlt -= k.sectionSize(j) - b
            k.resizeSection(j, b)
        if fehlt:                                           # rechts gibt nichts mehr nach (oder letzte Spalte)
            k.resizeSection(i, max(self.MINDEST, k.sectionSize(i) - fehlt))
        for j in da:
            self._anteil[j] = float(k.sectionSize(j))
        self._still = False
        self._merken()

    def _menue_auf(self, pos):
        self.menue().exec_(self.horizontalHeader().mapToGlobal(pos))

    def _verschoben(self, spalte, von, nach):
        self._merken()

    def _sortiert(self, spalte, ordnung):
        self._merken()

    def _merken(self):
        if self._still:
            return
        k = self.horizontalHeader()
        self.geaendert.emit({"folge": [k.logicalIndex(v) for v in range(k.count())], "breite": [round(x, 1) for x in self._anteil],
                             "aus": [i for i in range(k.count()) if k.isSectionHidden(i)],
                             "sort": [k.sortIndicatorSection(), int(k.sortIndicatorOrder())]})

    def _setzen(self, folge, breite, aus):
        k = self.horizontalHeader()
        self._still = True
        for v, i in enumerate(folge):
            k.moveSection(k.visualIndex(i), v)
        for i in range(k.count()):
            k.setSectionHidden(i, i in aus)
        self._anteil = [float(x) for x in breite]
        self._verteilen()
        self._still = False

    def wiederherstellen(self, d):
        """Gemerkte Spalten setzen. Was nicht passt, wird übergangen."""
        n = len(self.SPALTEN)
        try:
            folge, breite, aus = [int(i) for i in d["folge"]], [float(x) for x in d["breite"]], [int(i) for i in d["aus"]]
            sp, ordnung = int(d["sort"][0]), int(d["sort"][1])
            if sorted(folge) != list(range(n)) or len(breite) != n or min(breite) <= 0 or 0 in aus or not 0 <= sp < n or ordnung not in (0, 1):
                return
        except (KeyError, TypeError, ValueError, IndexError):
            return
        self._setzen(folge, breite, aus)
        self._still = True
        self.sortByColumn(sp, Qt.AscendingOrder if ordnung == 0 else Qt.DescendingOrder)
        self._still = False

    def standard(self):
        self._setzen(range(len(self.SPALTEN)), self.ANTEIL, ())
        self._merken()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._verteilen()

    def menue(self):
        k, m = self.horizontalHeader(), QMenu(self)
        for i in range(1, k.count()):                       # das Rufzeichen bleibt immer
            a = m.addAction(self.horizontalHeaderItem(i).text())
            a.setCheckable(True)
            a.setChecked(not k.isSectionHidden(i))
            a.toggled.connect(lambda an, i=i: self._zeigen(i, an))
        m.addSeparator()
        m.addAction("Spalten zurücksetzen", self.standard)
        return m

    def _zeigen(self, i, an):
        self._still = True
        self.horizontalHeader().setSectionHidden(i, not an)
        self._verteilen()
        self._still = False
        self._merken()


class Js8Steuerung:
    """JS8-Teil des Hauptfensters (zusammen mit SendeSteuerung in MainWindow)."""

    JS8_VORLAUF = 0.7       # so früh vor dem Periodenanfang wird ein Rahmen vorbereitet (Signal rechnen, PTT)
    JS8_RESERVE = 0.4       # spätestens so lange vor dem Tonbeginn – sonst geht der Rahmen in der nächsten Periode hinaus

    # ---------- Seite „JS8“ neben den Tx-Feldern ----------
    def _js8_einrichten(self):
        self.js8 = Zusammensetzer()
        self._js8_schlange = []         # noch zu sendende Rahmen: (Rahmen, Rahmenart, Text zur Anzeige)
        self._js8_gesamt = 0
        self._js8_eigen = None          # Eintrag im Verlauf zur laufenden eigenen Nachricht
        self._js8_chat = []             # Verlauf: Nachricht (empfangen) oder dict (gesendet)
        self._js8_im_chat = set()
        self._js8_rapport = {}          # Rufzeichen → Rapport, den diese Station mir gemeldet hat
        self._js8_feld = {}             # Rufzeichen → Locator
        self._js8_per = None
        # Aufteilung wie in JS8Call: links die Bandaktivität, in der Mitte Verlauf und Textfeld, rechts die Rufzeichen
        mitte = QWidget()
        mitte.setObjectName("js8Mitte")
        v = QVBoxLayout(mitte)
        v.setContentsMargins(4, 0, 4, 0)                    # links und rechts gleich viel Abstand, oben und unten bündig
        v.setSpacing(4)
        self.js8Verlauf = QTextBrowser()
        self.js8Verlauf.setObjectName("js8Verlauf")
        self.js8Verlauf.setOpenLinks(False)
        self.js8Verlauf.setMinimumHeight(40)
        self.js8Verlauf.setToolTip("JS8-Verlauf: Nachrichten an dich, Nachrichten der gewählten Station und was du gesendet hast.")
        # Verlauf und Textfeld durch eine Leiste getrennt: nach oben oder unten ziehen
        from dxmonitor import GriffSplitter
        self.js8Hoch = GriffSplitter(Qt.Vertical)
        self.js8Hoch.setObjectName("js8Hoch")
        self.js8Hoch.setHandleWidth(9)
        self.js8Hoch.setChildrenCollapsible(False)
        v.addWidget(self.js8Hoch)
        unten = QWidget()
        self.js8Hoch.addWidget(self.js8Verlauf)
        self.js8Hoch.addWidget(unten)
        self.js8Hoch.setStretchFactor(0, 1)                 # größeres Fenster: der Verlauf wächst, das Textfeld bleibt
        self.js8Hoch.setStretchFactor(1, 0)
        self.js8Hoch.handle(1).setToolTip("Ziehen: Textfeld größer oder kleiner")
        self.js8Hoch.splitterMoved.connect(self._js8_textfeld_merken)
        v = QVBoxLayout(unten)
        v.setContentsMargins(0, 2, 0, 0)
        v.setSpacing(4)
        self.js8Stand = QLabel("")
        self.js8Stand.setObjectName("js8Stand")
        self.js8Stand.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.js8Stand.setToolTip("Vor dem Senden: in wie viele Rahmen der Text zerlegt wird und wie lange das dauert.\n"
                                 "Beim Senden: welcher Rahmen gerade hinausgeht und wie lange es noch dauert.")
        z = QHBoxLayout()
        z.setSpacing(4)
        self.js8An = QLabel("")
        self.js8An.setObjectName("js8An")
        self.js8An.setToolTip("An wen der Text geht. Eine Station wählen: Doppelklick auf ihre Zeile oder ihr Rufzeichen in „DX Call“ eintragen.\n"
                              "Ohne Auswahl geht der Text an alle, CQ und Heartbeat immer.")
        z.addWidget(self.js8An)
        self.js8Alle = QPushButton("\u2715")
        self.js8Alle.setObjectName("js8Alle")
        self.js8Alle.setFixedWidth(22)
        self.js8Alle.setStyleSheet("QPushButton {padding: 1px;}")
        self.js8Alle.setToolTip("Station abwählen: der Text geht an alle")
        self.js8Alle.clicked.connect(self.js8_an_alle)
        self.js8Alle.hide()
        z.addWidget(self.js8Alle)
        z.addWidget(self.js8Stand, 1)
        self.js8Eingabe = Eingabefeld()
        self.js8Eingabe.setObjectName("js8Eingabe")
        self.js8Eingabe.setPlaceholderText("Freier Text – Enter sendet")
        self.js8Eingabe.setMinimumHeight(self.js8Eingabe.fontMetrics().lineSpacing() + 14)      # eine Zeile
        self.js8Eingabe.returnPressed.connect(self.js8_senden)
        self.js8Knopf = QPushButton("Send" if dxm_i18n.aktiv() else "Senden")
        self.js8Knopf.setObjectName("js8Knopf")
        self.js8Knopf.setStyleSheet("QPushButton {background-color: #16a34a; color: #ffffff; font-weight: bold; border: 1px solid"
                                    " #0f6b31; border-radius: 4px; padding: 3px 10px;} QPushButton:hover {background-color:"
                                    " #22c55e;} QPushButton:pressed {background-color: #0f7a35;}")
        self.js8Knopf.setToolTip("Den Text in JS8 senden: ein Rahmen je Periode, bis die Nachricht hinaus ist.")
        self.js8Knopf.clicked.connect(self.js8_senden)
        z.addWidget(self.js8Knopf)
        v.addLayout(z)
        v.addWidget(self.js8Eingabe, 1)
        z = QHBoxLayout()
        z.setSpacing(4)
        self.js8Knoepfe = {}
        for name, text, tipp in (
                ("cq", "CQ", "Allgemeiner Anruf: CQ CQ CQ mit deinem Locator (ein Rahmen)"),
                ("hb", "HB", "Heartbeat: Lebenszeichen mit Rufzeichen und Locator (ein Rahmen) – zeigt, wo du gehört\n"
                             "wirst. Geht nur auf diesen Knopfdruck hinaus, nie von selbst."),
                ("snr", "SNR?", "Die gewählte Station fragen, wie sie dich hört"),
                ("grid", "GRID?", "Die gewählte Station nach ihrem Locator fragen"),
                ("rapport", "Rapport", "Der gewählten Station melden, wie du sie hörst (zuletzt gemessener Wert)"),
                ("73", "73", "Der gewählten Station 73 senden")):
            b = QPushButton(text)
            b.setObjectName("js8Knopf_" + name)
            b.setToolTip(tipp + "\nDer Text kommt ins Eingabefeld; Enter oder „Senden“ schickt ihn ab.")
            b.clicked.connect(lambda _=False, n=name: self._js8_baustein(n))
            b.setMinimumWidth(10)
            b.setStyleSheet("QPushButton {padding: 3px 2px;}")
            z.addWidget(b, len(text) + 3)                   # Breite nach der Länge der Aufschrift
            self.js8Knoepfe[name] = b
        v.addLayout(z)
        self.js8Mitte = mitte
        # rechts: gehörte Rufzeichen der letzten Stunde
        self.js8Rufe = Rufliste()
        self.js8Rufe.setObjectName("js8Rufe")
        self.js8Rufe.setToolTip("In JS8 gehörte Stationen der letzten Stunde auf diesem Band.\nKlick: diese Station anschreiben. Klick auf „alle“: der Text geht an alle.")
        self.js8Rufe.verticalHeader().hide()
        self.js8Rufe.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.js8Rufe.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.js8Rufe.setSelectionMode(QAbstractItemView.SingleSelection)
        self.js8Rufe.setAlternatingRowColors(True)
        self.js8Rufe.setSortingEnabled(True)
        self.js8Rufe.sortByColumn(1, Qt.AscendingOrder)
        self.js8Rufe.wiederherstellen(self.E.m.get("JS8Spalten") or {})
        self.js8Rufe.geaendert.connect(self._js8_spalten_merken)
        self.js8Rufe.cellClicked.connect(self._js8_ruf_klick)
        teiler = self.decodes_splitter
        teiler.splitterMoved.connect(self._js8_breite_merken)
        self._js8_rx = teiler.widget(1)                     # Fenster „Rx-Frequenz“: in JS8 steht dort der Verlauf
        teiler.insertWidget(1, mitte)
        teiler.addWidget(self.js8Rufe)
        mitte.hide()
        self.js8Rufe.hide()
        self._js8_teiler = None
        self._js8_rufe_uhr = QTimer(self)
        self._js8_rufe_uhr.timeout.connect(self._js8_rufe_zeigen)
        self._js8_rufe_uhr.start(5000)
        # unten rechts, wo sonst die Tx-Felder stehen: was Rahmen für Rahmen hinausgeht
        seite = QWidget()
        seite.setObjectName("js8Seite")
        v = QVBoxLayout(seite)
        v.setContentsMargins(4, 4, 4, 4)
        self.js8Plan = QTextBrowser()
        self.js8Plan.setObjectName("js8Plan")
        self.js8Plan.setToolTip("So geht der Text hinaus: ein Rahmen je Periode")
        v.addWidget(self.js8Plan)
        self.js8Seite = seite
        self.tabWidget.addTab(seite, "JS8")
        self.tabWidget.setTabToolTip(self.tabWidget.indexOf(seite), "JS8: freier Text (Betriebsart JS8)")
        self._js8_vorschau_uhr = QTimer(self)
        self._js8_vorschau_uhr.setSingleShot(True)
        self._js8_vorschau_uhr.timeout.connect(self._js8_vorschau)
        self.js8Eingabe.textChanged.connect(lambda _t="": self._js8_vorschau_uhr.start(200))
        self._js8_chat_uhr = QTimer(self)
        self._js8_chat_uhr.setSingleShot(True)
        self._js8_chat_uhr.timeout.connect(self._js8_chat_zeigen)
        # Empfänger ist nur, wer in JS8 gewählt wurde (Doppelklick oder in „DX Call“ eingetragen) – nicht die Station, die
        # vom letzten Lauf oder aus einer anderen Betriebsart noch im Feld steht
        self._js8_ziel, self._js8_bereit, self._js8_modus = "", False, ""
        self.dxCallEntry.textChanged.connect(self._js8_dx_neu)
        QTimer.singleShot(0, self._js8_start_fertig)
        self._js8_an_zeigen()

    def _js8_start_fertig(self):
        """Der Programmstart hat „DX Call“ aus dem letzten Lauf gefüllt; ab jetzt zählt, was eingetragen wird."""
        self._js8_bereit = True
        self._js8_an_zeigen()

    def _js8_dx_neu(self, text=""):
        if self._js8_bereit and getattr(self, "mode", "") == "JS8":
            self._js8_ziel = text.strip().upper()
        self._js8_an_zeigen()
        self._js8_chat_uhr.start(50)

    def _js8_dx(self):
        """Die in JS8 gewählte Station, sonst leer (dann geht freier Text an alle)."""
        dx = self.dxCallEntry.text().strip().upper()
        return dx if dx and dx == getattr(self, "_js8_ziel", "") else ""

    def js8_an_alle(self):
        """Knopf ✕ neben dem Empfänger: niemand gewählt, freier Text geht an alle."""
        self._js8_ziel = ""
        self._js8_an_zeigen()
        self._js8_vorschau()
        self._js8_rufe_zeigen()
        self._js8_chat_zeigen()
        self.js8Eingabe.setFocus()

    # ---------- Ansicht mit drei Spalten ----------
    def _js8_ansicht(self, js):
        teiler = self.decodes_splitter
        if js == self.js8Mitte.isVisibleTo(teiler):
            return
        if js:
            self._js8_teiler = teiler.sizes()
        else:
            self.E.m["JS8Teiler"] = teiler.sizes()
        # Die Bandaktivität hat links und rechts einen eigenen Innenabstand. In JS8 stünde der Verlauf damit links
        # weiter weg als rechts von der Rufzeichenliste.
        lay = teiler.widget(0).layout()
        if js:
            r = lay.contentsMargins()
            self._js8_rand = (r.left(), r.top(), r.right(), r.bottom())
            lay.setContentsMargins(0, r.top(), 4, r.bottom())
            self.js8Mitte.layout().setContentsMargins(0, 0, 4, 0)
        elif getattr(self, "_js8_rand", None):
            lay.setContentsMargins(*self._js8_rand)
        self._js8_rx.setVisible(not js)
        self.js8Mitte.setVisible(js)
        self.js8Rufe.setVisible(js)
        self._rahmen_stil(bool(self.E.m.get("Dunkel", False)))
        if js:
            g = self.E.m.get("JS8Teiler")
            if not (isinstance(g, list) and len(g) == 4 and g[0] and g[1] and g[3]):
                b = max(900, sum(self._js8_teiler))
                g = [int(b * 0.38), int(b * 0.33), 0, int(b * 0.29)]
            teiler.setSizes(g)
            self._js8_hoehe_setzen()
            QTimer.singleShot(0, self._js8_hoehe_setzen)    # beim Programmstart steht die Fenstergröße erst danach fest
            self._js8_chat_zeigen()
            self._js8_rufe_zeigen()
            self._js8_plan_zeigen()
        elif self._js8_teiler and len(self._js8_teiler) == 4:
            teiler.setSizes(self._js8_teiler)

    def _js8_breite_merken(self, *_):
        if self.js8Mitte.isVisibleTo(self.decodes_splitter):
            self.E.m["JS8Teiler"] = self.decodes_splitter.sizes()

    def _js8_hoehe_setzen(self):
        """Höhe des Textfelds: zuletzt gezogene, sonst drei Zeilen."""
        unten = self.js8Hoch.widget(1)
        try:
            h = int(self.E.m.get("JS8Textfeld") or 0)
        except (TypeError, ValueError):
            h = 0
        h = max(unten.minimumSizeHint().height(), h or
                unten.minimumSizeHint().height() + 2 * self.js8Eingabe.fontMetrics().lineSpacing())
        ganz = sum(self.js8Hoch.sizes())
        self.js8Hoch.setSizes([max(40, ganz - h), h])

    def _js8_rufe_zeigen(self):
        """Rechte Spalte: wer in der letzten Stunde auf diesem Band in JS8 zu hören war."""
        if not self.js8Mitte.isVisibleTo(self.decodes_splitter):
            return
        from dxmonitor import band_of
        jetzt, band = dxm_zeit.jetzt(), band_of(int(self.dial))
        rufe = {}
        for x in reversed(getattr(self, "_archiv", [])):
            alter = jetzt - x.get("ts", 0) / 1000.0
            if alter > 3600:
                break
            von = ((x.get("js8") or {}).get("von") or "").upper()
            if x.get("mode") == "JS8" and x.get("band") == band and von and von not in rufe and von != (self.my_call or "").upper():
                rufe[von] = (max(0, alter), int(x["snr"]), int(x["df"]))
        t = self.js8Rufe
        rollen = t.verticalScrollBar().value()
        t.setSortingEnabled(False)
        t.setRowCount(len(rufe) + 1)
        ich = dxm_cty.grid_to_ll(self.my_grid)
        gewaehlt = self._js8_dx()
        for i, (ruf, (alter, snr, df)) in enumerate([("", (0, 0, 0))] + list(rufe.items())):
            feld = self._js8_feld.get(ruf, "")
            p = dxm_cty.grid_to_ll(feld) if feld else None
            km = int(round(dxm_cty.dist_az(ich, p)[0])) if ich and p else -1
            zeit = "" if not ruf else "%d s" % alter if alter < 60 else "%d min" % (alter // 60)
            werte = [(ruf or dxm_i18n.tr("alle"), ruf), (zeit, alter), ("%+d" % snr if ruf else "", snr), (str(df) if ruf else "", df),
                     (feld, feld), (str(km) if km >= 0 else "", km)]
            for sp, (text, rang) in enumerate(werte):
                it = Rang(text)
                it.setData(Qt.UserRole, rang)
                it.setData(Qt.UserRole + 1, not ruf)
                it.setData(Qt.UserRole + 2, ruf)
                if sp:
                    it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                else:
                    f = it.font()
                    f.setBold(True)
                    it.setFont(f)
                    if ruf:
                        it.setIcon(self.logbuch._flagge(self.cty.lookup(ruf)))
                t.setItem(i, sp, it)
        t.setSortingEnabled(True)
        for i in range(t.rowCount()):
            if t.item(i, 0).data(Qt.UserRole + 2) == gewaehlt:
                t.selectRow(i)
                break
        else:
            t.clearSelection()
        t.verticalScrollBar().setValue(rollen)

    def _js8_ruf_klick(self, zeile, _spalte):
        ruf = self.js8Rufe.item(zeile, 0).data(Qt.UserRole + 2)
        if not ruf:
            self.js8_an_alle()
            return
        self.js8_uebernehmen(ruf, self._js8_feld.get(ruf, ""), self.js8Rufe.item(zeile, 2).data(Qt.UserRole),
                             self.js8Rufe.item(zeile, 3).data(Qt.UserRole))

    def _js8_textfeld_merken(self, pos, nr):
        self.E.m["JS8Textfeld"] = self.js8Hoch.sizes()[1]

    def _js8_spalten_merken(self, d):
        self.E.m["JS8Spalten"] = d

    def _js8_plan_zeigen(self):
        """Unten rechts: der Text, wie er Rahmen für Rahmen hinausgeht. Gesendetes bekommt einen Haken."""
        grau = "#9ca3af" if self.E.m.get("Dunkel", False) else "#6b7280"
        if self._js8_schlange:
            stuecke, raus = list(self._js8_plan), self._js8_gesamt - len(self._js8_schlange)
        else:
            rahmen = self._js8_rahmen_bauen(self.js8Eingabe.text())[0]
            stuecke, raus = [" ".join(dxm_js8.lesen(r, b)["text"].split()) for r, b in rahmen], 0
        if stuecke:
            kopf = dxm_i18n.tr("So geht der Text hinaus:")
            zeilen = ["<div>%s %d &nbsp; <b>%s</b></div>" % ("\u2713" if i < raus else "&nbsp;&nbsp;", i + 1, html.escape(x))
                      for i, x in enumerate(stuecke)]
        else:
            kopf = dxm_i18n.tr("Text oben in der Mitte eingeben. Hier steht dann, wie er Rahmen für Rahmen hinausgeht.")
            zeilen = []
        self.js8Plan.document().setHtml("<div style='color:%s'>%s</div>%s" % (grau, html.escape(kopf), "".join(zeilen)))

    def js8_bedienung(self, mode):
        """Beim Wechsel der Betriebsart: in JS8 die Chat-Seite statt der Tx-Felder, in LQ8 nur die vier Schritte."""
        js, lq = mode == "JS8", mode == "LQ8"
        if js and self._js8_modus != "JS8":
            self._js8_ziel = ""                         # aus einer anderen Betriebsart: noch niemand gewählt
        self._js8_modus = mode
        tw = self.tabWidget
        i = tw.indexOf(self.js8Seite)
        if i < 0:
            return
        war = tw.currentIndex()
        if js and war != i:
            self._js8_reiter_vorher = war               # nach JS8 wieder auf den Reiter von vorher
        for k in range(tw.count()):
            tw.setTabEnabled(k, js if k == i else not js)
        if js:
            tw.setCurrentIndex(i)
        elif war == i:
            tw.setCurrentIndex(getattr(self, "_js8_reiter_vorher", 0))
        else:
            tw.setCurrentIndex(war)                     # (Qt wählt beim Sperren eines Reiters sonst selbst einen anderen)
        self._js8_ansicht(js)
        for name in ("houndButton",):
            b = getattr(self, name, None)
            if b is not None:
                b.setEnabled(not js and not lq)             # Hound gibt es nur in FT8
        for name in ("txFirstCheckBox", "cbAutoSeq"):
            b = getattr(self, name, None)
            if b is not None:
                b.setEnabled(not js)                        # JS8 kennt weder gerade/ungerade noch einen QSO-Ablauf
        for n in (2, 5):                                    # LQ8: Anruf (Tx1), R + Rapport (Tx3), 73 (Tx4), CQ (Tx6)
            for name in ("tx%d", "txrb%d", "txb%d"):
                w = getattr(self, name % n, None)
                if w is not None:
                    w.setEnabled(not lq)
        self._js8_an_zeigen()

    def _js8_an_zeigen(self):
        if getattr(self, "js8An", None) is None:
            return
        dx = an = self._js8_dx()
        rahmen, angaben, text = self._js8_rahmen_bauen(self.js8Eingabe.text())
        if rahmen:                              # was wirklich gesendet würde: CQ und Heartbeat gehen an alle
            an = angaben.get("an") or ""
            if an == "@ALLCALL" or an == "@HB":
                an = ""
        self.js8An.setText((("to %s:" if dxm_i18n.aktiv() else "an %s:") % an) if an else "an alle:")
        self.js8Alle.setVisible(bool(dx))
        for name in ("snr", "grid", "rapport", "73"):
            self.js8Knoepfe[name].setEnabled(bool(dx))

    # ---------- Empfang ----------
    def js8_rahmen(self, d):
        """Einen JS8-Rahmen einordnen: setzt d["msg"] für die Anzeige. False: dieselbe Sendung war schon da."""
        erg = self.js8.rahmen(d)
        for g in erg["geschlossen"]:
            if g.nr in self._js8_im_chat:
                self._js8_chat_uhr.start(50)
        if erg["doppelt"]:
            return False
        m, j = erg["m"], d["js8"]
        my = (self.my_call or "").upper()
        d["msg"] = erg["zeile"]
        fuer_mich = self._js8_an_mich(m)
        j.update(von=m.von, an=m.an, fuer_mich=fuer_mich, nr=m.nr, neu=erg["neu"], feld=m.feld, kommando=m.kommando)
        if not m.von or m.von == my:
            return True
        if m.feld and FELD4_RE.match(m.feld):
            self._js8_feld[m.von] = m.feld
        dx = self._js8_dx()
        if fuer_mich and m.zahl and m.kommando in ("SNR", "HEARTBEAT SNR"):
            self._js8_rapport[m.von] = m.zahl               # sein Rapport für mich
            q = getattr(self, "qso", None)
            if q and q.get("call") == m.von and getattr(self, "mode", "") == "JS8":
                q["rst_rcvd"] = m.zahl
        if dx and m.von == dx and getattr(self, "mode", "") == "JS8" and m.feld and not self.dxGridEntry.text().strip():
            self.dxGridEntry.setText(m.feld)
        if fuer_mich or (dx and m.von == dx and getattr(self, "mode", "") == "JS8") or m.nr in self._js8_im_chat:
            if m.nr not in self._js8_im_chat:
                self._js8_im_chat.add(m.nr)
                self._js8_chat.append(m)
                del self._js8_chat[:-300]
            self._js8_chat_uhr.start(50)
        return True

    def js8_uebernehmen(self, call, grid, snr, df, mods=Qt.NoModifier):
        """Doppelklick auf eine JS8-Zeile: in JS8 wechseln (Frequenz und Fenster bleiben), Station wählen,
        Geschwindigkeit dieser Station, Eingabefeld für den freien Text."""
        call = (call or "").upper()
        tempo = self.js8.tempo_fuer(call, df)
        if getattr(self, "mode", "") != "JS8":
            self.modus_setzen("JS8", halten=True, periode=tempo)
        elif tempo and float(tempo) != float(self.TRperiod):
            self.js8_abbrechen(still=True)
            self.E.m["TR_JS8"] = str(tempo)
            self.modus_setzen("JS8", start=True)
        self._benutzer()
        self.dxCallEntry.setText(call)
        self._js8_ziel = call
        self.dxGridEntry.setText(grid if FELD4_RE.match(grid or "") else self._js8_feld.get(call, ""))
        self.rapport_setzen(snr)
        self.RxFreqSpinBox.setValue(int(df))
        if not self.cbHoldTxFreq.isChecked() or (mods & Qt.ShiftModifier):
            self.TxFreqSpinBox.setValue(int(df))
        self.qso = None
        if call:
            self._qso_beginnen()
            if self.qso and self._js8_rapport.get(call):
                self.qso["rst_rcvd"] = self._js8_rapport[call]
            if getattr(self, "karte", None):
                self.karte.markiere(call)
            for m in self.js8.letzte[-60:]:             # was von dieser Station zuletzt kam, gehört in den Verlauf
                if m.von == call and m.nr not in self._js8_im_chat:
                    self._js8_im_chat.add(m.nr)
                    self._js8_chat.append(m)
            self._js8_chat.sort(key=lambda e: e.ts if isinstance(e, Nachricht) else e["ts"])
        self._js8_chat_zeigen()
        self._js8_an_zeigen()
        self._js8_rufe_zeigen()
        self.js8Eingabe.setFocus()
        name = dxm_i18n.tr(NAMEN.get(float(self.TRperiod), ""))
        fremd = self.fremdes_segment()
        if call and fremd:
            text = "JS8 · %s: freier Text an %s – Enter sendet. Das Funkgerät steht auf der %s-Frequenz." % (name, call, fremd)
        elif call:
            text = "JS8 · %s: freier Text an %s – Enter sendet." % (name, call)
        elif fremd:
            text = "JS8: freier Text an alle – Enter sendet. Das Funkgerät steht auf der %s-Frequenz." % fremd
        else:
            text = "JS8: freier Text an alle – Enter sendet."
        self.status(text, 15000)

    # ---------- Verlauf ----------
    def _js8_chat_zeigen(self):
        dunkel = bool(self.E.m.get("Dunkel", False))
        grau = "#9ca3af" if dunkel else "#6b7280"
        ich_farbe = "#4ade80" if dunkel else "#15803d"
        er_farbe = "#7dd3fc" if dunkel else "#1d4ed8"
        teile = []
        dx = self._js8_dx()
        for e in self._js8_chat[-300:]:
            if dx:
                # Station gewählt: der Wechsel mit ihr – dazu, was andere an mich richten
                if isinstance(e, Nachricht):
                    if e.von != dx and not self._js8_an_mich(e):
                        continue
                elif e.get("an") != dx:
                    continue
            if isinstance(e, Nachricht):
                zeit = time.strftime("%H:%M", time.gmtime(e.ts / 1000.0))
                wer = html.escape(e.von or "?")
                an = (" \u2192 " + html.escape(e.an)) if e.an else ""
                text = html.escape(e.inhalt())
                if e.kopflos:
                    text = LUECKE + " " + text
                rest = "%+d dB" % int(e.snr) if e.snr is not None else ""
                if not e.fertig:
                    rest += " \u00b7 " + dxm_i18n.tr("l\u00e4uft")
                elif not e.vollstaendig:
                    rest += " \u00b7 " + dxm_i18n.tr("unvollst\u00e4ndig")
                teile.append("<div><span style='color:%s'>%s</span> <b style='color:%s'>%s</b>%s: %s "
                             "<span style='color:%s'>%s</span></div>" % (grau, zeit, er_farbe, wer, an, text, grau, rest.strip(" \u00b7")))
            else:
                zeit = time.strftime("%H:%M", time.gmtime(e["ts"]))
                an = (" \u2192 " + html.escape(e["an"])) if e.get("an") else ""
                teile.append("<div><span style='color:%s'>%s</span> <b style='color:%s'>%s</b>%s: %s "
                             "<span style='color:%s'>%s</span></div>" % (grau, zeit, ich_farbe, html.escape(e["von"]), an,
                                                                         html.escape(e["text"]), grau,
                                                                         html.escape(dxm_i18n.tr(e["stand"]))))
        # über das Dokument: der Text der Nachrichten wird nie übersetzt (englische Oberfläche), nur die Zustandsworte
        self.js8Verlauf.document().setHtml("".join(teile))
        sb = self.js8Verlauf.verticalScrollBar()
        sb.setValue(sb.maximum())

    def _js8_an_mich(self, m):
        my = (self.my_call or "").upper()
        return bool(my) and bool(m.an) and not m.an.startswith("@") and (m.an == my or grundruf(m.an) == grundruf(my))

    # ---------- Senden ----------
    def _js8_rahmen_bauen(self, text):
        text = dxm_js8.text_saeubern(text).strip()
        if not text or not self.my_call:
            return [], {"an": "", "kommando": "", "zahl": ""}, text
        dx = self._js8_dx()
        if text.startswith("@") or dxm_js8.beginnt_mit_cq(text):
            dx = ""                             # CQ, Heartbeat und Gruppen gehen nie an die gewählte Station
        rahmen, angaben = dxm_js8.rahmen_bauen(self.my_call, self.my_grid[:4], dx, text, float(self.TRperiod))
        return rahmen, angaben, text

    def _js8_dauer(self, n):
        return int(round(n * float(self.TRperiod)))

    def _js8_vorschau(self):
        """Beim Tippen zeigen, an wen der Text geht und in wie viele Rahmen er zerlegt wird."""
        self._js8_an_zeigen()
        self._js8_plan_zeigen()
        if self._js8_schlange:
            return                              # es wird gesendet: dort steht der Fortschritt
        rahmen, _a, text = self._js8_rahmen_bauen(self.js8Eingabe.text())
        if not text:
            self.js8Stand.setText("")
        elif not rahmen:
            self.js8Stand.setText("nicht sendbar" if self.my_call else "Rufzeichen fehlt")
        else:
            self.js8Stand.setText("%d Rahmen \u00b7 %d s" % (len(rahmen), self._js8_dauer(len(rahmen))))

    def _js8_baustein(self, name):
        """Knöpfe unter dem Eingabefeld: den üblichen Text ins Feld schreiben."""
        dx = self._js8_dx()
        feld = self.my_grid[:4]
        if name == "cq":
            text = ("CQ CQ CQ " + feld).strip()
        elif name == "hb":
            text = ("@HB HEARTBEAT " + feld).strip()
        elif not dx:
            self.status("JS8: erst eine Station wählen (Doppelklick in der Bandaktivität).", 8000)
            return
        elif name == "snr":
            text = dx + " SNR?"
        elif name == "grid":
            text = dx + " GRID?"
        elif name == "73":
            text = dx + " 73"
        else:
            t = getattr(self, "_snr_von", {}).get(dx)
            wert = t[1] if t and dxm_zeit.jetzt() - t[0] < 900 else self.rptSpinBox.value()
            text = "%s SNR %s" % (dx, dxm_js8.format_snr(max(-30, min(31, int(wert)))))
        self.js8Eingabe.setText(text)
        self.js8Eingabe.setFocus()

    def js8_senden(self):
        """Den Text aus dem Eingabefeld in Rahmen zerlegen und senden (ein Rahmen je Periode)."""
        if getattr(self, "mode", "") != "JS8":
            return
        if self._js8_schlange:
            self.status("JS8: die vorige Nachricht wird noch gesendet (%d Rahmen offen). „Tx anhalten“ bricht sie ab."
                        % len(self._js8_schlange), 10000)
            return
        if self.ruf_gesperrt(""):
            return
        if not self.my_call:
            self.status("JS8: erst das eigene Rufzeichen eintragen (Einstellungen → Allgemein).", 10000)
            return
        rahmen, angaben, text = self._js8_rahmen_bauen(self.js8Eingabe.text())
        if not rahmen:
            if text:
                self.status("JS8: dieser Text lässt sich nicht senden.", 8000)
            return
        dx = self._js8_dx()
        ganz = " ".join(dxm_js8.sendetext(rahmen).split())
        if self.ruf_gesperrt(ganz):
            return
        self._js8_schlange = []
        for i, (r, b) in enumerate(rahmen):
            stueck = " ".join(dxm_js8.lesen(r, b)["text"].split())
            self._js8_schlange.append((r, b, stueck if i == 0 else "%s %s" % (LUECKE, stueck)))
        self._js8_gesamt = len(rahmen)
        self._js8_plan = [x[2].replace(LUECKE + " ", "", 1) if i else x[2] for i, x in enumerate(self._js8_schlange)]
        self._js8_per = None
        an = angaben.get("an") or ""
        inhalt = ganz[len(self.my_call) + 1:].strip() if ganz.startswith(self.my_call + ":") else ganz
        if an and inhalt.startswith(an):
            inhalt = inhalt[len(an):].strip()
        self._js8_eigen = {"ts": dxm_zeit.jetzt(), "von": self.my_call, "an": an, "text": inhalt,
                           "stand": "wartet auf den Periodenanfang"}
        self._js8_chat.append(self._js8_eigen)
        del self._js8_chat[:-300]
        if an and an == dx and angaben.get("kommando", "").strip() == "SNR" and angaben.get("zahl", "").strip():
            if not self.qso or self.qso.get("call") != dx:
                self._qso_beginnen()
            if self.qso:
                self.qso["rst_sent"] = angaben["zahl"].strip()     # mein Rapport für ihn (fürs Logbuch)
        self.js8Eingabe.clear()
        self._benutzer()
        self._tx_per = None
        try:
            from dxmonitor import log
            log("JS8: %d Rahmen (%s) – %s" % (len(rahmen), NAMEN.get(float(self.TRperiod), ""), ganz))
        except Exception:
            pass
        if not self.autoButton.isChecked():
            self.autoButton.setChecked(True)
        self._js8_fortschritt(dxm_zeit.jetzt(), float(self.TRperiod))
        self._js8_chat_zeigen()

    def js8_abbrechen(self, still=False):
        """Die restlichen Rahmen verwerfen (Tx anhalten, Wechsel der Betriebsart oder Geschwindigkeit)."""
        offen = len(getattr(self, "_js8_schlange", None) or [])
        self._js8_schlange = []
        self._js8_per = None
        if offen and self._js8_eigen is not None:
            n = self._js8_gesamt - offen
            self._js8_eigen["stand"] = "abgebrochen nach %d von %d Rahmen" % (n, self._js8_gesamt)
            self._js8_eigen = None
            self._js8_chat_zeigen()
        if getattr(self, "js8Stand", None) is not None:
            self.js8Stand.setText("")
        if offen and not still:
            self.status("JS8: Nachricht abgebrochen, %d Rahmen nicht gesendet." % offen, 10000)

    def _js8_fortschritt(self, jetzt, plen):
        schlange = self._js8_schlange
        if not schlange:
            return
        n = self._js8_gesamt - len(schlange) + 1
        if self._js8_per is None:
            text = "%d Rahmen \u00b7 wartet" % self._js8_gesamt
            stand = "wartet auf den Periodenanfang"
        else:
            dauer = dxm_modi.ton_start("JS8", plen) + dxm_modi.signaldauer("JS8", plen)
            ende = (self._js8_per + len(schlange) - 1) * plen + dauer
            text = "Rahmen %d von %d \u00b7 noch %d s" % (n, self._js8_gesamt, max(0, int(round(ende - jetzt))))
            stand = "Rahmen %d von %d" % (n, self._js8_gesamt)
        if self.js8Stand.text() != text:
            self.js8Stand.setText(text)
        if self._js8_eigen is not None and self._js8_eigen["stand"] != stand:
            self._js8_eigen["stand"] = stand
            self._js8_chat_uhr.start(50)

    def _js8_takt(self):
        """Sendetakt in JS8 (alle 100 ms aus _tx_takt): die Rahmen der Nachricht gehen in aufeinanderfolgenden
        Perioden hinaus. Ein Rahmen beginnt immer am Periodenanfang – das Signal wird kurz davor gerechnet, damit
        der Ton pünktlich und vollständig kommt. Wer später abschickt, sendet ab der nächsten Periode."""
        jetzt = dxm_zeit.jetzt()
        plen = float(getattr(self, "TRperiod", 15.0) or 15.0)
        if getattr(self, "_js8_aufraeum_t", 0) + 1.0 < time.time():
            self._js8_aufraeum_t = time.time()
            if any(g.nr in self._js8_im_chat for g in self.js8.aufraeumen_zeit(jetzt)):
                self._js8_chat_uhr.start(50)
        self._js8_fortschritt(jetzt, plen)
        wd = int(float(self.cfg("TxWatchdog", 6) or 0))
        if self.autoButton.isChecked() and wd and jetzt - self._wd_start > wd * 60:
            self.js8_abbrechen(still=True)
            self.autoButton.setChecked(False)
            self._wd_aus = True
            self._wd_anzeige()
            self.status("Wächter: Senden nach %d Min. ohne Eingabe gestoppt." % wd, 0)
            return
        if self.sender.laeuft() or not self.autoButton.isChecked():
            return
        if not self._js8_schlange:
            self.autoButton.setChecked(False)       # „Tx aktivieren“ ohne Nachricht: es gibt nichts zu senden
            self.status("JS8: Text eingeben und „Senden“ – oder einen der Knöpfe darunter.", 8000)
            return
        per = int((jetzt + self.JS8_VORLAUF) // plen)
        beginn = per * plen
        ton = dxm_modi.ton_start("JS8", plen)
        if self._tx_per == per or jetzt > beginn + ton - self.JS8_RESERVE:
            return
        rahmen, bits, anzeige = self._js8_schlange[0]
        self._tx_per = per
        self._js8_per = per
        self._tx_msg = anzeige
        self._tx_ntx = 0
        self._js8_tx_ab = beginn + ton
        try:
            from dxmonitor import log
            log("JS8 Tx: Rahmen %d von %d – %s" % (self._js8_gesamt - len(self._js8_schlange) + 1, self._js8_gesamt, anzeige))
        except Exception:
            pass
        if self.ruf_gesperrt(anzeige):
            self.js8_abbrechen(still=True)
            return
        self.sender.senden("%s|%d|%s" % (rahmen, bits, anzeige), float(self._split_vorbereiten()), beginn, "JS8", plen, 0)

    def _js8_tx_ende(self, abgebrochen):
        """Ein Rahmen ist hinaus (oder wurde abgebrochen)."""
        if abgebrochen:
            self.js8_abbrechen(still=True)
            return
        if self._js8_schlange:
            self._js8_schlange.pop(0)
        if self._js8_schlange:
            self._js8_plan_zeigen()                 # Haken an den Rahmen, der eben hinausging
            return
        if self._js8_eigen is not None:
            self._js8_eigen["stand"] = "gesendet" if self._js8_gesamt == 1 else "gesendet (%d Rahmen)" % self._js8_gesamt
            self._js8_eigen = None
            self._js8_chat_zeigen()
        self._js8_per = None
        self.js8Stand.setText("")
        self.autoButton.setChecked(False)           # die Nachricht ist hinaus: Tx aus, bis wieder etwas abgeschickt wird
        self._js8_vorschau()
