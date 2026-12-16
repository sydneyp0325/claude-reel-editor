#!/usr/bin/env python3
"""Sync separately recorded mic audio to the camera clips in RAW INPUTS.

Usage: sync.py "<project folder>"

Any audio file in RAW INPUTS (.wav .m4a .mp3 .aac .aif .aiff .flac .caf) is treated as an external mic.
Each one is matched to the camera clip whose own (scratch) audio it lines up with best, by cross-correlating
the two loudness envelopes. Works whichever device started first. Clock drift between the two recorders is
measured at the start and end of the clip and corrected if it is over 20 ms.

Writes DRAFTS/_work/synced/<clip>.wav (mic audio on the clip's timeline, same length as the clip) and
DRAFTS/_work/sync.json. transcribe.py and render.py then use that audio in place of the camera's.
transcribe.py runs this itself, so you rarely call it directly.

Exits ASK_USER when a match is weak (wrong file, camera audio off): it never guesses.
Never modifies RAW INPUTS. Pure Python plus ffmpeg, no extra packages.
"""
import array
import cmath
import json
import math
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import duration, has_audio, raw_audios, raw_videos, work  # noqa: E402

RATE = 200            # envelope samples per second (5 ms resolution, well under one frame)
MIN_SCORE = 0.30      # Pearson correlation of the envelopes at the chosen offset
MIN_RATIO = 1.25      # best peak vs the best peak more than 0.5 s away
DRIFT_FIX = 0.020     # seconds of start/end disagreement before drift is corrected


def envelope(path: Path):
    """Log loudness envelope at RATE Hz, with the slow level removed so speech onsets dominate."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", "8000",
                          "-af", "highpass=f=150,lowpass=f=4000", "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    a = array.array("f")
    a.frombytes(raw[: len(raw) // 4 * 4])
    blk = 8000 // RATE
    env = []
    for i in range(0, len(a) - blk + 1, blk):
        seg = a[i:i + blk]
        env.append(math.log(1e-5 + math.sqrt(sum(x * x for x in seg) / blk)))
    # subtract a 1 s moving average
    win, out, acc = RATE, [], 0.0
    for i, x in enumerate(env):
        acc += x
        if i >= win:
            acc -= env[i - win]
        out.append(x - acc / min(i + 1, win))
    m = sum(out) / max(1, len(out))
    sd = math.sqrt(sum((x - m) ** 2 for x in out) / max(1, len(out))) or 1.0
    return [(x - m) / sd for x in out]


def fft(x, inv=False):
    n = len(x)
    x = list(x)
    j = 0
    for i in range(1, n):
        bit = n >> 1
        while j & bit:
            j ^= bit
            bit >>= 1
        j |= bit
        if i < j:
            x[i], x[j] = x[j], x[i]
    size = 2
    sign = 1 if inv else -1
    while size <= n:
        w0 = cmath.exp(sign * 2j * math.pi / size)
        half = size // 2
        tw = [1 + 0j] * half
        for k in range(1, half):
            tw[k] = tw[k - 1] * w0
        for start in range(0, n, size):
            for k in range(half):
                u = x[start + k]
                v = x[start + k + half] * tw[k]
                x[start + k] = u + v
                x[start + k + half] = u - v
        size *= 2
    if inv:
        x = [c / n for c in x]
    return x


def pearson(v, m, lag, lo=0, hi=None):
    """Correlation of v[t] with m[t+lag] over their overlap (t in [lo, hi))."""
    hi = len(v) if hi is None else hi
    t0, t1 = max(lo, -lag), min(hi, len(m) - lag)
    if t1 - t0 < RATE:
        return -1.0
    a, b = v[t0:t1], m[t0 + lag:t1 + lag]
    ma, mb = sum(a) / len(a), sum(b) / len(b)
    num = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    den = math.sqrt(sum((x - ma) ** 2 for x in a) * sum((y - mb) ** 2 for y in b)) or 1.0
    return num / den


def best_offset(v, m):
    """Lag (in envelope samples) where mic m best matches camera v: mic time = camera time + lag/RATE.
    Returns (lag_seconds, score, ratio)."""
    n = 1
    while n < len(v) + len(m):
        n *= 2
    V = fft(v + [0.0] * (n - len(v)))
    M = fft(m + [0.0] * (n - len(m)))
    c = fft([a.conjugate() * b for a, b in zip(V, M)], inv=True)
    min_ov = min(len(v), len(m), max(RATE * 5, len(v) // 2))
    best = []
    for lag in range(-(len(v) - 1), len(m)):
        ov = min(len(v), len(m) - lag) - max(0, -lag)
        if ov < min_ov:
            continue
        best.append((c[lag % n].real / ov, lag))
    if not best:
        return None
    best.sort(reverse=True)
    top_val, top = best[0]
    side = next((val for val, lag in best if abs(lag - top) > RATE // 2), 0.0)
    ratio = top_val / side if side > 0 else 99.0
    # parabolic refinement around the peak
    y0, y1, y2 = (c[(top + d) % n].real for d in (-1, 0, 1))
    den = y0 - 2 * y1 + y2
    frac = 0.5 * (y0 - y2) / den if den else 0.0
    return (top + max(-0.5, min(0.5, frac))) / RATE, pearson(v, m, top), ratio


def local_offset(v, m, lag0, lo, hi, search=RATE // 2):
    best = max(range(lag0 - search, lag0 + search + 1), key=lambda L: pearson(v, m, L, lo, hi))
    return best / RATE, pearson(v, m, best, lo, hi)


def run(project: Path, quiet=False):
    """Sync every mic file in RAW INPUTS. Returns the sync map (may be empty)."""
    audios, vids = raw_audios(project), raw_videos(project)
    w = work(project)
    out_dir = w / "synced"
    sync_f = w / "sync.json"
    if not audios:
        if sync_f.exists():
            sync_f.unlink()
        return {}
    say = (lambda *a: None) if quiet else print
    no_cam = [v.name for v in vids if not has_audio(v)]
    if no_cam:
        sys.exit(f"ASK_USER: {', '.join(no_cam)} recorded no camera audio, so the mic file can't be synced to it "
                 "automatically. Re-record with camera audio on (any quality), or clap on camera at the start.")
    venv = {v: envelope(v) for v in vids}
    aenv = {a: envelope(a) for a in audios}
    cands = []
    for v in vids:
        for a in audios:
            r = best_offset(venv[v], aenv[a])
            if r:
                cands.append((r[1], r[2], r[0], v, a))
                say(f"  {v.name} x {a.name}: offset {r[0]:+.3f}s score {r[1]:.2f} ratio {r[2]:.2f}")
    cands.sort(key=lambda c: -c[0])
    used_v, used_a, result = set(), set(), {}
    for score, ratio, off, v, a in cands:
        if v in used_v or a in used_a or score < MIN_SCORE or ratio < MIN_RATIO:
            continue
        used_v.add(v)
        used_a.add(a)
        result[v] = (a, off, score, ratio)
    unmatched_a = [a.name for a in audios if a not in used_a]
    if unmatched_a:
        sys.exit(f"ASK_USER: couldn't line up {', '.join(unmatched_a)} with any clip in RAW INPUTS "
                 f"(needs score >= {MIN_SCORE} and a clear single peak). Is it the mic file for this footage?")

    out_dir.mkdir(exist_ok=True)
    smap = {}
    for v, (a, off, score, ratio) in result.items():
        ve, ae, lag = venv[v], aenv[a], round(off * RATE)
        dur = duration(v)
        span = min(len(ve), 30 * RATE)
        rate = 1.0
        if len(ve) > 3 * span // 2 + 2 * RATE:  # long enough to compare the start and the end
            o1, s1 = local_offset(ve, ae, lag, 0, span)
            o2, s2 = local_offset(ve, ae, lag, len(ve) - span, len(ve))
            if s1 >= MIN_SCORE and s2 >= MIN_SCORE and abs(o2 - o1) > DRIFT_FIX:
                t1, t2 = span / 2 / RATE, (len(ve) - span / 2) / RATE
                rate = 1 + (o2 - o1) / (t2 - t1)
                off = o1 - (rate - 1) * t1  # mic time = off + rate * camera time
        dst = out_dir / f"{v.stem}.wav"
        # mic time = off + rate * t. Start the mic at `off` (pad with silence if the camera started first).
        pre = ["-ss", f"{off:.4f}"] if off > 0 else []
        af = []
        if off < 0:
            af.append(f"adelay={-off * 1000:.1f}:all=1")
        if rate != 1.0:
            af.append(f"atempo={rate:.6f}")
        af.append("apad")
        subprocess.run(["ffmpeg", "-v", "error", "-y", *pre, "-i", str(a), "-vn", "-af", ",".join(af),
                        "-ar", "48000", "-c:a", "pcm_s24le", "-t", f"{dur:.3f}", str(dst)], check=True)
        smap[v.name] = {"audio": a.name, "offset": round(off, 4), "rate": round(rate, 7), "score": round(score, 3),
                        "ratio": round(ratio, 2), "file": str(dst.relative_to(w)),
                        "sig": [v.stat().st_size, a.stat().st_size]}
        drift = f", drift corrected x{rate:.6f}" if rate != 1.0 else ""
        lead = "mic started first" if off > 0 else "camera started first"
        say(f"SYNCED {v.name} <- {a.name}: {abs(off):.3f}s ({lead}), score {score:.2f}{drift}")
    sync_f.write_text(json.dumps(smap, indent=1))
    return smap


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    project = Path(sys.argv[1]).expanduser().resolve()
    if not raw_audios(project):
        print("No mic audio files in RAW INPUTS; using camera audio.")
        return
    run(project)


if __name__ == "__main__":
    main()
