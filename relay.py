#!/usr/bin/env python3
"""
Local launcher and Samsung Frame TV TCP relay for frame-art-manager.html

The browser cannot open raw TCP sockets, so this relay bridges the gap.
It accepts a WebSocket connection from the browser, receives the target
{ip, port} and the binary image frame, then forwards the frame to the
TV over a raw TCP socket. It also reads TV thumbnail transfers for the library.

Requirements:
    Python 3.11+
    python -m pip install --upgrade "websockets>=17.4"

Usage:
    python relay.py

The script opens the local web app in your browser. Leave it running while
using the app, the TV library, or direct uploads.
"""

import asyncio
import ipaddress
import json
import secrets
import ssl
import sys
import tempfile
import webbrowser
from functools import partial
from http import HTTPStatus
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path


RELAY_PORT = 8765
RELAY_HOST = "localhost"
APP_HOST = f"{RELAY_HOST}:{RELAY_PORT}"
APP_ORIGIN = f"http://{APP_HOST}"
APP_FILE = Path(__file__).resolve().with_name("frame-art-manager.html")
RELAY_PATH = "/relay"
UPGRADE_COMMAND = 'python -m pip install --upgrade "websockets>=17.4"'
UPLOAD_TIMEOUT = 18
THUMBNAIL_TIMEOUT = 10
JPEG_LIMIT = 20 * 1024 * 1024
FRAME_HEADER_LIMIT = 4096
UPLOAD_MESSAGE_LIMIT = 4 + FRAME_HEADER_LIMIT + JPEG_LIMIT
THUMBNAIL_LIMIT = 12
THUMBNAIL_MAX_BYTES = 2 * 1024 * 1024


class ImageNotSentError(Exception):
    pass


def check_dependencies():
    if sys.version_info < (3, 11):
        sys.exit("The relay requires Python 3.11 or newer.")
    try:
        installed = version("websockets")
        major, minor = (int(part) for part in installed.split(".")[:2])
    except (PackageNotFoundError, ValueError):
        sys.exit(f"Install websockets 17.4 or newer. Run: {UPGRADE_COMMAND}")
    if (major, minor) < (17, 4):
        sys.exit(f"websockets {installed} is too old. Run: {UPGRADE_COMMAND}")


async def handler(websocket, *, open_migration=None):
    forwarding = False
    try:
        # First message: JSON object { ip, port, secured } plus thumbnail options for reads.
        target_str = await asyncio.wait_for(websocket.recv(), timeout=10)
        target = json.loads(target_str)
        if target.get("operation") == "open-migration":
            if open_migration is None or not await open_migration():
                raise ValueError("Could not open the original HTML file in the browser.")
            await websocket.send("ok")
            return

        ip = target["ip"]
        port = int(target["port"])
        secured = bool(target.get("secured", False))
        if not isinstance(ip, str) or not ip.strip() or not 1 <= port <= 65535:
            raise ValueError("Invalid TV address or port.")

        if target.get("operation") == "thumbnails":
            await asyncio.wait_for(
                relay_thumbnails(websocket, ip, port, secured, target["contentIds"]),
                timeout=THUMBNAIL_TIMEOUT,
            )
            return

        # Second message: raw binary frame
        frame = await asyncio.wait_for(websocket.recv(), timeout=30)
        if isinstance(frame, str):
            frame = frame.encode("latin-1")

        print(f"Relaying {len(frame):,} bytes to {ip}:{port} (TLS={secured})")

        forwarding = True
        await send_image(ip, port, secured, frame)

        await websocket.send("ok")
        print("  Done.")

    except Exception as exc:
        prefix = "not sent" if not forwarding or isinstance(exc, ImageNotSentError) else "error"
        detail = str(exc)
        if not detail:
            detail = "Relay operation timed out." if isinstance(exc, TimeoutError) else type(exc).__name__
        msg = f"{prefix}: {detail}"
        print(f"  {msg}")
        try:
            await websocket.send(msg)
        except Exception:
            pass


def tv_ssl_context():
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


async def open_tv_connection(ip, port, secured):
    if secured:
        # Some Frames need time to prepare the TLS transfer socket.
        await asyncio.sleep(1)
    if ip.startswith("[") and ip.endswith("]"):
        ip = ip[1:-1]
    return await asyncio.open_connection(ip, port, ssl=tv_ssl_context() if secured else None)


async def send_image(ip, port, secured, data):
    writer = None
    try:
        async with asyncio.timeout(UPLOAD_TIMEOUT):
            _, writer = await open_tv_connection(ip, port, secured)
            try:
                writer.write(data)
                await writer.drain()
                writer.close()
                await writer.wait_closed()
            except BaseException:
                writer.transport.abort()
                raise
    except (OSError, ValueError) as exc:
        if writer is None:
            detail = "Timed out connecting to the TV." if isinstance(exc, TimeoutError) else str(exc)
            raise ImageNotSentError(detail) from exc
        # A write or close failure may follow a partial transfer.
        if isinstance(exc, TimeoutError):
            raise TimeoutError("Timed out sending the image to the TV.") from exc
        raise


async def relay_thumbnails(websocket, ip, port, secured, content_ids):
    address = ipaddress.ip_address(ip.removeprefix("[").removesuffix("]"))
    if not address.is_private or address.is_loopback or address.is_unspecified or address.is_multicast:
        raise ValueError("Thumbnail transfers require a local TV address")
    if not isinstance(content_ids, list) or not 1 <= len(content_ids) <= THUMBNAIL_LIMIT:
        raise ValueError("Invalid thumbnail request size")
    if not all(isinstance(value, str) and 0 < len(value) <= 128 for value in content_ids):
        raise ValueError("Invalid thumbnail content ID")
    requested = set(content_ids)

    reader, writer = await open_tv_connection(str(address), port, secured)
    try:
        for _ in range(len(requested)):
            try:
                prefix = await reader.readexactly(4)
            except asyncio.IncompleteReadError as exc:
                if exc.partial:
                    raise
                break
            header_length = int.from_bytes(prefix, "big")
            if not 0 < header_length <= FRAME_HEADER_LIMIT:
                raise ValueError("Invalid thumbnail header length")
            header = json.loads(await reader.readexactly(header_length))
            length = int(header["fileLength"])
            if not 0 < length <= THUMBNAIL_MAX_BYTES:
                raise ValueError("Invalid thumbnail size")
            image = await reader.readexactly(length)
            if header.get("fileID") in requested and is_thumbnail_image(image):
                metadata = json.dumps({"fileID": header["fileID"], "fileLength": length}).encode()
                await websocket.send(len(metadata).to_bytes(4, "big") + metadata + image)
            if int(header.get("num", 0)) + 1 >= int(header.get("total", 1)):
                break
        writer.close()
        try:
            await asyncio.wait_for(writer.wait_closed(), timeout=1)
        except OSError:
            writer.transport.abort()
    except BaseException:
        writer.transport.abort()
        raise
    await websocket.send("ok")


def is_thumbnail_image(image):
    return (
        image.startswith((b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n"))
        or image.startswith(b"RIFF") and image[8:12] == b"WEBP"
    )


def app_requests(html, migration_path):
    def process_request(connection, request):
        if request.headers.get_all("Host") != [APP_HOST]:
            return connection.respond(HTTPStatus.FORBIDDEN, f"Open {APP_ORIGIN} to use Frame Art Manager.\n")

        if request.path == RELAY_PATH:
            return None  # The WebSocket server checks the app's Origin.
        if request.path not in ("/", "/frame-art-manager.html", migration_path):
            return connection.respond(HTTPStatus.NOT_FOUND, "Page not found.\n")

        response = connection.respond(HTTPStatus.OK, html)
        del response.headers["Content-Type"]
        response.headers["Content-Type"] = "text/html; charset=utf-8"
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    return process_request


async def open_browser(url):
    try:
        return await asyncio.to_thread(webbrowser.open, url)
    except (OSError, webbrowser.Error):
        return False


async def main():
    check_dependencies()
    from websockets.asyncio.server import serve

    try:
        html = APP_FILE.read_text(encoding="utf-8")
    except OSError as exc:
        sys.exit(f"Could not read {APP_FILE.name}. Keep it next to relay.py. ({exc})")

    ticket = secrets.token_hex(16)
    migration_url = f"{APP_FILE.as_uri()}#relay-start={ticket}"
    try:
        with tempfile.TemporaryDirectory(prefix="frame-art-manager-") as directory:
            migration_page = Path(directory) / "move-settings.html"

            async def open_migration():
                # Open a plain file URL and let the browser navigate with the ticket.
                # The Windows shell can strip fragments from file URLs.
                if not migration_page.exists():
                    migration_page.write_text(
                        f'<!doctype html><meta charset="utf-8"><title>Move app settings</title>'
                        f'<script>location.replace({json.dumps(migration_url)});</script>',
                        encoding="utf-8",
                    )
                return await open_browser(migration_page.as_uri())

            async with serve(
                partial(handler, open_migration=open_migration), RELAY_HOST, RELAY_PORT,
                origins=[APP_ORIGIN],
                process_request=app_requests(html, f"/migrate/{ticket}"),
                max_size=UPLOAD_MESSAGE_LIMIT,
            ) as server:
                print(f"Frame Art Manager is running at {APP_ORIGIN}")
                print("Press Ctrl+C to stop.\n")
                if not await open_browser(f"{APP_ORIGIN}/"):
                    print(f"Open {APP_ORIGIN} in your browser.")
                await server.serve_forever()
    except OSError as exc:
        sys.exit(f"Could not start Frame Art Manager at {APP_ORIGIN}. ({exc})")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nRelay stopped.")
