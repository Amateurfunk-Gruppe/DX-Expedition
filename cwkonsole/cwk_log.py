# -*- coding: utf-8 -*-
"""Logbuch der CW-Konsole: QSO als ADIF eintragen (Mode CW) – nach dem Vorbild von WSJT-X DX Expedition
(dxm_qso._adif_schreiben, dxm_log.adif_records). Eigene Datei %APPDATA%\\CW-Konsole\\cw_log.adi,
andere Datei in den Einstellungen wählbar. Doppelte QSOs (gleicher Tag, gleiches Band) werden erkannt."""
import os
import re
import time

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QFormLayout, QGridLayout, QHBoxLayout, QLabel,
                             QLineEdit, QTableWidget, QTableWidgetItem, QVBoxLayout, QHeaderView, QAbstractItemView)

FELD = re.compile(r"<(\w+):(\d+)(?::\w)?>", re.I)

BAENDER = [("160m", 1.8, 2.0), ("80m", 3.5, 4.0), ("60m", 5.25, 5.45), ("40m", 7.0, 7.3), ("30m", 10.1, 10.15),
           ("20m", 14.0, 14.35), ("17m", 18.068, 18.168), ("15m", 21.0, 21.45), ("12m", 24.89, 24.99),
           ("10m", 28.0, 29.7), ("6m", 50.0, 54.0), ("4m", 70.0, 70.5), ("2m", 144.0, 148.0), ("70cm", 420.0, 450.0)]


def band_von(hz):
    mhz = (hz or 0) / 1e6
    for b, a, e in BAENDER:
        if a <= mhz <= e:
            return b
    return ""


def frequenz_lesen(text):
    """Was im Feld „Frequenz“ steht → MHz als Zahl, oder None, wenn es keine Frequenz ist.
    Gelesen werden auch 28,020 · 28.020.00 · 28020 (kHz) · 28020000 (Hz) · „28020,5 kHz“."""
    t = (text or "").strip().lower().replace(" ", "")
    einheit = ""
    for e in ("mhz", "khz", "hz"):
        if t.endswith(e):
            einheit, t = e, t[:-len(e)]
            break
    t = t.replace(",", ".")
    if not t or not re.fullmatch(r"[0-9.]+", t) or not re.search(r"[0-9]", t):
        return None
    if t.count(".") > 1:
        if einheit in ("khz", "hz"):                 # 28.020,50 kHz: nur das letzte Zeichen trennt die Nachkommastellen
            kopf, _, rest = t.rpartition(".")
            t = kopf.replace(".", "") + "." + rest
        else:                                        # 28.020.00: das erste Zeichen trennt, die weiteren gliedern nur
            kopf, _, rest = t.partition(".")
            t = kopf + "." + rest.replace(".", "")
    try:
        w = float(t)
    except ValueError:
        return None
    if einheit == "hz" or (not einheit and w >= 1e6):
        w /= 1e6
    elif einheit == "khz" or (not einheit and w >= 1000):
        w /= 1e3
    return w if w > 0 else None


def band_lesen(text):
    """Was im Feld „Band“ steht → Bandname wie in ADIF („10m“), oder "" wenn es kein Band ist.
    Gelesen werden auch 10 · 10 M · 10M · 10 Meter · 70 · 70 cm."""
    t = (text or "").strip().lower().replace(" ", "").replace("-", "").replace("meter", "m")
    namen = [b for b, _, _ in BAENDER]
    for kandidat in (t, t + "m", t + "cm"):
        if kandidat in namen:
            return kandidat
    return ""


def band_und_frequenz(band_text, freq_text):
    """Die beiden Felder des Eintrags in Ordnung bringen → (Band, Frequenz als „28.020000“, Fehlertext).
    Liegt die Frequenz in einem Amateurfunkband, bestimmt sie das Band."""
    mhz = frequenz_lesen(freq_text)
    if (freq_text or "").strip() and mhz is None:
        return band_lesen(band_text), (freq_text or "").strip(), "Frequenz nicht lesbar – bitte in MHz, zum Beispiel 28.020"
    freq = "%.6f" % mhz if mhz else ""
    band = (band_von(mhz * 1e6) if mhz else "") or band_lesen(band_text)
    if not band:
        if (band_text or "").strip():
            return "", freq, "Band „%s“ unbekannt – bitte zum Beispiel 10m eintragen" % band_text.strip()
        return "", freq, "Band fehlt – bitte die Frequenz in MHz oder das Band (zum Beispiel 10m) eintragen"
    return band, freq, ""


def adif_lesen(pfad):
    """Alle QSOs einer ADIF-Datei als Liste von dicts (Feldnamen groß)."""
    try:
        with open(pfad, encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError:
        return []
    i = text.lower().find("<eoh>")
    if i >= 0:
        text = text[i + 5:]
    out = []
    for rec in re.split(r"<eor>", text, flags=re.I):
        d, pos = {}, 0
        for m in FELD.finditer(rec):
            n = int(m.group(2))
            d[m.group(1).upper()] = rec[m.end():m.end() + n]
        if d.get("CALL"):
            out.append(d)
    return out


def adif_records(text):
    """Datensätze aus ADIF-Text (dicts, Feldnamen groß) – auch für Teilstücke einer Datei."""
    i = text.lower().find("<eoh>")
    if i >= 0:
        text = text[i + 5:]
    for rec in re.split(r"<eor>", text, flags=re.I):
        d = {}
        for m in FELD.finditer(rec):
            n = int(m.group(2))
            d[m.group(1).upper()] = rec[m.end():m.end() + n]
        if d.get("CALL"):
            yield d


# 11-m-Band (CB-Funk): zwischen 12 m (bis 24,99 MHz) und 10 m (ab 28 MHz) liegt kein Amateurfunkband.
CB_VON, CB_BIS = 25.0, 28.0


def kern_rufzeichen(call):
    """Rufzeichen ohne Vorsatz und Zusatz: EA8/DN9REH/P -> DN9REH."""
    teile = [t for t in (call or "").upper().strip().split("/") if t]
    return max(teile, key=len) if teile else ""


def amateurfunk(rec, mein_call=""):
    """Gehört das QSO zu den Amateurfunk-Diensten (LoTW, DCL, eQSL, Club Log, QRZ.com, Cloudlog)?
    Nein bei CB-Funk (11-m-Band) und wenn das eigene Rufzeichen im QSO ein anderes ist als mein_call.
    Ohne eigenes Rufzeichen im QSO zählt es als eigenes."""
    if (rec.get("BAND") or "").strip().lower() == "11m":
        return False
    try:
        f = float(rec.get("FREQ") or 0)
        if CB_VON <= f < CB_BIS:
            return False
    except ValueError:
        pass
    mein = kern_rufzeichen(mein_call)
    eigen = rec.get("STATION_CALLSIGN") or rec.get("OPERATOR") or ""
    if mein and eigen and kern_rufzeichen(eigen) != mein:
        return False
    return True


def adif_schreiben(pfad, rec):
    """Ein QSO anhängen. Legt die Datei mit Kopf an, wenn es sie noch nicht gibt."""
    neu = not os.path.isfile(pfad)
    felder = "".join("<%s:%d>%s " % (k.lower(), len(str(v)), v) for k, v in rec.items() if str(v) != "")
    os.makedirs(os.path.dirname(os.path.abspath(pfad)), exist_ok=True)
    with open(pfad, "a", encoding="utf-8", newline="\n") as f:
        if neu:
            f.write("CW-Konsole ADIF Export <adif_ver:5>3.1.4 <programid:10>CW-Konsole <eoh>\n")
        f.write(felder + "<eor>\n")


def schon_im_log(pfad, rec):
    call, datum, band = rec.get("CALL", "").upper(), rec.get("QSO_DATE", ""), rec.get("BAND", "").lower()
    return any(q.get("CALL", "").upper() == call and q.get("QSO_DATE") == datum
               and (not band or q.get("BAND", "").lower() == band) for q in adif_lesen(pfad))


def contest_dupe(pfad, call, band, contest_id="ARRL-10", tage=None, heute=None):
    """Im laufenden Contest schon gearbeitet? Gleiches Rufzeichen, gleiches Band, gleiche Contest-Kennung.
    Der Contest läuft von Samstag 0 Uhr bis Sonntag 24 Uhr UTC: am Sonntag zählt der Samstag mit, sonst nur der
    heutige Tag – was an den Tagen davor im Betrieb CONTEST geloggt wurde, sperrt niemanden.
    Rückgabe: der frühere Eintrag oder None."""
    import datetime
    heute = heute or datetime.datetime.now(datetime.timezone.utc).date()
    if tage is None:
        tage = 1 if heute.weekday() == 6 else 0
    ab = (heute - datetime.timedelta(days=tage)).strftime("%Y%m%d")
    call, band = (call or "").upper(), (band or "").lower()
    try:
        for q in adif_lesen(pfad):
            if (q.get("CALL", "").upper() == call and q.get("CONTEST_ID", "") == contest_id
                    and ab <= q.get("QSO_DATE", "") <= heute.strftime("%Y%m%d")
                    and (not band or q.get("BAND", "").lower() == band)):
                return q
    except Exception:
        pass
    return None


class QsoDialog(QDialog):
    """„QSO loggen“: Felder vorausgefüllt aus der Konsole, darunter die letzten QSOs."""

    def __init__(self, rec, log_pfad, qrz_an=False, parent=None):
        super().__init__(parent)
        self.setWindowTitle("QSO ins Logbuch – CW-Konsole")
        self.resize(760, 560)
        self.rec = dict(rec)
        lay = QVBoxLayout(self)
        g = QGridLayout()
        self.felder = {}
        reihen = [("CALL", "Rufzeichen"), ("QSO_DATE", "Datum (UTC)"), ("TIME_ON", "Beginn UTC"),
                  ("TIME_OFF", "Ende UTC"), ("FREQ", "Frequenz MHz"), ("BAND", "Band"), ("RST_SENT", "RST gesendet"),
                  ("RST_RCVD", "RST empfangen"), ("NAME", "Name"), ("QTH", "QTH"), ("GRIDSQUARE", "Locator"),
                  ("TX_PWR", "Leistung W"), ("COMMENT", "Bemerkung")]
        for i, (k, text) in enumerate(reihen):
            le = QLineEdit(str(self.rec.get(k, "")))
            self.felder[k] = le
            r, c = (i // 2, (i % 2) * 2) if k != "COMMENT" else ((i + 1) // 2, 0)
            g.addWidget(QLabel(text), r, c)
            if k == "COMMENT":
                g.addWidget(le, r, 1, 1, 3)
            else:
                g.addWidget(le, r, c + 1)
        lay.addLayout(g)
        self.felder["FREQ"].editingFinished.connect(self._ordnen)
        self.felder["BAND"].editingFinished.connect(self._ordnen)
        self.fehler = QLabel("")
        self.fehler.setStyleSheet("color: #c62828; font-weight: bold;")
        self.fehler.setVisible(False)
        lay.addWidget(self.fehler)
        mode = QLabel("Mode: <b>CW</b>   ·   Station: <b>%s</b>   ·   eigener Locator: <b>%s</b>"
                      % (self.rec.get("STATION_CALLSIGN", ""), self.rec.get("MY_GRIDSQUARE", "")))
        lay.addWidget(mode)
        hin = QLabel("Hochladen zu LoTW, QRZ.com, eQSL …: Reiter „Logbuch“ → „Hochladen …“ (dort auch automatisch).")
        hin.setStyleSheet("color: gray")
        lay.addWidget(hin)
        lay.addWidget(QLabel("Letzte QSOs in %s" % os.path.basename(log_pfad)))
        self.tab = QTableWidget(0, 7)
        self.tab.setHorizontalHeaderLabels(["Datum", "UTC", "Rufzeichen", "Band", "RST ges.", "RST empf.", "Name"])
        self.tab.verticalHeader().setVisible(False)
        self.tab.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tab.setAlternatingRowColors(True)
        self.tab.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        qsos = adif_lesen(log_pfad)[-12:][::-1]
        for q in qsos:
            self._zeile(q)
        lay.addWidget(self.tab, 1)
        knoepfe = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        knoepfe.button(QDialogButtonBox.Save).setText("Ins Logbuch")
        knoepfe.button(QDialogButtonBox.Cancel).setText("Abbrechen")
        knoepfe.accepted.connect(self.accept)
        knoepfe.rejected.connect(self.reject)
        lay.addWidget(knoepfe)

    def _zeile(self, q):
        r = self.tab.rowCount()
        self.tab.insertRow(r)
        d = q.get("QSO_DATE", "")
        werte = ["%s.%s.%s" % (d[6:8], d[4:6], d[:4]) if len(d) == 8 else d, q.get("TIME_ON", "")[:4],
                 q.get("CALL", ""), q.get("BAND", ""), q.get("RST_SENT", ""), q.get("RST_RCVD", ""), q.get("NAME", "")]
        for c, w in enumerate(werte):
            self.tab.setItem(r, c, QTableWidgetItem(w))

    def _ordnen(self):
        """Frequenz und Band in die Schreibweise des Logbuchs bringen („28.020.00“ → 28.020000, „10“ → 10m)."""
        band, freq, fehler = band_und_frequenz(self.felder["BAND"].text(), self.felder["FREQ"].text())
        if not fehler:
            self.felder["FREQ"].setText(freq)
            self.felder["BAND"].setText(band)
            self.fehler.setVisible(False)
        return fehler

    def accept(self):
        fehler = "" if self.felder["CALL"].text().strip() else "Rufzeichen fehlt"
        fehler = fehler or self._ordnen()
        if fehler:
            self.fehler.setText(fehler)
            self.fehler.setVisible(True)
            return
        super().accept()

    def werte(self):
        rec = dict(self.rec)
        for k, le in self.felder.items():
            rec[k] = le.text().strip().upper() if k not in ("COMMENT", "NAME", "QTH", "BAND", "FREQ") else le.text().strip()
        band, freq, fehler = band_und_frequenz(rec.get("BAND", ""), rec.get("FREQ", ""))
        if not fehler:
            rec["BAND"], rec["FREQ"] = band, freq
        else:
            rec["BAND"] = rec.get("BAND", "").lower()
        rec["MODE"] = "CW"
        return rec


def neuer_eintrag(call, hz, rst_s, rst_r, name, qth, mein_call, mein_loc, beginn=None):
    jetzt = time.gmtime()
    b = time.gmtime(beginn) if beginn else jetzt
    return {"CALL": (call or "").upper(), "QSO_DATE": time.strftime("%Y%m%d", b), "TIME_ON": time.strftime("%H%M%S", b),
            "TIME_OFF": time.strftime("%H%M%S", jetzt), "BAND": band_von(hz), "FREQ": "%.6f" % (hz / 1e6) if hz else "",
            "MODE": "CW", "RST_SENT": rst_s or "599", "RST_RCVD": rst_r or "599", "NAME": name or "", "QTH": qth or "",
            "GRIDSQUARE": "", "TX_PWR": "", "COMMENT": "", "STATION_CALLSIGN": mein_call, "MY_GRIDSQUARE": mein_loc}
