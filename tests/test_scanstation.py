"""Ablauf gegen den nachgebauten Scanner: finden, Zustand, Automatik, Scan, Stapel, Speicherorte, Löschen."""

from __future__ import annotations

import asyncio
from pathlib import Path

from conftest import UUID, NachgebauterScanner

from scanstation import bonjour, escl, fundorte, geraete
from scanstation.modelle import Einzug, Lage, ScanEinstellungen, Seiten
from scanstation.orte import unterordner


async def bis_fertig(st, frist: float = 5.0) -> None:
    for _ in range(int(frist / 0.02)):
        if st._scan is None:
            return
        await asyncio.sleep(0.02)
    raise AssertionError("Scan wurde nicht fertig")


# -- Bausteine ----------------------------------------------------------------------------------------------------

def test_dns_sd_zonen_werden_zu_einem_geraet_mit_zwei_wegen():
    text = Path(__file__).with_name("daten").joinpath("dnssd.txt").read_text()
    funde = geraete.zonen_lesen(text)
    g = geraete.zusammenlegen(funde, [])
    assert len(g) == 1
    assert [z.weg.value for z in g[0].zugaenge] == ["usb", "wlan"]
    assert g[0].zugaenge[0].adresse == "http://127.0.0.1:59515"
    assert g[0].name == "Brother ADS-1800W"
    assert g[0].verwaltung == "http://BRW000000000000.local/"


def test_suchbefehl_liefert_auch_gepufferte_ausgabe():
    """Wie dns-sd in einer Röhre: schreibt gepuffert und läuft ohne Ende. Die Suche muss trotzdem alles bekommen."""
    befehl = ["python3", "-c", "import sys, time; print('Fund ' * 50); sys.stdout.flush; time.sleep(60)"]
    aus = asyncio.run(bonjour.mitlesen(befehl, 0.8))
    assert aus.count("Fund") == 50


def test_faehigkeiten_lesen():
    f = escl.faehigkeiten_lesen(Path(__file__).with_name("daten").joinpath("faehigkeiten.xml").read_bytes())
    assert f.beidseitig and f.leere_seiten and f.zuschnitt and f.doppeleinzug
    assert f.dpi == [75, 150, 200, 240, 300, 400, 500, 600]
    assert {x.value for x in f.farben} == {"auto", "farbe", "grau", "sw"}
    assert round(f.breite_mm) == 216 and f.laenge_max_beidseitig_mm == 355.6


def test_auftrag_naechste_aufloesung_und_zusaetze():
    f = escl.faehigkeiten_lesen(Path(__file__).with_name("daten").joinpath("faehigkeiten.xml").read_bytes())
    xml = escl.auftrag_xml(ScanEinstellungen(dpi=290, seiten=Seiten.EINSEITIG), f)
    assert "<scan:XResolution>300</scan:XResolution>" in xml and "<scan:Duplex>false</scan:Duplex>" in xml
    assert "BlankPageDetectionAndRemoval" in xml
    assert "BlankPageDetectionAndRemoval" not in escl.auftrag_xml(ScanEinstellungen(), f, zusaetze=False)


def test_unterordner_muster_bleibt_unten():
    from datetime import datetime
    z = datetime(2026, 12, 15, 9, 42)
    assert unterordner("{jahr}/{monat}/{tag} {uhrzeit}", z, "abc") == "2026/12/15 09-42"
    assert unterordner("../{stapel}", z, "abc") == "abc"


# -- Ablauf über die Schnittstelle ---------------------------------------------------------------------------------

async def test_zustand_findet_usb_zuerst(app, client):
    st = app.state.steuerung
    await st._einmal_beobachten()
    z = (await client.get("/api/v1/zustand")).json()
    assert z["lage"] == "bereit" and z["einzug"] == "leer" and z["weg"] == "usb"
    assert z["geraet"]["kennung"] == UUID


async def test_ohne_papier_kein_auftrag(app, client, scanner: NachgebauterScanner):
    st = app.state.steuerung
    await st._einmal_beobachten()
    r = await client.post("/api/v1/scans", json={})
    assert r.status_code == 202
    await bis_fertig(st)
    assert st.meldung == "Kein Papier im Einzug"


async def test_automatik_scannt_einmal_und_wartet_auf_leeren_einzug(app, client, scanner: NachgebauterScanner):
    st = app.state.steuerung
    scanner.blaetter = 2
    await st._einmal_beobachten()
    await bis_fertig(st)
    stapel = (await client.get("/api/v1/stapel")).json()
    assert len(stapel) == 1 and stapel[0]["anzahl"] == 4
    assert [s["seite"] for s in stapel[0]["seiten"]] == ["unbekannt"] * 4   # leere Seiten weglassen ist an
    assert len(scanner.auftraege) == 1
    # ein liegengebliebenes Blatt startet keinen zweiten Scan, bevor der Einzug einmal leer war
    scanner.blaetter = 1
    st._gesperrt = True
    await st._einmal_beobachten()
    assert st._scan is None
    scanner.blaetter = 0
    await st._einmal_beobachten()
    scanner.blaetter = 1
    await st._einmal_beobachten()
    await bis_fertig(st)
    stapel = (await client.get("/api/v1/stapel")).json()
    assert stapel[0]["anzahl"] == 6        # in denselben offenen Stapel


async def test_per_knopf_scannt_nur_auf_anweisung_und_neuer_stapel(app, client, scanner: NachgebauterScanner):
    st = app.state.steuerung
    await client.patch("/api/v1/einstellungen", json={"betriebsart": "knopf",
                                                     "scan": {"leere_weglassen": False, "seiten": "beidseitig"}})
    scanner.blaetter = 1
    await st._einmal_beobachten()
    assert st._scan is None and st.einzug == Einzug.BELEGT
    r = await client.post("/api/v1/scans", json={"stapel": "neu"})
    kennung = r.json()["stapel"]
    await bis_fertig(st)
    s = (await client.get(f"/api/v1/stapel/{kennung}")).json()
    assert [x["seite"] for x in s["seiten"]] == ["vorne", "hinten"]
    assert (await client.get(f"/api/v1/stapel/{kennung}/seiten/1")).headers["content-type"] == "image/jpeg"
    assert (await client.get(f"/api/v1/stapel/{kennung}/vorschau/2")).status_code == 200
    pdf = await client.get(f"/api/v1/stapel/{kennung}/pdf")
    assert pdf.content.startswith(b"%PDF")


async def test_zusaetze_abgelehnt_dann_ohne(app, client, scanner: NachgebauterScanner):
    st = app.state.steuerung
    scanner.zusaetze_ablehnen = True
    scanner.blaetter = 1
    await st._einmal_beobachten()
    await bis_fertig(st)
    assert len(scanner.auftraege) == 2 and st.zusaetze_ok is False
    assert (await client.get("/api/v1/stapel")).json()[0]["anzahl"] == 2


async def test_drehen_ordnen_und_loeschen_nur_bestaetigt(app, client, scanner: NachgebauterScanner):
    st = app.state.steuerung
    scanner.blaetter = 2
    await st._einmal_beobachten()
    await bis_fertig(st)
    k = (await client.get("/api/v1/stapel")).json()[0]["kennung"]
    s = (await client.post(f"/api/v1/stapel/{k}/seiten/1/drehen", json={"grad": 90})).json()
    assert (s["seiten"][0]["breite"], s["seiten"][0]["hoehe"]) == (351, 248)
    erste = s["seiten"][0]["datei"]
    s = (await client.put(f"/api/v1/stapel/{k}/reihenfolge", json={"seiten": [4, 3, 2, 1]})).json()
    assert s["seiten"][3]["datei"] == erste
    assert (await client.put(f"/api/v1/stapel/{k}/reihenfolge", json={"seiten": [1, 1, 2, 3]})).status_code == 422
    r = await client.delete(f"/api/v1/stapel/{k}/seiten", params={"nummern": "1,2"})
    assert r.status_code == 428 and len(r.json()["vorschau"]["seiten"]) == 2
    assert (await client.get(f"/api/v1/stapel/{k}")).json()["anzahl"] == 4
    r = await client.delete(f"/api/v1/stapel/{k}/seiten", params={"nummern": "1,2", "bestaetigt": "true"})
    assert r.json()["anzahl"] == 2
    assert (await client.delete(f"/api/v1/stapel/{k}")).status_code == 428
    assert (await client.delete(f"/api/v1/stapel/{k}", params={"bestaetigt": "true"})).status_code == 200
    assert (await client.get(f"/api/v1/stapel/{k}")).status_code == 404


async def test_ordner_als_ziel_bekommt_den_stapel(app, client, scanner: NachgebauterScanner, tmp_path: Path):
    st = app.state.steuerung
    ziel = tmp_path / "Scans"
    r = await client.post("/api/v1/orte/pruefen", json={"name": "Mac", "art": "ordner", "adresse": str(ziel)})
    assert r.json()["erreichbar"] and r.json()["schreiben_geprueft"]
    ort = (await client.post("/api/v1/orte", json={"name": "Mac", "art": "ordner", "adresse": str(ziel),
                                                   "muster": "{stapel}", "standard": True})).json()
    assert ort["standard"] and ort["stand"]["erreichbar"]
    assert (await client.get("/api/v1/einstellungen")).json()["ziel"] == ort["kennung"]
    scanner.blaetter = 1
    await st._einmal_beobachten()
    await bis_fertig(st)
    s = (await client.get("/api/v1/stapel")).json()[0]
    assert sorted(p.name for p in (ziel / s["kennung"]).iterdir()) == ["Seite-001.jpg", "Seite-002.jpg"]
    assert s["abgelegt"][0]["ort"] == ort["kennung"]
    # Ort entfernen nur bestätigt, das Ziel fällt auf die Ablage zurück, Dateien bleiben
    assert (await client.delete(f"/api/v1/orte/{ort['kennung']}")).status_code == 428
    assert (await client.delete(f"/api/v1/orte/{ort['kennung']}", params={"bestaetigt": "true"})).status_code == 200
    assert (await client.get("/api/v1/einstellungen")).json()["ziel"] == "ablage"
    assert (ziel / s["kennung"] / "Seite-001.jpg").exists()


async def test_laufwerk_fehlt_gilt_als_getrennt(client):
    r = await client.post("/api/v1/orte/pruefen", json={"name": "USB", "art": "ordner",
                                                        "adresse": "/Volumes/GibtEsNicht4711/Scans"})
    assert r.json() == {"erreichbar": False, "frei_bytes": None, "gesamt_bytes": None, "schreiben_geprueft": False,
                        "meldung": "Laufwerk nicht angeschlossen"}


async def test_passwort_kommt_nie_zurueck(client, tmp_path: Path):
    r = await client.post("/api/v1/orte", json={"name": "NAS", "art": "smb", "adresse": "smb://127.0.0.1:1/x/y",
                                                "benutzer": "scanner", "passwort": "geheim123"})
    assert r.status_code == 201
    assert "geheim123" not in r.text and r.json()["hat_passwort"] is True
    assert "geheim123" not in (await client.get("/api/v1/einstellungen")).text
    assert "geheim123" not in (tmp_path / "einstellungen.json").read_text()


async def test_abholfach_einer_app(app, client, scanner: NachgebauterScanner):
    st = app.state.steuerung
    await client.patch("/api/v1/einstellungen", json={"ziel": "app:Klartext"})
    assert (await client.patch("/api/v1/einstellungen", json={"ziel": "gibtsnicht"})).status_code == 422
    scanner.blaetter = 1
    await st._einmal_beobachten()
    await bis_fertig(st)
    kopf = {"X-Scanstation-App": "Klartext"}
    fach = (await client.get("/api/v1/stapel", params={"ziel": "app:Klartext", "nicht_abgeholt_von": "Klartext"},
                             headers=kopf)).json()
    assert len(fach) == 1
    await client.post(f"/api/v1/stapel/{fach[0]['kennung']}/abgeholt", json={"app": "Klartext"}, headers=kopf)
    fach = (await client.get("/api/v1/stapel", params={"ziel": "app:Klartext", "nicht_abgeholt_von": "Klartext"})).json()
    assert fach == []
    apps = (await client.get("/api/v1/apps")).json()
    assert apps[0]["name"] == "Klartext" and apps[0]["anfragen"] == 2


async def test_scanner_weg_dann_kein_geraet(app, client, scanner: NachgebauterScanner, funde):
    st = app.state.steuerung
    await st._einmal_beobachten()
    scanner.erreichbar = False
    await st._einmal_beobachten()      # Zugang gestört
    await st._einmal_beobachten()      # neu verbinden scheitert
    assert st.lage == Lage.KEIN_GERAET
    scanner.erreichbar = True
    await st._einmal_beobachten()
    assert st.lage == Lage.BEREIT


async def test_ereignisse_erreichen_jeden_zuhoerer_und_draengeln_nicht():
    # der Strom selbst wird im Betrieb gegen den echten Server geprüft (ASGITransport puffert endlose Antworten)
    from scanstation.ereignisse import PLATZ, Ereignisse
    e = Ereignisse()
    a, b = e.hoeren(), e.hoeren()
    na, nb = asyncio.ensure_future(anext(a)), asyncio.ensure_future(anext(b))
    await asyncio.sleep(0)
    e.melden("seite", {"nummer": 1})
    assert (await na).daten == {"nummer": 1} and (await nb).art == "seite"
    for i in range(PLATZ + 5):
        e.melden("seite", {"nummer": i})
    assert (await anext(a)).daten == {"nummer": 5}      # die ältesten fallen weg, nie blockiert der Melder
    await a.aclose(); await b.aclose()


async def test_ziel_eines_stapels_umstellen_legt_gleich_ab(app, client, scanner: NachgebauterScanner, tmp_path: Path):
    st = app.state.steuerung
    await client.patch("/api/v1/einstellungen", json={"betriebsart": "knopf", "scan": {"leere_weglassen": False}})
    scanner.blaetter = 1
    await st._einmal_beobachten()
    kennung = (await client.post("/api/v1/scans", json={"stapel": "neu"})).json()["stapel"]
    await bis_fertig(st)
    assert (await client.put(f"/api/v1/stapel/{kennung}/ziel", json={"ziel": "gibtsnicht"})).status_code == 422
    s = (await client.put(f"/api/v1/stapel/{kennung}/ziel", json={"ziel": "app:Klartext"})).json()
    assert s["ziel"] == "app:Klartext" and s["abgelegt"] == []
    ziel = tmp_path / "Archiv"
    ort = (await client.post("/api/v1/orte", json={"name": "Archiv", "art": "ordner", "adresse": str(ziel),
                                                   "muster": "{stapel}"})).json()
    s = (await client.put(f"/api/v1/stapel/{kennung}/ziel", json={"ziel": ort["kennung"]})).json()
    assert s["abgelegt"][0]["ort"] == ort["kennung"]
    assert sorted(p.name for p in (ziel / kennung).iterdir()) == ["Seite-001.jpg", "Seite-002.jpg"]


async def test_heimnetz_aus_laesst_nur_den_mac_selbst_zu(client):
    assert (await client.get("/api/v1/stand")).status_code == 200
    await client.patch("/api/v1/einstellungen", json={"offen": False})
    vorbau = {"X-Forwarded-For": "192.0.2.7"}
    r = await client.get("/api/v1/zustand", headers=vorbau)
    assert r.status_code == 403 and r.json()["nur_hier"] is True
    assert (await client.get("/api/v1/zustand")).status_code == 200
    await client.patch("/api/v1/einstellungen", json={"offen": True})
    assert (await client.get("/api/v1/zustand", headers=vorbau)).status_code == 200


async def test_stand_nennt_die_adresse_im_heimnetz(client, monkeypatch):
    monkeypatch.setenv("SCANSTATION_ADRESSE", "https://scanstation.example")
    assert (await client.get("/api/v1/stand")).json()["adresse"] == "https://scanstation.example"


async def test_vorgabe_setzt_die_scanwerte_zurueck(client):
    await client.patch("/api/v1/einstellungen", json={"scan": {"farbe": "grau", "dpi": 600, "seiten": "einseitig"}})
    vorgabe = (await client.get("/api/v1/einstellungen/vorgabe")).json()
    assert vorgabe["dpi"] == 300 and vorgabe["farbe"] == "auto"
    zurueck = (await client.patch("/api/v1/einstellungen", json={"scan": vorgabe})).json()
    assert zurueck["scan"] == vorgabe


def test_einhaengetabelle_wird_zu_freigaben():
    text = ("/dev/disk3s1s1 on / (apfs, sealed, local, read-only, journaled)\n"
            "//alpha@nas._smb._tcp.local/daten on /Volumes/daten (smbfs, nodev, nosuid, mounted by alpha)\n"
            "//GUEST:@pi.local/Scan%20Ablage on /Volumes/Scan Ablage (smbfs, nodev)\n")
    netz = [e for e in fundorte.mount_lesen(text) if e[2] in fundorte.NETZ_ARTEN]
    assert [p for _, p, _ in netz] == ["/Volumes/daten", "/Volumes/Scan Ablage"]
    assert fundorte.freigabe_adresse(netz[0][0]) == ("smb://nas.local/daten", "alpha")
    assert fundorte.freigabe_adresse(netz[1][0]) == ("smb://pi.local/Scan Ablage", None)


def test_dns_sd_srv_zeilen_fuer_beliebige_dienste():
    text = ("DXP4800PRO\\032Büro._smb._tcp  SRV  0 0 445 nas-buero.local. ; Replace\n"
            "fritz-box._smb._tcp SRV 0 0 445 fritz.box.\n")
    assert [(d.name, d.host, d.port) for d in bonjour.srv_lesen(text, "_smb._tcp")] == [
        ("DXP4800PRO Büro", "nas-buero.local", 445), ("fritz-box", "fritz.box", 445)]


async def test_ordnerwahl_zeigt_nur_ordner_und_legt_neue_an(client, tmp_path: Path):
    tmp_path = tmp_path / "wahl"
    tmp_path.mkdir()
    (tmp_path / "Belege").mkdir()
    (tmp_path / ".versteckt").mkdir()
    (tmp_path / "brief.pdf").write_bytes(b"%PDF")
    r = await client.get("/api/v1/orte/ordner", params={"pfad": str(tmp_path)})
    blick = r.json()
    assert [o["name"] for o in blick["ordner"]] == ["Belege"] and blick["schreibbar"]
    assert blick["oben"] == str(tmp_path.resolve().parent)
    r = await client.post("/api/v1/orte/ordner", json={"pfad": str(tmp_path), "name": "Scans 2027"})
    assert r.status_code == 201 and r.json()["pfad"].endswith("/Scans 2027")
    for falsch in ("../raus", ".neu", "a/b"):
        r = await client.post("/api/v1/orte/ordner", json={"pfad": str(tmp_path), "name": falsch})
        assert r.status_code >= 400
    r = await client.get("/api/v1/orte/ordner", params={"pfad": str(tmp_path / "fehlt")})
    assert r.status_code >= 400 and "gibt es nicht" in r.json()["detail"]


async def test_automatik_wartet_nach_dem_einlegen(app, client, scanner: NachgebauterScanner):
    st = app.state.steuerung
    assert (await client.patch("/api/v1/einstellungen", json={"einzug_ruhe_s": 0.5})).status_code == 200
    scanner.blaetter = 1
    await st._einmal_beobachten()
    assert scanner.auftraege == [] and st._scan is None     # gerade eingelegt: noch kein Auftrag
    await asyncio.sleep(0.6)
    await st._einmal_beobachten()
    await bis_fertig(st)
    assert len(scanner.auftraege) == 1


async def test_beschaeftigt_mit_papier_wiederholt_denselben_auftrag(app, client, scanner: NachgebauterScanner):
    """So meldet sich der Scanner, solange der Einzug das gerade eingelegte Blatt noch fasst."""
    st = app.state.steuerung
    scanner.blaetter, scanner.beschaeftigt = 1, 2
    await st._einmal_beobachten()
    await bis_fertig(st)
    assert len(scanner.auftraege) == 3 and len(set(scanner.auftraege)) == 1
    assert st.stufe == 0 and st.meldung is None
    assert (await client.get("/api/v1/stapel")).json()[0]["anzahl"] == 2


async def test_409_mit_papier_ist_kein_leerer_einzug_sondern_stufe_tiefer(app, client, scanner: NachgebauterScanner):
    st = app.state.steuerung
    assert (await client.patch("/api/v1/einstellungen", json={"belegt_versuche": 1})).status_code == 200
    scanner.blaetter, scanner.lehnt_409_ab = 1, "AutoColorDetection"
    await st._einmal_beobachten()
    await bis_fertig(st)
    assert len(scanner.auftraege) == 3 and "<scan:ColorMode>RGB24</scan:ColorMode>" in scanner.auftraege[-1]
    assert st.stufe == 2 and "automatische Farbe" in st.meldung
    assert (await client.get("/api/v1/stapel")).json()[0]["anzahl"] == 2
