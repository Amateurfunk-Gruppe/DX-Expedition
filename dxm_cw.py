# -*- coding: utf-8 -*-
"""CW (Morsetelegrafie) als Schreib-Betriebsart.

Empfang: der Decoder der CW-Konsole (dxm_cw_decoder) liest das Signal auf der Rx-Frequenz. Mit „Frequenz nachziehen“
sucht er im Umkreis von FANG Hz um die Rx-Frequenz selbst die Station und folgt ihr; ohne bleibt er genau dort.
Das Tempo der Gegenstation (5 bis 50 WpM) erkennt er von selbst.

Senden: der Text wird als getasteter Ton gegeben – das Funkgerät bleibt in USB wie bei FT8. In der Luft ist das ein
getasteter Träger auf Arbeitsfrequenz + Ton, also ein gewöhnliches CW-Signal. Die Flanken sind weich (5 ms), damit
keine Tastklicks entstehen. Die Spielart ist das Gebetempo in Wörtern je Minute (PARIS).
Betriebszeichen stehen in spitzen Klammern: <AR>, <SK>, <KN>, <BT> …
"""
import re

import numpy as np

import dxm_cw_decoder
import dxm_cw_tastung
import dxm_cw_morse

ARTEN = tuple("%d WpM" % n for n in (10, 12, 15, 18, 20, 22, 25, 28, 30, 35, 40))      # Gebetempo
VORGABE = "20 WpM"
MITTE = 700                     # üblicher Ton für CW (Hz): Arbeitsfrequenz + 700 Hz = Frequenz des Signals
FANG = 150                      # so weit neben der Rx-Frequenz sucht und folgt der Decoder (Hz)
UNTEN, OBEN = 250.0, 2850.0     # Grenzen der Suche im Ton
RATE_RX = 12000
RATE_TX = 48000
STUECK = 1200                   # der Decoder bekommt den Ton in Stücken zu 0,1 s
FLANKE_MS = 5.0
VORLAUF, NACHLAUF = 0.05, 0.15  # Stille vor und nach dem Text (s)


def tempo(art):
    """Spielart („20 WpM“) → Wörter je Minute."""
    try:
        return max(5, min(60, int(str(art).split()[0])))
    except (TypeError, ValueError, IndexError):
        return 20


def sendetext(text):
    """Was sich davon geben lässt: Großbuchstaben, Ziffern, Satz- und Betriebszeichen der Morsetabelle.
    „ß“ wird wie üblich als SS gegeben."""
    return dxm_cw_morse.normalisieren((text or "").replace("ß", "ss").replace("ẞ", "SS"))


def dauer(art, text):
    return VORLAUF + dxm_cw_morse.dauer_s(sendetext(text), tempo(art)) + NACHLAUF


def welle(art, text, f=MITTE):
    """(gegebener Text, Ton float32 bei 48000 Hz, Amplitude 1)"""
    t = sendetext(text)
    folge = dxm_cw_morse.tastung(t)
    w = np.asarray(dxm_cw_morse.ton(folge, tempo(art), pitch=float(f), rate=RATE_TX, flanke_ms=FLANKE_MS, pegel=1.0),
                   dtype=np.float32)
    return t, np.concatenate([np.zeros(int(VORLAUF * RATE_TX), dtype=np.float32), w,
                              np.zeros(int(NACHLAUF * RATE_TX), dtype=np.float32)])


def stufe(sperre):
    """Rauschsperre (0 … 100) → Empfindlichkeit des Decoders: 3 sehr empfindlich · 2 empfindlich · 1 normal · 0 robust."""
    s = float(sperre)
    return 3 if s < 10 else 2 if s < 25 else 1 if s < 60 else 0


# ---------------------------------------------------------------------------
# Geben über die Tastung des Funkgeräts (Funkgerät in CW, der Keyer im Funkgerät gibt den Text)
# ---------------------------------------------------------------------------
TAST_ERLAUBT = set("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789/?.-,:'()=+\"@ ")
# „^“ gibt die beiden folgenden Zeichen ohne Pause – so entstehen Umlaute und Betriebszeichen
TAST_ERSATZ = {"Ä": "^AA", "Ö": "^OE", "Ü": "^UT", "ß": "^SZ", "É": "^UI", "È": "^AU", "À": "^WA", "Ñ": "^GM",
               "Ç": "^CE", "<AR>": "^AR", "<SK>": "^SK", "<KN>": "^KN", "<AS>": "^AS", "<BT>": "=", "<SN>": "^SN",
               "<VE>": "^SN", "<KA>": "^KA", "<CT>": "^KA", "<HH>": "^HH", "<BK>": "^BK", "<CL>": "^CL",
               "<AA>": "^AA", "<CH>": "^MM"}
TAST_STUECK = 20            # Zeichen je Stück: so viel nimmt die Funkgeräte-Steuerung (Hamlib) in einem Zug
TEMPO_MIN, TEMPO_MAX = 6, 48
PITCH_VORGABE = 600         # CW-Ton des Funkgeräts, solange es ihn nicht meldet


def _zeichen(text):
    """Text → Liste (Stelle im Text, Zeichen bzw. Betriebszeichen)."""
    out = []
    s = "".join(c.upper() if len(c.upper()) == 1 else c for c in (text or ""))     # „ß“ bleibt „ß“
    i = 0
    while i < len(s):
        if s[i] == "<":
            j = s.find(">", i)
            if j > i and s[i:j + 1] in TAST_ERSATZ:
                out.append((i, s[i:j + 1]))
                i = j + 1
                continue
        out.append((i, s[i]))
        i += 1
    return out


def civ_text(text):
    """Text → (Zeichenkette für den Keyer im Funkgerät, Liste der Zeichen, die er nicht geben kann)."""
    teile, fehlt = [], []
    for _, z in _zeichen(text):
        if z in TAST_ERSATZ:
            teile.append(TAST_ERSATZ[z])
        elif z in TAST_ERLAUBT:
            teile.append(z)
        elif z.isspace():
            teile.append(" ")
        else:
            fehlt.append(z)
    return re.sub(" +", " ", "".join(teile)).strip(), fehlt


def stuecke(text, laenge=TAST_STUECK):
    """Text in Stücke für den Keyer zerlegen: [(von, bis, Zeichenkette)] – von/bis sind Stellen im Text, getrennt wird
    an Wortgrenzen; ein Betriebszeichen („^AR“) wird nie zerrissen."""
    s = text or ""
    out = []
    akt_von, akt_bis, akt = None, None, ""
    for m in re.finditer(r"\S+", s):
        von, bis = m.start(), m.end()
        c, _ = civ_text(s[von:bis])
        if not c:
            continue
        if len(c) > laenge:                  # überlanges Wort: zeichenweise teilen
            if akt:
                out.append((akt_von, akt_bis, akt))
                akt = ""
            teil, t_von = "", von
            for i, z in _zeichen(s[von:bis]):
                zc, _ = civ_text(z)
                if teil and len(teil) + len(zc) > laenge:
                    out.append((t_von, von + i, teil))
                    teil, t_von = "", von + i
                teil += zc
            if teil:
                out.append((t_von, bis, teil))
            continue
        if not akt:
            akt_von, akt_bis, akt = von, bis, c
        elif len(akt) + 1 + len(c) <= laenge:
            akt_bis, akt = bis, akt + " " + c
        else:
            out.append((akt_von, akt_bis, akt))
            akt_von, akt_bis, akt = von, bis, c
    if akt:
        out.append((akt_von, akt_bis, akt))
    return out


def tast_plan(text, wpm):
    """Ablauf einer Aussendung über den Keyer: [(Beginn in s, Zeichenkette)] und die Gesamtdauer. Das nächste Stück
    geht hinaus, wenn das vorige gegeben ist – plus Wortpause (7 Punkte); so ist der Speicher im Funkgerät dann leer."""
    punkt = 1.2 / max(1, int(wpm))
    ende = dict(dxm_cw_morse.zeichen_zeiten(text, wpm))
    plan, t, gesamt = [], 0.0, 0.0
    for von, bis, c in stuecke(text):
        plan.append((t, c))
        fertig = max([ende.get(i, 0.0) for i in range(von, bis)] or [0.0])
        if fertig <= gesamt:                            # Zeichen ohne Zeitmaß (z. B. „ß“): aus der Länge schätzen
            fertig = t + dxm_cw_morse.dauer_s(c.replace("^", ""), wpm)
        gesamt = max(gesamt, fertig)
        t = fertig + 7 * punkt
    return plan, gesamt


def tast_dauer(text, wpm):
    return tast_plan(text, wpm)[1]


class CwEmpfang:
    """Empfänger wie die anderen Schreib-Betriebsarten: ton() liefert den neu gelesenen Text."""

    def __init__(self, art, f, sperre, log=print):
        self.art = art
        self.log = log
        self.f = float(f)               # Tonhöhe, auf der gerade gelesen wird
        self.guete = 0.0
        self.wpm = 0.0                  # Tempo der Gegenstation (0 = noch nicht bekannt)
        self._soll = float(f)
        self._nachziehen = True
        self._sperre = None
        self._rest = np.zeros(0, dtype=np.int16)
        self.d = dxm_cw_decoder.Decoder(modus="eigen")
        self.sperre = sperre
        self.tastung = dxm_cw_tastung.Tastung()     # womit gibt die Station (Maschine, Paddle, Bug, Handtaste)?
        self._laeufe = self.d.laeufe_fertig
        self._tast_f = None
        self.lock = "suche"
        self.snr = None
        self.filter_hz = None
        self.quelle = ""                # welcher Decoder zuletzt gelesen hat: "eigener" oder "DeepCW" ("" = nur der eigene)
        self.meldung = ""               # Hinweis an die Bedienfläche (DeepCW fällt aus) – wird dort abgeholt und geleert
        self._deep_soll = False
        self._bereich()

    # ----- Einstellungen -----
    def _bereich(self):
        d = self.d
        von, bis = max(UNTEN, self._soll - FANG), min(OBEN, self._soll + FANG)
        if bis - von < 60.0:
            von, bis = max(UNTEN, min(von, OBEN - 60.0)), min(OBEN, max(bis, UNTEN + 60.0))
        d.bereiche_setzen(von, bis, d.wpm_min, d.wpm_max)
        d.mitte_setzen(self._soll)
        d.afc_setzen(self._nachziehen)

    @property
    def sperre(self):
        return self._sperre

    @sperre.setter
    def sperre(self, wert):
        if wert != self._sperre:
            self._sperre = wert
            self.d.empfindlichkeit_setzen(stufe(wert))

    @property
    def nachziehen(self):
        return self._nachziehen

    @nachziehen.setter
    def nachziehen(self, an):
        an = bool(an)
        if an != self._nachziehen:
            self._nachziehen = an
            self._bereich()
            if not an:
                self.d.pitch_setzen(self._soll, manuell=True)       # ohne Nachziehen: genau auf der Rx-Frequenz

    def frequenz(self, f):
        f = float(f)
        if abs(f - self._soll) < 0.5:
            return
        self._soll = f
        self._bereich()
        d = self.d
        if d.gefasst and d.anzahl_zeichen:
            # Die neue Station beginnt eine neue Zeile – vor dem, was gleich aus den letzten 2 s nachgelesen wird.
            # Ein Wort, das die bisherige Station in diesen 2 s erst angefangen hat, fällt weg (es bliebe ein Fetzen).
            jetzt = d.zz / dxm_cw_decoder.FS2
            ab = jetzt - len(d.roh) / float(dxm_cw_decoder.RATE)
            d.mischer.verwerfen_ab(ab, jetzt)
            d._ausgabe("\n", ab)
        # wie ein Klick in den Wasserfall: dorthin, die letzten 2 s werden gleich mit gelesen
        d.pitch_setzen(f, manuell=True)
        self.f = f

    def regler(self, empf=None, breite=None, glatt=None, auto=None, deep=None, folge=None, nur_deep=None, wpm=None,
               streng=None, unsicher=None):
        """Eingriff in den Decoder wie in der CW-Konsole: empf 0 robust … 3 sehr empfindlich, breite 0 sehr breit …
        2 automatisch … 4 sehr schmal, glatt 0 aus … 3 stark, auto: das Tempo der Station selbst nachführen,
        deep: der zweite Decoder DeepCW liest mit (je nach Signal gilt der bessere), folge: der Text kommt aus dem
        Lesen als Folge (dxm_cw_folge) statt aus der Schwelle."""
        d = self.d
        if folge is not None:
            d.folge_setzen(folge)
        if nur_deep is not None:
            self._nur_deep = bool(nur_deep)
        if streng is not None:
            d.streng_setzen(streng)
        if unsicher is not None:
            d.unsicher_setzen(unsicher)
        if wpm is not None and (int(wpm[0]), int(wpm[1])) != (d.wpm_min, d.wpm_max):
            # Tempo-Bereich: gilt für die laufende Station sofort und für jede neue
            d.wpm_min, d.wpm_max = int(wpm[0]), int(wpm[1])
            d.tempo.p_min, d.tempo.p_max = 1200.0 / d.wpm_max, 1200.0 / d.wpm_min
            self._bereich()
        an = self._deep_soll if deep is None else bool(deep)
        ziel = "eigen" if not an else ("deepcw" if getattr(self, "_nur_deep", False) else "auto")
        if ziel != getattr(self, "_ziel", "eigen"):
            self._ziel, self._deep_soll = ziel, an
            d.modus_setzen(ziel)
            deep = an
            if deep and d.modus == "eigen":                       # ließ sich nicht einschalten
                fehler = ""
                try:
                    import dxm_cw_deepcw
                    fehler = dxm_cw_deepcw.vorhanden()[1]
                except Exception as ex:
                    fehler = str(ex)
                self.meldung = "DeepCW: %s" % (fehler or d.deep_fehler or "nicht verfügbar")
                self._deep_soll, self._ziel = False, "eigen"
        if empf is not None:
            self._sperre = None                     # die Rauschsperre des Schreibfensters gilt hier nicht mehr
            d.empfindlichkeit_setzen(max(0, min(3, int(empf))))
        if breite is not None or glatt is not None:
            d.filter_setzen(breite, glatt)
        if auto is not None and bool(auto) != bool(getattr(d, "tempo_auto", True)):
            d.auto_setzen(bool(auto))

    def neu_suchen(self):
        """REACQUIRE: Tonhöhe, Tempo und Schwellen neu bestimmen."""
        self.d.reacquire()
        if not self._nachziehen:
            self.d.pitch_setzen(self._soll, manuell=True)
        self.tastung = dxm_cw_tastung.Tastung()

    def unterbrechung(self):
        """Am Funkgerät wurde gedreht: was zur alten Frequenz gehört, wird verworfen. Rückgabe: Zeilenwechsel, wenn
        eine Station gefasst war."""
        self.tastung = dxm_cw_tastung.Tastung()
        return self.d.unterbrechung()

    def spektrum(self, breite=300.0):
        """Gemitteltes Spektrum um die Tonhöhe: (Frequenzen, Pegel 0 … 1) oder None."""
        p = self.d.spek
        if p is None:
            return None
        mitte = self.f or self._soll
        schritt = dxm_cw_decoder.RATE / float(dxm_cw_decoder.NFFT)
        a, b = int(max(1, (mitte - breite) / schritt)), int(min(len(p) - 1, (mitte + breite) / schritt))
        if b - a < 4:
            return None
        teil = np.sqrt(np.maximum(np.asarray(p[a:b + 1], dtype=np.float64), 0.0))
        hoch = float(teil.max())
        if hoch <= 0.0:
            return None
        return (np.arange(a, b + 1) * schritt).tolist(), (teil / hoch).tolist()

    # ----- Ton -----
    def ton(self, x):
        """Abtastwerte (int16, 12000 Hz) → neu gelesener Text."""
        if len(self._rest):
            x = np.concatenate((self._rest, np.asarray(x, dtype=np.int16)))
        else:
            x = np.asarray(x, dtype=np.int16)
        n = len(x) // STUECK * STUECK
        self._rest = x[n:].copy()
        if not n:
            return ""
        if not self._nachziehen and not self.d.gefasst:
            self.d.pitch_setzen(self._soll, manuell=True)
        aus = []
        for i in range(0, n, STUECK):
            aus.append(self.d.verarbeiten(x[i:i + STUECK]))
            if self.d.laeufe_fertig is not self._laeufe:            # ein Wort ist fertig: seine Zeiten für die Tastung
                self._laeufe = self.d.laeufe_fertig
                if self._tast_f is not None and abs(self.d.pitch - self._tast_f) > 40.0:
                    self.tastung = dxm_cw_tastung.Tastung()         # andere Station
                self._tast_f = self.d.pitch
                try:
                    self.tastung.hinzu(self._laeufe, self.d.tempo.punkt, snr=self.d.snr_glatt)
                except Exception:
                    pass
        z = self.d.zustand()
        self.lock, self.snr, self.filter_hz = z["lock"], z["snr"], z.get("filter_hz")
        self.quelle = z["quelle"] if z["modus"] != "eigen" else ""
        if self._deep_soll and z["modus"] == "eigen":
            # DeepCW ist im Betrieb ausgefallen (sein Prozess wurde beendet oder antwortet nicht): der Decoder liest allein
            # weiter, die Bedienfläche bekommt einmal den Grund
            self.meldung = z.get("deepcw_fehler") or "DeepCW ist ausgefallen – es arbeitet nur der eigene Decoder."
            self._deep_soll = False
            self._ziel = "eigen"
        self.f = float(z["pitch"]) if z["pitch"] else self._soll
        snr = z["snr"]
        self.guete = 0.0 if (snr is None or z["pitch"] is None) else float(max(0.0, min(100.0, 4.0 * snr)))
        self.wpm = float(z["wpm"] or 0.0)
        return "".join(aus)

    def schliessen(self):
        deep = self.d.deep
        if deep is not None:                                    # der Prozess von DeepCW endet mit dem Empfänger
            try:
                deep.beenden()
            except Exception:
                pass
