#!/usr/bin/env python3
"""Run one pipeline step with the retry rule: 2 automatic retries, 1 minute apart, then stop.

Usage: step.py "<project folder>" "<step name>" -- <command ...>

Exit code is the command's. On final failure prints STEP_FAILED with the error; stop the job there.
"""
import subprocess
import sys
import time
from pathlib import Path

RETRIES, WAIT = 2, 60


def main():
    if "--" not in sys.argv or sys.argv.index("--") < 3:
        sys.exit(__doc__)
    i = sys.argv.index("--")
    project, step, cmd = sys.argv[1], sys.argv[2], sys.argv[i + 1:]
    err = ""
    for attempt in range(RETRIES + 1):
        if attempt:
            print(f"[{step}] attempt {attempt} failed, retrying in {WAIT}s...", flush=True)
            time.sleep(WAIT)
        r = subprocess.run(cmd, capture_output=True, text=True)
        sys.stdout.write(r.stdout)
        if r.returncode == 0:
            return
        err = (r.stderr or r.stdout or f"exit {r.returncode}").strip()
        # A missing decision is not a transient failure: don't retry it, hand it back.
        if any(tag in err for tag in ("FORMAT_UNKNOWN", "NO_FOOTAGE", "MISSING_MODEL", "ASK_USER")):
            sys.stderr.write(err + "\n")
            sys.exit(r.returncode)
    print(f"STEP_FAILED: {step} failed {RETRIES + 1} times.\n{err[-2000:]}")
    sys.exit(1)


if __name__ == "__main__":
    main()
