# -*- coding: utf-8 -*-
"""Gearbeitet-Status aus dem ADIF-Log (wie WSJT-X logbook/WorkedBefore.cpp)."""
import calendar
import os
import re
import time

FIELD = re.compile(r"<(\w+):(\d+)(?::\w)?>", re.I)


def adif_records(text):
    i = text.lower().find("<eoh>")
    if i >= 0:
        text = text[i + 5:]
    for rec in re.split(r"<eor>", text, flags=re.I):
        d, pos = {}, 0
        for m in FIELD.finditer(rec):
            n = int(m.group(2))
            d[m.group(1).upper()] = rec[m.end():m.end() + n]
        if d.get("CALL"):
            yield d


# 11-m-Band (CB-Funk): zwischen 12 m (bis 24,99 MHz) und 10 m (ab 28 MHz) liegt kein Amateurfunkband.
CB_VON, CB_BIS = 25.0, 28.0


def kern_rufzeichen(call):
    """Rufzeichen ohne Vorsatz und Zusatz: EA8/DN9REH/P -> DN9REH."""
    teile = [t for t in (call or "").upper().strip().split("/") if t]
    return max(teile, key=len) if teile else ""


def amateurfunk(rec, mein_call=""):
    """Gehört das QSO zu den Amateurfunk-Diensten (LoTW, DCL, eQSL, Club Log, QRZ.com, Cloudlog)?
    Nein bei CB-Funk (11-m-Band) und wenn das eigene Rufzeichen im QSO ein anderes ist als mein_call
    (z. B. das CB-Rufzeichen). Ohne eigenes Rufzeichen im QSO zählt es als eigenes."""
    if (rec.get("BAND") or "").strip().lower() == "11m":
        return False
    try:
        f = float(rec.get("FREQ") or 0)
        if CB_VON <= f < CB_BIS:
            return False
    except ValueError:
        pass
    mein = kern_rufzeichen(mein_call)
    eigen = rec.get("STATION_CALLSIGN") or rec.get("OPERATOR") or ""
    if mein and eigen and kern_rufzeichen(eigen) != mein:
        return False
    return True


def adif_zeit(r):
    """Beginn des QSOs als Unix-Zeit (UTC) aus QSO_DATE und TIME_ON – oder 0, wenn die Felder fehlen."""
    d, z = str(r.get("QSO_DATE") or "").strip(), (str(r.get("TIME_ON") or "").strip() + "000000")[:6]
    if len(d) != 8 or not d.isdigit() or not z.isdigit():
        return 0
    try:
        return calendar.timegm((int(d[:4]), int(d[4:6]), int(d[6:8]), int(z[:2]), int(z[2:4]), int(z[4:6]), 0, 0, 0))
    except (ValueError, OverflowError):
        return 0


class LogBook:
    def __init__(self, cty):
        self.cty = cty
        self.items = []      # (call, grid4, band, mode, dxcc, cont, cq, itu)
        self.zeit = {}       # (call, band, mode) und (call, band, "") -> Unix-Zeit des letzten QSOs
        self.pfad = ""

    def laden(self, pfad):
        self.items, self.zeit, self.pfad = [], {}, pfad
        if not pfad or not os.path.isfile(pfad):
            return 0
        with open(pfad, encoding="utf-8", errors="replace") as f:
            for r in adif_records(f.read()):
                # FT4, Q65, FST4 stehen als MODE=MFSK mit SUBMODE im Log
                self.add(r.get("CALL", ""), r.get("GRIDSQUARE", ""), r.get("BAND", ""), r.get("SUBMODE") or r.get("MODE", ""),
                         wann=adif_zeit(r))
        return len(self.items)

    def zuletzt(self, call, band, mode=""):
        """Unix-Zeit des letzten QSOs mit diesem Rufzeichen auf diesem Band (und in dieser Betriebsart, wenn angegeben)
        – 0, wenn es keines gibt oder das Log keine Zeit dazu nennt. Für AutoCall im Contest (dxm_jagd)."""
        if not call or not band:
            return 0
        return self.zeit.get((call.upper().strip(), band.lower(), (mode or "").upper()), 0)

    def wann_gearbeitet(self, call):
        """Alle QSOs mit diesem Rufzeichen je Band und Betriebsart: [(Unix-Zeit des letzten, Band, Betriebsart)],
        das jüngste zuerst. Zeit 0: das Log nennt keine."""
        call = (call or "").upper().strip()
        if not call:
            return []
        aus = [(t, b, m) for (c, b, m), t in self.zeit.items() if c == call and m]
        aus.sort(key=lambda x: -x[0])
        return aus

    def gearbeitet(self, call, band, mode=""):
        """Rufzeichen auf diesem Band (und, wenn angegeben, in dieser Betriebsart) schon im Log?
        Schneller als match(), weil die Bandaktivität, Stationen und Karte das für jede Zeile fragen."""
        if not call or not band:
            return False
        schl = (id(self.items), len(self.items))
        if getattr(self, "_satz_schl", None) != schl:
            satz = set()
            for x in self.items:
                satz.add((x[0], x[2], x[3]))
                satz.add((x[0], x[2], ""))
            self._satz, self._satz_schl = satz, schl
        return (call.upper(), band.lower(), (mode or "").upper()) in self._satz

    def add(self, call, grid, band, mode, wann=None):
        """wann: Unix-Zeit des QSOs (aus dem Log gelesen); ohne Angabe gilt jetzt – ein eben geführtes QSO."""
        call = call.upper().strip()
        wann = time.time() if wann is None else float(wann or 0)
        for schl in ((call, band.lower(), mode.upper()), (call, band.lower(), "")):
            if wann > self.zeit.get(schl, -1):
                self.zeit[schl] = wann
        lk = self.cty.lookup(call)
        e = lk["e"] if lk else None
        self.items.append((call, grid[:4].upper(), band.lower(), mode.upper(), self.cty.dxcc_key(e) if e else "",
                           lk["cont"] if lk else "", lk["cq"] if lk else 0, lk["itu"] if lk else 0))

    def match(self, call, mode, grid, lk, band):
        mode = (mode or "").upper()
        band = (band or "").lower()
        its = [x for x in self.items if (not mode or x[3] == mode) and (not band or x[2] == band)]
        res = {"call": any(x[0] == call for x in its), "grid": any(x[1] == grid[:4].upper() for x in its) if grid else True}
        if lk:
            key = self.cty.dxcc_key(lk["e"])
            res.update(country=any(x[4] == key for x in its), cont=any(x[5] == lk["cont"] for x in its),
                       cq=any(x[6] == lk["cq"] for x in its), itu=any(x[7] == lk["itu"] for x in its))
        else:
            res.update(country=True, cont=True, cq=True, itu=True)
        return res
