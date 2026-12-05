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
DEFAULT_HEADER = "# Registered guests database (one unique name per line)"
FILE_LOCK = threading.Lock()

NAME_RE = re.compile(r"^[^\W\d_]+(?:-[^\W\d_]+)*(?:\s+[^\W\d_]+(?:-[^\W\d_]+)*)?$", re.UNICODE)
PHONE_RE = re.compile(r"^(?:07\d{8}|\+407\d{8}|7\d{8})$")


def normalize_name(raw):
    return " ".join(str(raw or "").split())


def normalize_phone(raw):
    return "".join(str(raw or "").split())


def read_guests_state():
    """Return (comments_list, ordered_records_list) from guests.txt.

    Each record is a (name, phone) tuple deduplicated case-insensitively by name.
    """
    comments = []
    records = []
    seen_keys = set()

    if not os.path.exists(GUESTS_FILE):
        return [DEFAULT_HEADER], records

    with open(GUESTS_FILE, "r", encoding="utf-8") as fh:
        for raw in fh:
            line = raw.strip()
            if not line:
                continue
            if line.startswith("#"):
                comments.append(line)
                continue

            parts = [p.strip() for p in line.split("|")]
            if len(parts) >= 2:
                name = normalize_name(parts[1])
                phone = normalize_phone(parts[2]) if len(parts) >= 3 else ""
            else:
                name = normalize_name(line)
                phone = ""

            if not name:
                continue
            key = name.lower()
            if key not in seen_keys:
                seen_keys.add(key)
                records.append((name, phone))

    if not comments:
        comments = [DEFAULT_HEADER]
    return comments, records


def append_structured_guests(entries):
    """Validate, reorder existing IDs sequentially from G-0001, and append new guests."""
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
        comments, records = read_guests_state()
        seen_keys = {name.lower() for name, _ in records}

        for name, phone in validated:
            key = name.lower()
            if key not in seen_keys:
                seen_keys.add(key)
                records.append((name, phone))

        os.makedirs(os.path.dirname(GUESTS_FILE), exist_ok=True)
        with open(GUESTS_FILE, "w", encoding="utf-8") as fh:
            for comment in comments:
                fh.write(comment + "\n")
            for idx, (name, phone) in enumerate(records, start=1):
                guest_id = f"G-{idx:04d}"
                if phone:
                    fh.write(f"{guest_id} | {name} | {phone}\n")
                else:
                    fh.write(f"{guest_id} | {name}\n")

        return [name for name, _ in records]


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
