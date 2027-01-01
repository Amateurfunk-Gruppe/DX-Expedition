# -*- coding: utf-8 -*-
# Aus der CW-Konsole übernommen (Stand 1.0.178) – geändert sind nur die Namen der eingebundenen Module.
"""Deutscher Fließtext im Empfang (Plauder-QSO): als Satz zeigen, zusammengezogene Wörter trennen, zerrissene
zusammensetzen, knapp verlesene berichtigen.

Der Übersetzer in cwk_text kennt die Funksprache, cwk_englisch den englischen Fließtext. Erzählt jemand in ganzen
deutschen Sätzen, steht dort fast nichts Bekanntes – der Durchgang galt als unlesbar und fehlte im Feld KLARTEXT.
Mit dieser Wortliste steht er dort als deutscher Satz: „HASTJADAS IST OFT SO“ → „hast ja das ist oft so“,
„KOMIS CH“ → „komisch“, „NIPOL“ → „Dipol“. Abkürzungen der Funksprache (FB, DX, QSO) bleiben, wie sie gegeben
wurden; was nicht zu erkennen ist, bleibt in Großbuchstaben stehen. Am gelesenen Text (GEHÖRT) ändert sich nichts."""

import functools
import re

import dxm_cw_text as cwk_text

# ---------------------------------------------------------------------------
# Wortliste (Schreibweise wie im Satz; Umlaute werden für den Vergleich zu AE, OE, UE, SS)
# ---------------------------------------------------------------------------
_KLEIN = """
der die das den dem des ein eine einen einem einer eines kein keine keinen keinem keiner
ich du er sie es wir ihr mich dich sich uns euch mir dir ihm ihn ihnen ihre ihren ihrem ihrer
mein meine meinen meinem meiner dein deine deinen deinem deiner sein seine seinen seinem seiner
unser unsere unseren unserem unserer euer eure euren eurem dieser diese dieses diesen diesem jener jene
welcher welche welches welchen solche solcher solchen
und oder aber denn weil dass ob wenn als wie wo was wer wen wem warum wieso weshalb wann woher wohin damit
obwohl sondern sowie doch jedoch also dann danach davor dabei dafür dagegen damals daher dahin darauf daraus
darin darum darüber darunter davon dazu dazwischen deshalb deswegen trotzdem außerdem ausserdem allerdings
eigentlich natürlich vielleicht wahrscheinlich bestimmt leider gerne gern lieber hoffentlich übrigens nämlich
sogar zwar etwa ungefähr fast kaum nur noch schon erst wieder immer nie niemals oft manchmal selten meistens
meist gerade eben jetzt nun heute gestern morgen übermorgen vorgestern bald gleich sofort später früher vorher
nachher inzwischen mittlerweile endlich zuerst zuletzt schließlich schliesslich ansonsten sonst jedenfalls
überhaupt irgendwie irgendwo irgendwann irgendwas genau soweit sowieso ebenfalls ebenso wenigstens mindestens
höchstens besonders vor allem zumindest
hier da dort oben unten vorne vorn hinten links rechts drinnen draußen draussen überall nirgends hin her hinaus
heraus hinein herein hinauf herunter rüber raus rein rauf runter weg zurück weiter zusammen allein daheim
unterwegs
in an auf aus bei mit nach von vor zu zum zur im am ans ins vom beim über unter neben zwischen durch für gegen
ohne um bis seit während wegen trotz statt ab aufm aufn fürs ums übers
nicht nichts nix ja nein mal halt wohl auch so sehr ganz ziemlich recht etwas viel viele vielen vieles wenig
wenige mehr weniger genug alle alles allen allem aller jeder jede jedes jeden jedem man jemand niemand beide
beiden einige einigen manche mancher manchen andere anderen anderer anderes anderem selbst selber
eins zwei drei vier fünf sechs sieben acht neun zehn elf zwölf zwanzig dreißig dreissig vierzig fünfzig
sechzig siebzig achtzig neunzig hundert tausend erste ersten erster erstes zweite zweiten dritte dritten
letzte letzten letzter letztes nächste nächsten nächster nächstes einmal zweimal dreimal nochmal nochmals
plus minus circa etwa pro
na naja nee nö ach oh tja hm OK okay klar jo bitte danke gell dat wat
sein bin bist ist sind seid war warst waren wart gewesen wäre wären wärst sei
haben habe hab hast hat habt hatte hattest hatten hattet gehabt hätte hätten hättest
werden werde wirst wird werdet wurde wurden wurdest geworden würde würden würdest worden
können kann kannst könnt konnte konnten konntest gekonnt könnte könnten könntest
müssen muss musst müsst musste mussten musstest müsste müssten
sollen soll sollst sollt sollte sollten solltest
wollen will willst wollt wollte wollten wolltest gewollt
dürfen darf darfst dürft durfte durften dürfte dürften
mögen mag magst mochte mochten möchte möchten möchtest gemocht
wissen weiß weiss weißt weisst wisst wusste wussten gewusst wüsste
gehen gehe geh gehst geht ging gingen gingst gegangen
kommen komme komm kommst kommt kam kamen kamst gekommen ankommen angekommen mitkommen zurückkommen vorkommen
sehen sehe seh siehst sieht seht sah sahen gesehen aussehen ausgesehen ansehen angesehen fernsehen
geben gebe gib gibst gibt gebt gab gaben gegeben abgeben angeben angegeben aufgeben aufgegeben
nehmen nehme nehm nimm nimmst nimmt nehmt nahm nahmen genommen mitnehmen teilnehmen abnehmen aufnehmen
aufgenommen übernehmen unternehmen
stehen stehe stehst steht stand standen gestanden aufstehen aufgestanden
finden finde find findest findet fand fanden gefunden stattfinden stattgefunden
bleiben bleibe bleib bleibst bleibt blieb blieben geblieben
liegen liege liegst liegt lag lagen gelegen
sitzen sitze sitzt saß sass saßen sassen gesessen
fahren fahre fährst fährt fahrt fuhr fuhren gefahren
laufen laufe läufst läuft lauft lief liefen gelaufen
lesen lese liest lest las lasen gelesen mitlesen mitgelesen
schreiben schreibe schreibst schreibt schrieb schrieben geschrieben mitschreiben mitgeschrieben
sprechen spreche sprichst spricht sprecht sprach sprachen gesprochen
essen esse isst esst aß gegessen trinken trinke trinkst trinkt trank tranken getrunken
schlafen schlafe schläfst schläft schlief geschlafen
helfen helfe hilfst hilft helft half halfen geholfen
treffen treffe triffst trifft trefft traf trafen getroffen betreffen betrifft betraf betroffen
bringen bringe bringst bringt brachte brachten gebracht mitbringen mitgebracht verbringen verbracht
denken denke denk denkst denkt dachte dachten gedacht nachdenken
kennen kenne kennst kennt kannte kannten gekannt nennen nenne nennt nannte genannt
tun tue tu tust tut tat taten getan
lassen lasse lass lässt lasst ließ liess ließen liessen gelassen
halten halte hältst hält haltet hielt hielten gehalten erhalten behalten unterhalten aushalten
fallen falle fällst fällt fiel fielen gefallen ausfallen ausgefallen
rufen rufe rufst ruft rief riefen gerufen anrufen angerufen
ziehen ziehe ziehst zieht zog zogen gezogen umziehen umgezogen
fliegen fliege fliegst fliegt flog flogen geflogen
verstehen verstehe verstehst versteht verstand verstanden
bekommen bekomme bekommst bekommt bekam bekamen
beginnen beginne beginnt begann begonnen fangen anfangen fange fang fängst fängt fing fingen gefangen angefangen
gewinnen gewinne gewinnt gewann gewonnen verlieren verliere verliert verlor verloren
vergessen vergesse vergisst vergaß vergass
heißen heissen heiße heisse heißt heisst hieß hiess
scheinen scheint schien geschienen steigen steigt stieg gestiegen
schneiden schneide schneidet schnitt geschnitten mitschneiden mitgeschnitten
tragen trage trägst trägt trug getragen schlagen schlägt schlug geschlagen
wachsen wächst wuchs gewachsen waschen wäscht wusch gewaschen
brechen bricht brach gebrochen unterbrechen unterbrochen abbrechen abgebrochen
sterben stirbt starb gestorben werfen wirft warf geworfen
schließen schliessen schließt schliesst schloss geschlossen anschließen angeschlossen
messen messe misst maß gemessen hängen hänge hängt hing gehangen
klingen klingt klang geklungen singen singt sang gesungen springen springt sprang gesprungen
schwimmen schwimmt schwamm geschwommen bieten bietet bot geboten anbieten angeboten
bitten bittet bat gebeten leihen leiht lieh geliehen frieren friert fror gefroren
verbinden verbindet verband verbunden erfahren erfährt erfuhr
laden lade lädt lud geladen einladen eingeladen raten rät riet geraten
empfangen empfange empfängt empfing senden sende sendest sendet sandte gesendet gesandt
backen backt gebacken braten brät gebraten
gefallen gefällt gefiel entscheiden entscheidet entschied entschieden beschließen beschlossen
"""
_NOMEN = """
Zeit Zeiten Jahr Jahre Jahren Jahres Monat Monate Monaten Woche Wochen Tag Tage Tagen Tages Stunde Stunden
Minute Minuten Sekunde Sekunden Morgen Vormittag Mittag Nachmittag Abend Abende Nacht Nächte Wochenende
Montag Dienstag Mittwoch Donnerstag Freitag Samstag Sonntag Januar Februar März April Mai Juni Juli August
September Oktober November Dezember Frühling Frühjahr Sommer Herbst Winter Weihnachten Ostern Pfingsten
Silvester Neujahr Urlaub Ferien Feiertag Feiertage Geburtstag Datum Uhr Moment
Mann Männer Frau Frauen Kind Kinder Kindern Sohn Söhne Tochter Töchter Vater Mutter Eltern Bruder Schwester
Opa Oma Enkel Enkelin Familie Freund Freunde Freunden Freundin Nachbar Nachbarn Kollege Kollegen Chef Leute
Leuten Mensch Menschen Herr Herren Dame Damen Junge Jungs Mädchen Name Namen Alter
Haus Häuser Hause Wohnung Zimmer Küche Bad Keller Dach Dachboden Garten Balkon Terrasse Garage Tür Fenster
Wand Boden Tisch Stuhl Bett Schrank Lampe Licht Heizung Ofen Strom Wasser Gas Öl Holz Schuppen Hütte
Stadt Städte Dorf Land Länder Ort Straße Strasse Weg Platz Berg Berge Bergen Tal Fluss See Meer Wald Feld
Wiese Insel Küste Norden Süden Osten Westen Nähe Gegend Heimat Welt Erde Himmel Sonne Mond Sterne Ausland
Wetter Regen Schnee Wind Sturm Nebel Gewitter Frost Eis Hitze Kälte Wärme Temperatur Temperaturen Grad
Wolken Sonnenschein Luft Luftdruck Hochdruck Tiefdruck Schauer Glatteis
Arbeit Beruf Firma Büro Rente Renten Rentner Pension Ruhestand Schule Geld Euro Preis Preise Kosten Steuer
Steuern Bank Konto Auto Autos Wagen Zug Bahn Bus Fahrrad Rad Flugzeug Schiff Boot Reise Fahrt Flug Stau
Essen Frühstück Mittagessen Abendessen Kaffee Tee Bier Wein Brot Kuchen Fleisch Fisch Gemüse Obst Hunger Durst
Arzt Krankenhaus Gesundheit Kopf Hand Hände Fuß Fuss Bein Arm Rücken Herz Auge Augen Ohr Ohren Erkältung
Sache Sachen Ding Dinge Teil Teile Stück Stücke Seite Ende Anfang Mitte Grund Gründe Frage Fragen Antwort
Problem Probleme Lösung Idee Ideen Plan Pläne Spaß Spass Freude Glück Pech Angst Ärger Stress Ruhe Lust
Hilfe Dank Gruß Gruss Grüße Grüsse Wunsch Wünsche Meinung Ahnung Erfahrung Beispiel Fall Fehler Unterschied
Möglichkeit Gelegenheit Zukunft Vergangenheit Leben Tod Geschichte Nachricht Nachrichten Zeitung Buch Bücher
Brief Bild Bilder Foto Fotos Film Musik Sport Spiel Hobby Verein Club Treffen Besuch Fest Feier Hammer Mist
Quatsch Unsinn Zufall Wunder Thema Sinn Zweck Rest Menge Anzahl Zahl Zahlen Prozent Hälfte Größe Länge Höhe
Breite Gewicht Kilo Liter Richtung Stelle Lage Zustand Ordnung Bescheid Achtung Vorsicht Gefahr Schaden
Politik Politiker Regierung Staat Gesetz Krieg Frieden Wahl Wahlen Partei Wirtschaft Krise
Computer Rechner Laptop Handy Telefon Internet Programm Programme Software Hardware Datei Daten Bildschirm
Tastatur Maus Drucker Netz Netzwerk Kabel Stecker Buchse Batterie Akku Netzteil Gerät Geräte Maschine Motor
Werkzeug Schraube Schrauben Rohr Stange Seil Leiter Kiste Tasche
Funk Funkamateur Funkamateure Funker Funkgerät Funkbetrieb Funkverbindung Amateurfunk Station Stationen
Antenne Antennen Dipol Draht Mast Turm Rotor Vertikalantenne Drahtantenne Langdraht Sender Empfänger
Endstufe Leistung Watt Frequenz Frequenzen Band Bänder Bändern Betrieb Betriebsart Telegrafie Morsetaste Taste
Tempo Signal Signale Signalen Rauschen Störung Störungen Störpegel Pegel Rapport Empfang Sendung Verbindung
Verbindungen Kontakt Rufzeichen Standort Bedingungen Ausbreitung Sonnenflecken Kurzwelle Mittelwelle
Langwelle Wellen Meter Kilometer Kilohertz Megahertz Hertz Filter Kopfhörer Lautsprecher Mikrofon Tuner
Speiseleitung Stehwelle Stehwellenverhältnis Erdung Blitz Spannung Volt Ampere Ohm Widerstand Kondensator
Spule Schaltung Platine Bausatz Messgerät Lötkolben Wettbewerb Diplom Logbuch Karte Karten Runde Klönrunde
Ortsverband Relais Bake Baken Satellit Kanal Decoder Mitschnitt Lizenz Prüfung Klasse Aufbau Abgleich
Anpassung Resonanz Abstimmung Reichweite Skip Bandöffnung Öffnung
Deutschland Österreich Schweiz Holland Frankreich Italien Spanien England Polen Dänemark Schweden Norwegen
Finnland Russland Ungarn Tschechien Belgien Portugal Griechenland Amerika Europa Japan Asien Afrika Kanada
Berlin Hamburg München Köln Frankfurt Stuttgart Bayern Franken Sachsen Hessen Thüringen Ruhrgebiet Nordsee
Ostsee Alpen Rhein Main Donau Elbe
"""
# regelmäßige Verben (Grundform); die Formen werden gebildet
_VERBEN = """
machen sagen fragen hören glauben meinen brauchen kaufen suchen leben wohnen arbeiten spielen lernen lehren
zeigen stellen legen setzen stecken holen bauen löten testen warten kosten starten funken tasten morsen üben
hoffen freuen danken grüßen grüssen wünschen reden melden antworten klappen passen schaffen schauen gucken
kochen putzen regnen schneien stürmen drehen kriegen merken fühlen führen folgen fehlen reichen reisen
landen parken tanken zahlen zählen schicken packen drücken öffnen rechnen zeichnen trocknen lachen weinen
lieben stimmen schalten hocken pflegen leeren füllen heizen kühlen rauschen stören knacken brummen nutzen
planen prüfen loggen löschen drucken tippen klicken kleben bohren sägen hängen stützen spannen kürzen
wickeln rollen ruhen dienen lohnen wirken winken tauschen wechseln sammeln basteln klingeln segeln angeln
feiern dauern wandern ändern kümmern ärgern wundern speichern liefern steuern erinnern
"""
_VERBEN_OHNE_GE = """
verkaufen versuchen besuchen bezahlen erzählen erklären erreichen erleben erlauben entschuldigen benutzen
verwenden bestätigen verbessern verstärken bestellen gehören bemerken bedeuten begrüßen erwarten erledigen
verdienen verpassen versorgen verlegen verlängern verkürzen reparieren probieren funktionieren telefonieren
studieren interessieren gratulieren kontrollieren installieren montieren optimieren passieren notieren
informieren diskutieren experimentieren kopieren
"""
_VERBEN_TRENNBAR = """
ein|schalten aus|schalten um|schalten ab|stimmen zu|hören auf|hören auf|bauen ab|bauen um|bauen ein|bauen
auf|machen zu|machen aus|machen mit|machen ein|stellen ab|stellen auf|stellen her|stellen vor|stellen
ein|kaufen ab|holen auf|passen an|schauen zu|schauen aus|probieren auf|räumen ab|warten ein|richten
an|melden ab|melden durch|drehen ab|schalten an|schalten ein|speisen nach|messen aus|rechnen
"""
_ADJEKTIVE = """
gut schlecht groß gross klein neu alt jung lang kurz tief breit schmal dick dünn schwer leicht stark schwach
schnell langsam laut warm kalt heiß heiss kühl nass trocken hell schön nett lieb freundlich ruhig früh spät
weit nah voll leer offen fertig richtig falsch wichtig möglich unmöglich nötig einfach schwierig interessant
langweilig lustig traurig froh glücklich zufrieden wach krank gesund tot billig günstig frei besetzt sicher
klar sauber schmutzig frisch faul fleißig klug dumm schlau reich arm ganz halb gleich ähnlich verschieden
normal toll herrlich wunderbar schlimm furchtbar komisch seltsam merkwürdig bekannt fremd deutsch englisch
privat technisch digital analog elektrisch automatisch direkt regelmäßig täglich sonnig wolkig neblig windig
trüb bewölkt rot grün blau gelb schwarz weiß grau braun bunt kaputt defekt horizontal vertikal wirklich
tatsächlich gemütlich bequem praktisch nützlich herzlich eigen kräftig mächtig riesig winzig häufig selten
plötzlich endgültig vorläufig gesamt einzeln einzig aktuell modern uralt schick stabil kompliziert
"""
_ADJ_EXTRA = """
hoch hohe hoher hohes hohen hohem höher höchste dunkel dunkle dunkler dunkles dunklen teuer teure teurer teures
teuren müde leise böse beste besten bester besser größer grösser kleiner älter jünger länger kürzer stärker
schwächer schneller wärmer kälter näher mehr meiste meisten super prima extra prima lila rosa
"""
# Wörter der Funksprache und der Technik, die im deutschen Plauder-QSO so stehen bleiben (Großbuchstaben)
FUNK = frozenset("""
WEBSDR SDR WEB RBN FLEX MAGLOOP LOOP SWR CONDX CONDS CONDITIONS DX QSO QSOS QSL QRM QRN QSB QRP QRO QTH QRX
QRV QRT QSY QRG QRL RIG PA ANT PWR WX TEMP HR UR ES FB VY TNX TKS DR OM YL XYL OP NAME RST CW SSB FM AM USB
LSB AGC AFC DSP NR NB VFO PTT ATU TRX RX TX NOISE BEAM YAGI GP LW BALUN UNUN KOAX COAX PSK RTTY FT8 FT4 POTA
SOTA IOTA DARC DOK OV CQ DE TEST GM GA GE GN GD GB CU CUL AGN BK SK KN AR HW CPI CFM RPT INFO MSG NIL NW PSE
SRI ABT BCNU WDR WDS MTR MHZ KHZ KW MW DB HPE GL GUD 73 55 88 USA DL WKD WRK
""".split())
# danach steht ein Name oder Ort – nicht an die Wortliste angleichen
_VOR_NAME = frozenset("NAME OP QTH HEISSE HEISST IN AUS BEI".split())
# Wörter mit zwei Buchstaben, die beim Trennen einer Kette als Wort gelten
_ZWEI = frozenset("JA DU ER ES IN AN AM IM UM ZU SO DA OB WO AB NA OK".split())

_UML = (("Ä", "AE"), ("Ö", "OE"), ("Ü", "UE"), ("ß", "SS"), ("ẞ", "SS"))


def _schluessel(w):
    w = w.upper()
    for a, b in _UML:
        w = w.replace(a, b)
    return w.replace("ß", "SS")


def _bauen():
    liste = {}

    def dazu(w):
        liste.setdefault(_schluessel(w), w)

    for w in _KLEIN.split():
        dazu(w)
    for w in _ADJEKTIVE.split():
        stamm = w
        for e in ("", "e", "er", "es", "en", "em"):
            dazu(stamm + e)
    for w in _ADJ_EXTRA.split():
        dazu(w)

    def formen(inf, vor="", ge=True):
        if inf.endswith("eln") or inf.endswith("ern"):
            s = inf[:-1]
            alle = [inf, s + "e", s[:-2] + s[-1] + "e", s + "st", s + "t", s + "te", s + "ten", s + "test"]
            part = s + "t"
        else:
            s = inf[:-2]
            hart = s[-1] in "td" or (s[-1] in "nm" and s[-2] not in "aeiouäöühlrnm")
            b = "e" if hart else ""
            du = s + ("t" if s[-1] in "sßzx" and not hart else b + "st")
            alle = [inf, s + "e", s, du, s + b + "t", s + b + "te", s + b + "ten", s + b + "test", s + b + "tet"]
            part = s + b + "t"
        for f in alle:
            dazu(vor + f)
        dazu(vor + ("ge" if ge else "") + part)
        return alle, part

    for w in _VERBEN.split():
        formen(w)
    for w in _VERBEN_OHNE_GE.split():
        formen(w, ge=False)
    for w in _VERBEN_TRENNBAR.split():
        vor, inf = w.split("|")
        alle, part = formen(inf)
        dazu(vor + inf)
        dazu(vor + "zu" + inf)
        dazu(vor + "ge" + part)
    for w in _NOMEN.split():
        dazu(w)
    return liste


WOERTER = _bauen()                      # Schlüssel (groß, AE/OE/UE/SS) → Schreibweise im Satz
_NUR_BUCHSTABEN = re.compile(r"[A-ZÄÖÜ]+")
_NACH_ELEMENTEN = {}
for _k in WOERTER:
    if len(_k) >= 3:
        _e = cwk_text.elemente(_k)
        if _e:
            _NACH_ELEMENTEN.setdefault(_e, []).append(_k)
_NACH_LAENGE = {}
for _k in WOERTER:
    _NACH_LAENGE.setdefault(len(_k), []).append(_k)
_nah_merk = {}


def ist_wort(w):
    """Deutsches Wort der Liste? Wörter mit zwei Buchstaben nur die wirklich gebräuchlichen."""
    k = _schluessel(w or "")
    if len(k) < 2:
        return False
    if len(k) == 2:
        return k in _ZWEI
    return k in WOERTER


def _funk(w):
    """Wort der Funksprache, Rufzeichen, Zahl oder Rapport – bleibt stehen, wie es gegeben wurde."""
    w = w.upper()
    return w in FUNK or bool(re.fullmatch(r"[0-9]+[A-Z]{0,2}", w)) or cwk_text._ist_rufzeichen(w)


def _nah(w):
    """Das deutsche Wort, als das w knapp verlesen sein kann, sonst None:
    – ein unsicheres Zeichen („·“) passt nur zu einem einzigen Wort,
    – dieselben Punkte und Striche, nur die Pausen anders gelesen („WEC“ → WENN, „GEHOEÄ“ → GEHOERT),
    – gleich lang, genau ein Buchstabe anders, und der liegt im Morsezeichen dicht daneben („NIPOL“ → DIPOL).
    Kommen zwei Wörter gleich gut in Frage („SOCH“: DOCH oder HOCH), bleibt es beim Gelesenen."""
    roh = (w or "").upper()
    w = _schluessel(w)
    if roh in _nah_merk:
        return _nah_merk[roh]
    treffer = None
    if "·" in w:
        if len(w) >= 4 and w.count("·") <= 2 and w.count("·") * 2 < len(w):
            rx = re.compile(re.escape(w).replace(re.escape("·"), "[A-Z]"))
            pass_ = [k for k in _NACH_LAENGE.get(len(w), ()) if rx.fullmatch(k)]
            if len(pass_) == 1:
                treffer = pass_[0]
    else:
        ew = cwk_text.elemente(roh)
        gleich = [k for k in _NACH_ELEMENTEN.get(ew, ()) if k != w and abs(len(k) - len(w)) <= 2] if ew else []
        # dieselben Punkte und Striche: nur bei längeren Wörtern oder wenn ein Sonderzeichen gelesen wurde
        # („UÇ“ = U N D) – wenige gewöhnliche Buchstaben passen zu oft zufällig auf ein anderes Wort („DAT“ → DEM)
        if not (len(roh) >= 5 or not re.fullmatch(r"[A-Z]+", roh)):
            gleich = []
        ersatz = []
        if len(roh) >= 4 and re.fullmatch(r"[A-Z]+", roh):
            wert = 2                                          # höchstens ein Punkt oder Strich Unterschied
            for k in _NACH_LAENGE.get(len(w), ()):
                anders = [(a, b) for a, b in zip(w, k) if a != b]
                if len(anders) != 1:
                    continue
                d = cwk_text._abstand(cwk_text.elemente(anders[0][0]), cwk_text.elemente(anders[0][1]), 2)
                if d < wert:
                    ersatz, wert = [k], d
                elif d == wert:
                    ersatz.append(k)
        kand = set(gleich) | set(ersatz)
        if len(kand) == 1:                                    # zwei Lesarten gleich gut: es bleibt beim Gelesenen
            treffer = kand.pop()
    _nah_merk[roh] = treffer
    return treffer


@functools.lru_cache(maxsize=4096)
def _trennen(w):
    """Eine Kette ohne Wortpausen („HASTJADAS“) in zwei oder drei Wörter teilen – nur wenn sie restlos in Wörter
    der Liste (oder der Funksprache) zerfällt, höchstens eines davon mit zwei Buchstaben. Sonst None."""
    w = _schluessel(w)
    if len(w) < 5 or not re.fullmatch(r"[A-Z]+", w):
        return None

    def gilt(p):
        if len(p) == 2:
            return p in _ZWEI
        return len(p) >= 3 and (p in WOERTER or p in FUNK)

    beste = None
    n = len(w)
    for i in range(2, n - 1):
        a = w[:i]
        if not gilt(a):
            continue
        rest = w[i:]
        if gilt(rest):
            kand = (a, rest)
        else:
            kand = None
            for j in range(2, len(rest) - 1):
                if gilt(rest[:j]) and gilt(rest[j:]):
                    kand = (a, rest[:j], rest[j:])
                    break
        if kand and sum(1 for p in kand if len(p) == 2) <= 1:
            if beste is None or len(kand) < len(beste):
                beste = kand
    if beste is None:
        # ein Teil knapp verlesen („MACSENUNS“ → MACHEN UNS): genau zwei Teile, der andere ein sicheres Wort
        kand = []
        for i in range(3, n - 2):
            a, b = w[:i], w[i:]
            if gilt(a) and len(a) >= 3 and len(b) >= 5 and not gilt(b) and _nah(b):
                kand.append((a, _nah(b)))
            elif gilt(b) and len(b) >= 3 and len(a) >= 5 and not gilt(a) and _nah(a):
                kand.append((_nah(a), b))
        if len(kand) == 1:
            beste = kand[0]
    return beste


def _zerlegen(woerter):
    """Satzzeichen von den Wörtern lösen („,ALSO“, „=ABER“, „ERSTANDEN?“)."""
    aus = []
    for x in woerter:
        x = x.upper()
        while x and x[0] in ",.=?!":
            aus.append(x[0])
            x = x[1:]
        ende = []
        while len(x) > 1 and x[-1] in ",.=?!":
            ende.insert(0, x[-1])
            x = x[:-1]
        if "=" in x and x != "=":
            st = x.split("=")
            for k, s in enumerate(st):
                if k:
                    aus.append("=")
                if s:
                    aus.append(s)
        elif x:
            aus.append(x)
        aus.extend(ende)
    return aus


def glaetten(woerter):
    """Wörter eines Durchgangs aufräumen: Bruchstücke zusammensetzen, Ketten trennen, knapp Verlesenes berichtigen.
    Rückgabe: Liste von (Wort, bekannt) – bekannt: deutsches Wort der Liste."""
    w = _zerlegen(woerter)

    def buchst(x):
        return bool(_NUR_BUCHSTABEN.fullmatch(x))

    aus = []
    i = 0
    while i < len(w):
        x = w[i]
        if "·" in x and "<" not in x:                         # unsicheres Zeichen: passt nur ein Wort?
            aus.append(_nah(x) or x)
            i += 1
            continue
        if not buchst(x) or _funk(x):
            # ein gelesenes Sonderzeichen ist oft zwei zusammengelaufene Buchstaben („UÇ“ = UND, „ÈF“ = AUF)
            aus.append((_nah(x) or x) if re.fullmatch(r"[^\W\d_]+", x) and not _funk(x) else x)
            i += 1
            continue
        genommen = False
        for n in (3, 2):                                      # „FANG E N“ → FANGEN, „KOMIS CH“ → KOMISCH
            st = w[i:i + n]
            if len(st) == n and all(buchst(y) for y in st) and not all(ist_wort(y) or _funk(y) for y in st):
                zus = "".join(st)
                if len(zus) >= 3 and (ist_wort(zus) or zus in FUNK) and not (n == 2 and ist_wort(st[0]) and _funk(st[1])):
                    aus.append(zus)
                    i += n
                    genommen = True
                    break
                if n == 2 and len(zus) >= 6 and not any(ist_wort(y) for y in st) and _nah(zus):
                    aus.append(_nah(zus))
                    i += n
                    genommen = True
                    break
        if genommen:
            continue
        if not ist_wort(x):
            teile = _trennen(x)
            if teile:
                aus.extend(teile)                             # „HASTJADAS“ → HAST JA DAS
                i += 1
                continue
            davor = aus[-1] if aus else ""
            if davor not in _VOR_NAME and _nah(x):
                x = _nah(x)                                   # „NIPOL“ → DIPOL
        aus.append(x)
        i += 1
    return aus


def anteil(woerter):
    """(Anteil deutscher Wörter, Zahl der deutschen Wörter ab drei Buchstaben) – ohne Satzzeichen, Rufzeichen,
    Zahlen und Betriebszeichen."""
    w = [x for x in woerter if x not in ("=", "BT", "-", ",", ".", "?", "!") and not x.startswith("<")
         and not x.isdigit() and not cwk_text._ist_rufzeichen(x)]
    de = [x for x in w if ist_wort(x)]
    return (len(de) / float(len(w)) if w else 0.0), sum(1 for x in de if len(x) >= 3)


ANTEIL_MIN = 0.35        # so viel muss deutsch sein, damit der Durchgang als deutscher Fließtext gilt
WOERTER_MIN = 6          # … und mindestens so viele deutsche Wörter ab drei Buchstaben
ANTEIL_LOCKER = 0.3      # läuft das Gespräch schon auf Deutsch, genügt für eine (kurze) Zeile weniger
WOERTER_LOCKER = 2


def klartext(woerter, locker=False):
    """Der Durchgang als deutscher Satz für das Feld KLARTEXT – oder „“, wenn er kein deutscher Fließtext ist.
    locker: die Zeilen davor waren deutscher Fließtext – dann gilt auch eine kurze Zeile mit wenigen Wörtern."""
    g = glaetten(woerter)
    a, n = anteil(g)
    if n < (WOERTER_LOCKER if locker else WOERTER_MIN) or a < (ANTEIL_LOCKER if locker else ANTEIL_MIN):
        return ""
    import dxm_cw_englisch as cwk_englisch
    if cwk_englisch.anteil([x for x in g if x not in (",", ".", "?", "!")]) > a:
        return ""                                             # eher englischer Fließtext
    teile = []
    anfang = True
    for x in g:
        if x in ("=", "BT", "<BT>", "-", ".", "!"):
            if teile and teile[-1][-1:] not in ".?!":
                teile[-1] += "."
            anfang = True
            continue
        if x in (",", "?"):
            if teile and teile[-1][-1:] not in ".?!,":
                teile[-1] += x
            anfang = anfang or x == "?"
            continue
        if ist_wort(x) and not (len(x) == 2 and x in FUNK and x not in _ZWEI):
            s = WOERTER.get(_schluessel(x), x.lower())
            if anfang:
                s = s[:1].upper() + s[1:]
        else:
            s = x
        teile.append(s)
        anfang = False
    return " ".join(teile)
