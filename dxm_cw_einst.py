# -*- coding: utf-8 -*-
"""Reiter „CW“ in den Einstellungen: Auswahl des Decoders, Tempo-Bereich, festes Tempo, unsichere Zeichen, Schrift.
Die Regler für den laufenden Betrieb (Empfindlichkeit, Breite, Glätte, AUTO, DEEPCW, FOLGE) bleiben in der CW-Fläche;
hier steht, was man einmal einstellt. Übernommen wird mit „OK“ (uebernehmen)."""
from PyQt5.QtWidgets import (QCheckBox, QComboBox, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QScrollArea, QSpinBox,
                             QVBoxLayout, QWidget)

import dxm_cw_deepcw

VORGABE = {"decoder": "auto", "wpm_von": 5, "wpm_bis": 50, "streng": False, "unsicher": False, "schrift": 0}
DECODER = [("auto", "Automatisch – je nach Signal der bessere (eigener Decoder und DeepCW)"),
           ("eigen", "Nur der eigene Decoder"),
           ("deepcw", "Nur DeepCW")]


def lesen(m):
    """Die Einstellungen aus dem Speicher (m = E.m), fehlende und unsinnige Werte durch die Vorgabe ersetzt."""
    aus = dict(VORGABE)
    e = m.get("CwEinst")
    if isinstance(e, dict):
        if e.get("decoder") in ("auto", "deepcw"):
            aus["decoder"] = e["decoder"]
        for k, von, bis in (("wpm_von", 5, 40), ("wpm_bis", 15, 60), ("schrift", 0, 28)):
            try:
                aus[k] = max(von, min(bis, int(e.get(k, aus[k]))))
            except (TypeError, ValueError):
                pass
        aus["streng"], aus["unsicher"] = bool(e.get("streng", False)), bool(e.get("unsicher", False))
    if aus["wpm_bis"] < aus["wpm_von"] + 10:
        aus["wpm_bis"] = aus["wpm_von"] + 10
    if 0 < aus["schrift"] < 8:
        aus["schrift"] = 8
    return aus


class Reiter(QScrollArea):
    def __init__(self, app):
        super().__init__()
        self.app = app
        m = app.E.m
        e = lesen(m)
        r = m.get("CwRegler") if isinstance(m.get("CwRegler"), dict) else {}
        self.deep_da, fehlt = dxm_cw_deepcw.vorhanden()
        self.setWidgetResizable(True)
        innen = QWidget()
        lay = QVBoxLayout(innen)

        import dxm_cw_konsole
        g = QGroupBox("CW-Konsole (2 in 1)")
        f = QFormLayout(g)
        self.konsole = QCheckBox("Beim Wechsel nach CW die CW-Konsole öffnen")
        self.konsole.setChecked(bool(m.get("CwKonsole", True)) and dxm_cw_konsole.vorhanden())
        self.konsole.setEnabled(dxm_cw_konsole.vorhanden())
        self.konsole.setToolTip("Ein: Ein Klick auf CW öffnet an derselben Stelle die CW-Konsole mit allem, was sie kann.\n"
                                "DX Expedition gibt ihr Funkgerät und Soundkarte; der Knopf „◀ DX EXPEDITION“ dort führt zurück.\n"
                                "In CW gelten dann die Einstellungen und das Logbuch der CW-Konsole.\n"
                                "Aus: die einfache CW-Fläche von DX Expedition (die Einstellungen darunter gelten für sie).")
        f.addRow("", self.konsole)
        lay.addWidget(g)

        g = QGroupBox("Decoder der einfachen CW-Fläche")
        f = QFormLayout(g)
        self.decoder = QComboBox()
        for key, text in DECODER:
            if key == "eigen" or self.deep_da:
                self.decoder.addItem(text, key)
        jetzt = e["decoder"] if (self.deep_da and bool(r.get("deep", True))) else "eigen"
        self.decoder.setCurrentIndex(max(0, self.decoder.findData(jetzt)))
        self.decoder.setToolTip("Welcher Decoder den Text liefert. Der Schalter DEEPCW in der CW-Fläche schaltet zwischen\n"
                                "dieser Wahl und „Nur der eigene Decoder“ um.")
        f.addRow("Decoder", self.decoder)
        if not self.deep_da:
            hinweis = QLabel("DeepCW ist auf diesem Rechner nicht eingerichtet: %s" % fehlt)
            hinweis.setWordWrap(True)
            f.addRow("", hinweis)
        self.folge = QCheckBox("Lesen als Folge (für Schwund) – der Text kommt rund 1,5 Sekunden später")
        self.folge.setChecked(bool(r.get("folge", False)))
        self.folge.setToolTip("Wie der Schalter FOLGE in der CW-Fläche.")
        f.addRow("", self.folge)
        self.unsicher = QCheckBox("Unsichere Zeichen als „·“ zeigen statt zu raten")
        self.unsicher.setChecked(e["unsicher"])
        self.unsicher.setToolTip("Ein Zeichen, dessen Lesart auf der Kippe stand, erscheint als Punkt in der Mitte.\n"
                                 "Gilt für den eigenen Decoder.")
        f.addRow("", self.unsicher)
        lay.addWidget(g)

        g = QGroupBox("Tempo-Erkennung")
        f = QFormLayout(g)
        z = QHBoxLayout()
        self.wpm_von, self.wpm_bis = QSpinBox(), QSpinBox()
        self.wpm_von.setRange(5, 40)
        self.wpm_bis.setRange(15, 60)
        self.wpm_von.setValue(e["wpm_von"])
        self.wpm_bis.setValue(e["wpm_bis"])
        for s in (self.wpm_von, self.wpm_bis):
            s.setSuffix(" WpM")
        z.addWidget(self.wpm_von)
        z.addWidget(QLabel("bis"))
        z.addWidget(self.wpm_bis)
        z.addStretch(1)
        f.addRow("Der Decoder sucht das Tempo von", z)
        self.wpm_von.setToolTip("Ein enger Bereich hilft, wenn der Decoder bei schwachen Signalen ein falsches Tempo annimmt.")
        self.wpm_bis.setToolTip(self.wpm_von.toolTip())
        self.streng = QCheckBox("Festes Tempo streng (AUTO aus): Tempo und Takt nie ändern")
        self.streng.setChecked(e["streng"])
        self.streng.setToolTip("Ohne Haken korrigiert der Decoder ein festes Tempo, wenn die Station klar anders gibt.")
        f.addRow("", self.streng)
        lay.addWidget(g)

        g = QGroupBox("Darstellung")
        f = QFormLayout(g)
        self.schrift = QSpinBox()
        self.schrift.setRange(0, 28)
        self.schrift.setSpecialValueText("wie im Hauptfenster")
        self.schrift.setSuffix(" pt")
        self.schrift.setValue(e["schrift"])
        f.addRow("Schriftgröße in EMPFANG und GESENDET", self.schrift)
        lay.addWidget(g)

        info = QLabel("Empfindlichkeit, Breite, Glätte, AUTO, Tempo zum Geben, Break-in und Filter stellst du in der "
                      "CW-Fläche selbst ein – sie gelten sofort und bleiben gespeichert.")
        info.setWordWrap(True)
        lay.addWidget(info)
        lay.addStretch(1)
        self.setWidget(innen)

    def uebernehmen(self):
        m = self.app.E.m
        if self.konsole.isEnabled():
            m["CwKonsole"] = self.konsole.isChecked()
        wahl = self.decoder.currentData() or "eigen"
        alt = lesen(m)
        von, bis = self.wpm_von.value(), max(self.wpm_bis.value(), self.wpm_von.value() + 10)
        schrift = self.schrift.value()
        m["CwEinst"] = {"decoder": wahl if wahl != "eigen" else alt["decoder"], "wpm_von": von, "wpm_bis": bis,
                        "streng": self.streng.isChecked(), "unsicher": self.unsicher.isChecked(),
                        "schrift": 0 if schrift < 8 else schrift}
        r = dict(m.get("CwRegler")) if isinstance(m.get("CwRegler"), dict) else {}
        r["folge"] = self.folge.isChecked()
        if self.deep_da:
            r["deep"] = wahl != "eigen"
        m["CwRegler"] = r
        fl = getattr(self.app, "cwFlaeche", None)
        if fl is not None:
            try:
                fl.einstellungen_neu()
            except Exception:
                pass
