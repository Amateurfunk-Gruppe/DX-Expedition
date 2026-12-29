# -*- coding: utf-8 -*-
"""Menüpunkte, hinter denen bisher nichts stand.

Die Oberfläche (ui/mainwindow.ui) stammt aus WSJT-X. Dort gehört zu jedem Menüpunkt eine Funktion im
C++-Programm; hier steht hinter einem Punkt nur etwas, wenn es eigens angeschlossen wurde. Eine Bestandsaufnahme
(jeden Punkt auslösen und beobachten) hat 62 sichtbare Punkte gefunden, hinter denen keine Funktion stand.

Dieser Baustein räumt damit auf:
* Was es im Programm gibt, wird angeschlossen (ANSCHLIESSEN).
* Was es nicht gibt, wird ausgeblendet (AUSBLENDEN) – ein Menü soll nichts anbieten, was nichts tut.
Kommt eine der Funktionen später dazu, wandert ihr Name von AUSBLENDEN zu ANSCHLIESSEN.
"""
import os
import dxm_ordner

from PyQt5.QtCore import QUrl
from PyQt5.QtGui import QDesktopServices
from PyQt5.QtWidgets import QMessageBox

HANDBUCH = "https://wsjtx.github.io/wsjtx/guide.html"        # Benutzerhandbuch von WSJT-X (Bedienung der Betriebsarten)

# Punkte ohne Funktion in diesem Programm, nach Menü
AUSBLENDEN = {
    "Ansicht": ("actionAstronomical_data", "actionMessage_averaging", "actionEcho_Graph", "actionFast_Graph",
                "contest_log_action", "fox_log_action", "actionSWL_Mode", "actionQSYMessage_Creator", "actionQSY_Monitor",
                "actionEnable_QSY_Popups"),
    "Datei": ("actionOpen", "actionOpen_next_in_directory", "actionDecode_remaining_files_in_directory",
              "actionDelete_all_wav_files_in_SaveDir", "actionErase_ALL_TXT", "actionErase_Tx_Log", "actionErase_wsjtx_log_adi",
              "actionErase_WSPR_hashtable", "actionErase_list_of_Q65_callers", "reset_cabrillo_log_action"),
    "Dekodieren": ("actionEnable_AP_DXcall", "actionHide_AP_info", "actionReduce_false_decodes",
                   "actionDisable_clicks_on_waterfall", "actionFull_Duplex_Mode"),
    "Speichern": ("actionNone", "actionSave_decoded", "actionSave_all", "actionRemove_after_30days",
                  "actionDisable_writing_of_ALL_TXT", "actionDon_t_split_ALL_TXT", "actionSplit_ALL_TXT_yearly",
                  "actionSplit_ALL_TXT_monthly", "actionDefault_event_logging", "actionDisable_event_logging",
                  "actionDiagnostic_mode"),
    "Modus": ("actionFreqCal",),
    "Werkzeuge": ("actionFrequency_calibration", "actionSolve_FreqCal", "actionMeasure_phase_response",
                  "view_phase_response_action"),
    "Hilfe": ("actionLocal_User_Guide", "actionFT8_DXpedition_Mode_User_Guide", "actionSuperFox_User_Guide",
              "actionQSG_FST4", "actionQSG_Q65", "actionQSG_X250_M3", "actionQuick_Start_Guide_to_WSJT_X_2_7_and_QMAP",
              "actionKeyboard_shortcuts", "actionSpecial_mouse_commands", "actionShort_list_of_add_on_prefixes_and_suffixes",
              "actionRecommended_Audio_Settings", "download_samples_action", "actionDownload_EME_Ephemeris_Chart"),
}
# Menüs, in denen danach nichts mehr steht
MENUES_LEER = ("menuSave",)


def daten_ordner():
    return dxm_ordner.daten_ordner()


def _oeffnen(adresse):
    QDesktopServices.openUrl(adresse if isinstance(adresse, QUrl) else QUrl(adresse))


def log_ordner_oeffnen(win):
    """Datei → Log-Verzeichnis öffnen: der Ordner mit Einstellungen, Protokoll und Logbuch."""
    pfad = getattr(win, "log_pfad", "")
    ordner = os.path.dirname(pfad) if pfad and os.path.isdir(os.path.dirname(pfad)) else daten_ordner()
    _oeffnen(QUrl.fromLocalFile(ordner))
    return ordner


def ignorierliste_leeren(win):
    """Datei → Ignorierliste löschen: alle mit „Ignorieren“ ausgeblendeten Rufzeichen wieder zulassen."""
    liste = win.E.m.get("Ignorieren") or []
    if not liste:
        win.status("Die Ignorierliste ist leer.")
        return False
    frage = QMessageBox.question(win, "Ignorierliste löschen",
                                 "%d Rufzeichen stehen auf der Ignorierliste. Alle wieder zulassen?" % len(liste),
                                 QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
    if frage != QMessageBox.Yes:
        return False
    win.E.m["Ignorieren"] = []
    win.E.speichern()
    win.status("Ignorierliste gelöscht (%d Rufzeichen)." % len(liste))
    for teil, tun in (("stationen", "neu_zeigen"), ("karte", "aktualisieren")):
        try:
            getattr(getattr(win, teil), tun)()
        except Exception:
            pass
    return True


def _trenner_aufraeumen(menu):
    """Trennstriche, die nach dem Ausblenden doppelt, am Anfang oder am Ende stehen, verschwinden mit."""
    sichtbar = [a for a in menu.actions() if a.isVisible()]
    davor_strich = True                                  # am Anfang zählt wie „nach einem Strich“
    for a in sichtbar:
        if a.isSeparator():
            if davor_strich:
                a.setVisible(False)
            davor_strich = True
        else:
            davor_strich = False
    for a in reversed([a for a in menu.actions() if a.isVisible()]):
        if not a.isSeparator():
            break
        a.setVisible(False)


def einrichten(win):
    """Nach dem Aufbau des Hauptfensters aufrufen."""
    anschluesse = {
        "actionOpen_log_directory": lambda: log_ordner_oeffnen(win),
        "actionActiveStations": lambda: win.mainTabs.setCurrentWidget(win.stationen),
        "actionColors": lambda: win.einstellungen("colors_tab"),
        "actionExport_Cabrillo_log": lambda: win.log_export(),
        "actionErase_Ignore_List": lambda: ignorierliste_leeren(win),
        "actionOnline_User_Guide": lambda: _oeffnen(HANDBUCH),
        "actionRelease_Notes": lambda: win.ueber(1),            # Reiter „Änderungen je Version“
        "actionCopyright_Notice": lambda: win.ueber(2),         # Reiter „Rechtliches“
    }
    for name, tun in anschluesse.items():
        a = getattr(win, name, None)
        if a is not None:
            a.triggered.connect(lambda _=False, tun=tun: tun())
    for namen in AUSBLENDEN.values():
        for name in namen:
            a = getattr(win, name, None)
            if a is not None:
                a.setVisible(False)
    for name in MENUES_LEER:
        m = getattr(win, name, None)
        if m is not None and not [a for a in m.actions() if a.isVisible() and not a.isSeparator()]:
            m.menuAction().setVisible(False)
    for name in ("menuFile", "menuView", "menuDecode", "menuHelp", "menuMode", "menuTools"):
        m = getattr(win, name, None)
        if m is not None:
            _trenner_aufraeumen(m)
