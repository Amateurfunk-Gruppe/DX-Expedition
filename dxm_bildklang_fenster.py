# -*- coding: utf-8 -*-
"""Fenster „Bild zu Klang“ (Knopf im SSTV-Fenster): ein Bild wählen, einstellen, anhören und als WAV speichern.
Gerechnet wird in dxm_bildklang. Von hier wird nichts gesendet – zum Anhören dient das Standard-Wiedergabegerät
von Windows. Ist das die Soundkarte, über die das Programm sendet, wird nicht abgespielt: Sonst ginge der Klang
ans Funkgerät (Schnittstellen mit Tonerkennung würden damit sogar senden)."""
import ctypes
import os
import shutil
import subprocess
import tempfile
import threading

import numpy as np
from PyQt5.QtCore import Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QImage, QPainter, QPixmap
from PyQt5.QtWidgets import (QCheckBox, QComboBox, QDialog, QFileDialog, QGridLayout, QHBoxLayout, QInputDialog, QLabel,
                             QMessageBox, QProgressBar, QPushButton, QSlider, QSpinBox, QVBoxLayout)

import dxm_bildklang as K
import dxm_i18n

_t = dxm_i18n.tr

SKALA_NAMEN = (("gleich", "gleichmäßig (wie im Wasserfall)"), ("musik", "musikalisch (wie auf der Klaviatur)"))
RASTER_NAMEN = (("aus", "aus"), ("halb", "Halbtöne"), ("dur", "Dur"), ("moll", "Moll"), ("penta", "Pentatonik"),
                ("durakkord", "Dur-Akkord"), ("mollakkord", "Moll-Akkord"), ("ober", "Obertöne"))
QUALITAET_NAMEN = (("schnell", "schnell (zum Probehören)"), ("fein", "fein (für das Ergebnis)"))
NOTEN_EN = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")


def _feld(q):
    """QImage → Feld Höhe × Breite (Helligkeit 0 … 255)."""
    q = q.convertToFormat(QImage.Format_RGB888)
    p = q.constBits()
    p.setsize(q.byteCount())
    a = np.frombuffer(p, np.uint8).reshape(q.height(), q.bytesPerLine())[:, :q.width() * 3]
    return a.reshape(q.height(), q.width(), 3).astype(np.float32).mean(axis=2)


def _qbild(a):
    """Feld Höhe × Breite (0 … 255) → QImage (Grau)."""
    a = np.ascontiguousarray(np.repeat(np.asarray(a, dtype=np.uint8)[:, :, None], 3, axis=2))
    return QImage(a.data, a.shape[1], a.shape[0], 3 * a.shape[1], QImage.Format_RGB888).copy()


def auf_schwarz(q):
    """Durchsichtiges wird schwarz (still) – ein freigestelltes Zeichen klingt dann allein."""
    q = q.convertToFormat(QImage.Format_ARGB32)
    bild = QImage(q.width(), q.height(), QImage.Format_RGB32)
    bild.fill(QColor(0, 0, 0))
    p = QPainter(bild)
    p.drawImage(0, 0, q)
    p.end()
    return bild


def raster_feld(bild, toene, zeit, senkrecht):
    """QImage → Feld Töne × Zeitschritte (Zeile 0 = höchster Ton, Spalte 0 = Anfang) in der Auflösung des Klangs.
    senkrecht: die Zeit läuft im Bild von oben nach unten, die Töne liegen von links (tief) nach rechts (hoch)."""
    if senkrecht:
        klein = bild.scaled(int(toene), int(zeit), Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        return _feld(klein).T[::-1].copy()
    klein = bild.scaled(int(zeit), int(toene), Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    return _feld(klein)


# ---------- Wiedergabe ----------
def standard_geraet():
    """Nummer des Standard-Wiedergabegeräts von Windows in der Liste der Wiedergabegeräte – None, wenn sie sich
    nicht feststellen lässt (und außerhalb von Windows)."""
    if os.name != "nt":
        return None
    try:
        w = ctypes.WinDLL("winmm")
        w.waveOutMessage.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_size_t]
        w.waveOutMessage.restype = ctypes.c_uint
        nr, merker = ctypes.c_uint(0xFFFFFFFF), ctypes.c_uint(0)
        # WAVE_MAPPER, DRVM_MAPPER_PREFERRED_GET: welches Gerät nimmt Windows, wenn keines genannt ist
        r = w.waveOutMessage(ctypes.c_void_p(0xFFFFFFFF), 0x2015, ctypes.addressof(nr), ctypes.addressof(merker))
        if r != 0 or nr.value == 0xFFFFFFFF:
            return None
        return int(nr.value)
    except Exception:
        return None


def wohin(c, standard=standard_geraet, finden=None):
    """Wohin ginge der Klang beim Anhören? c: Einstellungen des Senders (Schlüssel „SoundOutName“).
    "ok"     – auf ein anderes Gerät als das, über das gesendet wird (oder es lässt sich nicht feststellen),
    "funk"   – auf die Soundkarte, über die das Programm sendet: nicht abspielen,
    "frage"  – für das Senden ist kein Gerät gewählt, gesendet würde über das Standardgerät: erst fragen."""
    if os.name != "nt" and finden is None:
        return "ok"
    name = str((c.get("SoundOutName", "") if c is not None else "") or "")
    if not name:
        return "frage"
    if finden is None:
        import dxm_senden
        finden = dxm_senden.ausgabe_finden
    try:
        nr = finden(name)[0]
    except Exception:
        nr = None
    if nr is None:
        return "ok"
    std = standard()
    return "funk" if std is not None and int(std) == int(nr) else "ok"


class Spieler:
    """Spielt eine WAV-Datei über das Standard-Wiedergabegerät: unter Windows mit Bordmitteln, sonst mit dem
    ersten vorhandenen der Programme paplay, aplay, afplay."""
    PROGRAMME = ("paplay", "aplay", "afplay")

    def __init__(self):
        self.prozess = None

    @classmethod
    def programm(cls):
        for p in cls.PROGRAMME:
            pfad = shutil.which(p)
            if pfad:
                return pfad
        return ""

    @classmethod
    def moeglich(cls):
        return os.name == "nt" or bool(cls.programm())

    def spielen(self, pfad):
        self.stopp()
        if os.name == "nt":
            import winsound
            winsound.PlaySound(pfad, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
            return True
        prog = self.programm()
        if not prog:
            return False
        self.prozess = subprocess.Popen([prog, pfad], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True

    def stopp(self):
        if os.name == "nt":
            try:
                import winsound
                winsound.PlaySound(None, winsound.SND_PURGE)
            except Exception:
                pass
            return
        p, self.prozess = self.prozess, None
        if p is not None and p.poll() is None:
            try:
                p.terminate()
            except OSError:
                pass


class BildKlangFenster(QDialog):
    """Bild zu Klang: Bild wählen, Tonleiter, Harmonie-Raster, Stereo und Qualität einstellen, anhören, speichern."""
    fertig = pyqtSignal(object, object)         # (Auftrag, Klang oder Fehlertext)
    fortschritt = pyqtSignal(int)

    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.setWindowTitle(_t("Bild zu Klang"))
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)
        m = self._merk()
        self.quelle, self.grau, self.pfad = None, None, ""
        self.spieler = Spieler()
        self._fertig_klang = None               # (Schlüssel, Klang, Rate) der letzten Rechnung
        self._auftrag = None                    # laufende Rechnung: (Schlüssel, was danach)
        self._abbruch = threading.Event()
        self._gefragt = False
        self._laedt = True
        v = QVBoxLayout(self)
        z = QHBoxLayout()
        self.waehlen = QPushButton(_t("Bilddatei wählen …"))
        self.waehlen.clicked.connect(self._waehlen)
        z.addWidget(self.waehlen)
        self.datei = QLabel(_t("noch kein Bild gewählt"))
        z.addWidget(self.datei, 1)
        v.addLayout(z)
        self.bild = QLabel()
        self.bild.setMinimumSize(560, 240)
        self.bild.setAlignment(Qt.AlignCenter)
        self.bild.setStyleSheet("background: #000000; border: 1px solid #6b7280;")
        self.bild.setToolTip(_t("So klingt das Bild: hell = laut, schwarz = still. Von links nach rechts läuft die Zeit,\n"
                                "von unten nach oben steigen die Töne. Mit Harmonie-Raster sieht man die Stufen der Tonart."))
        v.addWidget(self.bild, 1)
        # Vorlagen
        z = QHBoxLayout()
        z.addWidget(QLabel(_t("Vorlage")))
        self.vorlage = QComboBox()
        self.vorlage.setToolTip(_t("Mitgelieferte und eigene Vorlagen: stellen alle Regler auf einmal."))
        self.vorlage.activated.connect(self._vorlage_gewaehlt)
        z.addWidget(self.vorlage, 1)
        self.vorlage_speichern = QPushButton(_t("Als Vorlage speichern …"))
        self.vorlage_speichern.setToolTip(_t("Die jetzigen Einstellungen unter einem Namen ablegen."))
        self.vorlage_speichern.clicked.connect(self._vorlage_speichern)
        z.addWidget(self.vorlage_speichern)
        self.vorlage_loeschen = QPushButton(_t("Vorlage löschen"))
        self.vorlage_loeschen.setToolTip(_t("Die gewählte eigene Vorlage löschen (mitgelieferte bleiben)."))
        self.vorlage_loeschen.clicked.connect(self._vorlage_loeschen)
        z.addWidget(self.vorlage_loeschen)
        v.addLayout(z)
        # Regler
        e = K.einstellungen(m.get("zuletzt"))
        g = QGridLayout()

        def zahl(von, bis, wert, schritt, einheit, tipp):
            s = QSpinBox()
            s.setRange(von, bis)
            s.setSingleStep(schritt)
            s.setValue(wert)
            s.setSuffix(" " + einheit)
            s.setToolTip(_t(tipp))
            s.valueChanged.connect(self._geaendert)
            return s

        def wahl(paare, wert, tipp, uebersetzen=True):
            c = QComboBox()
            for schluessel, text in paare:
                c.addItem(_t(text) if uebersetzen else text, schluessel)
            c.setCurrentIndex(max(0, c.findData(wert)))
            c.setToolTip(_t(tipp))
            c.currentIndexChanged.connect(self._geaendert)
            return c

        self.dauer = zahl(K.DAUER_MIN, K.DAUER_MAX, e["dauer"], 1, "s", "Länge des Klangs.")
        self.f_von = zahl(K.F_MIN, K.F_MAX - K.BREITE_MIN, e["von"], 10, "Hz", "Tiefster Ton (unterer Bildrand).")
        self.f_bis = zahl(K.F_MIN + K.BREITE_MIN, K.F_MAX, e["bis"], 100, "Hz", "Höchster Ton (oberer Bildrand).")
        self.skala = wahl(SKALA_NAMEN, e["skala"],
                          "gleichmäßig: gleiche Abstände in Hz – so zeigt ein Wasserfall die Töne.\n"
                          "musikalisch: gleiche Abstände in Halbtönen – unten liegen die Töne dichter.")
        self.raster = wahl(RASTER_NAMEN, e["raster"],
                           "Jeder Ton rastet auf den nächsten Ton der Tonart ein. Das Bild klingt dann nach Akkorden\n"
                           "und Läufen statt nach Rauschen. Obertöne: Vielfache des Grundtons.")
        # Notennamen stehen nicht im Wörterbuch (ein einzelner Buchstabe hieße dort überall gleich)
        noten = NOTEN_EN if dxm_i18n.aktiv() else K.GRUNDTOENE
        self.grundton = wahl(tuple((i, n) for i, n in enumerate(noten)), e["grundton"],
                             "Grundton der Tonart (nur mit Harmonie-Raster).", uebersetzen=False)
        self.umfang = zahl(K.UMFANG_MIN, K.UMFANG_MAX, e["umfang"], 2, "dB",
                           "Lautstärke-Unterschied zwischen Weiß und dem dunkelsten Grau.\n"
                           "Klein: auch dunkle Stellen sind gut zu hören. Groß: nur das Helle tritt hervor.")
        self.qualitaet = wahl(QUALITAET_NAMEN, e["qualitaet"],
                              "schnell: bis 64 Töne, 24 kHz – ist gleich fertig.\n"
                              "fein: bis 256 Töne, 48 kHz – rechnet länger (bei 60 s etwa eine Viertelminute).")
        self.stereo = QSlider(Qt.Horizontal)
        self.stereo.setRange(0, 100)
        self.stereo.setSingleStep(5)
        self.stereo.setPageStep(20)
        self.stereo.setValue(e["stereo"])
        self.stereo.setToolTip(_t("Breite des Klangs: Jeder Ton bekommt einen festen Platz zwischen links und rechts.\n"
                                  "Ganz links am Regler: Mono."))
        self.stereo.valueChanged.connect(self._geaendert)
        self.stereo_text = QLabel("")
        self.stereo_text.setMinimumWidth(90)
        for zeile, paare in enumerate((((_t("Dauer"), self.dauer), (_t("Töne von"), self.f_von), (_t("bis"), self.f_bis)),
                                       ((_t("Tonleiter"), self.skala), (_t("Harmonie-Raster"), self.raster),
                                        (_t("Grundton"), self.grundton)),
                                       ((_t("Lautstärke-Umfang"), self.umfang), (_t("Qualität"), self.qualitaet),
                                        (_t("Stereo"), self.stereo)))):
            for i, (titel, w) in enumerate(paare):
                g.addWidget(QLabel(titel), zeile, 2 * i)
                g.addWidget(w, zeile, 2 * i + 1)
        g.addWidget(self.stereo_text, 2, 6)
        g.setColumnStretch(5, 1)
        v.addLayout(g)
        self.tauschen = QCheckBox(_t("Hell und Dunkel tauschen"))
        self.tauschen.setToolTip(_t("Für dunkle Zeichnungen auf hellem Grund: dann klingt die Zeichnung, nicht das Papier."))
        self.tauschen.setChecked(e["tauschen"])
        self.senkrecht = QCheckBox(_t("Zeit läuft von oben nach unten (wie im Wasserfall)"))
        self.senkrecht.setToolTip(_t("Ohne Haken läuft die Zeit von links nach rechts, die Töne steigen von unten nach oben.\n"
                                     "Mit Haken: oben beginnt der Klang, links liegen die tiefen Töne."))
        self.senkrecht.setChecked(e["senkrecht"])
        for w in (self.tauschen, self.senkrecht):
            w.toggled.connect(self._geaendert)
            v.addWidget(w)
        self.stand = QLabel(_t("Ein Bild wählen – dann zeigt die Vorschau, wie es klingt."))
        self.stand.setWordWrap(True)
        v.addWidget(self.stand)
        self.balken = QProgressBar()
        self.balken.setRange(0, 100)
        self.balken.setFormat(_t("rechnet … %p %"))
        self.balken.hide()
        v.addWidget(self.balken)
        z = QHBoxLayout()
        self.hoeren = QPushButton(_t("Anhören"))
        self.hoeren.setToolTip(_t("Den Klang über das Standard-Wiedergabegerät des PCs abspielen."))
        self.hoeren.clicked.connect(self.anhoeren)
        self.stopp = QPushButton(_t("Stopp"))
        self.stopp.setToolTip(_t("Wiedergabe bzw. Rechnung beenden."))
        self.stopp.clicked.connect(self.anhalten)
        self.speichern = QPushButton(_t("Als WAV speichern …"))
        self.speichern.setToolTip(_t("Den Klang als WAV-Datei ablegen (16 Bit; mit Stereo zwei Kanäle)."))
        self.speichern.clicked.connect(self.als_wav)
        self.zu = QPushButton(_t("Schließen"))
        self.zu.clicked.connect(self.close)
        for w in (self.hoeren, self.stopp, self.speichern):
            z.addWidget(w)
        z.addStretch(1)
        z.addWidget(self.zu)
        v.addLayout(z)
        self.hinweis = QLabel(_t("Von hier wird nichts gesendet. Für ein Bild im Wasserfall der Gegenstation: Knopf „Wasserfall-Bild …“."))
        self.hinweis.setWordWrap(True)
        self.hinweis.setStyleSheet("QLabel{color:#6b7280}")
        v.addWidget(self.hinweis)
        self.hoeren.setVisible(Spieler.moeglich())      # ohne Abspielprogramm gibt es den Knopf nicht
        self.uhr = QTimer(self)
        self.uhr.setSingleShot(True)
        self.uhr.timeout.connect(self._ausgespielt)
        self.fertig.connect(self._fertig)
        self.fortschritt.connect(self.balken.setValue)
        self._spielt = False
        self._laedt = False
        self._vorlagen_fuellen()
        self._knoepfe()
        self.resize(720, self.sizeHint().height())
        if m.get("bild") and os.path.isfile(str(m.get("bild"))):
            self.laden(str(m["bild"]))
        else:
            self._rechnen()

    # ---------- Einstellungen ----------
    def _merk(self):
        m = self.app.E.m.get("BildKlang")
        if not isinstance(m, dict):
            m = self.app.E.m["BildKlang"] = {}
        if not isinstance(m.get("vorlagen"), dict):
            m["vorlagen"] = {}
        return m

    def einstellungen(self):
        return K.einstellungen({"dauer": self.dauer.value(), "von": self.f_von.value(), "bis": self.f_bis.value(),
                                "skala": self.skala.currentData(), "raster": self.raster.currentData(),
                                "grundton": self.grundton.currentData(), "stereo": self.stereo.value(),
                                "umfang": self.umfang.value(), "tauschen": self.tauschen.isChecked(),
                                "senkrecht": self.senkrecht.isChecked(), "qualitaet": self.qualitaet.currentData()})

    def setzen(self, e):
        """Alle Regler auf diese Einstellungen stellen (fehlende Angaben bleiben, wie sie sind)."""
        e = K.einstellungen(dict(self.einstellungen(), **(e if isinstance(e, dict) else {})))
        self._laedt = True
        try:
            self.dauer.setValue(e["dauer"])
            self.f_von.setValue(e["von"])
            self.f_bis.setValue(e["bis"])
            self.skala.setCurrentIndex(max(0, self.skala.findData(e["skala"])))
            self.raster.setCurrentIndex(max(0, self.raster.findData(e["raster"])))
            self.grundton.setCurrentIndex(max(0, self.grundton.findData(e["grundton"])))
            self.stereo.setValue(e["stereo"])
            self.umfang.setValue(e["umfang"])
            self.tauschen.setChecked(e["tauschen"])
            self.senkrecht.setChecked(e["senkrecht"])
            self.qualitaet.setCurrentIndex(max(0, self.qualitaet.findData(e["qualitaet"])))
        finally:
            self._laedt = False
        self._rechnen()

    def _sichern(self):
        m = self._merk()
        m["zuletzt"] = self.einstellungen()
        if self.pfad:
            m["bild"] = self.pfad
        try:
            self.app.E.speichern()
        except Exception:
            pass

    # ---------- Vorlagen ----------
    def _vorlagen_fuellen(self, wahl=None):
        c = self.vorlage
        c.blockSignals(True)
        c.clear()
        c.addItem(_t("– Vorlage wählen –"), None)
        for name, _ in K.VORLAGEN:
            c.addItem(_t(name), "fest:" + name)
        eigene = sorted(self._merk()["vorlagen"], key=str.lower)
        if eigene:
            c.insertSeparator(c.count())
            for name in eigene:
                c.addItem(name, "eigen:" + name)
        i = c.findData(wahl) if wahl is not None else 0
        c.setCurrentIndex(max(0, i))
        c.blockSignals(False)
        self._knoepfe()

    def _vorlage_gewaehlt(self, *_):
        d = self.vorlage.currentData()
        if d:
            art, name = d.split(":", 1)
            werte = dict(K.VORLAGEN).get(name) if art == "fest" else self._merk()["vorlagen"].get(name)
            if isinstance(werte, dict):
                # die Qualität gehört nicht zur Vorlage: sie bleibt, wie sie eingestellt ist
                self.setzen({k: w for k, w in werte.items() if k != "qualitaet"})
                self.vorlage.setCurrentIndex(max(0, self.vorlage.findData(d)))
        self._knoepfe()

    def vorlage_ablegen(self, name):
        """Die jetzigen Einstellungen als eigene Vorlage name speichern. Liefert den Namen oder "" (kein Name)."""
        name = " ".join(str(name or "").split())[:40]
        if not name:
            return ""
        werte = self.einstellungen()
        werte.pop("qualitaet", None)
        self._merk()["vorlagen"][name] = werte
        self._sichern()
        self._vorlagen_fuellen("eigen:" + name)
        return name

    def _vorlage_speichern(self):
        d = self.vorlage.currentData() or ""
        vorschlag = d[6:] if d.startswith("eigen:") else ""
        name, ok = QInputDialog.getText(self, _t("Vorlage speichern"), _t("Name der Vorlage:"), text=vorschlag)
        if ok and self.vorlage_ablegen(name):
            self.stand.setText(_t("Vorlage „%s“ gespeichert.") % " ".join(name.split())[:40])

    def _vorlage_loeschen(self):
        d = self.vorlage.currentData() or ""
        if not d.startswith("eigen:"):
            return
        self._merk()["vorlagen"].pop(d[6:], None)
        self._sichern()
        self._vorlagen_fuellen()
        self.stand.setText(_t("Vorlage „%s“ gelöscht.") % d[6:])

    # ---------- Bild ----------
    def _waehlen(self):
        ordner = os.path.dirname(self.pfad) if self.pfad else str(self._merk().get("ordner", ""))
        pfad, _ = QFileDialog.getOpenFileName(self, _t("Bild für den Klang"), ordner,
                                              _t("Bilder (*.png *.jpg *.jpeg *.bmp *.gif)"))
        if pfad:
            self.laden(pfad)

    def laden(self, pfad):
        q = QImage(pfad)
        if q.isNull() or q.width() < 4 or q.height() < 4:
            self.quelle, self.grau, self._vorschau = None, None, None
            self.datei.setText(_t("Diese Datei lässt sich nicht als Bild lesen."))
            self.bild.clear()
            self._knoepfe()
            return False
        self.anhalten()
        self.pfad, self.quelle = pfad, auf_schwarz(q)
        self.datei.setText("%s  (%d × %d)" % (os.path.basename(pfad), q.width(), q.height()))
        self._rechnen()
        return True

    def _geaendert(self, *_):
        if self._laedt:
            return
        d = self.vorlage.currentData()
        if d:
            self.vorlage.setCurrentIndex(0)             # von Hand verstellt: es ist nicht mehr die Vorlage
        self._rechnen()

    def _rechnen(self):
        """Vorschau und Angaben neu – gerechnet wird der Klang erst auf „Anhören“ oder „Als WAV speichern“."""
        e = self.einstellungen()
        self.grundton.setEnabled(e["raster"] != "aus")
        self.stereo_text.setText(_t("Mono") if e["stereo"] == 0 else "%d %%" % e["stereo"])
        if self.quelle is None:
            self.grau = None
            self._knoepfe()
            return
        n_toene, n_zeit = K.plan(self.quelle.width(), self.quelle.height(), e)
        self.grau = raster_feld(self.quelle, n_toene, n_zeit, e["senkrecht"])
        bild = K.vorschau(self.grau, e)
        leer = not bild.any()
        if e["senkrecht"]:
            bild = bild[::-1].T                         # zeigen, wie das Bild liegt: Zeit nach unten, Töne nach rechts
        self._vorschau = _qbild(bild)
        self._zeigen()
        f, _h, _nr = K.huellen(self.grau, e)
        text = _t("%d Töne (%d bis %d Hz) · %d Zeitschritte · %d s · %d kHz · %s") % (
            len(f), int(round(f[0])), int(round(f[-1])), n_zeit, e["dauer"], K.rate(e) // 1000,
            _t("Stereo") if e["stereo"] else _t("Mono"))
        if e["raster"] != "aus":
            text += " · " + _t("%d Bildzeilen rasten auf %d Töne ein") % (n_toene, len(f))
        if leer:
            text += " · " + _t("nichts zu hören – das Bild ist schwarz (Hell und Dunkel tauschen?)")
        self.stand.setText(text)
        self._leer = leer
        self._knoepfe()

    def _zeigen(self):
        q = getattr(self, "_vorschau", None)
        if q is not None:
            self.bild.setPixmap(QPixmap.fromImage(q).scaled(max(16, self.bild.width() - 4), max(16, self.bild.height() - 4),
                                                            Qt.IgnoreAspectRatio, Qt.SmoothTransformation))

    def _knoepfe(self):
        bereit = self.grau is not None and not getattr(self, "_leer", True)
        rechnet = self._auftrag is not None
        self.hoeren.setEnabled(bereit and not rechnet)
        self.speichern.setEnabled(bereit and not rechnet)
        self.stopp.setEnabled(rechnet or self._spielt)
        self.vorlage_loeschen.setEnabled(str(self.vorlage.currentData() or "").startswith("eigen:"))

    # ---------- Klang rechnen ----------
    def _schluessel(self):
        e = self.einstellungen()
        return (self.pfad, tuple(sorted(e.items())))

    def klang_holen(self, danach):
        """Den Klang zu den jetzigen Einstellungen bereitstellen und dann danach(klang, rate) rufen. Ist er schon
        gerechnet, sofort; sonst rechnet ein eigener Faden, das Fenster bleibt bedienbar (Fortschritt, Stopp)."""
        if self.grau is None or self._auftrag is not None:
            return
        key = self._schluessel()
        e = self.einstellungen()
        if self._fertig_klang is not None and self._fertig_klang[0] == key:
            danach(self._fertig_klang[1], self._fertig_klang[2])
            return
        self._auftrag = (key, danach)
        self._abbruch.clear()
        self.balken.setValue(0)
        self.balken.show()
        self._knoepfe()
        grau = self.grau.copy()

        def arbeit():
            try:
                x = K.klang(grau, e, fortschritt=self.fortschritt.emit, abbruch=self._abbruch.is_set)
                ergebnis = (x, K.rate(e)) if x is not None else None
            except Exception as ex:
                ergebnis = "%s" % ex
            try:
                self.fertig.emit(key, ergebnis)
            except RuntimeError:
                pass                                    # das Fenster gibt es nicht mehr

        threading.Thread(target=arbeit, daemon=True).start()

    def _fertig(self, key, ergebnis):
        auftrag, self._auftrag = self._auftrag, None
        self.balken.hide()
        self._knoepfe()
        if auftrag is None or auftrag[0] != key or ergebnis is None:
            return                                      # abgebrochen
        if isinstance(ergebnis, str):
            self.stand.setText(_t("Der Klang ließ sich nicht rechnen: %s") % ergebnis)
            return
        x, sr = ergebnis
        self._fertig_klang = (key, x, sr)
        auftrag[1](x, sr)

    # ---------- Anhören ----------
    def anhoeren(self):
        if self.grau is None or not Spieler.moeglich():
            return
        ziel = wohin(getattr(getattr(self.app, "sender", None), "c", None))
        if ziel == "funk":
            self.stand.setText(_t("Nicht abgespielt: Das Standard-Wiedergabegerät von Windows ist die Soundkarte, über die das "
                                  "Programm sendet – der Klang ginge ans Funkgerät. Zum Anhören in Windows die Lautsprecher "
                                  "als Standardgerät wählen, oder den Klang als WAV speichern."))
            return
        if ziel == "frage" and not self._gefragt:
            antwort = QMessageBox.question(
                self, _t("Bild zu Klang"),
                _t("Für das Senden ist in den Einstellungen kein eigenes Wiedergabegerät gewählt – gesendet wird über das "
                   "Standardgerät von Windows. Dorthin geht auch dieser Klang.\n\nHängt daran ein Funkgerät, bitte „Nein“ "
                   "wählen. Jetzt anhören?"), QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if antwort != QMessageBox.Yes:
                return
            self._gefragt = True
        self.klang_holen(self._abspielen)

    def _abspielen(self, x, sr):
        pfad = os.path.join(tempfile.gettempdir(), "dxe_klang_%d.wav" % os.getpid())
        try:
            self.spieler.stopp()
            K.wav_schreiben(pfad, x, sr)
            if not self.spieler.spielen(pfad):
                return
        except Exception as ex:
            self.stand.setText(_t("Abspielen hat nicht geklappt: %s") % ex)
            return
        self._spielt = True
        self.uhr.start(int(len(x) / float(sr) * 1000) + 300)
        self._knoepfe()

    def _ausgespielt(self):
        self._spielt = False
        self._knoepfe()

    def anhalten(self):
        """Stopp: laufende Rechnung abbrechen, Wiedergabe beenden."""
        if self._auftrag is not None:
            self._abbruch.set()
        self.uhr.stop()
        if self._spielt:
            self.spieler.stopp()
        self._spielt = False
        self._knoepfe()

    # ---------- Speichern ----------
    def als_wav(self):
        if self.grau is None:
            return
        m = self._merk()
        ordner = str(m.get("ordner") or os.path.dirname(self.pfad) or os.path.expanduser("~"))
        name = os.path.splitext(os.path.basename(self.pfad))[0] + "_Klang.wav"
        pfad, _ = QFileDialog.getSaveFileName(self, _t("Klang speichern"), os.path.join(ordner, name), _t("WAV-Datei (*.wav)"))
        if not pfad:
            return
        if not pfad.lower().endswith(".wav"):
            pfad += ".wav"
        self.klang_holen(lambda x, sr, pfad=pfad: self.wav_ablegen(pfad, x, sr))

    def wav_ablegen(self, pfad, x, sr):
        try:
            K.wav_schreiben(pfad, x, sr)
        except Exception as ex:
            self.stand.setText(_t("Speichern hat nicht geklappt: %s") % ex)
            return False
        self._merk()["ordner"] = os.path.dirname(pfad)
        self._sichern()
        self.stand.setText(_t("Gespeichert: %s (%.1f s, %d kHz, %s)") % (pfad, len(x) / float(sr), sr // 1000,
                                                                       _t("Stereo") if x.ndim == 2 else _t("Mono")))
        return True

    # ---------- Fenster ----------
    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        if self.quelle is not None:
            self._zeigen()

    def closeEvent(self, ev):
        self.anhalten()
        self._sichern()
        super().closeEvent(ev)
