#!/usr/bin/env python3
"""Post a project's trial reels to Instagram as TRIAL REELS (shown to non-followers first), straight through Meta.

Only run `post` after the user said yes in chat to the exact files, caption and graduation setting.

  post_trials.py check
        Verify the Instagram token (account, type, publishing quota) and the Cloudflare R2 keys (upload, fetch, delete
        a tiny test file). Run this after setup and whenever posting fails.
  post_trials.py post "<project>" --caption-file <file> [--graduation SS_PERFORMANCE|MANUAL] [--trials 1,2,3]
        For each trial: upload to R2, hand Meta a 1-hour signed link, create a REELS container with
        trial_params.graduation_strategy, wait until Meta has processed it, publish, delete the upload.
        Refuses a trial that was already posted. Prints POSTED=<k> <permalink> per reel.
  post_trials.py refresh
        Refresh the long-lived Instagram token (valid 60 days; refresh any time after it is 24h old) and save it to .env.

Scheduling (a Cloudflare Worker in worker/ posts at the set time; the Mac can be off):
  post_trials.py worker-setup
        Deploy the worker to the R2 bucket's Cloudflare account, give it the Instagram token, save WORKER_URL to .env.
  post_trials.py schedule "<project>" --caption-file <file> --at "YYYY-MM-DD HH:MM" [--graduation ...] [--trials 2]
        --at is local time on this Mac. Uploads each trial to the bucket and queues it. Prints SCHEDULED=<k> <time> <id>.
  post_trials.py scheduled
        Lists every queued trial (all projects), writes posted ones back into their project (links on the review
        page) and clears them from the queue. Prints POSTED / FAILED lines.
  post_trials.py move <id> --at "YYYY-MM-DD HH:MM"      change the time of a queued (or failed) trial
  post_trials.py cancel <id>                            take a queued trial off the schedule (nothing is posted)

Keys live in <reel-editor>/.env (never in git):
  IG_ACCESS_TOKEN=          either an Instagram Login token (starts IG..., 60 days, instagram_business_content_publish)
                            or a Unified/Facebook login system-user token (starts EAA..., never expires,
                            instagram_content_publish); the script picks the right Meta host from the prefix
  IG_USER_ID=               the Instagram account ID (needed with EAA tokens; shown next to the account in the app)
  R2_ACCOUNT_ID=  R2_ACCESS_KEY_ID=  R2_SECRET_ACCESS_KEY=  R2_BUCKET=
  WORKER_URL=               written by worker-setup (scheduling only)
Meta docs: content publishing, trial_params (Dec 2025). Graduation: SS_PERFORMANCE = Instagram shares it to followers
automatically if it performs well; MANUAL = you share it yourself in the Instagram app. There is no API call to graduate.
"""
import argparse
import datetime as dt
import hashlib
import hmac
import json
import re
import secrets
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

EDITOR = Path(__file__).resolve().parents[2] / "reel-editor"
sys.path.insert(0, str(EDITOR / "scripts"))
from common import out_base, sub, work  # noqa: E402

ENV = EDITOR / ".env"
GRAPH_IG = "https://graph.instagram.com/v27.0"   # Instagram Login tokens (start with IG)
GRAPH_FB = "https://graph.facebook.com/v27.0"    # Facebook / Unified Login + system-user tokens (start with EAA)


def graph_base(token):
    return GRAPH_IG if token.startswith("IG") else GRAPH_FB
try:
    import certifi
    CTX = ssl.create_default_context(cafile=certifi.where())
except ImportError:
    CTX = ssl.create_default_context(cafile="/etc/ssl/cert.pem")


# ------------------------------------------------------------------ env
def env():
    vals = {}
    if ENV.exists():
        for line in ENV.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                vals[k.strip()] = v.strip().strip('"').strip("'")
    return vals


def need(vals, *keys):
    missing = [k for k in keys if not vals.get(k)]
    if missing:
        sys.exit(f"ASK_USER: missing {', '.join(missing)} in {ENV}. See trial-reels/SETUP-INSTAGRAM.md.")


def save_env(key, value):
    lines = ENV.read_text().splitlines() if ENV.exists() else []
    out, done = [], False
    for line in lines:
        if line.strip().startswith(key + "="):
            out.append(f"{key}={value}"); done = True
        else:
            out.append(line)
    if not done:
        out.append(f"{key}={value}")
    ENV.write_text("\n".join(out) + "\n")


# ------------------------------------------------------------------ HTTP
def http(method, url, data=None, headers=None, timeout=120):
    req = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=CTX) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def graph(method, path, params=None, body=None):
    vals = env()
    q = dict(params or {}); q["access_token"] = vals["IG_ACCESS_TOKEN"]
    url = f"{graph_base(vals['IG_ACCESS_TOKEN'])}/{path}?" + urllib.parse.urlencode(q)
    data, headers = None, {}
    if body is not None:
        data, headers = json.dumps(body).encode(), {"Content-Type": "application/json"}
    status, raw = http(method, url, data, headers)
    try:
        js = json.loads(raw or b"{}")
    except ValueError:
        js = {"raw": raw[:300].decode(errors="replace")}
    if status >= 400 or "error" in js:
        err = js.get("error", js)
        raise RuntimeError(f"Meta {status}: {err.get('message', err)} (code {err.get('code')}, subcode {err.get('error_subcode')})")
    return js


# ------------------------------------------------------------------ Cloudflare R2 (S3 SigV4, stdlib only)
def _sign(key, msg):
    return hmac.new(key, msg.encode(), hashlib.sha256).digest()


def _r2(vals):
    acct = vals["R2_ACCOUNT_ID"]
    return f"{acct}.r2.cloudflarestorage.com", vals["R2_ACCESS_KEY_ID"], vals["R2_SECRET_ACCESS_KEY"], vals["R2_BUCKET"]


def _skey(secret, date):
    k = _sign(("AWS4" + secret).encode(), date)
    for part in ("auto", "s3", "aws4_request"):
        k = _sign(k, part)
    return k


def _path(bucket, key):
    return "/" + urllib.parse.quote(bucket, safe="") + "/" + "/".join(urllib.parse.quote(p, safe="-_.~") for p in key.split("/"))


def r2_request(vals, method, key, payload=b"", query=None):
    """Signed request to the R2 S3 API. key "" = the bucket itself (used for listing). Returns the response body."""
    host, akid, secret, bucket = _r2(vals)
    now = dt.datetime.now(dt.timezone.utc)
    amz, date = now.strftime("%Y%m%dT%H%M%SZ"), now.strftime("%Y%m%d")
    ph = hashlib.sha256(payload).hexdigest()
    path = _path(bucket, key) if key else "/" + urllib.parse.quote(bucket, safe="")
    cq = "&".join(f"{urllib.parse.quote(k, safe='-_.~')}={urllib.parse.quote(str(v), safe='-_.~')}"
                  for k, v in sorted((query or {}).items()))
    canon = f"{method}\n{path}\n{cq}\nhost:{host}\nx-amz-content-sha256:{ph}\nx-amz-date:{amz}\n\nhost;x-amz-content-sha256;x-amz-date\n{ph}"
    scope = f"{date}/auto/s3/aws4_request"
    sts = f"AWS4-HMAC-SHA256\n{amz}\n{scope}\n{hashlib.sha256(canon.encode()).hexdigest()}"
    sig = hmac.new(_skey(secret, date), sts.encode(), hashlib.sha256).hexdigest()
    headers = {"x-amz-date": amz, "x-amz-content-sha256": ph,
               "Authorization": f"AWS4-HMAC-SHA256 Credential={akid}/{scope}, SignedHeaders=host;x-amz-content-sha256;x-amz-date, Signature={sig}"}
    if method == "PUT":
        headers["Content-Type"] = {"mp4": "video/mp4", "jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png",
                                   "json": "application/json"}.get(key.rsplit(".", 1)[-1].lower(), "text/plain")
    url = f"https://{host}{path}" + (f"?{cq}" if cq else "")
    status, raw = http(method, url, payload if method == "PUT" else None, headers, timeout=600)
    if status >= 300:
        raise RuntimeError(f"R2 {method} {status}: {raw[:300].decode(errors='replace')}")
    return raw


def presign(host, path, akid, secret, expires, now, region="auto"):
    """SigV4 query-string presign for GET (checked against AWS's published S3 example)."""
    amz, date = now.strftime("%Y%m%dT%H%M%SZ"), now.strftime("%Y%m%d")
    scope = f"{date}/{region}/s3/aws4_request"
    q = {"X-Amz-Algorithm": "AWS4-HMAC-SHA256", "X-Amz-Credential": f"{akid}/{scope}", "X-Amz-Date": amz,
         "X-Amz-Expires": str(expires), "X-Amz-SignedHeaders": "host"}
    cq = "&".join(f"{urllib.parse.quote(k, safe='-_.~')}={urllib.parse.quote(v, safe='-_.~')}" for k, v in sorted(q.items()))
    canon = f"GET\n{path}\n{cq}\nhost:{host}\n\nhost\nUNSIGNED-PAYLOAD"
    sts = f"AWS4-HMAC-SHA256\n{amz}\n{scope}\n{hashlib.sha256(canon.encode()).hexdigest()}"
    k = _sign(("AWS4" + secret).encode(), date)
    for part in (region, "s3", "aws4_request"):
        k = _sign(k, part)
    sig = hmac.new(k, sts.encode(), hashlib.sha256).hexdigest()
    return f"https://{host}{path}?{cq}&X-Amz-Signature={sig}", sig


def r2_presign_get(vals, key, expires=3600):
    host, akid, secret, bucket = _r2(vals)
    return presign(host, _path(bucket, key), akid, secret, expires, dt.datetime.now(dt.timezone.utc))[0]


# ------------------------------------------------------------------ commands
def account():
    """Returns {'user_id', 'username', 'account_type'} for the account to post to, for either token type."""
    vals = env()
    if vals["IG_ACCESS_TOKEN"].startswith("IG"):
        return graph("GET", "me", {"fields": "user_id,username,account_type,media_count"})
    ig_id = vals.get("IG_USER_ID")
    if not ig_id:
        sys.exit("ASK_USER: a Facebook/Unified-login token needs IG_USER_ID (the Instagram account ID shown next to the account in the Meta app) in .env")
    me = graph("GET", ig_id, {"fields": "id,username,media_count"})
    return {"user_id": me["id"], "username": me.get("username"), "account_type": "BUSINESS (Facebook/Unified login)"}


def cmd_check():
    vals = env()
    ok = True
    if vals.get("IG_ACCESS_TOKEN"):
        try:
            me = account()
            print(f"Instagram: OK  @{me.get('username')}  type={me.get('account_type')}  id={me.get('user_id')}")
            lim = graph("GET", f"{me['user_id']}/content_publishing_limit", {"fields": "quota_usage,config"})
            row = (lim.get("data") or [{}])[0]
            print(f"  publishing quota used (24h): {row.get('quota_usage')} / {(row.get('config') or {}).get('quota_total')}")
        except Exception as e:  # noqa: BLE001
            ok = False; print(f"Instagram: FAILED  {e}")
    else:
        ok = False; print("Instagram: IG_ACCESS_TOKEN not set")
    if all(vals.get(k) for k in ("R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET")):
        key = f"checks/{uuid.uuid4().hex}.txt"
        try:
            r2_request(vals, "PUT", key, b"reel upload check")
            status, raw = http("GET", r2_presign_get(vals, key, 300))
            if status != 200 or raw != b"reel upload check":
                raise RuntimeError(f"signed link returned {status}")
            r2_request(vals, "DELETE", key)
            print(f"Cloudflare R2: OK  bucket={vals['R2_BUCKET']} (upload, signed link, delete)")
        except Exception as e:  # noqa: BLE001
            ok = False; print(f"Cloudflare R2: FAILED  {e}")
    else:
        ok = False; print("Cloudflare R2: keys not set (R2_ACCOUNT_ID, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY, R2_BUCKET)")
    if vals.get("WORKER_URL"):
        try:
            status, raw = http("GET", vals["WORKER_URL"].rstrip("/") + "/health", timeout=20)
            js = json.loads(raw or b"{}")
            print("Scheduler: OK  " + vals["WORKER_URL"] if status == 200 and js.get("configured")
                  else f"Scheduler: NOT CONFIGURED ({status} {js}). Run worker-setup.")
            if status == 200 and js.get("configured"):
                print("SCHEDULE_READY")
        except Exception as e:  # noqa: BLE001
            print(f"Scheduler: FAILED  {e}")
    else:
        print("Scheduler: not set up (only needed to schedule posts). Run worker-setup.")
    print("READY" if ok else "NOT_READY")
    sys.exit(0 if ok else 1)


def cmd_refresh():
    vals = env(); need(vals, "IG_ACCESS_TOKEN")
    if not vals["IG_ACCESS_TOKEN"].startswith("IG"):
        print("This is a Facebook/Unified-login token: system-user tokens don't expire, nothing to refresh."); return
    status, raw = http("GET", "https://graph.instagram.com/refresh_access_token?" +
                       urllib.parse.urlencode({"grant_type": "ig_refresh_token", "access_token": vals["IG_ACCESS_TOKEN"]}))
    js = json.loads(raw or b"{}")
    if status >= 400 or "access_token" not in js:
        sys.exit(f"refresh failed: {js}")
    save_env("IG_ACCESS_TOKEN", js["access_token"])
    print(f"token refreshed; valid ~{int(js.get('expires_in', 0)) // 86400} days")


def cmd_post(a):
    vals = env(); need(vals, "IG_ACCESS_TOKEN", "R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET")
    project = Path(a.project).expanduser().resolve()
    w = work(project)
    meta = json.loads((w / "meta.json").read_text())
    caption = Path(a.caption_file).expanduser().read_text().strip()
    if not caption or len(caption) > 2200:
        sys.exit("caption must be 1-2200 characters")
    posted = meta.setdefault("trials_posted", {})
    me = account()
    ig_id = me["user_id"]
    fo = sub(project, "FINAL OUTPUTS")
    for k in [int(x) for x in a.trials.split(",")]:
        f = fo / f"{out_base(project)}-TRIAL-{k}.mp4"
        if not f.exists():
            print(f"SKIP {k}: {f.name} not found"); continue
        if str(k) in posted:
            print(f"SKIP {k}: already posted {posted[str(k)].get('permalink')}"); continue
        if str(k) in meta.get("trials_scheduled", {}):
            print(f"SKIP {k}: scheduled for {meta['trials_scheduled'][str(k)]['at_local']} (cancel it first)"); continue
        key = f"trials/{uuid.uuid4().hex}-TRIAL-{k}.mp4"
        try:
            print(f"[{k}] uploading {f.name} ({f.stat().st_size / 1e6:.1f} MB)", flush=True)
            r2_request(vals, "PUT", key, f.read_bytes())
            url = r2_presign_get(vals, key, 3600)
            c = graph("POST", f"{ig_id}/media", body={"media_type": "REELS", "video_url": url, "caption": caption,
                                                       "trial_params": {"graduation_strategy": a.graduation}})
            cid = c["id"]
            print(f"[{k}] container {cid}, waiting for Instagram to process", flush=True)
            for _ in range(40):  # up to ~10 min
                time.sleep(15)
                st = graph("GET", cid, {"fields": "status_code,status"})
                code = st.get("status_code")
                if code == "FINISHED":
                    break
                if code in ("ERROR", "EXPIRED"):
                    raise RuntimeError(f"container {code}: {st.get('status')}")
            else:
                raise RuntimeError("Instagram did not finish processing in 10 minutes")
            pub = graph("POST", f"{ig_id}/media_publish", body={"creation_id": cid})
            mid = pub["id"]
            info = graph("GET", mid, {"fields": "permalink,media_product_type,timestamp"})
            posted[str(k)] = {"media_id": mid, "permalink": info.get("permalink"), "graduation": a.graduation,
                              "posted_at": info.get("timestamp") or dt.datetime.now().isoformat(timespec="seconds"),
                              "file": f.name}
            (w / "meta.json").write_text(json.dumps(meta, indent=1))
            print(f"POSTED={k} {info.get('permalink')}", flush=True)
        finally:
            try:
                r2_request(vals, "DELETE", key)
            except Exception:  # noqa: BLE001
                pass
    print("DONE")


# ------------------------------------------------------------------ scheduling (Cloudflare Worker)
WORKER_DIR = Path(__file__).resolve().parents[1] / "worker"
QPREFIX = "schedule/"


def wrangler(vals, *args, stdin=None):
    env = dict(__import__("os").environ, CLOUDFLARE_ACCOUNT_ID=vals["R2_ACCOUNT_ID"])
    r = subprocess.run(["npx", "-y", "wrangler@latest", *args], cwd=WORKER_DIR, input=stdin, capture_output=True,
                       text=True, env=env)
    if r.returncode:
        sys.exit(f"wrangler {args[0]} failed:\n{(r.stdout + r.stderr)[-1500:]}\n"
                 "If it is an account/permission error: run `npx wrangler login` signed in to the Cloudflare account "
                 "that holds the R2 bucket, then run worker-setup again.")
    return r.stdout + r.stderr


def cmd_worker_setup():
    vals = env(); need(vals, "IG_ACCESS_TOKEN", "IG_USER_ID", "R2_ACCOUNT_ID", "R2_BUCKET")
    toml = (WORKER_DIR / "wrangler.toml").read_text()
    if f'bucket_name = "{vals["R2_BUCKET"]}"' not in toml:
        (WORKER_DIR / "wrangler.toml").write_text(re.sub(r'bucket_name = ".*"', f'bucket_name = "{vals["R2_BUCKET"]}"', toml))
    print("deploying the worker...", flush=True)
    out = wrangler(vals, "deploy")
    m = re.search(r"https://[\w.-]+\.workers\.dev", out)
    if not m:
        sys.exit(f"deployed, but no workers.dev URL in the output:\n{out[-800:]}")
    url = m.group(0)
    for name, value in (("IG_ACCESS_TOKEN", vals["IG_ACCESS_TOKEN"]), ("IG_USER_ID", vals["IG_USER_ID"]),
                        ("MEDIA_SECRET", secrets.token_hex(32)), ("PUBLIC_URL", url)):
        wrangler(vals, "secret", "put", name, stdin=value)
        print(f"  secret {name} set", flush=True)
    save_env("WORKER_URL", url)
    for _ in range(10):
        status, raw = http("GET", url + "/health", timeout=20)
        if status == 200 and json.loads(raw).get("configured"):
            print(f"Scheduler: OK  {url}")
            return
        time.sleep(3)
    sys.exit(f"worker deployed at {url} but /health is not configured yet: {status} {raw[:200]!r}")


def parse_at(text):
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M"):
        try:
            local = dt.datetime.strptime(text.strip(), fmt).astimezone()
            break
        except ValueError:
            continue
    else:
        sys.exit('--at must look like "2026-12-15 09:00" (local time on this Mac)')
    if local < dt.datetime.now().astimezone() - dt.timedelta(minutes=1):
        sys.exit(f"{local:%a %b %d %I:%M %p} is in the past")
    return local


def at_fields(local):
    return {"at": local.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "at_local": local.strftime("%a %b %d, %I:%M %p %Z").replace(" 0", " ")}


def get_job(vals, jid):
    try:
        return json.loads(r2_request(vals, "GET", f"{QPREFIX}{jid}.json"))
    except RuntimeError as e:
        if " 404" in str(e):
            return None
        raise


def put_job(vals, job):
    job["updated"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    r2_request(vals, "PUT", f"{QPREFIX}{job['id']}.json", json.dumps(job, indent=1).encode())


def list_jobs(vals):
    keys, token = [], None
    while True:
        q = {"list-type": "2", "prefix": QPREFIX}
        if token:
            q["continuation-token"] = token
        raw = r2_request(vals, "GET", "", query=q).decode()
        keys += [k for k in re.findall(r"<Key>([^<]+)</Key>", raw) if k.endswith(".json")]
        m = re.search(r"<NextContinuationToken>([^<]+)</NextContinuationToken>", raw)
        if "<IsTruncated>true</IsTruncated>" not in raw or not m:
            break
        token = m.group(1)
    return [json.loads(r2_request(vals, "GET", k)) for k in keys]


def project_meta(path):
    project = Path(path)
    f = sub(project, "DRAFTS") / "_work" / "meta.json"
    return (f, json.loads(f.read_text())) if f.exists() else (None, None)


def cmd_schedule(a):
    vals = env(); need(vals, "R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET", "WORKER_URL")
    project = Path(a.project).expanduser().resolve()
    w = work(project)
    meta = json.loads((w / "meta.json").read_text())
    caption = Path(a.caption_file).expanduser().read_text().strip()
    if not caption or len(caption) > 2200:
        sys.exit("caption must be 1-2200 characters")
    local = parse_at(a.at)
    posted, sched = meta.get("trials_posted", {}), meta.setdefault("trials_scheduled", {})
    fo = sub(project, "FINAL OUTPUTS")
    for k in [int(x) for x in a.trials.split(",")]:
        f = fo / f"{out_base(project)}-TRIAL-{k}.mp4"
        if not f.exists():
            print(f"SKIP {k}: {f.name} not found"); continue
        if str(k) in posted:
            print(f"SKIP {k}: already posted {posted[str(k)].get('permalink')}"); continue
        if str(k) in sched:
            print(f"SKIP {k}: already scheduled for {sched[str(k)]['at_local']} (id {sched[str(k)]['id']}; use move)"); continue
        jid = re.sub(r"[^A-Za-z0-9_-]+", "-", project.name)[:40].strip("-") + f"-t{k}-" + uuid.uuid4().hex[:6]
        print(f"[{k}] uploading {f.name} ({f.stat().st_size / 1e6:.1f} MB)", flush=True)
        r2_request(vals, "PUT", f"{QPREFIX}{jid}.mp4", f.read_bytes())
        job = {"id": jid, "project": str(project), "project_name": project.name, "trial": k, "file": f.name,
               "caption": caption, "graduation": a.graduation, "status": "pending",
               "created": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), **at_fields(local)}
        put_job(vals, job)
        sched[str(k)] = {"id": jid, "at": job["at"], "at_local": job["at_local"], "graduation": a.graduation}
        (w / "meta.json").write_text(json.dumps(meta, indent=1))
        print(f"SCHEDULED={k} {job['at_local']} {jid}", flush=True)


def cmd_scheduled():
    vals = env(); need(vals, "R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET")
    jobs = sorted(list_jobs(vals), key=lambda j: j["at"])
    if not jobs:
        print("nothing scheduled"); return
    for j in jobs:
        label = f"{j['project_name']} trial {j['trial']} ({j['at_local']})"
        if j["status"] == "posted":
            f, meta = project_meta(j["project"])
            if meta is not None:
                meta.setdefault("trials_posted", {})[str(j["trial"])] = {
                    "media_id": j.get("media_id"), "permalink": j.get("permalink"), "graduation": j["graduation"],
                    "posted_at": j.get("posted_at"), "file": j["file"], "scheduled": True}
                meta.get("trials_scheduled", {}).pop(str(j["trial"]), None)
                f.write_text(json.dumps(meta, indent=1))
                r2_request(vals, "DELETE", f"{QPREFIX}{j['id']}.json")
            print(f"POSTED {label} {j.get('permalink')}")
        elif j["status"] == "failed":
            print(f"FAILED {label} id={j['id']}: {j.get('error')}  (move it to a new time to retry)")
        else:
            print(f"{j['status'].upper()} {label} id={j['id']}")


def cmd_move(a):
    vals = env()
    job = get_job(vals, a.id)
    if not job:
        sys.exit(f"no scheduled trial with id {a.id}")
    if job["status"] not in ("pending", "failed"):
        sys.exit(f"too late: it is already {job['status']}")
    local = parse_at(a.at)
    job.update(at_fields(local), status="pending")
    job.pop("error", None); job.pop("container", None)
    put_job(vals, job)
    f, meta = project_meta(job["project"])
    if meta is not None:
        meta.setdefault("trials_scheduled", {})[str(job["trial"])] = {
            "id": job["id"], "at": job["at"], "at_local": job["at_local"], "graduation": job["graduation"]}
        f.write_text(json.dumps(meta, indent=1))
    print(f"SCHEDULED={job['trial']} {job['at_local']} {job['id']}")


def cmd_cancel(a):
    vals = env()
    job = get_job(vals, a.id)
    if not job:
        sys.exit(f"no scheduled trial with id {a.id}")
    if job["status"] not in ("pending", "failed"):
        sys.exit(f"too late: it is already {job['status']}")
    r2_request(vals, "DELETE", f"{QPREFIX}{job['id']}.mp4")
    r2_request(vals, "DELETE", f"{QPREFIX}{job['id']}.json")
    f, meta = project_meta(job["project"])
    if meta is not None:
        meta.get("trials_scheduled", {}).pop(str(job["trial"]), None)
        f.write_text(json.dumps(meta, indent=1))
    print(f"CANCELLED {job['project_name']} trial {job['trial']} (was {job['at_local']}); the file stays in FINAL OUTPUTS")


def main():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    sp.add_parser("check")
    sp.add_parser("refresh")
    p = sp.add_parser("post")
    p.add_argument("project")
    p.add_argument("--caption-file", required=True)
    p.add_argument("--graduation", default="SS_PERFORMANCE", choices=["SS_PERFORMANCE", "MANUAL"])
    p.add_argument("--trials", default="1,2,3")
    sp.add_parser("worker-setup")
    p = sp.add_parser("schedule")
    p.add_argument("project")
    p.add_argument("--caption-file", required=True)
    p.add_argument("--at", required=True)
    p.add_argument("--graduation", default="SS_PERFORMANCE", choices=["SS_PERFORMANCE", "MANUAL"])
    p.add_argument("--trials", default="1,2,3")
    sp.add_parser("scheduled")
    p = sp.add_parser("move")
    p.add_argument("id")
    p.add_argument("--at", required=True)
    p = sp.add_parser("cancel")
    p.add_argument("id")
    a = ap.parse_args()
    {"check": cmd_check, "refresh": cmd_refresh, "post": lambda: cmd_post(a), "worker-setup": cmd_worker_setup,
     "schedule": lambda: cmd_schedule(a), "scheduled": cmd_scheduled, "move": lambda: cmd_move(a),
     "cancel": lambda: cmd_cancel(a)}[a.cmd]()


if __name__ == "__main__":
    main()
