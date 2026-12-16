#!/usr/bin/env python3
"""Generate an instrumental music bed for a reel with KIE (Suno V6) and save it to ASSETS.

Usage: song.py "<project>" --style "lo-fi hip-hop, calm, 90 bpm, soft keys" [--seconds N] [--title T] [--model V6]

- Needs KIE_API_KEY in <skill>/.env (never hardcoded). Each run spends KIE credits; the cost is printed.
- --seconds defaults to the latest draft's length + 3s (KIE allows 10-360s with V6 in custom mode).
- Saves every variation KIE returns as ASSETS/song-<k>.mp3 (never overwrites) and prints SONG=<path> per file.
API (docs.kie.ai): POST /api/v1/jobs/createTask, then poll GET /api/v1/jobs/recordInfo?taskId=...
until data.state is success or fail. Generated files are kept by KIE for 14 days, so download right away.
"""
import argparse
import json
import ssl
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import SKILL, sub, work  # noqa: E402

API = "https://api.kie.ai/api/v1"


def tls():
    """python.org's Python on macOS ships without system CA certs; use certifi, else macOS's own bundle."""
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context(cafile="/etc/ssl/cert.pem")


CTX = tls()


def api_key():
    f = SKILL / ".env"
    if f.exists():
        for line in f.read_text().splitlines():
            if line.strip().startswith("KIE_API_KEY="):
                v = line.split("=", 1)[1].strip().strip('"').strip("'")
                if v:
                    return v
    sys.exit(f"ASK_USER: no KIE_API_KEY in {f}. Add the line KIE_API_KEY=<key> (from kie.ai > API keys) to that file.")


def call(method, path, key, body=None):
    req = urllib.request.Request(API + path, method=method, data=json.dumps(body).encode() if body else None,
                                 headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60, context=CTX) as r:
        data = json.loads(r.read())
    if data.get("code") != 200:  # KIE returns HTTP 200 with the real status in "code"
        sys.exit(f"KIE error {data.get('code')}: {data.get('msg')}")
    return data["data"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--style", required=True)
    ap.add_argument("--seconds", type=float)
    ap.add_argument("--title", default="Reel bed")
    ap.add_argument("--model", default="V6")
    a = ap.parse_args()
    project = Path(a.project).expanduser().resolve()
    key = api_key()

    secs = a.seconds
    if not secs:
        vf = work(project) / "versions.json"
        secs = (json.loads(vf.read_text())[-1]["duration"] + 3) if vf.exists() else 90
    secs = int(max(10, min(360, round(secs))))

    body = {"model": "ai-music-api/generate", "input": {
        "custom_mode": True, "instrumental": True, "model": a.model,
        "title": a.title[:80], "style": a.style[:1000], "duration": secs,
        "negative_tags": "vocals, singing, spoken word"}}
    task = call("POST", "/jobs/createTask", key, body)["taskId"]
    print(f"KIE task {task}: {secs}s instrumental, style: {a.style}", flush=True)

    wait, waited, rec = 3, 0, None
    while waited < 900:
        time.sleep(wait)
        waited += wait
        rec = call("GET", f"/jobs/recordInfo?taskId={task}", key)
        st = rec.get("state")
        if st == "success":
            break
        if st == "fail":
            sys.exit(f"KIE generation failed: {rec.get('failCode')} {rec.get('failMsg')}")
        wait = min(15, wait + 2)
    else:
        sys.exit("KIE generation timed out after 15 minutes")

    resp = rec.get("response")
    if not resp and rec.get("resultJson"):
        resp = json.loads(rec["resultJson"])
    tracks = (resp or {}).get("data") or []
    if not tracks:
        sys.exit("KIE returned no tracks:\n" + json.dumps(rec)[:1500])

    assets = sub(project, "ASSETS")
    k = 1
    for tr in tracks:
        url = tr.get("audio_url") or tr.get("stream_audio_url")
        if not url:
            continue
        while (assets / f"song-{k}.mp3").exists():
            k += 1
        out = assets / f"song-{k}.mp3"
        with urllib.request.urlopen(url, timeout=120, context=CTX) as r, open(out, "wb") as fh:
            fh.write(r.read())
        print(f"SONG={out}  ({float(tr.get('duration') or 0):.1f}s)")
    print(f"CREDITS={rec.get('creditsConsumed')}")


if __name__ == "__main__":
    main()
