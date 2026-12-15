"""Bonjour-Dienste im Heimnetz finden, mit den Werkzeugen des Systems: am Mac `dns-sd`, unter Linux `avahi-browse`.
Gebraucht für Scanner (eSCL) und für Speicherorte (SMB, WebDAV)."""

from __future__ import annotations

import asyncio
import re
import shutil
import signal
import sys
from dataclasses import dataclass

ENDE_FRIST_S = 2.0


def entschluesseln(name: str) -> str:
    """dns-sd schreibt Sonderzeichen als \\DDD (dezimal) und \\. für Punkte."""
    return re.sub(r"\\(\d{3})", lambda m: chr(int(m.group(1))), name).replace("\\.", ".")


async def mitlesen(befehl: list[str], dauer: float) -> str:
    """Startet einen Suchbefehl, liest `dauer` Sekunden mit und beendet ihn dann.

    In eine Röhre schreibt dns-sd gepuffert und hält alles bis zum Ende zurück. SIGTERM verwirft diesen Puffer,
    darum endet der Befehl mit SIGINT wie bei Strg-C: dann schreibt er aus, was er gefunden hat."""
    p = await asyncio.create_subprocess_exec(*befehl, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
    lesen = asyncio.ensure_future(p.communicate())
    try:
        aus, _ = await asyncio.wait_for(asyncio.shield(lesen), timeout=dauer)
    except TimeoutError:
        p.send_signal(signal.SIGINT)
        try:
            aus, _ = await asyncio.wait_for(lesen, timeout=ENDE_FRIST_S)
        except TimeoutError:
            p.kill()
            aus, _ = await lesen
    return aus.decode(errors="replace")


@dataclass(frozen=True)
class Dienst:
    name: str
    host: str      # ohne Punkt am Ende, etwa nas.local
    port: int


def srv_lesen(text: str, typ: str) -> list[Dienst]:
    """SRV-Zeilen aus `dns-sd -Z <typ> local`."""
    muster = re.compile(rf"^(\S+)\.{re.escape(typ)}\s+SRV\s+\d+\s+\d+\s+(\d+)\s+(\S+)")
    funde = {}
    for zeile in text.splitlines():
        if m := muster.match(zeile):
            name = entschluesseln(m.group(1))
            funde.setdefault(name, Dienst(name=name, host=m.group(3).rstrip("."), port=int(m.group(2))))
    return list(funde.values())


def avahi_lesen(text: str) -> list[Dienst]:
    """Aufgelöste Zeilen ('=') aus `avahi-browse -rpt <typ>`."""
    funde = {}
    for zeile in text.splitlines():
        t = zeile.split(";")
        if len(t) >= 9 and t[0] == "=" and t[2] == "IPv4":
            name = entschluesseln(t[3])
            funde.setdefault(name, Dienst(name=name, host=t[6].rstrip("."), port=int(t[8])))
    return list(funde.values())


async def dienste(typ: str, dauer: float) -> list[Dienst]:
    if sys.platform == "darwin" and shutil.which("dns-sd"):
        return srv_lesen(await mitlesen(["dns-sd", "-Z", typ, "local"], dauer), typ)
    if shutil.which("avahi-browse"):
        return avahi_lesen(await mitlesen(["avahi-browse", "-rpt", typ], dauer + 3))
    return []
