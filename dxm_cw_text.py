# -*- coding: utf-8 -*-
# Aus der CW-Konsole übernommen (Stand 1.0.178) – geändert sind nur die Namen der eingebundenen Module.
"""Aufbereitung des Empfangstextes für die Anzeige (der gelesene Text selbst bleibt unverändert):

berichtigen(): Ein Wort, das mehrmals kurz hintereinander kommt (CQ CQ CQ, ein Rufzeichen zwei- oder dreimal,
TEST TEST TEST), ist der Vergleich für ein einzelnes Wort daneben, das sich davon nur wenig unterscheidet – ein
Element zu viel oder zu wenig, ein Punkt statt Strich oder eine Buchstabenpause an der falschen Stelle
(„T5T“ statt „TEST“, „DL5ÇM“ statt „DL5KIM“). Solche Wörter werden durch das wiederholte ersetzt.

bedeutung(): deutsche Bedeutung von CQ, Q-Gruppen und den üblichen Abkürzungen im Funkbetrieb."""

import functools
import re
import sys

import dxm_cw_morse as cwk_morse

FENSTER = 6            # so viele Wörter davor und danach zählen als „kurz hintereinander“

_EINHEIT = re.compile(r"<[A-Z]{2,3}>|.")


@functools.lru_cache(maxsize=8192)
def elemente(wort):
    """Punkte und Striche eines Wortes ohne Buchstabenpausen; None, wenn ein Zeichen unbekannt ist."""
    teile = []
    for z in _EINHEIT.findall(wort.upper()):
        m = cwk_morse.zeichen_zu_muster("<BT>" if z == "=" else z)
        if not m:
            return None
        teile.append(m)
    return "".join(teile)


def _abstand(a, b, grenze):
    """Levenshtein-Abstand, abgebrochen, sobald er die Grenze sicher übersteigt."""
    if abs(len(a) - len(b)) > grenze:
        return grenze + 1
    vor = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        neu = [i] + [0] * len(b)
        for j, cb in enumerate(b, 1):
            neu[j] = min(vor[j] + 1, neu[j - 1] + 1, vor[j - 1] + (ca != cb))
        if min(neu) > grenze:
            return grenze + 1
        vor = neu
    return vor[-1]


def _aehnlich(x, y):
    """Kann x eine falsch gelesene Fassung von y sein?"""
    if x == y or len(y) < 2:
        return False
    ex, ey = elemente(x), elemente(y)
    if ex is None or ey is None:
        return False
    if ex == ey:
        return True                        # nur die Buchstabenpausen anders verteilt
    if x.isdigit() and y.isdigit():
        return False                       # Zahlen (Rapport, Nummer) nicht angleichen
    grenze = 1 if len(ey) < 12 else 2
    if _abstand(ex, ey, grenze) <= grenze:
        return True
    # gleich lang und nur ein Buchstabe anders (Rufzeichen: „DG8WB“ statt „DG8WA“)
    return len(x) == len(y) >= 4 and sum(a != b for a, b in zip(x, y)) == 1


def _kein_call(x):
    """Kann so kein Rufzeichen sein (Umlaut darin, z. B. „II2ZME/Ü“ statt „II2ZME/3“)?"""
    return any(c.isalpha() and not c.isascii() for c in x)


def berichtigen(woerter, bekannt=()):
    """woerter: Liste von Wörtern. Rückgabe: gleich lange Liste, berichtigte Wörter ausgetauscht.
    bekannt: Rufzeichen, die im Empfang schon mehrmals richtig kamen – ein Wort, das so kein Rufzeichen sein kann
    („II2ZME/Ü“), wird durch ein ähnliches bekanntes ersetzt, auch wenn es in dieser Zeile nur einmal steht."""
    w = [x.upper() for x in woerter]
    aus = list(woerter)
    bek = {b.upper() for b in bekannt}
    for i, x in enumerate(w):
        if len(x) < 2:
            continue
        if _rapport_nah(x) and i > 0 and (w[i - 1] in ("UR", "RST", "TU", "R") or _RAPPORT_RE.fullmatch(w[i - 1])
                                          or (any(c.isdigit() for c in w[i - 1]) and not _kein_call(w[i - 1]))):
            aus[i] = "5NN"                 # „DN9REH 5DN“: der Rapport 5NN mit einem Punkt zu viel gelesen
            continue
        von, bis = max(0, i - FENSTER), min(len(w), i + FENSTER + 1)
        umgebung = w[von:i] + w[i + 1:bis]
        if umgebung.count(x) >= 1:
            continue                       # kommt selbst mehrmals: so gemeint
        kand = {}
        for y in umgebung:
            if y != x:
                kand[y] = kand.get(y, 0) + 1
        beste = None
        for y, n in sorted(kand.items(), key=lambda yn: -yn[1]):
            if n >= 2 and _aehnlich(x, y):
                beste = y
                break
        if not beste and _kein_call(x) and any(c.isdigit() for c in x):
            for y in sorted(bek | set(kand)):
                if not _kein_call(y) and _aehnlich(x, y):
                    beste = y
                    break
        if beste:
            aus[i] = beste
    return aus


# ---------------------------------------------------------------------------
# Übersetzung
# ---------------------------------------------------------------------------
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
Q_FRAGEN = {"QRL": "ist die Frequenz frei?"}      # Frage, die nicht nur die Aussage mit „?“ ist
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


# ABKUERZUNGEN oben ist der harte Kern: er gilt für das Geben (KLARTEXT → CW), für den Decoder und die Ampel.
# Für das Übersetzen im Klartext und für den Knopf GOOGLE gilt die große Liste ABKUERZUNGEN_ALLE (weiter unten).
# Weitere gebräuchliche Abkürzungen (international und deutsch):
_MEHR = {
    "BTR": "besser", "BUG": "halbautomatische Taste", "CLG": "rufe", "CONGRATS": "Glückwunsch", "CONDS": "Ausbreitungsbedingungen",
    "DSW": "auf Wiedersehen", "DWN": "abwärts, tiefer", "ELE": "Elemente", "FREQ": "Frequenz", "GND": "Erde, Erdung",
    "KEY": "Morsetaste", "LOG": "Logbuch", "LSN": "höre, hören", "MGR": "QSL-Manager", "QSLL": "QSL-Karte folgt nach Erhalt deiner",
    "RCVR": "Empfänger", "RCVD": "empfangen", "RFI": "Funkstörung", "RPRT": "Rapport", "SKED": "Verabredung", "STN": "Station",
    "SUM": "etwas, einige", "SWL": "Kurzwellenhörer", "SWR": "Stehwellenverhältnis", "TEMP": "Temperatur", "TRX": "Funkgerät",
    "TXT": "Text", "UFB": "ganz ausgezeichnet", "VFB": "sehr gut", "VERT": "Vertikalantenne", "WID": "mit", "WKD": "gearbeitet",
    "WKG": "arbeite", "WPM": "Wörter pro Minute", "WRK": "arbeiten", "XCVR": "Funkgerät", "XMAS": "Weihnachten", "XMTR": "Sender",
    "XTAL": "Quarz", "YRS": "Jahre", "HNY": "frohes neues Jahr", "HPY": "froh, glücklich", "BEAM": "Richtantenne",
    "YAGI": "Yagi-Antenne", "VFO": "Abstimmung (VFO)", "ATU": "Antennentuner", "PEP": "Spitzenleistung", "HAM": "Funkamateur",
    "ANI": "irgendein", "GLD": "erfreut", "HRD": "gehört", "CUD": "konnte", "WUD": "würde", "SHUD": "sollte", "TMW": "morgen",
    "NITE": "Nacht", "WKND": "Wochenende", "FRD": "Freund", "PSED": "erfreut", "PROP": "Ausbreitung", "MTR": "Meter",
    "MTRS": "Meter", "OPR": "Funker", "BCUZ": "weil", "DNT": "nicht", "FWD": "vorwärts", "HVE": "habe", "OVR": "kommen",
    "SEZ": "sagt", "TRU": "durch", "THRU": "durch", "YDAY": "gestern", "2DAY": "heute", "TDA": "heute", "KNW": "weiß",
    "LTR": "später", "PLS": "bitte", "SED": "sagte", "TFC": "Funkverkehr", "TIL": "bis", "TKU": "danke dir", "WAT": "was",
    "WEN": "wann", "BTE": "bitte", "LBR": "lieber", "GLW": "Glückwunsch", "VLN": "vielen", "FRO": "frohe", "TNKS": "danke",
    "THX": "danke", "CONDX": "Ausbreitungsbedingungen", "AGE": "Alter", "PWR": "Sendeleistung",
}


def bedeutung(wort, alle=True):
    """Deutsche Bedeutung eines Wortes oder None. Q-Gruppen auch mit „?“ dahinter.
    alle=False: nur der harte Kern (für das Geben), sonst die große Liste."""
    w = wort.upper().strip()
    if not w:
        return None
    frage = w.endswith("?") and len(w) > 1
    k = w[:-1] if frage else w
    if frage and k in Q_FRAGEN:
        return _d(Q_FRAGEN[k])
    if k in Q_GRUPPEN:
        b = _d(Q_GRUPPEN[k])
        if frage and not b.endswith("?"):
            b += "?"
        return b
    return _d((ABKUERZUNGEN_ALLE if alle else ABKUERZUNGEN).get(w))


# Telegrafie-Abkürzungen im Amateurfunkdienst nach der Liste von DK5KE (https://www.qsl.net/dk5ke/abk.html), dazu
# Q-Gruppen des Amateurfunks und alte deutsche Q-Gruppen. Was oben schon steht, behält seine Bedeutung.
_DK5KE = {
    "2NITE": "heute abend", "600R": "Telefon (600 Ohm)", "ABT": "ungefähr", "ADS": "Anschrift",
    "AFSK": "Niederfrequenzumtastung", "AFU": "Amateurfunk",
    "AGBP": "immer gutes Messing klopfen (Gruß der AGCW-Mitglieder)", "AGC": "automatische Lautstärkeregelung",
    "AGN": "wieder", "ALC": "automatische Pegel-Regelung", "ANT": "Antenne", "ATU": "Antennenabstimmgerät",
    "ATV": "Amateur-Fernsehen", "AVC": "automatische Lautstärkeregelung", "AWARD": "Amateurfunk-Diplom",
    "AWDH": "auf Wiederhören", "BCI": "Rundfunk-Störungen", "BCL": "Rundfunkhörer",
    "BCNU": "ich hoffe, dich wieder zu treffen", "BFO": "Überlagerungsoszillator", "BPM": "Buchstaben pro Minute",
    "BTR": "besser", "BTU": "zurück zu dir/ Ihnen", "BUG": "halb-automatische Taste", "CFM": "Bestätigung",
    "CONDS": "Bedingungen", "CONDX": "dx-Bedingungen", "CPI": "aufnehmen",
    "CUAGN": "ich hoffe, dich wieder zu treffen", "CUL": "ich rufe Sie später",
    "CWFE": "CW für immer! (Verabschiedungsgruß)", "DKS": "danke sehr", "DWN": "abwärts, hinab",
    "ELBUG": "elektronische Taste", "ERE": "hier", "ESB": "Einseitenband", "EXCUS": "Entschuldigung", "FER": "für",
    "FONE": "Telefonie", "FRD": "Freund", "FRM": "von", "FSK": "Frequenzumtastung", "GLD": "erfreut",
    "GND": "Erdpotential", "GUD": "gut", "HNY": "Frohes neues Jahr", "HPE": "ich hoffe", "HRD": "gehört",
    "HZL": "herzlich", "IARU": "Internationale Amateur Radio Union", "INFO": "Information",
    "INPT": "Eingangsleistung", "IRC": "internationaler Antwortschein", "LBR": "lieber", "LID": "schlechter Operator",
    "LIS": "lizenziert", "LOG": "Stationstagebuch", "LSB": "unteres Seitenband", "LSN": "hören", "LTR": "später",
    "LUF": "niedrigste brauchbare Frequenz", "MNI": "viele", "MOM": "Augenblick warten", "MSG": "Nachricht",
    "MTR": "Messwerk", "MUF": "höchste brauchbare Frequenz", "NIL": "nichts", "NIX": "nichts", "OSC": "Oszillator",
    "OUTPT": "Ausgangsleistung", "PEP": "Hüllkurvenspitzenleistung", "PSE": "bitte", "PWR": "Leistung",
    "RCVD": "empfangen", "RCVR": "Empfänger", "RFI": "Funkstörungen", "RIG": "Stationseinrichtung", "RPRT": "Bericht",
    "RPT": "wiederholen", "RTTY": "Funk-Fernschreiben", "SAE": "Umschlag mit eigener Adresse",
    "SASE": "freigemachter Umschlag mit eigener", "SHF": "Zentimeterwellenbereich", "SIGS": "Zeichen",
    "SKED": "Verabredung", "SRI": "leider", "SSB": "Einseitenband", "SSTV": "Schmalbandfernsehen", "STN": "Station",
    "SUM": "etwas, ein wenig", "SWL": "Kurzwellenhörer", "SWR": "Stehwellenverhältnis", "TBS": "Röhren",
    "TEMP": "Temperatur", "TEST": "Versuch (auch Kontest-Anruf)", "TFC": "Funkverkehr", "TKS": "danke",
    "TMW": "morgen", "TNX": "danke", "TRCVR": "Sendeempfänger", "TRX": "Sendeempfänger", "TVI": "Fernsehstörungen",
    "TXT": "Text", "UFB": "ganz ausgezeichnet", "UHF": "Dezimeterwellenbereich", "UNLIS": "unlizenziert",
    "USB": "oberes Seitenband", "UTC": "koordinierte Weltzeit", "VFO": "variabler Oscillator", "VHF": "UKW-Bereich",
    "VLN": "vielen", "WID": "mit", "WKD": "gearbeitet", "WPM": "Wörter pro Minute", "WTTS": "Watt",
    "XCUS": "Entschuldigung", "XMAS": "Weihnachten", "XMTR": "Sender", "XTAL": "Quarz", "XYL": "Ehefrau",
}
_Q_AMATEUR = {
    "QAZ": "Funkstelle wegen Gewitter ausgeschaltet", "QJB": "nachprüfen", "QKN": "richtig",
    "QKP": "ich habe dich nicht gerufen", "QKÖ": "ich rufe dich schon lange vergeblich", "QKÜ": "frei",
    "QLB": "mehr Sorgfalt", "QLH": "falsch", "QLJ": "ich verlasse diese Welle", "QLR": "Wachleiter soll tasten",
    "QLZ": "nicht dazwischenfunken", "QNZ": "Wortabstände einhalten", "QOI": "Versuch", "QOZ": "Nachricht",
    "QPU": "besser aufpassen", "QQQ": "ich muss den Funkverkehr sofort abbrechen, Erklärung folgt",
    "QRAR": "meine Anschrift im Callbook stimmt", "QRMER": "Störer", "QRPP": "besonders kleine Sendeleistung",
    "QRQQ": "besonders schnell geben", "QRR": "Notzeichen (an Land)", "QRRR": "Notsignal im Amateurfunk",
    "QRSS": "besonders langsam geben", "QRUF": "ruf am Telefon an", "QSLN": "ich möchte keine QSL-Karte",
    "QSUF": "ruf mich am Telefon an", "QXD": "Meldung", "QXG": "besser geben", "QXK": "gehört", "QXP": "erledigt",
    "QXQ": "unbekannt", "QXZ": "Funkzucht", "QYG": "Übung", "QYL": "unmöglich", "QYP": "nicht gleichzeitig geben",
    "QZC": "ich gehe auf Telefonie", "QZE": "deine Sendefrequenz ist zu hoch",
    "QZF": "deine Sendefrequenz ist zu niedrig", "QZP": "Sendestörung", "QZR": "ich werde übermitteln an",
    "QZT": "Empfängerstörung", "QZX": "Funkübung beendet", "QÖF": "achte auf", "QÖG": "abstimmen",
    "QÖÜ": "schneller melden", "ZAP": "bitte den Empfang bestätigen",
}
# Kürzel mit ein oder zwei Zeichen. Sie werden im Klartext mit übersetzt, zählen aber nicht als Beleg dafür, dass
# ein Stück lesbar ist – so kurze Buchstabenfolgen entstehen auch in falsch gelesenem Text.
ABKUERZUNGEN_KURZ = {
    "33": "Grüße unter Funkerinnen", "44": "Gruß der WFF-Funker", "55": "viel Erfolg (deutsche Abkürzung)",
    "72": "Gruß der QRP-Funker", "73": "viele Grüße", "88": "Liebe und Küsse", "99": "verschwinde",
    "AC": "Wechselstrom", "AF": "Niederfrequenz", "B4": "bevor", "BD": "schlecht", "BK": "Zwischenruf",
    "CL": "ich schließe meine Funkstelle", "CO": "Quarzoszillator", "CQ": "allgemeiner Anruf",
    "CW": "Morse-Telegrafie", "DC": "Gleichstrom", "DE": "von (vor Rufzeichen)", "DK": "danke", "DR": "lieber",
    "DX": "große Entfernung", "EL": "Elemente", "ES": "und", "FB": "ausgezeichnet", "FM": "Frequenzmodulation / von",
    "FR": "für", "GA": "guten Abend", "GB": "leben Sie wohl", "GD": "gut / guten Tag", "GE": "guten Abend",
    "GL": "viel Glück", "GM": "guten Morgen", "GN": "gute Nacht", "GP": "Groundplane-Antenne", "GT": "guten Tag",
    "HF": "Hochfrequenz / Kurzwelle (3 bis 30 MHz)", "HI": "lachen", "HR": "hier", "HT": "Hochspannung",
    "HW": "wie (werde ich gehört)?", "I": "ich", "IF": "Zwischenfrequenz", "IK": "ich",
    "KA": "Beginn der Übermittlung", "LF": "niedrige Frequenz", "LW": "Langdraht-Antenne", "NF": "Niederfrequenz",
    "NR": "nahe", "NW": "jetzt", "OB": "alter Junge", "OK": "alles in Ordnung", "OM": "Anrede (Funkamateur)",
    "OP": "Funker", "OT": "langjähriger Funkamateur", "PA": "Endstufe", "R": "richtig", "RC": "längere Unterhaltung",
    "RF": "Hochfrequenz", "RX": "Empfänger", "SN": "bald", "SU": "Bis dann! (Verabschiedungsgruß)",
    "TU": "Danke dir/ihnen", "TX": "Sender", "U": "Sie, du", "UR": "Ihr, dein", "VE": "verstanden", "VL": "viel",
    "VY": "sehr", "WL": "will, werde", "WX": "Wetter", "YL": "Fräulein, Frau",
}


ABKUERZUNGEN_KURZ.update({"FM": "von", "HF": "Kurzwelle", "CS": "Rufzeichen", "NO": "nein", "QRD": "Fahrtziel und Herkunft", "QSV": "Reihe V zum Abstimmen senden"})
_MEHR.update({"MIN": "Minuten", "NET": "Funknetz", "REF": "Referenz", "SURE": "sicher"})
ABKUERZUNGEN_ALLE = {}
for _tab in (ABKUERZUNGEN_KURZ, _Q_AMATEUR, _DK5KE, _MEHR, ABKUERZUNGEN):       # der Kern gilt zuletzt und gewinnt
    ABKUERZUNGEN_ALLE.update(_tab)


# Sprache des Klartexts. Deutsch wie bisher; bei der Oberfläche auf Englisch kommen die Bedeutungen und die Sätze
# englisch – die Tabelle dazu steht in cwk_text_en (deutsche Bedeutung → englische). Was dort fehlt, bleibt deutsch.
_EN = None


def sprache(code):
    """Klartext auf Deutsch („de“) oder Englisch („en“). Gilt sofort für alle neuen Sätze."""
    global _EN
    if code == "en":
        import dxm_cw_text_en as cwk_text_en
        _EN = cwk_text_en.EN
    else:
        _EN = None
    _satz.cache_clear()
    eng = sys.modules.get("dxm_cw_englisch")
    if eng is not None:
        eng._stueck.cache_clear()
        eng._block.cache_clear()


def englisch():
    return _EN is not None


def _d(text):
    """Eine deutsche Bedeutung oder Satzvorlage in der Sprache des Klartexts."""
    return _EN.get(text, text) if _EN and text else text


def erste_bedeutung(wort):
    """Kurze Bedeutung für einen Satz: bei „lieber, liebe“ oder „Sender / Empfänger (…)“ nur das Erste."""
    b = _d(ABKUERZUNGEN_ALLE.get((wort or "").upper()))
    if not b:
        return None
    return b.split("(")[0].split(",")[0].split(" / ")[0].strip() or None


# ---------------------------------------------------------------------------
# Übersetzung eines ganzen Durchgangs in einen deutschen Satz
# ---------------------------------------------------------------------------
_RAPPORT_RE = re.compile(r"[1-5][1-9AENT][1-9NT]")
_ZAHL_RE = re.compile(r"[0-9TNAE]{1,4}")
_CQ_ZUSATZ = {"POTA": " aus einem Park (POTA)", "SOTA": " von einem Gipfel (SOTA)",
              "WWFF": " aus einem Naturschutzgebiet (WWFF)", "IOTA": " von einer Insel (IOTA)",
              "TEST": " im Contest", "DX": " an weit entfernte Stationen"}
_DANKE_FUER = {"CALL": "den Anruf", "QSO": "die Verbindung", "RPRT": "den Rapport", "RPT": "den Rapport",
               "INFO": "die Information", "QSL": "die QSL-Karte", "NICE": "die nette Verbindung", "FB": "die gute Verbindung"}
_EINZELN = {
    "GM": "guten Morgen", "GA": "guten Tag", "GD": "guten Tag", "GE": "guten Abend", "GN": "gute Nacht",
    "TNX": "danke", "TKS": "danke", "TU": "danke", "73": "viele Grüße", "72": "viele Grüße", "88": "Liebe und Küsse",
    "BK": "zurück an dich", "K": "bitte kommen", "KN": "bitte kommen – nur die gerufene Station",
    "<KN>": "bitte kommen – nur die gerufene Station", "AR": "Ende der Nachricht", "<AR>": "Ende der Nachricht",
    "+": "Ende der Nachricht", "SK": "Ende der Verbindung", "<SK>": "Ende der Verbindung",
    "EE": "tschüss", "R": "verstanden", "RR": "verstanden", "FB": "sehr gut", "OK": "in Ordnung",
    "AGN": "nochmal", "PSE": "bitte", "SRI": "Entschuldigung", "HI": "(lacht)", "GL": "viel Glück",
    "CUAGN": "bis zum nächsten Mal", "CUL": "bis später", "CU": "bis bald", "ES": "und", "VY": "sehr",
    "NIL": "nichts gehört", "<AS>": "bitte warten", "AS": "bitte warten", "<HH>": "Irrung", "HW": "wie hörst du mich",
    "HW?": "wie hörst du mich?", "?": "bitte wiederholen?", "TEST": "Contest", "UP": "ich höre höher (Split)",
    "DR": "lieber", "OM": "Funkfreund", "YL": "Funkerin", "MNI": "viele", "HPE": "hoffe",
    "WX": "Wetter", "PWR": "Leistung", "ANT": "Antenne", "RIG": "Funkgerät", "<SN>": "verstanden",
    "CFM": "bestätige",
    "AWDH": "auf Wiederhören", "AWDS": "auf Wiedersehen", "GB": "auf Wiederhören", "BCNU": "bis bald",
    "NW": "jetzt", "SIG": "Signal", "SIGS": "Signale", "GUD": "gut", "HV": "habe", "WL": "werde",
    "BTU": "zurück an dich", "CPY": "aufgenommen", "MSG": "Nachricht", "VIA": "über", "BURO": "QSL-Büro",
    "BUREAU": "QSL-Büro", "DIR": "direkt", "DIREKT": "direkt", "33": "Grüße (unter Funkerinnen)",
    "OT": "erfahrener Funkamateur", "DANKE": "danke", "MY": "mein", "FRM": "aus", "FROM": "aus", "ALL": "alles",
    "CLOUDY": "bewölkt", "SUNNY": "sonnig", "RAIN": "Regen", "RAINY": "regnerisch", "SNOW": "Schnee",
    "WINDY": "windig", "FOG": "Nebel", "FOGGY": "neblig", "COLD": "kalt", "WARM": "warm", "HOT": "heiß",
    "TUNED": "abgestimmt", "DOUBLET": "Doublet", "DIPOLE": "Dipol", "BEAM": "Beam", "VERTICAL": "Vertikal",
    "YAGI": "Yagi", "LOOP": "Loop", "WIRE": "Draht", "AGE": "Alter", "YRS": "Jahre", "CL": "ich schließe meine Funkstation",
    "ADR": "Anschrift", "B4": "vorher", "TEMP": "Temperatur", "CONDX": "Ausbreitungsbedingungen", "CPI": "aufgenommen",
    "LID": "schlechter Funker", "RPT": "Rapport", "RX": "Empfänger", "TX": "Sender", "URS": "deines",
    "99": "verschwinde (Frequenz verlassen)", "55": "viel Erfolg", "HR": "hier", "UR": "dein", "FER": "für",
    "NR": "Nummer", "INFO": "Information", "XYL": "Ehefrau", "DX": "Fernverbindung", "ABT": "ungefähr",
}
_SATZENDE = ("=", "BT", "<BT>", "-")        # auch der Gedankenstrich trennt Sätze
# Grüße und Wünsche, wie sie am Ende eines QSOs gegeben werden (und wie KLARTEXT → CW sie schreibt)
_WENDUNG = {
    ("ALL", "THE", "BEST"): "alles Gute", ("MERRY", "XMAS"): "frohe Weihnachten", ("MRI", "XMAS"): "frohe Weihnachten",
    ("MERRY", "CHRISTMAS"): "frohe Weihnachten", ("HAPPY", "XMAS"): "frohe Weihnachten",
    ("HAPPY", "EASTER"): "frohe Ostern", ("HPY", "EASTER"): "frohe Ostern", ("HAPPY", "HOLIDAYS"): "schöne Feiertage",
    ("HAPPY", "NEW", "YEAR"): "frohes neues Jahr", ("HPY", "NEW", "YEAR"): "frohes neues Jahr",
    ("NEW", "YEARS", "EVE"): "Silvester", ("NEW", "YEAR"): "Neujahr",
    ("NICE", "DAY"): "einen schönen Tag", ("NICE", "EVENING"): "einen schönen Abend",
    ("NICE", "SUNDAY"): "einen schönen Sonntag", ("NICE", "WEEKEND"): "ein schönes Wochenende",
    ("STAY", "HEALTHY"): "bleib gesund", ("WISH", "U"): "wünsche dir", ("WISH", "YOU"): "wünsche dir",
    ("I", "WISH", "U"): "ich wünsche dir", ("I", "WISH", "YOU"): "ich wünsche dir",
    ("TO", "UR", "FAMILY"): "deiner Familie", ("UR", "FAMILY"): "deiner Familie",
    ("TO", "YOUR", "FAMILY"): "deiner Familie", ("YOUR", "FAMILY"): "deiner Familie",
    ("SAME", "TO", "U"): "gleichfalls", ("SAME", "TO", "YOU"): "gleichfalls",
    ("MUST", "QRT", "NW"): "ich muss jetzt Schluss machen", ("MUST", "QRT"): "ich muss Schluss machen",
    ("FROHE", "WEIHNACHTEN"): "frohe Weihnachten", ("FROHES", "FEST"): "frohes Fest",
    ("FROHES", "NEUES", "JAHR"): "frohes neues Jahr", ("GUTEN", "RUTSCH"): "guten Rutsch",
}
_WENDUNG_MAX = max(len(k) for k in _WENDUNG)
_WUNSCH = {"FAMILY": "Familie", "HEALTH": "Gesundheit", "HEALTHY": "gesund", "WEEKEND": "Wochenende",
           "EASTER": "Ostern", "MERRY": "froh", "HAPPY": "froh", "HOLIDAYS": "Feiertage", "CHRISTMAS": "Weihnachten",
           "WISH": "wünsche", "MUST": "muss",
           # deutsche Grüße im Klartext: bleiben, wie sie sind
           "FROHE": "frohe", "FROHES": "frohes", "WEIHNACHTEN": "Weihnachten", "FEST": "Fest", "RUTSCH": "Rutsch",
           "GUTEN": "guten", "CIAO": "ciao", "SERVUS": "servus", "GRUESSE": "Grüße", "GRUSS": "Gruß"}


@functools.lru_cache(maxsize=8192)
def _ist_rufzeichen(w):
    try:
        import dxm_cw_decoder as cwk_decoder
        return bool(cwk_decoder._CALL_STRENG.fullmatch(w.split("/")[0] if "/" in w and len(w.split("/")[0]) >= 3 else w)
                    and cwk_decoder._ist_call(w.split("/")[0] if "/" in w else w))
    except Exception:
        return False


_RAPPORT_NAH = re.compile(r"5[N9][DKTG]|5[DKTG][N9]")


def _rapport_nah(w):
    """Ein knapp verlesener Rapport 5NN: eines der beiden N kam mit einem Element zu viel oder zu wenig an
    („5DN“, „5NK“, „5TN“) – das N ist „lang kurz“, D „lang kurz kurz“, K „lang kurz lang“, T „lang“, G „lang lang kurz“."""
    return bool(_RAPPORT_NAH.fullmatch(w or "")) and not _RAPPORT_RE.fullmatch(w)


def _rapport(w):
    """„5NN“ → „599“ (Kurzziffern: N = 9, T = 0, A = 1, E = 5)."""
    return w.translate(str.maketrans("NTAE", "9015"))


def _ohne_wiederholung(woerter):
    """Wiederholungen weg: „CQ CQ CQ“ → „CQ“, auch Gruppen: „CQ DX CQ DX“ → „CQ DX“."""
    aus = []
    for w in woerter:
        aus.append(w)
        for n in (1, 2, 3):
            if len(aus) >= 2 * n and aus[-n:] == aus[-2 * n:-n]:
                del aus[-n:]
                break
    return aus


def _bekannt_wort(x):
    k = x[:-1] if x.endswith("?") and len(x) > 1 else x
    return k in Q_GRUPPEN or x in _EINZELN or x in _SATZENDE or x in ("DE", "CQ", "QRZ?")


def _aufraeumen(w):
    """Gestörte Stücke um die Rufzeichen herum ordnen, bevor übersetzt wird:
    - einzeln gegebene Zeichen, die zusammen ein Rufzeichen der Zeile sind („D K 4 A C“ → DK4AC)
    - ein falsch gelesenes Rufzeichen, das einem häufigeren der Zeile gleicht (DK4IC → DK4AC)
    - Rufzeichen in einem verklebten Stück („CH<KN>NDK4AC“ → DK4AC)"""
    zahl = {}
    for x in w:
        if _ist_rufzeichen(x):
            zahl[x] = zahl.get(x, 0) + 1
    if not zahl:
        return w
    calls = sorted(zahl, key=lambda c: -zahl[c])
    aus, i = [], 0
    while i < len(w):
        x = w[i]
        # Lauf aus kurzen Stücken, der zusammen ein Rufzeichen ergibt (längster zuerst)
        treffer = None
        if len(x) <= 3:
            for j in range(min(len(w), i + 8), i + 1, -1):
                if any(len(t) > 3 for t in w[i:j]):
                    continue
                zusammen = "".join(w[i:j])
                for c in calls:
                    if zusammen == c or elemente(zusammen) == elemente(c) is not None:
                        treffer = (c, j)
                        break
                if treffer:
                    break
        if treffer:
            aus.append(treffer[0])
            i = treffer[1]
            continue
        if x in zahl:
            besser = [c for c in calls if (zahl[c] > zahl[x] or (_kein_call(x) and not _kein_call(c)))
                      and _aehnlich(x, c)]
            aus.append(besser[0] if besser else x)
        elif not _bekannt_wort(x) and len(x) >= 4 and not x.endswith("?"):     # „DL3NM?“ bleibt eine Rückfrage
            drin = [c for c in calls if c in x and len(x) - len(c) <= 7]
            aus.append(drin[0] if drin else x)
        else:
            aus.append(x)
        i += 1
    return aus


def satz(text, streng=False, alles=False):
    """Einen Durchgang („CQ CQ CQ DE DN9REH DN9REH PSE K“) als deutschen Satz („Allgemeiner Anruf an alle Stationen
    von DN9REH, bitte kommen“). Leer, wenn nichts Bekanntes darin steht (Störungen, ein einzelner Buchstabe).
    streng: für ein Stück mitten aus einem gestörten Durchgang – dort reicht ein einzelnes bekanntes Wort nicht,
    und das Bekannte muss überwiegen.
    alles: der eigene, getippte Text – daran ist nichts unlesbar. Jedes Wort bleibt stehen, übersetzt oder so, wie
    es gegeben wurde; es wird nichts weggelassen und nichts verworfen."""
    s, bekannt, unbekannt, stoer = _satz(text, bool(alles))
    if alles:
        return s
    if not bekannt or unbekannt > bekannt or stoer > bekannt + 1:
        return ""                                     # überwiegend Unlesbares: lieber keine Übersetzung
    if streng and (bekannt < 2 or unbekannt >= bekannt):
        return ""
    return s


@functools.lru_cache(maxsize=8192)
def _satz(text, alles=False):
    """Der Satz und was dafür gezählt wurde: (Satz, bekannte Stücke, unbekannte Wörter, Bruchstücke).
    alles: auch Bruchstücke bleiben stehen (eigener Text)."""
    roh = []
    for x in text.upper().split():
        if len(x) > 1 and x[-1] in ",.":
            x = x[:-1]                                # „ALL,“ → ALL
        if x == "OTH":
            x = "QTH"                                 # O statt Q gelesen
        elif re.fullmatch(r"[0-9][0-9O]+W?", x) and "O" in x:
            x = x.replace("O", "0")                   # „1OOW“: Null als O gelesen
        roh.append(x)
    w = _ohne_wiederholung(_aufraeumen(roh))
    if not w:
        return "", 0, 0, 0
    rufer = {w[k + 1] for k in range(len(w) - 1) if w[k] == "DE" and _ist_rufzeichen(w[k + 1])}
    saetze, teile = [], []
    bekannt = unbekannt = stoer = 0
    und = False
    i = 0

    def satz_zu():
        if teile:
            s = teile[0]
            for t in teile[1:]:
                s += (" " if s.endswith("?") else ", ") + (t[0].upper() + t[1:] if s.endswith("?") else t)
            saetze.append(s[0].upper() + s[1:])
            teile.clear()

    class Teile(list):
        def append(self, t):
            nonlocal und
            if self and self[-1] == t and not und:
                return                                # „Rapport 599, Rapport 599“ → einmal
            if und and self:
                self[-1] += _d(" und ") + t
            else:
                list.append(self, t)
            und = False

    teile = Teile()

    while i < len(w):
        x = w[i]
        nach = w[i + 1] if i + 1 < len(w) else ""
        nach2 = w[i + 2] if i + 2 < len(w) else ""
        if x in _SATZENDE:
            satz_zu()
            i += 1
            continue
        if x == "ES" and teile and nach:
            und = True                                 # „73 ES GL“ → „beste Grüße und viel Glück“
            i += 1
            continue
        if x in ("MNI", "VY") and nach in ("TNX", "TKS") and nach2 in ("FER", "FR", "FOR") \
                and i + 3 < len(w) and w[i + 3] in _DANKE_FUER:
            teile.append(_d("vielen Dank für %s") % _d(_DANKE_FUER[w[i + 3]]))
            bekannt += 1
            i += 4
            continue
        wendung = None
        for n in range(min(_WENDUNG_MAX, len(w) - i), 1, -1):
            wendung = _WENDUNG.get(tuple(w[i:i + n]))
            if wendung:
                teile.append(_d(wendung))             # „MERRY XMAS“ → „frohe Weihnachten“
                bekannt += 1
                i += n
                break
        if wendung:
            continue
        if x == "TEST" and _ist_rufzeichen(nach):
            teile.append(_d("Contest-Anruf von %s") % nach)
            bekannt += 1
            i += 2
            continue
        if x in ("TU", "TNX") and _ist_rufzeichen(nach) and (i + 2 == len(w) or nach2 in ("CQ", "TEST", "UP")):
            teile.append(_d("danke, hier %s") % nach)   # Contest: „TU R4GM CQ“
            bekannt += 1
            i += 2
            continue
        if x in ("TNX", "TKS", "TU") and nach in _DANKE_FUER and nach != "FB":
            teile.append(_d("danke für %s") % _d(_DANKE_FUER[nach]))
            bekannt += 1
            i += 2
            continue
        if x.endswith("?") and len(x) > 3 and _ist_rufzeichen(x[:-1].split("/")[0] if len(x) > 4 else x[:-1]) is not None \
                and any(c.isdigit() for c in x):
            teile.append(_d("%s – bitte wiederholen") % x)  # „DL3NM?“: Rufzeichen nicht sicher
            bekannt += 1
            i += 1
            continue
        if x == "CQ":
            zusatz, j, weit = "", i + 1, False
            while j < len(w) and w[j] in _CQ_ZUSATZ:
                zusatz += _d(_CQ_ZUSATZ[w[j]])
                weit = weit or w[j] == "DX"
                j += 1
            ziel = "" if weit else _d(" an alle Stationen")
            if j < len(w) and w[j] == "DE" and j + 1 < len(w) and _ist_rufzeichen(w[j + 1]):
                teile.append(_d("allgemeiner Anruf%s%s von %s") % (zusatz, ziel, w[j + 1]))
                j += 2
            elif j < len(w) and _ist_rufzeichen(w[j]):
                teile.append(_d("allgemeiner Anruf%s%s von %s") % (zusatz, ziel, w[j]))
                j += 1
            else:
                teile.append(_d("allgemeiner Anruf%s%s") % (zusatz, ziel))
            bekannt += 1
            i = j
            continue
        if _ist_rufzeichen(x) and nach == "DE" and _ist_rufzeichen(nach2):
            teile.append(_d("an %s von %s") % (x, nach2))
            bekannt += 1
            i += 3
            continue
        if x == "DE" and _ist_rufzeichen(nach):
            teile.append(_d("hier %s") % nach)
            bekannt += 1
            i += 2
            continue
        if _ist_rufzeichen(x):
            if _RAPPORT_RE.fullmatch(nach) or nach in ("GM", "GA", "GE", "GN", "TNX", "TU", "UR", "R", "RR"):
                teile.append(_d("an %s") % x)
            elif x in rufer and nach != "DE":
                pass                                  # schon „von …“ genannt: nicht noch einmal aufzählen
            elif len(w) == 1 or (i + 1 == len(w) and not teile):
                teile.append(_d("%s ruft") % x)
            else:
                teile.append(x)
            bekannt += 1
            i += 1
            continue
        if x == "PSE" and nach in ("K", "KN", "<KN>", "AGN", "QSL", "QRS", "QRZ?"):
            teile.append(_d({"K": "bitte kommen", "KN": "bitte kommen – nur die gerufene Station",
                             "<KN>": "bitte kommen – nur die gerufene Station", "AGN": "bitte nochmal",
                             "QSL": "bitte bestätigen", "QRS": "bitte langsamer geben", "QRZ?": "wer ruft mich?"}[nach]))
            bekannt += 1
            i += 2
            continue
        if x in ("TNX", "TKS", "TU") and nach in ("FER", "FR", "FOR") and nach2 in _DANKE_FUER:
            teile.append(_d("danke für %s") % _d(_DANKE_FUER[nach2]))
            bekannt += 1
            i += 3
            continue
        if x == "UR" and (nach == "RST" or _RAPPORT_RE.fullmatch(nach)):
            j = i + 2 if nach == "RST" else i + 1
            if j < len(w) and _RAPPORT_RE.fullmatch(w[j]):
                teile.append(_d("dein Rapport: %s") % _rapport(w[j]))
                i = j + 1
                while i < len(w) and _RAPPORT_RE.fullmatch(w[i]) and _rapport(w[i]) == _rapport(w[j]):
                    i += 1                            # „UR RST 599 5NN“: derselbe Rapport noch einmal
            else:
                teile.append(_d("dein Rapport"))
                i = j
            bekannt += 1
            continue
        if x == "RST" and _RAPPORT_RE.fullmatch(nach):
            teile.append(_d("Rapport %s") % _rapport(nach))
            bekannt += 1
            i += 2
            continue
        if _RAPPORT_RE.fullmatch(x) and (x[1:] in ("NN", "99") or x[0] == "5"):
            s = _d("Rapport %s") % _rapport(x)
            if nach and _RAPPORT_RE.fullmatch(nach) and _rapport(nach) == _rapport(x):
                i += 1                                # „599 5NN“: derselbe Rapport noch einmal abgekürzt
                nach = w[i + 1] if i + 1 < len(w) else ""
            if nach and _ZAHL_RE.fullmatch(nach) and any(c.isdigit() for c in nach):
                s += _d(", Nummer %s") % _rapport(nach)
                i += 1
            teile.append(s)
            bekannt += 1
            i += 1
            continue
        if x in ("NAME", "OP") and nach and nach not in ("IS", "HR") and nach not in _EINZELN:
            teile.append(_d("mein Name ist %s") % nach.capitalize())
            bekannt += 1
            i += 2
            continue
        if x in ("NAME", "OP") and nach in ("IS", "HR") and nach2:
            teile.append(_d("mein Name ist %s") % nach2.capitalize())
            bekannt += 1
            i += 3
            continue
        if x == "QTH" and nach and nach not in ("IS", "HR", "?") and nach not in _EINZELN:
            teile.append(_d("mein Standort ist %s") % nach.capitalize())
            bekannt += 1
            i += 2
            continue
        if x in ("QTH?",) or (x == "QTH" and nach == "?"):
            teile.append(_d("wo ist dein Standort?"))
            bekannt += 1
            i += 2 if nach == "?" else 1
            continue
        if x == "QSL" and nach == "VIA" and nach2:
            teile.append(_d("QSL-Karte %s") % _d({"BURO": "über das Büro", "BUREAU": "über das Büro", "DIR": "direkt",
                                                   "DIREKT": "direkt", "LOTW": "über LoTW", "EQSL": "über eQSL"}.get(
                nach2, _d("über %s") % nach2)))
            bekannt += 1
            i += 3
            continue
        if x == "UR" and nach in ("SIGS", "SIG"):
            teile.append(_d("deine Signale" if nach == "SIGS" else "dein Signal"))
            bekannt += 1
            i += 2
            continue
        if x == "DR" and nach in ("OM", "YL", "OT"):
            teile.append(_d({"OM": "lieber Funkfreund", "YL": "liebe Funkerin", "OT": "lieber Funkfreund"}[nach]))
            bekannt += 1
            i += 2
            continue
        if x == "CFM" and nach == "ALL":
            teile.append(_d("alles bestätigt"))
            bekannt += 1
            i += 2
            continue
        if x == "QTH" and nach == "NR" and nach2.isalpha() and len(nach2) >= 3 and nach2 not in _EINZELN:
            teile.append(_d("mein Standort ist nahe %s") % nach2.capitalize())
            bekannt += 1
            i += 3
            continue
        if x == "NR" and nach.isalpha() and len(nach) >= 4 and nach not in _EINZELN and not _ist_rufzeichen(nach):
            teile.append(_d("nahe %s") % nach.capitalize())
            bekannt += 1
            i += 2
            continue
        if x in ("PWR", "MY") and (x == "PWR" or nach == "PWR"):
            j = i + 1 if x == "PWR" else i + 2
            zahl = w[j] if j < len(w) else ""
            m = re.fullmatch(r"([0-9]+)W?", zahl)
            if m:
                teile.append(_d("%sLeistung %s W") % (_d("meine ") if x == "MY" else "", m.group(1)))
                bekannt += 1
                i = j + 1
                continue
        if x == "WX" and nach in _EINZELN and nach in ("CLOUDY", "SUNNY", "RAIN", "RAINY", "SNOW", "WINDY", "FOG",
                                                       "FOGGY", "COLD", "WARM", "HOT"):
            teile.append(_d("Wetter %s") % _d(_EINZELN[nach]))
            bekannt += 1
            i += 2
            continue
        if x == "ANT" and nach in ("DOUBLET", "DIPOLE", "BEAM", "VERTICAL", "YAGI", "LOOP", "WIRE", "EFHW", "GP"):
            teile.append(_d("Antenne %s") % _d(_EINZELN.get(nach, nach.capitalize())))
            bekannt += 1
            i += 2
            continue
        if x == "MNI" and nach in ("TNX", "TKS"):
            teile.append(_d("vielen Dank"))
            bekannt += 1
            i += 2
            continue
        if x == "QSY" and nach and any(c.isdigit() for c in nach):
            teile.append(_d("Frequenzwechsel auf %s") % nach)
            bekannt += 1
            i += 2
            continue
        if x == "HW" and nach in ("CPI?", "CPY?", "CPI", "CPY", "?"):
            teile.append(_d("wie hörst du mich?"))
            bekannt += 1
            i += 2
            continue
        if x in ("VY", "BEST", "MNI") and nach in ("73", "72"):
            teile.append(_d({"VY": "viele Grüße", "BEST": "beste Grüße", "MNI": "viele Grüße"}[x]))
            bekannt += 1
            i += 2
            continue
        if x == "CU" and nach == "AGN":
            teile.append(_d("bis zum nächsten Mal"))
            bekannt += 1
            i += 2
            continue
        b = None
        k = x[:-1] if x.endswith("?") and len(x) > 1 else x
        if x.endswith("?") and k in Q_FRAGEN:
            b = _d(Q_FRAGEN[k])
        elif k in Q_GRUPPEN:
            b = _d(Q_GRUPPEN[k]) + ("?" if x.endswith("?") and not Q_GRUPPEN[k].endswith("?") else "")
        elif x in _EINZELN:
            b = _d(_EINZELN[x])
        elif x in _WUNSCH:
            b = _d(_WUNSCH[x])
        gross = None
        if not b:
            gross = erste_bedeutung(k)                # ohne eigene Regel: aus der großen Liste der Abkürzungen
            b = gross
        if b:
            if len(x) == 1 and len(w) == 1:
                b = None                              # ein Buchstabe allein: Störung
            else:
                teile.append(b + ("?" if gross and x.endswith("?") else ""))
                if not (gross and len(k) <= 2):       # kurze Kürzel zählen nicht als Beleg für Lesbares
                    bekannt += 1
        elif len(x) == 1 or (len(x) <= 3 and x.isalpha()):
            stoer += 1                                # Bruchstück („O“, „CH“, „ATC“): weglassen
            if alles:
                teile.append(x)                       # im eigenen Text ist es ein Wort („THE“, „TOO“)
        else:
            teile.append(x)                           # Name, Ort, Unbekanntes: so lassen
            unbekannt += 1
        i += 1
    satz_zu()
    return ". ".join(saetze), bekannt, unbekannt, stoer


# ---------------------------------------------------------------------------
# Rapport (RST) selbst ermitteln
# ---------------------------------------------------------------------------
class RstSchaetzer:
    """RST für die Gegenstation aus ihrem Signal: S aus dem S-Meter des Funkgeräts (6 dB je S-Stufe, S9 = 0 dB),
    ohne S-Meter grob aus dem Abstand zum Rauschen; R (Lesbarkeit) aus dem Abstand zum Rauschen, den der Decoder
    misst; T = 9 (sauberer Ton). Gezählt werden nur Augenblicke, in denen der Decoder die Station gefasst hat."""

    FENSTER = 30.0          # s
    MIN_PROBEN = 8          # 2 s Signal

    def __init__(self):
        self.proben = []    # (Zeit, S-Meter dB oder None, SNR dB)

    def leeren(self):
        self.proben = []

    def probe(self, t, s_db, snr):
        if snr is None:
            return
        self.proben.append((t, s_db, float(snr)))
        self.proben = [p for p in self.proben if t - p[0] <= self.FENSTER]

    @staticmethod
    def _quantil(werte, q):
        w = sorted(werte)
        return w[min(len(w) - 1, int(q * len(w)))]

    def wert(self):
        """(RST, Erklärung) oder None, solange zu wenig Signal da war."""
        if len(self.proben) < self.MIN_PROBEN:
            return None
        snr = self._quantil([p[2] for p in self.proben], 0.5)
        r = 5 if snr >= 15 else 4 if snr >= 9 else 3 if snr >= 5 else 2 if snr >= 3 else 1
        s_werte = [p[1] for p in self.proben if p[1] is not None]
        if len(s_werte) >= self.MIN_PROBEN // 2:
            db = self._quantil(s_werte, 0.8)                  # während der Zeichen (nicht in den Pausen)
            s = max(1, min(9, int(round(9 + db / 6.0))))
            woher = "S-Meter S%d (%+.0f dB über S9)" % (s, db) if db > 0 else "S-Meter S%d" % s
        else:
            s = max(1, min(9, int(round(snr / 4.0))))
            woher = "ohne S-Meter geschätzt S%d" % s
        rst = "%d%d9" % (r, s)
        return rst, "%s, Abstand zum Rauschen %.0f dB → R%d S%d T9 (letzte %d s)" % (
            woher, snr, r, s, int(self.FENSTER))


_AUSTAUSCH_NR = re.compile(r"[0-9TNAEO]{1,4}")
_KURZ_NUR_BUCHSTABEN = re.compile(r"[TNAEO]{2,4}")      # Nummer ganz in Kurzziffern: TTN = 009, AT = 10
_KURZZIFFERN = str.maketrans("TNAEO", "09150")
_FUELLWORT = frozenset("TU R RR QSL TNX TKS UR".split())   # was vor dem Austausch stehen kann, wenn der Rapport fehlt
# Grüße am Ende eines QSOs („TU 73 K1ABC“, „CU 55 XMAS“) – nie der Austausch, auch wenn „73“ wie eine Nummer aussieht
_GRUSSWORT = frozenset("73 88 55 GL GB GN CU CUL CUAGN HNY XMAS MRI MERRY HAPPY AWDH BCNU CIAO".split())
_KEIN_STAAT = frozenset("TU K KN BK SK AR EE CQ TEST AGN NR QRZ UR RST OP ES GL GM GA GE HW PSE TNX TKS FER".split())
# Austausch im ARRL-10-m-Contest: Staaten der USA (mit DC), Provinzen und Territorien Kanadas (mit Labrador) und die
# Staaten Mexikos, wie sie auf der Multiplikatorenliste der ARRL stehen. Was nach dem Rapport davon kommt, ist der
# Austausch, auch wenn es wie ein Kurzwort aussieht (SK = Saskatchewan, AR = Arkansas, GA = Georgia, DE = Delaware).
# Was nicht auf der Liste steht, ist kein Austausch – meist hat der Decoder dann falsch gelesen („EE“, „TT“).
USA = frozenset("""AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC
ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC""".split())
KANADA = frozenset("NB NS QC ON MB SK AB BC NT NL NF LB YT PE NU".split())
MEXIKO = frozenset("""AGS BAC BCS CAM CHI CHH CMX COA COL DGO EMX GTO GRO HGO JAL MIC MOR NAY NLE OAX PUE QRO QUI SLP
SIN SON TAB TAM TLX VER YUC ZAC""".split())
# andere Schreibweisen, die mexikanische Stationen geben → Kürzel der ARRL-Liste
MEXIKO_ANDERS = {"CHIH": "CHH", "QROO": "QUI", "COAH": "COA", "CAMP": "CAM", "CHIS": "CHI", "DF": "CMX", "BCN": "BAC",
                 "MEX": "EMX"}
STAATEN = USA | KANADA
GEBIETE = USA | KANADA | MEXIKO


def gebiet(n):
    """Staat, Provinz oder mexikanischer Staat im Kürzel der ARRL-Liste („CHIH“ → „CHH“) – oder None."""
    n = (n or "").strip().upper()
    n = MEXIKO_ANDERS.get(n, n)
    return n if n in GEBIETE else None


_CONTEST_RAPPORT = re.compile(r"5[1-9N][9N]")


def ist_contest_rapport(x):
    """Rapport, wie er im Contest gegeben wird: 5NN, 599, auch 579/559 – oder knapp verlesen (5DN). Ein „NN“ allein
    ist der Rapport, dessen 5 verloren ging (der Decoder fasst die Station oft erst danach) – keine Nummer 99."""
    return bool(_CONTEST_RAPPORT.fullmatch(x or "")) or _rapport_nah(x or "") or (x or "") == "NN"


def contest_art(call):
    """Was gibt diese Station im gewählten Contest (cwk_contest)? Im ARRL-10-m-Contest "staat": USA (mit Alaska und
    Hawaii), Kanada und Mexiko geben Staat oder Provinz · "nummer": alle anderen geben die laufende Nummer (Seefunk
    die ITU-Region). In anderen Contests auch "itu", "cq", "text" oder "itu_text" (siehe cwk_contest).
    None: kein Rufzeichen oder unbekannt."""
    try:
        import dxm_cw_contest as cwk_contest
        if not cwk_contest.ist_arrl10():
            return cwk_contest.art(call)
    except ImportError:
        pass
    call = (call or "").strip().upper()
    if not call:
        return None
    if call.endswith(("/MM", "/AM")):
        return "nummer"
    try:
        import dxm_cw_woerter as cwk_cty
        lk = cwk_cty.laden().lookup(call)
    except Exception:
        lk = None
    if not lk:
        return None
    return "staat" if lk["e"].get("p") in ("K", "VE", "XE", "KH6", "KL") else "nummer"


def austausch_gueltig(text, call=""):
    """Ist das, was im Feld EMPF. steht, ein gültiger Austausch für diese Station? (True bei leerem Feld)"""
    t = (text or "").strip().upper()
    for vorn in ("5NN", "599"):
        if t.startswith(vorn) and len(t) > 3:
            t = t[3:].strip()
    if not t:
        return True
    art = contest_art(call)
    if art in ("itu", "cq", "text", "itu_text"):
        return austausch_wert(t, True, art) is not None
    if any(c.isdigit() for c in t):
        return art != "staat" and austausch_wert(t, True, "nummer") is not None
    return art != "nummer" and gebiet(t) is not None


def austausch_wert(n, nach_rapport=True, art=None):
    """Ein Wort als Austausch deuten – Rückgabe „047“ (Nummer, Kurzziffern aufgelöst), „PA“ (Staat/Provinz, nur was
    auf der Liste der ARRL steht, mexikanische Schreibweisen auf deren Kürzel gebracht: „CHIH“ → „CHH“) oder None.
    art sagt, was diese Station gibt: "staat" (USA, Kanada, Mexiko: Staat oder Provinz), "nummer" (alle anderen: die
    laufende Nummer, Seefunk die ITU-Region) oder None (Rufzeichen unbekannt: beides möglich)."""
    n = (n or "").upper()
    if not n or n == "NN":                 # „NN“: Rest des Rapports 5NN, nicht die Nummer 99
        return None
    if art in ("itu", "cq", "itu_text"):
        import dxm_cw_contest as cwk_contest
        z = cwk_contest.zone_wert(n, "cq" if art == "cq" else "itu") if n not in _KEIN_STAAT else None
        if z or art != "itu_text":
            return z
        return n if n.isalpha() and 3 <= len(n) <= 6 and n not in _FUELLWORT and n not in _GRUSSWORT else None
    if art == "text":
        # ein Kürzel (Bezirk in 9A: „ZG“, „ST“): steht im Contest eine Liste, nur was darauf steht („SK“ ist dort
        # der Bezirk Sisak); sonst zwei bis vier Zeichen, kein Füll- oder Grußwort
        import dxm_cw_contest as cwk_contest
        liste = cwk_contest.texte()
        if liste:
            return n if n in liste else None
        ok = (n.isalnum() and 2 <= len(n) <= 4 and any(c.isalpha() for c in n) and n not in _KEIN_STAAT
              and n not in _FUELLWORT and n not in _GRUSSWORT and not ist_contest_rapport(n))
        return n if ok else None
    if art == "nummer":
        # nur Buchstaben und trotzdem eine Nummer: „TTN“ = 009, „AT“ = 10 (mit T oder N darin – ein einzelnes „E“ zählt nicht)
        if n in _KEIN_STAAT:
            return None
        if _AUSTAUSCH_NR.fullmatch(n) and (any(c.isdigit() for c in n)
                                           or (_KURZ_NUR_BUCHSTABEN.fullmatch(n) and ("T" in n or "N" in n))):
            wert = n.translate(_KURZZIFFERN).zfill(3)
            if len(wert) == 4 and wert[0] == "0" and n[-1] in "TNAEO":
                # „T33T“: Nummern haben drei Stellen – das letzte Zeichen ist der Anfang der Wiederholung („T33 T33“)
                wert = n[:-1].translate(_KURZZIFFERN).zfill(3)
            return wert
        return None
    if _AUSTAUSCH_NR.fullmatch(n) and any(c.isdigit() for c in n):
        return n.translate(_KURZZIFFERN).zfill(3)
    g = gebiet(n)
    if g and (nach_rapport or n not in ("DE", "AR")):
        return g
    return None                     # nicht auf der Liste: falsch gelesen – lieber leer lassen und nachfragen


def austausch(text, art=None, doppelt=True, locker=False, kein=()):
    """Contest: was die Gegenstation nach dem Rapport gibt – laufende Nummer („047“, Kurzziffern aufgelöst) oder
    Staat/Provinz („PA“, „ON“). Gilt der letzte Rapport im Text; ohne Rapport oder ohne Wort dahinter None.
    Nach einer Nachfrage wiederholt die Station nur den Austausch („PA PA“, „124 124“): zweimal dasselbe zählt auch
    (doppelt=False: nicht – solange niemand im QSO ist, gibt eine Station so nur ihr Rufzeichen zweimal).
    locker: die Station antwortet gerade auf den eigenen Rapport oder auf eine Nachfrage – dann zählt auch der
    Austausch allein („CT“, „TU TX“, „R 047“), wenn sonst nichts dabei steht.
    art: siehe austausch_wert. kein: Wörter, die nie der Austausch sind (die Rufzeichen im QSO)."""
    w = [x for x in (text or "").upper().split() if x not in ("=", "BT", "<BT>")]
    kein = {x.upper() for x in kein if x}

    def ruf(x):
        # Rufzeichen aus Ziffern und A, E, N, T (9A1A, N5AA, EA5A) sähen aus wie eine Nummer in Kurzziffern
        return x in kein or (len(x) >= 4 and _ist_rufzeichen(x))

    for i in range(len(w) - 2, -1, -1):
        if ist_contest_rapport(w[i]):
            n = w[i + 1]
            if n in ("5NN", "599") and n == w[i]:
                return None                                  # „5NN 5NN“: der Rapport doppelt, noch kein Austausch
            wert = None if n in kein else austausch_wert(n, True, art)
            if wert and i + 2 < len(w) and len(n) >= 2 and n[-1] in "TNAEO":
                # „5NN T33T 33“: die Nummer zweimal, zwischen beiden fehlt der Abstand – das T gehört zur Wiederholung
                kurz = austausch_wert(n[:-1], True, art)
                if kurz and kurz != wert and austausch_wert(w[i + 2], False, art) == kurz:
                    return kurz
            if wert:
                return wert
            break               # dahinter nichts Gültiges (falsch gelesen): vielleicht hat sie es danach wiederholt
    if doppelt and len(w) >= 2 and w[-1] == w[-2] and not ruf(w[-1]):
        return austausch_wert(w[-1], False, art)
    if locker:
        # (ein Rapport am Schluss – „TU 5NN“ – ist kein Austausch: da fehlt er noch)
        # (ein Gruß – „TU 73 K1ABC“ – ist auch keiner: „73“ nach einem Rapport bleibt eine Nummer, allein nicht)
        rest = [x for x in w if x not in _FUELLWORT and x not in _GRUSSWORT and not ruf(x) and not ist_contest_rapport(x)]
        if rest and len(set(rest)) == 1 and rest[0] not in ("DE", "AR", "SK"):
            n = rest[0]
            if gebiet(n) or any(c.isdigit() for c in n) or art in ("nummer", "itu", "cq", "text", "itu_text"):
                return austausch_wert(n, False, art)
    return None


def _contest_rufzeichen(w, mein):
    """Die Rufzeichen unter den Wörtern (ohne das eigene). Sonderrufzeichen mit nur drei Zeichen (N1A) zählen nur,
    wenn sie zweimal kommen oder ein CQ, TEST oder DE dabei steht – drei Zeichen sind sonst zu oft Störung."""
    sicher = "CQ" in w or "TEST" in w or "DE" in w
    return [x for x in w if x != mein and _ist_rufzeichen(x) and (len(x) >= 4 or (len(x) == 3 and (sicher or w.count(x) >= 2)))]


def contest_ruf(text, mein=""):
    """Contest: wer ruft da? ("cq", Rufzeichen), wenn eine Station CQ ruft („CQ TEST K3ABC K3ABC“);
    ("anrufer", Rufzeichen), wenn nur ein Rufzeichen kommt (jemand antwortet auf den eigenen Ruf); sonst None."""
    mein = (mein or "").upper()
    w = [x for x in (text or "").upper().split() if x not in ("=", "BT", "<BT>")]
    calls = _contest_rufzeichen(w, mein)
    if not calls:
        return None
    if "CQ" in w or "TEST" in w:
        return "cq", calls[-1]
    rest = [x for x in w if x not in calls and x != "DE" and x != mein and len(x) > 1]
    if not rest and len(set(calls)) == 1:
        return "anrufer", calls[-1]
    return None


def contest_anrufer(text, mein=""):
    """Contest: rufen mehrere Stationen zugleich an („W1AA K3BB“)? Dann ihre Rufzeichen in der Reihenfolge, in der
    sie gelesen wurden – sonst eine leere Liste."""
    mein = (mein or "").upper()
    w = [x for x in (text or "").upper().split() if x not in ("=", "BT", "<BT>")]
    if "CQ" in w or "TEST" in w:
        return []
    calls = _contest_rufzeichen(w, mein)
    rest = [x for x in w if x not in calls and x != "DE" and x != mein and len(x) > 1]
    verschieden = list(dict.fromkeys(calls))
    return verschieden if not rest and len(verschieden) >= 2 else []


# ---------------------------------------------------------------------------
# Rufzeichen-Abgleich: ist das gelesene Rufzeichen vielleicht ein falsch dekodiertes bekanntes?
# ---------------------------------------------------------------------------
def _abstand(a, b, grenze=1):
    """Editierabstand (ein Zeichen anders, zu viel oder zu wenig zählt je 1) – über „grenze“ hinaus nur grenze + 1."""
    if abs(len(a) - len(b)) > grenze:
        return grenze + 1
    vor = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        jetzt = [i] + [0] * len(b)
        for j, y in enumerate(b, 1):
            jetzt[j] = min(vor[j] + 1, jetzt[j - 1] + 1, vor[j - 1] + (x != y))
        if min(jetzt) > grenze:
            return grenze + 1
        vor = jetzt
    return min(vor[-1], grenze + 1)


def _morse_folge(call):
    return "".join(cwk_morse.ZEICHEN.get(c, "") for c in call)


def rufzeichen_aehnlich(gelesen, bekannt, morse=True):
    """Könnte „gelesen“ ein falsch dekodiertes „bekannt“ sein? Ja bei einem Zeichen anders, zu viel oder zu wenig
    (EF8BBN ↔ EF8BBM, F8BBM ↔ EF8BBM) – und mit morse=True auch, wenn Punkte und Striche bis auf ein Element
    gleich sind und nur die Zeichengrenzen anders liegen (AT1AW ↔ W1AW: „.- -“ ↔ „.--“).
    Ein „?“ im gelesenen Rufzeichen steht für ein unlesbares Zeichen."""
    g = (gelesen or "").upper().strip()
    b = (bekannt or "").upper().strip()
    if not g or not b or g == b or len(b) < 3 or len(g.replace("?", "")) < 3:
        return False
    if "?" in g:
        return len(g) == len(b) and all(x == "?" or x == y for x, y in zip(g, b))
    if _abstand(g, b) <= 1:
        return True
    return morse and abs(len(g) - len(b)) <= 2 and _abstand(_morse_folge(g), _morse_folge(b)) <= 1


def _vor_min(s):
    m = int(max(0.0, s) // 60)
    return "gerade eben" if m < 1 else "vor %d Min" % m


def rufzeichen_vorschlag(gelesen, rbn=(), zaehl=None, log=(), mein=""):
    """Abgleich eines gelesenen Rufzeichens mit dem, was bekannt ist:
      rbn   – [(Rufzeichen, Zahl der Skimmer, kHz, Alter in s)]: Meldungen des RBN nahe der eigenen Frequenz,
      zaehl – {Wort: wie oft im Empfang der letzten Minuten gelesen},
      log   – Rufzeichen im Logbuch.
    Ergebnis: höchstens zwei Vorschläge [(Rufzeichen, Quelle „rbn“/„wiederholt“/„log“, Angabe)], der stärkste zuerst.
    Leer, wenn das RBN das Gelesene bestätigt oder nichts Ähnliches bekannt ist. Geändert wird hier nichts –
    der Vorschlag steht nur auf der Tafel, übernehmen muss ihn der Funker."""
    g = (gelesen or "").upper().strip()
    mein = (mein or "").upper().strip()
    if len(g.replace("?", "")) < 3:
        return []
    zaehl = zaehl or {}
    beste = {}
    for c, n, khz, alter in rbn or ():
        c = (c or "").upper()
        if c and c != mein and (c not in beste or n > beste[c][0]):
            beste[c] = (int(n), float(khz), float(alter))
    n_g = beste.get(g, (0, 0, 0))[0]
    treffer = {}
    for c, (n, khz, alter) in beste.items():
        # Ein Skimmer kann sich auch verlesen: steht das Gelesene selbst im RBN, muss das Ähnliche deutlich öfter
        # gemeldet sein (mindestens doppelt so oft und von drei Skimmern)
        if c != g and n >= max(1, 2 * n_g) and (n_g == 0 or n >= 3) and rufzeichen_aehnlich(g, c):
            treffer[c] = ((3, n, -alter), "rbn", "RBN: %d Skimmer · %s kHz · %s" % (
                n, ("%.1f" % khz).replace(".", ","), _vor_min(alter)))
    if n_g == 0:
        z_g = zaehl.get(g, 0)
        for c, z in zaehl.items():
            c = c.upper()
            if c not in treffer and c != mein and z >= 2 and z > z_g and rufzeichen_aehnlich(g, c):
                treffer[c] = ((2, z, 0), "wiederholt", "%d× gelesen" % z)
        log = set(log or ())
        if g not in log and z_g < 2:
            im_log = [c for c in log if c not in treffer and c != mein and rufzeichen_aehnlich(g, c, morse=False)]
            if 1 <= len(im_log) <= 2:                   # mehr Ähnliche im Log: zu vage für einen Vorschlag
                for c in im_log:
                    treffer[c] = ((1, 0, 0), "log", "im Logbuch")
    liste = sorted(treffer.items(), key=lambda kv: kv[1][0], reverse=True)[:2]
    return [(c, q, info) for c, (_w, q, info) in liste]


SIGNAL_MIN = 0.65          # so gut muss ein Rufzeichen zum Signal passen, damit es vorgeschlagen wird (−1 … 1)
SIGNAL_VOR = 0.03          # … und um so viel besser als das gelesene
SIGNAL_GEGEN = 0.0         # ein Vorschlag aus dem Textvergleich entfällt, wenn er um so viel schlechter passt


def abgleich_kandidaten(gelesen, rbn=(), zaehl=None, log=(), mein="", hoechstens=40):
    """Rufzeichen, die für das Signal in Frage kommen, mit ihrer Herkunft: {Rufzeichen: (Quelle, Angabe)}.
    Aus dem RBN alle Stationen nahe der Frequenz (dort sitzt die Station), aus dem Empfang die mehrfach gelesenen,
    aus dem Logbuch nur die, die dem gelesenen bis auf zwei Zeichen gleichen."""
    g = (gelesen or "").upper().strip()
    mein = (mein or "").upper().strip()
    aus = {}
    beste = {}
    for c, n, khz, alter in rbn or ():
        c = (c or "").upper()
        if c and c != mein and c != g and (c not in beste or n > beste[c][0]):
            beste[c] = (int(n), float(khz), float(alter))
    for c, (n, khz, alter) in sorted(beste.items(), key=lambda kv: -kv[1][0])[:hoechstens]:
        aus[c] = ("rbn", "RBN: %d Skimmer · %s kHz · %s" % (n, ("%.1f" % khz).replace(".", ","), _vor_min(alter)))
    for c, z in (zaehl or {}).items():
        c = c.upper()
        if c not in aus and c != mein and c != g and z >= 2 and _ist_rufzeichen(c):
            aus[c] = ("wiederholt", "%d× gelesen" % z)
    if len(g) >= 3 and "?" not in g:
        for c in log or ():
            if len(aus) >= hoechstens:
                break
            if c not in aus and c != mein and c != g and _abstand(g, c, 2) <= 2:
                aus[c] = ("log", "im Logbuch")
    return aus


def rufzeichen_vorschlag_signal(gelesen, vorschlaege, guete, kandidaten):
    """Die Vorschläge aus dem Textvergleich (rufzeichen_vorschlag) mit dem Signal abgleichen.
      guete      – {Rufzeichen: Übereinstimmung mit dem Signal} (cwk_abgleich), auch für das gelesene, soweit prüfbar,
      kandidaten – {Rufzeichen: (Quelle, Angabe)} (abgleich_kandidaten).
    Passt ein Kandidat deutlich besser zum Signal als das Gelesene, steht er vorn („passt besser zum Signal“).
    Ein Vorschlag aus dem Textvergleich, der schlechter zum Signal passt als das Gelesene, entfällt.
    Höchstens zwei Vorschläge; geändert wird auch hier nichts von selbst."""
    g = (gelesen or "").upper().strip()
    if not guete:
        return list(vorschlaege or ())
    g0 = guete.get(g)
    bleibt = [(c, q, info) for c, q, info in (vorschlaege or ())
              if c not in guete or g0 is None or guete[c] >= g0 - SIGNAL_GEGEN]
    folge = sorted(((w, c) for c, w in guete.items() if c != g and c in kandidaten), reverse=True)
    aus = []
    if folge:
        w, c = folge[0]
        if w >= SIGNAL_MIN and (g0 is None or w >= g0 + SIGNAL_VOR):
            aus.append((c, "signal", "%s · passt besser zum Signal" % kandidaten[c][1]))
    for c, q, info in bleibt:
        if all(c != x[0] for x in aus):
            aus.append((c, q, info))
    return aus[:2]


SIGNAL_ALLEIN = 0.75       # ohne gelesenes Rufzeichen: so gut muss eine RBN-Station zum Signal passen
SIGNAL_GLEICHAUF = 0.03    # … eine zweite, die fast gleich gut passt, wird mit genannt


def signal_stationen(guete, kandidaten):
    """Noch kein Rufzeichen gelesen: welche der Stationen (aus dem RBN nahe der Frequenz) passt zum Signal?
    Höchstens zwei [(Rufzeichen, „signal“, Angabe)] – die zweite nur, wenn sie fast gleich gut passt."""
    folge = sorted(((w, c) for c, w in (guete or {}).items() if c in kandidaten), reverse=True)
    aus = []
    for w, c in folge[:2]:
        if w >= SIGNAL_ALLEIN and (not aus or folge[0][0] - w <= SIGNAL_GLEICHAUF):
            aus.append((c, "signal", kandidaten[c][1]))
    return aus


_BESTAETIGT = frozenset("TU R QSL TNX TKS 73 EE GL CQ TEST".split())
_NACHFRAGE = frozenset("NR? AGN AGN? ? NR RPT RPT? QTH?".split())     # die Gegenstation will etwas noch einmal haben


def contest_fragt_nach(text):
    """Contest: fragt die Gegenstation nach („NR?“, „AGN“, „?“)?"""
    return any(x in _NACHFRAGE for x in (text or "").upper().split())


def contest_bestaetigt(text):
    """Contest: hat die angerufene Station den Austausch bestätigt („TU“, „R“, „QSL“, „E E“) oder ruft sie schon wieder CQ?"""
    w = (text or "").upper().split()
    if any(x in _BESTAETIGT for x in w):
        return True
    if any(x in _NACHFRAGE for x in w):
        return False                                   # sie fragt nach – ein „E E“ dahinter ist dann nur Rauschen
    return any(a == "E" and b == "E" for a, b in zip(w, w[1:]))        # „dit dit“ mit Pause dazwischen


def rapport_an_mich(text, mein):
    """Rapport, den die Gegenstation mir gibt: „UR RST 579“, „UR 5NN“, „RST 559“, im Contest „DN9REH 5NN 123“.
    Rückgabe „579“ (Kurzziffern aufgelöst) oder None."""
    w = [x for x in (text or "").upper().split() if x not in ("=", "BT", "<BT>")]
    mein = (mein or "").upper()
    gefunden = None
    for i, x in enumerate(w):
        nach = w[i + 1] if i + 1 < len(w) else ""
        nach2 = w[i + 2] if i + 2 < len(w) else ""
        r = None
        if x == "UR" and nach == "RST" and _RAPPORT_RE.fullmatch(nach2):
            r = nach2
        elif x in ("UR", "RST") and _RAPPORT_RE.fullmatch(nach):
            r = nach
        elif x == "RST" and nach == "IS" and _RAPPORT_RE.fullmatch(nach2):
            r = nach2
        elif mein and x == mein and _RAPPORT_RE.fullmatch(nach) and nach[0] in "345":
            r = nach
        elif mein and x == mein and _rapport_nah(nach):
            r = "5NN"
        if r:
            gefunden = _rapport(r)
    return gefunden
