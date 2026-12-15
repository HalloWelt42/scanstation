"""Datenmodelle der Scanstation: was die Schnittstelle annimmt und zurückgibt, was in den Dateien steht."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Modell(BaseModel):
    model_config = ConfigDict(extra="forbid")


# -- Scan ---------------------------------------------------------------------------------------------------------

class Seiten(StrEnum):
    EINSEITIG = "einseitig"
    BEIDSEITIG = "beidseitig"


class Farbe(StrEnum):
    AUTO = "auto"
    FARBE = "farbe"
    GRAU = "grau"
    SW = "sw"


class Format(StrEnum):
    JPEG = "jpeg"
    PDF = "pdf"


class Betriebsart(StrEnum):
    AUTOMATISCH = "automatisch"   # scannt von selbst, sobald Papier im Einzug liegt
    KNOPF = "knopf"               # scannt erst auf Anweisung (Knopf in der App oder Schnittstelle)


class ScanEinstellungen(Modell):
    seiten: Seiten = Seiten.BEIDSEITIG
    farbe: Farbe = Farbe.AUTO
    dpi: int = Field(300, ge=75, le=600)
    format: Format = Format.JPEG
    leere_weglassen: bool = True
    zuschneiden: bool = True
    doppeleinzug: bool = True


class ScanAnfrage(Modell):
    """POST /api/v1/scans. Ohne Einstellungen gelten die gespeicherten; `stapel` "neu" beginnt einen neuen Stapel."""
    einstellungen: ScanEinstellungen | None = None
    stapel: Literal["aktuell", "neu"] = "aktuell"
    ziel: str | None = None     # Kennung eines Speicherorts oder "app:<Name>"; ohne gilt das gespeicherte Ziel


# -- Gerät und Zustand --------------------------------------------------------------------------------------------

class Weg(StrEnum):
    USB = "usb"
    WLAN = "wlan"
    HAND = "hand"     # von Hand eingetragene Adresse


class Zugang(Modell):
    """Ein Weg zu einem Scanner (eSCL-Grundadresse ohne /eSCL)."""
    weg: Weg
    adresse: str
    erreichbar: bool = False


class Geraet(Modell):
    kennung: str              # UUID aus eSCL, gleich über USB und WLAN
    name: str
    zugaenge: list[Zugang]
    verwaltung: str | None = None   # Webseite der Geräteverwaltung (nur im WLAN)
    netzname: str | None = None     # Name im Netz, etwa BRW….local


class Einzug(StrEnum):
    BELEGT = "belegt"
    LEER = "leer"
    STAU = "stau"
    UNBEKANNT = "unbekannt"


class Lage(StrEnum):
    KEIN_GERAET = "kein_geraet"
    BEREIT = "bereit"
    SCANNT = "scannt"
    BESCHAEFTIGT = "beschaeftigt"   # Scanner arbeitet, aber nicht für uns
    STOERUNG = "stoerung"


class Fortschritt(Modell):
    stapel: str
    seiten_fertig: int
    beginn: datetime


class Zustand(Modell):
    lage: Lage
    einzug: Einzug
    betriebsart: Betriebsart
    geraet: Geraet | None = None
    weg: Weg | None = None         # über welchen Zugang gerade gesprochen wird
    fortschritt: Fortschritt | None = None
    meldung: str | None = None     # Klartext zur Lage, etwa bei einer Störung
    aktueller_stapel: str | None = None


class Faehigkeiten(Modell):
    modell: str
    hersteller: str
    seriennummer: str | None = None
    firmware: str | None = None
    escl: str | None = None
    beidseitig: bool
    dpi: list[int]
    farben: list[Farbe]
    formate: list[str]
    breite_mm: float
    laenge_max_mm: float
    laenge_max_beidseitig_mm: float | None = None
    leere_seiten: bool = False
    zuschnitt: bool = False
    doppeleinzug: bool = False


# -- Stapel -------------------------------------------------------------------------------------------------------

class Seite(Modell):
    datei: str               # Name in Ordner des Stapels, etwa 0003.jpg
    seite: Literal["vorne", "hinten", "unbekannt"] = "unbekannt"
    bytes: int
    breite: int = 0
    hoehe: int = 0


class Ablage(Modell):
    """Wohin ein Stapel geschrieben wurde."""
    ort: str
    pfad: str
    zeit: datetime


class Abholung(Modell):
    app: str
    zeit: datetime


class Stapel(Modell):
    kennung: str
    beginn: datetime
    einstellungen: ScanEinstellungen
    ziel: str
    seiten: list[Seite] = []
    abgelegt: list[Ablage] = []
    abgeholt: list[Abholung] = []
    offen: bool = True            # neue Scans kommen dazu, bis ein neuer Stapel beginnt

    @property
    def bytes(self) -> int:
        return sum(s.bytes for s in self.seiten)


class StapelSicht(Modell):
    """Stapel mit abgeleiteten Angaben für die Schnittstelle."""
    kennung: str
    beginn: datetime
    einstellungen: ScanEinstellungen
    ziel: str
    seiten: list[Seite]
    abgelegt: list[Ablage]
    abgeholt: list[Abholung]
    offen: bool
    bytes: int
    anzahl: int


class Reihenfolge(Modell):
    seiten: list[int]          # neue Folge als Nummern ab 1


class ZielWahl(Modell):
    ziel: str                  # "ablage", "app:<Name>" oder Kennung eines Speicherorts


class Drehen(Modell):
    grad: Literal[90, 180, 270] = 90


class LoeschVorschau(Modell):
    """Was ein Löschen träfe; erst mit `bestaetigt=true` wird gelöscht."""
    stapel: str
    seiten: list[str]
    bytes: int
    pfade: list[str]
    bleibt: list[str]          # Kopien an Speicherorten, die nicht mitgelöscht werden


class Abgeholt(Modell):
    app: str = Field(min_length=1, max_length=60)


# -- Speicherorte -------------------------------------------------------------------------------------------------

class OrtArt(StrEnum):
    ORDNER = "ordner"     # Ordner am Rechner, auch externes Laufwerk unter /Volumes
    SMB = "smb"           # Freigabe am NAS
    WEBDAV = "webdav"


class OrtDaten(Modell):
    """Ein Speicherort, wie er angelegt oder geändert wird. Das Passwort wird nie zurückgegeben."""
    name: str = Field(min_length=1, max_length=60)
    art: OrtArt
    adresse: str = Field(min_length=1)        # Pfad, smb://server/freigabe/ordner oder https://…
    benutzer: str | None = None
    passwort: str | None = None               # nur beim Anlegen oder Ändern; None heißt: unverändert
    muster: str = "{jahr}/{monat}/{tag} {uhrzeit}"
    standard: bool = False


class Ort(Modell):
    kennung: str
    name: str
    art: OrtArt
    adresse: str
    benutzer: str | None = None
    hat_passwort: bool = False
    muster: str
    standard: bool = False


class Herkunft(StrEnum):
    """Woher ein Vorschlag für einen Speicherort stammt; die Oberfläche wählt danach das Symbol."""
    PERSOENLICH = "persoenlich"     # Benutzerordner und seine üblichen Ordner
    LAUFWERK = "laufwerk"           # angeschlossenes Laufwerk
    NETZLAUFWERK = "netzlaufwerk"   # im System verbundene Freigabe
    HEIMNETZ = "heimnetz"           # per Bonjour gefundener Server


class Vorschlag(Modell):
    art: OrtArt
    herkunft: Herkunft
    name: str
    adresse: str
    benutzer: str | None = None
    hinweis: str


class OrdnerEintrag(Modell):
    name: str
    pfad: str


class Ordnerblick(Modell):
    """Ein Ordner am Rechner der Scanstation mit seinen Unterordnern (Dateien zeigt die Wahl nicht)."""
    pfad: str
    anzeige: str                    # Pfad mit ~ für den Benutzerordner
    oben: str | None
    ordner: list[OrdnerEintrag]
    schreibbar: bool


class OrdnerNeu(Modell):
    pfad: str
    name: str = Field(min_length=1, max_length=120)


class OrtStand(Modell):
    erreichbar: bool
    frei_bytes: int | None = None
    gesamt_bytes: int | None = None
    schreiben_geprueft: bool = False
    meldung: str | None = None


class OrtSicht(Ort):
    stand: OrtStand


# -- Einstellungen und Apps ---------------------------------------------------------------------------------------

class Einstellungen(Modell):
    scan: ScanEinstellungen = ScanEinstellungen()
    betriebsart: Betriebsart = Betriebsart.AUTOMATISCH
    ziel: str = "ablage"                      # Kennung eines Speicherorts, "ablage" (nur hier) oder "app:<Name>"
    scanner: list[str] = []                   # feste Adressen zusätzlich zur Suche, etwa http://scanner.lan:8080
    abfrage_s: float = Field(1.0, ge=0.3, le=10)   # wie oft der Einzug abgefragt wird
    warten_nach_ende_s: float = Field(4.0, ge=0, le=60)   # Ruhe nach einem Scan, bevor Automatik neu startet
    einzug_ruhe_s: float = Field(1.5, ge=0, le=10)        # nach dem Einlegen warten, bis der Einzug das Blatt gefasst hat
    belegt_versuche: int = Field(4, ge=1, le=10)          # so oft wird ein Auftrag gestellt, solange der Scanner 409 meldet
    belegt_pause_s: float = Field(1.5, ge=0.2, le=10)     # Pause zwischen diesen Versuchen
    orte: list[Ort] = []
    offen: bool = True                        # Schnittstelle im Heimnetz offen; aus: nur noch an diesem Mac


class EinstellungenAenderung(Modell):
    scan: ScanEinstellungen | None = None
    betriebsart: Betriebsart | None = None
    ziel: str | None = None
    scanner: list[str] | None = None
    abfrage_s: float | None = Field(None, ge=0.3, le=10)
    warten_nach_ende_s: float | None = Field(None, ge=0, le=60)
    einzug_ruhe_s: float | None = Field(None, ge=0, le=10)
    belegt_versuche: int | None = Field(None, ge=1, le=10)
    belegt_pause_s: float | None = Field(None, ge=0.2, le=10)
    offen: bool | None = None


class App(Modell):
    name: str
    zuletzt: datetime
    anfragen: int
    letzte_aktion: str


class Ereignis(Modell):
    art: Literal["zustand", "seite", "stapel", "fehler", "orte"]
    daten: dict
