# -*- coding: utf-8 -*-
"""Kartenkacheln (Web-Mercator) für den Reiter „Karte“ – nach dem Vorbild der Karte in WSJT-X DX Expedition.

Quelle ohne API-Schlüssel: NASA GIBS – Blue Marble (Satellit) und VIIRS City Lights (Stadtlichter bei Nacht).
Jede geladene Kachel wird auf der Festplatte gespeichert (%LOCALAPPDATA%\\CW-Konsole\\Kacheln) und danach
ohne Internet gezeigt. Hat WSJT-X DX Expedition auf diesem Rechner schon Kacheln gespeichert, werden sie von
dort gelesen (nur gelesen) – dann muss nichts doppelt geladen werden.
"""
import math
import os
import time
import urllib.request
import queue
import threading

from PyQt5.QtCore import QObject, pyqtSignal
from PyQt5.QtGui import QImage

try:
    import numpy as np
except ImportError:          # ohne numpy keine Stadtlichter
    np = None

try:
    from version import VERSION as _V
except ImportError:
    _V = "?"
VERSION = "CW-Konsole/" + _V
TEST_URL = os.environ.get("CWK_TILE_URL", "")     # nur für Tests: http://127.0.0.1:8766/{layer}/{z}/{x}/{y}


def _gibs(layer):
    base = "https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/%s/default/GoogleMapsCompatible_Level8/{z}/{y}/{x}" % layer
    return [base + ".jpg", base + ".jpeg"]


# Ebene -> (URL-Vorlagen, höchste Zoomstufe, Dateiendung, Massen-Download erlaubt)
EBENEN = {
    "BlueMarble": (_gibs("BlueMarble_ShadedRelief_Bathymetry"), 8, "jpg", True),
    "CityLights": (_gibs("VIIRS_CityLights_2012"), 8, "jpg", True),
    "OSM": (["https://tile.openstreetmap.org/{z}/{x}/{y}.png"], 19, "png", False),
}

# Kartenarten im Auswahlfeld: (Schlüssel, Name, Ebene, mit Nachtseite und Stadtlichtern)
STILE = [
    ("night", "Tag & Nacht (NASA)", "BlueMarble", True),
    ("nasa", "Satellit (NASA)", "BlueMarble", False),
    ("osm", "OpenStreetMap", "OSM", False),
    ("builtin", "eingebaut (ohne Internet)", None, False),
]
QUELLE = {
    "night": "Bilder: NASA GIBS (Blue Marble, VIIRS City Lights)",
    "nasa": "Bilder: NASA GIBS (Blue Marble)",
    "osm": "© OpenStreetMap-Mitwirkende",
    "builtin": "",
}


def ebene_von(stil):
    """Welche Kachel-Ebene gehört zur Kartenart („night“/„nasa“ → BlueMarble, „osm“ → OSM)? None: keine Kacheln."""
    for schl, _name, ebene, _nacht in STILE:
        if schl == stil:
            return ebene
    return None


def ordner():
    """Hier speichert die CW-Konsole ihre Kacheln."""
    return os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "CW-Konsole", "Kacheln")


def fremd_ordner():
    """Kacheln, die WSJT-X DX Expedition schon gespeichert hat – daraus wird nur gelesen."""
    return os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "WSJT-X DX Expedition", "Kacheln")


class Kachelspeicher(QObject):
    geladen = pyqtSignal(str)                   # "ebene/z/x/y"
    _fertig = pyqtSignal(str, bytes)

    def __init__(self, rufzeichen=""):
        super().__init__()
        self.ua = "%s (%s)" % (VERSION, rufzeichen) if rufzeichen else VERSION
        self.mem = {}           # key -> QImage
        self.reihe = []         # Reihenfolge für das Aufräumen des Speichers
        self.laeuft = set()
        self.fehler = {}        # key -> Zeitpunkt des Fehlers
        self.auftraege = queue.LifoQueue()       # das zuletzt Angesehene zuerst
        for _ in range(4):                       # Helfer im Hintergrund; sie halten das Beenden des Programms nicht auf
            threading.Thread(target=self._helfer, name="CW-Kacheln", daemon=True).start()
        self._fertig.connect(self._angekommen)
        self.laden_erlaubt = True                # False: nur zeigen, was schon auf der Festplatte liegt
        self.geholt = 0                          # aus dem Internet geladene Kacheln (für Anzeige und Prüfung)

    # ---------- Pfade ----------
    def pfad(self, ebene, z, x, y):
        return os.path.join(ordner(), ebene, str(z), str(x), "%d.%s" % (y, EBENEN[ebene][2]))

    def fremd_pfad(self, ebene, z, x, y):
        return os.path.join(fremd_ordner(), ebene, str(z), str(x), "%d.%s" % (y, EBENEN[ebene][2]))

    def urls(self, ebene, z, x, y):
        if TEST_URL:
            return [TEST_URL.format(layer=ebene, z=z, x=x, y=y)]
        return [u.format(z=z, x=x, y=y) for u in EBENEN[ebene][0]]

    # ---------- Abfrage aus dem Zeichnen ----------
    def bild(self, ebene, z, x, y, laden=True):
        key = "%s/%d/%d/%d" % (ebene, z, x, y)
        im = self.mem.get(key)
        if im is not None:
            return im
        for p in (self.pfad(ebene, z, x, y), self.fremd_pfad(ebene, z, x, y)):
            if os.path.isfile(p):
                im = QImage(p)
                if not im.isNull():
                    self._merken(key, im)
                    return im
        if laden and self.laden_erlaubt and key not in self.laeuft and time.time() - self.fehler.get(key, 0) > 60:
            self.laeuft.add(key)
            self.auftraege.put((ebene, z, x, y, key))
        return None

    def _merken(self, key, im):
        self.mem[key] = im
        self.reihe.append(key)
        if len(self.reihe) > 600:
            for k in self.reihe[:200]:
                self.mem.pop(k, None)
            del self.reihe[:200]

    def _laden(self, ebene, z, x, y):
        for u in self.urls(ebene, z, x, y):
            try:
                req = urllib.request.Request(u, headers={"User-Agent": self.ua})
                with urllib.request.urlopen(req, timeout=15) as r:
                    data = r.read()
                if data and r.status == 200:
                    return data
            except Exception:
                continue
        return None

    def _speichern(self, ebene, z, x, y, data):
        p = self.pfad(ebene, z, x, y)
        try:
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p + ".neu", "wb") as f:
                f.write(data)
            os.replace(p + ".neu", p)
        except OSError:
            pass

    def _helfer(self):
        while True:
            a = self.auftraege.get()
            try:
                self._holen(*a)
            except Exception:
                pass

    def _holen(self, ebene, z, x, y, key):
        data = self._laden(ebene, z, x, y)
        if data:
            self._speichern(ebene, z, x, y, data)
        try:
            self._fertig.emit(key, data or b"")
        except RuntimeError:
            pass

    def _angekommen(self, key, data):
        self.laeuft.discard(key)
        if not data:
            self.fehler[key] = time.time()
            return
        im = QImage()
        if im.loadFromData(data):
            self.geholt += 1
            self._merken(key, im)
            self.geladen.emit(key)
        else:
            self.fehler[key] = time.time()


# ---------------------------------------------------------------------------
# Tag und Nacht. sp: Stand der Sonne wie in cwk_karte.sonne() – (Deklination in rad, Länge in Grad, über der
# sie im Zenit steht)
# ---------------------------------------------------------------------------
def nacht_maske(z, x, y, sp, n=64):
    """0 = Tag … 1 = Nacht für eine Kachel, n×n Werte (weicher Übergang 1,5° bis -6°)."""
    # mit einem Rand von einem Wert ringsum, damit beim weichen Vergrößern keine Nähte entstehen
    dec, sub = sp
    welt = 2 ** z
    i = np.arange(-1, n + 1)
    py = (y + (i + 0.5) / n) / welt
    lat = np.arctan(np.sinh(np.pi * (1 - 2 * np.clip(py, 0, 1))))[:, None]
    lon = ((x + (i + 0.5) / n) / welt * 360 - 180)[None, :]
    alt = np.degrees(np.arcsin(np.sin(lat) * math.sin(dec) + np.cos(lat) * math.cos(dec) * np.cos(np.radians(lon - sub))))
    a = np.clip((1.5 - alt) / 7.5, 0, 1)
    return a * a * (3 - 2 * a)


def maske_bild(m, rgb, alpha):
    n = m.shape[0]
    arr = np.zeros((n, n, 4), dtype=np.uint8)
    arr[..., 0], arr[..., 1], arr[..., 2] = rgb[2], rgb[1], rgb[0]      # BGRA
    arr[..., 3] = (m * alpha * 255).astype(np.uint8)
    im = QImage(arr.data, n, n, 4 * n, QImage.Format_ARGB32)
    return im.copy()


def lichter_bild(quelle, m, sx, sy, sw):
    """Stadtlichter aus der NASA-Kachel: nur auf der Nachtseite, warmes Licht."""
    q = quelle.convertToFormat(QImage.Format_RGB32).copy(int(sx), int(sy), max(1, int(sw)), max(1, int(sw)))
    q = q.scaled(256, 256)
    ptr = q.constBits()
    ptr.setsize(256 * 256 * 4)
    a = np.frombuffer(ptr, dtype=np.uint8).reshape(256, 256, 4)
    lum = a[..., :3].max(axis=2).astype(np.float32)
    mi = m[1:-1, 1:-1]
    mm = np.repeat(np.repeat(mi, 256 // mi.shape[0], axis=0), 256 // mi.shape[1], axis=1)
    al = np.clip((lum - 18) * 1.6, 0, 255) * mm
    al[lum < 18] = 0
    out = np.zeros((256, 256, 4), dtype=np.uint8)
    out[..., 0], out[..., 1], out[..., 2] = 170, 236, 255
    out[..., 3] = al.astype(np.uint8)
    im = QImage(out.data, 256, 256, 1024, QImage.Format_ARGB32)
    return im.copy()
