# -*- coding: utf-8 -*-
# Aus der CW-Konsole übernommen (Stand 1.0.178) – geändert sind nur die Namen der eingebundenen Module.
"""Contest-Profile der CW-Konsole: je Contest, was gegeben wird, was die Gegenstation gibt, wie er im Cabrillo-Log
heißt und wie gezählt wird.

  gebe:    "nr"  – die laufende Nummer (001, 002 …)
           "itu" – die eigene ITU-Zone (Deutschland: 28)
           "cq"  – die eigene CQ-Zone (Deutschland: 14)
  erwarte: Liste (Bedingung, Art) – die erste passende Bedingung gilt. Bedingungen: ein Landeskürzel wie im
           Länderverzeichnis („9A“, „VE“), "wve" (USA mit Alaska und Hawaii, Kanada, Mexiko), "mm" (Seefunk /MM, /AM)
           und "*" (alle anderen).
           Arten: "nummer" (laufende Nummer), "staat" (US-Staat, kanadische Provinz, mexikanischer Staat – nach der
           Liste der ARRL), "itu" (ITU-Zone 1–90), "cq" (CQ-Zone 1–40), "text" (Kürzel wie der Bezirk in 9A),
           "itu_text" (ITU-Zone oder das Kürzel eines Verbands, IARU).
  frage:   was F6 bei dieser Art fragt („NR?“ oder „QTH?“).

Das gewählte Profil steht in den Einstellungen (QSO-Baukasten → Contest) und wird beim Start mit setzen() gesetzt.
Ohne Wahl gilt der ARRL-10-m-Contest wie bisher."""

PROFILE = [
    {"id": "ARRL-10", "name": "ARRL 10-Meter Contest", "gebe": "nr",
     "erwarte": [("mm", "nummer"), ("wve", "staat"), ("*", "nummer")],
     "hinweis": "Rapport und laufende Nummer. USA, Kanada und Mexiko geben ihren Staat bzw. ihre Provinz."},
    {"id": "9A-DX", "name": "9A DX Contest (Kroatien)", "gebe": "itu",
     "erwarte": [("9A", "text"), ("*", "itu")],
     # Kürzel der Bezirke wie auf den Autokennzeichen (Liste aus den Regeln des Contests)
     "texte": ("BJ BM CK DA DE DU DJ GS IM KA KC KR KT KZ MA NA NG OG OS PU PZ RI SB SK SL ST SI VK VT VU VZ ZD "
               "ZG ZU").split(),
     "hinweis": "Rapport und ITU-Zone (Deutschland 28). Stationen aus Kroatien geben ihren Bezirk wie auf dem "
                "Autokennzeichen (z. B. ZG, ST)."},
    {"id": "RAC-WINTER", "name": "RAC Winter Contest", "gebe": "nr",
     "erwarte": [("VE", "staat"), ("*", "nummer")],
     "hinweis": "Rapport und laufende Nummer. Stationen aus Kanada geben ihre Provinz."},
    {"id": "IARU-HF", "name": "IARU HF World Championship", "gebe": "itu",
     "erwarte": [("*", "itu_text")],
     "hinweis": "Rapport und ITU-Zone. Die Zentralen der Verbände geben ihr Kürzel (z. B. DARC) – das steht dann als Text."},
    {"id": "CQ-WW-CW", "name": "CQ WW DX Contest (CW)", "gebe": "cq",
     "erwarte": [("*", "cq")],
     "hinweis": "Rapport und CQ-Zone (Deutschland 14)."},
    {"id": "DX-NR", "name": "Anderer Contest: Rapport und laufende Nummer", "gebe": "nr", "frei": True,
     "erwarte": [("*", "nummer")],
     "hinweis": "Für Conteste, in denen alle Rapport und laufende Nummer geben. Darunter die Kennung des Contests "
                "eintragen, wie sie im Cabrillo-Log steht (z. B. RDXC) – unter ihr wird geloggt und exportiert."},
]
VORGABE = "ARRL-10"
FRAGE = {"staat": "QTH?"}                         # sonst „NR?“ (heißt im Contest: Austausch bitte noch einmal)
WVE = ("K", "VE", "XE", "KH6", "KL")

_aktiv = VORGABE
_frei = ""


def profil(pid=None):
    pid = (pid or _aktiv or VORGABE).upper()
    for p in PROFILE:
        if p["id"] == pid:
            return p
    return PROFILE[0]


def setzen(pid, frei=""):
    """Gewähltes Profil (aus den Einstellungen). Unbekannt: ARRL-10. frei: Kennung beim „anderen Contest“."""
    global _aktiv, _frei
    _aktiv = profil(pid)["id"]
    _frei = frei_kennung(frei)


def frei_kennung(t):
    """Kennung so, wie sie im Cabrillo-Log stehen darf: groß, nur Buchstaben, Ziffern und Bindestrich."""
    return "".join(c for c in (t or "").strip().upper().replace(" ", "-") if c.isalnum() and c.isascii() or c == "-")[:24]


def aktiv():
    """Kennung, unter der geloggt wird (Feld CONTEST_ID) – beim anderen Contest die eingetragene."""
    if profil().get("frei"):
        return _frei or "DX-NR"
    return _aktiv


def ist_arrl10(pid=None):
    return profil(pid)["id"] == "ARRL-10"


def _land(call):
    try:
        import dxm_cw_woerter as cwk_cty
        return cwk_cty.laden().lookup(call)
    except Exception:
        return None


def art(call, pid=None):
    """Was gibt diese Station in diesem Contest? Eine der Arten oben – None ohne Rufzeichen oder bei unbekanntem
    Land, wenn es darauf ankommt."""
    call = (call or "").strip().upper()
    if not call:
        return None
    regeln = profil(pid)["erwarte"]
    lk = None
    for bed, a in regeln:
        if bed == "*":
            return a
        if bed == "mm":
            if call.endswith(("/MM", "/AM")):
                return a
            continue
        if lk is None:
            lk = _land(call) or {}
            if not lk:
                return None                       # Land unbekannt: beides möglich
        p = (lk.get("e") or {}).get("p")
        if (bed == "wve" and p in WVE) or p == bed:
            return a
    return None


def texte():
    """Erlaubte Kürzel im gewählten Contest (Bezirke in 9A) – None: jedes kurze Kürzel."""
    return profil().get("texte")


def frage(a):
    return FRAGE.get(a, "NR?")


def eigene_zone(mein_call, welche):
    """Eigene ITU- oder CQ-Zone aus dem Rufzeichen (Länderverzeichnis) – „28“ bzw. „14“ für DL. Leer, wenn unbekannt."""
    lk = _land((mein_call or "").strip().upper())
    if not lk:
        return ""
    try:
        return str(int(lk.get("itu" if welche == "itu" else "cq")))
    except (TypeError, ValueError):
        return ""


def gebe_text(pid, nr_text, mein_call):
    """Was hinter dem Rapport gegeben wird: die laufende Nummer oder die eigene Zone."""
    g = profil(pid)["gebe"]
    if g in ("itu", "cq"):
        return eigene_zone(mein_call, g) or nr_text
    return nr_text


def anzeige(pid, nr, mein_call):
    """Was als Nächstes gegeben wird, kurz für Knopf und Feld: „Nr. 012“ oder „Zone 28“."""
    g = profil(pid)["gebe"]
    if g in ("itu", "cq"):
        z = eigene_zone(mein_call, g)
        if z:
            return "Zone %s" % z
    return "Nr. %03d" % int(nr or 1)


def sendet_nummer(pid=None):
    return profil(pid)["gebe"] == "nr"


def profil_fuer(name):
    """Welches Profil passt zu einem Termin im Contest-Kalender („9A DX Contest (80-10m)“)? None: keines."""
    n = " ".join((name or "").upper().replace("-", " ").split())
    if "RTTY" in n or "SSB" in n or "WPX" in n:
        return None
    for stich, pid in (("9A DX", "9A-DX"), ("ARRL 10 METER", "ARRL-10"), ("ARRL 10 M", "ARRL-10"),
                       ("RAC WINTER", "RAC-WINTER"), ("IARU HF", "IARU-HF"), ("CQ WW DX CONTEST CW", "CQ-WW-CW"),
                       ("CQ WW CW", "CQ-WW-CW")):
        if stich in n:
            return pid
    return None


def kalender_hinweis(kal, jetzt=None):
    """Läuft ein Contest aus dem Kalender (oder beginnt er in 24 Stunden), für den ein anderes Profil gewählt ist?
    Dann ein Satz für den Empfang – sonst None."""
    import time
    jetzt = time.time() if jetzt is None else jetzt
    try:
        termine = kal.laufend(jetzt) + [t for t in kal.kommende(jetzt) if t["start"] - jetzt <= 86400]
    except Exception:
        return None
    for t in termine:
        pid = profil_fuer(t.get("name"))
        if pid and pid != _aktiv:
            return ("Für „%s“ in den Einstellungen (QSO-Baukasten → Contest) „%s“ wählen – gewählt ist „%s“."
                    % (t["name"], profil(pid)["name"], profil()["name"]))
    return None


def uebung_austausch(call, zufall, vorschlag):
    """Übung: was diese Station im gewählten Contest gibt. vorschlag: was sie im ARRL-10-m-Contest gäbe (Staat
    oder Nummer) – bleibt, wo es passt."""
    if ist_arrl10():
        return vorschlag
    a = art(call) or "nummer"
    if a == "staat":
        return vorschlag if not vorschlag.isdigit() else "ON"
    if a in ("itu", "cq", "itu_text"):
        lk = _land(call)
        try:
            return str(int(lk.get("cq" if a == "cq" else "itu")))
        except (AttributeError, TypeError, ValueError):
            return "28" if a != "cq" else "14"
    if a == "text":
        return zufall.choice(texte() or ["ZG"])
    return vorschlag if vorschlag.isdigit() else "%03d" % zufall.randint(1, 380)


def uebung_vorwahl():
    """Übung: Landeskennungen, die im gewählten Contest etwas Eigenes geben (9A) – die kommen öfter dran."""
    return [b for b, _a in profil()["erwarte"] if b not in ("*", "mm", "wve", "VE")]


def zone_wert(n, art_):
    """„28“, „2N“ (Kurzziffern), „028“ als Zone – im Bereich 1–90 (ITU) bzw. 1–40 (CQ). Sonst None."""
    import dxm_cw_text as cwk_text
    w = cwk_text.austausch_wert(n, True, "nummer")
    if not w or not w.isdigit():
        return None
    z = int(w)
    return str(z) if 1 <= z <= (90 if art_ == "itu" else 40) else None
