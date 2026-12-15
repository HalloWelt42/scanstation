"""Speicherorte: wohin fertige Stapel geschrieben werden. Jede Art hinter derselben Schnittstelle (prüfen, schreiben),
damit weitere Arten (etwa die Kellerwolke) ohne Sonderfälle dazukommen.

- Ordner: ein Pfad am Rechner; ein externes Laufwerk ist ein Ordner unter /Volumes und gilt als getrennt, solange es
  fehlt (dann wird nichts angelegt, auch nicht der Einhängepunkt).
- SMB: Freigabe am NAS über smbprotocol, ohne Einhängen im System.
- WebDAV: PUT und MKCOL über HTTP(S), Platz aus PROPFIND (quota-available-bytes), wenn der Server ihn nennt.
"""

from __future__ import annotations

import asyncio
import os
import re
import shutil
import uuid
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Protocol
from urllib.parse import quote, urlparse

import httpx

from .modelle import Ort, OrtArt, OrtDaten, OrtStand

PROBE = ".scanstation-probe"


class OrtFehler(Exception):
    pass


def unterordner(muster: str, zeit: datetime, stapel: str) -> str:
    """Muster mit {jahr} {monat} {tag} {uhrzeit} {stapel} zu einem relativen Pfad; nie mit .. oder führendem /."""
    werte = {"jahr": f"{zeit:%Y}", "monat": f"{zeit:%m}", "tag": f"{zeit:%d}", "uhrzeit": f"{zeit:%H-%M}",
             "datum": f"{zeit:%Y-%m-%d}", "stapel": stapel}
    try:
        pfad = muster.format(**werte)
    except (KeyError, IndexError, ValueError) as f:
        raise OrtFehler(f"Unbekannter Platzhalter im Muster: {f}") from None
    teile = [re.sub(r'[\\:*?"<>|]', "-", t).strip() for t in pfad.split("/")]
    teile = [t for t in teile if t and t not in (".", "..")]
    return "/".join(teile) or stapel


class Speicher(Protocol):
    async def pruefen(self, schreiben: bool = False) -> OrtStand: ...
    async def ablegen(self, relpfad: str, dateien: list[tuple[str, Path]]) -> str: ...


# -- Ordner ------------------------------------------------------------------------------------------------------

class Ordner:
    def __init__(self, adresse: str):
        self.pfad = Path(os.path.expanduser(adresse))

    def _laufwerk_fehlt(self) -> bool:
        teile = self.pfad.parts
        return len(teile) > 2 and teile[1] == "Volumes" and not Path("/", *teile[1:3]).is_dir()

    async def pruefen(self, schreiben: bool = False) -> OrtStand:
        if self._laufwerk_fehlt():
            return OrtStand(erreichbar=False, meldung="Laufwerk nicht angeschlossen")
        basis = self.pfad if self.pfad.exists() else next((p for p in self.pfad.parents if p.exists()), Path("/"))
        platz = shutil.disk_usage(basis)
        stand = OrtStand(erreichbar=True, frei_bytes=platz.free, gesamt_bytes=platz.total)
        if schreiben:
            try:
                self.pfad.mkdir(parents=True, exist_ok=True)
                probe = self.pfad / PROBE
                probe.write_bytes(b"ok")
                probe.unlink()
                stand.schreiben_geprueft = True
            except OSError as f:
                return OrtStand(erreichbar=False, meldung=f"Schreiben geht nicht: {f.strerror}")
        return stand

    async def ablegen(self, relpfad: str, dateien: list[tuple[str, Path]]) -> str:
        if self._laufwerk_fehlt():
            raise OrtFehler("Laufwerk nicht angeschlossen")
        ziel = self.pfad / relpfad
        await asyncio.to_thread(ziel.mkdir, parents=True, exist_ok=True)
        for name, quelle in dateien:
            await asyncio.to_thread(shutil.copyfile, quelle, ziel / name)
        return str(ziel)


# -- SMB --------------------------------------------------------------------------------------------------------

class Smb:
    def __init__(self, adresse: str, benutzer: str | None, passwort: str | None):
        u = urlparse(adresse)
        if u.scheme != "smb" or not u.hostname or not u.path.strip("/"):
            raise OrtFehler("Adresse wie smb://server/freigabe/ordner angeben")
        self.server = u.hostname
        self.port = u.port or 445
        self.pfad = u.path.strip("/")             # freigabe/ordner
        self.benutzer = benutzer
        self.passwort = passwort

    def _unc(self, rel: str = "") -> str:
        teile = [self.server, *self.pfad.split("/"), *[t for t in rel.split("/") if t]]
        return "\\\\" + "\\".join(teile)

    def _sitzung(self) -> None:
        import smbclient
        smbclient.register_session(self.server, username=self.benutzer, password=self.passwort, port=self.port,
                                   connection_timeout=8)

    def _pruefen(self, schreiben: bool) -> OrtStand:
        import smbclient
        self._sitzung()
        smbclient.makedirs(self._unc(), exist_ok=True)
        v = smbclient.stat_volume(self._unc())
        stand = OrtStand(erreichbar=True, frei_bytes=v.caller_available_size, gesamt_bytes=v.total_size)
        if schreiben:
            probe = self._unc(PROBE)
            with smbclient.open_file(probe, mode="wb") as f:
                f.write(b"ok")
            smbclient.remove(probe)
            stand.schreiben_geprueft = True
        return stand

    async def pruefen(self, schreiben: bool = False) -> OrtStand:
        try:
            return await asyncio.to_thread(self._pruefen, schreiben)
        except Exception as f:   # noqa: BLE001 - jede Störung wird zur Meldung
            return OrtStand(erreichbar=False, meldung=_smb_meldung(f))

    def _ablegen(self, relpfad: str, dateien: list[tuple[str, Path]]) -> str:
        import smbclient
        self._sitzung()
        smbclient.makedirs(self._unc(relpfad), exist_ok=True)
        for name, quelle in dateien:
            with open(quelle, "rb") as q, smbclient.open_file(self._unc(f"{relpfad}/{name}"), mode="wb") as z:
                shutil.copyfileobj(q, z, 1024 * 1024)
        return f"smb://{self.server}/{self.pfad}/{relpfad}"

    async def ablegen(self, relpfad: str, dateien: list[tuple[str, Path]]) -> str:
        try:
            return await asyncio.to_thread(self._ablegen, relpfad, dateien)
        except Exception as f:   # noqa: BLE001
            raise OrtFehler(_smb_meldung(f)) from f


def _smb_meldung(f: Exception) -> str:
    text = str(f)
    if "STATUS_LOGON_FAILURE" in text:
        return "Anmeldung abgelehnt: Benutzer oder Passwort falsch"
    if "STATUS_BAD_NETWORK_NAME" in text:
        return "Freigabe gibt es nicht"
    if "STATUS_ACCESS_DENIED" in text:
        return "Kein Schreibrecht in der Freigabe"
    if isinstance(f, (TimeoutError, ConnectionError, OSError)):
        return "NAS nicht erreichbar"
    return f"SMB: {type(f).__name__}"


# -- WebDAV -----------------------------------------------------------------------------------------------------

_DAV = {"d": "DAV:"}


class Webdav:
    def __init__(self, adresse: str, benutzer: str | None, passwort: str | None, transport: httpx.AsyncBaseTransport | None = None):
        u = urlparse(adresse)
        if u.scheme not in ("http", "https") or not u.hostname:
            raise OrtFehler("Adresse wie https://server/pfad angeben")
        self.basis = adresse.rstrip("/")
        self._auth = httpx.BasicAuth(benutzer, passwort or "") if benutzer else None
        self._transport = transport
        self._c: httpx.AsyncClient | None = None

    async def __aenter__(self) -> "Webdav":
        self._c = httpx.AsyncClient(auth=self._auth, timeout=20.0, transport=self._transport, follow_redirects=True)
        return self

    async def __aexit__(self, *_: object) -> None:
        if self._c:
            await self._c.aclose()

    def _url(self, rel: str = "") -> str:
        return self.basis + "".join("/" + quote(t) for t in rel.split("/") if t)

    async def _ordner(self, rel: str) -> None:
        weg = ""
        for teil in [t for t in rel.split("/") if t]:
            weg += "/" + teil
            r = await self._c.request("MKCOL", self._url(weg))
            if r.status_code not in (201, 405, 301, 302):     # 405: gibt es schon
                raise OrtFehler(f"Ordner anlegen: HTTP {r.status_code}")

    async def pruefen(self, schreiben: bool = False) -> OrtStand:
        if self._c is None:
            async with self:
                return await self.pruefen(schreiben)
        try:
            r = await self._c.request("PROPFIND", self._url(), headers={"Depth": "0"}, content=(
                '<?xml version="1.0"?><d:propfind xmlns:d="DAV:"><d:prop>'
                "<d:quota-available-bytes/><d:quota-used-bytes/></d:prop></d:propfind>"))
            if r.status_code == 401:
                return OrtStand(erreichbar=False, meldung="Anmeldung abgelehnt: Benutzer oder Passwort falsch")
            if r.status_code == 404:
                await self._ordner("")
                return await self.pruefen(schreiben)
            if r.status_code != 207:
                return OrtStand(erreichbar=False, meldung=f"WebDAV antwortet mit HTTP {r.status_code}")
            frei = gesamt = None
            try:
                w = ET.fromstring(r.content)
                f = w.find(".//d:quota-available-bytes", _DAV)
                b = w.find(".//d:quota-used-bytes", _DAV)
                frei = int(f.text) if f is not None and f.text and int(f.text) >= 0 else None
                gesamt = frei + int(b.text) if frei is not None and b is not None and b.text else None
            except (ET.ParseError, ValueError):
                pass
            stand = OrtStand(erreichbar=True, frei_bytes=frei, gesamt_bytes=gesamt)
            if schreiben:
                p = await self._c.put(self._url(PROBE), content=b"ok")
                if p.status_code not in (200, 201, 204):
                    return OrtStand(erreichbar=False, meldung=f"Schreiben geht nicht: HTTP {p.status_code}")
                await self._c.delete(self._url(PROBE))
                stand.schreiben_geprueft = True
            return stand
        except httpx.HTTPError as f:
            return OrtStand(erreichbar=False, meldung=f"WebDAV nicht erreichbar ({type(f).__name__})")

    async def ablegen(self, relpfad: str, dateien: list[tuple[str, Path]]) -> str:
        if self._c is None:
            async with self:
                return await self.ablegen(relpfad, dateien)
        try:
            await self._ordner(relpfad)
            for name, quelle in dateien:
                r = await self._c.put(self._url(f"{relpfad}/{name}"), content=quelle.read_bytes())
                if r.status_code not in (200, 201, 204):
                    raise OrtFehler(f"{name}: HTTP {r.status_code}")
        except httpx.HTTPError as f:
            raise OrtFehler(f"WebDAV nicht erreichbar ({type(f).__name__})") from f
        return self._url(relpfad)


def speicher(ort: Ort | OrtDaten, passwort: str | None) -> Speicher:
    if ort.art == OrtArt.ORDNER:
        return Ordner(ort.adresse)
    if ort.art == OrtArt.SMB:
        return Smb(ort.adresse, ort.benutzer, passwort)
    return Webdav(ort.adresse, ort.benutzer, passwort)


def neue_kennung() -> str:
    return uuid.uuid4().hex[:12]


def relpfad_sicher(rel: str) -> str:
    p = PurePosixPath(rel)
    if p.is_absolute() or ".." in p.parts:
        raise OrtFehler("Unterordner darf nicht nach oben oder absolut zeigen")
    return str(p)
