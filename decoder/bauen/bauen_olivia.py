# -*- coding: utf-8 -*-
"""Baut dxm_olivia (Olivia und Contestia: Sendesignal und Empfang).

Gerechnet wird mit der Bibliothek von Pawel Jalocha, wie sie im Quelltext von fldigi liegt – unverändert.
1. Quelltext holen:   git clone https://github.com/w1hkj/fldigi.git   (gebraucht wird nur src/include/jalocha)
2. Linux:    python bauen_olivia.py <fldigi>/src g++ build/linux
   Windows:  python bauen_olivia.py <fldigi>/src x86_64-w64-mingw32-g++-posix build/win "-static -s"
Das Programm braucht keine weiteren Dateien.
"""
import os
import subprocess
import sys

HIER = os.path.dirname(os.path.abspath(__file__))
QUELLE = HIER if os.path.isfile(os.path.join(HIER, "dxm_olivia.cpp")) else os.path.join(HIER, "..", "Quelltext")
SRC = os.path.abspath(sys.argv[1])
CXX = sys.argv[2] if len(sys.argv) > 2 else "g++"
OUT = os.path.abspath(sys.argv[3] if len(sys.argv) > 3 else "build/linux")
ZUSATZ = sys.argv[4].split() if len(sys.argv) > 4 else []
kopf = os.path.join(SRC, "include", "jalocha")
if not os.path.isfile(os.path.join(kopf, "pj_mfsk.h")):
    sys.exit("pj_mfsk.h nicht gefunden in " + kopf)
os.makedirs(OUT, exist_ok=True)
exe = os.path.join(OUT, "dxm_olivia" + (".exe" if "mingw" in CXX else ""))
r = subprocess.run([CXX, "-O2", "-w", "-I" + kopf, "-o", exe, os.path.join(QUELLE, "dxm_olivia.cpp")] + ZUSATZ,
                   capture_output=True, text=True)
if r.returncode:
    sys.exit("Übersetzen fehlgeschlagen:\n" + r.stderr[-3000:])
print("gebaut:", exe, os.path.getsize(exe), "Bytes")
