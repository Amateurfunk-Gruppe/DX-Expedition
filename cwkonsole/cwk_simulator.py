# -*- coding: utf-8 -*-
"""Contest-Simulator: Gegenstationen zum Üben, ohne dass gesendet wird.

Im Übungsbetrieb geht kein Zeichen ans Funkgerät. Was man „sendet“, bekommt stattdessen dieser Simulator – er
spielt die Gegenstationen des ARRL-10-m-Contests und lässt ihre Antworten im Empfang erscheinen:
  - Man ruft selbst CQ: ein Anrufer meldet sich, bekommt Rapport und Nummer, gibt seinen Austausch, nach dem TU
    ruft der nächste an.
  - Man hört zu: nach fünf Sekunden Ruhe ruft eine Station CQ; man ruft sie mit dem eigenen Rufzeichen an und
    tauscht aus.
Stationen aus den USA und Kanada geben Staat bzw. Provinz, alle anderen eine laufende Nummer.

Es läuft nicht immer glatt – wie auf dem Band:
  - Man wird nicht verstanden: die Station gibt nur einen Teil des Rufzeichens zurück („DN9?“), hat es falsch
    („DN9REK 5NN 047“ – erst berichtigen, dann den Rapport geben), hört einen gar nicht (sie ruft wieder CQ),
    antwortet einer anderen Station oder fragt nach der Nummer („NR?“, „AGN“).
  - Man versteht sie nicht: ihr Austausch oder ein Teil des Rufzeichens geht im Schwund oder unter einer anderen
    Station unter. Im Text ist diese Stelle mit „~“ markiert („TU 5NN ~047“, „K1~ABC“): alles vom Zeichen „~“ bis
    zum Wortende kommt gestört an. Auf „NR?“, „AGN“ oder „?“ wiederholt die Station sauber.
Mitten im QSO wartet die Station nicht ewig: nach einigen Sekunden Stille wiederholt sie, was sie zuletzt gab,
nach zwei Wiederholungen gibt sie auf.

Wie auf dem Band gehört dazu:
  - „QRL?“ vor dem ersten CQ (bis zu dreimal, dazwischen hören). Meist bleibt es still – dann ist die Frequenz frei.
    Manchmal kommt „QRL“, „C“ oder „YES“: belegt, also warten und noch einmal fragen. Wer trotzdem CQ ruft, bekommt
    keinen Anrufer, sondern ein „QRL QSY“.
  - Grüße: Auf „73“, „CU 55 XMAS“ und dergleichen grüßt die Station zurück, der Ablauf bleibt heil. Ab und zu grüßt
    sie auch von sich aus. Freunde (Rufzeichen und Name aus der Liste) tauchen in der Übung auf und grüßen mit Namen.
  - Die Station hört einen nicht: zweimal kommt das Rufzeichen falsch zurück, dann ruft sie wieder CQ.
  - Eigene Gebefehler (nur in der Übung, nur wenn eingeschaltet): ab und zu geht das eigene Rufzeichen oder die
    Nummer fehlerhaft hinaus – ein paar Punkte zu viel („DN9REEEH“) oder ein Zeichen knapp daneben. Die Station fragt
    mit dem zurück, was sie gehört hat („DN9REEEH?“), bei der Nummer mit „NR?“.
Drei Stufen: „leicht“ (nichts geht schief), „normal“, „real“ (viel mehr Störungen und Nachfragen).
Die Rufzeichen sind ausgedacht (zufällig zusammengesetzt) – bis auf die Freunde aus der Liste."""

import random
import re

import cwk_contest

# Rufzeichengebiet → mögliche Staaten (USA) bzw. Provinz (Kanada)
_USA = {"1": ["CT", "MA", "ME", "NH", "RI", "VT"], "2": ["NY", "NJ"], "3": ["PA", "MD"],
        "4": ["FL", "GA", "NC", "SC", "VA", "TN", "KY", "AL"], "5": ["TX", "OK", "LA", "AR", "MS", "NM"],
        "6": ["CA"], "7": ["AZ", "WA", "OR", "NV", "UT", "ID", "MT", "WY"], "8": ["OH", "MI", "WV"],
        "9": ["IL", "IN", "WI"], "0": ["MN", "IA", "MO", "KS", "NE", "CO", "ND", "SD"]}
_KANADA = {"VE1": "NS", "VE2": "QC", "VE3": "ON", "VE4": "MB", "VE5": "SK", "VE6": "AB", "VE7": "BC", "VE9": "NB",
           "VA3": "ON", "VA7": "BC"}
_DEUTSCH = ["DL", "DL", "DL", "DK", "DK", "DF", "DJ", "DO", "DB", "DH", "DG", "DM", "DC", "DD"]
_DX = ["G", "M", "F", "I", "IK", "EA", "OK", "OM", "SP", "PA", "ON", "OZ", "SM", "LA", "OH", "HB9",
       "OE", "S5", "9A", "YO", "LZ", "UR", "JA", "JH", "PY", "LU", "CX", "ZS", "VK", "ZL", "EA8", "CT"]
_BUCHSTABEN = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
_RAPPORT = re.compile(r"\b(5NN|599|5N9|59N)\b")
# Grußwörter – wer so etwas gibt, will kein QSO-Stück senden, sondern grüßen
_GRUSS = frozenset(("73", "55", "88", "CU", "CUL", "CUAGN", "GL", "GB", "GN", "XMAS", "HNY", "MRI", "MERRY", "HAPPY",
                    "FROHE", "FROHES", "WEIHNACHTEN", "FEST", "RUTSCH", "AWDH", "BCNU", "CIAO", "SERVUS"))
_BELEGT = ("QRL", "QRL", "C", "YES", "QRL QSY")          # so antwortet, wer auf der Frequenz schon arbeitet
_NUMMER = re.compile(r"[0-9TNA]{1,4}")                    # eine laufende Nummer, auch gekürzt (T = 0, N = 9, A = 1)
_UMLAUT = {"Ä": "AE", "Ö": "OE", "Ü": "UE", "ß": "SS"}


def schlicht(name):
    """Name so, wie er gegeben wird: groß, ohne Umlaute, nur Buchstaben."""
    t = (name or "").strip().upper()
    for a, b in _UMLAUT.items():
        t = t.replace(a, b).replace(a.lower(), b)
    return "".join(c for c in t.split()[0] if c.isalpha()) if t.split() else ""


def freunde_lesen(text):
    """Liste der Freunde aus Zeilen „RUFZEICHEN Name“ (Kommentare mit # und leere Zeilen zählen nicht)."""
    aus = []
    for zeile in (text or "").splitlines():
        zeile = zeile.split("#", 1)[0].strip()
        if not zeile:
            continue
        teile = zeile.replace(",", " ").replace(";", " ").split()
        call = teile[0].upper()
        if 3 <= len(call) <= 10 and any(c.isdigit() for c in call) and any(c.isalpha() for c in call):
            aus.append((call, schlicht(" ".join(teile[1:]))))
    return aus


class Station:
    def __init__(self, call, austausch, pegel=7000, name="", freund=False):
        self.call = call
        self.austausch = austausch          # „CT“, „ON“ oder „047“
        self.pegel = pegel                  # wie stark sie ankommt (Tonpegel; 2000 ≈ S5 … 9000 ≈ S9+20)
        self.name = name                    # Vorname (nur bei Freunden aus der Liste)
        self.freund = freund

    def __repr__(self):
        return "%s/%s" % (self.call, self.austausch)


MARKE = "~"                              # ab hier bis zum Wortende kommt das Wort gestört an
# ein Buchstabe, knapp daneben gehört (ein Punkt oder Strich anders)
_NEBEN = {"A": "N", "B": "D", "C": "K", "D": "B", "E": "I", "F": "L", "G": "W", "H": "S", "I": "E", "J": "W", "K": "C",
          "L": "F", "M": "N", "N": "M", "O": "M", "P": "J", "Q": "Y", "R": "L", "S": "H", "T": "E", "U": "V", "V": "U",
          "W": "G", "X": "P", "Y": "Q", "Z": "G"}
_FRAGE = frozenset(("NR?", "QTH?", "AGN", "AGN?", "?", "QRZ?", "CALL?", "RPT", "RPT?"))


def klar(text):
    """Was die Station eigentlich gibt (ohne die Marken für gestörte Stellen)."""
    return (text or "").replace(MARKE, "")


def als_text(text, z):
    """Ohne Ton (kein Empfang über die Soundkarte): an jeder gestörten Stelle kommt ein Zeichen nicht an – „0?7“."""
    aus = []
    for wort in (text or "").split():
        if MARKE in wort:
            vor, nach = wort.split(MARKE, 1)
            if nach:
                i = z.randrange(len(nach))
                nach = nach[:i] + "?" + nach[i + 1:]
            wort = vor + nach
        aus.append(wort)
    return " ".join(aus)


class Simulator:
    """Zustände: None (Ruhe), "anrufer" (jemand hat auf mein CQ geantwortet), "anrufer_nr" (er hat meine Nummer nicht
    verstanden und fragt nach), "rapport" (er hat mir seinen Austausch gegeben, wartet auf TU), "fremd_cq" (eine
    Station ruft CQ), "fremd_falsch" (sie hat mir Rapport gegeben, aber mein Rufzeichen falsch), "fremd_rapport"
    (sie hat mir Rapport gegeben und wartet auf meinen), "fremd_nr" (sie hat meine Nummer nicht verstanden)."""

    PAUSE_S = 5.0          # so lange Ruhe: eine Station ruft CQ TEST
    WARTEN_S = 10.0        # mitten im QSO so lange nichts von mir: die Station wiederholt
    QRL_RUHE_S = 12.0      # nach „QRL?“ so lange kein fremdes CQ: Zeit zum Hören, Nachfragen und für das eigene CQ
    # Wie oft etwas schiefgeht (Stufe „normal“); jede Störung höchstens einmal je Station
    P_TEILRUF = 0.15       # auf meinen Anruf kommt nur ein Teil meines Rufzeichens zurück („DN9?“)
    P_LUECKE = 0.06        # mein Rufzeichen kommt mit einer Lücke zurück („DN9R?H“)
    P_TAUB = 0.10          # sie hat mich nicht gehört und ruft wieder CQ
    P_ANDERER = 0.08       # sie antwortet einer anderen Station
    P_FALSCH = 0.12        # sie hat mein Rufzeichen falsch
    P_ABBRUCH = 0.15       # … und bleibt dabei: zweimal falsch, dann ruft sie wieder CQ (Anteil an „falsch“)
    P_NACHFRAGE = 0.15     # sie hat meine Nummer nicht verstanden („NR?“, „AGN“)
    P_SCHWUND = 0.20       # ihr Austausch geht unter
    P_SCHWUND2 = 0.0       # … und die erste Wiederholung auch (Anteil an „Schwund“)
    P_RUF_SCHWUND = 0.15   # ein Teil des Rufzeichens eines Anrufers geht unter
    P_BELEGT = 0.20        # auf „QRL?“ kommt „belegt“
    P_GRUSS = 0.06         # die Station grüßt von sich aus („TU 73 K1ABC“)
    P_GEBEFEHLER = 0.0     # das eigene Rufzeichen oder die Nummer geht fehlerhaft hinaus (nur wenn eingeschaltet)
    P_DEUTSCH = 0.35       # Anteil deutscher Stationen
    P_FREUND = 0.30        # ein Freund aus der Liste tritt auf (solange noch nicht gearbeitet)
    # Stufe „real“: wie an einem vollen Contest-Wochenende
    REAL = {"P_TEILRUF": 0.18, "P_LUECKE": 0.15, "P_TAUB": 0.14, "P_ANDERER": 0.10, "P_FALSCH": 0.24, "P_ABBRUCH": 0.35,
            "P_NACHFRAGE": 0.28, "P_SCHWUND": 0.38, "P_SCHWUND2": 0.30, "P_RUF_SCHWUND": 0.32, "P_BELEGT": 0.30,
            "P_GRUSS": 0.10}
    GEBEFEHLER = {"normal": 0.05, "real": 0.10}          # wenn eingeschaltet: Anteil der Aussendungen mit Fehler

    def __init__(self, mein, stufe="normal", samen=None, name="", freunde=(), gebefehler=False):
        self.mein = (mein or "").upper()
        self.stufe = stufe                  # "leicht": nichts geht schief; "normal"; "real": viel mehr Störungen
        self.name = schlicht(name)          # mein Vorname – Freunde grüßen damit
        self.freunde = [(c, n) for c, n in freunde if c != self.mein]
        self.stufe_setzen(stufe, gebefehler)
        self.z = random.Random(samen)
        self.zustand = None
        self.station = None
        self.gearbeitet = {}                # Rufzeichen → Austausch (was richtig gewesen wäre)
        self.verdorben = {}                 # Rufzeichen → warum das QSO nicht zählt
        self.geloggt = []                   # (Rufzeichen, eingetragener Austausch, richtig?)
        self.fertig = 0                     # zu Ende geführte QSOs
        self.naechstes_cq = self.PAUSE_S    # s bis zum nächsten fremden CQ, wenn Ruhe ist
        self.ruhe_seit = 0.0
        self.hinweis = None                 # kurzer Tipp nach einer Aussendung, die an dieser Stelle nicht passt
        self.letzte = None                  # Station des gerade beendeten QSOs – gibt auf Nachfrage noch einmal
        self.zuletzt_gegeben = None         # was die Station im laufenden QSO zuletzt gab (zum Wiederholen)
        self.falsch_call = None             # so hat die Station mein Rufzeichen verstanden
        self._wiederholt = 0
        self._war = set()                   # Störungen, die es mit dieser Station schon gab
        self.stoerungen = {}                # Rufzeichen → was in diesem QSO schiefging (für das Übungslog)
        self.ereignisse = []                # fürs Übungslog: Wertungen, Tipps, verlorene QSOs – das Programm holt sie ab
        self.info = None                    # kurzer Hinweis ohne Wertung (QRL?, Gebefehler) – kein Eintrag als Tipp
        self.qrl = 0                        # so oft „QRL?“ gefragt, ohne dass jemand antwortete
        self.qrl_gefragt = False            # in dieser Übung schon einmal „QRL?“ gefragt
        self.belegt = 0.0                   # s, die die Frequenz noch belegt ist (nach einer Antwort auf „QRL?“)
        self._belegt_war = False            # „belegt“ kommt je freier Frequenz höchstens einmal
        self._cq_tipp = False               # der Hinweis „erst QRL?“ kam schon
        self._stationen = 0                 # so viele Stationen sind schon aufgetreten
        self._freund_war = set()            # Freunde, die schon einmal aufgetreten sind
        self._gegruesst = None              # Rufzeichen der Station, die schon zurückgegrüßt hat
        self.vorige = None                  # Station des letzten zu Ende geführten QSOs (für den Gruß danach)
        self._geb_ruhe = 0                  # so viele Aussendungen bleiben nach einem Gebefehler sauber
        self._geb = None                    # eben eingebauter Gebefehler: ("ruf" | "nr", was hinausging)
        self._falsch_n = 0                  # so oft kam mein Rufzeichen in diesem QSO schon falsch zurück
        self._abbruch = False               # diese Station bekommt mein Rufzeichen nicht mehr richtig

    def stufe_setzen(self, stufe, gebefehler=False):
        """Stufe wählen (auch mitten in der Übung): „leicht“, „normal“ oder „real“; dazu, ob ab und zu ein eigener
        Gebefehler eingebaut wird."""
        for k in [n for n in vars(self) if n.startswith("P_")]:
            delattr(self, k)                               # zurück auf die Vorgaben der Stufe „normal“
        self.stufe = stufe if stufe in ("leicht", "normal", "real") else "normal"
        if self.stufe == "real":
            for k, v in self.REAL.items():
                setattr(self, k, v)
        self.P_GEBEFEHLER = self.GEBEFEHLER.get(self.stufe, 0.0) if gebefehler else 0.0

    # ---- Stationen ---------------------------------------------------------------------------------------
    def _austausch_fuer(self, call):
        """Austausch zu einem gegebenen Rufzeichen (Freunde aus der Liste): USA Staat, Kanada Provinz, sonst Nummer."""
        m = re.match(r"(?:[KWN]|A[A-L])[A-Z]?([0-9])", call)
        if m:
            return cwk_contest.uebung_austausch(call, self.z, self.z.choice(_USA[m.group(1)]))
        if call[:2] in ("VE", "VA", "VO", "VY"):
            return cwk_contest.uebung_austausch(call, self.z, _KANADA.get(call[:3], "ON"))
        return cwk_contest.uebung_austausch(call, self.z, "%03d" % self.z.randint(1, 380))

    def neue_station(self):
        z = self.z
        # ein Freund aus der Liste: zufällig, spätestens als vierte Station – solange noch nicht gearbeitet
        offen = [(c, n) for c, n in self.freunde if c not in self.gearbeitet]
        if offen and self.stufe is not None:
            c, n = offen[0]
            if z.random() < self.P_FREUND or (self._stationen >= 3 and c not in self._freund_war):
                self._freund_war.add(c)
                return Station(c, self._austausch_fuer(c), name=n, freund=True)
        for _ in range(50):
            art = z.random()
            suffix = "".join(z.choice(_BUCHSTABEN) for _ in range(z.choice((2, 3, 3))))
            if art < self.P_DEUTSCH:
                p = z.choice(_DEUTSCH)
                call = p + z.choice("123456789") + suffix
                aus = "%03d" % z.randint(1, 380)
            elif art < self.P_DEUTSCH + 0.32:
                gebiet = z.choice("1234567890")
                call = z.choice(("K", "W", "N", "K", "W", "AA", "KB", "WA")) + gebiet + suffix
                aus = z.choice(_USA[gebiet])
            elif art < self.P_DEUTSCH + 0.42:
                p = z.choice(list(_KANADA))
                call, aus = p + suffix, _KANADA[p]
            else:
                p = z.choice(_DX)
                call = p + ("" if p[-1].isdigit() else z.choice("123456789")) + suffix
                aus = "%03d" % z.randint(1, 380)
            vorwahl = cwk_contest.uebung_vorwahl()
            if vorwahl and z.random() < 0.3:              # im 9A DX Contest: öfter eine Station aus Kroatien
                call = z.choice(vorwahl) + z.choice("123456789") + suffix[:2]
            aus = cwk_contest.uebung_austausch(call, z, aus)
            if call not in self.gearbeitet and call != self.mein and all(call != c for c, _n in self.freunde):
                return Station(call, aus)
        return Station("K1ABC", "CT")

    def _neu(self, zustand):
        """Eine neue Station tritt auf."""
        self.station = self.neue_station()
        self._stationen += 1
        self.station.pegel = self.z.choice((2000, 3000, 4500, 6000, 7000, 9000))      # nicht jede Station ist gleich stark
        self.letzte, self.zuletzt_gegeben, self.falsch_call = None, None, None
        self._war = set()
        self._falsch_n, self._abbruch = 0, False
        self.zustand = zustand
        return self.station

    def _passiert(self, was, p):
        """Soll diese Störung jetzt eintreten? (Stufe „leicht“: nie; je Station nur einmal.)"""
        if self.stufe == "leicht" or was in self._war or self.z.random() >= p:
            return False
        self._war.add(was)
        return True

    def _schwund(self, text):
        """Der Austausch geht unter (Schwund oder eine andere Station darauf)."""
        return MARKE + text if self._passiert("schwund", self.P_SCHWUND) else text

    def _verhoert(self):
        """Mein Rufzeichen, an einer Stelle knapp daneben verstanden („DN9REH“ → „DN9RES“)."""
        c = self.mein
        stellen = [i for i, x in enumerate(c) if x in _NEBEN and i >= len(c) - 3]
        if not stellen:
            return c + "E"
        i = self.z.choice(stellen)
        return c[:i] + _NEBEN[c[i]] + c[i + 1:]

    def _gibt(self, text, von=0.6, bis=1.3):
        """Die Station gibt (nach kurzer Pause). Gemerkt wird die saubere Fassung – so wiederholt sie auf Nachfrage."""
        self.zuletzt_gegeben = klar(text)
        return [(self.z.uniform(von, bis), text)]

    # ---- Ereignisse ----------------------------------------------------------------------------------------
    def uhr(self, dt):
        """Jede Sekunde aufrufen, solange niemand gibt (dt = vergangene Zeit). In Ruhe ruft nach PAUSE_S eine
        Station CQ; mitten im QSO wiederholt die Station nach WARTEN_S, was sie zuletzt gab.
        Rückgabe: Liste (Verzögerung s, Text)."""
        self.ruhe_seit += dt
        if self.belegt > 0:
            self.belegt = max(0.0, self.belegt - dt)       # das QSO der anderen geht zu Ende, die Frequenz wird frei
            if self.belegt <= 0:
                self.ruhe_seit, self.naechstes_cq = 0.0, self.QRL_RUHE_S       # Zeit, noch einmal „QRL?“ zu fragen
        if self.zustand not in (None, "fremd_cq"):
            if self.ruhe_seit < self.WARTEN_S or not self.zuletzt_gegeben:
                return []
            self.ruhe_seit = 0.0
            self._wiederholt += 1
            if self._wiederholt > 2:                  # sie gibt auf und dreht weiter
                self.ereignisse.append({"art": "verloren", "call": self.station.call if self.station else "",
                                        "grund": "nicht geantwortet – die Station hat nach zwei Wiederholungen aufgegeben",
                                        "stoerung": sorted(self._war)})
                self.zustand, self.station, self.letzte, self.zuletzt_gegeben = None, None, None, None
                self.naechstes_cq = self.PAUSE_S
                return []
            return [(0.0, self.zuletzt_gegeben)]
        if self.ruhe_seit < self.naechstes_cq or self.belegt > 0:
            return []
        self.ruhe_seit = 0.0
        self.naechstes_cq = self.PAUSE_S
        self.qrl = 0                                       # jetzt ruft hier jemand anders: die Frequenz ist weg
        if self.zustand is None or self.z.random() < 0.3:
            self._neu("fremd_cq")
        s = self.station
        return [(0.0, "CQ TEST %s %s" % (s.call, s.call))]

    def gesendet(self, text):
        """Meine Aussendung ist zu Ende. Rückgabe: Liste (Verzögerung s, Text) – was die Gegenstationen antworten.
        Passte die Aussendung nicht, steht der Tipp in self.hinweis und als Ereignis im Übungslog."""
        vor = self.station or self.letzte
        self.info = None
        aus = self._antwort(text)
        self._geb = None
        if self.hinweis:
            self.ereignisse.append({"art": "hinweis", "call": vor.call if vor else "",
                                    "gesendet": " ".join((text or "").upper().split()), "grund": self.hinweis})
        return aus

    def _aehnlich(self, x):
        """Ist x mein Rufzeichen mit einem Gebefehler – ein paar Punkte („E“) zu viel oder ein Zeichen anders?"""
        c = self.mein
        if not c or x == c or len(x) < len(c) or len(x) > len(c) + 4 or not any(ch.isdigit() for ch in x):
            return False
        if len(x) == len(c):
            return sum(a != b for a, b in zip(x, c)) == 1
        i, weg = 0, 0                                      # überzählige „E“ streichen: bleibt mein Rufzeichen?
        for ch in x:
            if i < len(c) and ch == c[i]:
                i += 1
            elif ch == "E":
                weg += 1
            else:
                return False
        return i == len(c) and weg >= 1

    def _mit_luecke(self):
        """Mein Rufzeichen, an einer Stelle nicht verstanden: „DN9R?H“."""
        c = self.mein
        i = self.z.randrange(max(1, len(c) - 3), len(c))
        return c[:i] + "?" + c[i + 1:]

    def _gruss(self, s, gruss):
        """Die Station grüßt zurück – mit dem, was ich gegeben habe; ein Freund mit meinem Namen."""
        teile = ["TU"]
        if getattr(s, "freund", False) and self.name:
            teile.append(self.name)
        teile.extend(list(dict.fromkeys(gruss))[:4] or ["73"])
        self._gegruesst = s.call
        return " ".join(teile)

    def _schluss(self, s, gruss=()):
        """Das letzte Wort der Station, die CQ gerufen hat: „TU K1ABC“ – mit Gruß, wenn ich gegrüßt habe, wenn sie
        ein Freund ist oder ab und zu von sich aus."""
        if gruss:
            return "%s %s" % (self._gruss(s, gruss), s.call)
        if getattr(s, "freund", False):
            return "TU %s%s %s" % (self.name + " " if self.name else "", self.z.choice(("73", "55", "73 CU")), s.call)
        if self.stufe != "leicht" and self.z.random() < self.P_GRUSS:
            return "TU %s %s" % (self.z.choice(("73", "GL", "73 GL")), s.call)
        return "TU %s" % s.call

    def _qrl(self):
        """Ich frage „QRL?“ – ist die Frequenz frei?"""
        z = self.z
        self.qrl_gefragt = True
        if self.zustand == "fremd_cq" and self.station:
            self.ruhe_seit = 0.0
            self.info = "Belegt – hier ruft %s CQ. Anrufen (F4) oder warten." % self.station.call
            return [(z.uniform(0.5, 1.0), "QRL")]
        if self.zustand is not None:
            self.hinweis = "Mitten im QSO fragt man nicht „QRL?“"
            return []
        neu_belegt = (self.belegt <= 0 and not self._belegt_war and self.stufe != "leicht"
                      and z.random() < self.P_BELEGT)
        if self.belegt > 0 or neu_belegt:
            if neu_belegt:
                self.belegt, self._belegt_war = z.uniform(10.0, 18.0), True
            self.qrl = 0
            self.info = "Belegt – etwas warten, dann noch einmal fragen (F8)."
            return [(z.uniform(0.5, 1.2), z.choice(_BELEGT))]
        self.qrl += 1
        self.ruhe_seit, self.naechstes_cq = 0.0, self.QRL_RUHE_S
        self.info = ("Keine Antwort (%d von 3) – kurz hören, dann noch einmal „QRL?“ (F8)." % self.qrl if self.qrl < 3
                     else "Dreimal gefragt, niemand antwortet: Frequenz frei – CQ rufen (F1).")
        return []

    def gebefehler(self, text):
        """Nur in der Übung, nur wenn eingeschaltet: ab und zu geht die eigene Aussendung fehlerhaft hinaus – im
        Rufzeichen ein paar Punkte zu viel oder ein Zeichen knapp daneben, in der Nummer ein paar Punkte zu viel.
        Rückgabe: der Text, wie er hinausgeht (unverändert, wenn kein Fehler eingebaut wird)."""
        z = self.z
        if self._geb_ruhe > 0:
            self._geb_ruhe -= 1
            return text
        if self.stufe == "leicht" or self.P_GEBEFEHLER <= 0 or z.random() >= self.P_GEBEFEHLER:
            return text
        w = (text or "").split()
        gross = [x.upper() for x in w]
        neu = None
        if self.mein and self.mein in gross and ("CQ" in gross or all(x == self.mein for x in gross)):
            # beim Anruf (nur das eigene Rufzeichen) und im CQ – im „TU“ hätte der Fehler keine Folgen
            i, c = gross.index(self.mein), self.mein
            if z.random() < 0.65:
                # Punkte zu viel: zwei oder drei „E“ hinter einem Zeichen des Suffixes
                k = z.randrange(max(1, len(c) - 3), len(c))
                falsch = c[:k + 1] + "E" * z.choice((2, 2, 3)) + c[k + 1:]
            else:
                stellen = [k for k, x in enumerate(c) if x in _NEBEN and k >= len(c) - 3]
                if not stellen:
                    return text
                k = z.choice(stellen)
                falsch = c[:k] + _NEBEN[c[k]] + c[k + 1:]
            w[i] = falsch
            neu, self._geb = " ".join(w), ("ruf", falsch)
        else:
            for i in range(len(gross) - 1):
                if _RAPPORT.fullmatch(gross[i]) and _NUMMER.fullmatch(gross[i + 1]) and len(gross[i + 1]) >= 2:
                    n = gross[i + 1]
                    k = z.randrange(1, len(n))
                    falsch = n[:k] + "E" * z.choice((2, 3)) + n[k:]
                    w[i + 1] = falsch
                    neu, self._geb = " ".join(w), ("nr", falsch)
                    break
        if neu is None:
            return text
        self._geb_ruhe = 3                                 # die Berichtigung geht sauber hinaus
        return neu

    def _antwort(self, text):
        t = " ".join((text or "").upper().replace("<", " ").replace(">", " ").split())
        w = t.split()
        z = self.z
        self.hinweis = None
        self.ruhe_seit, self._wiederholt = 0.0, 0
        if not w:
            return []
        hat_rapport = bool(_RAPPORT.search(t))
        hat_nummer = hat_rapport or any(x.isdigit() for x in w)
        fragt = any(x in _FRAGE for x in w)
        nur_ruf = self.mein in w and not hat_rapport
        gruss = [x for x in w if x in _GRUSS]
        # mein Rufzeichen mit Gebefehler („DN9REEEH“) – und mein richtiges fehlt
        ruf_falsch = next((x for x in w if self._aehnlich(x)), None) if self.mein not in w else None
        # meine Nummer nach dem Rapport ist nicht lesbar („5NN 0EE13“)
        nr_kaputt = False
        for i, x in enumerate(w[:-1]):
            if _RAPPORT.fullmatch(x) and not _NUMMER.fullmatch(w[i + 1]) and w[i + 1] not in _GRUSS \
                    and any(c.isdigit() for c in w[i + 1]):
                nr_kaputt = True
        geb = self._geb is not None                       # der Fehler war eingebaut – kein Tipp, nur ein Hinweis
        s = self.station
        # --- QRL? -------------------------------------------------------------------------------------------
        if "QRL?" in w:
            return self._qrl()
        # --- mein Rufzeichen ging falsch hinaus: die Station gibt zurück, was sie gehört hat -----------------------
        if ruf_falsch and (self.zustand in (None, "fremd_cq") or self.zustand == "fremd_falsch"):
            text_h = "Dein Rufzeichen ging falsch hinaus (%s) – noch einmal geben." % ruf_falsch
            if geb:
                self.info = text_h
            else:
                self.hinweis = text_h
            if self.zustand is None and "CQ" not in w and "TEST" not in w:
                return []
            if self.station is not None:
                self._war.add("gebefehler")
            return [(z.uniform(0.6, 1.2), "%s?" % ruf_falsch)]
        # --- ich frage nach ---------------------------------------------------------------------------------
        if s and fragt and self.zustand in ("rapport", "fremd_rapport", "fremd_falsch"):
            if "AGN" in w and self.zustand != "rapport":
                return self._gibt("%s 5NN %s %s" % (self.falsch_call if self.zustand == "fremd_falsch" else self.mein,
                                                    s.austausch, s.austausch))
            if "schwund" in self._war and self._passiert("schwund2", self.P_SCHWUND2):
                # auch die Wiederholung geht unter – noch einmal nachfragen
                return [(z.uniform(0.6, 1.2), "%s%s %s%s" % (MARKE, s.austausch, MARKE, s.austausch))]
            return [(z.uniform(0.6, 1.2), "%s %s" % (s.austausch, s.austausch))]
        if s and self.zustand == "anrufer" and (fragt or any(len(x) > 1 and x.endswith("?") for x in w)):
            return self._gibt("%s %s" % (s.call, s.call), 0.6, 1.2)          # sein Rufzeichen noch einmal, zweimal
        if s and fragt and self.zustand in ("anrufer_nr", "fremd_nr"):
            return self._gibt("NR?")
        if self.zustand is None and self.letzte and fragt:
            l = self.letzte
            return [(z.uniform(0.6, 1.2), "%s %s" % (l.austausch, l.austausch))]      # QSO schon zu Ende, sie hilft trotzdem
        # --- ich rufe CQ --------------------------------------------------------------------------------------
        if "CQ" in w and self.mein in w:
            self.zustand, self.station = None, None
            self.qrl = 0
            if self.belegt > 0:
                self.hinweis = "Die Frequenz ist belegt – nicht CQ rufen. Warten und noch einmal „QRL?“ fragen (F8)."
                return [(z.uniform(0.6, 1.2), "QRL QSY")]
            if not self.qrl_gefragt and not self._cq_tipp and self.stufe != "leicht":
                self._cq_tipp = True
                self.info = "Vor dem ersten CQ fragt man „QRL?“ (F8) – bis zu dreimal, dazwischen hören."
            self._belegt_war = False
            return self._anrufer(0.85)
        # --- ich gebe einem Anrufer Rapport ------------------------------------------------------------------
        if self.zustand == "anrufer" and s and hat_rapport:
            if s.call not in w:
                return self._gibt("%s %s" % (s.call, s.call), 0.6, 1.2)      # falsches Rufzeichen: er berichtigt
            if nr_kaputt or self._passiert("nachfrage", self.P_NACHFRAGE):
                self.zustand = "anrufer_nr"
                if nr_kaputt:
                    self._nr_hinweis(geb)
                return self._gibt(z.choice(("NR?", "AGN", "NR?")))             # er hat meine Nummer nicht verstanden
            self.zustand = "rapport"
            return self._gibt("TU 5NN %s" % self._schwund(s.austausch))
        if self.zustand == "anrufer_nr" and s:
            if hat_nummer and not nr_kaputt:
                self.zustand = "rapport"
                return self._gibt("TU 5NN %s" % self._schwund(s.austausch))
            self.hinweis = "Nummer noch einmal: F2"
            return self._gibt("NR?")
        # --- ich beende mit TU (oder mit einem Gruß) ----------------------------------------------------------------
        if self.zustand == "rapport" and s and (w[0] in ("TU", "TNX", "R", "QSL") or (gruss and not hat_rapport and not fragt)):
            self._ende(s)
            weiter = "TEST" in w or "CQ" in w or self.mein in w
            aus = []
            if gruss or s.freund or (self.stufe != "leicht" and z.random() < self.P_GRUSS):
                # er grüßt zurück (ein Freund immer, andere ab und zu von sich aus) – kurz, bevor der nächste ruft
                wort = self._gruss(s, gruss) if gruss else ("73 %s" % self.name if s.freund and self.name
                                                           else z.choice(("73", "GL", "TU")))
                aus.append((z.uniform(0.5, 1.0), wort))
            if weiter:
                spaeter = self._danach(aus)
                aus.extend((d + spaeter, x) for d, x in self._anrufer(0.7))
            return aus
        # --- Gruß nach dem QSO: die Station von eben grüßt zurück ------------------------------------------------------
        if gruss and not hat_rapport and not fragt and "CQ" not in w and self.vorige is not None \
                and self.zustand in (None, "anrufer") and self._gegruesst != self.vorige.call:
            aus = [(z.uniform(0.5, 1.0), self._gruss(self.vorige, gruss))]
            if self.zustand == "anrufer" and s:
                aus.append((self._danach(aus) + 1.0, s.call))                 # der nächste Anrufer ruft danach noch einmal
            elif "TEST" in w or self.mein in w:
                spaeter = self._danach(aus)
                aus.extend((d + spaeter, x) for d, x in self._anrufer(0.7))
            return aus
        if self.zustand is None and self.vorige is not None and w[0] in ("TU", "TNX", "R", "QSL") and not hat_rapport \
                and self.letzte is self.vorige:
            # das QSO ist schon zu Ende (mit einem Gruß beendet), jetzt kommt noch das TU – weiter wie nach jedem TU
            self.letzte = None
            return self._anrufer(0.7) if ("TEST" in w or "CQ" in w or self.mein in w) else []
        # --- ich rufe eine Station an, die CQ ruft ---------------------------------------------------------------
        if self.zustand == "fremd_cq" and s and nur_ruf:
            if self._passiert("teilruf", self.P_TEILRUF):
                return [(z.uniform(0.6, 1.2), "%s?" % self.mein[:3])]         # nur ein Teil kam an: noch einmal rufen
            if self._passiert("luecke", self.P_LUECKE):
                return [(z.uniform(0.6, 1.2), self._mit_luecke())]            # mit einer Lücke: noch einmal rufen
            if self._passiert("taub", self.P_TAUB):
                return [(z.uniform(2.0, 3.0), "CQ TEST %s %s" % (s.call, s.call))]      # nicht gehört: sie ruft wieder CQ
            if self._passiert("anderer", self.P_ANDERER):
                anderer = self.neue_station().call                              # sie nimmt eine andere Station dran
                d = z.uniform(0.6, 1.2)
                return [(d, "%s 5NN %s" % (anderer, s.austausch)), (d + z.uniform(6.5, 8.0), "TU %s" % s.call)]
            if self._passiert("falsch", self.P_FALSCH):
                self.zustand, self.falsch_call = "fremd_falsch", self._verhoert()
                self._falsch_n = 1
                self._abbruch = self.z.random() < self.P_ABBRUCH              # sie bekommt es nicht mehr richtig
                return self._gibt("%s 5NN %s" % (self.falsch_call, s.austausch))
            self.zustand = "fremd_rapport"
            return self._gibt("%s 5NN %s" % (self.mein, self._schwund(s.austausch)))
        # --- sie hat mein Rufzeichen falsch -------------------------------------------------------------------------
        if self.zustand == "fremd_falsch" and s:
            if self.mein in w and not hat_rapport:
                if self._abbruch and self._falsch_n >= 2:
                    # zweimal falsch zurückgegeben, sie hört mich nicht: sie gibt auf und ruft wieder CQ
                    self.ereignisse.append({"art": "info", "call": s.call,
                                            "grund": "%s hat dich nicht gehört: zweimal das Rufzeichen falsch (%s), dann wieder "
                                                     "CQ – kein Fehler von dir" % (s.call, self.falsch_call)})
                    self.zustand, self.falsch_call, self.zuletzt_gegeben = "fremd_cq", None, None
                    self.naechstes_cq = self.PAUSE_S
                    self.info = "%s hört dich nicht und ruft wieder CQ – noch einmal anrufen (F4) oder weiterdrehen." % s.call
                    return [(z.uniform(1.5, 2.5), "CQ TEST %s %s" % (s.call, s.call))]
                if self._abbruch:
                    self._falsch_n += 1                                       # wieder falsch – diesmal mit Fragezeichen
                    self._war.add("abbruch")
                    return self._gibt("%s?" % self.falsch_call)
                self.zustand = "fremd_rapport"                                  # berichtigt: sie bestätigt mit dem richtigen
                return self._gibt("%s 5NN %s" % (self.mein, s.austausch))
            if hat_rapport:
                if self.mein not in w:
                    self.verdorben[s.call] = "%s hatte dein Rufzeichen falsch (%s)" % (s.call, self.falsch_call)
                    self.hinweis = "Rufzeichen war falsch – erst berichtigen: F4"
                self._ende(s)
                return [(z.uniform(0.5, 1.0), "TU %s" % s.call)]
        # --- ich gebe ihr meinen Rapport ----------------------------------------------------------------------------
        if self.zustand == "fremd_rapport" and s and hat_rapport:
            if nr_kaputt or self._passiert("nachfrage", self.P_NACHFRAGE):
                self.zustand = "fremd_nr"
                if nr_kaputt:
                    self._nr_hinweis(geb)
                return self._gibt(z.choice(("NR?", "AGN", "%s NR?" % self.mein)))       # sie hat meine Nummer nicht verstanden
            self._ende(s)
            return [(z.uniform(0.5, 1.0), self._schluss(s, gruss))]
        if self.zustand == "fremd_nr" and s:
            if hat_nummer and not nr_kaputt:
                self._ende(s)
                return [(z.uniform(0.5, 1.0), self._schluss(s, gruss))]
            self.hinweis = "Nummer noch einmal: F5"
            return self._gibt("NR?")
        # --- das passt hier nicht: ein kurzer Tipp, und die Station verhält sich wie in echt ----------------------
        if self.zustand == "fremd_cq" and s and hat_rapport:
            self.hinweis = "Nicht du warst gemeint – erst anrufen: F4"
        elif self.zustand == "fremd_cq" and s:
            self.hinweis = "Anrufen: F4"
        elif self.zustand == "anrufer" and s:
            self.hinweis = "Rapport geben: F2"
            return self._gibt(s.call, 0.8, 1.5)
        elif self.zustand == "rapport" and s and hat_rapport:
            self.hinweis = "Beenden: F3 – fehlt die Nummer: F6"
            return self._gibt("TU 5NN %s" % s.austausch, 0.6, 1.2)
        elif self.zustand == "rapport" and s:
            self.hinweis = "Beenden: F3"
        elif self.zustand == "fremd_rapport" and s and nur_ruf:
            return self._gibt("%s 5NN %s" % (self.mein, s.austausch), 0.6, 1.2)      # noch einmal gerufen: sie wiederholt
        elif self.zustand == "fremd_rapport" and s:
            self.hinweis = "Dein Rapport: F5"
        elif self.zustand == "fremd_falsch" and s:
            self.hinweis = "Rufzeichen berichtigen: F4"
        elif self.zustand is None and (hat_rapport or nur_ruf or w[0] == "TU"):
            self.hinweis = "Keine Station da – CQ rufen: F1"
        return []

    @staticmethod
    def _danach(aus):
        """So lange dauert, was die Station eben zu geben begonnen hat (etwa 0,4 s je Zeichen bei 25 WPM) – erst
        danach ruft der Nächste."""
        if not aus:
            return 0.0
        d, text = aus[-1]
        return d + 0.4 * len(klar(text)) + 1.5

    def _nr_hinweis(self, eingebaut):
        self._war.add("nr_fehler")
        text = "Deine Nummer ging fehlerhaft hinaus – noch einmal geben."
        if eingebaut:
            self.info = text
        else:
            self.hinweis = text

    def _anrufer(self, wahrscheinlich):
        if self.z.random() > wahrscheinlich:
            self.zustand, self.station = None, None
            return []
        s = self._neu("anrufer")
        if self._passiert("ruf", self.P_RUF_SCHWUND):
            i = self.z.randrange(max(1, len(s.call) - 3), len(s.call) - 1)     # das Ende des Rufzeichens geht unter
            self.zuletzt_gegeben = s.call
            return [(self.z.uniform(0.8, 2.2), s.call[:i] + MARKE + s.call[i:])]
        return self._gibt(s.call if self.z.random() < 0.8 else "%s %s" % (s.call, s.call), 0.8, 2.2)

    def _ende(self, s):
        self.gearbeitet[s.call] = s.austausch
        self.stoerungen[s.call] = sorted(self._war)
        self.letzte = self.vorige = s
        self.fertig += 1
        self.zustand, self.station, self.zuletzt_gegeben = None, None, None
        self.ruhe_seit = 0.0
        self.naechstes_cq = self.PAUSE_S

    # ---- Logbuch der Übung -----------------------------------------------------------------------------------------
    def schon_gearbeitet(self, call):
        return any(c == (call or "").upper() for c, _a, _ok in self.geloggt)

    def loggen(self, call, austausch):
        """Eintrag prüfen. Rückgabe (richtig?, Meldung). Jede Wertung steht auch als Ereignis im Übungslog."""
        call, a = (call or "").strip().upper(), (austausch or "").strip().upper()
        soll = self.gearbeitet.get(call)
        stoerung = self.stoerungen.get(call)
        offen = None                                      # das QSO mit dieser Station läuft noch
        if soll is None and self.station is not None and self.station.call == call:
            stoerung = sorted(self._war)
            if self.zustand in ("rapport", "fremd_rapport", "fremd_nr"):
                soll = self.station.austausch             # geloggt, bevor das QSO zu Ende war: sie hat mir schon gegeben
            else:
                offen = self.zustand

        def fertig(ok, meldung, grund):
            self.geloggt.append((call, a, ok))
            self.ereignisse.append({"art": "qso", "call": call, "eingetragen": a, "soll": soll or "", "ok": ok,
                                    "grund": grund, "stoerung": stoerung or []})
            return ok, meldung
        if any(c == call and ok for c, _a, ok in self.geloggt):       # ein gültiges QSO mit ihr steht schon im Log
            return fertig(False, "%s steht schon im Log – doppelt eingetragen" % call,
                          "doppelt: diese Station steht schon im Log")
        if offen == "fremd_falsch":
            return fertig(False, "%s hat dein Rufzeichen falsch (%s) – erst berichtigen" % (call, self.falsch_call),
                          "geloggt, obwohl sie dein Rufzeichen falsch hatte (%s) – erst mit F4 berichtigen" % self.falsch_call)
        if offen is not None:
            return fertig(False, "%s hat dir nicht geantwortet – kein QSO" % call,
                          "kein QSO: die Station hat dir nicht geantwortet (sie rief CQ oder meinte eine andere Station)"
                          if offen == "fremd_cq" else "kein QSO: Rapport und Austausch waren noch nicht getauscht")
        if soll is None:
            return fertig(False, "%s war nicht im QSO mit dir – Rufzeichen falsch?" % (call or "(leer)"),
                          "Rufzeichen falsch: mit dieser Station gab es kein QSO")
        if call in self.verdorben:
            return fertig(False, "%s – das QSO zählt bei ihr nicht" % self.verdorben[call],
                          "%s – nicht berichtigt, das QSO zählt bei ihr nicht" % self.verdorben[call])
        gleich = (a == soll) or (a.isdigit() and soll.isdigit() and int(a) == int(soll))
        if gleich:
            return fertig(True, "%s · %s richtig" % (call, soll), "")
        return fertig(False, "%s gab %s – eingetragen ist %s" % (call, soll, a or "nichts"),
                      "Austausch falsch: sie gab %s, eingetragen ist %s" % (soll, a or "nichts"))

    def nicht_geloggt(self):
        """QSOs, die zu Ende geführt, aber nie eingetragen wurden: Liste (Rufzeichen, Austausch)."""
        return [(c, x) for c, x in self.gearbeitet.items() if not self.schon_gearbeitet(c)]

    def bilanz(self):
        gut = sum(1 for _c, _a, ok in self.geloggt if ok)
        return "%d QSO geloggt, davon %d richtig" % (len(self.geloggt), gut)
