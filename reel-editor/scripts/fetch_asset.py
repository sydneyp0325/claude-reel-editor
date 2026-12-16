"""Fetch public assets from the web into the project's ASSETS folder.

  fetch_asset.py page "<project>" <url> [--name N] [--width 1080] [--height 1350] [--scale 2] [--dark] [--wait 6]
      Screenshot a public page (GitHub repo, website, docs, public post) with headless Chrome.
      Saves ASSETS/<name>.png at width*scale x height*scale.
  fetch_asset.py logo "<project>" <brand or domain> [--name N] [--color white|black|<hex>]
      Find a brand's logo: first the Simple Icons set (clean, single-color brand marks), then the
      site's own icons (SVG favicon, apple-touch-icon, web manifest). Saves ASSETS/<name>.svg (when
      there is one) and ASSETS/<name>.png (1024 px, transparent).

Every file is recorded in ASSETS/sources.json with the URL it came from, and printed as
FETCHED <file> <- <url>. Look at each PNG before using it (cookie banners, wrong logo, old logo).
Only public pages: anything behind a login comes from the user, never from here.
"""
import argparse
import datetime as dt
import html.parser
import json
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402

CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36"


def slugify(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-") or "asset"


def get(url, limit=8_000_000):
    """Fetch with curl (uses the system certificates; python.org Pythons often have none)."""
    with tempfile.TemporaryDirectory() as d:
        body, hdr = Path(d) / "b", Path(d) / "h"
        r = subprocess.run(["curl", "-sSL", "--max-time", "20", "--max-filesize", str(limit), "-A", UA,
                            "-o", str(body), "-D", str(hdr), "-w", "%{http_code} %{url_effective}", url],
                           capture_output=True, text=True)
        code, _, final = r.stdout.partition(" ")
        if r.returncode or not code.startswith("2"):
            raise ValueError(f"HTTP {code or r.returncode}")
        types = re.findall(r"(?im)^content-type:\s*(.+?)\s*$", hdr.read_text(errors="replace"))
        return body.read_bytes(), (types[-1] if types else ""), final or url


def chrome(args, timeout=60):
    if not Path(CHROME).exists():
        raise SystemExit("ASK_USER: Google Chrome is not installed in /Applications; it's needed for screenshots.")
    prof = tempfile.mkdtemp(prefix="fetch-chrome-")  # own profile, so the user's open Chrome is never touched
    try:
        subprocess.run([CHROME, "--headless=new", f"--user-data-dir={prof}", "--no-first-run", "--hide-scrollbars",
                        "--disable-gpu", "--disable-extensions", "--mute-audio", *args],
                       check=True, timeout=timeout, capture_output=True)
    finally:
        shutil.rmtree(prof, ignore_errors=True)


def record(assets, fname, url, kind):
    f = assets / "sources.json"
    data = json.loads(f.read_text()) if f.exists() else {}
    data[fname] = {"url": url, "kind": kind, "fetched": dt.datetime.now().isoformat(timespec="seconds")}
    f.write_text(json.dumps(data, indent=2))
    print(f"FETCHED ASSETS/{fname} <- {url}")


def free_name(assets, base, ext):
    p = assets / f"{base}{ext}"
    k = 2
    while p.exists():
        p = assets / f"{base}-{k}{ext}"
        k += 1
    return p


# ---------- page screenshots ----------

def page(project, url, name, width, height, scale, dark, wait):
    if not re.match(r"https?://", url):
        url = "https://" + url
    assets = common.sub(project, "ASSETS")
    assets.mkdir(exist_ok=True)
    u = urllib.parse.urlparse(url)
    base = name or slugify(u.netloc.replace("www.", "") + u.path)[:60]
    out = free_name(assets, base, ".png")
    args = [f"--window-size={width},{height}", f"--force-device-scale-factor={scale}",
            f"--virtual-time-budget={int(wait * 1000)}", f"--user-agent={UA}", f"--screenshot={out}"]
    if dark:
        args += ["--force-dark-mode", "--blink-settings=preferredColorScheme=0"]
    chrome(args + [url])
    if not out.exists() or out.stat().st_size < 2000:
        raise SystemExit(f"FETCH_FAILED: no screenshot of {url}")
    record(assets, out.name, url, "page")
    print(f"SHOT={out}")


# ---------- logos ----------

class Icons(html.parser.HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "link" and a.get("href"):
            rel = (a.get("rel") or "").lower()
            if "icon" in rel or "manifest" in rel or "mask-icon" in rel:
                self.links.append((rel, a["href"], a.get("sizes") or "", (a.get("type") or "").lower()))


def svg_to_png(svg_path, png_path, size=1024):
    with tempfile.TemporaryDirectory() as d:
        page_ = Path(d) / "logo.html"
        shutil.copy(svg_path, Path(d) / "logo.svg")
        page_.write_text(f"<html><body style='margin:0;background:transparent'>"
                         f"<img src='logo.svg' style='width:{size}px;height:{size}px;object-fit:contain;display:block'></body></html>")
        chrome([f"--window-size={size},{size}", "--force-device-scale-factor=1", "--default-background-color=00000000",
                f"--screenshot={png_path}", page_.as_uri()])


def raster_to_png(src, png_path):
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(src), "-frames:v", "1",
                    "-pix_fmt", "rgba", str(png_path)], check=True)


def simple_icon(brand, color):
    slug = re.sub(r"[^a-z0-9]", "", brand.lower().replace("+", "plus").replace(".", "dot")
                  .replace("&", "and")).removesuffix("dotcom").removesuffix("dotio").removesuffix("dotai")
    url = f"https://cdn.simpleicons.org/{slug}" + (f"/{color.lstrip('#')}" if color else "")
    try:
        data, ctype, _ = get(url, 500_000)
    except Exception:
        return None
    if b"<svg" not in data[:400]:
        return None
    return data, url


def site_icon(domain):
    if not re.match(r"https?://", domain):
        domain = "https://" + domain
    try:
        data, _, final = get(domain, 3_000_000)
    except Exception:
        return None
    p = Icons()
    p.feed(data.decode("utf-8", "replace"))
    cands = []  # (score, url)
    for rel, href, sizes, typ in p.links:
        url = urllib.parse.urljoin(final, href)
        if "manifest" in rel:
            try:
                m = json.loads(get(url, 500_000)[0])
                for ic in m.get("icons", []):
                    s = max([int(x) for x in re.findall(r"(\d+)x\d+", ic.get("sizes", ""))] or [0])
                    sv = "svg" in (ic.get("type", "") + ic.get("src", "")).lower()
                    cands.append((10_000 if sv else s, urllib.parse.urljoin(url, ic["src"])))
            except Exception:
                pass
            continue
        s = max([int(x) for x in re.findall(r"(\d+)x\d+", sizes)] or [0])
        if "svg" in typ or href.lower().split("?")[0].endswith(".svg"):
            s = 10_000 if "mask-icon" not in rel else 9_000
        elif "apple-touch-icon" in rel:
            s = max(s, 180)
        cands.append((s, url))
    cands.append((16, urllib.parse.urljoin(final, "/favicon.ico")))
    for s, url in sorted(cands, reverse=True):
        try:
            data, ctype, _ = get(url, 3_000_000)
        except Exception:
            continue
        is_svg = b"<svg" in data[:1000]
        if is_svg or len(data) > 200:
            return data, url, is_svg, s
    return None


def logo(project, brand, name, color):
    assets = common.sub(project, "ASSETS")
    assets.mkdir(exist_ok=True)
    is_domain = "." in brand and " " not in brand
    base = name or slugify(brand.split("//")[-1].split("/")[0].replace("www.", "").rsplit(".", 1)[0] if is_domain else brand) + "-logo"
    hit = simple_icon(brand.split("//")[-1].split("/")[0].rsplit(".", 1)[0] if is_domain else brand, color)
    if hit:
        data, url = hit
        svg = free_name(assets, base, ".svg")
        svg.write_bytes(data)
        png = svg.with_suffix(".png")
        svg_to_png(svg, png)
        record(assets, svg.name, url, "logo (Simple Icons brand mark)")
        record(assets, png.name, url, "logo (Simple Icons brand mark)")
        print(f"LOGO={png}")
        return
    if not is_domain:
        raise SystemExit(f"ASK_USER: no logo found for '{brand}' in Simple Icons. Give the brand's domain "
                         f"(fetch_asset.py logo <project> brand.com) or drop the logo into ASSETS.")
    hit = site_icon(brand)
    if not hit:
        raise SystemExit(f"ASK_USER: couldn't find a logo on {brand}. Ask the user for one (official press kit PNG/SVG).")
    data, url, is_svg, size = hit
    png = free_name(assets, base, ".png")
    with tempfile.TemporaryDirectory() as d:
        if is_svg:
            svg = png.with_suffix(".svg")
            svg.write_bytes(data)
            svg_to_png(svg, png)
            record(assets, svg.name, url, "logo (site icon)")
        else:
            src = Path(d) / ("icon" + (Path(urllib.parse.urlparse(url).path).suffix or ".png"))
            src.write_bytes(data)
            raster_to_png(src, png)
    record(assets, png.name, url, "logo (site icon)")
    if not is_svg and size < 180:
        print(f"WARN: only a {size or 'small'} px icon was found; it will look soft on screen. Ask the user for a proper logo file.")
    print(f"LOGO={png}")


def main():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    a = sp.add_parser("page")
    a.add_argument("project")
    a.add_argument("url")
    a.add_argument("--name")
    a.add_argument("--width", type=int, default=1080)
    a.add_argument("--height", type=int, default=1350)
    a.add_argument("--scale", type=float, default=2)
    a.add_argument("--dark", action="store_true")
    a.add_argument("--wait", type=float, default=6)
    b = sp.add_parser("logo")
    b.add_argument("project")
    b.add_argument("brand")
    b.add_argument("--name")
    b.add_argument("--color")
    o = ap.parse_args()
    project = Path(o.project).expanduser().resolve()
    if o.cmd == "page":
        page(project, o.url, o.name, o.width, o.height, o.scale, o.dark, o.wait)
    else:
        logo(project, o.brand, o.name, o.color)


if __name__ == "__main__":
    main()
