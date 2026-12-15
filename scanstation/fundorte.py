"""Speicherorte finden: Ordner am Rechner durchsehen und Orte erkennen, die sich anbieten.

Erkannt werden die üblichen persönlichen Ordner, angeschlossene Laufwerke, im System verbundene Netzlaufwerke
(Einhängetabelle) und Server im Heimnetz, die sich per Bonjour melden (SMB, WebDAV). Die Ordnerwahl zeigt nur
Ordnernamen, keine Dateien.
"""

from __future__ import annotations

import os
import re
import socket
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote

from . import bonjour
from .modelle import Herkunft, OrdnerEintrag, Ordnerblick, OrtArt, Vorschlag
from .orte import OrtFehler

SUCHDAUER_S = 2.5
PERSOENLICH = [("", "Benutzerordner"), ("Scans", "Scans"), ("Documents", "Dokumente"), ("Desktop", "Schreibtisch"),
               ("Downloads", "Downloads")]
NETZ_ARTEN = ("smbfs", "cifs", "smb3", "afpfs", "nfs", "webdav", "davfs")
UNERLAUBT = re.compile(r'[/\\:*?"<>|]')


# -- Ordner durchsehen -------------------------------------------------------------------------------------------

def _pfad(text: str | None) -> Path:
    return Path(os.path.expanduser(text or "~")).resolve()


def ordner_blick(text: str | None = None) -> Ordnerblick:
    pfad = _pfad(text)
    if not pfad.is_dir():
        raise OrtFehler(f"Den Ordner {text} gibt es nicht")
    try:
        eintraege = [e for e in os.scandir(pfad) if not e.name.startswith(".") and e.is_dir(follow_symlinks=True)]
    except PermissionError:
        raise OrtFehler(f"Kein Zugriff auf {pfad}") from None
    eintraege.sort(key=lambda e: e.name.casefold())
    heim = Path.home().resolve()
    anzeige = "~" + str(pfad)[len(str(heim)):] if pfad == heim or heim in pfad.parents else str(pfad)
    return Ordnerblick(pfad=str(pfad), anzeige=anzeige, oben=str(pfad.parent) if pfad.parent != pfad else None,
                       ordner=[OrdnerEintrag(name=e.name, pfad=str(pfad / e.name)) for e in eintraege],
                       schreibbar=os.access(pfad, os.W_OK))


def ordner_anlegen(text: str, name: str) -> Ordnerblick:
    name = name.strip()
    if not name or name.startswith(".") or UNERLAUBT.search(name):
        raise OrtFehler("Der Name darf nicht mit Punkt beginnen und keines dieser Zeichen enthalten: / \\ : * ? \" < > |")
    ziel = _pfad(text) / name
    try:
        ziel.mkdir()
    except FileExistsError:
        raise OrtFehler(f"{name} gibt es dort schon") from None
    except OSError as f:
        raise OrtFehler(f"Ordner lässt sich nicht anlegen: {f.strerror}") from None
    return ordner_blick(str(ziel))


# -- Einhängetabelle ---------------------------------------------------------------------------------------------

def einhaengungen() -> list[tuple[str, str, str]]:
    """(Quelle, Einhängepunkt, Dateisystem) aus /proc/mounts oder, am Mac, aus `mount`."""
    if Path("/proc/mounts").exists():
        zeilen = Path("/proc/mounts").read_text().splitlines()
        return [(t[0], t[1].replace("\\040", " "), t[2]) for t in (z.split() for z in zeilen) if len(t) >= 3]
    try:
        text = subprocess.run(["/sbin/mount"], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []
    return mount_lesen(text)


def mount_lesen(text: str) -> list[tuple[str, str, str]]:
    """Zeilen wie `//alpha@nas._smb._tcp.local/daten on /Volumes/daten (smbfs, nodev, ...)`."""
    funde = []
    for zeile in text.splitlines():
        if m := re.match(r"^(.+?) on (.+) \(([^,)]+)", zeile):
            funde.append((m.group(1), m.group(2), m.group(3)))
    return funde


def freigabe_adresse(quelle: str) -> tuple[str, str | None] | None:
    """`//benutzer@host._smb._tcp.local/freigabe` zu (smb://host.local/freigabe, benutzer)."""
    m = re.match(r"^//(?:([^@/]+)@)?([^/]+)/(.+)$", quelle)
    if not m:
        return None
    benutzer = unquote(m.group(1)).split(":")[0] if m.group(1) else None
    host = re.sub(r"\._smb\._tcp\.local\.?$", ".local", m.group(2))
    if benutzer and benutzer.upper() == "GUEST":
        benutzer = None
    return f"smb://{host}/{unquote(m.group(3))}", benutzer


# -- Vorschläge --------------------------------------------------------------------------------------------------

def _persoenlich() -> list[Vorschlag]:
    heim = Path.home()
    return [Vorschlag(art=OrtArt.ORDNER, herkunft=Herkunft.PERSOENLICH, name=name, adresse=str(heim / unter),
                      hinweis="am Rechner der Scanstation")
            for unter, name in PERSOENLICH if (heim / unter).is_dir()]


def _laufwerke(netz: list[tuple[str, str, str]]) -> list[Vorschlag]:
    netzpunkte = {punkt for _, punkt, _ in netz}
    wurzel = os.stat("/").st_dev
    orte = [Path("/Volumes")] if sys.platform == "darwin" else [Path("/media") / os.environ.get("USER", ""), Path("/mnt")]
    funde = []
    for basis in orte:
        if not basis.is_dir():
            continue
        for e in sorted(basis.iterdir(), key=lambda p: p.name.casefold()):
            try:
                if (e.name.startswith(".") or not e.is_dir() or str(e) in netzpunkte or os.stat(e).st_dev == wurzel
                        or not os.access(e, os.W_OK)):     # schreibgeschützt, etwa ein geöffnetes Abbild
                    continue
            except OSError:
                continue
            funde.append(Vorschlag(art=OrtArt.ORDNER, herkunft=Herkunft.LAUFWERK, name=e.name, adresse=str(e),
                                   hinweis="angeschlossenes Laufwerk"))
    return funde


def _netzlaufwerke(netz: list[tuple[str, str, str]], art: OrtArt) -> list[Vorschlag]:
    funde = []
    for quelle, punkt, _ in netz:
        if art == OrtArt.ORDNER:
            funde.append(Vorschlag(art=art, herkunft=Herkunft.NETZLAUFWERK, name=Path(punkt).name, adresse=punkt,
                                   hinweis="verbundenes Netzlaufwerk, nur solange es verbunden ist"))
        elif art == OrtArt.SMB and (f := freigabe_adresse(quelle)):
            funde.append(Vorschlag(art=art, herkunft=Herkunft.NETZLAUFWERK, name=Path(punkt).name, adresse=f[0],
                                   benutzer=f[1], hinweis="Freigabe, die dieser Rechner gerade verbunden hat"))
    return funde


def _eigener_rechner(host: str) -> bool:
    eigen = {socket.gethostname().lower().removesuffix(".local")}
    if sys.platform == "darwin":
        try:
            eigen.add(subprocess.run(["/usr/sbin/scutil", "--get", "LocalHostName"], capture_output=True, text=True,
                                     timeout=3).stdout.strip().lower())
        except (OSError, subprocess.TimeoutExpired):
            pass
    return host.lower().removesuffix(".local") in eigen


async def _heimnetz(art: OrtArt) -> list[Vorschlag]:
    typen = {OrtArt.SMB: [("_smb._tcp", "smb")], OrtArt.WEBDAV: [("_webdavs._tcp", "https"), ("_webdav._tcp", "http")]}
    funde = []
    for typ, schema in typen.get(art, []):
        for d in await bonjour.dienste(typ, SUCHDAUER_S):
            if _eigener_rechner(d.host):
                continue
            standard = {"smb": 445, "https": 443, "http": 80}[schema]
            port = "" if d.port == standard or schema == "smb" else f":{d.port}"
            funde.append(Vorschlag(art=art, herkunft=Herkunft.HEIMNETZ, name=d.name, adresse=f"{schema}://{d.host}{port}/",
                                   hinweis="im Heimnetz gefunden, Freigabe noch anhängen"))
    return funde


async def vorschlaege(art: OrtArt) -> list[Vorschlag]:
    netz = [e for e in einhaengungen() if e[2] in NETZ_ARTEN]
    if art == OrtArt.ORDNER:
        return _persoenlich() + _laufwerke(netz) + _netzlaufwerke(netz, art)
    funde = _netzlaufwerke(netz, art) + await _heimnetz(art)
    gesehen, eindeutig = set(), []
    for v in funde:
        if v.adresse not in gesehen:
            gesehen.add(v.adresse)
            eindeutig.append(v)
    return eindeutig
