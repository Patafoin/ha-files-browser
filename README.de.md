# Files Browser für Home Assistant

🇬🇧 [Read in English](https://github.com/Patafoin/ha-files-browser/blob/main/README.md) · 🇫🇷 [Lire en français](https://github.com/Patafoin/ha-files-browser/blob/main/README.fr.md)

[![Marketplace (HACS)](https://img.shields.io/badge/Marketplace%20%28HACS%29-default-41BDF5.svg)](https://hacs.xyz/)
[![GitHub release](https://img.shields.io/github/v/release/Patafoin/ha-files-browser)](https://github.com/Patafoin/ha-files-browser/releases)
[![Validate](https://github.com/Patafoin/ha-files-browser/actions/workflows/validate.yml/badge.svg)](https://github.com/Patafoin/ha-files-browser/actions/workflows/validate.yml)
[![Tests](https://github.com/Patafoin/ha-files-browser/actions/workflows/tests.yml/badge.svg)](https://github.com/Patafoin/ha-files-browser/actions/workflows/tests.yml)

Durchsuchen Sie einen Ordner direkt aus der Seitenleiste von Home Assistant: links der Ordnerbaum, in der Mitte der Inhalt, **als Liste oder als Miniaturansichten**. Fotos und Videos öffnen sich in einem Vollbild-Betrachter. Alle anderen Dateien werden aufgelistet, können aber **nie** geöffnet werden. Jede Datei kann heruntergeladen werden, wenn Sie es erlauben.

Die Oberfläche der Integration gibt es auf Englisch und Französisch; die Feldnamen unten stehen deshalb auf Englisch.

![Miniaturansichten](https://raw.githubusercontent.com/Patafoin/ha-files-browser/main/docs/images/en/grid.png)

## Funktionen

- **Ein Eintrag in der Seitenleiste pro Ordner** (fügen Sie die Integration für mehrere Ordner mehrfach hinzu), mit eigenem Titel und Symbol.
- **Ordnerbaum**, der beim Aufklappen geladen wird (auch für große Fotosammlungen geeignet).
- **Zwei Ansichten**: Miniaturansichten oder Liste (Name, Datum, Größe), sortierbar nach Name, Datum, Größe oder Typ, mit Filter. Ihre Wahl wird gespeichert.
- **Miniaturansichten** der Bilder werden vom Server erzeugt (klein und schnell, auch bei Fotos mit mehreren MB, EXIF-Ausrichtung berücksichtigt); bei Videos zeigt der Browser das erste Bild.
- **Betrachter**: Foto in voller Größe, Video mit Wiedergabe und Spulen; Pfeiltasten oder Wischen für das nächste, Escape zum Schließen.
- **Herunterladen** jeder Datei (auch Fotos und Videos im Original) über eine Schaltfläche auf Miniaturansichten, Zeilen und im Betrachter, wenn die Option *Allow downloads* aktiviert ist.
- Die Adresse folgt dem geöffneten Ordner: Zurück-Taste und Lesezeichen funktionieren.
- Auch auf dem Smartphone nutzbar: Der Ordnerbaum wird zu einer ausklappbaren Leiste.

Geöffnete Typen: Bilder `jpg`, `jpeg`, `png`, `gif`, `webp`, `avif`, `bmp`; Videos `mp4`, `m4v`, `mov`, `webm`, `mkv`, `ogv` (die Wiedergabe hängt von den Codecs des Browsers ab).

## Sicherheit

Ein freigegebener Ordner kann alles enthalten, auch Skripte oder präparierte Webseiten. Die Integration ist so gebaut, dass **keine** davon ausgeführt oder dargestellt werden kann, weder von Home Assistant noch in Ihrem Browser.

- **Nur Bilder und Videos werden geöffnet**, nach einer festen Liste von Endungen. Ihre **ersten Bytes müssen zum Typ passen**: Eine in `foto.jpg` umbenannte HTML-Seite oder ein Skript wird abgelehnt, ebenso ein Link namens `foto.jpg`, der auf eine andere Art von Datei zeigt. Andere Dateien werden mit Name, Größe und Datum aufgelistet; ihr Inhalt wird nie angezeigt, nur als Download gesendet (siehe unten).
- **Kein SVG**: Es ist ein Dokument, das Skripte enthalten kann. Es wird als gesperrte Datei aufgelistet.
- **Nichts wird ausgeführt**: Die Integration startet kein Programm. Miniaturansichten erzeugt Pillow (bereits Teil von Home Assistant) mit **nur dem zur Endung passenden Decoder** (Formate werden nie erraten, also kein EPS oder PSD), dazu Größen- und Pixelgrenzen gegen Dekompressionsbomben. Der Browser erhält nur das neu kodierte Bild.
- **Dateien werden unschädlich ausgeliefert**: `Content-Type` aus der Liste, nie erraten; `X-Content-Type-Options: nosniff`; eine `Content-Security-Policy` mit `sandbox` (eine allein in einem Tab geöffnete Datei kann kein Skript ausführen).
- **Kein Dateiname wird als HTML interpretiert**: Das Panel baut die Seite nur mit `textContent`.
- **Auf den Ordner beschränkt.** Der Browser sendet nur Pfade relativ zum Ordner. `..`, absolute Pfade, Laufwerksbuchstaben, Backslashes, versteckte Dateien und Ordner (`.git`, `.env`, `.ssh`…) werden abgelehnt. Symbolische Links werden aufgelöst und übersprungen, wenn sie aus dem Ordner herausführen. Unter Linux und macOS wird die tatsächlich geöffnete Datei nach dem Öffnen erneut geprüft.
- **Eigene Zugriffstoken.** Ein `<img>`- oder `<video>`-Tag kann Ihr Anmeldetoken nicht senden, daher enthalten die URLs ein zufälliges Token, das an den Ordner und Ihre Sitzung gebunden ist, 4 Stunden gilt und nur im Speicher liegt. Bei jeder Anfrage prüft der Server erneut, ob die Sitzung noch existiert und der Benutzer den Ordner noch lesen darf. Jede Ablehnung ist ein **404, nie ein 401**: Ein abgelaufener Link kann Ihre IP-Adresse nicht von Home Assistant sperren lassen.
- **Downloads ohne wiederverwendbare Links.** Das Panel fordert über die authentifizierte Verbindung ein Ticket für *eine* Datei an; der Server prüft Pfad und Rechte erneut. Die URL enthält nur dieses Ticket, gültig **eine Minute** und höchstens **dreimal** nutzbar, an Ihre Sitzung gebunden: nichts zum Weitergeben oder Wiederholen. Die Datei wird als `application/octet-stream`, `Content-Disposition: attachment`, `nosniff`, per CSP isoliert und ohne Cache gesendet: Der Browser speichert sie und zeigt oder startet sie nie. Jeder Download wird protokolliert. Die Option lässt sich pro Ordner abschalten und wird auf dem Server durchgesetzt.
- **Links auf versteckte Dateien werden abgelehnt**: Ein Link `notizen.txt`, der im Ordner auf `.env` zeigt, wird weder aufgelistet noch angezeigt noch heruntergeladen.
- **Standardmäßig nur für Administratoren.** Die Option blendet den Seitenleisten-Eintrag für andere Benutzer aus **und** lehnt ihre Anfragen auf dem Server ab. Schalten Sie sie aus, um einen Ordner für alle zu öffnen.
- Der Konfigurationsordner von Home Assistant (oder ein Ordner, der ihn enthält) und die ganze Festplatte können nicht gewählt werden.
- Abgelehnte Anfragen werden als Warnung mit dem Benutzernamen protokolliert.

Tipp: Binden Sie den Ordner **schreibgeschützt** in den Home-Assistant-Container ein (`:ro`). Die Integration schreibt nie, aber es ist eine zusätzliche Absicherung.

## Installation

[![HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=Patafoin&repository=ha-files-browser&category=integration)

1. Einstellungen → **Marketplace** → nach **Files Browser** suchen und installieren. Vor Home Assistant 2026.11 genauso in **HACS**.
2. Starten Sie Home Assistant neu, wenn Sie dazu aufgefordert werden.
3. **Einstellungen → Geräte & Dienste → Integration hinzufügen → Files Browser**.

[![Config flow](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=files_browser)

## Konfiguration

| Feld | |
|---|---|
| *Folder* | Absoluter Pfad, **so wie Home Assistant ihn sieht**. Docker: der Pfad im Container (Volume einbinden). Home Assistant OS: `/media/…`, `/share/…` oder ein Netzwerkspeicher. Windows/macOS (Core): ein vollständiger Pfad wie `C:\Fotos` oder `/Users/ich/Bilder`. |
| *Sidebar title*, *Icon* | Später in den Optionen änderbar. Die Adresse der Seite (`/files-browser-<titel>`) wird bei der Erstellung festgelegt. |
| *Administrators only* | Standardmäßig aktiviert. |
| *Allow downloads* | Standardmäßig aktiviert: eine Download-Schaltfläche an jeder Datei. |

Ordner eines Eintrags ändern: ⋮ → *Reconfigure*.

## Einschränkungen

- Nur Lesen: kein Hochladen, Umbenennen oder Löschen.
- HEIC-Fotos (iPhone) und RAW-Formate werden aufgelistet, aber nicht angezeigt (Browser können sie nicht lesen).
- Bilder über 100 MB werden nicht angezeigt; Ordner mit mehr als 20.000 Einträgen werden nur teilweise aufgelistet.
- Miniaturansichten werden im Speicher gehalten (höchstens 64 MB) und nach einem Neustart neu erzeugt.

![Liste](https://raw.githubusercontent.com/Patafoin/ha-files-browser/main/docs/images/en/list.png)

## Lizenz

MIT
