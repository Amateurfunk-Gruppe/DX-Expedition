# -*- coding: utf-8 -*-
"""Contest-Kalender der CW-Konsole.

Termine kommen aus Kalenderdateien im iCalendar-Format (.ics) – eine eigene Liste, ein Export aus einem
Kalenderprogramm oder ein Contest-Kalender aus dem Netz. Übernommen werden alle Einträge (VEVENT) mit Beginn und
Namen; ein Eintrag mit derselben UID (sonst demselben Namen und Beginn) wird beim nächsten Übernehmen
aktualisiert statt verdoppelt. Gespeichert wird in %APPDATA%\\CW-Konsole\\contestkalender.json.

Zeiten: „…Z“ ist UTC, ein Zeitpunkt ohne Zone gilt als Ortszeit des PCs, TZID wird umgerechnet, wenn Python die
Zone kennt (sonst Ortszeit), ein reines Datum ist ein ganzer Tag. Wiederholungen (RRULE) werden nicht aufgelöst –
jeder Termin muss als eigener Eintrag in der Datei stehen.

Der Reiter „Kalender“ zeigt die Termine, was gerade läuft und was als Nächstes kommt. Die Statistik fragt mit
an_tagen(), an welchen UTC-Tagen ein Contest war."""
import calendar
import json
import os
import re
import time

from PyQt5.QtCore import Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QBrush, QColor, QFont
from PyQt5.QtWidgets import (QAbstractItemView, QCheckBox, QFileDialog, QHBoxLayout, QHeaderView, QLabel,
                             QMessageBox, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

import cwk_sprache
import cwk_einst
import cwk_farben as F

WOCHENTAG = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
SPALTEN = ["Tag", "Beginn", "Ende", "UTC", "Contest", "Hinweis", "Status"]


def datei():
    return os.path.join(cwk_einst.ORDNER, "contestkalender.json")


# ---------- ICS lesen ----------
def _entfalten(text):
    """Lange Zeilen sind in ICS umbrochen: eine Zeile, die mit Leerzeichen oder Tab beginnt, gehört zur vorigen."""
    return re.sub(r"\r?\n[ \t]", "", text.replace("\r\n", "\n").replace("\r", "\n"))


def _zerlegen(zeile):
    """„DTSTART;TZID=Europe/Berlin:20261219T150000“ → ("DTSTART", {"TZID": "Europe/Berlin"}, "20261219T150000")."""
    i, in_q = 0, False
    while i < len(zeile):
        c = zeile[i]
        if c == '"':
            in_q = not in_q
        elif c == ":" and not in_q:
            break
        i += 1
    kopf, wert = zeile[:i], zeile[i + 1:]
    teile = kopf.split(";")
    params = {}
    for t in teile[1:]:
        if "=" in t:
            k, v = t.split("=", 1)
            params[k.strip().upper()] = v.strip().strip('"')
    return teile[0].strip().upper(), params, wert


def _text(wert):
    """ICS-Maskierung auflösen: \\n, \\, , \\; , \\\\."""
    return re.sub(r"\\([nN,;\\])", lambda m: "\n" if m.group(1) in "nN" else m.group(1), wert).strip()


def _zeit(wert, params):
    """(Unix-Zeit, ganztags) oder None."""
    w = wert.strip()
    m = re.fullmatch(r"(\d{4})(\d{2})(\d{2})(?:T(\d{2})(\d{2})(\d{2})?(Z)?)?", w)
    if not m:
        return None
    j, mo, t = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if m.group(4) is None or params.get("VALUE", "").upper() == "DATE":
        return time.mktime((j, mo, t, 0, 0, 0, 0, 0, -1)), True
    h, mi, s = int(m.group(4)), int(m.group(5)), int(m.group(6) or 0)
    if m.group(7):
        return float(calendar.timegm((j, mo, t, h, mi, s, 0, 0, 0))), False
    tz = params.get("TZID")
    if tz:
        try:
            from datetime import datetime
            from zoneinfo import ZoneInfo
            return datetime(j, mo, t, h, mi, s, tzinfo=ZoneInfo(tz)).timestamp(), False
        except Exception:
            pass                                    # Zone unbekannt (z. B. Windows-Namen): als Ortszeit
    return time.mktime((j, mo, t, h, mi, s, 0, 0, -1)), False


def _dauer(wert):
    m = re.fullmatch(r"([+-])?P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", wert.strip())
    if not m:
        return None
    w, d, h, mi, s = (int(x or 0) for x in m.groups()[1:])
    return (w * 7 + d) * 86400 + h * 3600 + mi * 60 + s


def ics_lesen(text):
    """Alle Termine einer ICS-Datei: [{"uid", "start", "ende", "name", "info", "ganztags"}]."""
    termine, e = [], None
    for zeile in _entfalten(text).split("\n"):
        if not zeile.strip():
            continue
        name, params, wert = _zerlegen(zeile)
        if name == "BEGIN" and wert.strip().upper() == "VEVENT":
            e = {}
            continue
        if e is None:
            continue
        if name == "END" and wert.strip().upper() == "VEVENT":
            if e.get("start") and e.get("name"):
                start, ganz = e["start"]
                if e.get("ende"):
                    ende = e["ende"][0]
                elif e.get("dauer") is not None:
                    ende = start + e["dauer"]
                else:
                    ende = start + (86400 if ganz else 0)
                termine.append({"uid": e.get("uid", ""), "start": start, "ende": max(ende, start), "name": e["name"],
                                "info": e.get("info", ""), "ganztags": ganz})
            e = None
        elif name == "DTSTART":
            e["start"] = _zeit(wert, params)
        elif name == "DTEND":
            e["ende"] = _zeit(wert, params)
        elif name == "DURATION":
            e["dauer"] = _dauer(wert)
        elif name == "SUMMARY":
            e["name"] = _text(wert)
        elif name == "DESCRIPTION":
            e["info"] = _text(wert)
        elif name == "UID":
            e["uid"] = wert.strip()
    return termine


def datei_lesen(pfad):
    roh = open(pfad, "rb").read()
    for kod in ("utf-8-sig", "cp1252"):
        try:
            return ics_lesen(roh.decode(kod))
        except UnicodeDecodeError:
            continue
    return []


# ---------- Ablage ----------
class Kalender:
    def __init__(self, pfad=None):
        self.pfad = pfad or datei()
        self.termine = []
        try:
            with open(self.pfad, encoding="utf-8") as f:
                self.termine = [t for t in json.load(f).get("termine", []) if "start" in t and "name" in t]
        except Exception:
            self.termine = []
        self._sortieren()

    def _sortieren(self):
        self.termine.sort(key=lambda t: (t["start"], t["name"]))

    @staticmethod
    def _schluessel(t):
        return t.get("uid") or "%s|%d" % (t["name"], int(t["start"]))

    def speichern(self):
        os.makedirs(os.path.dirname(self.pfad), exist_ok=True)
        tmp = self.pfad + ".neu"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"termine": self.termine}, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.pfad)

    def uebernehmen(self, termine):
        """Termine einfügen oder aktualisieren. Rückgabe: (neu, geändert, unverändert)."""
        da = {self._schluessel(t): t for t in self.termine}
        neu = geaendert = gleich = 0
        for t in termine:
            k = self._schluessel(t)
            alt = da.get(k)
            if alt is None:
                self.termine.append(dict(t))
                da[k] = self.termine[-1]
                neu += 1
            elif any(alt.get(x) != t.get(x) for x in ("start", "ende", "name", "info", "ganztags")):
                alt.update(t)
                geaendert += 1
            else:
                gleich += 1
        self._sortieren()
        if neu or geaendert:
            self.speichern()
        return neu, geaendert, gleich

    def entfernen(self, schluessel):
        vorher = len(self.termine)
        weg = set(schluessel)
        self.termine = [t for t in self.termine if self._schluessel(t) not in weg]
        if len(self.termine) != vorher:
            self.speichern()
        return vorher - len(self.termine)

    def laufend(self, jetzt=None):
        jetzt = time.time() if jetzt is None else jetzt
        return [t for t in self.termine if t["start"] <= jetzt < t["ende"]]

    def kommende(self, jetzt=None):
        jetzt = time.time() if jetzt is None else jetzt
        return [t for t in self.termine if t["start"] > jetzt]

    def an_tagen(self, tage):
        """Zu jedem UTC-Tag („JJJJ-MM-TT“) die Namen der Conteste, die an diesem Tag liefen. Ein Contest zählt für
        einen Tag, wenn er dort mindestens 2 Stunden lief (oder die Hälfte seiner Dauer) – „bis 00:59 Ortszeit“ am
        Montag macht den Montag nicht zum Contest-Tag."""
        aus = []
        for d in tage:
            try:
                g = time.strptime(d, "%Y-%m-%d")
            except ValueError:
                aus.append([])
                continue
            a = calendar.timegm((g.tm_year, g.tm_mon, g.tm_mday, 0, 0, 0, 0, 0, 0))
            b = a + 86400
            namen = []
            for t in self.termine:
                ueber = min(b, t["ende"]) - max(a, t["start"])
                if ueber > 0 and ueber >= min(7200.0, 0.5 * (t["ende"] - t["start"])) and t["name"] not in namen:
                    namen.append(t["name"])
            aus.append(namen)
        return aus


# ---------- Texte ----------
def tag_text(t):
    g = time.localtime(t)
    return "%s %02d.%02d.%d" % (cwk_sprache.t(WOCHENTAG[g.tm_wday]), g.tm_mday, g.tm_mon, g.tm_year)


def uhr(t):
    return time.strftime("%H:%M", time.localtime(t))


def kurz(t, jetzt=None):
    """„heute 15:00“, „morgen 15:00“, „Sa 19.12. 15:00“."""
    jetzt = time.time() if jetzt is None else jetzt
    g, h = time.localtime(t), time.localtime(jetzt)
    tage = (time.mktime((g.tm_year, g.tm_mon, g.tm_mday, 12, 0, 0, 0, 0, -1))
            - time.mktime((h.tm_year, h.tm_mon, h.tm_mday, 12, 0, 0, 0, 0, -1))) / 86400.0
    if round(tage) == 0:
        return cwk_sprache.t("heute %s" % uhr(t))
    if round(tage) == 1:
        return cwk_sprache.t("morgen %s" % uhr(t))
    return "%s %02d.%02d. %s" % (cwk_sprache.t(WOCHENTAG[g.tm_wday]), g.tm_mday, g.tm_mon, uhr(t))


def spanne(sek):
    sek = max(0, int(sek))
    if sek >= 2 * 86400:
        return "%d Tagen" % round(sek / 86400.0)
    h, m = sek // 3600, (sek % 3600) // 60
    if h:
        return "%d Std %d Min" % (h, m) if h < 10 and m else "%d Std" % h
    return "%d Min" % max(1, m)


def ende_zeigen(t):
    """Ende zum Anzeigen: „bis 15:00“ (exklusiv) heißt „bis 14:59“; „bis 14:59“ bleibt, wie es ist."""
    e = t["ende"]
    if e - t["start"] > 60 and time.localtime(e).tm_min == 0:
        e -= 60
    return e


def status(t, jetzt=None):
    jetzt = time.time() if jetzt is None else jetzt
    if t["start"] <= jetzt < t["ende"]:
        return "läuft – noch %s" % spanne(t["ende"] - jetzt), "laeuft"
    if t["start"] > jetzt:
        return "in %s" % spanne(t["start"] - jetzt), "kommt"
    return "vorbei", "vorbei"


def hinweis(kal, jetzt=None):
    """Zeile für den Empfang beim Start: was gerade läuft oder in den nächsten 24 Stunden beginnt – sonst None."""
    jetzt = time.time() if jetzt is None else jetzt
    lauf = kal.laufend(jetzt)
    if lauf:
        return "Contest-Kalender: Jetzt läuft %s." % ", ".join(
            "%s (bis %s)" % (t["name"], kurz(ende_zeigen(t), jetzt))
            for t in lauf[:3])
    bald = [t for t in kal.kommende(jetzt) if t["start"] - jetzt <= 86400]
    if bald:
        return "Contest-Kalender: %s beginnt %s." % (bald[0]["name"], kurz(bald[0]["start"], jetzt))
    return None


# ---------- Reiter ----------
class KalenderSeite(QWidget):
    geaendert = pyqtSignal()
    ablage = ""

    def __init__(self, kalender):
        super().__init__()
        self.k = kalender
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 8)
        titel = QLabel("Contest-Kalender")
        f = titel.font()
        f.setPointSizeF(f.pointSizeF() * 1.35)
        f.setBold(True)
        titel.setFont(f)
        lay.addWidget(titel)
        self.lage = QLabel("")
        self.lage.setWordWrap(True)
        self.lage.setTextFormat(Qt.RichText)
        lay.addWidget(self.lage)
        zeile = QHBoxLayout()
        self.k_laden = QPushButton("ICS-Datei übernehmen …")
        self.k_laden.setToolTip("Termine aus einer oder mehreren Kalenderdateien (.ics) übernehmen. Was schon da ist, "
                                "wird aktualisiert, nicht verdoppelt.")
        self.k_laden.clicked.connect(self._laden)
        zeile.addWidget(self.k_laden)
        self.k_weg = QPushButton("Ausgewählte entfernen")
        self.k_weg.clicked.connect(self._entfernen)
        zeile.addWidget(self.k_weg)
        self.c_vorbei = QCheckBox("Vergangene zeigen")
        self.c_vorbei.toggled.connect(self.aktualisieren)
        zeile.addWidget(self.c_vorbei)
        zeile.addStretch(1)
        lay.addLayout(zeile)
        self.tab = QTableWidget(0, len(SPALTEN))
        self.tab.setHorizontalHeaderLabels(SPALTEN)
        self.tab.verticalHeader().setVisible(False)
        self.tab.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tab.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tab.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.tab.setWordWrap(False)
        kopf = self.tab.horizontalHeader()
        for i in range(len(SPALTEN)):
            kopf.setSectionResizeMode(i, QHeaderView.ResizeToContents)
        kopf.setSectionResizeMode(SPALTEN.index("Hinweis"), QHeaderView.Stretch)
        lay.addWidget(self.tab, 1)
        self.leer = QLabel("Noch keine Termine. Mit „ICS-Datei übernehmen …“ eine Kalenderdatei (.ics) einlesen – "
                           "eine eigene Contest-Liste oder einen Export aus einem Kalenderprogramm.")
        self.leer.setWordWrap(True)
        lay.addWidget(self.leer)
        self.uhr = QTimer(self)
        self.uhr.timeout.connect(self.aktualisieren)
        self.uhr.start(30000)
        self.aktualisieren()

    def showEvent(self, ev):
        super().showEvent(ev)
        self.aktualisieren()

    def aktualisieren(self, *_):
        jetzt = time.time()
        lauf, komm = self.k.laufend(jetzt), self.k.kommende(jetzt)
        gruen, akzent, mut = F.f("gruen"), F.f("akzent"), F.f("text_mut")
        teile = []
        for t in lauf:
            teile.append("<span style='color:%s'><b>Läuft jetzt:</b> %s – bis %s (noch %s)</span>" % (
                gruen, t["name"], kurz(ende_zeigen(t), jetzt), spanne(t["ende"] - jetzt)))
        if komm:
            t = komm[0]
            teile.append("<span style='color:%s'><b>Als Nächstes:</b> %s – %s (in %s)</span>" % (
                akzent, t["name"], kurz(t["start"], jetzt), spanne(t["start"] - jetzt)))
        if not teile:
            teile.append("<span style='color:%s'>%s</span>" % (
                mut, "Keine kommenden Termine." if self.k.termine else ""))
        self.lage.setText("<br>".join(teile))
        zeigen = [t for t in self.k.termine if self.c_vorbei.isChecked() or t["ende"] > jetzt]
        self.leer.setVisible(not self.k.termine)
        self.tab.setVisible(bool(self.k.termine))
        self.k_weg.setEnabled(bool(self.k.termine))
        self.tab.setRowCount(len(zeigen))
        for r, t in enumerate(zeigen):
            st, art = status(t, jetzt)
            ende = ende_zeigen(t)
            if t.get("ganztags"):
                beginn, bis = "ganztags", tag_text(t["ende"] - 1)[:9] if t["ende"] - t["start"] > 86400 else ""
                utc = ""
            else:
                beginn, bis = uhr(t["start"]), (uhr(ende) if time.localtime(ende)[:3] == time.localtime(t["start"])[:3]
                                                 else "%s %s" % (tag_text(ende)[:9], uhr(ende)))
                utc = "%s–%sZ" % (time.strftime("%H%M", time.gmtime(t["start"])), time.strftime("%H%M", time.gmtime(ende)))
            werte = [tag_text(t["start"]), beginn, bis, utc, t["name"], " ".join(t.get("info", "").split()), st]
            for c, w in enumerate(werte):
                it = QTableWidgetItem(w)
                it.setData(Qt.UserRole, Kalender._schluessel(t))
                if c == SPALTEN.index("Hinweis"):
                    it.setToolTip(t.get("info", ""))
                if art == "laeuft":
                    it.setForeground(QBrush(QColor(gruen)))
                    fo = it.font()
                    fo.setBold(True)
                    it.setFont(fo)
                elif art == "vorbei":
                    it.setForeground(QBrush(QColor(mut)))
                self.tab.setItem(r, c, it)

    def _laden(self):
        start = KalenderSeite.ablage or os.path.expanduser("~")
        pfade, _ = QFileDialog.getOpenFileNames(self, "Kalenderdatei übernehmen", start,
                                                "Kalender (*.ics *.ical *.ifb *.icalendar);;Alle Dateien (*)")
        if pfade:
            self.dateien_uebernehmen(pfade)

    def dateien_uebernehmen(self, pfade):
        """Rückgabe: Text der Meldung (auch für Tests)."""
        termine, fehler = [], []
        for p in pfade:
            try:
                t = datei_lesen(p)
                if not t:
                    fehler.append("%s: keine Termine gefunden" % os.path.basename(p))
                termine += t
            except Exception as ex:
                fehler.append("%s: %s" % (os.path.basename(p), ex))
        KalenderSeite.ablage = os.path.dirname(pfade[0])
        neu, geaendert, gleich = self.k.uebernehmen(termine)
        text = "%d %s neu, %d aktualisiert, %d schon vorhanden." % (
            neu, "Termin" if neu == 1 else "Termine", geaendert, gleich)
        if fehler:
            text += "\n\n" + "\n".join(fehler)
        self.aktualisieren()
        self.geaendert.emit()
        if not os.environ.get("CWK_KEINE_DIALOGE"):
            QMessageBox.information(self, "Contest-Kalender", text)
        return text

    def _entfernen(self):
        zeilen = sorted({i.row() for i in self.tab.selectedIndexes()})
        if not zeilen:
            QMessageBox.information(self, "Contest-Kalender", "Erst die Termine in der Liste markieren, die weg sollen.")
            return
        schl = [self.tab.item(r, 0).data(Qt.UserRole) for r in zeilen]
        namen = [self.tab.item(r, SPALTEN.index("Contest")).text() for r in zeilen]
        frage = "%d %s aus dem Kalender entfernen?\n\n%s" % (
            len(schl), "Termin" if len(schl) == 1 else "Termine", "\n".join(namen[:12]) + ("\n…" if len(namen) > 12 else ""))
        if QMessageBox.question(self, "Contest-Kalender", frage) != QMessageBox.Yes:
            return
        self.k.entfernen(schl)
        self.aktualisieren()
        self.geaendert.emit()
