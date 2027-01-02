# -*- coding: utf-8 -*-
"""Reiter „QRZ“: das öffentliche QRZ.com-Logbuch eines Rufzeichens im Programm ansehen.

Rufzeichen eingeben, „Anzeigen“ – die Seite https://logbook.qrz.com/lbstat/<RUFZEICHEN>/ (Statistik des QRZ-Logbuchs,
dieselbe Seite, die QRZ.com zum Einbinden anbietet) erscheint im Reiter. Dafür braucht das Programm die Web-Ansicht von
Qt (Paket PyQtWebEngine, kommt mit Installieren.bat). Fehlt sie, bleibt der Knopf „Im Browser öffnen“."""

import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.parse

from PyQt5.QtCore import Qt, QTimer, QUrl, pyqtSignal
from PyQt5.QtGui import QDesktopServices
from PyQt5.QtWidgets import QApplication, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

import cwk_sprache

try:
    from PyQt5.QtWebEngineWidgets import QWebEngineView
except Exception:                                 # Paket nicht installiert (oder Qt ohne Web-Ansicht)
    QWebEngineView = None

BASIS = "https://logbook.qrz.com/lbstat/"

# ---------------------------------------------------------------------------
# Schutz vor einem Absturz der Web-Ansicht
#
# Die Web-Ansicht von Qt zeichnet über die Grafikkarte. Auf manchen Rechnern (Treiber) stürzt dabei das ganze Programm
# mit einer Speicherverletzung ab – das lässt sich in Python nicht abfangen. Deshalb:
#   1. Vor dem ersten Anzeigen wird die Web-Ansicht in einem eigenen Hilfsprozess ausprobiert. Stürzt der ab, wird sie
#      im Programm gar nicht erst angelegt.
#   2. Legt das Programm sie an, merkt es sich das vorher in den Einstellungen („WebAbsturz“) und löscht den Vermerk,
#      wenn sie einige Sekunden gelaufen ist. Steht er beim nächsten Start noch da, ist das Programm dabei abgestürzt.
# In beiden Fällen geht es beim nächsten Start eine Stufe weiter: andere Grafik-Schnittstelle, dann Rechnen ohne
# Grafikkarte, zuletzt ohne Web-Ansicht (es bleibt „Im Browser öffnen“).
# ---------------------------------------------------------------------------
STUFEN = ("auto", "angle", "software", "aus")
STUFE = "auto"                       # gilt in diesem Lauf (wird vor dem Anlegen der QApplication festgelegt)
VORFALL = ""                         # beim Start bemerkt: „absturz“ – die Stufe wurde deshalb weitergestellt
STUFE_TEXT = {"auto": "Grafikkarte (Vorgabe)", "angle": "Grafikkarte über Direct3D", "software": "ohne Grafikkarte gerechnet",
              "aus": "abgeschaltet"}


def _datei():
    import cwk_einst
    return cwk_einst.DATEI


def _einst_lesen():
    try:
        with open(_datei(), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


def _einst_aendern(**werte):
    """Einzelne Werte in der Einstellungsdatei ändern (nur wenn es sie schon gibt). True, wenn geschrieben."""
    d = _einst_lesen()
    if d is None:
        return False
    d.update(werte)
    try:
        tmp = _datei() + ".web"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
        os.replace(tmp, _datei())
        return True
    except OSError:
        return False


def naechste_stufe(stufe):
    i = STUFEN.index(stufe) if stufe in STUFEN else 0
    return STUFEN[min(i + 1, len(STUFEN) - 1)]


def grafik_einstellen(stufe):
    """Vor dem Anlegen der QApplication: die Grafik-Schnittstelle für die Web-Ansicht wählen."""
    if stufe == "angle":
        os.environ["QT_OPENGL"] = "angle"
    elif stufe == "software":
        os.environ["QT_OPENGL"] = "software"
        if "--disable-gpu" not in os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", ""):
            os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = (os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "") + " --disable-gpu").strip()
        try:
            QApplication.setAttribute(Qt.AA_UseSoftwareOpenGL)
        except Exception:
            pass
    if stufe != "aus":
        try:
            QApplication.setAttribute(Qt.AA_ShareOpenGLContexts)       # verlangt die Web-Ansicht
        except Exception:
            pass


def start_vorbereiten():
    """Beim Programmstart, vor der QApplication: Stufe aus den Einstellungen lesen; steht noch der Vermerk vom letzten
    Anlegen der Web-Ansicht da, ist das Programm dabei abgestürzt – dann eine Stufe weiter. Rückgabe: Stufe."""
    global STUFE, VORFALL
    d = _einst_lesen() or {}
    stufe = d.get("WebAnsicht", "auto")
    if stufe not in STUFEN:
        stufe = "auto"
    VORFALL = ""
    if d.get("WebAbsturz"):
        stufe = naechste_stufe(stufe)
        VORFALL = "absturz"
        _einst_aendern(WebAnsicht=stufe, WebAbsturz=None, WebGeprueft="")
    STUFE = stufe
    grafik_einstellen(stufe)
    return stufe


def _probe_kind(stufe):
    """Läuft im Hilfsprozess: Web-Ansicht mit dieser Stufe anlegen, eine Seite zeichnen, nach 3 s sauber enden."""
    grafik_einstellen(stufe)
    app = QApplication(sys.argv[:1])
    v = QWebEngineView()
    v.setWindowFlags(Qt.Tool | Qt.FramelessWindowHint)
    v.resize(320, 240)
    v.move(-5000, -5000)
    v.show()
    v.setHtml("<html><body><h1>CW-Konsole</h1><p>Probe der Web-Ansicht</p></body></html>")
    QTimer.singleShot(3000, lambda: app.exit(0))
    os._exit(app.exec_())


def probe(stufe, wartezeit=40):
    """Web-Ansicht in einem eigenen Prozess ausprobieren. True: lief; False: abgestürzt oder hängen geblieben."""
    test = os.environ.get("CWK_WEBPROBE")                 # nur für die Programmtests: „ok“ oder „absturz:auto,angle“
    if test:
        return test == "ok" or stufe not in (test.partition(":")[2] or ",".join(STUFEN)).split(",")
    try:
        hier = os.path.dirname(os.path.abspath(__file__))
        r = subprocess.run([sys.executable, "-c", "import cwk_qrzseite; cwk_qrzseite._probe_kind(%r)" % stufe], cwd=hier,
                           timeout=wartezeit, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           creationflags=0x08000000 if os.name == "nt" else 0)
        return r.returncode == 0
    except Exception:
        return False


def adresse(call):
    """Adresse der Logbuch-Seite oder None, wenn das kein Rufzeichen ist."""
    c = (call or "").strip().upper()
    if not re.fullmatch(r"[A-Z0-9]{1,3}[0-9][A-Z0-9/]{0,10}[A-Z0-9]", c) or "//" in c:
        return None
    return BASIS + urllib.parse.quote(c, safe="") + "/"


class QrzSeite(QWidget):
    probe_fertig = pyqtSignal(str)        # die Stufe, mit der die Web-Ansicht läuft („aus“: mit keiner)

    def __init__(self, eigenes_call=None, eltern=None, einst=None):
        """einst: die Einstellungen des Programms – dann wird die Web-Ansicht erst beim ersten Anzeigen angelegt und
        vorher in einem Hilfsprozess geprüft (Schutz vor einem Absturz des Grafiktreibers). Ohne einst: sofort."""
        super().__init__(eltern)
        _ = cwk_sprache.t
        self._eigenes = eigenes_call or (lambda: "")
        self._geladen = None
        self.e = einst
        self._prueft = False
        v = QVBoxLayout(self)
        self._v = v
        zeile = QHBoxLayout()
        zeile.addWidget(QLabel(_("Rufzeichen:")))
        self.call = QLineEdit()
        self.call.setMaximumWidth(180)
        self.call.setPlaceholderText(_("z. B. DN9REH"))
        self.call.returnPressed.connect(self.anzeigen)
        zeile.addWidget(self.call)
        self.k_zeigen = QPushButton(_("Anzeigen"))
        self.k_zeigen.clicked.connect(self.anzeigen)
        zeile.addWidget(self.k_zeigen)
        self.k_eigenes = QPushButton(_("Mein Logbuch"))
        self.k_eigenes.setToolTip(_("Das QRZ-Logbuch mit deinem eigenen Rufzeichen anzeigen"))
        self.k_eigenes.clicked.connect(self._mein)
        zeile.addWidget(self.k_eigenes)
        self.k_browser = QPushButton(_("Im Browser öffnen"))
        self.k_browser.clicked.connect(self._im_browser)
        zeile.addWidget(self.k_browser)
        self.k_wieder = QPushButton(_("Web-Ansicht wieder versuchen"))
        self.k_wieder.setToolTip(_("Die Web-Ansicht ist abgeschaltet, weil sie auf diesem Rechner abgestürzt ist.\n"
                                   "Nach einem neuen Grafiktreiber kann sie wieder gehen: beim nächsten Start wird sie neu geprüft."))
        self.k_wieder.clicked.connect(self._wieder_versuchen)
        self.k_wieder.setVisible(False)
        zeile.addWidget(self.k_wieder)
        zeile.addStretch(1)
        v.addLayout(zeile)
        self.meldung = QLabel("")
        self.meldung.setWordWrap(True)
        v.addWidget(self.meldung)
        self.ansicht = None
        self._platz = QWidget()
        v.addWidget(self._platz, 1)
        self.probe_fertig.connect(self._probe_da)
        if QWebEngineView is None:
            self.meldung.setText(_("Für die Anzeige im Programm fehlt PyQtWebEngine. „Installieren.bat“ einmal ausführen "
                                   "(oder: pip install PyQtWebEngine). Bis dahin öffnet „Im Browser öffnen“ die Seite."))
        elif self.e is None:
            self._ansicht_anlegen()
        elif STUFE == "aus":
            self._abgeschaltet()

    # ---------- Web-Ansicht: prüfen, anlegen, absichern ----------
    def _abgeschaltet(self):
        self.meldung.setText(cwk_sprache.t("Die Web-Ansicht ist auf diesem Rechner abgeschaltet: Sie ist mit jeder Grafik-Einstellung "
                                           "abgestürzt. „Im Browser öffnen“ zeigt die Seite im Browser."))
        self.k_wieder.setVisible(True)

    def _wieder_versuchen(self):
        if self.e is not None:
            self.e["WebAnsicht"] = "auto"
            self.e["WebGeprueft"] = ""
            self.e["WebAbsturz"] = None
            self.e.speichern()
        self.k_wieder.setVisible(False)
        self.meldung.setText(cwk_sprache.t("Beim nächsten Start der CW-Konsole wird die Web-Ansicht neu geprüft."))

    def _web_starten(self):
        """Erstes Anzeigen: prüfen (einmal je Grafik-Einstellung), dann anlegen."""
        if self.ansicht is not None or self._prueft or QWebEngineView is None or self.e is None or STUFE == "aus":
            return
        if self.e.get("WebGeprueft") == STUFE:
            self._ansicht_anlegen()
            return
        self._prueft = True
        self.meldung.setText(cwk_sprache.t("Die Web-Ansicht wird einmal geprüft (einige Sekunden) …"))
        threading.Thread(target=self._pruefen, name="CW-Webprobe", daemon=True).start()

    def _pruefen(self):
        """Im Hintergrund: erst die Stufe dieses Laufs; stürzt sie ab, gleich die nächsten – so steht nach einer
        Prüfung fest, mit welcher Einstellung die Web-Ansicht beim nächsten Start läuft."""
        s = STUFE
        while s != "aus" and not probe(s):
            s = naechste_stufe(s)
        self.probe_fertig.emit(s)

    def _probe_da(self, laeuft_mit):
        self._prueft = False
        if laeuft_mit == STUFE:
            self.e["WebGeprueft"] = STUFE
            self.e.speichern()
            self.meldung.setText("")
            self._ansicht_anlegen()
            if self.isVisible() and self.call.text().strip():
                self.anzeigen()
            return
        naechste = laeuft_mit
        self.e["WebAnsicht"] = naechste
        self.e["WebGeprueft"] = "" if naechste == "aus" else naechste
        self.e.speichern()
        _ = cwk_sprache.t
        if naechste == "aus":
            self.meldung.setText(_("Die Web-Ansicht stürzt auf diesem Rechner ab (Grafiktreiber) und wird abgeschaltet. "
                                   "„Im Browser öffnen“ zeigt die Seite im Browser."))
            self.k_wieder.setVisible(True)
        else:
            self.meldung.setText(_("Die Web-Ansicht ist bei der Prüfung abgestürzt (Grafiktreiber) – die CW-Konsole läuft weiter. "
                                   "Mit einer anderen Grafik-Einstellung läuft sie: Nach dem nächsten Start der CW-Konsole "
                                   "steht die Seite hier. Bis dahin zeigt „Im Browser öffnen“ sie im Browser."))

    def _ansicht_anlegen(self):
        if self.ansicht is not None or QWebEngineView is None:
            return
        if self.e is not None:
            # Vermerk vor dem Anlegen: bleibt er stehen, ist das Programm dabei abgestürzt (siehe start_vorbereiten)
            self.e["WebAbsturz"] = time.strftime("%Y-%m-%d %H:%M:%S")
            self.e.speichern()
            QTimer.singleShot(8000, self._vermerk_loeschen)
            app = QApplication.instance()
            if app is not None:
                app.aboutToQuit.connect(self._vermerk_loeschen)
        self.ansicht = QWebEngineView()
        self._v.replaceWidget(self._platz, self.ansicht)
        self._platz.setParent(None)
        self._v.setStretchFactor(self.ansicht, 1)

    def _vermerk_loeschen(self):
        if self.e is not None and self.e.get("WebAbsturz"):
            self.e["WebAbsturz"] = None
            self.e.speichern()

    def showEvent(self, ev):
        super().showEvent(ev)
        if not self.call.text().strip():
            self.call.setText((self._eigenes() or "").strip().upper())
        if self.ansicht is None:
            self._web_starten()
        if self.ansicht is not None and self._geladen is None and self.call.text().strip():
            self.anzeigen()

    def _mein(self):
        self.call.setText((self._eigenes() or "").strip().upper())
        self.anzeigen()

    def _adresse(self):
        url = adresse(self.call.text())
        if url is None:
            self.meldung.setText(cwk_sprache.t("Bitte ein Rufzeichen eingeben, z. B. DN9REH."))
        return url

    def anzeigen(self):
        url = self._adresse()
        if url is None:
            return
        self.call.setText(self.call.text().strip().upper())
        if self.ansicht is None:
            self._im_browser()
            return
        self.meldung.setText("")
        self._geladen = url
        self.ansicht.setUrl(QUrl(url))

    def _im_browser(self):
        url = self._adresse()
        if url is not None:
            QDesktopServices.openUrl(QUrl(url))
