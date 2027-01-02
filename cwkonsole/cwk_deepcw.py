# -*- coding: utf-8 -*-
"""Zweiter CW-Decoder: DeepCW – ein trainiertes neuronales Netz (Mustererkennung im Spektrogramm).
Stand 1.0.178, erweitert um die Normierung neuerer Modelle, die Tonlage und vorhanden().

Modell und Metadaten: Ordner „deepcw“ (model.onnx, model.onnx.json) aus https://github.com/e04/deepcw-engine
(Autor e04), Lizenz GNU AGPL-3.0 (deepcw/LICENSE). Braucht das Python-Paket onnxruntime
(Installieren.bat). Fehlt eins davon, arbeitet der CW-Empfang nur mit dem eigenen Decoder.

DeepCW bekommt nicht den ganzen Empfängerton, sondern nur das vom eigenen Decoder gefasste Signal: schmal
gefiltert um den Pitch und auf 700 Hz gesetzt. So stören Nachbarsignale kaum.
Jede Sekunde werden die letzten 6 Sekunden ausgewertet; übernommen werden nur Zeichen, die nicht mehr am rechten
Rand liegen (1,2 s Sicherheitsabstand)."""
import importlib.util
import json
import math
import os
import queue
import struct
import subprocess
import sys
import threading
import time

import numpy as np

HIER = os.path.dirname(os.path.abspath(__file__))
ORDNER = os.path.join(HIER, "deepcw")
if not os.path.isdir(ORDNER):                      # als Teil von DX Expedition: dessen Ordner deepcw
    ORDNER = os.path.join(os.path.dirname(HIER), "deepcw")
RATE = 12000
FENSTER = 6.0
SCHRITT = 1.0
RAND = 1.2

HINWEIS_LAUFZEIT = ("Abhilfe: das aktuelle „Microsoft Visual C++ Redistributable (x64)“ installieren "
                    "(https://aka.ms/vs/17/release/vc_redist.x64.exe) – Installieren.bat bietet das an.")


def tonlage(meta):
    """Auf welche Tonhöhe das gefasste Signal für dieses Modell gesetzt wird: 700 Hz, bei einem Modell mit schmalem
    Ausschnitt (unter 100 Hz) dessen Mitte."""
    try:
        von, bis = float(meta["spectrogram_min_freq_hz"]), float(meta["spectrogram_max_freq_hz"])
    except (KeyError, TypeError, ValueError):
        return 700.0
    return 0.5 * (von + bis) if bis - von < 100.0 else 700.0


def vorhanden(ordner=ORDNER):
    """(True, "") oder (False, was fehlt). onnxruntime wird dafür nur gesucht, nicht geladen – es darf nie in den
    Prozess des Hauptprogramms (siehe DeepCw)."""
    try:
        with open(os.path.join(ordner, "model.onnx.json"), encoding="utf-8") as f:
            int(json.load(f)["sample_rate"])
        if not os.path.isfile(os.path.join(ordner, "model.onnx")):
            raise FileNotFoundError
    except (OSError, ValueError, KeyError, TypeError):
        return False, "DeepCW-Modell fehlt (Ordner deepcw)"
    try:
        if importlib.util.find_spec("onnxruntime") is None:
            raise ImportError
    except (ImportError, ValueError):
        return False, "onnxruntime fehlt – einmal Installieren.bat starten"
    return True, ""


class Modell:
    """Das eigentliche Netz: Spektrogramm → ONNX → Zeichen. Lädt onnxruntime erst hier (nicht beim Import),
    damit das Hauptprogramm es nie laden muss (siehe DeepCw: eigener Prozess)."""

    def __init__(self, ordner=ORDNER):
        import onnxruntime as ort
        with open(os.path.join(ordner, "model.onnx.json"), encoding="utf-8") as f:
            m = json.load(f)
        o = ort.SessionOptions()
        o.intra_op_num_threads = 2
        o.log_severity_level = 3
        self.sitzung = ort.InferenceSession(os.path.join(ordner, "model.onnx"), sess_options=o,
                                            providers=["CPUExecutionProvider"])
        self.meta = m
        self.sr = int(m["sample_rate"])
        self.nfft = int(m["fft_length"])
        self.hop = int(m["hop_length"])
        bin_hz = self.sr / self.nfft
        self.b0 = int(math.ceil(float(m["spectrogram_min_freq_hz"]) / bin_hz))
        self.b1 = int(math.floor(float(m["spectrogram_max_freq_hz"]) / bin_hz)) + 1
        self.zeichen = list(m["chars"])
        self.leer = int(m["blank_index"])
        self.fenster = (np.hanning(self.nfft + 1)[:-1]).astype(np.float32)
        # Normierung des Spektrogramms, wie das Modell sie gelernt hat: "log1p" (ältere Modelle) oder auf den
        # Rauschpegel bezogen ("noise_q90_log1p": der Rauschpegel aus dem 90-%-Wert aller Felder)
        self.norm = str(m.get("normalization", "log1p"))
        self.quantil = float(m.get("noise_level_quantile", 0.9))

    def erkennen(self, a):
        """a: Ton in der Abtastrate des Modells (float32). Rückgabe: [(Sekunden ab Fensterbeginn, Zeichen)]."""
        pad = self.nfft // 2
        a = np.pad(a, (pad, pad), mode="reflect")
        rahmen = 1 + (len(a) - self.nfft) // self.hop
        idx = np.arange(self.nfft)[None, :] + self.hop * np.arange(rahmen)[:, None]
        spek = np.abs(np.fft.rfft(a[idx] * self.fenster, n=self.nfft, axis=1))[:, self.b0:self.b1].astype(np.float32)
        if self.norm.startswith("noise_q") and spek.size:
            flach = np.sort(spek.reshape(-1))
            q = min(0.99, max(0.5, self.quantil))
            rausch = max(float(flach[int(math.floor(q * (len(flach) - 1)))]) / math.sqrt(-2.0 * math.log(1.0 - q)),
                         float(flach[-1]) * 1e-3, 1e-5)
            spek = spek / np.float32(rausch)
        spek = np.log1p(spek)[None, None, :, :]
        m = self.meta
        logp = self.sitzung.run([m["onnx_output_name"]], {m["onnx_input_name"]: spek})[0][0]
        n_ein, n_aus = spek.shape[2], logp.shape[0]
        s_je = (n_ein / float(n_aus)) * self.hop / self.sr
        beste = logp.argmax(axis=-1)
        out, vor = [], None
        for i, k in enumerate(beste):
            k = int(k)
            if k == self.leer:
                vor = None
                continue
            if k != vor:
                out.append((i * s_je, self.zeichen[k]))
            vor = k
        return out


def dienst():
    """Eigener Prozess für DeepCW: liest Tonfenster (4 Byte Anzahl + float32) von stdin, schreibt je Fenster
    eine Zeile JSON auf stdout. So kann eine fremde Laufzeit-DLL nie das Hauptprogramm mitreißen."""
    ein, aus = sys.stdin.buffer, sys.stdout.buffer

    def schreiben(obj):
        aus.write((json.dumps(obj) + "\n").encode("utf-8"))
        aus.flush()

    try:
        modell = Modell()
    except Exception as e:
        schreiben({"fehler": "%s: %s" % (type(e).__name__, e)})
        return 1
    schreiben({"bereit": True})

    def lesen(n):
        daten = b""
        while len(daten) < n:
            stueck = ein.read(n - len(daten))
            if not stueck:
                return None
            daten += stueck
        return daten

    while True:
        kopf = lesen(4)
        if kopf is None:
            return 0
        n = struct.unpack("<I", kopf)[0]
        if n == 0:
            return 0
        roh = lesen(4 * n)
        if roh is None:
            return 0
        try:
            erg = modell.erkennen(np.frombuffer(roh, dtype=np.float32).copy())
            schreiben({"z": [[round(t, 4), z] for t, z in erg]})
        except Exception as e:
            schreiben({"fehler": "%s: %s" % (type(e).__name__, e)})


def _python():
    """python.exe neben pythonw.exe (Pipes sicher, kein Fenster), sonst der laufende Interpreter."""
    exe = sys.executable or "python"
    if os.name == "nt" and os.path.basename(exe).lower() == "pythonw.exe":
        p = os.path.join(os.path.dirname(exe), "python.exe")
        if os.path.isfile(p):
            return p
    return exe


class DeepCw:
    """DeepCW für den Decoder. prozess=True (Vorgabe): das Netz läuft in einem eigenen Prozess – PyQt5 bringt
    eine alte Visual-C++-Laufzeit (msvcp140 14.26) mit, mit der onnxruntime im selben Prozess abstürzt."""

    def __init__(self, ordner=ORDNER, prozess=True):
        self.fehler = ""
        self.ordner = ordner
        self.prozess = prozess
        self.modell = None
        self.proc = None
        self.antworten = queue.Queue()
        self.bereit = False
        self.tot = False
        self.buf = np.zeros(0, dtype=np.float32)
        self.t_ende = 0.0
        self.fertig_bis = 0.0
        self.naechster = None
        self.halt = []
        self.vor_leer = True
        self.ton_hz = 700.0
        try:
            with open(os.path.join(ordner, "model.onnx.json"), encoding="utf-8") as f:
                meta = json.load(f)
            self.sr = int(meta["sample_rate"])
            self.ton_hz = tonlage(meta)
            if not os.path.isfile(os.path.join(ordner, "model.onnx")):
                raise FileNotFoundError
        except (OSError, ValueError, KeyError):
            self.fehler = "DeepCW-Modell fehlt (Ordner deepcw)"
            self.tot = True
            return
        if prozess:
            self._starten()
        else:
            try:
                self.modell = Modell(ordner)
                self.bereit = True
            except ImportError:
                self.fehler = "onnxruntime fehlt – einmal Installieren.bat starten"
                self.tot = True
            except Exception as e:
                self.fehler = "DeepCW lässt sich nicht laden: %s" % e
                self.tot = True

    @property
    def verfuegbar(self):
        return not self.tot

    def warten(self, sekunden=30.0):
        """Bis der Dienst bereit ist (für Tests); False bei Fehler oder Zeitablauf."""
        ende = time.time() + sekunden
        while time.time() < ende and not self.bereit and not self.tot:
            time.sleep(0.05)
        return self.bereit and not self.tot

    # ---------- eigener Prozess ----------
    def _starten(self):
        try:
            self.proc = subprocess.Popen(
                [_python(), "-u", os.path.join(HIER, "cwk_deepcw.py"), "--dienst"], cwd=HIER,
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                creationflags=0x08000000 if os.name == "nt" else 0)
        except OSError as e:
            self.fehler = "DeepCW-Dienst startet nicht: %s" % e
            self.tot = True
            return
        threading.Thread(target=self._lesen, daemon=True, name="DeepCW-lesen").start()

    def _lesen(self):
        p = self.proc
        try:
            for zeile in p.stdout:
                try:
                    d = json.loads(zeile.decode("utf-8"))
                except ValueError:
                    continue
                if d.get("bereit"):
                    self.bereit = True
                elif "fehler" in d and not self.bereit:
                    self.fehler = "DeepCW lässt sich nicht laden: %s" % d["fehler"]
                    if "onnxruntime" in d["fehler"] and "No module" in d["fehler"]:
                        self.fehler = "onnxruntime fehlt – einmal Installieren.bat starten"
                    self.tot = True
                else:
                    self.antworten.put(d)
        except Exception:
            pass
        code = p.poll()
        if code is None:
            try:
                code = p.wait(timeout=2)
            except Exception:
                code = "?"
        if not self.tot:
            self.tot = True
            self.fehler = ("DeepCW wurde unerwartet beendet (Code %s) – es arbeitet nur der eigene Decoder. %s"
                           % (code, HINWEIS_LAUFZEIT if code not in (0, None) else ""))
        self.antworten.put(None)

    def beenden(self):
        if self.proc and self.proc.poll() is None:
            try:
                self.proc.stdin.write(struct.pack("<I", 0))
                self.proc.stdin.flush()
                self.proc.wait(timeout=2)
            except Exception:
                try:
                    self.proc.kill()
                except Exception:
                    pass

    def _erkennen(self, a):
        if not self.prozess:
            return self.modell.erkennen(a)
        if not self.bereit:
            return []
        try:
            self.proc.stdin.write(struct.pack("<I", len(a)) + a.astype(np.float32).tobytes())
            self.proc.stdin.flush()
        except (OSError, ValueError):
            self.tot = True
            return []
        try:
            d = self.antworten.get(timeout=8.0)
        except queue.Empty:
            self.fehler = "DeepCW antwortet nicht – es arbeitet nur der eigene Decoder."
            self.tot = True
            try:
                self.proc.kill()
            except Exception:
                pass
            return []
        if not d or "z" not in d:
            return []
        return [(float(t), z) for t, z in d["z"]]

    def zuruecksetzen(self):
        """Neu anfangen (Zeit beginnt wieder bei 0 – wie im Decoder nach REACQUIRE)."""
        self.buf = np.zeros(0, dtype=np.float32)
        self.t_ende = 0.0
        self.fertig_bis = 0.0
        self.naechster = None
        # zurückgehaltene Zeichen und Wortanfang gehören zur alten Station
        self.halt = []
        self.vor_leer = True
        self.halt_still = 0

    def zufuegen(self, x, t_ende):
        """Gefilterter Ton (12 kHz, float) mit der Zeit des letzten Werts (Sekunden)."""
        if self.tot or not len(x):
            return
        self.buf = np.concatenate((self.buf, np.asarray(x, dtype=np.float32)))[-int((FENSTER + 1) * RATE):]
        self.t_ende = t_ende
        if self.naechster is None:
            self.naechster = t_ende + 2.0

    def faellig(self):
        return not self.tot and self.naechster is not None and self.t_ende >= self.naechster

    def schritt(self, ende=False, pause=0.0, still=0.0):
        """Auswerten. Rückgabe: [(Zeit, Zeichen)] – neu und sicher erkannt. pause: Die Station schweigt schon
        (der eigene Decoder sieht seit „still“ Sekunden kein Element) – dann genügt dieser kürzere Rand in Sekunden,
        und das letzte Wort wird gleich freigegeben. Liest DeepCW in dieser Stille aber noch Zeichen (Schwund: die
        Station gibt weiter, nur unter der Schwelle des eigenen Decoders), gilt die Pause nicht – self.pause_ok."""
        if self.tot or len(self.buf) < int(2.0 * RATE):
            return []
        if self.prozess and not self.bereit:
            self.naechster = self.t_ende + 0.5          # Dienst lädt noch – gleich noch einmal
            return []
        if not pause or self.naechster is None or self.naechster <= self.t_ende:
            self.naechster = self.t_ende + SCHRITT      # eine Auswertung in der Pause lässt den Takt, wie er ist
        n = min(len(self.buf), int(FENSTER * RATE))
        a12 = self.buf[-n:]
        t0 = self.t_ende - n / float(RATE)
        a = self._umrechnen(a12)
        if len(a):
            # Begrenzer: Knackser und Störimpulse sind weit stärker als jedes Zeichen und würden den ganzen
            # Pegel (und damit die Erkennung) verderben – über dem Doppelten des Zeichenpegels abschneiden
            lim = 2.0 * float(np.percentile(np.abs(a), 90))
            if lim > 1e-9:
                a = np.clip(a, -lim, lim)
        spitze = float(np.percentile(np.abs(a), 99.5)) if len(a) else 0.0
        if spitze > 1e-9:
            a = a * min(0.5 / spitze, 1e6)
        try:
            erkannt = self._erkennen(a.astype(np.float32))
        except Exception as e:
            self.fehler = "DeepCW: %s" % e
            return []
        self.pause_ok = False
        if pause and not ende:
            ab = self.t_ende - max(0.0, still - 0.15)
            self.pause_ok = not any(z.strip() and t0 + t > ab for t, z in erkannt)
            if not self.pause_ok:
                pause = 0.0
        grenze = self.t_ende + 10 if ende else self.t_ende - (pause if pause else RAND)
        start = max(self.fertig_bis, t0 + (0.4 if n >= FENSTER * RATE else 0.0))
        neu = [(t0 + t, z) for t, z in erkannt if start <= t0 + t < grenze]
        self.fertig_bis = max(self.fertig_bis, grenze)
        out = self._betriebszeichen(neu)
        # Das letzte Wort einer Durchgabe (z. B. „K“, „73“) bleibt sonst zurückgehalten, weil kein Leerzeichen
        # mehr folgt: bei Ende oder nach zwei Auswertungen ohne neue Zeichen freigeben
        self.halt_still = 0 if neu else getattr(self, "halt_still", 0) + 1
        if getattr(self, "halt", None) and (ende or pause or self.halt_still >= 2):
            out.extend(self._betriebszeichen([(self.halt[-1][0], " ")]))
            self.halt_still = 0
        return out

    def _betriebszeichen(self, neu):
        """Das Modell kennt keine Betriebszeichen und schreibt sie als Buchstaben: „BT“ (-...-) wird „=“,
        „AR“ wird <AR>, „SK“ wird <SK> – nur wenn sie allein stehen. Dafür werden die letzten Zeichen
        zurückgehalten, bis das Wort zu Ende ist."""
        self.halt = getattr(self, "halt", []) + neu
        out = []
        while True:
            try:
                i = next(k for k, (_, z) in enumerate(self.halt) if z == " ")
            except StopIteration:
                break
            wort = self.halt[:i]
            text = "".join(z for _, z in wort)
            vorher_leer = getattr(self, "vor_leer", True)
            if vorher_leer and text in ("BT", "AR", "SK"):
                out.append((wort[0][0], {"BT": "=", "AR": "<AR>", "SK": "<SK>"}[text]))
            else:
                out.extend(wort)
            out.append(self.halt[i])
            self.vor_leer = True
            self.halt = self.halt[i + 1:]
        if len(self.halt) > 3:            # langes Wort ohne Ende: nicht ewig zurückhalten
            out.extend(self.halt)
            self.halt = []
            self.vor_leer = False
        return out

    def _umrechnen(self, x):
        """12 kHz → Abtastrate des Modells (3200 Hz), bandbegrenzt über die FFT."""
        X = np.fft.rfft(x)
        n2 = int(round(len(x) * self.sr / float(RATE)))
        k = n2 // 2 + 1
        return (np.fft.irfft(X[:k], n=n2) * (n2 / float(len(x)))).astype(np.float32)


if __name__ == "__main__" and "--dienst" in sys.argv:
    sys.exit(dienst())
