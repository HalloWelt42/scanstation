# Schnittstelle der Scanstation

Sie tut alles aus dieser Anleitung dauerhaft: Sie sucht das Gerät, wählt USB vor WLAN, scannt auf Knopfdruck oder selbsttätig, sammelt Seiten zu Stapeln, legt sie in Ordnern, auf dem NAS (SMB) oder per WebDAV ab und hält sie für Apps wie Klartext bereit. Andere Programme sprechen nicht mehr mit dem Gerät, sondern mit ihr, über eine offene Schnittstelle unter `/api/v1` ohne Anmeldung. Die Maschinenbeschreibung liegt unter `/api/v1/openapi.json`.

Jede App nennt sich im Kopf `X-Scanstation-App: <Name>`. So sieht man in der Scanstation, wer sie nutzt.

| Aufruf | Zweck |
|---|---|
| `GET /api/v1/stand` | Name und Fassung des Dienstes |
| `GET /api/v1/zustand` | Lage (`kein_geraet`, `bereit`, `scannt`, `beschaeftigt`, `stoerung`), Einzug, Betriebsart, Gerät, Fortschritt |
| `GET /api/v1/faehigkeiten` | Fähigkeiten des Geräts, aufbereitet |
| `GET /api/v1/geraete`, `POST /api/v1/geraete/suchen` | gefundene Geräte, neu suchen |
| `GET /api/v1/einstellungen`, `PATCH /api/v1/einstellungen` | Scanwerte, Betriebsart `automatisch` oder `knopf`, Ziel |
| `GET /api/v1/einstellungen/vorgabe` | Scanwerte ab Werk, zum Zurücksetzen über `PATCH` |
| `POST /api/v1/scans` | Scan starten, Antwort `202 {"stapel": "<Kennung>"}` |
| `DELETE /api/v1/scans/aktuell` | laufenden Scan abbrechen |
| `GET /api/v1/stapel?ziel=app:Klartext&nicht_abgeholt_von=Klartext` | Abholfach einer App |
| `GET /api/v1/stapel/{id}` | ein Stapel mit seinen Seiten |
| `GET /api/v1/stapel/{id}/seiten/{n}`, `.../vorschau/{n}` | Seite als JPEG, Vorschau 480 px |
| `GET /api/v1/stapel/{id}/pdf` | ganzer Stapel als PDF |
| `POST /api/v1/stapel/{id}/seiten/{n}/drehen` | drehen, Rumpf `{"grad": 90}`, 180 oder 270 |
| `PUT /api/v1/stapel/{id}/reihenfolge` | neu ordnen, Rumpf `{"seiten": [2, 1, 3]}` |
| `POST /api/v1/stapel/{id}/abschliessen` | Stapel schließen |
| `POST /api/v1/stapel/{id}/ablegen?ort=<Kennung>` | an einen Speicherort schreiben |
| `POST /api/v1/stapel/{id}/abgeholt` | als abgeholt vermerken, Rumpf `{"app": "Klartext"}` |
| `DELETE /api/v1/stapel/{id}` | löschen, erst mit `?bestaetigt=true` |
| `GET /api/v1/orte`, `POST`, `PUT`, `DELETE /api/v1/orte/{id}` | Speicherorte verwalten |
| `GET /api/v1/ereignisse` | Ereignisse als Server-Sent Events |

Einen Scan starten, mit eigenen Werten und Ziel:

```bash
curl -s -X POST http://127.0.0.1:8583/api/v1/scans \
     -H 'Content-Type: application/json' -H 'X-Scanstation-App: Klartext' \
     -d '{"einstellungen": {"seiten": "beidseitig", "farbe": "grau", "dpi": 300, "format": "jpeg",
                           "leere_weglassen": true, "zuschneiden": true, "doppeleinzug": true},
          "stapel": "neu", "ziel": "app:Klartext"}'
# {"stapel": "<Kennung>"}
```

Löschen geht immer in zwei Schritten. Ohne `bestaetigt=true` antwortet die Scanstation mit `428` und zeigt, was gelöscht würde:

```bash
curl -s -X DELETE http://127.0.0.1:8583/api/v1/stapel/<Kennung>
# 428 {"detail": "Bestätigung fehlt", "vorschau": {"stapel": "...", "seiten": [...], "bytes": ..., "pfade": [...]}}
curl -s -X DELETE 'http://127.0.0.1:8583/api/v1/stapel/<Kennung>?bestaetigt=true'
```

Ereignisse mitlesen, statt zu fragen:

```bash
curl -sN http://127.0.0.1:8583/api/v1/ereignisse
# event: zustand
# data: {"lage": "scannt", "einzug": "belegt", ...}
# event: seite
# data: {"stapel": "<Kennung>", "nummer": 1, "seite": {...}}
```

Die Arten sind `zustand`, `seite`, `stapel`, `fehler` und `orte`. Gleich nach dem Verbinden kommt der aktuelle Zustand. Ist 15 Sekunden lang nichts los, kommt die Kommentarzeile `: ruhe`, damit die Verbindung offen bleibt.

So holt eine App ihre Scans ab:

```python
import httpx

basis = "http://127.0.0.1:8583/api/v1"
kopf = {"X-Scanstation-App": "Klartext"}
with httpx.Client(headers=kopf) as c:
    laeuft = (c.get(f"{basis}/zustand").json().get("fortschritt") or {}).get("stapel")
    for stapel in c.get(f"{basis}/stapel", params={"ziel": "app:Klartext", "nicht_abgeholt_von": "Klartext"}).json():
        if stapel["kennung"] == laeuft:
            continue                                   # wird gerade gescannt, beim nächsten Mal abholen
        for n in range(1, len(stapel["seiten"]) + 1):
            bild = c.get(f"{basis}/stapel/{stapel['kennung']}/seiten/{n}").content
            ...                                        # in der App ablegen
        c.post(f"{basis}/stapel/{stapel['kennung']}/abgeholt", json={"app": "Klartext"})
```
