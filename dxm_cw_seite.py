# -*- coding: utf-8 -*-
# Aus der CW-Konsole übernommen (Stand 1.0.178) – geändert sind nur die Namen der eingebundenen Module.
"""Auf welcher Seite das Funkgerät in „CW“ empfängt (IC-7300: MENU → SET → Function → „CW Normal Side“).
USB-Seite: eine Station, die höher liegt, klingt höher. LSB-Seite: sie klingt tiefer. In „CW-R“ ist es umgekehrt.
Alle Rechnungen zwischen Ton und Frequenz gehen über faktor() – so stimmt alles, sobald die Seite bekannt ist."""

_seite = "usb"


def setzen(seite):
    global _seite
    _seite = "lsb" if str(seite).lower() == "lsb" else "usb"


def seite():
    return _seite


def andere():
    return "lsb" if _seite == "usb" else "usb"


def faktor(art):
    """+1: höherer Ton heißt höhere Frequenz, −1: höherer Ton heißt tiefere Frequenz."""
    f = 1 if _seite == "usb" else -1
    return f if art != "CW-R" else -f
