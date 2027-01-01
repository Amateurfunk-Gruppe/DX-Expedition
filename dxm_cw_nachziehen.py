# -*- coding: utf-8 -*-
# Aus der CW-Konsole übernommen (Stand 1.0.178) – geändert sind nur die Namen der eingebundenen Module.
"""Feinabstimmung nach einem Klick im Band-Spektrum: das Funkgerät so nachziehen, dass die Station genau auf dem
CW-Ton liegt – dann wird auch genau auf ihrer Frequenz gesendet. Reine Rechnung ohne Fenster: schritt() bekommt,
was Funkgerät und Decoder gerade melden, und sagt, was zu tun ist.

Die Seite, auf der das Funkgerät in CW empfängt, lernt das Nachziehen selbst: wird die Abweichung nach einem
Schritt größer statt kleiner, war die Seite falsch – sie wird umgedreht und gemerkt."""
import dxm_cw_seite as cwk_seite

TOLERANZ = 20.0            # Hz: so genau soll die Station auf dem CW-Ton liegen
RUHE = 0.8                 # s nach dem Abstimmen, bis dem Decoder wieder geglaubt wird
WARTEN = 6.0               # s: so lange auf eine gefasste Station warten
SCHRITTE = 3               # höchstens so viele Korrekturen
GRENZE = 450.0             # Hz: weiter als das wird nie nachgezogen (dann war es eine andere Station)
GLEICH = 15.0              # Hz: zwei Messungen müssen so nah beieinander liegen


class Nachziehen:
    def __init__(self):
        self.aktiv = False
        self.ziel = None                 # dorthin wurde das Funkgerät zuletzt gestellt
        self.t = 0.0                     # wann
        self.nr = 0                      # Korrekturen bisher
        self.vor = None                  # Abweichung vor der letzten Korrektur
        self.summe = 0.0
        self.messung = None              # (Zeit, Ton) – erste von zwei gleichen Messungen
        self.gedreht = False             # in diesem Durchgang wurde die Seite schon einmal umgedreht

    def start(self, hz, jetzt):
        self.aktiv, self.ziel, self.t = True, int(hz), jetzt
        self.nr, self.vor, self.summe, self.messung, self.gedreht = 0, None, 0.0, None, False

    def abbrechen(self):
        self.aktiv = False

    def schritt(self, jetzt, dial, art, lock, ton, soll, sendet):
        """Rückgabe: Liste von Aktionen – ("abstimmen", Hz), ("fertig", Text), ("seite", "usb"/"lsb")."""
        if not self.aktiv:
            return []
        if sendet or art not in ("CW", "CW-R"):
            self.aktiv = False
            return []
        if dial != self.ziel:
            if jetzt - self.t > 1.5:                 # jemand hat inzwischen selbst gedreht
                self.aktiv = False
            return []
        if jetzt - self.t < RUHE:
            self.messung = None
            return []
        if lock not in ("lock", "schwach") or ton is None:
            self.messung = None
            if jetzt - self.t > WARTEN:
                self.aktiv = False
                return [("fertig", "keine Station gefasst – nicht nachgezogen.")]
            return []
        if self.messung is None or abs(ton - self.messung[1]) > GLEICH:
            self.messung = (jetzt, ton)
            return []
        if jetzt - self.messung[0] < 0.3:
            return []
        d = float(ton) - float(soll)
        aus = []
        if self.vor is not None and abs(d) > 1.5 * abs(self.vor) and d * self.vor > 0 and not self.gedreht:
            # die Korrektur hat die Abweichung vergrößert statt beseitigt: das Funkgerät empfängt auf der anderen Seite
            cwk_seite.setzen(cwk_seite.andere())
            self.gedreht = True
            aus.append(("seite", cwk_seite.seite()))
        if abs(d) <= TOLERANZ:
            self.aktiv = False
            return aus + [("fertig", "Station liegt auf dem CW-Ton.")]
        if self.nr >= SCHRITTE:
            self.aktiv = False
            return aus + [("fertig", "nicht genau getroffen (noch %+d Hz) – bitte mit dem Drehregler nachziehen." % round(d))]
        schub = cwk_seite.faktor(art) * d
        if abs(self.summe + schub) > GRENZE and not self.gedreht:
            self.aktiv = False
            return aus + [("fertig", "Station liegt zu weit neben dem Klick – nicht nachgezogen.")]
        self.summe += schub
        self.nr += 1
        self.vor = d
        self.ziel = int(round((dial + schub) / 10.0)) * 10
        self.t = jetzt
        self.messung = None
        return aus + [("abstimmen", self.ziel)]
