# eSCL am Einzugsscanner: technische Anleitung

So spricht man einen eSCL-Scanner ohne Treiber an, am USB des Macs, im WLAN und auf einem Pi. Jeder Schritt hat den echten Aufruf, die Antwort des Geräts und eine Erklärung. Erprobt mit dem Einzugsscanner ADS-1800W, die Werte unten sind an ihm gemessen. Ein vollständiges Beispiel ohne Zusatzpakete liegt unter [tools/escl-beispiel.py](../tools/escl-beispiel.py).

## 1. Das Gerät

| Merkmal | Wert |
|---|---|
| Modell | ADS-1800W, Einzugsscanner, kein Vorlagenglas |
| Einzug | bis 50 Blatt, einseitig und beidseitig in einem Durchgang |
| USB | Hersteller-ID `0x04f9` (dezimal 1273), Produkt-ID `0x0708` (dezimal 1800), USB 3 |
| eSCL-Version | 2.63 |
| eSCL-UUID | `00000000-1111-2222-3333-444444444444`, am USB und im WLAN dieselbe |
| Name im Netz | `BRW000000000000`, über Bonjour `BRW000000000000.local` |
| eSCL im WLAN | `http://BRW000000000000.local:8080/eSCL` und `https://BRW000000000000.local:443/eSCL` |
| eSCL am USB (Mac) | `http://localhost:<Port>/eSCL`, der Port wechselt bei jedem Anstecken |
| Firmware | MAIN 2.06 |

Die UUID ist der Schlüssel, um dasselbe Gerät auf beiden Wegen zu erkennen. Ein Programm, das den Scanner am USB und im WLAN findet, legt beide Funde über die UUID zusammen und nimmt bevorzugt den USB-Weg, weil er schneller ist und nicht vom WLAN abhängt.

## 2. Wie man das Gerät erreicht

### 2.1 Am USB des Macs

macOS kennt das Gerät und bietet es über einen eigenen Dienst an. Beim Anstecken legt das System einen launchd-Dienst an:

```
system/com.apple.print.ippusb.Brother.ADS-1800W.<Seriennummer>
program = /usr/libexec/ippusbd
sockets: node name = localhost, service name = <Port> (stream)
```

Was dabei passiert: launchd hält den Port offen und startet `ippusbd` erst beim ersten Zugriff. `ippusbd` übersetzt HTTP auf dem Port in die USB-Übertragung zum Gerät. Nach kurzem Leerlauf beendet sich der Dienst wieder, der Port bleibt aber bei launchd. Er lauscht nur auf `127.0.0.1` und `::1`. Von einem anderen Rechner aus ist der USB-Weg darum nicht erreichbar, und das ist so gewollt.

Der Port ist bei jedem Anstecken ein anderer. Ein Programm darf ihn nie fest eintragen, sondern sucht ihn jedes Mal über Bonjour (Abschnitt 3).

### 2.2 Im WLAN

Der Scanner bietet eSCL selbst an, über http auf Port 8080 und über https auf Port 443 mit einem Zertifikat, das er sich selbst ausgestellt hat. Der Name endet auf `.local` und wird über mDNS aufgelöst. Das kann jeder Mac von sich aus, ein Linux-Rechner mit Avahi auch.

Eine Falle gibt es in Docker: Ein Container sieht kein mDNS, `.local` geht dort nicht (`socket.gaierror: Name or service not known`). Ein Dienst im Container braucht darum eine Adresse ohne `.local`. Entweder schreibt der Rechner sie in die Einstellungen des Dienstes, oder das Gerät bekommt einen festen Namen im Heimnetz-DNS.

### 2.3 Auf dem Pi (Linux)

Auf dem Pi geht nur der WLAN-Weg. Avahi löst `.local` auf, `avahi-browse` findet das Gerät. Zusätzlich gibt es SANE mit dem Backend `sane-airscan`:

```bash
scanimage -L
# device `escl:https://<Adresse>:443' ...
# device `airscan:e0:Brother ADS-1800W [000000000000]' ...
```

SANE bietet aber nur einen Teil an: Auflösung, Farbe oder Grau, Einzug einseitig oder beidseitig, Bereich, Helligkeit, Kontrast. Schwarzweiß, leere Seiten weglassen, Zuschnitt und PDF fehlen. Wer alles nutzen will, spricht eSCL selbst, so wie hier beschrieben.

## 3. Den Scanner finden (Bonjour)

eSCL-Scanner melden sich über Bonjour unter dem Diensttyp `_uscan._tcp` (http) und `_uscans._tcp` (https). Jeder Eintrag hat einen SRV-Teil mit Rechnername und Port und einen TXT-Teil mit Eigenschaften.

### 3.1 Am Mac mit dns-sd

```bash
dns-sd -Z _uscan._tcp local
```

`-Z` gibt alle Funde als Zonendatei aus, mit SRV und TXT in einem Rutsch. Der Befehl endet nicht von selbst, nach zwei bis drei Sekunden ist alles da. Gekürzte Antwort für beide Wege:

```
Brother\032ADS-1800W._uscan._tcp  SRV 0 0 59515 localhost.
Brother\032ADS-1800W._uscan._tcp  TXT "txtvers=1" "vers=2.63" "rs=eSCL" "ty=ADS-1800W" "is=adf" "duplex=T"
    "cs=grayscale,color,binary" "pdl=application/pdf,image/jpeg,application/octet-stream"
    "UUID=00000000-1111-2222-3333-444444444444" "usb_VID=1273" "usb_PID=1800" "adminurl=http://USB.local./"

Brother\032ADS-1800W\032[000000000000]._uscan._tcp  SRV 0 0 8080 BRW000000000000.local.
Brother\032ADS-1800W\032[000000000000]._uscan._tcp  TXT ... "UUID=00000000-1111-2222-3333-444444444444"
    "adminurl=http://BRW000000000000.local./"
```

So liest man das:
- `\032` ist ein Leerzeichen.
- Der USB-Eintrag zeigt auf `localhost` und trägt `usb_VID` und `usb_PID`. Er ist nur auf diesem Rechner sichtbar.
- Der WLAN-Eintrag zeigt auf den Gerätenamen mit Port 8080. `adminurl` ist die Geräteverwaltung im Browser.
- `rs=eSCL` ist der Pfad, unter dem eSCL liegt, also `/eSCL`.
- `is=adf` heißt nur Einzug, `duplex=T` beidseitig möglich, `cs` die Farbarten.

### 3.2 Unter Linux mit avahi-browse

```bash
avahi-browse -rpt _uscan._tcp
```

`-r` löst auf, `-p` gibt maschinenlesbar mit `;` getrennt aus, `-t` endet nach dem ersten Durchlauf. Aufgelöste Zeilen beginnen mit `=`. Die Felder sind: Art, Schnittstelle, Protokoll, Name, Typ, Domäne, Rechner, Adresse, Port, TXT.

### 3.3 Im Programm

Der Code steht in [tools/escl-beispiel.py](../tools/escl-beispiel.py) (`finden`, `_finden_mac`, `_finden_linux`). Wichtig ist dort:
- `dns-sd` als Unterprozess starten, drei Sekunden warten, beenden, Ausgabe zerlegen.
- USB erkennt man an `localhost` als Ziel oder an `usb_VID` im TXT.
- Funde mit gleicher UUID sind dasselbe Gerät. Den USB-Weg zuerst nehmen.

## 4. eSCL: die Grundlagen

Alle Wege liegen unter der Basis plus `/eSCL`:

| Aufruf | Zweck | Antwort |
|---|---|---|
| `GET /eSCL/ScannerCapabilities` | was das Gerät kann | 200, XML, rund 11 KB |
| `GET /eSCL/ScannerStatus` | Lage und Einzug | 200, XML |
| `POST /eSCL/ScanJobs` | Auftrag anlegen | 201 mit `Location`, 409 bei leerem Einzug |
| `GET <Location>/NextDocument` | nächste Seite holen | 200 mit JPEG, 404 wenn keine mehr kommt |
| `DELETE <Location>` | Auftrag abbrechen | 200 |

Das XML nutzt zwei Namensräume, die in jedem Programm gleich bleiben:

```python
NS = {
    "scan": "http://schemas.hp.com/imaging/escl/2011/05/03",
    "pwg":  "http://www.pwg.org/schemas/2010/12/sm",
}
```

Längen und Bereiche zählt eSCL in Dreihundertstel Zoll (`escl:ThreeHundredthsOfInches`). Ein Millimeter sind 300 / 25,4, also rund 11,81 Einheiten. A4 (210 x 297 mm) ist 2480 x 3508.

eSCL braucht keine Anmeldung. Jeder im WLAN kann scannen. Das ist bei allen Geräten dieser Art so.

## 5. Fähigkeiten lesen

```bash
curl -s http://localhost:59515/eSCL/ScannerCapabilities -o faehigkeiten.xml
```

Die wichtigsten Teile des XML und was sie bedeuten:

```xml
<scan:ScannerCapabilities>
  <pwg:Version>2.63</pwg:Version>
  <pwg:MakeAndModel>ADS-1800W</pwg:MakeAndModel>
  <scan:UUID>00000000-1111-2222-3333-444444444444</scan:UUID>
  <scan:Adf>
    <scan:AdfSimplexInputCaps>          <!-- einseitig -->
      <scan:MaxWidth>2550</scan:MaxWidth>       <!-- 215,9 mm -->
      <scan:MaxHeight>36600</scan:MaxHeight>    <!-- 3098,8 mm, Langpapier -->
      <scan:SettingProfiles><scan:SettingProfile>
        <scan:ColorModes>
          <scan:ColorMode>Grayscale8</scan:ColorMode>
          <scan:ColorMode>RGB24</scan:ColorMode>
          <scan:ColorMode>BlackAndWhite1</scan:ColorMode>
          <scan:ColorMode>scan:AutoColorDetection</scan:ColorMode>
        </scan:ColorModes>
        <scan:DocumentFormats>
          <pwg:DocumentFormat>image/jpeg</pwg:DocumentFormat>
          <pwg:DocumentFormat>application/pdf</pwg:DocumentFormat>
          ...
        </scan:DocumentFormats>
        <scan:SupportedResolutions><scan:DiscreteResolutions>
          <scan:DiscreteResolution><scan:XResolution>300</scan:XResolution>
                                   <scan:YResolution>300</scan:YResolution></scan:DiscreteResolution>
          ...
    </scan:AdfSimplexInputCaps>
    <scan:AdfDuplexInputCaps> ... <scan:MaxHeight>4200</scan:MaxHeight> ... </scan:AdfDuplexInputCaps>
    <scan:FeederCapacity>50</scan:FeederCapacity>
    <scan:AdfOptions>
      <scan:AdfOption>DetectPaperLoaded</scan:AdfOption>
      <scan:AdfOption>Duplex</scan:AdfOption>
      <scan:AdfOption>MultipickDetection</scan:AdfOption>
      <scan:AdfOption>SelectSinglePage</scan:AdfOption>
    </scan:AdfOptions>
  </scan:Adf>
  <scan:BlankPageDetection>true</scan:BlankPageDetection>
  <scan:AutoCrop>true</scan:AutoCrop>
</scan:ScannerCapabilities>
```

Gemessen:

| Fähigkeit | Wert |
|---|---|
| Auflösungen | 75, 150, 200, 240, 300, 400, 500, 600 dpi, optisch höchstens 600 |
| Farbarten | `RGB24` Farbe, `Grayscale8` Grau, `BlackAndWhite1` Schwarzweiß, `scan:AutoColorDetection` je Seite selbst |
| Formate | `image/jpeg`, `application/pdf`, `application/octet-stream` (Rohdaten) |
| Breite | bis 215,9 mm, Blatt ab 50,8 x 73,7 mm |
| Länge einseitig | bis 3098,8 mm |
| Länge beidseitig | bis 355,6 mm |
| Selbsttätig | leere Seiten erkennen, Zuschnitt, Doppeleinzug erkennen |

Die 1200 dpi auf der Verpackung sind hochgerechnet. Über eSCL kommen höchstens 600 dpi.

Regler mit Bereich und Vorgabe, falls man sie im Auftrag setzen will: Helligkeit und Kontrast 0 bis 2000 (1000), Gamma 0 bis 400 (180), Schärfe 0 bis 2000 (1000), Schwelle für Schwarzweiß 0 bis 255 (128), Kompression `CompressionFactor` 0 bis 11 (0, also am wenigsten komprimiert).

## 6. Zustand lesen

```bash
curl -s http://localhost:59515/eSCL/ScannerStatus
```

Antwort ohne Namensraum-Angaben:

```xml
<scan:ScannerStatus>
  <pwg:Version>2.63</pwg:Version>
  <pwg:State>Idle</pwg:State>
  <scan:AdfState>ScannerAdfEmpty</scan:AdfState>
  <scan:Jobs>
    <scan:JobInfo>
      <pwg:JobUri>/eSCL/ScanJobs/1</pwg:JobUri>
      <pwg:ImagesCompleted>2</pwg:ImagesCompleted>
      <pwg:JobState>Completed</pwg:JobState>
    </scan:JobInfo>
  </scan:Jobs>
</scan:ScannerStatus>
```

`pwg:State` sagt, ob das Gerät frei ist:

| Wert | Bedeutung | Was ein Programm tut |
|---|---|---|
| `Idle` | frei | Auftrag stellen |
| `Processing` | arbeitet, auch noch kurz nach einem Auftrag | warten und erneut fragen |
| `Stopped` | Störung | Einzug prüfen, Meldung zeigen |

`scan:AdfState` sagt, was im Einzug los ist:

| Wert | Klartext |
|---|---|
| `ScannerAdfLoaded` | Papier liegt ein |
| `ScannerAdfEmpty` | Einzug leer |
| `ScannerAdfJam` | Papierstau |
| `ScannerAdfMispick` | Blatt nicht gegriffen |
| `ScannerAdfMultipickDetected` | zwei Blätter auf einmal |
| `ScannerAdfHatchOpen` | Abdeckung offen |
| `ScannerAdfDuplexPageTooShort` | Blatt zu kurz für beidseitig |
| `ScannerAdfDuplexPageTooLong` | Blatt zu lang für beidseitig |
| `ScannerAdfInputTrayOverloaded` | Einzug zu voll |

In Python:

```python
import urllib.request, xml.etree.ElementTree as ET

def zustand(basis):
    with urllib.request.urlopen(f"{basis}/eSCL/ScannerStatus", timeout=5) as r:
        w = ET.fromstring(r.read())
    return w.findtext("pwg:State", "", NS), w.findtext("scan:AdfState", "", NS)

print(zustand("http://localhost:59515"))   # ('Idle', 'ScannerAdfEmpty')
```

## 7. Einen Scan ausführen

### 7.1 Der Auftrag (ScanSettings)

```xml
<?xml version="1.0" encoding="UTF-8"?>
<scan:ScanSettings xmlns:scan="http://schemas.hp.com/imaging/escl/2011/05/03"
                   xmlns:pwg="http://www.pwg.org/schemas/2010/12/sm">
  <pwg:Version>2.63</pwg:Version>
  <scan:Intent>Document</scan:Intent>
  <pwg:ScanRegions><pwg:ScanRegion>
    <pwg:Height>3508</pwg:Height>
    <pwg:Width>2480</pwg:Width>
    <pwg:XOffset>0</pwg:XOffset>
    <pwg:YOffset>0</pwg:YOffset>
    <pwg:ContentRegionUnits>escl:ThreeHundredthsOfInches</pwg:ContentRegionUnits>
  </pwg:ScanRegion></pwg:ScanRegions>
  <pwg:InputSource>Feeder</pwg:InputSource>
  <scan:Duplex>true</scan:Duplex>
  <scan:ColorMode>Grayscale8</scan:ColorMode>
  <scan:XResolution>300</scan:XResolution>
  <scan:YResolution>300</scan:YResolution>
  <pwg:DocumentFormat>image/jpeg</pwg:DocumentFormat>
</scan:ScanSettings>
```

Was jedes Feld bewirkt:
- `Version` sollte die Version aus den Fähigkeiten sein.
- `Intent` `Document` stellt das Gerät auf Text ein. `Photo` wäre für Bilder.
- `ScanRegion` ist der Bereich in Dreihundertstel Zoll. A4 hochkant ist 2480 breit und 3508 hoch.
- `InputSource` ist bei diesem Gerät immer `Feeder`, ein Glas gibt es nicht.
- `Duplex` `true` liest Vorder- und Rückseite in einem Durchgang.
- `ColorMode` ist einer der Werte aus den Fähigkeiten.
- `XResolution` und `YResolution` müssen eine der angebotenen Auflösungen sein und gleich sein.
- `DocumentFormat` `image/jpeg` liefert je Seite ein Bild. `application/pdf` ginge auch, dann macht das Gerät das PDF.

Zusätze, die das Gerät laut Fähigkeiten kann. Ob es sie im Auftrag unter genau diesen Namen annimmt, ist nicht von jedem Gerät verbürgt. Ein Programm stellt den Auftrag darum zuerst mit Zusätzen und bei einer Ablehnung (4xx außer 409) noch einmal ohne:

```xml
  <scan:BlankPageDetectionAndRemoval>true</scan:BlankPageDetectionAndRemoval>
  <scan:AutoCrop>true</scan:AutoCrop>
  <scan:AdfOptions><scan:AdfOption>MultipickDetection</scan:AdfOption></scan:AdfOptions>
```

### 7.2 Der Ablauf Schritt für Schritt

1. **Warten, bis das Gerät frei ist.** `ScannerStatus` fragen, bis `pwg:State` `Idle` ist. Nach einem Auftrag steht das Gerät noch kurz auf `Processing`.
2. **Papier prüfen.** `scan:AdfState` muss `ScannerAdfLoaded` sein.
3. **Auftrag stellen.**
   ```bash
   curl -si -X POST -H 'Content-Type: text/xml' --data-binary @auftrag.xml \
        http://localhost:59515/eSCL/ScanJobs
   # HTTP/1.1 201 Created
   # Location: /eSCL/ScanJobs/1/
   ```
   Die `Location` ist relativ und endet mit einem Schrägstrich. Man setzt sie mit der Basis zusammen und nimmt den Schrägstrich am Ende weg. Bei leerem Einzug kommt `409 Conflict`. Dann gibt es keinen Auftrag, und es muss nichts abgebrochen werden.
4. **Seiten holen, bis 404 kommt.**
   ```bash
   curl -s -o seite-1.jpg -w '%{http_code}\n' http://localhost:59515/eSCL/ScanJobs/1/NextDocument
   # 200
   curl -s -o seite-2.jpg -w '%{http_code}\n' http://localhost:59515/eSCL/ScanJobs/1/NextDocument
   # 200
   curl -s -o /dev/null   -w '%{http_code}\n' http://localhost:59515/eSCL/ScanJobs/1/NextDocument
   # 404   (fertig)
   ```
   Jeder Abruf wartet, bis die Seite gescannt ist. Die erste dauert am längsten, weil das Gerät das Blatt einzieht und die Lampe anläuft. Darum braucht dieser Abruf eine lange Frist, 120 Sekunden sind sicher. Antwortet das Gerät mit `503`, ist es kurz nicht bereit. Dann wartet man eine Sekunde und fragt erneut.
5. **Abbrechen**, wenn nötig: `curl -X DELETE http://localhost:59515/eSCL/ScanJobs/1`.

### 7.3 Gemessen beim Probescan

Ein Blatt, beidseitig, Grau, 300 dpi, JPEG, A4, am USB:

| Schritt | Ergebnis | Zeit |
|---|---|---|
| Auftrag | 201, `Location: /eSCL/ScanJobs/1/` | 0,40 s |
| Seite 1 | JPEG 2480 x 3508, 2,5 MB | 2,48 s |
| Seite 2 | JPEG 2480 x 3508, 3,1 MB | 0,81 s |
| nächster Abruf | 404, fertig | 0,00 s |
| gesamt | 2 Seiten | 3,7 s |

Was man daraus lernt:
- Beidseitig kommt jede Seite einzeln, Vorder- und Rückseite abwechselnd.
- Beim Probescan kam die Rückseite zuerst, beide kopfüber. Das hängt davon ab, wie das Blatt einliegt. eSCL dreht nicht nach Inhalt und lässt nicht wählen, welche Seite zuerst kommt. Ein Programm muss drehen und ordnen können, von Hand oder nach der Lage des Textes.
- 2,5 bis 3 MB je Seite in Grau sind viel, weil die Kompression ab Werk auf 0 steht. Entweder im Auftrag `CompressionFactor` setzen oder die Bilder danach verkleinern.

### 7.4 Automatisch scannen, sobald Papier einliegt

Das Gerät meldet von sich aus nichts. Ein Programm fragt darum jede Sekunde `ScannerStatus` und startet einen Auftrag, sobald `Idle` und `ScannerAdfLoaded` zusammenkommen. Damit derselbe Stapel nicht zweimal gescannt wird, sperrt es sich nach jedem Auftrag, bis der Einzug einmal leer war:

```python
gesperrt = False
while True:
    lage, einzug = zustand(basis)
    if einzug == "ScannerAdfEmpty":
        gesperrt = False                      # Einzug war leer: nächster Stapel darf starten
    elif lage == "Idle" and einzug == "ScannerAdfLoaded" and not gesperrt:
        gesperrt = True
        scannen(basis, "grau", 300, True, ziel)
    time.sleep(1)
```

### 7.5 Seiten drehen und zu einem PDF fügen

Mit Pillow (`pip install pillow`):

```python
from PIL import Image

def drehen(datei, grad=180):
    with Image.open(datei) as b:
        b.rotate(-grad, expand=True).save(datei, "JPEG", quality=85)

def als_pdf(dateien, ziel):
    bilder = [Image.open(d).convert("RGB") for d in dateien]
    bilder[0].save(ziel, "PDF", resolution=300, save_all=True, append_images=bilder[1:])
```

`rotate` dreht gegen den Uhrzeigersinn, darum das Minus für eine Drehung im Uhrzeigersinn. `quality=85` macht aus 2,5 MB rund 0,5 MB, ohne dass Text leidet.

## 8. Fehlerbilder

| Zeichen | Ursache | Abhilfe |
|---|---|---|
| `409` auf `ScanJobs` | kein Papier im Einzug | Papier einlegen. Es gibt keinen Auftrag, nichts abbrechen. |
| `400` auf `ScanJobs` | ein Feld passt dem Gerät nicht | ohne Zusätze erneut stellen, Auflösung und Farbart aus den Fähigkeiten nehmen |
| `503` auf `NextDocument` | Gerät kurz nicht bereit | eine Sekunde warten, erneut fragen |
| Verbindung abgelehnt auf localhost | USB-Kabel ab, oder der Port hat nach dem Anstecken gewechselt | neu über Bonjour suchen |
| `.local` geht nicht | Programm läuft in Docker | Adresse ohne `.local` einstellen |
| `Stopped` mit `ScannerAdfJam` | Papierstau | Abdeckung öffnen, Blatt entnehmen |
| Seiten kopfüber oder vertauscht | Blatt anders herum eingelegt | drehen und ordnen im Programm |

## 11. Sicherheit

- eSCL hat keine Anmeldung. Jeder im WLAN kann scannen, über http und über https.
- Die Geräteverwaltung im Browser fragt nach einem Kennwort. Ab Werk steht es auf dem Aufkleber auf der Rückseite. Es sollte geändert werden.
- SNMP ist mit der Gemeinschaft `public` lesbar. Modell, Seriennummer und Netzdaten sieht jeder im Heimnetz.
- Am USB lauscht `ippusbd` nur auf localhost.
- Die Programme des Herstellers für die Taste am Gerät (`USBserver`, `NETserver`, `LOGINserver`) braucht eSCL nicht. Sie stören nicht, solange niemand am Gerät auf Scannen drückt.
