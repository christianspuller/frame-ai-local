# frame.AI Local

[Deutsch](README.de.md)

A self-hosted art gallery for Samsung The Frame and other displays with a web browser. The gallery and smartphone remote run on the same Python server.

Local displays your own photos from local or mounted folders.

- Slideshows for local JPG and PNG images, including photos in mounted NAS folders
- Mats, colors drawn from the image, full-screen modes, and five collage layouts
- Favorites for your own photos
- Optional Home Assistant power control and a Lightroom Classic export filter for location metadata

## Docker Compose

Install Docker with the Compose plugin. From the repository directory, run:

```sh
mkdir -p photos
docker compose up -d --build
```

Open the gallery at `http://localhost:8765/` and the remote at `http://localhost:8765/remote`.

- Add JPG or PNG images to `photos/`. To use an existing directory or a mounted NAS share, set `FRAME_AI_PHOTOS_DIR=/absolute/path/to/photos` in a local `.env` file. The container reads the photos without write access.
- For access from your TV or phone on a trusted home network, set `FRAME_AI_BIND_ADDRESS=0.0.0.0` in `.env`, run `docker compose up -d` again, and use the Docker host's LAN IP address in place of `localhost`. To change the host port, set `FRAME_AI_PORT`.
- Compose stores settings and favorites in the named volume `frame-ai-data`. `docker compose down` stops the app and keeps the data. Use `docker compose logs -f frame-ai` to see the logs.
- Optional Home Assistant and reverse proxy variables from the [Configuration](#configuration) section can also go in `.env`. Compose sets the state file to `/data/settings.json`.

## Getting started

Requires Python 3.10 or later. Pillow is used to read photo metadata.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
mkdir -p photos data
export FRAME_AI_STATE_FILE=./data/settings.json
python bilderrahmen.py ./photos --host 127.0.0.1
```

Open the gallery at `http://localhost:8765/` and the remote at `http://localhost:8765/remote`. Add images to `photos/` or pass the path to an existing folder on startup.

To use the gallery on your TV and the remote on your phone over your home network, start the server with `--host 0.0.0.0` and replace `localhost` with the server's LAN IP address. The remote trusts the local network and has no separate sign-in. Use a VPN or a reverse proxy with access controls for remote access.

## Configuration

See `.env.example` for example values. Set these variables in your shell or in the service that starts frame.AI. The app does not load the file automatically.

| Variable | Purpose |
| --- | --- |
| `FRAME_AI_STATE_FILE` | Path to the saved settings file. The parent directory must already exist. The app also stores `favorites.json` there. |
| `FRAME_AI_HA_URL` | Optional Home Assistant HTTPS URL, without a path. |
| `FRAME_AI_HA_TOKEN` | Optional Home Assistant access token. Keep it in the local service configuration. The TV entity is currently `media_player.samsung_frame`. |
| `FRAME_AI_HOSTNAME` | Optional additional hostname for the remote. |
| `FRAME_AI_PROXY` | IP address of the trusted reverse proxy, if used. |

## Lightroom Classic

In the Plug-in Manager, add the `lightroom/FrameAI-Ortsdaten.lrplugin` folder. When exporting, select the **frame.AI Ortsdaten** filter.

On macOS, install ExifTool with `brew install exiftool`. To map your own folder names to locations, create `PlacesLocal.lua` inside the plug-in folder. This file is ignored by Git. Each entry contains the folder name without its date prefix, the city (or `nil`), the country, and an optional more specific location.

```lua
return {
    { 'EXAMPLE FOLDER', 'Example City', 'Example Country', 'Example landmark' },
}
```

## License

The frame.AI software and its documentation are available under the [MIT License](LICENSE).

The bundled Poiret One font is distributed under the [SIL Open Font License](PoiretOne-OFL.txt).
