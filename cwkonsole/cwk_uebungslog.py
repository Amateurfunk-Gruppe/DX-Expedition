# -*- coding: utf-8 -*-
"""Reiter „Übungslog“: was in der Übung geloggt wurde – richtig oder falsch, und was falsch war.

Jede Wertung der Übung wird in die Datei „Uebungslog.jsonl“ im Datenordner geschrieben (eine Zeile je Ereignis):
geloggte QSOs (richtig / falsch mit Grund), Tipps nach einer unpassenden Aussendung, QSOs, bei denen die Station
aufgegeben hat, und QSOs, die zu Ende waren, aber nie eingetragen wurden. Mit dem echten Logbuch hat das nichts zu tun."""
import json
import os
import time

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QBrush, QColor
from PyQt5.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QHBoxLayout, QHeaderView, QLabel, QMessageBox,
                             QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

import cwk_einst

SPALTEN = ["Datum", "UTC", "Rufzeichen", "Eingetragen", "Richtig wäre", "Ergebnis", "Was war", "Im QSO passiert"]
STOERUNG = {"teilruf": "nur ein Teil deines Rufzeichens kam an", "taub": "sie hat dich erst nicht gehört",
            "anderer": "sie nahm erst eine andere Station", "falsch": "sie hatte dein Rufzeichen falsch",
            "nachfrage": "sie fragte nach deiner Nummer", "schwund": "ihr Austausch war gestört",
            "ruf": "ihr Rufzeichen war gestört", "luecke": "dein Rufzeichen kam mit einer Lücke zurück",
            "schwund2": "auch die Wiederholung war gestört", "abbruch": "sie gab dein Rufzeichen zweimal falsch zurück",
            "gebefehler": "dein Rufzeichen ging fehlerhaft hinaus", "nr_fehler": "deine Nummer ging fehlerhaft hinaus"}


def datei():
    return os.path.join(cwk_einst.ORDNER, "Uebungslog.jsonl")


def schreiben(ereignis, pfad=None):
    """Ein Ereignis (dict) anhängen; Zeit „t“ (UTC, Sekunden) wird ergänzt."""
    e = dict(ereignis)
    e.setdefault("t", time.time())
    pfad = pfad or datei()
    try:
        os.makedirs(os.path.dirname(pfad), exist_ok=True)
        with open(pfad, "a", encoding="utf-8") as f:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
    except OSError:
        pass
    return e


def lesen(pfad=None):
    aus = []
    try:
        with open(pfad or datei(), encoding="utf-8") as f:
            for zeile in f:
                try:
                    e = json.loads(zeile)
                    if isinstance(e, dict) and "art" in e:
                        aus.append(e)
                except ValueError:
                    pass
    except OSError:
        pass
    return aus


def ist_fehler(e):
    """Ein Hinweis ohne Wertung („info“ – etwa: die Station hat dich nicht gehört) ist kein Fehler."""
    return e.get("art") != "info" and not (e.get("art") == "qso" and e.get("ok"))


def zeile(e):
    """Ereignis → (Eingetragen, Richtig wäre, Ergebnis, Was war, Farbe)."""
    art = e.get("art")
    if art == "qso":
        if e.get("ok"):
            return e.get("eingetragen", ""), e.get("soll", ""), "✔ richtig", "", "gruen"
        return e.get("eingetragen", "") or "–", e.get("soll", "") or "–", "✘ falsch", e.get("grund", ""), "rot"
    if art == "verloren":
        return "", "", "✘ verloren", e.get("grund", ""), "rot"
    if art == "nicht_geloggt":
        return "–", e.get("soll", ""), "✘ nicht geloggt", "das QSO war zu Ende, steht aber nicht im Log", "rot"
    if art == "hinweis":
        return "", "", "Tipp", "gesendet „%s“ – %s" % (e.get("gesendet", ""), e.get("grund", "")), "orange"
    if art == "info":
        return "", "", "Hinweis", e.get("grund", ""), ""
    return "", "", "", "", ""


def bilanz(liste):
    qso = [e for e in liste if e.get("art") == "qso"]
    gut = sum(1 for e in qso if e.get("ok"))
    teile = ["%d QSO geloggt" % len(qso), "%d richtig" % gut, "%d falsch" % (len(qso) - gut)]
    for art, name in (("verloren", "verloren"), ("nicht_geloggt", "nicht geloggt"), ("hinweis", "Tipps")):
        n = sum(1 for e in liste if e.get("art") == art)
        if n:
            teile.append("%d %s" % (n, name))
    if qso:
        teile.insert(2, "%d %%" % round(100.0 * gut / len(qso)))
    return " · ".join(teile)


class UebungslogSeite(QWidget):
    FARBE = {"gruen": ("#1a7f37", None), "rot": ("#b3201a", "#fde3e1"), "orange": ("#a35200", "#fff1dc")}
    FARBE_DUNKEL = {"gruen": ("#9be63c", None), "rot": ("#ff6b6b", "#3b1213"), "orange": ("#ffa040", "#3a220c")}

    def __init__(self):
        super().__init__()
        import cwk_farben as F
        if F.dunkel():
            self.FARBE = self.FARBE_DUNKEL
        self.sitzung = None                    # Kennung der laufenden bzw. letzten Übung
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)
        h = QHBoxLayout()
        t = QLabel("ÜBUNGSLOG")
        t.setObjectName("tafel_titel")
        h.addWidget(t)
        self.zeitraum = QComboBox()
        for text, wert in (("Diese Übung", "sitzung"), ("Heute", "heute"), ("Alles", "alles")):
            self.zeitraum.addItem(text, wert)
        self.zeitraum.setToolTip("Diese Übung: seit dem letzten Einschalten von „Üben“")
        self.zeitraum.currentIndexChanged.connect(lambda _: self.laden())
        h.addWidget(self.zeitraum)
        self.nur_fehler = QCheckBox("nur Fehler")
        self.nur_fehler.setToolTip("Nur zeigen, was nicht richtig war: falsch geloggt, verloren, nicht geloggt, Tipps")
        self.nur_fehler.toggled.connect(lambda _: self.laden())
        h.addWidget(self.nur_fehler)
        self.summe = QLabel("")
        self.summe.setStyleSheet("font-weight: bold;")
        h.addWidget(self.summe, 1)
        self.k_leeren = QPushButton("Leeren …")
        self.k_leeren.setToolTip("Das Übungslog löschen (das echte Logbuch bleibt unberührt)")
        self.k_leeren.clicked.connect(self._leeren)
        h.addWidget(self.k_leeren)
        v.addLayout(h)
        self.hinweis = QLabel("Hier steht, was du in der Übung geloggt hast – mit dem echten Logbuch hat das nichts zu tun.")
        self.hinweis.setStyleSheet("color: #5b6878;")
        v.addWidget(self.hinweis)
        self.tab = QTableWidget(0, len(SPALTEN))
        self.tab.setHorizontalHeaderLabels(SPALTEN)
        self.tab.verticalHeader().setVisible(False)
        self.tab.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tab.setSelectionBehavior(QAbstractItemView.SelectRows)
        kopf = self.tab.horizontalHeader()
        kopf.setSectionResizeMode(QHeaderView.ResizeToContents)
        kopf.setSectionResizeMode(SPALTEN.index("Was war"), QHeaderView.Stretch)
        kopf.setMinimumSectionSize(40)
        self.tab.setMinimumSize(200, 120)
        v.addWidget(self.tab, 1)

    def showEvent(self, e):
        self.laden()
        super().showEvent(e)

    def sitzung_setzen(self, kennung):
        self.sitzung = kennung
        if self.isVisible():
            self.laden()

    def gefiltert(self):
        alle = lesen()
        wahl = self.zeitraum.currentData()
        if wahl == "sitzung":
            kennung = self.sitzung if self.sitzung is not None else (alle[-1].get("sitzung") if alle else None)
            alle = [e for e in alle if e.get("sitzung") == kennung]
        elif wahl == "heute":
            heute = time.strftime("%Y-%m-%d", time.gmtime())
            alle = [e for e in alle if time.strftime("%Y-%m-%d", time.gmtime(e.get("t", 0))) == heute]
        return alle

    def laden(self):
        alle = self.gefiltert()
        self.summe.setText(bilanz(alle) if alle else "noch nichts geübt")
        zeigen = [e for e in alle if ist_fehler(e)] if self.nur_fehler.isChecked() else alle
        self.tab.setRowCount(len(zeigen))
        for z, e in enumerate(reversed(zeigen)):                 # neueste oben
            ein, soll, ergebnis, was, farbe = zeile(e)
            t = time.gmtime(e.get("t", 0))
            passiert = ", ".join(STOERUNG.get(x, x) for x in e.get("stoerung") or [])
            werte = [time.strftime("%d.%m.%Y", t), time.strftime("%H:%M:%S", t), e.get("call", ""), ein, soll, ergebnis,
                     was, passiert]
            vorn, hinten = self.FARBE.get(farbe, (None, None))
            for s, w in enumerate(werte):
                it = QTableWidgetItem(w)
                if hinten:
                    it.setBackground(QBrush(QColor(hinten)))
                if vorn and s in (2, 3, 4, 5, 6):
                    it.setForeground(QBrush(QColor(vorn)))
                if s == 5:
                    f = it.font()
                    f.setBold(True)
                    it.setFont(f)
                self.tab.setItem(z, s, it)

    def _leeren(self):
        if QMessageBox.question(self, "Übungslog leeren", "Das ganze Übungslog löschen?\nDas echte Logbuch bleibt unberührt.",
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        try:
            os.remove(datei())
        except OSError:
            pass
        self.laden()
