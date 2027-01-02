# -*- coding: utf-8 -*-
"""Upload neuer QSOs ins QRZ.com-Logbuch (Logbook API, https://logbook.qrz.com/api).

Beobachtet das ADIF-Log (cw_log.adi). Jedes neu angehängte QSO wird mit
ACTION=INSERT hochgeladen. Doppelte QSOs lehnt QRZ.com selbst ab; das zählt als
"schon vorhanden". Die API braucht bei QRZ.com ein Abo ab Stufe XML.

Kommt ein QSO nicht an, weil QRZ.com nicht erreichbar ist oder den Schlüssel ablehnt,
wird es vorgemerkt (Einstellungen, „Wartend“) und später von selbst nachgeholt – auch
nach einem Neustart. Lehnt QRZ.com ein QSO wegen seines Inhalts ab, wird es nicht
wiederholt; der Grund steht in der Statuszeile und im Protokoll.
"""
import base64
import os
import queue
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from PyQt5.QtCore import QObject, QTimer, pyqtSignal
from PyQt5.QtCore import QUrl
from PyQt5.QtGui import QDesktopServices
from PyQt5.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QFrame, QHBoxLayout,
                             QLabel, QLineEdit, QMessageBox, QPushButton, QVBoxLayout)

import cwk_log as dxm_log

API_URL = os.environ.get("DXM_QRZ_URL", "https://logbook.qrz.com/api")
VERSION = "CW-Konsole/1.0"
NACHHOLEN_S = 60.0          # so oft wird versucht, vorgemerkte QSOs nachzuholen
NETZ_PAUSE_S = 60.0         # nach einem Verbindungsfehler: so lange kein neuer Versuch
WARTEND_MAX = 3000          # mehr QSOs werden nicht vorgemerkt (dann hilft „Ganzes Log jetzt hochladen“)
ABGELEHNT = "QRZ.com nimmt den Schlüssel nicht an – Schlüssel falsch oder kein Abo ab Stufe XML"


# ---------- API-Schlüssel geschützt speichern (Windows DPAPI) ----------
# Der Schlüssel gibt vollen Zugriff aufs Logbuch. Unter Windows wird er mit
# CryptProtectData verschlüsselt: nur dein Windows-Benutzer auf diesem PC kann ihn lesen.
def _dpapi(daten, schuetzen):
    import ctypes
    from ctypes import wintypes

    class BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    buf = ctypes.create_string_buffer(daten, len(daten))
    ein = BLOB(len(daten), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    aus = BLOB()
    crypt = ctypes.windll.crypt32
    if schuetzen:
        ok = crypt.CryptProtectData(ctypes.byref(ein), "CW-Konsole QRZ-Logbuch", None, None, None, 0x01, ctypes.byref(aus))
    else:
        ok = crypt.CryptUnprotectData(ctypes.byref(ein), None, None, None, None, 0x01, ctypes.byref(aus))
    if not ok:
        raise OSError("DPAPI")
    try:
        return ctypes.string_at(aus.pbData, aus.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(aus.pbData)


def schluessel_speichern(cfg, key):
    cfg.pop("Key", None)
    cfg.pop("KeyGeschuetzt", None)
    if not key:
        return
    if os.name == "nt":
        try:
            cfg["KeyGeschuetzt"] = base64.b64encode(_dpapi(key.encode("utf-8"), True)).decode("ascii")
            return
        except Exception:
            pass
    cfg["Key"] = key          # nur falls Windows-Schutz nicht verfügbar


def schluessel_lesen(cfg):
    if cfg.get("KeyGeschuetzt") and os.name == "nt":
        try:
            return _dpapi(base64.b64decode(cfg["KeyGeschuetzt"]), False).decode("utf-8")
        except Exception:
            return ""
    return cfg.get("Key", "")


ZUSATZ_QRZ = ("/QRPP", "/QRP", "/MM", "/AM", "/P", "/M", "/A")


def eigenes_rufzeichen(rec, alle=True):
    """QRZ.com nimmt nur QSOs an, deren Stationsrufzeichen zum Logbuch passt (DN9REH, nicht
    DN9REH/QRP). Zusätze hinten werden für den Upload abgeschnitten; alle=False: nur /QRP(P),
    das kein amtlicher Zusatz ist (für LoTW, eQSL, Club Log, DCL)."""
    rec = dict(rec)
    weg = ZUSATZ_QRZ if alle else ("/QRPP", "/QRP")
    for k in ("STATION_CALLSIGN", "OPERATOR", "MY_CALL"):
        v = str(rec.get(k, "") or "").upper()
        for z in weg:
            if v.endswith(z):
                v = v[:-len(z)]
                break
        if v:
            rec[k] = v
    return rec


def adif_text(rec):
    """ADIF-Datensatz (dict) wieder als Text, ein QSO mit <eor>."""
    teile = []
    for k, v in rec.items():
        v = str(v)
        teile.append("<%s:%d>%s" % (k.lower(), len(v), v))
    return "".join(teile) + "<eor>"


def antwort_lesen(text):
    """QRZ antwortet mit name=wert&name=wert …"""
    d = {}
    for teil in text.strip().split("&"):
        if "=" in teil:
            k, v = teil.split("=", 1)
            d[k.strip().upper()] = urllib.parse.unquote_plus(v)
    return d


class QrzLogbuch(QObject):
    meldung = pyqtSignal(str)          # Text für die Statuszeile
    fertig = pyqtSignal(int, int, int)  # neu, schon vorhanden, Fehler (nach "ganzes Log")
    neues_qso = pyqtSignal(dict)        # neuer Datensatz im Log (für Gearbeitet-Status)
    _auto_ergebnis = pyqtSignal(str, str)   # ADIF-Text eines automatisch geschickten QSOs, "ok" / "weg" / "warten"

    def __init__(self, einstellungen, rufzeichen, logfunk):
        super().__init__()
        self.E = einstellungen
        self.rufzeichen = rufzeichen or ""
        self.log = logfunk
        self.pfad = ""
        self.q = queue.Queue()
        self._unterwegs = 0                 # automatische Uploads, die noch im Arbeits-Thread stecken
        self._t_nachholen = time.time()     # letzter Versuch, Vorgemerktes nachzuholen
        self._netz_weg_bis = 0.0            # nach einem Verbindungsfehler: bis dahin nicht noch einmal versuchen
        self._auto_ergebnis.connect(self._auto_fertig)
        threading.Thread(target=self._arbeiter, daemon=True).start()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._log_pruefen)
        self.timer.start(5000)

    # ---------- Einstellungen ----------
    @property
    def cfg(self):
        return self.E.m.setdefault("QRZ", {})

    def schluessel(self):
        if not hasattr(self, "_key"):
            self._key = schluessel_lesen(self.cfg).strip()
            if self.cfg.get("KeyGeschuetzt") and not self._key:
                self.log("QRZ.com: gespeicherter API-Schlüssel konnte nicht entschlüsselt werden, bitte neu eintragen.")
        return self._key

    def schluessel_setzen(self, key):
        self._key = key.strip()
        schluessel_speichern(self.cfg, self._key)

    def automatisch(self):
        return bool(self.cfg.get("Auto")) and bool(self.schluessel())

    def beobachten(self, pfad):
        """Log-Datei festlegen. Beim ersten Mal wird nur ab dem jetzigen Ende hochgeladen."""
        self.pfad = pfad or ""
        if not self.pfad:
            return
        if self.cfg.get("Datei") != self.pfad or "Offset" not in self.cfg:
            self.cfg["Datei"] = self.pfad
            self.cfg["Offset"] = os.path.getsize(self.pfad) if os.path.isfile(self.pfad) else 0
            self.E.speichern()

    def _amateurfunk(self, recs):
        """Ohne CB-Funk (11 m) und ohne QSOs mit einem anderen eigenen Rufzeichen (z. B. CB-Rufzeichen)."""
        return [r for r in recs if dxm_log.amateurfunk(r, self.rufzeichen)]

    # ---------- Vorgemerkte QSOs (noch nicht bei QRZ.com angekommen) ----------
    def wartend(self):
        return len(self.cfg.get("Wartend") or [])

    def _auto_senden(self, rec, text=None):
        """text: der vorgemerkte ADIF-Text, wenn das QSO nachgeholt wird (unter ihm steht es in „Wartend“)."""
        self._unterwegs += 1
        self.q.put(("insert", rec, text))

    def _auto_fertig(self, text, wie):
        """Ergebnis eines automatischen Uploads (läuft im Fenster-Thread): vormerken oder aus der Vormerkung nehmen."""
        self._unterwegs = max(0, self._unterwegs - 1)
        w = self.cfg.setdefault("Wartend", [])
        if wie == "warten":
            if text not in w and len(w) < WARTEND_MAX:
                w.append(text)
                self.E.speichern()
        elif text in w:
            w.remove(text)
            self.E.speichern()

    def _nachholen(self):
        """Vorgemerkte QSOs noch einmal schicken – höchstens einmal je Minute und nur, wenn gerade nichts läuft."""
        w = self.cfg.get("Wartend") or []
        if not w or not self.automatisch() or self._unterwegs > 0:
            return
        jetzt = time.time()
        if jetzt - self._t_nachholen < NACHHOLEN_S or jetzt < self._netz_weg_bis:
            return
        self._t_nachholen = jetzt
        for text in list(w)[:25]:
            recs = list(dxm_log.adif_records(text))
            if recs:
                self._auto_senden(recs[0], text)
            else:
                w.remove(text)

    # ---------- Log beobachten ----------
    def _log_pruefen(self):
        self._nachholen()
        if not self.pfad or not os.path.isfile(self.pfad):
            return
        groesse = os.path.getsize(self.pfad)
        alt = int(self.cfg.get("Offset", groesse))
        if groesse == alt:
            return
        if groesse < alt:            # Log gelöscht oder neu angelegt
            alt = 0
        try:
            with open(self.pfad, "rb") as f:
                f.seek(alt)
                roh = f.read()
        except OSError:
            return
        text = roh.decode("utf-8", errors="replace")
        ende = text.lower().rfind("<eor>")
        if ende < 0:                 # Datensatz noch nicht fertig geschrieben
            return
        fertig_text = text[:ende + 5]
        self.cfg["Offset"] = alt + len(fertig_text.encode("utf-8"))
        self.E.speichern()
        for rec in dxm_log.adif_records(fertig_text):
            self.neues_qso.emit(rec)
            if self.automatisch() and dxm_log.amateurfunk(rec, self.rufzeichen):
                self._auto_senden(rec)

    # ---------- Aufträge ----------
    def pruefen(self, key, rueckruf):
        self.q.put(("status", key, rueckruf))

    def ganzes_log(self):
        if not self.pfad or not os.path.isfile(self.pfad):
            self.meldung.emit("QRZ.com: kein Log gefunden.")
            return 0
        with open(self.pfad, encoding="utf-8", errors="replace") as f:
            recs = self._amateurfunk(dxm_log.adif_records(f.read()))
        self.q.put(("alle", recs, None))
        return len(recs)

    # ---------- ADIF-Datei für den kostenlosen Import bei QRZ.com ----------
    def export_bereit(self):
        """(Anzahl aller QSOs, Anzahl seit dem letzten Export)"""
        if not self.pfad or not os.path.isfile(self.pfad):
            return 0, 0
        with open(self.pfad, "rb") as f:
            roh = f.read()
        alle = len(self._amateurfunk(dxm_log.adif_records(roh.decode("utf-8", errors="replace"))))
        ab = int(self.cfg.get("ExportOffset", 0))
        if ab > len(roh):
            ab = 0
        neu = len(self._amateurfunk(dxm_log.adif_records(roh[ab:].decode("utf-8", errors="replace")))) if ab else alle
        return alle, neu

    def exportieren(self, ziel, nur_neue):
        with open(self.pfad, "rb") as f:
            roh = f.read()
        ab = int(self.cfg.get("ExportOffset", 0)) if nur_neue else 0
        if ab > len(roh):
            ab = 0
        text = roh[ab:].decode("utf-8", errors="replace")
        if ab == 0:
            i = text.lower().find("<eoh>")
            if i >= 0:
                text = text[i + 5:]
        recs = self._amateurfunk(dxm_log.adif_records(text))
        kopf = "CW-Konsole ADIF Export für QRZ.com\n<adif_ver:5>3.1.4 <programid:20>CW-Konsole <eoh>\n"
        with open(ziel, "w", encoding="utf-8", newline="\n") as f:
            f.write(kopf)
            for r in recs:
                f.write(adif_text(eigenes_rufzeichen(r)) + "\n")
        self.cfg["ExportOffset"] = len(roh)
        self.E.speichern()
        return len(recs)

    # ---------- Upload-Knopf: Datei vorbereiten, Hochladen macht Dietmar selbst ----------
    def upload_datei(self):
        desktop = os.path.join(os.path.expanduser("~"), "Desktop")
        return os.path.join(desktop if os.path.isdir(desktop) else os.path.expanduser("~"), "CW_QRZ_Upload.adi")

    def offen(self):
        """Anzahl QSOs, die noch nicht zu QRZ.com gegeben wurden."""
        return self.export_bereit()[1]

    def upload_vorbereiten(self):
        """Schreibt die noch offenen QSOs nach QRZ_Upload.adi. Der Zähler wird erst
        mit upload_erledigt() weitergesetzt, damit nichts verloren geht."""
        ziel = self.upload_datei()
        alt = self.cfg.get("ExportOffset")
        n = self.exportieren(ziel, True)
        self._vorgemerkt = self.cfg["ExportOffset"]
        if alt is None:
            self.cfg.pop("ExportOffset", None)
        else:
            self.cfg["ExportOffset"] = alt
        self.E.speichern()
        return ziel, n

    def upload_erledigt(self):
        if getattr(self, "_vorgemerkt", None) is not None:
            self.cfg["ExportOffset"] = self._vorgemerkt
            self._vorgemerkt = None
            self.E.speichern()

    # ---------- Arbeits-Thread ----------
    def _post(self, daten, key=None):
        daten = dict(daten)
        daten["KEY"] = key or self.schluessel()
        body = urllib.parse.urlencode(daten).encode("utf-8")
        ua = "%s (%s)" % (VERSION, self.rufzeichen) if self.rufzeichen else VERSION
        req = urllib.request.Request(API_URL, data=body, headers={
            "User-Agent": ua, "Content-Type": "application/x-www-form-urlencoded"})
        with urllib.request.urlopen(req, timeout=20) as r:
            return antwort_lesen(r.read().decode("utf-8", errors="replace"))

    def _ohne_schluessel(self, text, key=None):
        """QRZ.com wiederholt in manchen Antworten den Schlüssel – er gehört in keine Meldung und kein Protokoll."""
        text = str(text)
        for k in (key, getattr(self, "_key", "")):
            k = (k or "").strip()
            if len(k) >= 4:
                text = text.replace(k, "…").replace(k.replace("-", ""), "…")
        return text

    @staticmethod
    def _schluessel_abgelehnt(a):
        grund = (a.get("REASON", "") or "").lower()
        return a.get("RESULT") == "AUTH" or "invalid api key" in grund or "api key" in grund and "invalid" in grund

    def _insert(self, rec):
        """Gibt 'neu', 'doppelt', 'schluessel' (QRZ.com nimmt den Schlüssel nicht an) oder eine Fehlermeldung zurück."""
        a = self._post({"ACTION": "INSERT", "ADIF": adif_text(eigenes_rufzeichen(rec))})
        if a.get("RESULT") in ("OK", "REPLACE"):
            return "neu"
        grund = a.get("REASON", "") or a.get("RESULT", "") or "keine Antwort"
        if "duplicate" in grund.lower():
            return "doppelt"
        if self._schluessel_abgelehnt(a):
            return "schluessel"
        return self._ohne_schluessel(grund)

    def _arbeiter(self):
        while True:
            art, daten, rueckruf = self.q.get()
            try:
                if art == "status":
                    a = self._post({"ACTION": "STATUS"}, key=daten)
                    if a.get("RESULT") == "OK":
                        txt = "Schlüssel gültig. Logbuch %s mit %s QSOs." % (a.get("CALLSIGN", "?"), a.get("COUNT", "?"))
                        ok = True
                    elif self._schluessel_abgelehnt(a):
                        ok, txt = False, ABGELEHNT + "."
                    else:
                        ok, txt = False, "QRZ.com meldet: %s" % self._ohne_schluessel(
                            a.get("REASON") or a.get("RESULT") or "keine Antwort", daten)
                    try:
                        rueckruf(ok, txt)
                    except RuntimeError:
                        pass
                elif art == "insert":
                    call = daten.get("CALL", "?")
                    roh = rueckruf if isinstance(rueckruf, str) else adif_text(daten)
                    if time.time() < self._netz_weg_bis:       # eben erst nicht erreichbar: nicht jedes QSO einzeln warten lassen
                        self._auto_ergebnis.emit(roh, "warten")
                        continue
                    try:
                        erg = self._insert(daten)
                    except (urllib.error.URLError, OSError, ValueError) as e:
                        self._netz_weg_bis = time.time() + NETZ_PAUSE_S
                        txt = "QRZ.com nicht erreichbar (%s) – QSO mit %s wird nachgeholt." % (getattr(e, "reason", e), call)
                        self.log(txt)
                        self.meldung.emit(txt)
                        self._auto_ergebnis.emit(roh, "warten")
                        continue
                    wie = "ok"
                    if erg == "neu":
                        txt = "QRZ.com: QSO mit %s hochgeladen." % call
                    elif erg == "doppelt":
                        txt = "QRZ.com: QSO mit %s war schon im Logbuch." % call
                    elif erg == "schluessel":
                        wie = "warten"
                        txt = "QRZ.com: QSO mit %s noch nicht hochgeladen – %s. Es wird nachgeholt." % (call, ABGELEHNT)
                    else:
                        wie = "weg"
                        txt = "QRZ.com: QSO mit %s nicht hochgeladen (%s)." % (call, erg)
                    self.log(txt)
                    self.meldung.emit(txt)
                    self._auto_ergebnis.emit(roh, wie)
                elif art == "alle":
                    neu = dop = fehl = 0
                    for i, rec in enumerate(daten, 1):
                        erg = self._insert(rec)
                        if erg == "neu":
                            neu += 1
                        elif erg == "doppelt":
                            dop += 1
                        else:
                            fehl += 1
                            self.log("QRZ.com: %s nicht hochgeladen (%s)" % (rec.get("CALL", "?"),
                                                                              ABGELEHNT if erg == "schluessel" else erg))
                            if erg == "schluessel" or "access" in erg.lower():
                                fehl += len(daten) - i
                                break
                        if i % 10 == 0:
                            self.meldung.emit("QRZ.com: %d von %d übertragen …" % (i, len(daten)))
                        time.sleep(0.3)
                    txt = "QRZ.com: %d neu, %d schon vorhanden, %d Fehler." % (neu, dop, fehl)
                    self.log(txt)
                    self.meldung.emit(txt)
                    self.fertig.emit(neu, dop, fehl)
            except (urllib.error.URLError, OSError, ValueError) as e:
                txt = "QRZ.com nicht erreichbar (%s)." % getattr(e, "reason", e)
                self.log(txt)
                try:
                    if callable(rueckruf):
                        rueckruf(False, txt)
                    else:
                        self.meldung.emit(txt)
                except RuntimeError:     # Dialog schon geschlossen
                    pass
            except Exception as e:       # nie den Arbeits-Thread verlieren
                self.log("QRZ.com: Fehler %s" % e)
                if art == "insert":
                    self._auto_ergebnis.emit("", "ok")      # nur den Zähler der laufenden Uploads zurücknehmen


class QrzDialog(QDialog):
    _antwort = pyqtSignal(bool, str)

    def __init__(self, qrz, parent=None):
        super().__init__(parent)
        self.qrz = qrz
        self.setWindowTitle("QRZ.com-Logbuch")
        self.setMinimumWidth(560)
        lay = QVBoxLayout(self)
        info = QLabel("<b>Mit Abo:</b> Neue QSOs aus deinem Log werden automatisch in dein<br>"
                      "QRZ.com-Logbuch übertragen. QRZ.com erlaubt das nur mit einem<br>"
                      "kostenpflichtigen Abo ab Stufe XML.")
        lay.addWidget(info)
        form = QFormLayout()
        zeile = QHBoxLayout()
        self.key = QLineEdit(qrz.schluessel())
        self.key.setEchoMode(QLineEdit.Password)
        self.key.setPlaceholderText("XXXX-XXXX-XXXX-XXXX")
        zeigen = QPushButton("Zeigen")
        zeigen.setCheckable(True)
        zeigen.toggled.connect(lambda an: self.key.setEchoMode(QLineEdit.Normal if an else QLineEdit.Password))
        zeile.addWidget(self.key)
        zeile.addWidget(zeigen)
        form.addRow("API-Schlüssel:", zeile)
        hinweis = QLabel("Zu finden bei QRZ.com unter My Logbook → Settings.\n"
                         "Der Schlüssel erlaubt vollen Zugriff auf dein Logbuch,\n"
                         "behandle ihn wie ein Passwort.")
        hinweis.setStyleSheet("color: gray")
        form.addRow("", hinweis)
        self.auto = QCheckBox("Neue QSOs automatisch hochladen")
        self.auto.setChecked(bool(qrz.cfg.get("Auto")))
        form.addRow("", self.auto)
        lay.addLayout(form)
        knoepfe = QHBoxLayout()
        self.pruef = QPushButton("Schlüssel prüfen")
        self.pruef.clicked.connect(self._pruefen)
        self.alle = QPushButton("Ganzes Log jetzt hochladen")
        self.alle.setToolTip("Lädt alle QSOs aus %s hoch. Was schon bei QRZ.com ist, wird übersprungen." %
                             (qrz.pfad or "dem Log"))
        self.alle.clicked.connect(self._alle)
        knoepfe.addWidget(self.pruef)
        knoepfe.addWidget(self.alle)
        knoepfe.addStretch()
        lay.addLayout(knoepfe)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        lay.addWidget(self.status)
        if qrz.wartend():
            self.status.setText("%d QSO%s noch nicht bei QRZ.com angekommen – %s von selbst nachgeholt, sobald "
                                "QRZ.com erreichbar ist und den Schlüssel annimmt." % (
                                    qrz.wartend(), "" if qrz.wartend() == 1 else "s",
                                    "es wird" if qrz.wartend() == 1 else "sie werden"))
        # Ohne Abo: ADIF-Datei für den kostenlosen Import auf der QRZ.com-Seite
        linie = QFrame()
        linie.setFrameShape(QFrame.HLine)
        linie.setFrameShadow(QFrame.Sunken)
        lay.addWidget(linie)
        ohne = QLabel("<b>Ohne Abo (kostenlos):</b> ADIF-Datei erstellen und bei QRZ.com<br>"
                      "im Logbuch unter Settings → ADIF Import hochladen.")
        lay.addWidget(ohne)
        zeile2 = QHBoxLayout()
        alle, neu = qrz.export_bereit()
        self.nur_neue = QCheckBox("Nur QSOs seit dem letzten Export (%d)" % neu if "ExportOffset" in qrz.cfg
                                  else "Nur QSOs seit dem letzten Export")
        self.nur_neue.setChecked("ExportOffset" in qrz.cfg)
        self.nur_neue.setEnabled("ExportOffset" in qrz.cfg)
        self.nur_neue.setToolTip("Beim ersten Mal werden alle %d QSOs aus dem Log exportiert." % alle)
        exp = QPushButton("ADIF-Datei erstellen …")
        exp.clicked.connect(self._exportieren)
        seite = QPushButton("QRZ-Logbuch öffnen")
        seite.setToolTip("Öffnet https://logbook.qrz.com im Browser")
        seite.clicked.connect(lambda: QDesktopServices.openUrl(QUrl("https://logbook.qrz.com/")))
        zeile2.addWidget(exp)
        zeile2.addWidget(seite)
        zeile2.addStretch()
        lay.addWidget(self.nur_neue)
        lay.addLayout(zeile2)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Cancel).setText("Abbrechen")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self._antwort.connect(self._zeigen)
        self.setMinimumWidth(lay.sizeHint().width())

    def _key(self):
        return self.key.text().strip().replace(" ", "")

    def _zeigen(self, ok, txt):
        self.status.setStyleSheet("color: #008000" if ok else "color: #c00000")
        self.status.setText(txt)
        self.pruef.setEnabled(True)

    def _pruefen(self):
        if not self._key():
            self._zeigen(False, "Bitte zuerst den API-Schlüssel eintragen.")
            return
        self.pruef.setEnabled(False)
        self.status.setStyleSheet("")
        self.status.setText("Frage QRZ.com …")
        self.qrz.pruefen(self._key(), lambda ok, txt: self._antwort.emit(ok, txt))

    def _speichern(self):
        self.qrz.schluessel_setzen(self._key())
        self.qrz.cfg["Auto"] = self.auto.isChecked()
        self.qrz.E.speichern()

    def _alle(self):
        if not self._key():
            self._zeigen(False, "Bitte zuerst den API-Schlüssel eintragen.")
            return
        self._speichern()
        n = self.qrz.ganzes_log()
        if n:
            self.status.setStyleSheet("")
            self.status.setText("%d QSOs werden im Hintergrund übertragen. Den Fortschritt siehst du unten in der "
                                "Statuszeile." % n)

    def _exportieren(self):
        if not self.qrz.pfad or not os.path.isfile(self.qrz.pfad):
            self._zeigen(False, "Kein Log gefunden (cw_log.adi).")
            return
        desktop = os.path.join(os.path.expanduser("~"), "Desktop")
        vorschlag = os.path.join(desktop if os.path.isdir(desktop) else os.path.expanduser("~"),
                                 "QRZ_Import_%s.adi" % time.strftime("%Y-%m-%d"))
        ziel, _ = QFileDialog.getSaveFileName(self, "ADIF-Datei für QRZ.com speichern", vorschlag,
                                              "ADIF (*.adi *.adif)")
        if not ziel:
            return
        n = self.qrz.exportieren(ziel, self.nur_neue.isChecked())
        self.nur_neue.setEnabled(True)
        self.nur_neue.setChecked(True)
        self.nur_neue.setText("Nur QSOs seit dem letzten Export (0)")
        self._zeigen(True, "%d QSOs gespeichert in %s.\nJetzt bei QRZ.com: My Logbook → Settings → ADIF Import, "
                           "diese Datei auswählen und hochladen." % (n, ziel))

    def accept(self):
        self._speichern()
        super().accept()
