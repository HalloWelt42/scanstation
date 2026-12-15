"""Die Ablage der Scanstation: je Stapel ein Ordner im Datenordner mit stapel.json, den Seiten als JPEG und kleinen
Vorschaubildern. Sie ist die eine Wahrheit über Stapel; Speicherorte bekommen Kopien. Gelöscht wird nur auf
ausdrückliche Bestätigung nach einer Vorschau (siehe api.py)."""

from __future__ import annotations

import asyncio
import io
import shutil
import uuid
from datetime import datetime
from pathlib import Path

from PIL import Image

from .modelle import Abholung, Ablage as AblageEintrag, LoeschVorschau, ScanEinstellungen, Seite, Stapel, StapelSicht

VORSCHAU_PX = 480


class NichtGefunden(Exception):
    pass


def sicht(s: Stapel) -> StapelSicht:
    return StapelSicht(**s.model_dump(), bytes=s.bytes, anzahl=len(s.seiten))


class Ablage:
    def __init__(self, ordner: Path):
        self.ordner = ordner / "stapel"
        self.ordner.mkdir(parents=True, exist_ok=True)
        self._sperre = asyncio.Lock()

    # -- lesen ---------------------------------------------------------------------------------------------------

    def _ort(self, kennung: str) -> Path:
        if not kennung.isalnum():
            raise NichtGefunden(kennung)
        return self.ordner / kennung

    def lesen(self, kennung: str) -> Stapel:
        datei = self._ort(kennung) / "stapel.json"
        if not datei.exists():
            raise NichtGefunden(kennung)
        return Stapel.model_validate_json(datei.read_text())

    def alle(self) -> list[Stapel]:
        stapel = []
        for d in self.ordner.iterdir():
            if (d / "stapel.json").exists():
                try:
                    stapel.append(Stapel.model_validate_json((d / "stapel.json").read_text()))
                except ValueError:
                    continue
        return sorted(stapel, key=lambda s: s.beginn, reverse=True)

    def seite_datei(self, kennung: str, nummer: int, *, vorschau: bool = False) -> Path:
        s = self.lesen(kennung)
        if not 1 <= nummer <= len(s.seiten):
            raise NichtGefunden(f"{kennung}/{nummer}")
        name = s.seiten[nummer - 1].datei
        return self._ort(kennung) / ("vorschau" if vorschau else "") / name

    # -- schreiben -----------------------------------------------------------------------------------------------

    def _speichern(self, s: Stapel) -> None:
        ort = self._ort(s.kennung)
        tmp = ort / "stapel.json.tmp"
        tmp.write_text(s.model_dump_json(indent=1))
        tmp.replace(ort / "stapel.json")

    async def neu(self, einstellungen: ScanEinstellungen, ziel: str) -> Stapel:
        async with self._sperre:
            for alt in self.alle():
                if alt.offen:
                    alt.offen = False
                    self._speichern(alt)
            s = Stapel(kennung=uuid.uuid4().hex[:10], beginn=datetime.now().astimezone(), einstellungen=einstellungen, ziel=ziel)
            (self._ort(s.kennung) / "vorschau").mkdir(parents=True)
            self._speichern(s)
            return s

    def offener(self) -> Stapel | None:
        return next((s for s in self.alle() if s.offen), None)

    async def seite_anhaengen(self, kennung: str, daten: bytes, seite: str) -> Seite:
        def arbeiten() -> Seite:
            ort = self._ort(kennung)
            nummer = len(list(ort.glob("s*.jpg"))) + 1
            name = f"s{nummer:04d}-{uuid.uuid4().hex[:4]}.jpg"
            (ort / name).write_bytes(daten)
            with Image.open(io.BytesIO(daten)) as bild:
                breite, hoehe = bild.size
                klein = bild.convert("RGB") if bild.mode not in ("RGB", "L") else bild.copy()
                klein.thumbnail((VORSCHAU_PX, VORSCHAU_PX * 2))
                klein.save(ort / "vorschau" / name, "JPEG", quality=78)
            return Seite(datei=name, seite=seite, bytes=len(daten), breite=breite, hoehe=hoehe)

        async with self._sperre:
            neue = await asyncio.to_thread(arbeiten)
            s = self.lesen(kennung)
            s.seiten.append(neue)
            self._speichern(s)
            return neue

    async def drehen(self, kennung: str, nummer: int, grad: int) -> Stapel:
        def arbeiten(seite: Seite) -> Seite:
            ort = self._ort(kennung)
            for datei in (ort / seite.datei, ort / "vorschau" / seite.datei):
                with Image.open(datei) as bild:
                    gedreht = bild.rotate(-grad, expand=True)
                    gedreht.save(datei, "JPEG", quality=92 if datei.parent == ort else 78)
            groesse = (ort / seite.datei).stat().st_size
            b, h = (seite.hoehe, seite.breite) if grad in (90, 270) else (seite.breite, seite.hoehe)
            return seite.model_copy(update={"bytes": groesse, "breite": b, "hoehe": h})

        async with self._sperre:
            s = self.lesen(kennung)
            if not 1 <= nummer <= len(s.seiten):
                raise NichtGefunden(f"{kennung}/{nummer}")
            s.seiten[nummer - 1] = await asyncio.to_thread(arbeiten, s.seiten[nummer - 1])
            self._speichern(s)
            return s

    async def ordnen(self, kennung: str, folge: list[int]) -> Stapel:
        async with self._sperre:
            s = self.lesen(kennung)
            if sorted(folge) != list(range(1, len(s.seiten) + 1)):
                raise ValueError("Die neue Folge muss jede Seite genau einmal nennen")
            s.seiten = [s.seiten[n - 1] for n in folge]
            self._speichern(s)
            return s

    async def ziel_setzen(self, kennung: str, ziel: str) -> Stapel:
        async with self._sperre:
            s = self.lesen(kennung)
            s.ziel = ziel
            self._speichern(s)
            return s

    async def schliessen(self, kennung: str) -> Stapel:
        async with self._sperre:
            s = self.lesen(kennung)
            s.offen = False
            self._speichern(s)
            return s

    async def abgelegt(self, kennung: str, eintrag: AblageEintrag) -> Stapel:
        async with self._sperre:
            s = self.lesen(kennung)
            s.abgelegt.append(eintrag)
            self._speichern(s)
            return s

    async def abgeholt(self, kennung: str, app: str) -> Stapel:
        async with self._sperre:
            s = self.lesen(kennung)
            s.abgeholt.append(Abholung(app=app, zeit=datetime.now().astimezone()))
            self._speichern(s)
            return s

    # -- löschen (nur nach Vorschau, siehe api.py) ----------------------------------------------------------------

    def loeschen_vorschau(self, kennung: str, seiten: list[int] | None = None) -> LoeschVorschau:
        s = self.lesen(kennung)
        ort = self._ort(kennung)
        if seiten is None:
            betroffen = s.seiten
            pfade = [str(ort)]
        else:
            if any(not 1 <= n <= len(s.seiten) for n in seiten):
                raise NichtGefunden(f"{kennung}/{seiten}")
            betroffen = [s.seiten[n - 1] for n in sorted(set(seiten))]
            pfade = [str(ort / x.datei) for x in betroffen]
        return LoeschVorschau(stapel=kennung, seiten=[x.datei for x in betroffen], bytes=sum(x.bytes for x in betroffen),
                              pfade=pfade, bleibt=[a.pfad for a in s.abgelegt])

    async def loeschen(self, kennung: str, seiten: list[int] | None = None) -> Stapel | None:
        async with self._sperre:
            s = self.lesen(kennung)
            ort = self._ort(kennung)
            if seiten is None:
                await asyncio.to_thread(shutil.rmtree, ort)
                return None
            weg = {s.seiten[n - 1].datei for n in seiten if 1 <= n <= len(s.seiten)}
            for name in weg:
                (ort / name).unlink(missing_ok=True)
                (ort / "vorschau" / name).unlink(missing_ok=True)
            s.seiten = [x for x in s.seiten if x.datei not in weg]
            self._speichern(s)
            return s

    # -- PDF ------------------------------------------------------------------------------------------------------

    def pdf(self, kennung: str) -> bytes:
        s = self.lesen(kennung)
        if not s.seiten:
            raise NichtGefunden(f"{kennung}: keine Seiten")
        ort = self._ort(kennung)
        bilder = [Image.open(ort / x.datei) for x in s.seiten]
        try:
            bilder = [b.convert("RGB") if b.mode not in ("RGB", "L") else b for b in bilder]
            aus = io.BytesIO()
            bilder[0].save(aus, "PDF", save_all=True, append_images=bilder[1:], resolution=float(s.einstellungen.dpi))
            return aus.getvalue()
        finally:
            for b in bilder:
                b.close()

    def dateien(self, kennung: str) -> list[tuple[str, Path]]:
        """Seiten in Reihenfolge mit Namen für einen Speicherort (Seite-001.jpg …)."""
        s = self.lesen(kennung)
        ort = self._ort(kennung)
        return [(f"Seite-{i:03d}.jpg", ort / x.datei) for i, x in enumerate(s.seiten, 1)]
