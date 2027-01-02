# -*- coding: utf-8 -*-
"""Von selbst loggen, sobald die Rapporte ausgetauscht sind – auch ohne Verabschiedung.

Viele Stationen (DX, Contest-Stil) geben nach dem Rapport kein 73: „DN9REH UR 579 – R UR 599 – TU“, und schon
rufen sie den Nächsten. Das QSO ist damit gültig: Rufzeichen und Rapport gingen in beide Richtungen, und die
Gegenstation hat bestätigt. Diese Wache sieht dem Betrieb QSO zu (was ich sende, was ich empfange) und meldet,
wenn es so weit ist. Sie sendet nichts und rechnet nur; das Loggen selbst macht das Hauptprogramm.

Ein QSO gilt als fertig, wenn
  1. ein Rufzeichen im Feld CALL steht und ich an diese Station gesendet habe,
  2. ich einen Rapport gegeben habe (599, 5NN, 579 …),
  3. ich einen Rapport bekommen habe – in dem, was die Station unmittelbar vor meinem Rapport gab (sie gibt
     zuerst), sonst in dem, was danach kam (ich gab zuerst) – und er nicht erkennbar an jemand anderen ging,
  4. und danach die Station bestätigt hat (TU, TNX, R, QSL, 73 …) – oder sie nichts nachfragt und ich selbst
     schon weitergesendet habe bzw. WARTEN Sekunden vergangen sind."""
import re

# Rapport: Lesbarkeit 1–5, Stärke 1–9, Ton 1–9 (N steht für 9). Mit „UR“ oder „RST“ davor ist es sicher einer,
# auch zusammengeklebt gelesen („UR57N57N“); für sich allein kann es auch eine laufende Nummer sein („5NN 137“).
_MIT_WORT = re.compile(r"(?:UR|RST)\s*([1-5][1-9N][1-9N])(?![0-9A-MO-Z]|N[0-9A-Z])|(?:UR|RST)\s*([1-5][1-9N][1-9N])(?=\2)")
_ALLEIN = re.compile(r"(?<![A-Z0-9])([1-5][1-9N][1-9N])(?![0-9A-Z])")
BESTAETIGT = {"TU", "TNX", "TKS", "QSL", "CFM", "73", "GL", "EE", "R", "RR", "RRR", "SK", "<SK>", "GB", "CUL"}
BESTAETIGT_TEIL = ("TNX", "TKS", "QSL", "CFM")           # auch zusammengeklebt gelesen („RRRRTKS“)
FRAGT = {"AGN", "?", "RPT", "RST?", "NR?", "UR?", "QRZ?", "PSE?", "AGN?"}
WARTEN = 25.0            # s: so lange nach meinem Rapport ohne Nachfrage, dann gilt das QSO auch ohne Bestätigung
ZURUECK = 120.0          # s: so weit zurück zählt ein Anruf, wenn das Rufzeichen erst später ins Feld CALL kommt


def normal(r):
    """„57N“ → „579“ (N steht für 9)."""
    return (r or "").upper().replace("N", "9")


def rapport_in(text):
    """Der Rapport in diesem Text, so wie er gegeben wurde (z. B. „57N“), oder "". Einer mit „UR“ oder „RST“ davor
    geht vor; sonst der erste, der für sich steht (dahinter kann eine laufende Nummer kommen)."""
    t = " ".join((text or "").upper().split())
    m = _MIT_WORT.search(t)
    if m:
        return m.group(1) or m.group(2)
    m = _ALLEIN.search(t)
    return m.group(1) if m else ""


def _abstand(a, b):
    """Zahl der Änderungen von a zu b (Levenshtein), für kurze Wörter."""
    v = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        n = [i]
        for j, cb in enumerate(b, 1):
            n.append(min(v[j] + 1, n[j - 1] + 1, v[j - 1] + (ca != cb)))
        v = n
    return v[-1]


class RapportWache:
    def __init__(self, mein_call, ist_call):
        """mein_call: Funktion, die das eigene Rufzeichen liefert; ist_call(wort): sieht das wie ein Rufzeichen aus?"""
        self.mein_call = mein_call
        self.ist_call = ist_call
        self.call = ""
        self.verlauf = []                # [("tx" | "rx", Text, Zeit)] – alles, was zuletzt gesendet und empfangen wurde
        self.ab = 0.0                    # ab dieser Zeit zählt der Verlauf für das Rufzeichen im Feld CALL
        self.erledigt = False            # für dieses Rufzeichen schon gemeldet
        self.stand = ""                  # was noch fehlt (für Anzeige und Prüfung)

    @property
    def folge(self):
        """Der Verlauf mit dieser Station: ab meinem ersten Senden an sie – was davor empfangen wurde, zählt nicht
        (da sprach sie mit anderen)."""
        if not self.call:
            return []
        f = [x for x in self.verlauf if x[2] >= self.ab]
        while f and f[0][0] == "rx":
            f.pop(0)
        return f

    def call_setzen(self, call, jetzt=None):
        """Das Rufzeichen im Feld CALL. Kommt es erst während des QSOs ins Feld (von Hand oder vom Programm aus dem
        Empfang erkannt), gilt der Verlauf ab meinem letzten Anruf an genau diese Station (höchstens ZURUECK
        Sekunden her) – sonst ab jetzt."""
        call = (call or "").strip().upper()
        if call == self.call:
            return
        self.call, self.erledigt, self.stand = call, False, ""
        jetzt = self.verlauf[-1][2] if jetzt is None and self.verlauf else (jetzt or 0.0)
        self.ab = jetzt + 1e-6               # was bis jetzt lief, gehört nicht zu dieser Station …
        if call:
            for art, text, z in reversed(self.verlauf):
                if jetzt - z > ZURUECK:
                    break
                if art == "tx" and call in text.split():
                    self.ab = z                  # … es sei denn, ich habe sie gerade schon gerufen
                    break

    def tx(self, text, jetzt):
        """Eine eigene Aussendung ist fertig gegeben."""
        if (text or "").strip():
            self.verlauf.append(("tx", " ".join(text.upper().split()), jetzt))
            del self.verlauf[:-80]

    def rx(self, text, jetzt):
        """Empfangener Text (so, wie er endgültig im Empfang steht)."""
        if not (text or "").strip():
            return
        if self.verlauf and self.verlauf[-1][0] == "rx" and jetzt - self.verlauf[-1][2] < 6.0:
            _a, t, z = self.verlauf[-1]
            self.verlauf[-1] = ("rx", t + text.upper(), z if z < self.ab <= jetzt else jetzt)
        else:
            self.verlauf.append(("rx", text.upper(), jetzt))
            del self.verlauf[:-80]

    # ---- Auswertung ----
    def _fremde(self, text):
        """Rufzeichen in diesem Text, die weder meines noch das der Gegenstation sind (auch nicht verlesen)."""
        mein = (self.mein_call() or "").upper()
        aus = []
        for w in text.split():
            w = w.strip("?.,=")
            if len(w) >= 4 and self.ist_call(w) and w not in (mein, self.call):
                if (mein and _abstand(w, mein) <= 2) or _abstand(w, self.call) <= 2:
                    continue             # knapp daneben gelesen: gemeint ist eines von unseren beiden
                aus.append(w)
        return aus

    def _mein_da(self, text):
        """Steht mein Rufzeichen (oder ein Stück von mindestens drei Zeichen daraus) in diesem Text?"""
        mein = (self.mein_call() or "").upper().split("/")[0]
        kompakt = text.replace(" ", "")
        return any(mein[i:i + 3] in kompakt for i in range(max(0, len(mein) - 2))) if len(mein) >= 3 else False

    def _bekommen_aus(self, text):
        r = rapport_in(text)
        if not r:
            return ""
        t = " ".join(text.split())
        if self._fremde(t) and not self._mein_da(t):
            return ""                    # der Rapport ging an jemand anderen
        return r

    def auswerten(self, jetzt):
        """(gegeben, bekommen, fertig?) – Rapporte normalisiert („579“), sonst "" ."""
        f = self.folge
        k = next((i for i, (a, t, _z) in enumerate(f) if a == "tx" and rapport_in(t)), None)
        if k is None:
            self.stand = "noch kein Rapport gegeben"
            return "", "", False
        gegeben = normal(rapport_in(f[k][1]))
        t_gegeben = f[k][2]
        davor = f[k - 1][1] if k > 0 and f[k - 1][0] == "rx" else ""
        danach = " ".join(t for a, t, _z in f[k + 1:] if a == "rx")
        wieder_gesendet = any(a == "tx" for a, _t, _z in f[k + 1:])
        zuerst_sie = self._bekommen_aus(davor)
        bekommen = zuerst_sie or self._bekommen_aus(danach)
        if not bekommen:
            self.stand = "Rapport gegeben (%s), noch keinen bekommen" % gegeben
            return gegeben, "", False
        bekommen = normal(bekommen)
        w = danach.split()
        bestaetigt = any(x.strip(".,=") in BESTAETIGT for x in w) or any(s in danach.replace(" ", "") for s in BESTAETIGT_TEIL)
        fragt = any(x in FRAGT for x in w) and not bestaetigt
        zuletzt = max(z for _a, _t, z in f[k:])
        # fertig: sie hat bestätigt – oder sie fragt nichts nach und ich habe schon weitergesendet bzw. es ist Ruhe.
        # (Gab ich zuerst, ist ihr Rapport danach zugleich die Antwort auf meinen.)
        fertig = bestaetigt or (not fragt and (wieder_gesendet or jetzt - zuletzt > WARTEN))
        self.stand = "Rapporte ausgetauscht (%s/%s)%s" % (gegeben, bekommen, "" if fertig else ", warte auf Bestätigung")
        return gegeben, bekommen, bool(fertig)

    def tick(self, jetzt):
        """Regelmäßig rufen. Rückgabe einmalig (Rufzeichen, gegeben, bekommen), wenn das QSO fertig ist – sonst None."""
        if not self.call or self.erledigt:
            return None
        gegeben, bekommen, fertig = self.auswerten(jetzt)
        if fertig:
            self.erledigt = True
            return self.call, gegeben, bekommen
        return None
