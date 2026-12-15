"""Offene Schnittstelle /api/v1 für alle Geräte und Apps im Heimnetz (ohne Anmeldung, so entschieden). Beschreibung für
Menschen in docs/SCHNITTSTELLE.md; die Maschinenbeschreibung liefert FastAPI unter /api/v1/openapi.json.

Löschen (Stapel, Seiten, Speicherorte) geht nur in zwei Schritten: ohne `bestaetigt=true` antwortet die Schnittstelle
mit 428 und der Vorschau dessen, was gelöscht würde."""

from __future__ import annotations

import asyncio
import json
import os
from datetime import datetime
from collections.abc import AsyncIterator

from fastapi import APIRouter, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse

from .ablage import NichtGefunden, sicht
from .apps import Apps
from .einstellungen import Einstellungsquelle
from .escl import EsclFehler
from .fassung import fassung
from .modelle import (Abgeholt, Drehen, ZielWahl, Einstellungen, ScanEinstellungen, EinstellungenAenderung, Ort, OrtDaten, OrtSicht, OrtStand,
                      OrdnerNeu, Ordnerblick, OrtArt, Reihenfolge, ScanAnfrage, StapelSicht, Vorschlag)
from . import fundorte
from .orte import OrtFehler, neue_kennung, speicher, unterordner
from .steuerung import KeinScanner, ScanLaeuft, Steuerung
from .tresor import Tresor

PRUEF_FRIST_S = 8.0
RUHE_S = 15.0


def _nummern(text: str | None) -> list[int] | None:
    if text is None:
        return None
    try:
        return [int(t) for t in text.split(",") if t.strip()]
    except ValueError:
        raise HTTPException(422, "Seiten als Nummern mit Komma angeben, etwa 1,3") from None


def fehler_einhaengen(app: FastAPI) -> None:
    @app.exception_handler(NichtGefunden)
    async def _ng(_: Request, f: NichtGefunden) -> JSONResponse:
        return JSONResponse({"detail": f"Nicht gefunden: {f}"}, 404)

    @app.exception_handler(ScanLaeuft)
    async def _sl(_: Request, f: ScanLaeuft) -> JSONResponse:
        return JSONResponse({"detail": str(f)}, 409)

    @app.exception_handler(KeinScanner)
    async def _ks(_: Request, f: KeinScanner) -> JSONResponse:
        return JSONResponse({"detail": str(f)}, 503)

    @app.exception_handler(OrtFehler)
    async def _of(_: Request, f: OrtFehler) -> JSONResponse:
        return JSONResponse({"detail": str(f)}, 502)

    @app.exception_handler(EsclFehler)
    async def _ef(_: Request, f: EsclFehler) -> JSONResponse:
        return JSONResponse({"detail": f"Scanner: {f}"}, 502)


def schnittstelle(st: Steuerung, quelle: Einstellungsquelle, tresor: Tresor, apps: Apps) -> APIRouter:
    r = APIRouter(prefix="/api/v1")

    def orte_melden() -> None:
        st.ereignisse.melden("orte", {})

    # -- Allgemeines ------------------------------------------------------------------------------------------------

    @r.get("/stand")
    async def stand() -> dict:
        """`adresse` ist der Name im Heimnetz (SCANSTATION_ADRESSE), unter dem andere Geräte die Scanstation finden."""
        return {"name": "Scanstation", "fassung": fassung(), "zuhoerer": st.ereignisse.anzahl,
                "adresse": os.environ.get("SCANSTATION_ADRESSE") or None}

    @r.get("/zustand")
    async def zustand():
        return st.zustand()

    @r.get("/faehigkeiten")
    async def faehigkeiten():
        if st.faehigkeiten is None:
            raise KeinScanner("Kein Scanner gefunden")
        return st.faehigkeiten

    @r.get("/geraete")
    async def geraete():
        return st.geraete

    @r.post("/geraete/suchen")
    async def geraete_suchen():
        st.zugang = None
        return await st.suchen()

    @r.get("/apps")
    async def apps_liste():
        return apps.alle()

    # -- Einstellungen ----------------------------------------------------------------------------------------------

    def ziel_pruefen(ziel: str, e: Einstellungen) -> None:
        if ziel == "ablage" or ziel.startswith("app:") and len(ziel) > 4:
            return
        if not any(o.kennung == ziel for o in e.orte):
            raise HTTPException(422, f"Ziel {ziel!r} gibt es nicht: ablage, app:<Name> oder ein Speicherort")

    @r.get("/einstellungen")
    async def einstellungen_lesen() -> Einstellungen:
        return quelle.aktuell()

    @r.get("/einstellungen/vorgabe")
    async def einstellungen_vorgabe() -> ScanEinstellungen:
        """Scan-Einstellungen ab Werk; die Taste Standard setzt sie über PATCH /einstellungen."""
        return ScanEinstellungen()

    @r.patch("/einstellungen")
    async def einstellungen_aendern(a: EinstellungenAenderung) -> Einstellungen:
        def mischen(alt: dict, neu: dict) -> dict:
            return {**alt, **{k: mischen(alt[k], v) if isinstance(v, dict) and isinstance(alt.get(k), dict) else v
                              for k, v in neu.items() if v is not None}}

        neu = Einstellungen.model_validate(mischen(quelle.aktuell().model_dump(), a.model_dump(exclude_unset=True)))
        ziel_pruefen(neu.ziel, neu)
        gespeichert = quelle.speichern(neu)
        if a.scanner is not None:
            st.zugang = None
        st.ereignisse.melden("zustand", st.zustand().model_dump(mode="json"))
        return gespeichert

    # -- Scannen ------------------------------------------------------------------------------------------------------

    @r.post("/scans", status_code=202)
    async def scan_starten(a: ScanAnfrage | None = None) -> dict:
        a = a or ScanAnfrage()
        if a.ziel:
            ziel_pruefen(a.ziel, quelle.aktuell())
        kennung = await st.scannen(a)
        return {"stapel": kennung}

    @r.delete("/scans/aktuell")
    async def scan_abbrechen() -> dict:
        return {"abgebrochen": await st.abbrechen()}

    # -- Stapel -------------------------------------------------------------------------------------------------------

    @r.get("/stapel")
    async def stapel_liste(ziel: str | None = None, nicht_abgeholt_von: str | None = None) -> list[StapelSicht]:
        """`ziel=app:Klartext&nicht_abgeholt_von=Klartext` ist das Abholfach einer App."""
        alle = st.ablage.alle()
        if ziel:
            alle = [s for s in alle if s.ziel == ziel]
        if nicht_abgeholt_von:
            alle = [s for s in alle if not any(a.app == nicht_abgeholt_von for a in s.abgeholt)]
        return [sicht(s) for s in alle]

    @r.post("/stapel", status_code=201)
    async def stapel_neu() -> StapelSicht:
        e = quelle.aktuell()
        s = await st.ablage.neu(e.scan, e.ziel)
        st.ereignisse.melden("stapel", sicht(s).model_dump(mode="json"))
        return sicht(s)

    @r.get("/stapel/{kennung}")
    async def stapel_lesen(kennung: str) -> StapelSicht:
        return sicht(st.ablage.lesen(kennung))

    @r.get("/stapel/{kennung}/seiten/{nummer}")
    async def seite(kennung: str, nummer: int) -> FileResponse:
        return FileResponse(st.ablage.seite_datei(kennung, nummer), media_type="image/jpeg",
                            filename=f"Seite-{nummer:03d}.jpg")

    @r.get("/stapel/{kennung}/vorschau/{nummer}")
    async def vorschau(kennung: str, nummer: int) -> FileResponse:
        return FileResponse(st.ablage.seite_datei(kennung, nummer, vorschau=True), media_type="image/jpeg",
                            headers={"Cache-Control": "no-cache"})

    @r.get("/stapel/{kennung}/pdf")
    async def pdf(kennung: str) -> Response:
        s = st.ablage.lesen(kennung)
        daten = await asyncio.to_thread(st.ablage.pdf, kennung)
        name = f"Scan {s.beginn:%Y-%m-%d %H-%M}.pdf"
        return Response(daten, media_type="application/pdf",
                        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{name.replace(' ', '%20')}"})

    @r.post("/stapel/{kennung}/seiten/{nummer}/drehen")
    async def drehen(kennung: str, nummer: int, d: Drehen | None = None) -> StapelSicht:
        s = await st.ablage.drehen(kennung, nummer, (d or Drehen()).grad)
        st.ereignisse.melden("stapel", sicht(s).model_dump(mode="json"))
        return sicht(s)

    @r.put("/stapel/{kennung}/reihenfolge")
    async def ordnen(kennung: str, f: Reihenfolge) -> StapelSicht:
        try:
            s = await st.ablage.ordnen(kennung, f.seiten)
        except ValueError as e:
            raise HTTPException(422, str(e)) from None
        st.ereignisse.melden("stapel", sicht(s).model_dump(mode="json"))
        return sicht(s)

    @r.put("/stapel/{kennung}/ziel")
    async def ziel_setzen(kennung: str, z: ZielWahl) -> StapelSicht:
        """Wohin der Stapel geht. Ein Speicherort bekommt die Seiten gleich, eine App holt sie über das Abholfach."""
        ziel_pruefen(z.ziel, quelle.aktuell())
        s = await st.ablage.ziel_setzen(kennung, z.ziel)
        if s.seiten and z.ziel != "ablage" and not z.ziel.startswith("app:") and st.fortschritt is None:
            await st.ablegen(kennung, z.ziel)
            s = st.ablage.lesen(kennung)
        st.ereignisse.melden("stapel", sicht(s).model_dump(mode="json"))
        return sicht(s)

    @r.post("/stapel/{kennung}/abschliessen")
    async def abschliessen(kennung: str) -> StapelSicht:
        s = await st.ablage.schliessen(kennung)
        st.ereignisse.melden("stapel", sicht(s).model_dump(mode="json"))
        return sicht(s)

    @r.post("/stapel/{kennung}/ablegen")
    async def ablegen(kennung: str, ort: str = Query(..., description="Kennung des Speicherorts")) -> dict:
        eintrag = await st.ablegen(kennung, ort)
        return eintrag.model_dump(mode="json")

    @r.post("/stapel/{kennung}/abgeholt")
    async def abgeholt(kennung: str, a: Abgeholt) -> StapelSicht:
        s = await st.ablage.abgeholt(kennung, a.app)
        st.ereignisse.melden("stapel", sicht(s).model_dump(mode="json"))
        return sicht(s)

    @r.delete("/stapel/{kennung}")
    async def stapel_loeschen(kennung: str, bestaetigt: bool = False) -> Response:
        vorschau = st.ablage.loeschen_vorschau(kennung)
        if not bestaetigt:
            return JSONResponse({"detail": "Bestätigung fehlt", "vorschau": vorschau.model_dump()}, 428)
        offen = st.fortschritt and st.fortschritt.stapel == kennung
        if offen:
            raise HTTPException(409, "In diesen Stapel wird gerade gescannt")
        await st.ablage.loeschen(kennung)
        st.ereignisse.melden("stapel", {"kennung": kennung, "geloescht": True})
        return JSONResponse({"geloescht": vorschau.model_dump()})

    @r.delete("/stapel/{kennung}/seiten")
    async def seiten_loeschen(kennung: str, nummern: str, bestaetigt: bool = False) -> Response:
        liste = _nummern(nummern) or []
        vorschau = st.ablage.loeschen_vorschau(kennung, liste)
        if not bestaetigt:
            return JSONResponse({"detail": "Bestätigung fehlt", "vorschau": vorschau.model_dump()}, 428)
        s = await st.ablage.loeschen(kennung, liste)
        assert s is not None
        st.ereignisse.melden("stapel", sicht(s).model_dump(mode="json"))
        return JSONResponse(sicht(s).model_dump(mode="json"))

    # -- Speicherorte ---------------------------------------------------------------------------------------------

    async def stand_von(ort: Ort | OrtDaten, passwort: str | None, schreiben: bool = False) -> OrtStand:
        try:
            return await asyncio.wait_for(speicher(ort, passwort).pruefen(schreiben), PRUEF_FRIST_S)
        except OrtFehler as f:
            return OrtStand(erreichbar=False, meldung=str(f))
        except TimeoutError:
            return OrtStand(erreichbar=False, meldung="Keine Antwort in der Frist")

    def sichtbar(o: Ort, e: Einstellungen) -> Ort:
        return o.model_copy(update={"standard": e.ziel == o.kennung, "hat_passwort": tresor.lesen(o.kennung) is not None})

    @r.get("/orte")
    async def orte(pruefen: bool = True) -> list[OrtSicht]:
        e = quelle.aktuell()
        staende = await asyncio.gather(*[stand_von(o, tresor.lesen(o.kennung)) for o in e.orte]) if pruefen else \
            [OrtStand(erreichbar=False, meldung="nicht geprüft") for _ in e.orte]
        return [OrtSicht(**sichtbar(o, e).model_dump(), stand=s) for o, s in zip(e.orte, staende)]

    @r.get("/orte/vorschlaege")
    async def ort_vorschlaege(art: OrtArt) -> list[Vorschlag]:
        """Orte, die sich anbieten: persönliche Ordner, Laufwerke, verbundene Netzlaufwerke, Server im Heimnetz."""
        return await fundorte.vorschlaege(art)

    @r.get("/orte/ordner")
    async def ordner(pfad: str | None = None) -> Ordnerblick:
        """Unterordner eines Ordners am Rechner der Scanstation; ohne Pfad der Benutzerordner."""
        return await asyncio.to_thread(fundorte.ordner_blick, pfad)

    @r.post("/orte/ordner", status_code=201)
    async def ordner_anlegen(n: OrdnerNeu) -> Ordnerblick:
        return await asyncio.to_thread(fundorte.ordner_anlegen, n.pfad, n.name)

    @r.post("/orte/pruefen")
    async def ort_pruefen(d: OrtDaten, kennung: str | None = None) -> OrtStand:
        """Prüft Angaben vor dem Speichern, mit Schreibprobe. Ohne Passwort gilt das gespeicherte des Orts `kennung`."""
        passwort = d.passwort if d.passwort is not None else (tresor.lesen(kennung) if kennung else None)
        unterordner(d.muster, datetime.now(), "probe")
        return await stand_von(d, passwort, schreiben=True)

    def ort_bauen(kennung: str, d: OrtDaten) -> Ort:
        unterordner(d.muster, datetime.now(), "probe")   # Muster prüfen
        return Ort(kennung=kennung, name=d.name, art=d.art, adresse=d.adresse, benutzer=d.benutzer or None, muster=d.muster)

    @r.post("/orte", status_code=201)
    async def ort_anlegen(d: OrtDaten) -> OrtSicht:
        e = quelle.aktuell()
        o = ort_bauen(neue_kennung(), d)
        if d.passwort:
            tresor.schreiben(o.kennung, d.passwort)
        e.orte.append(o)
        if d.standard:
            e.ziel = o.kennung
        quelle.speichern(e)
        orte_melden()
        return OrtSicht(**sichtbar(o, e).model_dump(), stand=await stand_von(o, d.passwort))

    @r.put("/orte/{kennung}")
    async def ort_aendern(kennung: str, d: OrtDaten) -> OrtSicht:
        e = quelle.aktuell()
        i = next((i for i, o in enumerate(e.orte) if o.kennung == kennung), None)
        if i is None:
            raise HTTPException(404, "Speicherort gibt es nicht")
        e.orte[i] = ort_bauen(kennung, d)
        if d.passwort is not None:
            if d.passwort:
                tresor.schreiben(kennung, d.passwort)
            else:
                tresor.entfernen(kennung)
        if d.standard:
            e.ziel = kennung
        elif e.ziel == kennung:
            e.ziel = "ablage"
        quelle.speichern(e)
        orte_melden()
        return OrtSicht(**sichtbar(e.orte[i], e).model_dump(), stand=await stand_von(e.orte[i], tresor.lesen(kennung)))

    @r.delete("/orte/{kennung}")
    async def ort_entfernen(kennung: str, bestaetigt: bool = False) -> Response:
        e = quelle.aktuell()
        o = next((o for o in e.orte if o.kennung == kennung), None)
        if o is None:
            raise HTTPException(404, "Speicherort gibt es nicht")
        vorschau = {"ort": o.name, "adresse": o.adresse, "standard": e.ziel == kennung,
                    "hinweis": "Nur der Eintrag geht. Abgelegte Dateien am Ort bleiben unberührt."}
        if not bestaetigt:
            return JSONResponse({"detail": "Bestätigung fehlt", "vorschau": vorschau}, 428)
        e.orte = [x for x in e.orte if x.kennung != kennung]
        if e.ziel == kennung:
            e.ziel = "ablage"
        quelle.speichern(e)
        tresor.entfernen(kennung)
        orte_melden()
        return JSONResponse({"entfernt": vorschau})

    # -- Ereignisse -----------------------------------------------------------------------------------------------

    @r.get("/ereignisse")
    async def ereignisse(request: Request) -> StreamingResponse:
        async def strom() -> AsyncIterator[str]:
            yield f"event: zustand\ndata: {st.zustand().model_dump_json()}\n\n"
            quelle_ = st.ereignisse.hoeren()
            naechstes = asyncio.ensure_future(anext(quelle_))
            try:
                while not await request.is_disconnected():
                    fertig, _ = await asyncio.wait({naechstes}, timeout=RUHE_S)
                    if not fertig:
                        yield ": ruhe\n\n"
                        continue
                    e = naechstes.result()
                    naechstes = asyncio.ensure_future(anext(quelle_))
                    yield f"event: {e.art}\ndata: {json.dumps(e.daten, ensure_ascii=False)}\n\n"
            finally:
                naechstes.cancel()
                await quelle_.aclose()

        return StreamingResponse(strom(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    return r
