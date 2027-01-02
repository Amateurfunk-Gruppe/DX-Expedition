# -*- coding: utf-8 -*-
"""2 in 1: Beim Wechsel nach CW übernimmt die CW-Konsole (Ordner „cwkonsole“) das Fenster.

Die CW-Konsole ist ein eigenes Programm mit eigener Verbindung zum Funkgerät und zur Soundkarte. Beide Programme können
den Anschluss nicht gleichzeitig halten. Deshalb gibt DX Expedition beim Wechsel nach CW Funkgerät und Soundkarte frei,
startet die CW-Konsole an derselben Stelle des Bildschirms und tritt selbst zurück. Der Knopf „◀ DX EXPEDITION“ in der
CW-Konsole (oder ihr Schließen) führt zurück: DX Expedition erscheint wieder und nimmt Funkgerät und Soundkarte
zurück. In CW gelten die Einstellungen und das Logbuch der CW-Konsole. Ihr Logbuch liest DX Expedition mit (nur lesen):
Die CW-QSOs zählen hier als gearbeitet und stehen im Reiter Logbuch. Hochgeladen werden sie von der CW-Konsole."""
import json
import os
import sys

from PyQt5.QtCore import QObject, QProcess, QProcessEnvironment, QTimer

HIER = os.path.dirname(os.path.abspath(__file__))
ORDNER = os.path.join(HIER, "cwkonsole")
START = os.path.join(ORDNER, "CW-Konsole.pyw")
FREIGABE_MS = 1200              # so lange bekommen Funkgerät und Soundkarte Zeit, frei zu werden


def vorhanden():
    return os.path.isfile(START) and os.path.isfile(os.path.join(ORDNER, "cwk_main.py"))


def log_pfad():
    """Die Log-Datei der CW-Konsole: die in ihren Einstellungen gewählte, sonst ihre eigene (cw_log.adi)."""
    ordner = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~/.config"), "CW-Konsole")
    try:
        with open(os.path.join(ordner, "einstellungen.json"), encoding="utf-8") as f:
            p = str((json.load(f) or {}).get("LogDatei") or "").strip()
    except (OSError, ValueError, AttributeError):
        p = ""
    return p or os.path.join(ordner, "cw_log.adi")


def _gleiche_datei(a, b):
    try:
        return bool(a and b) and os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))
    except (OSError, ValueError):
        return False


def log_lesen(ausser=""):
    """Die QSOs aus dem Logbuch der CW-Konsole (Liste von dicts, Feldnamen groß). Leer, wenn es keines gibt oder
    wenn die CW-Konsole in dieselbe Datei schreibt wie DX Expedition (ausser) – dann stehen sie schon dort."""
    import dxm_log
    pfad = log_pfad()
    if not os.path.isfile(pfad) or _gleiche_datei(pfad, ausser):
        return []
    try:
        with open(pfad, encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError:
        return []
    ende = text.lower().rfind("<eor>")          # nur vollständige Einträge
    if ende < 0:
        return []
    aus = []
    for r in dxm_log.adif_records(text[:ende + 5]):
        if not r.get("MODE"):
            r["MODE"] = "CW"
        aus.append(r)
    return aus


def _python():
    """Ohne Konsolenfenster: pythonw.exe neben python.exe, sonst der laufende Interpreter."""
    exe = sys.executable or "python"
    if os.name == "nt" and os.path.basename(exe).lower() == "python.exe":
        p = os.path.join(os.path.dirname(exe), "pythonw.exe")
        if os.path.isfile(p):
            return p
    return exe


class Uebergabe(QObject):
    def __init__(self, fenster, log=print):
        super().__init__(fenster)
        self.w = fenster
        self.log = log
        self.proc = None
        self._monitor = True
        self._max = False

    def gewuenscht(self):
        """CW mit der CW-Konsole? (Einstellungen → CW; ab Werk ja, wenn sie mitgeliefert ist)"""
        return bool(self.w.E.m.get("CwKonsole", True)) and vorhanden()

    def laeuft(self):
        return self.proc is not None and self.proc.state() != QProcess.NotRunning

    def starten(self):
        """Funkgerät und Soundkarte freigeben, die CW-Konsole starten. False: geht gerade nicht (es wird gesendet)."""
        w = self.w
        if self.laeuft():
            return True
        try:
            if w.sender.laeuft():
                w.status("CW-Konsole: erst die laufende Aussendung beenden.", 8000)
                return False
        except Exception:
            pass
        self.log("CW: Übergabe an die CW-Konsole – Funkgerät und Soundkarte werden frei")
        self._monitor = bool(getattr(w, "monitoring", True))
        try:
            w.cat.pause(True)
        except Exception as ex:
            self.log("CW-Konsole: Funkgerät freigeben: %s" % ex)
        try:
            if w.empfang:
                w.empfang.setzen({"aktiv": False})
        except Exception as ex:
            self.log("CW-Konsole: Soundkarte freigeben: %s" % ex)
        self._max = bool(w.isMaximized())
        g = w.geometry()
        self._geo = "max" if self._max else "%d,%d,%d,%d" % (g.x(), g.y(), g.width(), g.height())
        QTimer.singleShot(FREIGABE_MS, self._los)
        w.status("CW-Konsole startet …", 8000)
        return True

    def _los(self):
        w = self.w
        p = QProcess(self)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("CWK_DX", "1")
        env.insert("CWK_DX_GEO", self._geo)
        p.setProcessEnvironment(env)
        p.setWorkingDirectory(ORDNER)
        p.finished.connect(self._zurueck)
        p.errorOccurred.connect(self._fehler)
        self.proc = p
        p.start(_python(), [START])
        QTimer.singleShot(2500, self._verstecken)

    def _verstecken(self):
        if self.laeuft():
            self.w.hide()                         # die CW-Konsole steht jetzt an dieser Stelle

    def _fehler(self, was):
        if was == QProcess.FailedToStart:
            self.log("CW-Konsole ließ sich nicht starten: %s" % self.proc.errorString())
            self._zurueck()
            self.w.status("Die CW-Konsole ließ sich nicht starten – DX Expedition läuft weiter.", 15000)

    def _zurueck(self, *_):
        """Die CW-Konsole ist zu: Fenster zeigen, Funkgerät und Soundkarte zurücknehmen."""
        if self.proc is None:
            return
        p, self.proc = self.proc, None
        p.deleteLater()
        w = self.w
        self.log("CW: zurück von der CW-Konsole – Funkgerät und Soundkarte werden wieder übernommen")
        if self._max:
            w.showMaximized()
        else:
            w.show()
        w.raise_()
        w.activateWindow()
        try:
            w.cw_log_neu()                        # was in der CW-Konsole gearbeitet wurde, zählt jetzt auch hier
        except Exception as ex:
            self.log("CW-Konsole: Logbuch lesen: %s" % ex)
        QTimer.singleShot(FREIGABE_MS, self._uebernehmen)

    def _uebernehmen(self):
        w = self.w
        try:
            w.cat.pause(False)
        except Exception as ex:
            self.log("CW-Konsole: Funkgerät übernehmen: %s" % ex)
        try:
            if w.empfang and self._monitor:
                w.empfang_einstellen()
        except Exception as ex:
            self.log("CW-Konsole: Soundkarte übernehmen: %s" % ex)
        w.status("Zurück in DX Expedition.", 6000)

    def beenden(self):
        """DX Expedition wird geschlossen: die CW-Konsole mit."""
        if self.laeuft():
            p, self.proc = self.proc, None
            try:
                p.finished.disconnect()
            except Exception:
                pass
            p.terminate()
            if not p.waitForFinished(5000):
                p.kill()
