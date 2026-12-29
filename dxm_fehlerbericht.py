# -*- coding: utf-8 -*-
"""Fehlerbericht (Hilfe → Fehlerbericht erstellen …).

Wenn etwas nicht geht, reicht eine Beschreibung in Worten oft nicht, um den Fehler zu finden.
Der Fehlerbericht legt deshalb alles Nötige in EINE ZIP-Datei auf den Desktop:

  Bericht.txt         Beschreibung, Programm, Windows, Bildschirm, Station, Geräte, Zustand
  Einstellungen.json  alle Einstellungen – ohne Kennwörter und Schlüssel
  Protokoll.txt       das Ende von DX-Expedition.log
  Dateien.txt         die Programmdateien mit Größe und Fingerabdruck (zeigt ein halbes Update)
  Fenster-1.png …     Bilder der Programmfenster (abwählbar)

Was NICHT in den Bericht kommt:
* Kennwörter und Schlüssel (QRZ, LoTW, eQSL, Cloudlog/Wavelog, OTP). Sie werden an drei Stellen entfernt:
  nach dem Namen der Einstellung, nach der Form des Werts („dpapi:…“, „b64:…“) und – falls einer davon
  irgendwo im Protokoll steht – als Text.
* Der Name des Windows-Kontos: in Pfaden steht dafür „…“. Der Name des Rechners wird nicht abgefragt.
* Das Logbuch.

Die Datei wird nur angelegt. Verschickt wird nichts – das macht jeder selbst.
"""
import hashlib
import json
import os
import dxm_ordner
import platform
import re
import sys
import time
import zipfile
from urllib.parse import quote, quote_plus

from PyQt5.QtCore import QBuffer, QByteArray, QIODevice, QLocale, QProcess, QStandardPaths, Qt, QTimer, QUrl
from PyQt5.QtGui import QDesktopServices, QFont, QGuiApplication, QTextCursor
from PyQt5.QtWidgets import (QApplication, QCheckBox, QDialog, QHBoxLayout, QLabel, QMenu, QMessageBox, QPlainTextEdit,
                             QPushButton, QVBoxLayout)

from version import VERSION, STAND

HIER = os.path.dirname(os.path.abspath(__file__))
MARKE = "(gesetzt – nicht im Bericht)"
PROTOKOLL_GRENZE = 3000000          # so viele Bytes vom Ende des Protokolls kommen in den Bericht
BILDER_HOECHSTENS = 5
ABSTURZ_NAME = "DX-Expedition-Absturz.txt"      # hier schreibt Python bei einem harten Absturz hinein (dxmonitor.py)
ABSTURZ_GRENZE = 200000
ENDE_AB = (1, 3, 165)               # ab dieser Version schreibt das Programm sein normales Ende ins Protokoll

# Einstellungen, deren NAME auf ein Kennwort oder einen Schlüssel deutet (lieber eine zu viel als eine zu wenig)
_NAME_GEHEIM = re.compile(r"(?i)passw|kennwort|geheim|secret|token|seed|schl(?:ue|ü)ssel|key|^pw$|_pw$|pass\d+$")
# Werte, die das Programm selbst als geschützt ablegt
_WERT_GEHEIM = ("dpapi:", "b64:")
_WOERTER = r"password|passwd|passwort|kennwort|pwd|pw|api_key|apikey|key|token|secret|seed"
_PARAM = re.compile(r"(?i)\b(" + _WOERTER + r")=([^&\s\"'<>]+)")
_JSONWERT = re.compile(r"(?i)([\"'](?:" + _WOERTER + r")[\"']\s*:\s*[\"'])([^\"']*)([\"'])")
# Name eines Kontos in einem Windows-Pfad: bis zum nächsten Trennstrich (dann auch mit Leerzeichen), sonst das erste Wort
_BENUTZER_WIN = re.compile(r"(?i)([A-Z]:[\\/]+Users[\\/]+)(?:[^\\/\r\n\t\"'<>|:*?]+(?=[\\/])|[^\\/\s\"'<>|:*?]+)")
_BENUTZER_UNIX = re.compile(r"(/(?:home|Users)/)([^/\s\"'<>]+)")
_ONEDRIVE = re.compile(r"(OneDrive - )([^\\/\r\n\"'<>]+)")

STATION = ("MyCall", "MyGrid", "Rig", "CATSerialPort", "CATSerialRate", "CATDataBits", "CATStopBits", "CATHandshake",
           "CATForceDTR", "DTR", "CATForceRTS", "RTS", "CATNetworkPort", "CATUSBPort", "CATTCIPort", "PTTMethod", "PTTport",
           "Polling", "SplitMode", "DataMode", "TXAudioSource", "SoundInName", "AudioInputChannel", "SoundOutName",
           "AudioOutputChannel", "Font", "DecodedTextFont")
# Im Programmordner werden nur Dateien des Programms aufgeführt – was sonst dort liegt, geht niemanden etwas an
PROGRAMM_ENDUNGEN = (".py", ".pyw", ".json", ".ico")
PROGRAMM_DATEIEN = ("readme.md", "license", "versionen.txt", "cty.dat", "flags.zip", "installieren.bat", "start pruefen.bat",
                    "desktop-verknuepfung.bat", "dx expedition starten.bat", "wsjt-x dx expedition starten.bat")


def daten_ordner():
    return dxm_ordner.daten_ordner()


# ---------------------------------------------------------------------------
# Kennwörter, Schlüssel und Kontoname heraushalten
# ---------------------------------------------------------------------------
def _privat_url(pfad, name):
    """Adresse des eigenen Cloudlog-/Wavelog-Servers."""
    return "url" in name.lower() and re.search(r"cloudlog|wavelog", "/".join(pfad + [name]).lower()) is not None


def _leer(w):
    return w is None or w is False or w == "" or w == 0 or w == {} or w == []


def suchbar(w):
    """Soll dieser entfernte Wert auch im übrigen Bericht gesucht werden? Allerweltswörter und kurze Zahlen
    nicht – sonst würde aus jedem „true“ oder „1500“ im Protokoll ein „***“."""
    w = w.strip()
    if len(w) >= 6:
        return w.lower() not in ("default", "enabled", "disabled", "(none)")
    return len(w) >= 4 and not w.isdigit() and not w.isalpha()


def bereinigen(d):
    """Kopie der Einstellungen ohne Kennwörter und Schlüssel.
    Liefert (Kopie, Menge der entfernten Werte) – die Werte werden danach auch im übrigen Bericht gesucht."""
    weg = set()

    def sammeln(v):
        if isinstance(v, dict):
            for w in v.values():
                sammeln(w)
        elif isinstance(v, (list, tuple)):
            for w in v:
                sammeln(w)
        elif isinstance(v, bool):
            return
        elif isinstance(v, (str, int, float)) and suchbar(str(v)):
            weg.add(str(v))

    def lauf(v, pfad):
        if isinstance(v, dict):
            neu = {}
            for k, w in v.items():
                name = str(k)
                if (_NAME_GEHEIM.search(name) or _privat_url(pfad, name)
                        or (isinstance(w, str) and w.startswith(_WERT_GEHEIM))):
                    if _leer(w):
                        neu[k] = "" if isinstance(w, str) or w is None else w
                    else:
                        sammeln(w)
                        neu[k] = MARKE
                else:
                    neu[k] = lauf(w, pfad + [name])
            return neu
        if isinstance(v, (list, tuple)):
            aus = []
            for w in v:
                if isinstance(w, str) and w.startswith(_WERT_GEHEIM):
                    sammeln(w)
                    aus.append(MARKE)
                else:
                    aus.append(lauf(w, pfad))
            return aus
        return v

    return lauf(d, []), weg


def klartexte(E):
    """Die gespeicherten Schlüssel im Klartext (nur um sie im Bericht suchen und entfernen zu können)."""
    aus = set()
    m = getattr(E, "m", None) or {}
    try:
        import dxm_qrz
        for abschnitt in ("QRZ", "Cloudlog"):
            k = dxm_qrz.schluessel_lesen(m.get(abschnitt) or {})
            if k:
                aus.add(k)
    except Exception:
        pass
    try:
        import dxm_lotw
        k = dxm_lotw.kennwort_auspacken(((m.get("Upload") or {}).get("lotw") or {}).get("PW", "") or "")
        if k:
            aus.add(k)
    except Exception:
        pass
    return set(k for k in aus if len(k) >= 4)


def _heim_muster():
    """Sucht den eigenen Benutzerordner in jeder Schreibweise: „C:\\Users\\Name“, mit doppelten Rückstrichen (so steht
    er in Fehlermeldungen), mit Schrägstrichen, klein geschrieben und mit %20 für Leerzeichen."""
    teile = [t for t in re.split(r"[\\/]+", os.path.expanduser("~")) if t]
    if len(teile) < 2 or teile[-1].lower() in ("root", "users", "home"):
        return None
    name = "(?:%s|%s)" % (re.escape(teile[-1]), re.escape(quote(teile[-1])))
    return re.compile("(%s[\\\\/]+)%s" % ("[\\\\/]+".join(re.escape(t) for t in teile[:-1]), name), re.I)


def konto_weg(text):
    """Den Namen des Windows-Kontos aus Pfaden nehmen."""
    muster = _heim_muster()
    if muster is not None:
        text = muster.sub(lambda m: m.group(1) + "…", text)
    text = _BENUTZER_WIN.sub(lambda m: m.group(1) + "…", text)
    text = _BENUTZER_UNIX.sub(lambda m: m.group(1) + "…", text)
    return _ONEDRIVE.sub(lambda m: m.group(1) + "…", text)


def schwaerzen(text, werte):
    """Kennwörter und Schlüssel aus einem Text nehmen: die bekannten Werte (auch so, wie sie in einer Adresse
    stehen), Parameter wie „password=…“ und den Kontonamen in Pfaden."""
    if not isinstance(text, str) or not text:
        return text
    formen = set()
    for w in werte:
        for f in (w, quote(w, safe=""), quote_plus(w)):
            if len(f) >= 4:
                formen.add(f)
    for f in sorted(formen, key=len, reverse=True):
        if f in text:
            text = text.replace(f, "***")
    text = _PARAM.sub(lambda m: m.group(1) + "=***", text)
    text = _JSONWERT.sub(lambda m: m.group(1) + "***" + m.group(3), text)
    return konto_weg(text)


def _texte_schwaerzen(v, werte):
    """schwaerzen() für jeden Text in einer verschachtelten Einstellung."""
    if isinstance(v, dict):
        return {k: _texte_schwaerzen(w, werte) for k, w in v.items()}
    if isinstance(v, list):
        return [_texte_schwaerzen(w, werte) for w in v]
    if isinstance(v, str) and v != MARKE:
        return schwaerzen(v, werte)
    return v


# ---------------------------------------------------------------------------
# Teile des Berichts
# ---------------------------------------------------------------------------
def protokoll_ende(pfad, grenze=None):
    """Das Ende der Protokolldatei: (Text, Größe der ganzen Datei, gekürzt?)."""
    grenze = PROTOKOLL_GRENZE if grenze is None else grenze
    try:
        groesse = os.path.getsize(pfad)
        with open(pfad, "rb") as f:
            gekuerzt = groesse > grenze
            if gekuerzt:
                f.seek(groesse - grenze)
                roh = f.read()
                roh = roh.split(b"\n", 1)[1] if b"\n" in roh else roh       # angeschnittene erste Zeile weg
            else:
                roh = f.read()
        return roh.decode("utf-8", "replace"), groesse, gekuerzt
    except OSError as e:
        return "(Das Protokoll konnte nicht gelesen werden: %s)\n" % e, 0, False


def fingerabdruck(pfad):
    """Git-Fingerabdruck einer Datei – derselbe Wert, den GitHub für die Datei führt."""
    with open(pfad, "rb") as f:
        daten = f.read()
    return hashlib.sha1(b"blob %d\0" % len(daten) + daten).hexdigest()


def _zeit(sek):
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(sek))


def dateiliste(ordner=None):
    """Programmdateien mit Größe, Datum und Fingerabdruck. Daran sieht man, ob ein Update nur halb ankam
    oder eine Datei von Hand geändert wurde."""
    ordner = ordner or HIER
    zeilen = ["Programmdateien (Größe in Bytes, geändert, Git-Fingerabdruck)", ""]

    def eine(pfad, name):
        try:
            st = os.stat(pfad)
            fp = fingerabdruck(pfad)[:12] if st.st_size <= 40000000 else "-"
            zeilen.append("%-44s %10d  %s  %s" % (name, st.st_size, _zeit(st.st_mtime), fp))
        except OSError as e:
            zeilen.append("%-44s nicht lesbar: %s" % (name, e))

    try:
        namen = sorted(os.listdir(ordner), key=str.lower)
    except OSError as e:
        return "Der Programmordner konnte nicht gelesen werden: %s\n" % e
    for n in namen:
        p = os.path.join(ordner, n)
        if os.path.isfile(p) and (n.lower().endswith(PROGRAMM_ENDUNGEN) or n.lower() in PROGRAMM_DATEIEN):
            eine(p, n)
    for unter in ("widgets", "ui", "i18n", "decoder"):
        p = os.path.join(ordner, unter)
        if not os.path.isdir(p):
            zeilen.append("%-44s fehlt" % (unter + "/"))
            continue
        zeilen.append("")
        for n in sorted(os.listdir(p), key=str.lower):
            q = os.path.join(p, n)
            if os.path.isfile(q) and not n.endswith(".pyc"):
                eine(q, unter + "/" + n)
    zeilen.append("")
    for unter in ("hamlib-win64", "hamlib", "sounds", "flags", "_update_sicherung"):
        p = os.path.join(ordner, unter)
        if not os.path.isdir(p):
            zeilen.append("%-44s nicht vorhanden" % (unter + "/"))
            continue
        anzahl = summe = 0
        for wurzel, _dirs, dateien in os.walk(p):
            for n in dateien:
                anzahl += 1
                try:
                    summe += os.path.getsize(os.path.join(wurzel, n))
                except OSError:
                    pass
        zusatz = ""
        if unter == "_update_sicherung":
            try:
                zusatz = "  (" + ", ".join(sorted(os.listdir(p))[-6:]) + ")"
            except OSError:
                pass
        zeilen.append("%-44s %d Dateien, %d Bytes%s" % (unter + "/", anzahl, summe, zusatz))
    return "\n".join(zeilen) + "\n"


def _ja(b):
    return "ja" if b else "nein"


def _sicher(zeilen, titel, funktion):
    """Einen Abschnitt anhängen; ein Fehler darin darf den Bericht nicht verhindern."""
    zeilen.append("")
    zeilen.append(titel)
    zeilen.append("-" * len(titel))
    try:
        zeilen.extend(funktion())
    except Exception as e:
        zeilen.append("  (nicht ermittelbar: %s: %s)" % (type(e).__name__, e))


def _windows():
    # sys.getwindowsversion() statt platform.platform(): das zweite fragt unter Windows WMI ab und kann dabei hängen
    if os.name == "nt":
        v = sys.getwindowsversion()
        aus = ["  %s (Version %d.%d, Build %d%s)" % ("Windows 11" if v.build >= 22000 else "Windows 10" if v.major == 10 else "Windows",
                                                   v.major, v.minor, v.build, ", " + v.service_pack if v.service_pack else "")]
        rechner = os.environ.get("PROCESSOR_ARCHITEW6432") or os.environ.get("PROCESSOR_ARCHITECTURE") or "?"
    else:
        aus = ["  " + platform.platform()]
        rechner = platform.machine() or "?"
    aus.append("  Rechner: %s, %s Prozessorkerne" % (rechner, os.cpu_count() or "?"))
    aus.append("  Zeitzone: %s, UTC%+.1f h" % ("/".join(time.tzname), -(time.altzone if time.localtime().tm_isdst > 0 else time.timezone) / 3600.0))
    aus.append("  Sprache von Windows: %s" % QLocale.system().name())
    return aus


def _python():
    from PyQt5.QtCore import PYQT_VERSION_STR, QT_VERSION_STR
    aus = ["  Python %s (%d Bit)" % (platform.python_version(), 64 if sys.maxsize > 2 ** 32 else 32),
           "  %s" % sys.executable,
           "  PyQt5 %s, Qt %s" % (PYQT_VERSION_STR, QT_VERSION_STR)]
    try:
        import numpy
        aus.append("  numpy %s" % numpy.__version__)
    except Exception as e:
        aus.append("  numpy fehlt (%s)" % e)
    try:
        import importlib.util
        da = importlib.util.find_spec("PyQt5.QtWebEngineWidgets") is not None
    except Exception:
        da = False
    aus.append("  PyQtWebEngine (für den Reiter QRZ): %s" % ("vorhanden" if da else "nicht installiert"))
    return aus


def _bildschirme():
    aus = []
    haupt = QGuiApplication.primaryScreen()
    for s in QGuiApplication.screens():
        g, a = s.geometry(), s.availableGeometry()
        aus.append("  %s: %d x %d bei (%d, %d), nutzbar %d x %d, %.0f dpi, Faktor %.2f%s" % (
            s.name(), g.width(), g.height(), g.x(), g.y(), a.width(), a.height(), s.logicalDotsPerInch(),
            s.devicePixelRatio(), "  (Hauptbildschirm)" if haupt is not None and s.name() == haupt.name() else ""))
    f = QApplication.font()
    aus.append("  Schrift des Programms: %s, %s pt" % (f.family(), f.pointSizeF()))
    return aus


def sichtbare_fenster(ausser=()):
    aus = []
    for w in QApplication.topLevelWidgets():
        if not w.isVisible() or w in ausser or isinstance(w, QMenu):
            continue
        if w.windowType() in (Qt.ToolTip, Qt.Popup, Qt.SplashScreen):
            continue
        aus.append(w)
    return aus


def _fenster(win, ausser):
    aus = []
    for w in sichtbare_fenster(ausser):
        g = w.frameGeometry()
        art = []
        if w.isMaximized():
            art.append("maximiert")
        if w.isFullScreen():
            art.append("Vollbild")
        if w.isMinimized():
            art.append("minimiert")
        aus.append("  %s „%s“: %d x %d bei (%d, %d)%s%s" % (
            type(w).__name__, w.windowTitle(), g.width(), g.height(), g.x(), g.y(),
            "  [" + ", ".join(art) + "]" if art else "", "  (Hauptfenster)" if w is win else ""))
    return aus or ["  (keins sichtbar)"]


def _station(win):
    c = getattr(getattr(win, "E", None), "c", None) or {}
    aus = ["  %-20s = %s" % (k, c[k]) for k in STATION if k in c and c[k] not in ("", None)]
    cat = getattr(win, "cat", None)
    if cat is not None:
        aus.append("  Funkgerät verbunden: %s%s" % (_ja(getattr(cat, "verbunden", False)),
                                                    "  –  " + str(getattr(cat, "_status_text", "")) if getattr(cat, "_status_text", "") else ""))
    try:
        import dxm_cat
        aus.append("  Hamlib: %s" % (dxm_cat.hamlib_suchen() or "nicht gefunden"))
    except Exception as e:
        aus.append("  Hamlib: nicht ermittelbar (%s)" % e)
    return aus


def _ton(win):
    import dxm_empfang
    aus = []
    for titel, liste in (("Aufnahmegeräte", dxm_empfang.geraete), ("Wiedergabegeräte", dxm_empfang.ausgabe_geraete)):
        try:
            namen = liste()
        except Exception as e:
            namen = ["(nicht ermittelbar: %s)" % e]
        aus.append("  %s: %s" % (titel, " | ".join(namen) if namen else "(keine gefunden)"))
    return aus


def _zustand(win):
    aus = []
    for titel, name in (("Betriebsart", "mode"), ("Frequenz am Funkgerät (Hz)", "dial"), ("Periode (s)", "TRperiod"),
                        ("Monitor (Empfang) an", "monitoring"), ("Eigenes Rufzeichen", "my_call")):
        if hasattr(win, name):
            w = getattr(win, name)
            aus.append("  %-28s %s" % (titel + ":", _ja(w) if isinstance(w, bool) else w))
    knopf = getattr(win, "autoButton", None)
    if knopf is not None:
        aus.append("  %-28s %s" % ("„Tx aktivieren“ an:", _ja(knopf.isChecked())))
    m = getattr(getattr(win, "E", None), "m", None) or {}
    for titel, name in (("Sprache", "Sprache"), ("Dunkel", "Dunkel"), ("Neuer Wasserfall zeigt", "PanZeigt"),
                        ("Update beim Start suchen", "UpdateBeimStart"), ("Einstellungen übernommen aus", "Importiert")):
        if name in m:
            w = m[name]
            aus.append("  %-28s %s" % (titel + ":", _ja(w) if isinstance(w, bool) else w))
    empf = getattr(win, "empfang", None)
    if empf is not None and getattr(empf, "fehler", ""):
        aus.append("  %-28s %s" % ("Fehler im Empfang:", empf.fehler))
    return aus


# Zeilen aus der Zeit vor der Umbenennung (bis v1.3.165 mit „WSJT-X“ vor dem Namen) stehen weiter im Protokoll
_STARTZEILE = re.compile(r" Start: (?:WSJT-X )?DX Expedition v")


def letzter_start(protokoll):
    for zeile in reversed(protokoll.splitlines()):
        if _STARTZEILE.search(zeile):
            return zeile.strip()
    return ""


_AUFFAELLIG = re.compile(r"(?i)fehler|traceback|error|exception|unerwartet|fehlgeschlagen|abgebrochen|konnte nicht|geht nicht")
_KEIN_FEHLER = re.compile(r"Fehler=\{\}|\b0 Fehler\b")
_MIT_DATUM = re.compile(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d ")


def auffaellige_zeilen(protokoll, hoechstens=40):
    """Zeilen seit dem letzten Programmstart, die nach einem Fehler aussehen – mit den Folgezeilen einer
    mehrzeiligen Meldung. Die jüngsten zuletzt."""
    zeilen = protokoll.splitlines()
    ab = 0
    for i in range(len(zeilen) - 1, -1, -1):
        if _STARTZEILE.search(zeilen[i]):
            ab = i
            break
    aus, i = [], ab
    while i < len(zeilen):
        # „Fehler={}“ und „0 Fehler“ sind Erfolgsmeldungen, keine Fehler
        if _AUFFAELLIG.search(_KEIN_FEHLER.sub("", zeilen[i])):
            block = [zeilen[i][:400]]
            j = i + 1
            while j < len(zeilen) and not _MIT_DATUM.match(zeilen[j]) and len(block) < 30:
                block.append(zeilen[j][:400])
                j += 1
            aus.append(block)
            i = j
        else:
            i += 1
    aus = aus[-hoechstens:]
    return [("  " + z) for block in aus for z in block] or ["  (keine seit dem letzten Start)"]


_START = re.compile(r"(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) Start: (?:WSJT-X )?DX Expedition v([\d.]+)(?:.*· Prozess (\d+))?")
_ENDE = re.compile(r"(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) Ende: (?:WSJT-X )?DX Expedition v[\d.]+ · Prozess (\d+)")


def _version(text):
    try:
        return tuple(int(t) for t in text.strip(".").split("."))
    except ValueError:
        return ()


def programmlaeufe(protokoll, hoechstens=12, eigener=None):
    """Die letzten Programmläufe: wann gestartet, welche Version, wie beendet. Ein Lauf ohne „Ende“-Zeile ist
    abgebrochen (Absturz, Prozess von außen beendet, Rechner ausgeschaltet)."""
    eigener = str(os.getpid()) if eigener is None else str(eigener)
    laeufe = []
    for zeile in protokoll.splitlines():
        m = _START.match(zeile)
        if m:
            laeufe.append({"start": m.group(1), "v": m.group(2), "pid": m.group(3), "bis": m.group(1), "letzte": "", "fehler": 0})
            continue
        m = _ENDE.match(zeile)
        if m:
            # zum jüngsten Lauf mit dieser Prozessnummer, der noch kein Ende hat (zwei Fenster können sich überlappen)
            for lauf in reversed(laeufe):
                if lauf["pid"] == m.group(2) and "ende" not in lauf:
                    lauf["ende"] = m.group(1)
                    break
            continue
        if laeufe and _MIT_DATUM.match(zeile):
            laeufe[-1]["bis"], laeufe[-1]["letzte"] = zeile[:19], zeile[20:]
            if "Unerwarteter Fehler" in zeile:
                laeufe[-1]["fehler"] += 1
    if not laeufe:
        return ["  (kein Programmstart im Protokoll)"]
    neue = [x for x in laeufe if _version(x["v"]) >= ENDE_AB]
    offen = [x for x in neue if "ende" not in x and not (x is laeufe[-1] and x["pid"] == eigener)]
    aus = []
    for i, x in enumerate(laeufe[-hoechstens:]):
        if "ende" in x:
            wie = "bis %s  normal beendet" % x["ende"][11:]
        elif x is laeufe[-1] and x["pid"] == eigener:
            wie = "läuft (dieser Lauf)"
        elif _version(x["v"]) < ENDE_AB:
            wie = "bis %s  Ende nicht aufgezeichnet (erst ab v%s)" % (x["bis"][11:], ".".join(str(t) for t in ENDE_AB))
        else:
            wie = "bis %s  KEIN normales Ende – letzte Zeile: %s" % (x["bis"][11:], x["letzte"][:110] or "(nur die Startzeile)")
        if x["fehler"]:
            wie += "  ·  unerwartete Fehler: %d" % x["fehler"]
        aus.append("  %s  v%-9s %s" % (x["start"], x["v"], wie))
    aus.append("  Läufe ohne normales Ende: %d von %d (gezählt ab v%s, im ganzen Protokoll)" % (
        len(offen), len(neue), ".".join(str(t) for t in ENDE_AB)))
    return aus


def absturz_lesen(pfad=None):
    """Das Ende der Absturz-Datei als Text, „“ wenn es keine gibt."""
    pfad = pfad or os.path.join(daten_ordner(), ABSTURZ_NAME)
    try:
        with open(pfad, "rb") as f:
            roh = f.read()
    except OSError:
        return ""
    if len(roh) > ABSTURZ_GRENZE:
        roh = roh[-ABSTURZ_GRENZE:]
        roh = roh.split(b"\n", 1)[1] if b"\n" in roh else roh
    return roh.decode("utf-8", "replace")


def absturz_bloecke(text):
    """Die Läufe aus der Absturz-Datei, in denen wirklich etwas aufgezeichnet wurde: [[Kopfzeile, Zeile, …], …]"""
    bloecke, akt = [], None
    for z in text.splitlines():
        if z.startswith("=== Start "):
            akt = [z]
            bloecke.append(akt)
        elif z.strip():
            if akt is None:
                akt = ["=== (Anfang der Datei abgeschnitten)"]
                bloecke.append(akt)
            akt.append(z)
    return [b for b in bloecke if len(b) > 1]


def absturz_zeilen(text, hoechstens=3, zeilen=45):
    if not text.strip():
        return ["  (keine Aufzeichnung vorhanden – sie beginnt mit v%s)" % ".".join(str(t) for t in ENDE_AB)]
    starts = sum(1 for z in text.splitlines() if z.startswith("=== Start "))
    mit = absturz_bloecke(text)
    if not mit:
        return ["  keine aufgezeichnet (%d Programmstarts in der Aufzeichnung)" % starts]
    aus = ["  %d von %d Programmstarts mit Aufzeichnung – die jüngsten, vollständig in Absturz.txt:" % (len(mit), starts),
           "  Hinweis: Hier landen unter Windows auch Fehler aus Bibliotheken, die das Programm überstanden hat.",
           "  Ein Absturz war es nur, wenn derselbe Lauf oben kein normales Ende hat."]
    for b in mit[-hoechstens:]:
        aus += [""] + [("  " + z[:300]) for z in b[:zeilen]]
        if len(b) > zeilen:
            aus.append("  … (%d weitere Zeilen)" % (len(b) - zeilen))
    return aus


def bericht_text(win, beschreibung, protokoll, prot_groesse, prot_gekuerzt, bilder, ausser=(), absturz=""):
    z = ["Fehlerbericht DX Expedition",
         "===========================",
         "Programm:  v%s (%s)" % (VERSION, STAND),
         "Erstellt:  %s Ortszeit  (%s UTC)" % (time.strftime("%Y-%m-%d %H:%M:%S"), time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime())),
         "Programmordner: %s" % HIER,
         "Datenordner:    %s" % daten_ordner()]
    start = letzter_start(protokoll)
    if start:
        z.append("Letzter Start laut Protokoll: %s" % start)
    z += ["", "Beschreibung", "------------"]
    z += [("  " + t) for t in (beschreibung.strip() or "(keine Beschreibung eingegeben)").splitlines()]
    _sicher(z, "Windows", _windows)
    _sicher(z, "Python und Bibliotheken", _python)
    _sicher(z, "Bildschirme und Schrift", _bildschirme)
    _sicher(z, "Offene Fenster", lambda: _fenster(win, ausser))
    _sicher(z, "Station und Funkgerät", lambda: _station(win))
    _sicher(z, "Tonkarten", lambda: _ton(win))
    _sicher(z, "Zustand", lambda: _zustand(win))
    _sicher(z, "Auffällige Zeilen im Protokoll seit dem letzten Start", lambda: auffaellige_zeilen(protokoll))
    _sicher(z, "Programmläufe laut Protokoll", lambda: programmlaeufe(protokoll))
    _sicher(z, "Harte Abstürze", lambda: absturz_zeilen(absturz))
    z += ["", "In dieser ZIP-Datei", "-------------------",
          "  Bericht.txt         diese Datei",
          "  Einstellungen.json  alle Einstellungen, Kennwörter und Schlüssel als „%s“" % MARKE,
          "  Protokoll.txt       %s" % ("die letzten %d von %d Bytes der Protokolldatei" % (len(protokoll.encode("utf-8")), prot_groesse)
                                        if prot_gekuerzt else "die ganze Protokolldatei (%d Bytes)" % prot_groesse),
          "  Dateien.txt         Programmdateien mit Größe und Fingerabdruck",
          "  Absturz.txt         %s" % ("Aufzeichnung harter Abstürze" if absturz_bloecke(absturz) else "nicht dabei (nichts aufgezeichnet)"),
          "  Bilder der Fenster: %s" % (", ".join(bilder) if bilder else "keine (abgewählt)"),
          "",
          "Nicht enthalten: Kennwörter, Schlüssel, der Name des Windows-Kontos und das Logbuch."]
    return "\n".join(z) + "\n"


def _png(widget):
    bild = widget.grab()
    daten = QByteArray()
    puffer = QBuffer(daten)
    puffer.open(QIODevice.WriteOnly)
    bild.save(puffer, "PNG")
    puffer.close()
    return bytes(daten)


def ziel_ordner():
    """Desktop – oder, wenn dort nichts geschrieben werden kann, Dokumente bzw. der Datenordner."""
    for ort in (QStandardPaths.DesktopLocation, QStandardPaths.DocumentsLocation):
        p = QStandardPaths.writableLocation(ort)
        if p and os.path.isdir(p) and os.access(p, os.W_OK):
            return p
    p = daten_ordner()
    os.makedirs(p, exist_ok=True)
    return p


def erstellen(win, beschreibung, mit_bildern=True, ordner=None, ausser=()):
    """Legt die ZIP-Datei an und liefert (Pfad, Text von Bericht.txt)."""
    E = getattr(win, "E", None)
    einst, werte = bereinigen(getattr(E, "d", None) or {})
    werte |= klartexte(E)
    einst = _texte_schwaerzen(einst, werte)
    protokoll, groesse, gekuerzt = protokoll_ende(os.path.join(daten_ordner(), "DX-Expedition.log"))
    protokoll = schwaerzen(protokoll, werte)
    bilder = []
    if mit_bildern:
        fenster = [win] + [w for w in sichtbare_fenster(ausser) if w is not win and not isinstance(w, QDialog)]
        for i, w in enumerate(fenster[:BILDER_HOECHSTENS]):
            try:
                bilder.append(("Fenster-%d.png" % (i + 1), _png(w)))
            except Exception:
                pass
    absturz = schwaerzen(absturz_lesen(), werte)
    bericht = schwaerzen(bericht_text(win, beschreibung, protokoll, groesse, gekuerzt, [n for n, _ in bilder], ausser, absturz), werte)
    dateien = schwaerzen(dateiliste(), werte)
    ordner = ordner or ziel_ordner()
    basis = os.path.join(ordner, "DX-Expedition-Fehlerbericht_%s" % time.strftime("%Y-%m-%d_%H%M%S"))
    pfad, nr = basis + ".zip", 2
    while os.path.exists(pfad):                     # zwei Berichte in derselben Sekunde
        pfad, nr = "%s-%d.zip" % (basis, nr), nr + 1

    def crlf(t):
        return t.replace("\r\n", "\n").replace("\n", "\r\n").encode("utf-8")

    with zipfile.ZipFile(pfad + ".teil", "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("Bericht.txt", crlf(bericht))
        zf.writestr("Einstellungen.json", crlf(json.dumps(einst, ensure_ascii=False, indent=1, sort_keys=True, default=str)))
        zf.writestr("Protokoll.txt", crlf(protokoll))
        zf.writestr("Dateien.txt", crlf(dateien))
        if absturz_bloecke(absturz):
            zf.writestr("Absturz.txt", crlf(absturz))
        for name, daten in bilder:
            zf.writestr(name, daten)
    os.replace(pfad + ".teil", pfad)
    return pfad, bericht


# ---------------------------------------------------------------------------
# Fenster
# ---------------------------------------------------------------------------
def im_ordner_zeigen(pfad):
    if os.name == "nt":
        if QProcess.startDetached("explorer.exe", ["/select,", os.path.normpath(pfad)]):
            return
    QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(pfad)))


def issues_adresse():
    try:
        import dxm_update
        return "https://github.com/%s/%s/issues" % (dxm_update.KONTO, dxm_update.REPO)
    except Exception:
        return "https://github.com/Amateurfunk-Gruppe/DX-Expedition/issues"


class Ergebnis(QDialog):
    """Zeigt, wo der Bericht liegt und was in Bericht.txt steht."""

    def __init__(self, win, pfad, bericht):
        super().__init__(win)
        self.setWindowTitle("Fehlerbericht erstellt")
        self.pfad = pfad
        v = QVBoxLayout(self)
        kopf = QLabel("Der Bericht liegt hier:")
        v.addWidget(kopf)
        ort = QLabel(pfad)
        ort.setTextInteractionFlags(Qt.TextSelectableByMouse)
        ort.setWordWrap(True)
        f = ort.font()
        f.setBold(True)
        ort.setFont(f)
        v.addWidget(ort)
        tun = QLabel("Schicke diese Datei an Dietmar (DN9REH) oder hänge sie auf GitHub unter „Issues“ an. "
                     "Auf GitHub kann sie jeder sehen.")
        tun.setWordWrap(True)
        v.addWidget(tun)
        v.addSpacing(6)
        v.addWidget(QLabel("Das steht in Bericht.txt (Einstellungen und Protokoll liegen in der ZIP-Datei daneben):"))
        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        self.text.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.text.setFont(QFont("Consolas", 9))
        self.text.document().setPlainText(bericht)        # unverändert zeigen, auch in der englischen Oberfläche
        v.addWidget(self.text, 1)
        QTimer.singleShot(0, self._nach_oben)
        h = QHBoxLayout()
        self.ordner = QPushButton("Im Ordner zeigen")
        self.ordner.clicked.connect(lambda: im_ordner_zeigen(self.pfad))
        self.github = QPushButton("GitHub „Issues“ öffnen")
        self.github.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(issues_adresse())))
        zu = QPushButton("Schließen")
        zu.setDefault(True)
        zu.clicked.connect(self.accept)
        h.addWidget(self.ordner)
        h.addWidget(self.github)
        h.addStretch(1)
        h.addWidget(zu)
        v.addLayout(h)
        self.resize(820, 620)


    def _nach_oben(self):
        self.text.moveCursor(QTextCursor.Start)
        self.text.verticalScrollBar().setValue(0)

    def showEvent(self, e):
        super().showEvent(e)
        self._nach_oben()


class Fehlerbericht(QDialog):
    def __init__(self, win, log=None):
        super().__init__(win)
        self.win = win
        self.log = log
        self.setWindowTitle("Fehlerbericht erstellen")
        v = QVBoxLayout(self)
        frage = QLabel("Beschreibe kurz, was nicht geht: Was hast du gemacht, was sollte passieren und was ist stattdessen passiert?")
        frage.setWordWrap(True)
        v.addWidget(frage)
        self.text = QPlainTextEdit()
        self.text.setPlaceholderText("Zum Beispiel: Ich habe unter Einstellungen → Allgemein eine andere Schrift gewählt. "
                                     "Im Fenster „Bandaktivität“ ist die Schrift aber gleich geblieben.")
        self.text.setTabChangesFocus(True)
        v.addWidget(self.text, 1)
        self.fehlt = QLabel("Bitte schreibe zuerst ein paar Worte dazu, was nicht geht.")
        self.fehlt.setStyleSheet("color:#b91c1c; font-weight:bold")
        self.fehlt.setVisible(False)
        v.addWidget(self.fehlt)
        self.bilder = QCheckBox("Bilder der Programmfenster beilegen")
        self.bilder.setChecked(True)
        v.addWidget(self.bilder)
        info = QLabel("In den Bericht kommen: Programm- und Windows-Version, Bildschirm, Geräte, deine Einstellungen und das "
                      "Ende des Protokolls. Nicht hinein kommen: Kennwörter und Schlüssel (QRZ, LoTW, eQSL, Cloudlog), "
                      "der Name deines Windows-Kontos und dein Logbuch. Die Datei wird auf dem Desktop angelegt und nicht verschickt.")
        info.setWordWrap(True)
        info.setStyleSheet("color:#475569")
        v.addWidget(info)
        h = QHBoxLayout()
        h.addStretch(1)
        self.los = QPushButton("Bericht erstellen")
        self.los.setDefault(True)
        self.los.clicked.connect(self.erstellen)
        ab = QPushButton("Abbrechen")
        ab.clicked.connect(self.reject)
        h.addWidget(self.los)
        h.addWidget(ab)
        v.addLayout(h)
        self.resize(620, 420)
        self.pfad = ""
        self.bericht = ""

    def erstellen(self):
        beschreibung = self.text.toPlainText().strip()
        if not beschreibung:
            self.fehlt.setVisible(True)
            self.text.setFocus()
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self.pfad, self.bericht = erstellen(self.win, beschreibung, self.bilder.isChecked(), ausser=(self,))
        except Exception as e:
            QApplication.restoreOverrideCursor()
            QMessageBox.warning(self, "Fehlerbericht erstellen", "Der Bericht konnte nicht erstellt werden:\n%s" % e)
            return
        QApplication.restoreOverrideCursor()
        if self.log:
            try:
                self.log("Fehlerbericht erstellt: %s (%d kB)" % (os.path.basename(self.pfad), os.path.getsize(self.pfad) // 1000))
            except Exception:
                pass
        self.accept()


def zeigen(win, log=None):
    """Hilfe → Fehlerbericht erstellen …"""
    dlg = Fehlerbericht(win, log)
    if dlg.exec_() == QDialog.Accepted and dlg.pfad:
        Ergebnis(win, dlg.pfad, dlg.bericht).exec_()
