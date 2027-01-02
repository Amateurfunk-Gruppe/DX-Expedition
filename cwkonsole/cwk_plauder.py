# -*- coding: utf-8 -*-
"""Plauder-QSO für SEMI-QSO: ein kleines QSO in mehreren Durchgängen statt eines langen.

lesen()        holt aus dem Durchgang der Gegenstation, was sie über sich gesagt hat (Funkgerät, Antenne, Leistung,
               Wetter), was sie gefragt hat und ob sie sich schon verabschiedet.
durchgang2()   Dank für den Rapport, die eigene Station, Antworten auf Fragen, Gegenfrage.
durchgang3()   ein paar Worte zu dem, was die Station erzählt hat, dann die Verabschiedung.

Übernommen wird nur, was sicher erkannt ist (bekannte Gerätenamen, Antennenarten, Wetterwörter) – ein verstümmelt
gelesenes Wort wird nicht zurückgegeben. Die Wendungen wechseln, damit nicht jedes QSO gleich klingt."""
import random
import re

# ---------------------------------------------------------------------------
# Lesen
# ---------------------------------------------------------------------------
_RIG_WORT = {"RIG", "TRX", "TCVR", "XCVR", "RUNNING", "RUN", "GERAET", "FUNKGERAET", "STATION", "STN", "TRANSCEIVER"}
_ANT_WORT = {"ANT", "ANTENNA", "ANTENNE", "ANTENNEN"}
_WX_WORT = {"WX", "WETTER", "WEATHER"}
_PWR_WORT = {"PWR", "POWER", "LEISTUNG", "RUNNING", "RUN"}
_RIG = re.compile(r"(IC\d{3,4}[A-Z]{0,3}|FT(DX)?\d{2,4}[A-Z]{0,3}|TS\d{2,4}[A-Z]{0,2}|K[234]S?|KX[123]|FLEX\d{4}|G90|X6[12]00|"
                  r"FX4[A-Z]{0,2}|QCX|QMX|SUNSDR\w{0,4}|TRUSDX|USDX|ELECRAFT|ICOM|YAESU|KENWOOD|XIEGU|HOMEBREW|HOMEMADE|"
                  r"EIGENBAU|SELBSTBAU)")
_RIG_VORSATZ = {"IC", "FT", "FTDX", "TS", "FLEX"}
_ANT_ART = {"DIPOLE", "DIPOL", "YAGI", "BEAM", "VERTICAL", "VERTIKAL", "VERT", "GP", "GROUNDPLANE", "LOOP", "DELTA", "QUAD",
            "HEXBEAM", "HEX", "EFHW", "ENDFED", "LW", "LONGWIRE", "LANGDRAHT", "WINDOM", "FD4", "ZEPP", "G5RV", "MAGLOOP",
            "MOXON", "SPIDERBEAM", "LOGPER", "LPDA", "INVV", "WIRE", "DRAHT", "WHIP"}
_ELEMENTE = re.compile(r"(\d)(EL|ELE|ELS|ELEMENT|ELEMENTS|ELEMENTE)")
_EL_WORT = {"EL", "ELE", "ELS", "ELEMENT", "ELEMENTS", "ELEMENTE"}
_WATT = re.compile(r"(\d{1,4})(W|WATT|WATTS|WTTS|WTS)")
_WATT_WORT = {"W", "WATT", "WATTS", "WTTS", "WTS"}
_KALT = {"SNOW", "SNOWY", "SNOWING", "SCHNEE", "COLD", "KALT", "FROST", "FROSTY", "ICE", "EIS", "FREEZING"}
_SONNE = {"SUNNY", "SUN", "SONNIG", "SONNE", "WARM", "HOT", "HEISS", "FINE", "NICE", "SCHOEN", "CLEAR", "KLAR"}
_REGEN = {"RAIN", "RAINY", "RAINING", "REGEN", "WET", "NASS", "STORMY", "STORM", "STURM", "FOG", "FOGGY", "NEBEL"}
_WX_ART = _KALT | _SONNE | _REGEN | {"CLOUDY", "CLDY", "CLOUDS", "BEWOELKT", "WOLKIG", "WINDY", "WIND", "WINDIG", "OVERCAST"}
_GRAD = re.compile(r"(-?\d{1,2})(C|GRAD|DEG|DEGS)")
_GRAD_WORT = {"C", "GRAD", "DEG", "DEGS"}
_FRAGE = {"rig": {"RIG", "TRX", "GERAET", "FUNKGERAET", "STN", "STATION"}, "ant": {"ANT", "ANTENNE", "ANTENNA"},
          "wx": {"WX", "WETTER", "WEATHER"}, "name": {"NAME", "OP"}, "qth": {"QTH"},
          "pwr": {"PWR", "LEISTUNG", "POWER"}, "loc": {"LOC", "LOCATOR"}}
_ABSCHIED = {"73", "SK", "<SK>", "VA", "<VA>", "CUAGN", "CUL", "AWDH", "AWDS", "TSCHUESS", "GB"}
_ENDE = {"K", "KN", "<KN>", "BK", "SK", "<SK>", "AR", "<AR>", "+", "="}


def _glatt(w):
    """Wort ohne Bindestriche und Punkte. Ein Wort mit einem nicht gelesenen Zeichen („*“) zählt gar nicht."""
    return "*" if "*" in w else re.sub(r"[^A-Z0-9?]", "", w.upper())


def lesen(woerter, info=None):
    """Den Durchgang der Gegenstation auswerten. info (dict) wird ergänzt und zurückgegeben:
    rig, ant, pwr (Watt, Zahl), qrp (bool), wx (Liste Wörter), temp (Zahl), fragen (set), abschied (bool), n (Wörter)."""
    info = info if info is not None else {}
    info.setdefault("fragen", set())
    roh = [x.upper() for x in woerter if x]
    w = [_glatt(x) for x in roh]
    info["n"] = info.get("n", 0) + len(w)
    info["n_letzter"] = len(w)

    def nach(i, weite):
        """Die Wörter nach Stelle i bis zum nächsten Abschnitt (höchstens weite Stück), ohne Fragezeichen."""
        aus = []
        for x in w[i + 1:i + 1 + weite]:
            if x in _ENDE or (aus and (x in _ANT_WORT or x in _WX_WORT or x in _RIG_WORT or x in ("NAME", "QTH", "OP"))):
                break
            aus.append(x.replace("?", ""))
        return aus

    for i, x in enumerate(w):
        kern = x.replace("?", "")
        # ---- Fragen ----
        for was, namen in _FRAGE.items():
            if kern in namen and (x.endswith("?") or any(y.endswith("?") for y in w[i + 1:i + 3])):
                info["fragen"].add(was)
        # ---- Funkgerät ----
        if kern in _RIG_WORT and "rig" not in info:
            n = nach(i, 6)
            for j, y in enumerate(n):
                for kandidat in ((y + n[j + 1]) if y in _RIG_VORSATZ and j + 1 < len(n) else "", y):
                    if kandidat and _RIG.fullmatch(kandidat):
                        info["rig"] = kandidat
                        break
                if "rig" in info:
                    break
        # ---- Leistung ----
        if "pwr" not in info:
            m = _WATT.fullmatch(kern)
            zahl = None
            if m:
                zahl = int(m.group(1))
            elif kern.isdigit() and i + 1 < len(w) and w[i + 1].replace("?", "") in _WATT_WORT:
                zahl = int(kern)
            elif kern in _PWR_WORT and i + 1 < len(w) and w[i + 1].isdigit() and (
                    kern in ("PWR", "POWER", "LEISTUNG") or (i + 2 < len(w) and w[i + 2] in _WATT_WORT)):
                zahl = int(w[i + 1])
            if zahl is not None and 1 <= zahl <= 2000:
                info["pwr"] = zahl
        if kern == "QRP":
            info["qrp"] = True
        # ---- Antenne ----
        if kern in _ANT_WORT and "ant" not in info:
            n = nach(i, 8)
            el, art = "", ""
            for j, y in enumerate(n):
                m = _ELEMENTE.fullmatch(y)
                if m and not el:
                    el = m.group(1) + "EL"
                elif y.isdigit() and len(y) == 1 and j + 1 < len(n) and n[j + 1] in _EL_WORT and not el:
                    el = y + "EL"
                elif y in _ANT_ART and not art:
                    art = y
            if el or art:
                info["ant"] = (el + " " + art).strip()
        # ---- Wetter ----
        if kern in _WX_WORT and "wx" not in info:
            n = nach(i, 10)
            worte = [y for y in n if y in _WX_ART]
            temp = None
            for j, y in enumerate(n):
                m = _GRAD.fullmatch(y)
                if m:
                    temp = int(m.group(1))
                elif re.fullmatch(r"-?\d{1,2}", y) and j + 1 < len(n) and n[j + 1] in _GRAD_WORT:
                    temp = int(y)
                else:
                    continue
                if j > 0 and n[j - 1] == "MINUS" and temp > 0:
                    temp = -temp
                break
            if worte or temp is not None:
                info["wx"] = worte
                if temp is not None:
                    info["temp"] = temp
        if kern in _ABSCHIED:
            info["abschied"] = True
    # was sie gesagt hat, hat sie nicht gefragt („RIG IC7300 ANT?“ fragt nur nach der Antenne)
    for was in ("rig", "ant", "wx", "pwr"):
        if was in info and was in info["fragen"] and not any(
                x.replace("?", "") in _FRAGE[was] and x.endswith("?") for x in w):
            info["fragen"].discard(was)
    return info


# ---------------------------------------------------------------------------
# Wendungen
# ---------------------------------------------------------------------------
WENDUNG = {
    "en": {
        "dank": ["TNX FER RPRT", "MNI TNX FER RPRT", "TNX FER FB RPRT"],
        "dank_name": ["TNX FER RPRT DR {NAME}", "MNI TNX FER RPRT {NAME}", "TNX {NAME} FER FB RPRT"],
        "freut": ["NICE TO MEET U", "GLD TO MEET U", "PSED TO MEET U"],
        "qth": ["OK UR QTH {QTH}", "UR QTH {QTH} CPI FB"],
        "dx": ["FB DX", "NICE DX"],
        "frage_stn": ["PSE UR RIG ES ANT?", "HW ABT UR RIG ES ANT?", "WOT RIG ES ANT U USING?"],
        "frage_rig": ["PSE UR RIG?", "WOT RIG U USING?"],
        "frage_ant": ["PSE UR ANT?", "WOT ANT U USING?"],
        "frage_wx": ["HW IS UR WX?", "HW WX UR SIDE?"],
        "gleich": ["SAME RIG HR", "UR {RIG} SAME AS MINE"],
        "rig": ["FB RIG UR {RIG}", "NICE RIG UR {RIG}", "UR {RIG} IS FB RIG"],
        "ant": ["UR {ANT} DOING FB JOB", "FB ANT UR {ANT}", "UR {ANT} WORKS FB"],
        "rig_ant": ["UR {RIG} ES {ANT} DOING FB JOB", "FB STN UR {RIG} ES {ANT}"],
        "qrp": ["FB SIG WID {PWR}W", "UR {PWR}W DOING FB"],
        "qrp0": ["FB QRP SIG"],
        "kalt": ["STAY WARM", "KEEP WARM"],
        "sonne": ["ENJOY THE SUN", "NICE WX UR SIDE"],
        "regen": ["HPE BETTER WX SOON"],
        "wx_ok": ["OK UR WX"],
        "info_ok": ["OK ON UR INFO", "ALL CPI FB", "SOLID CPY"],
        "also": ["OK DR {NAME}", "WELL {NAME}", "SO {NAME}"],
        "name": "NAME {MYNAME}", "qth_mein": "QTH {MYQTH}", "loc": "LOC {MYLOC}",
    },
    "de": {
        "dank": ["DANKE FUER DEN RAPPORT", "VIELEN DANK FUER DEN RAPPORT", "BESTEN DANK FUER DEN RAPPORT"],
        "dank_name": ["DANKE FUER DEN RAPPORT {NAME}", "VIELEN DANK {NAME} FUER DEN RAPPORT",
                      "BESTEN DANK FUER DEN RAPPORT {NAME}"],
        "freut": ["FREUT MICH SEHR", "SCHOEN DICH ZU TREFFEN", "FREUT MICH DICH ZU HOEREN"],
        "qth": ["DEIN QTH {QTH} IST GUT ANGEKOMMEN", "QTH {QTH} GUT AUFGENOMMEN"],
        "dx": ["SCHOENE WEITE VERBINDUNG"],
        "frage_stn": ["WAS HAST DU FUER EIN GERAET UND WELCHE ANTENNE?", "WIE SIEHT DEINE STATION AUS? GERAET UND ANTENNE?",
                      "WOMIT ARBEITEST DU? GERAET UND ANTENNE?"],
        "frage_rig": ["WAS HAST DU FUER EIN GERAET?", "WOMIT ARBEITEST DU?"],
        "frage_ant": ["WELCHE ANTENNE HAST DU?", "WAS HAST DU FUER EINE ANTENNE?"],
        "frage_wx": ["WIE IST DAS WETTER BEI DIR?", "WIE IST DEIN WETTER?"],
        "gleich": ["GLEICHES GERAET HIER", "DEIN {RIG} HABE ICH AUCH"],
        "rig": ["FEINES GERAET DEIN {RIG}", "DEIN {RIG} IST EIN SCHOENES GERAET", "SCHOENES GERAET DEIN {RIG}"],
        "ant": ["DEINE ANTENNE {ANT} GEHT GUT", "ANTENNE {ANT} MACHT GUTE ARBEIT", "DEINE ANTENNE {ANT} BRINGT DICH GUT HIERHER"],
        "rig_ant": ["{RIG} UND {ANT} GEHEN GUT ZUSAMMEN", "FEINE STATION {RIG} UND {ANT}"],
        "qrp": ["GUTES SIGNAL MIT {PWR} WATT", "DEINE {PWR} WATT KOMMEN GUT AN"],
        "qrp0": ["GUTES QRP SIGNAL"],
        "kalt": ["BLEIB SCHOEN WARM", "HALT DICH WARM"],
        "sonne": ["GENIESS DIE SONNE", "SCHOENES WETTER BEI DIR"],
        "regen": ["HOFFE AUF BESSERES WETTER BEI DIR"],
        "wx_ok": ["DEIN WETTER IST ANGEKOMMEN"],
        "info_ok": ["ALLES GUT AUFGENOMMEN", "ALLES VERSTANDEN"],
        "also": ["ALSO {NAME}", "SO {NAME}", "NUN {NAME}"],
        "name": "NAME {MYNAME}", "qth_mein": "QTH {MYQTH}", "loc": "LOCATOR {MYLOC}",
    },
}
DX_AB_KM = 3000


def _nur_ziffern_buchstaben(t):
    return re.sub(r"[^A-Z0-9]", "", (t or "").upper())


def gleiches_geraet(rig, mein_rig):
    """Hat die Gegenstation dasselbe Funkgerät? Verglichen wird die Typnummer („IC7300“ in „IC-7300 10W“)."""
    a = _nur_ziffern_buchstaben(rig)
    return bool(a) and any(ch.isdigit() for ch in a) and a in _nur_ziffern_buchstaben(mein_rig)


class Plauderer:
    """Baut die Durchgänge eines Plauder-QSOs. bk: Baukasten, t: Texte der Sprache, rng: Zufall (für Tests festlegbar)."""

    def __init__(self, bk, sprache, rng=None):
        self.bk = bk
        self.spr = sprache if sprache in WENDUNG else "en"
        self.t = bk["texte"][self.spr]
        self.rng = rng or random.Random()
        self.info = {"fragen": set()}
        self.beantwortet = set()           # was von meiner Station schon gesagt ist: rig, ant, wx, name, qth, loc
        self.gewuerdigt = set()            # worauf ich schon eingegangen bin
        self.gefragt = set()

    def sprache_neu(self, sprache):
        """Sprache mitten im QSO wechseln: die nächsten Durchgänge kommen in der neuen."""
        self.spr = sprache if sprache in WENDUNG else "en"
        self.t = self.bk["texte"][self.spr]

    def w(self, schluessel):
        """Eine Wendung; {RIG}, {ANT}, {PWR} darin sind die der Gegenstation und werden gleich eingesetzt
        ({NAME}, {QTH}, {CALL} und die eigenen Werte setzt der Baukasten ein)."""
        v = WENDUNG[self.spr][schluessel]
        v = self.rng.choice(v) if isinstance(v, list) else v
        i = self.info
        return v.replace("{RIG}", str(i.get("rig", ""))).replace("{ANT}", str(i.get("ant", ""))).replace(
            "{PWR}", str(i.get("pwr", "")))

    def hoeren(self, woerter):
        lesen(woerter, self.info)
        return self.info

    # ---------- meine Station ----------
    def an(self, k):
        """Ist der Baustein angekreuzt und, bei Funkgerät/Antenne/Wetter, auch ausgefüllt?"""
        return bool(self.bk["bausteine"].get(k)) and (k not in ("rig", "ant", "wx") or bool(str(self.bk.get(k, "")).strip()))

    def hat_station(self):
        return any(self.an(k) for k in ("rig", "ant", "wx"))

    def erster(self, antwort=False):
        """Erster Durchgang (roh, mit Platzhaltern): Gruß, Rapport, Name, QTH, Locator – die Station kommt im zweiten.
        antwort=True: ich habe angerufen und die Station hat schon gegeben – dann gleich alles und die Gegenfrage."""
        teile = [self.t["kopf_antwort" if antwort else "kopf"]]
        for k in ("rst", "name", "qth", "loc") + (("rig", "ant", "wx") if antwort else ()):
            if self.an(k):
                teile.append(self.t[k])
                self.beantwortet.add(k)
        if antwort:
            teile.extend(self._antworten())
            f = self._gegenfrage()
            if f:
                teile.append(f)
        teile.append(self.t["frage_antwort" if antwort else "frage"])
        return " ".join(teile)

    def _antworten(self):
        """Was die Station gefragt hat und noch nicht gesagt ist."""
        aus = []
        for was in ("name", "qth", "loc", "rig", "ant", "wx", "pwr"):
            if was not in self.info["fragen"]:
                continue
            k = "rig" if was == "pwr" else was
            if k in self.beantwortet:
                continue
            if k in ("rig", "ant", "wx"):
                if str(self.bk.get(k, "")).strip():
                    aus.append(self.t[k])
                    self.beantwortet.add(k)
            else:
                aus.append(WENDUNG[self.spr]["qth_mein" if k == "qth" else k])
                self.beantwortet.add(k)
        self.info["fragen"] = set()
        return aus

    def _gegenfrage(self):
        if not self.bk.get("nachfragen", True) or self.info.get("abschied"):
            return ""
        offen = [k for k in ("rig", "ant") if k not in self.info and k not in self.gefragt]
        if len(offen) == 2:
            self.gefragt.update(offen)
            return self.w("frage_stn")
        if offen:
            self.gefragt.add(offen[0])
            return self.w("frage_" + offen[0])
        if "wx" not in self.info and "wx" not in self.gefragt and self.an("wx"):
            self.gefragt.add("wx")
            return self.w("frage_wx")
        return ""

    def zweiter(self, name="", qth_sicher="", km=None):
        """Zweiter Durchgang (roh): Dank, meine Station, Antworten, Gegenfrage. "" = es gibt nichts zu sagen."""
        station = []
        for k in ("rig", "ant", "wx"):
            if self.an(k) and k not in self.beantwortet:
                station.append(self.t[k])
                self.beantwortet.add(k)
        antworten = self._antworten()
        frage = self._gegenfrage()
        if not station and not antworten and not frage:
            return ""
        teile = [self.w("dank_name") if name else self.w("dank")]
        if name and self.rng.random() < 0.6:
            teile.append(self.w("freut"))
        if qth_sicher:
            teile.append(self.w("qth"))
        if km is not None and km >= DX_AB_KM:
            teile.append(self.w("dx"))
        if station:
            teile.append(" ".join(station))
        teile.extend(antworten)
        if frage:
            teile.append(frage)
        return "R {CALL} DE {MYCALL} = " + " = ".join(teile) + " = {CALL} DE {MYCALL} KN"

    def wuerdigen(self):
        """Ein paar Worte zu dem, was die Station über sich gesagt hat (jedes nur einmal)."""
        i, aus = self.info, []
        rig = i.get("rig") if "rig" not in self.gewuerdigt else None
        ant = i.get("ant") if "ant" not in self.gewuerdigt else None
        if rig and gleiches_geraet(rig, self.bk.get("rig", "")):
            aus.append(self.w("gleich"))
            rig = None
            self.gewuerdigt.add("rig")
        if rig and ant:
            aus.append(self.w("rig_ant"))
        elif rig:
            aus.append(self.w("rig"))
        elif ant:
            aus.append(self.w("ant"))
        if rig:
            self.gewuerdigt.add("rig")
        if ant:
            self.gewuerdigt.add("ant")
        if "pwr" not in self.gewuerdigt:
            if i.get("pwr") is not None and i["pwr"] <= 10:
                aus.append(self.w("qrp"))
                self.gewuerdigt.add("pwr")
            elif i.get("qrp") and i.get("pwr") is None:
                aus.append(self.w("qrp0"))
                self.gewuerdigt.add("pwr")
        if "wx" in i and "wx" not in self.gewuerdigt:
            worte, temp = set(i.get("wx") or []), i.get("temp")
            if worte & _KALT or (temp is not None and temp <= 3):
                aus.append(self.w("kalt"))
            elif worte & _REGEN:
                aus.append(self.w("regen"))
            elif worte & _SONNE or (temp is not None and temp >= 20):
                aus.append(self.w("sonne"))
            else:
                aus.append(self.w("wx_ok"))
            self.gewuerdigt.add("wx")
        return aus

    def dritter(self, name=""):
        """Letzter Durchgang (roh): auf das Erzählte eingehen, offene Fragen beantworten, dann die Verabschiedung."""
        teile = self._antworten() + self.wuerdigen()
        if not teile and self.info.get("n_letzter", 0) >= 6 and not self.info.get("abschied"):
            teile.append(self.w("info_ok"))
        schluss = self.t["abschied"].strip()
        if schluss.startswith("R "):
            schluss = schluss[2:]
        if name:
            schluss = self.w("also") + " " + schluss
        return "R " + " = ".join(teile + [schluss])
