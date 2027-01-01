# -*- coding: utf-8 -*-
"""Baut dxm_fldigi (MFSK, THOR und DominoEX: Sendesignal und Empfang).

Gerechnet wird mit den Betriebsarten aus fldigi – unverändert. Das Gerüst (Ordner geruest neben dxm_fldigi.cpp)
ersetzt fldigis Oberfläche und Soundkarte.
1. Quelltext holen:   git clone https://github.com/w1hkj/fldigi.git
2. Linux:    python bauen_fldigi.py <fldigi>/src g++ build/linux
   Windows:  python bauen_fldigi.py <fldigi>/src x86_64-w64-mingw32-g++-posix build/win "-static -s"
Die Dateien aus fldigi werden dazu in den Bauordner kopiert (so findet der Übersetzer das Gerüst statt fldigis
eigener Oberfläche). Das Programm braucht keine weiteren Dateien.
"""
import os
import shutil
import subprocess
import sys

HIER = os.path.dirname(os.path.abspath(__file__))
QUELLE = HIER if os.path.isfile(os.path.join(HIER, "dxm_fldigi.cpp")) else os.path.join(HIER, "..", "Quelltext")
SRC = os.path.abspath(sys.argv[1])
CXX = sys.argv[2] if len(sys.argv) > 2 else "g++"
OUT = os.path.abspath(sys.argv[3] if len(sys.argv) > 3 else "build/linux")
ZUSATZ = sys.argv[4].split() if len(sys.argv) > 4 else []

KOEPFE = ["mfsk.h", "thor.h", "dominoex.h", "filters.h", "fftfilt.h", "gfft.h", "viterbi.h", "interleave.h",
          "mfskvaricode.h", "thorvaricode.h", "dominovar.h", "mbuffer.h", "complex.h", "globals.h", "misc.h", "ascii.h"]
TEILE = ["mfsk/mfsk.cxx", "mfsk/interleave.cxx", "mfsk/mfskvaricode.cxx", "thor/thor.cxx", "thor/thorvaricode.cxx",
         "dominoex/dominoex.cxx", "dominoex/dominovar.cxx", "filters/filters.cxx", "filters/fftfilt.cxx",
         "filters/viterbi.cxx", "misc/misc.cxx"]

if not os.path.isfile(os.path.join(SRC, "mfsk", "mfsk.cxx")):
    sys.exit("mfsk.cxx nicht gefunden in " + SRC)
os.makedirs(os.path.join(OUT, "FL"), exist_ok=True)
for k in KOEPFE:
    shutil.copy(os.path.join(SRC, "include", k), OUT)
for t in TEILE:
    shutil.copy(os.path.join(SRC, t), OUT)
geruest = os.path.join(QUELLE, "geruest")
for name in os.listdir(geruest):                            # zuletzt: das Gerüst (auch die Platzhalter *-pic.cxx)
    p = os.path.join(geruest, name)
    if os.path.isdir(p):
        for n in os.listdir(p):
            shutil.copy(os.path.join(p, n), os.path.join(OUT, name))
    else:
        shutil.copy(p, OUT)
shutil.copy(os.path.join(QUELLE, "dxm_fldigi.cpp"), OUT)
exe = os.path.join(OUT, "dxm_fldigi" + (".exe" if "mingw" in CXX else ""))
quellen = ["dxm_fldigi.cpp"] + [os.path.basename(t) for t in TEILE]
r = subprocess.run([CXX, "-O2", "-w", "-I.", "-o", exe] + quellen + ZUSATZ, capture_output=True, text=True, cwd=OUT)
if r.returncode:
    sys.exit("Übersetzen fehlgeschlagen:\n" + r.stderr[-3000:])
print("gebaut:", exe, os.path.getsize(exe), "Bytes")
