# -*- coding: utf-8 -*-
"""Wer gibt gerade? Teilt den Text des Haupt-Decoders in Durchgänge und ordnet jeden einer Station zu – auch
wenn mehrere Stationen auf (fast) derselben Frequenz liegen, z. B. im Pile-up oder im QSO.

Jedes Wort bringt seine Merkmale mit (aus cwk_decoder): Tonhöhe (aus dem Phasenlauf, auf etwa 1 Hz genau),
Pegel und Punktlänge. Stationen unterscheiden sich fast immer in der Tonhöhe um einige Hertz; der Pegel hilft,
wenn keine Regelung (AGC, Rauschminderung) ihn angleicht; das Tempo nur wenig, weil viele ihr Tempo der
Gegenstation anpassen. Wer die Station ist, steht nach „DE“ – oder es ist ein Durchgang, der nur aus dem
eigenen Rufzeichen besteht (Anruf im Pile-up)."""

import math

import cwk_tastung

import cwk_decoder

SIG_F = 0.6           # Hz: Unsicherheit der Station selbst; dazu die Messung (kurzes Wort: ungenauer)
SIG_P = 6.0           # dB
SIG_T = 0.45          # Punktlänge, logarithmisch (45 %) – zählt höchstens 4
IM_DURCHGANG = 1.0    # s: kürzere Pausen gehören zum selben Durchgang
NEU_AB = 6.0          # Abstand (in σ²), ab dem eine neue Station angenommen wird
MIN_FN = 80           # so viele Phasenmessungen (500/s) braucht ein Wort für eine verlässliche Tonhöhe
IM_WECHSEL = 16.0     # im Durchgang (kurze Pause) erst ab so viel Abstand eine andere Station
UEBERGABE = ("K", "KN", "<KN>", "BK", "<BK>", "<AR>", "AR", "<SK>", "SK")   # danach darf sofort die andere Station geben


class Sprecher:
    def __init__(self):
        self.eigen = ""              # eigenes Rufzeichen: wird keiner gehörten Station zugeschrieben
        self.reak_nr = 0             # laufende Nummer der gemessenen Reaktionszeiten (zählt über neu() hinweg weiter)
        self.neu()

    def neu(self):
        self.profile = {}            # Nr → {"f", "pegel", "punkt", "w", "zuletzt", "calls": {Call: Punkte}}
        self.alias = {}              # zusammengelegte Stationen: alte Nr → neue Nr
        self.akt = None
        self.t_letzt = -1e9
        self.nr = 0
        self.durchgang = []          # Wörter des laufenden Durchgangs
        self.dg_nr = None
        self.dg_mess = []            # … und ihre Messungen (für die Tastung getrennt nach Betrieb)
        self.dg_reaktion = None      # … und nach wie vielen Sekunden er auf die Station davor folgte
        self.t_marke = None          # wann das letzte Zeichen des vorigen Wortes zu Ende war (None: unbekannt)
        self.dg_vorher = None        # (Nr, Zeit) des Durchgangs davor
        self.erwartet = None         # (Rufzeichen, Nr des Rufers, Zeit): wer als Nächster gibt, ist wohl diese Station
        self.wort_vorher = ""        # letztes Wort (Übergabe mit „K“: die Antwort kommt oft ohne Pause)
        self.daneben = None          # Tonhöhe des letzten Wortes, das im Durchgang nicht zur Station passte

    # ------------------------------------------------------------------
    def _abstand(self, p, m):
        d, teile = 0.0, 0
        if m.get("f") is not None and p.get("f") is not None and m.get("fn", 0) >= MIN_FN:
            sig = math.sqrt(SIG_F ** 2 + 400.0 / m["fn"])
            d += ((m["f"] - p["f"]) / sig) ** 2
            teile += 1
        if p.get("pegel") is not None:
            d += ((m["pegel"] - p["pegel"]) / SIG_P) ** 2
            teile += 1
        if m.get("punkt") and p.get("punkt") and m.get("elemente", 0) >= 3:
            d += min(4.0, (math.log(m["punkt"] / p["punkt"]) / SIG_T) ** 2)
        return d if teile else 99.0

    def _anlegen(self, m):
        self.nr += 1
        self.profile[self.nr] = {"f": None, "pegel": None, "punkt": None, "w": 0.0, "zuletzt": 0.0, "calls": {},
                                 "tastung": cwk_tastung.Tastung(),
                                 "tastung_je": {b: cwk_tastung.Tastung() for b in cwk_tastung.BETRIEB},
                                 "betrieb": None,          # (Betrieb, Zeit) ihres letzten Durchgangs
                                 "reaktion": []}           # [(lfd. Nr, ms, Betrieb)]: wie schnell sie antwortete
        return self.nr

    def _lernen(self, nr, m):
        p = self.profile[nr]
        g = min(1.0, m["n"] / 400.0)                  # langes Wort zählt mehr
        a = g / (p["w"] + g) if p["w"] < 4 else 0.25 * g
        if m.get("f") is not None and m.get("fn", 0) >= MIN_FN:
            p["f"] = m["f"] if p["f"] is None else p["f"] + a * (m["f"] - p["f"])
        p["pegel"] = m["pegel"] if p["pegel"] is None else p["pegel"] + a * (m["pegel"] - p["pegel"])
        if m.get("punkt") and m.get("elemente", 0) >= 3:
            p["punkt"] = m["punkt"] if p["punkt"] is None else math.exp(
                math.log(p["punkt"]) + a * (math.log(m["punkt"]) - math.log(p["punkt"])))
        p["w"] += g
        p["zuletzt"] = m["bis"]

    def unterbrechung(self):
        """Der Decoder bekommt gerade nichts (eigenes Senden, Drehen am VFO): seine Zeit steht still. Über diese
        Lücke hinweg lässt sich keine Reaktionszeit messen."""
        self.t_marke = None

    @staticmethod
    def _ende_marke(m):
        """Wann das letzte Zeichen des Wortes zu Ende war (s). „bis“ liegt später: dort stand schon fest, dass
        das Wort zu Ende ist. Aus Beginn und den Zeiten der Elemente; None, wenn die nicht zusammenpassen."""
        if not m or m.get("von") is None or not m.get("laeufe"):
            return None
        laeufe = list(m["laeufe"])
        while laeufe and not laeufe[-1][0]:
            laeufe.pop()                                  # Pause am Ende gehört nicht mehr zum Zeichen
        ende = m["von"] + sum(ms for _an, ms in laeufe) / 1000.0
        return ende if laeufe and m["von"] < ende <= m.get("bis", ende) + 0.05 else None

    def zuordnen(self, text, m):
        """Ein fertiges Wort (Text, Merkmal oder None) → Nummer der Station, die es gab."""
        t_davor, self.t_marke = self.t_marke, self._ende_marke(m)
        verlaesslich = m is not None and m.get("fn", 0) >= MIN_FN and m.get("f") is not None
        if not verlaesslich:
            # kurzes Wort („E“, „K“) oder ohne Messung: gehört zur laufenden Station
            nr = self.akt if self.akt is not None else self._anlegen(m)
            self.akt = nr
            if m is not None:
                if m["von"] - self.t_letzt >= IM_DURCHGANG:
                    self._durchgang_ende()
                self.t_letzt = m["bis"]
            self.wort_vorher = text
            self._wort(nr, text)
            self._tastung(nr, m)
            return nr
        luecke = m["von"] - self.t_letzt
        d_akt = self._abstand(self.profile[self.akt], m) if self.akt is not None else 99.0
        kand = sorted((self._abstand(p, m), k) for k, p in self.profile.items()
                      if m["bis"] - p["zuletzt"] < 600 and k not in self.alias)
        d_best, best = kand[0] if kand else (99.0, None)
        # Zwei Stationen im QSO liegen oft nur 2–4 Hz auseinander und antworten ohne Pause (Break-in). Dann zählt
        # als Wechsel: das Wort davor war eine Übergabe („K“, „<AR>“, „BK“) – oder schon das zweite Wort in Folge
        # liegt auf derselben, anderen Tonhöhe.
        uebergabe = self.wort_vorher.split()[-1:] and self.wort_vorher.split()[-1] in UEBERGABE
        f_akt = self.profile[self.akt]["f"] if self.akt is not None else None
        zweites = (self.daneben is not None and abs(m["f"] - self.daneben) < 1.0
                   and f_akt is not None and abs(m["f"] - f_akt) > 1.5)
        lernen = True
        if zweites and best == self.akt:
            # dieselbe andere Tonhöhe wie das Wort davor: nicht mehr die laufende Station
            d_best, best = next(((d_, k) for d_, k in kand if k != self.akt), (99.0, None))
        if self.akt is not None and luecke < IM_DURCHGANG and not (uebergabe or zweites):
            # im Durchgang bleibt es dieselbe Station, solange es nicht klar anders ist – oder eine andere,
            # schon bekannte Station viel besser passt (Anrufer gibt gleich nach dem Ende des anderen)
            if d_akt <= IM_WECHSEL and not (best != self.akt and d_best < 2.0 and d_akt - d_best > 6.0):
                nr = self.akt
                lernen = d_akt <= NEU_AB          # passt nicht recht: das Profil nicht dorthin ziehen
            elif d_best < NEU_AB:
                nr = best
            else:
                nr = self._anlegen(m)
        elif d_best < NEU_AB:
            nr = best
        else:
            nr = self._anlegen(m)
        wechsel = self.akt is not None and self.wurzel(nr) != self.wurzel(self.akt)
        if luecke >= IM_DURCHGANG or nr != self.akt:
            self._durchgang_ende()
        if wechsel and t_davor is not None and 0.02 <= m["von"] - t_davor <= 8.0:
            # eine andere Station antwortet: so lange nach dem letzten Zeichen der Station davor (Reaktionszeit)
            self.dg_reaktion = m["von"] - t_davor
        self.daneben = None if lernen else m["f"]
        if lernen:
            self._lernen(nr, m)
        self.akt = nr
        self.t_letzt = m["bis"]
        self.wort_vorher = text
        self._wort(nr, text)
        self._tastung(nr, m)
        return nr

    # ---------- Rufzeichen ----------
    def _tastung(self, nr, m):
        """Zeiten des Wortes zur Tastung der Station (Hand/Maschine) – bei zusammengelegten Nummern zur Wurzel."""
        if m and m.get("laeufe"):
            p = self.profile.get(self.wurzel(nr))
            if p is not None:
                p["tastung"].hinzu(m["laeufe"], m.get("einheit"), m.get("snr"), m.get("pegel"))
            self.dg_mess.append(m)           # am Ende des Durchgangs noch einmal: zum Betrieb, den sein Text zeigt

    def _betrieb(self, nr, w, calls, mess):
        """Durchgang zu Ende: seine Messungen zählen für die Tastung im Betrieb, den sein Text zeigt (CQ-Ruf,
        Contest, QSO) – dieselbe Station kann im CQ-Ruf anders geben als im QSO."""
        p = self.profile.get(self.wurzel(nr))
        if p is None:
            return None
        v = p.get("betrieb")
        vorher = v[0] if v and self.t_letzt - v[1] < 120 else None
        b = cwk_tastung.betrieb_von(w, calls, vorher)
        if b is None:
            return None
        p["betrieb"] = (b, self.t_letzt)
        for m in mess:
            p["tastung_je"][b].hinzu(m["laeufe"], m.get("einheit"), m.get("snr"), m.get("pegel"))
        return b

    def tastung_je(self, nr):
        """{Betrieb: ((Schlüssel, Name, Begründung), Zahl der Wörter)} – nur wo genug gemessen ist."""
        p = self.profile.get(self.wurzel(nr))
        out = {}
        for b, t in (p["tastung_je"].items() if p is not None else ()):
            if t.woerter < cwk_tastung.MIN_WOERTER:
                continue                         # die meisten Töpfe sind leer: nicht jedes Mal rechnen
            merk = p.setdefault("je_merk", {})
            if merk.get(b, (None, None))[0] != t.woerter:
                merk[b] = (t.woerter, t.urteil())            # nur neu rechnen, wenn etwas dazugekommen ist
            u = merk[b][1]
            if u is not None:
                out[b] = (u, t.woerter)
        return out

    def tastung(self, nr):
        """(Schlüssel, Name, Begründung) oder None; dazu die Zahl der verwendeten Wörter."""
        p = self.profile.get(self.wurzel(nr))
        if p is None:
            return None, 0
        return p["tastung"].urteil(), p["tastung"].woerter

    def tastung_vor(self, nr):
        """Erster Eindruck nach der halben Messung (kann sich noch ändern) oder None."""
        p = self.profile.get(self.wurzel(nr))
        return p["tastung"].vorlaeufig() if p is not None else None

    def _wort(self, nr, text):
        if self.dg_nr != nr:
            self._durchgang_ende()
            self.dg_nr = nr
        self.durchgang.extend(text.split())

    def _durchgang_ende(self):
        w, nr = self.durchgang, self.dg_nr
        mess, self.dg_mess = self.dg_mess, []
        self.durchgang, self.dg_nr = [], None
        if not w or nr is None or nr not in self.profile:
            return                   # (eine schon gemessene Reaktionszeit gehört zum Durchgang, der gerade beginnt)
        reaktion, self.dg_reaktion = self.dg_reaktion, None
        calls = [x for x in w if cwk_decoder._CALL_STRENG.fullmatch(x) and cwk_decoder._ist_call(x)]
        b = self._betrieb(nr, w, calls, mess)
        if reaktion is not None:
            p = self.profile.get(self.wurzel(nr))
            if p is not None:
                self.reak_nr += 1
                p["reaktion"].append((self.reak_nr, int(round(reaktion * 1000)), b or ""))
                del p["reaktion"][:-60]
        punkte = {}
        for i, x in enumerate(w[:-1]):
            c = w[i + 1]
            if x in ("DE", "CQ", "TEST") and c in calls:
                punkte[c] = punkte.get(c, 0) + 3                       # „… DE DG8WA“, „CQ R4GM“
            elif x == "TU" and c in calls and (i + 2 == len(w) or w[i + 2] in ("CQ", "TEST")):
                punkte[c] = punkte.get(c, 0) + 2                       # „TU R4GM CQ“ (Contest)
        rest = [x for x in w if x not in calls and x not in ("K", "?", "KN", "<KN>", "AR", "<AR>", "PSE")]
        if not punkte and calls and len(set(calls)) == 1 and not rest:
            punkte[calls[0]] = 1                                       # Anruf: nur das eigene Rufzeichen
        for c, n in punkte.items():
            self._call(nr, c, n)
        self._gegenstation(nr, w, calls)

    def _gegenstation(self, nr, w, calls):
        """„G4HOM DE DF8NY“: der Rufer ist DF8NY, die andere Station im QSO also G4HOM – auch wenn ihr eigenes
        „DE …“ nie sauber gelesen wird. Sie ist, wer direkt davor oder danach gibt (schwacher Hinweis, 1 Punkt;
        ein selbst gegebenes Rufzeichen zählt 3)."""
        jetzt = self.t_letzt
        ich = self.wurzel(nr)
        erw, self.erwartet = self.erwartet, None
        if erw and jetzt - erw[2] < 120 and self.wurzel(erw[1]) != ich:
            self._hinweis(ich, erw[0])
        gerufen = None
        for i in range(len(w) - 2):
            if w[i + 1] == "DE" and w[i] in calls and w[i + 2] in calls and w[i] != w[i + 2]:
                gerufen = w[i]
        eigen = self.eigen.upper().split("/")
        if gerufen and gerufen not in eigen and gerufen != self.call(nr):
            v = self.dg_vorher
            if v and jetzt - v[1] < 180 and self.wurzel(v[0]) != ich:
                self._hinweis(self.wurzel(v[0]), gerufen)
            self.erwartet = (gerufen, nr, jetzt)
        self.dg_vorher = (nr, jetzt)

    def _hinweis(self, k, c):
        p = self.profile.get(k)
        # nur für eine Station, die wirklich etwas gegeben hat – und nicht, wenn eine andere so heißt
        if p is None or p["w"] < 1.5:
            return
        if any(j != k and j not in self.alias and self.call(j) == c and q["calls"].get(c, 0) >= 3
               for j, q in self.profile.items()):
            return
        self._call(k, c, 1)

    def _call(self, nr, c, n):
        p = self.profile[nr]
        p["calls"][c] = p["calls"].get(c, 0) + n
        # dieselbe Station unter zwei Nummern (Ton hat sich geändert, z. B. am Funkgerät verstimmt): zusammenlegen
        if n >= 2:
            for k, q in list(self.profile.items()):
                if k != nr and k not in self.alias and q["calls"].get(c, 0) >= 1 and self.call(k) == c:
                    self.alias[k] = nr
                    p["tastung"].zusammen(q["tastung"])     # Zeiten derselben Station zusammenlegen
                    for b in cwk_tastung.BETRIEB:
                        p["tastung_je"][b].zusammen(q["tastung_je"][b])
                    p.pop("je_merk", None)
                    for cc, nn in q["calls"].items():
                        p["calls"][cc] = p["calls"].get(cc, 0) + nn
                    if self.akt == k:
                        self.akt = nr

    def call(self, nr):
        nr = self.wurzel(nr)
        p = self.profile.get(nr)
        if not p or not p["calls"]:
            return ""
        c, n = max(p["calls"].items(), key=lambda cn: cn[1])
        return c

    def wurzel(self, nr):
        while nr in self.alias:
            nr = self.alias[nr]
        return nr

    def verschieben(self, df):
        """Funkgerät verstimmt: alle Tonhöhen um df Hz verschieben."""
        for p in self.profile.values():
            if p["f"] is not None:
                p["f"] += df

    def zustand(self):
        """Für die Anzeige: Rufzeichen je Station und zusammengelegte Nummern."""
        return {"calls": {k: self.call(k) for k in self.profile if k not in self.alias},
                "alias": {k: self.wurzel(k) for k in self.alias},
                "f": {k: p["f"] for k, p in self.profile.items() if k not in self.alias and p["f"] is not None},
                "tastung": {k: self.tastung(k) for k in self.profile if k not in self.alias},
                "tastung_je": {k: self.tastung_je(k) for k in self.profile if k not in self.alias},
                "reaktion": {k: list(p["reaktion"]) for k, p in self.profile.items() if p["reaktion"]},
                "tastung_vor": {k: self.tastung_vor(k) for k in self.profile if k not in self.alias}}
