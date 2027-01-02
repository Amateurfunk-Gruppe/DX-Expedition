# -*- coding: utf-8 -*-
"""QRZ.com: Seite der Station im Browser öffnen und – mit eigenem QRZ-Zugang – Name, Ort und Locator abfragen.

Abfrage über die XML-Schnittstelle von QRZ.com (https://xmldata.qrz.com/xml/current/): erst Anmeldung mit
Benutzername und Passwort (liefert einen Sitzungsschlüssel), dann je Rufzeichen eine Abfrage. Ohne
„XML Logbook Data“-Abo liefert QRZ nur einen Teil der Felder. Abgefragt wird im Hintergrund, jedes Rufzeichen
höchstens einmal je Programmlauf."""

import re
import threading
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

from PyQt5.QtCore import QObject, QUrl, pyqtSignal
from PyQt5.QtGui import QDesktopServices

ADRESSE = "https://xmldata.qrz.com/xml/current/"
FELDER = ("call", "fname", "name", "nickname", "name_fmt", "addr1", "addr2", "state", "zip", "country", "grid",
          "lat", "lon", "email", "qslmgr", "eqsl", "lotw", "mqsl", "url", "class", "born")


def grundrufzeichen(call):
    """„II2ZME/3“ → „II2ZME“, „DL/PA3XYZ“ → „PA3XYZ“: der Teil mit Ziffer, der am längsten ist."""
    teile = [t for t in (call or "").upper().split("/") if t]
    mit_ziffer = [t for t in teile if re.search(r"[0-9]", t) and re.search(r"[A-Z]", t)]
    return max(mit_ziffer or teile or [""], key=len)


def seite(call):
    return "https://www.qrz.com/db/" + urllib.parse.quote(grundrufzeichen(call))


def seite_oeffnen(call):
    if call:
        QDesktopServices.openUrl(QUrl(seite(call)))


def auswerten(xml_text):
    """Antwort der QRZ-Schnittstelle → (Sitzung, Rufzeichen-Daten). Beides dict, Schlüssel klein."""
    sitzung, daten = {}, {}
    try:
        wurzel = ET.fromstring(xml_text)
    except ET.ParseError as ex:
        return {"Error": "Antwort nicht lesbar (%s)" % ex}, {}
    for knoten in wurzel:
        name = knoten.tag.split("}")[-1]
        if name == "Session":
            for k in knoten:
                sitzung[k.tag.split("}")[-1]] = (k.text or "").strip()
        elif name == "Callsign":
            for k in knoten:
                daten[k.tag.split("}")[-1].lower()] = (k.text or "").strip()
    return sitzung, daten


def name_kurz(d):
    """Rufname für das Feld NAME: Spitzname, sonst der erste Vorname."""
    n = (d.get("nickname") or "").strip() or (d.get("fname") or "").strip()
    return n.split()[0].upper() if n else ""


class Qrz(QObject):
    """Abfragen im Hintergrund. daten(call, dict): dict mit den QRZ-Feldern oder {"fehler": Text}."""
    daten = pyqtSignal(str, object)

    def __init__(self, einst, agent="CW-Konsole"):
        super().__init__()
        self.e = einst
        self.agent = agent
        self.schluessel = None
        self.speicher = {}                    # Rufzeichen → Ergebnis (auch „nicht gefunden“)
        self.laeuft = set()
        self.sperre = threading.Lock()
        self.abo = ""                         # SubExp: Ablauf des Abos oder „non-subscriber“

    def zugang(self):
        return bool(self.e.get("QrzBenutzer", "").strip() and self.e.get("QrzPasswort", ""))

    def zugang_neu(self):
        """Nach Änderung von Benutzer/Passwort: neu anmelden, Fehler vergessen."""
        self.schluessel = None
        self.speicher = {c: d for c, d in self.speicher.items() if "fehler" not in d}

    def abfragen(self, call):
        call = grundrufzeichen(call)
        if not call or not self.zugang():
            return
        if call in self.speicher:
            self.daten.emit(call, self.speicher[call])
            return
        if call in self.laeuft:
            return
        self.laeuft.add(call)
        threading.Thread(target=self._abfrage, args=(call,), daemon=True, name="QRZ").start()

    # ---------- im Hintergrund ----------
    def _holen(self, parameter, post=False):
        daten = urllib.parse.urlencode(parameter)
        if post:
            anfrage = urllib.request.Request(ADRESSE, data=daten.encode("utf-8"), method="POST")
        else:
            anfrage = urllib.request.Request(ADRESSE + "?" + daten)
        anfrage.add_header("User-Agent", self.agent)
        with urllib.request.urlopen(anfrage, timeout=10) as antwort:
            return antwort.read().decode("utf-8", "replace")

    def _anmelden(self):
        s, _ = auswerten(self._holen({"username": self.e.get("QrzBenutzer", "").strip(),
                                      "password": self.e.get("QrzPasswort", ""), "agent": self.agent}, post=True))
        if not s.get("Key"):
            raise RuntimeError(s.get("Error") or "Anmeldung bei QRZ.com fehlgeschlagen")
        self.schluessel = s["Key"]
        self.abo = s.get("SubExp", "")

    def _abfrage(self, call):
        try:
            with self.sperre:
                for versuch in (1, 2):
                    if not self.schluessel:
                        self._anmelden()
                    s, d = auswerten(self._holen({"s": self.schluessel, "callsign": call}))
                    fehler = s.get("Error", "")
                    if not s.get("Key") or re.search(r"session|key", fehler, re.I) and not d:
                        self.schluessel = None          # Sitzung abgelaufen: einmal neu anmelden
                        if versuch == 1:
                            continue
                    break
            if d:
                d["abo"] = self.abo
                if s.get("Message"):
                    d["hinweis"] = s["Message"]
                erg = d
            elif re.search(r"not found", fehler, re.I):
                erg = {"fehler": "bei QRZ.com nicht gefunden", "endgueltig": True}
            else:
                erg = {"fehler": fehler or "keine Daten von QRZ.com"}
        except Exception as ex:                      # Netz, Anmeldung
            erg = {"fehler": str(ex)}
        if "fehler" not in erg or erg.get("endgueltig"):
            self.speicher[call] = erg
        self.laeuft.discard(call)
        self.daten.emit(call, erg)
