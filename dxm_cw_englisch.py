# -*- coding: utf-8 -*-
# Aus der CW-Konsole übernommen (Stand 1.0.178) – geändert sind nur die Namen der eingebundenen Module.
"""Englischer Fließtext im Empfang (Plauder-QSO): zerrissene Wörter zusammensetzen, knapp verlesene berichtigen.

Der Übersetzer in cwk_text kennt die Funksprache (Abkürzungen, Q-Gruppen, Rapport). Erzählt jemand in ganzen
englischen Sätzen, steht dort nichts Bekanntes. Dann hilft diese Wortliste: „SCHO OL W OULD“ → „school would“,
„HEST ORY“ → „history“, „OVEI“ → „over“. Übersetzt wird nicht – im KLARTEXT steht der aufgeräumte englische Satz."""

import functools
import re

import dxm_cw_text as cwk_text

_LISTE = """
a able about above accept across act actually add afraid after afternoon again against age ago agree ahead air all
allow almost alone along already also although always am among amount an and angry animal another answer antenna any
anyone anything anyway apart appear area arm army around arrive art as ask at aunt autumn away
baby back bad bag ball band bank bar base be beach bear beat beautiful became because become bed been beer before
began begin behind being believe bell below best better between big bike bill bird birthday bit black blood blue
board boat body book born boss both bottle bottom bought box boy bread break breakfast bridge bright bring broke
broken brother brought brown build building built bus business busy but buy by
cable call called came camp can cannot car card care careful carry case cat catch caught cause center century
certain chair chance change cheap check child children choose christmas church city class clean clear climb clock
close closed clothes cloud club coast coat coffee cold college color come coming common company complete computer
condition contact contest continue control cook cool copy corner cost could country couple course cousin cover
cross cry cup cut
daily dad dance dark date daughter day dead deal dear december decide deep degree did die different difficult
dinner direct do doctor does dog doing done door double doubt down dream dress drink drive drop dry during
each ear early earth east easy eat edge eight either electric else empty end engine engineer english enjoy enough
enter even evening ever every everyone everything exam example except excuse exercise expect explain eye
face fact factory fall family famous far farm fast father fear fee feel feet fell fellow felt few field fight fill
film final find fine finger finish fire first fish five flat floor flower fly follow food foot for force foreign
forest forget forgot form found four free french fresh friday friend from front fruit full fun funny future
game garden gave general gentle german get getting girl give given glad glass go god goes going gold gone good got
government grade grand grass great green grew ground group grow guess gun guy
had hair half hall hand happen happy hard has hat hate have he head health hear heard heart heat heavy held hello
help her here high hill him himself his history hit hobby hold hole holiday home hope horse hospital hot hotel hour
house how however hundred hungry hurry hurt husband
ice idea if ill important in inch indeed inside instead interest interesting into iron is island it its
job join joke journey joy judge jump june july just
keep kept key kid kill kind king kitchen knee knew know known
lady lake land language large last late later laugh law lay lead learn learned least leave left leg lend less
lesson let letter level library licence license lie life lift light like line list listen little live lived local
long look lose lost lot loud love lovely low luck lucky lunch
machine made mail main make man many map march mark market married master match matter may maybe me meal mean
meant measure meat meet meeting member memory men message met metal middle might mile milk mind mine minute miss
mistake modern moment monday money month moon more morning most mother mountain mouth move much music must my myself
name narrow nation near nearly necessary neck need neighbor never new news next nice night nine no nobody noise
none noon nor north nose not note nothing notice now number nurse
ocean of off offer office often oil old on once one only open operator or order other our out outside over own
page paid pain paint pair paper parent park part party pass past pay people perhaps period person phone pick
picture piece place plain plan plane plant play please pleasure pocket point police poor possible post pound power
practice present press pretty price private prize probably problem promise proud pull pupil push put
quarter queen question quick quiet quite
race radio rain raise ran rather reach read ready real really reason receive red remember repair report rest
result return rich ride right ring rise river road rock roof room round rule run
sad safe said sail salt same sand sat saturday save saw say school science sea season seat second see seem seen
sell send sense sent serious serve service set seven several shall shape share she ship shirt shoe shop short
should shoulder show shut sick side sign signal silver simple since sing sir sister sit six size skin sky sleep
slow small smile smoke snow so soft sold soldier some someone something sometimes son song soon sorry sort sound
south space speak special speed spend spent spoke sport spring square stand star start state station stay steel
step still stone stood stop store storm story straight strange street strong student study subject such sudden
sugar summer sun sunday supper suppose sure surprise sweet swim
table take taken talk tall taught tea teach teacher teaching team tell ten term test than thank that the their
them then there these they thick thin thing think third thirty this those though thought thousand three through
throw thursday ticket till time tired to today together told tomorrow tonight too took tool top touch toward town
trade train travel tree trip trouble true try tuesday turn twelve twenty twice two type
uncle under understand understood university until up upon us use used useful usual
valley very view village visit voice
wait walk wall want war warm was wash watch water wave way we weak wear weather wednesday week weekend weight
welcome well went were west wet what wheel when where whether which while white who whole whose why wide wife wild
will win wind window wine winter wire wish with within without woman women wonder wood word work worked working
world worry worse worst worth would write written wrong wrote
yard year yellow yes yesterday yet you young your yourself
"""
WOERTER = frozenset(_LISTE.split())
_NUR_BUCHSTABEN = re.compile(r"[A-Z]+")
# sehr kurze Wörter, die beim Zusammensetzen nicht als „Wort“ gelten – sonst bleibt jedes Bruchstück stehen
_KURZ_ECHT = frozenset("A I AM AN AS AT BE BY DO GO HE IF IN IS IT ME MY NO OF ON OR SO TO UP US WE".split())
# danach steht ein Name oder Ort – nicht an die Wortliste angleichen („NAME IS JOHN“ bleibt John)
_VOR_NAME = frozenset("NAME OP QTH HR CALLED NEAR FROM IN".split())
_nah_merk = {}


def ist_wort(w):
    w = (w or "").upper()
    if len(w) <= 2:
        return w in _KURZ_ECHT
    return w.lower() in WOERTER


def _nah(w):
    """Das englische Wort, als das w knapp verlesen sein kann, sonst None: gleich lang, genau ein Buchstabe anders,
    und dieser Buchstabe liegt im Morsezeichen dicht daneben (I/R, R/F, S/A) – oder dieselben Punkte und Striche,
    nur die Pausen anders gelesen."""
    w = w.upper()
    if w in _nah_merk:
        return _nah_merk[w]
    treffer = None
    if len(w) >= 4 and _NUR_BUCHSTABEN.fullmatch(w):
        ew = cwk_text.elemente(w)
        beste, wert, doppelt = None, 3, False
        for k in WOERTER:
            k = k.upper()
            if len(k) < 4:
                continue
            if len(k) == len(w):
                anders = [(a, b) for a, b in zip(w, k) if a != b]
                if len(anders) != 1:
                    continue
                d = cwk_text._abstand(cwk_text.elemente(anders[0][0]), cwk_text.elemente(anders[0][1]), 2)
            elif abs(len(k) - len(w)) == 1 and cwk_text.elemente(k) == ew:
                d = 0
            else:
                continue
            if d < wert:
                beste, wert, doppelt = k, d, False
            elif d == wert:
                doppelt = True
        if beste and not doppelt:
            treffer = beste
    _nah_merk[w] = treffer
    return treffer


def glaetten(woerter):
    """Wörter eines Durchgangs aufräumen. Rückgabe: Liste (kürzer, wenn Bruchstücke zusammengesetzt wurden)."""
    w = []
    for x in woerter:
        x = x.upper()
        if "<" in x and len(x) > 4 and x not in ("<AR>", "<SK>", "<KN>", "<BT>", "<AS>"):
            x = x.replace("<", "").replace(">", "")           # „W<AS>“: die Buchstaben A S, kein Betriebszeichen
        w.append(x)
    aus = []
    i = 0
    while i < len(w):
        x = w[i]
        nach = w[i + 1] if i + 1 < len(w) else ""
        if _NUR_BUCHSTABEN.fullmatch(x) and nach and _NUR_BUCHSTABEN.fullmatch(nach) and not (ist_wort(x) and ist_wort(nach)):
            zus = x + nach
            if len(zus) >= 4 and ist_wort(zus):
                aus.append(zus)                               # „SCHO OL“ → SCHOOL
                i += 2
                continue
            if len(zus) >= 6 and not ist_wort(x) and not ist_wort(nach) and _nah(zus):
                aus.append(_nah(zus))                         # „HEST ORY“ → HISTORY
                i += 2
                continue
        davor = aus[-1] if aus else ""
        name = davor in _VOR_NAME or (davor == "IS" and len(aus) >= 2 and aus[-2] == "NAME")
        if _NUR_BUCHSTABEN.fullmatch(x) and not ist_wort(x) and not name and _nah(x):
            x = _nah(x)                                       # „OVEI“ → OVER
        aus.append(x)
        i += 1
    return aus


def anteil(woerter):
    """Anteil englischer Wörter unter den Wörtern (ohne „=“ und Betriebszeichen)."""
    w = [x for x in woerter if x not in ("=", "BT", "-") and not x.startswith("<")]
    return (sum(1 for x in w if ist_wort(x)) / float(len(w))) if w else 0.0


def klartext(woerter):
    """Aufgeräumter englischer Satz für das Feld KLARTEXT – oder „“, wenn der Durchgang kein englischer Fließtext
    ist (weniger als drei längere englische Wörter oder weniger als 40 % bekannt)."""
    g = glaetten(woerter)
    lang = sum(1 for x in g if len(x) >= 3 and ist_wort(x))
    if lang < 3 or anteil(g) < 0.4:
        return ""
    teile = []
    for x in g:
        if x in ("=", "BT", "<BT>", "-"):
            if teile and not teile[-1].endswith("."):
                teile[-1] += "."
            continue
        teile.append("I" if x == "I" else x.lower() if ist_wort(x) else x)
    s = " ".join(teile)
    return "Englisch: " + s[:1].upper() + s[1:] if s else ""


# ---------------------------------------------------------------------------
# Ein ganzer Durchgang für das Feld KLARTEXT
# ---------------------------------------------------------------------------
STUECK_MAX = 40          # so viele Wörter hat ein Stück höchstens
BLOCK = 120              # längere Durchgänge werden blockweise übersetzt (feste Grenzen, kurze Rechenzeit)
LUECKE = "…"             # hier stand etwas, das nicht zu lesen war
_TRENNER = ("=", "BT", "<BT>", "-")


@functools.lru_cache(maxsize=16384)
def _stueck(text, streng):
    """Ein Stück als deutscher Satz: deutscher Fließtext aufgeräumt, Funksprache übersetzt, sonst als aufgeräumter
    englischer Satz, sonst „“."""
    w = text.split()
    if not any(len(x) > 1 for x in w):
        return ""                                             # nur einzelne Zeichen: Störung
    import dxm_cw_deutsch as cwk_deutsch
    return cwk_deutsch.klartext(w) or cwk_text.satz(text, streng) or klartext(w)


def _lesbar(x):
    """Ein Wort, das zwar nicht übersetzt wurde, aber sicher ein Wort ist: englisch (ab vier Buchstaben), ein
    Rufzeichen oder eine Zahl. Kurze Bruchstücke und Buchstabenfolgen ohne Sinn sind es nicht."""
    if len(x) >= 4 and _NUR_BUCHSTABEN.fullmatch(x):
        return ist_wort(x)
    if x.isdigit():
        return len(x) >= 2
    return len(x) >= 4 and cwk_text._ist_rufzeichen(x)


@functools.lru_cache(maxsize=512)
def _block(w, anfang):
    """Teile eines Blocks (Tupel von Wörtern): übersetzte Stücke, dazwischen LUECKE für Unlesbares.

    Von links nach rechts: ab jedem Wort das längste Stück (höchstens STUECK_MAX Wörter), das sich übersetzen
    lässt. Geht ab einem Wort nichts, wird es übersprungen. So hängt ein Stück nur von den Wörtern ab, die es
    selbst enthält – was einmal übersetzt dasteht, fällt nicht mehr weg, wenn die Station weitergibt und danach
    Unlesbares kommt; das Stück kann nur länger werden.
    anfang: der Block beginnt den Durchgang. Dort gilt das erste Stück wie bisher der ganze Durchgang („73“ allein
    ist ein Gruß); mitten im Gestörten braucht ein Stück mindestens zwei bekannte Teile."""
    teile, weg = [], []

    def punkte(rest):
        if rest and (len(rest) >= 4 or any(len(x) >= 4 for x in rest)) and (not teile or teile[-1] != LUECKE):
            teile.append(LUECKE)

    def luecke():
        """Was sich nicht übersetzen ließ. Lesbare Wörter, die unmittelbar an einen übersetzten Satz anschließen,
        bleiben stehen, wie sie gegeben wurden – der Satz hört nicht mittendrin auf. Für alles andere steht
        LUECKE; lesbare Wörter allein, ohne Satz davor, ergeben keine Zeile."""
        k = 0
        if teile and teile[-1] != LUECKE:
            gut = [_lesbar(x) for x in weg]
            for m, x in enumerate(weg):                       # kurzes Wort („THE“, „TOO“) neben einem lesbaren
                if not gut[m] and len(x) <= 3 and ist_wort(x) and ((m and gut[m - 1]) or (m + 1 < len(weg) and _lesbar(weg[m + 1]))):
                    gut[m] = True
            while k < len(weg) and gut[k]:
                k += 1
            if k:
                teile[-1] += ", " + ", ".join(weg[:k])
        punkte(weg[k:])
        del weg[:]

    i, n = 0, len(w)
    while i < n:
        if w[i] in _TRENNER:
            i += 1
            continue
        t, j = "", min(n, i + STUECK_MAX)
        while j > i:
            t = _stueck(" ".join(w[i:j]), not (anfang and i == 0))
            if t:
                break
            j -= 1
        if t:
            luecke()
            teile.append(t)
            i = j
        else:
            weg.append(w[i])
            i += 1
    luecke()
    return tuple(teile)


def durchgang(woerter, eigen=False):
    """Ein Durchgang für das Feld KLARTEXT: was sich übersetzen lässt als deutscher Satz (englischer Fließtext
    aufgeräumt), Unlesbares dazwischen als „…“. Leer nur, wenn gar nichts Bekanntes darin steht.

    Ein gut gelesener Durchgang ist ein einziges Stück – dann steht hier dasselbe wie bei cwk_text.satz().
    eigen: die eigene Aussendung. Sie wird nie gekürzt – jedes Wort steht da, übersetzt oder wie gegeben."""
    w = []
    for x in woerter:
        x = x.upper()
        if "=" in x and x != "=":                             # „WX=OK“: das Trennzeichen klebt an den Wörtern
            for k, st in enumerate(x.split("=")):
                if k:
                    w.append("=")
                if st:
                    w.append(st)
        else:
            w.append(x)
    if eigen:
        return cwk_text.satz(" ".join(w), alles=True)
    import dxm_cw_deutsch as cwk_deutsch
    de = cwk_deutsch.klartext(w)
    if de:
        return de                                             # deutscher Fließtext: der ganze Durchgang als Satz
    teile = []
    for a in range(0, len(w), BLOCK):
        for t in _block(tuple(w[a:a + BLOCK]), a == 0):
            if t != LUECKE or not teile or teile[-1] != LUECKE:
                teile.append(t)
    if not any(t != LUECKE for t in teile):
        return ""
    aus = ""
    for t in teile:
        if not aus:
            aus = t
        elif t == LUECKE or aus.endswith(LUECKE):
            aus += " " + t
        else:
            aus += ("" if aus[-1] in ".?!" else ".") + " " + t
    return aus
