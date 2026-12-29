"""Local, synthetic appointment sandbox."""

import argparse
from contextlib import closing
from dataclasses import dataclass, field
from errno import EADDRINUSE
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sqlite3
from threading import Lock
from uuid import uuid4

import agent
import booking

PAGE = Path(__file__).with_name("web_booking.html")
TABLES = ("bookings",)


def display_action(pending):
    if not pending:
        return None
    return {"id": pending["id"], "summary": pending["summary"]}


@dataclass
class WebSession:
    customer_id: str
    pending: dict = None
    lock: Lock = field(default_factory=Lock)


def handler_for(db_path, model=None):
    sessions = {}

    class Handler(BaseHTTPRequestHandler):
        def output(self, data, status=200, session_id=None):
            html = isinstance(data, bytes)
            payload = data if html else json.dumps(data, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8" if html else "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            if session_id:
                self.send_header("Set-Cookie", f"booking_session={session_id}; Path=/; HttpOnly; SameSite=Strict")
            self.end_headers()
            self.wfile.write(payload)

        def origin_ok(self):
            allowed = {f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}
            host, origin = self.headers.get("Host"), self.headers.get("Origin")
            return host in allowed and (origin is None or origin == f"http://{host}")

        def current_session(self):
            cookies = SimpleCookie(self.headers.get("Cookie", ""))
            token = cookies.get("booking_session")
            return sessions.get(token.value) if token else None

        def log_message(self, *args):
            pass

        def do_GET(self):
            if not self.origin_ok():
                return self.output({"error": "Gunakan alamat localhost."}, 403)
            if self.path == "/":
                return self.output(PAGE.read_bytes())
            if self.path == "/api/session":
                state = self.current_session()
                return self.output({"signed_in": state is not None,
                                    "pending": display_action(state.pending if state else None),
                                    "mode": "chat" if model else "manual"})
            if self.path == "/api/bookings":
                return self.list_bookings()
            if self.path == "/api/tables":
                if self.current_session() is None:
                    return self.output({"error": "Masuk ke sesi demo terlebih dahulu."}, 401)
                try:
                    with closing(booking.connect(db_path)) as db:
                        tables = []
                        for table in TABLES:
                            count = db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                            schema = db.execute(f"PRAGMA table_info({table})")
                            tables.append({"name": table, "rows": count,
                                           "columns": [{"name": col["name"], "type": col["type"]} for col in schema]})
                    return self.output({"tables": tables})
                except sqlite3.Error:
                    return self.output({"error": "Database demo tidak dapat dibaca."}, 503)
            self.output({"error": "Halaman tidak ditemukan."}, 404)

        def list_bookings(self):
            state = self.current_session()
            if state is None:
                return self.output({"error": "Masuk ke sesi demo terlebih dahulu."}, 401)
            try:
                with closing(booking.connect(db_path)) as db:
                    rows = db.execute("""
                        SELECT b.booking_code, b.treatment, b.start_at, b.end_at, b.status
                        FROM bookings b
                        WHERE b.customer_id = ?
                        ORDER BY b.id DESC
                    """, (state.customer_id,))
                    return self.output({"bookings": [dict(row) for row in rows]})
            except sqlite3.Error:
                return self.output({"error": "Riwayat booking belum dapat dibaca."}, 503)

        def do_POST(self):
            if not self.origin_ok() or self.headers.get_content_type() != "application/json":
                return self.output({"error": "Permintaan ditolak."}, 403)
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 1 <= size <= 4096:
                    raise ValueError()
                data = json.loads(self.rfile.read(size))
                if not isinstance(data, dict):
                    raise ValueError()
            except (ValueError, UnicodeError):
                return self.output({"error": "Data permintaan tidak valid."}, 400)

            try:
                with closing(booking.connect(db_path)) as db:
                    if self.path == "/api/session":
                        customer_id = uuid4().hex
                        token = uuid4().hex
                        sessions[token] = WebSession(customer_id)
                        return self.output({"signed_in": True}, session_id=token)

                    state = self.current_session()
                    if state is None:
                        return self.output({"error": "Masuk ke sesi demo terlebih dahulu."}, 401)
                    with state.lock:
                        return self.handle_session(db, state, data)
            except sqlite3.Error:
                self.output({"error": "Database demo tidak dapat diakses."}, 503)

        def handle_session(self, db, state, data):
            try:
                if self.path == "/api/action":
                    return self.output({"answer": agent.apply(db, state, data)})
                if self.path != "/api/chat":
                    return self.output({"error": "Tidak ditemukan."}, 404)
                if state.pending:
                    return self.output({"error": "Tinjau usulan sebelumnya."}, 409)
                text = data.get("message")
                if not isinstance(text, str) or len(text) > 300:
                    raise ValueError("Pesan tidak valid.")
                answer, state.pending = agent.propose(db, text, model)
                return self.output({"answer": answer, "pending": display_action(state.pending)})
            except ValueError as exc:
                return self.output({"answer": str(exc), "pending": display_action(state.pending)})

    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8769)
    parser.add_argument("--model", help="Optional local Ollama model name")
    options = parser.parse_args()
    db_path = Path(__file__).with_name("sandbox.sqlite3")
    with closing(booking.connect(db_path)) as db:
        booking.initialize(db)

    address = f"http://127.0.0.1:{options.port}"
    try:
        server = ThreadingHTTPServer(("127.0.0.1", options.port), handler_for(db_path, options.model))
    except OSError as error:
        if error.errno != EADDRINUSE:
            raise
        parser.exit(1, f"Port {options.port} sudah dipakai. Buka {address} atau jalankan ulang dengan --port lain.\n")
    print(f"Buka {address}", flush=True)
    with server:
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
