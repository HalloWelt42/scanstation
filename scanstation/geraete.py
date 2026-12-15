"""Scanner finden: Bonjour-Dienst `_uscan._tcp` (eSCL). Am Mac meldet ippusbd einen USB-Scanner nur am Rechner selbst
(SRV auf localhost, Port wechselt je Einstecken), darum fragt der Mac-Sucher mDNSResponder über `dns-sd -Z`; unter Linux
`avahi-browse`. Dazu kommen fest eingetragene Adressen aus den Einstellungen. USB und WLAN desselben Geräts tragen
dieselbe UUID und werden zu einem Gerät mit zwei Zugängen zusammengelegt.
"""

from __future__ import annotations

import asyncio
import re
import shutil
import sys
from dataclasses import dataclass, field

from .modelle import Geraet, Weg, Zugang

DIENST = "_uscan._tcp"
SUCHDAUER_S = 2.5


@dataclass
class Fund:
    name: str
    host: str
    port: int
    txt: dict[str, str] = field(default_factory=dict)

    @property
    def weg(self) -> Weg:
        return Weg.USB if "usb_VID" in self.txt or self.host.rstrip(".") in ("localhost", "127.0.0.1") else Weg.WLAN

    @property
    def adresse(self) -> str:
        host = self.host.rstrip(".")
        if host == "localhost":
            host = "127.0.0.1"     # ippusbd lauscht nur an IPv4 der Schleife
        return f"http://{host}:{self.port}"

    @property
    def kennung(self) -> str:
        return (self.txt.get("UUID") or self.name).upper()

    @property
    def anzeigename(self) -> str:
        ty = self.txt.get("ty") or re.sub(r"\s*\[[0-9A-F]+\]$", "", self.name)
        return ty


def _entschluesseln(name: str) -> str:
    """dns-sd schreibt Sonderzeichen als \\DDD (dezimal) und \\. für Punkte."""
    return re.sub(r"\\(\d{3})", lambda m: chr(int(m.group(1))), name).replace("\\.", ".")


_SRV = re.compile(r"^(\S+)\._uscan\._tcp\s+SRV\s+\d+\s+\d+\s+(\d+)\s+(\S+)")
_TXT = re.compile(r"^(\S+)\._uscan\._tcp\s+TXT\s+(.*)$")


def zonen_lesen(text: str) -> list[Fund]:
    """Ausgabe von `dns-sd -Z _uscan._tcp local` zu Funden."""
    funde: dict[str, Fund] = {}
    txts: dict[str, dict[str, str]] = {}
    for zeile in text.splitlines():
        if m := _SRV.match(zeile):
            name = _entschluesseln(m.group(1))
            funde[name] = Fund(name=name, host=m.group(3), port=int(m.group(2)))
        elif m := _TXT.match(zeile):
            werte = dict(t.split("=", 1) for t in re.findall(r'"([^"]*)"', m.group(2)) if "=" in t)
            txts[_entschluesseln(m.group(1))] = werte
    for name, f in funde.items():
        f.txt = txts.get(name, {})
    return list(funde.values())


def avahi_lesen(text: str) -> list[Fund]:
    """Ausgabe von `avahi-browse -rpt _uscan._tcp` (aufgelöste Zeilen beginnen mit '=')."""
    funde: dict[str, Fund] = {}
    for zeile in text.splitlines():
        teile = zeile.split(";")
        if len(teile) < 10 or teile[0] != "=" or teile[2] != "IPv4":
            continue
        name = _entschluesseln(teile[3])
        txt = dict(t.split("=", 1) for t in re.findall(r'"([^"]*)"', teile[9]) if "=" in t)
        funde.setdefault(name, Fund(name=name, host=teile[7], port=int(teile[8]), txt=txt))
    return list(funde.values())


async def _ausgabe(befehl: list[str], dauer: float) -> str:
    """Startet einen Suchbefehl, liest `dauer` Sekunden mit und beendet ihn dann."""
    p = await asyncio.create_subprocess_exec(*befehl, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
    try:
        aus, _ = await asyncio.wait_for(p.communicate(), timeout=dauer)
        return aus.decode(errors="replace")
    except TimeoutError:
        p.terminate()
        aus, _ = await p.communicate()
        return aus.decode(errors="replace")


async def suchen(dauer: float = SUCHDAUER_S) -> list[Fund]:
    if sys.platform == "darwin" and shutil.which("dns-sd"):
        return zonen_lesen(await _ausgabe(["dns-sd", "-Z", DIENST, "local"], dauer))
    if shutil.which("avahi-browse"):
        return avahi_lesen(await _ausgabe(["avahi-browse", "-rpt", DIENST], dauer + 3))
    return []


def zusammenlegen(funde: list[Fund], feste: list[tuple[str, str | None]]) -> list[Geraet]:
    """Funde und feste Adressen (Adresse, UUID oder None) zu Geräten; USB vor WLAN vor Hand."""
    geraete: dict[str, Geraet] = {}
    for f in funde:
        g = geraete.setdefault(f.kennung, Geraet(kennung=f.kennung, name=f.anzeigename, zugaenge=[]))
        if f.weg == Weg.WLAN and " " in f.anzeigename and " " not in g.name:
            g.name = f.anzeigename          # WLAN meldet den Namen mit Hersteller
        if f.weg == Weg.WLAN:
            g.netzname = g.netzname or f.host.rstrip(".")
            if (v := f.txt.get("adminurl")) and not g.verwaltung:
                g.verwaltung = v.replace(".local./", ".local/")
        if all(z.adresse != f.adresse for z in g.zugaenge):
            g.zugaenge.append(Zugang(weg=f.weg, adresse=f.adresse))
    for adresse, uuid in feste:
        kennung = (uuid or adresse).upper()
        g = geraete.setdefault(kennung, Geraet(kennung=kennung, name=adresse, zugaenge=[]))
        if all(z.adresse != adresse.rstrip("/") for z in g.zugaenge):
            g.zugaenge.append(Zugang(weg=Weg.HAND, adresse=adresse.rstrip("/")))
    reihe = {Weg.USB: 0, Weg.WLAN: 1, Weg.HAND: 2}
    for g in geraete.values():
        g.zugaenge.sort(key=lambda z: reihe[z.weg])
    return list(geraete.values())
