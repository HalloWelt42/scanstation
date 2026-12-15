"""Scanstation ohne echten Scanner: ein nachgebauter Einzugsscanner liefert erfundene Seiten.

Zum Ausprobieren der Oberfläche und für Bildschirmfotos ohne echte Briefe:

    SCANSTATION_DATEN=/tmp/scanstation-probe .venv/bin/python tools/vorfuehrung.py --port 8590

Papier einlegen: `curl -X POST 'http://127.0.0.1:8590/vorfuehrung/papier?blaetter=3'`
"""

from __future__ import annotations

import argparse
import io
import random
import re
import sys
from pathlib import Path

import httpx
import uvicorn
from PIL import Image, ImageDraw

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

from scanstation import fundorte  # noqa: E402
from scanstation.geraete import Fund  # noqa: E402
from scanstation.modelle import Herkunft, OrtArt, Vorschlag  # noqa: E402
from scanstation.main import app_bauen, datenordner  # noqa: E402

FAEHIGKEITEN = WURZEL / "tests" / "daten" / "faehigkeiten.xml"
UUID = "00000000-1111-2222-3333-444444444444"
NS = 'xmlns:scan="http://schemas.hp.com/imaging/escl/2011/05/03" xmlns:pwg="http://www.pwg.org/schemas/2010/12/sm"'


def erfundene_seite(nummer: int, breite: int = 1240, hoehe: int = 1754) -> bytes:
    """Eine Seite mit Balken statt Schrift: Kopf, Absätze, manchmal eine Tabelle oder ein Bild."""
    zufall = random.Random(nummer)
    bild = Image.new("RGB", (breite, hoehe), (250, 249, 245))
    stift = ImageDraw.Draw(bild)
    rand, y = 110, 120
    stift.rectangle((rand, y, rand + 420, y + 34), fill=(60, 70, 90))
    y += 110
    art = nummer % 3
    while y < hoehe - 180:
        if art == 1 and 500 < y < 900:
            for zeile in range(6):
                for spalte in range(4):
                    x = rand + spalte * 255
                    stift.rectangle((x, y, x + 240, y + 46), outline=(150, 150, 150), width=2)
                    stift.rectangle((x + 14, y + 17, x + 14 + zufall.randint(80, 200), y + 29), fill=(120, 120, 120))
                y += 46
            y += 60
            continue
        if art == 2 and 450 < y < 600:
            stift.rectangle((rand, y, breite - rand, y + 420), fill=(180, 196, 210))
            stift.ellipse((rand + 120, y + 80, rand + 360, y + 320), fill=(226, 190, 120))
            y += 480
            continue
        for _ in range(zufall.randint(3, 6)):
            stift.rectangle((rand, y, rand + zufall.randint(600, breite - 2 * rand), y + 14), fill=(110, 110, 115))
            y += 38
        y += 40
    aus = io.BytesIO()
    bild.save(aus, "JPEG", quality=80)
    return aus.getvalue()


class Vorfuehrscanner:
    """Antwortet wie der Einzugsscanner über eSCL: 409 ohne Papier, Seiten bis 404."""

    def __init__(self) -> None:
        self.blaetter = 0
        self.gezaehlt = 0
        self.seiten: list[bytes] = []
        self.auftraege = 0

    def __call__(self, r: httpx.Request) -> httpx.Response:
        pfad = r.url.path
        if pfad == "/eSCL/ScannerCapabilities":
            return httpx.Response(200, content=FAEHIGKEITEN.read_bytes())
        if pfad == "/eSCL/ScannerStatus":
            adf = "ScannerAdfLoaded" if self.blaetter else "ScannerAdfEmpty"
            return httpx.Response(200, content=(f"<scan:ScannerStatus {NS}><pwg:State>Idle</pwg:State>"
                                                f"<scan:AdfState>{adf}</scan:AdfState></scan:ScannerStatus>").encode())
        if pfad == "/eSCL/ScanJobs" and r.method == "POST":
            if not self.blaetter:
                return httpx.Response(409)
            beidseitig = "<scan:Duplex>true</scan:Duplex>" in r.content.decode()
            anzahl = self.blaetter * (2 if beidseitig else 1)
            self.seiten = [erfundene_seite(self.gezaehlt + i) for i in range(anzahl)]
            self.gezaehlt += anzahl
            self.blaetter = 0
            self.auftraege += 1
            return httpx.Response(201, headers={"Location": f"/eSCL/ScanJobs/{self.auftraege}/"})
        if re.fullmatch(r"/eSCL/ScanJobs/\d+/NextDocument", pfad):
            if not self.seiten:
                return httpx.Response(404)
            return httpx.Response(200, content=self.seiten.pop(0), headers={"Content-Type": "image/jpeg"})
        if re.fullmatch(r"/eSCL/ScanJobs/\d+/?", pfad) and r.method == "DELETE":
            self.seiten = []
            return httpx.Response(200)
        return httpx.Response(404)


def erfundene_orte() -> None:
    """Laufwerke und Freigaben für die Ortswahl sind erfunden, damit Bilder nichts vom eigenen Rechner zeigen."""
    fundorte.einhaengungen = lambda: []
    fundorte._laufwerke = lambda netz: [Vorschlag(art=OrtArt.ORDNER, herkunft=Herkunft.LAUFWERK, name="Archiv",
                                                  adresse="/Volumes/Archiv", hinweis="Laufwerk")]

    async def heimnetz(art: OrtArt) -> list[Vorschlag]:
        if art == OrtArt.SMB:
            return [Vorschlag(art=art, herkunft=Herkunft.HEIMNETZ, name=f"nas: {n}", adresse=f"smb://nas.local/{n}",
                              hinweis="im Heimnetz") for n in ("scans", "dokumente")]
        return [Vorschlag(art=art, herkunft=Herkunft.HEIMNETZ, name="wolke", adresse="https://wolke.local/dav",
                          hinweis="im Heimnetz")]

    fundorte._heimnetz = heimnetz


def bauen():
    erfundene_orte()
    scanner = Vorfuehrscanner()

    async def suchen() -> list[Fund]:
        return [Fund(name="Probe ADS", host="localhost.", port=59515, txt={"UUID": UUID, "usb_VID": "1273", "ty": "ADS-1800W"}),
                Fund(name="Probe ADS [WLAN]", host="scanner.local.", port=8080,
                     txt={"UUID": UUID, "ty": "ADS-1800W", "adminurl": "http://scanner.local./"})]

    app = app_bauen(datenordner(), scanner=httpx.MockTransport(scanner), suchen=suchen)

    @app.post("/vorfuehrung/papier")
    async def papier(blaetter: int = 3) -> dict:
        scanner.blaetter = max(0, min(blaetter, 50))
        return {"blaetter": scanner.blaetter}

    return app


if __name__ == "__main__":
    argumente = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    argumente.add_argument("--port", type=int, default=8590)
    port = argumente.parse_args().port
    uvicorn.run(bauen(), host="127.0.0.1", port=port, log_level="warning")
