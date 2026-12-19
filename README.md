# CineVault — local movie picker

Scan your local movies folder and get a mood-based wall of everything you own, with **IMDb ratings**, **genres** and **synopses**, so choosing tonight's movie takes seconds.

## Install (Windows)

Build the installer with `packaging\build.ps1` (output: `dist\CineVault-Setup.exe`), run it, then launch **CineVault** from the Start menu or desktop. It opens in its own app window (Microsoft Edge in app mode, preinstalled on Windows 10/11). On first launch it asks for your free OMDb API key and links you to where to get one. Your data lives in `%APPDATA%\CineVault`.

## Run from source

```bat
pip install -r requirements.txt
python desktop.py       (app window)
python server.py        (browser tab at http://127.0.0.1:8508)
```

## Features

- **Mood grouping by default**: movies are classified from their genres *and* synopsis into moods (Mind-bending, Edge of your seat, Action-packed, Epic & adventurous, Feel-good & fun, Heartfelt, Dark & gritty). Switch to Genre, IMDb-rating tiers, or no grouping.
- **Compact cards**: hover for the synopsis, click for full details (cast, director, quality, open in Explorer).
- **Tonight's pick** banner + **Surprise me** shuffle (respects filters, prefers unwatched, top-rated).
- Mood chips, genre filter, minimum-IMDb slider, sort, instant search across title, synopsis, cast and mood.
- Mark titles **watched** (dimmed, skipped by Tonight's pick, hide them with *Unwatched only*) or **favourite** (heart, filter with *Favourites*). Stored locally.
- First-run API key setup with sign-up links; built-in scanner with live progress; keyboard shortcuts (`/` search, `Esc` close).

## API keys

Entered in the first-run dialog (or **Library → API keys**, or `.env`):

- **OMDb** (required, free): https://www.omdbapi.com/apikey.aspx — IMDb ratings, genres, synopses.
- **TMDb** (optional): https://www.themoviedb.org/settings/api — fallback matching for unusual file names.

## Layout

- `desktop.py` — desktop launcher (server + Edge app window); `packaging/` — PyInstaller + Inno Setup build
- `server.py` — Starlette API + static hosting, background scan worker
- `web/` — `index.html`, `style.css`, `app.js` (no build step)
- `moods.py` — mood classification; `library.py` — rows → UI items and stats
- `scanner.py`, `metadata.py`, `database.py`, `actions.py` — discovery, OMDb/TMDb, SQLite, Windows helpers
- `tests/` — `python -m pytest tests -q`
