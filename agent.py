"""Only a validated proposal, never free-form model output, can reach SQLite."""
import json
import re
from datetime import date, timedelta
from urllib.request import Request, build_opener, HTTPRedirectHandler, ProxyHandler
from uuid import uuid4

import booking


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def interpret(text, model):
    """Optional intent translation through a local Ollama server only."""
    prompt = ("Return one command only. Commands: layanan, slot YYYY-MM-DD, "
              "pesan A YYYY-MM-DD HH:MM, batal BK-XXXXXXXXXX. "
              "A is consultation, B is follow-up. Today is " + str(date.today()) +
              ". If unclear, return layanan. Input: " + text)
    payload = json.dumps(dict(model=model, prompt=prompt, stream=False,
                              options={"temperature": 0, "num_predict": 50})).encode()
    req = Request("http://127.0.0.1:11434/api/generate", payload,
                  {"Content-Type": "application/json"})
    try:
        with build_opener(ProxyHandler({}), NoRedirect()).open(req, timeout=25) as r:
            return str(json.load(r)["response"]).strip()
    except (ValueError, OSError, KeyError, TypeError):
        raise ValueError("Model lokal tidak tersedia. Gunakan perintah demo.")


def propose(db, text, model=None):
    parts = text.upper().split()
    if not parts:
        raise ValueError("Masukkan perintah.")
    if parts[0] not in {"LAYANAN", "SLOT", "PESAN", "BATAL"} and model:
        return propose(db, interpret(text, model))
    parts = [str(date.today() + timedelta(days=1)) if p == "BESOK" else p for p in parts]
    if parts == ["LAYANAN"]:
        return "A = konsultasi, B = kunjungan ulang. Durasi 60 menit.", None
    if parts[0] == "SLOT" and len(parts) == 2:
        return ", ".join(booking.slots(db, parts[1])) or "Penuh.", None
    if (len(parts) == 4 and parts[0] == "PESAN" and parts[1] in booking.SERVICES
            and parts[3] in booking.slots(db, parts[2])):
        summary = f"Pesan {booking.SERVICES[parts[1]]} pada {parts[2]} pukul {parts[3]}?"
    elif len(parts) == 2 and parts[0] == "BATAL" and re.fullmatch("BK-[A-F0-9]{10}",parts[1]):
        summary = f"Batalkan booking {parts[1]}?"
    else:
        raise ValueError("Periksa slot atau format perintah. Contoh: pesan A besok 09:00")
    return "Periksa tindakan berikut.", dict(id=uuid4().hex, summary=summary, parts=parts)


def apply(db, state, data):
    proposal = state.pending
    if not proposal or data.get("id") != proposal["id"]:
        raise ValueError("Usulan sudah tidak berlaku.")
    state.pending = None
    if data.get("approve") is not True:
        return "Dilewati. Tidak ada perubahan."
    op, *args = proposal["parts"]
    if op == "PESAN":
        return "Booking berhasil. Kode " + booking.reserve(db, state.customer_id, *args)
    if op == "BATAL":
        booking.cancel(db, state.customer_id, *args)
        return "Booking dibatalkan."
    raise ValueError("Tindakan tidak dikenal.")
