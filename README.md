# Toolsy

Toolsy is a Windows desktop app for generating gamertag ideas, checking name formats, importing lists, managing tested proxies, and keeping a local watchlist.

## Features

- Generate names in several styles and send them to the Name Checker.
- Paste a list of names or import them from a TXT file.
- Check gamertag formatting locally and look up names on public third-party sites for availability signals.
- Test saved HTTP, HTTPS, and SOCKS proxies and rotate through working entries.
- Keep a local watchlist and application preferences.
- Choose a theme and installed system font.

## Development status

Toolsy is still in development. Name Checker checks public third-party sites for availability signals, but results are best-effort and are not confirmed by Xbox. A name marked available may still be unavailable, and a name marked unknown could not be confirmed. Proxy rotation is not connected to name checks. Expect bugs as development continues.

## Run on Windows

1. Install Python 3.10 or newer.
2. Install dependencies: `python -m pip install -r requirements.txt`
3. Start the application from this folder: `python gui/main.py`

## Local data

Settings, generated results, imported lists, watchlists, and proxies are saved in `data/`. These personal files are excluded from Git. Use the Settings page to export or back up local data.

## Developer

C0d3lne

## Disclaimer

Toolsy is an independent project and is not affiliated with, endorsed by, or sponsored by Microsoft or Xbox. Use the app responsibly and follow the rules of any services it accesses. Availability results come from public third-party sites, are not official Xbox results, and may be inaccurate or out of date. You are responsible for how you use Toolsy and for confirming a gamertag directly with Xbox before relying on its availability.
