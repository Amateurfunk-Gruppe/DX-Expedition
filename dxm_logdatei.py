# -*- coding: utf-8 -*-
"""Einträge aus der Log-Datei (wsjtx_log.adi) löschen – nur auf ausdrücklichen Wunsch,
vorher wird immer eine Sicherung angelegt. Die Zähler für LoTW/QRZ/… werden mitgeführt,
damit danach nichts doppelt oder gar nicht hochgeladen wird.

Einen Eintrag berichtigen (aendern): Wiederholt die Gegenstation nach dem Loggen einen anderen Rapport, steht der
richtige Wert danach im Eintrag. Vor der ersten Berichtigung eines Tages wird eine Sicherung angelegt."""
import os
import re
import shutil
import time

import dxm_log

EOR = re.compile(r"<eor>", re.I)


def schluessel(rec):
    return (rec.get("CALL", "").upper(), rec.get("QSO_DATE", ""), (rec.get("TIME_ON", "") + "000000")[:6],
            rec.get("FREQ", ""))


def sicherung(pfad, ordner):
    os.makedirs(ordner, exist_ok=True)
    ziel = os.path.join(ordner, "%s_%s.adi" % (os.path.splitext(os.path.basename(pfad))[0],
                                               time.strftime("%Y%m%d_%H%M%S")))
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
    tmp = pfad + ".dxm-neu"
    with open(tmp, "wb") as f:
        f.write(neu_text.encode("utf-8"))
    os.replace(tmp, pfad)
    return len(loesch), gesichert, neue_offsets


def sicherung_tag(pfad, ordner):
    """Sicherung vor einer Berichtigung: höchstens eine je Tag (die erste), damit der Ordner nicht vollläuft."""
    os.makedirs(ordner, exist_ok=True)
    ziel = os.path.join(ordner, "%s_vor_Berichtigung_%s.adi" % (os.path.splitext(os.path.basename(pfad))[0],
                                                                time.strftime("%Y%m%d")))
    if not os.path.isfile(ziel):
        shutil.copy2(pfad, ziel)
    return ziel


def _feld_setzen(satz, name, wert):
    """In einem Datensatz (Text bis einschließlich <eor>) das Feld name auf wert setzen. Fehlt es, kommt es vor <eor>."""
    for m in dxm_log.FIELD.finditer(satz):
        if m.group(1).upper() == name.upper():
            n = int(m.group(2))
            return satz[:m.start()] + "<%s:%d>%s" % (m.group(1), len(wert), wert) + satz[m.end() + n:]
    m = EOR.search(satz)
    if not m:
        return satz
    return satz[:m.start()] + "<%s:%d>%s " % (name.lower(), len(wert), wert) + satz[m.start():]


def aendern(pfad, key, felder, ordner_sicherung, offsets):
    """Felder eines Eintrags ersetzen. key: schluessel(rec) des Eintrags (gibt es ihn mehrfach, gilt der letzte).
    felder: dict Feldname -> neuer Wert. offsets: dict name -> Byte-Position (wird angepasst zurückgegeben).
    Gibt (geändert, Sicherungsdatei, neue offsets) zurück. Bleibt die Länge gleich (Rapport „+11“ → „+03“), werden
    nur diese Bytes an ihrer Stelle überschrieben – die Datei behält ihre Größe und jede Position."""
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
        if recs and schluessel(recs[0]) == key:
            treffer = (a, m.end())
        pos = m.end()
    if treffer is None:
        return False, "", offsets
    a, b = treffer
    satz = text[a:b]
    neu = satz
    for name, wert in felder.items():
        neu = _feld_setzen(neu, name, str(wert))
    if neu == satz:
        return False, "", offsets
    gesichert = sicherung_tag(pfad, ordner_sicherung)
    a_byte = len(text[:a].encode("utf-8"))
    alt_b, neu_b = satz.encode("utf-8"), neu.encode("utf-8")
    if roh[a_byte:a_byte + len(alt_b)] != alt_b:
        return False, "", offsets               # Datei enthält Bytes, die sich nicht als Text lesen ließen: nichts anfassen
    if len(alt_b) == len(neu_b):
        with open(pfad, "r+b") as f:
            f.seek(a_byte)
            f.write(neu_b)
        return True, gesichert, offsets
    mehr = len(neu_b) - len(alt_b)
    ende_alt = a_byte + len(alt_b)
    neue_offsets = {}
    for name, o in offsets.items():
        if o is None:
            continue
        o = int(o)
        neue_offsets[name] = o + mehr if o >= ende_alt else o
    tmp = pfad + ".dxm-neu"
    with open(tmp, "wb") as f:
        f.write(roh[:a_byte] + neu_b + roh[ende_alt:])
    os.replace(tmp, pfad)
    return True, gesichert, neue_offsets
