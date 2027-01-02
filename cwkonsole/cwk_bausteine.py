# -*- coding: utf-8 -*-
"""Textbausteine (Templates) der CW-Konsole: frei anlegbar, gespeichert in %APPDATA%\\CW-Konsole\\bausteine.json.

Platzhalter: {MYCALL} {MYNAME} {MYQTH} {MYLOC} aus den Einstellungen, {CALL} {RST} {NAME} {QTH}
aus den QSO-Feldern, {GM} = GM, GA oder GE nach der Tageszeit bei der Gegenstation. Betriebszeichen in spitzen Klammern: <AR> <SK> <KN> <BT>."""
import json
import os
import re

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import (QDialog, QDialogButtonBox, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                             QListWidgetItem, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget)

import cwk_morse

ORDNER = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~/.config"), "CW-Konsole")
DATEI = os.path.join(ORDNER, "bausteine.json")

PLATZHALTER = ["{MYCALL}", "{CALL}", "{RST}", "{NAME}", "{QTH}", "{MYNAME}", "{MYQTH}", "{MYLOC}", "{GM}"]

VORGABE = [
    {"name": "CQ", "text": "CQ CQ CQ DE {MYCALL} {MYCALL} {MYCALL} K"},
    {"name": "Antwort", "text": "{CALL} DE {MYCALL} {MYCALL} K"},
    {"name": "Rapport", "text": "{CALL} {GM} RST {RST} BK"},
    {"name": "599", "text": "{CALL} {RST} TU"},
    {"name": "Name/QTH", "text": "OP {MYNAME} QTH {MYQTH}"},
    {"name": "Bitte wdh.", "text": "PSE AGN"},
    {"name": "QRZ?", "text": "QRZ? DE {MYCALL} K"},
    {"name": "73", "text": "{CALL} DE {MYCALL} TNX FER QSO 73 <SK> E E"},
]


# frühere Vorgaben der Taste „Rapport“ – werden einmalig durch die kurze ersetzt, wenn sie unverändert sind
RAPPORT_ALT = ("{CALL} DE {MYCALL} {GM} TNX FER CALL RST {RST} = OP {MYNAME} = QTH {MYQTH} = HW? {CALL} DE {MYCALL} KN",
               "{CALL} DE {MYCALL} {GM} RST {RST} OP {MYNAME} QTH {MYQTH} HW? BK")
RAPPORT_LANG = RAPPORT_ALT[0]


def laden():
    try:
        with open(DATEI, encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d, list) and all(isinstance(x, dict) and "text" in x for x in d):
            for x in d:
                # frühere Vorgabe mit festem „GM“: Gruß jetzt nach der Tageszeit
                x["text"] = x["text"].replace("DE {MYCALL} GM TNX FER CALL", "DE {MYCALL} {GM} TNX FER CALL")
            return d
    except (OSError, ValueError):
        pass
    return [dict(x) for x in VORGABE]


def speichern(liste):
    try:
        os.makedirs(ORDNER, exist_ok=True)
        with open(DATEI + ".neu", "w", encoding="utf-8") as f:
            json.dump(liste, f, ensure_ascii=False, indent=1)
        os.replace(DATEI + ".neu", DATEI)
    except OSError:
        pass


def einsetzen(text, werte):
    """Platzhalter ersetzen. werte: {"MYCALL": …, "CALL": …}. Fehlt ein Wert, bleibt der Platzhalter stehen
    (fehlende() sagt welcher) – so geht nie versehentlich „{CALL}“ als Buchstaben raus."""
    def ers(m):
        k = m.group(1).upper()
        v = (werte.get(k) or "").strip().upper()
        return v if v else m.group(0)
    return re.sub(r"\{([A-Za-z]+)\}", ers, text or "")


def fehlende(text):
    return sorted(set(re.findall(r"\{[A-Za-z]+\}", text or "")))


class BausteineDialog(QDialog):
    geaendert = pyqtSignal()

    def __init__(self, liste, werte, wpm=22, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Textbausteine – CW-Konsole")
        self.resize(820, 520)
        self.liste = [dict(x) for x in liste]
        self.werte = werte
        self.wpm = wpm
        lay = QHBoxLayout(self)
        links = QVBoxLayout()
        self.lw = QListWidget()
        self.lw.currentRowChanged.connect(self._zeigen)
        links.addWidget(QLabel("Bausteine (F1, F2 … in dieser Reihenfolge)"))
        links.addWidget(self.lw, 1)
        r = QHBoxLayout()
        for text, fn in (("Neu", self._neu), ("Löschen", self._loeschen), ("▲", lambda: self._schieben(-1)),
                         ("▼", lambda: self._schieben(1))):
            b = QPushButton(text)
            b.clicked.connect(fn)
            r.addWidget(b)
        links.addLayout(r)
        lay.addLayout(links, 2)
        rechts = QVBoxLayout()
        rechts.addWidget(QLabel("Name auf dem Knopf"))
        self.name = QLineEdit()
        self.name.textEdited.connect(self._uebernehmen)
        rechts.addWidget(self.name)
        rechts.addWidget(QLabel("Text"))
        self.text = QPlainTextEdit()
        self.text.setObjectName("bausteintext")
        self.text.textChanged.connect(self._uebernehmen)
        rechts.addWidget(self.text, 1)
        rechts.addWidget(QLabel("Platzhalter einfügen"))
        g = QGridLayout()
        for i, ph in enumerate(PLATZHALTER + ["<AR>", "<SK>", "<KN>", "<BT>"]):
            b = QPushButton(ph)
            b.setProperty("art", "baustein")
            b.clicked.connect(lambda _=False, ph=ph: self.text.insertPlainText(ph if ph.startswith("<") else ph))
            g.addWidget(b, i // 6, i % 6)
        rechts.addLayout(g)
        self.vorschau = QLabel()
        self.vorschau.setWordWrap(True)
        self.vorschau.setTextFormat(Qt.RichText)
        rechts.addWidget(self.vorschau)
        knoepfe = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        knoepfe.button(QDialogButtonBox.Save).setText("Speichern")
        knoepfe.button(QDialogButtonBox.Cancel).setText("Abbrechen")
        knoepfe.accepted.connect(self.accept)
        knoepfe.rejected.connect(self.reject)
        rechts.addWidget(knoepfe)
        lay.addLayout(rechts, 3)
        self._fuellen()

    def _fuellen(self, zeile=0):
        self.lw.blockSignals(True)
        self.lw.clear()
        for i, b in enumerate(self.liste):
            self.lw.addItem(QListWidgetItem("F%d   %s" % (i + 1, b.get("name", ""))))
        self.lw.blockSignals(False)
        if self.liste:
            self.lw.setCurrentRow(max(0, min(zeile, len(self.liste) - 1)))

    def _zeigen(self, i):
        if not (0 <= i < len(self.liste)):
            return
        b = self.liste[i]
        self._laedt = True
        self.name.setText(b.get("name", ""))
        self.text.setPlainText(b.get("text", ""))
        self._laedt = False
        self._vorschau()

    def _uebernehmen(self, *_):
        if getattr(self, "_laedt", False):
            return
        i = self.lw.currentRow()
        if 0 <= i < len(self.liste):
            self.liste[i]["name"] = self.name.text()
            self.liste[i]["text"] = self.text.toPlainText().replace("\n", " ")
            self.lw.item(i).setText("F%d   %s" % (i + 1, self.liste[i]["name"]))
        self._vorschau()

    def _vorschau(self):
        roh = self.text.toPlainText().replace("\n", " ")
        aus = einsetzen(roh, self.werte)
        fehlt = fehlende(aus)
        sek = cwk_morse.dauer_s(aus, self.wpm)
        t = "<b>Wird gesendet als:</b><br><span style='font-family:Consolas,monospace'>%s</span><br>" % aus
        t += "Dauer bei %d WPM: <b>%.1f s</b>" % (self.wpm, sek)
        if fehlt:
            t += "<br><span style='color:#ff9a3c'>Noch leer: %s – vor dem Senden ausfüllen.</span>" % ", ".join(fehlt)
        self.vorschau.setText(t)

    def _neu(self):
        self.liste.append({"name": "Neu", "text": ""})
        self._fuellen(len(self.liste) - 1)
        self.name.setFocus()
        self.name.selectAll()

    def _loeschen(self):
        i = self.lw.currentRow()
        if 0 <= i < len(self.liste):
            del self.liste[i]
            self._fuellen(i)

    def _schieben(self, d):
        i = self.lw.currentRow()
        j = i + d
        if 0 <= i < len(self.liste) and 0 <= j < len(self.liste):
            self.liste[i], self.liste[j] = self.liste[j], self.liste[i]
            self._fuellen(j)

    def accept(self):
        speichern(self.liste)
        self.geaendert.emit()
        super().accept()
