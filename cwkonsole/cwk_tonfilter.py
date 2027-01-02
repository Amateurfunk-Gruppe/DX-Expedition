# -*- coding: utf-8 -*-
"""Tonfilter für den Ton am PC: nur die Station am Empfangsbalken hören.

1. Bandpass: ein schmaler Durchlass um die Tonhöhe, auf der der Decoder gefasst ist. Was daneben liegt –
   Nachbarstationen und der größte Teil des Rauschens –, wird weggedämpft; das Signal selbst bleibt gleich laut.
   Von 500 Hz (Filter des Funkgeräts) auf 100 Hz sind das rund 7 dB weniger Rauschen.
2. Glättung: zwischen den Punkten, Strichen und Wörtern einer Station wird das restliche Rauschen leiser gestellt
   (Abwärts-Expander, bei voller Stärke um 24 dB). Die Zeichen selbst bleiben, wie sie sind. Kommt mehrere
   Sekunden lang nichts, kehrt das Rauschen langsam zurück.

Dazu, jedes für sich zuschaltbar:
3. Störaustaster: kurze laute Knackser (Gewitter, Weidezaun, Schaltnetzteile) werden vor dem Bandpass auf den Pegel
   davor zurückgenommen (ab 16 dB über dem Pegel davor). Was länger als 6 ms dauert, ist ein Zeichen und bleibt.
4. Tonhöhe: die Station klingt in der gewählten Tonhöhe, gleich wo sie im Durchlass liegt.
5. Klarton: im Takt der Zeichen, die der Filter hört, wird ein sauberer Ton neu erzeugt – dazwischen ist Stille.
   Kurzes Aufblitzen (unter 16 ms) zählt nicht, kurzer Schwund (unter 10 ms) reißt kein Zeichen. Mischbar mit dem
   Originalton.
6. Lautstärke angleichen: leise und laute Stationen klingen gleich laut; Rauschen allein wird nicht hochgezogen.

Der Filter wirkt nur auf das, was man am PC hört. Der Decoder bekommt weiter den ungefilterten Ton; er filtert
selbst auf die Tonhöhe (siehe cwk_decoder).

Bauart des Bandpasses: FIR (gefensterte Spaltfunktion, Hamming-Fenster), linear in der Phase – die Zeichen bleiben
sauber, nichts klingelt nach. Die Länge richtet sich nach der Breite: je schmaler, desto länger (bis 85 ms)."""

import numpy as np

BREITE_MIN, BREITE_MAX = 50, 500        # einstellbare Breite in Hz
VORGABE = 150
GLAETTUNG_DB = 24.0                     # Dämpfung zwischen den Zeichen bei Glättung 100 %
VORRAT = 2048                           # so viele Abtastwerte Vorgeschichte werden aufgehoben (längster Filter − 1)
BLENDE = 240                            # Überblenden beim Umstellen: 20 ms


def koeffizienten(mitte_hz, breite_hz, rate=12000):
    """Filterkoeffizienten eines Bandpasses mitte ± breite/2. Die Flanke ist halb so breit wie der Durchlass."""
    breite_hz = max(30.0, float(breite_hz))
    mitte_hz = min(max(float(mitte_hz), breite_hz), rate / 2.0 - breite_hz)
    flanke = breite_hz / 2.0
    n = int(3.3 * rate / flanke) | 1                        # Hamming: Flankenbreite ≈ 3,3 · Rate / Länge
    n = max(257, min(n, VORRAT + 1))
    f1 = max(10.0, mitte_hz - breite_hz / 2.0 - flanke / 2.0) / rate
    f2 = (mitte_hz + breite_hz / 2.0 + flanke / 2.0) / rate
    k = np.arange(n) - (n - 1) / 2.0
    h = 2.0 * f2 * np.sinc(2.0 * f2 * k) - 2.0 * f1 * np.sinc(2.0 * f1 * k)
    h *= np.hamming(n)
    # auf Verstärkung 1 in der Mitte des Durchlasses setzen
    g = abs(np.sum(h * np.exp(-2j * np.pi * (mitte_hz / rate) * np.arange(n))))
    return h / g if g > 0 else h


def quadratur(mitte_hz, breite_hz, rate=12000):
    """Gegenstück zu koeffizienten(): derselbe Bandpass um 90° gedreht. Beide zusammen geben den Ton als komplexes
    (analytisches) Signal – damit lässt er sich ohne Spiegelbild in eine andere Tonhöhe schieben."""
    breite_hz = max(30.0, float(breite_hz))
    mitte_hz = min(max(float(mitte_hz), breite_hz), rate / 2.0 - breite_hz)
    flanke = breite_hz / 2.0
    n = int(3.3 * rate / flanke) | 1
    n = max(257, min(n, VORRAT + 1))
    f1 = max(10.0, mitte_hz - breite_hz / 2.0 - flanke / 2.0) / rate
    f2 = (mitte_hz + breite_hz / 2.0 + flanke / 2.0) / rate
    k = np.arange(n) - (n - 1) / 2.0
    fm, fc = (f1 + f2) / 2.0, (f2 - f1) / 2.0
    # koeffizienten() ist 2·cos(2π·fm·k)·sin(2π·fc·k)/(πk) – hier dasselbe mit sin statt cos
    tp = 2.0 * fc * np.sinc(2.0 * fc * k)
    h = 2.0 * np.sin(2.0 * np.pi * fm * k) * tp * np.hamming(n)
    hr = 2.0 * np.cos(2.0 * np.pi * fm * k) * tp * np.hamming(n)
    g = abs(np.sum(hr * np.exp(-2j * np.pi * (mitte_hz / rate) * np.arange(n))))
    return h / g if g > 0 else h


class Stoeraustaster:
    """Kurze, laute Knackser vor dem Bandpass auf den Pegel davor zurücknehmen.

    Der Ton wird in Rahmen von 1 ms betrachtet. Ein Knackser: der Pegel springt auf mehr als das 6-fache (16 dB) des
    Pegels der letzten 8 ms und fällt nach höchstens 6 ms wieder unter das Doppelte – ein Zeichen dauert selbst bei
    60 WpM 20 ms und mehr und bleibt deshalb unberührt. Der Knackser wird auf das 1,2-fache des Pegels davor
    gedämpft (nicht auf null: läuft gerade ein Zeichen, bleibt es hörbar). Dafür wird 8 ms vorausgeschaut und 2 ms
    zurück – der Ton kommt 10 ms später."""

    RAHMEN = 12                 # 1 ms bei 12 kHz
    VORAUS = 8                  # Rahmen Vorausschau (so lange darf ein Knackser höchstens dauern + Rest)
    LANG = 6                    # länger als so viele Rahmen über der Endschwelle: kein Knackser
    START, ENDE = 6.0, 2.0      # Schwellen als Vielfaches des Pegels davor (6-fach = 15,6 dB)
    HALT = 1.2                  # darauf wird gedämpft (Vielfaches des Pegels davor)
    BEZUG = 30                  # so viele Rahmen werden aufgehoben (gemessen wird an den letzten 8)
    ZURUECK = 2                 # so viele Rahmen darf ein Knackser schon vor der Erkennung begonnen haben

    def __init__(self):
        self.neu()

    def neu(self):
        self.roh = np.zeros(0)
        self.marke = np.zeros(0)                # Dämpfung je gepuffertem Rahmen (1 = nichts)
        self.bezug = []                         # Pegel der letzten Rahmen nach dem Austasten
        self.g_alt = 1.0
        self.e_vor = 0.0                        # Pegel des letzten ausgegebenen Rahmens
        self.entschieden = 0                    # so viele Rahmen vorne im Puffer sind schon geprüft
        self.getastet = 0                       # Zahl der ausgetasteten Knackser (für Anzeige und Prüfung)

    def anwenden(self, x):
        """x: Ton (float). Rückgabe: was fertig ist – 10 ms später, im Mittel gleich viel wie hinein."""
        r = self.RAHMEN
        self.roh = np.concatenate((self.roh, np.asarray(x, dtype=np.float64)))
        nf = len(self.roh) // r
        fertig = nf - self.VORAUS
        if fertig <= self.ZURUECK:
            return np.zeros(0)
        if len(self.marke) < nf:
            self.marke = np.concatenate((self.marke, np.ones(nf - len(self.marke))))
        e = np.sqrt(np.mean(self.roh[:nf * r].reshape(nf, r) ** 2, axis=1))
        for i in range(self.entschieden, fertig):
            if len(self.bezug) >= 10 and self.marke[i] == 1.0:
                # Pegel davor: die letzten 8 ms – gleich nach einem Zeichen gilt so schon wieder das Rauschen als Maß,
                # gleich nach dem Anfang eines Zeichens schon das Zeichen
                ref = float(np.median(self.bezug[-8:]))
                if ref > 0.0 and e[i] > self.START * ref:
                    # Anfang des Knacksers: bis zu zwei Rahmen zurück, solange es schon laut war
                    a = i
                    while a > 0 and a > i - self.ZURUECK and e[a - 1] > self.ENDE * ref:
                        a -= 1
                    vor = e[a - 1] if a > 0 else self.e_vor
                    j = i
                    while j < nf and j - a <= self.LANG and e[j] > self.ENDE * ref:
                        j += 1
                    # aus der Ruhe hoch und rechtzeitig wieder unten: ein Knackser (kein langes Zeichen)
                    if vor <= self.ENDE * ref and j - a <= self.LANG and j < nf:
                        self.getastet += 1
                        for k in range(max(0, a - 1), min(nf, j + 1)):     # mit Anlauf und Nachklingen
                            if e[k] > self.HALT * ref:
                                self.marke[k] = min(self.marke[k], self.HALT * ref / e[k])
            self.bezug.append(float(e[i] * self.marke[i]))
            if len(self.bezug) > self.BEZUG:
                del self.bezug[0]
        raus = fertig - self.ZURUECK               # zwei entschiedene Rahmen bleiben für den Blick zurück
        self.entschieden = fertig - raus
        self.e_vor = float(e[raus - 1])
        # je Rahmen ein Verlauf vom linken zum rechten Rand: ein gedämpfter Rahmen ist ganz gedämpft, die Übergänge
        # liegen in den Nachbarn (dort ist es leise) – vom Knackser rutscht nichts durch
        g = self.marke[:raus + 1]
        links = np.minimum(np.concatenate(([self.g_alt], g[:raus - 1])), g[:raus])
        rechts = np.minimum(g[:raus], g[1:raus + 1])
        t = (np.arange(r) + 0.5) / r
        verlauf = links[:, None] + (rechts - links)[:, None] * t[None, :]
        aus = self.roh[:raus * r] * verlauf.reshape(-1)
        self.g_alt = float(g[raus - 1])
        self.roh = self.roh[raus * r:]
        self.marke = self.marke[raus:]
        return aus

    def rest(self):
        """Was noch im Puffer steht (beim Ausschalten unverändert ausgeben)."""
        aus, self.roh, self.marke, self.entschieden = self.roh, np.zeros(0), np.zeros(0), 0
        return aus


class Angleichen:
    """Lautstärke angleichen: leise und laute Stationen gleich laut, ohne das Rauschen hochzuziehen.

    In Rahmen von 5 ms wird der Pegel gemessen. Der Zeichenpegel folgt nach oben sofort (eine laute Station ist im
    selben Rahmen schon leiser gestellt – nichts schreckt auf), hält 0,4 s und sinkt dann um 10 dB je Sekunde.
    Gemessen wird dabei auch die Spitze im Rahmen, nicht nur der Mittelwert: der Anfang eines lauten Zeichens ist
    so schon richtig leise. Die Verstärkung bringt den Pegel auf das Ziel; höchstens +40 dB, und nie so viel, dass das Rauschen (die leisesten
    20 % der letzten 4 s) lauter als 12 dB unter dem Ziel wird."""

    RAHMEN = 60                 # 5 ms
    ZIEL = 7000.0               # Effektivwert eines Zeichens nach dem Angleichen (Spitze ≈ −10 dB unter Vollaussteuerung)
    HALTEN = 80                 # Rahmen (0,4 s)
    SINKEN = 10.0 ** (-10.0 * 0.005 / 20.0)        # 10 dB/s
    G_MAX, G_MIN = 10.0 ** (40 / 20.0), 10.0 ** (-30 / 20.0)
    RAUSCH_ABSTAND = 4.0        # Rauschen höchstens ZIEL/4 (−12 dB)
    FENSTER = 800               # 4 s

    def __init__(self):
        self.neu()

    def neu(self):
        self.warte = np.zeros(0)
        self.pegel = None
        self.halt = 0
        self.verlauf = []
        self.rausch = None
        self.g = 1.0
        self.n = 0

    def anwenden(self, x):
        r = self.RAHMEN
        daten = np.concatenate((self.warte, np.asarray(x, dtype=np.float64)))
        nf = len(daten) // r
        if nf == 0:
            self.warte = daten
            return np.zeros(0)
        self.warte = daten[nf * r:]
        daten = daten[:nf * r]
        e = np.sqrt(np.mean(daten.reshape(nf, r) ** 2, axis=1))
        sp = np.max(np.abs(daten.reshape(nf, r)), axis=1) / np.sqrt(2.0)       # Spitze als Effektivwert eines Tons
        g = np.empty(nf)
        for i in range(nf):
            w = float(e[i])
            w_an = max(w, float(sp[i]))
            if w > 0.5:                                         # reine Stille (Nullen) zählt nicht
                self.verlauf.append(w)
                if len(self.verlauf) > self.FENSTER:
                    del self.verlauf[:len(self.verlauf) - self.FENSTER]
            self.n += 1
            if self.rausch is None or self.n % 20 == 0:
                if len(self.verlauf) >= 40:
                    self.rausch = float(np.percentile(self.verlauf, 20))
            if self.pegel is None or w_an >= self.pegel:
                self.pegel, self.halt = w_an, self.HALTEN
            elif self.halt > 0:
                self.halt -= 1
            else:
                self.pegel *= self.SINKEN
            ziel = self.ZIEL / max(self.pegel, 1.0)
            if self.rausch:
                ziel = min(ziel, self.ZIEL / self.RAUSCH_ABSTAND / max(self.rausch, 1.0))
            g[i] = min(self.G_MAX, max(self.G_MIN, ziel))
        # leiser werden sofort (ganzer Rahmen mit der neuen Verstärkung), lauter werden gleitend
        vorher = np.concatenate(([self.g], g[:-1]))
        anfang = np.where(g < vorher, g, vorher)
        stellen = np.concatenate((np.arange(nf) * r, np.arange(1, nf + 1) * r - 1.0))
        werte = np.concatenate((anfang, g))
        folge = np.argsort(stellen, kind="stable")
        self.g = float(g[-1])
        return daten * np.interp(np.arange(nf * r), stellen[folge], werte[folge])

    def rest(self):
        aus, self.warte = self.warte * self.g, np.zeros(0)
        return aus


class Glaettung:
    """Abwärts-Expander hinter dem Bandpass: Rauschen zwischen den Zeichen leiser, die Zeichen bleiben.

    Der Ton wird in Rahmen von 2 ms betrachtet. Zwei Pegel werden laufend geschätzt:
    – die Zeichen: die lautesten 8 % der letzten 3 s;
    – das Rauschen: die leisesten 15 % der letzten 6 s sind sicher Pausen (auch bei dichtem Text bleibt zwischen
      den Buchstaben so viel frei).
    Die obere Schwelle liegt beim 3-fachen des Rauschens, aber immer zwischen 40 % und 60 % des Zeichenpegels:
    mindestens 40 %, weil die Regelung des Funkgeräts das Rauschen in den Pausen einer starken Station hochzieht;
    höchstens 60 %, damit die Zeichen selbst nie gedämpft werden – auch dann nicht, wenn das Rauschen einmal falsch
    geschätzt ist. Was über der oberen Schwelle liegt, kommt unverändert durch; unter der halben Schwelle wird voll
    gedämpft, dazwischen gleitend. Ist ein Zeichen einmal durch, gelten bis zu seinem Ende niedrigere Schwellen –
    so flattert ein schwaches Zeichen nicht. Auf geht es sofort, zu in etwa 16 ms: kein Zeichenanfang wird
    abgeschnitten, nichts klickt.

    Folge: gedämpft wird das Rauschen zwischen den Zeichen, Wörtern und Durchgängen einer Station. Kommt mehrere
    Sekunden nichts mehr, ist das Rauschen selbst das Lauteste – es kommt dann langsam wieder (man hört, dass der
    Empfänger lebt, und eine leise Station, die neu auftaucht, wird nicht weggedrückt). Nach dem eigenen Senden
    und nach dem Abstimmen wird der Zeichenpegel neu gelernt – eine leise Station wird nicht an der lauten davor
    gemessen."""

    RAHMEN = 24                 # Abtastwerte je Rahmen (2 ms bei 12 kHz)
    FENSTER = 3000              # Rahmen für die Schätzung des Rauschens (6 s)
    ANLAUF = 500                # so viele Rahmen (1 s) müssen da sein, bevor das Rauschen zum ersten Mal geschätzt wird
    SP_FENSTER = 1500           # Rahmen für den Zeichenpegel (3 s)
    SP_ANLAUF = 150             # so viele Rahmen (0,3 s) nach einem Neubeginn, bevor der Zeichenpegel gilt
    UNTEN, OBEN = 1.5, 3.0      # Schwellen als Vielfaches des Rauschens
    ZEICHEN_MIN, ZEICHEN_MAX = 0.4, 0.6     # obere Schwelle: mindestens/höchstens dieser Teil des Zeichenpegels
    HALTEN = 0.73               # im laufenden Zeichen: Schwellen mal diesem Wert
    ZU_MS = 16.0                # so lange dauert das Zugehen
    STILL = 0.5                 # Hüllkurve darunter (in Schritten des Wandlers) ist kein Empfang, sondern Stille
    # Rauschen hinter dem Bandpass: Verhältnis des mittleren Werts (Median) der Hüllkurve zu ihren leisesten 15 % –
    # gemessen je Breite (schmal: die Hüllkurve schwankt stärker)
    BREITEN = (50, 80, 100, 150, 200, 250, 300, 400, 500)
    MITTEL_ZU_LEISE = (1.86, 1.72, 1.65, 1.55, 1.48, 1.43, 1.39, 1.33, 1.29)

    def __init__(self, rate=12000):
        self.rate = int(rate)
        self.staerke = 0
        self.breite = 150
        self.neu()

    def neu(self):
        self.warte = np.zeros(0)                # Rest, der noch keinen ganzen Rahmen füllt
        self.p_alt = np.zeros(2)                # Leistung der beiden letzten Rahmen
        self.huelle = np.zeros(0)               # Hüllkurve der letzten Sekunden (ohne Stille)
        self.boden = None                       # geschätzter Rauschpegel (mittlere Hüllkurve im Rauschen)
        self.spitze = None                      # geschätzter Pegel der Zeichen
        self.seit = 0                           # Rahmen seit dem letzten Neubeginn
        self.g = 1.0                            # zuletzt eingestellte Verstärkung
        self.auf = False                        # gerade läuft ein Zeichen (voll durchgelassen)

    def anhalten(self):
        """Der Ton geht eine Weile am Filter vorbei (es wird gesendet oder abgestimmt): Angefangenes verwerfen. Der
        gelernte Rauschpegel bleibt – er gilt danach sofort wieder –, der Zeichenpegel wird neu gelernt."""
        self.warte = np.zeros(0)
        self.p_alt = np.zeros(2)
        self.g = 1.0
        self.auf = False
        self.spitze = None
        self.seit = 0

    def breite_setzen(self, breite):
        """Der Durchlass ist breiter oder schmaler geworden: das Rauschen ändert sich mit der Wurzel der Breite."""
        breite = int(breite)
        if breite != self.breite:
            if self.boden is not None:
                self.boden *= (breite / float(self.breite)) ** 0.5
            self.huelle = np.zeros(0)
            self.spitze = None
            self.seit = 0
            self.breite = breite

    def _pegel(self, e):
        """Rauschpegel und Zeichenpegel nachführen. Reine Stille (Nullen von der Soundkarte) zählt nicht mit."""
        echt = e[e > self.STILL]
        if len(echt):
            self.huelle = np.concatenate((self.huelle, echt))[-self.FENSTER:]
            self.seit += len(echt)
        dauer = len(e) * self.RAHMEN / float(self.rate)
        if self.seit >= self.SP_ANLAUF:
            sp = float(np.percentile(self.huelle[-min(self.seit, self.SP_FENSTER):], 92))
            # taucht eine Station gerade erst auf, ist sie in den letzten 0,2 s schon deutlich da – nicht erst warten,
            # bis sie 8 % der letzten 3 s ausmacht (sonst verschwimmen ihre ersten Zeichen)
            sp = max(sp, float(np.percentile(self.huelle[-100:], 75)))
            if self.spitze is None or sp > self.spitze:
                self.spitze = sp                                # nach oben sofort,
            else:
                self.spitze += (sp - self.spitze) * min(1.0, dauer / 3.0)      # nach unten in etwa 3 s
        if len(self.huelle) < self.ANLAUF:
            return
        faktor = float(np.interp(self.breite, self.BREITEN, self.MITTEL_ZU_LEISE))
        q = float(np.percentile(self.huelle, 15)) * faktor
        for _ in range(2):                                      # die Zeichen selbst aus der Schätzung herausnehmen
            ohne = self.huelle[self.huelle < 2.6 * q]
            if len(ohne) < 100:
                break
            q = float(np.percentile(ohne, 15)) * faktor
        if self.boden is None or q < self.boden:
            self.boden = q                                      # nach unten sofort,
        else:
            self.boden += (q - self.boden) * min(1.0, dauer / 2.0)             # nach oben in etwa 2 s

    def schwelle(self):
        """Obere Schwelle (darüber kommt alles unverändert durch) – None, solange der Zeichenpegel nicht gelernt ist."""
        if not self.spitze:
            return None
        oben = self.OBEN * self.boden if self.boden else 0.0
        return min(max(oben, self.ZEICHEN_MIN * self.spitze), self.ZEICHEN_MAX * self.spitze)

    def anwenden(self, x):
        """x: gefilterter Ton (float). Rückgabe: was an ganzen Rahmen fertig ist – im Mittel gleich viel wie hinein."""
        r = self.RAHMEN
        daten = np.concatenate((self.warte, x)) if len(self.warte) else x
        nf = len(daten) // r
        if nf == 0:
            self.warte = daten
            return np.zeros(0)
        self.warte = daten[nf * r:]
        daten = daten[:nf * r]
        p = np.mean(np.real(daten).reshape(nf, r) ** 2, axis=1)
        alle = np.concatenate((self.p_alt, p))
        self.p_alt = alle[-2:]
        e = np.sqrt((alle[2:] + alle[1:-1] + alle[:-2]) / 3.0)   # über 6 ms geglättete Hüllkurve
        self._pegel(e)
        g = np.empty(nf)
        self.tasten = np.zeros(nf, dtype=bool)      # je Rahmen: läuft gerade ein Zeichen? (für den Klarton)
        vor = self.g
        oben = self.schwelle()
        if oben is None:
            g[:] = 1.0
            self.auf = False
        else:
            glaetten = self.staerke > 0
            tief = 10.0 ** (-GLAETTUNG_DB * min(100, max(1, self.staerke)) / 100.0 / 20.0)
            fall = tief ** (r * 1000.0 / self.rate / self.ZU_MS)
            spanne = np.log(self.OBEN / self.UNTEN)
            lagen = 1.0 + np.log(np.maximum(e, 1e-9) / oben) / spanne       # 1 = an der oberen Schwelle, 0 = an der unteren
            halt = -np.log(self.HALTEN) / spanne
            auf = self.auf
            for i in range(nf):
                lage = lagen[i]
                if auf:
                    lage += halt
                    if lage < 0.0:
                        auf = False
                        lage -= halt
                elif lage >= 1.0:
                    auf = True
                self.tasten[i] = auf
                if glaetten:
                    ziel = 1.0 if lage >= 1.0 else tief if lage <= 0.0 else tief ** (1.0 - lage)
                    vor = ziel if ziel >= vor * fall else vor * fall
                    g[i] = vor
                else:
                    g[i] = 1.0
            self.auf = auf
        stellen = np.concatenate(([-1.0], np.arange(1, nf + 1) * r - 1.0))
        werte = np.concatenate(([self.g], g))
        self.g = float(g[-1])
        return daten * np.interp(np.arange(nf * r), stellen, werte)


class Tonfilter:
    """Bandpass und Glättung für den Ton am PC, dazu Störaustaster, Tonhöhe, Klarton und Lautstärke angleichen.
    Arbeitet stückweise (der Ton kommt in Stücken) und wird der Tonhöhe des Decoders nachgeführt. Ohne Tonhöhe (noch
    keine Station gefasst) geht der Ton ohne Bandpass durch – Störaustaster und Angleichen wirken trotzdem."""

    KLAR_RAMPE_MS = 4.0         # so lange braucht der Klarton zum Ein- und Ausblenden (kein Klicken)
    KLAR_AN = 8                 # Rahmen (je 2 ms): kürzer als 16 ms ist kein Zeichen, sondern Rauschen (bis 70 WpM)
    KLAR_AUS = 5                # Rahmen: eine Lücke unter 10 ms ist Schwund mitten im Zeichen, keine Pause
    KLAR_VOR = 2                # Rahmen: die erkannte Tastung hinkt der Hüllkurve wegen so viel nach – ausgleichen
    KLAR_ABSTAND = 2.5          # Zeichenpegel mindestens so viel über dem Rauschen – sonst ist da keine Station

    def __init__(self, rate=12000):
        self.rate = int(rate)
        self.mitte = 0.0
        self.breite = 0
        self.h = None                           # Koeffizienten; None = unverändert durchlassen
        self.hq = None                          # dieselben um 90° gedreht (für die Tonhöhe)
        self.h_alt = False                      # Koeffizienten vor dem letzten Umstellen (False = nichts umgestellt)
        self.hq_alt = None
        self.rest = np.zeros(VORRAT)            # die letzten Abtastwerte des bisherigen Tons
        self.glatt = Glaettung(rate)
        # Zusätze
        self.stoer = None                       # Stoeraustaster oder None
        self.angleich = None                    # Angleichen oder None
        self.tonhoehe = 0                       # Hz; 0 = wie empfangen
        self.klarton = 0                        # 0…100 %
        self.phase_schieb = 0.0
        self.phase_klar = 0.0
        self.klar_huelle = 0.0
        self.klar_an = False
        self.klar_tasten = np.zeros(0, dtype=bool)      # erkannte Tastung, die noch auf die Vorausschau wartet
        self.klar_orig = np.zeros(0)                    # der Ton dazu (wird mit ihm gemischt)

    def zusatz_setzen(self, stoer=None, angleichen=None, tonhoehe=None, klarton=None):
        """Störaustaster und Angleichen ein/aus, Tonhöhe in Hz (0 = wie empfangen), Klarton 0…100 %.
        None = so lassen."""
        vorher = []
        if stoer is not None:
            if stoer and self.stoer is None:
                self.stoer = Stoeraustaster()
            elif not stoer and self.stoer is not None:
                vorher.append(self.stoer.rest())
                self.stoer = None
        if angleichen is not None:
            if angleichen and self.angleich is None:
                self.angleich = Angleichen()
            elif not angleichen and self.angleich is not None:
                self.angleich = None
        if tonhoehe is not None:
            self.tonhoehe = int(tonhoehe) if tonhoehe and 200 <= int(tonhoehe) <= 1500 else 0
        if klarton is not None:
            self.klarton = max(0, min(100, int(klarton)))
        if vorher:
            # was im Störaustaster noch wartete, kommt beim nächsten Stück vorne mit
            self._vorne = np.concatenate([getattr(self, "_vorne", np.zeros(0))] + vorher)

    def setzen(self, mitte_hz, breite_hz, glaettung=None):
        """Mitte, Breite und Stärke der Glättung (0…100) einstellen. Die Koeffizienten werden erst neu gerechnet,
        wenn die Mitte merklich gewandert ist (die Tonhöhe des Decoders schwankt leicht) oder die Breite eine
        andere ist. mitte_hz 0 oder None: unverändert durchlassen."""
        if glaettung is not None:
            self.glatt.staerke = int(glaettung)
        if not mitte_hz or not breite_hz:
            if self.h is not None:
                self.h_alt, self.hq_alt, self.h, self.hq = self.h, self.hq, None, None
                self.glatt.anhalten()
            return
        breite = int(min(BREITE_MAX, max(BREITE_MIN, breite_hz)))
        if self.h is not None and breite == self.breite and abs(float(mitte_hz) - self.mitte) <= max(4.0, breite / 10.0):
            return
        self.glatt.breite_setzen(breite)
        self.h_alt, self.hq_alt = self.h, self.hq
        self.mitte, self.breite = float(mitte_hz), breite
        self.h = koeffizienten(self.mitte, self.breite, self.rate)
        self.hq = quadratur(self.mitte, self.breite, self.rate)

    def verzoegerung(self):
        """Laufzeit des Filters in Sekunden (halbe Filterlänge)."""
        return 0.0 if self.h is None else (len(self.h) - 1) / 2.0 / self.rate

    @staticmethod
    def _falten(ein, h, n):
        """Die letzten n Werte von ein, gefiltert mit h (None: ungefiltert)."""
        if h is None:
            return ein[len(ein) - n:]
        return np.convolve(ein[len(ein) - n - (len(h) - 1):], h, mode="valid")

    def _komplex(self):
        """Wird der Ton als komplexes Signal gebraucht (Tonhöhe verschieben)?"""
        return bool(self.tonhoehe) and self.h is not None

    def filtern(self, x, glaetten=True):
        """Ein Stück Ton (np.int16) filtern. Rückgabe np.int16 – mit Glättung, Störaustaster und Angleichen in ganzen
        Rahmen, also einmal ein paar Werte weniger, einmal mehr; in der Summe gleich viele."""
        x = np.asarray(x)
        vorne = getattr(self, "_vorne", None)
        if vorne is not None and len(vorne):
            self._vorne = np.zeros(0)
        if self.stoer is not None:
            x = self.stoer.anwenden(x.astype(np.float64))
        if vorne is not None and len(vorne):
            x = np.concatenate((vorne, np.asarray(x, dtype=np.float64)))
        n = len(x)
        if n == 0:
            return np.zeros(0, dtype=np.int16)
        ein = np.concatenate((self.rest, np.asarray(x, dtype=np.float64)))
        self.rest = ein[len(ein) - VORRAT:]
        if self.h is None and self.h_alt is False:
            if self.stoer is None and self.angleich is None:
                return np.asarray(x, dtype=np.int16) if x.dtype == np.int16 else np.clip(x, -32767, 32767).astype(np.int16)
            aus = np.asarray(x, dtype=np.float64)
            if self.angleich is not None:
                aus = self.angleich.anwenden(aus)
            return np.clip(aus, -32767, 32767).astype(np.int16)
        komplex = self._komplex()
        aus = self._falten(ein, self.h, n)
        if komplex:
            aus = aus + 1j * self._falten(ein, self.hq, n)
        if self.h_alt is not False:                 # eben umgestellt: vom alten auf den neuen Filter überblenden
            k = min(n, BLENDE)
            alt = self._falten(ein[:len(ein) - n + k], self.h_alt, k)
            if komplex:
                alt = alt + 1j * (self._falten(ein[:len(ein) - n + k], self.hq_alt, k) if self.hq_alt is not None
                                  else np.zeros(k))
            rampe = np.arange(1, k + 1) / float(k)
            aus = aus.copy()
            aus[:k] = alt * (1.0 - rampe) + aus[:k] * rampe
            self.h_alt = False
            self.hq_alt = None
        mit_klar = self.klarton > 0 and self.h is not None and glaetten
        if self.h is not None and (glaetten or mit_klar):
            aus = self.glatt.anwenden(aus)
        if komplex:
            aus = self._schieben(aus)
        if mit_klar:
            aus = self._klar_mischen(np.real(aus))
        elif len(self.klar_orig):                   # Klarton eben aus: was noch wartete, kommt jetzt
            aus = np.concatenate((self.klar_orig, np.real(aus)))
            self.klar_orig, self.klar_tasten = np.zeros(0), np.zeros(0, dtype=bool)
            self.klar_an, self.klar_huelle = False, 0.0
        aus = np.real(aus)
        if self.angleich is not None:
            aus = self.angleich.anwenden(aus)
        return np.clip(aus, -32767, 32767).astype(np.int16)

    def _schieben(self, z):
        """Komplexen Ton von der Mitte des Filters auf die gewählte Tonhöhe schieben (Phase läuft durch)."""
        n = len(z)
        if n == 0:
            return np.zeros(0)
        d = 2.0 * np.pi * (self.tonhoehe - self.mitte) / self.rate
        ph = self.phase_schieb + d * np.arange(1, n + 1)
        self.phase_schieb = float(ph[-1] % (2.0 * np.pi))
        return np.real(z * np.exp(1j * ph))

    def _klar_mischen(self, orig):
        """Klarton: ein sauberer Ton im Takt der Zeichen, die die Glättung erkannt hat, mit dem Original gemischt.
        Die Tastung wird 16 ms vorausgeschaut: was kürzer als 16 ms aufblitzt, ist Rauschen; eine Lücke unter 10 ms
        mitten im Zeichen ist Schwund. Der Ton (auch der Originalanteil) kommt dafür 20 ms später."""
        r = Glaettung.RAHMEN
        tasten = getattr(self.glatt, "tasten", None)
        n = len(orig)
        if tasten is None or len(tasten) * r != n:
            tasten = np.zeros(n // r, dtype=bool)
            orig = orig[:len(tasten) * r]
        # Zeichenpegel: der gelernte – oder schneller, aus der letzten halben Sekunde, wenn eine Station gerade erst
        # auftaucht (sonst fehlten die ersten Zeichen, bis der Pegel nach etwa 0,3 s Tastung gelernt ist)
        hu = self.glatt.huelle
        kurz = float(np.percentile(hu[-250:], 92)) if len(hu) >= 50 else 0.0
        spitze = max(float(self.glatt.spitze or 0.0), kurz)
        if not spitze or not self.glatt.boden or spitze < self.KLAR_ABSTAND * self.glatt.boden:
            tasten = np.zeros(len(tasten), dtype=bool)         # nur Rauschen: kein Ton aus dem Nichts
        self.klar_tasten = np.concatenate((self.klar_tasten, tasten))
        self.klar_orig = np.concatenate((self.klar_orig, orig))
        v = self.KLAR_VOR
        fertig = len(self.klar_tasten) - self.KLAR_AN - v
        if fertig <= 0:
            return np.zeros(0)
        t = self.klar_tasten
        schalter = np.empty(fertig, dtype=bool)
        an = self.klar_an
        for i in range(fertig):
            k = i + v
            if not an:
                an = bool(t[k]) and int(np.count_nonzero(t[k:k + self.KLAR_AN])) >= self.KLAR_AN - 1
            else:
                an = bool(np.any(t[k:k + self.KLAR_AUS]))
            schalter[i] = an
        self.klar_an = an
        orig, self.klar_orig = self.klar_orig[:fertig * r], self.klar_orig[fertig * r:]
        self.klar_tasten = self.klar_tasten[fertig:]
        n = fertig * r
        hoehe = self.tonhoehe or self.mitte
        schritt = 1.0 / (self.KLAR_RAMPE_MS / 1000.0 * self.rate)
        huelle = np.empty(n)
        h = self.klar_huelle
        stufen = schritt * np.arange(1, r + 1)
        for i in range(fertig):
            if schalter[i]:
                seg = np.minimum(1.0, h + stufen) if h < 1.0 else np.ones(r)
            else:
                seg = np.maximum(0.0, h - stufen) if h > 0.0 else np.zeros(r)
            huelle[i * r:(i + 1) * r] = seg
            h = float(seg[-1])
        self.klar_huelle = h
        form = 0.5 - 0.5 * np.cos(np.pi * huelle)                 # weiche Flanken
        d = 2.0 * np.pi * hoehe / self.rate
        ph = self.phase_klar + d * np.arange(1, n + 1)
        self.phase_klar = float(ph[-1] % (2.0 * np.pi))
        self.klar_pegel = spitze if spitze else getattr(self, "klar_pegel", 0.0)
        klar = np.sqrt(2.0) * float(self.klar_pegel) * form * np.sin(ph)
        m = self.klarton / 100.0
        return (1.0 - m) * orig + m * klar
