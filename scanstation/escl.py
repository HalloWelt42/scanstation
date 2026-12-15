"""eSCL über HTTP: Fähigkeiten, Zustand, Auftrag, Seiten holen, Abbrechen. Ohne Treiber, gleich über USB (ippusbd des
Macs am Rechner selbst) und WLAN. Abläufe und Messwerte stehen in docs/ESCL.md.

    GET  /eSCL/ScannerCapabilities       Fähigkeiten (XML)
    GET  /eSCL/ScannerStatus             pwg:State Idle|Processing|Stopped, scan:AdfState ScannerAdf…
    POST /eSCL/ScanJobs                  201 mit Location; 409 bei leerem Einzug, aber auch, wenn der Scanner eine
                                         Kombination der Einstellungen nicht annimmt (dann liegt Papier im Einzug)
    GET  <Location>/NextDocument         eine Seite je Abruf, 404 wenn keine mehr kommt
    DELETE <Location>                    Auftrag abbrechen
"""

from __future__ import annotations

import logging
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from urllib.parse import urljoin

import httpx

from .modelle import Einzug, Faehigkeiten, Farbe, ScanEinstellungen, Seiten

logger = logging.getLogger("scanstation")

NS = {"scan": "http://schemas.hp.com/imaging/escl/2011/05/03", "pwg": "http://www.pwg.org/schemas/2010/12/sm"}
ZOLL_300 = 300 / 25.4           # Einheiten (Dreihundertstel Zoll) je Millimeter
A4_BREITE, A4_HOEHE = 2480, 3508

FARBMODUS = {Farbe.AUTO: "scan:AutoColorDetection", Farbe.FARBE: "RGB24", Farbe.GRAU: "Grayscale8", Farbe.SW: "BlackAndWhite1"}
_FARBE_AUS = {v: k for k, v in FARBMODUS.items()}

# Zusätze, die nicht jedes Gerät in ScanSettings annimmt. Lehnt der Scanner einen Auftrag damit ab, stellt die
# Scanstation ihn ohne Zusätze erneut und meldet das (siehe Scanner.auftrag_stellen).
ZUSATZ_LEER = "BlankPageDetectionAndRemoval"
ZUSATZ_ZUSCHNITT = "AutoCrop"
ZUSATZ_DOPPELEINZUG = "MultipickDetection"


class EsclFehler(Exception):
    """Der Scanner hat geantwortet, aber nicht wie erwartet."""


class NichtErreichbar(EsclFehler):
    """Keine Verbindung zum Scanner (Kabel ab, ausgeschaltet, WLAN weg)."""


class EinzugLeer(EsclFehler):
    """409 auf ScanJobs bei leerem Einzug: es wurde kein Auftrag angelegt."""


class Abgelehnt(EsclFehler):
    """4xx auf ScanJobs: die Einstellungen passen dem Scanner nicht."""


class Beschaeftigt(Abgelehnt):
    """409 auf ScanJobs, obwohl Papier im Einzug liegt. Meist fasst der Einzug das Blatt gerade noch; hält es an,
    nimmt der Scanner die Kombination der Einstellungen nicht an."""


@dataclass(frozen=True)
class Status:
    bereit: bool              # pwg:State Idle
    zustand: str              # pwg:State wie gemeldet
    einzug: Einzug


def _text(wurzel: ET.Element, pfad: str) -> str | None:
    e = wurzel.find(pfad, NS)
    return e.text.strip() if e is not None and e.text else None


def status_lesen(xml: bytes) -> Status:
    w = ET.fromstring(xml)
    zustand = _text(w, "pwg:State") or "Unbekannt"
    adf = _text(w, "scan:AdfState") or ""
    if adf in ("ScannerAdfLoaded",):
        einzug = Einzug.BELEGT
    elif adf in ("ScannerAdfEmpty",):
        einzug = Einzug.LEER
    elif adf in ("ScannerAdfJam", "ScannerAdfMispick", "ScannerAdfDuplexPageTooShort", "ScannerAdfDuplexPageTooLong",
                 "ScannerAdfMultipickDetected", "ScannerAdfHatchOpen", "ScannerAdfInputTrayFailed",
                 "ScannerAdfInputTrayOverloaded"):
        einzug = Einzug.STAU
    else:
        einzug = Einzug.UNBEKANNT
    return Status(bereit=zustand == "Idle", zustand=zustand, einzug=einzug)


def adf_meldung(xml: bytes) -> str | None:
    """Klartext zu einer Störung im Einzug, sonst None."""
    adf = _text(ET.fromstring(xml), "scan:AdfState") or ""
    return {
        "ScannerAdfJam": "Papierstau im Einzug",
        "ScannerAdfMispick": "Blatt nicht gegriffen",
        "ScannerAdfMultipickDetected": "Doppeleinzug: zwei Blätter auf einmal",
        "ScannerAdfHatchOpen": "Abdeckung offen",
        "ScannerAdfDuplexPageTooShort": "Blatt zu kurz für beidseitig",
        "ScannerAdfDuplexPageTooLong": "Blatt zu lang für beidseitig",
        "ScannerAdfInputTrayOverloaded": "Einzug zu voll",
    }.get(adf)


def faehigkeiten_lesen(xml: bytes) -> Faehigkeiten:
    w = ET.fromstring(xml)
    simplex = w.find("scan:Adf/scan:AdfSimplexInputCaps", NS)
    duplex = w.find("scan:Adf/scan:AdfDuplexInputCaps", NS)
    teil = simplex if simplex is not None else w.find("scan:Platen/scan:PlatenInputCaps", NS)
    if teil is None:
        raise EsclFehler("Der Scanner meldet weder Einzug noch Vorlagenglas")
    dpi = sorted({int(e.text) for e in teil.findall(".//scan:DiscreteResolution/scan:XResolution", NS) if e.text})
    farben = [_FARBE_AUS[e.text] for e in teil.findall(".//scan:ColorModes/scan:ColorMode", NS) if e.text in _FARBE_AUS]
    formate = sorted({e.text for e in teil.findall(".//scan:DocumentFormatExt", NS) if e.text}
                     | {e.text for e in teil.findall(".//pwg:DocumentFormat", NS) if e.text})
    optionen = {e.text for e in w.findall("scan:Adf/scan:AdfOptions/scan:AdfOption", NS)}

    def mm(knoten: ET.Element | None, feld: str) -> float | None:
        wert = _text(knoten, f"scan:{feld}") if knoten is not None else None
        return round(int(wert) / ZOLL_300, 1) if wert else None

    return Faehigkeiten(
        modell=_text(w, "pwg:MakeAndModel") or "Scanner",
        hersteller=(_text(w, "pwg:MakeAndModel") or "").split(" ")[0] if " " in (_text(w, "pwg:MakeAndModel") or "") else "",
        seriennummer=_text(w, "pwg:SerialNumber"),
        escl=_text(w, "pwg:Version"),
        beidseitig=duplex is not None,
        dpi=dpi,
        farben=farben,
        formate=formate,
        breite_mm=mm(teil, "MaxWidth") or 0,
        laenge_max_mm=mm(teil, "MaxHeight") or 0,
        laenge_max_beidseitig_mm=mm(duplex, "MaxHeight"),
        leere_seiten=_text(w, "scan:BlankPageDetection") == "true",
        zuschnitt=_text(w, "scan:AutoCrop") == "true",
        doppeleinzug="MultipickDetection" in optionen,
    )


def uuid_lesen(xml: bytes) -> str | None:
    return _text(ET.fromstring(xml), "scan:UUID")


def auftrag_xml(e: ScanEinstellungen, f: Faehigkeiten, *, zusaetze: bool = True, farbe_fest: bool = False) -> str:
    """ScanSettings für den Einzug, Bereich A4 (bei breiterem Gerät die volle Breite, Zuschnitt macht der Scanner)."""
    breite = min(A4_BREITE, round(f.breite_mm * ZOLL_300)) if f.breite_mm else A4_BREITE
    dpi = min(f.dpi, key=lambda d: abs(d - e.dpi)) if f.dpi else e.dpi
    gewuenscht = Farbe.FARBE if farbe_fest and e.farbe == Farbe.AUTO else e.farbe
    farbe = gewuenscht if gewuenscht in f.farben else (Farbe.FARBE if Farbe.FARBE in f.farben else f.farben[0])
    beidseitig = e.seiten == Seiten.BEIDSEITIG and f.beidseitig
    teile = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<scan:ScanSettings xmlns:scan="{NS["scan"]}" xmlns:pwg="{NS["pwg"]}">',
        f"<pwg:Version>{f.escl or '2.63'}</pwg:Version>",
        "<scan:Intent>Document</scan:Intent>",
        "<pwg:ScanRegions><pwg:ScanRegion>"
        f"<pwg:Height>{A4_HOEHE}</pwg:Height><pwg:Width>{breite}</pwg:Width>"
        "<pwg:XOffset>0</pwg:XOffset><pwg:YOffset>0</pwg:YOffset>"
        "<pwg:ContentRegionUnits>escl:ThreeHundredthsOfInches</pwg:ContentRegionUnits>"
        "</pwg:ScanRegion></pwg:ScanRegions>",
        "<pwg:InputSource>Feeder</pwg:InputSource>",
        f"<scan:Duplex>{'true' if beidseitig else 'false'}</scan:Duplex>",
        f"<scan:ColorMode>{FARBMODUS[farbe]}</scan:ColorMode>",
        f"<scan:XResolution>{dpi}</scan:XResolution>",
        f"<scan:YResolution>{dpi}</scan:YResolution>",
        "<pwg:DocumentFormat>image/jpeg</pwg:DocumentFormat>",
    ]
    if zusaetze:
        if e.leere_weglassen and f.leere_seiten:
            teile.append(f"<scan:{ZUSATZ_LEER}>true</scan:{ZUSATZ_LEER}>")
        if e.zuschneiden and f.zuschnitt:
            teile.append(f"<scan:{ZUSATZ_ZUSCHNITT}>true</scan:{ZUSATZ_ZUSCHNITT}>")
        if e.doppeleinzug and f.doppeleinzug:
            teile.append(f"<scan:AdfOptions><scan:AdfOption>{ZUSATZ_DOPPELEINZUG}</scan:AdfOption></scan:AdfOptions>")
    teile.append("</scan:ScanSettings>")
    return "\n".join(teile)


class Escl:
    """Ein Zugang zu einem Scanner. `basis` ohne /eSCL, etwa http://localhost:59515."""

    def __init__(self, basis: str, client: httpx.AsyncClient):
        self.basis = basis.rstrip("/")
        self._c = client

    async def _holen(self, pfad: str, *, frist: float = 10.0) -> httpx.Response:
        try:
            return await self._c.get(urljoin(self.basis + "/", pfad.lstrip("/")), timeout=frist)
        except httpx.HTTPError as f:
            raise NichtErreichbar(f"{self.basis}: {type(f).__name__}") from f

    async def faehigkeiten_roh(self) -> bytes:
        r = await self._holen("/eSCL/ScannerCapabilities")
        if r.status_code != 200:
            raise EsclFehler(f"Fähigkeiten: HTTP {r.status_code}")
        return r.content

    async def status_roh(self) -> bytes:
        r = await self._holen("/eSCL/ScannerStatus", frist=5.0)
        if r.status_code != 200:
            raise EsclFehler(f"Zustand: HTTP {r.status_code}")
        return r.content

    async def auftrag(self, xml: str) -> str:
        """Legt einen Auftrag an und gibt seine Adresse zurück (absolut)."""
        try:
            r = await self._c.post(self.basis + "/eSCL/ScanJobs", content=xml.encode(),
                                   headers={"Content-Type": "text/xml"}, timeout=30.0)
        except httpx.HTTPError as f:
            raise NichtErreichbar(f"{self.basis}: {type(f).__name__}") from f
        if r.status_code == 409 and status_lesen(await self.status_roh()).einzug != Einzug.BELEGT:
            raise EinzugLeer("Kein Papier im Einzug")
        if r.status_code != 201 or "location" not in r.headers:
            logger.warning("ScanJobs HTTP %s: %s", r.status_code, r.text[:300].strip() or "ohne Begründung")
            fehler = Beschaeftigt if r.status_code == 409 else Abgelehnt
            raise fehler(f"Auftrag abgelehnt: HTTP {r.status_code}")
        return urljoin(self.basis + "/", r.headers["location"])

    async def naechste_seite(self, auftrag: str) -> bytes | None:
        """Eine Seite; None, wenn keine mehr kommt. Die erste Seite kann dauern (Einzug, Licht), darum lange Frist."""
        try:
            r = await self._c.get(auftrag.rstrip("/") + "/NextDocument", timeout=120.0)
        except httpx.HTTPError as f:
            raise NichtErreichbar(f"{self.basis}: {type(f).__name__}") from f
        if r.status_code == 404:
            return None
        if r.status_code == 503:
            raise EsclFehler("Scanner meldet: gerade nicht verfügbar (503)")
        if r.status_code != 200:
            raise EsclFehler(f"Seite: HTTP {r.status_code}")
        return r.content

    async def abbrechen(self, auftrag: str) -> None:
        try:
            await self._c.delete(auftrag, timeout=10.0)
        except httpx.HTTPError:
            pass
