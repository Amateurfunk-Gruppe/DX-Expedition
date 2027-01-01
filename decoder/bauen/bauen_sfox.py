# -*- coding: utf-8 -*-
"""Baut dxm_sfox (SuperFox-Empfänger) aus dem Quelltext von WSJT-X.

1. Quelltext holen:   git clone --depth 1 -b v3.2.0-rc1 https://github.com/WSJTX/wsjtx.git   (Ordner lib)
2. Linux:    python bauen_sfox.py <wsjtx>/lib gfortran build/linux
   Windows:  python bauen_sfox.py <wsjtx>/lib x86_64-w64-mingw32-gfortran build/win "<Ordner>/libfftw3f-3.dll.a -static -s"
   Die Windows-Fassung braucht libfftw3f-3.dll neben sich (liegt schon im Ordner decoder).
Der Quelltext von WSJT-X wird unverändert übersetzt; dazu kommen nur dxm_sfox.f90 und dxm_sfox_hilfe.c.
Mit „sfoxsim“ als fünfter Angabe entsteht stattdessen der Simulator von WSJT-X (Testsignale).
"""
import glob
import os
import re
import subprocess
import sys

HIER = os.path.dirname(os.path.abspath(__file__))
QUELLE = HIER if os.path.isfile(os.path.join(HIER, "dxm_sfox.f90")) else os.path.join(HIER, "..", "Quelltext")
SRC = os.path.abspath(sys.argv[1])
FC = sys.argv[2] if len(sys.argv) > 2 else "gfortran"
OUT = os.path.abspath(sys.argv[3] if len(sys.argv) > 3 else "build/linux")
LIBS = sys.argv[4].split() if len(sys.argv) > 4 else ["-lfftw3f"]
SIM = len(sys.argv) > 5 and sys.argv[5] == "sfoxsim"
os.makedirs(OUT, exist_ok=True)
SF = os.path.join(SRC, "superfox")
# C-Teile des SuperFox-Decoders (wie in CMakeLists.txt von WSJT-X)
C_TEILE = [os.path.join(SF, "qpc", n) for n in ("dbgprintf.c", "nhash2.c", "np_qpc.c", "np_rnd.c", "qpc_fwht.c",
                                                 "qpc_n127k50q128.c", "qpc_subs.c")]
C_TEILE.append(os.path.join(SRC, "lookup3.c"))       # Hash-Funktion (ab WSJT-X 3.2 in eigener Datei)
if SIM:
    C_TEILE.append(os.path.join(SRC, "gran.c"))      # Rauschen für den Simulator
C_TEILE = [f for f in C_TEILE if os.path.isfile(f)] + [os.path.join(QUELLE, "dxm_sfox_hilfe.c")]

# Module und Unterprogramme im Quelltext finden
module, teile = {}, {}
for ordner in ("superfox", os.path.join("superfox", "qpc"), "77bit", "ft8", "ft2", "."):
    for f in sorted(glob.glob(os.path.join(SRC, ordner, "*.f90"))):
        t = open(f, encoding="utf-8", errors="ignore").read()
        if re.search(r"^\s*program\s+\w+", t, re.M | re.I):
            continue
        im_modul = False
        for z in t.splitlines():
            m = re.match(r"\s*module\s+(?!procedure)(\w+)\s*$", z, re.I)
            if m:
                module.setdefault(m.group(1).lower(), f)
                im_modul = True
                continue
            if re.match(r"\s*end\s*module", z, re.I):
                im_modul = False
            m = re.match(r"\s*(?:(?:real|integer|logical|complex|character|recursive|pure|elemental)\S*(?:\s*\([^)]*\))?\s+)*(?:subroutine|function)\s+(\w+)", z, re.I)
            if m and not im_modul:
                teile.setdefault(m.group(1).lower(), f)
            m = re.match(r"\s*entry\s+(\w+)", z, re.I)
            if m and not im_modul:
                teile.setdefault(m.group(1).lower(), f)


def braucht(f):
    t = open(f, encoding="utf-8", errors="ignore").read()
    return [m.lower() for m in re.findall(r"^\s*use\s+(?:,\s*intrinsic\s*::\s*)?(\w+)", t, re.M | re.I) if m.lower() in module]


reihe = []


def dazu(f, spur=()):
    if f in reihe or f in spur:
        return
    for m in braucht(f):
        if module[m] != f:
            dazu(module[m], spur + (f,))
    reihe.append(f)


def uebersetzen(f):
    o = os.path.join(OUT, re.sub(r"\.(f90|c|cpp)$", "", os.path.basename(f)) + ("_c.o" if not f.endswith(".f90") else ".o"))
    if os.path.exists(o) and os.path.getmtime(o) > os.path.getmtime(f):
        return o
    if f.endswith(".f90"):
        cmd = [FC, "-c", os.path.basename(f), "-o", o, "-O2", "-fmax-array-constructor=1000000", "-ffree-line-length-none", "-fno-second-underscore",
               "-fno-range-check", "-w", "-J" + OUT, "-I" + OUT, "-I" + SRC, "-I" + SF, "-I" + os.path.join(SRC, "ft8"), "-I" + os.path.join(SRC, "77bit")]
    else:
        cmd = [FC.replace("gfortran", "gcc"), "-O2", "-I" + os.path.join(SF, "qpc"), "-I" + SRC, "-c", os.path.basename(f), "-o", o]
    r = subprocess.run(cmd, cwd=os.path.dirname(f), capture_output=True, text=True)
    if r.returncode:
        sys.exit("Übersetzen fehlgeschlagen: %s\n%s" % (f, r.stderr[-3000:]))
    return o


name = "sfoxsim" if SIM else "dxm_sfox"
haupt = os.path.join(SF, "sfoxsim.f90") if SIM else os.path.join(QUELLE, "dxm_sfox.f90")
exe = os.path.join(OUT, name + (".exe" if "mingw" in FC else ""))
dazu(haupt)
for _ in range(40):
    objekte = [uebersetzen(f) for f in reihe] + [uebersetzen(f) for f in C_TEILE]
    r = subprocess.run([FC, "-o", exe] + objekte + LIBS, capture_output=True, text=True)
    if r.returncode == 0:
        print("gebaut:", exe, os.path.getsize(exe), "Bytes aus", len(reihe) + len(C_TEILE), "Dateien")
        break
    neu = [n for n in {teile.get(u.lower()) for u in re.findall(r"undefined reference to `(\w+?)_?'", r.stderr)} if n and n not in reihe]
    if not neu:
        sys.exit(r.stderr[-3000:])
    for f in sorted(neu):
        dazu(f)
else:
    sys.exit("nicht fertig geworden")
