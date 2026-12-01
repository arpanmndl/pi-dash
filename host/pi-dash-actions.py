#!/usr/bin/env python3
"""pi-dash action helper. Runs as root on the Pi, started by systemd (pi-dash-actions.path) whenever the
dashboard drops a request file. It does only two things, after strict checks:

  reboot            -> systemctl reboot (at most once every 10 minutes)
  restart <name>    -> docker restart <name> (only names listed in /etc/pi-dash/actions.conf)

Standard library only. Every request is logged to the journal and answered in the results folder."""

from __future__ import annotations

import json
import os
import re
import stat
import subprocess
import sys
import time
from pathlib import Path

BASE = Path(os.environ.get("PIDASH_ACTIONS_DIR", "/var/lib/pi-dash"))
REQUESTS = BASE / "requests"
RESULTS = BASE / "results"
STAMP = BASE / "last-reboot"
CONF = Path(os.environ.get("PIDASH_ACTIONS_CONF", "/etc/pi-dash/actions.conf"))
DASH_UID = int(os.environ.get("PIDASH_UID", "10002"))
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
ID_RE = re.compile(r"^[0-9a-f]{32}$")
MAX_BYTES = 1024
REBOOT_GAP_S = 600
MAX_AGE_S = 120


def log(msg: str) -> None:
    print(f"pi-dash-actions: {msg}", flush=True)


def load_conf(path: Path = CONF) -> dict:
    conf = {"allow_reboot": True, "restartable": set()}
    try:
        for line in path.read_text().splitlines():
            line = line.split("#", 1)[0].strip()
            if not line or "=" not in line:
                continue
            key, val = (x.strip() for x in line.split("=", 1))
            if key == "allow_reboot":
                conf["allow_reboot"] = val.lower() in ("1", "yes", "true", "on")
            elif key == "restartable":
                conf["restartable"] = {
                    n for n in (x.strip() for x in val.split(",")) if NAME_RE.match(n)
                }
    except OSError:
        log(f"no config at {path}: reboot allowed, no restarts")
    return conf


def read_request(path: Path, dash_uid: int | None = None) -> dict:
    """Open without following links, check owner, type and size, then parse. Raises ValueError."""
    if dash_uid is None:
        dash_uid = DASH_UID  # read at call time, so a changed DASH_UID is always honoured
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_NONBLOCK", 0))
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise ValueError("not a regular file")
        if st.st_uid not in (dash_uid, 0):
            raise ValueError(f"wrong owner uid {st.st_uid}")
        if st.st_size > MAX_BYTES:
            raise ValueError("too large")
        raw = os.read(fd, MAX_BYTES + 1)
    finally:
        os.close(fd)
    data = json.loads(raw.decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("not an object")
    return data


def validate(req: dict, conf: dict, now: float, file_id: str) -> tuple[str, str]:
    """Returns (action, target) or raises ValueError with the reason."""
    if req.get("id") != file_id or not ID_RE.match(file_id):
        raise ValueError("id does not match the file name")
    ts = req.get("ts")
    if not isinstance(ts, int) or abs(now - ts) > MAX_AGE_S:
        raise ValueError("request too old or from the future")
    action, target = req.get("action"), req.get("target", "")
    if action == "reboot":
        if not conf["allow_reboot"]:
            raise ValueError("reboot is switched off in actions.conf")
        return "reboot", ""
    if action == "restart":
        if not isinstance(target, str) or not NAME_RE.match(target):
            raise ValueError("bad container name")
        if target not in conf["restartable"]:
            raise ValueError(f"{target} is not in restartable= in actions.conf")
        return "restart", target
    raise ValueError("unknown action")


def write_result(rid: str, status: str, message: str) -> None:
    RESULTS.mkdir(parents=True, exist_ok=True)
    tmp = RESULTS / f".{rid}.tmp"
    tmp.write_text(
        json.dumps({"id": rid, "status": status, "message": message, "ts": int(time.time())})
    )
    os.chmod(tmp, 0o644)
    os.replace(tmp, RESULTS / f"{rid}.json")


def prune_results(keep_s: int = 86400) -> None:
    cutoff = time.time() - keep_s
    for f in RESULTS.glob("*.json"):
        try:
            if f.stat().st_mtime < cutoff:
                f.unlink()
        except OSError:
            pass


def run(action: str, target: str, runner=subprocess.run) -> tuple[bool, str]:
    if action == "reboot":
        last = float(STAMP.read_text()) if STAMP.exists() else 0.0
        if time.time() - last < REBOOT_GAP_S:
            return False, "a reboot already happened in the last 10 minutes"
        STAMP.write_text(str(time.time()))
        # Answer first, then reboot after a short delay, so the dashboard can show the result.
        runner(
            ["systemd-run", "--on-active=3", "--unit=pi-dash-reboot", "/bin/systemctl", "reboot"],
            check=True,
            capture_output=True,
            timeout=20,
        )
        return True, "rebooting in 3 seconds"
    r = runner(
        ["docker", "restart", "--time", "20", target], capture_output=True, text=True, timeout=90
    )
    if r.returncode != 0:
        return False, (r.stderr or "docker restart failed").strip()[:200]
    return True, f"{target} restarted"


def main() -> int:
    conf = load_conf()
    now = time.time()
    prune_results()
    for path in sorted(REQUESTS.glob("*.json")):
        rid = path.stem
        try:
            req = read_request(path)
            action, target = validate(req, conf, now, rid)
        except (ValueError, OSError, json.JSONDecodeError) as e:
            log(f"rejected {path.name}: {e}")
            if ID_RE.match(rid):
                write_result(rid, "rejected", str(e))
            path.unlink(missing_ok=True)
            continue
        path.unlink(missing_ok=True)  # remove first: a request never runs twice
        who = str(req.get("by", "?"))[:80]
        log(f"{action} {target} requested by {who}".strip())
        try:
            ok, msg = run(action, target)
        except (subprocess.SubprocessError, OSError) as e:
            ok, msg = False, f"{type(e).__name__}"
        write_result(rid, "done" if ok else "failed", msg)
        log(f"{action} {target}: {msg}".strip())
    return 0


if __name__ == "__main__":
    sys.exit(main())
