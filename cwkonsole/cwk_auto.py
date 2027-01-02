# -*- coding: utf-8 -*-
"""SEMI-QSO: fährt ein QSO mit Rapport und Verabschiedung – auf Deutsch oder Englisch – und den ARRL-10-m-Contest
(CQ, Rapport mit laufender Nummer, TU).

Der Operator beginnt jedes QSO selbst: Er drückt SEMI-QSO (ruft CQ oder die Station im Feld CALL an), und wenn
jemand auf das CQ antwortet, bestätigt er den Anrufer mit Enter bzw. SEMI-QSO. Danach läuft das QSO von selbst
weiter. Im Contest bestätigt er außerdem das Ende (TU und loggen) – so wie bei „Enter sendet“ in den
Contest-Programmen. (ARRL-Contests und DXCC verlangen, dass jedes QSO auf beiden Seiten vom Operator selbst
begonnen wird; vollautomatische QSOs zählen nicht.)

Die Texte kommen aus dem QSO-Baukasten (Einstellungen → QSO-Baukasten)."""

import copy
import time
import datetime
import re

import cwk_contest
import cwk_decoder

# ---------------------------------------------------------------------------
# Baukasten
# ---------------------------------------------------------------------------
TEXTE = {
    "de": {
        "cq": "CQ CQ CQ DE {MYCALL} PSE K",
        "anruf": "{CALL} DE {MYCALL} K",
        "kopf": "{CALL} {GM}",
        "kopf_antwort": "R {CALL} {GM} DANKE",
        "rst": "RST {RST}",
        "name": "NAME {MYNAME}",
        "qth": "QTH {MYQTH}",
        "loc": "LOCATOR {MYLOC}",
        "rig": "MEIN FUNKGERAET {RIG}",
        "ant": "ANTENNE {ANT}",
        "wx": "WETTER {WX}",
        "frage": "BK",
        "frage_antwort": "BK",
        "abschied": "R DANKE FUER DAS QSO {GRUSS} VY 73 UND ALLES GUTE {CALL} DE {MYCALL} <SK> EE",
        "abschied_kurz": "R DANKE {GRUSS} VY 73 {CALL} DE {MYCALL} TU EE",
    },
    "en": {
        "cq": "CQ CQ CQ DE {MYCALL} PSE K",
        "anruf": "{CALL} DE {MYCALL} K",
        "kopf": "{CALL} {GM}",
        "kopf_antwort": "R {CALL} {GM} TNX",
        "rst": "RST {RST}",
        "name": "OP {MYNAME}",
        "qth": "QTH {MYQTH}",
        "loc": "LOC {MYLOC}",
        "rig": "RIG {RIG}",
        "ant": "ANT {ANT}",
        "wx": "WX {WX}",
        "frage": "BK",
        "frage_antwort": "BK",
        "abschied": "R TNX FER QSO {GRUSS} 73 ES GL {CALL} DE {MYCALL} <SK> EE",
        "abschied_kurz": "R TNX {GRUSS} 73 {CALL} DE {MYCALL} TU EE",
    },
}
# Vorgaben bis 1.0.61 – gespeicherte Texte, die noch so lauten, werden einmalig durch die kurzen ersetzt
TEXTE_ALT = {
    "de": {
        "cq": "CQ CQ CQ DE {MYCALL} {MYCALL} {MYCALL} PSE K",
        "anruf": "{CALL} DE {MYCALL} {MYCALL} K",
        "kopf": "{CALL} DE {MYCALL} {GM} DANKE FUER DEN ANRUF",
        "kopf_antwort": "R {CALL} DE {MYCALL} {GM} DANKE FUER DEN RAPPORT",
        "rst": "DEIN RST {RST}",
        "name": "MEIN NAME IST {MYNAME}",
        "qth": "MEIN QTH IST {MYQTH}",
        "loc": "LOCATOR {MYLOC}",
        "rig": "MEIN FUNKGERAET {RIG}",
        "ant": "ANTENNE {ANT}",
        "wx": "WETTER {WX}",
        "frage": "WIE HOERST DU MICH? {CALL} DE {MYCALL} KN",
        "frage_antwort": "{CALL} DE {MYCALL} KN",
        "abschied": "R {CALL} DE {MYCALL} DANKE FUER DAS QSO {GRUSS} VY 73 UND ALLES GUTE {CALL} DE {MYCALL} <SK> EE",
        "abschied_kurz": "R DANKE {GRUSS} VY 73 {CALL} DE {MYCALL} TU EE",
    },
    "en": {
        "cq": "CQ CQ CQ DE {MYCALL} {MYCALL} {MYCALL} PSE K",
        "anruf": "{CALL} DE {MYCALL} {MYCALL} K",
        "kopf": "{CALL} DE {MYCALL} {GM} TNX FER CALL",
        "kopf_antwort": "R {CALL} DE {MYCALL} {GM} TNX FER RPRT",
        "rst": "RST {RST}",
        "name": "OP {MYNAME}",
        "qth": "QTH {MYQTH}",
        "loc": "LOC {MYLOC}",
        "rig": "RIG {RIG}",
        "ant": "ANT {ANT}",
        "wx": "WX {WX}",
        "frage": "HW? {CALL} DE {MYCALL} KN",
        "frage_antwort": "{CALL} DE {MYCALL} KN",
        "abschied": "R {CALL} DE {MYCALL} TNX FER QSO {GRUSS} 73 ES GL {CALL} DE {MYCALL} <SK> EE",
        "abschied_kurz": "R TNX {GRUSS} 73 {CALL} DE {MYCALL} TU EE",
    },
}
# Verabschiedung bis 1.0.80: beide Rufzeichen standen am Anfang und am Ende – jetzt nur noch am Ende. Gespeicherte
# Texte, die noch so lauten, werden einmalig ersetzt.
ABSCHIED_ALT = {
    "de": "R {CALL} DE {MYCALL} DANKE FUER DAS QSO {GRUSS} VY 73 UND ALLES GUTE {CALL} DE {MYCALL} <SK> EE",
    "en": "R {CALL} DE {MYCALL} TNX FER QSO {GRUSS} 73 ES GL {CALL} DE {MYCALL} <SK> EE",
}
CONTEST = {
    "cq": "CQ TEST {MYCALL} {MYCALL}",
    "rapport": "{CALL} 5NN {NR}",
    "tu": "TU {MYCALL} TEST",
    "sp_anruf": "{MYCALL}",
    "sp_rapport": "TU 5NN {NR}",
}
GRUESSE = {
    "de": {"weihnachten": "FROHE WEIHNACHTEN", "neujahr": "EIN GUTES NEUES JAHR",
           "weihnachten_neujahr": "FROHE WEIHNACHTEN UND EIN GUTES NEUES JAHR", "ostern": "FROHE OSTERN"},
    "en": {"weihnachten": "MERRY XMAS", "neujahr": "HPY NEW YEAR",
           "weihnachten_neujahr": "MERRY XMAS ES HPY NEW YEAR", "ostern": "HPY EASTER"},
}
GRUSS_WAHL = [("auto", "automatisch nach Datum"), ("keiner", "kein Gruß"), ("weihnachten", "Frohe Weihnachten"),
              ("neujahr", "Gutes neues Jahr"), ("weihnachten_neujahr", "Frohe Weihnachten und ein gutes neues Jahr"),
              ("ostern", "Frohe Ostern")]
BAUSTEINE = [("rst", "Rapport"), ("name", "Name"), ("qth", "QTH"), ("loc", "Locator"), ("rig", "Funkgerät"),
             ("ant", "Antenne"), ("wx", "Wetter")]
TEXT_NAMEN = [("cq", "CQ"), ("anruf", "Station anrufen"), ("kopf", "Rapport-Durchgang: Anfang (auf mein CQ)"),
              ("kopf_antwort", "Rapport-Durchgang: Anfang (ich habe angerufen)"), ("rst", "Baustein Rapport"),
              ("name", "Baustein Name"), ("qth", "Baustein QTH"), ("loc", "Baustein Locator"),
              ("rig", "Baustein Funkgerät"), ("ant", "Baustein Antenne"), ("wx", "Baustein Wetter"),
              ("frage", "Rapport-Durchgang: Ende (auf mein CQ)"),
              ("frage_antwort", "Rapport-Durchgang: Ende (ich habe angerufen)"),
              ("abschied", "Verabschiedung"), ("abschied_kurz", "Verabschiedung (kurz, am Schluss)")]
CONTEST_NAMEN = [("cq", "Contest: CQ"), ("rapport", "Contest: Rapport und Nummer"), ("tu", "Contest: TU (QSO fertig)"),
                 ("sp_anruf", "Contest: Station anrufen (Suchen & Antworten)"),
                 ("sp_rapport", "Contest: Rapport und Nummer (Suchen & Antworten)")]

VORGABE = {
    "sprache": "de",
    "betrieb": "qso",                 # qso oder contest
    "gruss": "auto",
    "bausteine": {"rst": True, "name": True, "qth": True, "loc": False, "rig": False, "ant": False, "wx": False},
    "rig": "IC-7300 10W", "ant": "DIPOL", "wx": "",
    "gruss_zeit": "eigen",            # Tagesgruß (GM/GA/GE): eigen = nach der eigenen Uhr, gegen = nach der Uhr der Gegenstation
    "plaudern": False,                # QSO in mehreren Durchgängen, geht auf die Gegenstation ein (cwk_plauder)
    "nachfragen": True,               # dabei nach Funkgerät und Antenne der Gegenstation fragen
    "kurzziffern": False,             # Contest: Nummer 001 als TT1
    "nr": 1,                          # nächste laufende Nummer (Contest)
    "nr_zeit": 0.0,                   # wann die Nummer zuletzt weitergezählt wurde (Unix-Zeit, UTC)
    "contest_id": "ARRL-10",          # Contest-Profil (cwk_contest): was gegeben und erwartet wird
    "contest_frei": "",               # Kennung beim „anderen Contest“ (wie im Cabrillo-Log)
    "cq_pause": 10,                   # s: so lange nach dem eigenen CQ auf Antwort hören, dann wieder rufen (QSO)
    "cq_pause_contest": 8,            # s: dasselbe im Contest
    "texte": copy.deepcopy(TEXTE),
    "contest": dict(CONTEST),
}


_DOPPELT = re.compile(r"(\{(?:RST|MYNAME|MYQTH)\})(?:\s+\1)+")


def einfach(text):
    """Rapport, Name und QTH nur einmal geben: „{RST} {RST}“ → „{RST}“. Das eigene Rufzeichen bleibt, wie es ist."""
    return _DOPPELT.sub(r"\1", text or "")


def kurz(text):
    """Englische Texte knapper: „= UR RST 539“ → „RST 539“, „NAME DIETMAR“ → „OP DIETMAR“."""
    return (text or "").replace(" = UR RST {RST}", " RST {RST}").replace("UR RST {RST}", "RST {RST}").replace(
        "NAME {MYNAME}", "OP {MYNAME}")


NR_NEU_NACH = 24 * 3600          # so lange darf die letzte Nummer zurückliegen, sonst beginnt ein neuer Contest bei 001


def baukasten(e):
    """Baukasten aus den Einstellungen – fehlende Teile mit der Vorgabe ergänzt."""
    bk = copy.deepcopy(VORGABE)
    gesp = e.get("Baukasten") if hasattr(e, "get") else None
    if isinstance(gesp, dict):
        for k, v in gesp.items():
            if k == "texte" and isinstance(v, dict):
                for spr, t in v.items():
                    if spr in bk["texte"] and isinstance(t, dict):
                        bk["texte"][spr].update({a: b for a, b in t.items() if isinstance(b, str)})
            elif k in ("bausteine", "contest") and isinstance(v, dict):
                bk[k].update(v)
            elif k in bk:
                bk[k] = v
    # Ein Contest ist vorbei, wenn lange nichts mehr gelogt wurde: der nächste fängt bei 001 an (Conteste dauern
    # höchstens zwei Tage, eine Pause von einem Tag gibt es nicht)
    try:
        zeit = float(bk.get("nr_zeit") or 0.0)
        if zeit > 0 and int(bk.get("nr", 1)) > 1 and time.time() - zeit > NR_NEU_NACH:
            bk["nr"], bk["nr_zeit"] = 1, 0.0
    except (TypeError, ValueError):
        pass
    return bk


def ostersonntag(jahr):
    """Ostersonntag (gregorianisch, Gaußsche Osterformel in der Form von Meeus/Jones/Butcher)."""
    a, b, c = jahr % 19, jahr // 100, jahr % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    monat = (h + l - 7 * m + 114) // 31
    tag = ((h + l - 7 * m + 114) % 31) + 1
    return datetime.date(jahr, monat, tag)


def gruss_art(datum, wahl="auto"):
    """Welcher Gruß gilt? wahl: auto, keiner oder fest. Automatisch: 1.–26. Dezember Weihnachten und neues Jahr,
    27. Dezember – 6. Januar neues Jahr, Karfreitag bis Ostermontag (eine Woche davor schon) Ostern."""
    if wahl != "auto":
        return None if wahl == "keiner" else wahl
    if datum.month == 12 and datum.day <= 26:
        return "weihnachten_neujahr"
    if (datum.month == 12 and datum.day >= 27) or (datum.month == 1 and datum.day <= 6):
        return "neujahr"
    o = ostersonntag(datum.year)
    if o - datetime.timedelta(days=7) <= datum <= o + datetime.timedelta(days=1):
        return "ostern"
    return None


def tagesgruss(stunde, sprache):
    if sprache == "de":
        return "GUTEN MORGEN" if stunde < 12 else "GUTEN TAG" if stunde < 18 else "GUTEN ABEND"
    return "GM" if stunde < 12 else "GA" if stunde < 18 else "GE"


# Ortszeit in den USA und Kanada: die Länder sind zu breit für eine Uhrzeit – gerechnet wird nach der Ziffer im
# Rufzeichen (Stunden gegen UTC, Normalzeit). W1–W4 und W8 Ostküste, W5/W9/W0 Mitte, W7 Berge, W6 Westküste.
_UTC_USA = {"1": -5, "2": -5, "3": -5, "4": -5, "8": -5, "9": -6, "0": -6, "5": -6, "7": -7, "6": -8}
_UTC_KANADA = {"1": -4, "9": -4, "2": -5, "3": -5, "4": -6, "5": -6, "6": -7, "7": -8, "8": -7, "0": -6}


def _utc_versatz(call, e):
    """Stunden gegen UTC am Ort der Station: USA und Kanada nach der Ziffer im Rufzeichen, sonst aus der
    geografischen Länge des Landes (je 15° eine Stunde)."""
    p = e.get("p")
    if p in ("K", "VE"):
        teile = call.split("/")
        ziffer = next((t for t in teile[1:] if len(t) == 1 and t.isdigit()), None)        # „W1AW/6“ ist in Kalifornien
        if ziffer is None:
            m = re.search(r"\d", max(teile, key=len))
            ziffer = m.group(0) if m else None
        if p == "VE":
            if call.startswith("VO"):
                return -3.5 if ziffer == "1" else -4
            if call.startswith("VY"):
                return {"1": -7, "2": -4}.get(ziffer, -6)
            return _UTC_KANADA.get(ziffer, e["lon"] / 15.0)
        return _UTC_USA.get(ziffer, e["lon"] / 15.0)
    return e["lon"] / 15.0


def ortsstunde(call, jetzt_utc=None):
    """Tageszeit bei der Gegenstation (Stunde 0–23): USA und Kanada nach der Ziffer im Rufzeichen, sonst aus der
    geografischen Länge ihres Landes. None, wenn das Rufzeichen fehlt oder keinem Land zuzuordnen ist."""
    call = (call or "").strip().upper()
    if not call:
        return None
    try:
        import cwk_cty
        d = cwk_cty.laden().lookup(call)
        if not d:
            return None
        jetzt_utc = jetzt_utc or datetime.datetime.now(datetime.timezone.utc)
        return int((jetzt_utc.hour + jetzt_utc.minute / 60.0 + _utc_versatz(call, d["e"])) % 24)
    except Exception:
        return None


def gruss_jetzt(call, sprache="en", jetzt=None, jetzt_utc=None, eigen=False):
    """GM, GA oder GE. eigen=True: nach der eigenen Uhr. Sonst nach der Tageszeit bei der Gegenstation (in Uruguay
    ist Vormittag, wenn es hier Nachmittag ist); ohne Rufzeichen oder bei unbekanntem Land ebenfalls die eigene Uhr."""
    h = None if eigen else ortsstunde(call, jetzt_utc)
    if h is None:
        h = (jetzt or datetime.datetime.now()).hour
    return tagesgruss(h, sprache)


def gruss_eigen(e):
    """Steht in den Einstellungen „Tagesgruß nach meiner Uhrzeit“? (Vorgabe: ja)"""
    bk = e.get("Baukasten") if hasattr(e, "get") else None
    return not (isinstance(bk, dict) and bk.get("gruss_zeit") == "gegen")


def nummer(nr, kurz=False):
    s = "%03d" % int(nr)
    return s.replace("0", "T").replace("9", "N") if kurz else s


def text(bk, art, werte, jetzt=None):
    """Fertiger Text für einen Schritt. art: cq, anruf, rapport, rapport_antwort, abschied, abschied_kurz oder
    contest_cq, contest_rapport, contest_tu, contest_sp_anruf, contest_sp_rapport.
    werte: MYCALL, MYNAME, MYQTH, MYLOC, CALL, RST. Fehlt ein Wert, bleibt {…} stehen (fehlende())."""
    jetzt = jetzt or datetime.datetime.now()
    spr = bk.get("sprache", "de") if bk.get("sprache") in ("de", "en") else "de"
    t = bk["texte"][spr]
    if art.startswith("contest_"):
        roh = bk["contest"].get(art[8:], CONTEST.get(art[8:], ""))
    elif art == "rapport" or art == "rapport_antwort":
        teile = [t["kopf" if art == "rapport" else "kopf_antwort"]]
        for k, _ in BAUSTEINE:
            if bk["bausteine"].get(k) and (k not in ("rig", "ant", "wx") or bk.get(k)):
                teile.append(t[k])
        teile.append(t["frage" if art == "rapport" else "frage_antwort"])
        roh = " ".join(teile)
    else:
        roh = t.get(art, "")
    return einsetzen(bk, roh, werte, jetzt)


def einsetzen(bk, roh, werte, jetzt=None):
    """Die Platzhalter eines Textes einsetzen (Tagesgruß, Festgruß, eigene Station, laufende Nummer)."""
    jetzt = jetzt or datetime.datetime.now()
    spr = bk.get("sprache", "de") if bk.get("sprache") in ("de", "en") else "de"
    g = gruss_art(jetzt.date(), bk.get("gruss", "auto"))
    w = dict(werte)
    w.update({"GM": gruss_jetzt(w.get("CALL") or w.get("call"), spr, jetzt, eigen=bk.get("gruss_zeit", "eigen") != "gegen"), "RIG": bk.get("rig", ""), "ANT": bk.get("ant", ""),
              "WX": bk.get("wx", ""),
              # {NR}: die laufende Nummer – oder im Contest mit Zone (9A DX, IARU, CQ WW) die eigene Zone
              "NR": cwk_contest.gebe_text(bk.get("contest_id"), nummer(bk.get("nr", 1), bk.get("kurzziffern", False)),
                                          w.get("MYCALL") or w.get("mycall")),
              "GRUSS": ("= %s =" % GRUESSE[spr][g]) if g else "="})
    w = {k.upper(): ("" if v is None else str(v)) for k, v in w.items()}

    def ers(m):
        v = w.get(m.group(1).upper(), "").strip().upper()
        return v if v else m.group(0)
    s = re.sub(r"\{([A-Za-z]+)\}", ers, roh)
    s = re.sub(r"\b(WX|WETTER|ANT|ANTENNE|RIG) \1\b", r"\1", s)     # „WX“ steht schon im Baustein: „WX WX HR …“ → „WX HR …“
    s = re.sub(r"(\s*=\s*)+", " = ", s)               # doppelte Trennungen (leerer Gruß) zusammenfassen
    return " ".join(s.split()).strip(" =")


def fehlende(t):
    return sorted(set(re.findall(r"\{[A-Za-z]+\}", t or "")))


# ---------------------------------------------------------------------------
# Ablauf
# ---------------------------------------------------------------------------
ENDE_WOERTER = {"K", "KN", "<KN>", "BK", "SK", "<SK>", "AR", "<AR>", "+", "EE", "TU", "E"}


def _calls(woerter, mein):
    return [w for w in woerter if w != mein and cwk_decoder._CALL_STRENG.fullmatch(w) and cwk_decoder._ist_call(w)]


class AutoQso:
    """Ablauf eines QSOs. aktion(name, *werte) wird für alles gerufen, was das Programm tun soll:
    senden(text), status(text, knopf), call(call), rst_r(rst), name(name), qth(qth), austausch(text),
    loggen(contest?), fertig(grund)."""

    MAX_CQ = 3            # so oft CQ ohne Antwort, dann Schluss (der Operator muss dabei sein)
    MAX_ANRUF = 3

    def __init__(self, bk, werte, aktion, contest=False):
        """werte: Platzhalterwerte (dict) oder eine Funktion, die sie liefert – dann gilt beim Senden immer der
        aktuelle Stand (z. B. der selbst ermittelte RST)."""
        self.bk, self.aktion = bk, aktion
        self.werte_fn = werte if callable(werte) else (lambda: dict(werte))
        self.contest = contest
        self.mein = (self.werte_fn().get("MYCALL") or "").upper()
        self.zustand = "aus"
        self.nach_tx = None
        self.t_zustand = 0.0
        self.woerter = []          # empfangen seit Beginn des Zustands
        self.t_rx = None           # letzter Empfang
        self.alle_rx = []          # alles Empfangene dieses QSOs
        self.runde = 0
        self.call = ""
        self.mein_gehoert = False
        self.rst_r = None
        self.plauder = None        # Plauder-QSO: mehrere Durchgänge, geht auf die Gegenstation ein
        if bk.get("plaudern") and not contest:
            import cwk_plauder
            self.plauder = cwk_plauder.Plauderer(bk, bk.get("sprache", "de"))

    def cq_pause(self):
        """Sekunden, die nach dem eigenen CQ-Ruf gehört wird, bevor der nächste kommt (Einstellungen →
        QSO-Baukasten); gibt gerade jemand, wartet der Ablauf ohnehin."""
        try:
            v = float(self.bk.get("cq_pause_contest" if self.contest else "cq_pause", 8 if self.contest else 10))
        except (TypeError, ValueError):
            v = 8.0 if self.contest else 10.0
        return min(120.0, max(3.0, v))

    # ---------- von außen ----------
    def sprache_neu(self, sprache):
        """Sprache der Texte wechseln, auch mitten im Ablauf (Knopf TEXTE): der nächste Durchgang kommt in der neuen."""
        self.bk["sprache"] = sprache
        if self.plauder is not None:
            self.plauder.sprache_neu(sprache)

    @property
    def aktiv(self):
        return self.zustand != "aus"

    def start(self, call, jetzt):
        self.call = (call or "").upper().strip()
        self.runde = 0
        if self.call:
            self._sende("contest_sp_anruf" if self.contest else "anruf", "warte_antwort", jetzt)
        else:
            self._sende("contest_cq" if self.contest else "cq", "warte_anrufer", jetzt)

    def stop(self, grund="abgebrochen"):
        if self.aktiv:
            self.zustand = "aus"
            self.aktion("fertig", grund)

    def tx_fertig(self, jetzt):
        if self.zustand == "tx":
            self._zustand(self.nach_tx, jetzt)

    def rx(self, text, jetzt):
        if self.zustand in ("aus", "tx"):
            return
        w = [x for x in text.upper().split() if x]
        if not w:
            return
        self.woerter.extend(w)
        self.alle_rx.extend(w)
        self.t_rx = jetzt
        if self.mein and self.mein in w:
            self.mein_gehoert = True
        if self.zustand in ("warte_anrufer", "bestaetigen"):
            c = self._anrufer()
            if c and c != self.call:
                self.call = c
                if self.zustand == "warte_anrufer":
                    self._zustand("bestaetigen", jetzt)
                self.aktion("call", c)

    def weiter(self, jetzt, call=None):
        """Operator drückt Enter bzw. SEMI-QSO: Anrufer übernehmen – oder „der Durchgang der Gegenstation ist
        fertig, weiter“ (wie „Enter sendet“ im Contest), ohne auf das Ende-Erkennen zu warten."""
        if call:
            self.call = call.upper().strip()
        z = self.zustand
        if z in ("bestaetigen", "warte_anrufer") and self.call:
            if self.plauder:
                self._sende_roh(self.plauder.erster(), "warte_rapport", jetzt)
            else:
                self._sende("contest_rapport" if self.contest else "rapport", "warte_rapport", jetzt)
        elif z == "warte_rapport":
            self._auswerten()
            if self.contest:
                self._tu_und_log(jetzt)
            elif self.plauder:
                self._plauder_zweiter(jetzt)
            else:
                self._sende("abschied", "warte_ende", jetzt)
        elif z == "p_warte2":
            self._plauder_dritter(jetzt)
        elif z == "bestaetigen_tu":
            self._tu_und_log(jetzt)
        elif z == "warte_antwort":
            self._auswerten()
            if self.plauder:
                self._plauder_antwort(jetzt)
            else:
                self._sende("contest_sp_rapport" if self.contest else "rapport_antwort",
                            "sp_ende" if self.contest else "warte_abschied", jetzt)
        elif z == "bestaetigen_sp":
            self._sende("contest_sp_rapport", "sp_ende", jetzt)
        elif z == "warte_abschied":
            self._auswerten()
            self._sende("abschied_kurz", "fertig_log", jetzt)
        elif z == "warte_ende":
            self._log_und_ende()

    def _tu_und_log(self, jetzt):
        self.aktion("loggen", True)
        self.bk["nr"] = int(self.bk.get("nr", 1)) + 1
        self.aktion("nummer", self.bk["nr"])
        self._sende("contest_tu", "warte_anrufer", jetzt, neues_qso=True)

    def tick(self, jetzt):
        z, dauer = self.zustand, jetzt - self.t_zustand
        ruhe = jetzt - self.t_rx if self.t_rx is not None else dauer
        if z == "warte_anrufer":
            if dauer > self.cq_pause() and ruhe > 1.5:
                self._nochmal_cq(jetzt)
        elif z == "bestaetigen":
            if dauer > 15.0:
                self.aktion("call", "")
                self.call = ""
                self._nochmal_cq(jetzt)
        elif z == "warte_rapport":
            if self._ende(ruhe, min_woerter=2 if self.contest else 4):
                self._auswerten()
                if self.contest:
                    self._zustand("bestaetigen_tu", jetzt)
                elif self.plauder:
                    self._plauder_zweiter(jetzt)
                else:
                    self._sende("abschied", "warte_ende", jetzt)
            elif dauer > (20.0 if self.contest else 60.0):
                if self.contest:
                    self._zustand("bestaetigen_tu", jetzt)
                    self.aktion("status", "Kein Rapport gehört – Enter: trotzdem TU und loggen, F6: AGN?",
                                "TU + LOGGEN ⏎")
                else:
                    self.stop("keine Antwort auf den Rapport")
        elif z == "warte_ende":
            if self._ende(ruhe, min_woerter=2) or dauer > 20.0:
                self._log_und_ende()
        elif z == "warte_antwort":
            if self.mein_gehoert and self._ende(ruhe, min_woerter=2 if self.contest else 4):
                self._auswerten()
                if self.contest:
                    self._zustand("bestaetigen_sp", jetzt)
                elif self.plauder:
                    self._plauder_antwort(jetzt)
                else:
                    self._sende("rapport_antwort", "warte_abschied", jetzt)
            elif dauer > 15.0 and ruhe > 2.0:
                self.runde += 1
                if self.runde >= self.MAX_ANRUF:
                    self.stop("%s hat nicht geantwortet" % self.call)
                else:
                    self._sende("contest_sp_anruf" if self.contest else "anruf", "warte_antwort", jetzt)
        elif z == "warte_abschied":
            if self._ende(ruhe, min_woerter=3) or dauer > 60.0:
                self._auswerten()
                self._sende("abschied_kurz", "fertig_log", jetzt)
        elif z == "p_warte2":
            if self._ende(ruhe, min_woerter=4) or dauer > 90.0:
                self._plauder_dritter(jetzt)
        elif z == "fertig_log":
            self._log_und_ende()
        elif z == "sp_ende":
            self.aktion("loggen", True)
            self.bk["nr"] = int(self.bk.get("nr", 1)) + 1
            self.aktion("nummer", self.bk["nr"])
            self.zustand = "aus"
            self.aktion("fertig", "QSO mit %s geloggt" % self.call)

    # ---------- intern ----------
    def _zustand(self, z, jetzt):
        self.zustand, self.t_zustand = z, jetzt
        self.woerter, self.t_rx = [], None
        knopf = {"warte_anrufer": "SEMI: hört …", "bestaetigen": "%s ANTWORTEN ⏎" % (self.call or "?"),
                 "warte_rapport": "SEMI: hört …", "bestaetigen_tu": "TU + LOGGEN ⏎", "warte_ende": "SEMI: hört …",
                 "warte_antwort": "SEMI: hört …", "warte_abschied": "SEMI: hört …", "p_warte2": "SEMI: hört …",
                 "bestaetigen_sp": "RAPPORT SENDEN ⏎"}.get(z)
        meldung = {"warte_anrufer": "SEMI-QSO: CQ gerufen (%d/%d) – hört, ob jemand antwortet." % (self.runde + 1, self.MAX_CQ),
                   "bestaetigen": "%s ruft – Enter oder SEMI-QSO: antworten (Rufzeichen vorher prüfen)." % (self.call or "?"),
                   "warte_rapport": "SEMI-QSO: wartet auf den Durchgang von %s." % self.call,
                   "bestaetigen_tu": "Rapport von %s da – Enter: TU senden und loggen." % self.call,
                   "warte_ende": "SEMI-QSO: verabschiedet – wartet auf den letzten Durchgang.",
                   "warte_antwort": "SEMI-QSO: %s angerufen (%d/%d) – wartet auf Antwort." % (self.call, self.runde + 1, self.MAX_ANRUF),
                   "warte_abschied": "SEMI-QSO: Rapport gegeben – wartet auf die Verabschiedung von %s." % self.call,
                   "p_warte2": "SEMI-QSO: Station vorgestellt – wartet auf den Durchgang von %s." % self.call,
                   "bestaetigen_sp": "%s hat geantwortet – Enter: Rapport und Nummer senden." % self.call}.get(z)
        if knopf or meldung:
            self.aktion("status", meldung or "", knopf or "")

    def _sende(self, art, danach, jetzt, neues_qso=False):
        w = dict(self.werte_fn())
        w["CALL"] = self.call
        t = text(self.bk, art, w)
        fehlt = fehlende(t)
        if fehlt:
            self.stop("im Text fehlt noch: %s (Einstellungen → Station / QSO-Baukasten)" % ", ".join(fehlt))
            return
        if neues_qso:
            self.call, self.mein_gehoert, self.rst_r, self.alle_rx, self.runde = "", False, None, [], 0
        self.zustand, self.nach_tx, self.t_zustand = "tx", danach, jetzt
        self.aktion("status", "SEMI-QSO sendet: %s" % t, "SEMI: sendet …")
        self.aktion("senden", t)

    def _sende_roh(self, roh, danach, jetzt):
        """Wie _sende, aber mit einem fertig gebauten Text (Plauder-QSO), in den nur noch die Werte kommen."""
        w = dict(self.werte_fn())
        w["CALL"] = self.call
        t = einsetzen(self.bk, roh, w)
        fehlt = fehlende(t)
        if fehlt:
            self.stop("im Text fehlt noch: %s (Einstellungen → Station / QSO-Baukasten)" % ", ".join(fehlt))
            return
        self.zustand, self.nach_tx, self.t_zustand = "tx", danach, jetzt
        self.aktion("status", "SEMI-QSO sendet: %s" % t, "SEMI: sendet …")
        self.aktion("senden", t)

    # ---------- Plauder-QSO ----------
    def _plauder_name(self):
        return (self.werte_fn().get("NAME") or "").strip().upper()

    def _plauder_qth(self):
        """Das QTH der Station – nur, wenn es zweimal gleich gehört wurde (sonst wird es nicht zurückgegeben)."""
        q = (self.werte_fn().get("QTH") or "").strip().upper()
        return q if q and self.alle_rx.count(q) >= 2 else ""

    def _plauder_km(self):
        try:
            import cwk_cty
            d = cwk_cty.laden().lookup(self.call)
            ich = cwk_cty.grid_to_ll((self.werte_fn().get("MYLOC") or "").strip())
            if not d or not ich:
                return None
            return cwk_cty.dist_az(ich, (d["e"]["lat"], d["e"]["lon"]))[0]
        except Exception:
            return None

    def _plauder_zweiter(self, jetzt):
        """Die Station hat ihren ersten Durchgang gegeben: meine Station vorstellen und nachfragen – oder, wenn sie
        sich schon verabschiedet oder es nichts vorzustellen gibt, gleich die Verabschiedung."""
        p = self.plauder
        p.hoeren(self.woerter)
        roh = "" if p.info.get("abschied") else p.zweiter(self._plauder_name(), self._plauder_qth(), self._plauder_km())
        if roh:
            self._sende_roh(roh, "p_warte2", jetzt)
        else:
            self._sende_roh(p.dritter(self._plauder_name()), "warte_ende", jetzt)

    def _plauder_dritter(self, jetzt):
        self._auswerten()
        self.plauder.hoeren(self.woerter)
        self._sende_roh(self.plauder.dritter(self._plauder_name()), "warte_ende", jetzt)

    def _plauder_antwort(self, jetzt):
        """Ich habe angerufen, die Station hat ihren Durchgang gegeben: mein Durchgang mit allem und der Gegenfrage."""
        self.plauder.hoeren(self.woerter)
        self._sende_roh(self.plauder.erster(antwort=True), "p_warte2", jetzt)

    def _nochmal_cq(self, jetzt):
        self.runde += 1
        if self.runde >= self.MAX_CQ:
            self.stop("auf %d× CQ hat niemand geantwortet" % self.MAX_CQ)
        else:
            self._sende("contest_cq" if self.contest else "cq", "warte_anrufer", jetzt)

    def _anrufer(self):
        """Wer antwortet auf mein CQ? Das Rufzeichen, das nach meinem CQ am häufigsten kam (nicht meins)."""
        c = _calls(self.woerter, self.mein)
        if not c:
            return ""
        return max(set(c), key=lambda x: (c.count(x), -c.index(x)))

    def _ende(self, ruhe, min_woerter):
        """Ist der Durchgang der Gegenstation zu Ende? Endet mit K, KN, BK, SK … und kurz Ruhe – oder lange Ruhe."""
        w = self.woerter
        if len(w) < min_woerter or self.t_rx is None:
            return False
        if w[-1] in ENDE_WOERTER and ruhe > 1.0:
            return True
        if self.contest:
            import cwk_text
            # Contest: Rapport und danach Nummer bzw. Bundesstaat – dann ist der Austausch komplett
            for i, x in enumerate(w[:-1]):
                if cwk_text._RAPPORT_RE.fullmatch(x) and ruhe > 0.8:
                    return True
            if cwk_text._RAPPORT_RE.fullmatch(w[-1]):
                # Rapport da, Nummer bzw. Staat noch nicht: DeepCW liefert das nächste Wort oft erst 2–3 s später –
                # nicht schon vorher den eigenen Austausch senden (sonst fehlt ihre Nummer, und es braucht „NR?“)
                return ruhe > 4.5
        return ruhe > 3.0

    def _auswerten(self):
        """Rapport, Name, QTH (bzw. im Contest den Austausch) aus dem Durchgang der Gegenstation."""
        w = self.woerter
        import cwk_text
        r = cwk_text.rapport_an_mich(" ".join(w), self.mein)
        if not r and self.contest:
            for x in w:
                if cwk_text._RAPPORT_RE.fullmatch(x):
                    r = cwk_text._rapport(x)
                    break
        if r:
            self.rst_r = r
            self.aktion("rst_r", r)
        if self.contest:
            # Austausch nach dem Rapport: laufende Nummer (DX) oder Bundesstaat/Provinz (W/VE, XE)
            # (nur was zur Station passt: Staat/Provinz der ARRL-Liste bei USA/Kanada/Mexiko, sonst eine Nummer)
            art = cwk_text.contest_art(self.call)
            for i, x in enumerate(w):
                if cwk_text._RAPPORT_RE.fullmatch(x) and i + 1 < len(w):
                    n = w[i + 1]
                    if n in ENDE_WOERTER or n in ("TU",):
                        continue
                    wert = cwk_text.austausch_wert(n, True, art)
                    if wert:
                        self.aktion("austausch", wert)
                        break
            return
        for schluessel, aktion in (("NAME", "name"), ("OP", "name"), ("QTH", "qth")):
            for i, x in enumerate(w):
                if x == schluessel:
                    j = i + 1
                    while j < len(w) and w[j] in ("IS", "HR", "IST", "MEIN", "MY", "="):
                        j += 1
                    if j < len(w) and re.fullmatch(r"[A-ZÄÖÜ]{2,}", w[j]) and w[j] not in ENDE_WOERTER:
                        self.aktion(aktion, w[j].capitalize())
                        break
        for i, x in enumerate(w[:-2]):                    # „MEIN NAME IST HANS“
            if x == "NAME" and w[i + 1] == "IST" and re.fullmatch(r"[A-ZÄÖÜ]{2,}", w[i + 2]):
                self.aktion("name", w[i + 2].capitalize())

    def _log_und_ende(self):
        sicher = self.mein_gehoert and bool(self.call) and self.call in self.alle_rx + [self.call] \
            and self.rst_r is not None
        self.zustand = "aus"
        if sicher:
            self.aktion("loggen", False)
            self.aktion("fertig", "QSO mit %s fertig und ins Logbuch eingetragen" % self.call)
        else:
            fehlt = [t for t, ok in (("dein Rufzeichen", self.mein_gehoert), ("ein Rapport", self.rst_r is not None))
                     if not ok]
            self.aktion("fertig", "QSO mit %s fertig – nicht geloggt, weil %s nicht sicher gehört wurde. "
                                  "Bitte prüfen und LOGGEN drücken." % (self.call, " und ".join(fehlt)))
