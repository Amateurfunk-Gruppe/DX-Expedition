# -*- coding: utf-8 -*-
"""Farben der CW-Konsole: Dunkel (Anthrazit, blaue Bedienung), Hell und Nachtblau (Stil wie ÄTHERWACHT:
leuchtende Ränder).

Jede Farbe hat eine Aufgabe: Blau bedient, Gelb ist ausgewählt, Rot ist gearbeitet oder Stopp, Grün ist offen
oder gut.

Das Programm setzt seine Farben immer selbst (Qt-Stil „Fusion“ mit eigener Palette). So bleibt alles
lesbar, egal ob Windows im hellen oder dunklen Modus läuft – ohne etwas umzustellen.
Alle Stellen, die eigene Farben brauchen, holen sie mit f("schluessel")."""

THEMEN = [("dunkel", "Dunkel (Anthrazit)"), ("hell", "Hell"), ("nachtblau", "Nachtblau")]
NAMEN = [n for n, _t in THEMEN]

FARBEN = {
    "dunkel": {
        "grund": "#2a2f36", "flaeche": "#383e47", "flaeche2": "#313740", "kachel": "#383e47",
        "text": "#ffffff", "text_mut": "#c4cad3", "rand": "#667080", "rand_mut": "#515a66",
        "knopf_oben": "#434a55", "knopf_unten": "#3a414b", "knopf_hover": "#4d5562",
        "akzent": "#3f7be6", "gruen": "#5be39a", "gruen_grund": "#1f4a36", "gruen_rand": "#34d17a",
        "gelb": "#facc15", "orange": "#f0b866", "rot": "#ff9a9a", "rot_grund": "#4a2a2e", "rot_rand": "#d9434b",
        "dekoder_grund": "#30353d", "dekoder_text": "#ffffff", "rufzeichen": "#facc15", "eigenes": "#8db8ff",
        "cq": "#5be39a", "betrieb": "#f0b866", "unsicher": "#8d97a5",
        "gesendet": "#8d97a5", "aktuell": "#facc15", "wartend": "#ffffff",
        "auswahl": "#2d4f8f", "titel": "#c4cad3",
        "an_text": "#ffffff", "an_grund": "#22355c", "an_rand": "#3f7be6",
        "haupt_text": "#ffffff", "haupt_grund": "#3f7be6", "haupt_rand": "#3f7be6", "haupt_hover": "#5a90f0",
        "band_an": "#ffffff", "band_an_text": "#2a2f36", "nut": "#14171c", "kopf_bis": "#2a2f36",
        "rand_breit": "1px", "ecke": "7px",
    },
    "hell": {
        "grund": "#e9edf2", "flaeche": "#ffffff", "flaeche2": "#f3f5f8", "kachel": "#ffffff",
        "text": "#14181d", "text_mut": "#55606e", "rand": "#96a1af", "rand_mut": "#c5cdd7",
        "knopf_oben": "#ffffff", "knopf_unten": "#f3f5f8", "knopf_hover": "#e4ecf9",
        "akzent": "#2f6bdd", "gruen": "#14803f", "gruen_grund": "#ddf3e5", "gruen_rand": "#2e9b57",
        "gelb": "#9a6200", "orange": "#a35200", "rot": "#c8323c", "rot_grund": "#fbe4e5", "rot_rand": "#c8323c",
        "dekoder_grund": "#ffffff", "dekoder_text": "#14181d", "rufzeichen": "#9a6200", "eigenes": "#1f56c0",
        "cq": "#14803f", "betrieb": "#a35200", "unsicher": "#8696a3",
        "gesendet": "#8aa0b2", "aktuell": "#c8323c", "wartend": "#14181d",
        "auswahl": "#dce7fb", "titel": "#55606e",
        "an_text": "#14181d", "an_grund": "#dce7fb", "an_rand": "#2f6bdd",
        "haupt_text": "#ffffff", "haupt_grund": "#2f6bdd", "haupt_rand": "#2f6bdd", "haupt_hover": "#4a82ea",
        "band_an": "#14181d", "band_an_text": "#ffffff", "nut": "#aeb7c2", "kopf_bis": "#e9edf2",
        "rand_breit": "1px", "ecke": "7px",
    },
    "nachtblau": {
        "grund": "#050a0e", "flaeche": "#0a1724", "flaeche2": "#0e2233", "kachel": "#071521",
        "text": "#dce8f7", "text_mut": "#8fb0c8", "rand": "#00b9f0", "rand_mut": "#1d5d78",
        "knopf_oben": "#173a53", "knopf_unten": "#071727", "knopf_hover": "#245777",
        "akzent": "#00b9f0", "gruen": "#9be63c", "gruen_grund": "#0c3a2a", "gruen_rand": "#87df31",
        "gelb": "#f4f632", "orange": "#ffb927", "rot": "#ff5a4c", "rot_grund": "#3b1213", "rot_rand": "#dd302b",
        "dekoder_grund": "#02070b", "dekoder_text": "#e8f2ff", "rufzeichen": "#5fd4ff", "eigenes": "#f4f632",
        "cq": "#9be63c", "betrieb": "#ffb927", "unsicher": "#7d93a8",
        "gesendet": "#5d7f96", "aktuell": "#f4f632", "wartend": "#e8f2ff",
        "auswahl": "#1d4f8c", "titel": "#7fd6ff",
        "an_text": "#9be63c", "an_grund": "#0c3a2a", "an_rand": "#87df31",
        "haupt_text": "#9be63c", "haupt_grund": "#0c3a2a", "haupt_rand": "#87df31", "haupt_hover": "#245777",
        "band_an": "#87df31", "band_an_text": "#ffffff", "nut": "#0e2233", "kopf_bis": "#050a0e",
        "rand_breit": "2px", "ecke": "5px",
    },
}

# Messplatz: heller Cremeton wie ein Laborgerät, rote Titel, orangefarbene Anzeigen mit Punktschrift
FARBEN["messplatz"] = dict(FARBEN["hell"])
FARBEN["messplatz"].update({
    "grund": "#e4e1d8", "flaeche": "#f3f1ea", "flaeche2": "#e9e6dd", "kachel": "#f6851f",
    "text": "#201a16", "text_mut": "#5a5149", "rand": "#8c8578", "rand_mut": "#b9b3a6",
    "knopf_oben": "#f4f1e8", "knopf_unten": "#dcd7c9", "knopf_hover": "#ebe6d6",
    "akzent": "#8d1c36", "rot": "#a3202f", "rot_grund": "#f3d9d5", "rot_rand": "#a3202f",
    "dekoder_grund": "#f7f5ee", "dekoder_text": "#201a16",
    "titel": "#8d1c36", "auswahl": "#f0c9a0",
    "an_text": "#201a16", "an_grund": "#cdbf9b", "an_rand": "#6e6450",
    "haupt_text": "#ffffff", "haupt_grund": "#8d1c36", "haupt_rand": "#6a1228", "haupt_hover": "#a62645",
    "band_an": "#8d1c36", "band_an_text": "#ffffff", "nut": "#b0a999", "kopf_bis": "#d9d4c6",
    "rand_breit": "1px", "ecke": "5px",
})
# Retro: Röhrengerät aus Creme, Messing und Orange; das Gehäuse ist ein Bild (cwk_retro)
FARBEN["retro"] = dict(FARBEN["hell"])
FARBEN["retro"].update({
    "grund": "#e2d8bb", "flaeche": "#ece3c8", "flaeche2": "#e0d6b8", "kachel": "#e8dfc2",
    "text": "#2b2113", "text_mut": "#5c4e33", "rand": "#8a7c58", "rand_mut": "#b5a77f",
    "knopf_oben": "#f1e9d0", "knopf_unten": "#d4c9a6", "knopf_hover": "#e6dcbb",
    "akzent": "#a0601c", "dekoder_grund": "#efe6c9", "dekoder_text": "#2b2113", "titel": "#3a2c14",
    "haupt_grund": "#a0601c", "haupt_text": "#ffffff", "haupt_rand": "#6e400e", "haupt_hover": "#b8742a",
    "band_an": "#a0601c", "band_an_text": "#ffffff", "kopf_bis": "#d4c9a6",
})
LCD_TEXT = "#4a1d07"

_thema = "dunkel"


def setzen(thema):
    global _thema
    _thema = thema if thema in FARBEN else "hell"


def thema():
    return _thema


def f(schluessel):
    return FARBEN[_thema][schluessel]


# Mehrfach-Decoder: jede weitere Station bekommt ihre eigene Farbe (nach ihrer Nummer). Grün (Station im
# Filter), Gelb (Zielstation; in Nachtblau Magenta) und Hellblau (selbst gesendet) sind vergeben und kommen hier nicht vor.
STATIONEN = {                      # Blau, Orange, Violett, Rot, Braun, Graublau – nichts, was nach Grün aussieht
    "dunkel": ["#5fb4ff", "#ffa040", "#b99cff", "#ff6b6b", "#d9b38c", "#a9bccf"],
    "hell": ["#1f5fbf", "#b85400", "#6a3fbf", "#b3261e", "#7a5230", "#4a6278"],
}
STATIONEN["nachtblau"] = STATIONEN["dunkel"]
STATIONEN["retro"] = STATIONEN["hell"]
STATIONEN["messplatz"] = ["#13306e", "#5a2c00", "#3d1f78", "#7a1010", "#3a2410", "#1f3340"]   # dunkel genug für die orange Anzeige
ROLLEN = {
    "dunkel": {"ziel": "#facc15", "filter": "#6dff7a"},      # Zielstation gelb = ausgewählt
    "hell": {"ziel": "#9a6200", "filter": "#12803a"},
}
ROLLEN["nachtblau"] = {"ziel": "#ff6ad5", "filter": "#6dff7a"}
ROLLEN["retro"] = ROLLEN["hell"]
ROLLEN["messplatz"] = {"ziel": "#4a2500", "filter": "#0b4a22"}


def station(nr, thema=None):
    """Farbe der Station mit dieser Nummer (1, 2, 3 …); thema None = aktuelles Thema."""
    liste = STATIONEN[thema or _thema]
    return liste[(max(1, int(nr or 1)) - 1) % len(liste)]


def rolle(name, nr=0, thema=None):
    """Farbe einer Zeile oder eines Kästchens: Zielstation, Station im Filter, sonst die Farbe der Nummer
    (ohne Nummer: normale Textfarbe)."""
    t = thema or _thema
    if name in ROLLEN[t]:
        return ROLLEN[t][name]
    if nr:
        return station(nr, t)
    return FARBEN[t]["dekoder_text"]


def dunkel():
    return _thema in ("dunkel", "nachtblau")


def schrift_laden():
    """Die Anzeigeschrift der Frequenz (Orbitron, SIL Open Font License – liegt im Programmordner) anmelden.
    Fehlt die Datei, nimmt Qt die nächste Schrift aus dem Stylesheet."""
    import os
    from PyQt5.QtGui import QFontDatabase
    pfad = os.path.join(os.path.dirname(os.path.abspath(__file__)), "Orbitron-Bold.ttf")
    try:
        return os.path.isfile(pfad) and QFontDatabase.addApplicationFont(pfad) >= 0
    except Exception:
        return False


def schriften():
    """(Oberfläche, Dekoder-Text): Windows-Schriften, sonst gleichwertige freie."""
    return (["Segoe UI", "DejaVu Sans", "Arial"], ["Consolas", "DejaVu Sans Mono", "Courier New"])


def palette():
    """QPalette passend zum Thema (für alles, was das Stylesheet nicht abdeckt)."""
    from PyQt5.QtGui import QColor, QPalette
    p = QPalette()
    F = FARBEN[_thema]
    p.setColor(QPalette.Window, QColor(F["grund"]))
    p.setColor(QPalette.WindowText, QColor(F["text"]))
    p.setColor(QPalette.Base, QColor(F["flaeche"]))
    p.setColor(QPalette.AlternateBase, QColor(F["flaeche2"]))
    p.setColor(QPalette.Text, QColor(F["text"]))
    p.setColor(QPalette.Button, QColor(F["knopf_oben"]))
    p.setColor(QPalette.ButtonText, QColor(F["text"]))
    p.setColor(QPalette.Highlight, QColor(F["auswahl"]))
    p.setColor(QPalette.HighlightedText, QColor("#ffffff" if dunkel() else F["text"]))
    p.setColor(QPalette.ToolTipBase, QColor(F["flaeche"]))
    p.setColor(QPalette.ToolTipText, QColor(F["text"]))
    p.setColor(QPalette.PlaceholderText, QColor(F["text_mut"]))
    p.setColor(QPalette.Link, QColor(F["rufzeichen"]))
    for rolle in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        p.setColor(QPalette.Disabled, rolle, QColor(F["text_mut"]))
    return p


_BILDER = {}


def _bilder():
    """Kleine Bilder (Pfeile, Haken, Punkt) in den Farben des Themas – Qt zeichnet sie sonst bei eigenen
    Stylesheets nicht oder kaum sichtbar. Liegen im Temp-Ordner, werden je Thema einmal erzeugt."""
    if _thema in _BILDER:
        return _BILDER[_thema]
    import os
    import tempfile
    from PyQt5.QtCore import QPointF, Qt
    from PyQt5.QtGui import QColor, QImage, QPainter, QPen, QPolygonF
    F = FARBEN[_thema]
    ordner = os.path.join(tempfile.gettempdir(), "cw_konsole_bilder")
    os.makedirs(ordner, exist_ok=True)
    out = {}

    def neu(name, malen, w=12, h=12):
        img = QImage(w * 2, h * 2, QImage.Format_ARGB32)
        img.fill(Qt.transparent)
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing)
        p.scale(2, 2)
        malen(p)
        p.end()
        pfad = os.path.join(ordner, "%s_%s.png" % (_thema, name)).replace("\\", "/")
        img.save(pfad)
        out[name] = pfad

    def dreieck(oben):
        def m(p):
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(F["text"]))
            pts = [QPointF(2, 8), QPointF(10, 8), QPointF(6, 3)] if oben else [QPointF(2, 4), QPointF(10, 4), QPointF(6, 9)]
            p.drawPolygon(QPolygonF(pts))
        return m

    def haken(p):
        p.setPen(QPen(QColor("#ffffff"), 2.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPolyline(QPolygonF([QPointF(2.5, 6.5), QPointF(5, 9), QPointF(9.8, 3)]))

    def punkt(p):
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#ffffff"))
        p.drawEllipse(QPointF(6, 6), 3, 3)
    def schieber(p):
        from PyQt5.QtCore import QRectF
        from PyQt5.QtGui import QLinearGradient
        g = QLinearGradient(0, 0, 24, 0)
        for stelle, farbe in ((0.0, "#8c939d"), (0.18, "#e9ecf0"), (0.46, "#b9bfc8"), (0.54, "#b9bfc8"), (0.82, "#e9ecf0"),
                              (1.0, "#8c939d")):
            g.setColorAt(stelle, QColor(farbe))
        p.setPen(QPen(QColor("#0e1116"), 1))
        p.setBrush(g)
        p.drawRoundedRect(QRectF(0.5, 0.5, 23, 15), 3, 3)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#1f2329"))
        p.drawRect(QRectF(11, 2, 2, 12))
    neu("schieber", schieber, 24, 16)
    neu("hoch", dreieck(True))
    neu("runter", dreieck(False))
    neu("haken", haken)
    neu("punkt", punkt)
    _BILDER[_thema] = out
    return out


def stylesheet():
    F = dict(FARBEN[_thema])
    try:
        F.update({"bild_" + k: v for k, v in _bilder().items()})
    except Exception:
        F.update({"bild_hoch": "", "bild_runter": "", "bild_haken": "", "bild_punkt": "", "bild_schieber": ""})
    basis = """
QWidget { color: %(text)s; }
QMainWindow, QDialog { background: %(grund)s; }
QToolTip { background: %(flaeche)s; color: %(text)s; border: 1px solid %(rand)s; padding: 4px; }
QPushButton {
    color: %(text)s; padding: 5px 12px; border: %(rand_breit)s solid %(rand)s; border-radius: %(ecke)s;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 %(knopf_oben)s, stop:1 %(knopf_unten)s);
    font-weight: bold;
}
QPushButton:hover { background: %(knopf_hover)s; }
QPushButton:checked { border-color: %(an_rand)s; color: %(an_text)s; background: %(an_grund)s; }
QPushButton:disabled { color: %(text_mut)s; border-color: %(rand_mut)s; }
QPushButton[art="gruen"] { border-color: %(haupt_rand)s; color: %(haupt_text)s; background: %(haupt_grund)s; }
QPushButton[art="gruen"]:hover { background: %(haupt_hover)s; }
QPushButton[art="rot"] { border-color: %(rot_rand)s; color: %(rot)s; background: %(rot_grund)s; }
QPushButton[art="baustein"] { padding: 4px 8px; font-weight: normal; border-width: 1px; }
QPushButton[art="chip"] { padding: 0px 6px; font-weight: normal; border-width: 1px; border-radius: 4px; }
QPushButton[art="band"] { padding: 3px 4px; border-width: 1px; }
QPushButton[art="schalter"] { padding: 4px 4px; border-width: 1px; font-size: 8pt; }
QPushButton[art="gruen"][klein="true"] { padding: 4px 4px; border-width: 1px; font-size: 8pt; }
QPushButton[art="betrieb"] { padding: 3px 12px; border-width: 1px; font-weight: bold; }
QPushButton[art="betrieb"]:checked { background: %(haupt_grund)s; color: %(haupt_text)s; border: 1px solid %(haupt_rand)s; }
QPushButton[art="band"]:checked { background: %(band_an)s; color: %(band_an_text)s; border: 1px solid %(band_an)s; }
QLineEdit, QSpinBox, QComboBox, QPlainTextEdit, QTextEdit {
    background: %(flaeche)s; color: %(text)s; border: 1px solid %(rand_mut)s; border-radius: 4px;
    padding: 4px; selection-background-color: %(auswahl)s;
}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus, QPlainTextEdit:focus { border: 1px solid %(rand)s; }
QComboBox QAbstractItemView { background: %(flaeche)s; color: %(text)s; selection-background-color: %(auswahl)s; }
QGroupBox { border: 1px solid %(rand_mut)s; border-radius: 6px; margin-top: 14px; padding-top: 6px; font-weight: bold; }
QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 4px; color: %(titel)s; }
QTabWidget::pane { border: 1px solid %(rand_mut)s; border-radius: 4px; background: %(flaeche)s; }
QTabBar::tab { background: %(flaeche2)s; color: %(text_mut)s; padding: 6px 14px; border: 1px solid %(rand_mut)s;
               border-bottom: none; border-top-left-radius: 4px; border-top-right-radius: 4px; margin-right: 2px; }
QTabBar::tab:selected { background: %(flaeche)s; color: %(text)s; border-color: %(rand)s; }
QTableWidget, QListWidget, QTreeWidget { background: %(flaeche)s; alternate-background-color: %(flaeche2)s;
    gridline-color: %(rand_mut)s; border: 1px solid %(rand_mut)s; }
QHeaderView::section { background: %(flaeche2)s; color: %(titel)s; border: none;
    border-bottom: 1px solid %(rand_mut)s; padding: 4px; font-weight: bold; }
QCheckBox, QRadioButton, QLabel { background: transparent; }
QCheckBox { spacing: 8px; } QRadioButton { spacing: 8px; }
QCheckBox::indicator, QRadioButton::indicator { width: 14px; height: 14px; border: 2px solid %(rand)s;
    background: %(flaeche)s; }
QCheckBox::indicator { border-radius: 3px; }
QRadioButton::indicator { border-radius: 9px; }
QCheckBox::indicator:checked { background: %(akzent)s; image: url(%(bild_haken)s); }
QRadioButton::indicator:checked { background: %(akzent)s; image: url(%(bild_punkt)s); }
QCheckBox::indicator:disabled, QRadioButton::indicator:disabled { border-color: %(rand_mut)s; }
QSpinBox { padding-right: 18px; }
QSpinBox::up-button, QSpinBox::down-button { width: 18px; border-left: 1px solid %(rand_mut)s; background: %(flaeche2)s; }
QSpinBox::up-button { subcontrol-position: top right; border-top-right-radius: 4px; }
QSpinBox::down-button { subcontrol-position: bottom right; border-bottom-right-radius: 4px; }
QSpinBox::up-button:hover, QSpinBox::down-button:hover { background: %(knopf_hover)s; }
QSpinBox::up-arrow { image: url(%(bild_hoch)s); width: 10px; height: 10px; }
QSpinBox::down-arrow { image: url(%(bild_runter)s); width: 10px; height: 10px; }
QComboBox::drop-down { width: 20px; border-left: 1px solid %(rand_mut)s; }
QComboBox::down-arrow { image: url(%(bild_runter)s); width: 10px; height: 10px; }
QSlider { min-height: 22px; background: transparent; }
QSlider::groove:horizontal { height: 4px; background: %(nut)s; border: none; border-radius: 2px; }
QSlider::sub-page:horizontal { background: %(akzent)s; border: none; border-radius: 2px; }
QSlider::handle:horizontal { width: 24px; height: 16px; margin: -6px 0; image: url(%(bild_schieber)s); }
QSlider::sub-page:horizontal:disabled { background: %(rand_mut)s; }
QFrame#filter_rahmen { background: %(grund)s; border: %(rand_breit)s solid %(rand)s; }
QFrame#filter_kopf { background: %(flaeche2)s; border: none; border-bottom: 1px solid %(rand_mut)s; }
QLabel#filter_titel { color: %(titel)s; font-weight: bold; letter-spacing: 1px; }
QLabel#filter_wert { font-weight: bold; }
QPushButton#filter_zu { background: %(rot_rand)s; color: #ffffff; border: 1px solid %(rot_rand)s; border-radius: 4px;
    padding: 0px; font-weight: bold; }
QPushButton#filter_zu:hover { background: %(rot)s; border-color: %(rot)s; }
QLabel#filter_lage { background: %(flaeche)s; color: %(text)s; border: 1px solid %(rand_mut)s;
    border-left: 4px solid %(rand_mut)s; border-radius: 4px; padding: 4px 8px; }
QLabel#filter_lage[zustand="gut"] { border-left-color: %(gruen_rand)s; }
QLabel#filter_lage[zustand="offen"] { border-left-color: %(orange)s; }
QLabel#filter_lage[zustand="hinweis"] { border-left-color: %(akzent)s; }
QStatusBar { background: %(flaeche)s; color: %(text_mut)s; }
QMenuBar { background: %(flaeche)s; }
QMenuBar::item:selected, QMenu::item:selected { background: %(auswahl)s; }
QMenu { background: %(flaeche)s; border: 1px solid %(rand_mut)s; }
QScrollBar:vertical { background: %(grund)s; width: 12px; }
QScrollBar::handle:vertical { background: %(rand_mut)s; border-radius: 5px; min-height: 30px; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; width: 0; }
QFrame#kachel { background: %(kachel)s; border: %(rand_breit)s solid %(rand_mut)s; border-radius: 6px; }
QFrame#kachel[klein="true"] QLabel#kachel_wert { font-size: 11pt; }
QFrame#kachel[klein="true"] QLabel#kachel_titel { font-size: 7pt; }
QFrame#kachel[klein="true"] QLabel#kachel_unter { font-size: 7pt; }
QFrame#wert { background: transparent; border: none; }
QFrame#wert QLabel#kachel_wert { font-size: 15pt; }
QFrame#stationszeile { background: transparent; border: none; border-radius: 5px; }
QFrame#stationszeile[gewaehlt="true"] { background: rgba(250, 204, 21, 40); }
QFrame#kachel[zustand="gut"] { border-color: %(gruen_rand)s; }
QFrame#kachel[zustand="warn"] { border-color: %(orange)s; }
QFrame#kachel[zustand="rot"] { border-color: %(rot_rand)s; background: %(rot_grund)s; }
QFrame#kachel[zustand="an"] { border-color: %(rand)s; }
QLabel#kachel_titel { color: %(text_mut)s; font-size: 8pt; font-weight: bold; letter-spacing: 1px; }
QLabel#kachel_wert { color: %(text)s; font-size: 13pt; font-weight: bold; }
QLabel#kachel_unter { color: %(text_mut)s; font-size: 8pt; }
QFrame#kopf { border: %(rand_breit)s solid %(rand_mut)s; border-radius: 6px;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 %(knopf_oben)s, stop:1 %(kopf_bis)s); }
QLabel#titel { color: %(titel)s; font-size: 16pt; font-weight: bold; letter-spacing: 2px; }
QLabel#frequenz { color: %(text)s; font-family: "Orbitron", "Consolas", "DejaVu Sans Mono"; font-size: 19pt; font-weight: bold; }
QFrame#tafel { background: %(flaeche)s; border: 1px solid %(rand_mut)s; border-radius: 6px; }
QLabel#tafel_titel { color: %(titel)s; font-weight: bold; letter-spacing: 1px; }
QTextBrowser#dekoder { background: %(dekoder_grund)s; color: %(dekoder_text)s; border: %(rand_breit)s solid %(rand_mut)s;
    border-radius: 6px; padding: 8px; }
QLabel#sendezeile { background: %(dekoder_grund)s; border: 1px solid %(rand_mut)s; border-radius: 4px; padding: 6px; }
QLineEdit#eingabe { font-size: 14pt; padding: 6px; border: %(rand_breit)s solid %(rand)s; }
QLabel#vorschau { font-family: "Consolas", "DejaVu Sans Mono", monospace; font-size: 13pt; padding: 3px 8px;
                  background: %(flaeche)s; border: 1px dashed %(rand_mut)s; border-radius: 4px; }
""" % F
    if _thema == "messplatz":
        basis += """
QFrame#kachel { background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #f88a22, stop:1 #ee7c18);
    border: 3px solid #ece9e0; border-radius: 8px; }
QFrame#kachel[zustand="gut"] { border-color: #bcd9b0; }
QFrame#kachel[zustand="warn"] { border-color: #f1d27a; }
QFrame#kachel[zustand="rot"] { background: #d9442f; border-color: #f0b7ad; }
QLabel#kachel_titel { color: #6a2d0c; font-size: 7pt; font-weight: bold; letter-spacing: 1px; }
QLabel#kachel_wert { color: %(lcd)s; }
QLabel#kachel_unter { color: #6a2d0c; font-size: 7pt; }
QPushButton, QPushButton[art="band"], QPushButton[art="betrieb"], QPushButton[art="chip"], QPushButton[art="schalter"],
QPushButton[art="baustein"], QPushButton[art="gruen"], QPushButton[art="rot"] {
    color: #201a16; font-weight: bold; border: 1px solid #9a927e; border-bottom: 4px solid #6c6554; border-radius: 3px;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #f8f5ea, stop:0.5 #ece8d9, stop:1 #d6d0bc);
    padding-top: 4px; padding-bottom: 3px; }
QPushButton:hover { background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #fffdf5, stop:1 #e2dcc9); }
QPushButton:pressed, QPushButton:checked, QPushButton[art="band"]:checked, QPushButton[art="betrieb"]:checked,
QPushButton[art="chip"]:checked, QPushButton[art="schalter"]:checked {
    color: #201a16; border: 1px solid #5f594a; border-top: 4px solid #4f4a3d; border-bottom: 1px solid #c9c2ae;
    border-radius: 3px; padding-top: 6px; padding-bottom: 1px;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #b9b19b, stop:1 #cfc8b3); }
QPushButton[art="betrieb"]:checked, QPushButton[art="band"]:checked { background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #a79f89, stop:1 #bfb7a1); }
QPushButton[art="gruen"] { color: #ffffff; border-color: #6a1228; border-bottom-color: #4a0c1b;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #b02a49, stop:1 #861a33); }
QPushButton[art="rot"] { color: #ffffff; border-color: #6a1228; border-bottom-color: #4a0c1b;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #cf3a2a, stop:1 #a52a1c); }
QPushButton:disabled { color: #8d8677; }
QLabel#tafel_titel { background: #8d1c36; color: #ffffff; padding: 2px 8px; letter-spacing: 2px; }
QFrame#tafel { background: #f3f1ea; border: 2px solid #8d1c36; border-radius: 4px; }
QTextBrowser#dekoder { color: #2a1004; border: 3px solid #ece9e0; border-radius: 8px; padding: 6px 10px;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #f88a22, stop:1 #ee7c18); }
""" % {"lcd": LCD_TEXT}
    return basis

