"""Steuerung: hält den Scanner im Blick, startet Scans (von Hand, über die Schnittstelle oder von selbst) und legt
fertige Stapel an ihrem Ziel ab. Genau ein Scan läuft zur Zeit.

Ablauf in der Beobachtung (alle `abfrage_s` Sekunden):
- kein Gerät oder Zugang gestört: neu suchen (USB-Port wechselt je Einstecken), nächsten Zugang versuchen
- Zustand lesen, bei Änderung ein Ereignis "zustand"
- Automatik: Einzug seit `einzug_ruhe_s` belegt, Scanner frei, kein Scan läuft, nicht gesperrt: Scan starten. Die Ruhe
  braucht der Einzug, um das Blatt zu fassen; davor meldet der Scanner auf einen Auftrag 409. Nach jedem Scan (auch nach
  einem Fehler) bleibt die Automatik gesperrt, bis der Einzug einmal leer war. So läuft bei einem Stau oder einem
  liegengebliebenen Blatt keine Schleife.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

import httpx

from . import escl, geraete
from .ablage import Ablage, sicht
from .ereignisse import Ereignisse
from .modelle import (Ablage as AblageEintrag, Betriebsart, Einstellungen, Einzug, Faehigkeiten, Fortschritt, Geraet,
                      Farbe, Lage, ScanAnfrage, ScanEinstellungen, Seiten, Stapel, Zugang, Zustand)
from .orte import OrtFehler, speicher, unterordner

logger = logging.getLogger("scanstation")
SUCHE_ALLE_S = 30.0


class ScanLaeuft(Exception):
    pass


class KeinScanner(Exception):
    pass


@dataclass(frozen=True)
class Stufe:
    """Wie vollständig ein Auftrag gestellt wird. Manche Scanner nehmen über das Netz nicht alles an, was sie
    in ihren Fähigkeiten nennen, und antworten dann mit 409 oder 400."""
    zusaetze: bool          # Leerseiten, Zuschnitt, Doppeleinzug
    farbe_fest: bool        # automatische Farberkennung durch Farbe ersetzen
    hinweis: str | None


STUFEN = [
    Stufe(zusaetze=True, farbe_fest=False, hinweis=None),
    Stufe(zusaetze=False, farbe_fest=False,
          hinweis="Scanner nimmt Leerseiten, Zuschnitt und Doppeleinzug nicht über das Netz an"),
    Stufe(zusaetze=False, farbe_fest=True,
          hinweis="Scanner nimmt Leerseiten, Zuschnitt, Doppeleinzug und die automatische Farbe nicht über das Netz an, "
                  "scannt darum in Farbe"),
]


class Steuerung:
    def __init__(self, einstellungen: Callable[[], Einstellungen], ablage: Ablage, ereignisse: Ereignisse,
                 passwort: Callable[[str], str | None], *, client: httpx.AsyncClient,
                 suchen: Callable[[], object] = geraete.suchen):
        self._e = einstellungen
        self.ablage = ablage
        self.ereignisse = ereignisse
        self._passwort = passwort
        self._client = client
        self._suchen = suchen
        self.geraete: list[Geraet] = []
        self.geraet: Geraet | None = None
        self.zugang: Zugang | None = None
        self.faehigkeiten: Faehigkeiten | None = None
        self.stufe = 0                   # erste Stufe aus STUFEN, die der Scanner für Aufträge annimmt
        self.einzug = Einzug.UNBEKANNT
        self.lage = Lage.KEIN_GERAET
        self.meldung: str | None = None
        self.fortschritt: Fortschritt | None = None
        self._scan: asyncio.Task | None = None
        self._auftrag: str | None = None
        self._gesperrt = False
        self._belegt_seit: float | None = None   # seit wann der Einzug durchgehend belegt ist
        self._letzte_suche = 0.0
        self._beobachter: asyncio.Task | None = None
        self._letzter_zustand: str = ""

    # -- Lebenslauf ------------------------------------------------------------------------------------------------

    def starten(self) -> None:
        self._beobachter = asyncio.create_task(self._beobachten(), name="beobachten")

    async def anhalten(self) -> None:
        for t in (self._beobachter, self._scan):
            if t:
                t.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await t

    # -- Zustand ---------------------------------------------------------------------------------------------------

    def zustand(self) -> Zustand:
        offen = self.ablage.offener()
        return Zustand(lage=self.lage, einzug=self.einzug, betriebsart=self._e().betriebsart, geraet=self.geraet,
                       weg=self.zugang.weg if self.zugang else None, fortschritt=self.fortschritt,
                       meldung=self.meldung, aktueller_stapel=offen.kennung if offen else None)

    def _melden_wenn_neu(self) -> None:
        z = self.zustand()
        roh = z.model_dump_json()
        if roh != self._letzter_zustand:
            self._letzter_zustand = roh
            self.ereignisse.melden("zustand", z.model_dump(mode="json"))

    def _escl(self) -> escl.Escl:
        if not self.zugang:
            raise KeinScanner("Kein Scanner gefunden")
        return escl.Escl(self.zugang.adresse, self._client)

    # -- Suche und Zugang ------------------------------------------------------------------------------------------

    async def suchen(self) -> list[Geraet]:
        self._letzte_suche = time.monotonic()
        funde = await self._suchen()
        feste: list[tuple[str, str | None]] = []
        for adresse in self._e().scanner:
            try:
                uuid = escl.uuid_lesen(await escl.Escl(adresse, self._client).faehigkeiten_roh())
            except escl.EsclFehler:
                uuid = None
            feste.append((adresse, uuid))
        self.geraete = geraete.zusammenlegen(funde, feste)
        return self.geraete

    async def _verbinden(self) -> bool:
        """Erstes Gerät, erster erreichbarer Zugang (USB vor WLAN vor Hand). Merkt sich die Fähigkeiten."""
        for g in self.geraete:
            for z in g.zugaenge:
                try:
                    roh = await escl.Escl(z.adresse, self._client).faehigkeiten_roh()
                    f = escl.faehigkeiten_lesen(roh)
                except escl.EsclFehler:
                    z.erreichbar = False
                    continue
                z.erreichbar = True
                if self.geraet is None or self.geraet.kennung != g.kennung:
                    self.stufe = 0
                self.geraet, self.zugang, self.faehigkeiten = g, z, f
                logger.info("Scanner %s über %s (%s)", g.name, z.weg, z.adresse)
                return True
        self.geraet = self.zugang = self.faehigkeiten = None
        return False

    async def _beobachten(self) -> None:
        while True:
            try:
                await self._einmal_beobachten()
            except asyncio.CancelledError:
                raise
            except Exception:   # noqa: BLE001 - die Beobachtung darf nie enden
                logger.exception("Beobachtung")
            await asyncio.sleep(self._e().abfrage_s)

    async def _einmal_beobachten(self) -> None:
        if self.zugang is None:
            if time.monotonic() - self._letzte_suche > (2.0 if not self.geraete else SUCHE_ALLE_S) or not self.geraete:
                await self.suchen()
            if not await self._verbinden():
                self.lage, self.einzug = Lage.KEIN_GERAET, Einzug.UNBEKANNT
                self.meldung = "Kein Scanner gefunden. Eingeschaltet und per USB oder WLAN verbunden?"
                self._melden_wenn_neu()
                return
        try:
            roh = await self._escl().status_roh()
        except escl.EsclFehler:
            if self._scan is None:
                self.zugang = None          # beim nächsten Mal neu suchen und verbinden
            return
        st = escl.status_lesen(roh)
        self.einzug = st.einzug
        if self._scan is not None:
            self.lage = Lage.SCANNT
        elif st.einzug == Einzug.STAU:
            self.lage, self.meldung = Lage.STOERUNG, escl.adf_meldung(roh) or "Störung im Einzug"
        elif not st.bereit:
            self.lage = Lage.BESCHAEFTIGT
        else:
            self.lage = Lage.BEREIT
            if self.meldung and self.meldung.startswith(("Kein Scanner", "Papierstau", "Störung", "Blatt", "Abdeckung",
                                                         "Doppeleinzug", "Einzug zu voll")):
                self.meldung = None
        if st.einzug == Einzug.LEER:
            self._gesperrt = False
        jetzt = time.monotonic()
        self._belegt_seit = (self._belegt_seit or jetzt) if st.einzug == Einzug.BELEGT else None
        self._melden_wenn_neu()
        ruhig = self._belegt_seit is not None and jetzt - self._belegt_seit >= self._e().einzug_ruhe_s
        if (self._e().betriebsart == Betriebsart.AUTOMATISCH and self.lage == Lage.BEREIT
                and st.einzug == Einzug.BELEGT and ruhig and not self._gesperrt and self._scan is None):
            logger.info("Automatik: Papier im Einzug, Scan startet")
            await self.scannen(ScanAnfrage())

    # -- Scannen ---------------------------------------------------------------------------------------------------

    async def scannen(self, anfrage: ScanAnfrage) -> str:
        """Startet einen Scan im Hintergrund und gibt die Kennung des Stapels zurück, in den er geht. Ein neuer Stapel
        wird vorher angelegt, damit die Kennung sofort feststeht."""
        if self._scan is not None:
            raise ScanLaeuft("Es läuft schon ein Scan")
        if self.zugang is None or self.faehigkeiten is None:
            raise KeinScanner("Kein Scanner gefunden")
        e = self._e()
        einstellungen = anfrage.einstellungen or e.scan
        offen = self.ablage.offener()
        self._gesperrt = True
        if anfrage.stapel == "aktuell" and offen is not None:
            stapel = offen
        else:
            stapel = await self.ablage.neu(einstellungen, anfrage.ziel or e.ziel)
            self.ereignisse.melden("stapel", sicht(stapel).model_dump(mode="json"))
        self.fortschritt = Fortschritt(stapel=stapel.kennung, seiten_fertig=0, beginn=datetime.now().astimezone())
        self._scan = asyncio.create_task(self._scan_lauf(stapel.kennung, einstellungen), name="scan")
        return stapel.kennung

    async def abbrechen(self) -> bool:
        if self._scan is None:
            return False
        if self._auftrag:
            await self._escl().abbrechen(self._auftrag)
        self._scan.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await self._scan
        return True

    async def _scan_lauf(self, kennung: str, einstellungen: ScanEinstellungen) -> None:
        self.lage = Lage.SCANNT
        self.meldung = None
        try:
            self._melden_wenn_neu()
            stapel = self.ablage.lesen(kennung)
            await self._seiten_holen(stapel, einstellungen)
            stapel = self.ablage.lesen(kennung)
            await self._ablegen(stapel)
        except asyncio.CancelledError:
            self.meldung = "Scan abgebrochen"
            raise
        except escl.EinzugLeer:
            self.meldung = "Kein Papier im Einzug"
            self.ereignisse.melden("fehler", {"meldung": self.meldung})
        except (escl.EsclFehler, KeinScanner) as f:
            self.meldung = f"Scan gestört: {f}"
            self.ereignisse.melden("fehler", {"meldung": self.meldung})
            logger.warning("Scan gestört: %s", f)
        finally:
            self._scan = None
            self._auftrag = None
            self.fortschritt = None
            self.lage = Lage.BEREIT if self.zugang else Lage.KEIN_GERAET
            if kennung:
                with contextlib.suppress(Exception):
                    self.ereignisse.melden("stapel", sicht(self.ablage.lesen(kennung)).model_dump(mode="json"))
            self._melden_wenn_neu()

    async def _auftrag_stellen(self, einstellungen: ScanEinstellungen) -> str:
        """Stellt den Auftrag; lehnt der Scanner ab, mit der nächsten einfacheren Stufe. Die erste angenommene Stufe
        merkt sich die Steuerung für dieses Gerät, damit nicht jeder Scan erst abgelehnt wird."""
        assert self.faehigkeiten
        e = self._escl()
        abgelehnt: escl.Abgelehnt | None = None
        for i, stufe in enumerate(STUFEN[self.stufe:], start=self.stufe):
            if stufe.farbe_fest and einstellungen.farbe != Farbe.AUTO:
                continue        # gleicher Auftrag wie die Stufe davor
            xml = escl.auftrag_xml(einstellungen, self.faehigkeiten, zusaetze=stufe.zusaetze, farbe_fest=stufe.farbe_fest)
            try:
                auftrag = await self._auftrag_mit_geduld(e, xml)
            except escl.Abgelehnt as f:
                abgelehnt = f
                logger.warning("Scanner lehnt Auftrag ab (Stufe %d), nächste Stufe", i)
                continue
            self.stufe = i
            self.meldung = stufe.hinweis
            return auftrag
        raise escl.Abgelehnt(f"Scanner lehnt den Auftrag ab, auch in der einfachsten Form ({abgelehnt})")

    async def _auftrag_mit_geduld(self, e: escl.Escl, xml: str) -> str:
        """Meldet der Scanner 409, obwohl Papier liegt, ist er oft nur kurz beschäftigt: dann denselben Auftrag
        nach einer Pause wieder stellen, bis `belegt_versuche` erreicht ist."""
        versuche = self._e().belegt_versuche
        for versuch in range(1, versuche + 1):
            try:
                return await e.auftrag(xml)
            except escl.Beschaeftigt:
                if versuch == versuche:
                    raise
                logger.info("Scanner beschäftigt, Auftrag gleich noch einmal (%d von %d)", versuch + 1, versuche)
                await asyncio.sleep(self._e().belegt_pause_s)
        raise AssertionError("unerreichbar")

    @property
    def zusaetze_ok(self) -> bool:
        return STUFEN[self.stufe].zusaetze

    async def _seiten_holen(self, stapel: Stapel, einstellungen: ScanEinstellungen) -> None:
        self._auftrag = await self._auftrag_stellen(einstellungen)
        beidseitig = einstellungen.seiten == Seiten.BEIDSEITIG and bool(self.faehigkeiten and self.faehigkeiten.beidseitig)
        # Seitenangabe nur, wenn sie sicher ist: lässt der Scanner leere Seiten weg, stimmt der Wechsel nicht mehr
        sicher = not (einstellungen.leere_weglassen and self.zusaetze_ok)
        n = 0
        while True:
            daten = await self._escl().naechste_seite(self._auftrag)
            if daten is None:
                break
            art = ("vorne" if n % 2 == 0 else "hinten") if beidseitig and sicher else ("vorne" if not beidseitig else "unbekannt")
            seite = await self.ablage.seite_anhaengen(stapel.kennung, daten, art)
            n += 1
            if self.fortschritt:
                self.fortschritt = self.fortschritt.model_copy(update={"seiten_fertig": n})
            self.ereignisse.melden("seite", {"stapel": stapel.kennung, "nummer": len(self.ablage.lesen(stapel.kennung).seiten),
                                             "seite": seite.model_dump(mode="json")})
            self._melden_wenn_neu()

    # -- Ablegen ---------------------------------------------------------------------------------------------------

    async def _ablegen(self, stapel: Stapel) -> None:
        """Schreibt den ganzen Stapel an seinen Speicherort (bei weiteren Scans in denselben Ordner). Ziele "ablage"
        und "app:<Name>" bleiben hier; Apps holen über die Schnittstelle ab."""
        if not stapel.seiten or stapel.ziel == "ablage" or stapel.ziel.startswith("app:"):
            return
        await self.ablegen(stapel.kennung, stapel.ziel)

    async def ablegen(self, kennung: str, ort_kennung: str) -> AblageEintrag:
        """Der Unterordner folgt aus Muster und Beginn des Stapels, weitere Scans desselben Stapels landen also im
        selben Ordner und überschreiben die Seiten in neuer Folge."""
        ort = next((o for o in self._e().orte if o.kennung == ort_kennung), None)
        if ort is None:
            raise OrtFehler("Speicherort gibt es nicht mehr")
        stapel = self.ablage.lesen(kennung)
        frueher = next((a for a in stapel.abgelegt if a.ort == ort.kennung), None)
        rel = unterordner(ort.muster, stapel.beginn, stapel.kennung)
        if stapel.einstellungen.format.value == "pdf":
            pdf = await asyncio.to_thread(self.ablage.pdf, kennung)
            datei = self.ablage.ordner / kennung / "Stapel.pdf"
            datei.write_bytes(pdf)
            dateien = [(f"Scan {stapel.beginn:%Y-%m-%d %H-%M}.pdf", datei)]
        else:
            dateien = self.ablage.dateien(kennung)
        try:
            pfad = await speicher(ort, self._passwort(ort.kennung)).ablegen(rel, dateien)
        except OrtFehler as f:
            self.meldung = f"Ablegen in {ort.name} ging nicht: {f}"
            self.ereignisse.melden("fehler", {"meldung": self.meldung, "stapel": kennung})
            raise
        eintrag = AblageEintrag(ort=ort.kennung, pfad=pfad, zeit=datetime.now().astimezone())
        if frueher is None or frueher.pfad != pfad:
            await self.ablage.abgelegt(kennung, eintrag)
        self.ereignisse.melden("stapel", sicht(self.ablage.lesen(kennung)).model_dump(mode="json"))
        return eintrag
