# -*- coding: utf-8 -*-
"""Wasserfall-Fenster: Original widegraph.ui aus WSJT-X mit eigenem CPlotter."""
import base64
import os
from array import array

from PyQt5 import uic
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QCheckBox, QDialog, QPushButton, QVBoxLayout

HIER = os.path.dirname(os.path.abspath(__file__))


def _t(text):
    try:
        import dxm_i18n
        return dxm_i18n.tr(text)
    except Exception:
        return text


_SPEC_REGLER = None


def spec_regler(wg):
    """Regler links im Wasserfall aus WSJT-X: verschiebt die Grenze zwischen Wasserfall und Spektrum („Spec %“)."""
    global _SPEC_REGLER
    if _SPEC_REGLER is None:
        import dxm_panorama as pan

        class SpecRegler(pan.TrennRegler):
            GRIFF_H = 16
            UNTEN, OBEN = 10, 90                         # Prozent für das Spektrum, die der Regler erlaubt

            def __init__(self, wg):
                super().__init__(wg.widePlot)
                self.wg = wg
                self.setToolTip(_t("Grenze zwischen Wasserfall und Spektrum verschieben (Spec %).") + "\n"
                                + _t("Griff ziehen, auf die Schiene klicken oder Mausrad.") + "\n"
                                + _t("Nach oben: größeres Spektrum, nach unten: mehr Wasserfall. Doppelklick: 30 %."))

            def _masse(self):
                p = self.bild
                return p.SCALE_H, max(1, p.height() - p.SCALE_H)

            def _y_grenze(self):
                oben, H = self._masse()
                return oben + H - int(H * self.wg.sbPercent2dPlot.value() / 100)

            def _setzen(self, pct):
                self.wg.sbPercent2dPlot.setValue(max(self.UNTEN, min(self.OBEN, int(pct))))
                self.update()

            def _da(self):
                return True

            def _griff(self):
                return self._y_grenze() - self.y() - self.GRIFF_H / 2.0, self.GRIFF_H

            def _nach(self, y_lokal):
                y_lokal = max(self.GRIFF_H / 2.0, min(self.height() - self.GRIFF_H / 2.0, float(y_lokal)))
                oben, H = self._masse()
                self._setzen(round(100.0 * (oben + H - (y_lokal + self.y())) / H))

            def _rad(self, hoch):
                self._setzen(self.wg.sbPercent2dPlot.value() + (5 if hoch else -5))

            def _fertig(self):
                pass                                     # Spec % speichert sich schon beim Verstellen

            def _grund(self):
                self._setzen(30)

        _SPEC_REGLER = SpecRegler
    return _SPEC_REGLER(wg)


class WideGraph(QDialog):
    def __init__(self, app, eingebettet=False):
        super().__init__(None, Qt.Widget if eingebettet else Qt.Window)
        uic.loadUi(os.path.join(HIER, "ui", "widegraph.ui"), self)
        if eingebettet:
            self.setWindowFlags(Qt.Widget)
        self.app = app
        m = app.E.m
        # deutscher Text "Anpassen..." passt nicht in die 65 px aus der WSJT-X-Vorlage
        b = self.adjust_palette_push_button
        b.setMaximumWidth(16777215)
        b.setMinimumWidth(b.sizeHint().width())
        self.setWindowTitle(self.tr("Wide Graph") if self.tr("Wide Graph") != "Wide Graph" else "Wasserfall")
        p = self.widePlot
        self.bppSpinBox.setValue(int(m.get("WfBpp", m.get("WfBinsPerPixel", 4))))
        self.fStartSpinBox.setValue(int(m.get("WfStart", m.get("WfStartFreq", 0))))
        self.waterfallAvgSpinBox.setValue(int(m.get("WfWaterfallAvg", 2)))
        self.gainSlider.setValue(int(m.get("WfPlotGain", 0)))
        self.zeroSlider.setValue(int(m.get("WfPlotZero", 0)))
        p.navg, p.gain, p.zero = self.waterfallAvgSpinBox.value(), self.gainSlider.value(), self.zeroSlider.value()
        self.waterfallAvgSpinBox.valueChanged.connect(lambda v: (setattr(p, "navg", v), m.__setitem__("WfWaterfallAvg", v)))
        # Palette wie WSJT-X: alle Paletten aus WSJT-X, dazu die bisherige und eine eigene („Anpassen …“)
        import dxm_paletten
        self.paletteComboBox.blockSignals(True)
        self.paletteComboBox.clear()
        self.paletteComboBox.addItems(dxm_paletten.namen())
        self.paletteComboBox.setCurrentText(dxm_paletten.gueltig(m.get("WfPalette", dxm_paletten.STANDARD)))
        self.paletteComboBox.blockSignals(False)
        self.paletteComboBox.currentTextChanged.connect(self._palette)
        self.adjust_palette_push_button.clicked.connect(self._palette_anpassen)
        self.adjust_palette_push_button.setToolTip("Eigene Farben für den Wasserfall: fünf Stufen von schwach bis stark")
        p.set_palette(dxm_paletten.lut(self.paletteComboBox.currentText(), m.get("WfPaletteEigene")))
        p.bpp, p.fstart = self.bppSpinBox.value(), self.fStartSpinBox.value()
        self.bppSpinBox.valueChanged.connect(self._bpp)
        # „Bis“: Breite genau bis zur oberen Frequenz füllen (Vorgabe 3000 Hz – mehr lässt das SSB-Filter
        # des Funkgeräts ohnehin nicht durch). Aus: Bins/Pixel wie in WSJT-X.
        from PyQt5.QtWidgets import QHBoxLayout, QSpinBox
        self.cbBis = QCheckBox("Breite bis")
        self.cbBis.setToolTip("Wasserfall füllt die ganze Breite genau bis zu dieser Frequenz.\n"
                              "Aus: Breite nach Bins/Pixel wie in WSJT-X.")
        self.sbBis = QSpinBox()
        self.sbBis.setRange(1000, 6000)
        self.sbBis.setSingleStep(100)
        self.sbBis.setSuffix(" Hz")
        self.sbBis.setValue(int(m.get("WfBis", 3000) or 3000))
        self.sbBis.setToolTip(self.cbBis.toolTip())
        self.cbBis.setChecked(bool(m.get("WfBisAn", True)))
        bis_zeile = QHBoxLayout()
        bis_zeile.addWidget(self.cbBis)
        bis_zeile.addWidget(self.sbBis)
        self.cbBis.toggled.connect(self._bis)
        self.sbBis.valueChanged.connect(lambda _v: self._bis(self.cbBis.isChecked()))
        self.fStartSpinBox.valueChanged.connect(self._start)
        self.gainSlider.valueChanged.connect(lambda v: (setattr(p, "gain", v), m.__setitem__("WfPlotGain", v)))
        self.zeroSlider.valueChanged.connect(lambda v: (setattr(p, "zero", v), m.__setitem__("WfPlotZero", v)))
        # Spektrum unten
        self.sbPercent2dPlot.setValue(int(m.get("WfPercent2D", self.sbPercent2dPlot.value() or 30)))
        self.smoSpinBox.setValue(int(m.get("WfSmooth", self.smoSpinBox.value() or 1)))
        p.pct2d, p.art2d = self.sbPercent2dPlot.value(), self.spec2dComboBox.currentIndex()
        self.zero2dSlider.setValue(int(m.get("WfPlotZero2D", self.zero2dSlider.value())))
        p.gain2d, p.zero2d, p.smo = self.gain2dSlider.value(), self.zero2dSlider.value(), max(1, self.smoSpinBox.value())
        self.sbPercent2dPlot.valueChanged.connect(lambda v: (setattr(p, "pct2d", v), m.__setitem__("WfPercent2D", v), p.update()))
        self.spec2dComboBox.currentIndexChanged.connect(lambda i: (setattr(p, "art2d", i), p.update()))
        self.gain2dSlider.valueChanged.connect(lambda v: (setattr(p, "gain2d", v), p.update()))
        self.zero2dSlider.valueChanged.connect(lambda v: (setattr(p, "zero2d", v), m.__setitem__("WfPlotZero2D", v), p.update()))
        self.smoSpinBox.valueChanged.connect(lambda v: (setattr(p, "smo", max(1, v)), m.__setitem__("WfSmooth", v)))
        # Balken, Freq, Abflachen, Ref.-Spek. wie WSJT-X
        self.cbBars.setChecked(bool(m.get("WfBalken", True)))
        self.cbFreq.setChecked(bool(m.get("WfFreq", False)))
        self.cbFlatten.setChecked(bool(m.get("WfFlach", False)))
        p.balken, p.freq_zeigen, p.flach = self.cbBars.isChecked(), self.cbFreq.isChecked(), self.cbFlatten.isChecked()
        self.cbBars.setToolTip("Grüne Linien für den Rx-Bereich, rote für den Tx-Bereich durch den Wasserfall,\n"
                               "dazu ein weißer 50-Hz-Rahmen an der Maus – so sieht man, ob dort Platz ist")
        self.cbFreq.setToolTip("Frequenz unter der Maus laufend anzeigen")
        self.cbFlatten.setToolTip("Grundlinie über die ganze Breite ausgleichen: der Rand des Durchlassbereichs\n"
                                  "wird nicht dunkler, schwache Signale am Rand sind besser zu sehen")
        self.cbBars.toggled.connect(lambda an: (setattr(p, "balken", an), m.__setitem__("WfBalken", an), p.update()))
        self.cbFreq.toggled.connect(lambda an: (setattr(p, "freq_zeigen", an), m.__setitem__("WfFreq", an)))
        self.cbFlatten.toggled.connect(self._flach)
        self.cbRef.toggled.connect(self._ref)
        p.ref_fertig = self._ref_gemessen
        self._ref_laden()
        # Spektrum unten: „Q65_Sync“ und „Total power“ gibt es hier nicht
        while self.spec2dComboBox.count() > 4:
            self.spec2dComboBox.removeItem(4)
        # Split wie WSJT-X nur bei FST4 (untere Grenze fürs Dekodieren)
        self.fSplitSpinBox.setValue(int(m.get("WfSplit", 200) or 200))
        self.fSplitSpinBox.setToolTip("FST4: erst ab dieser Frequenz dekodieren")
        self.fSplitSpinBox.valueChanged.connect(self._split)
        self.modus(getattr(app, "mode", "FT8"))
        self.cbControls.toggled.connect(self.controls_widget.setVisible)
        self.cbControls.setChecked(m.get("WfControls", True))
        p.rxClicked.connect(lambda f: app.RxFreqSpinBox.setValue(f) or (not app.cbHoldTxFreq.isChecked() and app.TxFreqSpinBox.setValue(f)))
        p.txClicked.connect(lambda f: app.TxFreqSpinBox.setValue(f))
        p.rufzeichenDoppelklick.connect(lambda call, f: app.wasserfall_qso(call, f))   # wie WS: Doppelklick = QSO
        # Zeitstempel (Aus/Links/Rechts) wie WSJT-X, mit Band wie WS 3.2.1
        self.timestampComboBox.setCurrentIndex(int(m.get("WfZeit", 2)))
        p.zeitstempel = self.timestampComboBox.currentIndex()
        self.timestampComboBox.currentIndexChanged.connect(
            lambda i: (setattr(p, "zeitstempel", i), m.__setitem__("WfZeit", i), p.update()))
        # Rufzeichen im Wasserfall + Löschen (wie WS 3.2.1 „Show Callsigns“ / „Clear“)
        box = QVBoxLayout()
        self.cbRufzeichen = QCheckBox("Rufzeichen")
        self.cbRufzeichen.setToolTip("Dekodierte Rufzeichen im Wasserfall anzeigen.\n"
                                     "Grün = CQ, gelb = neues Land, rot = ruft dich, grau = sonstige")
        self.cbRufzeichen.setChecked(m.get("WfCalls", True))
        p.rufzeichen_an = self.cbRufzeichen.isChecked()
        self.cbRufzeichen.toggled.connect(lambda an: (setattr(p, "rufzeichen_an", an), m.__setitem__("WfCalls", an), p.update()))
        self.cbLand = QCheckBox("Fahne + Land")
        self.cbLand.setToolTip("Im Rufzeichen-Schild auch die Landesfahne und das Land zeigen")
        self.cbLand.setChecked(m.get("WfLand", True))
        p.land_an = self.cbLand.isChecked()
        self.cbLand.setEnabled(self.cbRufzeichen.isChecked())
        self.cbRufzeichen.toggled.connect(self.cbLand.setEnabled)
        self.cbLand.toggled.connect(lambda an: (setattr(p, "land_an", an), m.__setitem__("WfLand", an), p.update()))
        loeschen = QPushButton("Löschen")
        loeschen.setToolTip("Wasserfall und Rufzeichen leeren")
        loeschen.clicked.connect(p.leeren)
        self.neuerLook = QPushButton("Neuer Look")
        self.neuerLook.setToolTip("Wasserfall im neuen Look wie die CW-Konsole: NORMAL/3D, REF, FARBE, GROSS, TEMPO\n"
                                  "und das Band-Spektrum vom Funkgerät. Zurück hierher: Knopf ORIGINAL.")
        self.neuerLook.clicked.connect(lambda: hasattr(app, "wasserfall_look") and app.wasserfall_look(True))
        box.addLayout(bis_zeile)
        ruf_zeile = QHBoxLayout()            # beide Häkchen in einer Reihe: der Wasserfall bleibt so hoch wie bisher
        ruf_zeile.setSpacing(8)
        ruf_zeile.addWidget(self.cbRufzeichen)
        ruf_zeile.addWidget(self.cbLand)
        box.addLayout(ruf_zeile)
        knopf_zeile = QHBoxLayout()          # Löschen und Neuer Look in einer Reihe
        knopf_zeile.setSpacing(6)
        knopf_zeile.addWidget(loeschen)
        knopf_zeile.addWidget(self.neuerLook)
        box.addLayout(knopf_zeile)
        self.gridLayout.addLayout(box, 0, self.gridLayout.columnCount(), max(1, self.gridLayout.rowCount()), 1)
        geo = m.get("WfFenster")
        if eingebettet:
            pass
        elif geo:
            from PyQt5.QtCore import QByteArray
            self.restoreGeometry(QByteArray.fromBase64(geo.encode()))
        else:
            self.resize(int(m.get("WfPlotWidth", 918)) + 20, 300)
        self._bis(self.cbBis.isChecked())
        self.farben(bool(m.get("Dunkel")))
        self._gross = None
        self._zoom = 0
        self._knoepfe_einrichten()

    # ---------- Knöpfe im Bild wie im neuen Look: REF, FARBE, GROSS, SPAN, TEMPO ----------
    # Sie bedienen nur die Einstellungen, die der Wasserfall aus WSJT-X schon hat (Zero, Palette, Bis, N Avg).
    TEMPI = (("langsam", 5), ("mittel", 2), ("schnell", 1))          # N Avg: 0,5 s / 0,2 s / 0,1 s je Zeile
    BREITEN = (2500, 3000, 3500, 4000, 5000)
    ZOOMS = (1000, 500, 250)

    def _knoepfe_einrichten(self):
        import dxm_panorama as pan
        p = self.widePlot
        self.k_ref = pan.RefKnopf(p)
        self.k_ref.clicked.connect(self._ref_menue)
        self.k_ref.rad.connect(lambda d: self._ref_setzen(self._ref_wert() + d))
        self.k_farbe = pan.chip(p, "FARBE", 60, "Farben wählen: alle Paletten aus WSJT-X und die eigene.")
        self.k_farbe.clicked.connect(self._farbe_menue)
        self.k_gross = pan.chip(p, "GROSS", 62, "Der Wasserfall in einem eigenen, großen Fenster – beliebig groß zu ziehen,\n"
                                                "auch auf einem zweiten Bildschirm (F11: Vollbild). Fenster schließen: zurück hierher.")
        self.k_gross.clicked.connect(self.gross)
        self.k_neu = pan.chip(p, "NEUER LOOK", 92, "Zum Wasserfall im neuen Look: NORMAL/3D, TON/BAND und das Band-Spektrum vom Funkgerät.\n"
                                                   "Zurück hierher: Knopf ORIGINAL.")
        self.k_neu.clicked.connect(lambda: hasattr(self.app, "wasserfall_look") and self.app.wasserfall_look(True))
        self.spec_regler = spec_regler(self)
        p.links_frei = pan.TrennRegler.BREITE
        self.sbPercent2dPlot.valueChanged.connect(lambda _v: self.spec_regler.update())
        self.w_span = pan.wahl(p, 168)
        for hz in self.BREITEN:
            self.w_span.addItem(pan._t("SPAN 0 – %s kHz") % pan._komma("%g" % (hz / 1000.0)), "bis:%d" % hz)
        for hz in self.ZOOMS:
            self.w_span.addItem(pan._t("SPAN ± %s Hz um Rx") % hz, "zoom:%d" % hz)
        self.w_span.setToolTip("Breite des Wasserfalls: von 0 bis 2,5 … 5 kHz, oder vergrößert ± 1000 / 500 / 250 Hz\n"
                               "um die Rx-Frequenz (das Bild folgt dann der Rx-Frequenz).")
        self.w_span.activated.connect(self._span_gewaehlt)
        self.w_tempo = pan.wahl(p, 140)
        for schl, navg in self.TEMPI:
            self.w_tempo.addItem("TEMPO " + schl, navg)
        self.w_tempo.setToolTip("Wie schnell der Wasserfall läuft (N Avg): langsam 2 Zeilen je Sekunde,\n"
                                "mittel 5, schnell 10.")
        self.w_tempo.activated.connect(lambda i: self.waterfallAvgSpinBox.setValue(int(self.w_tempo.itemData(i))))
        self.waterfallAvgSpinBox.valueChanged.connect(lambda _v: self._knoepfe_zeigen())
        self.zeroSlider.valueChanged.connect(lambda _v: self._knoepfe_zeigen())
        self.zero2dSlider.valueChanged.connect(lambda _v: self._knoepfe_zeigen())
        self.cbBis.toggled.connect(lambda _v: self._knoepfe_zeigen())
        self.sbBis.valueChanged.connect(lambda _v: self._knoepfe_zeigen())
        p.installEventFilter(self)
        self._knoepfe_zeigen()
        self._knoepfe_setzen()

    def eventFilter(self, obj, e):
        if obj is self.widePlot and e.type() == e.Resize:
            self._knoepfe_setzen()
        return False

    def _knoepfe_setzen(self):
        p = self.widePlot
        w, h = p.width(), p.height()
        y = p.SCALE_H + 4                                  # unter der Frequenzskala
        self.k_ref.move(6, y)
        x = w - 6
        for b in (self.k_gross, self.k_neu, self.k_farbe):
            x -= b.width()
            b.move(x, y)
            b.setVisible(x > 6 + self.k_ref.width() + 6)
            x -= 6
        x = w - 6
        for wl in (self.w_tempo, self.w_span):
            x -= wl.width()
            wl.move(x, h - 24)
            wl.setVisible(x >= 150 and h >= 90)
            x -= 6
        # Regler für Spec % links: von unter REF bis kurz über den Boden (10 … 90 % Spektrum)
        oben, H = p.SCALE_H, max(1, h - p.SCALE_H)
        y_von = max(y + self.k_ref.height() + 4, oben + int(H * 0.10) - 10)
        y_bis = min(h - 2, oben + int(H * 0.90) + 10)
        self.spec_regler.setGeometry(0, y_von, self.spec_regler.BREITE, max(0, y_bis - y_von))
        self.spec_regler.setVisible(h >= 120 and y_bis - y_von > 40)
        for k in (self.spec_regler, self.k_ref, self.k_farbe, self.k_neu, self.k_gross, self.w_span, self.w_tempo):
            k.raise_()

    def _knoepfe_zeigen(self):
        """Knöpfe nach den Einstellungen beschriften (auch wenn sie unten in den Reglern geändert wurden)."""
        self.k_ref.beschriften(self._ref_wert(), self.zeroSlider.value() == 0 and self.zero2dSlider.value() == 0, False)
        self.k_ref.setToolTip(_t("Helligkeit des Wasserfalls und Höhe des Spektrums (Regler „Zero“).") + "\n"
                              + _t("AUTO: 0 dB. Fester Wert: heller (+) oder dunkler (−) in dB.") + "\n"
                              + _t("Mausrad: ±0,5 dB (schaltet AUTO aus). Klick: AUTO oder ein fester Wert."))
        i = self.w_tempo.findData(self.waterfallAvgSpinBox.value())
        self.w_tempo.setCurrentIndex(i)
        if self._zoom:
            i = self.w_span.findData("zoom:%d" % self._zoom)
        else:
            i = self.w_span.findData("bis:%d" % self.sbBis.value()) if self.cbBis.isChecked() else -1
        self.w_span.setCurrentIndex(i)

    # REF: verschiebt Zero (Wasserfall, 7 Stufen je dB) und Zero des Spektrums (6 je dB) gemeinsam
    def _ref_wert(self):
        db = self.app.E.m.get("WfRefDb")
        if isinstance(db, (int, float)) and int(round(db * 7)) == self.zeroSlider.value():
            return float(db)                         # der eingestellte Wert in 0,5-dB-Schritten
        return self.zeroSlider.value() / 7.0         # unten am Regler „Zero“ verstellt

    def _ref_setzen(self, db):
        db = max(-7.0, min(7.0, round(float(db) * 2.0) / 2.0))
        self.app.E.m["WfRefDb"] = db
        self.zeroSlider.setValue(int(round(db * 7)))
        self.zero2dSlider.setValue(int(round(db * 6)))
        self._knoepfe_zeigen()

    def _ref_menue(self):
        import dxm_panorama as pan
        from PyQt5.QtWidgets import QMenu, QWidgetAction
        m = QMenu(self)
        m.setStyleSheet(pan.MENUE_STIL)
        auto = self.zeroSlider.value() == 0 and self.zero2dSlider.value() == 0
        a = m.addAction(pan._t("AUTO – Rauschboden immer auf derselben Höhe"))
        a.setCheckable(True)
        a.setChecked(auto)
        a.triggered.connect(lambda _=False: self._ref_setzen(0.0))
        m.addSeparator()
        regler = pan.RefRegler(self._ref_wert())
        regler.schieber.setRange(-14, 14)                   # ± 7 dB (so weit reicht der Regler „Zero“)
        regler.gewaehlt.connect(self._ref_setzen)
        wa = QWidgetAction(m)
        wa.setDefaultWidget(regler)
        m.addAction(wa)
        m.addSeparator()
        for db in (5.0, 2.0, 1.0, 0.0, -1.0, -2.0, -5.0):
            b = m.addAction(("%+.0f dB" % db) if db else "0 dB")
            b.setCheckable(True)
            b.setChecked(not auto and abs(self._ref_wert() - db) < 0.01)
            b.triggered.connect(lambda _=False, db=db: self._ref_setzen(db))
        self._menue = m
        m.exec_(self.k_ref.mapToGlobal(self.k_ref.rect().bottomLeft()))

    def _farbe_menue(self):
        import dxm_paletten
        import dxm_panorama as pan
        from PyQt5.QtWidgets import QMenu
        m = QMenu(self)
        m.setStyleSheet(pan.MENUE_STIL)
        jetzt = self.paletteComboBox.currentText()
        for name in dxm_paletten.namen():
            text = "User defined" if name == dxm_paletten.EIGENE and pan._englisch() else name
            lut = dxm_paletten.lut(name, self.app.E.m.get("WfPaletteEigene"))
            pan.menue_zeile(m, pan.streifen_bild(lut), text, name == jetzt,
                            lambda n=name: self.paletteComboBox.setCurrentText(n))
        m.addSeparator()
        m.addAction(pan._t("Eigene Farben anpassen …")).triggered.connect(self._palette_anpassen)
        self._menue = m
        m.exec_(self.k_farbe.mapToGlobal(self.k_farbe.rect().bottomLeft()))

    def _span_gewaehlt(self, i):
        daten = self.w_span.itemData(i)
        if not daten:
            return
        art, hz = str(daten).split(":")
        hz = int(hz)
        p = self.widePlot
        if art == "bis":
            self._zoom = 0
            p.fstart = self.fStartSpinBox.value()
            self.sbBis.setValue(int(hz))
            if self.cbBis.isChecked():
                self._bis(True)
            else:
                self.cbBis.setChecked(True)
        else:
            self._zoom = int(hz)
            self._zoom_setzen()
        self._knoepfe_zeigen()

    def _zoom_setzen(self):
        """± Hz um die Rx-Frequenz (nur die Anzeige – Start und Bis in den Einstellungen bleiben, wie sie sind)."""
        p = self.widePlot
        rx = int(getattr(p, "rx", 1500) or 1500)
        p.fstart = max(0, rx + 25 - self._zoom)
        p.bis = p.fstart + 2 * self._zoom
        p.update()

    # GROSS: der Wasserfall in einem eigenen Fenster, an seinem Platz steht so lange ein Hinweis
    def gross(self):
        import dxm_panorama as pan
        if self._gross is not None:
            if self._gross.isMinimized():
                self._gross.showNormal()
            self._gross.raise_()
            self._gross.activateWindow()
            return
        halter = getattr(self.app, "wfHalter", None)
        if halter is None:
            return
        fen = pan.GrossFenster(self.app, pan._t("Wasserfall – WSJT-X DX Expedition"))
        fen.zu.connect(self.gross_zurueck)
        self._platzhalter = pan.Platzhalter()
        self._platzhalter.setText(pan._t("Der Wasserfall steht im großen Fenster.") + "\n" + pan._t("Klick hier: zurückholen"))
        self._platzhalter.geklickt.connect(self.gross_zurueck)
        i = halter.indexOf(self)
        halter.insertWidget(i, self._platzhalter)
        halter.setCurrentWidget(self._platzhalter)
        halter.removeWidget(self)
        fen.layout().addWidget(self)
        self.show()
        self._gross = fen
        g = self.app.E.m.get("WfGrossGeo") or []
        if len(g) == 4 and g[2] >= 400 and g[3] >= 200:
            fen.setGeometry(int(g[0]), int(g[1]), int(g[2]), int(g[3]))
        else:
            fen.resize(max(900, self.app.width() - 120), max(460, int(self.app.height() * 0.6)))
        fen.show()

    def gross_zurueck(self):
        fen = self._gross
        if fen is None:
            return
        self._gross = None
        halter = self.app.wfHalter
        r = fen.normalGeometry() if fen.isFullScreen() else fen.geometry()
        self.app.E.m["WfGrossGeo"] = [r.x(), r.y(), r.width(), r.height()]
        fen.layout().removeWidget(self)
        i = halter.indexOf(self._platzhalter)
        halter.insertWidget(max(0, i), self)
        halter.setCurrentWidget(self)
        halter.removeWidget(self._platzhalter)
        self._platzhalter.deleteLater()
        try:
            fen.zu.disconnect()
        except TypeError:
            pass
        fen.hide()
        fen.deleteLater()

    def _bpp(self, v):
        self.widePlot.bpp = v
        self.app.E.m["WfBpp"] = v
        self.widePlot.update()

    def farben(self, dunkel):
        """Frequenzskala: im dunklen Stil anthrazit mit heller Schrift, im hellen weiß wie WSJT-X."""
        import dxm_farben
        self.widePlot.skala = dxm_farben.d("skala") if dunkel else None
        self.widePlot.update()

    # ---------- Palette ----------
    def _palette(self, name):
        import dxm_paletten
        name = dxm_paletten.gueltig(name)
        self.app.E.m["WfPalette"] = name
        self.widePlot.set_palette(dxm_paletten.lut(name, self.app.E.m.get("WfPaletteEigene")))

    def _palette_anpassen(self):
        """Eigene Palette: fünf Farbstufen von schwach (links) bis stark (rechts), je ein Klick → Farbwahl."""
        import dxm_paletten
        from PyQt5.QtGui import QColor
        from PyQt5.QtWidgets import QColorDialog, QDialogButtonBox, QHBoxLayout, QLabel
        m = self.app.E.m
        stufen = [list(c) for c in (m.get("WfPaletteEigene") or dxm_paletten.EIGENE_VORGABE)]
        dlg = QDialog(self)
        dlg.setWindowTitle("Eigene Wasserfall-Palette")
        lay = QVBoxLayout(dlg)
        lay.addWidget(QLabel("Fünf Farben von schwach (links) bis stark (rechts). Klick auf ein Feld: Farbe wählen."))
        zeile = QHBoxLayout()
        knoepfe = []

        def faerben(k, c):
            k.setStyleSheet("QPushButton{background:%s; min-width:56px; min-height:34px; border:1px solid #777}" % c.name())

        for i, c in enumerate(stufen):
            k = QPushButton("")
            faerben(k, QColor(*c))

            def waehlen(_=False, i=i, k=k):
                neu = QColorDialog.getColor(QColor(*stufen[i]), dlg, "Farbe %d" % (i + 1))
                if neu.isValid():
                    stufen[i] = [neu.red(), neu.green(), neu.blue()]
                    faerben(k, neu)
            k.clicked.connect(waehlen)
            knoepfe.append(k)
            zeile.addWidget(k)
        lay.addLayout(zeile)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        lay.addWidget(bb)
        if dlg.exec_() == QDialog.Accepted:
            m["WfPaletteEigene"] = stufen
            if self.paletteComboBox.currentText() == dxm_paletten.EIGENE:
                self._palette(dxm_paletten.EIGENE)
            else:
                self.paletteComboBox.setCurrentText(dxm_paletten.EIGENE)

    # ---------- Abflachen und Referenzspektrum ----------
    def _flach(self, an):
        m = self.app.E.m
        m["WfFlach"] = bool(an)
        self.widePlot.flach = bool(an)
        if an and self.cbRef.isChecked():
            self.cbRef.setChecked(False)          # wie WSJT-X: entweder Abflachen oder Referenz

    def _ref(self, an):
        self.widePlot.ref_an = bool(an)
        if an and self.cbFlatten.isChecked():
            self.cbFlatten.setChecked(False)

    @staticmethod
    def _ref_datei():
        import dxm_dateien
        return os.path.join(dxm_dateien.DATEN, "referenzspektrum.npy")

    def _ref_laden(self):
        try:
            import numpy as np
            if os.path.isfile(self._ref_datei()):
                self.widePlot.ref = np.load(self._ref_datei())
        except Exception:
            self.widePlot.ref = None
        self._ref_knopf()

    def _ref_knopf(self):
        da = self.widePlot.ref is not None
        self.cbRef.setEnabled(da)
        self.cbRef.setToolTip("Gemessenes Referenzspektrum abziehen – gleicht die Durchlasskurve des Empfängers aus"
                              if da else "Erst messen: Werkzeuge → Referenzspektrum messen (10 s ohne Signale, z. B. ohne Antenne)")
        if not da and self.cbRef.isChecked():
            self.cbRef.setChecked(False)

    def ref_messen(self):
        self.widePlot.ref_messen(10)
        self.app.status("Referenzspektrum: 10 Sekunden messen – am besten ohne Signale (Antenne ab oder leere Frequenz).", 12000)

    def _ref_gemessen(self, ref):
        try:
            import numpy as np
            import dxm_dateien
            os.makedirs(dxm_dateien.DATEN, exist_ok=True)
            np.save(self._ref_datei(), ref)
        except Exception as e:
            self.app.status("Referenzspektrum nicht gespeichert: %s" % e)
        self._ref_knopf()
        self.app.status("Referenzspektrum gemessen – „Ref.-Spek.“ im Wasserfall zieht es jetzt ab.", 12000)

    def ref_loeschen(self):
        self.widePlot.ref = None
        try:
            os.remove(self._ref_datei())
        except OSError:
            pass
        self._ref_knopf()
        self.app.status("Referenzspektrum gelöscht.", 8000)

    # ---------- Split (nur FST4) ----------
    def modus(self, mode):
        fst4 = str(mode).startswith("FST4")
        self.fSplitSpinBox.setVisible(fst4)
        self.fSplitSpinBox.setEnabled(fst4)

    def _split(self, v):
        self.app.E.m["WfSplit"] = int(v)
        if hasattr(self.app, "empfang_einstellen"):
            self.app.empfang_einstellen()

    def _bis(self, an):
        if getattr(self, "_zoom", 0):
            self._zoom = 0
            self.widePlot.fstart = self.fStartSpinBox.value()
        m = self.app.E.m
        m["WfBisAn"], m["WfBis"] = bool(an), self.sbBis.value()
        self.widePlot.bis = self.sbBis.value() if an else None
        self.sbBis.setEnabled(an)
        self.bppSpinBox.setEnabled(not an)
        self.widePlot.update()

    def _start(self, v):
        self.widePlot.fstart = v
        self.app.E.m["WfStart"] = v
        self.widePlot.update()

    def info(self, dial):
        from PyQt5.QtCore import QLocale
        titel = "Wasserfall – %.3f MHz" % (dial / 1e6)
        if QLocale().decimalPoint() == ",":
            titel = titel.replace(".", ",")
        self.setWindowTitle(titel)
        if self.parentWidget() is not None:
            self.parentWidget().setWindowTitle(titel)
        from dxmonitor import band_of
        self.widePlot.band = band_of(int(dial))

    def rufzeichen(self, call, df, t_ms, kat, land="", fahne=None):
        self.widePlot.rufzeichen(call, df, t_ms, kat, land, fahne)

    def marker(self, rx, tx):
        self.widePlot.rx, self.widePlot.tx = rx, tx
        if getattr(self, "_zoom", 0):
            self._zoom_setzen()                      # vergrößert: das Bild folgt der Rx-Frequenz
        self.widePlot.update()

    def audio(self, d):
        # auch weiterrechnen, solange er nur wegen eines anderen Reiters ausgeblendet ist – sonst fehlt beim
        # Zurückkommen ein Stück
        if not self.widePlot._ref_ziel:            # beim Messen des Referenzspektrums immer rechnen
            if not self.isVisible() and not getattr(self.app, "_wf_reiter_weg", False):
                return
            halter = getattr(self.app, "wfHalter", None)
            if halter is not None and halter.currentWidget() is not self and getattr(self, "_gross", None) is None:
                return                          # der neue Look ist zu sehen – hier nicht rechnen
        a = array("h")
        a.frombytes(base64.b64decode(d["pcm"]))
        self.widePlot.samples(a.tolist(), d.get("t", 0))

    def closeEvent(self, e):
        self.app.E.m["WfFenster"] = bytes(self.saveGeometry().toBase64()).decode()
        self.app.E.m["WfControls"] = self.cbControls.isChecked()
        super().closeEvent(e)
