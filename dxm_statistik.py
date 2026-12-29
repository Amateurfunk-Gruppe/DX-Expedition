# -*- coding: utf-8 -*-
"""Reiter „Statistik“: was wurde gehört und was gearbeitet – nach Betriebsart, Band oder Land.

Gearbeitet kommt aus dem Logbuch. Gehört wird ab der ersten Nutzung mitgeschrieben: je UTC-Tag eine kleine Datei im
Datenordner (Ordner „Gehoert“) mit Rufzeichen, Band, Betriebsart, Zahl der Meldungen und bestem Rapport. Nicht gezählt
werden unsichere Dekodierungen, Rufzeichen ohne Land, das eigene Rufzeichen und CB-Funk."""
import json
import os
import re
import time

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QColor
from PyQt5.QtWidgets import (QAbstractItemView, QComboBox, QHBoxLayout, QHeaderView, QLabel, QPushButton, QTableWidget,
                             QTableWidgetItem, QVBoxLayout, QWidget)

import dxm_cty
from dxm_gearbeitet import _bestaetigt
from dxm_logbuch import BAND_ORDNUNG, Zahl
from widgets.displaytext import GRID_RE, de_call_and_grid

ZEITRAUM = [("heute", "Heute (UTC)", 1), ("7", "7 Tage", 7), ("30", "30 Tage", 30), ("jahr", "Dieses Jahr", None),
            ("alles", "Gesamt", None)]
NACH = [("mode", "Betriebsart"), ("band", "Band"), ("beides", "Betriebsart und Band"), ("land", "Land")]
GEHOERT, GEARBEITET, FEHLT = QColor("#0ea5e9"), QColor("#16a34a"), QColor("#d97706")


class Gehoert:
    """Tagesdateien der gehörten Stationen: Tag → {"band|mode": {Rufzeichen: [Meldungen, bester Rapport, km]}}"""
    def __init__(self, ordner, log):
        self.ordner, self.log = ordner, log
        self.tage = {}                      # geladene Tage
        self.offen = set()                  # Tage mit ungespeicherten Änderungen
        self.neu_angelegt = not os.path.isdir(ordner)

    def tag(self, tag):
        if tag not in self.tage:
            d = {}
            try:
                with open(os.path.join(self.ordner, tag + ".json"), encoding="utf-8") as f:
                    d = json.load(f)["gehoert"]
            except FileNotFoundError:
                pass
            except (OSError, ValueError, KeyError, TypeError) as e:
                self.log("Statistik: %s.json nicht lesbar: %s" % (tag, e))
                try:                        # beiseitelegen statt überschreiben
                    os.replace(os.path.join(self.ordner, tag + ".json"), os.path.join(self.ordner, tag + ".defekt"))
                except OSError:
                    pass
            self.tage[tag] = d if isinstance(d, dict) else {}
        return self.tage[tag]

    def merken(self, ts, band, mode, call, snr, km):
        tag = time.strftime("%Y-%m-%d", time.gmtime(ts))
        e = self.tag(tag).setdefault("%s|%s" % (band, mode), {}).setdefault(call, [0, snr, km])
        e[0] += 1
        e[1] = max(e[1], snr)
        if km is not None:
            e[2] = km
        self.offen.add(tag)

    def speichern(self):
        for tag in sorted(self.offen):
            try:
                os.makedirs(self.ordner, exist_ok=True)
                ziel = os.path.join(self.ordner, tag + ".json")
                with open(ziel + ".neu", "w", encoding="utf-8") as f:
                    json.dump({"version": 1, "gehoert": self.tage[tag]}, f, ensure_ascii=False, separators=(",", ":"))
                os.replace(ziel + ".neu", ziel)
                self.offen.discard(tag)
            except OSError as e:
                self.log("Statistik nicht gespeichert: %s" % e)
                return

    def alle_tage(self):
        try:
            namen = {n[:-5] for n in os.listdir(self.ordner) if re.fullmatch(r"\d{4}-\d\d-\d\d\.json", n)}
        except OSError:
            namen = set()
        return sorted(namen | set(self.tage))


def ab_tag(zeitraum, jetzt=None):
    """Erster Tag (JJJJ-MM-TT, UTC) des Zeitraums."""
    jetzt = time.time() if jetzt is None else jetzt
    tage = {k: n for k, _t, n in ZEITRAUM}[zeitraum]
    if zeitraum == "alles":
        return ""
    if zeitraum == "jahr":
        return time.strftime("%Y-01-01", time.gmtime(jetzt))
    return time.strftime("%Y-%m-%d", time.gmtime(jetzt - (tage - 1) * 86400))


class Zeile:
    """Eine Zeile der Tabelle."""
    def __init__(self):
        self.rufe, self.laender, self.meldungen, self.weit = set(), set(), 0, (-1, "")
        self.qsos, self.q_rufe, self.q_laender, self.best = 0, set(), set(), 0
        self.je_gearbeitet = set()          # Länder aus dem ganzen Log (für „noch nie gearbeitet“)

    def fehlt(self):
        return self.laender - self.je_gearbeitet


class Statistik(QWidget):
    def __init__(self, app, ordner, log):
        super().__init__()
        self.app = app
        self.gehoert = Gehoert(ordner, log)
        self._land = {}                     # Rufzeichen → DXCC-Schlüssel ("" = kein Land)
        m = app.E.m
        v = QVBoxLayout(self)
        v.setContentsMargins(6, 6, 6, 6)
        z = QHBoxLayout()
        self.zeit, self.nach, self.band, self.mode = QComboBox(), QComboBox(), QComboBox(), QComboBox()
        for k, t, _n in ZEITRAUM:
            self.zeit.addItem(t, k)
        for k, t in NACH:
            self.nach.addItem(t, k)
        self.band.addItem("alle Bänder", "")
        self.mode.addItem("alle", "")
        self.zeit.setCurrentIndex(max(0, self.zeit.findData(m.get("StatistikZeit", "heute"))))
        self.nach.setCurrentIndex(max(0, self.nach.findData(m.get("StatistikNach", "mode"))))
        for t, c in (("Zeitraum:", self.zeit), ("Aufteilen nach:", self.nach), ("Band:", self.band), ("Mode:", self.mode)):
            z.addWidget(QLabel(t))
            z.addWidget(c)
            c.currentIndexChanged.connect(self._gewaehlt)
        z.addStretch(1)
        neu = QPushButton("Neu laden")
        neu.clicked.connect(self.zeigen)
        z.addWidget(neu)
        v.addLayout(z)
        self.summe = QLabel()
        self.summe.setTextFormat(Qt.RichText)
        self.summe.setWordWrap(True)
        v.addWidget(self.summe)
        self.tab = QTableWidget(0, 0)
        self.tab.verticalHeader().hide()
        self.tab.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tab.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tab.setAlternatingRowColors(True)
        v.addWidget(self.tab, 1)
        self.fuss = QLabel()
        self.fuss.setStyleSheet("color:#8a94a6")
        self.fuss.setWordWrap(True)
        v.addWidget(self.fuss)
        self.uhr = QTimer(self)
        self.uhr.timeout.connect(lambda: self.zeigen() if self.isVisible() else None)
        self.uhr.start(15000)

    # ---------- Mitschreiben ----------
    def land(self, call):
        if call not in self._land:
            lk = self.app.cty.lookup(call)
            self._land[call] = self.app.cty.dxcc_key(lk["e"]) if lk else ""
        return self._land[call]

    def neu(self, d, band):
        """Eine Dekodierung (aus dem Empfang oder beim ersten Mal aus dem Empfangsarchiv)."""
        if not band or band in ("11m", "OOB") or d.get("low_confidence"):
            return
        call, grid = de_call_and_grid(d.get("msg", ""))
        call = (call or "").upper()
        if not call or not dxm_cty.ist_rufzeichen(call) or call == (self.app.my_call or "").upper() or not self.land(call):
            return
        grid = grid if GRID_RE.match(grid or "") else ""
        w = d["msg"].replace("<", " ").replace(">", " ").split()
        if w and w[0] == self.app.my_call and dxm_cty.phantom_anrufer(self.app.cty, call, grid):
            return
        if grid and dxm_cty.locator_falsch(self.app.cty, call, grid):
            grid = ""
        a = dxm_cty.grid_to_ll(self.app.my_grid)
        p = dxm_cty.grid_to_ll(grid) if grid else None
        km = int(round(dxm_cty.dist_az(a, p)[0])) if a and p else None
        self.gehoert.merken(d["ts"] / 1000.0, band, d.get("mode") or "FT8", call, int(d["snr"]), km)

    def erstes_mal(self, archiv):
        """Beim ersten Start mit diesem Reiter: das Empfangsarchiv (24 Stunden) übernehmen."""
        if not self.gehoert.neu_angelegt:
            return
        self.gehoert.neu_angelegt = False
        for d in archiv:
            self.neu(d, d.get("band"))
        self.gehoert.speichern()

    # ---------- Auswerten ----------
    def _gewaehlt(self, *_):
        self.app.E.m["StatistikZeit"] = self.zeit.currentData()
        self.app.E.m["StatistikNach"] = self.nach.currentData()
        self.zeigen()

    def _qsos(self):
        lb = self.app.logbuch
        if not lb.geladen:
            lb.laden()
        return [q for q in lb.qsos if not q["cb"]]

    def auswerten(self, jetzt=None):
        """(Zeilen {Schlüssel: Zeile}, Gesamt-Zeile, vorhandene Bänder, vorhandene Betriebsarten)"""
        ab, nach = ab_tag(self.zeit.currentData(), jetzt), self.nach.currentData()
        fb, fm = self.band.currentData(), self.mode.currentData()
        zeilen, gesamt, baender, modi = {}, Zeile(), set(), set()

        def schluessel(band, mode, land):
            return {"mode": mode, "band": band, "beides": (mode, band), "land": land}[nach]

        for tag in self.gehoert.alle_tage():
            if tag < ab:
                continue
            for bm, rufe in self.gehoert.tag(tag).items():
                band, _, mode = bm.partition("|")
                baender.add(band)
                modi.add(mode)
                if (fb and band != fb) or (fm and mode != fm):
                    continue
                for call, (n, _snr, km) in rufe.items():
                    land = self.land(call)
                    for x in (zeilen.setdefault(schluessel(band, mode, land), Zeile()), gesamt):
                        x.rufe.add(call)
                        x.laender.add(land)
                        x.meldungen += n
                        if km is not None and km > x.weit[0]:
                            x.weit = (km, call)
        je = {}
        for q in self._qsos():
            band, mode, land = q["band"], (q["mode"] or "?").upper(), q["dxcc"]
            baender.add(band)
            modi.add(mode)
            if (fb and band != fb) or (fm and mode != fm):
                continue
            k = schluessel(band, mode, land)
            if land:
                je.setdefault(k, set()).add(land)
                gesamt.je_gearbeitet.add(land)
            d = q["datum"]
            if "%s-%s-%s" % (d[:4], d[4:6], d[6:8]) < ab:
                continue
            for x in (zeilen.setdefault(k, Zeile()), gesamt):
                x.qsos += 1
                x.q_rufe.add(q["call"])
                if land:
                    x.q_laender.add(land)
                x.best += _bestaetigt(q["r"])
        for k, x in zeilen.items():
            x.je_gearbeitet = je.get(k, set())
        return zeilen, gesamt, baender, modi

    def _landname(self, key):
        if not key:
            return "?"
        e = next((x for x in self.app.cty.ents if x["p"] == key), None)
        return self.app.cty.name(e, getattr(self.app, "lang", "de")) if e else key

    # ---------- Anzeige ----------
    def showEvent(self, e):
        super().showEvent(e)
        self.zeigen()

    @staticmethod
    def _bandrang(b):
        return BAND_ORDNUNG.index(b) if b in BAND_ORDNUNG else 99

    def _auswahl(self, box, werte):
        alt = box.currentData()
        werte = list(werte)
        if alt and alt not in werte:
            werte.append(alt)
        if [box.itemData(i) for i in range(1, box.count())] == werte:
            return
        box.blockSignals(True)
        while box.count() > 1:
            box.removeItem(1)
        for w in werte:
            box.addItem(w, w)
        box.setCurrentIndex(max(0, box.findData(alt)))
        box.blockSignals(False)

    def zeigen(self, *_):
        zeilen, g, baender, modi = self.auswerten()
        self._auswahl(self.band, sorted((b for b in baender if b), key=self._bandrang))
        self._auswahl(self.mode, sorted(m for m in modi if m))
        t = lambda n: format(n, ",").replace(",", ".")
        weit = ' &nbsp;·&nbsp; weiteste: <b>%s</b> (%s km)' % (g.weit[1], t(g.weit[0])) if g.weit[0] >= 0 else ""
        self.summe.setText(
            '<table cellspacing="3"><tr><td style="color:%s"><b>Gehört</b></td><td>&nbsp;<b>%s</b> Stationen &nbsp;·&nbsp; <b>%d</b> Länder '
            '&nbsp;·&nbsp; <b>%s</b> Meldungen%s</td></tr><tr><td style="color:%s"><b>Gearbeitet</b></td><td>&nbsp;<b>%s</b> QSOs '
            '&nbsp;·&nbsp; <b>%s</b> Stationen &nbsp;·&nbsp; <b>%d</b> Länder &nbsp;·&nbsp; <b>%s</b> bestätigt</td></tr></table>'
            % (GEHOERT.name(), t(len(g.rufe)), len(g.laender), t(g.meldungen), weit, GEARBEITET.name(), t(g.qsos),
               t(len(g.q_rufe)), len(g.q_laender), t(g.best)))
        nach = self.nach.currentData()
        kopf = {"mode": ["Betriebsart"], "band": ["Band"], "beides": ["Betriebsart", "Band"], "land": ["Land"]}[nach]
        n0 = len(kopf)
        # (Überschrift, Erklärung, Farbe, Wert, Text)
        spalten = [
            ("Gehört", "Gehörte Stationen, jedes Rufzeichen einmal", GEHOERT, lambda x: len(x.rufe), None),
            ("Länder", "Gehörte DXCC-Gebiete", GEHOERT, lambda x: len(x.laender), None),
            ("Meldungen", "Dekodierte Meldungen dieser Stationen", GEHOERT, lambda x: x.meldungen, None),
            ("Weiteste km", "Größte Entfernung nach dem gesendeten Locator", GEHOERT, lambda x: max(0, x.weit[0]),
             lambda x: "%s  (%s)" % (t(x.weit[0]), x.weit[1]) if x.weit[0] >= 0 else ""),
            ("QSOs", "QSOs aus dem Logbuch", GEARBEITET, lambda x: x.qsos, None),
            ("Stationen", "Gearbeitete Stationen, jedes Rufzeichen einmal", GEARBEITET, lambda x: len(x.q_rufe), None),
            ("Länder", "Gearbeitete DXCC-Gebiete", GEARBEITET, lambda x: len(x.q_laender), None),
            ("Bestätigt", "Über LoTW, eQSL oder QSL-Karte bestätigte QSOs", GEARBEITET, lambda x: x.best, None),
            ("Neue Länder", "Gehört, aber laut ganzem Logbuch hier noch nie gearbeitet.\nMaus auf die Zahl: welche Länder",
             FEHLT, lambda x: len(x.fehlt()), None)]
        if nach == "land":
            spalten = [s for s in spalten if s[0] != "Länder" and s[0] != "Neue Länder"]
            spalten.append(("Status", "Laut ganzem Logbuch", FEHLT, lambda x: len(x.fehlt()),
                            lambda x: "noch nie gearbeitet" if x.fehlt() else "gearbeitet"))
        sort = (self.tab.horizontalHeader().sortIndicatorSection(), self.tab.horizontalHeader().sortIndicatorOrder())
        gleich = getattr(self, "_aufbau", None) == nach
        rollen = self.tab.verticalScrollBar().value()
        self.tab.setSortingEnabled(False)
        self.tab.setColumnCount(n0 + len(spalten))
        self.tab.setRowCount(len(zeilen))
        for s, name in enumerate(kopf):
            self.tab.setHorizontalHeaderItem(s, QTableWidgetItem(name))
        for s, (name, tipp, farbe, _w, _t) in enumerate(spalten, n0):
            h = QTableWidgetItem(name)
            h.setToolTip(tipp)
            h.setForeground(farbe)
            self.tab.setHorizontalHeaderItem(s, h)
        for i, (k, x) in enumerate(zeilen.items()):
            if nach == "beides":
                feld = [(k[0], None), (k[1], self._bandrang(k[1]))]
            elif nach == "band":
                feld = [(k or "?", self._bandrang(k))]
            elif nach == "land":
                feld = [(self._landname(k), None)]
            else:
                feld = [(k, None)]
            for s, (text, rang) in enumerate(feld):
                it = QTableWidgetItem(text) if rang is None else Zahl(text)
                if rang is not None:
                    it.setData(Qt.UserRole, rang)
                if s == 0:
                    f = it.font()
                    f.setBold(True)
                    it.setFont(f)
                    if nach == "land" and k:
                        it.setIcon(self.app.logbuch._flagge({"e": next(e for e in self.app.cty.ents if e["p"] == k)}))
                self.tab.setItem(i, s, it)
            for s, (name, _tipp, farbe, wert, text) in enumerate(spalten, n0):
                w = wert(x)
                it = Zahl(text(x) if text else (t(w) if w else "–"))
                it.setData(Qt.UserRole, w)
                it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                if w and farbe is FEHLT:
                    it.setForeground(FEHLT)
                    if nach != "land":
                        it.setToolTip("\n".join(sorted(self._landname(l) for l in x.fehlt())[:60]))
                self.tab.setItem(i, s, it)
        self.tab.setSortingEnabled(True)
        if gleich:
            self.tab.sortByColumn(*sort)
            self.tab.verticalScrollBar().setValue(rollen)
        else:                               # meistgehört oben; Bänder in ihrer Reihenfolge
            self.tab.sortByColumn(*((0, Qt.AscendingOrder) if nach == "band" else (n0, Qt.DescendingOrder)))
            self.tab.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
            self._aufbau = nach
        tage = self.gehoert.alle_tage()
        self.fuss.setText("Gehört wird seit %s mitgeschrieben, gearbeitet kommt aus dem ganzen Logbuch."
                          % (".".join(reversed(tage[0].split("-"))) if tage else "–"))
