# -*- coding: utf-8 -*-
"""Zwei eigene Rufzeichen: Amateurfunk und CB-Funk, sauber getrennt.

Welches gilt, entscheidet allein die Frequenz: im 11-m-Bereich (zwischen 12 m und 10 m, dort liegt kein
Amateurfunkband) das CB-Rufzeichen (Einstellungen → Allgemein, Haken „CB-Funk“), sonst das Amateurfunk-Rufzeichen.
Beim Wechsel über die Grenze wird das Senden beendet und alles Vorbereitete verworfen. Ohne CB-Rufzeichen wird im
11-m-Bereich nicht gesendet, und eine Nachricht mit dem Rufzeichen des anderen Bereichs geht nie hinaus.
Logbuch-Dienste (LoTW, QRZ, Cloudlog …) und PSK Reporter kennen immer nur das Amateurfunk-Rufzeichen."""
import re

from PyQt5.QtGui import QResizeEvent
from PyQt5.QtWidgets import QApplication, QPushButton

from dxm_log import CB_BIS, CB_VON, kern_rufzeichen


def ist_cb(hz):
    return CB_VON * 1e6 <= hz < CB_BIS * 1e6


def saeubern(text):
    return re.sub(r"[^A-Z0-9/]", "", (text or "").upper())


class RufzeichenSteuerung:
    @property
    def ham_call(self):
        """Das Amateurfunk-Rufzeichen (Einstellungen → Allgemein), unabhängig von der Frequenz."""
        return (self.cfg("MyCall") or "").upper().strip()

    @property
    def cb_call(self):
        return saeubern(self.E.m.get("CBRuf")) if self.E.m.get("CBAn", False) else ""

    @property
    def cb_bereich(self):
        return ist_cb(getattr(self, "dial", 0))

    @property
    def my_call(self):
        """Das Rufzeichen, das auf der eingestellten Frequenz gilt."""
        return self.cb_call if self.cb_bereich else self.ham_call

    # ---------- Anzeige ----------
    def ruf_feld_bauen(self):
        self.rufFeld = QPushButton()
        self.rufFeld.setObjectName("rufFeld")
        self.rufFeld.clicked.connect(self.ruf_einstellen)
        self._cb_war = self.cb_bereich
        self.ruf_zeigen()
        return self.rufFeld

    def ruf_zeigen(self):
        if getattr(self, "rufFeld", None) is None:
            return
        cb, ruf = self.cb_bereich, self.my_call
        self.rufFeld.setVisible(bool(self.E.m.get("CBAn", False)) or cb)
        self.rufFeld.setText(("CB: %s" if cb else "%s") % (ruf or "kein Rufzeichen"))
        # die Ecke der Menüleiste wächst nicht mit dem Text: gleich breit genug für beide Rufzeichen
        fm = self.rufFeld.fontMetrics()
        breite = max(fm.horizontalAdvance(t) for t in (self.rufFeld.text(), "CB: " + self.cb_call, self.ham_call, "CB: 13FB006"))
        self.rufFeld.setFixedWidth(int(breite * 1.25) + 24)     # Text ist fett
        farbe = "#b45309" if cb else "#15803d"
        self.rufFeld.setStyleSheet("QPushButton {background-color: %s; color: #ffffff; font-weight: bold; border: 1px solid %s;"
                                   " border-radius: 4px; padding: 2px 10px;}" % ("#b91c1c" if not ruf else farbe, farbe))
        self.rufFeld.setToolTip("Mit diesem Rufzeichen wird auf der eingestellten Frequenz gesendet.\n"
                                "Es wechselt von selbst: 25 bis 28 MHz CB-Funk, sonst Amateurfunk. Klick: Einstellungen.")
        ecke = self.rufFeld.parentWidget()
        if ecke is not None and ecke.parentWidget() is not None:
            ecke.adjustSize()
            leiste = ecke.parentWidget()                # Menüleiste neu anordnen lassen
            QApplication.sendEvent(leiste, QResizeEvent(leiste.size(), leiste.size()))

    def ruf_einstellen(self, *_):
        self.einstellungen("general_tab")

    def ruf_nach_einstellungen(self, vorher):
        """Nach OK in den Einstellungen: ist das gerade gültige Rufzeichen ein anderes?"""
        self.psk_einstellen()
        if self.my_call != vorher:
            self._ruf_gewechselt("Eigenes Rufzeichen jetzt %s." % (self.my_call or "leer"))
        self.ruf_zeigen()

    # ---------- Wechsel ----------
    def ruf_pruefen(self):
        """Nach jeder Frequenzänderung: ist die Grenze zwischen Amateurfunk und CB-Funk überschritten?"""
        if getattr(self, "rufFeld", None) is None or self.cb_bereich == self._cb_war:
            return
        self._cb_war = self.cb_bereich
        if not self.cb_bereich:
            text = "Amateurfunk: Rufzeichen %s." % (self.ham_call or "fehlt")
        elif self.cb_call:
            text = "CB-Funk: Rufzeichen %s." % self.cb_call
        else:
            text = "CB-Funk: kein CB-Rufzeichen eingetragen – nur Empfang."
        self._ruf_gewechselt(text)

    def _ruf_gewechselt(self, text):
        self._modus_wechsel_ruhe()              # Aussendung beenden, Tx aus, QSO und JS8-Warteschlange verwerfen
        self.dxCallEntry.setText("")
        self.dxGridEntry.setText("")
        self.js8Eingabe.setText("")
        self.genStdMsgs()
        self._naechste(6)
        self.empfang_einstellen()
        self.ruf_zeigen()
        self.status(text + " Tx ist aus.", 15000)
        from dxmonitor import log
        log("Eigenes Rufzeichen: %s – %s" % (self.my_call or "(keins)", text))

    # ---------- Sperre ----------
    def ruf_sperre(self, nachricht):
        """Darf diese Nachricht auf dieser Frequenz hinaus? Liefert den Grund, wenn nicht."""
        cb = self.cb_bereich
        if cb and not self.cb_call:
            return "CB-Funk: kein CB-Rufzeichen eingetragen – es wird nicht gesendet (Einstellungen → Allgemein, Haken „CB-Funk“)."
        fremd, eigen = (self.ham_call, self.cb_call) if cb else (self.cb_call, self.ham_call)
        if fremd and kern_rufzeichen(fremd) != kern_rufzeichen(eigen):
            for w in re.split(r"[^A-Z0-9/]+", (nachricht or "").upper()):
                if w and kern_rufzeichen(w) == kern_rufzeichen(fremd):
                    return "%s: %s gehört nicht hierher – nicht gesendet." % ("CB-Funk" if cb else "Amateurfunk", fremd)
        return ""

    def ruf_gesperrt(self, nachricht):
        """Sperre anwenden: Tx aus und Hinweis. True, wenn nicht gesendet werden darf."""
        grund = self.ruf_sperre(nachricht)
        if not grund:
            return False
        self.autoButton.setChecked(False)
        self.status(grund, 20000)
        from dxmonitor import log
        log("Senden gesperrt: %s" % grund)
        return True
