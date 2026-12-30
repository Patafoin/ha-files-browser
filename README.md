# Files Browser for Home Assistant

🇫🇷 [Lire en français](https://github.com/Patafoin/ha-files-browser/blob/main/README.fr.md) · 🇩🇪 [Auf Deutsch lesen](https://github.com/Patafoin/ha-files-browser/blob/main/README.de.md)

[![Marketplace (HACS)](https://img.shields.io/badge/Marketplace%20%28HACS%29-default-41BDF5.svg)](https://hacs.xyz/)
[![GitHub release](https://img.shields.io/github/v/release/Patafoin/ha-files-browser)](https://github.com/Patafoin/ha-files-browser/releases)
[![Validate](https://github.com/Patafoin/ha-files-browser/actions/workflows/validate.yml/badge.svg)](https://github.com/Patafoin/ha-files-browser/actions/workflows/validate.yml)
[![Tests](https://github.com/Patafoin/ha-files-browser/actions/workflows/tests.yml/badge.svg)](https://github.com/Patafoin/ha-files-browser/actions/workflows/tests.yml)

Browse a folder from the Home Assistant sidebar: the folder tree on the left, the content in the middle, **as a list or as thumbnails**. Photos and videos open in a full-screen viewer. Any other file is listed but can **never** be opened. Every file can be downloaded if you allow it.

![Thumbnails](https://raw.githubusercontent.com/Patafoin/ha-files-browser/main/docs/images/en/grid.png)

## Features

- **One sidebar entry per folder** (add the integration several times for several folders), with its own title and icon.
- **Folder tree**, loaded as you open it (fine for large photo libraries).
- **Two views**: thumbnails or list (name, date, size), sorted by name, date, size or type, with a filter. Your choice is remembered.
- Image **thumbnails** made by the server (small and fast even for multi-megabyte photos, EXIF orientation applied); the first frame of videos is shown by the browser.
- **Viewer**: full-size photo, video with playback and seeking; arrow keys or swipe for the next one, Escape to close.
- **Download** of any file (original photos and videos included) with a button on thumbnails, rows and in the viewer, when the option *Allow downloads* is on.
- The address follows the open folder: back button and bookmarks work.
- Works on phones: the tree becomes a drawer.

Opened types: images `jpg`, `jpeg`, `png`, `gif`, `webp`, `avif`, `bmp`; videos `mp4`, `m4v`, `mov`, `webm`, `mkv`, `ogv` (playback depends on the browser's codecs).

## Security

A shared folder may contain anything, including scripts or booby-trapped web pages. The integration is built so that **none** of them can be run or rendered, neither by Home Assistant nor in your browser.

- **Only images and videos are opened**, from a fixed list of extensions. Their **first bytes must match the type**: an HTML page or a script renamed `photo.jpg` is refused, and so is a link named `photo.jpg` pointing to another kind of file. Other files are shown by name, size and date; their content is only ever sent as a download (see below), never displayed.
- **No SVG**: it is a document that can carry scripts. It is listed as a blocked file.
- **Nothing is run**: the integration starts no program. Thumbnails are made by Pillow (already part of Home Assistant) with **only the decoder matching the extension** (formats are never guessed, so no EPS or PSD), plus size and pixel limits against decompression bombs. The browser only receives the re-encoded image.
- **Files are served inert**: `Content-Type` from the list, never sniffed; `X-Content-Type-Options: nosniff`; a `Content-Security-Policy` with `sandbox` (a file opened on its own in a tab cannot run any script).
- **No file name is ever parsed as HTML**: the panel builds the page with `textContent` only.
- **Confined to the folder.** The browser only ever sends a path relative to the folder. `..`, absolute paths, drive letters, backslashes, hidden files and folders (`.git`, `.env`, `.ssh`…) are refused. Symbolic links are resolved, and skipped if they lead outside the folder. On Linux and macOS, the file actually opened is checked again after opening.
- **Dedicated access tokens.** An `<img>` or `<video>` tag cannot send your login token, so URLs carry a random token tied to the folder and to your session, valid for 4 hours and kept in memory only. On every request the server checks again that the session still exists and that the user may still read the folder. Every refusal is a **404, never a 401**: an expired link cannot get your IP address banned by Home Assistant.
- **Downloads without reusable links.** The panel asks, over the authenticated connection, for a ticket for *one* file; the server checks the path and the rights again. The URL holds nothing but that ticket, valid for **one minute** and **three uses** at most, tied to your session: nothing to share or replay. The file is sent as `application/octet-stream`, `Content-Disposition: attachment`, `nosniff`, sandboxed by CSP and not cached: the browser saves it and never shows or runs it. Every download is logged. The option can be turned off per folder and is enforced on the server.
- **Links to hidden files are refused**: a link `notes.txt` pointing to `.env` inside the folder is neither listed, shown nor downloadable.
- **Administrators only by default.** The option hides the sidebar entry from other users **and** refuses their requests on the server. Turn it off to open a folder to everyone.
- The Home Assistant configuration folder (or a folder containing it) and the whole disk cannot be chosen.
- Refused requests are logged as warnings, with the user's name.

Tip: mount the folder **read-only** in the Home Assistant container (`:ro`). The integration never writes, but it is one more safeguard.

## Installation

[![HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=Patafoin&repository=ha-files-browser&category=integration)

1. Settings → **Marketplace** → search for **Files Browser**, then install it. Before Home Assistant 2026.11, do the same in **HACS**.
2. Restart Home Assistant if it asks you to.
3. **Settings → Devices & services → Add integration → Files Browser**.

[![Config flow](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=files_browser)

## Configuration

| Field | |
|---|---|
| Folder | Absolute path **as Home Assistant sees it**. Docker: the path inside the container (mount a volume). Home Assistant OS: `/media/…`, `/share/…` or a network storage. Windows/macOS (Core): a full path such as `C:\Photos` or `/Users/me/Pictures`. |
| Title, icon | Can be changed later in the options. The page address (`/files-browser-<title>`) is fixed at creation. |
| Administrators only | On by default. |
| Allow downloads | On by default: a download button on every file. |

To change the folder of an entry: ⋮ → *Reconfigure*.

## Limitations

- Read-only: no upload, rename or delete.
- HEIC (iPhone) photos and RAW formats are listed but not shown (browsers cannot read them).
- Images over 100 MB are not shown; folders with more than 20,000 items are partly listed.
- Thumbnails are kept in memory (64 MB at most) and made again after a restart.

![List](https://raw.githubusercontent.com/Patafoin/ha-files-browser/main/docs/images/en/list.png)

## License

MIT
