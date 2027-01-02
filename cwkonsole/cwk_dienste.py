# -*- coding: utf-8 -*-
"""Log-Dienste der CW-Konsole: Export (ADIF, ADIF-XML, Cabrillo, CSV), Upload (LoTW über TQSL, DCL, eQSL,
Club Log, QRZ.com) und Cloudlog/Wavelog – nach dem Vorbild von WSJT-X DX Expedition.

Die Fenster und Abläufe (cwk_export, cwk_upload, cwk_lotw, cwk_qrzlog, cwk_cloudlog) erwarten ein Objekt mit
Einstellungen, eigenem Rufzeichen, Log-Pfad und einigen Rückrufen. Dieses Objekt ist „Dienste“."""
import os

from PyQt5.QtCore import QObject, pyqtSignal

import cwk_cloudlog
import cwk_cty
import cwk_einst
import cwk_export
import cwk_log
import cwk_logdatei
import cwk_lotw
import cwk_qrzlog
import cwk_upload


class Dienste(QObject):
    neues_qso = pyqtSignal(dict)            # ein QSO ist neu ins Log gekommen
    log_geaendert = pyqtSignal()            # das Log hat sich geändert (neu, gelöscht, Bestätigungen geholt)

    def __init__(self, einst, fenster, logfunk=print):
        super().__init__(fenster)
        self.E = einst
        self.fenster = fenster
        self.log = logfunk
        self.cty = cwk_cty.laden()
        self.karte = None
        self._letztes_qso = None
        self.logbuch = self                 # nach neuen LoTW-Bestätigungen wird logbuch.laden() gerufen
        self._vorbelegen()
        self.qrz = cwk_qrzlog.QrzLogbuch(einst, self.my_call, logfunk)
        self.qrz.meldung.connect(lambda t: self.status(t, 8000))
        self.qrz.neues_qso.connect(self._neu)
        self.qrz.beobachten(self.log_pfad)
        self.cloudlog = cwk_cloudlog.Cloudlog(einst, logfunk)
        self.upload = cwk_upload.Upload(self)
        self.upload.geaendert.connect(self.log_geaendert.emit)
        self.lotw_auto = cwk_lotw.LotwAuto(self)

    def _vorbelegen(self):
        """Beim ersten Mal: Pfad zu TQSL, Standort in TQSL und die Auswahl der Dienste aus WSJT-X DX Expedition
        übernehmen. Dort wird nur gelesen; Kennwörter und Schlüssel werden nicht übernommen."""
        if "Upload" in self.E.m or "UploadAktiv" in self.E.m:
            return
        import json
        basis = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/.local/share")
        try:
            with open(os.path.join(basis, "WSJT-X DX Expedition", "DX-Expedition.json"), encoding="utf-8") as f:
                fremd = json.load(f)
            lotw = (fremd.get("Upload") or {}).get("lotw") or {}
            ziel = self.E.m.setdefault("Upload", {}).setdefault("lotw", {})
            for k in ("TQSL", "Ort"):
                if isinstance(lotw.get(k), str) and lotw[k]:
                    ziel[k] = lotw[k]
            aktiv = fremd.get("UploadAktiv")
            if isinstance(aktiv, list):
                self.E.m["UploadAktiv"] = [k for k in aktiv if k in ("lotw", "dcl", "eqsl", "clublog", "qrz")]
        except (OSError, ValueError, AttributeError):
            pass

    # ---- was die Fenster brauchen ----
    @property
    def my_call(self):
        return (self.E.get("MeinRufzeichen", "") or "").upper()

    @property
    def my_grid(self):
        return self.E.get("MeinLocator", "") or ""

    @property
    def my_name(self):
        return self.E.get("MeinName", "") or ""

    @property
    def log_pfad(self):
        return self.E.get("LogDatei", "") or cwk_einst.log_vorgabe()

    def status(self, text, ms=8000):
        try:
            self.fenster.statusBar().showMessage(text, ms)
        except Exception:
            pass

    def laden(self):
        self.log_geaendert.emit()

    def einstellungen_neu(self):
        """Rufzeichen oder Log-Datei wurden in den Einstellungen geändert."""
        self.qrz.rufzeichen = self.my_call
        if self.qrz.pfad != self.log_pfad:
            self.qrz.beobachten(self.log_pfad)
        self.log_geaendert.emit()

    def _neu(self, rec):
        self._letztes_qso = rec
        try:
            self.cloudlog.senden(rec)
        except Exception as ex:
            self.log("Cloudlog: %s" % ex)
        self.neues_qso.emit(rec)
        self.log_geaendert.emit()

    # ---- Fenster ----
    def qrz_dialog(self):
        cwk_qrzlog.QrzDialog(self.qrz, self.fenster).exec_()

    def export_dialog(self):
        cwk_export.ExportDialog(self, self.log_pfad).exec_()

    def upload_dialog(self):
        cwk_upload.UploadDialog(self, self.upload).exec_()
        self.log_geaendert.emit()

    # ---- Einträge löschen ----
    def _offsets(self):
        """Wie weit die Dienste (QRZ.com, LoTW, …) die Log-Datei schon gelesen haben – Byte-Positionen."""
        m = self.E.m
        offs = {}
        q = m.get("QRZ", {})
        for k in ("Offset", "ExportOffset"):
            if k in q:
                offs["QRZ." + k] = q[k]
        for dienst, c in m.get("Upload", {}).items():
            if "ExportOffset" in c:
                offs["Upload.%s" % dienst] = c["ExportOffset"]
        for dienst, o in self.upload.vorgemerkt.items():
            offs["Vorgemerkt.%s" % dienst] = o
        return offs

    def _offsets_zurueck(self, neu):
        m = self.E.m
        for name, o in neu.items():
            art, k = name.split(".", 1)
            if art == "QRZ":
                m["QRZ"][k] = o
            elif art == "Upload":
                m["Upload"][k]["ExportOffset"] = o
            else:
                self.upload.vorgemerkt[k] = o
        self.E.speichern()

    def log_aendern(self, schl, neu):
        """Ein QSO in der Log-Datei ändern (vorher Sicherung; die Zähler der Dienste werden angepasst).
        Rückgabe: (geändert?, Sicherungsdatei, schon hochgeladen zu [Dienste])."""
        pfad = self.log_pfad
        if not pfad or not os.path.isfile(pfad):
            return False, "", []
        offs = self._offsets()
        # schon hochgeladen? (das QSO liegt vor der Stelle, bis zu der ein Dienst gelesen hat)
        try:
            with open(pfad, "rb") as f:
                roh = f.read()
            text = roh.decode("utf-8", errors="replace")
            ende = None
            pos = 0
            for m in cwk_logdatei.EOR.finditer(text):
                recs = list(cwk_log.adif_records(text[pos:m.end()]))
                if recs and cwk_logdatei.schluessel(recs[-1]) == schl:
                    ende = len(text[:m.end()].encode("utf-8"))
                    break
                pos = m.end()
            namen = {"lotw": "LoTW", "dcl": "DCL", "eqsl": "eQSL", "clublog": "Club Log", "qrz": "QRZ.com", "cloudlog": "Cloudlog"}
            schon = sorted({"QRZ.com" if n.startswith("QRZ.") else namen.get(n.split(".", 1)[1], n.split(".", 1)[1])
                            for n, o in offs.items()
                            if ende is not None and o is not None and int(o) >= ende and not n.startswith("Vorgemerkt")})
        except (OSError, ValueError):
            schon = []
        ok, gesichert, neu_offs = cwk_logdatei.aendern(pfad, schl, neu, os.path.join(cwk_einst.ORDNER, "Log-Sicherungen"), offs)
        if not ok:
            return False, "", []
        self._offsets_zurueck(neu_offs)
        self.log("Logbuch: QSO mit %s geändert, Sicherung: %s" % (neu.get("CALL", ""), gesichert))
        self.log_geaendert.emit()
        return True, gesichert, schon

    def log_loeschen(self, keys):
        """QSOs aus der Log-Datei löschen (vorher Sicherung; die Zähler der Dienste werden angepasst).
        Rückgabe: (Anzahl gelöscht, Sicherungsdatei)."""
        pfad = self.log_pfad
        if not pfad or not os.path.isfile(pfad):
            return 0, ""
        offs = self._offsets()
        n, gesichert, neu = cwk_logdatei.loeschen(pfad, set(keys), os.path.join(cwk_einst.ORDNER, "Log-Sicherungen"), offs)
        if not n:
            return 0, ""
        self._offsets_zurueck(neu)
        self.log("Logbuch: %d QSOs gelöscht, Sicherung: %s" % (n, gesichert))
        self.log_geaendert.emit()
        return n, gesichert
