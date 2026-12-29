"""Synthetic appointments for one shared clinic calendar."""
from datetime import date, datetime, timedelta
import sqlite3
import secrets

SERVICES = {"A": "Consultation", "B": "Follow-up"}
SLOTS = [f"{hour:02}:00" for hour in range(9, 17)]


def connect(path):
    db = sqlite3.connect(path, timeout=5)
    db.row_factory = sqlite3.Row
    return db


def initialize(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS bookings (
          id INTEGER PRIMARY KEY,
          booking_code TEXT UNIQUE NOT NULL,
          customer_id TEXT NOT NULL,
          treatment TEXT NOT NULL,
          start_at TEXT NOT NULL,
          end_at TEXT NOT NULL,
          status TEXT NOT NULL CHECK(status IN ('confirmed', 'cancelled'))
        );
        CREATE UNIQUE INDEX IF NOT EXISTS active_slot
          ON bookings(start_at) WHERE status='confirmed';
    """)


def slots(db, day):
    parsed = date.fromisoformat(day)
    if parsed.isoformat() != day or parsed <= date.today():
        raise ValueError("Gunakan tanggal mendatang dalam format YYYY-MM-DD.")
    used = {r[0] for r in db.execute(
        "SELECT start_at FROM bookings WHERE status='confirmed' AND start_at LIKE ?",
        (day + " %",))}
    return [s for s in SLOTS if day + " " + s not in used]


def reserve(db, owner, service, day, hour):
    with db:
        db.execute("BEGIN IMMEDIATE")
        if hour not in slots(db, day) or service not in SERVICES:
            raise ValueError("Slot atau layanan tidak tersedia.")
        start = datetime.fromisoformat(day + " " + hour)
        end = start + timedelta(hours=1)
        code = "BK-" + secrets.token_hex(5).upper()
        db.execute("""INSERT INTO bookings
            (booking_code,customer_id,treatment,start_at,end_at,status)
            VALUES (?,?,?,?,?,'confirmed')""",
            (code, owner, SERVICES[service], start.isoformat(' ', 'minutes'),
             end.isoformat(' ', 'minutes')))
    return code


def cancel(db, owner, code):
    with db:
        updated = db.execute("""UPDATE bookings SET status='cancelled'
            WHERE customer_id=? AND booking_code=? AND status='confirmed'
            AND start_at > ?""", (owner, code, datetime.now().isoformat(' ', 'minutes')))
        if updated.rowcount != 1:
            raise ValueError("Booking aktif tidak ditemukan untuk sesi ini.")
