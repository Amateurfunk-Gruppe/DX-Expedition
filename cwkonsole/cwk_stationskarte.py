# -*- coding: utf-8 -*-
"""Info-Fenster auf der Karte: ein Klick auf eine Station öffnet es, ✕ schließt es. Es gibt immer nur eines –
ein neuer Klick ersetzt den Inhalt. Nach dem Vorbild der Stationskarte in WSJT-X DX Expedition.

Drei Arten von Stationen stehen auf der Karte: „gehoert“ (wen ich höre), „rbn“ (wer laut Reverse Beacon Network
in CW ruft) und „psk“ (wer mich hört – PSK Reporter oder ein Skimmer)."""
import time

from PyQt5.QtCore import QEvent, QPoint, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QPixmap
from PyQt5.QtWidgets import (QAbstractButton, QFrame, QGraphicsDropShadowEffect, QHBoxLayout, QLabel, QPushButton,
                             QToolButton, QVBoxLayout, QWidget)

import cwk_cty
import cwk_log
import cwk_qrz

RICHTUNG = ["N", "NNO", "NO", "ONO", "O", "OSO", "SO", "SSO", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]
TAGE = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
ERDUMFANG = 40030.0
BAND_FARBE = {"160m": "#a855f7", "80m": "#6366f1", "60m": "#0ea5e9", "40m": "#3b82f6", "30m": "#14b8a6", "20m": "#22c55e",
              "17m": "#84cc16", "15m": "#eab308", "12m": "#f97316", "10m": "#ef4444", "6m": "#e11d48", "4m": "#d946ef",
              "2m": "#f472b6", "70cm": "#94a3b8", "23cm": "#64748b"}
HELLE_BAENDER = ("#eab308", "#84cc16", "#22c55e", "#14b8a6", "#0ea5e9", "#94a3b8", "#f472b6")


def richtung(az):
    return RICHTUNG[int((az % 360) / 22.5 + 0.5) % 16]


def tag_text(h):
    if h > 0:
        return "<b style='color:#d97706'>Tag</b> (Sonne %d° hoch)" % round(h)
    if h > -6:
        return "<b style='color:#7c3aed'>Dämmerung</b> (Sonne %d° unter dem Horizont)" % round(-h)
    return "<b style='color:#1e3a8a'>Nacht</b> (Sonne %d° unter dem Horizont)" % round(-h)


def tausend(n):
    return format(int(round(n)), ",").replace(",", ".")


def vor_text(sekunden):
    m = int(max(0, sekunden) // 60)
    if m < 1:
        return "gerade eben"
    if m < 120:
        return "vor 1 Min." if m == 1 else "vor %d Min." % m
    return "vor %d Std." % (m // 60)


def band_marke(band):
    if not band:
        return ""
    bf = BAND_FARBE.get(band, "#64748b")
    bt = "#10200a" if bf in HELLE_BAENDER else "#ffffff"
    return " &nbsp;<span style='background:%s; color:%s; font-weight:bold'>&nbsp;%s&nbsp;</span>" % (bf, bt, band)


def gehoert_hz(s):
    """Frequenz (Hz, auf 10 Hz), auf der die Station mich in CW gehört hat – dort hat sie zuletzt zugehört.
    0, wenn sie mich in einer anderen Betriebsart gehört hat (für einen Anruf in CW taugt die Frequenz dann nicht)."""
    if (s.get("mode") or "").upper() != "CW" or not s.get("freq"):
        return 0
    return int(round(s["freq"] / 10.0)) * 10


def zeilen(art, s, mein_locator, sp, sonnenhoehe, jetzt=None):
    """Der Inhalt des Fensters: (Titel, Fahne, [(Name, Wert als HTML)], Hinweis in der letzten Zeile).
    art: „gehoert“, „rbn“ oder „psk“; s: die Station, wie die Karte sie führt; sp: Stand der Sonne."""
    jetzt = time.time() if jetzt is None else jetzt
    call = s["call"]
    d = cwk_cty.info(call, mein_locator) or {}
    land = d.get("land") or s.get("land") or ""
    z = []
    g = time.gmtime(s["t"])
    wann = "%s, %s UTC (%s)" % (TAGE[g.tm_wday], time.strftime("%d.%m.%Y %H:%M:%S", g), vor_text(jetzt - s["t"]))
    ort = (s["lat"], s["lon"])
    if art == "rbn":
        z.append(("Ruft in CW", wann))
        sk = sorted(s.get("spotter") or [])
        wo = {"DL": "in Deutschland", "WELT": "weltweit"}.get(s.get("gebiet"), "in Europa")
        z.append(("Gehört von", "%d Skimmer%s %s%s" % (len(sk), "" if len(sk) == 1 else "n", wo,
                                                           (" <span style='color:#64748b'>(%s%s)</span>"
                                                            % (", ".join(sk[:4]), " …" if len(sk) > 4 else "")) if sk else "")))
        z.append(("Locator", "<span style='color:#94a3b8'>– (Landesmitte)</span>"))
        z.append(("Frequenz", ("%.1f kHz" % s["khz"]).replace(".", ",") + band_marke(s.get("band")) + " CW"))
        z.append(("Signal", "<b>%+d dB</b> beim Skimmer · %d WPM" % (s["db"], s["wpm"])))
    elif art == "psk":
        skimmer = str(s.get("grid") or "").endswith("(Skimmer)")
        z.append(("Hat dich gehört", "<b style='color:#0e7490'>%s</b> (%s)" % (
            "%+d dB" % s["snr"] if s.get("snr") is not None else "ohne Rapport", "Skimmer, Reverse Beacon Network" if skimmer else "PSK Reporter")))
        z.append(("Zuletzt", wann))
        if s.get("n", 1) > 1:
            z.append(("Meldungen", "%d×" % s["n"]))
        z.append(("Locator", "<span style='color:#94a3b8'>– (Landesmitte)</span>" if skimmer else (s.get("grid") or "–")))
        if s.get("freq"):
            z.append(("Gehört auf", ("%.6f MHz" % (s["freq"] / 1e6)).replace(".", ",") + band_marke(cwk_log.band_von(s["freq"]))
                      + " " + (s.get("mode") or "")))
    else:
        z.append(("Empfangen", wann))
        z.append(("Gehört", "%d× seit %s UTC" % (s.get("n", 1), time.strftime("%H:%M", time.gmtime(s.get("erst", s["t"]))))))
        z.append(("Locator", (d.get("locator") or "–") if s.get("genau") else "<span style='color:#94a3b8'>– (Landesmitte)</span>"))
        if s.get("hz"):
            z.append(("Frequenz", ("%.1f kHz" % (s["hz"] / 1000.0)).replace(".", ",") + band_marke(s.get("band")) + " CW"))
        elif s.get("band"):
            z.append(("Band", band_marke(s["band"]).replace(" &nbsp;", "", 1) + " CW"))
    ich = cwk_cty.grid_to_ll(mein_locator)
    if ich:
        km, az = cwk_cty.dist_az(ich, ort)
        lp = (az + 180) % 360
        z.append(("Entfernung", "%s km &nbsp;<span style='color:#64748b'>(langer Weg %s km)</span>" % (tausend(km), tausend(ERDUMFANG - km))))
        z.append(("Antenne", "<b style='color:#0e7490'>%d° %s</b> · langer Weg <b>%d° %s</b>" % (round(az) % 360, richtung(az), round(lp) % 360, richtung(lp))))
    if d:
        z.append(("Gebiet", "%s · CQ-Zone %s · ITU-Zone %s" % (d.get("kontinent"), d.get("cq"), d.get("itu"))))
    z.append(("Bei der Station", tag_text(sonnenhoehe(ort[0], ort[1], sp))))
    if ich:
        z.append(("Bei dir", tag_text(sonnenhoehe(ich[0], ich[1], sp))))
    titel = "<b>%s</b> · %s" % (call, land) if land else "<b>%s</b>" % call
    hinweis = "Doppelklick auf die Station in der Karte: Funkgerät auf ihre Frequenz" if art == "rbn" else ""
    return titel, d.get("fahne") or "", z, hinweis


class StationsFenster(QFrame):
    uebernehmen = pyqtSignal(str, int)            # Rufzeichen, Frequenz der Station in Hz (0 = keine)
    gehoert_auf = pyqtSignal(str, int)            # Rufzeichen, Frequenz in Hz, auf der die Station mich in CW gehört hat
    merken = pyqtSignal(str)                      # Rufzeichen auf die Merkliste oder wieder herunter

    def __init__(self, seite, eltern):
        """seite: liefert die Daten – finde(art, call), my_grid(), sonne(), gemerkt(call); eltern: die Karte."""
        super().__init__(eltern)
        self.seite = seite
        self.call = None
        self.art = ""
        self.fest = None                             # vom Benutzer verschobene Position
        self._zieh = None
        self.setObjectName("dxPopup")
        import cwk_farben as F
        # Farben: Fläche, Rand, Schrift, Kreuz, Knopf, Knopfrand, Knopf unter der Maus (hell bzw. dunkles Farbschema)
        fl, rd, sc, kz, kn, kr, kh = (("#0a1724", "#1d5d78", "#dce8f7", "#8fb0c8", "#173a53", "#245777", "#245777") if F.dunkel()
                                      else ("#f8fafc", "#c7d0dd", "#1f2937", "#475569", "#e2e8f0", "#cbd5e1", "#cbd5e1"))
        self.setStyleSheet(
            "#dxPopup{background:%s; border:1px solid %s; border-radius:10px}" % (fl, rd) +
            "#dxPopup QLabel{color:%s; background:transparent}" % sc +
            "#dxPopup QToolButton{color:%s; border:none; font-size:15px; font-weight:bold; padding:0 4px; background:transparent}" % kz +
            "#dxPopup QToolButton:hover{color:#ffffff; background:#dc2626; border-radius:4px}"
            "#dxPopup QPushButton{background:%s; color:%s; border:1px solid %s; border-radius:4px; " % (kn, sc, kr) +
            "padding:3px 9px; font-weight:normal; min-height:0}"
            "#dxPopup QPushButton:hover{background:%s}" % kh)
        schatten = QGraphicsDropShadowEffect(self)
        schatten.setBlurRadius(18)
        schatten.setOffset(0, 3)
        schatten.setColor(QColor(0, 0, 0, 120))
        self.setGraphicsEffect(schatten)
        v = QVBoxLayout(self)
        v.setContentsMargins(12, 8, 8, 10)
        v.setSpacing(6)
        kopf = QHBoxLayout()
        self.fahne = QLabel()
        self.titel = QLabel()
        self.titel.setFont(QFont("Segoe UI", 11))
        self.zu = QToolButton()
        self.zu.setText("✕")
        self.zu.setToolTip("Schließen")
        self.zu.clicked.connect(self.schliessen)
        kopf.addWidget(self.fahne)
        kopf.addWidget(self.titel, 1)
        kopf.addWidget(self.zu, 0, Qt.AlignTop)
        v.addLayout(kopf)
        trenn = QFrame()
        trenn.setFrameShape(QFrame.HLine)
        import cwk_farben as F
        trenn.setStyleSheet("color:%s" % ("#1d5d78" if F.dunkel() else "#d5dce6"))
        v.addWidget(trenn)
        self.text = QLabel()
        self.text.setTextFormat(Qt.RichText)
        self.text.setFont(QFont("Segoe UI", 9))
        v.addWidget(self.text)
        knoepfe = QHBoxLayout()
        self.b_qrz = QPushButton("QRZ.com")
        self.b_qrz.setToolTip("Seite dieser Station bei QRZ.com im Browser öffnen")
        self.b_qrz.clicked.connect(lambda: cwk_qrz.seite_oeffnen(self.call))
        self.b_dx = QPushButton("Übernehmen")
        self.b_dx.clicked.connect(self._uebernehmen)
        self.b_merk = QPushButton("☆ Merken")
        self.b_merk.setToolTip("Station merken: sie bekommt auf der Karte einen goldenen Ring")
        self.b_merk.clicked.connect(self._merken)
        for b in (self.b_qrz, self.b_dx, self.b_merk):
            b.setFocusPolicy(Qt.NoFocus)
            knoepfe.addWidget(b)
        knoepfe.addStretch(1)
        v.addLayout(knoepfe)
        self.uhr = QTimer(self)
        self.uhr.timeout.connect(self.fuellen)
        self.setCursor(Qt.OpenHandCursor)
        for b in (self.b_qrz, self.b_dx, self.b_merk, self.zu):
            b.setCursor(Qt.PointingHandCursor)
        # Die Texte (QLabel) nehmen den Mausklick sonst selbst an – dann ließe sich das Fenster nicht ziehen.
        for kind in self.findChildren(QWidget):
            if not isinstance(kind, QAbstractButton):
                if isinstance(kind, QLabel):
                    kind.setTextInteractionFlags(Qt.NoTextInteraction)
                kind.installEventFilter(self)
        self.hide()

    # ---------- öffentlich ----------
    def zeigen(self, art, call, pos):
        """pos: Punkt in der Karte, neben dem das Fenster erscheinen soll."""
        if self.seite.finde(art, call) is None:
            return
        self.art, self.call = art, call
        self.fuellen()
        if self.call is None:
            return
        self.adjustSize()
        r = self.parentWidget().rect()
        if self.fest is not None:                    # einmal verschoben: bleibt an dieser Stelle
            x = max(0, min(self.fest.x(), r.width() - self.width()))
            y = max(0, min(self.fest.y(), r.height() - self.height()))
        else:
            x, y = pos.x() + 16, pos.y() - 30
            if x + self.width() > r.width() - 6:
                x = pos.x() - self.width() - 16
            x = max(6, x)
            y = max(6, min(y, r.height() - self.height() - 6))
        self.move(QPoint(int(x), int(y)))
        self.show()
        self.raise_()
        self.uhr.start(15000)

    def schliessen(self):
        self.hide()
        self.uhr.stop()
        self.call = None

    # ---------- verschieben: irgendwo auf das Fenster (nicht auf einen Knopf) klicken und ziehen ----------
    def eventFilter(self, obj, e):
        t = e.type()
        if t == QEvent.MouseButtonPress:
            self.mousePressEvent(e)
            return True
        if t == QEvent.MouseMove and self._zieh is not None:
            self.mouseMoveEvent(e)
            return True
        if t == QEvent.MouseButtonRelease and self._zieh is not None:
            self.mouseReleaseEvent(e)
            return True
        if t == QEvent.MouseButtonDblClick:
            self.mouseDoubleClickEvent(e)
            return True
        return False

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._zieh = e.globalPos() - self.pos()
            self.setCursor(Qt.ClosedHandCursor)
        e.accept()

    def mouseMoveEvent(self, e):
        if self._zieh is not None and e.buttons() & Qt.LeftButton:
            r = self.parentWidget().rect()
            p = e.globalPos() - self._zieh
            p.setX(max(0, min(p.x(), r.width() - self.width())))
            p.setY(max(0, min(p.y(), r.height() - self.height())))
            self.move(p)
            self.fest = p
        e.accept()

    def mouseReleaseEvent(self, e):
        if self._zieh is not None:
            self._zieh = None
            self.setCursor(Qt.OpenHandCursor)
        e.accept()

    def mouseDoubleClickEvent(self, e):
        """Doppelklick auf das Fenster: wieder von selbst neben die angeklickte Station setzen."""
        self.fest = None
        e.accept()

    def wheelEvent(self, e):
        e.accept()                                   # das Mausrad über dem Fenster soll die Karte nicht vergrößern

    # ---------- intern ----------
    def _uebernehmen(self):
        s = self.seite.finde(self.art, self.call) if self.call else None
        if s:
            hz = int(round(s["khz"] * 1000.0)) if self.art == "rbn" else (int(s.get("hz") or 0) if self.art == "gehoert" else 0)
            self.uebernehmen.emit(s["call"], hz)
            if self.art == "psk" and gehoert_hz(s):
                self.gehoert_auf.emit(s["call"], gehoert_hz(s))

    def _merken(self):
        if self.call:
            self.merken.emit(self.call)
            self.fuellen()

    def fuellen(self):
        s = self.seite.finde(self.art, self.call) if self.call else None
        if not s:
            self.schliessen()
            return
        titel, fahne, z, hinweis = zeilen(self.art, s, self.seite.my_grid(), self.seite.sonne(), self.seite.sonnenhoehe)
        pm = QPixmap()
        b = cwk_cty.flag_bytes(fahne) if fahne else None
        if b and pm.loadFromData(b):
            self.fahne.setPixmap(pm.scaledToHeight(16, Qt.SmoothTransformation))
            self.fahne.show()
        else:
            self.fahne.hide()
        self.titel.setText(titel)
        text = "<table cellspacing='0' cellpadding='1'>%s</table>%s" % ("".join(
            "<tr><td style='color:#64748b; padding-right:14px'>%s</td><td>%s</td></tr>" % (k, w) for k, w in z),
            "<div style='margin-top:6px; color:#64748b'><i>%s</i></div>" % hinweis if hinweis else "")
        import cwk_farben as F
        if F.dunkel():                          # dunkles Farbschema: die dunklen Schriftfarben aufhellen
            for alt, neu in (("#1e3a8a", "#7ea6ff"), ("#7c3aed", "#b99cff"), ("#0e7490", "#5fd4ff"), ("#64748b", "#8fb0c8"),
                             ("#d97706", "#ffb927")):
                text = text.replace(alt, neu)
        self.text.setText(text)
        self.b_merk.setText("★ Gemerkt" if self.seite.gemerkt(s["call"]) else "☆ Merken")
        self.b_dx.setToolTip("Rufzeichen in das Feld CALL übernehmen und zum Reiter „Funken“ wechseln –\n"
                             "dort kannst du die Station gleich rufen (F4)." + (
            "\nDas Funkgerät geht dabei auf die Frequenz der Station (%s kHz)." % ("%.1f" % s["khz"]).replace(".", ",")
            if self.art == "rbn" else
            "\nDas Funkgerät geht dabei auf die Frequenz, auf der die Station dich gehört hat (%s kHz) –\n"
            "dort hat sie zuletzt zugehört. Steht es schon dort, bleibt es stehen."
            % ("%.2f" % (gehoert_hz(s) / 1000.0)).replace(".", ",") if self.art == "psk" and gehoert_hz(s) else
            "\nDie Frequenz bleibt, wie sie ist: gehört wurdest du dort in %s, nicht in CW." % (s.get("mode") or "einer anderen Betriebsart")
            if self.art == "psk" else
            "\nDie Frequenz bleibt, wie sie ist."))
        if self.isVisible():
            self.adjustSize()
