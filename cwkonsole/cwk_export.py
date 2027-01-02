# -*- coding: utf-8 -*-
"""Log exportieren in mehreren Formaten, damit jedes Logbuchprogramm die QSOs öffnen kann:
ADIF (.adi), ADIF-XML (.adx), Cabrillo (.log), CSV für Excel/LibreOffice (.csv)."""
import csv
import os
import time
from datetime import datetime, timedelta, timezone
from xml.sax.saxutils import escape

from PyQt5.QtCore import QDate
from PyQt5.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QDateEdit, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
                             QGroupBox, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QRadioButton, QVBoxLayout)

import cwk_log as dxm_log
import cwk_text

PROGRAMM = "CW-Konsole"
from version import VERSION

FORMATE = [
    ("adi", "ADIF (.adi)", "Standard für alle Logbuchprogramme, LoTW, DCL, eQSL, Club Log, QRZ.com"),
    ("adx", "ADIF-XML (.adx)", "die XML-Form von ADIF, z. B. für neuere Programme"),
    ("cabrillo", "Cabrillo (.log)", "für Contest-Logs (Einsendung an den Contest-Veranstalter)"),
    ("csv", "CSV für Excel / LibreOffice (.csv)", "Tabelle mit Semikolon, öffnet direkt in Excel"),
]


# ---------------------------------------------------------------------------
# Log lesen
# ---------------------------------------------------------------------------
def lesen(pfad, ab_byte=0):
    """Datensätze ab einer Byte-Position (0 = alle). Gibt (Liste, Dateigröße) zurück."""
    if not pfad or not os.path.isfile(pfad):
        return [], 0
    with open(pfad, "rb") as f:
        roh = f.read()
    if ab_byte > len(roh):
        ab_byte = 0
    text = roh[ab_byte:].decode("utf-8", errors="replace")
    if ab_byte == 0:
        i = text.lower().find("<eoh>")
        if i >= 0:
            text = text[i + 5:]
    # nur vollständige Datensätze
    ende = text.lower().rfind("<eor>")
    if ende < 0:
        return [], ab_byte
    fertig = text[:ende + 5]
    groesse = ab_byte + len(fertig.encode("utf-8")) if ab_byte else len(roh)
    recs = list(dxm_log.adif_records(fertig))
    try:
        import cwk_lotw as dxm_lotw                           # LoTW-Bestätigungen ergänzen (nur im Speicher)
        dxm_lotw.ergaenzen(recs)
    except Exception:
        pass
    return recs, groesse


def zeit(rec):
    d, t = rec.get("QSO_DATE", ""), (rec.get("TIME_ON", "") + "000000")[:6]
    try:
        return datetime.strptime(d + t, "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# Formate
# ---------------------------------------------------------------------------
def adif_text(rec):
    return "".join("<%s:%d>%s " % (k.lower(), len(str(v)), v) for k, v in rec.items() if str(v) != "") + "<eor>"


def kopf_adi(titel="CW-Konsole ADIF Export"):
    jetzt = time.strftime("%Y%m%d %H%M%S", time.gmtime())
    return ("%s\n<adif_ver:5>3.1.4 <programid:%d>%s <programversion:%d>%s <created_timestamp:15>%s <eoh>\n"
            % (titel, len(PROGRAMM), PROGRAMM, len(VERSION), VERSION, jetzt))


def schreibe_adi(recs, ziel, titel="CW-Konsole ADIF Export"):
    with open(ziel, "w", encoding="utf-8", newline="\n") as f:
        f.write(kopf_adi(titel))
        for r in recs:
            f.write(adif_text(r) + "\n")


def schreibe_adx(recs, ziel):
    with open(ziel, "w", encoding="utf-8", newline="\n") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n<ADX>\n  <HEADER>\n')
        f.write("    <ADIF_VER>3.1.4</ADIF_VER>\n    <PROGRAMID>%s</PROGRAMID>\n    <PROGRAMVERSION>%s</PROGRAMVERSION>\n"
                % (PROGRAMM, VERSION))
        f.write("    <CREATED_TIMESTAMP>%s</CREATED_TIMESTAMP>\n  </HEADER>\n  <RECORDS>\n"
                % time.strftime("%Y%m%d %H%M%S", time.gmtime()))
        for r in recs:
            f.write("    <RECORD>\n")
            for k, v in r.items():
                if str(v) != "":
                    f.write("      <%s>%s</%s>\n" % (k.upper(), escape(str(v)), k.upper()))
            f.write("    </RECORD>\n")
        f.write("  </RECORDS>\n</ADX>\n")


def _cab_mode(rec):
    m = (rec.get("MODE") or "").upper()
    if m in ("CW",):
        return "CW"
    if m in ("SSB", "USB", "LSB", "AM", "FM"):
        return "PH" if m != "FM" else "FM"
    if m == "RTTY":
        return "RY"
    return "DG"          # FT8, FT4, MFSK … = digital


def _cab_freq(rec):
    try:
        return "%5d" % int(float(rec.get("FREQ", "0")) * 1000)
    except ValueError:
        return {"160m": " 1800", "80m": " 3500", "40m": " 7000", "20m": "14000", "15m": "21000", "10m": "28000"}.get(
            (rec.get("BAND") or "").lower(), "    0")


# Contests mit eigenem Austausch: gesendet wird RST und laufende Nummer, empfangen RST und Nummer oder Staat/Provinz
# (nach diesen Regeln wird auch gezählt). Andere Contests mit Austausch (9A DX, IARU, CQ WW …) erkennt der Export
# daran, dass die QSOs einen gesendeten Austausch haben (STX oder STX_STRING).
CONTEST_NR = ("ARRL-10",)
LEISTUNG = [("LOW", "bis 100 W (Low Power)"), ("QRP", "bis 5 W (QRP)"), ("HIGH", "über 100 W (High Power)")]


def contest_qsos(recs, contest):
    """Die QSOs eines Contests (Feld CONTEST_ID). Hat kein QSO eine Contest-Kennung, zählen alle."""
    mit = [r for r in recs if (r.get("CONTEST_ID") or "").upper() == (contest or "").upper()]
    return mit if mit or any(r.get("CONTEST_ID") for r in recs) else list(recs)


def contest_austausch(rec):
    """(gesendet, empfangen) für Contests mit Austausch: '001' und '123' bzw. 'PA' – in Contests mit Zone (gesendet
    steht in STX_STRING) '28' und '15' bzw. 'ZG'. Fehlt etwas: ''."""
    try:
        ges = "%03d" % int(rec.get("STX") or 0) if rec.get("STX") else ""
    except ValueError:
        ges = str(rec.get("STX") or "")
    if not ges:
        ges = (rec.get("STX_STRING") or "").upper().strip()
    zone = not rec.get("STX") and bool(rec.get("STX_STRING"))
    emp = (rec.get("SRX_STRING") or "").upper().strip()
    if not emp and rec.get("SRX"):
        try:
            # Seefunk gibt die ITU-Region (1–3) – eine Ziffer, keine laufende Nummer; eine Zone ohne Nullen davor
            emp = ("%d" if seefunk(rec) or zone else "%03d") % int(rec["SRX"])
        except ValueError:
            emp = str(rec["SRX"])
    return ges, emp


def mit_austausch(recs, contest):
    """Steht im Cabrillo-Log der Austausch (Rapport und Nummer, Staat oder Zone) statt des Locators?"""
    return (contest or "").upper() in CONTEST_NR or any(r.get("STX") or r.get("STX_STRING") for r in recs)


def _cab_band(recs, contest):
    """CATEGORY-BAND: ARRL-10 immer 10M; sonst das eine Band, auf dem gefunkt wurde – oder ALL."""
    if (contest or "").upper() == "ARRL-10":
        return "10M"
    b = {(r.get("BAND") or "").upper() for r in recs if r.get("BAND")}
    return b.pop() if len(b) == 1 else "ALL"


def seefunk(rec):
    return (rec.get("CALL") or "").upper().endswith("/MM")


def contest_wertung(recs, cty=None):
    """Punkte nach den Regeln des ARRL-10-m-Contests: CW 4, Telefonie 2 Punkte je QSO (jede Station je Betriebsart
    einmal), mal Multiplikatoren (Staaten/Provinzen, DXCC-Gebiete und – bei Seefunk-Stationen – ITU-Regionen, je
    Betriebsart einmal).
    Rückgabe: (QSOs gewertet, Dupes, Punkte, Multiplikatoren, Ergebnis)."""
    gesehen, mult, punkte, dupes = set(), set(), 0, 0
    for r in recs:
        mode = _cab_mode(r)
        call = (r.get("CALL") or "").upper()
        emp = contest_austausch(r)[1]
        if not emp:
            continue                                    # ohne empfangenen Austausch zählt das QSO nicht
        if (call, mode) in gesehen:
            dupes += 1
            continue
        gesehen.add((call, mode))
        punkte += 4 if mode == "CW" else 2
        if not emp.isdigit():
            g = cwk_text.gebiet(emp)
            if g:
                mult.add((mode, g))                     # Staat oder Provinz (nur was auf der ARRL-Liste steht)
        elif seefunk(r):
            mult.add((mode, "ITU %d" % int(emp)))       # Seefunk: die ITU-Region zählt
        elif cty is not None:
            try:
                lk = cty.lookup(call)
                if lk:
                    mult.add((mode, "DXCC " + str(cty.dxcc_key(lk["e"]))))
            except Exception:
                pass
    return len(gesehen), dupes, punkte, len(mult), punkte * len(mult)


def schreibe_cabrillo(recs, ziel, mein_call, mein_grid, contest, name="", leistung="LOW", hilfe=False, cty=None):
    """Cabrillo 3.0. Für Contests mit Nummer (ARRL-10) steht in jeder QSO-Zeile der Austausch: gesendet RST und
    laufende Nummer, empfangen RST und Nummer oder Staat/Provinz. Sonst (Digital-Contests) der Locator.
    Rückgabe: (geschrieben, ausgelassen) – ausgelassen werden QSOs ohne empfangenen Austausch."""
    contest = (contest or "DX").upper()
    mit_nr = mit_austausch(recs, contest)
    arrl = contest in CONTEST_NR
    geschrieben, ausgelassen = 0, 0
    modi = {_cab_mode(r) for r in recs}
    mode = "CW" if modi == {"CW"} else "SSB" if modi == {"PH"} else "DIGI" if modi <= {"DG", "RY"} and modi else "MIXED"
    with open(ziel, "w", encoding="utf-8", newline="\r\n") as f:
        f.write("START-OF-LOG: 3.0\n")
        f.write("CALLSIGN: %s\n" % mein_call)
        f.write("CONTEST: %s\n" % contest)
        f.write("CATEGORY-OPERATOR: SINGLE-OP\nCATEGORY-ASSISTED: %s\n" % ("ASSISTED" if hilfe else "NON-ASSISTED"))
        f.write("CATEGORY-BAND: %s\n" % _cab_band(recs, contest))
        f.write("CATEGORY-MODE: %s\nCATEGORY-POWER: %s\nCATEGORY-TRANSMITTER: ONE\n" % (mode, leistung or "LOW"))
        if arrl:
            f.write("LOCATION: DX\n")
            f.write("CLAIMED-SCORE: %d\n" % contest_wertung(recs, cty)[4])
        if mein_grid:
            f.write("GRID-LOCATOR: %s\n" % mein_grid[:6])
        f.write("OPERATORS: %s\n" % mein_call)
        if name:
            f.write("NAME: %s\n" % name)
        f.write("CREATED-BY: %s %s\n" % (PROGRAMM, VERSION))
        for r in recs:
            z = zeit(r)
            if not z:
                continue
            if mit_nr:
                mein_x, sein_x = contest_austausch(r)
                if not mein_x or not sein_x:
                    ausgelassen += 1
                    continue
            else:
                mein_x = (r.get("MY_GRIDSQUARE") or mein_grid or "")[:4]
                sein_x = (r.get("GRIDSQUARE") or "")[:4] or "-"
            f.write("QSO: %s %s %s %s %-13s %-3s %-6s %-13s %-3s %-6s\n" % (
                _cab_freq(r), _cab_mode(r), z.strftime("%Y-%m-%d"), z.strftime("%H%M"),
                (r.get("STATION_CALLSIGN") or mein_call), r.get("RST_SENT") or ("599" if mit_nr else "-"), mein_x,
                r.get("CALL", ""), r.get("RST_RCVD") or ("599" if mit_nr else "-"), sein_x))
            geschrieben += 1
        f.write("END-OF-LOG:\n")
    return geschrieben, ausgelassen


def schreibe_csv(recs, ziel, cty=None):
    spalten = ["Datum", "Zeit (UTC)", "Rufzeichen", "Land", "Locator", "Band", "Frequenz (MHz)", "Mode",
               "RST gesendet", "RST empfangen", "Leistung", "Eigenes Rufzeichen", "Eigener Locator", "Name", "Kommentar",
               "Contest", "Nummer gesendet", "Austausch empfangen"]
    with open(ziel, "w", encoding="utf-8-sig", newline="") as f:       # BOM, damit Excel Umlaute richtig zeigt
        w = csv.writer(f, delimiter=";")
        w.writerow(spalten)
        for r in recs:
            z = zeit(r)
            land = ""
            if cty and r.get("CALL"):
                lk = cty.lookup(r["CALL"])
                land = cty.name(lk["e"], "de") if lk else ""
            fr = r.get("FREQ", "")
            try:
                fr = ("%.6f" % float(fr)).replace(".", ",")
            except ValueError:
                pass
            mode = r.get("MODE", "")
            if r.get("SUBMODE"):
                mode = r["SUBMODE"]
            w.writerow([z.strftime("%d.%m.%Y") if z else r.get("QSO_DATE", ""), z.strftime("%H:%M:%S") if z else "",
                        r.get("CALL", ""), land, r.get("GRIDSQUARE", ""), r.get("BAND", ""), fr, mode,
                        r.get("RST_SENT", ""), r.get("RST_RCVD", ""), r.get("TX_PWR", ""),
                        r.get("STATION_CALLSIGN", ""), r.get("MY_GRIDSQUARE", ""), r.get("NAME", ""),
                        r.get("COMMENT", ""), r.get("CONTEST_ID", "")] + list(contest_austausch(r)))


def wochenende(jetzt):
    """Das laufende oder letzte Contest-Wochenende: (Samstag 0 Uhr, Montag 0 Uhr) in UTC."""
    tag = jetzt.replace(hour=0, minute=0, second=0, microsecond=0)
    von = tag - timedelta(days=(tag.weekday() - 5) % 7)
    return von, von + timedelta(days=2)


def schreiben(fmt, recs, ziel, app=None, contest="", leistung="LOW", hilfe=False):
    """Rückgabe: (geschrieben, ausgelassen)."""
    if fmt == "adi":
        schreibe_adi(recs, ziel)
    elif fmt == "adx":
        schreibe_adx(recs, ziel)
    elif fmt == "cabrillo":
        return schreibe_cabrillo(recs, ziel, app.my_call if app else "", app.my_grid if app else "", contest,
                                 getattr(app, "my_name", "") if app else "", leistung, hilfe, app.cty if app else None)
    elif fmt == "csv":
        schreibe_csv(recs, ziel, app.cty if app else None)
    return len(recs), 0


# ---------------------------------------------------------------------------
# Fenster „Log exportieren“
# ---------------------------------------------------------------------------
class ExportDialog(QDialog):
    def __init__(self, app, pfad):
        super().__init__(getattr(app, "fenster", None))
        self.app, self.pfad = app, pfad
        self.setWindowTitle("Log exportieren")
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("Log: %s" % (pfad or "nicht gefunden")))
        g = QGroupBox("Format")
        gl = QVBoxLayout(g)
        self.fmt = QButtonGroup(self)
        m = app.E.m.get("ExportFormat", "adi")
        for i, (key, name, info) in enumerate(FORMATE):
            rb = QRadioButton("%s – %s" % (name, info))
            rb.setProperty("fmt", key)
            rb.setChecked(key == m)
            self.fmt.addButton(rb, i)
            gl.addWidget(rb)
        lay.addWidget(g)
        z = QGroupBox("Welche QSOs")
        zl = QFormLayout(z)
        self.bereich = QComboBox()
        self.bereich.addItems(["Alle QSOs", "Heute", "Letzte 7 Tage", "Letzte 30 Tage", "Ab Datum",
                               "Contest-Wochenende (Sa + So, UTC)"])
        self.ab = QDateEdit(QDate.currentDate().addDays(-7))
        self.ab.setCalendarPopup(True)
        self.ab.setDisplayFormat("dd.MM.yyyy")
        self.ab.setEnabled(False)
        self.bereich.currentIndexChanged.connect(lambda i: self.ab.setEnabled(i == 4))
        zeile = QHBoxLayout()
        zeile.addWidget(self.bereich)
        zeile.addWidget(self.ab)
        zl.addRow("Zeitraum:", zeile)
        letzter = ""                                   # Contest-Kennung des jüngsten Contest-QSOs im Log
        for r in reversed(lesen(pfad)[0]):
            if r.get("CONTEST_ID"):
                letzter = r["CONTEST_ID"]
                break
        # Vorschlag: der Contest des jüngsten Contest-QSOs – nach einem neuen Contest nicht mehr der zuletzt exportierte
        self.contest = QLineEdit(letzter or app.E.m.get("CabrilloContest", "") or "ARRL-10")
        self.contest.setPlaceholderText("z. B. ARRL-10, 9A-DX, CQ-WW-CW")
        self.contest.setToolTip("Kennung des Contests. Exportiert werden die QSOs, die mit dieser Kennung geloggt sind.\n"
                                "ARRL-10: mit laufender Nummer und Staat/Provinz bzw. Nummer der Gegenstation.\n"
                                "9A-DX, IARU-HF, CQ-WW-CW: mit deiner Zone und Zone bzw. Bezirk der Gegenstation.")
        zl.addRow("Contest (nur Cabrillo):", self.contest)
        self.leistung = QComboBox()
        for key, text in LEISTUNG:
            self.leistung.addItem(text, key)
        i = self.leistung.findData(app.E.m.get("CabrilloLeistung", "LOW"))
        self.leistung.setCurrentIndex(i if i >= 0 else 0)
        zl.addRow("Leistung (nur Cabrillo):", self.leistung)
        self.hilfe = QCheckBox("mit Hilfe gearbeitet („Unlimited“): MEHRFACH-Decoder, DX-Cluster oder Skimmer benutzt")
        # Vorgabe: angekreuzt, solange der MEHRFACH-Decoder eingeschaltet ist (er zählt nach den Regeln als Hilfe)
        self.hilfe.setChecked(bool(app.E.m.get("CabrilloHilfe", app.E.m.get("Mehrfach", True))))
        self.hilfe.setToolTip("Ein Decoder, der mehrere Stationen zugleich mitliest (Knopf MEHRFACH), zählt nach den\n"
                              "ARRL-Regeln wie ein Skimmer als Hilfe – dann hier ankreuzen (Kategorie „Unlimited“).")
        zl.addRow("", self.hilfe)
        lay.addWidget(z)
        for rb in self.fmt.buttons():
            rb.toggled.connect(lambda _: self._format_gewaehlt())
        self._format_gewaehlt()
        self.status = QLabel("")
        self.status.setWordWrap(True)
        lay.addWidget(self.status)
        bb = QDialogButtonBox()
        ok = bb.addButton("Speichern …", QDialogButtonBox.AcceptRole)
        bb.addButton("Schließen", QDialogButtonBox.RejectRole)
        ok.clicked.connect(self._speichern)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _format_gewaehlt(self):
        """Contest, Leistung und Hilfe gelten nur für Cabrillo. Für ein Contest-Log ist „Alle QSOs“ selten gemeint:
        beim Wechsel auf Cabrillo wird der Zeitraum auf das Contest-Wochenende gestellt (Samstag 0 Uhr bis Sonntag
        24 Uhr UTC – was davor zur Probe im Betrieb CONTEST geloggt wurde, gehört nicht ins Contest-Log)."""
        cab = self.fmt.checkedButton() is not None and self.fmt.checkedButton().property("fmt") == "cabrillo"
        for w in (self.contest, self.leistung, self.hilfe):
            w.setEnabled(cab)
        if cab and self.bereich.currentIndex() == 0:
            self.bereich.setCurrentIndex(5)
            self._bereich_von_selbst = True
        elif not cab and self.bereich.currentIndex() == 5 and getattr(self, "_bereich_von_selbst", False):
            self.bereich.setCurrentIndex(0)           # zurück auf ein anderes Format: wieder alle QSOs
            self._bereich_von_selbst = False

    def _auswahl(self):
        recs, _ = lesen(self.pfad)
        i = self.bereich.currentIndex()
        if i == 0:
            return recs
        jetzt = datetime.now(timezone.utc)
        if i == 5:
            von, bis = wochenende(jetzt)
            return [r for r in recs if zeit(r) and von <= zeit(r) < bis]
        if i == 1:
            ab = jetzt.replace(hour=0, minute=0, second=0, microsecond=0)
        elif i in (2, 3):
            ab = jetzt - timedelta(days=7 if i == 2 else 30)
        else:
            d = self.ab.date()
            ab = datetime(d.year(), d.month(), d.day(), tzinfo=timezone.utc)
        return [r for r in recs if (zeit(r) or jetzt) >= ab]

    def _speichern(self):
        fmt = self.fmt.checkedButton().property("fmt")
        recs = self._auswahl()
        contest = self.contest.text().strip().upper()
        if fmt == "cabrillo":
            recs = contest_qsos(recs, contest)
        if not recs:
            self.status.setText("Keine QSOs im gewählten Zeitraum%s." % (" mit der Contest-Kennung %s" % contest
                                                                        if fmt == "cabrillo" and contest else ""))
            return
        endung = {"adi": "adi", "adx": "adx", "cabrillo": "log", "csv": "csv"}[fmt]
        desktop = os.path.join(os.path.expanduser("~"), "Desktop")
        vorschlag = os.path.join(desktop if os.path.isdir(desktop) else os.path.expanduser("~"),
                                 "%s_%s_%s.%s" % (self.app.my_call or "CW-Konsole", contest if fmt == "cabrillo" and contest
                                                  else "Log", time.strftime("%Y-%m-%d"), endung))
        ziel, _ = QFileDialog.getSaveFileName(self, "Log speichern", vorschlag, "*.%s" % endung)
        if not ziel:
            return
        try:
            n, ausgelassen = schreiben(fmt, recs, ziel, self.app, contest, self.leistung.currentData(),
                                       self.hilfe.isChecked())
        except OSError as e:
            QMessageBox.warning(self, "Log exportieren", "Konnte nicht speichern: %s" % e)
            return
        m = self.app.E.m
        m["ExportFormat"], m["CabrilloContest"] = fmt, contest
        m["CabrilloLeistung"], m["CabrilloHilfe"] = self.leistung.currentData(), self.hilfe.isChecked()
        self.app.E.speichern()
        text = "%d QSOs gespeichert: %s" % (n, ziel)
        if fmt == "cabrillo" and contest in CONTEST_NR:
            q, dupes, punkte, mult, ergebnis = contest_wertung(recs, self.app.cty)
            text += "\nNach eigener Rechnung: %d QSOs gewertet%s, %d Punkte × %d Multiplikatoren = %d." % (
                q, " (%d doppelte)" % dupes if dupes else "", punkte, mult, ergebnis)
        if fmt == "cabrillo" and ausgelassen:
            text += ("\nAchtung: %d QSO%s ohne empfangenen Austausch (Nummer, Staat oder Zone) fehl%s in der Datei – "
                     "im Logbuch nachsehen." % (ausgelassen, "" if ausgelassen == 1 else "s", "t" if ausgelassen == 1 else "en"))
        self.status.setText(text)
