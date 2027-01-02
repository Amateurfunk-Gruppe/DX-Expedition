# DX Expedition

FT8-Programm für Windows mit Weltkarte, Alarm und Logbuch – basiert auf WSJT-X (gebaut auf dessen Quelltext).
Entwickelt von Dietmar, DN9REH. Bis Version 1.3.165 hieß das Programm „WSJT-X DX Expedition“.

> **Beta:** Das Programm ist noch jung und bisher nur an einer Station (ICOM IC-7300) im Einsatz.
> Bitte mit Fehlern rechnen und beim Senden die Station im Blick behalten.

## Was drin ist

**Empfang und Senden**
- Alle Betriebsarten von WSJT-X: FT8, FT4, MSK144, Q65, JT65, JT9, JT4, FST4, FST4W, WSPR
- FT8 mit eigenem Decoder aus dem WSJT-X-Quelltext, die übrigen mit dem Original-Decoder jt9/wsprd
  der installierten WS- bzw. WSJT-X-Version; Sendesignale aller Betriebsarten wie WSJT-X
- LQ8 ([lq8.org](https://lq8.org)) mit QSO-Ablauf in vier Schritten und JS8 (wie JS8Call) mit freiem Text –
  Empfang und Senden, Decoder und Sender aus den offenen Quelltexten (lq_lib, JS8Call)
- JTTY, PSK31, PSK63, PSK125, RTTY, Hellschreiber, Olivia, Contestia, MT63, MFSK, THOR und DominoEX (schreiben von Hand), CW (Morsetelegrafie mit Decoder), APRS/Packet Radio und SSTV (Bilder, 13 Bildarten) – Empfang und Senden ohne Zeittakt
- Mitlesen: FT8, LQ8 und JS8 gleichzeitig aus derselben Aufnahme, Spalte „Mode“ in der Bandaktivität
- Funkgerät-Steuerung über CAT (Hamlib), Test CAT / Test PTT, Hamlib aktualisieren
- Funkgerät auch über Ham Radio Deluxe: Rig „Ham Radio Deluxe“, Netzwerkserver 127.0.0.1:7809 (HRD Rig Control behält den COM-Port)
- Funkgerät auch über FLRig: Rig „FLRig FLRig“, Netzwerkserver localhost:12345 (FLRig behält den COM-Port, fldigi & Co. laufen weiter)
- Auto-Seq, CQ-Antwort, Watchdog, Empfangsmeldungen an PSK Reporter
- A-priori-Dekodierung wie WSJT-X mit DX-Rufzeichen und QSO-Stand, dazu a7 und a8
- FT8-Mehrkern-Decoder wie WS (schaltbar, nutzt jt9 aus WS/WSJT-X ab 3.0)
- Beide FT8-Decoder zugleich (schaltbar): eigener und Mehrkern-Decoder dekodieren gemeinsam, jede Nachricht erscheint einmal
- Warteliste: wer während eines QSOs ruft, ist nach dem RR73 sofort an der Reihe – auf Wunsch mit Doppel-Nachricht wie DXpeditionen; Wait & Pounce für gesuchte Stationen (Menü Werkzeuge oder Kasten „Automatik“)
- Wiederholt eine schon geloggte Station ihren Rapport, bekommt sie ihr RR73 noch einmal – auch wenn schon die nächste Station an der Reihe ist; ein anderer Rapport berichtigt den Logbucheintrag
- AutoCall: ruft von selbst Stationen an, die CQ rufen – bei Tx aus und zwischen den eigenen CQ-Rufen; wer einen selbst ruft, geht vor. Mit Filtern und Contest-Schalter (Menü Werkzeuge oder Kasten „Automatik“)
- Frequenzanzeige mit Ziffernwahl: Klick auf eine Ziffer setzt ein Dreieck darüber, das Mausrad verstellt genau diese Stelle (10 Hz bis 10 MHz)
- Hound-Betrieb für DX-Expeditionen (Knopf H), auch mit SuperFox: Sendungen der Fox werden gelesen, die Station online geprüft
- Sperre für CQ DX: Stationen aus dem eigenen Kontinent, die CQ DX rufen, werden nicht angerufen (abschaltbar)
- Contest-Betrieb wie WSJT-X: WW Digi, ARRL Digi und NA VHF (Locator-Austausch), FT Roundup (RST + laufende Nummer)
- Reiter „Contests“: Contest-Kalender aus ICS-Dateien und ICS-Adressen, laufende und FT8/FT4-Conteste hervorgehoben
- Reiter „QRZ“: das öffentliche QRZ.com-Logbuch eines Rufzeichens (letzte QSOs, bestätigte, Gesamtzahl)
- UDP-Schnittstelle wie WSJT-X (Port 2237) für GridTracker, JTAlert, Log4OM, N1MM
- Sekundärer UDP-Server wie WSJT-X: jedes geloggte QSO als ADIF, z. B. ins HRD-Logbuch (QSO Forwarding → UDP Receive, Port 2333)
- Arbeitsfrequenzen wie WSJT-X (Einstellungen → Frequenzen): einfügen, bearbeiten, bevorzugt, laden und speichern (.qrg / .qrg.json)
- Band-Hopping über gewählte Bänder, Senden stoppen bei zu hohem SWR
- Rufzeichen im Wasserfall mit Fahne und Land: Doppelklick beginnt das QSO
- Wasserfall im neuen Look (umschaltbar zum Original aus WSJT-X): NORMAL/3D, REF, FARBE, TEMPO, GROSS
- Band-Spektrum vom Funkgerät (IC-7300, IC-705, IC-9700, IC-7610): SPAN, REF, Klick stimmt ab
- Fahne und Land neben jedem Rufzeichen, Info-Fenster zu jeder Zeile mit „Übernehmen“

**JTTY, PSK31, PSK63, PSK125, RTTY, Hellschreiber, Olivia, Contestia, MT63, MFSK, THOR, DominoEX, CW, APRS und SSTV** (neu ab 1.3.179, PSK63 und PSK125 ab 1.3.190, Hellschreiber ab 1.3.192, Olivia und Contestia ab 1.3.193, MT63, MFSK, THOR und DominoEX ab 1.3.194, APRS ab 1.3.195, CW ab 1.3.196; bisher mit Testsignalen geprüft, noch nicht im Funkbetrieb)
- Jede Betriebsart hat einen Knopf im Block links neben der Frequenz (drei Spalten; CONT = Contestia, DOMEX = DominoEX); dazu Menü Modus und die Auswahl im Schreibfenster. Anstelle der Bandaktivität erscheint ein Schreib- bzw. Bildfenster.
- **Schreiben:** Text eingeben, Enter sendet sofort auf der Rx-Frequenz. Rechte Maustaste auf die Textknöpfe ändert sie.
  Doppelklick auf ein Rufzeichen im Text übernimmt es als DX Call. JTTY zeigt alle Stationen zwischen 200 und 2900 Hz.
- **Hellschreiber (HELL, Feld-Hell):** Knopf HELL, Menü Modus oder die Auswahl im Schreibfenster. Die Schrift kommt als Bildstreifen an und
  wird mit dem Auge gelesen – nichts wird dekodiert. Jede Zeile steht zweimal übereinander, eine davon ist immer vollständig.
  Eigene Aussendungen stehen in Rot im Streifen. Gesendet werden Großbuchstaben, Ziffern und Satzzeichen; das Rufzeichen der
  Gegenstation trägt man von Hand in „DX Call“ ein. Mausrad blättert zurück.
  **Bilder:** Knopf „Bild …“ neben „Leeren“. Weil der Empfänger nur mitschreibt, geht statt Schrift auch eine Grafik
  hinaus – ein Logo, ein Schriftzug. Das Bild wird auf Streifenhöhe gebracht (6 Punkte, schwarz-weiß); breite, flache
  Vorlagen kommen am besten. Der Dialog zeigt, wie es beim Empfänger steht, und die Sendezeit (17,5 Spalten je
  Sekunde, höchstens 60 s); Schwelle und „Hell und Dunkel tauschen“ stellen ein, was geschrieben wird. Auf Wunsch
  folgt dahinter „DE“ und das eigene Rufzeichen in Schrift. Gesendet wird erst auf „Senden“.
- **Olivia und Contestia:** Knöpfe OLIVIA und CONT, Menü Modus oder die Auswahl im Schreibfenster; daneben die Spielart (Töne/Bandbreite, z. B. 8/250) –
  beide Stationen brauchen dieselbe. Für sehr schwache und gestörte Signale: Olivia 8/250 wird noch bei rund -11 dB fehlerfrei
  gelesen. Der Text erscheint einige Sekunden verzögert. Die Mitte des Signals liegt üblich 1500 Hz über der Arbeitsfrequenz;
  das Programm stellt die Rx-Frequenz beim Wechsel darauf. Gerechnet wird mit der Olivia-Bibliothek aus fldigi
  (decoder/dxm_olivia.exe). Contestia ist gut doppelt so schnell, kennt nur Großbuchstaben und reicht etwas weniger weit.
- **MT63:** Knopf MT63, Menü Modus oder die Auswahl im Schreibfenster; daneben die Spielart (Bandbreite 500, 1000 oder 2000 Hz und
  Verschachtelung S kurz / L lang, ab Werk 500L). 64 Träger nebeneinander – klingt wie Rauschen, übersteht Schwund und
  Störträger, 5 bis 20 Zeichen je Sekunde. Die Gegenstation muss auf ein Achtel der Bandbreite genau abgestimmt sein.
  Kurze Durchgänge kommen nur in den langen Spielarten (L) sicher an. Gerechnet wird mit dem MT63-Kern aus fldigi
  (decoder/dxm_mt63.exe).
- **MFSK, THOR und DominoEX:** Knöpfe MFSK, THOR und DOMEX, Menü Modus oder die Auswahl im Schreibfenster; daneben die Geschwindigkeit (MFSK 8, 16, 32, 64;
  THOR und DominoEX 4, 8, 16). Ein Ton, der zwischen eng benachbarten Tonhöhen springt. MFSK und THOR haben eine
  Fehlerkorrektur (MFSK16 und THOR16 werden noch bei rund -8 dB fehlerfrei gelesen), DominoEX nicht – dort fehlt öfter der
  Anfang einer Sendung. MFSK verlangt genaues Abstimmen (wenige Hz), THOR und DominoEX verzeihen 50 Hz. Gerechnet wird mit
  den Betriebsarten aus fldigi (decoder/dxm_fldigi.exe); die Spielarten 5, 11 und 22 und die Bildübertragung fehlen.
- **Ein Logbuch für beides (ab 1.3.207):** DX Expedition liest das Logbuch der CW-Konsole mit: CW-QSOs zählen als gearbeitet und
  stehen im Reiter Logbuch. Die Datei wird nur gelesen; hochgeladen werden CW-QSOs von der CW-Konsole.
- **CW – 2 in 1 (ab 1.3.206):** Ein Klick auf CW öffnet an derselben Stelle die CW-Konsole (Ordner `cwkonsole`), so wie sie als
  eigenes Programm aussieht und arbeitet. DX Expedition gibt ihr Funkgerät und Soundkarte; der Knopf „◀ DX EXPEDITION“ oben in
  der CW-Konsole führt zurück. In CW gelten die Einstellungen und das Logbuch der CW-Konsole. Abschalten: Einstellungen → CW →
  „Beim Wechsel nach CW die CW-Konsole öffnen“ – dann gilt die einfache CW-Fläche, die der folgende Absatz beschreibt.
- **CW (einfache CW-Fläche):** Knopf CW oder Menü Modus → CW. In CW steht an der Stelle von Bandaktivität und Rx-Frequenz eine eigene
  Bedienfläche nach dem Vorbild der CW-Konsole; der untere Block des Hauptfensters (DX Call, Tx-Felder, Automatik) macht
  ihr Platz, Bandknöpfe und die Knopfzeile bleiben, die Betriebsarten stehen als Knopfzeile in der Fläche.
  *Kopf:* die Frequenz mit dem Dreieck, links das Feld **CW/USB**, rechts **FIL**; Kacheln für Tempo, Signal, Tastung
  (Maschine, Paddle, Bug, Handtaste) und „QSO?“ der Station, die gerade zu hören ist; das S-Meter.
  *Links:* Empfang und Klartext nebeneinander (der Klartext schreibt Abkürzungen und Q-Gruppen als Satz aus; GOOGLE
  übersetzt im Browser), darunter Senden: Vorschau, Eingabe (Enter sendet, Esc bricht ab), **F1 bis F11** (Klick oder
  F-Taste sendet sofort, rechte Maustaste ändert den Knopf; Platzhalter `{MYCALL} {CALL} {RST} {NAME} {QTH} {MYNAME}
  {MYQTH} {MYLOC} {GM}`), die QSO-Felder, „Neues QSO“, „LOGGEN“ und „Meine Angaben“. „KLARTEXT → CW“ setzt deutsch
  Geschriebenes in die üblichen Abkürzungen.
  *Mitte:* Gesendet; Kacheln Zustand, BK-IN (Klick: SEMI, FULL, AUS), SWR, Keyer (Klick: Tempo 10 bis 40 WpM).
  *Rechts:* Gegenstation mit „Übernehmen“ (Rufzeichen, Rapport, Name, QTH in die QSO-Felder) und „QRZ“; der Decoder mit
  REACQUIRE, Filterbild, den Reglern Empfindlichkeit, Breite und Glätte, AUTO (Tempo nachführen), BERICHTIGEN, MITSCHNITT
  (die letzten 60 s als WAV in den Datenordner) und den Kacheln LOCK, PITCH und AFC.
  **Funkgerät in CW (Feld „CW“):** Beim Wechsel nach CW stellt das Programm das Funkgerät auf CW – mit dem gewählten
  Filter (FIL1 bis FIL3), BK-IN und Tempo – und beim Verlassen zurück auf die Betriebsart von vorher. Gegeben wird über
  den Keyer im Funkgerät (Hamlib `send_morse`; bei Icom CI-V 0x17), über die Soundkarte geht dabei nichts hinaus. Die
  Anzeige ist dann die Sendefrequenz (28,055 MHz), der Decoder liest auf dem CW-Ton des Funkgeräts (IC-7300 ab Werk
  600 Hz). Ein Klick auf PITCH zieht das Funkgerät so nach, dass die Station genau auf dem CW-Ton liegt. Ohne BK-IN gibt
  das Funkgerät nur den Mithörton. Die Sendeleistung bestimmt in CW allein der Regler am Funkgerät.
  **Ton über USB (Feld „USB“):** wie bis 1.3.197 – das Funkgerät bleibt in USB, der Text geht als getasteter Ton über
  die Soundkarte hinaus, die Anzeige steht 700 Hz unter der Sendefrequenz (28,0543 MHz + 700 Hz Ton = 28,055 MHz). So
  arbeitet das Programm auch ohne Funkgerät-Steuerung, über Ham Radio Deluxe und mit Funkgeräten, die über die Steuerung
  kein CW geben können. Wie bei FT8 ohne ALC-Ausschlag aussteuern.
  Decoder: der eigene der CW-Konsole (5 bis 50 WpM, Handtastung). Er prüft sein Tempo am Rhythmus des Signals (ab
  1.3.204) und rastet im Rauschen nicht mehr auf ein viel zu langsames Tempo ein.
  **DEEPCW** (ab 1.3.204, Schalter in der Karte DECODER, ab Werk ein): ein zweiter Decoder liest mit, ein trainiertes
  neuronales Netz; je nach Signal gilt der bessere, unter LOCK steht, welcher. Gemessen mit Testsignalen (Rauschabstand
  bezogen auf 500 Hz, richtig gelesene Wörter): bei 0 dB 95 % statt 70 %, bei -3 dB 73 % statt 23 %. Braucht den Ordner
  `deepcw` und das Python-Paket onnxruntime (Installieren.bat installiert es); fehlt eins davon, ist der Schalter nicht da.
  **FOLGE** (ab 1.3.204, ab Werk aus): für Schwund. Der Text wird als wahrscheinlichste Folge aus Punkten, Strichen und
  Pausen gelesen statt an einer Schwelle; er kommt rund 1,5 s später. Gemessen: bei 15 dB Schwund und gutem Signal 95 %
  statt 50 % der Wörter.
  **Einstellungen → Reiter „CW“** (ab 1.3.205): Decoder zur Wahl (Automatisch, nur der eigene, nur DeepCW), Lesen als
  Folge, Tempo-Bereich, festes Tempo streng, unsichere Zeichen als „·“, Schriftgröße.
  Aus der CW-Konsole noch nicht dabei: Stationsliste mit Mehrfach-Decoder, SEMI-QSO mit QSO-Baukasten und Mithörton am PC.
  Betriebszeichen in spitzen Klammern (`<AR>`, `<SK>`, `<KN>`).
  DeepCW-Modell: e04, https://github.com/e04/deepcw-engine, MIT-Lizenz (Ordner `deepcw`, siehe `deepcw/LICENSE`).
- **APRS (Packet Radio, AX.25):** Knopf APRS, Menü Modus oder die Auswahl im Schreibfenster; daneben 1200 Baud (UKW in FM: 144,800 MHz,
  432,500 MHz – das Funkgerät selbst auf FM stellen) oder 300 Baud (Kurzwelle in SSB, Mitte der beiden Töne 1700 Hz).
  Jedes Paket erscheint als Zeile: wer, über welchen Umsetzer, was – Standort mit Locator, Entfernung und Richtung,
  Status, Nachricht, Wetter, Objekt; Unbekanntes bleibt, wie es gesendet wurde. Gelesen werden auch die gepackte
  Schreibweise und die Kurzform der Handfunkgeräte (Mic-E). Die Prüfsumme entscheidet: Ein Paket kommt fehlerfrei oder
  gar nicht; ein einzelner Fehler wird berichtigt. Senden aus der Eingabezeile: „!“ am Anfang schickt den eigenen Standort
  (Mitte des Locatorfelds, der Rest ist der Kommentar), mit eingetragenem DX Call geht eine Nachricht dorthin, sonst ein
  Status an alle. Kein Umsetzer, kein Internet-Anschluss, keine selbsttätigen Aussendungen (auch keine Bestätigungen).
- **SSTV:** Die Bildart wird an der Kennung erkannt, ohne Kennung am Zeilentakt. Bilder werden im Datenordner unter
  „SSTV“ gespeichert. Zum Senden ein Bild wählen; Text oben und Rufzeichen unten kommen hinein.
- **Wasserfall-Bild** (Knopf im SSTV-Fenster): ein Bild als Ton senden, sodass es im Wasserfall der Gegenstation
  erscheint. Jede Bildspalte wird ein Ton (links tief, rechts hoch), jede Bildzeile ein Zeitabschnitt, hell = laut;
  dekodiert wird nichts. Einstellbar: Sendezeit (5 bis 60 s), Tonbereich (zwischen 300 und 3000 Hz, mindestens
  500 Hz breit), „Hell und Dunkel tauschen“, Rufzeichen als Schrift unter dem Bild, Laufrichtung des Wasserfalls
  der Gegenstation. Der Dialog zeigt, wie das Bild im Wasserfall steht; gesendet wird erst auf „Senden“. Das
  Signal ist so breit wie der Tonbereich – nur dort senden, wo Bildübertragung üblich ist (SSTV-Frequenzen) –
  und hat hohe Spitzen bei kleiner mittlerer Leistung: nach der Spitze aussteuern, ohne ALC-Ausschlag.
  Empfangen wird so ein Bild einfach im Ton-Wasserfall.
- **Bild zu Klang** (Knopf im SSTV-Fenster): ein Bild hörbar machen – zum Anhören am PC und als WAV-Datei. Von links
  nach rechts läuft die Zeit, von unten nach oben steigen die Töne, hell = laut. Einstellbar: Dauer (2 bis 60 s),
  Tonbereich (40 bis 10000 Hz), Tonleiter (gleichmäßig oder musikalisch), Harmonie-Raster (Halbtöne, Dur, Moll,
  Pentatonik, Dur- und Moll-Akkord, Obertöne) mit Grundton, Stereo-Breite, Lautstärke-Umfang, Qualität (schnell:
  bis 64 Töne, 24 kHz; fein: bis 256 Töne, 48 kHz). Sieben mitgelieferte Vorlagen, eigene lassen sich speichern.
  Gesendet wird von hier nichts – Musik gehört nicht auf die Amateurfunkbänder. Zum Anhören dient das
  Standard-Wiedergabegerät von Windows; ist das die Soundkarte, über die das Programm sendet, wird nicht abgespielt.
- **Logbuch:** JTTY als MODE MFSK mit SUBMODE JTTY (wie WSJT-X), PSK31, PSK63 und PSK125 als PSK mit SUBMODE, RTTY, HELL und SSTV unter ihrem Namen,
  Olivia als OLIVIA mit der Spielart als SUBMODE („OLIVIA 8/250“), Contestia als CONTESTI, MT63 als MT63, MFSK als MFSK mit
  SUBMODE („MFSK16“), THOR als THOR, DominoEX als DOMINO, CW als CW, APRS als PKT.

**FT8, LQ8 und JS8 gleichzeitig** (neu ab 1.3.167, bisher mit Testsignalen geprüft, noch nicht im Funkbetrieb)
- **Mitlesen:** Menü Modus → „FT8 mitlesen“, „LQ8 mitlesen“, „JS8 mitlesen“. Die gewählte Betriebsart wird immer
  dekodiert, die anderen nach den Haken. Jede Zeile trägt in der Spalte „Mode“ ihre Betriebsart in eigener Farbe;
  die Statuszeile zählt die Stationen je Betriebsart („FT8 24 · LQ8 3 · JS8 5“).
- **Doppelklick wechselt die Betriebsart:** auf eine FT8- oder LQ8-Zeile beginnt der QSO-Ablauf in dieser Betriebsart,
  auf eine JS8-Zeile öffnet sich die Chat-Seite mit der Station als Empfänger. Frequenz und Fenster bleiben stehen.
- **Wechsel setzt zurück:** Bei jedem Wechsel der Betriebsart endet eine laufende Aussendung, Tx geht aus,
  QSO-Ablauf und Hound werden zurückgesetzt.
- **Hound** (Fox/Hound) gibt es nur in FT8. Mit Knopf H liest das Programm auch **SuperFox**-Sendungen: in der
  1. Periode neben FT8, jede Antwort der Fox als eigene Zeile. Gerufen wird wie gewohnt; nach dem Rapport der Fox
  folgt R-xx auf der eigenen Frequenz, nach RR73 der Logbucheintrag. Die Prüfzahl der Fox wird wie in WSJT-X bei
  www.9dx.cc nachgefragt (Menü Dekodieren, abschaltbar). SuperFox senden kann das Programm nicht – das tut nur die Fox.
- **LQ8:** vier Schritte – CQ · Anruf mit Locator und Rapport (Tx1) · „R + Rapport“ (Tx3) · 73 (Tx4). Rapporte von
  -26 bis +05 dB. Die Sammelantwort einer DX-Station an zwei Anrufer wird verstanden, aber nicht selbst gesendet.
- **JS8:** Seite „JS8“ mit Verlauf, Eingabefeld und „Senden“; Geschwindigkeiten Normal, Schnell, Turbo, Langsam.
  Eine Nachricht geht in Rahmen hinaus, ein Rahmen je Periode, mit Vorschau („4 Rahmen · 60 s“) und Fortschritt.
  Knöpfe CQ, HB, SNR?, GRID?, Rapport, 73. „Tx anhalten“ verwirft den Rest der Nachricht.
- **Nichts von selbst:** In JS8 geht nur hinaus, was abgeschickt wurde – ein Heartbeat nur auf Knopfdruck, keine
  Heartbeat-Schleife, keine selbsttätigen Antworten.
- **Hinweis auf die Frequenz:** Wer in einer Betriebsart auf der Frequenz einer anderen arbeitet (etwa JS8 auf der
  FT8-Frequenz nach einem Doppelklick), sieht das gelb in der Statuszeile. Gesperrt wird nichts.
- **Logbuch:** LQ8 und JS8 stehen als MODE MFSK mit SUBMODE LQ8 bzw. JS8 im Log. Weil LQ8 noch nicht in der
  ADIF-Liste steht, geht es an LoTW und QRZ.com als MODE DATA mit SUBMODE LQ8 und an eQSL als MFSK ohne Submode
  (Vorgabe von lq8.org). „Gearbeitet“ wird je Betriebsart geführt.

**Karte und Beam**
- Tag & Nacht (NASA, mit Stadtlichtern), Satellit, OpenStreetMap, eingebaute Karte ohne Internet
- Karten herunterladen für die Nutzung ohne Internet
- Gehörte Stationen mit Rufzeichen, Info-Fenster (Entfernung, langer Weg, Antennenrichtung, Sonne)
- Großkreis-Linie, Graulinie, animierte Funkwellen
- Funkwetter von N0NBH (hamqsl.com) unten links auf der Karte, ein- und ausschaltbar
- PSK Reporter: wo das eigene Signal gehört wurde
- „Gearbeitet“: alle Länder aus dem Logbuch umrandet – gelb gearbeitet, grün bestätigt, auch je Band
- Reiter „Beam“ (auch als Kartenart): Azimutalkarte um den eigenen Standort mit Beam-Richtung und Keule,
  Grad rundherum am Rand, kurzer und langer Weg zur DX-Station, Stationen im Beam hervorgehoben
- Rotor über PstRotator (UDP-Steuerung): Klick auf die Karte, „Auf DX richten“ oder „Langer Weg“ dreht den Rotor,
  die Keule zeigt jede Sekunde die gemeldete Richtung, Stopp und Parken
- Reiter „Spots“: DX-Cluster (DX Summit und IZ3MEZ-8), POTA und SOTA, Filter nach Band, Mode und Alter, gesuchte Stationen
  und neue Länder farbig, Alarm; Doppelklick stellt bei FT8/FT4 das Funkgerät ein
- Sonnendaten und Bandbedingungen (N0NBH) im Reiter „Spots“ und kurz in der Statusleiste

**Alarm**
- Gesuchte Rufzeichen (mit * und ?) und Länder, DX-Expeditionen-Liste mit eigenem Ton
- Sprachausgabe von Rufzeichen und Ländern (Windows-Stimme)

**Logbuch**
- Automatischer Eintrag bei 73 / RR73, keine doppelten Einträge am selben Tag
- Suche, Filter, Statistik, QSOs nachtragen und löschen (mit Sicherung)
- Reiter „Statistik“: gehört und gearbeitet nach Betriebsart, Band oder Land, mit Zeitraum
- Drucken oder als PDF speichern
- Export (ADI, ADX, Cabrillo, CSV), Upload zu LoTW, QRZ.com, DCL, eQSL, Club Log, Cloudlog/Wavelog

**Außerdem**
- Uhr mit MEZ/MESZ und UTC, Uhrzeit-Abgleich (Zeitserver oder über die DT-Werte der Signale)
- Wasserfall frei oder angedockt, Hell/Dunkel
- Empfangenes bleibt über einen Neustart erhalten (24 Stunden)
- Fehlerbericht (Hilfe → Fehlerbericht erstellen): Beschreibung, Einstellungen, Protokoll und Bilder der Fenster in einer
  ZIP-Datei auf dem Desktop – ohne Kennwörter und Schlüssel. Verschickt wird nichts.

Alle Änderungen je Version: [Versionen.txt](Versionen.txt)

## Voraussetzungen

- Windows 10 oder 11
- [Python 3](https://www.python.org/downloads/) (bei der Installation „Add Python to PATH“ anhaken)
- WSJT-X oder WS installiert für den Decoder jt9 aller Betriebsarten außer FT8, LQ8, JS8, JTTY, PSK31, PSK63, PSK125, RTTY, HELL, OLIVIA, CONTESTIA, MT63, MFSK, THOR, DOMINOEX, CW, APRS und SSTV (beim ersten Start werden Rufzeichen,
  Locator und Funkgerät aus deren Einstellungen übernommen – dort wird nichts verändert). Hamlib für CAT ist dabei
  (Ordner `hamlib-win64`), CAT geht also auch ohne WS oder WSJT-X.
- Funkgerät mit CAT und Soundkarte bzw. USB-Audio, wie bei WSJT-X

## Installation

1. Rechts oben auf **Code → Download ZIP** klicken und die ZIP-Datei in einen eigenen Ordner entpacken
2. Einmalig **Installieren.bat** doppelklicken (installiert PyQt5 und numpy)
3. **DX Expedition starten.bat** doppelklicken

Startet das Programm nicht: **Start pruefen.bat** doppelklicken. Die Prüfung nennt die Ursache,
repariert auf Knopfdruck Bibliotheken und Programmdateien und speichert einen Bericht (ohne Kennwörter, verschickt
wird nichts).

Wer das Programm schon unter dem früheren Namen benutzt hat: Einstellungen, Logbuch-Daten und Karten bleiben,
wo sie sind. Für die Verknüpfung auf dem Desktop einmal **Desktop-Verknuepfung.bat** doppelklicken; die alte
Verknüpfung und die beiden Startdateien mit dem früheren Namen können dann gelöscht werden.

Die eigenen Einstellungen liegen in `%APPDATA%`, nicht im Programmordner.
Ein Update ist also einfach: neue Dateien über die alten kopieren.

## Wichtige Hinweise

- **Funkbetrieb:** Verantwortlich für jede Aussendung ist der Inhaber des Rufzeichens.
  Das Programm sperrt keine Bänder – Frequenzen, Leistung und Betriebsarten der eigenen
  Zulassungsklasse sind selbst einzuhalten (AFuG, AFuV).
- **Kein offizielles WSJT-X-Produkt:** Fragen und Fehler bitte hier unter *Issues* melden,
  nicht beim WSJT-X-Team. Am besten mit der Datei aus **Hilfe → Fehlerbericht erstellen**.
- **PSK Reporter:** Beim Spotting werden Rufzeichen, Locator, Frequenz und Zeit öffentlich übertragen.

## Lizenz und Danksagung

Freie Software unter der **GNU General Public License v3** – siehe [LICENSE](LICENSE). Ohne jede Gewährleistung.

- WSJT-X: Joe Taylor K1JT, Steve Franke K9AN, Bill Somerville G4WJS und weitere Autoren (GPL v3)
- LQ8: Bibliothek lq_lib von Luis Quesada HB9IPH (MIT-Lizenz, Text in [decoder/Lizenz-lq_lib.txt](decoder/Lizenz-lq_lib.txt)),
  https://github.com/lquesada/lq_lib
- JS8: Decoder und Nachrichtenformat aus JS8Call, Jordan Sherer KN4CRD und weitere Autoren (GPL v3),
  https://github.com/js8call/js8call
- FFTW (GPL), Hamlib (LGPL/GPL; Hamlib 4.7.2 für Windows liegt unverändert im Ordner `hamlib-win64` bei,
  Quelltext: https://github.com/Hamlib/Hamlib), Qt / PyQt5
- Länderdaten: cty.dat von Jim Reisert AD1C (country-files.com)
- Ländergrenzen: Natural Earth (gemeinfrei)
- Karten: NASA GIBS / Worldview, OpenStreetMap-Mitwirkende (ODbL)
- PSK Reporter: Philip Gladstone N1DQ

Die Quelltexte der Decoder und Sender liegen in [decoder/Quelltext](decoder/Quelltext), siehe [decoder/LIESMICH.txt](decoder/LIESMICH.txt).

73 de DN9REH
