# frame.AI Local

[English](README.md)

Eine selbst gehostete Bildergalerie für Samsung The Frame und andere Bildschirme mit Browser. Die Anzeige und die Smartphone-Fernbedienung laufen auf demselben Python-Server.

Local verwendet ausschließlich eigene Bilder aus lokalen oder eingebundenen Ordnern.

- Diashow für lokale Fotos als JPG oder PNG, auch aus einem eingebundenen NAS-Ordner
- Passepartouts, Bildfarben, Vollbild und fünf Collage-Layouts
- Favoriten für eigene Fotos
- Optionaler Power-Button über Home Assistant und Lightroom-Classic-Exportfilter für Ortsdaten

## Docker Compose

Installiere Docker mit dem Compose-Plugin und führe im Projektordner diese Befehle aus:

```sh
mkdir -p photos
docker compose up -d --build
```

Die Galerie erreichst du unter `http://localhost:8765/`, die Fernbedienung unter `http://localhost:8765/remote`.

- Lege JPG- oder PNG-Bilder in `photos/` ab. Für einen vorhandenen Ordner oder ein eingebundenes NAS setze `FRAME_AI_PHOTOS_DIR=/absoluter/pfad/zu/fotos` in einer lokalen `.env`-Datei. Der Container kann die Fotos lesen und hat keinen Schreibzugriff.
- Für TV und Handy im eigenen Heimnetz setze `FRAME_AI_BIND_ADDRESS=0.0.0.0` in `.env`, führe erneut `docker compose up -d` aus und ersetze `localhost` durch die LAN-IP des Docker-Hosts. Den Port am Host kannst du mit `FRAME_AI_PORT` ändern.
- Compose speichert Einstellungen und Favoriten im benannten Volume `frame-ai-data`. Mit `docker compose down` stoppst du die App und behältst die Daten. Das Protokoll siehst du mit `docker compose logs -f frame-ai`.
- Die optionalen Variablen für Home Assistant und den Reverse Proxy aus dem Abschnitt [Einstellungen](#einstellungen) kannst du ebenfalls in `.env` setzen. Compose verwendet `/data/settings.json` für die Einstellungen.

## Starten

Benötigt Python 3.10 oder neuer. Pillow ermöglicht unter anderem das Auslesen von Fotometadaten.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
mkdir -p photos data
export FRAME_AI_STATE_FILE=./data/settings.json
python bilderrahmen.py ./photos --host 127.0.0.1
```

Die Galerie ist unter `http://localhost:8765/` erreichbar, die Fernbedienung unter `http://localhost:8765/remote`. Lege Bilder in `photos/` ab oder übergib den Pfad zu einem vorhandenen Ordner.

Für TV und Handy im selben Heimnetz starte mit `--host 0.0.0.0` und ersetze `localhost` in den Adressen durch die LAN-IP des Servers. Die Fernbedienung vertraut dem lokalen Netz und hat keine eigene Anmeldung. Fernzugriff sollte über ein VPN oder einen entsprechend abgesicherten Reverse Proxy erfolgen.

## Einstellungen

`.env.example` enthält Beispielwerte. Setze die Variablen in der Shell oder über den Dienst, der frame.AI startet. Python liest die Datei nicht automatisch ein.

| Variable | Verwendung |
| --- | --- |
| `FRAME_AI_STATE_FILE` | Pfad für gespeicherte Einstellungen. Der übergeordnete Ordner muss existieren. Dort speichert die App auch `favorites.json`. |
| `FRAME_AI_HA_URL` | Optionale Home-Assistant-Adresse mit HTTPS, ohne Pfad. |
| `FRAME_AI_HA_TOKEN` | Optionaler Home-Assistant-Zugriffstoken. Lokal im Dienst hinterlegen. Die TV-Entität ist im aktuellen Stand `media_player.samsung_frame`. |
| `FRAME_AI_HOSTNAME` | Optionaler zusätzlicher Hostname für die Fernbedienung. |
| `FRAME_AI_PROXY` | IP-Adresse des vertrauenswürdigen Reverse Proxys, falls eingesetzt. |

## Lightroom Classic

Im Zusatzmodul-Manager den Ordner `lightroom/FrameAI-Ortsdaten.lrplugin` hinzufügen und beim Export den Filter **frame.AI Ortsdaten** auswählen.

Installiere ExifTool unter macOS mit `brew install exiftool`. Für eigene Ortszuordnungen lege im Zusatzmodul-Ordner die Datei `PlacesLocal.lua` an. Git ignoriert diese Datei. Pro Eintrag gibst du den Ordnernamen ohne Datumspräfix, die Stadt (oder `nil`), das Land und optional einen genaueren Ort an.

```lua
return {
    { 'BEISPIELORDNER', 'Beispielstadt', 'Beispielland', 'Beispielort' },
}
```

## Lizenz

Die Software frame.AI und ihre Dokumentation stehen unter der [MIT-Lizenz](LICENSE).

Die mitgelieferte Schrift Poiret One steht unter ihrer [SIL Open Font License](PoiretOne-OFL.txt).
