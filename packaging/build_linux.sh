#!/bin/bash
# DX Expedition für Linux (x86_64) bauen: dist/DX Expedition/ und ein .tar.gz zum Weitergeben.
#
# Gedacht für eine ältere Distribution (Ubuntu 22.04, glibc 2.35): Was dort gebaut ist, läuft auf jeder
# Distribution mit gleicher oder neuerer glibc (Ubuntu 22.04+, Debian 12+, Fedora 36+, Mint 21+ …).
# Aufruf:  packaging/build_linux.sh
# Fehlende Pakete zum Bauen werden mit sudo installiert (apt). Quelltexte für Decoder und Hamlib werden
# geholt (Stände wie in decoder/LIESMICH.txt bzw. HAMLIB unten), alles landet in packaging/build.
set -euo pipefail

HIER="$(cd "$(dirname "$0")" && pwd)"
WURZEL="$(cd "$HIER/.." && pwd)"
BAU="$HIER/build"
DIST="$HIER/dist"
NAME="DX Expedition"
ARCH="$(uname -m)"
VERSION="$(sed -n 's/^VERSION = "\(.*\)"/\1/p' "$WURZEL/version.py")"
HAMLIB=4.7.2                     # wie Homebrew für die Mac-App
HAMLIB_SHA256=ae1fcf2dbc80ea0786ea8f047b09399c3f7737d1930442f61a031708ed33e88f
TRIPEL="$(gcc -dumpmachine 2>/dev/null || echo x86_64-linux-gnu)"

echo "== DX Expedition $VERSION für Linux $ARCH ($(ldd --version | head -1))"
mkdir -p "$BAU"

# ---- 0. Pakete zum Bauen ----
# gfortran/g++ und fftw (Decoder), libusb (Hamlib), PortAudio (Soundkarte), Python mit venv,
# die xcb-Bibliotheken des Qt-Fensters (werden mitgeliefert) und Xvfb für den Starttest.
PAKETE="git curl gfortran g++ make pkg-config libfftw3-dev libusb-1.0-0-dev libportaudio2 xvfb xauth
        libxcb-cursor0 libxcb-icccm4 libxcb-image0 libxcb-keysyms1 libxcb-render-util0 libxcb-xinerama0
        libxcb-xkb1 libxkbcommon-x11-0 libxcb-shape0 libxcb-randr0 libgl1 libegl1 libfontconfig1 libdbus-1-3"
if [ -n "${PYTHON:-}" ]; then PY="$PYTHON"
elif command -v python3.13 >/dev/null; then PY=python3.13
else PY=python3; fi
case "$PY" in python3.1[0-9]) PAKETE="$PAKETE $PY-venv $PY-dev" ;; *) PAKETE="$PAKETE python3-venv" ;; esac
FEHLT=""
for p in $PAKETE; do dpkg -s "$p" >/dev/null 2>&1 || FEHLT="$FEHLT $p"; done
if [ -n "$FEHLT" ]; then
  echo "== installiere:$FEHLT"
  sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq $FEHLT
fi

# ---- 1. Decoder (ganz statisch: laufen auf jeder Distribution, brauchen kein gfortran) ----
holen() {   # holen <Ordner> <Adresse> <Commit>
  if [ ! -d "$1" ]; then git clone -q "$2" "$1"; fi
  git -C "$1" -c advice.detachedHead=false checkout -q "$3"
}
if [ -z "${WSJTX_LIB:-}" ]; then
  [ -d "$BAU/wsjtx/lib" ] || git clone -q --depth 1 --branch v3.0.2 https://github.com/WSJTX/wsjtx.git "$BAU/wsjtx"
  export WSJTX_LIB="$BAU/wsjtx/lib"
fi
FFTW="/usr/lib/$TRIPEL/libfftw3f.a"
LIBS="-static $FFTW"
mkdir -p "$BAU/decoder"
for s in resolve resolve_tx resolve_tx_alle; do
  (cd "$WURZEL/decoder/bauen" && "$PY" "$s.py" gfortran "$BAU/obj/$s" "$LIBS" | grep -E "LINK|FAIL" || true)
done
LQ_LIB="${LQ_LIB:-$BAU/lq_lib}";   [ -n "${LQ_LIB_FERTIG:-}" ] || holen "$LQ_LIB" https://github.com/lquesada/lq_lib 03a16db
JS8_SRC="${JS8_SRC:-$BAU/js8call}"; [ -n "${JS8_FERTIG:-}" ] || holen "$JS8_SRC" https://github.com/js8call/js8call a7ff1be
WSJTX_JTTY="${WSJTX_JTTY:-$BAU/wsjtx-beta14}"
[ -d "$WSJTX_JTTY" ] || git clone -q --depth 1 -b v3.3.0-beta14 https://github.com/WSJTX/wsjtx.git "$WSJTX_JTTY"
(cd "$WURZEL/decoder/bauen" && "$PY" bauen_lq.py "$LQ_LIB" g++ "$BAU/obj/lq" "-static -s" | grep -E "gebaut|error" || true)
(cd "$WURZEL/decoder/bauen" && "$PY" bauen_js8.py "$JS8_SRC/lib" gfortran "$BAU/obj/js8" "$LIBS" | grep -E "gebaut|FEHL|error" || true)
(cd "$WURZEL/decoder/bauen" && "$PY" bauen_jtty.py "$WSJTX_JTTY/lib" gfortran "$BAU/obj/jtty" "$LIBS" | grep -E "gebaut|fehlgeschlagen" || true)
cp "$BAU/obj/resolve/dxm_ft8" "$BAU/obj/resolve_tx/dxm_ft8tx" "$BAU/obj/resolve_tx_alle/dxm_tx" \
   "$BAU/obj/lq/dxm_lq" "$BAU/obj/js8/dxm_js8" "$BAU/obj/jtty/dxm_jtty" "$BAU/decoder/"
strip "$BAU"/decoder/dxm_*
for f in "$BAU"/decoder/*; do
  if ldd "$f" >/dev/null 2>&1; then echo "FEHLER: $f ist nicht statisch gebunden"; ldd "$f"; exit 1; fi
done

# ---- 2. Hamlib (aktuell, Ubuntu 22.04 hat nur 4.3) ----
HL="$BAU/hamlib-inst/lib/libhamlib.so.4"
if [ ! -f "$HL" ]; then
  [ -f "$BAU/hamlib-$HAMLIB.tar.gz" ] || curl -sSL -o "$BAU/hamlib-$HAMLIB.tar.gz" \
    "https://github.com/Hamlib/Hamlib/releases/download/$HAMLIB/hamlib-$HAMLIB.tar.gz"
  echo "$HAMLIB_SHA256  $BAU/hamlib-$HAMLIB.tar.gz" | sha256sum -c --quiet
  rm -rf "$BAU/hamlib-$HAMLIB"; tar xzf "$BAU/hamlib-$HAMLIB.tar.gz" -C "$BAU"
  (cd "$BAU/hamlib-$HAMLIB" && ./configure -q --prefix="$BAU/hamlib-inst" --disable-static --without-readline \
     --without-cxx-binding --without-xml-support --disable-winradio >/dev/null && make -s -j"$(nproc)" >/dev/null \
     && make -s install >/dev/null)
fi
cp -L "$HL" "$BAU/libhamlib.so.4"; strip --strip-unneeded "$BAU/libhamlib.so.4"
PORTAUDIO="$(/sbin/ldconfig -p | awk '$1 == "libportaudio.so.2" && !n++ { print $NF }')"
[ -n "$PORTAUDIO" ] || { echo "FEHLER: libportaudio.so.2 nicht gefunden"; exit 1; }

# ---- 3. Python-Umgebung nur für den Bau ----
if [ ! -x "$BAU/venv/bin/python" ]; then "$PY" -m venv "$BAU/venv"; fi
"$BAU/venv/bin/pip" install -q --upgrade pip
# PyQt5 5.15.12 und 5.15.13 stürzen unter Linux beim ersten Fenster ab (QCoreApplication::arguments liest
# ungültigen Speicher, das xcb-Fenstersystem fragt dort argv[0] ab) – 5.15.11 nicht.
"$BAU/venv/bin/pip" install -q "PyQt5==5.15.11" "numpy<2.4" sounddevice pyinstaller

# ---- 4. Symbol (PNG) aus dxmonitor.ico ----
QT_QPA_PLATFORM=offscreen "$BAU/venv/bin/python" - "$WURZEL/dxmonitor.ico" "$BAU/dx-expedition.png" <<'PY'
import sys
from PyQt5.QtGui import QGuiApplication, QIcon
app = QGuiApplication(sys.argv[:1])
ic = QIcon(sys.argv[1])
groesse = max(ic.availableSizes(), key=lambda s: s.width())
ic.pixmap(groesse).save(sys.argv[2])
print("Symbol %dx%d" % (groesse.width(), groesse.height()))
PY

# ---- 5. App bauen ----
rm -rf "$DIST/$NAME"
DXM_DECODER_DIR="$BAU/decoder" DXM_HAMLIB_SO="$BAU/libhamlib.so.4" DXM_PORTAUDIO_SO="$PORTAUDIO" \
  "$BAU/venv/bin/pyinstaller" --noconfirm --clean --log-level WARN \
  --distpath "$DIST" --workpath "$BAU/pyinstaller" "$HIER/DX-Expedition.spec"
APP="$DIST/$NAME"
INT="$APP/_internal"
[ -x "$APP/$NAME" ] || { echo "FEHLER: $APP/$NAME fehlt"; exit 1; }

# ---- 6. Bibliotheken des Desktops dem Desktop lassen ----
# glibc, Grafik (GL, X11, xcb, Wayland), Schriften, glib, dbus, Ton (ALSA, PulseAudio, JACK), udev, Kerberos:
# müssen zum übrigen System passen. PyInstaller sammelt manche davon ein; mitgeliefert können sie mit den
# Grafiktreibern oder den ALSA-Erweiterungen des Systems (pulse, pipewire) zusammenstoßen.
SYSTEM='^(ld-linux.*|libc|libm|libdl|libpthread|librt|libutil|libresolv|libgcc_s|libstdc\+\+|libatomic|libGL|libEGL|libGLX|libGLdispatch|libOpenGL|libdrm|libgbm|libX11|libX11-xcb|libXau|libXdmcp|libXext|libXrender|libxcb(-(randr|render|shape|shm|sync|xfixes|xkb|xinerama|glx|dri[23]|present))?|libwayland-(client|cursor|egl)|libfontconfig|libfreetype|libexpat|libpng16|libz|libbrotli(common|dec)|libbz2|libglib-2\.0|libgthread-2\.0|libgobject-2\.0|libgmodule-2\.0|libgio-2\.0|libpcre2?-8|libpcre|libffi|libdbus-1|libsystemd|libudev|liblzma|libzstd|liblz4|libgcrypt|libgpg-error|libcap|libmd|libbsd|libuuid|libselinux|libmount|libblkid|libcrypt|libgssapi_krb5|libkrb5|libk5crypto|libkrb5support|libcom_err|libkeyutils|libasound|libpulse|libpulse-simple|libjack|libgtk-3|libgdk-3|libatk-1\.0|libatk-bridge-2\.0|libcairo|libcairo-gobject|libgdk_pixbuf-2\.0|libpango-1\.0|libpangocairo-1\.0|libpangoft2-1\.0|libharfbuzz|libfribidi|libthai|libdatrie|libgraphite2|libpixman-1)\.so'
weg=0
for f in "$INT"/*.so*; do
  [ -f "$f" ] && [ ! -L "$f" ] || continue
  if basename "$f" | grep -Eq "$SYSTEM"; then rm "$f"; weg=$((weg + 1)); fi
done
echo "== $weg Bibliotheken des Systems herausgenommen"
if [ -n "$(find "$APP" -xtype l)" ]; then find "$APP" -xtype l; echo "FEHLER: Verweise auf entfernte Bibliotheken"; exit 1; fi

# ---- 7. xcb-Hilfsbibliotheken mitliefern (Qt braucht sie, vielen Desktops fehlen sie) ----
mkdir -p "$INT/licenses/linux"
for paar in libxcb-icccm.so.4:libxcb-icccm4 libxcb-image.so.0:libxcb-image0 libxcb-keysyms.so.1:libxcb-keysyms1 \
            libxcb-render-util.so.0:libxcb-render-util0 libxcb-util.so.1:libxcb-util1 libxcb-xinerama.so.0:libxcb-xinerama0 \
            libxkbcommon-x11.so.0:libxkbcommon-x11-0 libxkbcommon.so.0:libxkbcommon0; do
  lib="${paar%%:*}"; pkg="${paar##*:}"
  if [ ! -e "$INT/$lib" ]; then
    src="$(/sbin/ldconfig -p | awk -v l="$lib" '$1 == l && !n++ { print $NF }')"
    [ -n "$src" ] || { echo "FEHLER: $lib nicht im System"; exit 1; }
    cp -L "$src" "$INT/$lib"
  fi
  [ -f "/usr/share/doc/$pkg/copyright" ] && cp "/usr/share/doc/$pkg/copyright" "$INT/licenses/linux/$pkg.txt"
done

# ---- 8. Prüfen: jede Bibliothek kommt aus der App oder ist eine des Systems ----
find "$INT" \( -name '*.so' -o -name '*.so.*' \) -type f -print0 |
while IFS= read -r -d '' so; do
  LD_LIBRARY_PATH="$INT" ldd "$so" 2>/dev/null |
    sed -n 's/^[[:space:]]*\([^ ]*\) => \(.*\) (0x[0-9a-f]*)$/\1\t\2/p; s/^[[:space:]]*\([^ ]*\) => not found$/\1\tnot found/p' |
  while IFS=$'\t' read -r name pfad; do
    case "$pfad" in "$APP"/*) continue ;; esac
    echo "$name" | grep -Eq "$SYSTEM" && continue
    echo "  $name: $pfad (für ${so#"$APP"/})"
  done
done | sort -u > "$BAU/libcheck.txt"
if [ -s "$BAU/libcheck.txt" ]; then
  echo "FEHLER: diese Bibliotheken fehlen in der App:"; head -40 "$BAU/libcheck.txt"; exit 1
fi
echo "== Bibliotheken: nur eigene und die des Systems"

# ---- 9. Starttest unter Xvfb (20 s, mit leerem Benutzerordner und Testton statt Soundkarte) ----
T="$BAU/starttest"; rm -rf "$T"; mkdir -p "$T/home"
set +e
HOME="$T/home" XDG_DATA_HOME="$T/home/.local/share" XDG_CONFIG_HOME="$T/home/.config" \
  LD_DEBUG=libs xvfb-run -a timeout 20 "$APP/$NAME" > "$T/start.log" 2>&1
rc=$?
set -e
if [ "$rc" != 124 ]; then
  grep -v "^ *[0-9]*:" "$T/start.log" | tail -30; echo "FEHLER: die App hat sich mit $rc beendet"; exit 1
fi
grep -q "calling init: $INT/libxcb-icccm.so.4" "$T/start.log" || { echo "FEHLER: libxcb-icccm nicht aus der App geladen"; exit 1; }
echo "== Starttest: läuft nach 20 s, Qt-Fenster mit den mitgelieferten xcb-Bibliotheken"

# ---- 10. Paket ----
cp "$BAU/dx-expedition.png" "$APP/dx-expedition.png"
cp "$HIER/LIESMICH-Linux.txt" "$APP/LIESMICH-Linux.txt"
cat > "$APP/ins-menue.sh" <<'SH'
#!/bin/sh
# Trägt DX Expedition ins Programm-Menü dieses Benutzers ein (keine Root-Rechte nötig).
# Nach dem Verschieben des Ordners noch einmal aufrufen. Eintrag wieder entfernen:  ./ins-menue.sh --entfernen
hier="$(cd "$(dirname "$0")" && pwd)"
ziel="${XDG_DATA_HOME:-$HOME/.local/share}/applications/dx-expedition.desktop"
if [ "${1:-}" = "--entfernen" ]; then rm -f "$ziel"; echo "DX Expedition aus dem Menü entfernt."; exit 0; fi
mkdir -p "$(dirname "$ziel")"
cat > "$ziel" <<DESKTOP
[Desktop Entry]
Type=Application
Name=DX Expedition
Comment=FT8 und mehr für DX-Jäger
Exec="$hier/DX Expedition"
Icon=$hier/dx-expedition.png
Categories=HamRadio;Network;
StartupWMClass=dx-expedition
Terminal=false
DESKTOP
echo "DX Expedition ist im Menü eingetragen."
SH
chmod +x "$APP/ins-menue.sh"
TAR="$DIST/DX-Expedition-$VERSION-Linux-$ARCH.tar.gz"
rm -f "$TAR"
tar -czf "$TAR" -C "$DIST" "$NAME"
echo "== fertig: $APP"
echo "==         $TAR ($(du -h "$TAR" | cut -f1))"
