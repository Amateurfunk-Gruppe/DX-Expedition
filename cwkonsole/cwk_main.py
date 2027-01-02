# -*- coding: utf-8 -*-
"""CW-Konsole: Programmstart und Verbindung der Teile (Fenster, Empfang, Decoder, Einstellungen, Log)."""
import os
import sys
import subprocess
import threading
import time
import traceback

from PyQt5.QtCore import QObject, QTimer, Qt
from PyQt5.QtGui import QIcon
from PyQt5.QtWidgets import QApplication, QMessageBox

import cwk_auto
import cwk_bandplan
import cwk_baender
import cwk_cat
import cwk_contest
import cwk_seite
import cwk_nachziehen
import cwk_panorama
import cwk_rapportlog
import cwk_decoder
import cwk_cty
import cwk_einst
import cwk_empfang
import cwk_farben as F
import cwk_haupt
import cwk_log
import cwk_mehrfach
import cwk_morse
import cwk_refauto
import cwk_simulator
import cwk_sprache
import cwk_suchlauf
import cwk_text

HIER = os.path.dirname(os.path.abspath(__file__))
PROTOKOLL = os.path.join(cwk_einst.ORDNER, "CW-Konsole.log")

try:
    from version import VERSION
except Exception:
    VERSION = "?"


def log(text):
    zeile = "%s  %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), text)
    try:
        os.makedirs(cwk_einst.ORDNER, exist_ok=True)
        if os.path.isfile(PROTOKOLL) and os.path.getsize(PROTOKOLL) > 2_000_000:
            os.replace(PROTOKOLL, PROTOKOLL + ".alt")
        with open(PROTOKOLL, "a", encoding="utf-8") as f:
            f.write(zeile + "\n")
    except OSError:
        pass


DREH_RUHE = 0.9        # s: so lange nach der letzten Frequenzänderung bleibt der Decoder angehalten


def _mitleser(e):
    """Einstellung „Zweite Stufe“: False (aus), True (immer) oder "auto" (nur bei Schwund)."""
    w = e.get("Mitleser", False)
    return "auto" if w == "auto" else bool(w)


class Anwendung(QObject):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.e = cwk_einst.Einstellungen()
        # Sprache der Oberfläche: vor dem Bau der Fenster (übersetzt wird nur, was angezeigt wird)
        cwk_sprache.laden(self.e.get("Sprache", "de"))
        cwk_sprache.einschalten()
        cwk_text.sprache(self.e.get("Sprache", "de"))     # Klartext neben dem Empfang in derselben Sprache
        log("CW-Konsole %s startet" % VERSION)
        if self.e.get("Uebernommen") and self.e.erster_start:
            log("Einstellungen übernommen aus %s" % self.e["Uebernommen"])
        e = self.e
        self.decoder = cwk_decoder.Decoder(e["AfcVon"], e["AfcBis"], e["WpmMin"], e["WpmMax"], modus=e["Decoder"])
        if self.decoder.deep is None and e["Decoder"] != "eigen":
            log("DeepCW nicht bereit – nur eigener Decoder")
        self.decoder.auto_setzen(bool(e["AutoTempo"]))
        self.decoder.streng_setzen(bool(e.get("FestStreng", False)))
        self.decoder.afc_setzen(bool(e["AfcAn"]))
        self.decoder.mitte_setzen(e.get("CwPitch", 600))
        self.decoder.unsicher_setzen(bool(e.get("UnsicherPunkt", False)))
        self.empf = cwk_empfang.Empfaenger(self.decoder, log)
        self.empf.mit_an = _mitleser(e)
        self.empf.sprecher.eigen = e["MeinRufzeichen"] or ""
        # Mehrfach-Decoder: alle CW-Signale im Durchlass; Mitschrift je Frequenz (für Klick auf eine Spur)
        self.mehrfach = cwk_mehrfach.Mehrfach(wpm_min=e["WpmMin"], wpm_max=e["WpmMax"],
                                              max_kanaele=int(e.get("MehrfachMax", 6)), mein=e["MeinRufzeichen"])
        self.mehrfach.an = bool(e.get("Mehrfach", True))
        self.empf.mehrfach = self.mehrfach
        self.mitschrift = cwk_mehrfach.Mitschriften()
        self.schrott = cwk_mehrfach.SchrottFilter()
        self.schrott_sp, self.schrott_st, self.schrott_f = None, None, None
        self._drossel_gemeldet = False
        if e.get("Thema") not in F.NAMEN:
            e["Thema"] = "nachtblau" if e.get("Thema") in ("messplatz", "retro") else "hell"
        # einmalig: AFC-Bereich 500–900 Hz war zu eng – die Stationen in den Mitschnitten lagen bei 920–960 Hz
        if not e.get("AfcBereichNeu") and int(e["AfcVon"]) == 500 and int(e["AfcBis"]) == 900:
            e["AfcVon"], e["AfcBis"] = 300, 1200
            log("AFC-Suchbereich auf 300–1200 Hz erweitert (vorher 500–900 Hz)")
        e["AfcBereichNeu"] = True
        if e.get("Verbindung") == "hamlib":            # gibt es nicht mehr: gleiche Wirkung über rigctld
            e["Verbindung"] = "rigctld"
        F.setzen(e["Thema"])
        self.f = cwk_haupt.Hauptfenster(e)
        self.f.thema_setzen(e["Thema"])
        self.rig = cwk_cat.Funkgeraet(log)
        self.hz, self.art = None, ""
        # Suchlauf: stellt das Funkgerät nur auf Empfangsfrequenzen (rig.abstimmen) – einen Weg zum Senden hat er nicht
        self.such = cwk_suchlauf.Suchlauf(e["MeinRufzeichen"] or "", parent=self)
        self.such.weiter_art_setzen(e.get("SuchlaufWeiter", "taste"))
        self.such_fenster = None
        self.such_takt = QTimer(self)
        self.such_takt.setInterval(50)
        self.such_takt.timeout.connect(self.such.tick)
        self.rig_ok = False
        self.stumm_aus = QTimer(self)
        self.stumm_aus.setSingleShot(True)
        self.stumm_aus.timeout.connect(self._stumm_ende)
        self.f.wasserfall.mitte = e.get("CwPitch", 600)
        icon = os.path.join(HIER, "cw_konsole.ico")
        if os.path.isfile(icon):
            self.f.setWindowIcon(QIcon(icon))
            app.setWindowIcon(QIcon(icon))
        self._verbinden()
        self._fenster_laden()
        self.f.show()
        self.f.verbindung_setzen(False, "Funkgerät: verbinde …" if e["Verbindung"] != "keine" else "Funkgerät: keine Verbindung")
        self.f.bk_setzen(e.get("BreakIn", ""))
        self.f.keyer_setzen(int(e["KeyerWpm"]))
        QTimer.singleShot(400, lambda: self.rig.starten(self.e.m))
        QTimer.singleShot(200, self._empfang_starten)
        if not e["MeinRufzeichen"]:
            QTimer.singleShot(800, lambda: self.f.statusBar().showMessage(
                "Bitte unter Einstellungen → Station das eigene Rufzeichen, Locator, Name und QTH eintragen.", 15000))

    # ---------- Verbindungen ----------
    def _verbinden(self):
        f, em = self.f, self.empf
        em.text_f.connect(self._rx)
        em.mehrfach_text.connect(self._mehr_text)
        f.mehrfach_wunsch.connect(self._mehrfach)
        f.ton_wunsch.connect(self._ton)
        f.filter_wunsch.connect(self._ton_filter)
        f.zusatz_wunsch.connect(self._ton_zusatz)
        # Logbuch mit Export und Upload (eigener Reiter)
        try:
            import cwk_dienste, cwk_logbuch
            self.dienste = cwk_dienste.Dienste(self.e, f, log)
            self.karte = None
            try:
                import cwk_karte
                self.karte = cwk_karte.KartenSeite(self.dienste)
                self.karte.rbn_spots.connect(f.panorama.spots_setzen)
                self.karte.frequenz_wunsch.connect(self._karte_frequenz)
                self.karte.call_wunsch.connect(self._karte_call)
                self.karte.gehoert_auf.connect(self._karte_gehoert_auf)
                self.karte.rbn_spots.connect(f.tafel.abgleich_neu)     # neue RBN-Meldungen: Rufzeichen-Abgleich auffrischen
                # Im Contest braucht der Rufzeichen-Abgleich das RBN auch, wenn Karte und Band-Spektrum nicht offen sind
                f.betrieb_neu.connect(lambda b: self.karte.rbn_fuer_abgleich(b == "contest"))
                self.dienste.karte = self.karte
                # wen die Konsole hört (Reihe GEHÖRT), steht auch auf der Karte – auf dem Band des Funkgeräts
                f.gehoert_neu.connect(lambda calls: self.karte.gehoert_setzen(
                    calls, cwk_log.band_von(f.rig_hz) if getattr(f, "rig_hz", None) else "", self._gehoert_hz()))
                f.seite_hinzu("Karte", self.karte, "Weltkarte: Tag und Nacht, gearbeitete Länder, PSK Reporter („wer hört mich“)")
            except Exception as ex:
                log("Karten-Reiter nicht verfügbar: %s" % ex)
            self.logbuch = cwk_logbuch.LogbuchSeite(self.dienste)
            self.dienste.log_geaendert.connect(f.tafel.schon_neu)      # neu geloggt: „schon gearbeitet“ gleich zeigen
            f.seite_hinzu("Logbuch", self.logbuch, "Alle QSOs – exportieren (ADIF, Cabrillo, CSV) und hochladen (LoTW, QRZ.com …)")
        except Exception as ex:
            self.dienste = None
            log("Logbuch-Reiter nicht verfügbar: %s" % ex)
        self.uebungslog = None
        try:
            import cwk_uebungslog
            self.uebungslog = cwk_uebungslog.UebungslogSeite()
            f.seite_hinzu("Übungslog", self.uebungslog, "Was du in der Übung geloggt hast – richtig oder falsch, und was falsch war")
        except Exception as ex:
            log("Übungslog-Reiter nicht verfügbar: %s" % ex)
        try:
            import cwk_qrzseite
            self.qrzseite = cwk_qrzseite.QrzSeite(lambda: self.e["MeinRufzeichen"], einst=self.e)
            f.seite_hinzu("QRZ", self.qrzseite, "QRZ.com-Logbuch eines Rufzeichens ansehen (Rufzeichen eingeben, Anzeigen)")
            if cwk_qrzseite.VORFALL == "absturz":
                log("Web-Ansicht: beim letzten Mal abgestürzt – jetzt: %s" % cwk_qrzseite.STUFE)
                QTimer.singleShot(1500, lambda: f.text_anhaengen(
                    "Die CW-Konsole ist beim letzten Mal abgestürzt, als der Reiter QRZ seine Web-Ansicht zeigte. "
                    "Die Web-Ansicht läuft jetzt so: %s." % cwk_qrzseite.STUFE_TEXT.get(cwk_qrzseite.STUFE, cwk_qrzseite.STUFE), "info"))
        except Exception as ex:
            log("QRZ-Reiter nicht verfügbar: %s" % ex)
        self.kalender = None
        try:
            import cwk_kalender
            import cwk_uebersicht
            self.kalender = cwk_kalender.Kalender()
            cwk_uebersicht.Uebersicht.kalender = self.kalender        # die Statistik markiert die Contest-Tage
            self.kalender_seite = cwk_kalender.KalenderSeite(self.kalender)
            self.kalender_seite.geaendert.connect(self._kalender_geaendert)
            f.seite_hinzu("Kalender", self.kalender_seite,
                          "Contest-Kalender: Termine aus Kalenderdateien (ICS) – was läuft, was als Nächstes kommt")
            h = cwk_kalender.hinweis(self.kalender)
            if h:
                QTimer.singleShot(1500, lambda h=h: f.text_anhaengen(h, "info"))
                # passt der gewählte Contest dazu? (erst beim Zeigen prüfen: dann ist das Profil gesetzt)
                QTimer.singleShot(1600, lambda: (lambda p: p and f.text_anhaengen(p, "info"))(
                    cwk_contest.kalender_hinweis(self.kalender)))
        except Exception as ex:
            log("Kalender-Reiter nicht verfügbar: %s" % ex)
        f.reiter_fertig()                               # dahinter: Statistik, Baken, Üben, Loggen, Einstellungen
        try:
            if os.environ.get("CWK_DX"):
                raise RuntimeError("als Teil von DX Expedition kommt das Update von dort")
            import cwk_update
            f.updater = cwk_update.Updater(f, self.e)           # sucht beim Start bei GitHub nach einer neueren Version
        except Exception as ex:
            log("Update-Prüfung nicht verfügbar: %s" % ex)
        f.k_clear.clicked.connect(self.mitschrift.leeren)
        em.zustand.connect(self._zustand)
        em.ton.connect(f.wasserfall.samples)
        if hasattr(f, "oszi"):
            em.ton.connect(f.oszi.samples)
        em.spur.connect(f.wasserfall.spur)
        f.palette_setzen(self.e.get("WasserfallPalette", "klassisch"), merken=False)
        f.ansicht_setzen(bool(self.e.get("Wasserfall3D", False)), merken=False)
        self._sparbetrieb(bool(self.e.get("Sparbetrieb", False)))
        f.wasserfall.schaerfe_setzen(self.e.get("WasserfallScharf", True))
        f.wasserfall.spur_zeigen(self.e.get("DecoderSpur", True))
        em.laeuft_sig.connect(self._empfang_status)
        em.meldung.connect(lambda t: self.f.statusBar().showMessage(t, 15000))
        f.reacquire_wunsch.connect(lambda: (em.befehl("reacquire"), f.text_anhaengen("\n", "rx"),
                                            f.statusBar().showMessage("Suche neu …", 3000)))
        f.pitch_wunsch.connect(self._pitch)
        f.afc_wunsch.connect(self._afc)
        f.auto_wunsch.connect(self._auto)
        f.einstellungen_wunsch.connect(self._einstellungen)
        f.senden_wunsch.connect(self._senden)
        f.contest_log_wunsch.connect(self._contest_loggen)
        f.dupe_pruefer = self._dupe
        f.gearbeitet_pruefer = self._gearbeitet
        f.rbn_quelle = self._rbn_stationen
        f.signal_quelle = self.decoder.signal_guete
        f.logcalls_quelle = self._log_rufzeichen
        f.senden_pruefer = self._senden               # Contest-Tasten: senden und erfahren, ob es angenommen wurde
        f.tipp_pruefer = self._tippen                 # beim Tippen mitsenden
        f.tipp_zurueck.connect(self._tipp_zurueck)
        f.tipp_ende.connect(self._tipp_ende)
        self._tipp_job = False                        # am Funkgerät läuft eine getippte Aussendung
        self._ueb_tipp = None                         # Übung: der getippte Durchgang, solange er noch wächst
        self._ueb_tipp_uhr = QTimer(self)
        self._ueb_tipp_uhr.setSingleShot(True)
        self._ueb_tipp_uhr.timeout.connect(self._ueben_tipp_fertig)
        self._ueb_lauf = None                         # Übung: die eigene Aussendung, solange ihr Mithörton läuft
        self._ueb_lauf_uhr = QTimer(self)             # … meldet dem Fenster, wie weit sie gegeben ist
        self._ueb_lauf_uhr.setInterval(50)
        self._ueb_lauf_uhr.timeout.connect(self._ueben_fortschritt)
        # Übungsbetrieb (Contest-Simulator): es wird nichts gesendet
        self.ueben, self.sim, self._ueb_tx, self._ueb_uhren, self._ueb_gelesen = False, None, None, [], []
        self.ueb_takt = QTimer(self)
        self.ueb_takt.timeout.connect(self._ueben_tick)
        self.ueb_smeter = QTimer(self)                # Übung: S-Meter aus dem gespielten Ton
        self.ueb_smeter.setInterval(100)
        self.ueb_smeter.timeout.connect(self._ueben_smeter)
        self._ueb_pegel = []
        self._ueb_wertung = []                        # Übung: Zeilen „ÜBUNG ✔ …“, die erst nach dem eigenen TU erscheinen
        f.ueben_wunsch.connect(self._ueben)
        f.ueben_einstellung.connect(self._ueben_einstellung)
        f.ueben_funk.connect(self._ueben_funk)
        f.contest_reset_wunsch.connect(self._contest_reset)
        self._ueben_nummer_zurueck()                  # falls das Programm mitten in einer Übung beendet wurde
        f.stop_wunsch.connect(self._stop)
        f.autoqso_wunsch.connect(self._autoqso_druck)
        f.autoqso_art_wunsch.connect(self._autoqso_art)
        self.autoqso, self._autoqso_sendet, self.autoqso_austausch = None, False, ""
        # sieht dem Betrieb QSO zu und meldet, wenn die Rapporte ausgetauscht sind (dann wird geloggt, auch ohne 73)
        self.rapport = cwk_rapportlog.RapportWache(lambda: self.e["MeinRufzeichen"], cwk_cty.ist_rufzeichen)
        self.autoqso_takt = QTimer(self)
        self.autoqso_takt.timeout.connect(self._autoqso_tick)
        self.autoqso_takt.start(250)
        bk = cwk_auto.baukasten(self.e)
        cwk_contest.setzen(bk.get("contest_id"), bk.get("contest_frei", ""))   # gewählter Contest
        f.auto_anzeige(betrieb=bk["betrieb"], sprache=bk["sprache"], nr=bk["nr"])
        r = self.rig
        r.verbunden.connect(self._rig_verbunden)
        r.frequenz.connect(self._rig_frequenz)
        f.band_wunsch.connect(self._band)
        r.messwerte.connect(self._smeter_werte)
        self.f.protokoll = log
        r.messwerte.connect(f.peil.setzen)                  # Anzeige zum Drehen der Antenne (Leertaste)
        r.messwerte.connect(self._messwerte)
        r.sendet.connect(self._rig_sendet)
        r.begonnen.connect(self._tx_begonnen)
        r.tipp_begonnen.connect(self._tipp_begonnen)
        r.tipp_stand.connect(f.tx_text_setzen)
        r.fortschritt.connect(f.sende_fortschritt)
        r.fertig.connect(self._rig_fertig)
        r.breakin_sig.connect(f.bk_setzen)
        r.pitch_sig.connect(self._rig_pitch)
        r.filter_sig.connect(f.vfo.filter_zeigen)
        f.vfo.art_wahl.connect(lambda art: self.rig.art_setzen(art, None))      # Klick auf „CW“ links der Frequenz
        f.vfo.filter_wahl.connect(lambda fil: self.rig.art_setzen(None, fil))   # Klick auf „FIL2“ rechts davon
        r.meldung.connect(lambda t: (log("Funkgerät: " + t), f.statusBar().showMessage(t, 10000)))
        f.log_wunsch.connect(self._loggen)
        f.mitschnitt_wunsch.connect(self._mitschnitt)
        em.mitschnitt_fertig.connect(self._mitschnitt_fertig)
        f.keyer_wunsch.connect(lambda w: (self._merken("KeyerWpm", w), self.rig.keyer(w)))
        f.schliessen_wunsch.connect(self._schliessen)
        if not self.e["AfcAn"]:
            f._afc_umschalten()
        s = self.such
        s.abstimmen.connect(r.abstimmen)
        s.abstimmen.connect(self._such_schritt)
        s.station.connect(self._such_station)
        s.stand.connect(f.suchlauf_anzeigen)
        s.beendet.connect(self._such_beendet)
        s.meldung.connect(lambda t: f.statusBar().showMessage(t, 10000))
        em.ton.connect(s.ton)
        r.frequenz.connect(s.frequenz)
        r.sendet.connect(s.sendet)
        r.messwerte.connect(lambda w: s.smeter(w.get("s")))
        r.verbunden.connect(lambda ok, _t: None if ok else s.stop("Suchlauf beendet: Funkgerät getrennt."))
        f.such_wunsch.connect(self._suchlauf)
        # Drehregler / Mausrad auf der Frequenzanzeige: schnelles Drehen wird gebündelt, das Funkgerät bekommt
        # höchstens alle 60 ms die neueste Frequenz
        self._vfo_ziel, self._vfo_gesendet, self._vfo_t = None, None, 0.0
        self._vfo_takt = QTimer(self)
        self._vfo_takt.setInterval(60)
        self._vfo_takt.timeout.connect(self._vfo_senden)
        f.vfo_wunsch.connect(self._vfo_schritt)
        cwk_seite.setzen(self.e.get("CwSeite", "usb"))
        self.nachzug = cwk_nachziehen.Nachziehen()
        f.panorama_wunsch.connect(self._panorama)
        f.panorama_frequenz.connect(self._panorama_klick)
        r.spektrum.connect(lambda z: f.panorama.zeile(*z))
        r.spektrum.connect(self._ref_zeile)
        r.ref_stand.connect(self._ref_stand)
        f.ref_wunsch.connect(self._ref_wunsch)
        self.refauto = cwk_refauto.RefAuto()
        self.ref_wert = None
        f.panorama.spanneGewaehlt.connect(self._panorama_spanne)
        f.panorama_schieben.connect(self._panorama_rad)
        f.panorama.tempoGewaehlt.connect(self._panorama_tempo)
        f.panorama.tempo_setzen(self.e.get("PanoramaTempo", "geraet"))
        r.panorama_stand.connect(self._panorama_stand)
        f.such_weiter_wunsch.connect(s.weiter)
        f.such_liste_wunsch.connect(self._such_liste)

    # ---------- Drehregler als VFO ----------
    def _vfo_schritt(self, d):
        """Das Funkgerät um d Hz verstellen (Drehregler oder Mausrad auf der Frequenzanzeige). Nur Empfang: gesendet
        wird dadurch nichts."""
        f = self.f
        if self.ueben:
            f.statusBar().showMessage("Übung: der Drehregler verstellt das Funkgerät jetzt nicht.", 6000)
            return
        if not self.rig_ok or not self.hz:
            f.statusBar().showMessage("Drehregler: kein Funkgerät verbunden.", 6000)
            return
        if self.empf.stumm:
            f.statusBar().showMessage("Drehregler: geht nicht, solange gesendet wird.", 6000)
            return
        self.nachzug.abbrechen()
        basis = self._vfo_ziel if self._vfo_ziel is not None else self.hz
        neu = max(30000, int(basis) + int(d))
        self._vfo_ziel = neu
        f.vfo.ziel_zeigen(neu)
        if not self._vfo_takt.isActive():
            self._vfo_senden()
            self._vfo_takt.start()

    # ---------- Band-Spektrum (Scope-Daten des Funkgeräts) ----------
    def _panorama(self, an):
        """Knopf BAND/TON: das Funkgerät um die Scope-Daten bitten bzw. den Datenstrom wieder abstellen."""
        f = self.f
        if an and self.ueben:
            f.panorama.einschalten(False, "Übung: das Band-Spektrum kommt vom Funkgerät – in der Übung gibt es keines.")
            return
        if an:
            f.panorama.leeren()
            f.panorama.einschalten(True)
        else:
            f.panorama.einschalten(False)
        if self.karte is not None:                          # Rufzeichen an den Signalen: aus dem Reverse Beacon Network
            self.karte.rbn_bedarf(an)
        self.rig.panorama(an)
        if bool(self.e.get("BandAn", True)) != bool(an):    # gemerkt: so steht es beim nächsten Start wieder da
            self.e["BandAn"] = bool(an)
            self.e.speichern()

    def _band_beim_start(self):
        """Einmal nach dem ersten Verbinden mit dem Funkgerät: das Band-Spektrum mit Wasserfall zeigen, wenn es beim
        letzten Mal an war (Vorgabe: an). Wer zum Ton zurückschaltet, bekommt beim nächsten Start wieder den Ton."""
        if self.ueben or not self.rig_ok or self.f.band_an() or not self.e.get("BandAn", True):
            return
        self.f.panorama_zeigen(True)
        self._panorama(True)

    def _gehoert_hz(self):
        """Frequenz der Station, die der Decoder gerade liest: Funkgerät plus Abstand ihres Tons vom CW-Pitch
        (0, wenn das Funkgerät nicht verbunden oder nicht in CW ist, oder in der Übung)."""
        if self.ueben or not self.rig_ok or not self.hz or self.art not in ("CW", "CW-R"):
            return 0
        mitte = self.e.get("CwPitch", 600) or 600
        pitch = float(getattr(self.f.wasserfall, "pitch", 0) or mitte)
        return int(round(self.hz + (pitch - mitte) * cwk_seite.faktor(self.art)))

    def _karte_call(self, call):
        """„Übernehmen“ im Info-Fenster der Karte: das Rufzeichen kommt in das Feld CALL, und es geht zurück zum
        Reiter „Funken“ – dort wird gerufen."""
        self.f.call_uebernehmen(call)
        self.f.reiter.setCurrentIndex(0)
        self.f.statusBar().showMessage("%s von der Karte übernommen." % call, 5000)
        self._karte_merk = [call.upper(), None, time.time()]      # falls gleich abgestimmt wird: siehe _karte_frequenz

    def _kalender_geaendert(self):
        """Termine übernommen oder entfernt: eine offene Statistik zeigt die Contest-Tage gleich neu."""
        sf = getattr(self.f, "stat_fenster", None)
        if sf is not None and sf.isVisible():
            try:
                sf.uebersicht.aktualisieren()
            except Exception as ex:
                log("Statistik nach Kalender: %s" % ex)

    def _karte_frequenz(self, hz):
        """Die Karte stellt das Funkgerät auf eine Frequenz (Doppelklick auf eine RBN-Station oder „Übernehmen“).
        Wer weit wegdreht, sucht sonst eine neue Station, und das Feld CALL wird geleert – hier aber wurde das
        Rufzeichen gerade erst für diese Frequenz übernommen: es wird gemerkt und steht nach dem Abstimmen wieder da."""
        m = getattr(self, "_karte_merk", None)
        if m and m[1] is None and time.time() - m[2] < 1.0:
            m[1] = int(hz)
        self._panorama_klick(hz)

    def _karte_call_halten(self, hz):
        """Nach dem Abstimmen von der Karte aus: das übernommene Rufzeichen steht (wieder) im Feld CALL."""
        m = getattr(self, "_karte_merk", None)
        if not m:
            return
        if m[1] is None or time.time() - m[2] > 12.0:
            if time.time() - m[2] > 1.0:
                self._karte_merk = None
            return
        if abs(int(hz) - m[1]) <= 300:
            self._karte_merk = None
            if self.f.f_call.text().strip().upper() != m[0]:
                self.f.call_uebernehmen(m[0])

    def _karte_gehoert_auf(self, call, hz):
        """„Übernehmen“ bei einer Station, die mich in CW gehört hat: das Funkgerät geht auf die Frequenz, auf der
        sie mich gehört hat – dort hat sie zuletzt zugehört. Steht es schon dort (±300 Hz), bleibt es stehen."""
        if self.rig_ok and self.hz and abs(int(self.hz) - int(hz)) <= 300:
            self.f.statusBar().showMessage("%s übernommen – das Funkgerät steht schon auf der Frequenz, auf der %s dich gehört hat."
                                           % (call, call), 6000)
            return
        self._karte_frequenz(hz)
        if self.rig_ok and not self.ueben and not self.empf.stumm:
            self.f.statusBar().showMessage("%s übernommen – Funkgerät auf %s kHz: dort hat %s dich gehört."
                                           % (call, cwk_panorama.khz_text(hz, 2), call), 6000)

    def _panorama_spanne(self, hz):
        """Auswahl SPAN im Band-Spektrum: das Funkgerät zeigt so breit (± hz) bzw. seine festen Kanten (0)."""
        self.rig.panorama_spanne(hz)
        self.f.statusBar().showMessage("Band-Spektrum: %s." % ("feste Kanten des Funkgeräts (FIX)" if not hz else
                                                               "Breite %s" % cwk_panorama.spanne_text(hz)), 4000)

    def _panorama_tempo(self, schl):
        self.e["PanoramaTempo"] = schl
        self.e.speichern()

    def _ref_stand(self, db):
        """REF-Pegel vom Funkgerät gelesen oder dort angenommen."""
        self.ref_wert = float(db)
        self.f.ref_anzeige(db, bool(self.e.get("RefAuto", False)))

    def _ref_wunsch(self, w):
        """Knopf REF: fester Wert (dB, schaltet AUTO aus), "auto" / "hand" oder "lesen"."""
        if w is None:
            return
        if w == "lesen":
            self.rig.panorama_ref(None)
            return
        if w in ("auto", "hand"):
            an = w == "auto"
            self.e["RefAuto"] = an
            self.e.speichern()
            self.refauto.neu(time.monotonic())
            log("REF-Pegel: AUTO %s" % ("ein" if an else "aus"))
            self.f.ref_anzeige(None, an)
            if an and not self.f.band_an():
                self.f.statusBar().showMessage("REF AUTO braucht das Band-Spektrum (Knopf BAND) – nur dann schickt das "
                                               "Funkgerät seine Scope-Daten.", 10000)
            return
        if self.e.get("RefAuto"):
            self.e["RefAuto"] = False
            self.e.speichern()
            self.f.ref_anzeige(None, False)
        self.rig.panorama_ref(float(w))

    def _ref_zeile(self, z):
        """REF AUTO: jede Zeile des Band-Spektrums messen; liegt der Rauschboden daneben, den REF-Pegel nachstellen."""
        if not self.e.get("RefAuto") or self.ueben:
            return
        jetzt = time.monotonic()
        if getattr(self, "_tx_an", False):
            self.refauto.neu(jetzt)                 # beim Senden zeigt das Scope das eigene Signal
            return
        neu = self.refauto.zeile(z[2], jetzt, self.ref_wert)
        if neu is not None:
            log("REF AUTO: Rauschboden %.0f von 160 → REF %+.1f dB" % (self.refauto.boden or 0, neu))
            self.ref_wert = neu
            self.rig.panorama_ref(neu)

    def _panorama_stand(self, an, text):
        f = self.f
        if not f.band_an() or self.ueben:
            return
        f.panorama.einschalten(an, text)
        if text:
            log("Band-Spektrum: %s" % text)

    def _panorama_klick(self, hz):
        """Klick im Band-Spektrum: das Funkgerät auf diese Frequenz stellen. Nur Empfang – gesendet wird nichts."""
        f = self.f
        if self.ueben or not self.rig_ok or not self.hz:
            f.statusBar().showMessage("Band-Spektrum: kein Funkgerät verbunden.", 6000)
            return
        if self.empf.stumm:
            f.statusBar().showMessage("Band-Spektrum: abstimmen geht nicht, solange gesendet wird.", 6000)
            return
        if self.such.aktiv:
            self.such.stop("Suchlauf gestoppt: im Band-Spektrum wurde eine Frequenz gewählt.")
        self._vfo_ziel = max(30000, int(hz))
        f.vfo.ziel_zeigen(self._vfo_ziel)
        f.statusBar().showMessage("Band-Spektrum: Funkgerät auf %s kHz." % cwk_panorama.khz_text(hz, 2), 5000)
        if not self._vfo_takt.isActive():
            self._vfo_senden()
            self._vfo_takt.start()
        self.nachzug.start(self._vfo_ziel, time.monotonic())    # danach: die Station genau auf den CW-Ton ziehen

    def _panorama_rad(self, rasten, schritt):
        """Mausrad im Band-Spektrum oder im Wasserfall des Tons: das Funkgerät verstimmen – je Raste um die Stelle, die
        in der Frequenzanzeige mit dem Dreieck gewählt ist; ohne gewählte Stelle um schritt Hz. Nur Empfang; ohne
        Nachziehen auf eine Station – hier wird gedreht, nicht gewählt."""
        f = self.f
        if self.ueben or not self.rig_ok or not self.hz or self.empf.stumm:
            return
        if f.vfo.stelle is not None:
            schritt = 10 ** min(f.vfo.stelle, f.vfo._hoechste())
        dhz = int(rasten) * int(schritt)
        if self.such.aktiv:
            self.such.stop("Suchlauf gestoppt: die Frequenz wurde mit dem Mausrad verstellt.")
        self._vfo_ziel = max(30000, int((self._vfo_ziel or self.hz) + dhz))
        f.vfo.ziel_zeigen(self._vfo_ziel)
        if not self._vfo_takt.isActive():
            self._vfo_senden()
            self._vfo_takt.start()

    def _nachzug(self, z):
        """Feinabstimmung nach dem Klick im Band-Spektrum – läuft mit jeder Zustandsmeldung des Decoders mit."""
        if not self.nachzug.aktiv:
            return
        for was, wert in self.nachzug.schritt(time.monotonic(), self.hz, self.art, z.get("lock"), z.get("pitch"),
                                              self.e.get("CwPitch", 600), self.empf.stumm):
            if was == "abstimmen":
                self.rig.abstimmen(int(wert))
                self.f.statusBar().showMessage("Band-Spektrum: ziehe nach auf %s kHz …" % cwk_panorama.khz_text(wert, 2), 4000)
            elif was == "seite":
                self.e["CwSeite"] = wert
                self.e.speichern()
                log("CW-Seite des Funkgeräts erkannt: %s (CW Normal Side)" % wert.upper())
            elif was == "fertig":
                self.f.statusBar().showMessage("Band-Spektrum: %s" % wert, 6000)

    def _vfo_senden(self):
        if self._vfo_ziel is not None and self._vfo_ziel != self._vfo_gesendet:
            self._vfo_gesendet, self._vfo_t = self._vfo_ziel, time.monotonic()
            self.rig.abstimmen(self._vfo_ziel)
        elif self._vfo_ziel is None or time.monotonic() - self._vfo_t > 0.8:
            # ausgedreht: ab jetzt gilt wieder, was das Funkgerät meldet (auch wenn es die Frequenz nicht nahm)
            self._vfo_ziel, self._vfo_gesendet = None, None
            self._vfo_takt.stop()
            self.f.vfo.setzen(self.hz, sicher=True)

    # ---------- Suchlauf ----------
    def _suchlauf(self):
        """Knopf SUCHLAUF: starten, oder – wenn er läuft – stoppen."""
        s, f = self.such, self.f
        if s.aktiv:
            s.stop("Suchlauf gestoppt.")
            return
        if self.ueben:
            grund = "Suchlauf: geht nicht in der Übung – dort gibt es kein Band zum Absuchen."
        elif not self.rig_ok or not self.hz:
            grund = "Suchlauf: kein Funkgerät verbunden."
        elif self.autoqso is not None and self.autoqso.aktiv:
            grund = "Suchlauf: erst das laufende SEMI-QSO beenden."
        elif self.empf.stumm:
            grund = "Suchlauf: geht nicht, solange gesendet wird."
        else:
            grund = s.start(self.hz, self.art, self.e.get("CwPitch", 600))
        if grund:
            f.suchlauf_anzeigen({"zustand": "aus"})
            f.statusBar().showMessage(grund, 10000)
            return
        self.such_takt.start()
        von, bis = s.bereich
        log("Suchlauf: Start bei %.2f kHz, Bereich %.0f–%.0f kHz, Weiter %s" % (
            self.hz / 1000.0, von / 1000.0, bis / 1000.0, "nach Rufzeichen" if s.weiter_art == "call" else "auf Tastendruck"))
        f.statusBar().showMessage("Suchlauf läuft: %s bis %s. Er sendet nie – WEITER (Alt+W) geht zur nächsten Station, "
                                  "noch ein Klick auf SUCHLAUF stoppt." % (cwk_bandplan._khz(von / 1000.0),
                                                                             cwk_bandplan._khz(bis / 1000.0)), 12000)
        self._such_liste()

    def _such_schritt(self, _hz):
        """Der Suchlauf stellt das Funkgerät weiter: Spuren und Mitschriften des Mehrfach-Decoders gehören zum
        alten Platz – weg damit, sonst wandern sie als Karteileichen mit."""
        self.mitschrift.leeren()
        if self.f.k_mehr.isChecked():
            self.empf.befehl_intern("mehrfach_an", False)
            self.empf.befehl_intern("mehrfach_an", True)

    def _such_beendet(self, grund):
        self.such_takt.stop()
        self.f.suchlauf_anzeigen({"zustand": "aus"})
        if grund:
            log(grund)
            self.f.statusBar().showMessage(grund, 12000)

    def _such_station(self, hz):
        """Der Suchlauf hat das Funkgerät auf ein Signal gestellt: es liegt jetzt auf dem CW-Pitch – Decoder dorthin."""
        mitte = self.e.get("CwPitch", 600)
        self.f.wasserfall.pitch = float(mitte)
        QTimer.singleShot(300, lambda: self.empf.befehl("pitch_setzen", float(mitte), True, False))

    def _such_liste(self):
        """Fenster mit der Liste der gefundenen Stationen (wird beim ersten Mal angelegt)."""
        if self.such_fenster is None:
            def land(call):
                import cwk_cty
                return (cwk_cty.info(call, self.e.get("MeinLocator", "")) or {}).get("land", "")
            self.such_fenster = cwk_suchlauf.SuchlaufFenster(self.such, self.f, land_von=land,
                                                             im_log=lambda call: self._dupe(call) is not None)
            self.such_fenster.start_wunsch.connect(lambda _an: self._suchlauf())
            self.such_fenster.weiter_wunsch.connect(self.such.weiter)
            self.such_fenster.art_wunsch.connect(self._such_art)
            if getattr(self, "dienste", None) is not None:           # nach einem neuen QSO: Spalte „Im Log“ neu
                self.dienste.log_geaendert.connect(self.such_fenster.log_neu)
        self.such_fenster.show()
        self.such_fenster.raise_()

    def _such_art(self, art):
        self.such.weiter_art_setzen(art)
        self._merken("SuchlaufWeiter", self.such.weiter_art)

    def _mitschnitt_info(self):
        return {"Version": VERSION, "Soundkarte": self.e["Soundkarte"], "AFC": "%s–%s Hz" % (self.e["AfcVon"], self.e["AfcBis"]),
                "CW-Pitch": self.e.get("CwPitch", 600), "Decoder": self.e["Decoder"], "AFC an": self.e["AfcAn"],
                "Frequenz": ("%.3f kHz %s" % (self.hz / 1000.0, self.art)) if getattr(self, "hz", None) else "–",
                "Mehrfach": self.e.get("Mehrfach", True),
                "Zweite Stufe": {True: "Viterbi", "auto": "Viterbi, automatisch bei Schwund"}.get(_mitleser(self.e), "aus"),
                "Unsichere Zeichen als ·": "an" if self.e.get("UnsicherPunkt", False) else "aus",
                "Decoder-Empfindlichkeit": cwk_decoder.EMPF_NAMEN[max(0, min(3, int(self.e.get("DecoderEmpf", 1))))],
                "Decoder-Filter": "Breite %s, Glätten %s" % (
                    cwk_decoder.BREITE_NAMEN[max(0, min(4, int(self.e.get("DecoderBreite", 2))))],
                    cwk_decoder.GLAETTEN_NAMEN[max(0, min(3, int(self.e.get("DecoderGlatt", 0))))])}

    def _auto_mitschnitt(self):
        """Laufenden Mitschnitt ein- oder ausschalten (Einstellung) – Ordner Mitschnitte\\Auto."""
        ordner = os.path.join(HIER, "Mitschnitte", "Auto") if self.e.get("AutoMitschnitt", True) else None
        self.empf.befehl_intern("auto_mitschnitt", ordner, self._mitschnitt_info(), int(self.e.get("AutoMitschnittMax", 40)))

    def _mitschnitt(self):
        """Die letzten 2 Minuten Empfang als WAV speichern (mit dem dekodierten Text dazu) – zum Nachprüfen."""
        ordner = os.path.join(HIER, "Mitschnitte")
        info = self._mitschnitt_info()
        self.empf.befehl_intern("mitschnitt", ordner, info)
        self.f.statusBar().showMessage("Mitschnitt wird gespeichert …", 3000)
        self.f.knopf_melden(self.f.k_mitschnitt, "SPEICHERT …", True, 1500)

    def _mitschnitt_fertig(self, pfad, fehler):
        if fehler:
            log("Mitschnitt: %s" % fehler)
            self.f.statusBar().showMessage("Mitschnitt nicht gespeichert: %s" % fehler, 10000)
            self.f.knopf_melden(self.f.k_mitschnitt, "FEHLER", False, 4000)
        else:
            log("Mitschnitt gespeichert: %s" % pfad)
            sek = 0.0
            try:
                sek = (os.path.getsize(pfad) - 44) / 2.0 / 12000.0
            except OSError:
                pass
            hinweis = "" if sek >= 115 else " – nur %.0f s, weil der Empfang erst so lange läuft" % sek
            self.f.statusBar().showMessage("Mitschnitt gespeichert (%.0f s%s): %s" % (sek, hinweis, pfad), 15000)
            self.f.knopf_melden(self.f.k_mitschnitt, "GESPEICHERT ✓ %.0f s" % sek, True, 4000)

    def _merken(self, k, v):
        self.e[k] = v
        self.e.speichern()

    def _empfang_starten(self):
        geraet = self.e["Soundkarte"]
        if not geraet:
            liste = cwk_empfang.alle_geraete()
            geraet = next((g for g in liste if "usb audio codec" in g.lower()), liste[0])
        self.empf.starten(geraet)
        self._nach_start()

    def _nach_start(self):
        """Nach jedem Start des Empfangs: laufender Mitschnitt und Ton am PC."""
        self._auto_mitschnitt()
        if self.e.get("TonAn"):
            self.empf.befehl_intern("pc_ton", True, self.e.get("TonGeraet", ""), int(self.e.get("TonLautstaerke", 50)) / 100.0)
        self.empf.befehl_intern("ton_filter", bool(self.e.get("TonFilterAn")), int(self.e.get("TonFilterBreite", 150) or 150),
                                int(self.e.get("TonGlaettung", 0) or 0))
        self.empf.befehl_intern("ton_zusatz", self.f.filter_zusatz())

    def _empfang_status(self, ok, text):
        if ok:
            self.f.statusBar().showMessage("Empfang: %s" % text, 6000)
            self.f.station.setText("%s · %s · Empfang: %s" % (self.e["MeinRufzeichen"] or "–", self.e["MeinLocator"] or "–", text))
            self.f._verbindung_hinweis()
        elif text != "gestoppt":
            self.f.statusBar().showMessage("Empfang: %s" % text)
            QMessageBox.warning(self.f, "Empfang", "Der Ton lässt sich nicht lesen:\n\n%s\n\n"
                                "Unter Einstellungen → Empfang die Soundkarte des Funkgeräts wählen "
                                "(oder zum Ausprobieren die Testdateien)." % text)

    # ---------- Empfang: Text und Mehrfach-Decoder ----------
    def _rx(self, text, f, st=None):
        if self.ueben:
            self._ueb_gelesen.append(text)
        if self.autoqso is not None and self.autoqso.aktiv:
            self.autoqso.rx(text, time.monotonic())
        self.rapport.rx(text, time.monotonic())
        # Läufe von Rauschwörtern („E E E TE“), wenn die Station aufhört, nicht zeigen
        if self.f.k_mehr.isChecked():
            sp = st.get("sp") if st else None
            if sp != self.schrott_sp:
                # andere Station: ein einzelnes zurückgehaltenes Wort gehört noch zur vorigen
                if len(self.schrott.halt) == 1:
                    self.f.text_anhaengen(" " + self.schrott.halt[0], "rx", "haupt", self.schrott_f, self.schrott_st)
                self.schrott.halt = []
            self.schrott_sp, self.schrott_st, self.schrott_f = sp, st, f or None
            text = self.schrott.filtern(text)
            if not text:
                return
        self.mitschrift.hinzu("haupt", f or self.f.wasserfall.pitch, text)
        self.f.text_anhaengen(text, "rx", "haupt", f or None, st)
        self.such.text_neu(text)

    def _mehr_text(self, ereignisse):
        """Text vom Mehrfach-Decoder: in die Mitschrift seiner Frequenz. Liegt die Station im Filter neben dem
        Empfangsbalken (aber nicht auf ihm – die liest der Haupt-Decoder), auch gleich in den Empfang."""
        bar = self.f.wasserfall.pitch
        for kid, f, text in ereignisse:
            self.mitschrift.hinzu(kid, f, text)
            if 25.0 < abs(f - bar) <= 40.0 and self.f.k_mehr.isChecked():
                self.f.text_anhaengen(text, "rx", kid, f)

    def _mehrfach(self, an):
        self._merken("Mehrfach", bool(an))
        self.empf.befehl_intern("mehrfach_an", bool(an))
        self.f.statusBar().showMessage("Mehrfach-Decoder %s." % ("ein – alle Signale im Durchlass werden gelesen"
                                                                 if an else "aus"), 5000)

    def _ton(self, an, prozent):
        """Empfang am PC hören (Knopf TON, Mausrad = Lautstärke)."""
        self.e["TonAn"] = bool(an)
        self.e["TonLautstaerke"] = int(prozent)
        self.e.speichern()
        self.empf.befehl_intern("pc_ton", bool(an), self.e.get("TonGeraet", ""), prozent / 100.0)

    def _ton_filter(self, an, breite, glaettung):
        """Tonfilter für den Ton am PC (Knopf FILTER): nur die Station am Empfangsbalken hören."""
        e = self.e
        neu = (bool(an), int(breite), int(glaettung))
        if neu[0] != bool(e.get("TonFilterAn")):
            log("Tonfilter %s (Breite %d Hz, Glättung %d %%)" % ("ein" if an else "aus", breite, glaettung))
        e["TonFilterAn"], e["TonFilterBreite"], e["TonGlaettung"] = neu
        self.empf.befehl_intern("ton_filter", *neu)
        # beim Schieben der Regler kommt das viele Male in der Sekunde: erst speichern, wenn Ruhe ist
        uhr = getattr(self, "_filter_uhr", None)
        if uhr is None:
            uhr = self._filter_uhr = QTimer(self.f)
            uhr.setSingleShot(True)
            uhr.timeout.connect(e.speichern)
        uhr.start(1200)

    def _ton_zusatz(self, z):
        """Tonfilter-Zusätze (Fenster TONFILTER): Tonhöhe, Klarton, Lautstärke angleichen, Störaustaster."""
        e = self.e
        neu = (int(z.get("tonhoehe") or 0), int(z.get("klarton") or 0), bool(z.get("angleichen")), bool(z.get("stoer")))
        if neu != (int(e.get("TonHoehe", 0) or 0), int(e.get("TonKlarton", 0) or 0), bool(e.get("TonAngleichen")),
                   bool(e.get("TonStoer"))):
            log("Tonfilter: Tonhöhe %s, Klarton %d %%, Angleichen %s, Störaustaster %s" % (
                ("%d Hz" % neu[0]) if neu[0] else "aus", neu[1], "ein" if neu[2] else "aus", "ein" if neu[3] else "aus"))
        e["TonHoehe"], e["TonKlarton"], e["TonAngleichen"], e["TonStoer"] = neu
        empf = max(0, min(3, int(z.get("empfindlich", e.get("DecoderEmpf", 1)))))
        if empf != int(e.get("DecoderEmpf", 1)):
            log("Decoder-Empfindlichkeit: %s" % cwk_decoder.EMPF_NAMEN[empf])
        e["DecoderEmpf"] = empf
        db = max(0, min(4, int(z.get("dec_breite", e.get("DecoderBreite", 2)))))
        dg = max(0, min(3, int(z.get("dec_glatt", e.get("DecoderGlatt", 0)))))
        if (db, dg) != (int(e.get("DecoderBreite", 2)), int(e.get("DecoderGlatt", 0))):
            log("Decoder-Filter: Breite %s, Glätten %s" % (cwk_decoder.BREITE_NAMEN[db], cwk_decoder.GLAETTEN_NAMEN[dg]))
        e["DecoderBreite"], e["DecoderGlatt"] = db, dg
        self.empf.befehl_intern("ton_zusatz", dict(z))
        self.f._filter_knopf()
        uhr = getattr(self, "_filter_uhr", None)
        if uhr is None:
            uhr = self._filter_uhr = QTimer(self.f)
            uhr.setSingleShot(True)
            uhr.timeout.connect(e.speichern)
        uhr.start(1200)

    def _tx_begonnen(self, text):
        self.mitschrift.hinzu("tx", self.f.wasserfall.pitch, text)
        self.f.tx_beginnen(text)

    def _tipp_begonnen(self, text):
        """Eine getippte Aussendung beginnt – ihr Text wächst noch, in die Mitschrift kommt sie am Ende."""
        self._tipp_job = True
        self.f.tx_beginnen(text, tipp=True)

    def _smeter_werte(self, w):
        """S-Meter vom Funkgerät – in der Übung zeigt es stattdessen die gespielten Stationen."""
        if not self.ueben:
            self.f.smeter.setzen(w)
            self.f.swr_messung(w)

    def _messwerte(self, w):
        if w.get("s") is not None and not w.get("tx"):
            self.s_letzt = (time.time(), float(w["s"]))

    def _zustand(self, z):
        self.f.zustand(z)
        self._nachzug(z)
        if not self.empf.stumm:
            t, s_db = getattr(self, "s_letzt", (0.0, None))
            self.f.rst_probe(z, s_db if time.time() - t < 1.5 else None)
        self.f.offen_setzen(z.get("offen", ""))
        mz = z.get("mehrfach")
        self.f.stationen_setzen(mz, z)
        if self.rig_ok and self.hz:
            ok, grund = cwk_bandplan.sendeerlaubnis(self.hz, self.e.get("Lizenzklasse", "N"))
            if ok and getattr(self, "art", "") not in ("CW", "CW-R"):
                ok, grund = False, "Funkgerät steht nicht auf CW"
        else:
            ok, grund = True, ""                       # ohne Funkgerät: nur das Hören einschätzen
        self.f.qso_ampel(z, ok, grund)
        if mz and mz.get("gedrosselt") and not self._drossel_gemeldet:
            self._drossel_gemeldet = True
            log("Mehrfach-Decoder: Rechenzeit knapp – höchstens %d Signale" % len(mz.get("kanaele", [])))
            self.f.statusBar().showMessage("Der Rechner kommt nicht hinterher: der Mehrfach-Decoder liest jetzt höchstens "
                                           "%d Signale gleichzeitig." % max(1, len(mz.get("kanaele", []))), 15000)
        fehler = z.get("deepcw_fehler")
        if fehler and fehler != getattr(self, "_deep_gemeldet", ""):
            self._deep_gemeldet = fehler
            log(fehler)
            self.f.statusBar().showMessage(fehler, 30000)
        if z.get("deepcw_bereit") and not getattr(self, "_deep_bereit_gemeldet", False):
            self._deep_bereit_gemeldet = True
            log("DeepCW bereit (eigener Prozess)")
        quelle = z.get("quelle")
        if z.get("lock") != "suche" and quelle:
            self.f.k_lock.setzen(unter="Decoder: %s" % quelle)
        if z.get("pegel") is not None:
            # ohne CAT: grobes Pegelmaß der Soundkarte im S-Meter (nur zur Orientierung)
            pass

    # ---------- Funkgerät ----------
    def _rig_verbunden(self, ok, text):
        self.rig_ok = ok
        self.f.verbindung_setzen(ok, text)
        if ok and not getattr(self, "_band_start", False):
            self._band_start = True
            QTimer.singleShot(800, self._band_beim_start)
        if not ok:
            self.f.frequenz_setzen(0)
            self.hz = None
            if len(text) > 70 and text != getattr(self, "rig_text", ""):
                # lange Erklärung einmal unten in der Statuszeile (im Kopf steht nur der erste Satz)
                self.f.statusBar().showMessage(text.split(". ", 1)[1] if ". " in text else text, 30000)
        self.rig_text = text

    def _rig_frequenz(self, hz, art):
        alt = self.hz
        self.hz, self.art = hz, art
        knopf = cwk_baender.band_von(hz)
        if knopf and art in ("CW", "CW-R"):               # je Band die zuletzt in CW benutzte Frequenz merken
            gemerkt = dict(self.e.get("BandFrequenz") or {})
            if gemerkt.get(knopf) != int(hz):
                gemerkt[knopf] = int(hz)
                self.e["BandFrequenz"] = gemerkt
                self.f.baender_einrichten()
        self.f.frequenz_setzen(hz, art)
        if getattr(self, "karte", None) is not None:
            self.karte.band_setzen(cwk_log.band_von(hz))    # die Karte zeigt die Länder des Bands, auf dem das Gerät steht
        if alt and hz and hz != alt:
            # VFO in Bewegung: bis DREH_RUHE nach der letzten Änderung keine Auswertung, angefangenes Wort verwerfen
            self.empf.dreh_bis = time.time() + DREH_RUHE
            self.f.offen_setzen("")
        if self.f.frequenz_gewechselt(hz):
            self.empf.befehl_intern("sprecher_neu")       # andere Station gesucht: Stationstrennung von vorn
        self._karte_call_halten(hz)
        # Funkgerät verstimmt (Klick-Abstimmen oder VFO): alle Töne liegen jetzt anders – Kanäle des
        # Mehrfach-Decoders und die Mitschriften mitnehmen
        if alt and hz and hz != alt and art in ("CW", "CW-R") and abs(hz - alt) < 5000:
            df = float(alt - hz) * cwk_seite.faktor(art)
            self.empf.befehl_intern("mehrfach_verschieben", df)
            self.mitschrift.verschieben(df)
            self.f.verschieben(df)

    def _rig_pitch(self, hz):
        """CW-Pitch vom Funkgerät gelesen: das ist die Mitte, auf der eine abgestimmte Station liegt."""
        if hz and hz != self.e.get("CwPitch"):
            log("CW-Pitch am Funkgerät: %d Hz" % hz)
            self._merken("CwPitch", int(hz))
        self.empf.befehl("mitte_setzen", int(hz))
        self.f.wasserfall.mitte = int(hz)
        self.f.wasserfall.update()

    def _stumm_ende(self):
        self.empf.stumm = False
        self.f.wasserfall.senden(False)
        if self.autoqso is not None and self.autoqso.aktiv:
            self.autoqso.tx_fertig(time.monotonic())

    def _rig_sendet(self, an):
        self._tx_an = bool(an)
        self.f.senden_zustand(an)
        if an:
            self.stumm_aus.stop()
            self.empf.stumm = True                    # eigenes Signal nicht dekodieren
            self.f.wasserfall.senden(True)            # und nicht im Wasserfall zeigen
        else:
            self.stumm_aus.start(250)                 # das Funkgerät ist schon auf Empfang: nur die Tonverzögerung

    def _rig_fertig(self, text, wie):
        if self._tipp_job:
            self._tipp_job = False
            if text.strip() and wie in ("fertig", "abgebrochen"):
                self.mitschrift.hinzu("tx", self.f.wasserfall.pitch, text)
        self.f.tx_ende(text, wie)
        if wie == "fertig":
            self.rapport.tx(text, time.monotonic())
        if wie not in ("fertig", "abgebrochen"):
            log("Senden: %s" % wie)
            self.f.statusBar().showMessage("Nicht gesendet: %s" % wie, 12000)
            if self.autoqso is not None and self.autoqso.aktiv:
                self.autoqso.stop("nicht gesendet: %s" % wie)

    def _senden(self, text):
        """Senden – aber nur in CW, mit verbundenem Funkgerät und nur in den CW-Bereichen des Bandplans, die
        die Lizenzklasse erlaubt (sonst Sendesperre mit Meldung). Rückgabe: ob gesendet wird."""
        if self.autoqso is not None and self.autoqso.aktiv and not self._autoqso_sendet:
            self.autoqso.stop("von Hand übernommen")
        ok = self._senden_pruefen(text)
        if not ok and self.autoqso is not None and self.autoqso.aktiv:
            self.autoqso.stop("nicht gesendet")
        return ok

    def _senden_pruefen(self, text):
        tempo = getattr(self.f, "_tempo_einmal", None)    # nur diese Aussendung langsamer (Rufzeichen auf Nachfrage)
        self.f._tempo_einmal = None
        if self.ueben:
            return self._ueben_senden(text)           # Übungsbetrieb: nie ans Funkgerät
        if not self._senden_erlaubt(text):
            return False
        if tempo:
            self.rig.senden(text, wpm=tempo)
        else:
            self.rig.senden(text)
        return True

    def _senden_erlaubt(self, text):
        """Darf jetzt gesendet werden? Nur mit verbundenem Funkgerät, in CW und in den CW-Bereichen des Bandplans,
        die die Lizenzklasse erlaubt – sonst Meldung (und bei Sendesperre ein Eintrag rechts)."""
        if self.e["Verbindung"] == "keine":
            self.f.statusBar().showMessage("Kein Funkgerät eingestellt (Einstellungen → Funkgerät).", 8000)
            return False
        if not self.rig_ok:
            self.f.statusBar().showMessage("Funkgerät nicht verbunden – nichts gesendet.", 8000)
            self.f.tx_ende(text, "Funkgerät nicht verbunden")
            return False
        if self.art and not self.art.startswith("CW"):
            self.f.statusBar().showMessage("Funkgerät steht auf %s – bitte CW einstellen." % self.art, 8000)
            self.f.tx_ende(text, "Funkgerät nicht in CW (%s)" % self.art)
            return False
        if self.such.zustand in ("sprung", "hoeren"):
            # Der Suchlauf stellt das Funkgerät gerade weiter: gesendet würde auf einer zufälligen Frequenz.
            self.f.statusBar().showMessage("Der Suchlauf läuft – gesendet wird erst, wenn er auf einer Station steht, "
                                           "oder nach dem Stopp (Knopf SUCHLAUF oder Esc).", 12000)
            self.f.tx_ende(text, "Suchlauf läuft")
            return False
        if cwk_cat.ist_yaesu(self.e.get("Funkgeraet", "")) and not self.e.get("GeraetSenden", self.e.get("YaesuSenden", False)):
            self.f.statusBar().showMessage("Dieses Gerät ist ungetestet – Senden erst nach Freigabe in den Einstellungen "
                                           "(Funkgerät).", 15000)
            self.f.tx_ende(text, "Gerät ungetestet: Senden nicht freigegeben")
            return False
        ok, grund = cwk_bandplan.sendeerlaubnis(self.hz, self.e.get("Lizenzklasse", "N"))
        if not ok:
            log("Sendesperre: %s" % grund)
            self.f.statusBar().showMessage("SENDESPERRE: " + grund, 20000)
            self.f.tx_ende(text, "Sendesperre – " + grund)
            return False
        return True

    # ---------- beim Tippen mitsenden ----------
    def _tippen(self, text):
        """Getipptes geht gleich hinaus (Haken „sofort senden“) – mit denselben Prüfungen wie jede Aussendung.
        Rückgabe: ob es angenommen wurde."""
        if self.autoqso is not None and self.autoqso.aktiv and not self._autoqso_sendet:
            self.autoqso.stop("von Hand übernommen")
        if self.ueben:
            return self._ueben_tippen(text)           # Übungsbetrieb: nie ans Funkgerät
        if not self._senden_erlaubt(text):
            return False
        if self.e.get("Tastung", "civ") != "civ":
            self.f.statusBar().showMessage("Beim Tippen mitsenden geht nur mit dem Keyer im Funkgerät (Einstellungen → "
                                           "Tastung: CI-V) – hier sendet Enter.", 12000)
            return False
        self.rig.tippen(text)
        return True

    def _tipp_zurueck(self, n):
        if self.ueben:
            return                                    # der Mithörton der Übung läuft schon
        self.rig.tipp_zurueck(n)

    def _tipp_ende(self):
        """Der getippte Durchgang ist abgeschlossen (Enter): in der Übung darf die Gegenstation gleich antworten."""
        if self.ueben and self._ueb_tipp is not None:
            self._ueb_tipp_uhr.start(max(1, int((self.empf.einspiel_rest() + 0.3) * 1000)))

    def _band(self, knopf):
        """Bandknopf: Funkgerät auf die zuletzt in CW benutzte Frequenz des Bandes (sonst die Vorgabe) und auf CW."""
        if not self.rig.bereit:
            self.f.statusBar().showMessage("Bandwechsel: kein Funkgerät verbunden.", 8000)
            return
        if self.autoqso is not None and self.autoqso.aktiv:
            self.autoqso.stop("Bandwechsel")
        self.such.stop("Suchlauf beendet: Bandwechsel.")
        hz = cwk_baender.ziel(knopf, self.e.get("BandFrequenz"))
        log("Bandwechsel: %s, %d Hz" % (cwk_baender.name(knopf), hz))
        self.rig.band(hz)
        self.f.statusBar().showMessage("Band %s: %s in CW" % (cwk_baender.name(knopf), cwk_bandplan._khz(hz / 1000.0)),
                                       8000)

    # ---- Übungsbetrieb -------------------------------------------------------------------------------------
    def _ueben_nummer_zurueck(self):
        """Laufende Nummer und Betrieb von vor der Übung wiederherstellen."""
        vor = self.e.m.get("VorUebung")
        if not isinstance(vor, dict):
            return
        bk = cwk_auto.baukasten(self.e)
        bk["nr"], bk["betrieb"] = int(vor.get("nr", bk["nr"])), vor.get("betrieb", bk["betrieb"])
        self.e["Baukasten"] = bk
        del self.e.m["VorUebung"]
        self.e.speichern()
        self.f.auto_anzeige(betrieb=bk["betrieb"], sprache=bk["sprache"], nr=bk["nr"])

    def _ueben(self, an):
        """Knopf ÜBEN: Contest-Simulator ein/aus. Solange er läuft, geht nichts ans Funkgerät."""
        f, e = self.f, self.e
        if self.autoqso is not None and self.autoqso.aktiv:
            self.autoqso.stop("Übung %s" % ("beginnt" if an else "beendet"))
        if an:
            self.such.stop("Suchlauf beendet: die Übung beginnt.")
            if f.band_an():                                  # Band-Spektrum: in der Übung zurück zum Ton
                f.panorama_zeigen(False)
                f.panorama.einschalten(False)
                if self.karte is not None:
                    self.karte.rbn_bedarf(False)
                self.rig.panorama(False)
        if an and not self.ueben:
            bk = cwk_auto.baukasten(e)
            e["VorUebung"] = {"nr": int(bk.get("nr", 1)), "betrieb": bk["betrieb"]}
            bk["nr"], bk["betrieb"] = 1, "contest"
            e["Baukasten"] = bk
            e.speichern()
            stufe, gebe, stoer = self._ueben_wahl()
            self.sim = cwk_simulator.Simulator(e["MeinRufzeichen"], stufe=stufe, name=e.get("MeinName", "") or "",
                                               freunde=self._ueben_freunde(), gebefehler=gebe)
            self.ueben, self._ueb_tx = True, None
            self._ueb_tipp = None
            self._ueb_sitzung = int(time.time())          # Kennung dieser Übung im Übungslog
            if self.uebungslog is not None:
                self.uebungslog.sitzung_setzen(self._ueb_sitzung)
            self.empf.uebung_setzen(True, 1 if stoer and stufe != "leicht" else 0)
            funk, laut = self._ueben_funk_wahl()
            self.empf.ueb_funk = laut / 100.0 if funk and self._ueben_funk_da() else 0.0
            f.ueben_funk_zeigen(funk, laut, self._ueben_funk_da(), self.empf.name)
            self.empf.befehl_intern("pc_ton", True, e.get("TonGeraet", ""),
                                    max(0.3, int(e.get("TonLautstaerke", 50) or 50) / 100.0))
            self.ueb_takt.start(1000)
            self.ueb_smeter.start()
            f.leeren()
            f.qso_leeren()
            f.auto_anzeige(betrieb="contest", sprache=bk["sprache"], nr=1)
            f.ueben_anzeige(True)
            f.ueben_einstellung_zeigen(stufe, gebe, stoer)
            # so fängt man an: erst fragen, ob die Frequenz frei ist – oder zuhören, bis eine Station CQ ruft
            self._ueb_starttipp = True
            f.ueben_tipp("Erst „QRL?“ fragen (F8), dann CQ (F1) – oder zuhören, bis eine Station CQ ruft", nebenbei=True)
            f.statusBar().showMessage("Übung: es wird nichts gesendet, nichts kommt ins Logbuch.", 8000)
            log("Übung (Contest-Simulator) begonnen – Stufe %s%s%s" % (
                stufe, ", mit Gebefehlern" if gebe and stufe != "leicht" else "",
                ", mit Störgeräuschen" if stoer and stufe != "leicht" else ""))
        elif not an and self.ueben:
            self._ueben_uhren_aus()
            self.ueb_takt.stop()
            self.ueb_smeter.stop()
            self.ueben, self._ueb_tx = False, None
            self._ueb_tipp = None
            self._ueb_tipp_uhr.stop()
            self._ueb_lauf = None
            self._ueb_lauf_uhr.stop()
            self.empf.uebung_setzen(False)
            self.empf.ueb_funk = 0.0
            self.empf.stumm = False
            f.wasserfall.senden(False)
            self.empf.befehl_intern("pc_ton", bool(e.get("TonAn")), e.get("TonGeraet", ""),
                                    int(e.get("TonLautstaerke", 50) or 50) / 100.0)
            f.senden_zustand(False)
            if self.sim is not None:
                for c, x in self.sim.nicht_geloggt():      # zu Ende geführt, aber nie eingetragen: auch das ist ein Fehler
                    self.sim.ereignisse.append({"art": "nicht_geloggt", "call": c, "soll": x,
                                                "stoerung": self.sim.stoerungen.get(c, [])})
                self._ueben_ereignisse()
            bilanz = self.sim.bilanz() if self.sim else ""
            self._ueben_protokoll("")
            self._ueben_nummer_zurueck()
            f.qso_leeren()
            f.ueben_anzeige(False)
            f.ueben_tipp("")
            f.text_anhaengen("ÜBUNG beendet: %s. Ab jetzt wird wieder wirklich gesendet. "
                             "Was falsch war, steht im Reiter „Übungslog“." % bilanz, "info")
            log("Übung beendet: %s" % bilanz)

    FREUNDE_VORLAGE = ("# Freunde für die Übung der CW-Konsole\r\n"
                       "# Je Zeile ein Rufzeichen und der Vorname – diese Stationen tauchen in der Übung auf und\r\n"
                       "# grüßen dich mit deinem Namen. Zeilen mit # zählen nicht. Beispiel:\r\n"
                       "# DL1ABC Hans\r\n")

    def _ueben_wahl(self):
        """Stufe der Übung, Gebefehler ja/nein, Störgeräusche ja/nein – aus den Einstellungen."""
        e = self.e
        stufe = str(e.get("UebungStufe", "real") or "real")
        if stufe not in ("leicht", "normal", "real"):
            stufe = "real"
        return stufe, bool(e.get("UebungGebefehler", True)), bool(e.get("UebungStoerung", True))

    def _ueben_freunde(self):
        """Freunde aus der Datei „Freunde.txt“ im Datenordner (je Zeile „RUFZEICHEN Name“). Fehlt sie, wird sie mit
        einer Erklärung angelegt."""
        pfad = os.path.join(cwk_einst.ORDNER, "Freunde.txt")
        try:
            with open(pfad, encoding="utf-8-sig") as f:
                return cwk_simulator.freunde_lesen(f.read())
        except OSError:
            pass
        try:
            os.makedirs(cwk_einst.ORDNER, exist_ok=True)
            with open(pfad, "w", encoding="utf-8", newline="") as f:
                f.write(self.FREUNDE_VORLAGE)
        except OSError:
            pass
        return []

    def _ueben_funk_wahl(self):
        """Übung: läuft der Ton vom Funkgerät im Hintergrund mit, und wie laut (Prozent)?"""
        e = self.e
        try:
            laut = max(10, min(200, int(e.get("UebungFunkLaut", 50) or 50)))
        except (TypeError, ValueError):
            laut = 50
        return bool(e.get("UebungFunk", True)), laut

    def _ueben_funk_da(self):
        """Kommt der Empfang vom Funkgerät (USB Audio CODEC)? Mit der Testquelle gibt es keinen Hintergrund – dort
        liefen sonst die Testaufnahmen unter der Übung mit. Und mit einem Mikrofon des PCs auch nicht: es nähme den
        Lautsprecher wieder auf, das gäbe ein Pfeifen."""
        return bool(self.empf.laeuft) and "codec" in (self.empf.name or "").lower()

    def _ueben_funk(self, an, prozent):
        """Im Übungsfeld wurde „Funkgerät im Hintergrund“ oder seine Lautstärke geändert: merken, sofort anwenden."""
        e = self.e
        e["UebungFunk"], e["UebungFunkLaut"] = bool(an), int(prozent)
        try:
            e.speichern()
        except Exception:
            pass
        if self.ueben:
            self.empf.ueb_funk = int(prozent) / 100.0 if an and self._ueben_funk_da() else 0.0
            log("Übung: Funkgerät im Hintergrund %s" % ("an, %d %%" % int(prozent) if an else "aus"))

    def _ueben_einstellung(self, stufe, gebe, stoer):
        """Im Übungsfeld wurde die Stufe oder ein Häkchen geändert: merken und sofort anwenden."""
        e = self.e
        e["UebungStufe"], e["UebungGebefehler"], e["UebungStoerung"] = stufe, bool(gebe), bool(stoer)
        try:
            e.speichern()
        except Exception:
            pass
        if self.ueben and self.sim is not None:
            self.sim.stufe_setzen(stufe, gebe)
            self.empf.ueb_stoerung = 1 if stoer and stufe != "leicht" else 0
            log("Übung: Stufe %s%s%s" % (stufe, ", mit Gebefehlern" if gebe and stufe != "leicht" else "",
                                         ", mit Störgeräuschen" if stoer and stufe != "leicht" else ""))

    def _contest_reset(self):
        """RESET im Contest: in der Übung gibt auch die gespielte Station auf."""
        self.autoqso_austausch = ""
        if self.ueben and self.sim is not None:
            self._ueben_uhren_aus()
            if self.sim.station is not None:
                self._ueben_protokoll("RESET – QSO mit %s abgebrochen" % self.sim.station.call)
            self.sim.zustand, self.sim.station, self.sim.letzte = None, None, None
            self.sim.ruhe_seit, self.sim.naechstes_cq = 0.0, self.sim.PAUSE_S
            self.f.ueben_tipp("")

    def _ueben_uhren_aus(self):
        for u in self._ueb_uhren:
            u.stop()
        self._ueb_uhren = []
        self.empf.einspiel_leeren()

    def _ueben_spaeter(self, s, fn):
        u = QTimer(self)
        u.setSingleShot(True)

        def los():
            if u in self._ueb_uhren:
                self._ueb_uhren.remove(u)
            fn()
        u.timeout.connect(los)
        self._ueb_uhren.append(u)
        u.start(max(1, int(s * 1000)))

    def _ueben_ton(self, text, wpm, pitch, pegel):
        """Morsezeichen als Ton (12 kHz, 16 Bit) mit kurzer Stille davor.
        Steht in einem Wort die Marke des Simulators („5NN ~047“, „K1~ABC“), kommt es von dort bis zum Wortende
        gestört an: entweder sinkt das Signal in den Schwund, oder eine zweite Station gibt gleichzeitig darauf."""
        import numpy as np
        rate = cwk_empfang.RATE
        marke = cwk_simulator.MARKE

        def ton(t, w=wpm, p=pitch):
            return np.asarray(cwk_morse.ton(cwk_morse.tastung(t), w, pitch=float(p), rate=rate, pegel=1.0), dtype=np.float64)
        if marke not in text:
            t = ton(text)
        else:
            z = self.sim.z if self.sim is not None else __import__("random")
            punkt = 1.2 / max(1.0, float(wpm))
            flanke = int(0.06 * rate)
            stuecke = []
            for i, wort in enumerate(text.split()):
                if i:
                    stuecke.append(np.zeros(int(7 * punkt * rate)))                 # Wortpause
                if marke not in wort:
                    stuecke.append(ton(wort))
                    continue
                vor, nach = wort.split(marke, 1)
                ganz = ton(vor + nach)
                ab = len(ton(vor)) + int(punkt * rate) if vor else 0              # hier beginnt die Störung
                ab = min(ab, len(ganz))
                art = getattr(self, "_ueb_stoerart", None) or ("schwund" if z.random() < 0.65 else "qrm")
                if art == "schwund":
                    # Schwund: das Signal sinkt weg (auf ein Tausendstel) – zu hören und zu lesen ist dort nichts
                    huelle = np.ones(len(ganz))
                    huelle[ab:] = 0.001
                    k = min(flanke, ab)
                    if k:
                        huelle[ab - k:ab] = np.linspace(1.0, 0.001, k)
                    ganz = ganz * huelle
                else:
                    # eine andere Station gibt gleichzeitig darauf: schneller, etwas daneben, gleich laut
                    stoerer = ton("".join(z.choice("ETANIMSDKRW5") for _ in range(12)), wpm + 9, float(pitch) + z.choice((-25, 20, 30)))
                    n = min(len(stoerer), len(ganz) - ab)
                    if n > 0:
                        ganz[ab:ab + n] += stoerer[:n]
                stuecke.append(ganz)
            t = np.concatenate(stuecke)
        return np.concatenate((np.zeros(rate // 10), np.clip(t * pegel, -32000, 32000), np.zeros(rate // 5))).astype("int16")

    UEB_TIPP_PAUSE = 1.5      # Übung: so lange nach dem letzten getippten Zeichen gilt der Durchgang als zu Ende

    def _ueben_tippen(self, neu):
        """Übung, beim Tippen mitsenden: das neu Getippte gleich als Mithörton. Der Durchgang ist zu Ende mit Enter
        oder nach einer Pause – erst dann antwortet der Simulator, auf den ganzen Text."""
        import numpy as np
        f = self.f
        t = self._ueb_tipp
        rate = cwk_empfang.RATE
        if t is None:
            self._ueben_uhren_aus()                   # was gerade läuft oder kommen sollte, wird übertönt
            if getattr(self, "_ueb_starttipp", False):
                self._ueb_starttipp = False
            t = self._ueb_tipp = {"text": "", "n": 0, "wpm": max(5, int(self.e["KeyerWpm"])),
                                  "pitch": float(self.e.get("CwPitch") or f.wasserfall.pitch or 600)}
            self.empf.stumm = True                    # den eigenen Ton liest der Decoder nicht mit
            f.senden_zustand(True)
            f.wasserfall.senden(True)
            f.tx_beginnen(neu, tipp=True)
            self.empf.einspielen(np.zeros(rate // 10, dtype=np.int16))
            t["text"] = neu
        else:
            t["text"] += neu
            f.tx_text_setzen(t["text"])
        self._ueb_tx = t["text"] or " "
        # der Ton des ganzen Textes ist bis auf das neue Ende schon eingespielt – nur das Ende kommt dazu
        # (so stimmen die Abstände zwischen den Zeichen, auch wenn Buchstabe für Buchstabe getippt wird)
        # (mit einer Punktlänge Stille am Ende: so ist die letzte Flanke ganz dabei, auch wenn danach eine Pause folgt)
        ganz = np.asarray(cwk_morse.ton(cwk_morse.tastung(t["text"]) + [(False, 1.0)], t["wpm"], pitch=t["pitch"],
                                        rate=rate, pegel=1.0), dtype=np.float64)
        if len(ganz) > t["n"]:
            self.empf.einspielen(np.clip(ganz[t["n"]:] * 7000.0, -32000, 32000).astype("int16"))
            t["n"] = len(ganz)
        self._ueben_lauf_setzen(t["text"], t["wpm"], 0.1 + t["n"] / float(rate), 0.1)
        self._ueb_tipp_uhr.start(int((self.empf.einspiel_rest() + self.UEB_TIPP_PAUSE) * 1000))
        return True

    def _ueben_tipp_fertig(self):
        """Der getippte Durchgang ist zu Ende: jetzt zählt er wie eine Aussendung mit Enter."""
        t, self._ueb_tipp = self._ueb_tipp, None
        self._ueb_tipp_uhr.stop()
        if t is None or not self.ueben:
            return
        text = " ".join(t["text"].split())
        if not text:                                  # nur Leerzeichen: es ist nichts hinausgegangen
            self._ueb_tx = None
            self._ueb_lauf = None
            self._ueb_lauf_uhr.stop()
            self.empf.stumm = False
            self.f.tx_ende("", "fertig")
            self.f.senden_zustand(False)
            self.f.wasserfall.senden(False)
            return
        self._ueben_protokoll("gesendet (getippt): %s" % text)
        self._ueb_tx = text
        self._ueben_tx_ende(text)

    def _ueben_senden(self, text):
        """Statt zu senden: der eigene Text als Mithörton, danach antwortet der Simulator."""
        f = self.f
        davor, rest = "", 0.0
        if self._ueb_tipp is not None:
            # eine Taste mitten im getippten Durchgang („DK8NG“ getippt, dann F2): beides zusammen ist die Aussendung
            t, self._ueb_tipp = self._ueb_tipp, None
            self._ueb_tipp_uhr.stop()
            davor = " ".join(t["text"].split())
            rest = self.empf.einspiel_rest()
            f.tx_ende(davor, "fertig")
        else:
            self._ueben_uhren_aus()                   # was gerade läuft oder kommen sollte, wird übertönt
        if getattr(self, "_ueb_starttipp", False):
            self._ueb_starttipp = False
        gewollt = text
        text = self.sim.gebefehler(text)              # ab und zu geht es fehlerhaft hinaus (nur wenn eingeschaltet)
        if text != gewollt:
            self._ueben_protokoll("Gebefehler eingebaut: statt „%s“ geht „%s“ hinaus" % (gewollt, text))
            f.gebefehler[text.strip()] = gewollt.strip()
        self._ueben_protokoll("gesendet: %s" % text)
        wpm = max(5, int(self.e["KeyerWpm"]))
        pitch = self.e.get("CwPitch") or f.wasserfall.pitch or 600
        self._ueb_tx = text
        self.empf.stumm = True                        # den eigenen Ton liest der Decoder nicht mit
        f.senden_zustand(True)
        f.wasserfall.senden(True)                     # wie beim echten Senden: die eigenen Zeichen als gelbe Spur
        f.tx_beginnen(text)
        ton = self._ueben_ton(text, wpm, pitch, 7000.0)                    # so laut wie die Stationen, ohne Rauschen
        self.empf.einspielen(ton)
        self._ueben_lauf_setzen(text, wpm, len(ton) / float(cwk_empfang.RATE), 0.1)
        # Ende erst, wenn der Ton sicher durchgelaufen ist (Vorlauf, Nachlauf und etwas Luft für den Takt der Soundkarte)
        ganz = (davor + " " + text).strip()
        self._ueben_spaeter(rest + cwk_morse.dauer_s(text, wpm) + 0.7, lambda t=text, g=ganz: self._ueben_tx_ende(t, g))
        return True

    def _ueben_lauf_setzen(self, text, wpm, dauer_s, vorlauf_s):
        """Übung: die eigene Aussendung läuft als Mithörton. text: was gegeben wird; dauer_s: so viel eigener Ton ist
        insgesamt eingespielt; vorlauf_s: Stille davor."""
        self._ueb_lauf = {"text": text, "wpm": wpm, "dauer": float(dauer_s), "vorlauf": float(vorlauf_s),
                          "ende": dict(cwk_morse.zeichen_zeiten(text, wpm))}
        if not self._ueb_lauf_uhr.isActive():
            self._ueb_lauf_uhr.start()
        self._ueben_fortschritt()

    def _ueben_fortschritt(self):
        """Wie weit ist die eigene Aussendung gegeben? Aus dem Stand des Mithörtons: was eingespielt und schon
        gelaufen ist. Das Fenster zeigt den Text so weit – er baut sich mit dem Geben auf."""
        p = self._ueb_lauf
        if p is None or not self.ueben:
            self._ueb_lauf_uhr.stop()
            return
        gelaufen = p["dauer"] - min(p["dauer"], self.empf.einspiel_rest()) - p["vorlauf"]
        text, ende = p["text"], p["ende"]
        n = 0
        while n < len(text) and ende.get(n, 0.0) <= gelaufen:
            n += 1
        m = n
        if m < len(text) and gelaufen >= 0.0:         # das Zeichen, das gerade läuft (ein Betriebszeichen als Ganzes)
            m = text.index(">", m) + 1 if text[m] == "<" and ">" in text[m:] else m + 1
        self.f.sende_fortschritt(text[:n], text[n:m], text[m:], max(0.0, p["dauer"] - p["vorlauf"] - gelaufen))

    def _ueben_tx_ende(self, text, ganz=None):
        """ganz: was der Simulator gehört hat, wenn es mehr ist als diese Aussendung (davor Getipptes)."""
        if not self.ueben or self._ueb_tx != text:
            return
        self._ueb_tx = None
        self._ueb_lauf = None
        self._ueb_lauf_uhr.stop()
        self.f.tx_ende(text, "fertig")
        self.f.senden_zustand(False)
        self.f.wasserfall.senden(False)
        for z in self._ueb_wertung:                       # Wertung eines QSOs, das mit dieser Aussendung zu Ende ging
            self.f.text_anhaengen(*z)
        self._ueb_wertung = []
        self.empf.stumm = False
        if self.autoqso is not None and self.autoqso.aktiv:
            self.autoqso.tx_fertig(time.monotonic())
        for s, t in self.sim.gesendet(ganz if ganz is not None else text):
            self._ueben_spaeter(s, lambda t=t: self._ueben_station(t))
        self._ueben_ereignisse()
        # kurzer Tipp über dem Eingabefeld (leer: wieder „Senden: F…“) – ein Hinweis ohne Wertung steht genauso da
        self.f.ueben_tipp(self.sim.hinweis or self.sim.info or "", nebenbei=not self.sim.hinweis)
        if self.sim.hinweis:
            self._ueben_protokoll("Tipp: %s" % self.sim.hinweis)
        elif self.sim.info:
            self._ueben_protokoll("Hinweis: %s" % self.sim.info)

    def _ueben_ereignisse(self):
        """Was der Simulator für das Übungslog gesammelt hat (Wertungen, Tipps, verlorene QSOs), in die Datei schreiben."""
        if self.sim is None or not self.sim.ereignisse:
            return
        ereignisse, self.sim.ereignisse = self.sim.ereignisse, []
        try:
            import cwk_uebungslog
            for e in ereignisse:
                e = cwk_uebungslog.schreiben(dict(e, sitzung=getattr(self, "_ueb_sitzung", 0)))
                self.f.ueben_log_zeile(e)                 # auch gleich rechts im Fenster
        except Exception as ex:
            log("Übungslog: %s" % ex)
        if self.uebungslog is not None and self.uebungslog.isVisible():
            self.uebungslog.laden()

    def _ueben_smeter(self):
        """Übung: das S-Meter lebt mit – beim eigenen Geben die Leistung, sonst die Stärke der gespielten Station
        (aus dem Pegel des Übungstons; über die Tastpausen hinweg gehalten wie am Funkgerät)."""
        if not self.ueben:
            return
        if self._ueb_tx:
            self._ueb_pegel = []
            self.f.smeter.setzen({"tx": True, "po": 10.0, "swr": 1.0})
            return
        self._ueb_pegel = (self._ueb_pegel + [float(self.empf.pegel)])[-6:]
        s = (max(self._ueb_pegel) + 20.0) * 3.0                # Ton 7000 ≈ S9+10, 3000 ≈ S7, Rauschen allein: unten
        self.f.smeter.setzen({"s": max(-45.0, min(40.0, s))})

    def _ueben_protokoll(self, zeile):
        """Ablauf der Übung ins Protokoll: erst, was der Decoder seit dem letzten Eintrag gelesen hat, dann die Zeile."""
        gelesen = " ".join("".join(self._ueb_gelesen).split())
        self._ueb_gelesen = []
        if gelesen:
            log("Übung   gelesen: %s" % gelesen)
        if zeile:
            log("Übung   %s" % zeile)

    def _ueben_station(self, text):
        """Eine Station des Simulators gibt: als Ton durch Wasserfall und Decoder (ohne Soundkarte: als Text)."""
        if not self.ueben:
            return
        gestoert = cwk_simulator.MARKE in text
        self._ueben_protokoll("Station gibt: %s%s" % (cwk_simulator.klar(text), "  (gestört ab „~“: %s)" % text if gestoert else ""))
        if getattr(self, "_ueb_starttipp", False):
            self._ueb_starttipp = False                   # eine Station ruft: der Hinweis zum Anfang ist erledigt
            self.f.ueben_tipp("")
        if self.empf.laeuft:
            wpm = self.sim.z.choice((22, 24, 25, 26, 28))
            pitch = float(self.f.wasserfall.pitch or 600)
            self.empf.ueb_pitch = pitch
            wer = self.sim.station or self.sim.letzte
            # (wer auf „QRL?“ antwortet oder nachfragt, ohne im QSO zu sein, ist irgendeine Station – mittelstark)
            pegel = float(getattr(wer, "pegel", 0) or self.sim.z.choice((2500, 4000, 6000)))
            self.empf.einspielen(self._ueben_ton(text, wpm, pitch, pegel))
        else:
            self._rx(" " + cwk_simulator.als_text(text, self.sim.z) + "\n", float(self.f.wasserfall.pitch or 600), None)

    def _ueben_tick(self):
        if not self.ueben or self._ueb_tx or self._ueb_uhren or self.empf.einspiel_rest() > 0:
            return
        if self.autoqso is not None and self.autoqso.aktiv:
            return
        for s, t in self.sim.uhr(1.0):
            self._ueben_spaeter(s, lambda t=t: self._ueben_station(t))
        self._ueben_ereignisse()

    def _ueben_loggen(self, call, austausch):
        ok, meldung = self.sim.loggen(call, austausch)
        self._ueben_ereignisse()
        self._ueben_protokoll("LOG %s – %s" % ("richtig" if ok else "FALSCH", meldung))
        f = self.f
        # im Empfang nur diese eine Zeile: grün „ÜBUNG ✔ K1ABC · CT richtig“ bzw. rot „ÜBUNG ✘ K1ABC falsch“.
        # Sie kommt erst, wenn ausgeredet ist: nach dem eigenen TU bzw. nach dem TU der Station – nicht mitten hinein.
        zeile = ("ÜBUNG ✔ %s" % meldung if ok else "ÜBUNG ✘ %s falsch" % ((call or "").strip().upper() or "–"),
                 "gut" if ok else "schlecht")
        rest = self.empf.einspiel_rest() if self.empf.laeuft else 0.0

        def zeigen():
            if not self.ueben:
                return
            if self._ueb_tx:
                self._ueb_wertung.append(zeile)           # steht nach der eigenen Aussendung da (siehe _ueben_tx_ende)
            else:
                f.text_anhaengen(*zeile)
        if self._ueb_tx:
            self._ueb_wertung.append(zeile)
        elif rest > 0:
            QTimer.singleShot(int((rest + 1.0) * 1000), zeigen)
        else:
            QTimer.singleShot(0, zeigen)                  # F3 loggt und sendet dann das TU: erst das TU, dann die Wertung
        f.statusBar().showMessage("Übung: " + meldung, 12000)                             # das Warum steht unten
        f.qso_leeren()
        self.autoqso_austausch = ""

    def _stop(self):
        if self.autoqso is not None and self.autoqso.aktiv:
            self.autoqso.stop("abgebrochen (STOP)")
        if self.ueben:
            war = self._ueb_tx
            if self._ueb_lauf is not None:
                self._ueben_fortschritt()             # der Stand im Augenblick des Abbruchs: so weit bleibt der Text stehen
            self._ueb_lauf = None
            self._ueb_lauf_uhr.stop()
            self._ueb_tipp = None
            self._ueb_tipp_uhr.stop()
            self._ueben_uhren_aus()
            self._ueb_tx = None
            self.empf.stumm = False
            self.f.senden_zustand(False)
            self.f.wasserfall.senden(False)
            if war:
                self.f.tx_ende(war, "abgebrochen")
            for z in self._ueb_wertung:
                self.f.text_anhaengen(*z)
            self._ueb_wertung = []
            self.f.statusBar().showMessage("Übung: abgebrochen.", 4000)
            return
        self.rig.stop()
        if self.such.zustand in ("sprung", "hoeren", "pruefen"):      # STOP/Esc hält auch einen laufenden Suchlauf an
            self.such.stop("Suchlauf gestoppt.")
            return
        self.f.statusBar().showMessage("Senden abgebrochen.", 4000)

    def _gespraech(self, hz):
        """Klick auf eine andere Spur: deren Mitschrift sofort zeigen. Bleibt nur nahe der Stelle, wo der
        Empfangsbalken schon steht: keine neue Ansicht, nur eine neue Zeile."""
        if not self.f.k_mehr.isChecked() or abs(hz - self.f.wasserfall.pitch) <= 25:
            self.f.text_anhaengen("\n", "rx")
            return
        call = None
        mz = self.f.mz or {}
        k = min(mz.get("kanaele", []), key=lambda k: abs(k["f"] - hz), default=None)
        if k is not None and abs(k["f"] - hz) <= 25:
            call = k.get("call")
            hz = k["f"]
        self.f.gespraech_zeigen(self.mitschrift.gespraech(hz), hz, call)

    def _pitch(self, hz):
        # Klick in den Wasserfall: mit CAT das Funkgerät so abstimmen, dass die Station auf dem CW-Pitch liegt
        mitte = self.e.get("CwPitch", 600)
        self._gespraech(hz)
        if (self.rig_ok and self.hz and self.e.get("KlickAbstimmen", True) and mitte
                and self.art in ("CW", "CW-R") and abs(hz - mitte) >= 10):
            d = (hz - mitte) * cwk_seite.faktor(self.art)
            neu = int(round(self.hz + d))
            self.empf.befehl_intern("tempo_mitgeben", float(hz), float(mitte))
            self.rig.abstimmen(neu)
            self.f.wasserfall.pitch = float(mitte)
            QTimer.singleShot(300, lambda: self.empf.befehl("pitch_setzen", float(mitte), True, False))
            self.f.statusBar().showMessage("Funkgerät wird abgestimmt: %+d Hz – die Station kommt auf %d Hz." % (d, mitte), 6000)
            return
        self.empf.befehl_intern("tempo_mitgeben", float(hz), float(hz))
        self.empf.befehl("pitch_setzen", float(hz), True)
        self.f.wasserfall.pitch = float(hz)
        self.f.statusBar().showMessage("Pitch %d Hz gewählt – AFC folgt diesem Signal (REACQUIRE sucht wieder selbst)." % hz, 6000)

    def _afc(self, an):
        self.empf.befehl("afc_setzen", an)
        self._merken("AfcAn", bool(an))

    def _auto(self, an):
        self.empf.befehl("auto_setzen", an)
        self._merken("AutoTempo", bool(an))
        self.f.statusBar().showMessage("Tempo automatisch" if an else "Tempo fest – der Decoder lernt nicht mehr nach.", 5000)


    def _loggen(self, felder):
        e = self.e
        pfad = e["LogDatei"] or cwk_einst.log_vorgabe()
        hz = int(self.hz) if self.rig_ok and self.hz and not self.ueben else 0      # Band und Frequenz vom Funkgerät
        rec = cwk_log.neuer_eintrag(felder.get("CALL", ""), hz, felder.get("RST_SENT"), felder.get("RST_RCVD"),
                                    felder.get("NAME"), felder.get("QTH"), e["MeinRufzeichen"], e["MeinLocator"])
        d = cwk_log.QsoDialog(rec, pfad, False, self.f)
        if d.exec_() != d.Accepted:
            return
        rec = d.werte()
        if not rec.get("CALL"):
            return
        if cwk_log.schon_im_log(pfad, rec) and QMessageBox.question(
                self.f, "Schon im Logbuch", "%s steht am %s auf %s schon im Logbuch.\n\nTrotzdem noch einmal eintragen?"
                % (rec["CALL"], rec.get("QSO_DATE", ""), rec.get("BAND", "") or "?"),
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        try:
            cwk_log.adif_schreiben(pfad, rec)
        except OSError as ex:
            QMessageBox.warning(self.f, "Loggen", "Konnte nicht ins Log schreiben:\n%s" % ex)
            return
        log("QSO geloggt: %s %s" % (rec["CALL"], rec.get("BAND", "")))
        if getattr(self, "dienste", None) is not None:
            self.dienste.log_geaendert.emit()
        self.f.text_anhaengen("✔ Logbuch: %s · %s · RST %s/%s" % (rec["CALL"], rec.get("BAND", "") or "–",
                                                               rec.get("RST_SENT", ""), rec.get("RST_RCVD", "")), "info")
        self.f.statusBar().showMessage("QSO mit %s ins Logbuch eingetragen (%s)." % (rec["CALL"], pfad), 8000)

    # ---------- SEMI-QSO ----------
    def _autoqso_druck(self):
        jetzt = time.monotonic()
        a = self.autoqso
        if a is not None and a.aktiv:
            a.weiter(jetzt, call=self.f.f_call.text().strip().upper() or None)
            return
        if not self.rig_ok:
            self.f.statusBar().showMessage("SEMI-QSO: Funkgerät nicht verbunden.", 8000)
            return
        ok, grund = cwk_bandplan.sendeerlaubnis(self.hz, self.e.get("Lizenzklasse", "N"))
        if not ok:
            self.f.statusBar().showMessage("SEMI-QSO startet nicht – SENDESPERRE: " + grund, 20000)
            return
        bk = cwk_auto.baukasten(self.e)
        self.autoqso_austausch = ""
        self.autoqso = cwk_auto.AutoQso(bk, self.f.werte, self._autoqso_aktion, contest=bk["betrieb"] == "contest")
        self.f.auto_anzeige("SEMI: startet …", True)
        self.autoqso.start(self.f.f_call.text().strip().upper(), jetzt)

    def _autoqso_tick(self):
        if self.autoqso is not None and self.autoqso.aktiv:
            self.autoqso.tick(time.monotonic())
        self._rapport_tick()

    def _rapport_tick(self):
        """Betrieb QSO von Hand: sind die Rapporte ausgetauscht und bestätigt, kommt das QSO von selbst ins Logbuch.
        Nicht in der Übung, nicht im Contest (dort loggt der Contest-Ablauf) und nicht, solange SEMI-QSO führt."""
        an = (bool(self.e.get("RapportLog", True)) and not self.ueben
              and getattr(self.f, "auto_betrieb", "qso") != "contest"
              and not (self.autoqso is not None and self.autoqso.aktiv))
        self.rapport.call_setzen(self.f.f_call.text() if an else "", time.monotonic())
        fertig = self.rapport.tick(time.monotonic())
        if fertig:
            self._rapport_loggen(*fertig)

    def _rapport_loggen(self, call, gegeben, bekommen):
        f, e = self.f, self.e
        if f.f_call.text().strip().upper() != call:
            return
        f.f_rst_s.setText(gegeben)
        f.f_rst_r.setText(bekommen)
        pfad = e["LogDatei"] or cwk_einst.log_vorgabe()
        rec = cwk_log.neuer_eintrag(call, self.hz or 0, gegeben, bekommen, f.f_name.text(), f.f_qth.text(),
                                    e["MeinRufzeichen"], e["MeinLocator"])
        if cwk_log.schon_im_log(pfad, rec):
            f.statusBar().showMessage("Rapporte mit %s ausgetauscht – steht heute auf %s schon im Logbuch, nicht noch einmal "
                                      "eingetragen." % (call, rec.get("BAND", "") or "diesem Band"), 12000)
            return
        try:
            cwk_log.adif_schreiben(pfad, rec)
        except OSError as ex:
            f.statusBar().showMessage("Konnte nicht ins Log schreiben: %s" % ex, 20000)
            return
        log("QSO geloggt (Rapporte ausgetauscht): %s %s, RST %s/%s" % (call, rec.get("BAND", ""), gegeben, bekommen))
        if getattr(self, "dienste", None) is not None:
            self.dienste.log_geaendert.emit()
        f.text_anhaengen("✔ Logbuch: %s · %s · RST %s/%s · von selbst nach dem Rapport" % (
            call, rec.get("BAND", "") or "–", gegeben, bekommen), "info")
        f.statusBar().showMessage("QSO mit %s von selbst ins Logbuch eingetragen: Rapport gegeben %s, bekommen %s."
                                  % (call, gegeben, bekommen), 15000)

    def _autoqso_art(self, betrieb, sprache):
        bk = cwk_auto.baukasten(self.e)
        vorher = bk.get("sprache", "de")
        bk["betrieb"], bk["sprache"] = betrieb, sprache
        self.e["Baukasten"] = bk
        self.e.speichern()
        self.f.auto_anzeige(betrieb=betrieb, sprache=sprache, nr=bk["nr"])
        if sprache != vorher and self.autoqso is not None and self.autoqso.aktiv:
            self.autoqso.sprache_neu(sprache)          # wirkt sofort, auch im laufenden QSO
        if sprache != vorher and betrieb != "contest":
            # Knopf TEXTE: zeigen, was SEMI-QSO jetzt gibt – sonst sieht man es erst, wenn gesendet wird
            werte = self.f.werte()
            self.f.text_anhaengen("SEMI-QSO gibt jetzt %s. Rapport: %s · Verabschiedung: %s" % (
                "englische Texte" if sprache == "en" else "deutsche Texte",
                cwk_auto.text(bk, "rapport", werte), cwk_auto.text(bk, "abschied", werte)), "info")

    def _autoqso_aktion(self, name, *w):
        f = self.f
        if name == "senden":
            self._autoqso_sendet = True
            try:
                self._senden(w[0])
            finally:
                self._autoqso_sendet = False
        elif name == "status":
            if w[0]:
                f.statusBar().showMessage(w[0], 15000)
            if len(w) > 1 and w[1]:
                f.auto_anzeige(w[1])
        elif name == "call":
            if w[0]:
                f.call_uebernehmen(w[0])
                if self.autoqso is not None and self.autoqso.contest and self._dupe(w[0]):
                    f.statusBar().showMessage("%s ist schon im Log (DUPE) – Enter: trotzdem arbeiten, STOP: nicht." % w[0], 15000)
                    f.auto_anzeige("DUPE %s – ⏎ trotzdem" % w[0])
            else:
                f.f_call.clear()
        elif name == "rst_r":
            f.f_rst_r.setText(w[0])
        elif name == "name" and not f.f_name.text().strip():
            f.f_name.setText(w[0])
        elif name == "qth" and not f.f_qth.text().strip():
            f.f_qth.setText(w[0])
        elif name == "austausch":
            self.autoqso_austausch = w[0]
            f.statusBar().showMessage("Austausch von %s: %s %s" % (f.f_call.text(), f.f_rst_r.text(), w[0]), 15000)
        elif name == "nummer":
            bk = cwk_auto.baukasten(self.e)
            bk["nr"] = int(w[0])
            bk["nr_zeit"] = time.time()
            self.e["Baukasten"] = bk
            self.e.speichern()
            f.auto_anzeige(nr=bk["nr"])
        elif name == "loggen":
            self._autoqso_loggen(bool(w[0]))
        elif name == "fertig":
            f.auto_anzeige(None, False)
            f.statusBar().showMessage("SEMI-QSO: %s" % w[0], 20000)
            f.text_anhaengen("SEMI-QSO: %s" % w[0], "info")
            log("SEMI-QSO: %s" % w[0])

    def _dupe(self, call):
        """Im laufenden Contest schon gearbeitet (gleiches Band)? Rückgabe: früherer Logeintrag oder None."""
        if self.ueben:
            return {"TIME_ON": "", "STX": "–"} if self.sim.schon_gearbeitet(call) else None
        pfad = self.e["LogDatei"] or cwk_einst.log_vorgabe()
        rec = cwk_log.neuer_eintrag(call, self.hz or 0, "", "", "", "", self.e["MeinRufzeichen"], self.e["MeinLocator"])
        return cwk_log.contest_dupe(pfad, call, rec.get("BAND", ""), contest_id=cwk_contest.aktiv())

    def _gearbeitet(self, call):
        """Alle QSOs mit diesem Rufzeichen aus der Log-Datei (für die Tafel GEGENSTATION). Die Datei wird nur neu
        gelesen, wenn sie sich geändert hat. In der Übung: nichts (die Übung führt ihr eigenes Log)."""
        if self.ueben or not call:
            return []
        return list(self._gearb_index_holen().get(call.upper(), []))

    def _gearb_index_holen(self):
        """Rufzeichen → QSOs aus der Log-Datei; neu gelesen nur, wenn sich die Datei geändert hat."""
        pfad = self.e["LogDatei"] or cwk_einst.log_vorgabe()
        try:
            st = os.stat(pfad)
        except OSError:
            return {}
        stand = (pfad, st.st_size, st.st_mtime)
        if getattr(self, "_gearb_stand", None) != stand:
            index = {}
            for q in cwk_log.adif_lesen(pfad):
                index.setdefault((q.get("CALL") or "").upper(), []).append(q)
            self._gearb_index, self._gearb_stand = index, stand
            self._gearb_calls = frozenset(c for c in index if c)
        return self._gearb_index

    def _log_rufzeichen(self):
        """Für den Rufzeichen-Abgleich: alle Rufzeichen im Logbuch (in der Übung keine)."""
        if self.ueben:
            return frozenset()
        self._gearb_index_holen()
        return getattr(self, "_gearb_calls", frozenset())

    def _rbn_stationen(self):
        """Für den Rufzeichen-Abgleich: was das RBN gerade meldet – [(Rufzeichen, Zahl der Skimmer, kHz, Zeit)].
        In der Übung nichts: dort ruft der Simulator, nicht das Band."""
        if self.ueben or self.karte is None:
            return []
        return [(g["call"], len(g.get("spotter") or ()), g["khz"], g["t"]) for g in list(self.karte.rbn_st.values())]

    def _contest_loggen(self, austausch):
        """Contest-Reihe, Knopf „LOG“: QSO mit dem empfangenen Austausch eintragen, Nummer weiterzählen."""
        f = self.f
        if not f.f_call.text().strip():
            f.statusBar().showMessage("Feld CALL ist leer – nichts zu loggen.", 8000)
            return
        a = (austausch or "").strip().upper()
        for vorn in ("5NN", "599"):
            if a.startswith(vorn) and len(a) > 3:
                a = a[3:].strip()                      # „5NN CT“ → CT
        # Kurzziffern auflösen: „TT7“ → 007; bei Stationen, die eine Nummer geben, auch „TTN“ → 009 (bei USA, Kanada
        # und Mexiko bleibt „TN“ der Staat Tennessee)
        wert = cwk_text.austausch_wert(a, True, f._contest_art(f.f_call.text())) if a else None
        if wert and wert.isdigit():
            a = wert
        self.autoqso_austausch = a
        self._autoqso_loggen(True)
        bk = cwk_auto.baukasten(self.e)
        bk["nr"] = int(bk.get("nr", 1)) + 1
        bk["nr_zeit"] = time.time()
        self.e["Baukasten"] = bk
        self.e.speichern()
        f.auto_anzeige(nr=bk["nr"])
        f.contest_nach_log()

    def _autoqso_loggen(self, contest):
        """Nach der Verabschiedung (bzw. im Contest nach TU) direkt ins Logbuch – ohne Fenster."""
        f, e = self.f, self.e
        call = f.f_call.text().strip().upper()
        if not call:
            return
        if self.ueben:
            self._ueben_loggen(call, self.autoqso_austausch)     # Übung: nichts ins Logbuch
            return
        pfad = e["LogDatei"] or cwk_einst.log_vorgabe()
        rec = cwk_log.neuer_eintrag(call, self.hz or 0, "599" if contest else f.f_rst_s.text(), f.f_rst_r.text(),
                                    "" if contest else f.f_name.text(), "" if contest else f.f_qth.text(),
                                    e["MeinRufzeichen"], e["MeinLocator"])
        if contest:
            bk = cwk_auto.baukasten(e)
            rec["CONTEST_ID"] = cwk_contest.aktiv()
            if cwk_contest.sendet_nummer():
                rec["STX"] = str(int(bk["nr"]))
            else:                                        # Zone statt Nummer (9A DX, IARU, CQ WW)
                rec["STX_STRING"] = cwk_contest.gebe_text(None, "", e["MeinRufzeichen"])
            art = f._contest_art(call)
            if self.autoqso_austausch.isdigit() and art in (None, "nummer"):
                rec["SRX"] = str(int(self.autoqso_austausch))
            elif self.autoqso_austausch:
                rec["SRX_STRING"] = self.autoqso_austausch
            if self._dupe(call):
                rec["COMMENT"] = "DUPE"
        try:
            cwk_log.adif_schreiben(pfad, rec)
        except OSError as ex:
            f.statusBar().showMessage("Konnte nicht ins Log schreiben: %s" % ex, 20000)
            return
        log("QSO geloggt (SEMI-QSO): %s %s" % (call, rec.get("BAND", "")))
        if getattr(self, "dienste", None) is not None:
            self.dienste.log_geaendert.emit()
        f.text_anhaengen("✔ Logbuch: %s · %s · RST %s/%s%s" % (
            call, rec.get("BAND", "") or "–", rec.get("RST_SENT", ""), rec.get("RST_RCVD", ""),
            (" · Nr %s/%s" % (rec.get("STX") or rec.get("STX_STRING", ""), rec.get("SRX") or rec.get("SRX_STRING") or "–"))
            if contest else ""), "info")
        f.qso_leeren()
        self.autoqso_austausch = ""

    def _einstellungen(self):
        alt = dict(self.e.m)
        reiter, self.f.einst_reiter = getattr(self.f, "einst_reiter", None), None
        d = cwk_einst.EinstellungenDialog(self.e, self.f, [g for g in cwk_empfang.alle_geraete()],
                                          cwk_empfang.com_ports(), reiter=reiter)
        if d.exec_() != d.Accepted:
            return
        e = self.e
        if e.get("EigeneTexte") != alt.get("EigeneTexte") or e.get("Baukasten") != alt.get("Baukasten"):
            self.f._bausteine_knoepfe()               # rosa Knöpfe neu beschriften, Contest-Tasten zeigen die neuen Texte
        if any(e.get(k) != alt.get(k) for k in ("Verbindung", "Funkgeraet", "ComPort", "Baud", "CivAdresse",
                                                  "RigctldAdresse", "Tastung", "TastFrequenzKhz")):
            self.rig.starten(e.m)
        else:
            if e["BreakIn"] != alt.get("BreakIn"):
                self.rig.breakin(e["BreakIn"])
            if e["KeyerWpm"] != alt.get("KeyerWpm"):
                self.rig.keyer(e["KeyerWpm"])
                self.f.keyer_setzen(e["KeyerWpm"])
        if e["Schrift"] != alt.get("Schrift"):
            self.f._schrift_setzen()
            self.f._zeichnen()
        if e.get("Sprache", "de") != alt.get("Sprache", "de") or e.get("Thema", "hell") != alt.get("Thema", "hell"):
            # Sprache und Farben werden beim Bau der Fenster gesetzt: gleich neu starten
            self.f.text_anhaengen("Sprache / Farbschema geändert – die CW-Konsole startet neu …", "info")
            log("Neustart nach Änderung von Sprache oder Farbschema")
            QTimer.singleShot(400, self.neu_starten)
        self.f.station.setText("%s · %s" % (e["MeinRufzeichen"] or "–", e["MeinLocator"] or "–"))
        self.f.setWindowTitle("CW-Konsole %s – %s" % (VERSION, e["MeinRufzeichen"]))
        if getattr(self, "dienste", None) is not None:
            self.dienste.einstellungen_neu()            # Rufzeichen oder Log-Datei können sich geändert haben
        self.empf.befehl("bereiche_setzen", e["AfcVon"], e["AfcBis"], e["WpmMin"], e["WpmMax"])
        self.empf.befehl("streng_setzen", bool(e.get("FestStreng", False)))
        self.empf.befehl_intern("mehrfach_bereich", e["WpmMin"], e["WpmMax"])
        self.empf.befehl_intern("mehrfach_mein", e["MeinRufzeichen"])
        self.such.mein = (e["MeinRufzeichen"] or "").upper()
        if int(e.get("MehrfachMax", 6)) != int(alt.get("MehrfachMax", 6) or 6):
            self.empf.befehl_intern("mehrfach_max", int(e["MehrfachMax"]))
            self._drossel_gemeldet = False
        if bool(e.get("Mehrfach", True)) != bool(alt.get("Mehrfach", True)):
            self.f.k_mehr.setChecked(bool(e["Mehrfach"]))
        self.empf.befehl("mitte_setzen", e.get("CwPitch", 600))
        self.f.wasserfall.afc_von, self.f.wasserfall.afc_bis = e["AfcVon"], e["AfcBis"]
        self.f.wasserfall.mitte = e.get("CwPitch", 600)
        self.f.wasserfall.ausrichtung_setzen(e.get("Wasserfall", "waagerecht") == "waagerecht")
        self.f.wasserfall.bereich_automatisch(e.get("WasserfallFilter", True))
        self.f.wasserfall.schaerfe_setzen(e.get("WasserfallScharf", True))
        self.f.wasserfall.spur_zeigen(e.get("DecoderSpur", True))
        bk = cwk_auto.baukasten(e)
        cwk_contest.setzen(bk.get("contest_id"), bk.get("contest_frei", ""))
        self.f.auto_anzeige(betrieb=bk["betrieb"], sprache=bk["sprache"], nr=bk["nr"])
        self.f.baender_einrichten()                 # Funkgerät oder Lizenzklasse geändert
        if e.get("QrzBenutzer") != alt.get("QrzBenutzer") or e.get("QrzPasswort") != alt.get("QrzPasswort"):
            self.f.qrz.zugang_neu()
        if e["Decoder"] != alt.get("Decoder"):
            self.empf.befehl("modus_setzen", e["Decoder"])
        if bool(e.get("Sparbetrieb", False)) != bool(alt.get("Sparbetrieb", False)):
            self._sparbetrieb(bool(e.get("Sparbetrieb", False)), wechsel=True)
        if _mitleser(e) != _mitleser(alt):
            self.empf.befehl_intern("mitleser_setzen", _mitleser(e))
        if bool(e.get("UnsicherPunkt")) != bool(alt.get("UnsicherPunkt")):
            self.empf.befehl("unsicher_setzen", bool(e.get("UnsicherPunkt")))
        if e["Soundkarte"] != alt.get("Soundkarte"):
            self.empf.starten(e["Soundkarte"])
            self._nach_start()
        else:
            self._auto_mitschnitt()
            if e.get("TonGeraet", "") != alt.get("TonGeraet", "") and e.get("TonAn"):
                self.empf.befehl_intern("pc_ton", False)
                self.empf.befehl_intern("pc_ton", True, e.get("TonGeraet", ""), int(e.get("TonLautstaerke", 50)) / 100.0)

    def _sparbetrieb(self, an, wechsel=False):
        """Sparbetrieb für ältere Rechner: Wasserfall und Band-Spektrum seltener zeichnen. Beim Ein- und Ausschalten
        (wechsel) außerdem Mehrfach-Decoder, DeepCW und 3D abstellen bzw. den Stand von vorher wiederherstellen."""
        abstand = 0.1 if an else 0.0
        self.f.wasserfall.bild_abstand = abstand
        self.f.wasserfall.grund_jede = 4 if an else 1
        self.f.panorama.bild_abstand = abstand
        if not wechsel:
            return
        e = self.e
        if an:
            e["SparVorher"] = {"Mehrfach": bool(e.get("Mehrfach", True)), "Decoder": e["Decoder"],
                               "Wasserfall3D": bool(e.get("Wasserfall3D", False))}
            ziel = {"Mehrfach": False, "Decoder": "eigen", "Wasserfall3D": False}
        else:
            ziel = e.get("SparVorher") or {}
            e["SparVorher"] = None
        if "Mehrfach" in ziel and self.f.k_mehr.isChecked() != bool(ziel["Mehrfach"]):
            self.f.k_mehr.setChecked(bool(ziel["Mehrfach"]))       # schaltet auch den Decoder und merkt es sich
        if ziel.get("Decoder") in ("auto", "eigen", "deepcw") and ziel["Decoder"] != e["Decoder"]:
            e["Decoder"] = ziel["Decoder"]
            self.empf.befehl("modus_setzen", e["Decoder"])
        if "Wasserfall3D" in ziel and bool(ziel["Wasserfall3D"]) != bool(self.f.ansicht_3d):
            self.f.ansicht_setzen(bool(ziel["Wasserfall3D"]))
        e.speichern()
        log("Sparbetrieb %s" % ("ein" if an else "aus"))
        self.f.statusBar().showMessage("Sparbetrieb ein: Wasserfall wird seltener gezeichnet, Mehrfach-Decoder, DeepCW und 3D aus."
                                       if an else "Sparbetrieb aus: Einstellungen wie vorher.", 6000)

    # ---------- Fenster ----------
    def _fenster_laden(self):
        # Aus DX Expedition gestartet: das Fenster nimmt dessen Platz ein (CWK_DX_GEO = "x,y,b,h" oder "max")
        dx = os.environ.get("CWK_DX_GEO", "")
        if os.environ.get("CWK_DX") and dx:
            if dx == "max":
                self.f.setWindowState(self.f.windowState() | Qt.WindowMaximized)
                return
            try:
                x, y, b, h = [int(v) for v in dx.split(",")]
                self.f.setGeometry(x, y, max(900, b), max(600, h))
                return
            except ValueError:
                pass
        g = self.e.get("Fenster")
        if isinstance(g, list) and len(g) == 4:
            self.f.setGeometry(*g)

    def neu_starten(self):
        """Beenden wie mit dem Kreuz und gleich wieder starten – erst wenn Funkgerät und Soundkarte frei sind."""
        self._neustart = True
        self.f.close()

    def _neu_aufrufen(self):
        """Die CW-Konsole neu starten: dasselbe Python, dasselbe Startskript, derselbe Ordner."""
        skript = os.path.abspath(sys.argv[0]) if sys.argv and sys.argv[0] else os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "CW-Konsole.pyw")
        flags = 0
        if os.name == "nt":
            flags = getattr(subprocess, "DETACHED_PROCESS", 0x8) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x200)
        try:
            subprocess.Popen([sys.executable, skript] + sys.argv[1:], cwd=os.path.dirname(skript), close_fds=True,
                             creationflags=flags)
            log("Neustart: %s %s" % (sys.executable, skript))
        except Exception as ex:
            log("Neustart fehlgeschlagen: %s" % ex)

    def _schliessen(self):
        g = self.f.geometry()
        if not os.environ.get("CWK_DX"):                    # aus DX Expedition gestartet: dessen Fensterplatz nicht merken
            self.e["Fenster"] = [g.x(), g.y(), g.width(), g.height()]
        self.e.speichern()
        if self.decoder.deep is not None and hasattr(self.decoder.deep, "beenden"):
            self.decoder.deep.beenden()
        # Funkgerät und Soundkarte im Hintergrund schließen: Hängt ein Treiber (USB-Verbindung gestört), würde das
        # Schließen sonst ewig warten und das Fenster ließe sich nur noch mit dem Task-Manager beenden.
        def aufraeumen():
            for teil in (self.rig.beenden, self.empf.stoppen):
                try:
                    teil()
                except Exception:
                    pass
        t = threading.Thread(target=aufraeumen, daemon=True)
        t.start()
        t.join(4.0)
        neu = getattr(self, "_neustart", False)
        if t.is_alive():
            log("CW-Konsole beendet (Funkgerät oder Soundkarte reagierte nicht – Programm hart beendet)")
            if neu:
                self._neu_aufrufen()
            os._exit(0)
        log("CW-Konsole beendet")
        if neu:
            self._neu_aufrufen()


def main():
    app = cwk_haupt.app_vorbereiten(sys.argv)
    try:
        a = Anwendung(app)
    except Exception:
        t = traceback.format_exc()
        log("Startfehler: " + t)
        QMessageBox.critical(None, "CW-Konsole", "Die CW-Konsole konnte nicht starten:\n\n" + t[-1500:])
        return 1
    app._anwendung = a
    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())
