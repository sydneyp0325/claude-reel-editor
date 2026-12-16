#!/usr/bin/env python3
"""Built-in Frame.io-style review for one project. Local only (127.0.0.1), nothing leaves the Mac.

Usage: review_server.py "<project>" [first_port]   (default 8765; takes the next free port)

Prints REVIEW_URL=... once listening. Notes save to DRAFTS/_work/notes.json as the reviewer types them.
When the reviewer clicks "Send notes" or "Approve & export", prints one line SUBMIT_JSON={...} and exits:
that exit is the signal for the editor to pick the work back up. Run it in the background.
"""
import json
import mimetypes
import re
import socket
import sys
import threading
import uuid
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import SKILL, sub, work  # noqa: E402

PAGE = SKILL / "assets" / "review.html"
SAFE = re.compile(r"^[^/\\]+\.(mp4|mov|m4v)$", re.I)
LOCK = threading.Lock()


def now():
    return datetime.now().isoformat(timespec="seconds")


class Store:
    def __init__(self, project: Path):
        self.project, self.w = project, work(project)
        self.f = self.w / "notes.json"

    def notes(self):
        return json.loads(self.f.read_text()) if self.f.exists() else []

    def save(self, notes):
        tmp = self.f.with_suffix(".tmp")
        tmp.write_text(json.dumps(notes, indent=1))
        tmp.replace(self.f)

    def state(self):
        versions = json.loads((self.w / "versions.json").read_text())
        for v in versions:
            tl = self.w / f"v{v['version']}.timeline.json"
            v["timeline"] = json.loads(tl.read_text()) if tl.exists() else []
            sf = self.w / f"submit-v{v['version']}.json"
            v["submitted"] = json.loads(sf.read_text()) if sf.exists() else None
            gf = self.w / f"v{v['version']}.graphics.json"
            v["graphics"] = json.loads(gf.read_text()) if gf.exists() else []
        meta = json.loads((self.w / "meta.json").read_text())
        return {"meta": meta, "versions": versions, "notes": self.notes()}


def pin_of(p):
    """A spot on the frame the note points at, as 0-1 fractions of width and height."""
    try:
        x, y = float(p["x"]), float(p["y"])
        return {"x": round(min(max(x, 0), 1), 4), "y": round(min(max(y, 0), 1), 4)} if p else None
    except (TypeError, KeyError, ValueError):
        return None


def make_handler(store: Store, done: threading.Event):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, body, ctype="application/json"):
            if isinstance(body, (dict, list)):
                body = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _body(self):
            n = int(self.headers.get("Content-Length", 0))
            return json.loads(self.rfile.read(n) or b"{}")

        def do_GET(self):
            path = self.path.split("?")[0]
            if path in ("/", "/index.html"):
                return self._send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
            if path == "/state.json":
                return self._send(200, store.state())
            if path.startswith("/drafts/"):
                name = path[len("/drafts/"):].replace("%20", " ")
                f = sub(store.project, "DRAFTS") / name
                if SAFE.match(name) and f.is_file():
                    return self._file(f)
            return self._send(404, b"not found", "text/plain")

        def _file(self, f: Path):
            size = f.stat().st_size
            rng = self.headers.get("Range")
            start, end = 0, size - 1
            if rng and rng.startswith("bytes="):
                a, _, b = rng[6:].partition("-")
                if a:
                    start, end = int(a), (int(b) if b else size - 1)
                else:
                    start = size - int(b)
                end = min(end, size - 1)
                self.send_response(206)
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            else:
                self.send_response(200)
            length = end - start + 1
            self.send_header("Content-Type", mimetypes.guess_type(f.name)[0] or "video/mp4")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(length))
            self.end_headers()
            try:
                with f.open("rb") as fh:
                    fh.seek(start)
                    left = length
                    while left > 0:
                        chunk = fh.read(min(1 << 20, left))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        left -= len(chunk)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def do_POST(self):
            path = self.path.split("?")[0]
            data = self._body()
            with LOCK:
                notes = store.notes()
                if path == "/notes":
                    note = {
                        "id": uuid.uuid4().hex[:8], "version": int(data["version"]),
                        "t": data.get("t"), "t_end": data.get("t_end"), "kind": data.get("kind", "note"),
                        "text": str(data.get("text", "")).strip(), "said": data.get("said", ""),
                        "always": bool(data.get("always")), "graphic": data.get("graphic") or None, "pin": pin_of(data.get("pin")), "status": "draft", "reply": "", "fixed_in": None,
                        "created": now(),
                    }
                    if not note["text"] and note["kind"] != "cut":
                        return self._send(400, {"error": "empty"})
                    notes.append(note)
                    store.save(notes)
                    return self._send(200, note)
                m = re.fullmatch(r"/notes/([0-9a-f]+)(/delete)?", path)
                if m:
                    nid, delete = m.group(1), bool(m.group(2))
                    note = next((n for n in notes if n["id"] == nid), None)
                    if not note:
                        return self._send(404, {"error": "no such note"})
                    if delete:
                        if note["status"] != "draft":
                            return self._send(400, {"error": "only unsent notes can be deleted"})
                        notes.remove(note)
                    else:
                        if data.get("status") in ("resolved", "addressed"):
                            note["status"] = data["status"]
                        if "text" in data and note["status"] == "draft":
                            note["text"] = str(data["text"]).strip()
                    store.save(notes)
                    return self._send(200, {"ok": True})
                if path == "/submit":
                    status, v = data.get("status"), int(data.get("version", 0))
                    if status == "trials":
                        # hand the approved, exported reel to the trial reel partner; notes and approval stay as they are
                        meta_f = store.w / "meta.json"
                        meta = json.loads(meta_f.read_text())
                        if not meta.get("approved_version"):
                            return self._send(400, {"error": "export the approved reel first"})
                        meta["trials_requested"] = now()
                        meta_f.write_text(json.dumps(meta, indent=1))
                        # post: True = "Send to trial reels" (ask to post now or schedule); False = "Save trial reels" (never post)
                        rec = {"version": meta["approved_version"], "status": "trials", "post": data.get("post") is not False,
                               "submitted_at": now()}
                        (store.w / "trials-request.json").write_text(json.dumps(rec, indent=1))
                        self._send(200, {"ok": True})
                        print("SUBMIT_JSON=" + json.dumps(rec), flush=True)
                        done.set()
                        return
                    if status not in ("revise", "approve"):
                        return self._send(400, {"error": "bad status"})
                    sent = []
                    for n in notes:
                        if n["status"] == "draft":
                            n["status"], n["sent_at"] = "sent", now()
                            sent.append(n)
                    store.save(notes)
                    sub_rec = {"version": v, "status": status, "submitted_at": now(), "notes": sent}
                    (store.w / f"submit-v{v}.json").write_text(json.dumps(sub_rec, indent=1))
                    self._send(200, {"ok": True})
                    print("SUBMIT_JSON=" + json.dumps(sub_rec), flush=True)
                    done.set()
                    return
            return self._send(404, {"error": "not found"})

    return H


def free_port(start):
    for p in range(start, start + 50):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", p)) != 0:
                return p
    raise SystemExit("no free port")


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    project = Path(sys.argv[1]).expanduser().resolve()
    store = Store(project)
    port = free_port(int(sys.argv[2]) if len(sys.argv) > 2 else 8765)
    done = threading.Event()
    srv = ThreadingHTTPServer(("127.0.0.1", port), make_handler(store, done))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    print(f"REVIEW_URL=http://localhost:{port}/", flush=True)
    done.wait()
    srv.shutdown()


if __name__ == "__main__":
    main()
