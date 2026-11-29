#!/usr/bin/env python3
"""Lightweight static + text-DB server for PartyWebsite."""

import json
import os
import sys
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
GUESTS_FILE = os.path.join(ROOT_DIR, "logistics_data", "guests.txt")
FILE_LOCK = threading.Lock()


def read_unique_guests():
    """Return existing unique guest names (preserving first-seen casing)."""
    if not os.path.exists(GUESTS_FILE):
        return []
    seen = {}
    with open(GUESTS_FILE, "r", encoding="utf-8") as fh:
        for raw in fh:
            name = raw.strip()
            if not name or name.startswith("#"):
                continue
            key = name.lower()
            if key not in seen:
                seen[key] = name
    return list(seen.values())


def append_unique_guests(candidates):
    """Append any non-empty, previously unseen guest names to guests.txt."""
    with FILE_LOCK:
        existing = read_unique_guests()
        seen = {name.lower(): name for name in existing}
        added = []

        for raw in candidates:
            name = " ".join(str(raw or "").split())
            if not name or name.startswith("#"):
                continue
            key = name.lower()
            if key not in seen:
                seen[key] = name
                added.append(name)

        if added:
            os.makedirs(os.path.dirname(GUESTS_FILE), exist_ok=True)
            needs_newline = False
            if os.path.exists(GUESTS_FILE) and os.path.getsize(GUESTS_FILE) > 0:
                with open(GUESTS_FILE, "rb") as fh:
                    fh.seek(-1, os.SEEK_END)
                    needs_newline = fh.read(1) != b"\n"
            with open(GUESTS_FILE, "a", encoding="utf-8") as fh:
                if needs_newline:
                    fh.write("\n")
                for name in added:
                    fh.write(name + "\n")

        return list(seen.values())


class PartyHandler(SimpleHTTPRequestHandler):
    """Serve static assets and persist RSVPs into logistics_data/guests.txt."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=ROOT_DIR, **kwargs)

    def end_headers(self):
        if self.path.split("?")[0].startswith("/logistics_data/"):
            self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def do_POST(self):
        if self.path.split("?")[0] != "/api/register":
            self.send_error(404, "Not found")
            return

        length = int(self.headers.get("Content-Length", "0") or "0")
        if length <= 0 or length > 16384:
            self.send_error(400, "Invalid payload size")
            return

        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            self.send_error(400, "Invalid JSON")
            return

        guests = append_unique_guests([
            payload.get("guestName", ""),
            payload.get("plusOneName", ""),
        ])

        body = json.dumps({
            "ok": True,
            "uniqueCount": len(guests),
            "guests": guests,
        }).encode("utf-8")

        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    server = ThreadingHTTPServer(("0.0.0.0", port), PartyHandler)
    print(f"Serving PartyWebsite + guests DB on http://0.0.0.0:{port}/", flush=True)
    server.serve_forever()
