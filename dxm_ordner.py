# -*- coding: utf-8 -*-
"""Name des Programms und sein Datenordner – an einer Stelle für alle Teile.

Bis Version 1.3.165 hieß das Programm „WSJT-X DX Expedition“. Wer es schon benutzt hat, behält seinen
Datenordner mit Einstellungen, Protokoll, Logbuch-Daten und Karten unter dem alten Namen: Es wird nichts
verschoben. Neue Installationen legen den Ordner unter dem neuen Namen an."""
import os

NAME = "DX Expedition"
NAME_FRUEHER = "WSJT-X DX Expedition"
KENNUNG = "DX-Expedition"               # so meldet sich das Programm bei Anfragen im Netz


def daten_ordner(wurzel=None):
    """%LOCALAPPDATA%\\DX Expedition – oder der vorhandene Ordner aus der Zeit vor der Umbenennung."""
    wurzel = wurzel or os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/.local/share")
    neu, alt = os.path.join(wurzel, NAME), os.path.join(wurzel, NAME_FRUEHER)
    if not os.path.isdir(neu) and os.path.isdir(alt):
        return alt
    return neu
