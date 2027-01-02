# -*- coding: utf-8 -*-
"""Sprache der Oberfläche: Deutsch (wie das Programm geschrieben ist) oder Englisch.

Die englischen Texte stehen in „sprache_en.json“ (deutscher Text → englischer Text). Ist Englisch gewählt, werden die
Texte beim Anzeigen ersetzt: Beschriftungen, Hinweise beim Darüberfahren, Reiter, Auswahllisten, Menüs, Meldungen in
der Statuszeile und im Empfang, Fenstertitel, Rückfragen. Was gesendet wird, was ins Logbuch geht und die
Einstellungen bleiben, wie sie sind – übersetzt wird nur, was auf dem Bildschirm steht. Fehlt ein Text in der Liste,
bleibt er deutsch.

Texte mit Platzhaltern („Funkgerät auf %s gestellt.“) werden als Muster erkannt; was an der Stelle der Platzhalter
steht, wird – wenn es selbst in der Liste steht – mit übersetzt. Mehrzeilige Hinweise werden notfalls Zeile für Zeile
übersetzt.

Eine Auswahlliste, deren Text als Wert gelesen wird (Soundkarte, COM-Port …), bekommt die Eigenschaft „roh“ und wird
nicht übersetzt."""
import json
import os
import re

HIER = os.path.dirname(os.path.abspath(__file__))
SPRACHEN = (("de", "Deutsch"), ("en", "English"))

_sprache = "de"
_wb = {}                     # deutsch → englisch (genau)
_muster = {}                 # Anfang des Textes (bis 6 Zeichen vor dem ersten Platzhalter) → [(Regex, Vorlage)]
_muster_frei = []            # Muster, die mit einem Platzhalter beginnen
_cache = {}
_PH = re.compile(r"%[-+ #0]*\d*(?:\.\d+)?[sdifxXg]|%%")


def sprache():
    return _sprache


def englisch():
    return _sprache == "en"


def _muster_bauen(de, en):
    teile = _PH.split(de)
    phs = _PH.findall(de)
    if not any(p != "%%" for p in phs):
        return None
    rx = ""
    # ohne Zeilenumbruch in der Vorlage auch keiner im eingesetzten Wert – sonst schluckte „Funkgerät: %s“ die
    # nächste Zeile eines Hinweises mit
    gruppe = "(.*?)" if "\n" in de else "([^\n]*?)"
    for i, teil in enumerate(teile):
        rx += re.escape(teil)
        if i < len(phs):
            rx += "%" if phs[i] == "%%" else gruppe
    try:
        return re.compile("^" + rx + "$", re.S)
    except re.error:
        return None


def laden(sprache_, pfad=None):
    """Sprache setzen und die Liste laden (beim Start, vor dem Bau der Fenster)."""
    global _sprache
    _sprache = sprache_ if sprache_ in ("de", "en") else "de"
    _wb.clear(), _muster.clear(), _cache.clear()
    del _muster_frei[:]
    if _sprache == "de":
        return
    try:
        with open(pfad or os.path.join(HIER, "sprache_%s.json" % _sprache), encoding="utf-8") as f:
            liste = json.load(f)
    except (OSError, ValueError):
        liste = {}
    paare = list(liste.items())
    for de, en in liste.items():
        # „\nNur Empfang – …“ gilt auch als eigene Zeile eines mehrzeiligen Hinweises
        if isinstance(en, str) and de.strip("\n") != de and de.strip("\n") not in liste:
            paare.append((de.strip("\n"), en.strip("\n")))
    for de, en in paare:
        if not de or not isinstance(en, str):
            continue
        if _PH.search(de) and any(p != "%%" for p in _PH.findall(de)):
            m = _muster_bauen(de, en)
            if m is None:
                continue
            anfang = _PH.split(de)[0][:6]
            eintrag = (m, en, len(de))
            (_muster.setdefault(anfang, []) if anfang else _muster_frei).append(eintrag)
        else:
            _wb[de] = en.replace("%%", "%") if _PH.search(de) else en
    for liste_ in list(_muster.values()) + [_muster_frei]:
        liste_.sort(key=lambda e: -e[2])           # längere (genauere) Muster zuerst


def _einsetzen(vorlage, werte):
    werte = [t(w) if w.strip() else w for w in werte]           # eingesetzte Teile auch übersetzen („3 Std“)
    aus, k = [], 0
    for teil in re.split(r"(%[-+ #0]*\d*(?:\.\d+)?[sdifxXg]|%%)", vorlage):
        if teil == "%%":
            aus.append("%")
        elif _PH.fullmatch(teil):
            aus.append(werte[k] if k < len(werte) else "")
            k += 1
        else:
            aus.append(teil)
    return "".join(aus)


def _muster_finden(text):
    """Das erste Muster, das passt UND etwas übersetzt – ein allgemeines Muster wie „%s – %s“, das nichts ändert,
    lässt den anderen Wegen (HTML-Stücke, Zeilen) den Vortritt."""
    for k in range(min(6, len(text)), -1, -1):
        for m, en, _n in _muster.get(text[:k], ()):
            r = m.match(text)
            if r:
                aus = _einsetzen(en, r.groups())
                if aus != text:
                    return aus
    for m, en, _n in _muster_frei:
        r = m.match(text)
        if r:
            aus = _einsetzen(en, r.groups())
            if aus != text:
                return aus
    return None


def t(text):
    """Text für die Anzeige – bei Deutsch unverändert."""
    if _sprache == "de" or not isinstance(text, str) or not text.strip():
        return text
    if text in _wb:
        return _wb[text]
    if text in _cache:
        return _cache[text]
    aus = _muster_finden(text)
    if aus is None and "<" in text and ">" in text:
        # Text mit HTML: die Stücke zwischen den Auszeichnungen einzeln
        teile = re.split(r"(<[^>]+>)", text)
        neu = [x if (x.startswith("<") or not x.strip()) else _rand(x) for x in teile]
        aus = "".join(neu) if neu != teile else None
    if aus is None and "\n" in text:
        zeilen = text.split("\n")
        neu = [t(z) if z.strip() else z for z in zeilen]
        aus = "\n".join(neu) if neu != zeilen else None
    if aus is None:
        aus = text
    if len(_cache) > 5000:
        _cache.clear()
    _cache[text] = aus
    return aus


def _rand(x):
    """Ein Stück mit Leerzeichen davor oder danach: der Kern wird übersetzt, die Leerzeichen bleiben."""
    kern = x.strip()
    neu = t(kern)
    return x if neu == kern else x.replace(kern, neu, 1)


# ---------- Anschluss an Qt ----------
def _alle_str(args, ab=0):
    return [t(a) if isinstance(a, str) and i >= ab else a for i, a in enumerate(args)]


def _an(cls, name, wie):
    alt = getattr(cls, name, None)
    if alt is None or getattr(alt, "_cwk_sprache", False):
        return

    def neu(self, *a, **k):
        return alt(self, *wie(self, list(a)), **k)
    neu._cwk_sprache = True
    setattr(cls, name, neu)


def _an_statisch(cls, name, stellen):
    alt = getattr(cls, name, None)
    if alt is None or getattr(alt, "_cwk_sprache", False):
        return

    def neu(*a, **k):
        a = list(a)
        for i in stellen:
            if i < len(a) and isinstance(a[i], str):
                a[i] = t(a[i])
        return alt(*a, **k)
    neu._cwk_sprache = True
    setattr(cls, name, staticmethod(neu))


def _stelle(*stellen):
    def wie(_self, a):
        for i in stellen:
            if i < len(a) and isinstance(a[i], str):
                a[i] = t(a[i])
        return a
    return wie


def _alle(_self, a):
    return _alle_str(a)


def _liste(_self, a):
    if a and isinstance(a[0], (list, tuple)):
        a[0] = [t(x) if isinstance(x, str) else x for x in a[0]]
    return a


def _combo_add(self, a):
    if self.property("roh"):
        return a
    if a and isinstance(a[0], str):
        a[0] = t(a[0])
    elif len(a) > 1 and isinstance(a[1], str):
        a[1] = t(a[1])                            # addItem(Symbol, Text, Daten)
    return a


def _combo_items(self, a):
    if self.property("roh"):
        return a
    return _liste(self, a)


def _combo_index_text(self, a):
    if self.property("roh"):
        return a
    return _stelle(1)(self, a)


def _menu_add(_self, a):
    # addAction(Text) · addAction(Symbol, Text) · addAction(Text, Funktion) – Daten sind hier keine Texte
    for i in (0, 1):
        if i < len(a) and isinstance(a[i], str):
            a[i] = t(a[i])
    return a


def einschalten():
    """Bei Englisch: die Qt-Klassen so anschließen, dass angezeigte Texte übersetzt werden. Einmal beim Start."""
    if _sprache == "de":
        return
    from PyQt5 import QtGui as G
    from PyQt5 import QtWidgets as W
    for name in ("setToolTip", "setWindowTitle", "setStatusTip", "setWhatsThis"):
        _an(W.QWidget, name, _stelle(0))
    _an(W.QLabel, "setText", _stelle(0))
    _an(W.QAbstractButton, "setText", _stelle(0))
    for cls in (W.QLabel, W.QPushButton, W.QCheckBox, W.QRadioButton, W.QToolButton, W.QGroupBox, W.QAction,
                W.QMenu):
        _an(cls, "__init__", _alle)
    _an(W.QGroupBox, "setTitle", _stelle(0))
    for cls in (W.QTabWidget, W.QTabBar):
        _an(cls, "addTab", _alle)
        _an(cls, "insertTab", _alle)
        _an(cls, "setTabText", _stelle(1))
        _an(cls, "setTabToolTip", _stelle(1))
    _an(W.QComboBox, "addItem", _combo_add)
    _an(W.QComboBox, "addItems", _combo_items)
    _an(W.QComboBox, "insertItem", lambda s, a: a if s.property("roh") else _stelle(1, 2)(s, a))
    _an(W.QComboBox, "setItemText", _combo_index_text)
    for cls in (W.QLineEdit, W.QPlainTextEdit, W.QTextEdit):
        _an(cls, "setPlaceholderText", _stelle(0))
    for cls in (W.QSpinBox, W.QDoubleSpinBox):
        _an(cls, "setSuffix", _stelle(0))
        _an(cls, "setPrefix", _stelle(0))
        _an(cls, "setSpecialValueText", _stelle(0))
    _an(W.QMenu, "addAction", _menu_add)
    _an(W.QMenu, "addMenu", _menu_add)
    _an(W.QMenu, "setTitle", _stelle(0))
    _an(W.QAction, "setText", _stelle(0))
    _an(W.QAction, "setToolTip", _stelle(0))
    _an(W.QStatusBar, "showMessage", _stelle(0))
    _an(W.QDialogButtonBox, "addButton", lambda _s, a: _stelle(0)(_s, a) if a and isinstance(a[0], str) else a)
    _an(W.QMessageBox, "setText", _stelle(0))
    _an(W.QMessageBox, "setInformativeText", _stelle(0))
    _an(W.QMessageBox, "__init__", _alle)
    for name in ("information", "warning", "critical", "question"):
        _an_statisch(W.QMessageBox, name, (1, 2))
    for name in ("getSaveFileName", "getOpenFileName", "getOpenFileNames", "getExistingDirectory"):
        _an_statisch(W.QFileDialog, name, (1,))
    for name in ("getText", "getItem", "getInt", "getDouble"):
        _an_statisch(W.QInputDialog, name, (1, 2))
    _an_statisch(W.QToolTip, "showText", (1,))
    _an(W.QFormLayout, "addRow", _stelle(0))
    _an(W.QFormLayout, "insertRow", _stelle(1))
    _an(W.QTableWidget, "setHorizontalHeaderLabels", _liste)
    _an(W.QTableWidget, "setVerticalHeaderLabels", _liste)
    _an(W.QTreeWidget, "setHeaderLabels", _liste)
    _an(W.QTableWidgetItem, "__init__", _alle)
    _an(W.QTableWidgetItem, "setText", _stelle(0))
    _an(W.QTableWidgetItem, "setToolTip", _stelle(0))
    _an(G.QPainter, "drawText", _alle)
