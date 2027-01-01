# -*- coding: utf-8 -*-
# Aus der CW-Konsole übernommen (Stand 1.0.178) – geändert sind nur die Namen der eingebundenen Module.
"""Klartext → CW: deutsch eingetippte Sätze in die üblichen CW-Abkürzungen umsetzen, bevor gesendet wird.

„Hallo Peter, wie ist mein Rapport?“ → „HI PETER HW RST?“. Was schon CW ist (CQ, DE, UR RST 599, Rufzeichen,
Zahlen), bleibt so. Wörter, die weder im Wörterbuch noch bekannte Abkürzungen noch Rufzeichen sind, gehen
unverändert (in Großbuchstaben) hinaus – sie werden in der Vorschau markiert, damit ein Tippfehler auffällt,
bevor er gesendet wird. Ähnelt ein solches Wort einem bekannten, steht der Vorschlag dabei („Rapprot“ → Rapport?).

Liefern zwei Stücke nacheinander dasselbe Kürzel („wie gehts“ → HW R U, gleich danach „dir“ → U; „hallo lieber“ →
DR DR), geht es nur einmal hinaus. Was jemand selbst doppelt tippt („danke danke“, „cq cq“), bleibt doppelt.

Satzende (. ! ;) wird zur Trennung „=“, ein Fragezeichen bleibt am letzten Wort. Ein Komma trennt nur zwei längere
Satzteile mit „=“ (sonst einfach Leerzeichen)."""

import re

import dxm_cw_text as cwk_text

# Wendungen (klein, ä → ae usw.) → CW. Die längste passende Wendung gewinnt.
WENDUNGEN = {
    "hallo lieber freund": "HI DR OM", "lieber freund": "DR OM", "liebe freundin": "DR YL", "lieber funkfreund": "DR OM",
    "danke fuer den anruf": "TNX FER CALL", "danke fuer deinen anruf": "TNX FER CALL",
    "vielen dank fuer den anruf": "MNI TNX FER CALL", "vielen dank": "MNI TNX", "herzlichen dank": "MNI TNX",
    "danke fuer das qso": "TNX FER QSO", "danke fuer die verbindung": "TNX FER QSO",
    "wie ist mein rapport": "HW RST", "wie ist mein signal": "HW SIG", "wie hoerst du mich": "HW CPY",
    "wie hoerst du": "HW CPY", "wie empfaengst du mich": "HW CPY", "wie geht es dir": "HW R U", "wie geht es": "HW R U",
    "wie gehts": "HW R U", "wie geht's": "HW R U", "wie geht es euch": "HW R U", "mir geht es gut": "FB",
    "ich habe nichts verstanden": "NIL CPY", "nichts verstanden": "NIL CPY", "habe nichts verstanden": "NIL CPY",
    "ich habe": "HV", "habe ich": "HV",
    "stoerungen durch andere stationen": "QRM", "starke stoerungen durch andere stationen": "QRM",
    "atmosphaerische stoerungen": "QRN", "gib langsamer": "QRS", "bitte langsamer": "PSE QRS",
    "gib schneller": "QRQ", "bitte schneller": "PSE QRQ",
    "mein standort ist": "QTH", "mein qth ist": "QTH", "in der naehe von": "NR", "nahe bei": "NR", "nahe": "NR",
    "das wetter ist": "WX", "es regnet": "RAIN", "es schneit": "SNOW", "die sonne scheint": "SUNNY",
    "es ist sonnig": "SUNNY", "es ist bewoelkt": "CLOUDY", "es ist kalt": "COLD", "es ist warm": "WARM",
    "ich benutze hier": "RIG HR", "ich benutze": "RIG HR", "mein funkgeraet ist": "RIG HR", "mein rig ist": "RIG HR",
    "bei dir": "WID U", "bei euch": "WID U",
    "beste gruesse": "BEST 73", "viele gruesse": "73", "liebe gruesse": "73", "herzliche gruesse": "73",
    "gruesse an": "73 TO",
    "muss jetzt schluss machen": "MUST QRT NW", "ich muss jetzt schluss machen": "MUST QRT NW",
    "schluss machen": "QRT", "ich mache schluss": "QRT",
    "schalte die station ab": "CL STN", "ich schalte die station ab": "CL STN", "schalte ab": "CL",
    "auf wiederhoeren": "CUAGN", "auf wiedersehen": "73 AWDS SK", "bis bald": "CUL",
    "bis zum naechsten mal": "CUAGN", "bis spaeter": "CUL", "viel glueck": "GL", "viel erfolg": "GL",
    "guten morgen": "GM", "guten tag": "GD", "guten abend": "GE", "gute nacht": "GN",
    "schicke mir deine": "", "sende mir deine": "", "schick mir deine": "", "schicke mir": "", "sende mir": "",
    "qsl karte": "QSL", "deine qsl karte": "QSL", "meine adresse": "ADR",
    "frohe weihnachten": "MERRY XMAS", "frohes weihnachten": "MERRY XMAS", "froehliche weihnachten": "MERRY XMAS",
    "schoene weihnachten": "MERRY XMAS", "frohes weihnachtsfest": "MERRY XMAS", "frohes fest": "MERRY XMAS",
    "gesegnete weihnachten": "MERRY XMAS", "ein frohes weihnachtsfest": "MERRY XMAS",
    "frohes neues jahr": "HNY", "gutes neues jahr": "HNY", "ein gutes neues jahr": "HNY", "frohes neues": "HNY",
    "gesundes neues jahr": "HNY", "guten rutsch": "HNY", "einen guten rutsch": "HNY",
    "guten rutsch ins neue jahr": "HNY", "prosit neujahr": "HNY",
    "frohe ostern": "HAPPY EASTER", "schoene ostern": "HAPPY EASTER", "frohes osterfest": "HAPPY EASTER",
    "schoene feiertage": "HAPPY HOLIDAYS", "frohe feiertage": "HAPPY HOLIDAYS", "frohe festtage": "HAPPY HOLIDAYS",
    "alles gute": "ALL THE BEST", "alles liebe": "ALL THE BEST", "bleib gesund": "STAY HEALTHY",
    "bleibt gesund": "STAY HEALTHY", "schoenes wochenende": "NICE WEEKEND", "ein schoenes wochenende": "NICE WEEKEND",
    "schoenen tag": "NICE DAY", "einen schoenen tag": "NICE DAY", "schoenen abend": "NICE EVENING",
    "einen schoenen abend": "NICE EVENING", "schoenen sonntag": "NICE SUNDAY",
    "ich wuensche dir": "WISH U", "ich wuensche euch": "WISH U", "ich wuensche": "WISH U", "wuensche dir": "WISH U",
    "wuensche euch": "WISH U", "wir wuenschen": "WISH U", "und deiner familie": "ES UR FAMILY",
    "dir und deiner familie": "U ES UR FAMILY", "an deine familie": "TO UR FAMILY", "deiner familie": "UR FAMILY",
    "hier ist": "DE", "wer ruft": "QRZ", "wer ruft mich": "QRZ", "ist die frequenz frei": "QRL",
    "ist die frequenz belegt": "QRL", "bitte warten": "AS", "warte bitte": "AS", "einen moment": "AS",
    "noch einmal": "AGN", "bitte wiederholen": "PSE RPT", "bitte wiederhole": "PSE RPT",
    "ende der verbindung": "SK", "ende": "AR",
}
# einzelne Wörter (klein, ä → ae usw.) → CW; "" = weglassen
WOERTER = {
    "wuensche": "WISH U", "wuenschen": "WISH U", "weihnachten": "XMAS", "ostern": "EASTER", "neujahr": "NEW YEAR",
    "silvester": "NEW YEARS EVE", "familie": "FAMILY", "gesundheit": "HEALTH", "wochenende": "WEEKEND",
    "hallo": "HI", "lieber": "DR", "liebe": "DR", "lieben": "DR", "freund": "OM", "funkfreund": "OM", "om": "OM",
    "danke": "TNX", "dank": "TNX", "vielen": "MNI", "viele": "MNI", "fuer": "FER", "anruf": "CALL", "bitte": "PSE",
    "und": "ES", "hier": "HR", "dein": "UR", "deine": "UR", "deinen": "UR", "deinem": "UR", "deiner": "UR",
    "du": "U", "dich": "U", "dir": "U", "signal": "SIG", "signale": "SIGS", "sehr": "VY", "gut": "FB", "prima": "FB",
    "ausgezeichnet": "FB", "schoen": "FB", "nett": "FB", "nette": "FB", "netten": "FB", "nettes": "FB",
    "schlecht": "BD", "rapport": "RST", "bericht": "RPRT", "name": "NAME", "namen": "NAME", "standort": "QTH",
    "wetter": "WX", "antenne": "ANT", "leistung": "PWR", "sender": "TX", "transceiver": "TX", "empfaenger": "RX",
    "funkgeraet": "RIG", "station": "STN", "nochmal": "AGN", "wiederholen": "RPT", "wiederhole": "RPT",
    "jetzt": "NW", "nun": "NW", "entschuldigung": "SRI", "sorry": "SRI", "nichts": "NIL", "gruesse": "73",
    "gruss": "73", "beste": "BEST", "besten": "BEST", "frau": "XYL", "ehefrau": "XYL", "gespraech": "QSO",
    "verbindung": "QSO", "qso": "QSO", "karte": "QSL", "bestaetigungskarte": "QSL", "qslkarte": "QSL",
    "adresse": "ADR", "anschrift": "ADR", "richtig": "OK", "korrekt": "OK", "im": "IN", "in": "IN",
    "rufzeichenbuch": "CALLBOOK", "ausbreitungsbedingungen": "CONDX", "bedingungen": "CONDX",
    "ausbreitung": "CONDX", "temperatur": "TEMP", "langsamer": "QRS", "schneller": "QRQ", "muss": "MUST",
    "stoerungen": "QRM", "rauschen": "QRN", "schwund": "QSB", "frequenz": "FREQ", "watt": "W", "an": "TO",
    "wie": "HW", "verstanden": "R", "alles": "ALL", "ja": "YES", "nein": "NO", "alter": "AGE", "jahre": "YRS",
    "regen": "RAIN", "sonne": "SUN", "sonnig": "SUNNY", "kalt": "COLD", "warm": "WARM", "grad": "C",
    "dipol": "DIPOLE", "beam": "BEAM", "vertikal": "VERTICAL", "endgespeist": "EFHW",
    "wiederhoeren": "CUAGN",              # (auf) Wiederhören: international CUAGN
    # Lachen heißt in CW HI (doppelt: herzhaft)
    "lachen": "HI", "lache": "HI", "lacht": "HI", "lach": "HI", "grins": "HI", "grinse": "HI", "hehe": "HI",
    "haha": "HI HI", "hahaha": "HI HI", "hihi": "HI HI", "hihihi": "HI HI", "lol": "HI HI",
    ":-)": "HI", ":)": "HI", ";-)": "HI", ";)": "HI", ":-d": "HI HI", ":d": "HI HI", "xd": "HI HI",
    "\U0001F642": "HI", "\U0001F609": "HI", "\U0001F600": "HI", "\U0001F603": "HI", "\U0001F604": "HI",
    "\U0001F601": "HI HI", "\U0001F606": "HI HI", "\U0001F602": "HI HI", "\U0001F923": "HI HI", "\U0001F605": "HI",
    # weglassen
    "ich": "", "es": "", "ist": "", "sind": "", "bin": "", "der": "", "die": "", "das": "", "den": "", "dem": "",
    "des": "", "ein": "", "eine": "", "einen": "", "einer": "", "einem": "", "mit": "", "zu": "", "mir": "",
    "mein": "", "meine": "", "meinen": "", "meinem": "", "meiner": "", "auch": "", "so": "", "starke": "",
    "starken": "", "andere": "", "anderen": "", "durch": "", "gib": "", "gibst": "", "mal": "", "doch": "",
}
_UMLAUTE = {"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss", "Ä": "AE", "Ö": "OE", "Ü": "UE"}
_CALL = re.compile(r"(?:[A-Z]{1,2}|[A-Z][0-9]|[0-9][A-Z])[0-9][A-Z]{1,4}(?:/[A-Z0-9]{1,4})?")
_ERLAUBT = set("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789/?.-,:'()=+\"@ <>{}")


def _klein(w):
    w = "".join(_UMLAUTE.get(z, z) for z in w)
    return w.lower()


def _gross(w):
    return "".join(_UMLAUTE.get(z, z) for z in w).upper()


def gross(text):
    """Text so, wie er ohne Übersetzung hinausgeht: groß, Umlaute als AE, OE, UE (Leerzeichen bleiben)."""
    return _gross(text or "")


def ist_cw(w):
    """Ist das (groß geschriebene) Wort schon CW: Abkürzung, Q-Gruppe, Betriebszeichen, Rufzeichen, Zahl, Rapport?"""
    w = w.upper()
    if not w:
        return True
    if re.fullmatch(r"\{[A-Z]+\}", w) or re.fullmatch(r"<[A-Z]{2,3}>", w) or w in ("=", "+", "?", "/", "-"):
        return True
    k = w.rstrip("?")
    if not k:
        return True
    if cwk_text.bedeutung(k, alle=False) or k in cwk_text._EINZELN or k in ("CQ", "DE", "TEST", "QRZ", "POTA", "SOTA"):
        return True
    if re.fullmatch(r"[0-9]+[A-Z]?", k) or re.fullmatch(r"[1-5][1-9NA][1-9NT]", k):
        return True                                   # Zahl, „100W“, Rapport
    return bool(_CALL.fullmatch(k))


def _abstand(a, b):
    if abs(len(a) - len(b)) > 2:
        return 9
    vor = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        neu = [i] + [0] * len(b)
        for j, cb in enumerate(b, 1):
            neu[j] = min(vor[j] + 1, neu[j - 1] + 1, vor[j - 1] + (ca != cb))
        vor = neu
    return vor[-1]


def vorschlag(wort):
    """Ähnliches bekanntes deutsches Wort (Tippfehler?) oder None."""
    k = _klein(wort).strip(".,!?;:\"'()")
    if len(k) < 4 or k in WOERTER or ist_cw(k):
        return None
    grenze = 1 if len(k) < 7 else 2
    best = None
    for w in WOERTER:
        if WOERTER[w] and len(w) >= 4:
            d = _abstand(k, w)
            # zwei Fehler nur bei gleichem Anfangsbuchstaben – sonst werden Namen und Orte zu „Tippfehlern“
            # (München ist nicht „Wünschen“)
            if d <= grenze and (d < 2 or w[0] == k[0]) and (best is None or d < best[0]):
                best = (d, w)
    return best[1].capitalize() if best else None


def vorschlaege(text, hoechstens=8):
    """Wortvorschläge beim Tippen: bekannte Wendungen und Wörter, die mit dem zuletzt Getippten beginnen.
    text: die Eingabe bis zur Schreibmarke. → [(Wendung, CW dazu, Zahl der getippten Wörter, die sie ersetzt)]."""
    if not text or text[-1].isspace():
        return []
    woerter = text.split()
    out, gesehen = [], set()
    for n in (4, 3, 2, 1):
        if len(woerter) < n:
            continue
        ende = " ".join(_klein(w) for w in woerter[-n:]).lstrip(".,!?;:")
        if len(ende) < (3 if n == 1 else 4):
            continue
        quellen = [WENDUNGEN] + ([WOERTER] if n == 1 else [])
        treffer = sorted(((k, q[k]) for q in quellen for k in q
                          if k.startswith(ende) and k != ende and q[k] and (n > 1 or len(k) > len(ende))),
                         key=lambda kv: (len(kv[0]), kv[0]))
        for k, cw in treffer:
            if k not in gesehen:
                gesehen.add(k)
                out.append((k, cw, n))
    return out[:hoechstens]


def _teilsaetze(text):
    """Text → [(Wörter, Satzzeichen danach)]. Satzzeichen: '.', '?', ',' oder ''."""
    out = []
    for m in re.finditer(r"([^.!?;,]+)([.!?;,]*)", text):
        woerter = m.group(1).split()
        z = m.group(2)
        art = "?" if "?" in z else ("." if any(c in z for c in ".!;") else ("," if "," in z else ""))
        if woerter or art:
            out.append((woerter, art))
    return out


def _uebersetzen(woerter):
    """Wörter eines Satzteils → [(CW-Stück, Original, Art)] mit Art: cw, deutsch, weg, unbekannt."""
    aus = []
    klein = [_klein(w).strip("\"'()") for w in woerter]
    i = 0
    while i < len(woerter):
        # längste Wendung
        treffer = None
        for n in range(min(7, len(woerter) - i), 1, -1):
            schluessel = " ".join(klein[i:i + n])
            if schluessel in WENDUNGEN and not any(w.isupper() and len(w) > 1 for w in woerter[i:i + n]):
                treffer = (n, WENDUNGEN[schluessel])
                break
        if treffer:
            n, cw = treffer
            aus.append((cw, " ".join(woerter[i:i + n]), "deutsch" if cw else "weg"))
            i += n
            continue
        w = woerter[i]
        k = klein[i]
        # Zahl + Watt → „100W“
        if re.fullmatch(r"[0-9]+", w) and i + 1 < len(woerter) and klein[i + 1] in ("watt", "w"):
            aus.append((w + "W", w + " " + woerter[i + 1], "deutsch"))
            i += 2
            if i < len(woerter) and klein[i] in ("leistung", "ausgangsleistung"):
                i += 1
            continue
        # Zusammensetzung mit Antenne: „Dipol-Antenne“ → „ANT DIPOLE“
        m = re.fullmatch(r"(.+?)-?antenne", k)
        if m and m.group(1) and m.group(1) != "antenne":
            vor = WOERTER.get(m.group(1).strip("-"), _gross(m.group(1).strip("-")))
            aus.append(("ANT " + vor, w, "deutsch"))
            i += 1
            continue
        if w.isupper() and len(w) > 1 or ist_cw(w) and k not in WOERTER:
            aus.append((_gross(w), w, "cw" if ist_cw(w) else "unbekannt"))
        elif k in WOERTER:
            cw = WOERTER[k]
            aus.append((cw, w, "deutsch" if cw else "weg"))
        else:
            aus.append((_gross(w), w, "unbekannt"))
        i += 1
    return _ohne_doppelte(aus)


def _ohne_doppelte(aus):
    """Zwei übersetzte Stücke nacheinander, das zweite beginnt mit dem Kürzel, mit dem das erste aufhört: das Kürzel
    geht nur einmal hinaus („wie gehts“ + „dir“ → HW R U, nicht HW R U U). Nur bei verschiedenen Wörtern –
    wer dasselbe Wort zweimal tippt, meint es so – und nie bei schon fertigem CW oder Unbekanntem."""
    letzt = None                                  # Index des letzten Stücks, das etwas sendet
    for j, (cw, original, art) in enumerate(aus):
        if not cw:
            continue
        if letzt is not None and art == "deutsch" and aus[letzt][2] == "deutsch" \
                and _klein(original) != _klein(aus[letzt][1]):
            vor, neu = aus[letzt][0].split(), cw.split()
            if vor and neu and vor[-1] == neu[0]:
                cw = " ".join(neu[1:])
                aus[j] = (cw, original, "deutsch" if cw else "weg")
        if cw:
            letzt = j
    return aus


def umsetzen(text, an=True, bekannt=()):
    """Text → (CW-Text, Stücke). Stücke: [(CW-Stück, Original, Art)] mit Art cw/deutsch/weg/unbekannt/trenner.
    an=False: nur Großbuchstaben und Umlaute (ä → AE), keine Übersetzung. bekannt: Wörter, die nicht als unbekannt
    markiert werden (eigener Name und QTH, Name und QTH der Gegenstation)."""
    cw, stuecke = _umsetzen(text, an)
    gross = {_gross(b) for b in bekannt if b}
    stuecke = [(c, o, "cw" if a == "unbekannt" and _gross(o).strip(".,!?;") in gross else a) for c, o, a in stuecke]
    return cw, stuecke


_SMILEY = re.compile(r"(?<!\S)(?:[:;]-?[)\]]+|[:;]-?[Dd]+|[Xx][Dd])(?!\S)")


def _umsetzen(text, an):
    text = (text or "").strip()
    if not text:
        return "", []
    if an:
        # Smileys sind Lachen: :-) → HI, :-D → HI HI (die Satzzeichen darin dürfen den Satz nicht trennen)
        text = _SMILEY.sub(lambda m: "haha" if m.group(0)[-1] in "dD" else "lach", text)
    woerter = text.split()
    # schon CW (auch klein getippt: „cq de dn9reh k“)? Dann nur groß schreiben. Nicht, wenn ein deutsches Wort dabei
    # ist, das es auch als Kürzel gibt („danke“, „dir“) – klein getippt ist das Deutsch und wird übersetzt.
    def deutsch(w):
        k = _klein(w.strip(".,!;?\"'()"))
        return not (w.isupper() and len(w) > 1) and WOERTER.get(k) not in (None, "", _gross(k))
    if not an or all(ist_cw(w.strip(".,!;")) for w in woerter) and not any(deutsch(w) for w in woerter):
        stuecke = [(_gross(w), w, "cw" if ist_cw(w.strip(".,!;")) else "unbekannt") for w in woerter]
        return " ".join(s[0] for s in stuecke), stuecke
    teile = _teilsaetze(text)
    stuecke = []
    for n, (ws, art) in enumerate(teile):
        uebersetzt = _uebersetzen(ws)
        if art == "?" and uebersetzt:
            for j in range(len(uebersetzt) - 1, -1, -1):
                if uebersetzt[j][0]:
                    cw, o, a = uebersetzt[j]
                    uebersetzt[j] = (cw + "?", o, a)
                    break
        stuecke.extend(uebersetzt)
        letzter = n == len(teile) - 1
        if not letzter:
            if art in (".", "?") or (art == "," and len(ws) >= 4 and len(teile[n + 1][0]) >= 3):
                if art != "?":
                    stuecke.append(("=", art, "trenner"))
    cw = " ".join(s[0] for s in stuecke if s[0])
    cw = re.sub(r"(= )+=", "=", cw)
    cw = re.sub(r"^= |\s=$", "", cw).strip()
    return cw, stuecke


def nicht_sendbar(cw):
    """Zeichen, die das Funkgerät nicht geben kann – genau die, die es beim Senden weglässt (Umlaute und Akzente
    wie É gibt es; die Klammern eines unbekannten Betriebszeichens „<XX>“ nicht, dann geht „XX“ hinaus)."""
    try:
        import dxm_cw as cwk_cat
        return sorted(set(cwk_cat.civ_text(cw)[1]) - set("{}"))        # offene Platzhalter werden eigens gemeldet
    except Exception:
        return sorted({z for z in cw if z not in _ERLAUBT})
