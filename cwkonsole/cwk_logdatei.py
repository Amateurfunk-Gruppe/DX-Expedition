# -*- coding: utf-8 -*-
"""Einträge aus der Log-Datei (cw_log.adi) löschen – nur auf ausdrücklichen Wunsch,
vorher wird immer eine Sicherung angelegt. Die Zähler für LoTW/QRZ/… werden mitgeführt,
damit danach nichts doppelt oder gar nicht hochgeladen wird."""
import os
import re
import shutil
import time

import cwk_log as dxm_log

EOR = re.compile(r"<eor>", re.I)


def schluessel(rec):
    return (rec.get("CALL", "").upper(), rec.get("QSO_DATE", ""), (rec.get("TIME_ON", "") + "000000")[:6],
            rec.get("FREQ", ""))


def sicherung(pfad, ordner):
    os.makedirs(ordner, exist_ok=True)
    name = "%s_%s" % (os.path.splitext(os.path.basename(pfad))[0], time.strftime("%Y%m%d_%H%M%S"))
    ziel = os.path.join(ordner, name + ".adi")
    n = 2
    while os.path.exists(ziel):                  # zwei Änderungen in derselben Sekunde: keine Sicherung überschreiben
        ziel = os.path.join(ordner, "%s_%d.adi" % (name, n))
        n += 1
    shutil.copy2(pfad, ziel)
    return ziel


def loeschen(pfad, weg, ordner_sicherung, offsets):
    """weg: Menge von schluessel(rec). offsets: dict name -> Byte-Position (wird angepasst zurückgegeben).
    Gibt (Anzahl gelöscht, Sicherungsdatei, neue offsets) zurück."""
    with open(pfad, "rb") as f:
        roh = f.read()
    text = roh.decode("utf-8", errors="replace")
    i = text.lower().find("<eoh>")
    start = i + 5 if i >= 0 else 0
    teile = []                                   # (Anfang, Ende) als Zeichenpositionen, inkl. <eor>
    pos = start
    for m in EOR.finditer(text, start):
        a = pos
        while a < m.start() and text[a] in " \t\r\n":        # Zeilenumbruch davor bleibt stehen
            a += 1
        teile.append((a, m.end()))
        pos = m.end()
    loesch = []
    for a, b in teile:
        recs = list(dxm_log.adif_records(text[a:b]))
        if recs and schluessel(recs[0]) in weg:
            loesch.append((a, b))
    if not loesch:
        return 0, "", offsets
    gesichert = sicherung(pfad, ordner_sicherung)
    # Zeilenumbruch nach <eor> mitnehmen
    spannen = []
    for a, b in loesch:
        while b < len(text) and text[b] in "\r\n":
            b += 1
        spannen.append((a, b))
    neu, letzte = [], 0
    for a, b in spannen:
        neu.append(text[letzte:a])
        letzte = b
    neu.append(text[letzte:])
    neu_text = "".join(neu)
    # Byte-Positionen umrechnen
    byte_spannen = [(len(text[:a].encode("utf-8")), len(text[:b].encode("utf-8"))) for a, b in spannen]
    neue_offsets = {}
    for name, o in offsets.items():
        if o is None:
            continue
        o = int(o)
        weniger = sum(min(b, o) - a for a, b in byte_spannen if a < o)
        neue_offsets[name] = max(0, o - weniger)
    tmp = pfad + ".cwk-neu"
    with open(tmp, "wb") as f:
        f.write(neu_text.encode("utf-8"))
    os.replace(tmp, pfad)
    return len(loesch), gesichert, neue_offsets


def satz_text(rec):
    """Ein QSO als ADIF-Text (wie beim Eintragen geschrieben), mit <eor>."""
    return "".join("<%s:%d>%s " % (k.lower(), len(str(v)), v) for k, v in rec.items() if str(v) != "") + "<eor>"


def aendern(pfad, schl, neu, ordner_sicherung, offsets):
    """Ein QSO ändern: der Eintrag mit schluessel(rec) == schl wird durch neu (dict) ersetzt, alles andere bleibt Zeichen
    für Zeichen. Vorher wird eine Sicherung angelegt. offsets wie bei loeschen (werden um den Längenunterschied
    verschoben, damit danach nichts doppelt oder gar nicht hochgeladen wird).
    Gibt (geändert?, Sicherungsdatei, neue offsets) zurück."""
    with open(pfad, "rb") as f:
        roh = f.read()
    text = roh.decode("utf-8", errors="replace")
    i = text.lower().find("<eoh>")
    pos = i + 5 if i >= 0 else 0
    treffer = None
    for m in EOR.finditer(text, pos):
        a = pos
        while a < m.start() and text[a] in " \t\r\n":
            a += 1
        recs = list(dxm_log.adif_records(text[a:m.end()]))
        if recs and schluessel(recs[0]) == schl:
            treffer = (a, m.end())
            break
        pos = m.end()
    if treffer is None:
        return False, "", offsets
    gesichert = sicherung(pfad, ordner_sicherung)
    a, b = treffer
    neu_text = text[:a] + satz_text(neu) + text[b:]
    ba, bb = len(text[:a].encode("utf-8")), len(text[:b].encode("utf-8"))
    delta = len(neu_text.encode("utf-8")) - len(text.encode("utf-8"))
    neue_offsets = {}
    for name, o in offsets.items():
        if o is None:
            continue
        o = int(o)
        if o >= bb:
            o += delta                           # hinter dem QSO: um den Längenunterschied verschieben
        elif o > ba:
            o = bb + delta                       # (mitten im QSO kommt nicht vor) – dann dahinter
        neue_offsets[name] = max(0, o)
    tmp = pfad + ".cwk-neu"
    with open(tmp, "wb") as f:
        f.write(neu_text.encode("utf-8"))
    os.replace(tmp, pfad)
    return True, gesichert, neue_offsets
