# -*- coding: utf-8 -*-
"""CW-Konsole starten (Doppelklick). Ohne Konsolenfenster."""
import os
import sys
import traceback

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HIER)
os.chdir(HIER)

# Abstürze (auch in DLLs) in eine Datei schreiben – ohne Konsolenfenster sähe man sonst nichts.
DATEN = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~/.config"), "CW-Konsole")
try:
    import faulthandler
    import time as _zeit
    os.makedirs(DATEN, exist_ok=True)
    _absturz = open(os.path.join(DATEN, "Absturz.txt"), "a", encoding="utf-8")
    _absturz.write("\n--- Start %s ---\n" % _zeit.strftime("%Y-%m-%d %H:%M:%S"))
    _absturz.flush()
    faulthandler.enable(_absturz)
except Exception:
    pass


def meldung(text):
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, "CW-Konsole", 0x40)
    except Exception:
        print(text)


try:
    import PyQt5  # noqa: F401
    import numpy  # noqa: F401
except ImportError:
    meldung("Für die CW-Konsole fehlen noch Bibliotheken (PyQt5, numpy).\n\n"
            "Bitte einmal „Installieren.bat“ im Ordner doppelklicken und danach die CW-Konsole neu starten.")
    sys.exit(1)

def _fehler_melden(art, wert, tb):
    """Fehler, die im laufenden Programm auftreten: ins Protokoll und anzeigen, statt still abzustürzen."""
    t = "".join(traceback.format_exception(art, wert, tb))
    try:
        cwk_main.log("Fehler: " + t)
    except Exception:
        pass
    try:
        from PyQt5.QtWidgets import QApplication, QMessageBox
        if QApplication.instance() is not None:
            QMessageBox.warning(None, "CW-Konsole", "Es ist ein Fehler aufgetreten (steht auch im Protokoll):\n\n" + t[-1200:])
    except Exception:
        pass


sys.excepthook = _fehler_melden

try:
    import cwk_main
    code = cwk_main.main()
    # sofort beenden – ein Thread, der in einem hängenden Treiber steckt, hielte das Programm sonst am Leben
    sys.stdout.flush() if sys.stdout else None
    os._exit(code or 0)
except SystemExit:
    raise
except Exception:
    t = traceback.format_exc()
    try:
        cwk_main.log("Startfehler: " + t)
    except Exception:
        pass
    meldung("Die CW-Konsole konnte nicht starten:\n\n" + t[-1500:])
