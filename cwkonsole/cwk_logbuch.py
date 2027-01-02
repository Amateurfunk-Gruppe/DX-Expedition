# -*- coding: utf-8 -*-
"""Reiter „Logbuch“: alle QSOs der Log-Datei als Tabelle (neueste oben), Suche, Bearbeiten, Exportieren, Hochladen,
Löschen."""
import datetime
import os
import re

from PyQt5.QtCore import QEvent, QRectF, Qt, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QIcon, QPainter, QPixmap
from PyQt5.QtWidgets import (QAbstractItemView, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QHeaderView, QLabel,
                             QLineEdit, QMessageBox, QPushButton, QStyledItemDelegate, QTableWidget, QTableWidgetItem,
                             QVBoxLayout, QWidget)

import cwk_cty
import cwk_export
import cwk_logdatei
import cwk_sprache

SPALTEN = ["Datum", "UTC", "Rufzeichen", "Land", "Band", "MHz", "RST ges.", "RST empf.", "Nr ges.", "Empfangen",
           "Name", "QTH", "Contest", "LoTW", "Bemerkung", ""]
S_KNOEPFE = len(SPALTEN) - 1               # letzte Spalte: Bearbeiten und Löschen in jeder Zeile
S_BEMERKUNG = S_KNOEPFE - 1


class ZeilenKnoepfe(QStyledItemDelegate):
    """Zwei Knöpfe in jeder Zeile des Logbuchs: Bearbeiten (orange) und Löschen (rot). Gezeichnet statt als eigene
    Fenster-Elemente – so bleiben sie beim Sortieren an ihrer Zeile."""
    gedrueckt = pyqtSignal(int, str)       # Zeile, "bearbeiten" oder "loeschen"
    KNOEPFE = (("bearbeiten", "Bearbeiten", "#d9902b", "#1f1300"), ("loeschen", "Löschen", "#c8323c", "#ffffff"))
    ABSTAND, HOEHE = 6, 22

    def _schrift(self, option):
        f = QFont(option.font)
        f.setBold(True)
        if f.pointSizeF() > 9:
            f.setPointSizeF(9)
        return f

    def _flaechen(self, option):
        """[(Kennung, Text, Fläche, Farbe, Schriftfarbe)] für die Zelle – rechtsbündig, senkrecht mittig."""
        from PyQt5.QtGui import QFontMetricsF
        fm = QFontMetricsF(self._schrift(option))
        texte = [(k, cwk_sprache.t(t), fl, sf) for k, t, fl, sf in self.KNOEPFE]
        breiten = [fm.horizontalAdvance(t) + 18 for _k, t, _f, _s in texte]
        x = option.rect.right() - self.ABSTAND - sum(breiten) - self.ABSTAND * (len(breiten) - 1)
        y = option.rect.center().y() - self.HOEHE / 2.0 + 0.5
        aus = []
        for (k, t, fl, sf), b in zip(texte, breiten):
            aus.append((k, t, QRectF(x, y, b, self.HOEHE), fl, sf))
            x += b + self.ABSTAND
        return aus

    def breite(self, option):
        fl = self._flaechen(option)
        return int(sum(f[2].width() for f in fl) + self.ABSTAND * (len(fl) + 1)) + 2

    def paint(self, p, option, index):
        super().paint(p, option, index)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        p.setFont(self._schrift(option))
        for _k, text, fl, farbe, schrift in self._flaechen(option):
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(farbe))
            p.drawRoundedRect(fl, 5, 5)
            p.setPen(QColor(schrift))
            p.drawText(fl, Qt.AlignCenter, text)
        p.restore()

    def editorEvent(self, ev, model, option, index):
        if ev.type() == QEvent.MouseButtonRelease and ev.button() == Qt.LeftButton:
            for k, _t, fl, _f, _s in self._flaechen(option):
                if fl.contains(ev.pos()):
                    self.gedrueckt.emit(index.row(), k)
                    return True
        return False


class Sortierbar(QTableWidgetItem):
    """Zelle, die nach einem eigenen Wert sortiert (Datum, Zahl) statt nach dem angezeigten Text."""

    def __lt__(self, o):
        a, b = self.data(Qt.UserRole), o.data(Qt.UserRole)
        if a is not None and b is not None:
            try:
                return a < b
            except TypeError:
                pass
        return super().__lt__(o)


class LogbuchSeite(QWidget):
    def __init__(self, dienste):
        super().__init__()
        self.d = dienste
        self.recs = []
        self._stand = None                      # (Pfad, Größe, Änderungszeit, Zahl der Bestätigungen) der gezeigten Datei
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)
        h = QHBoxLayout()
        t = QLabel("LOGBUCH")
        t.setObjectName("tafel_titel")
        h.addWidget(t)
        self.suche = QLineEdit()
        self.suche.setPlaceholderText("Suchen: Rufzeichen, Land, Datum, Contest …")
        self.suche.setClearButtonEnabled(True)
        self.suche.setMaximumWidth(360)
        self.suche.textChanged.connect(lambda _: self._zeigen())
        h.addWidget(self.suche, 1)
        self.anzahl = QLabel("")
        h.addWidget(self.anzahl)
        self.wertung = QLabel("")                  # Punktestand des laufenden (zuletzt gefahrenen) Contests
        self.wertung.setObjectName("log_wertung")
        self.wertung.setStyleSheet("font-weight: bold")
        self.wertung.setToolTip("Punktestand nach eigener Rechnung für den zuletzt gefahrenen Contest im Log.\n"
                                "ARRL 10 m: jedes CW-QSO 4 Punkte, jedes Telefonie-QSO 2 Punkte; doppelte QSOs und solche ohne\n"
                                "empfangenen Austausch zählen nicht. Multiplikatoren: US-Staaten, kanadische Provinzen,\n"
                                "mexikanische Staaten und DXCC-Gebiete, je Betriebsart einmal.\n"
                                "Ergebnis = Punkte × Multiplikatoren. Maßgeblich ist die Auswertung des Veranstalters.")
        h.addWidget(self.wertung)
        h.addStretch(1)
        self.k_export = QPushButton("Exportieren …")
        self.k_export.setToolTip("Log speichern als ADIF, ADIF-XML, Cabrillo (Contest-Log) oder CSV für Excel")
        self.k_export.clicked.connect(self.d.export_dialog)
        self.k_upload = QPushButton("Hochladen …")
        self.k_upload.setToolTip("QSOs zu LoTW, DCL, eQSL, Club Log, QRZ.com oder Cloudlog geben")
        self.k_upload.clicked.connect(self.d.upload_dialog)
        self.k_bearb = QPushButton("Bearbeiten …")
        self.k_bearb.setToolTip("Das markierte QSO ändern, z. B. eine falsch gelesene Nummer (auch: Doppelklick auf die Zeile).\n"
                                "Vorher wird eine Sicherung der Log-Datei angelegt.")
        self.k_bearb.clicked.connect(self._bearbeiten)
        self.k_weg = QPushButton("Löschen …")
        self.k_weg.setToolTip("Markierte QSOs aus dem Log löschen – vorher wird eine Sicherung angelegt")
        self.k_weg.clicked.connect(self._loeschen)
        for b in (self.k_bearb, self.k_export, self.k_upload, self.k_weg):
            h.addWidget(b)
        v.addLayout(h)
        self.tab = QTableWidget(0, len(SPALTEN))
        self.tab.setHorizontalHeaderLabels(SPALTEN)
        self.tab.verticalHeader().setVisible(False)
        self.tab.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tab.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tab.setAlternatingRowColors(True)
        self.tab.setSortingEnabled(True)
        kopf = self.tab.horizontalHeader()
        kopf.setSectionResizeMode(QHeaderView.ResizeToContents)
        kopf.setSectionResizeMode(S_BEMERKUNG, QHeaderView.Stretch)
        kopf.setMinimumSectionSize(40)
        self.zeilen_knoepfe = ZeilenKnoepfe(self.tab)
        self.zeilen_knoepfe.gedrueckt.connect(self._zeilenknopf)
        self.tab.setItemDelegateForColumn(S_KNOEPFE, self.zeilen_knoepfe)
        kopf.setSectionResizeMode(S_KNOEPFE, QHeaderView.Fixed)
        self.tab.setColumnWidth(S_KNOEPFE, self.zeilen_knoepfe.breite(self.tab.viewOptions()))
        self.tab.verticalHeader().setDefaultSectionSize(max(self.tab.verticalHeader().defaultSectionSize(), 30))
        self._fahnen = {}                          # Kürzel der Fahne → QIcon
        self.tab.setMinimumSize(200, 120)
        self.tab.cellDoubleClicked.connect(
            lambda z, s_: (self.tab.selectRow(z), self._bearbeiten()) if s_ != S_KNOEPFE else None)
        v.addWidget(self.tab, 1)
        self.pfad = QLabel("")
        self.pfad.setStyleSheet("color: gray")
        v.addWidget(self.pfad)
        self.d.log_geaendert.connect(self._geaendert)

    def showEvent(self, e):
        self.laden()
        super().showEvent(e)

    def _geaendert(self):
        self._stand = None
        if self.isVisible():
            self.laden()

    def laden(self):
        """Log neu lesen, wenn sich die Datei geändert hat."""
        pfad = self.d.log_pfad
        try:
            st = os.stat(pfad)
            stand = (pfad, st.st_size, st.st_mtime)
        except OSError:
            stand = (pfad, 0, 0)
        if stand == self._stand:
            return
        self._stand = stand
        self.recs = cwk_export.lesen(pfad)[0]
        self.pfad.setText("Log-Datei: %s" % pfad)
        try:
            offen, _ = self.d.upload.offen_max()
        except Exception:
            offen = 0
        self.k_upload.setText("Hochladen … (%d)" % offen if offen else "Hochladen …")
        self._zeigen()

    def _zeilenknopf(self, zeile, was):
        """Knopf in der Zeile: genau dieses QSO bearbeiten oder löschen (mit Rückfrage und Sicherung wie bisher)."""
        self.tab.clearSelection()
        self.tab.selectRow(zeile)
        if was == "bearbeiten":
            self._bearbeiten()
        elif was == "loeschen":
            self._loeschen()

    def _fahne(self, call):
        """Fahne des Landes als Bildchen vor dem Rufzeichen (oder None)."""
        try:
            lk = self.d.cty.lookup(call)
            code = self.d.cty.flag(lk["e"]) if lk else ""
        except Exception:
            code = ""
        if not code:
            return None
        if code not in self._fahnen:
            pm = QPixmap()
            try:
                b = cwk_cty.flag_bytes(code)
            except Exception:
                b = None
            self._fahnen[code] = QIcon(pm) if b and pm.loadFromData(b) else None
        return self._fahnen[code]

    def _land(self, call):
        try:
            lk = self.d.cty.lookup(call)
            return self.d.cty.name(lk["e"], "de") if lk else ""
        except Exception:
            return ""

    def _zeigen(self):
        such = self.suche.text().strip().upper()
        tab = self.tab
        tab.setSortingEnabled(False)
        tab.setRowCount(0)
        zeilen = []
        for r in self.recs:
            d = r.get("QSO_DATE", "")
            z = (r.get("TIME_ON", "") + "0000")[:4]
            ges, emp = cwk_export.contest_austausch(r)
            fr = r.get("FREQ", "")
            try:
                fr = "%.4f" % float(fr)
            except ValueError:
                pass
            werte = ["%s.%s.%s" % (d[6:8], d[4:6], d[:4]) if len(d) == 8 else d, "%s:%s" % (z[:2], z[2:]),
                     r.get("CALL", ""), self._land(r.get("CALL", "")), r.get("BAND", ""), fr, r.get("RST_SENT", ""),
                     r.get("RST_RCVD", ""), ges, emp, r.get("NAME", ""), r.get("QTH", ""), r.get("CONTEST_ID", ""),
                     "✔" if (r.get("LOTW_QSL_RCVD") or "").upper() == "Y" else "", r.get("COMMENT", ""), ""]
            if such and such not in " ".join(werte).upper():
                continue
            zeilen.append((d + (r.get("TIME_ON", "") + "000000")[:6], werte, r))
        zeilen.sort(key=lambda x: x[0], reverse=True)
        tab.setRowCount(len(zeilen))
        for i, (schl, werte, r) in enumerate(zeilen):
            for c, w in enumerate(werte):
                it = Sortierbar(w)
                if c in (0, 1):
                    it.setData(Qt.UserRole, schl if c == 0 else schl[8:])
                elif c in (5, 8):
                    try:
                        it.setData(Qt.UserRole, float(w))
                    except ValueError:
                        pass
                if c == 0:
                    it.setData(Qt.UserRole + 1, cwk_logdatei.schluessel(r))
                if c in (1, 4, 6, 7, 8, 9, 13):
                    it.setTextAlignment(Qt.AlignCenter)
                if c == 2:
                    fahne = self._fahne(w)
                    if fahne is not None:
                        it.setIcon(fahne)
                elif c == S_KNOEPFE:
                    it.setFlags(Qt.ItemIsEnabled)
                    it.setToolTip(cwk_sprache.t("Bearbeiten: dieses QSO ändern. Löschen: dieses QSO aus dem Log nehmen.\n"
                                                "Vor jeder Änderung wird eine Sicherung der Log-Datei angelegt."))
                tab.setItem(i, c, it)
        tab.setSortingEnabled(True)
        tab.sortByColumn(0, Qt.DescendingOrder)
        self.wertung.setText(self.wertung_text())
        n = len(self.recs)
        self.anzahl.setText("%d von %d QSOs" % (len(zeilen), n) if such else "%d QSO%s" % (n, "" if n == 1 else "s"))

    def contest_qsos(self):
        """(Contest-Kennung, QSOs) des zuletzt gefahrenen Contests: gleiche Kennung, höchstens drei Tage vor dem
        jüngsten Contest-QSO – der Contest vom Vorjahr zählt nicht mit."""
        mit = [r for r in self.recs if r.get("CONTEST_ID") and len(r.get("QSO_DATE", "")) == 8]
        if not mit:
            return "", []
        letztes = max(mit, key=lambda r: r["QSO_DATE"] + (r.get("TIME_ON", "") + "000000")[:6])
        kennung = letztes["CONTEST_ID"]
        try:
            import datetime
            ende = datetime.datetime.strptime(letztes["QSO_DATE"], "%Y%m%d")
            ab = (ende - datetime.timedelta(days=3)).strftime("%Y%m%d")
        except ValueError:
            ab = ""
        return kennung, [r for r in mit if r["CONTEST_ID"] == kennung and r["QSO_DATE"] >= ab]

    def wertung_text(self):
        kennung, qsos = self.contest_qsos()
        if not qsos:
            return ""
        if kennung.upper() not in cwk_export.CONTEST_NR:
            # Punkte rechnet die Konsole nur nach den ARRL-Regeln – sonst nur die Zahl der QSOs
            n = len({((r.get("CALL") or "").upper(), (r.get("BAND") or "").lower()) for r in qsos})
            return "%s: %d QSO%s%s" % (kennung, n, "" if n == 1 else "s",
                                       " (%d doppelt)" % (len(qsos) - n) if len(qsos) > n else "")
        try:
            gewertet, dupes, punkte, multis, ergebnis = cwk_export.contest_wertung(qsos, self.d.cty)
        except Exception:
            return ""
        zahl = lambda x: ("%d" % x if x < 10000 else "{:,}".format(x).replace(",", "."))
        return "%s: %d QSO%s gewertet%s · %d Punkte × %d Multiplikator%s = %s" % (
            kennung, gewertet, "" if gewertet == 1 else "s", " (%d doppelt)" % dupes if dupes else "", punkte, multis,
            "" if multis == 1 else "en", zahl(ergebnis))

    def _markiert(self):
        zeilen = sorted({i.row() for i in self.tab.selectedIndexes()})
        return [(self.tab.item(z, 0).data(Qt.UserRole + 1), self.tab.item(z, 2).text()) for z in zeilen]

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Delete and self._markiert():
            self._loeschen()
        else:
            super().keyPressEvent(e)

    def _loeschen(self):
        wahl = self._markiert()
        if not wahl:
            QMessageBox.information(self, "Löschen", "Erst die QSOs in der Tabelle markieren, die gelöscht werden sollen.")
            return
        calls = ", ".join(c for _, c in wahl[:8]) + (" …" if len(wahl) > 8 else "")
        frage = ("%d markierte QSOs aus dem Log löschen?\n\n%s" % (len(wahl), calls) if len(wahl) > 1
                 else "Das QSO mit %s aus dem Log löschen?" % calls)
        if QMessageBox.question(self, "Löschen", frage + "\n\nVorher wird eine Sicherung der Log-Datei angelegt.",
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        try:
            n, gesichert = self.d.log_loeschen([k for k, _ in wahl])
        except OSError as ex:
            QMessageBox.warning(self, "Löschen", "Konnte das Log nicht ändern:\n%s" % ex)
            return
        self.d.status("%d QSO%s gelöscht. Sicherung: %s" % (n, "" if n == 1 else "s", gesichert), 15000)

    def _bearbeiten(self):
        wahl = self._markiert()
        if len(wahl) != 1:
            QMessageBox.information(self, "Bearbeiten", "Erst genau ein QSO in der Tabelle markieren.")
            return
        schl = wahl[0][0]
        rec = next((r for r in self.recs if cwk_logdatei.schluessel(r) == schl), None)
        if rec is None:
            return
        dlg = QsoDialog(rec, self)
        if dlg.exec_() != QDialog.Accepted:
            return
        neu = dlg.ergebnis()
        if neu == rec:
            return
        try:
            ok, gesichert, schon = self.d.log_aendern(schl, neu)
        except OSError as ex:
            QMessageBox.warning(self, "Bearbeiten", "Konnte das Log nicht ändern:\n%s" % ex)
            return
        if not ok:
            QMessageBox.warning(self, "Bearbeiten", "Das QSO steht nicht mehr so in der Log-Datei – bitte neu laden.")
            return
        self.d.status("QSO mit %s geändert. Sicherung: %s" % (neu.get("CALL", ""), gesichert), 15000)
        if schon:
            QMessageBox.information(self, "Bearbeiten", "Geändert. Das QSO war schon hochgeladen (%s) – dort steht noch der "
                                    "alte Eintrag. Wenn nötig, dort von Hand ändern.\n\nFür Export und Cabrillo gilt "
                                    "ab jetzt der neue Eintrag." % ", ".join(schon))


class QsoDialog(QDialog):
    """Ein QSO ändern: die Felder, die man sieht. Was der Dialog nicht zeigt, bleibt im Eintrag unverändert."""
    FELDER = [("CALL", "Rufzeichen"), ("QSO_DATE", "Datum (TT.MM.JJJJ)"), ("TIME_ON", "UTC (HH:MM)"), ("BAND", "Band"),
              ("FREQ", "Frequenz (MHz)"), ("RST_SENT", "RST gesendet"), ("RST_RCVD", "RST empfangen"),
              ("STX", "Gesendet (Nr oder Zone)"), ("SRX", "Empfangen (Nr, Staat oder Zone)"), ("NAME", "Name"), ("QTH", "QTH"),
              ("COMMENT", "Bemerkung")]

    def __init__(self, rec, eltern=None):
        super().__init__(eltern)
        self.rec = dict(rec)
        self.setWindowTitle("QSO bearbeiten – %s" % rec.get("CALL", ""))
        v = QVBoxLayout(self)
        form = QFormLayout()
        self.f = {}
        contest = bool(rec.get("CONTEST_ID") or rec.get("STX") or rec.get("STX_STRING") or rec.get("SRX")
                       or rec.get("SRX_STRING"))
        ges, emp = cwk_export.contest_austausch(rec)
        d, z = rec.get("QSO_DATE", ""), (rec.get("TIME_ON", "") + "000000")[:6]
        werte = {"QSO_DATE": "%s.%s.%s" % (d[6:8], d[4:6], d[:4]) if len(d) == 8 else d, "TIME_ON": "%s:%s" % (z[:2], z[2:4]),
                 "STX": ges, "SRX": emp}
        for k, name in self.FELDER:
            if k in ("STX", "SRX") and not contest:
                continue
            e = QLineEdit(werte.get(k, rec.get(k, "")))
            e.setMinimumWidth(260)
            self.f[k] = e
            form.addRow(name + ":", e)
        v.addLayout(form)
        self.contest = None
        if contest:
            # Contest ändern (z. B. wenn unter dem falschen Contest geloggt wurde): Auswahl oder eigene Kennung
            import cwk_contest
            self.contest = QComboBox()
            self.contest.setEditable(True)
            kennungen = [p["id"] for p in cwk_contest.PROFILE]
            alt = (rec.get("CONTEST_ID") or "").strip()
            if alt and alt not in kennungen:
                kennungen.insert(0, alt)
            self.contest.addItems(kennungen)
            self.contest.setCurrentText(alt)
            self.contest.setToolTip("Kennung wie im Cabrillo-Log (z. B. ARRL-10, RDXC). Ein QSO gehört in Export und "
                                    "Cabrillo zu dem Contest, der hier steht.")
            form.addRow("Contest:", self.contest)
        self.fehler = QLabel("")
        self.fehler.setStyleSheet("color: #c81e1e")
        v.addWidget(self.fehler)
        knoepfe = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        knoepfe.button(QDialogButtonBox.Save).setText("Speichern")
        knoepfe.button(QDialogButtonBox.Cancel).setText("Abbrechen")
        knoepfe.accepted.connect(self._pruefen)
        knoepfe.rejected.connect(self.reject)
        v.addWidget(knoepfe)
        if "SRX" in self.f and (not emp or emp == "099"):
            self.f["SRX"].setFocus()
            self.f["SRX"].selectAll()

    def _pruefen(self):
        try:
            self._neu = self._lesen()
        except ValueError as ex:
            self.fehler.setText(str(ex))
            return
        self.accept()

    def ergebnis(self):
        return self._neu

    def _lesen(self):
        r = dict(self.rec)
        t = {k: e.text().strip() for k, e in self.f.items()}
        call = t["CALL"].upper()
        if not re.fullmatch(r"[A-Z0-9/]{3,}", call):
            raise ValueError("Rufzeichen fehlt oder enthält ungültige Zeichen.")
        r["CALL"] = call
        try:
            datum = datetime.datetime.strptime(t["QSO_DATE"], "%d.%m.%Y").strftime("%Y%m%d")
        except ValueError:
            raise ValueError("Datum bitte als TT.MM.JJJJ, z. B. 12.12.2026.")
        alt_d = r.get("QSO_DATE", "")
        r["QSO_DATE"] = datum
        if r.get("QSO_DATE_OFF") == alt_d:
            r["QSO_DATE_OFF"] = datum
        m = re.fullmatch(r"(\d{1,2}):?(\d{2})", t["TIME_ON"])
        if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
            raise ValueError("Uhrzeit (UTC) bitte als HH:MM, z. B. 07:05.")
        hhmm = "%02d%02d" % (int(m.group(1)), int(m.group(2)))
        alt_t = r.get("TIME_ON", "")
        if hhmm != (alt_t + "0000")[:4]:
            neu_t = hhmm + ("00" if len(alt_t) == 6 else "")
            if r.get("TIME_OFF") == alt_t:
                r["TIME_OFF"] = neu_t
            r["TIME_ON"] = neu_t
        if t["FREQ"]:
            try:
                fr = float(t["FREQ"].replace(",", "."))
            except ValueError:
                raise ValueError("Frequenz bitte in MHz, z. B. 28.0245.")
            if t["FREQ"].replace(",", ".") != self.rec.get("FREQ", ""):
                r["FREQ"] = ("%.6f" % fr).rstrip("0").rstrip(".") if fr else ""
        else:
            r.pop("FREQ", None)
        for k in ("BAND", "RST_SENT", "RST_RCVD", "NAME", "QTH", "COMMENT"):
            w = t[k].lower() if k == "BAND" else (t[k].upper() if k.startswith("RST") else t[k])
            if w:
                r[k] = w
            else:
                r.pop(k, None)
        if self.contest is not None:
            import cwk_contest
            kennung = cwk_contest.frei_kennung(self.contest.currentText())
            if kennung:
                r["CONTEST_ID"] = kennung
            else:
                r.pop("CONTEST_ID", None)
        if "STX" in t:
            zone = not self.rec.get("STX") and bool(self.rec.get("STX_STRING"))    # Contest mit Zone (9A DX …)
            if t["STX"]:
                if not t["STX"].isdigit():
                    raise ValueError("Gesendet bitte als Zahl, z. B. 1 oder 001 (Zone: 28).")
                if zone:
                    r["STX_STRING"] = str(int(t["STX"]))
                else:
                    r["STX"] = str(int(t["STX"]))
            else:
                r.pop("STX", None)
                r.pop("STX_STRING", None)
        if "SRX" in t:
            e = t["SRX"].upper()
            r.pop("SRX", None)
            r.pop("SRX_STRING", None)
            if e.isdigit():
                r["SRX"] = str(int(e))
            elif e:
                if not re.fullmatch(r"[A-Z0-9]{1,6}", e):
                    raise ValueError("Empfangen: eine Nummer (z. B. 033), ein Staat/Provinz (z. B. PA) oder ein "
                                     "Bezirk (z. B. ZG).")
                r["SRX_STRING"] = e
        return r

