#!/usr/bin/env python3
"""Scannt über eSCL, ohne Treiber, nur mit der Standardbibliothek von Python 3.9 oder neuer.

    python3 tools/escl-beispiel.py finden                  Scanner im Netz und am USB auflisten
    python3 tools/escl-beispiel.py faehigkeiten [ADRESSE]  Fähigkeiten zeigen
    python3 tools/escl-beispiel.py zustand [ADRESSE]       Zustand und Einzug zeigen
    python3 tools/escl-beispiel.py scannen [ADRESSE] [--farbe grau|farbe|sw|auto] [--dpi 300] [--einseitig] [--ziel ORDNER]

ADRESSE ist die Basis ohne /eSCL, etwa http://localhost:59515 (USB am Mac) oder http://BRW000000000000.local:8080
(WLAN). Ohne ADRESSE nimmt das Skript den ersten gefundenen Scanner, USB vor WLAN.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import urljoin

NS = {"scan": "http://schemas.hp.com/imaging/escl/2011/05/03", "pwg": "http://www.pwg.org/schemas/2010/12/sm"}
FARBMODUS = {"auto": "scan:AutoColorDetection", "farbe": "RGB24", "grau": "Grayscale8", "sw": "BlackAndWhite1"}
A4_BREITE, A4_HOEHE = 2480, 3508          # in Dreihundertstel Zoll: 210 x 297 mm


# ---- Finden ---------------------------------------------------------------------------------------------------------

def finden(sekunden: float = 3.0) -> list[dict]:
    """Sucht eSCL-Scanner über Bonjour. Mac: dns-sd, Linux: avahi-browse. Liefert Einträge mit adresse, weg, uuid."""
    if sys.platform == "darwin":
        return _finden_mac(sekunden)
    return _finden_linux()


def _finden_mac(sekunden: float) -> list[dict]:
    # dns-sd -Z gibt die Einträge als Zonendatei aus: SRV (Name, Port) und TXT (Eigenschaften) je Dienst.
    lauf = subprocess.Popen(["dns-sd", "-Z", "_uscan._tcp", "local"], stdout=subprocess.PIPE, text=True)
    time.sleep(sekunden)
    lauf.terminate()
    text = lauf.communicate()[0]
    dienste: dict[str, dict] = {}
    for zeile in text.splitlines():
        teile = zeile.split()
        if len(teile) >= 7 and teile[1] == "SRV":
            dienst = dienste.setdefault(teile[0], {})
            dienst["port"], dienst["host"] = int(teile[4]), teile[5].rstrip(".")
        elif len(teile) >= 3 and teile[1] == "TXT":
            txt = dict(re.findall(r'"?([A-Za-z_]+)=([^"]*)"?', zeile))
            dienste.setdefault(teile[0], {})["txt"] = txt
    funde = []
    for name, d in dienste.items():
        if "host" not in d:
            continue
        txt = d.get("txt", {})
        usb = d["host"] in ("localhost", "localhost.local") or "usb_VID" in txt
        host = "localhost" if usb else d["host"]
        funde.append({"name": name.split("._uscan")[0].replace("\\032", " "), "adresse": f"http://{host}:{d['port']}",
                      "weg": "usb" if usb else "wlan", "uuid": txt.get("UUID", "").upper(), "txt": txt})
    return sorted(funde, key=lambda f: f["weg"] != "usb")


def _finden_linux() -> list[dict]:
    # avahi-browse -rpt: eine Zeile je aufgelöstem Dienst, Felder mit ";" getrennt, TXT am Ende in Anführungszeichen.
    text = subprocess.run(["avahi-browse", "-rpt", "_uscan._tcp"], capture_output=True, text=True).stdout
    funde = []
    for zeile in text.splitlines():
        f = zeile.split(";")
        if len(f) < 10 or f[0] != "=":
            continue
        txt = dict(re.findall(r'"([A-Za-z_]+)=([^"]*)"', f[9]))
        adresse = f"[{f[7]}]" if ":" in f[7] else f[7]
        funde.append({"name": f[3], "adresse": f"http://{adresse}:{f[8]}", "weg": "wlan",
                      "uuid": txt.get("UUID", "").upper(), "txt": txt})
    return funde


# ---- eSCL -----------------------------------------------------------------------------------------------------------

def holen(url: str, frist: float = 10.0) -> tuple[int, dict, bytes]:
    try:
        with urllib.request.urlopen(url, timeout=frist) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as f:
        return f.code, dict(f.headers), f.read()


def faehigkeiten(basis: str) -> ET.Element:
    status, _, daten = holen(f"{basis}/eSCL/ScannerCapabilities")
    if status != 200:
        raise SystemExit(f"Fähigkeiten: HTTP {status}")
    return ET.fromstring(daten)


def zustand(basis: str) -> tuple[str, str]:
    """(pwg:State, scan:AdfState), etwa ("Idle", "ScannerAdfLoaded")."""
    status, _, daten = holen(f"{basis}/eSCL/ScannerStatus", frist=5.0)
    if status != 200:
        raise SystemExit(f"Zustand: HTTP {status}")
    w = ET.fromstring(daten)
    lage = w.findtext("pwg:State", "", NS)
    einzug = w.findtext("scan:AdfState", "", NS)
    return lage, einzug


def auftrag_xml(farbe: str, dpi: int, beidseitig: bool, version: str = "2.63") -> bytes:
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<scan:ScanSettings xmlns:scan="{NS['scan']}" xmlns:pwg="{NS['pwg']}">
  <pwg:Version>{version}</pwg:Version>
  <scan:Intent>Document</scan:Intent>
  <pwg:ScanRegions><pwg:ScanRegion>
    <pwg:Height>{A4_HOEHE}</pwg:Height><pwg:Width>{A4_BREITE}</pwg:Width>
    <pwg:XOffset>0</pwg:XOffset><pwg:YOffset>0</pwg:YOffset>
    <pwg:ContentRegionUnits>escl:ThreeHundredthsOfInches</pwg:ContentRegionUnits>
  </pwg:ScanRegion></pwg:ScanRegions>
  <pwg:InputSource>Feeder</pwg:InputSource>
  <scan:Duplex>{'true' if beidseitig else 'false'}</scan:Duplex>
  <scan:ColorMode>{FARBMODUS[farbe]}</scan:ColorMode>
  <scan:XResolution>{dpi}</scan:XResolution>
  <scan:YResolution>{dpi}</scan:YResolution>
  <pwg:DocumentFormat>image/jpeg</pwg:DocumentFormat>
</scan:ScanSettings>""".encode()


def scannen(basis: str, farbe: str, dpi: int, beidseitig: bool, ziel: Path) -> list[Path]:
    # 1. Warten, bis das Gerät frei ist (nach einem Auftrag steht es kurz auf Processing).
    for _ in range(30):
        lage, einzug = zustand(basis)
        if lage == "Idle":
            break
        time.sleep(1)
    else:
        raise SystemExit(f"Scanner bleibt beschäftigt ({lage})")
    if einzug != "ScannerAdfLoaded":
        raise SystemExit(f"Kein Papier im Einzug ({einzug})")

    # 2. Auftrag anlegen. 201 mit Location; 409 heißt: Einzug leer, kein Auftrag entstanden.
    anfrage = urllib.request.Request(f"{basis}/eSCL/ScanJobs", data=auftrag_xml(farbe, dpi, beidseitig),
                                     headers={"Content-Type": "text/xml"}, method="POST")
    try:
        with urllib.request.urlopen(anfrage, timeout=30) as r:
            ort = r.headers["Location"]
    except urllib.error.HTTPError as f:
        raise SystemExit("Einzug leer (409)" if f.code == 409 else f"Auftrag abgelehnt: HTTP {f.code}")
    auftrag = urljoin(basis + "/", ort).rstrip("/")   # Location kann relativ sein und mit / enden

    # 3. Seiten holen, bis 404 kommt. Die erste Seite braucht am längsten (Einzug, Lampe).
    ziel.mkdir(parents=True, exist_ok=True)
    dateien = []
    try:
        while True:
            status, _, daten = holen(f"{auftrag}/NextDocument", frist=120.0)
            if status == 404:
                break
            if status == 503:
                time.sleep(1)
                continue
            if status != 200:
                raise SystemExit(f"Seite: HTTP {status}")
            datei = ziel / f"Seite-{len(dateien) + 1:03d}.jpg"
            datei.write_bytes(daten)
            dateien.append(datei)
            print(f"{datei.name}: {len(daten) / 1024:.0f} KB")
    except KeyboardInterrupt:
        # 4. Abbrechen: DELETE auf den Auftrag.
        urllib.request.urlopen(urllib.request.Request(auftrag, method="DELETE"), timeout=10)
        raise
    return dateien


# ---- Aufruf ---------------------------------------------------------------------------------------------------------

def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("befehl", choices=["finden", "faehigkeiten", "zustand", "scannen"])
    p.add_argument("adresse", nargs="?")
    p.add_argument("--farbe", choices=list(FARBMODUS), default="grau")
    p.add_argument("--dpi", type=int, default=300)
    p.add_argument("--einseitig", action="store_true")
    p.add_argument("--ziel", type=Path, default=Path("scans") / time.strftime("%Y-%m-%d %H-%M-%S"))
    a = p.parse_args()

    if a.befehl == "finden":
        for f in finden():
            print(f"{f['weg']:5} {f['adresse']:45} {f['name']}  UUID {f['uuid']}")
        return
    basis = (a.adresse or next(iter(finden()), {}).get("adresse") or sys.exit("Kein Scanner gefunden")).rstrip("/")
    if a.befehl == "faehigkeiten":
        w = faehigkeiten(basis)
        print("Modell:", w.findtext("pwg:MakeAndModel", "", NS), " eSCL", w.findtext("pwg:Version", "", NS))
        caps = w.find("scan:Adf/scan:AdfSimplexInputCaps", NS)
        print("dpi:", sorted({int(x.text) for x in caps.iterfind(".//scan:DiscreteResolution/scan:XResolution", NS)}))
        print("Farben:", [x.text for x in caps.iterfind(".//scan:ColorModes/scan:ColorMode", NS)])
        print("Formate:", sorted({x.text for x in caps.iterfind(".//pwg:DocumentFormat", NS)}))
        print("Beidseitig:", w.find("scan:Adf/scan:AdfDuplexInputCaps", NS) is not None)
        print("Einzug-Optionen:", [x.text for x in w.iterfind("scan:Adf/scan:AdfOptions/scan:AdfOption", NS)])
    elif a.befehl == "zustand":
        print(*zustand(basis))
    else:
        dateien = scannen(basis, a.farbe, a.dpi, not a.einseitig, a.ziel)
        print(f"{len(dateien)} Seiten in {a.ziel}")


if __name__ == "__main__":
    main()
