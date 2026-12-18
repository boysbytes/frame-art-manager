---
title: "Frame ▪ Art Manager"
description: "Lightweight client‑side tool for preparing and uploading images to a Samsung Frame TV."
target_audience: "Frame TV owners who want a simple, serverless way to manage their art collection."
---

## Frame ▪ Art Manager

A minimal, browser‑based editor that resizes, crops and uploads pictures to a Samsung Frame TV. Everything runs locally.

![App screenshot](frame-art-screenshot.png)

## Key features

- Drag & drop or browse photos and automatically resize/crop them to the Frame's 3840×2160 canvas.
- Combine portrait shots side‑by‑side (automatic pairing or manual control).
- Download processed files as a ZIP archive or upload directly to a paired TV.
- Browse and delete art already stored on the television.
- Configure matte style, diptych matte colour, slideshow interval and auto‑activate Art Mode after uploads.
- Settings, pairing token and upload history persist in `localStorage`.

## Getting started

### Prepare and download photos

1. Open `frame-art-manager.html` directly in a modern browser.
2. Drop photos into **Source Images** or click to browse. Pair portrait photos for a diptych if you like.
3. Click **Process Images** to preview the 3840 × 2160 results. Download individual JPEGs or choose **Download all as ZIP**. ZIP export loads JSZip from a CDN.

You can prepare and download photos without connecting to a TV or running Python. For USB import, copy the JPEGs to a USB drive and follow [Samsung's instructions][Samsung USB import].

### Run the local app for TV features

The local app requires Python 3.11 or newer.

1. Create a Python virtual environment:

   ```sh
   python -m venv .venv
   ```

   Then activate it:

   **PowerShell:**

   ```powershell
   .\.venv\Scripts\Activate.ps1
   ```

   **Command Prompt:**

   ```cmd
   .venv\Scripts\activate.bat
   ```

   **Bash/Git Bash:**

   ```bash
   source .venv/Scripts/activate
   ```

2. Install or upgrade `websockets` to version 17.4 or newer:

   ```sh
   python -m pip install --upgrade "websockets>=17.4"
   ```

3. Start the app and leave the terminal running:

   ```sh
   python relay.py
   ```

The script opens the app at `http://localhost:8765`. You can also enter that address in your browser while the script is running.

If you previously opened the HTML directly from disk, go to **Settings → Data → Move settings from file**, then select **Move my settings** in the tab that opens. The original HTML must be in its previous location and open in the browser profile where you used it. The app copies settings, pairing, and upload history into localhost. Existing localhost data takes precedence.

### Upload to a Samsung Frame

Connect your computer and TV to the same local network, wake the TV, and choose **Connect to TV** next to your processed artwork. Enter the TV IP address. On the first connection, click **Trust TV certificate**, accept the warning for your TV in the new tab, then return and click **Connect**. Approve any pairing prompt on the TV. Your browser saves the pairing for future sessions.

Allow local network access if your browser prompts for it. If you blocked access, review the browser's site settings and try again. Use **Forget pairing** in **TV Library** if the TV refuses the saved pairing or if you need to pair again.

Select **Back to artwork**, then upload a single image or choose **Upload all to TV**. Artwork shows progress and the outcome for each image. If the connection drops, reconnect and upload the remaining items. If an image says **Check TV**, look for it in **My Photos** before retrying to avoid a duplicate.

## Library & settings

- Use **TV Library** to search by filename or content ID and filter between your uploads and Samsung artwork. Filenames are shown when the TV provides one or this browser has a matching upload record.
- The localhost app loads previews from TVs that send them over a separate connection. Some Samsung artwork may appear without a preview. You can still search and manage those items.
- Select uploads on the current page and choose **Delete from TV**. The app checks which uploads disappeared before clearing their matching local upload history.
- The **Settings** tab controls matte style, diptych matte colour, slideshow timing, and offers a button to purge local data.

## Development notes

The browser app is contained in `frame-art-manager.html` and requires no build step. The global `state` object holds application data, and functions are grouped with labelled comment blocks (e.g. `// ── STATE ──` or `// ── SAMSUNG FRAME TV WEBSOCKET PROTOCOL ──`). Add new UI elements by assigning them IDs and wiring up event listeners near the bottom of the file.

A sequence diagram (`communication-flow.excalidraw`) documents the message exchange between the client and the television. Open it in [Excalidraw] by dragging the file onto the canvas.

## Acknowledgements

The TV communication layer is based on research and reverse-engineering work by [Nick Waterton](https://github.com/NickWaterton/samsung-tv-ws-api), whose `samsung-tv-ws-api` fork documented the `com.samsung.art-app` WebSocket protocol in detail — including the two-phase TCP image upload, content list API, and cross-firmware compatibility fixes for 2021–2024 Frame models. This project would not exist without that work.

## File overview

| File | Purpose |
| ------------------------------ | --------------------------------------------------------------- |
| `frame-art-manager.html` | Single‑file web application (HTML, CSS, JS) |
| `relay.py` | Local app launcher, web server, and TV transfer relay |
| `communication-flow.excalidraw` | Visual sequence diagram of app↔TV interaction |

[Excalidraw]: https://excalidraw.com
[Samsung USB import]: https://www.samsung.com/us/support/answer/ANS10005224/
