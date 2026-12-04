#!/usr/bin/env python3
"""Lightweight static + text-DB server for PartyWebsite."""

import json
import os
import re
import sys
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
GUESTS_FILE = os.path.join(ROOT_DIR, "logistics_data", "guests.txt")
FILE_LOCK = threading.Lock()

NAME_RE = re.compile(r"^[^\W\d_]+(?:-[^\W\d_]+)*(?:\s+[^\W\d_]+(?:-[^\W\d_]+)*)?$", re.UNICODE)
PHONE_RE = re.compile(r"^(?:07\d{8}|\+407\d{8}|7\d{8})$")
ID_RE = re.compile(r"^G-(\d+)$")


def normalize_name(raw):
    return " ".join(str(raw or "").split())


def normalize_phone(raw):
    return "".join(str(raw or "").split())


def read_guests_state():
    """Return (unique_names_dict, max_numeric_id) from guests.txt."""
    seen = {}
    max_id = 0
    if not os.path.exists(GUESTS_FILE):
        return seen, max_id

    with open(GUESTS_FILE, "r", encoding="utf-8") as fh:
        for raw in fh:
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            parts = [p.strip() for p in line.split("|")]
            if len(parts) >= 2:
                id_match = ID_RE.match(parts[0])
                if id_match:
                    max_id = max(max_id, int(id_match.group(1)))
                name = normalize_name(parts[1])
            else:
                name = normalize_name(line)

            if not name:
                continue
            key = name.lower()
            if key not in seen:
                seen[key] = name
    return seen, max_id


def append_structured_guests(entries):
    """Validate and append unique guests as `G-NNNN | Name | Phone` lines."""
    validated = []
    for raw_name, raw_phone in entries:
        name = normalize_name(raw_name)
        phone = normalize_phone(raw_phone)
        if not name and not phone:
            continue
        if not NAME_RE.match(name):
            raise ValueError("ex. nume valid: CALIN GEORGESCU:")
        if not PHONE_RE.match(phone):
            raise ValueError("Nr. tel invalid (07xxxxxxxx / +407xxxxxxxx / 7xxxxxxxx)")
        validated.append((name, phone))

    if not validated:
        raise ValueError("ex. nume valid: CALIN GEORGESCU:")

    with FILE_LOCK:
        seen, max_id = read_guests_state()
        to_append = []

        for name, phone in validated:
            key = name.lower()
            if key not in seen:
                max_id += 1
                guest_id = f"G-{max_id:04d}"
                seen[key] = name
                to_append.append(f"{guest_id} | {name} | {phone}")

        if to_append:
            os.makedirs(os.path.dirname(GUESTS_FILE), exist_ok=True)
            needs_newline = False
            if os.path.exists(GUESTS_FILE) and os.path.getsize(GUESTS_FILE) > 0:
                with open(GUESTS_FILE, "rb") as fh:
                    fh.seek(-1, os.SEEK_END)
                    needs_newline = fh.read(1) != b"\n"
            with open(GUESTS_FILE, "a", encoding="utf-8") as fh:
                if needs_newline:
                    fh.write("\n")
                for row in to_append:
                    fh.write(row + "\n")

        return list(seen.values())


class PartyHandler(SimpleHTTPRequestHandler):
    """Serve static assets and persist RSVPs into logistics_data/guests.txt."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=ROOT_DIR, **kwargs)

    def end_headers(self):
        if self.path.split("?")[0].startswith("/logistics_data/"):
            self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def send_json(self, status, data):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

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

        entries = [(payload.get("guestName", ""), payload.get("guestPhone", ""))]
        if payload.get("plusOneName") or payload.get("plusOnePhone"):
            entries.append((payload.get("plusOneName", ""), payload.get("plusOnePhone", "")))

        try:
            guests = append_structured_guests(entries)
        except ValueError as err:
            self.send_json(400, {"ok": False, "error": str(err)})
            return

        self.send_json(200, {
            "ok": True,
            "uniqueCount": len(guests),
            "guests": guests,
        })


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    server = ThreadingHTTPServer(("0.0.0.0", port), PartyHandler)
    print(f"Serving PartyWebsite + guests DB on http://0.0.0.0:{port}/", flush=True)
    server.serve_forever()
