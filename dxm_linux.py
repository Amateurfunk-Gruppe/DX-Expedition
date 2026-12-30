# -*- coding: utf-8 -*-
"""Linux: was unter Windows und macOS das System selbst kann – an einer Stelle.

Die Soundkarte läuft wie unter macOS über PortAudio (dxm_audio_mac.py, Paket „sounddevice“).
Hier stehen nur die kleinen Helfer:
  abspielen(pfad, laut)   Töne (WAV, MP3) und Ansagen – über den ersten vorhandenen Spieler
  stimmen(), sprechen()   Sprachausgabe mit espeak-ng (oder Piper, siehe dxm_sprache.py)
  serielle_ports()        /dev/ttyACM*, /dev/ttyUSB* und die festen Namen unter /dev/serial/by-id
  umgebung_fuer_system()  in der fertigen App: Bibliothekspfad für Programme des Systems zurücksetzen
Gebraucht werden nur Programme, die jede Distribution als Paket hat (README: Abschnitt Linux)."""
import glob
import os
import shutil
import subprocess
import sys
import tempfile

LINUX = sys.platform.startswith("linux")


def umgebung_fuer_system():
    """Fertige App (PyInstaller): der Starter setzt LD_LIBRARY_PATH auf die mitgelieferten Bibliotheken.
    Programme des Systems (paplay, espeak-ng, secret-tool, xdg-open …) sollen aber die eigenen Bibliotheken
    der Distribution laden. Das Programm selbst hat seine Bibliotheken beim Start schon gefunden (glibc liest
    LD_LIBRARY_PATH nur einmal), daher genügt es, die Umgebung einmal beim Start zurückzusetzen."""
    if not (LINUX and getattr(sys, "frozen", False)):
        return
    if "LD_LIBRARY_PATH_ORIG" in os.environ:
        os.environ["LD_LIBRARY_PATH"] = os.environ.pop("LD_LIBRARY_PATH_ORIG")
    else:
        os.environ.pop("LD_LIBRARY_PATH", None)
    zertifikate()


# Stammzertifikate je Distribution: Debian/Ubuntu, Fedora/RHEL, openSUSE, Arch/Alpine
ZERTIFIKATE = ("/etc/ssl/certs/ca-certificates.crt", "/etc/pki/tls/certs/ca-bundle.crt",
               "/etc/ssl/ca-bundle.pem", "/etc/ssl/cert.pem")


def zertifikate():
    """Das mitgelieferte OpenSSL (gebaut auf Ubuntu) sucht die Stammzertifikate dort, wo Ubuntu sie ablegt.
    Auf anderen Distributionen schlüge dann jede HTTPS-Abfrage fehl (QRZ, LoTW, Update …) – also die Datei
    der Distribution nennen, wenn der eingebaute Ort fehlt und nichts anderes eingestellt ist."""
    import ssl
    if os.environ.get("SSL_CERT_FILE") or os.path.isfile(ssl.get_default_verify_paths().cafile or ""):
        return
    for f in ZERTIFIKATE:
        if os.path.isfile(f):
            os.environ["SSL_CERT_FILE"] = f
            return


# ---------------------------------------------------------------- Wiedergabe
# (Programm, Argumente, nur WAV) – PipeWire, PulseAudio, GStreamer, FFmpeg, mpg123, ALSA.
# pw-play und paplay können MP3 erst mit libsndfile 1.1 (Ubuntu 24.04, Fedora 38 …), unter Ubuntu 22.04 nicht –
# daher wird der Reihe nach probiert, bis einer die Datei abspielen kann. aplay spielte MP3 als Rauschen.
SPIELER = [("pw-play", [], False), ("paplay", [], False), ("gst-play-1.0", ["-q", "--no-interactive"], False),
           ("ffplay", ["-nodisp", "-autoexit", "-loglevel", "quiet"], False), ("mpg123", ["-q"], False),
           ("aplay", ["-q"], True)]
_gut = {}                           # Endung -> Spieler, der zuletzt geklappt hat


def abspielen(pfad, laut=100):
    """Datei hörbar abspielen und warten, bis sie fertig ist. laut 0–100 (nur bei WAV, sonst voll).
    Gibt einen Fehlertext zurück oder „“."""
    mp3 = pfad.lower().endswith(".mp3")
    if not mp3 and laut < 100:
        try:
            pfad = _leiser(pfad, laut)
        except Exception:
            pass
    endung = "mp3" if mp3 else "wav"
    kand = []
    for prog, arg, nur_wav in SPIELER:
        exe = shutil.which(prog)
        if exe and not (mp3 and nur_wav):
            kand.append([exe] + arg)
    kand.sort(key=lambda b: b != _gut.get(endung))
    for befehl in kand:
        try:
            r = subprocess.run(befehl + [pfad], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, timeout=120)
        except Exception:
            continue
        if r.returncode == 0:
            _gut[endung] = befehl
            return ""
    if mp3:
        return "kein Spieler für MP3 (sudo apt install mpg123)"
    return "kein Spieler für WAV gefunden (pw-play, paplay oder aplay)"


def _leiser(pfad, laut):
    import array
    import wave
    with wave.open(pfad, "rb") as w:
        par = w.getparams()
        daten = array.array("h", w.readframes(w.getnframes()))
    if par.sampwidth != 2:
        return pfad
    f = max(0.0, min(1.0, laut / 100.0))
    daten = array.array("h", (int(x * f) for x in daten))
    neu = os.path.join(tempfile.gettempdir(), "dxm_ton_%d_%d.wav" % (os.getpid(), int(laut)))
    with wave.open(neu, "wb") as w:
        w.setparams(par)
        w.writeframes(daten.tobytes())
    return neu


# ---------------------------------------------------------------- Sprachausgabe (espeak-ng)
def espeak():
    return shutil.which("espeak-ng") or shutil.which("espeak") or ""


def stimmen():
    """[(Name, Kürzel)] aus „espeak-ng --voices“, z. B. ("German", "de"); deutsche zuerst."""
    exe = espeak()
    if not exe:
        return []
    try:
        aus = subprocess.run([exe, "--voices"], capture_output=True, text=True, timeout=20).stdout
    except Exception:
        return []
    erg = []
    for z in aus.splitlines()[1:]:
        teile = z.split()
        if len(teile) >= 4:                       # Pty Language Age/Gender VoiceName File …
            erg.append((teile[3].replace("_", " "), teile[1]))
    erg.sort(key=lambda s: (not s[1].startswith("de"), s[0]))
    return erg


def vorgabe(st):
    """Deutsche Stimme, sonst die erste."""
    for name, kuerzel in st:
        if kuerzel == "de":
            return name
    return st[0][0] if st else ""


def sprechen(text, stimme_kuerzel, wpm, laut):
    """Text mit espeak-ng in eine WAV sprechen und abspielen. Gibt einen Fehlertext zurück oder „“."""
    exe = espeak()
    if not exe:
        return "espeak-ng fehlt (sudo apt install espeak-ng)"
    datei = os.path.join(tempfile.gettempdir(), "dxm_espeak_%d.wav" % os.getpid())
    arg = [exe, "-s", str(int(wpm)), "-w", datei, "--stdin"]
    if stimme_kuerzel:
        arg[1:1] = ["-v", stimme_kuerzel]
    try:
        subprocess.run(arg, input=text.encode("utf-8"), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
        return abspielen(datei, laut)
    except Exception as e:
        return str(e)
    finally:
        try:
            os.remove(datei)
        except OSError:
            pass


# ---------------------------------------------------------------- serielle Schnittstellen
def serielle_ports():
    """Feste Namen (/dev/serial/by-id/usb-Icom_Inc._IC-705_…-if00) zuerst, dann /dev/ttyACM* und /dev/ttyUSB*.
    Das IC-705 meldet sich mit zwei Schnittstellen (if00: CAT, if02: zweite)."""
    fest = sorted(glob.glob("/dev/serial/by-id/*"))
    roh = sorted(glob.glob("/dev/ttyACM*")) + sorted(glob.glob("/dev/ttyUSB*"))
    return fest + roh


def port_hinweis(port):
    """Hinweis, wenn der Benutzer keine Rechte an der Schnittstelle hat (Gruppe dialout)."""
    if not port or not os.path.exists(port) or os.access(port, os.R_OK | os.W_OK):
        return ""
    return ("keine Rechte an %s – einmal im Terminal: sudo usermod -aG dialout $USER, danach ab- und wieder anmelden"
            % port)
