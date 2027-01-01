# -*- coding: utf-8 -*-
"""Baut dxm_mt63 (MT63: Sendesignal und Empfang).

Gerechnet wird mit dem MT63-Kern von Pawel Jalocha, wie er im Quelltext von fldigi liegt – unverändert.
1. Quelltext holen:   git clone https://github.com/w1hkj/fldigi.git
   (gebraucht werden src/mt63/mt63base.cxx, dsp.cxx, die .dat-Dateien daneben und src/include/mt63base.h, dsp.h)
2. Linux:    python bauen_mt63.py <fldigi>/src g++ build/linux
   Windows:  python bauen_mt63.py <fldigi>/src x86_64-w64-mingw32-g++-posix build/win "-static -s"
Das Programm braucht keine weiteren Dateien.
"""
import os
import subprocess
import sys

HIER = os.path.dirname(os.path.abspath(__file__))
QUELLE = HIER if os.path.isfile(os.path.join(HIER, "dxm_mt63.cpp")) else os.path.join(HIER, "..", "Quelltext")
SRC = os.path.abspath(sys.argv[1])
CXX = sys.argv[2] if len(sys.argv) > 2 else "g++"
OUT = os.path.abspath(sys.argv[3] if len(sys.argv) > 3 else "build/linux")
ZUSATZ = sys.argv[4].split() if len(sys.argv) > 4 else []
mt63 = os.path.join(SRC, "mt63")
if not os.path.isfile(os.path.join(mt63, "mt63base.cxx")):
    sys.exit("mt63base.cxx nicht gefunden in " + mt63)
os.makedirs(OUT, exist_ok=True)
# fldigi bindet überall config.h ein (Ergebnis seines configure-Laufs); hier genügt eine leere Datei
with open(os.path.join(OUT, "config.h"), "w") as f:
    f.write("/* leer: dxm_mt63 braucht keine Einstellungen aus configure */\n")
exe = os.path.join(OUT, "dxm_mt63" + (".exe" if "mingw" in CXX else ""))
r = subprocess.run([CXX, "-O2", "-w", "-I" + OUT, "-I" + os.path.join(SRC, "include"), "-I" + mt63, "-o", exe,
                    os.path.join(QUELLE, "dxm_mt63.cpp"), os.path.join(mt63, "mt63base.cxx"), os.path.join(mt63, "dsp.cxx")] + ZUSATZ,
                   capture_output=True, text=True)
if r.returncode:
    sys.exit("Übersetzen fehlgeschlagen:\n" + r.stderr[-3000:])
print("gebaut:", exe, os.path.getsize(exe), "Bytes")
