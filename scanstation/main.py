"""Zusammenbau: Datenordner, Einstellungen, Tresor, Ablage, Ereignisse, Steuerung, Schnittstelle, Oberfläche.

Start: `.venv/bin/uvicorn --factory scanstation.main:app_bauen --host 127.0.0.1 --port 8583` (so trägt sie das
Stellwerk ein; von anderen Geräten aus über einen Vorbau mit https). Der Datenordner kommt aus
SCANSTATION_DATEN (Vorgabe ~/Library/Application Support/Scanstation).
"""

from __future__ import annotations

import logging
import os
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from .ablage import Ablage
from .api import fehler_einhaengen, schnittstelle
from .apps import KOPF, Apps
from .einstellungen import Einstellungsquelle
from .ereignisse import Ereignisse
from .fassung import NUMMER
from .steuerung import Steuerung
from .tresor import Tresor, tresor_waehlen

logger = logging.getLogger("scanstation")
VORGABE_DATEN = Path("~/Library/Application Support/Scanstation")
STATISCH = Path(__file__).parent / "statisch"
# Schrift und Symbole kommen über npm (package.json), ohne Bauschritt: Adresse in der Oberfläche -> Ordner in node_modules
PAKETE = Path(__file__).resolve().parent.parent / "node_modules"
FREMD = {"vendor/fontawesome": PAKETE / "@fortawesome" / "fontawesome-free",
         "vendor/barlow": PAKETE / "@fontsource" / "barlow" / "files"}


def von_aussen(request: Request) -> bool:
    host = request.client.host if request.client else ""
    return "x-forwarded-for" in request.headers or host not in ("127.0.0.1", "::1")


def datenordner() -> Path:
    return Path(os.path.realpath(Path(os.environ.get("SCANSTATION_DATEN", str(VORGABE_DATEN))).expanduser()))


def app_bauen(daten: Path | None = None, *, scanner: httpx.AsyncBaseTransport | None = None,
              suchen: Callable | None = None, tresor: Tresor | None = None, beobachten: bool = True) -> FastAPI:
    """Für Tests: `scanner` ersetzt die Verbindung zu den Scannern, `suchen` die Bonjour-Suche."""
    daten = daten or datenordner()
    daten.mkdir(parents=True, exist_ok=True, mode=0o700)
    quelle = Einstellungsquelle(daten / "einstellungen.json")
    tresor = tresor or tresor_waehlen(daten)
    ablage = Ablage(daten)
    ereignisse = Ereignisse()
    apps = Apps(daten / "apps.json")
    client = httpx.AsyncClient(transport=scanner, timeout=10.0)
    zusatz = {"suchen": suchen} if suchen else {}
    steuerung = Steuerung(quelle.aktuell, ablage, ereignisse, tresor.lesen, client=client, **zusatz)

    @asynccontextmanager
    async def leben(_: FastAPI) -> AsyncIterator[None]:
        if beobachten:
            steuerung.starten()
        yield
        await steuerung.anhalten()
        apps.speichern()
        await client.aclose()

    # Ohne die mitgelieferte Testseite von FastAPI: sie lädt Dateien aus dem Netz. Beschreibung: docs/SCHNITTSTELLE.md
    app = FastAPI(title="Scanstation", version=NUMMER, lifespan=leben, docs_url=None,
                  openapi_url="/api/v1/openapi.json", redoc_url=None)
    app.state.steuerung = steuerung
    # offen im Heimnetz: jede Seite darf die Schnittstelle aus dem Browser rufen
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"],
                       expose_headers=["Location"])

    @app.middleware("http")
    async def nur_hier(request: Request, call_next):
        """Heimnetz aus: Die Schnittstelle antwortet nur noch diesem Mac selbst. Über den Vorbau Weitergereichtes
        (X-Forwarded-For) gilt als fremd, auch wenn es von 127.0.0.1 kommt."""
        if request.url.path.startswith("/api/") and not quelle.aktuell().offen and von_aussen(request):
            return JSONResponse({"detail": "Die Scanstation ist gerade nur an ihrem Mac offen", "nur_hier": True}, 403)
        return await call_next(request)

    @app.middleware("http")
    async def apps_zaehlen(request: Request, call_next):
        name = request.headers.get(KOPF)
        if name and request.url.path.startswith("/api/"):
            apps.gesehen(name, f"{request.method} {request.url.path}")
        return await call_next(request)

    fehler_einhaengen(app)
    app.include_router(schnittstelle(steuerung, quelle, tresor, apps))

    if (STATISCH / "index.html").is_file():
        for adresse, ordner in FREMD.items():
            if ordner.is_dir():
                app.mount(f"/{adresse}", StaticFiles(directory=ordner), name=adresse)
            else:
                logger.warning("%s fehlt: npm install im Ordner der Scanstation", ordner)

        @app.get("/{rest:path}", include_in_schema=False)
        async def oberflaeche(rest: str) -> Response:
            datei = (STATISCH / rest).resolve()
            if rest and datei.is_file() and STATISCH.resolve() in datei.parents:
                return FileResponse(datei)
            return FileResponse(STATISCH / "index.html", headers={"Cache-Control": "no-cache"})
    return app
