# Scanstation

Ein Einzugsscanner für alle Geräte und Apps im Heimnetz. Die Scanstation läuft auf dem Mac, an dem der Scanner hängt, spricht ihn ohne Treiber über eSCL an (per USB oder im WLAN) und macht ihn über eine offene Schnittstelle für jedes Gerät nutzbar: im Browser am iPad, am Telefon oder aus einer eigenen App heraus.

![Scannen: Gerät, Einstellungen und der aktuelle Stapel](docs/bilder/scannen.png)

## Was sie kann

- **Automatisch oder per Knopf**: Papier einlegen, und der Scan startet von selbst. Oder erst auf Anweisung, aus der Oberfläche oder einer App.
- **Stapel**: Seiten sammeln sich zu Stapeln. Drehen, neu ordnen, einzelne Seiten löschen, als PDF laden. Jede Seite lässt sich groß ansehen, blättern und bis 300 % vergrößern.
- **Speicherorte**: Ein Ordner am Mac, ein Laufwerk, ein NAS über SMB oder ein WebDAV-Dienst. Ordner wählt man direkt in der Scanstation, Laufwerke und Freigaben im Heimnetz findet sie selbst. Jeder Stapel bekommt ein Ziel, der Standard gilt für neue Stapel; der erste Ort wird Standard. In der Mac-App zeigt der Finder jeden Ort und jeden Stapel. Passwörter liegen im Schlüsselbund des Macs.
- **Für Apps**: Eine App holt fertige Stapel aus ihrem Abholfach ab oder startet selbst Scans. Ereignisse kommen live als Server-Sent Events.
- **Offen im Heimnetz oder nur am Mac**: Ein Schalter, ohne Anmeldung, ohne Konto.
- **Nichts verschwindet von selbst**: Gelöscht wird nur nach einer Vorschau, was genau wo verloren geht.
- **Darstellung**: Hell, Dunkel oder wie das System, drei Schriftgrößen, alles bleibt gespeichert.

| Ablage | Anbinden |
|---|---|
| ![Ablage mit Speicherorten und Stapeln](docs/bilder/ablage.png) | ![Anbinden mit Adresse, Apps und Schnittstelle](docs/bilder/anbinden.png) |
| **Gerät** | **Dunkel** |
| ![Gerät mit Angaben und Fähigkeiten](docs/bilder/geraet.png) | ![Scannen in der dunklen Darstellung](docs/bilder/scannen-dunkel.png) |
| **Ort wählen** | **Seite ansehen** |
| ![Speicherort hinzufügen mit Ordnerwahl und gefundenen Orten](docs/bilder/ort-waehlen.png) | ![Eine Seite groß in Breite](docs/bilder/seite-ansehen.png) |

<p align="center"><img src="docs/bilder/telefon.png" alt="Scannen am Telefon" width="300"></p>

## Einrichten

Voraussetzung sind Python ab 3.12, npm für Schrift und Symbole der Oberfläche (ohne Bauschritt) und ein Scanner, der eSCL spricht. Das tun die meisten Geräte, die ohne Treiber am Mac scannen.

```bash
git clone https://github.com/HalloWelt42/scanstation.git
cd scanstation
python3 -m venv .venv
.venv/bin/pip install -e .
npm install
.venv/bin/uvicorn --factory scanstation.main:app_bauen --host 127.0.0.1 --port 8583
```

Danach ist die Oberfläche unter `http://127.0.0.1:8583` erreichbar. Andere Geräte im Heimnetz erreichen sie über einen Vorbau mit https. Seine Adresse gehört in `SCANSTATION_ADRESSE`, damit die Oberfläche sie unter Anbinden zeigt. Daten und Einstellungen liegen in `~/Library/Application Support/Scanstation`, ein anderer Ort geht über `SCANSTATION_DATEN`.

### Als Mac-App

Fertig gebaut für Macs mit Apple-Chip: die DMG aus den [Releases](https://github.com/HalloWelt42/scanstation/releases/latest) laden, öffnen und Scanstation in Programme ziehen. Die App ist nicht bei Apple beglaubigt. Beim ersten Start meldet macOS deshalb, dass es sie nicht prüfen kann. Unter Systemeinstellungen, Datenschutz & Sicherheit lässt sie sich dann mit "Dennoch öffnen" starten, oder einmal im Terminal:

```bash
xattr -dr com.apple.quarantine /Applications/Scanstation.app
```

Selbst bauen: Die App bringt den Dienst samt Python mit, startet ihn selbst und hält ihn beim Beenden wieder an. Läuft am Port schon eine Scanstation, nutzt sie diese. Hell, Dunkel und die Schriftgröße gibt es auch im Menü Darstellung, die Ansichten im Menü Ansicht mit ⌘1 bis ⌘4.

```bash
.venv/bin/pip install -e '.[buendeln]'
npm run app
```

Die DMG liegt danach unter `app/src-tauri/target/release/bundle/dmg/`. Die App liest `app.json` im Datenordner: `host` (Vorgabe `0.0.0.0`, also auch für andere Geräte im Heimnetz, `127.0.0.1` nur für diesen Mac), `port` (Vorgabe 8583) und `adresse` (wie andere Geräte die Scanstation erreichen, sonst der Name des Macs im Netz). Das Protokoll des Dienstes steht in `~/Library/Logs/Scanstation/dienst.log`.

### Ohne Scanner ausprobieren

Ein nachgebauter Scanner liefert erfundene Seiten. So entstehen auch die Bilder oben.

```bash
SCANSTATION_DATEN=/tmp/scanstation-probe .venv/bin/python tools/vorfuehrung.py --port 8590
```

```bash
curl -X POST 'http://127.0.0.1:8590/vorfuehrung/papier?blaetter=3'
```

## Schnittstelle

Alles, was die Oberfläche tut, geht auch über `/api/v1`. Jede App nennt sich im Kopf `X-Scanstation-App: <Name>`.

```bash
curl -X POST http://127.0.0.1:8583/api/v1/scans \
  -H 'Content-Type: application/json' -H 'X-Scanstation-App: MeineApp' \
  -d '{"einstellungen": {"farbe": "grau", "dpi": 300}}'
```

- [docs/SCHNITTSTELLE.md](docs/SCHNITTSTELLE.md): alle Aufrufe, Ereignisse und Beispiele
- [docs/ESCL.md](docs/ESCL.md): wie man einen eSCL-Scanner selbst anspricht, Schritt für Schritt
- [tools/escl-beispiel.py](tools/escl-beispiel.py): eSCL ohne Zusatzpakete, zum Nachbauen

## Prüfen

```bash
.venv/bin/pip install -e '.[entwicklung]'
.venv/bin/pytest
```

## Lizenz

**Nicht-kommerzielle Nutzung** - Siehe [LICENSE](LICENSE)

Erlaubt: Private Nutzung, Installation, persönliche Anpassungen, Teilen mit Quellenangabe

Verboten: Kommerzielle Nutzung, Verkauf, Einbindung in kommerzielle Produkte

---

## Unterstützen

Scanstation ist ein privates Hobby-Projekt. Kein Tracking, keine Werbung, keine Kompromisse.

Wenn dir das Projekt gefällt, kannst du es weitersagen oder einen Stern dalassen - oder direkt hier:

[![Ko-fi](https://ko-fi.com/img/githubbutton_sm.svg)](https://ko-fi.com/HalloWelt42)

**Crypto:**

| Coin | Adresse |
|------|---------|
| BTC | `bc1qnd599khdkv3v3npmj9ufxzf6h4fzanny2acwqr` |
| DOGE | `DL7tuiYCqm3xQjMDXChdxeQxqUGMACn1ZV` |
| ETH | `0x8A28fc47bFFFA03C8f685fa0836E2dBe1CA14F27` |

Copyright (c) 2025-2026 HalloWelt42
