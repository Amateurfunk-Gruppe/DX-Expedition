# -*- coding: utf-8 -*-
"""Tastungs-Statistik: welche Station mit Maschine, Paddle, Bug oder Handtaste gibt.

Gezählt wird jede Station, deren Tastung sicher erkannt ist (cwk_tastung, etwa 6 Wörter mit gutem Signal).
Die Liste sammelt über alle Sitzungen weiter und steht in %APPDATA%\\CW-Konsole\\tastung_statistik.json.
Je Rufzeichen gilt das letzte Urteil; wie oft welche Tastung erkannt wurde, wird je Sitzung mitgezählt –
so fällt auf, wer mal mit dem Paddle und mal aus dem Speicher gibt. Dazu je UTC-Tag, welche Station mit welcher
Tastung gehört wurde, und wie lange das Programm lief (Laufzeit) – daraus zeichnet der Reiter „Übersicht“ die
Kurven Maschine und Mensch.

Zusätzlich getrennt nach Betrieb (Reiter „Betrieb“): wie eine Station im CQ-Ruf, im Contest und im QSO gibt –
je Station und Betrieb ein eigenes Urteil, sobald dort genug gemessen ist (cwk_tastung.betrieb_von)."""
import json
import os
import time

from PyQt5.QtCore import QPointF, QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QFontInfo, QFontMetricsF, QIcon, QImage, QPainter, QPen, QPixmap
from PyQt5.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog, QFileDialog, QHBoxLayout,
                             QHeaderView, QLabel, QMessageBox, QPushButton, QStyledItemDelegate, QTabWidget,
                             QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

import cwk_cty
import cwk_farben as F
import cwk_tastung as T

ORDNER = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~/.config"), "CW-Konsole")
DATEI = os.path.join(ORDNER, "tastung_statistik.json")

ZEITRAUM = [("Alle Tage", None), ("Heute (UTC)", "heute"), ("Letzte 7 Tage", 7), ("Letzte 30 Tage", 30)]
ANZEIGE = {"maschine": "Maschine", "paddle": "Paddle", "bug": "Bug", "hand": "Handtaste"}
ANZEIGE_LANG = {"maschine": "Maschine (Computer oder Keyer-Speicher)", "paddle": "Elektronische Taste (Paddle)",
                "bug": "Bug (halbautomatisch)", "hand": "Handtaste"}
RUF = Qt.UserRole + 1           # in Spalte 0: das Rufzeichen, auch wenn „Station 3“ angezeigt wird
# Reaktionszeit: wie lange nach dem letzten Zeichen der Gegenstation eine Station antwortet (nur wenn beide zu hören
# sind). Ein Mensch schwankt dabei, auch mit Funktionstasten; antwortet eine Station immer fast auf die Millisekunde
# gleich schnell, ist das ein Hinweis auf einen Ablauf ohne Operator – kein Beweis.
REAKTION_ZEIGEN = 5             # ab so vielen Messungen steht eine Station in der Tabelle
REAKTION_MIN = 10               # ab so vielen gibt es einen Hinweis
REAKTION_GLEICH = 50            # ms: höchstens so viel Schwankung gilt als „auffällig gleichmäßig“
REAKTION_HOECHSTENS = 300       # so viele Messungen je Station bleiben gespeichert (die neuesten)


def _quantil(sortiert, q):
    """Quantil einer sortierten Liste (linear dazwischen)."""
    if not sortiert:
        return 0.0
    x = q * (len(sortiert) - 1)
    i = int(x)
    j = min(i + 1, len(sortiert) - 1)
    return sortiert[i] + (sortiert[j] - sortiert[i]) * (x - i)


def ohne_call(name):
    """Nachgetragene Station ohne gelesenes Rufzeichen („? Jörg (Hamburg)“)."""
    return (name or "").startswith("?")


def land_info(statistik, call, loc=""):
    """(Land, Fahnen-Kürzel) – bei Stationen ohne Rufzeichen aus dem gespeicherten Präfix („land_von“)."""
    e = statistik.st.get(call) or {}
    quelle = e.get("land_von") or ("" if ohne_call(call) else call)
    d = cwk_cty.info(quelle, loc) if quelle else None
    return (d["land"], d.get("fahne")) if d else ("", None)


def tag_von(t):
    """UTC-Tag als Text JJJJ-MM-TT."""
    return time.strftime("%Y-%m-%d", time.gmtime(t))


def seit_von(zeitraum, jetzt=None):
    """Beginn des Zeitraums als Unix-Zeit (None = alles)."""
    jetzt = time.time() if jetzt is None else jetzt
    if zeitraum is None:
        return None
    if zeitraum == "heute":
        return jetzt - jetzt % 86400
    return jetzt - zeitraum * 86400


class Statistik:
    def __init__(self, datei=None):
        self.datei = datei or DATEI
        self.st = {}                  # Rufzeichen → {art, woerter, band, erst, zuletzt, grund, arten{art: Sitzungen},
        #                                              betrieb{Betrieb: Tastung}}
        self.tage = {}                # JJJJ-MM-TT → {"laufzeit": Sekunden, "st": {Rufzeichen: Tastung},
        #                                              "bt": {Rufzeichen: {Betrieb: Tastung}}}
        self._sitzung = {}            # Rufzeichen → Tastung, wie sie in dieser Sitzung gezählt ist
        self._geloescht = set()       # in dieser Sitzung gelöscht – beim Zusammenführen nicht zurückholen
        self._datei_stand = None
        self.schmutzig = False
        self.gespeichert = time.time()
        self.laden()

    def _lesen(self):
        """Datei lesen: (Stationen, Tage) – bei fehlender oder kaputter Datei leer."""
        st_neu, tage_neu = {}, {}
        try:
            with open(self.datei, encoding="utf-8") as f:
                d = json.load(f)
            st = d.get("stationen") if isinstance(d, dict) else None
            if isinstance(st, dict):
                st_neu = {c: e for c, e in st.items() if isinstance(e, dict) and e.get("art") in T.ARTEN}
            tage = d.get("tage") if isinstance(d, dict) else None
            if isinstance(tage, dict):
                for k, t in tage.items():
                    try:                                    # ein kaputter Tag kostet nicht die ganze Datei
                        time.strptime(k, "%Y-%m-%d")
                        st_t = t.get("st") if isinstance(t.get("st"), dict) else {}
                        tage_neu[k] = {"laufzeit": float(t.get("laufzeit") or 0),
                                       "st": {c: a for c, a in st_t.items() if a in T.ARTEN}}
                        bt = t.get("bt") if isinstance(t.get("bt"), dict) else {}
                        bt = {c: {b: a for b, a in z.items() if b in T.BETRIEB and a in T.ARTEN}
                              for c, z in bt.items() if isinstance(z, dict)}
                        if any(bt.values()):
                            tage_neu[k]["bt"] = {c: z for c, z in bt.items() if z}
                    except (AttributeError, TypeError, ValueError):
                        pass
            else:
                # ältere Datei ohne Tage: jede Station an ihrem zuletzt gehörten Tag
                for c, e in st_neu.items():
                    tage_neu.setdefault(tag_von(e.get("zuletzt", 0)), {"laufzeit": 0.0, "st": {}})["st"][c] = e["art"]
        except (OSError, ValueError, TypeError):
            return {}, {}
        return st_neu, tage_neu

    def _stand(self):
        try:
            return os.path.getmtime(self.datei)
        except OSError:
            return None

    def laden(self):
        self.st, self.tage = self._lesen()
        self._datei_stand = self._stand()

    def _zusammenfuehren(self):
        """Hat jemand die Datei seit dem Laden geändert (nachgetragene Auswertung, zweites Programmfenster),
        wird das übernommen statt überschrieben. Was hier gelöscht wurde, bleibt gelöscht."""
        st, tage = self._lesen()
        for c, e in st.items():
            if c in self._geloescht:
                continue
            m = self.st.get(c)
            if m is None or e.get("zuletzt", 0) > m.get("zuletzt", 0):
                self.st[c] = e
        for k, t in tage.items():
            m = self.tage.setdefault(k, {"laufzeit": 0.0, "st": {}})
            m["laufzeit"] = max(m["laufzeit"], t["laufzeit"])
            for c, a in t["st"].items():
                if c not in self._geloescht and c not in m["st"]:
                    m["st"][c] = a
            for c, z in (t.get("bt") or {}).items():
                if c not in self._geloescht:
                    ziel = m.setdefault("bt", {}).setdefault(c, {})
                    for b, a in z.items():
                        ziel.setdefault(b, a)

    def _tag(self, t):
        return self.tage.setdefault(tag_von(t), {"laufzeit": 0.0, "st": {}})

    def speichern(self, ueberschreiben=False):
        if not ueberschreiben and self._stand() is not None and self._stand() != self._datei_stand:
            self._zusammenfuehren()
        try:
            os.makedirs(os.path.dirname(os.path.abspath(self.datei)), exist_ok=True)
            with open(self.datei + ".neu", "w", encoding="utf-8") as f:
                json.dump({"version": 2, "stationen": self.st, "tage": self.tage}, f, ensure_ascii=False, indent=1)
            os.replace(self.datei + ".neu", self.datei)
            self._datei_stand = self._stand()
            self.schmutzig = False
        except OSError:
            pass
        self.gespeichert = time.time()

    def eintragen(self, call, art, woerter=0, band="", grund="", jetzt=None):
        """Urteil für eine Station übernehmen. True, wenn sich an der Anzeige etwas ändert."""
        call = (call or "").strip().upper()
        if not call or art not in T.ARTEN:
            return False
        jetzt = time.time() if jetzt is None else jetzt
        e = self.st.get(call)
        geaendert = e is None
        if e is None:
            e = self.st[call] = {"art": art, "woerter": 0, "band": "", "erst": jetzt, "zuletzt": jetzt,
                                 "grund": "", "arten": {}}
        # je Sitzung zählt eine Tastung; kippt das Urteil noch (mehr Wörter gemessen), wird umgebucht
        vorher = self._sitzung.get(call)
        if vorher != art:
            arten = e.setdefault("arten", {})
            if vorher is not None and arten.get(vorher, 0) > 0:
                arten[vorher] -= 1
                if not arten[vorher]:
                    del arten[vorher]
            arten[art] = arten.get(art, 0) + 1
            self._sitzung[call] = art
            geaendert = True
        if e.get("art") != art:
            e["art"] = art
            geaendert = True
        if int(woerter or 0) != e.get("woerter"):
            e["woerter"] = int(woerter or 0)
            geaendert = True
        if band and band != e.get("band"):
            e["band"] = band
            geaendert = True
        if grund:
            e["grund"] = grund
        e["zuletzt"] = jetzt
        tag = self._tag(jetzt)["st"]
        if tag.get(call) != art:
            tag[call] = art
            geaendert = True
        self.schmutzig = True
        return geaendert

    def eintragen_betrieb(self, call, betrieb, art, jetzt=None):
        """Urteil für eine Station in einem Betrieb (CQ-Ruf, Contest, QSO) übernehmen – nur für Stationen, die schon
        in der Statistik stehen. True, wenn sich etwas ändert."""
        call = (call or "").strip().upper()
        e = self.st.get(call)
        if e is None or betrieb not in T.BETRIEB or art not in T.ARTEN:
            return False
        jetzt = time.time() if jetzt is None else jetzt
        b = e.setdefault("betrieb", {})
        tag = self._tag(jetzt).setdefault("bt", {}).setdefault(call, {})
        if b.get(betrieb) == art and tag.get(betrieb) == art:
            return False
        b[betrieb] = art
        tag[betrieb] = art
        self.schmutzig = True
        return True

    def reaktion_hinzu(self, call, werte, jetzt=None):
        """Gemessene Reaktionszeiten einer Station merken. werte: [(Millisekunden, Betrieb)]. Nur für Stationen,
        die schon in der Statistik stehen."""
        call = (call or "").strip().upper()
        e = self.st.get(call)
        if e is None or not werte:
            return False
        jetzt = int(time.time() if jetzt is None else jetzt)
        r = e.setdefault("reaktion", [])
        n = len(r)
        for ms, b in werte:
            try:
                ms = int(ms)
            except (TypeError, ValueError):
                continue
            if 20 <= ms <= 8000:
                r.append([jetzt, ms, b if b in T.BETRIEB else ""])
        del r[:-REAKTION_HOECHSTENS]
        if len(r) == n and n < REAKTION_HOECHSTENS:
            return False
        self.schmutzig = True
        return True

    def reaktion(self, seit=None, min_n=REAKTION_ZEIGEN):
        """Auswertung je Station mit mindestens min_n Messungen: [{call, art, n, mittel (ms, Median), streuung (ms,
        aus dem Quartilsabstand wie bei der Tastung), betrieb (der häufigste), auffaellig}], gleichmäßigste zuerst."""
        out = []
        for c, e in self.st.items():
            w = [x for x in (e.get("reaktion") or [])
                 if isinstance(x, (list, tuple)) and len(x) >= 2 and (seit is None or x[0] >= seit)]
            if len(w) < min_n:
                continue
            ms = sorted(float(x[1]) for x in w)
            streu = 0.7413 * (_quantil(ms, 0.75) - _quantil(ms, 0.25))
            bz = {}
            for x in w:
                b = x[2] if len(x) > 2 else ""
                bz[b] = bz.get(b, 0) + 1
            out.append({"call": c, "art": e.get("art"), "n": len(w), "mittel": _quantil(ms, 0.5), "streuung": streu,
                        "betrieb": max(bz.items(), key=lambda kv: kv[1])[0],
                        "auffaellig": len(w) >= REAKTION_MIN and streu <= REAKTION_GLEICH})
        out.sort(key=lambda z: (z["streuung"], -z["n"]))
        return out

    def nach_betrieb(self, n_tage=None, jetzt=None):
        """({Betrieb: {Art: Anzahl}}, Wechsler): je Betrieb die Zahl der Stationen je Tastung. Eine Station kann in
        mehreren Zeilen stehen. Wechsler: Stationen, die den CQ-Ruf mit der Maschine und im QSO von Hand geben.
        n_tage None = alle Tage; sonst die letzten n_tage (je Station und Betrieb das letzte Urteil im Zeitraum)."""
        if n_tage is None:
            je = {c: dict(e.get("betrieb") or {}) for c, e in self.st.items()}
        else:
            jetzt = time.time() if jetzt is None else jetzt
            heute = int(jetzt // 86400)
            je = {}
            for i in range(n_tage):
                d = self.tage.get(tag_von((heute - n_tage + 1 + i) * 86400)) or {}
                for c, z in (d.get("bt") or {}).items():
                    if c in self.st:
                        je.setdefault(c, {}).update(z)
        out = {b: {a: 0 for a in T.ARTEN} for b in T.BETRIEB}
        wechsler = 0
        for c, z in je.items():
            for b, a in z.items():
                if b in out and a in T.ARTEN:
                    out[b][a] += 1
            if z.get("cq") == "maschine" and z.get("qso") in ("paddle", "bug", "hand"):
                wechsler += 1
        return out, wechsler

    def laufzeit_hinzu(self, sekunden, jetzt=None):
        """Laufzeit des Programms dem UTC-Tag gutschreiben."""
        if sekunden > 0:
            self._tag(time.time() if jetzt is None else jetzt)["laufzeit"] += sekunden
            self.schmutzig = True

    def uebersicht(self, n_tage, jetzt=None):
        """Werte je Tag für die letzten n_tage (heute eingeschlossen, UTC) und Summen über den Zeitraum.
        Gibt eine Station an mehreren Tagen, zählt sie im Zeitraum einmal, mit der zuletzt erkannten Tastung."""
        jetzt = time.time() if jetzt is None else jetzt
        heute = int(jetzt // 86400)
        tage = [tag_von((heute - n_tage + 1 + i) * 86400) for i in range(n_tage)]
        ma, me, st, lz, letzte = [], [], [], [], {}
        for k in tage:
            d = self.tage.get(k) or {}
            s = d.get("st") or {}
            m = sum(1 for a in s.values() if a == "maschine")
            ma.append(m)
            me.append(len(s) - m)
            st.append(len(s))
            lz.append(float(d.get("laufzeit") or 0))
            letzte.update(s)
        summen = {a: 0 for a in T.ARTEN}
        for a in letzte.values():
            summen[a] += 1
        return {"tage": tage, "maschine": ma, "mensch": me, "stationen": st, "laufzeit": lz,
                "summen": summen, "n": len(letzte), "calls": sorted(letzte), "letzte": letzte}

    def nach_land(self, n_tage=None, loc="", jetzt=None):
        """Je Land die Zahl der Stationen je Tastung: [(Land, Fahnen-Kürzel, {Art: Anzahl})], meiste zuerst.
        n_tage None = alle Tage. Stationen ohne erkennbares Land stehen unter „Land unbekannt“."""
        if n_tage is None:
            arten = {c: e["art"] for c, e in self.st.items()}
        else:
            arten = self.uebersicht(n_tage, jetzt)["letzte"]
        laender = {}
        for c, a in arten.items():
            land, code = land_info(self, c, loc)
            z = laender.setdefault(land or "Land unbekannt", [code, {x: 0 for x in T.ARTEN}])
            z[1][a] += 1
        out = [(land, z[0], z[1]) for land, z in laender.items()]
        out.sort(key=lambda x: (x[0] == "Land unbekannt", -sum(x[2].values()), x[0]))
        return out

    def liste(self, seit=None, art=None):
        """[(Rufzeichen, Eintrag)], zuletzt Gehörte zuerst."""
        out = [(c, e) for c, e in self.st.items()
               if (seit is None or e.get("zuletzt", 0) >= seit) and (art is None or e.get("art") == art)]
        out.sort(key=lambda x: -x[1].get("zuletzt", 0))
        return out

    def summen(self, seit=None):
        s = {a: 0 for a in T.ARTEN}
        for _c, e in self.liste(seit):
            s[e["art"]] += 1
        return s

    def entfernen(self, call):
        call = call if call in self.st else (call or "").upper()
        if self.st.pop(call, None) is not None:
            self._sitzung.pop(call, None)
            self._geloescht.add(call)
            for d in self.tage.values():
                d["st"].pop(call, None)
                (d.get("bt") or {}).pop(call, None)
            self.schmutzig = True
            self.speichern()

    def leeren(self):
        self.st, self._sitzung, self.tage = {}, {}, {}
        self.schmutzig = True
        self.speichern(ueberschreiben=True)


def _eckdaten(statistik, seit=None, jetzt=None):
    """Summen, Anteile, gehörter Zeitraum und Bänder – ohne Rufzeichen."""
    jetzt = time.time() if jetzt is None else jetzt
    liste = statistik.liste(seit)
    summen = statistik.summen(seit)
    n, ant = _anteile(summen)
    zeit, baender = "", {}
    if n:
        von = min(e.get("erst", jetzt) if seit is None else max(e.get("erst", jetzt), seit) for _c, e in liste)
        bis = max(e.get("zuletzt", jetzt) for _c, e in liste)
        tag = lambda t: time.strftime("%d.%m.%Y", time.gmtime(t))
        zeit = tag(bis) if tag(von) == tag(bis) else "%s bis %s" % (tag(von), tag(bis))
        for _c, e in liste:
            if e.get("band"):
                baender[e["band"]] = baender.get(e["band"], 0) + 1
    reihe = sorted(baender.items(), key=lambda x: (-x[1], x[0]))
    return {"n": n, "summen": summen, "ant": ant, "zeit": zeit,
            "baender": ", ".join("%s (%d)" % b for b in reihe)}


def text_anonym(statistik, seit=None, zeitraum="alle Tage", jetzt=None):
    """Zusammenfassung ohne Rufzeichen, zum Einfügen in einen Beitrag."""
    e = _eckdaten(statistik, seit, jetzt)
    n, summen, ant = e["n"], e["summen"], e["ant"]
    if not n:
        return "Tastungs-Statistik (CW-Konsole): noch keine Station sicher erkannt."
    zeilen = ["Tastungs-Statistik (CW-Konsole), %s, gehört %s:" % (zeitraum, e["zeit"]),
              "%d %s sicher erkannt" % (n, "Station" if n == 1 else "Stationen")]
    for a in T.ARTEN:
        zeilen.append("- %s: %d (%d %%)" % (ANZEIGE_LANG[a], summen[a], round(ant[a])))
    if e["baender"]:
        zeilen.append("Bänder: " + e["baender"])
    zeilen.extend(text_betrieb(statistik))
    zeilen.extend(text_reaktion(statistik, seit))
    zeilen.append("Gezählt sind nur Stationen mit sicherem Urteil (etwa 6 gut lesbare Wörter). Computer und "
                  "Keyer-Speicher klingen gleich und zählen beide als Maschine. Ohne Rufzeichen.")
    return "\n".join(zeilen)


def text_reaktion(statistik, seit=None):
    """Zeile zur Reaktionszeit für die Zusammenfassung (ohne Rufzeichen) – leer, solange nichts gemessen ist."""
    r = [z for z in statistik.reaktion(seit) if z["n"] >= REAKTION_MIN]
    if not r:
        return []
    auff = sum(1 for z in r if z["auffaellig"])
    return ["Reaktionszeit (Antwort auf die Gegenstation, nur wo beide zu hören waren): %d %s mit mindestens %d "
            "Messungen, davon %d auffällig gleichmäßig (Schwankung höchstens %d ms). Das ist ein Hinweis, kein Beweis."
            % (len(r), "Station" if len(r) == 1 else "Stationen", REAKTION_MIN, auff, REAKTION_GLEICH)]


def text_betrieb(statistik, n_tage=None, jetzt=None):
    """Zeilen „getrennt nach Betrieb“ für die Zusammenfassung – leer, solange dazu nichts gemessen ist."""
    je, wechsler = statistik.nach_betrieb(n_tage, jetzt)
    if not any(sum(z.values()) for z in je.values()):
        return []
    zeilen = ["Getrennt nach Betrieb (je Station und Betrieb ein eigenes Urteil):"]
    for b in T.BETRIEB:
        z = je[b]
        n = sum(z.values())
        if n:
            hand = n - z["maschine"]
            zeilen.append("- %s: %d %s – Maschine %d, von Hand %d (%d %%)"
                          % (T.BETRIEB_NAME[b], n, "Station" if n == 1 else "Stationen", z["maschine"], hand,
                             round(100.0 * hand / n)))
    if wechsler:
        zeilen.append("%d %s den CQ-Ruf mit der Maschine und im QSO von Hand."
                      % (wechsler, "Station gibt" if wechsler == 1 else "Stationen geben"))
    return zeilen


def _anteile(summen):
    n = sum(summen.values())
    return n, {a: (100.0 * summen[a] / n if n else 0.0) for a in T.ARTEN}


NAME_ZEILE = {"maschine": ("Maschine", "Computer oder Keyer-Speicher"),
              "paddle": ("Elektronische Taste", "Paddle mit Keyer"),
              "bug": ("Bug", "halbautomatische Taste"),
              "hand": ("Handtaste", "Hubtaste")}


def zeichne_diagramm(p, r, summen, text, mut, linie, px):
    """Je Tastung ein waagrechter Balken in fester Reihenfolge, Länge nach Anzahl, Zahl und Anteil daneben.
    p = QPainter, r = QRectF, px = Grundschrift in Pixeln."""
    n = sum(summen.values())
    f_name = QFont(p.font())
    f_name.setPixelSize(max(8, int(px)))
    f_name.setBold(True)
    f_klein = QFont(f_name)
    f_klein.setPixelSize(max(7, int(px * 0.8)))
    f_klein.setBold(False)
    if not n:
        p.setFont(f_klein)
        p.setPen(QColor(mut))
        p.drawText(r, Qt.AlignCenter, "noch keine Station sicher erkannt")
        return
    m_name, m_klein = QFontMetricsF(f_name), QFontMetricsF(f_klein)
    links = max(max(m_name.width(NAME_ZEILE[a][0]), m_klein.width(NAME_ZEILE[a][1])) for a in T.ARTEN) + px * 1.2
    rechts = m_name.width("999 (100 %)") + px * 0.8
    x0 = r.left() + links
    laenge = max(10.0, r.right() - rechts - x0)
    groesst = max(summen.values())
    h = r.height() / len(T.ARTEN)
    for i, a in enumerate(T.ARTEN):
        y = r.top() + i * h
        mitte = y + h / 2
        name, zusatz = NAME_ZEILE[a]
        p.setFont(f_name)
        p.setPen(QColor(text))
        p.drawText(QRectF(r.left(), y, links, h / 2 + 1), Qt.AlignLeft | Qt.AlignBottom, name)
        p.setFont(f_klein)
        p.setPen(QColor(mut))
        p.drawText(QRectF(r.left(), mitte + 1, links, h / 2), Qt.AlignLeft | Qt.AlignTop, zusatz)
        p.setPen(QPen(QColor(linie), max(1.0, px / 10)))
        p.drawLine(QPointF(x0, y + h * 0.12), QPointF(x0, y + h * 0.88))
        w = laenge * summen[a] / groesst
        if summen[a]:
            hb = min(h * 0.56, px * 2.0)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(T.FARBE[a]))
            p.drawRoundedRect(QRectF(x0, mitte - hb / 2, w, hb), 4, 4)
            p.drawRect(QRectF(x0, mitte - hb / 2, min(w, 4), hb))       # am Nullpunkt eckig
            wert, farbe = "%d (%d %%)" % (summen[a], round(100.0 * summen[a] / n)), text
        else:
            wert, farbe = "0", mut
        p.setFont(f_name)
        p.setPen(QColor(farbe))
        p.drawText(QRectF(x0 + w + px * 0.5, y, rechts, h), Qt.AlignLeft | Qt.AlignVCenter, wert)


class Diagramm(QWidget):
    """Balkendiagramm im Fenster (Farben wie die Schilder an der Gegenstation)."""

    def __init__(self):
        super().__init__()
        self.summen = {a: 0 for a in T.ARTEN}
        self.setMinimumHeight(150)

    def setzen(self, summen):
        self.summen = dict(summen)
        self.update()

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        px = QFontInfo(self.font()).pixelSize()
        zeichne_diagramm(p, QRectF(self.rect()).adjusted(4, 2, -4, -2), self.summen,
                         F.f("text"), F.f("text_mut"), F.f("rand_mut"), px)


def bild(statistik, seit=None, mein_call="", breite=1200, hoehe=675, jetzt=None):
    """Diagramm ohne Rufzeichen als Bild für einen Beitrag (immer heller Grund)."""
    e = _eckdaten(statistik, seit, jetzt)
    TEXT, MUT, LINIE = "#1d2733", "#5a6675", "#d5dbe3"
    s = breite / 1200.0
    img = QImage(breite, hoehe, QImage.Format_RGB32)
    img.fill(QColor("#ffffff"))
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.TextAntialiasing)
    rand = 60 * s

    def zeile(text, y, px, fett=False, farbe=TEXT, rechts=False):
        f = QFont(p.font())
        f.setPixelSize(int(px * s))
        f.setBold(fett)
        p.setFont(f)
        p.setPen(QColor(farbe))
        p.drawText(QRectF(rand, y * s, breite - 2 * rand, px * s * 1.6),
                   (Qt.AlignRight if rechts else Qt.AlignLeft) | Qt.AlignVCenter, text)

    n = e["n"]
    zeile("Wie wird CW gegeben? Tastung von %d %s" % (n, "Station" if n == 1 else "Stationen"), 34, 32, True)
    zeile("Automatisch erkannt an der Gleichmäßigkeit von Punkten, Strichen und Pausen", 88, 19, False, MUT)
    zeichne_diagramm(p, QRectF(rand, 150 * s, breite - 2 * rand, 360 * s), e["summen"], TEXT, MUT, LINIE, 21 * s)
    grundlage = "Grundlage: mit der CW-Konsole gehörte Stationen, %s" % e["zeit"] if n else "Grundlage: –"
    if e["baender"]:
        grundlage += " · Bänder: " + e["baender"]
    zeile(grundlage + ".", 545, 15, False, MUT)
    zeile("Gezählt sind nur Stationen mit sicherem Urteil (etwa 6 gut lesbare Wörter). Rufzeichen bewusst "
          "weggelassen.", 572, 15, False, MUT)
    zeile("Computer und Keyer-Speicher klingen gleich und lassen sich nicht unterscheiden.", 599, 15, False, MUT)
    zeile("Auswertung: CW-Konsole" + (", " + mein_call if mein_call else ""), 626, 15, False, MUT, rechts=True)
    p.end()
    return img


class _Zelle(QTableWidgetItem):
    """Tabellenzelle, die nach einem eigenen Schlüssel sortiert (Zeit als Zahl statt als Text)."""

    def __lt__(self, andere):
        a, b = self.data(Qt.UserRole), andere.data(Qt.UserRole)
        if a is not None and b is not None:
            return a < b
        return super().__lt__(andere)


class _Anteile(QStyledItemDelegate):
    """Zelle „Verteilung“: Balken mit den Anteilen der Tastungen eines Landes, Länge nach Zahl der Stationen."""

    def paint(self, p, opt, index):
        d = index.data(Qt.UserRole + 2)
        if not d:
            return
        summen, groesst = d
        n = sum(summen.values())
        r = QRectF(opt.rect).adjusted(6, 7, -6, -7)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        x = r.left()
        breite = r.width() * n / max(1, groesst)
        for a in T.ARTEN:
            if summen[a]:
                w = breite * summen[a] / n
                p.setBrush(QColor(T.FARBE[a]))
                p.drawRect(QRectF(x, r.top(), max(1.0, w - 2), r.height()))     # 2 px Abstand zwischen den Teilen
                x += w
        p.restore()


class Laender(QWidget):
    """Reiter „Länder“: in welchem Land wie viele Stationen mit Maschine, Paddle, Bug oder Handtaste geben."""
    SPALTEN = ["Land", "Stationen", "Maschine", "Paddle", "Bug", "Handtaste", "Maschine %", "Verteilung"]
    ZEIT = [("Alle Tage", None), ("Letzte 7 Tage", 7), ("Letzte 30 Tage", 30), ("Letzte 90 Tage", 90),
            ("Letztes Jahr", 365)]

    def __init__(self, statistik, loc=""):
        super().__init__()
        self.s, self.loc = statistik, loc
        self._fahne = {}
        lay = QVBoxLayout(self)
        info = QLabel("In welchem Land geben die meisten mit Maschine, Paddle oder Taste? Je Station zählt die zuletzt "
                      "erkannte Tastung. Bei wenigen Stationen je Land ist das nur ein Eindruck – aussagekräftig wird "
                      "es erst mit vielen. Klick auf einen Spaltenkopf sortiert.")
        info.setWordWrap(True)
        lay.addWidget(info)
        r = QHBoxLayout()
        r.addWidget(QLabel("Zeitraum"))
        self.zeitraum = QComboBox()
        for name, _n in self.ZEIT:
            self.zeitraum.addItem(name)
        self.zeitraum.currentIndexChanged.connect(self.aktualisieren)
        r.addWidget(self.zeitraum)
        r.addSpacing(16)
        self.legende = QLabel("")
        self.legende.setTextFormat(Qt.RichText)
        r.addWidget(self.legende)
        r.addStretch(1)
        lay.addLayout(r)
        self.spitze = QLabel("")
        self.spitze.setTextFormat(Qt.RichText)
        self.spitze.setWordWrap(True)
        lay.addWidget(self.spitze)
        self.tab = QTableWidget(0, len(self.SPALTEN))
        self.tab.setHorizontalHeaderLabels(self.SPALTEN)
        self.tab.verticalHeader().setVisible(False)
        self.tab.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tab.setSelectionMode(QAbstractItemView.NoSelection)
        self.tab.setAlternatingRowColors(True)
        self.tab.setIconSize(QSize(27, 18))
        kopf = self.tab.horizontalHeader()
        kopf.setSectionResizeMode(QHeaderView.ResizeToContents)
        kopf.setSectionResizeMode(7, QHeaderView.Stretch)
        self.tab.setItemDelegateForColumn(7, _Anteile(self.tab))
        self.tab.setSortingEnabled(True)
        self.tab.sortItems(1, Qt.DescendingOrder)
        lay.addWidget(self.tab, 1)
        self.aktualisieren()

    def _icon(self, code):
        if code not in self._fahne:
            pm = QPixmap()
            b = cwk_cty.flag_bytes(code) if code else None
            self._fahne[code] = QIcon(pm) if b and pm.loadFromData(b) else None
        return self._fahne[code]

    def aktualisieren(self):
        hell = {a: (T.FARBE_HELL[a] if F.dunkel() else T.FARBE[a]) for a in T.ARTEN}
        self.legende.setText(" &nbsp; ".join("<span style='color:%s'>■</span> %s" % (T.FARBE[a], ANZEIGE[a])
                                             for a in T.ARTEN))
        daten = self.s.nach_land(self.ZEIT[self.zeitraum.currentIndex()][1], self.loc)
        # Spitzenreiter je Tastung (nur Länder mit bekanntem Namen)
        teile = []
        for a in T.ARTEN:
            beste = [(z[a], land) for land, _c, z in daten if z[a] and land != "Land unbekannt"]
            if beste:
                hoch = max(beste)[0]
                namen = sorted(land for k, land in beste if k == hoch)
                teile.append("<span style='color:%s'><b>%s:</b></span> %s (%d)"
                             % (hell[a], ANZEIGE[a], ", ".join(namen[:4]) + (" …" if len(namen) > 4 else ""), hoch))
        self.spitze.setText("Die meisten Stationen – " + " &nbsp;·&nbsp; ".join(teile) if teile
                            else "Noch keine Station sicher erkannt.")
        kopf = self.tab.horizontalHeader()
        spalte, reihe = kopf.sortIndicatorSection(), kopf.sortIndicatorOrder()
        self.tab.setSortingEnabled(False)
        self.tab.setRowCount(len(daten))
        groesst = max([sum(z.values()) for _l, _c, z in daten] or [1])
        for i, (land, code, z) in enumerate(daten):
            n = sum(z.values())
            werte = [(land, None), (str(n), n)] + [(str(z[a]) if z[a] else "–", z[a]) for a in T.ARTEN] + [
                ("%d %%" % round(100.0 * z["maschine"] / n), 100.0 * z["maschine"] / n), ("", n)]
            for c, (text, schluessel) in enumerate(werte):
                zelle = _Zelle(text)
                if schluessel is not None:
                    zelle.setData(Qt.UserRole, schluessel)
                if c == 0:
                    f = zelle.font()
                    f.setBold(True)
                    zelle.setFont(f)
                    if self._icon(code) is not None:
                        zelle.setIcon(self._icon(code))
                elif c < 7:
                    zelle.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                else:
                    zelle.setData(Qt.UserRole + 2, (z, groesst))
                    zelle.setToolTip(", ".join("%s %d" % (ANZEIGE[a], z[a]) for a in T.ARTEN if z[a]))
                self.tab.setItem(i, c, zelle)
        self.tab.setSortingEnabled(True)
        self.tab.sortItems(spalte, reihe)


class Betrieb(QWidget):
    """Reiter „Betrieb“: wie wird im CQ-Ruf, im Contest und im QSO gegeben? Je Station und Betrieb ein Urteil."""
    SPALTEN = ["Betrieb", "Stationen", "Maschine", "Paddle", "Bug", "Handtaste", "von Hand %", "Verteilung"]
    ZEIT = Laender.ZEIT

    def __init__(self, statistik):
        super().__init__()
        self.s = statistik
        lay = QVBoxLayout(self)
        info = QLabel("Dieselbe Station gibt den CQ-Ruf oft aus dem Speicher und im QSO mit der Taste. Darum wird hier "
                      "getrennt gezählt: Jeder Durchgang wird nach seinem Text einem Betrieb zugeordnet, und je Station "
                      "und Betrieb gibt es ein eigenes Urteil, sobald dort genug gemessen ist (etwa 6 Wörter mit gutem "
                      "Signal). Eine Station kann also in mehreren Zeilen stehen.<br>"
                      "<b>Contest:</b> TEST im Text oder ein kurzer Austausch mit 5NN. &nbsp; "
                      "<b>CQ-Ruf / Anruf:</b> CQ, QRZ oder nur Rufzeichen. &nbsp; <b>QSO:</b> Klartext.")
        info.setWordWrap(True)
        info.setTextFormat(Qt.RichText)
        lay.addWidget(info)
        r = QHBoxLayout()
        r.addWidget(QLabel("Zeitraum"))
        self.zeitraum = QComboBox()
        for name, _n in self.ZEIT:
            self.zeitraum.addItem(name)
        self.zeitraum.currentIndexChanged.connect(self.aktualisieren)
        r.addWidget(self.zeitraum)
        r.addSpacing(16)
        self.legende = QLabel("")
        self.legende.setTextFormat(Qt.RichText)
        r.addWidget(self.legende)
        r.addStretch(1)
        lay.addLayout(r)
        self.tab = QTableWidget(len(T.BETRIEB), len(self.SPALTEN))
        self.tab.setHorizontalHeaderLabels(self.SPALTEN)
        self.tab.verticalHeader().setVisible(False)
        self.tab.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tab.setSelectionMode(QAbstractItemView.NoSelection)
        self.tab.setAlternatingRowColors(True)
        kopf = self.tab.horizontalHeader()
        kopf.setSectionResizeMode(QHeaderView.ResizeToContents)
        kopf.setSectionResizeMode(7, QHeaderView.Stretch)
        self.tab.setItemDelegateForColumn(7, _Anteile(self.tab))
        lay.addWidget(self.tab)
        self.fazit = QLabel("")
        self.fazit.setTextFormat(Qt.RichText)
        self.fazit.setWordWrap(True)
        lay.addWidget(self.fazit)
        self.hinweis = QLabel("Gezählt wird seit Version 1.0.87 – was davor gehört wurde, hat keine Zuordnung und fehlt "
                              "hier. Die Zuordnung liest den Text: ein verlesener Durchgang kann im falschen Betrieb "
                              "landen, und ein Anruf nur mit dem Rufzeichen zählt zum CQ-Ruf, auch im Contest.")
        self.hinweis.setWordWrap(True)
        lay.addWidget(self.hinweis)
        lay.addStretch(1)
        self.aktualisieren()

    def aktualisieren(self):
        self.legende.setText(" &nbsp; ".join("<span style='color:%s'>■</span> %s" % (T.FARBE[a], ANZEIGE[a])
                                             for a in T.ARTEN))
        je, wechsler = self.s.nach_betrieb(self.ZEIT[self.zeitraum.currentIndex()][1])
        groesst = max([sum(z.values()) for z in je.values()] + [1])
        for i, b in enumerate(T.BETRIEB):
            z = je[b]
            n = sum(z.values())
            hand = n - z["maschine"]
            werte = [T.BETRIEB_NAME[b], str(n) if n else "–"] + [str(z[a]) if z[a] else "–" for a in T.ARTEN] + [
                "%d %%" % round(100.0 * hand / n) if n else "–", ""]
            for c, text in enumerate(werte):
                zelle = QTableWidgetItem(text)
                if c == 0:
                    f = zelle.font()
                    f.setBold(True)
                    zelle.setFont(f)
                elif c < 7:
                    zelle.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                else:
                    zelle.setData(Qt.UserRole + 2, (z, groesst) if n else None)
                    zelle.setToolTip(", ".join("%s %d" % (ANZEIGE[a], z[a]) for a in T.ARTEN if z[a]))
                self.tab.setItem(i, c, zelle)
        teile = []
        q = je["qso"]
        nq = sum(q.values())
        if nq:
            teile.append("Im QSO geben <b>%d von %d</b> Stationen von Hand (%d %%)."
                         % (nq - q["maschine"], nq, round(100.0 * (nq - q["maschine"]) / nq)))
        if wechsler:
            teile.append("<b>%d</b> %s den CQ-Ruf mit der Maschine und im QSO von Hand."
                         % (wechsler, "Station gibt" if wechsler == 1 else "Stationen geben"))
        self.fazit.setText(" ".join(teile) if teile else "Noch nichts getrennt gemessen.")
        self.tab.resizeRowsToContents()
        self.tab.setFixedHeight(self.tab.horizontalHeader().height() + 4
                                + sum(self.tab.rowHeight(i) for i in range(self.tab.rowCount())))


class Reaktion(QWidget):
    """Reiter „Reaktion“: wie schnell und wie gleichmäßig eine Station auf ihre Gegenstation antwortet."""
    SPALTEN = ["Rufzeichen", "Land", "Tastung", "Betrieb", "Messungen", "Mittel (s)", "Schwankung (ms)", "Hinweis"]

    def __init__(self, statistik, loc=""):
        super().__init__()
        self.s, self.loc = statistik, loc
        lay = QVBoxLayout(self)
        info = QLabel("Wie lange nach dem letzten Zeichen der Gegenstation antwortet eine Station – und wie sehr "
                      "schwankt das? Gemessen wird nur, wo beide Seiten zu hören sind. Ein Mensch schwankt, auch mit "
                      "Funktionstasten. Antwortet eine Station über viele QSOs fast auf die Millisekunde gleich schnell, "
                      "heißt es hier <b>auffällig gleichmäßig</b> (ab %d Messungen, Schwankung höchstens %d ms).<br>"
                      "<b>Das ist ein Hinweis, kein Beweis:</b> Geübte Contester sind schnell und gleichmäßig, und ein "
                      "Programm kann seine Pausen auch würfeln. Bitte niemanden öffentlich danach benennen – für einen "
                      "Beitrag gibt es „Anonym“ und „Text kopieren“ im Reiter „Liste“."
                      % (REAKTION_MIN, REAKTION_GLEICH))
        info.setWordWrap(True)
        info.setTextFormat(Qt.RichText)
        lay.addWidget(info)
        r = QHBoxLayout()
        r.addWidget(QLabel("Zeitraum"))
        self.zeitraum = QComboBox()
        for name, _z in ZEITRAUM:
            self.zeitraum.addItem(name)
        self.zeitraum.currentIndexChanged.connect(self.aktualisieren)
        r.addWidget(self.zeitraum)
        r.addSpacing(16)
        self.anonym = QCheckBox("Anonym")
        self.anonym.setToolTip("Rufzeichen und Land ausblenden (Station 1, 2, 3 …)")
        self.anonym.toggled.connect(self.aktualisieren)
        r.addWidget(self.anonym)
        r.addStretch(1)
        lay.addLayout(r)
        self.zahlen = QLabel("")
        self.zahlen.setTextFormat(Qt.RichText)
        self.zahlen.setWordWrap(True)
        lay.addWidget(self.zahlen)
        self.tab = QTableWidget(0, len(self.SPALTEN))
        self.tab.setHorizontalHeaderLabels(self.SPALTEN)
        self.tab.verticalHeader().setVisible(False)
        self.tab.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tab.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tab.setSelectionMode(QAbstractItemView.SingleSelection)
        self.tab.setAlternatingRowColors(True)
        kopf = self.tab.horizontalHeader()
        kopf.setSectionResizeMode(QHeaderView.ResizeToContents)
        kopf.setSectionResizeMode(7, QHeaderView.Stretch)
        self.tab.setSortingEnabled(True)
        self.tab.sortItems(6, Qt.AscendingOrder)
        self.tab.setToolTip("Mittel: der mittlere Wert (Median). Schwankung: aus dem Quartilsabstand, wie bei der Tastung. "
                            "Klick auf einen Spaltenkopf sortiert.")
        lay.addWidget(self.tab, 1)
        self.aktualisieren()

    def aktualisieren(self):
        daten = self.s.reaktion(seit_von(ZEITRAUM[self.zeitraum.currentIndex()][1]))
        anonym = self.anonym.isChecked()
        kopf = self.tab.horizontalHeader()
        spalte, reihe = kopf.sortIndicatorSection(), kopf.sortIndicatorOrder()
        self.tab.setSortingEnabled(False)
        self.tab.setRowCount(len(daten))
        for i, z in enumerate(daten):
            land = "–" if anonym else (land_info(self.s, z["call"], self.loc)[0] or "–")
            werte = [("Station %d" % (i + 1) if anonym else z["call"], None), (land, None),
                     (ANZEIGE.get(z["art"], "–"), None), (T.BETRIEB_NAME.get(z["betrieb"], "–"), None),
                     (str(z["n"]), z["n"]), (("%.2f" % (z["mittel"] / 1000.0)).replace(".", ","), z["mittel"]),
                     ("%d" % round(z["streuung"]), z["streuung"]),
                     ("auffällig gleichmäßig" if z["auffaellig"] else
                      ("noch zu wenige Messungen" if z["n"] < REAKTION_MIN else ""), None)]
            for c, (text, schluessel) in enumerate(werte):
                zelle = _Zelle(text)
                if schluessel is not None:
                    zelle.setData(Qt.UserRole, schluessel)
                if c == 0:
                    f = zelle.font()
                    f.setBold(True)
                    zelle.setFont(f)
                elif c in (4, 5, 6):
                    zelle.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                if c == 7 and z["auffaellig"]:
                    f = zelle.font()
                    f.setBold(True)
                    zelle.setFont(f)
                self.tab.setItem(i, c, zelle)
        self.tab.setSortingEnabled(True)
        self.tab.sortItems(spalte, reihe)
        genug = [z for z in daten if z["n"] >= REAKTION_MIN]
        auff = sum(1 for z in genug if z["auffaellig"])
        if not daten:
            self.zahlen.setText("Noch keine Station mit mindestens %d Messungen. Gemessen wird ab Version 1.0.88, "
                                "sobald zwei Stationen im Wechsel zu hören sind." % REAKTION_ZEIGEN)
        else:
            self.zahlen.setText("<b>%d</b> %s mit mindestens %d Messungen; davon <b>%d</b> mit mindestens %d – "
                                "<b>%d</b> auffällig gleichmäßig."
                                % (len(daten), "Station" if len(daten) == 1 else "Stationen", REAKTION_ZEIGEN,
                                   len(genug), REAKTION_MIN, auff))


class StatistikFenster(QDialog):
    uebernehmen = pyqtSignal(str)
    SPALTEN = ["Rufzeichen", "Tastung", "Land", "Band", "Wörter", "Zuletzt (UTC)", "Zuerst (UTC)"]

    ablage = ""                      # zuletzt gewählter Ordner für „Bild speichern“

    def __init__(self, statistik, mein_locator="", parent=None, mein_call=""):
        super().__init__(parent)
        self.s = statistik
        self.loc = mein_locator
        self.mein_call = mein_call
        self._land = {}                  # Rufzeichen → (Land, Fahne als QIcon oder None)
        self.setWindowTitle("Tastungs-Statistik")
        self.setModal(False)
        self.resize(1060, 760)
        import cwk_uebersicht
        aussen = QVBoxLayout(self)
        self.reiter = QTabWidget()
        aussen.addWidget(self.reiter, 1)
        self.uebersicht = cwk_uebersicht.Uebersicht(statistik, mein_locator)
        self.reiter.addTab(self.uebersicht, "Übersicht")
        self.laender = Laender(statistik, mein_locator)
        self.reiter.addTab(self.laender, "Länder")
        self.betrieb = Betrieb(statistik)
        self.reiter.addTab(self.betrieb, "Betrieb")
        self.reaktion = Reaktion(statistik, mein_locator)
        self.reiter.addTab(self.reaktion, "Reaktion")
        liste = QWidget()
        self.reiter.addTab(liste, "Liste")
        lay = QVBoxLayout(liste)
        info = QLabel("Wer gibt mit der Maschine, wer mit Paddle, Bug oder Handtaste? Gezählt wird jede Station, "
                      "deren Tastung sicher erkannt ist (etwa 6 Wörter mit gutem Signal). <b>Maschine</b> heißt "
                      "Computer oder Speicher im Keyer – beides klingt gleich. Stationen, deren Rufzeichen nicht sicher "
                      "gelesen wurde (nach DE oder CQ, oder von der Gegenstation gerufen), fehlen. Die Liste sammelt weiter.")
        info.setWordWrap(True)
        info.setTextFormat(Qt.RichText)
        lay.addWidget(info)
        r = QHBoxLayout()
        r.addWidget(QLabel("Zeitraum"))
        self.zeitraum = QComboBox()
        for name, _z in ZEITRAUM:
            self.zeitraum.addItem(name)
        self.zeitraum.currentIndexChanged.connect(self.aktualisieren)
        r.addWidget(self.zeitraum)
        r.addSpacing(16)
        r.addWidget(QLabel("Zeigen"))
        self.filter = QComboBox()
        self.filter.addItem("Alle Tastungen", None)
        for a in T.ARTEN:
            self.filter.addItem(ANZEIGE[a], a)
        self.filter.currentIndexChanged.connect(self.aktualisieren)
        r.addWidget(self.filter)
        r.addSpacing(16)
        self.anonym = QCheckBox("Anonym")
        self.anonym.setToolTip("Rufzeichen ausblenden (Operator 1, 2, 3 …), vom Land nur die Fahne – z. B. für ein "
                               "Bildschirmfoto in einem Beitrag")
        self.anonym.toggled.connect(self.aktualisieren)
        r.addWidget(self.anonym)
        r.addStretch(1)
        lay.addLayout(r)
        self.zahlen = QLabel("")
        self.zahlen.setTextFormat(Qt.RichText)
        lay.addWidget(self.zahlen)
        self.diagramm = Diagramm()
        lay.addWidget(self.diagramm)
        self.tab = QTableWidget(0, len(self.SPALTEN))
        self.tab.setHorizontalHeaderLabels(self.SPALTEN)
        self.tab.verticalHeader().setVisible(False)
        self.tab.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tab.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tab.setSelectionMode(QAbstractItemView.SingleSelection)
        self.tab.setAlternatingRowColors(True)
        self.tab.setIconSize(QSize(27, 18))
        kopf = self.tab.horizontalHeader()
        kopf.setSectionResizeMode(QHeaderView.ResizeToContents)
        kopf.setSectionResizeMode(2, QHeaderView.Stretch)
        self.tab.setSortingEnabled(True)
        self.tab.sortItems(5, Qt.DescendingOrder)
        self.tab.cellDoubleClicked.connect(self._doppelklick)
        self.tab.setToolTip("Doppelklick übernimmt das Rufzeichen in das Feld CALL. Klick auf die Spaltenköpfe sortiert.")
        lay.addWidget(self.tab, 1)
        k = QHBoxLayout()
        self.k_weg = QPushButton("Eintrag löschen")
        self.k_weg.setToolTip("Die markierte Zeile entfernen – z. B. ein falsch gelesenes Rufzeichen")
        self.k_weg.clicked.connect(self._entfernen)
        k.addWidget(self.k_weg)
        self.k_leeren = QPushButton("Liste leeren …")
        self.k_leeren.clicked.connect(self._leeren)
        k.addWidget(self.k_leeren)
        k.addStretch(1)
        self.k_text = QPushButton("Text kopieren")
        self.k_text.setToolTip("Zusammenfassung ohne Rufzeichen in die Zwischenablage – zum Einfügen in einen Beitrag")
        self.k_text.clicked.connect(self._text_kopieren)
        k.addWidget(self.k_text)
        self.k_bild = QPushButton("Bild speichern …")
        self.k_bild.setToolTip("Das Diagramm ohne Rufzeichen als PNG-Bild speichern – z. B. für einen Beitrag")
        self.k_bild.clicked.connect(self._bild_speichern)
        k.addWidget(self.k_bild)
        lay.addLayout(k)
        unten = QHBoxLayout()
        unten.addStretch(1)
        zu = QPushButton("Schließen")
        zu.clicked.connect(self.close)
        unten.addWidget(zu)
        aussen.addLayout(unten)
        self.aktualisieren()

    def _seit(self):
        return seit_von(ZEITRAUM[self.zeitraum.currentIndex()][1])

    def _land_von(self, call):
        if call not in self._land:
            land, code = land_info(self.s, call, self.loc)
            fahne = None
            b = cwk_cty.flag_bytes(code) if code else None
            pm = QPixmap()
            if b and pm.loadFromData(b):
                fahne = QIcon(pm)
            self._land[call] = (land, fahne)
        return self._land[call]

    def aktualisieren(self):
        self.uebersicht.aktualisieren()
        self.laender.aktualisieren()
        self.betrieb.aktualisieren()
        self.reaktion.aktualisieren()
        self._liste_aktualisieren()

    def _liste_aktualisieren(self):
        seit = self._seit()
        summen = self.s.summen(seit)
        n, ant = _anteile(summen)
        self.diagramm.setzen(summen)
        if n:
            self.zahlen.setText("<b>%d %s</b> sicher erkannt" % (n, "Station" if n == 1 else "Stationen"))
        else:
            self.zahlen.setText("")
        # Stelle, Sortierung und Markierung behalten
        kopf = self.tab.horizontalHeader()
        spalte, reihe = kopf.sortIndicatorSection(), kopf.sortIndicatorOrder()
        rollen = self.tab.verticalScrollBar().value()
        markiert = self._markiert()
        anonym = self.anonym.isChecked()
        nummer = {c: i + 1 for i, (c, _e) in enumerate(sorted(self.s.st.items(),
                                                               key=lambda x: (x[1].get("erst", 0), x[0])))}
        self.tab.setHorizontalHeaderItem(0, QTableWidgetItem("Operator" if anonym else "Rufzeichen"))
        kopf = self.tab.horizontalHeader()      # ohne Land füllt die letzte Spalte die Breite
        kopf.setSectionResizeMode(2, QHeaderView.ResizeToContents if anonym else QHeaderView.Stretch)
        kopf.setSectionResizeMode(6, QHeaderView.Stretch if anonym else QHeaderView.ResizeToContents)
        form = "%d.%m.%y" if anonym else "%d.%m.%y %H:%M"
        self.tab.setSortingEnabled(False)
        zeilen = self.s.liste(seit, self.filter.currentData())
        self.tab.setRowCount(len(zeilen))
        for i, (call, e) in enumerate(zeilen):
            art = e["art"]
            werte = [
                (("Operator %d" % nummer[call]) if anonym else call, nummer[call] if anonym else None),
                (T.KURZ[art], T.ARTEN.index(art)),
                ("" if anonym else self._land_von(call)[0], self._land_von(call)[0]),
                (e.get("band") or "–", None),
                (str(e.get("woerter", 0)), int(e.get("woerter", 0))),
                (time.strftime(form, time.gmtime(e.get("zuletzt", 0))), float(e.get("zuletzt", 0))),
                (time.strftime(form, time.gmtime(e.get("erst", 0))), float(e.get("erst", 0))),
            ]
            for c, (text, schluessel) in enumerate(werte):
                z = _Zelle(text)
                if schluessel is not None:
                    z.setData(Qt.UserRole, schluessel)
                if c == 1:
                    z.setForeground(QColor("#ffffff"))
                    z.setBackground(QColor(T.FARBE[art]))
                    z.setTextAlignment(Qt.AlignCenter)
                    z.setToolTip(self._tipp(e))
                if c == 0:
                    z.setData(RUF, call)
                    f = z.font()
                    f.setBold(True)
                    z.setFont(f)
                if c == 2:
                    land, fahne = self._land_von(call)
                    z.setToolTip(land)
                    if fahne is not None:
                        z.setIcon(fahne)
                if c == 4:
                    z.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self.tab.setItem(i, c, z)
        self.tab.setSortingEnabled(True)
        self.tab.sortItems(spalte, reihe)
        if markiert:
            for i in range(self.tab.rowCount()):
                if self.tab.item(i, 0).data(RUF) == markiert:
                    self.tab.selectRow(i)
                    break
        self.tab.verticalScrollBar().setValue(rollen)
        self.k_weg.setEnabled(self.tab.rowCount() > 0 and not anonym)
        self.k_text.setEnabled(n > 0)
        self.k_bild.setEnabled(n > 0)
        self.k_leeren.setEnabled(bool(self.s.st))

    @staticmethod
    def _tipp(e):
        zeilen = [T.NAMEN[e["art"]]]
        if e.get("grund"):
            zeilen.append(e["grund"])
        arten = e.get("arten") or {}
        if len(arten) > 1 or sum(arten.values()) > 1:
            zeilen.append("Erkannt: " + ", ".join("%s %d×" % (ANZEIGE[a], arten[a]) for a in T.ARTEN if arten.get(a)))
        return "\n".join(zeilen)

    def _markiert(self):
        r = self.tab.currentRow()
        it = self.tab.item(r, 0) if r >= 0 else None
        return it.data(RUF) if it else None

    def _doppelklick(self, r, _c):
        it = self.tab.item(r, 0)
        if it and not self.anonym.isChecked() and not ohne_call(it.data(RUF)):
            self.uebernehmen.emit(it.data(RUF))

    def _bild_speichern(self):
        ordner = StatistikFenster.ablage or next(
            (o for o in (os.path.join(os.path.expanduser("~"), d) for d in ("Pictures", "Bilder", "Desktop"))
             if os.path.isdir(o)), os.path.expanduser("~"))
        vorschlag = os.path.join(ordner, "Tastungs-Statistik %s.png" % time.strftime("%Y-%m-%d"))
        pfad, _f = QFileDialog.getSaveFileName(self, "Diagramm als Bild speichern", vorschlag, "PNG-Bild (*.png)")
        if not pfad:
            return
        if not pfad.lower().endswith(".png"):
            pfad += ".png"
        if bild(self.s, self._seit(), self.mein_call).save(pfad, "PNG"):
            StatistikFenster.ablage = os.path.dirname(pfad)
            self.k_bild.setText("Gespeichert")
            self.k_bild.setToolTip(pfad)
            QTimer.singleShot(2000, lambda: self.k_bild.setText("Bild speichern …"))
        else:
            QMessageBox.warning(self, "Bild speichern", "Das Bild ließ sich nicht speichern:\n%s" % pfad)

    def _text_kopieren(self):
        name = ZEITRAUM[self.zeitraum.currentIndex()][0]
        QApplication.clipboard().setText(text_anonym(self.s, self._seit(), name[0].lower() + name[1:]))
        self.k_text.setText("Kopiert")
        QTimer.singleShot(2000, lambda: self.k_text.setText("Text kopieren"))

    def _entfernen(self):
        c = self._markiert()
        if c:
            self.s.entfernen(c)
            self.aktualisieren()

    def _leeren(self):
        if QMessageBox.question(self, "Liste leeren",
                                "Alle %d Stationen aus der Tastungs-Statistik löschen?\n"
                                "Das lässt sich nicht rückgängig machen." % len(self.s.st),
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes:
            self.s.leeren()
            self.aktualisieren()
