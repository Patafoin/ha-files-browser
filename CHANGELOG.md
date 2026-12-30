# Changelog

## 0.3.0

First public release.

- The download button is on every file, photos and videos included (thumbnails, list and viewer), not only on files that cannot be displayed. Same tickets and attachment responses as in 0.2.0: a downloaded photo is the original file, sent as `application/octet-stream`.
- Brand icon; README in English, French and German, with installation from the Marketplace.

## 0.2.0

- Download button on files that cannot be displayed (list and thumbnails), with a new option *Allow downloads* (on by default), checked on the server.
- Each download goes through a ticket asked over the authenticated WebSocket for one file: valid one minute, three uses at most, tied to the login session; the URL holds nothing else. The file is sent as `application/octet-stream`, `attachment`, `nosniff`, sandboxed, not cached. Every refusal is a 404. Downloads are logged (info level).
- Hardening: a symbolic link inside the folder that leads to a hidden file or folder (`notes.txt` → `.env`) is now refused and no longer listed.

## 0.1.0

First version.

- One sidebar panel per configured folder: folder tree, content as a list or as thumbnails, sorting and filter, full-screen viewer for images and videos (keyboard and swipe).
- Only images (`jpg`, `jpeg`, `png`, `gif`, `webp`, `avif`, `bmp`) and videos (`mp4`, `m4v`, `mov`, `webm`, `mkv`, `ogv`) can be opened, after a check of their first bytes; every other file is listed but never read. No SVG.
- Server-side thumbnails with Pillow (one decoder per extension, pixel limit), cached in memory.
- Media served with byte ranges, behind dedicated tokens tied to the user's session; every refusal is a 404.
- Administrators only by default, checked on every request.
- English and French.
