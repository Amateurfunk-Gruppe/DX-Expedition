# -*- coding: utf-8 -*-
"""Was der CW-Decoder über den Funkbetrieb weiß: die gebräuchlichen Abkürzungen und Q-Gruppen (aus der CW-Konsole
übernommen) und die Frage, ob ein Wort ein Rufzeichen ist. Damit trennt der Decoder zusammengeklebt gelesene Wörter
richtig („CQTEST“, „DL1ABC5NN“) und hält Kurzwörter nicht für den Rest eines Rufzeichens."""
import os
import re as _re

import dxm_cty

Q_GRUPPEN = {
    "QRA": "Name der Station", "QRB": "Entfernung", "QRG": "Frequenz", "QRH": "Frequenz schwankt",
    "QRI": "Tonqualität", "QRK": "Verständlichkeit", "QRL": "die Frequenz ist belegt", "QRM": "Störungen durch andere Stationen",
    "QRN": "atmosphärische Störungen", "QRO": "Sendeleistung erhöhen", "QRP": "kleine Leistung",
    "QRQ": "schneller geben", "QRS": "langsamer geben", "QRT": "ich stelle den Sendebetrieb ein", "QRU": "nichts mehr für dich",
    "QRV": "ich bin sendebereit", "QRX": "bitte warten, ich rufe wieder", "QRZ": "wer ruft mich?", "QSA": "Signalstärke",
    "QSB": "Schwund", "QSD": "Tastung fehlerhaft", "QSK": "Mithören zwischen den Zeichen (BK-Betrieb)",
    "QSL": "bestätige Empfang / QSL-Karte", "QSM": "letzte Nachricht wiederholen", "QSO": "Funkverbindung",
    "QSP": "Nachricht weitergeben", "QST": "Nachricht an alle Funkamateure", "QSX": "höre auf …",
    "QSY": "Frequenzwechsel", "QTC": "Nachrichten / Telegramme", "QTH": "Standort", "QTR": "genaue Uhrzeit",
}
ABKUERZUNGEN = {
    "CQ": "allgemeiner Anruf an alle Stationen", "DE": "von", "K": "kommen (an alle)",
    "KN": "kommen – nur die genannte Station", "BK": "Unterbrechung / zurück an dich", "AR": "Spruchende",
    "<AR>": "Spruchende", "SK": "Verkehrsschluss (Ende der Verbindung)",
    "<SK>": "Verkehrsschluss (Ende der Verbindung)", "<KN>": "kommen – nur die genannte Station",
    "<AS>": "bitte warten", "<SN>": "verstanden", "<HH>": "Irrung", "<BK>": "Unterbrechung / zurück an dich",
    "=": "Trennung", "BT": "Pause / Absatz (=)", "TNX": "danke", "TKS": "danke", "TU": "danke", "PSE": "bitte",
    "AGN": "noch einmal", "UR": "dein, euer", "RST": "Empfangsrapport (Lesbarkeit, Stärke, Ton)",
    "5NN": "Rapport 599", "599": "Rapport", "73": "viele Grüße / beste Wünsche", "72": "viele Grüße (QRP)",
    "88": "Liebe und Küsse", "55": "viel Erfolg", "44": "Gruß", "GM": "guten Morgen",
    "GA": "guten Tag / Nachmittag", "GE": "guten Abend", "GN": "gute Nacht", "GD": "guten Tag",
    "FB": "ausgezeichnet, sehr gut", "OM": "Funker", "YL": "Funkerin, Frau", "XYL": "Ehefrau", "ES": "und",
    "FER": "für", "FR": "für", "HR": "hier", "HW": "wie (wie werde ich gehört?)", "CFM": "ich bestätige",
    "NR": "Nummer", "OP": "Funker, Bediener", "NAME": "Name", "WX": "Wetter", "PWR": "Sendeleistung",
    "ANT": "Antenne", "RIG": "Funkgerät, Station", "DR": "lieber, liebe", "VY": "sehr",
    "GL": "viel Glück, viel Erfolg", "GB": "auf Wiederhören", "CU": "bis bald", "CUL": "bis später",
    "CUAGN": "auf Wiederhören / bis zum nächsten Mal", "SRI": "Entschuldigung", "NIL": "nichts",
    "RR": "verstanden", "R": "verstanden", "EE": "Tschüss (dit dit)", "HI": "Lachen (haha)", "UP": "höher (Split)",
    "DX": "große Entfernung / Fernverbindung", "TEST": "Contest", "POTA": "Parks on the Air",
    "SOTA": "Summits on the Air", "WWFF": "World Wide Flora & Fauna", "IOTA": "Islands on the Air", "MNI": "viele",
    "HPE": "hoffe", "ABT": "ungefähr, etwa", "INFO": "Information", "LOC": "Locator", "UTC": "Weltzeit",
    "AS": "bitte warten", "SN": "verstanden", "OK": "in Ordnung", "AWDH": "auf Wiederhören",
    "AWDS": "auf Wiedersehen", "BCNU": "bis bald", "NW": "jetzt", "SIG": "Signal", "SIGS": "Signale", "GUD": "gut",
    "HV": "habe", "WL": "werde", "BTU": "zurück an dich", "CPY": "aufnehmen, verstehen", "MSG": "Nachricht",
    "VIA": "über", "BURO": "QSL-Büro", "BUREAU": "QSL-Büro", "DIR": "direkt", "DIREKT": "direkt",
    "33": "Grüße (unter Funkerinnen)", "OT": "erfahrener Funkamateur", "DANKE": "danke",
    "CL": "ich schließe meine Funkstation", "ADR": "Anschrift", "B4": "vorher, bereits",
    "CONDX": "Ausbreitungsbedingungen", "CPI": "aufnehmen, verstehen", "LID": "schlechter, rücksichtsloser Funker",
    "RPT": "wiederholen / Empfangsbericht", "RX": "Empfänger", "TX": "Sender", "URS": "deines",
    "99": "verschwinde (Frequenz verlassen)",
}


AMATEUR = _re.compile(r"^([A-Z0-9]{1,4}/)?([0-9][A-Z]|[A-Z][0-9A-Z]?)([0-9]{1,4})[A-Z]{1,4}(/[A-Z0-9]{1,4})?$")
_WIE_RAPPORT = _re.compile(r"[3-5][1-9]9")          # „599“, „579“: ein Rapport, keine Zahl eines Sonderrufzeichens


def ist_rufzeichen(call):
    """Sieht wie ein Amateurfunk-Rufzeichen aus? Sonderrufzeichen tragen oft eine mehrstellige Zahl („DA100LH“,
    „DL75DARC“) – bis vier Ziffern gelten; nur ein Rapport an dieser Stelle („UR599FB“, zusammengeklebt gelesen)
    ist kein Rufzeichen."""
    m = AMATEUR.match((call or "").upper())
    if not m:
        return False
    return not (len(m.group(3)) >= 3 and _WIE_RAPPORT.fullmatch(m.group(3)))


_CTY = None


def laden():
    """Die Länderliste des Programms (cty.dat), einmal geladen: Ein Rufzeichen gilt nur, wenn sein Präfix ein Land hat."""
    global _CTY
    if _CTY is None:
        hier = os.path.dirname(os.path.abspath(__file__))
        _CTY = dxm_cty.Cty(os.path.join(hier, "cty.dat"), os.path.join(hier, "meta.json"))
    return _CTY
