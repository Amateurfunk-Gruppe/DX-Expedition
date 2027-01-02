# -*- coding: utf-8 -*-
"""Einstellungen der CW-Konsole: Speicher (JSON in %APPDATA%\\CW-Konsole) und Einstellungsfenster.

Nichts davon berührt WSJT-X, WS oder WSJT-X DX Expedition – deren Dateien werden höchstens gelesen."""
import copy
import json
import os

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QGroupBox, QHBoxLayout,
                             QCompleter, QDoubleSpinBox, QLabel, QLineEdit, QRadioButton, QSpinBox, QTabWidget, QVBoxLayout, QWidget,
                             QButtonGroup, QPushButton, QMessageBox, QFileDialog, QGridLayout, QPlainTextEdit, QScrollArea)

import cwk_cat
import cwk_contest
import cwk_sprache

ORDNER = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~/.config"), "CW-Konsole")
DATEI = os.path.join(ORDNER, "einstellungen.json")

# Verbindung zum Funkgerät
VERBINDUNGEN = [
    ("civ", "CI-V direkt über den COM-Port – andere Programme am Port beenden (nötig für Band-Spektrum und DTR/RTS-Tastung)"),
    ("rigctld", "Hamlib über rigctld (auch FLRig und andere Hamlib-Geräte) – andere Programme können das Funkgerät mitbenutzen"),
    ("taste", "Nur Tastung über den COM-Port, ohne CAT (z. B. DigiRig) – Frequenz stellt man hier ein"),
    ("keine", "Keine – nur Empfang"),
]
# Wie wird getastet?
TASTUNGEN = [
    ("civ", "CI-V-Befehl 0x17 – das Funkgerät gibt den Text mit seinem Keyer (empfohlen)"),
    ("dtr", "DTR des USB-COM-Ports – IC-7300-Menü „USB Keying (CW)“ = DTR"),
    ("rts", "RTS des USB-COM-Ports – IC-7300-Menü „USB Keying (CW)“ = RTS"),
]

VORGABE = {
    "MeinRufzeichen": "", "MeinLocator": "", "MeinName": "", "MeinQTH": "",
    "Verbindung": "rigctld", "GeraetSenden": False, "TastFrequenzKhz": 28025.0, "FlrigAdresse": "localhost:12345", "Funkgeraet": "Icom IC-7300", "ComPort": "", "Baud": 115200, "CivAdresse": "94",
    "RigctldAdresse": "localhost:4532", "Tastung": "civ", "KeyerWpm": 22, "BreakIn": "semi",
    "Soundkarte": "", "AfcVon": 300, "AfcBis": 1200, "WpmMin": 5, "WpmMax": 50, "AutoTempo": True, "FestStreng": False, "AfcAn": True,
    "CwPitch": 600,
    "Decoder": "auto",
    "Mehrfach": True, "MehrfachMax": 6,
    "AutoMitschnitt": True, "AutoMitschnittMax": 40,
    "RapportLog": True,
    "TonAn": False, "TonGeraet": "", "TonLautstaerke": 50,
    "TonFilterAn": False, "TonFilterBreite": 150, "TonGlaettung": 30, "FilterFensterPos": None,
    "Berichtigen": True, "Uebersetzen": False, "EmpfangFeld": True, "DecoderEmpf": 1, "BandAn": True, "Klartext": True, "SofortSenden": True, "TexteStand": 1,
    "Sparbetrieb": False, "SparVorher": None, "WebAnsicht": "auto", "WebGeprueft": "", "WebAbsturz": None,
    "Wasserfall": "waagerecht", "WasserfallFilter": True, "WasserfallScharf": True, "DecoderSpur": True, "WasserfallPalette": "klassisch", "Wasserfall3D": False,
    "DecoderBreite": 2, "DecoderGlatt": 0,
    "Lizenzklasse": "N", "Baukasten": None, "QrzBenutzer": "", "QrzPasswort": "",
    "Thema": "hell", "Schrift": 17, "KlickAbstimmen": True, "Sprache": "de", "UpdateBeimStart": True,
    "EigeneTexte": None,
    "UebungFunk": True, "UebungFunkLaut": 50,
    "LogDatei": "", "QrzAuto": False, "LotwAuto": False,
    "Fenster": None,
}


class Einstellungen:
    def __init__(self, datei=None):
        self.datei = datei or DATEI
        self.m = copy.deepcopy(VORGABE)
        self.erster_start = not os.path.isfile(self.datei)
        self.laden()
        if self.erster_start:
            self.uebernehmen()

    def laden(self):
        try:
            with open(self.datei, encoding="utf-8") as f:
                d = json.load(f)
            if isinstance(d, dict):
                self.m.update(d)
        except (OSError, ValueError):
            pass

    def uebernehmen(self):
        """Erster Start: Rufzeichen, Locator, COM-Port, Baudrate und Soundkarte aus WSJT-X DX Expedition
        übernehmen (sonst aus WS.ini bzw. WSJT-X.ini). Dort wird nur gelesen."""
        c = fremde_konfiguration()
        if not c:
            return ""
        for ziel, quelle in (("MeinRufzeichen", "MyCall"), ("MeinLocator", "MyGrid"), ("ComPort", "CATSerialPort"),
                             ("Soundkarte", "SoundInName")):
            if c.get(quelle):
                self.m[ziel] = str(c[quelle]).strip().upper() if ziel.startswith("Mein") else str(c[quelle]).strip()
        try:
            if c.get("CATSerialRate"):
                self.m["Baud"] = int(c["CATSerialRate"])
        except ValueError:
            pass
        self.m["Uebernommen"] = c.get("_quelle", "")
        self.speichern()
        return c.get("_quelle", "")

    def speichern(self):
        try:
            os.makedirs(os.path.dirname(self.datei), exist_ok=True)
            tmp = self.datei + ".neu"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.m, f, ensure_ascii=False, indent=1)
            os.replace(tmp, self.datei)
        except OSError:
            pass

    def get(self, k, vorgabe=None):
        return self.m.get(k, VORGABE.get(k, vorgabe))

    def __getitem__(self, k):
        return self.get(k)

    def __setitem__(self, k, v):
        self.m[k] = v


def _ini_wert(v):
    """Wert aus einer Qt-INI (WS.ini) lesbar machen – wie in WSJT-X DX Expedition (ini_entschluesseln)."""
    import re
    v = v.strip()
    if v.startswith(("@ByteArray", "@Rect", "@Size", "@Point")):
        return None
    if len(v) >= 2 and v[0] == '"' and v[-1] == '"':
        v = v[1:-1]
    t = re.sub(r"\\x([0-9a-fA-F]+)", lambda m: chr(int(m.group(1), 16)) if int(m.group(1), 16) < 0x110000 else "", v)
    t = t.replace("\\\\", "\\").replace('\\"', '"')
    if t.startswith("@Variant("):
        namen = re.findall(r"[A-Za-z_][A-Za-z0-9_]*", t[9:])
        return namen[-1] if namen else ""
    return t


def fremde_konfiguration():
    """Configuration aus WSJT-X DX Expedition (DX-Expedition.json) oder aus WS.ini / WSJT-X.ini."""
    import re
    basis = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/.local/share")
    p = os.path.join(basis, "WSJT-X DX Expedition", "DX-Expedition.json")
    try:
        with open(p, encoding="utf-8") as f:
            c = dict(json.load(f).get("Configuration") or {})
        if c:
            c["_quelle"] = p
            return c
    except (OSError, ValueError, AttributeError):
        pass
    for ordner, name in (("WS", "WS.ini"), ("WSJT-X", "WSJT-X.ini")):
        p = os.path.join(basis, ordner, name)
        try:
            text = open(p, encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        mt = re.search(r"^\[Configuration\]\s*$(.*?)(?=^\[|\Z)", text, re.M | re.S)
        c = {}
        for zeile in (mt.group(1).splitlines() if mt else []):
            if "=" in zeile and not zeile.startswith(";"):
                k, v = zeile.split("=", 1)
                w = _ini_wert(v)
                if w is not None and "\\" not in k and "/" not in k:
                    c[k.strip()] = w
        if c:
            c["_quelle"] = p
            return c
    return {}


def log_vorgabe():
    """ADIF-Log der CW-Konsole (eigene Datei, damit das WSJT-X-Log unberührt bleibt)."""
    return os.path.join(ORDNER, "cw_log.adi")


class EinstellungenDialog(QDialog):
    def __init__(self, e, parent=None, geraete=None, ports=None, reiter=None):
        super().__init__(parent)
        self.e = e
        self.setWindowTitle("Einstellungen – CW-Konsole")
        self.resize(720, 560)
        lay = QVBoxLayout(self)
        self.tabs = QTabWidget()
        lay.addWidget(self.tabs)
        self.tabs.addTab(self._station(), "Station")
        self.tabs.addTab(self._funkgeraet(ports or []), "Funkgerät")
        self.tabs.addTab(self._tastung(), "Tastung")
        self.tabs.addTab(self._empfang(geraete or []), "Empfang")
        self.tabs.addTab(self._log(), "Log")
        self.tabs.addTab(self._darstellung(), "Darstellung")
        self.tabs.addTab(self._baukasten(), "QSO-Baukasten")
        self.tabs.addTab(self._eigene_texte(), "Eigene Texte")
        for i in range(self.tabs.count()):
            if reiter and self.tabs.tabText(i) in (reiter, cwk_sprache.t(reiter)):
                self.tabs.setCurrentIndex(i)
        if reiter == "QSO-Baukasten" and self.bk_contest:
            # vom Knopf „Bausteine …“ der Contest-Reihe: gleich bei den Contest-Texten (sie stehen weit unten)
            QTimer.singleShot(0, self._zu_contest_texten)
        knoepfe = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        knoepfe.button(QDialogButtonBox.Ok).setText("Übernehmen")
        knoepfe.button(QDialogButtonBox.Cancel).setText("Abbrechen")
        knoepfe.accepted.connect(self.accept)
        knoepfe.rejected.connect(self.reject)
        lay.addWidget(knoepfe)

    # ---------- Reiter ----------
    def _notfall(self):
        f = getattr(self.parent(), "notfall_dialog", None)
        if f is None:
            QMessageBox.information(self, "Notfall", "Der Notfall-Modus ist in dieser Installation nicht verfügbar.")
            return
        f(self)

    def _update_suchen(self):
        u = getattr(self.parent(), "updater", None)
        if u is None:
            QMessageBox.information(self, "Update", "Die Update-Prüfung ist in dieser Installation nicht verfügbar.")
            return
        u.pruefen(True)

    def _station(self):
        w = QWidget()
        fl = QFormLayout(w)
        self.call = QLineEdit(self.e["MeinRufzeichen"])
        self.loc = QLineEdit(self.e["MeinLocator"])
        self.name = QLineEdit(self.e["MeinName"])
        self.qth = QLineEdit(self.e["MeinQTH"])
        fl.addRow("Eigenes Rufzeichen  {MYCALL}", self.call)
        fl.addRow("Locator", self.loc)
        fl.addRow("Name  {MYNAME}", self.name)
        fl.addRow("QTH  {MYQTH}", self.qth)
        self.klasse = QComboBox()
        for k, t in (("N", "Klasse N – 10 m, 2 m, 70 cm"), ("E", "Klasse E"), ("A", "Klasse A")):
            self.klasse.addItem(t, k)
        self.klasse.setCurrentIndex(max(0, ["N", "E", "A"].index(self.e.get("Lizenzklasse", "N"))
                                        if self.e.get("Lizenzklasse", "N") in ("N", "E", "A") else 0))
        self.klasse.setToolTip("Gesendet wird nur in den CW-Bereichen des Bandplans (IARU Region 1) auf den Bändern\n"
                               "dieser Klasse – nicht in Bakenbereichen, nicht in FT8/FT4-Fenstern, mit 0,5 kHz Abstand zum Rand.")
        fl.addRow("Lizenzklasse (Sendesperre)", self.klasse)
        self.notfall = QPushButton("Notfall-Modus …")
        self.notfall.setStyleSheet("QPushButton{background:#c81e1e; color:white; font-weight:bold; border:1px solid #7f1d1d; padding:5px}"
                                   "QPushButton:hover{background:#e02424}")
        self.notfall.setToolTip("Nur bei Gefahr für Leben oder Gesundheit: hebt die Sendesperren für 30 Minuten auf – erst "
                                "nach ausdrücklicher Bestätigung. Zuerst 112 wählen.")
        self.notfall.clicked.connect(self._notfall)
        nl = QLabel("Notfall")
        nl.setStyleSheet("color:#dc2626; font-weight:bold")
        fl.addRow(nl, self.notfall)
        self.qrz_benutzer = QLineEdit(self.e.get("QrzBenutzer", ""))
        self.qrz_benutzer.setPlaceholderText("leer = nur die QRZ-Seite im Browser öffnen")
        self.qrz_passwort = QLineEdit(self.e.get("QrzPasswort", ""))
        self.qrz_passwort.setEchoMode(QLineEdit.Password)
        fl.addRow("QRZ.com Benutzername", self.qrz_benutzer)
        fl.addRow("QRZ.com Passwort", self.qrz_passwort)
        qh = QLabel("Mit QRZ-Zugang zeigt die Gegenstation Name, Ort und Locator von QRZ.com, „Übernehmen“ füllt NAME "
                    "und QTH. Ohne „XML Logbook Data“-Abo liefert QRZ nur einen Teil der Daten. Das Passwort steht "
                    "unverschlüsselt in den Einstellungen dieses PCs.")
        qh.setWordWrap(True)
        fl.addRow(qh)
        hinweis = QLabel("Rufzeichen und Locator werden beim ersten Start aus WSJT-X übernommen, falls es installiert ist.")
        hinweis.setWordWrap(True)
        fl.addRow(hinweis)
        return w

    def _funkgeraet(self, ports):
        w = QWidget()
        v = QVBoxLayout(w)
        gb = QGroupBox("Verbindung zum Funkgerät")
        gl = QVBoxLayout(gb)
        self.verb = QButtonGroup(self)
        for i, (k, text) in enumerate(VERBINDUNGEN):
            rb = QRadioButton(text)
            rb.setProperty("schluessel", k)
            rb.setChecked(self.e["Verbindung"] == k)
            self.verb.addButton(rb, i)
            gl.addWidget(rb)
        v.addWidget(gb)
        fl = QFormLayout()
        self.rig = QComboBox()
        self.rig.setProperty("roh", True)                   # der Text ist der Wert – nicht übersetzen
        geraete = cwk_cat.geraeteliste()
        if self.e["Funkgeraet"] not in geraete:
            geraete.insert(0, self.e["Funkgeraet"])
        self.rig.addItems(geraete)
        self.rig.setCurrentText(self.e["Funkgeraet"])
        self.rig_alt = self.e["Funkgeraet"]
        # Suchen durch Tippen: irgendein Teil des Namens (Hersteller, Modell, Nummer)
        self.rig.setEditable(True)
        self.rig.setInsertPolicy(QComboBox.NoInsert)
        vervollst = self.rig.completer()
        vervollst.setFilterMode(Qt.MatchContains)
        vervollst.setCaseSensitivity(Qt.CaseInsensitive)
        vervollst.setCompletionMode(QCompleter.PopupCompletion)
        self.rig.setMaxVisibleItems(20)
        self.port = QComboBox()
        self.port.setProperty("roh", True)
        self.port.setEditable(True)
        self.port.addItems(ports or ["COM3"])
        self.port.setCurrentText(self.e["ComPort"])
        self.baud = QComboBox()
        self.baud.setProperty("roh", True)
        self.baud.addItems(["4800", "9600", "19200", "38400", "57600", "115200"])
        self.baud.setCurrentText(str(self.e["Baud"]))
        self.civ = QLineEdit(self.e["CivAdresse"])
        self.civ.setMaximumWidth(60)
        self.rigctld = QLineEdit(self.e["RigctldAdresse"])
        fl.addRow("Funkgerät", self.rig)
        self.yaesu_hinweis = QLabel("Dieses Gerät läuft über Hamlib (rigctld) und ist <b>ungetestet</b>: Frequenz, Betriebsart "
                                    "und S-Meter, soweit Hamlib sie liefert. Kein Spektrum des Geräts. Das Senden bleibt "
                                    "gesperrt, bis es unten ausdrücklich freigegeben wird. Die Baudrate muss zum Menü des "
                                    "Funkgeräts passen (CAT RATE). Mit DigiRig, SignaLink o. Ä.: das Funkgerät wählen, den "
                                    "COM-Port des Geräts eintragen und als Soundkarte die USB-Audio des DigiRig.")
        self.yaesu_hinweis.setWordWrap(True)
        self.yaesu_senden = QCheckBox("Senden mit diesem Gerät freigeben (ungetestet, auf eigene Verantwortung)")
        self.yaesu_senden.setChecked(bool(self.e.get("GeraetSenden", self.e.get("YaesuSenden", False))))
        self.flrig_adr = QLineEdit(self.e.get("FlrigAdresse", "localhost:12345"))
        self.flrig_adr.setToolTip("Adresse des laufenden FLRig (Vorgabe localhost:12345). In FLRig muss der XML-RPC-Server "
                                  "laufen (Vorgabe).")
        fl.addRow("", self.yaesu_hinweis)
        fl.addRow("", self.yaesu_senden)
        self.flrig_zeile = QLabel("FLRig-Adresse")
        fl.addRow(self.flrig_zeile, self.flrig_adr)

        self.empf_text = QLabel("")
        self.empf_text.setWordWrap(True)
        self.empf_text.setTextFormat(Qt.RichText)
        self.empf_knopf = QPushButton("Empfohlene Baudrate übernehmen")
        self.empf_baud = None

        def baud_uebernehmen():
            if self.empf_baud:
                if self.baud.findText(str(self.empf_baud)) < 0:
                    self.baud.addItem(str(self.empf_baud))
                self.baud.setCurrentText(str(self.empf_baud))
        self.empf_knopf.clicked.connect(baud_uebernehmen)
        fl.addRow("Empfehlung", self.empf_text)
        fl.addRow("", self.empf_knopf)

        def empfehlen(*_):
            text, self.empf_baud = cwk_cat.empfehlung(self.rig.currentText())
            self.empf_text.setText(text)
            self.empf_text.setVisible(bool(text))
            self.empf_knopf.setVisible(bool(self.empf_baud))
        self.rig.currentTextChanged.connect(empfehlen)
        self._empfehlen = empfehlen

        def yaesu_umschalten(*_):
            name = self.rig.currentText()
            ya = cwk_cat.nur_hamlib(name)
            fr = name == cwk_cat.FLRIG
            self.yaesu_hinweis.setVisible(ya)
            self.yaesu_senden.setVisible(ya)
            self.flrig_adr.setVisible(fr)
            self.flrig_zeile.setVisible(fr)
        self.rig.currentTextChanged.connect(yaesu_umschalten)
        yaesu_umschalten()
        empfehlen()
        fl.addRow("COM-Port", self.port)
        fl.addRow("Baudrate", self.baud)
        fl.addRow("CI-V-Adresse (hex)", self.civ)
        fl.addRow("rigctld-Adresse", self.rigctld)
        self.tastfrq = QDoubleSpinBox()
        self.tastfrq.setDecimals(1)
        self.tastfrq.setRange(100.0, 450000.0)
        self.tastfrq.setSingleStep(1.0)
        self.tastfrq.setSuffix(" kHz")
        self.tastfrq.setValue(float(self.e.get("TastFrequenzKhz", 28025.0)))
        self.tastfrq.setToolTip("Nur bei „Nur Tastung“: Das Programm kennt die Frequenz des Funkgeräts nicht und bestimmt\n"
                                "damit, ob gesendet werden darf (Lizenzklasse, Bandplan). Sie muss mit der Einstellung am\n"
                                "Funkgerät übereinstimmen. Die Bandknöpfe im Hauptfenster ändern sie ebenfalls.")
        fl.addRow("Frequenz (nur Tastung)", self.tastfrq)
        self.taste_hinweis = QLabel("<b>Nur Tastung (ohne CAT):</b> Der COM-Port dient nur zum Tasten. Unter „Tastung“ DTR oder "
                                    "RTS wählen – bei DigiRig ist eine der beiden Leitungen die PTT, welche für die Taste "
                                    "gilt, steht in der Anleitung der Schnittstelle (nicht raten: eine falsche Leitung "
                                    "schaltet den Sender). Frequenz und Betriebsart stellt man am Funkgerät ein; die "
                                    "Frequenz oben muss dazu passen, sonst gilt die Sendesperre für die falsche Frequenz. "
                                    "Erster Test an der Kunstantenne oder mit gedrosselter Leistung.")
        self.taste_hinweis.setWordWrap(True)
        fl.addRow("", self.taste_hinweis)

        def taste_umschalten(*_):
            t = bool(self.verb.checkedButton()) and self.verb.checkedButton().property("schluessel") == "taste"
            for w_ in (self.tastfrq, self.taste_hinweis):
                w_.setVisible(t)
            fl.labelForField(self.tastfrq).setVisible(t)
        self.verb.buttonClicked.connect(taste_umschalten)
        taste_umschalten()
        v.addLayout(fl)
        tipp = QLabel("<b>Mehrere Programme gleichzeitig am Funkgerät</b> (z. B. ein FT8-Programm): „Hamlib über rigctld“ "
                      "wählen. Die CW-Konsole startet rigctld selbst (Windows: aus einer WSJT-X-/Hamlib-Installation, "
                      "Linux: aus dem Paket libhamlib-utils; dort wird nichts verändert); rigctld belegt das Gerät "
                      "allein. Das andere Programm stellt man auf „Hamlib NET rigctl“ mit localhost:4532. "
                      "Das Band-Spektrum gibt es nur mit „CI-V direkt“.")
        tipp.setWordWrap(True)
        v.addWidget(tipp)
        v.addStretch(1)
        return w

    def _tastung(self):
        w = QWidget()
        v = QVBoxLayout(w)
        gb = QGroupBox("CW senden über")
        gl = QVBoxLayout(gb)
        self.tast = QButtonGroup(self)
        for i, (k, text) in enumerate(TASTUNGEN):
            rb = QRadioButton(text)
            rb.setProperty("schluessel", k)
            rb.setChecked(self.e["Tastung"] == k)
            self.tast.addButton(rb, i)
            gl.addWidget(rb)
        v.addWidget(gb)
        fl = QFormLayout()
        self.wpm = QSpinBox()
        self.wpm.setRange(6, 48)
        self.wpm.setSuffix(" WPM")
        self.wpm.setValue(int(self.e["KeyerWpm"]))
        self.bk = QComboBox()
        self.bk.addItems(["Semi Break-in", "Full Break-in (QSK)", "Aus"])
        self.bk.setCurrentIndex({"semi": 0, "full": 1, "aus": 2}.get(self.e["BreakIn"], 0))
        fl.addRow("Keyer-Tempo (0x14 0x0C)", self.wpm)
        fl.addRow("Break-in", self.bk)
        v.addLayout(fl)
        warn = QLabel("<b>Achtung bei DTR/RTS-Tastung:</b> Steht im IC-7300 „USB Keying (CW)“ auf DTR oder RTS, "
                      "tastet jedes Programm, das den COM-Port mit gesetztem DTR/RTS öffnet, den Sender. "
                      "In anderen Programmen (z. B. WSJT-X) deshalb „Force Control Lines“ auf Low stellen.")
        warn.setWordWrap(True)
        v.addWidget(warn)
        info = QLabel("CI-V 0x17: Text in Stücken zu höchstens 30 Zeichen, STOP und Esc brechen sofort ab "
                      "(0x17 0xFF). Das Funkgerät braucht dafür CW-Betrieb und Break-in.")
        info.setWordWrap(True)
        v.addWidget(info)
        v.addStretch(1)
        return w

    def _empfang(self, geraete):
        w = QWidget()
        fl = QFormLayout(w)
        self.snd = QComboBox()
        self.snd.setProperty("roh", True)
        self.snd.addItems(geraete or ["USB Audio CODEC (IC-7300)"])
        if self.e["Soundkarte"]:
            self.snd.setCurrentText(self.e["Soundkarte"])
        self.afc_von = QSpinBox()
        self.afc_von.setRange(100, 2000)
        self.afc_von.setValue(int(self.e["AfcVon"]))
        self.afc_von.setSuffix(" Hz")
        self.afc_bis = QSpinBox()
        self.afc_bis.setRange(200, 3000)
        self.afc_bis.setValue(int(self.e["AfcBis"]))
        self.afc_bis.setSuffix(" Hz")
        reihe = QHBoxLayout()
        reihe.addWidget(self.afc_von)
        reihe.addWidget(QLabel("bis"))
        reihe.addWidget(self.afc_bis)
        self.cwpitch = QSpinBox()
        self.cwpitch.setRange(0, 1200)
        self.cwpitch.setSingleStep(10)
        self.cwpitch.setSuffix(" Hz")
        self.cwpitch.setSpecialValueText("keine (stärkstes Signal)")
        self.cwpitch.setValue(int(self.e.get("CwPitch", 600) or 0))
        self.cwpitch.setToolTip("CW-Pitch am IC-7300 (Werkseinstellung 600 Hz). Eine Station, auf die abgestimmt ist,\n"
                                "liegt genau dort – die AFC bleibt bei ihr und springt nicht zu lauteren Nachbarn.")
        self.wmin = QSpinBox()
        self.wmin.setRange(3, 30)
        self.wmin.setValue(int(self.e["WpmMin"]))
        self.wmax = QSpinBox()
        self.wmax.setRange(20, 70)
        self.wmax.setValue(int(self.e["WpmMax"]))
        r2 = QHBoxLayout()
        r2.addWidget(self.wmin)
        r2.addWidget(QLabel("bis"))
        r2.addWidget(self.wmax)
        r2.addWidget(QLabel("WPM"))
        self.dec = QComboBox()
        self.dec.addItem("Automatisch – eigener Decoder, bei schwachem Signal oder QSB DeepCW", "auto")
        self.dec.addItem("Nur eigener Decoder (kennt Umlaute und Betriebszeichen)", "eigen")
        self.dec.addItem("Nur DeepCW (neuronales Netz)", "deepcw")
        self.dec.setCurrentIndex({"auto": 0, "eigen": 1, "deepcw": 2}.get(self.e["Decoder"], 0))
        fl.addRow("Soundkarte (Funkgerät)", self.snd)
        fl.addRow("AFC-Suchbereich", reihe)
        fl.addRow("CW-Pitch Funkgerät (Mitte)", self.cwpitch)
        self.fest_streng = QCheckBox("Festes Tempo streng (AUTO aus): Tempo und Takt nie ändern")
        self.fest_streng.setChecked(bool(self.e.get("FestStreng", False)))
        self.fest_streng.setToolTip("Aus (Vorgabe): Ist das feste Tempo falsch oder wechselt die Station, erkennt der Decoder an\n"
                                    "einem klaren Punkt-Strich-Muster den neuen Takt und zieht nach.\n"
                                    "An: Bei AUTO aus bleibt der Takt unverändert, auch wenn er nicht passt. Die Pausen werden\n"
                                    "weiter gelernt.")
        fl.addRow("", self.fest_streng)
        self.klick = QCheckBox("Klick in den Wasserfall stimmt das Funkgerät ab (Station auf den CW-Pitch)")
        self.klick.setChecked(bool(self.e.get("KlickAbstimmen", True)))
        self.klick.setToolTip("Mit CAT: das Funkgerät wird so verstellt, dass die angeklickte Station genau auf dem\n"
                              "CW-Pitch liegt – wie die Taste AUTO TUNE. Ohne CAT stellt der Klick nur den Decoder ein.")
        fl.addRow(self.klick)
        fl.addRow("Tempo-Erkennung", r2)
        fl.addRow("Decoder", self.dec)
        # zweite Stufe: liest hinter dem schnellen Decoder her und liefert den endgültigen Text
        self.mitleser = QComboBox()
        self.mitleser.addItem("Viterbi – liest die letzten Sekunden im Zusammenhang (Text gilt 2 bis 3 s später)", True)
        self.mitleser.addItem("aus – die schnelle Lesung gilt sofort (wie bisher)", False)
        self.mitleser.addItem("automatisch – Viterbi nur bei Schwund (bis 27 WPM), sonst die schnelle Lesung", "auto")
        self.mitleser.setCurrentIndex(2 if self.e.get("Mitleser", False) == "auto" else 0 if self.e.get("Mitleser", False) else 1)
        self.mitleser.setToolTip("Zwei Stufen: Der Decoder oben liest sofort mit – das ist die Vorschau. Die zweite Stufe sucht in den\n"
                                 "letzten Sekunden die wahrscheinlichste Folge von Punkten, Strichen und Pausen und ersetzt die\n"
                                 "Vorschau durch den endgültigen Text. Deutlich weniger Fehler bei Schwund und schwachen Signalen.\n"
                                 "Empfohlen: oben „Nur DeepCW“ oder „Automatisch“, hier „Viterbi“.\n"
                                 "Beginnst du zu senden, gilt die Vorschau sofort.\n"
                                 "automatisch: Die zweite Stufe hält sich an den Takt der Station – das hilft bei Maschinentastung mit\n"
                                 "Schwund. Sie schaltet sich zu, sobald der Decoder 8 dB Schwund misst, und wieder ab, wenn er vorbei ist.\n"
                                 "Bei gleichmäßig schwachen Signalen, Handtastung und hohem Tempo liest der Decoder allein besser.")
        fl.addRow("Zweite Stufe", self.mitleser)
        self.unsicher = QCheckBox("Unsichere Zeichen als „·“ zeigen statt zu raten (Versuch)")
        self.unsicher.setChecked(bool(self.e.get("UnsicherPunkt", False)))
        self.unsicher.setToolTip("Der eigene Decoder setzt einen Punkt „·“, wo ein Zeichen auf der Kippe stand: ein Punkt oder Strich\n"
                                 "zwischen beiden, ein Fetzen kürzer als ein Punkt, zwei zusammengelaufene Elemente, ein Element viel\n"
                                 "schwächer als die anderen, ein zu kurzer Zeichenabstand. „Gu·en ta·“ liest man leichter als einen\n"
                                 "falschen Buchstaben. Bekannte Wörter, Rufzeichen und Zahlen bleiben, wie sie gelesen wurden.\n"
                                 "Gemessen: etwa 2 von 3 Punkten stehen für einen falschen Buchstaben, 1 von 3 für einen richtigen.\n"
                                 "Bei sauberen Signalen kommt kein Punkt. Gilt für den eigenen Decoder, nicht für DeepCW;\n"
                                 "mit der zweiten Stufe „Viterbi“ ersetzt deren Text die Punkte.")
        fl.addRow("", self.unsicher)
        r3 = QHBoxLayout()
        self.mehr = QCheckBox("alle CW-Signale im Durchlass gleichzeitig lesen, höchstens")
        self.mehr.setChecked(bool(self.e.get("Mehrfach", True)))
        self.mehr_max = QSpinBox()
        self.mehr_max.setRange(1, 8)
        self.mehr_max.setValue(int(self.e.get("MehrfachMax", 6)))
        self.mehr_max.setSuffix(" Signale")
        self.mehr_max.setToolTip("Jedes Signal braucht einen eigenen Decoder. Auf einem langsamen Rechner weniger\n"
                                 "einstellen – wird die Rechenzeit knapp, gibt das Programm selbst Signale ab.")
        r3.addWidget(self.mehr)
        r3.addWidget(self.mehr_max)
        r3.addStretch(1)
        fl.addRow("Mehrfach-Decoder", r3)
        r4 = QHBoxLayout()
        self.auto_mit = QCheckBox("alle 2 Minuten (wenn ein Signal da war) als WAV + Text speichern, die letzten")
        self.auto_mit.setChecked(bool(self.e.get("AutoMitschnitt", True)))
        self.auto_mit.setToolTip("Ordner „Mitschnitte\\Auto“ im Programmordner. Ältere Aufnahmen werden gelöscht.\n"
                                 "So lässt sich später nachprüfen, was der Decoder gelesen hat – ohne MITSCHNITT zu drücken.")
        self.auto_max = QSpinBox()
        self.auto_max.setRange(5, 240)
        self.auto_max.setValue(int(self.e.get("AutoMitschnittMax", 40)))
        self.auto_max.setSuffix(" Minuten")
        r4.addWidget(self.auto_mit)
        r4.addWidget(self.auto_max)
        r4.addStretch(1)
        fl.addRow("Laufender Mitschnitt", r4)
        import cwk_ton
        self.ton_geraet = QComboBox()
        self.ton_geraet.addItem("Windows-Standard", "")
        try:
            for n in cwk_ton.geraete():
                if not cwk_ton.ist_funkgeraet(n):
                    self.ton_geraet.addItem(n, n)
        except Exception:
            pass
        i = self.ton_geraet.findData(self.e.get("TonGeraet", ""))
        self.ton_geraet.setCurrentIndex(max(0, i))
        self.ton_geraet.setToolTip("Lautsprecher oder Kopfhörer am PC, auf dem der Empfang zu hören ist (Knopf TON).\n"
                                   "Der USB-Ton des Funkgeräts steht nicht in der Liste – das ist dessen Eingang.")
        fl.addRow("Ton am PC", self.ton_geraet)
        try:
            import cwk_deepcw
            d = cwk_deepcw.DeepCw()
            text = "DeepCW ist bereit." if d.verfuegbar else ("DeepCW ist nicht bereit: %s – es arbeitet nur der "
                                                            "eigene Decoder." % d.fehler)
        except Exception as ex:
            text = "DeepCW ist nicht bereit: %s" % ex
        hinweis = QLabel(text + "<br>DeepCW: Modell von e04 (github.com/e04/deepcw-engine), Lizenz AGPL-3.0, "
                         "Ordner „deepcw“.")
        hinweis.setWordWrap(True)
        fl.addRow(hinweis)
        return w

    def _log(self):
        w = QWidget()
        fl = QFormLayout(w)
        self.logdatei = QLineEdit(self.e["LogDatei"] or log_vorgabe())
        wahl = QPushButton("…")
        wahl.setMaximumWidth(40)
        wahl.clicked.connect(self._log_waehlen)
        r = QHBoxLayout()
        r.addWidget(self.logdatei)
        r.addWidget(wahl)
        fl.addRow("ADIF-Logdatei", r)
        hin = QLabel("Hochladen zu LoTW (über TQSL), QRZ.com, eQSL, DCL, Club Log und Cloudlog:\n"
                     "Reiter „Logbuch“ → „Hochladen …“. Dort lässt sich auch einstellen, dass neue QSOs von selbst gehen.")
        hin.setStyleSheet("color: gray")
        fl.addRow(hin)
        return w

    def _darstellung(self):
        w = QWidget()
        fl = QFormLayout(w)
        self.schrift = QSpinBox()
        self.schrift.setRange(10, 36)
        self.schrift.setSuffix(" pt")
        self.schrift.setValue(int(self.e["Schrift"]))
        self.sprache = QComboBox()
        self.sprache.addItem("Deutsch", "de")
        self.sprache.addItem("English", "en")
        self.sprache.setCurrentIndex(1 if self.e["Sprache"] == "en" else 0)
        fl.addRow("Schriftgröße Dekoder", self.schrift)
        self.sprache.setToolTip("Deutsch oder Englisch für Knöpfe, Reiter, Hinweise und Meldungen.\n"
                                "Language of buttons, tabs, hints and messages. The CW Console restarts after OK.\n"
                                "Was gesendet wird und was ins Logbuch geht, bleibt gleich.")
        fl.addRow("Sprache der Oberfläche / Language", self.sprache)
        self.sprache_hinweis = QLabel("Nach OK startet die CW-Konsole neu. / The CW Console restarts after OK.")
        self.sprache_hinweis.setVisible(False)
        self.sprache.currentIndexChanged.connect(
            lambda _i: self.sprache_hinweis.setVisible(self.sprache.currentData() != self.e.get("Sprache", "de")))
        fl.addRow("", self.sprache_hinweis)
        self.thema = QComboBox()
        self.thema.addItem("Hell", "hell")
        self.thema.addItem("Dunkel (Anthrazit)", "dunkel")
        self.thema.addItem("Nachtblau", "nachtblau")
        self.thema.setCurrentIndex(max(0, self.thema.findData(self.e.get("Thema", "hell"))))
        self.thema.setToolTip("Farben des ganzen Programms. Nach einem Wechsel startet die CW-Konsole mit OK neu.")
        fl.addRow("Farbschema", self.thema)
        self.thema_hinweis = QLabel("Nach OK startet die CW-Konsole neu.")
        self.thema_hinweis.setVisible(False)
        self.thema.currentIndexChanged.connect(
            lambda _i: self.thema_hinweis.setVisible(self.thema.currentData() != self.e.get("Thema", "hell")))
        fl.addRow("", self.thema_hinweis)
        self.upd_start = QCheckBox("Beim Start bei GitHub nach einer neuen Version suchen")
        self.upd_start.setChecked(bool(self.e.get("UpdateBeimStart", True)))
        self.upd_start.setToolTip("Es wird nur nachgesehen und gefragt – installiert wird erst nach deinem Klick.\n"
                                  "Einstellungen, Logbuch und Mitschnitte bleiben unverändert.")
        self.upd_jetzt = QPushButton("Jetzt nach Updates suchen")
        self.upd_jetzt.clicked.connect(self._update_suchen)
        zeile = QHBoxLayout()
        zeile.addWidget(self.upd_start, 1)
        zeile.addWidget(self.upd_jetzt)
        fl.addRow(zeile)
        self.spar = QCheckBox("Sparbetrieb für ältere Rechner (weniger Rechenzeit)")
        self.spar.setChecked(bool(self.e.get("Sparbetrieb", False)))
        self.spar.setToolTip("Für Rechner, die mit der CW-Konsole nicht mitkommen:\n"
                             "– Wasserfall und Band-Spektrum werden seltener neu gezeichnet (das Zeichnen kostet die meiste Rechenzeit),\n"
                             "– der Mehrfach-Decoder ist aus (die Rufzeichen aus dem RBN bleiben),\n"
                             "– es liest nur der eigene Decoder (ohne DeepCW),\n"
                             "– das Band-Spektrum steht auf NORMAL statt 3D.\n"
                             "Mehrfach, Decoder und 3D lassen sich danach einzeln wieder einschalten.\n"
                             "Haken heraus: die Einstellungen von vorher gelten wieder.")
        fl.addRow(self.spar)
        self.wf_richtung = QComboBox()
        self.wf_richtung.addItem("waagerecht – die Zeit läuft von rechts nach links", "waagerecht")
        self.wf_richtung.addItem("senkrecht – die Zeit läuft von oben nach unten", "senkrecht")
        self.wf_richtung.setCurrentIndex(0 if self.e.get("Wasserfall", "waagerecht") == "waagerecht" else 1)
        fl.addRow("Wasserfall", self.wf_richtung)
        self.wf_filter = QCheckBox("Frequenzbereich folgt dem Filter des Funkgeräts (schmales Filter füllt den Wasserfall)")
        self.wf_filter.setChecked(bool(self.e.get("WasserfallFilter", True)))
        fl.addRow(self.wf_filter)
        self.wf_scharf = QCheckBox("Zeichen scharf zeigen: Punkte und Striche stehen einzeln da (Spuren breiter, leise Signale blasser)")
        self.wf_scharf.setChecked(bool(self.e.get("WasserfallScharf", True)))
        self.wf_scharf.setToolTip("Aus: das frühere Bild mit schmalen Spuren – auch sehr leise Signale sind zu sehen,\n"
                                  "aber Punkte und Striche verschmieren zu einem Streifen.")
        fl.addRow(self.wf_scharf)
        self.wf_spur = QCheckBox("Streifen „Decoder“ unter dem Wasserfall: das Signal, wie es in den Decoder läuft")
        self.wf_spur.setChecked(bool(self.e.get("DecoderSpur", True)))
        self.wf_spur.setToolTip("Nur beim waagerechten Wasserfall. Weiße Linie = Schwelle „Ton an“,\n"
                                "grüne Balken = was der Decoder als Zeichen wertet.")
        fl.addRow(self.wf_spur)
        return w

    def _zu_contest_texten(self):
        felder = list(self.bk_contest.values())
        self.bk_roll.ensureWidgetVisible(felder[-1], 0, 60)
        self.bk_roll.ensureWidgetVisible(felder[0], 0, 60)
        felder[0].setFocus()

    # ---------- Eigene Texte (die drei rosa Knöpfe) ----------
    def _eigene_texte(self):
        w = QWidget()
        v = QVBoxLayout(w)
        kopf = QLabel("Drei Knöpfe für eigenen Text – sie stehen rosa in der Tastenreihe rechts neben F8 (Tasten F9, F10 "
                      "und F11) und gehören zu keinem Ablauf. Ein Klick sendet den Text; ohne den Haken „sofort senden“ "
                      "oder mit Umschalt+Klick kommt er ins Eingabefeld.")
        kopf.setWordWrap(True)
        v.addWidget(kopf)
        g = QGridLayout()
        g.addWidget(QLabel("Name auf dem Knopf"), 0, 1)
        g.addWidget(QLabel("Text, der gesendet wird"), 0, 2)
        roh = self.e.get("EigeneTexte") or []
        self.eigen_felder = []
        for j in range(3):
            x = roh[j] if j < len(roh) and isinstance(roh[j], dict) else {}
            name = QLineEdit(str(x.get("name") or ""))
            name.setMaxLength(10)
            name.setPlaceholderText("Text %d" % (j + 1))
            name.setMaximumWidth(150)
            text = QLineEdit(str(x.get("text") or ""))
            text.setPlaceholderText("leer = Knopf noch nicht belegt")
            g.addWidget(QLabel("Knopf %d" % (j + 1)), j + 1, 0)
            g.addWidget(name, j + 1, 1)
            g.addWidget(text, j + 1, 2)
            self.eigen_felder.append((name, text))
        g.setColumnStretch(2, 1)
        v.addLayout(g)
        hilfe = QLabel("Der Name hat höchstens 10 Zeichen, damit die Tastenreihe nicht zu breit wird. Im Text gehen "
                       "Platzhalter wie {CALL}, {MYCALL}, {MYNAME}, {RST} und Betriebszeichen wie <AR> oder <SK>.\n"
                       "Im Contest gilt ein Dank oder Gruß (TU, 73, CU …) nach dem Austausch der Gegenstation als "
                       "Schluss des QSOs – es wird geloggt wie mit F3.")
        hilfe.setWordWrap(True)
        v.addWidget(hilfe)
        v.addStretch(1)
        return w

    # ---------- QSO-Baukasten ----------
    def _baukasten(self):
        import cwk_auto
        self.baukasten_d = cwk_auto.baukasten(self.e)
        aussen = QWidget()
        av = QVBoxLayout(aussen)
        av.setContentsMargins(0, 0, 0, 0)
        roll = QScrollArea()
        roll.setWidgetResizable(True)
        self.bk_roll = roll
        av.addWidget(roll)
        w = QWidget()
        roll.setWidget(w)
        fl = QFormLayout(w)
        self.bk_betrieb = QComboBox()
        self.bk_betrieb.addItem("QSO (Rapport, Name, QTH, Verabschiedung)", "qso")
        self.bk_betrieb.addItem("Contest (Rapport und Austausch – welcher Contest: weiter unten)", "contest")
        self.bk_betrieb.setCurrentIndex(1 if self.baukasten_d["betrieb"] == "contest" else 0)
        fl.addRow("SEMI-QSO fährt", self.bk_betrieb)
        self.bk_sprache = QComboBox()
        self.bk_sprache.addItem("Deutsch", "de")
        self.bk_sprache.addItem("English", "en")
        self.bk_sprache.setCurrentIndex(1 if self.baukasten_d["sprache"] == "en" else 0)
        fl.addRow("Sprache der QSO-Texte", self.bk_sprache)
        self.bk_gruss = QComboBox()
        for k, t in cwk_auto.GRUSS_WAHL:
            self.bk_gruss.addItem(t, k)
        self.bk_gruss.setCurrentIndex(max(0, [k for k, _ in cwk_auto.GRUSS_WAHL].index(self.baukasten_d["gruss"])
                                         if self.baukasten_d["gruss"] in [k for k, _ in cwk_auto.GRUSS_WAHL] else 0))
        self.bk_gruss.setToolTip("Automatisch: 1.–26. Dezember Weihnachten und neues Jahr, bis 6. Januar neues Jahr,\n"
                                 "die Woche vor Ostern bis Ostermontag Ostern.")
        fl.addRow("Gruß bei der Verabschiedung", self.bk_gruss)
        self.bk_gruss_zeit = QComboBox()
        self.bk_gruss_zeit.addItem("nach meiner Uhrzeit", "eigen")
        self.bk_gruss_zeit.addItem("nach der Uhrzeit bei der Gegenstation", "gegen")
        self.bk_gruss_zeit.setCurrentIndex(1 if self.baukasten_d.get("gruss_zeit") == "gegen" else 0)
        self.bk_gruss_zeit.setToolTip("Guten Morgen bis 12 Uhr, guten Tag bis 18 Uhr, danach guten Abend (GM / GA / GE).\n"
                                      "Nach meiner Uhrzeit: wie spät es bei dir ist.\n"
                                      "Nach der Gegenstation: wie spät es dort ist – in Uruguay ist Vormittag, wenn hier Nachmittag ist.")
        fl.addRow("Tagesgruß (Platzhalter {GM})", self.bk_gruss_zeit)
        bausteine = QGroupBox("Was im Rapport-Durchgang gesendet wird")
        g = QGridLayout(bausteine)
        self.bk_haken, self.bk_felder = {}, {}
        for i, (k, t) in enumerate(cwk_auto.BAUSTEINE):
            c = QCheckBox(t)
            c.setChecked(bool(self.baukasten_d["bausteine"].get(k)))
            self.bk_haken[k] = c
            g.addWidget(c, i, 0)
            if k in ("rig", "ant", "wx"):
                le = QLineEdit(self.baukasten_d.get(k, ""))
                le.setPlaceholderText({"rig": "z. B. IC-7300 10W", "ant": "z. B. DIPOL", "wx": "z. B. SONNIG 5 GRAD"}[k])
                self.bk_felder[k] = le
                g.addWidget(le, i, 1)
        fl.addRow(bausteine)
        self.bk_plaudern = QCheckBox("Plauder-QSO: mehrere Durchgänge statt eines langen – geht auf die Gegenstation ein")
        self.bk_plaudern.setChecked(bool(self.baukasten_d.get("plaudern")))
        self.bk_plaudern.setToolTip("1. Durchgang: Gruß, Rapport, Name, QTH.\n"
                                    "2. Durchgang: Dank für den Rapport, die eigene Station (was oben angekreuzt ist),\n"
                                    "    Antworten auf Fragen der Station, Gegenfrage.\n"
                                    "3. Durchgang: ein paar Worte zu Gerät, Antenne, Wetter der Station, Verabschiedung.\n"
                                    "Übernommen wird nur, was sicher gelesen ist; die Wendungen wechseln.\n"
                                    "Verabschiedet sich die Station früh, wird abgekürzt. Nicht im Contest.")
        self.bk_nachfragen = QCheckBox("dabei nach Funkgerät und Antenne der Gegenstation fragen (wenn sie es noch nicht gesagt hat)")
        self.bk_nachfragen.setChecked(bool(self.baukasten_d.get("nachfragen", True)))
        self.bk_nachfragen.setEnabled(self.bk_plaudern.isChecked())
        self.bk_plaudern.toggled.connect(self.bk_nachfragen.setEnabled)
        fl.addRow(self.bk_plaudern)
        fl.addRow(self.bk_nachfragen)
        pausen = QGroupBox("Pause nach dem CQ-Ruf (SEMI-QSO)")
        pl = QFormLayout(pausen)
        self.bk_cq_pause = QSpinBox()
        self.bk_cq_pause.setRange(3, 120)
        self.bk_cq_pause.setSuffix(" s")
        self.bk_cq_pause.setValue(int(self.baukasten_d.get("cq_pause", 10)))
        self.bk_cq_pause.setToolTip("So lange hört SEMI-QSO nach deinem CQ-Ruf auf eine Antwort, bevor es wieder ruft\n"
                                    "(höchstens 3 Rufe, dann ist Schluss). Gibt gerade jemand, wartet es ohnehin.")
        self.bk_cq_pause_c = QSpinBox()
        self.bk_cq_pause_c.setRange(3, 120)
        self.bk_cq_pause_c.setSuffix(" s")
        self.bk_cq_pause_c.setValue(int(self.baukasten_d.get("cq_pause_contest", 8)))
        self.bk_cq_pause_c.setToolTip("Dasselbe im Contest – dort sind kürzere Pausen üblich.")
        pl.addRow("Im QSO-Betrieb", self.bk_cq_pause)
        pl.addRow("Im Contest", self.bk_cq_pause_c)
        fl.addRow(pausen)
        self.rapport_log = QCheckBox("QSO von selbst loggen, sobald die Rapporte ausgetauscht sind – auch ohne 73 (Betrieb QSO)")
        self.rapport_log.setChecked(bool(self.e.get("RapportLog", True)))
        self.rapport_log.setToolTip("Viele DX-Stationen geben nach dem Rapport kein 73 und rufen gleich den Nächsten.\n"
                                    "Das QSO kommt ins Logbuch, wenn du einen Rapport gegeben und einen bekommen hast und die\n"
                                    "Station bestätigt hat (TU, TNX, R, 73 …) – oder 25 Sekunden lang nichts mehr nachfragt.\n"
                                    "Im Contest loggt wie bisher der Contest-Ablauf. Gesendet wird dadurch nichts.")
        fl.addRow(self.rapport_log)
        contest = QGroupBox("Contest")
        cl = QFormLayout(contest)
        self.bk_profil = QComboBox()
        for p in cwk_contest.PROFILE:
            self.bk_profil.addItem(p["name"], p["id"])
            self.bk_profil.setItemData(self.bk_profil.count() - 1, p["hinweis"], Qt.ToolTipRole)
        i = self.bk_profil.findData(cwk_contest.profil(self.baukasten_d.get("contest_id"))["id"])
        self.bk_profil.setCurrentIndex(max(0, i))
        self.bk_profil_hinweis = QLabel("")
        self.bk_profil_hinweis.setWordWrap(True)
        self.bk_profil.currentIndexChanged.connect(self._profil_hinweis)
        cl.addRow("Contest", self.bk_profil)
        self.bk_frei = QLineEdit(self.baukasten_d.get("contest_frei", ""))
        self.bk_frei.setPlaceholderText("z. B. RDXC, UBA-DX-CW")
        self.bk_frei.setToolTip("Kennung des Contests, wie sie im Cabrillo-Log steht (siehe Regeln des Contests).\n"
                                "Unter dieser Kennung wird geloggt, auf doppelte QSOs geprüft und exportiert.")
        cl.addRow("Kennung (Cabrillo)", self.bk_frei)
        cl.addRow(self.bk_profil_hinweis)
        self._profil_vorher = self.bk_profil.currentData()
        self.bk_nr = QSpinBox()
        self.bk_nr.setRange(1, 9999)
        self.bk_nr.setValue(int(self.baukasten_d.get("nr", 1)))
        self.bk_kurz = QCheckBox("Nummer mit Kurzziffern geben (001 als TT1)")
        self.bk_kurz.setChecked(bool(self.baukasten_d.get("kurzziffern")))
        cl.addRow("Nächste laufende Nummer", self.bk_nr)
        cl.addRow(self.bk_kurz)
        fl.addRow(contest)
        texte = QGroupBox("Texte (Platzhalter: {CALL} {MYCALL} {MYNAME} {MYQTH} {MYLOC} {RST} {GM} {GRUSS} {NR} …)")
        tl = QFormLayout(texte)
        self.bk_text_sprache = QComboBox()
        self.bk_text_sprache.addItem("deutsche Texte", "de")
        self.bk_text_sprache.addItem("englische Texte", "en")
        self.bk_text_sprache.setCurrentIndex(1 if self.baukasten_d["sprache"] == "en" else 0)
        tl.addRow("Bearbeiten", self.bk_text_sprache)
        self.bk_texte = {}
        for k, t in cwk_auto.TEXT_NAMEN:
            le = QLineEdit()
            self.bk_texte[k] = le
            tl.addRow(t, le)
        self.bk_contest = {}
        for k, t in cwk_auto.CONTEST_NAMEN:
            le = QLineEdit(self.baukasten_d["contest"].get(k, ""))
            self.bk_contest[k] = le
            tl.addRow(t, le)
        zurueck = QPushButton("Vorgabe wiederherstellen")
        zurueck.clicked.connect(self._baukasten_vorgabe)
        tl.addRow(zurueck)
        fl.addRow(texte)
        self.bk_vorschau = QPlainTextEdit()
        self.bk_vorschau.setReadOnly(True)
        self.bk_vorschau.setMinimumHeight(170)
        fl.addRow("Vorschau (mit DL1ABC)", self.bk_vorschau)
        self._bk_angezeigt = None
        self._baukasten_texte_zeigen()
        self.bk_text_sprache.currentIndexChanged.connect(self._baukasten_texte_zeigen)
        for wid in [self.bk_betrieb, self.bk_sprache, self.bk_gruss, self.bk_gruss_zeit]:
            wid.currentIndexChanged.connect(self._baukasten_vorschau)
        for c in self.bk_haken.values():
            c.toggled.connect(self._baukasten_vorschau)
        for le in list(self.bk_felder.values()) + list(self.bk_texte.values()) + list(self.bk_contest.values()):
            le.textChanged.connect(self._baukasten_vorschau)
        self.bk_nr.valueChanged.connect(self._baukasten_vorschau)
        self._profil_hinweis()                        # Hinweis zum gewählten Contest gleich zeigen
        self.bk_kurz.toggled.connect(self._baukasten_vorschau)
        self.bk_plaudern.toggled.connect(self._baukasten_vorschau)
        self.bk_nachfragen.toggled.connect(self._baukasten_vorschau)
        self._baukasten_vorschau()
        return aussen

    def _baukasten_texte_zeigen(self):
        """Die Textfelder zeigen die Texte der gewählten Sprache (die andere bleibt gemerkt)."""
        if self._bk_angezeigt:
            for k, le in self.bk_texte.items():
                self.baukasten_d["texte"][self._bk_angezeigt][k] = le.text()
        spr = self.bk_text_sprache.currentData()
        self._bk_angezeigt = None
        for k, le in self.bk_texte.items():
            le.setText(self.baukasten_d["texte"][spr].get(k, ""))
        self._bk_angezeigt = spr
        self._baukasten_vorschau()

    def _baukasten_vorgabe(self):
        import cwk_auto
        import copy as _copy
        self.baukasten_d["texte"] = _copy.deepcopy(cwk_auto.TEXTE)
        self.baukasten_d["contest"] = dict(cwk_auto.CONTEST)
        self._bk_angezeigt = None
        self._baukasten_texte_zeigen()
        for k, le in self.bk_contest.items():
            le.setText(self.baukasten_d["contest"][k])

    def _baukasten_werte(self):
        if not hasattr(self, "bk"):
            return self.e.get("Baukasten")
        if self._bk_angezeigt:
            for k, le in self.bk_texte.items():
                self.baukasten_d["texte"][self._bk_angezeigt][k] = le.text()
        bk = self.baukasten_d
        bk["betrieb"] = self.bk_betrieb.currentData()
        bk["sprache"] = self.bk_sprache.currentData()
        bk["gruss"] = self.bk_gruss.currentData()
        bk["gruss_zeit"] = self.bk_gruss_zeit.currentData()
        bk["bausteine"] = {k: c.isChecked() for k, c in self.bk_haken.items()}
        bk["plaudern"] = self.bk_plaudern.isChecked()
        bk["nachfragen"] = self.bk_nachfragen.isChecked()
        for k, le in self.bk_felder.items():
            bk[k] = le.text().strip().upper()
        bk["contest"] = {k: le.text() for k, le in self.bk_contest.items()}
        bk["nr"] = self.bk_nr.value()
        bk["nr_zeit"] = __import__("time").time()
        bk["contest_id"] = self.bk_profil.currentData() or "ARRL-10"
        bk["contest_frei"] = cwk_contest.frei_kennung(self.bk_frei.text())
        bk["kurzziffern"] = self.bk_kurz.isChecked()
        bk["cq_pause"] = self.bk_cq_pause.value()
        bk["cq_pause_contest"] = self.bk_cq_pause_c.value()
        return bk

    def _profil_hinweis(self, *_):
        """Contest gewählt: was gegeben und erwartet wird. Ein anderer Contest fängt bei Nummer 1 an."""
        p = cwk_contest.profil(self.bk_profil.currentData())
        self.bk_frei.setEnabled(bool(p.get("frei")))
        mein = (self.e.get("MeinRufzeichen") or "").upper()
        gebe = {"nr": "die laufende Nummer", "itu": "deine ITU-Zone %s" % (cwk_contest.eigene_zone(mein, "itu") or "?"),
                "cq": "deine CQ-Zone %s" % (cwk_contest.eigene_zone(mein, "cq") or "?")}[p["gebe"]]
        self.bk_profil_hinweis.setText("%s\nDu gibst: 5NN und %s. Cabrillo-Name: %s." % (p["hinweis"], gebe, p["id"]))
        if not hasattr(self, "_nr_ursprung"):
            self._nr_ursprung = (self.bk_profil.currentData(), self.bk_nr.value())
        if self.bk_profil.currentData() != getattr(self, "_profil_vorher", None):
            if self.bk_profil.currentData() == self._nr_ursprung[0]:
                self.bk_nr.setValue(self._nr_ursprung[1])   # zurück zum bisherigen Contest: seine Nummer gilt wieder
            elif p["gebe"] == "nr":
                self.bk_nr.setValue(1)                # anderer Contest: die Nummer beginnt bei 001
        self._profil_vorher = self.bk_profil.currentData()
        self._baukasten_vorschau()

    def _baukasten_vorschau(self, *_):
        if not hasattr(self, "bk_vorschau") or self._bk_angezeigt is None:
            return
        import copy as _copy
        import cwk_auto
        bk = _copy.deepcopy(self._baukasten_werte())
        w = {"MYCALL": self.call.text().strip().upper() or "DN9REH", "MYNAME": self.name.text().strip().upper(),
             "MYQTH": self.qth.text().strip().upper(), "MYLOC": self.loc.text().strip().upper(),
             "CALL": "DL1ABC", "RST": "579"}
        if bk["betrieb"] == "contest":
            arten = [("CQ", "contest_cq"), ("Rapport", "contest_rapport"), ("TU", "contest_tu"),
                     ("Anrufen", "contest_sp_anruf"), ("Rapport beim Anrufen", "contest_sp_rapport")]
        else:
            arten = [("CQ", "cq"), ("Rapport-Durchgang", "rapport"), ("Verabschiedung", "abschied"),
                     ("Station anrufen", "anruf"), ("Rapport, wenn ich angerufen habe", "rapport_antwort"),
                     ("Verabschiedung kurz", "abschied_kurz")]
        if bk["betrieb"] != "contest" and bk.get("plaudern"):
            self.bk_vorschau.setPlainText(self._plauder_vorschau(bk, w))
            return
        self.bk_vorschau.setPlainText("\n\n".join("%s:\n%s" % (t, cwk_auto.text(bk, a, w)) for t, a in arten))

    def _plauder_vorschau(self, bk, w):
        """Ein Plauder-QSO als Beispiel: DL1ABC (Hans, IC-7300, Dipol, Regen) antwortet auf das CQ."""
        import random
        import cwk_auto
        import cwk_plauder
        p = cwk_plauder.Plauderer(bk, bk.get("sprache", "de"), random.Random(1))
        w = dict(w, NAME="HANS", QTH="KASSEL")
        teile = ["CQ:\n" + cwk_auto.text(bk, "cq", w),
                 "1. Durchgang (DL1ABC hat geantwortet):\n" + cwk_auto.einsetzen(bk, p.erster(), w)]
        p.hoeren("UR RST 579 579 NAME HANS HANS QTH KASSEL KASSEL BK".split())
        roh = p.zweiter("HANS", "KASSEL", None)
        if roh:
            teile.append("2. Durchgang (er gab: Rapport, Name Hans, QTH Kassel):\n" + cwk_auto.einsetzen(bk, roh, w))
            p.hoeren("RIG IC 7300 100 W ANT DIPOL WX REGEN 6 GRAD".split())
            teile.append("3. Durchgang (er gab: IC-7300, 100 W, Dipol, Regen 6 Grad):\n" + cwk_auto.einsetzen(bk, p.dritter("HANS"), w))
        else:
            teile.append("Danach gleich die Verabschiedung (nichts vorzustellen angekreuzt, keine Nachfrage):\n"
                         + cwk_auto.einsetzen(bk, p.dritter("HANS"), w))
        teile.append("Die Wendungen wechseln von QSO zu QSO; übernommen wird nur, was sicher gelesen ist.")
        return "\n\n".join(teile)

    def _log_waehlen(self):
        p, _ = QFileDialog.getSaveFileName(self, "ADIF-Logdatei", self.logdatei.text(), "ADIF (*.adi *.adif)")
        if p:
            self.logdatei.setText(p)

    # ---------- Übernehmen ----------
    def accept(self):
        e = self.e
        e["MeinRufzeichen"] = self.call.text().strip().upper()
        e["MeinLocator"] = self.loc.text().strip().upper()
        e["MeinName"] = self.name.text().strip().upper()
        e["MeinQTH"] = self.qth.text().strip().upper()
        e["QrzBenutzer"] = self.qrz_benutzer.text().strip()
        e["QrzPasswort"] = self.qrz_passwort.text()
        e["Verbindung"] = self.verb.checkedButton().property("schluessel") if self.verb.checkedButton() else "keine"
        rig = self.rig.currentText()
        e["Funkgeraet"] = rig if rig in cwk_cat.geraeteliste() or rig == self.rig_alt else self.rig_alt
        e["GeraetSenden"] = self.yaesu_senden.isChecked()
        e["TastFrequenzKhz"] = self.tastfrq.value()
        e["FlrigAdresse"] = self.flrig_adr.text().strip() or "localhost:12345"
        e["ComPort"] = self.port.currentText().strip()
        e["Baud"] = int(self.baud.currentText())
        e["CivAdresse"] = self.civ.text().strip().upper() or "94"
        e["RigctldAdresse"] = self.rigctld.text().strip() or "localhost:4532"
        e["Tastung"] = self.tast.checkedButton().property("schluessel") if self.tast.checkedButton() else "civ"
        e["KeyerWpm"] = self.wpm.value()
        e["BreakIn"] = ["semi", "full", "aus"][self.bk.currentIndex()]
        e["Soundkarte"] = self.snd.currentText()
        e["AfcVon"], e["AfcBis"] = self.afc_von.value(), self.afc_bis.value()
        e["CwPitch"] = self.cwpitch.value()
        e["KlickAbstimmen"] = self.klick.isChecked()
        e["WpmMin"], e["WpmMax"] = self.wmin.value(), self.wmax.value()
        e["Decoder"] = self.dec.currentData()
        e["FestStreng"] = self.fest_streng.isChecked()
        e["Mitleser"] = "auto" if self.mitleser.currentData() == "auto" else bool(self.mitleser.currentData())
        e["UnsicherPunkt"] = self.unsicher.isChecked()
        e["Mehrfach"] = self.mehr.isChecked()
        e["MehrfachMax"] = self.mehr_max.value()
        e["TonGeraet"] = self.ton_geraet.currentData() or ""
        e["AutoMitschnitt"] = self.auto_mit.isChecked()
        e["RapportLog"] = self.rapport_log.isChecked()
        e["AutoMitschnittMax"] = self.auto_max.value()
        e["LogDatei"] = self.logdatei.text().strip()
        e["Thema"] = self.thema.currentData() or "hell"
        e["Sprache"] = self.sprache.currentData() or "de"
        e["UpdateBeimStart"] = self.upd_start.isChecked()
        e["Schrift"] = self.schrift.value()
        e["Sparbetrieb"] = self.spar.isChecked()
        e["Wasserfall"] = self.wf_richtung.currentData()
        e["WasserfallFilter"] = self.wf_filter.isChecked()
        e["WasserfallScharf"] = self.wf_scharf.isChecked()
        e["DecoderSpur"] = self.wf_spur.isChecked()
        e["Lizenzklasse"] = self.klasse.currentData()
        e["Baukasten"] = self._baukasten_werte()
        e["EigeneTexte"] = [{"name": n.text().strip(), "text": " ".join(t.text().split())} for n, t in self.eigen_felder]
        e.speichern()
        super().accept()
