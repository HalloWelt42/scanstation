"""Nachgebauter eSCL-Scanner (httpx.MockTransport) und eine Scanstation dagegen, mit eigenem Datenordner."""

from __future__ import annotations

import io
import re
from pathlib import Path

import httpx
import pytest
from PIL import Image

from scanstation.geraete import Fund
from scanstation.main import app_bauen
from scanstation.tresor import Dateitresor

DATEN = Path(__file__).parent / "daten"
UUID = "00000000-1111-2222-3333-444444444444"


def jpeg(farbe: int, breite: int = 248, hoehe: int = 351) -> bytes:
    aus = io.BytesIO()
    Image.new("L", (breite, hoehe), farbe).save(aus, "JPEG")
    return aus.getvalue()


class NachgebauterScanner:
    """Verhält sich wie der Einzugsscanner: 409 ohne Papier, Seiten bis 404, Auftrag zum Abbrechen."""

    def __init__(self) -> None:
        self.blaetter = 0                 # Blätter im Einzug
        self.zusaetze_ablehnen = False    # 400 auf ScanSettings mit Zusätzen
        self.beschaeftigt = 0             # so viele Aufträge noch mit 409 beantworten, obwohl Papier liegt
        self.lehnt_409_ab: str | None = None   # Auftrag mit diesem Text immer mit 409 ablehnen, auch mit Papier
        self.auftraege: list[str] = []    # gesendete ScanSettings
        self.abgebrochen = 0
        self.erreichbar = True
        self._seiten: list[bytes] = []

    def __call__(self, r: httpx.Request) -> httpx.Response:
        if not self.erreichbar:
            raise httpx.ConnectError("aus", request=r)
        pfad = r.url.path
        if pfad == "/eSCL/ScannerCapabilities":
            return httpx.Response(200, content=(DATEN / "faehigkeiten.xml").read_bytes())
        if pfad == "/eSCL/ScannerStatus":
            adf = "ScannerAdfLoaded" if self.blaetter else "ScannerAdfEmpty"
            return httpx.Response(200, content=(
                '<scan:ScannerStatus xmlns:scan="http://schemas.hp.com/imaging/escl/2011/05/03" '
                'xmlns:pwg="http://www.pwg.org/schemas/2010/12/sm"><pwg:State>Idle</pwg:State>'
                f"<scan:AdfState>{adf}</scan:AdfState></scan:ScannerStatus>").encode())
        if pfad == "/eSCL/ScanJobs" and r.method == "POST":
            xml = r.content.decode()
            self.auftraege.append(xml)
            if self.zusaetze_ablehnen and "BlankPageDetectionAndRemoval" in xml:
                return httpx.Response(400)
            if not self.blaetter:
                return httpx.Response(409)
            if self.beschaeftigt:
                self.beschaeftigt -= 1
                return httpx.Response(409)
            if self.lehnt_409_ab and self.lehnt_409_ab in xml:
                return httpx.Response(409)
            beidseitig = "<scan:Duplex>true</scan:Duplex>" in xml
            self._seiten = [jpeg(40 + i * 20) for i in range(self.blaetter * (2 if beidseitig else 1))]
            self.blaetter = 0
            return httpx.Response(201, headers={"Location": f"/eSCL/ScanJobs/{len(self.auftraege)}/"})
        if re.fullmatch(r"/eSCL/ScanJobs/\d+/NextDocument", pfad):
            if not self._seiten:
                return httpx.Response(404)
            return httpx.Response(200, content=self._seiten.pop(0), headers={"Content-Type": "image/jpeg"})
        if re.fullmatch(r"/eSCL/ScanJobs/\d+/?", pfad) and r.method == "DELETE":
            self.abgebrochen += 1
            self._seiten = []
            return httpx.Response(200)
        return httpx.Response(404)


@pytest.fixture
def scanner() -> NachgebauterScanner:
    return NachgebauterScanner()


@pytest.fixture
def funde() -> list[Fund]:
    return [Fund(name="Probe ADS", host="localhost.", port=59515, txt={"UUID": UUID, "usb_VID": "1273", "ty": "ADS-1800W"}),
            Fund(name="Probe ADS [ABC]", host="scanner.local.", port=8080,
                 txt={"UUID": UUID, "ty": "Brother ADS-1800W", "adminurl": "http://scanner.local./"})]


@pytest.fixture
def app(tmp_path: Path, scanner: NachgebauterScanner, funde: list[Fund]):
    async def suchen():
        return funde
    # Ruhe nach dem Einlegen aus: die Tests beobachten einmal und erwarten den Scan sofort (eigener Test für die Ruhe)
    (tmp_path / "einstellungen.json").write_text('{"einzug_ruhe_s": 0, "belegt_pause_s": 0.2}')
    return app_bauen(tmp_path, scanner=httpx.MockTransport(scanner), suchen=suchen,
                     tresor=Dateitresor(tmp_path / "pw.json"), beobachten=False)


@pytest.fixture
async def client(app):
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
            yield c
