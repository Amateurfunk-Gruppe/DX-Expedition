# -*- coding: utf-8 -*-
"""Warteliste, Wait & Pounce und AutoCall (Menü Werkzeuge; Wait & Pounce und AutoCall auch im Kasten „Automatik“).

Warteliste – wenn mehrere rufen:
* Wer dich während eines QSOs ruft (mit Locator, ohne oder mit Rapport), kommt auf die Warteliste.
  Wer länger als 120 s nicht mehr ruft, fliegt wieder heraus.
* Der jetzige Partner bekommt sein RR73 (QSO ins Logbuch), der Nächste seinen Rapport in meiner Periode danach –
  ohne Wartezeit dazwischen. Wiederholt der bisherige Partner seinen Rapport, weil er das RR73 nicht gehört hat,
  bekommt er es noch einmal, auch wenn schon der Nächste dran ist (dxm_qso._rapport_nach_log).
* Auf Wunsch (Werkzeuge → „Warteliste: Doppel-Nachricht“, Vorgabe aus) geht statt des RR73 die Doppel-Nachricht der
  DXpeditionen raus: „PY2DPM RR73; PU2SWX <DN9REH> -08“ – RR73 und der Rapport an den Nächsten in einer Periode.
  Nicht jede Gegenstation wertet sie aus: Viele Programme tun das nur im Hound-Betrieb, dann wiederholt die Station
  ihren Rapport, als wäre kein RR73 gekommen. Deshalb ist sie in der Vorgabe aus.
  Sie geht nur mit normalen Rufzeichen ohne „/“ auf beiden Seiten; sonst normales RR73 und danach der Nächste.
* Wer wartet, kommt nach jedem beendeten QSO an die Reihe – auch mit „Tx nach 73 deaktivieren“. Tx bleibt dann
  nur für ihn an: Ist er nicht mehr da, geht Tx aus, ein CQ beginnt so nicht (dxm_qso._qso_ende).
* Gibt das Programm ein QSO auf, weil keine Antwort kommt (Einstellung „QSO aufgeben“), ist der Nächste von der
  Warteliste sofort an der Reihe – statt Tx aus.
* Nur, wenn „Antwort auf CQ“ nicht auf „keine“ steht – also wenn du selbst CQ rufst.

Wait & Pounce (Vorbild: Programm von F5UKW):
* DX-Rufzeichen eintragen, Werkzeuge → „Wait & Pounce“ (oder der Haken im Kasten „Automatik“) scharf schalten.
  Ruft die Station CQ oder beendet sie
  ein QSO (RR73/73), übernimmt das Programm sie wie mit Doppelklick und ruft sie in der richtigen Periode an.
* Antwortet sie nicht, hört das Programm nach der eingestellten Zeit auf und wartet auf das nächste CQ –
  höchstens so viele Anläufe wie eingestellt. Steht das QSO im Logbuch, ist Wait & Pounce fertig.
* Der Tx-Wächter gilt weiter: jeder Anlauf zählt als eigener Sendebeginn.

AutoCall (Werkzeuge → „AutoCall“ oder der Haken im Kasten „Automatik“):
* Eingeschaltet ruft das Programm von selbst Stationen an, die CQ rufen – eine nach der anderen, ohne Bedienung.
  Übernommen wird wie mit Doppelklick; den Rest des QSOs erledigt Auto-Seq, geloggt wird ohne Rückfrage.
* AutoCall arbeitet, solange Tx aus ist – und zwischen den eigenen CQ-Rufen: Läuft nur das eigene CQ (niemand
  hat darauf geantwortet, niemand steht auf der Warteliste), wird ein CQ-Rufer angerufen; danach geht das eigene
  CQ auf seiner Sendefrequenz weiter. Wer auf das eigene CQ antwortet, geht vor. Läuft ein QSO, wartet AutoCall.
* Wer mich ruft, geht vor: Ruft mich eine Station, während Tx aus ist oder AutoCall eine andere erst anruft (noch
  ohne Antwort), bekommt sie die Antwort – Rapport auf ihren Anruf, R + Rapport auf ihren Rapport. Das gilt auch
  für die späte Antwort einer Station, die AutoCall schon aufgegeben hat. Nicht beantwortet wird, wer in dieser
  Sitzung schon gearbeitet ist.
* Nicht angerufen wird: wer auf diesem Band schon im Logbuch steht (abschaltbar für Conteste, siehe unten), wer
  in dieser Sitzung schon gearbeitet wurde, wer vor Kurzem nicht geantwortet hat (Pause einstellbar), gesperrte
  „CQ DX“ aus dem eigenen Kontinent und gerichtete CQ, die einem nicht gelten („CQ NA“, „CQ JA“).
* Einstellbar: Filter (alle, nur neue Länder, nur andere Kontinente), Auswahl bei mehreren (stärkster, weitester,
  schwächster, erster), Mindest-Signal, Anrufe je Station, Pause nach erfolglosem Anruf, Laufzeit.
* Contest: Stationen aus dem Logbuch werden wieder angerufen. Als gearbeitet gilt nur, wer seit dem eingetragenen
  Contest-Beginn im Logbuch steht – der wird nicht noch einmal angerufen (auch nach einem Neustart).
* Aus geht AutoCall durch den Menüpunkt, den Haken im Kasten „Automatik“, einen Klick auf das Feld in der
  Statusleiste, „Tx anhalten“, das
  Ausschalten von „Tx aktivieren“, den SWR-Wächter, den Tx-Wächter und nach der eingestellten Laufzeit.
  Der Tx-Wächter zählt bei jedem neuen Anruf von vorn. Nach dem Programmstart ist AutoCall immer aus.
"""
import time

from PyQt5.QtCore import QDateTime, QObject, QTimer, Qt
from PyQt5.QtWidgets import (QAction, QCheckBox, QComboBox, QDateTimeEdit, QDialog, QDialogButtonBox, QFormLayout,
                             QLabel)

import dxm_cty
import dxm_modi
import dxm_zeit
from widgets.displaytext import ZEIT

WARTEN_S = 120                 # so lange bleibt ein Anrufer auf der Liste, ohne nochmal zu rufen. Ein QSO dauert
                               # 75 bis 105 s – mit 90 s fiel heraus, wer gleich zu dessen Beginn gerufen hatte
POUNCE_MINUTEN = (1, 2, 3, 5, 10)
POUNCE_VERSUCHE = (1, 2, 3, 5, 10)

# ---------- AutoCall ----------
AUTO_FILTER = (("alle", "alle CQ-Rufer"), ("land", "nur neue Länder auf diesem Band"), ("kont", "nur andere Kontinente"))
AUTO_WAHL = (("stark", "den Stärksten"), ("weit", "den Weitesten"), ("schwach", "den Schwächsten"), ("erster", "den Ersten"))
AUTO_SNR = (-99, -20, -15, -10)         # Mindest-Signal in dB (-99: alle)
AUTO_RUFE = (1, 2, 3, 5)                # Anrufe je Station
AUTO_PAUSE = (5, 10, 30, 60)            # Minuten Pause nach erfolglosem Anruf
AUTO_DAUER = (0, 15, 30, 60, 120, 240)  # Laufzeit in Minuten (0: ohne Ende)
AUTO_KURZ = 120                         # s Pause, wenn der Anruf vorzeitig endete (Station besetzt, von Hand übernommen)
AUTO_BIS = 1.5                          # s: so lange wartet „weitester/schwächster“ auf die letzten Dekodierungen
AUTO_SPAET = 2.5                        # s: später beginnt in der Periode kein neuer Anruf mehr (bei 15-s-Perioden)
AUTO_OHNE = ("JS8", "WSPR", "FST4W") + tuple(dxm_modi.FREI)    # kein CQ/QSO-Ablauf, den AutoCall führen kann
# Zusatz hinter CQ, der eine Aktivität nennt und jedem gilt (alles andere mit 1–2 Buchstaben gilt als Land)
CQ_ALLGEMEIN = {"TEST", "RU", "WW", "FD", "WPX", "POTA", "SOTA", "WWFF", "IOTA", "BOTA", "COTA", "GMA", "QRP", "YL", "OM",
                "SES", "ALL", "ANY", "HAM", "NEW", "SKCC", "FOC", "MM", "AM", "PM"}
CQ_KONTINENT = {"EU": "EU", "EUR": "EU", "NA": "NA", "SA": "SA", "AS": "AS", "ASIA": "AS", "AF": "AF", "AFR": "AF",
                "OC": "OC", "OCE": "OC", "PAC": "OC", "AN": "AN", "ANT": "AN"}
CQ_LAND = {"USA": "K", "US": "K", "UK": "G", "JPN": "JA", "CHN": "BY", "AUS": "VK", "BRA": "PY", "CAN": "VE", "RUS": "UA"}


def contest_ab(m):
    """AutoCall im Contest: Beginn des Contests als Unix-Zeit (UTC) – oder 0, wenn „Contest“ nicht gewählt ist."""
    try:
        return float(m.get("AutoCallContestAb") or 0) if m.get("AutoCallContest") else 0.0
    except (TypeError, ValueError):
        return 0.0


def cq_zerlegen(msg):
    """„CQ DL1ABC JO31“, „CQ DX K1ABC FN42“, „CQ TEST DL1ABC“ → (Zusatz, Rufzeichen, Locator). Sonst None."""
    from dxm_qso import _woerter, GRID4_RE
    if ";" in (msg or ""):
        return None
    w = _woerter(msg or "")
    if len(w) < 2 or w[0] != "CQ":
        return None
    rest, zusatz = w[1:], ""
    if len(rest) >= 2 and (rest[0].isdigit() or (len(rest[0]) <= 4 and not any(ch.isdigit() for ch in rest[0]))):
        zusatz, rest = rest[0].upper(), rest[1:]        # „CQ DX …“, „CQ NA …“, „CQ 290 …“
    call = rest[0].upper()
    if not (any(ch.isdigit() for ch in call) and any(ch.isalpha() for ch in call)) or len(call) < 3:
        return None
    grid = rest[1].upper() if len(rest) > 1 and GRID4_RE.match(rest[1].upper()) else ""
    return zusatz, call, grid


def cq_fuer_mich(zusatz, ich, cty):
    """Gilt dieses CQ auch mir? „CQ DX“ regelt die CQ-DX-Sperre (dxm_qso.cq_dx_gesperrt). Ein Kontinent oder ein Land
    als Zusatz („CQ NA“, „CQ JA“) heißt: nur von dort – also nur, wenn ich dort bin. Eine Zahl („CQ 290“) heißt: er
    hört auf einer anderen Frequenz. Alles andere (TEST, POTA, WW, FD …) nennt eine Aktivität und gilt jedem.
    ich: cty.lookup(eigenes Rufzeichen)."""
    z = (zusatz or "").upper()
    if not z or z == "DX" or z in CQ_ALLGEMEIN:
        return True
    if z.isdigit():
        return False
    if not ich:
        return True
    if z in CQ_KONTINENT:
        return ich.get("cont") == CQ_KONTINENT[z]
    praefix = CQ_LAND.get(z) or (z if len(z) <= 2 else "")
    if not praefix:
        return True
    try:
        er = cty.lookup(praefix + "1AA")
        return not er or cty.dxcc_key(er["e"]) == cty.dxcc_key(ich["e"])
    except Exception:
        return True


def dual_moeglich(call):
    """Rufzeichen, das in die Doppel-Nachricht passt: normales Rufzeichen ohne /P, /R oder Präfix."""
    from dxm_qso import std_call
    return bool(call) and "/" not in call and std_call(call)


def dual_rapport(snr):
    """Rapport, wie ihn die Doppel-Nachricht überträgt: -30 … +30 in Zweierschritten (packjt77)."""
    r = max(-30, min(30, int(snr)))
    return (r + 30) // 2 * 2 - 30


class Jagd(QObject):
    def __init__(self, app, label):
        super().__init__(app)
        self.app, self.label = app, label
        m = app.E.m
        m.setdefault("Warteliste", True)
        m.setdefault("WartelisteDoppel", False)
        m.setdefault("PounceMinuten", 3)
        m.setdefault("PounceVersuche", 3)
        self.liste = {}                 # Rufzeichen -> Dekodierung (mit msg „DN9REH CALL …“)
        self.ziel = ""                  # Wait & Pounce: gesuchte Station
        self.ruft_seit = None           # Beginn des laufenden Anlaufs
        self.versuche = 0
        self.akt_liste = QAction("Warteliste: Wartende nach RR73 gleich übernehmen", app, checkable=True)
        self.akt_liste.setChecked(bool(m.get("Warteliste", True)))
        self.akt_liste.setToolTip("Rufen dich mehrere, ist nach dem RR73 an den jetzigen Partner gleich der Nächste an der Reihe:\n"
                                  "Er bekommt seinen Rapport in deiner nächsten Periode.\n"
                                  "Nur wenn „Antwort auf CQ“ nicht auf „keine“ steht.")
        self.akt_liste.toggled.connect(self._liste_umschalten)
        self.akt_doppel = QAction("Warteliste: Doppel-Nachricht (RR73 und Rapport an den Nächsten in einer Periode)", app,
                                  checkable=True)
        self.akt_doppel.setChecked(bool(m.get("WartelisteDoppel", False)))
        self.akt_doppel.setToolTip("An: Statt des RR73 geht die Doppel-Nachricht der DXpeditionen hinaus:\n"
                                   "„PY2DPM RR73; PU2SWX <DN9REH> -08“. Das spart je QSO von der Warteliste eine Periode.\n"
                                   "Viele Programme werten sie aber nur im Hound-Betrieb aus – die Gegenstation\n"
                                   "wiederholt dann ihren Rapport, als wäre kein RR73 gekommen.\n"
                                   "Aus (Vorgabe): einfaches RR73, der Nächste bekommt seinen Rapport in der Periode danach.")
        self.akt_doppel.toggled.connect(self._doppel_umschalten)
        self.akt_pounce = QAction("Wait && Pounce: DX-Rufzeichen anrufen, sobald es frei ist", app, checkable=True)
        self.akt_pounce.setToolTip("Rufzeichen ins Feld „DX Call“, dann einschalten. Ruft die Station CQ oder beendet sie\n"
                                   "ein QSO, ruft das Programm sie an – wie ein Doppelklick mit „Enable Tx“.")
        self.akt_pounce.toggled.connect(self._pounce_umschalten)
        self.akt_einst = QAction("Wait && Pounce einstellen …", app)
        self.akt_einst.triggered.connect(self.dialog)
        menue = getattr(app, "menuTools", None)
        if menue is not None:
            menue.addSeparator()
            menue.addAction(self.akt_liste)
            menue.addAction(self.akt_doppel)
            menue.addAction(self.akt_pounce)
            menue.addAction(self.akt_einst)
        self.akt_doppel.setEnabled(self.akt_liste.isChecked())
        self.auto = AutoCall(self, menue)
        self._schalter_verbinden()
        label.setCursor(Qt.PointingHandCursor)
        label.setToolTip("Klick: Wait & Pounce und AutoCall aus · Rechtsklick: Warteliste leeren")
        label.mousePressEvent = self._label_klick
        self.uhr = QTimer(self)
        self.uhr.timeout.connect(self._takt)
        self.uhr.start(500)
        self._anzeigen()

    # ---------- Schalter im Kasten „Automatik“ ----------
    def _schalter_verbinden(self):
        """AutoCall und Wait & Pounce lassen sich auch im Kasten „Automatik“ des Hauptfensters schalten und einstellen.
        Die Haken dort zeigen immer denselben Zustand wie die Menüpunkte unter Werkzeuge."""
        a = self.app
        self._schalter = []
        for haken, knopf, akt, einstellen, was in (
                (getattr(a, "cbAutoCall", None), getattr(a, "pbAutoCall", None), self.auto.akt, self.auto.dialog,
                 "AutoCall einstellen: wen anrufen, wie oft, Pause, Laufzeit, Contest"),
                (getattr(a, "cbPounce", None), getattr(a, "pbPounce", None), self.akt_pounce, self.dialog,
                 "Wait & Pounce einstellen: Dauer eines Anlaufs, Zahl der Anläufe")):
            if haken is None or knopf is None:
                continue
            haken.setToolTip(akt.toolTip())
            knopf.setToolTip(was)
            haken.setEnabled(True)
            knopf.setEnabled(True)
            haken.clicked.connect(lambda an, akt=akt: (akt.setChecked(bool(an)), self.schalter_abgleichen()))
            akt.toggled.connect(lambda _an: self.schalter_abgleichen())
            knopf.clicked.connect(lambda _=False, einstellen=einstellen: einstellen())
            self._schalter.append((haken, akt))
        self.schalter_abgleichen()

    def schalter_abgleichen(self):
        """Haken im Kasten „Automatik“ = Zustand der Menüpunkte (auch wenn das Programm selbst abgeschaltet hat)."""
        for haken, akt in getattr(self, "_schalter", ()):
            if haken.isChecked() != akt.isChecked():
                haken.blockSignals(True)
                haken.setChecked(akt.isChecked())
                haken.blockSignals(False)

    # ---------- Warteliste ----------
    def liste_an(self):
        a = self.app
        return self.akt_liste.isChecked() and a.respondComboBox.currentIndex() != 0 and not a.hound_an()

    def _liste_umschalten(self, an):
        self.app.E.m["Warteliste"] = bool(an)
        self.app.E.speichern()
        if not an:
            self.liste.clear()
        self.akt_doppel.setEnabled(bool(an))
        self._anzeigen()

    def doppel_an(self):
        """Doppel-Nachricht „A RR73; B <ICH> -08“ statt des einfachen RR73 (Vorgabe aus)?"""
        return self.akt_doppel.isChecked()

    def _doppel_umschalten(self, an):
        self.app.E.m["WartelisteDoppel"] = bool(an)
        self.app.E.speichern()

    def wartet(self):
        """Steht jemand auf der Warteliste, der jetzt an die Reihe kommen kann?"""
        if not self.liste_an():
            return False
        self._aufraeumen()
        return bool(self.liste)

    def wartend(self, call, d):
        """auto_seq: call ruft mich, während ich im QSO bin."""
        if not self.liste_an() or not call or call == "...":
            return
        if dxm_cty.phantom_anrufer(self.app.cty, call, ""):
            return
        self.liste[call] = dict(d, t_liste=time.time())
        self._anzeigen()

    def _aufraeumen(self):
        jetzt = time.time()
        dx = self.app.dxCallEntry.text().strip().upper()
        for c in list(self.liste):
            if jetzt - self.liste[c]["t_liste"] > WARTEN_S or c == dx or c in self.app._geloggt:
                del self.liste[c]

    def naechster(self, nur_dual=False):
        """Den nächsten Wartenden nehmen (Auswahl wie „Antwort auf CQ“) und von der Liste streichen."""
        if not self.liste_an():
            return None
        self._aufraeumen()
        kand = [d for c, d in self.liste.items() if not nur_dual or dual_moeglich(c)]
        if not kand:
            return None
        d = self.app._anrufer_waehlen(sorted(kand, key=lambda d: d["t_liste"]))
        from dxm_qso import _woerter
        self.liste.pop(_woerter(d["msg"])[1], None)
        self._anzeigen()
        return d

    # ---------- Wait & Pounce ----------
    def _pounce_umschalten(self, an):
        a = self.app
        if an:
            ziel = a.dxCallEntry.text().strip().upper()
            if not ziel:
                self.akt_pounce.blockSignals(True)
                self.akt_pounce.setChecked(False)
                self.akt_pounce.blockSignals(False)
                self.schalter_abgleichen()
                a.status("Wait & Pounce: erst das gesuchte Rufzeichen ins Feld „DX Call“ eintragen.", 10000)
                return
            self.ziel, self.versuche, self.ruft_seit = ziel, 0, None
            a._benutzer()
            a.status("Wait & Pounce: warte auf %s – ruft er CQ oder beendet er ein QSO, rufe ich ihn an." % ziel, 15000)
        else:
            if self.ruft_seit and a.autoButton.isChecked() and a.dxCallEntry.text().strip().upper() == self.ziel:
                a.autoButton.setChecked(False)
            self.ziel, self.ruft_seit = "", None
        self._anzeigen()

    def _pounce_aus(self, text):
        self.akt_pounce.blockSignals(True)
        self.akt_pounce.setChecked(False)
        self.akt_pounce.blockSignals(False)
        self.ziel, self.ruft_seit = "", None
        self.app.status(text, 20000)
        try:
            from dxmonitor import log
            log(text)
        except Exception:
            pass
        self._anzeigen()

    def decode(self, d):
        """Jede neue Dekodierung (vor Auto-Seq): ist die gesuchte Station frei, sie anrufen."""
        self.auto.decode(d)                     # AutoCall sammelt die CQ-Rufer dieser Periode
        if not self.ziel or self.ruft_seit:
            return
        a = self.app
        from dxm_qso import _woerter, basis_call
        msg = d.get("msg", "")
        if ";" in msg:                          # Doppel-Nachricht: er ist schon im nächsten QSO
            return
        w = _woerter(msg)
        if len(w) < 2 or w[0] in (a.my_call, basis_call(a.my_call)):
            return                              # an mich: das erledigt Auto-Seq
        frei = False
        if w[0] == "CQ":
            rest = w[1:]
            if len(rest) >= 2 and not any(ch.isdigit() for ch in rest[0]) and len(rest[0]) <= 4:
                rest = rest[1:]                 # „CQ DX …“, „CQ NA …“
            frei = bool(rest) and basis_call(rest[0]) == basis_call(self.ziel)
        elif len(w) >= 3 and basis_call(w[1]) == basis_call(self.ziel) and w[2] in ("RR73", "73"):
            frei = True                         # er beendet gerade ein QSO
        if not frei:
            return
        sperre = a.cq_dx_gesperrt(msg)
        if sperre:
            a.cq_dx_hinweis(basis_call(self.ziel), "Wait & Pounce wartet: " + sperre, automatisch=True)
            return
        if getattr(a, "_wd_aus", False):
            self._pounce_aus("Wait & Pounce aus: Der Tx-Wächter hat das Senden gestoppt.")
            return
        if a.sender.laeuft() or (a.qso and a.qso.get("call") != self.ziel and a.ntx in (2, 3, 4)):
            return                              # gerade selbst in einem anderen QSO
        import dxm_modi
        zeile = dxm_modi.zeile(time.strftime(ZEIT, time.gmtime(d["ts"] / 1000.0)), int(d.get("snr", 0)),
                               float(d.get("dt") or 0.0), int(d.get("df", 0)), d.get("mode") or a.mode, msg)
        a.zeile_uebernehmen(zeile)
        if basis_call(a.dxCallEntry.text()) != basis_call(self.ziel):
            return
        self.versuche += 1
        self.ruft_seit = time.time()
        a._wd_start = time.time()               # Tx-Wächter zählt ab diesem Anlauf
        a.autoButton.setChecked(True)
        text = "Wait & Pounce: %s ist frei (%s) – rufe ihn an (Anlauf %d)." % (self.ziel, msg, self.versuche)
        a.status(text, 15000)
        try:
            from dxmonitor import log
            log(text)
        except Exception:
            pass
        self._anzeigen()

    def _takt(self):
        a = self.app
        if self.liste:
            vorher = len(self.liste)
            self._aufraeumen()
            if len(self.liste) != vorher:
                self._anzeigen()
        if not self.ziel:
            return
        if self.ziel in a._geloggt:
            self._pounce_aus("Wait & Pounce: QSO mit %s im Logbuch – fertig." % self.ziel)
            return
        if not self.ruft_seit:
            self._anzeigen()
            return
        if not a.autoButton.isChecked():
            self.ruft_seit = None               # von Hand oder vom Wächter gestoppt: wieder warten
            self._anzeigen()
            return
        if a.ntx != 1:                          # er hat geantwortet: normales Auto-Seq, bis das QSO im Log ist
            self._anzeigen()
            return
        try:
            grenze = max(1, int(a.E.m.get("PounceMinuten", 3))) * 60
            versuche = max(1, int(a.E.m.get("PounceVersuche", 3)))
        except (TypeError, ValueError):
            grenze, versuche = 180, 3
        if time.time() - self.ruft_seit > grenze and not a.sender.laeuft():
            a.autoButton.setChecked(False)
            self.ruft_seit = None
            if self.versuche >= versuche:
                self._pounce_aus("Wait & Pounce aus: %s hat in %d Anläufen nicht geantwortet." % (self.ziel, self.versuche))
                return
            a.status("Wait & Pounce: %s antwortet nicht – ich warte auf sein nächstes CQ." % self.ziel, 15000)
        self._anzeigen()

    # ---------- Anzeige und Einstellungen ----------
    def _anzeigen(self):
        try:
            from dxm_i18n import tr
        except Exception:
            tr = str
        teile = []
        if self.ziel:
            if self.ruft_seit:
                s = int(time.time() - self.ruft_seit)
                teile.append(tr("Pounce: rufe %s %d:%02d" % (self.ziel, s // 60, s % 60)))
            else:
                teile.append(tr("Pounce: warte auf %s" % self.ziel))
        auto = getattr(self, "auto", None)
        if auto is not None and auto.an:
            teile.append(tr(auto.text()))
        if self.liste:
            teile.append(tr("wartet: %s" % ", ".join(sorted(self.liste, key=lambda c: self.liste[c]["t_liste"])[:4])))
        self.label.setText(" " + " · ".join(teile) + " " if teile else "")
        self.label.setVisible(bool(teile))
        self.schalter_abgleichen()
        self.label.setStyleSheet("QLabel{background-color:#ff9900; color:#000000; font-weight:bold}"
                                 if self.ziel or (auto is not None and auto.an)
                                 else "QLabel{background-color:#dbeafe; color:#000000}")

    def _label_klick(self, e):
        if e.button() == Qt.RightButton:
            self.liste.clear()
            self._anzeigen()
            return
        if self.ziel:
            self.akt_pounce.setChecked(False)
        if self.auto.an:
            self.auto.akt.setChecked(False)

    def dialog(self):
        a = self.app
        dlg = QDialog(a)
        dlg.setWindowTitle("Wait & Pounce")
        f = QFormLayout(dlg)
        info = QLabel("Ruft die gesuchte Station CQ oder beendet sie ein QSO, wird sie angerufen.\n"
                      "Antwortet sie nicht, wartet das Programm auf ihr nächstes CQ.")
        info.setWordWrap(True)
        f.addRow(info)
        minuten = QComboBox()
        for n in POUNCE_MINUTEN:
            minuten.addItem("%d Min." % n, n)
        minuten.setCurrentIndex(max(0, minuten.findData(int(a.E.m.get("PounceMinuten", 3) or 3))))
        versuche = QComboBox()
        for n in POUNCE_VERSUCHE:
            versuche.addItem(str(n), n)
        versuche.setCurrentIndex(max(0, versuche.findData(int(a.E.m.get("PounceVersuche", 3) or 3))))
        f.addRow("Ein Anlauf höchstens:", minuten)
        f.addRow("Anläufe höchstens:", versuche)
        knoepfe = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        knoepfe.accepted.connect(dlg.accept)
        knoepfe.rejected.connect(dlg.reject)
        f.addRow(knoepfe)
        if dlg.exec_() == QDialog.Accepted:
            a.E.m["PounceMinuten"] = minuten.currentData()
            a.E.m["PounceVersuche"] = versuche.currentData()
            a.E.speichern()


class AutoCall(QObject):
    """Ruft von selbst Stationen an, die CQ rufen (Beschreibung am Dateianfang). Gehört zu Jagd: teilt sich mit
    Warteliste und Wait & Pounce das Feld in der Statusleiste und bekommt von dort jede Dekodierung."""

    def __init__(self, jagd, menue):
        super().__init__(jagd)
        self.jagd, self.app = jagd, jagd.app
        a = self.app
        m = a.E.m
        for k, v in (("AutoCallFilter", "alle"), ("AutoCallWahl", "stark"), ("AutoCallSnr", -99), ("AutoCallRufe", 3),
                     ("AutoCallPause", 10), ("AutoCallDauer", 0), ("AutoCallContest", False), ("AutoCallContestAb", 0)):
            m.setdefault(k, v)
        self.an = False
        self.seit = 0.0                 # eingeschaltet um
        self.zahl = 0                   # QSOs seit dem Einschalten
        self.kand = {}                  # CQ-Rufer der letzten Periode: Rufzeichen -> (Dekodierung, Zusatz, Locator)
        self.kand_t0 = 0.0              # Beginn dieser Periode
        self.rufer = {}                 # wer mich in der letzten Periode gerufen hat: Rufzeichen -> Dekodierung
        self.rufer_t0 = 0.0
        self.ziel = ""                  # wen AutoCall gerade anruft bzw. arbeitet
        self.ziel_band = ""
        self.ziel_mode = ""
        self.antwort = False            # er hat geantwortet (Tx2/Tx3 erreicht)
        self.bestaetigt = False         # das QSO ist bestätigt (Tx4/Tx5 erreicht)
        self.cq_danach = False          # das eigene CQ lief, als die Station übernommen wurde: danach geht es dort weiter
        self.cq_fuer = ""               # … nach dem Anruf bzw. QSO mit dieser Station (Grundrufzeichen)
        self.cq_tx = 0                  # … auf dieser Sendefrequenz (Hz im Ton)
        self.sperre = {}                # (Grundrufzeichen, Band) -> Zeit, ab der wieder angerufen wird
        self.erledigt = {}              # (Grundrufzeichen, Band, Betriebsart) -> Zeit des QSOs in dieser Sitzung
        self.akt = QAction("AutoCall: CQ-Rufer von selbst anrufen", a, checkable=True)
        self.akt.setToolTip("Eingeschaltet ruft das Programm ohne Bedienung Stationen an, die CQ rufen – eine nach der\n"
                            "anderen. Es arbeitet, solange Tx aus ist, und zwischen den eigenen CQ-Rufen;\n"
                            "„Tx anhalten“ schaltet AutoCall aus.")
        self.akt.toggled.connect(self._umschalten)
        self.akt_einst = QAction("AutoCall einstellen …", a)
        self.akt_einst.triggered.connect(self.dialog)
        if menue is not None:
            menue.addAction(self.akt)
            menue.addAction(self.akt_einst)
        knopf = getattr(a, "autoButton", None)
        if knopf is not None:
            knopf.clicked.connect(self._tx_knopf)       # nur der Klick des Bedieners, nicht setChecked
        self.uhr = QTimer(self)
        self.uhr.timeout.connect(self._takt)
        self.uhr.start(200)

    # ---------- Einstellungen ----------
    def _zahl(self, name, vorgabe):
        try:
            return int(float(self.app.E.m.get(name, vorgabe)))
        except (TypeError, ValueError):
            return vorgabe

    def rufe_max(self):
        return max(1, self._zahl("AutoCallRufe", 3))

    def ruft(self, call):
        """Ist call die Station, die AutoCall gerade anruft bzw. arbeitet?"""
        from dxm_qso import basis_call
        return bool(self.an and self.ziel and call and basis_call(call) == basis_call(self.ziel))

    # ---------- ein und aus ----------
    def _haken(self, an):
        self.akt.blockSignals(True)
        self.akt.setChecked(an)
        self.akt.blockSignals(False)
        self.jagd.schalter_abgleichen()

    def _melden(self, text, ms=15000):
        self.app.status(text, ms)
        try:
            from dxmonitor import log
            log(text)
        except Exception:
            pass

    def _umschalten(self, an):
        a = self.app
        if not an:
            if self.ziel and a.autoButton.isChecked() and a.ntx == 1 and self.ruft(a.dxCallEntry.text()):
                a.autoButton.setChecked(False)          # der laufende Anruf hört mit auf; ein begonnenes QSO läuft zu Ende
            war = self.an
            self.an, self.ziel, self.kand, self.cq_danach, self.rufer = False, "", {}, False, {}
            if war:
                self._melden("AutoCall aus (%d QSO)." % self.zahl)
            self.jagd._anzeigen()
            return
        grund = ""
        if not a.my_call:
            grund = "AutoCall: erst das eigene Rufzeichen eintragen (Einstellungen)."
        elif a.hound_an():
            grund = "AutoCall geht nicht im Hound-Betrieb."
        elif getattr(a, "mode", "FT8") in AUTO_OHNE:
            grund = "AutoCall gibt es in %s nicht – nur in Betriebsarten mit CQ und festem QSO-Ablauf." % a.mode
        if grund:
            self._haken(False)
            a.status(grund, 12000)
            return
        if not a.cbAutoSeq.isChecked():
            a.cbAutoSeq.setChecked(True)                # ohne Auto-Seq ginge kein QSO weiter
        self.an, self.seit, self.zahl = True, time.time(), 0
        self.ziel, self.kand, self.cq_danach, self.rufer = "", {}, False, {}
        a._benutzer()
        self._melden("AutoCall an: Ruft eine Station CQ, rufe ich sie an – bei Tx aus und zwischen den eigenen CQ-Rufen.")
        self.jagd._anzeigen()

    def aus(self, text):
        """Von außen abschalten (Tx anhalten, SWR-Wächter, Tx-Wächter, Laufzeit): Haken weg, Grund in die Statuszeile."""
        if not self.an:
            return
        self.an, self.ziel, self.kand, self.cq_danach, self.rufer = False, "", {}, False, {}
        self._haken(False)
        self._melden(text, 30000)
        self.jagd._anzeigen()

    def _tx_knopf(self, an):
        if self.an and not an:
            self.aus("AutoCall aus: „Tx aktivieren“ von Hand ausgeschaltet.")

    def tx_angehalten(self):
        """„Tx anhalten“ (Knopf, SWR-Wächter, Logbuchprogramm über UDP): AutoCall hört mit auf."""
        self.aus("AutoCall aus: Senden angehalten.")

    # ---------- zwischen den eigenen CQ-Rufen ----------
    def _eigenes_cq(self):
        """Läuft gerade nur das eigene CQ? Tx ist an, CQ ist gewählt, niemand hat darauf geantwortet und niemand steht
        auf der Warteliste. Dann darf AutoCall dazwischen einen CQ-Rufer anrufen."""
        a = self.app
        if not a.autoButton.isChecked() or a.ntx != 6 or a.tuneButton.isChecked():
            return False
        if getattr(a, "_anrufer", None) or getattr(a, "_nur_wartende", False) or self.jagd.liste:
            return False                        # wer mich ruft, geht vor
        return True

    def cq_weiter(self, call):
        """Der Anruf bzw. das QSO mit call ist zu Ende: Lief das eigene CQ, als AutoCall ihn übernahm? Dann bleibt Tx an
        und es geht mit CQ weiter (dxm_qso fragt hier, bevor es Tx ausschaltet)."""
        from dxm_qso import basis_call
        return bool(self.an and self.cq_danach and call and basis_call(call) == self.cq_fuer)

    def cq_fortsetzen(self):
        """Das eigene CQ geht weiter – auf der Sendefrequenz, auf der es vor dem Anruf lief."""
        a = self.app
        self.cq_danach = False
        if self.cq_tx and a.TxFreqSpinBox.value() != self.cq_tx:
            a.TxFreqSpinBox.setValue(self.cq_tx)

    # ---------- Kandidaten sammeln ----------
    def decode(self, d):
        if not self.an or d.get("low_confidence"):
            return
        a = self.app
        if (d.get("mode") or a.mode) != a.mode:
            return                              # mitgelesene Betriebsart: AutoCall wechselt die Betriebsart nicht
        self._rufer_merken(d)
        z = cq_zerlegen(d.get("msg", ""))
        if not z:
            return
        from dxm_qso import basis_call
        if basis_call(z[1]) == basis_call(a.my_call):
            return
        t0 = d["ts"] / 1000.0
        if abs(t0 - self.kand_t0) > 0.5:
            self.kand, self.kand_t0 = {}, t0
        self.kand.setdefault(z[1], (d, z[0], z[2]))

    # ---------- wer mich ruft, geht vor ----------
    def _rufer_merken(self, d):
        """Eine Station ruft mich („DN9REH DK8NG JN59“, ohne Locator oder mit Rapport): für _rufer_antworten merken."""
        from dxm_qso import _woerter, basis_call, GRID4_RE, RPT_RE
        a = self.app
        msg = d.get("msg", "")
        if ";" in msg or not a.my_call:
            return
        w = _woerter(msg)
        if len(w) < 2 or len(w) > 3 or w[0] not in (a.my_call, basis_call(a.my_call)):
            return
        rest = w[2] if len(w) > 2 else ""
        if not (rest == "" or GRID4_RE.match(rest) or RPT_RE.match(rest)):
            return                              # R + Rapport, RR73, 73: gehört zu einem laufenden QSO (Auto-Seq)
        call = w[1].upper()
        if not (any(ch.isdigit() for ch in call) and any(ch.isalpha() for ch in call)) or len(call) < 3:
            return
        t0 = d["ts"] / 1000.0
        if abs(t0 - self.rufer_t0) > 0.5:
            self.rufer, self.rufer_t0 = {}, t0
        self.rufer.setdefault(call, d)

    def _rufer_antworten(self):
        """Jemand hat mich in der letzten Periode gerufen. Ist Tx aus – oder ruft AutoCall gerade erst eine andere
        Station an, die noch nicht geantwortet hat –, bekommt er die Antwort: Er geht jedem CQ-Rufer vor.
        Läuft das eigene CQ, antwortet Auto-Seq selbst; in einem laufenden QSO kommt er auf die Warteliste.
        Liefert True, wenn geantwortet wird."""
        a = self.app
        if not self.rufer:
            return False
        from dxm_qso import _woerter, basis_call, GRID4_RE
        import dxm_modi
        plen = float(getattr(a, "TRperiod", 15.0) or 15.0)
        t = dxm_zeit.jetzt() - (self.rufer_t0 + plen)   # Sekunden in meiner Sendeperiode nach seinem Anruf
        if t < 0:
            return False                        # seine Periode läuft noch
        if t > AUTO_SPAET * plen / 15.0:
            self.rufer = {}                     # zu spät für eine ganze Antwort: ruft er wieder, ist er wieder dran
            return False
        if a.hound_an() or getattr(a, "mode", "FT8") in AUTO_OHNE or a.tuneButton.isChecked():
            return False
        dx = a.dxCallEntry.text().strip().upper()
        nur_anruf = bool(self.ziel and a.ntx == 1 and basis_call(dx) == basis_call(self.ziel))
        if a.autoButton.isChecked() and not nur_anruf:
            return False                        # eigenes CQ (Auto-Seq antwortet) oder laufendes QSO (Warteliste)
        if a.sender.laeuft() and not nur_anruf:
            return False
        liste = []
        for call, d in self.rufer.items():
            b = basis_call(call)
            w = _woerter(d["msg"])
            grid = w[2] if len(w) > 2 and GRID4_RE.match(w[2]) else ""
            band, mode = self._band_mode(d)
            if dxm_cty.phantom_anrufer(a.cty, call, grid):
                continue                        # vermutlich eine Falschdekodierung
            if time.time() - getattr(a, "_aufgegeben", {}).get(b, 0) < 600:
                continue                        # mit ihm wurde gerade ein QSO aufgegeben: 10 Minuten Ruhe
            if max(self.erledigt.get((b, band, mode), 0), self.erledigt.get((b, band, ""), 0)) or call in a._geloggt:
                continue                        # in dieser Sitzung schon gearbeitet
            liste.append(d)
        self.rufer = {}
        if not liste:
            return False
        d = a._anrufer_waehlen(liste) if a.respondComboBox.currentIndex() != 0 else max(liste, key=lambda x: x.get("snr", 0))
        call = _woerter(d["msg"])[1].upper()
        band, mode = self._band_mode(d)
        if self.ziel and basis_call(self.ziel) != basis_call(call):
            self._ende(AUTO_KURZ)               # der bisher Angerufene hat nicht geantwortet: kurze Pause für ihn
        zeile = dxm_modi.zeile(time.strftime(ZEIT, time.gmtime(d["ts"] / 1000.0)), int(d.get("snr", 0)),
                               float(d.get("dt") or 0.0), int(d.get("df", 0)), d.get("mode") or a.mode, d["msg"])
        a.zeile_uebernehmen(zeile)
        if basis_call(a.dxCallEntry.text()) != basis_call(call) or a.ntx not in (2, 3):
            return False                        # ließ sich nicht übernehmen
        self.ziel, self.ziel_band, self.ziel_mode = call, band, mode
        self.antwort, self.bestaetigt, self.cq_danach = True, False, False
        self.kand = {}
        a._wd_start = time.time()               # Tx-Wächter zählt ab dieser Antwort
        a.autoButton.setChecked(True)
        self._melden("AutoCall: %s ruft mich (%s) – ich antworte." % (call, d["msg"]))
        self.jagd._anzeigen()
        return True

    # ---------- Auswahl ----------
    def _band_mode(self, d):
        from dxmonitor import band_of
        a = self.app
        band = band_of(int(d.get("dial") or a.dial or 0))
        mode = (d.get("mode") or a.mode) if a.cfg_bool("HighlightByMode", True) else ""
        return band, (mode or "").upper()

    def _passt(self, call, k, ich):
        """Darf diese CQ rufende Station angerufen werden? (Liste der Regeln: Dateianfang)"""
        a = self.app
        d, zusatz, grid = k
        from dxm_qso import basis_call
        b = basis_call(call)
        if int(d.get("snr", -99)) < self._zahl("AutoCallSnr", -99):
            return False
        if dxm_cty.phantom_anrufer(a.cty, call, grid):
            return False                        # vermutlich eine Falschdekodierung
        band, mode = self._band_mode(d)
        if self.sperre.get((b, band), 0) > time.time():
            return False                        # hat vor Kurzem nicht geantwortet
        if a.cq_dx_gesperrt(d["msg"]) or not cq_fuer_mich(zusatz, ich, a.cty):
            return False                        # CQ DX aus dem eigenen Kontinent bzw. gerichtetes CQ für andere
        ab = contest_ab(a.E.m)
        hier = max(self.erledigt.get((b, band, mode), 0), self.erledigt.get((b, band, ""), 0))
        if ab:
            # Contest: Wer vor dem Contest im Logbuch steht, wird wieder angerufen – wer seit Beginn gearbeitet ist, nicht
            if hier >= ab or a.logbook.zuletzt(call, band, mode) >= ab:
                return False
        elif hier or a.logbook.gearbeitet(call, band, mode):
            return False
        filt = a.E.m.get("AutoCallFilter", "alle")
        if filt in ("land", "kont"):
            lk = a.cty.lookup(call)
            if not lk:
                return False
            if filt == "kont" and (not ich or lk.get("cont") == ich.get("cont")):
                return False
            if filt == "land" and a.logbook.match(call, mode, grid, lk, band).get("country"):
                return False
        return True

    def _entfernung(self, call, k):
        a = self.app
        hier = dxm_cty.grid_to_ll(a.my_grid)
        p = dxm_cty.grid_to_ll(k[2]) if k[2] else None
        if not p:
            lk = a.cty.lookup(call)
            p = (lk["e"]["lat"], lk["e"]["lon"]) if lk else None
        return dxm_cty.dist_az(hier, p)[0] if hier and p else 0

    def _waehlen(self, cq=False):
        """cq: das eigene CQ läuft (Tx an) – sonst ist Tx aus."""
        a = self.app
        if not self.kand:
            return
        plen = float(getattr(a, "TRperiod", 15.0) or 15.0)
        t = dxm_zeit.jetzt() - (self.kand_t0 + plen)    # Sekunden in der Periode nach seinem CQ – meiner Sendeperiode
        if t < 0:
            return                              # seine Periode läuft noch
        spaet = AUTO_SPAET
        if cq and a.sender.laeuft():
            # Mein CQ geht gerade hinaus: Der Anruf kann es nur noch ersetzen, solange die Nachricht getauscht werden
            # kann (dxm_qso._tx_tauschen) – sonst auf sein nächstes CQ warten.
            if getattr(a, "_tx_ntx", None) != 6:
                return
            spaet = min(spaet, float(getattr(a, "TAUSCH_BIS", 2.0)) - 0.2)
        if t > spaet * plen / 15.0:
            self.kand = {}                      # zu spät für einen ganzen Anruf: auf die nächsten CQ warten
            return
        wahl = a.E.m.get("AutoCallWahl", "stark")
        fertig = abs(float(getattr(a, "_dekodiert_t0", -1.0) or -1.0) - self.kand_t0) < 0.5
        if (cq or wahl in ("weit", "schwach")) and not fertig and t < AUTO_BIS * plen / 15.0:
            return                              # die schwachen Stationen kommen zuletzt aus dem Decoder – und läuft
                                                # das eigene CQ, geht vor, wer darauf antwortet: erst alles abwarten
        schutz = getattr(a, "schutz", None)
        if schutz is not None and schutz.bremsen():
            return                              # Sende-Anteil über der Grenze: aussetzen wie beim CQ-Rufen
        try:
            ich = a.cty.lookup(a.my_call)
        except Exception:
            ich = None
        liste = [(c, k) for c, k in self.kand.items() if self._passt(c, k, ich)]
        if not liste:
            if fertig:
                self.kand = {}
            return
        if wahl == "weit":
            c, k = max(liste, key=lambda x: self._entfernung(x[0], x[1]))
        elif wahl == "schwach":
            c, k = min(liste, key=lambda x: x[1][0].get("snr", 0))
        elif wahl == "erster":
            c, k = liste[0]
        else:
            c, k = max(liste, key=lambda x: x[1][0].get("snr", 0))
        self.kand = {}
        self._anrufen(c, k)

    def _anrufen(self, call, k):
        a = self.app
        d = k[0]
        from dxm_qso import basis_call
        import dxm_modi
        band, mode = self._band_mode(d)
        zeile = dxm_modi.zeile(time.strftime(ZEIT, time.gmtime(d["ts"] / 1000.0)), int(d.get("snr", 0)),
                               float(d.get("dt") or 0.0), int(d.get("df", 0)), d.get("mode") or a.mode, d["msg"])
        cq, tx_vorher = self._eigenes_cq(), a.TxFreqSpinBox.value()
        a.zeile_uebernehmen(zeile)
        if basis_call(a.dxCallEntry.text()) != basis_call(call) or a.ntx != 1:
            self.sperre[(basis_call(call), band)] = time.time() + AUTO_KURZ     # ließ sich nicht übernehmen
            return
        self.ziel, self.ziel_band, self.ziel_mode = call, band, mode
        self.antwort = self.bestaetigt = False
        self.cq_danach, self.cq_fuer, self.cq_tx = cq, basis_call(call), (tx_vorher if cq else 0)
        a._wd_start = time.time()               # Tx-Wächter zählt ab diesem Anruf
        a.autoButton.setChecked(True)
        if cq:
            self._melden("AutoCall: rufe %s (%s) – danach weiter mit CQ." % (call, d["msg"]))
        else:
            self._melden("AutoCall: rufe %s (%s)." % (call, d["msg"]))
        self.jagd._anzeigen()

    # ---------- Ablauf ----------
    def keine_antwort(self, call):
        """dxm_qso: so viele Anrufe wie eingestellt blieben ohne Antwort – Pause für diese Station, dann die nächste."""
        if self.ruft(call):
            self._ende(self._zahl("AutoCallPause", 10) * 60)

    def _ende(self, pause):
        from dxm_qso import basis_call
        self.sperre[(basis_call(self.ziel), self.ziel_band)] = time.time() + pause
        self.ziel = ""

    def _erfolg(self):
        from dxm_qso import basis_call
        b, jetzt = basis_call(self.ziel), time.time()
        self.erledigt[(b, self.ziel_band, self.ziel_mode)] = jetzt
        self.erledigt[(b, self.ziel_band, "")] = jetzt
        self.zahl += 1
        self.ziel = ""

    def _takt(self):
        if not self.an:
            return
        a = self.app
        from dxm_qso import basis_call
        if getattr(a, "_wd_aus", False):
            self.aus("AutoCall aus: Der Tx-Wächter hat das Senden gestoppt.")
            return
        if self.rufer and self._rufer_antworten():
            return                              # wer mich ruft, geht vor
        if self.ziel:
            dx = a.dxCallEntry.text().strip().upper()
            meiner = basis_call(dx) == basis_call(self.ziel)
            if meiner and a.ntx in (2, 3):
                self.antwort = True
            if meiner and a.ntx in (4, 5):
                self.bestaetigt = True
            if self.ziel in a._geloggt:
                self._erfolg()                  # im Logbuch: fertig – weiter geht es, sobald Tx aus ist oder wieder CQ läuft
            elif meiner and a.ntx == 6 and a.autoButton.isChecked():
                # der Anruf bzw. das QSO ist zu Ende, Tx blieb an (eigenes CQ oder Warteliste)
                if self.bestaetigt:
                    self._erfolg()
                else:
                    self._ende(self._zahl("AutoCallPause", 10) * 60 if self.antwort else AUTO_KURZ)
            elif not meiner:
                # jemand anderes ist an der Reihe (Warteliste, Wait & Pounce, Doppelklick)
                self._erfolg() if self.bestaetigt else self._ende(AUTO_KURZ)
            elif not a.autoButton.isChecked() and not a.sender.laeuft():
                if self.bestaetigt:
                    self._erfolg()              # bestätigt, aber nicht geloggt: trotzdem nicht noch einmal anrufen
                else:
                    self._ende(self._zahl("AutoCallPause", 10) * 60 if self.antwort else AUTO_KURZ)
            self.jagd._anzeigen()
            if self.ziel:
                return
        cq = self._eigenes_cq()                 # nur das eigene CQ läuft: dazwischen darf ein CQ-Rufer angerufen werden
        if not cq and (a.autoButton.isChecked() or a.sender.laeuft() or a.tuneButton.isChecked()):
            return                              # es läuft etwas (QSO, Warteliste, Abstimmen): warten, bis Tx aus ist
        if a.hound_an() or getattr(a, "mode", "FT8") in AUTO_OHNE:
            return
        dauer = self._zahl("AutoCallDauer", 0)
        if dauer and time.time() - self.seit > dauer * 60:
            self.aus("AutoCall nach %d Minuten beendet (%d QSO)." % (dauer, self.zahl))
            return
        self._waehlen(cq)

    def text(self):
        """Für das Feld in der Statusleiste."""
        if self.ziel:
            return "AutoCall: rufe %s" % self.ziel
        return "AutoCall: warte auf CQ (%d QSO)" % self.zahl

    # ---------- Dialog ----------
    def dialog(self):
        a = self.app
        m = a.E.m
        dlg = QDialog(a)
        dlg.setWindowTitle("AutoCall")
        f = QFormLayout(dlg)
        info = QLabel("AutoCall ruft von selbst Stationen an, die CQ rufen – eine nach der anderen.\n"
                      "Es arbeitet, solange Tx aus ist, und zwischen den eigenen CQ-Rufen.\n"
                      "„Tx anhalten“ schaltet AutoCall aus.")
        f.addRow(info)                          # feste Zeilen statt Umbruch: im Formular schneidet Qt umbrochene Texte ab

        def auswahl(werte, jetzt, text=None):
            box = QComboBox()
            for w in werte:
                box.addItem(text(w) if text else w[1], w if text else w[0])
            box.setCurrentIndex(max(0, box.findData(jetzt)))
            return box

        filt = auswahl(AUTO_FILTER, m.get("AutoCallFilter", "alle"))
        wahl = auswahl(AUTO_WAHL, m.get("AutoCallWahl", "stark"))
        snr = auswahl(AUTO_SNR, self._zahl("AutoCallSnr", -99), lambda v: "alle" if v <= -99 else "ab %d dB" % v)
        rufe = auswahl(AUTO_RUFE, self._zahl("AutoCallRufe", 3), str)
        pause = auswahl(AUTO_PAUSE, self._zahl("AutoCallPause", 10), lambda v: "%d Min." % v)
        dauer = auswahl(AUTO_DAUER, self._zahl("AutoCallDauer", 0), lambda v: "ohne Ende" if not v else "%d Min." % v)
        f.addRow("Anrufen:", filt)
        f.addRow("Rufen mehrere CQ:", wahl)
        f.addRow("Mindest-Signal:", snr)
        f.addRow("Anrufe je Station:", rufe)
        f.addRow("Danach Pause für diese Station:", pause)
        f.addRow("AutoCall läuft:", dauer)
        contest = QCheckBox("Contest: auch Stationen anrufen, die schon im Logbuch stehen")
        contest.setChecked(bool(m.get("AutoCallContest")))
        contest.setToolTip("Aus: Wer auf diesem Band schon im Logbuch steht, wird nicht angerufen.\n"
                           "An: Auch diese Stationen werden angerufen. Nicht noch einmal angerufen wird nur,\n"
                           "wer seit dem Contest-Beginn gearbeitet wurde.")
        beginn = QDateTimeEdit()
        beginn.setTimeSpec(Qt.UTC)
        beginn.setDisplayFormat("dd.MM.yyyy HH:mm")
        beginn.setCalendarPopup(True)
        stunde = int(time.time() // 3600) * 3600
        ab = self._zahl("AutoCallContestAb", 0)
        beginn.setDateTime(QDateTime.fromSecsSinceEpoch(ab if (ab and m.get("AutoCallContest")) else stunde, Qt.UTC))
        beginn.setEnabled(contest.isChecked())
        contest.toggled.connect(beginn.setEnabled)
        contest.toggled.connect(lambda an: an and beginn.setDateTime(QDateTime.fromSecsSinceEpoch(stunde, Qt.UTC)))
        f.addRow(contest)
        f.addRow("Contest-Beginn (UTC):", beginn)
        f.addRow(QLabel("Wer seit dem Contest-Beginn im Logbuch steht, wird nicht noch einmal angerufen."))
        knoepfe = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        knoepfe.accepted.connect(dlg.accept)
        knoepfe.rejected.connect(dlg.reject)
        f.addRow(knoepfe)
        self._dialog = dlg                      # für Prüfungen ohne Bedienung
        if dlg.exec_() == QDialog.Accepted:
            m["AutoCallFilter"], m["AutoCallWahl"] = filt.currentData(), wahl.currentData()
            m["AutoCallSnr"], m["AutoCallRufe"] = snr.currentData(), rufe.currentData()
            m["AutoCallPause"], m["AutoCallDauer"] = pause.currentData(), dauer.currentData()
            m["AutoCallContest"] = contest.isChecked()
            m["AutoCallContestAb"] = int(beginn.dateTime().toSecsSinceEpoch())
            a.E.speichern()
            self.jagd._anzeigen()
