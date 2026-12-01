"""Power and restart requests. The dashboard never runs them itself: it drops a small JSON file in a
shared folder, and a root helper on the host (host/pi-dash-actions.py) checks it and acts."""

import json
import os
import re
import time
import uuid
from pathlib import Path

NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
ID_RE = re.compile(r"^[0-9a-f]{32}$")
REBOOT_GAP_S = 600
RESTART_GAP_S = 30


class ActionError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def identity(headers) -> tuple[str, str]:
    """Login and display name, as set by Tailscale Serve (which strips copies sent by clients)."""
    return (
        headers.get("tailscale-user-login", "").strip().lower(),
        headers.get("tailscale-user-name", "").strip(),
    )


def can_act(login: str, allowed: tuple[str, ...]) -> bool:
    return bool(login) and login in allowed


def check_same_origin(headers) -> None:
    """Blocks cross-site requests: a custom header (forces a CORS preflight we never allow) and Origin = Host."""
    if headers.get("x-pi-dash") != "1":
        raise ActionError(403, "Missing request header")
    origin = headers.get("origin")
    if origin:
        host = origin.split("://", 1)[-1].rstrip("/")
        if host != headers.get("host", ""):
            raise ActionError(403, "Cross-site request blocked")


def parse_host_conf(text: str) -> dict:
    """Same rules as the root helper's load_conf (host/pi-dash-actions.py), read-only here."""
    conf = {"reboot": True, "restartable": []}
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if "=" not in line:
            continue
        key, val = (x.strip() for x in line.split("=", 1))
        if key == "allow_reboot":
            conf["reboot"] = val.lower() in ("1", "yes", "true", "on")
        elif key == "restartable":
            conf["restartable"] = sorted(
                {n for n in (x.strip() for x in val.split(",")) if NAME_RE.match(n)}
            )
    return conf


class HostConf:
    """What the helper on the Pi will accept, so the page can grey out what would be refused.
    The helper still decides: this copy only improves the buttons."""

    def __init__(self, path: Path, ttl: float = 10.0):
        self.path, self.ttl = path, ttl
        self._at, self._val = -1e9, None

    def get(self, now: float | None = None) -> dict | None:
        now = time.monotonic() if now is None else now
        if now - self._at > self.ttl:
            self._at = now
            try:
                self._val = parse_host_conf(self.path.read_text()[:4096])
            except OSError:
                self._val = None  # not installed yet, or not mounted: unknown, not "no"
        return self._val


class Actions:
    def __init__(self, requests_dir: Path, results_dir: Path, demo: bool = False):
        self.requests_dir = requests_dir
        self.results_dir = results_dir
        self.demo = demo
        self._last: dict[str, float] = {}
        self._demo_results: dict[str, tuple[float, dict]] = {}

    def request(
        self, action: str, target: str, login: str, confirm: str, settings, now: float | None = None
    ) -> str:
        now = now or time.time()
        if action == "reboot":
            if not settings.allow_reboot:
                raise ActionError(403, "Reboot is switched off on this Pi (ALLOW_REBOOT=0)")
            if confirm.strip().lower() != "reboot":
                raise ActionError(400, "Confirm the reboot first")
            target, gap = "", REBOOT_GAP_S
        elif action == "restart":
            if not settings.allow_restart:
                raise ActionError(403, "Container restarts are switched off (ALLOW_RESTART=0)")
            if not NAME_RE.match(target or ""):
                raise ActionError(400, "Bad container name")
            if confirm.strip() != target:
                raise ActionError(400, "Confirm the restart first")
            gap = RESTART_GAP_S
        else:
            raise ActionError(400, "Unknown action")
        key = f"{action}:{target}"
        if now - self._last.get(key, 0) < gap:
            raise ActionError(
                429,
                f"Please wait: one {action} every {gap // 60 or gap} {'min' if gap >= 60 else 's'}",
            )
        self._last[key] = now
        rid = uuid.uuid4().hex
        body = {"id": rid, "action": action, "target": target, "by": login, "ts": int(now)}
        if self.demo:
            self._demo_results[rid] = (
                now,
                {"id": rid, "status": "done", "message": f"Demo: {action} {target}".strip()},
            )
            return rid
        self.requests_dir.mkdir(parents=True, exist_ok=True)
        tmp = self.requests_dir / f".{rid}.tmp"
        tmp.write_text(json.dumps(body))
        os.replace(
            tmp, self.requests_dir / f"{rid}.json"
        )  # atomic: the helper never sees half a file
        return rid

    def result(self, rid: str, now: float | None = None) -> dict:
        if not ID_RE.match(rid):
            raise ActionError(400, "Bad id")
        if self.demo and rid in self._demo_results:
            t, res = self._demo_results[rid]
            return res if (now or time.time()) - t > 1.5 else {"id": rid, "status": "pending"}
        path = self.results_dir / f"{rid}.json"
        if path.exists():
            try:
                return json.loads(path.read_text())
            except (OSError, ValueError):
                return {"id": rid, "status": "error", "message": "Unreadable result"}
        if (self.requests_dir / f"{rid}.json").exists():
            return {"id": rid, "status": "pending"}
        return {"id": rid, "status": "unknown"}
