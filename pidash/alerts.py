"""Alert rules in the spirit of Beszel: thresholds with a hold time, fire once, resolve once."""

import copy
import logging

import httpx

log = logging.getLogger("pidash.alerts")

DEFAULT_RULES = {
    "temp_high": {
        "enabled": True,
        "threshold": 75,
        "for_s": 120,
        "label": "CPU temperature",
        "unit": "°C",
    },
    "cpu_high": {"enabled": True, "threshold": 90, "for_s": 300, "label": "CPU usage", "unit": "%"},
    "mem_high": {
        "enabled": True,
        "threshold": 90,
        "for_s": 300,
        "label": "Memory usage",
        "unit": "%",
    },
    "disk_high": {"enabled": True, "threshold": 85, "for_s": 0, "label": "Disk usage", "unit": "%"},
    "service_down": {
        "enabled": True,
        "threshold": 2,
        "for_s": 0,
        "label": "Service down",
        "unit": "failed checks",
    },
    "container_down": {
        "enabled": True,
        "threshold": 0,
        "for_s": 30,
        "label": "Container stopped",
        "unit": "",
    },
    "throttle": {
        "enabled": True,
        "threshold": 0,
        "for_s": 0,
        "label": "Throttling or under-voltage",
        "unit": "",
    },
}
LIMITS = {"threshold": (0, 1000), "for_s": (0, 3600)}


def merge_rules(saved: dict | None) -> dict:
    rules = copy.deepcopy(DEFAULT_RULES)
    for key, val in (saved or {}).items():
        if key in rules and isinstance(val, dict):
            for field in ("enabled", "threshold", "for_s"):
                if field in val:
                    rules[key][field] = val[field]
    return rules


def validate_rules(update: dict) -> dict:
    """Only known rules and fields, sane numbers. Raises ValueError otherwise."""
    clean = {}
    for key, val in update.items():
        if key not in DEFAULT_RULES or not isinstance(val, dict):
            raise ValueError(f"unknown rule {key}")
        item = {}
        if "enabled" in val:
            if not isinstance(val["enabled"], bool):
                raise ValueError("enabled must be true or false")
            item["enabled"] = val["enabled"]
        for field in ("threshold", "for_s"):
            if field in val:
                v = val[field]
                lo, hi = LIMITS[field]
                if not isinstance(v, int | float) or isinstance(v, bool) or not lo <= v <= hi:
                    raise ValueError(f"{field} must be a number from {lo} to {hi}")
                item[field] = v
        clean[key] = item
    return clean


def conditions(snap: dict, rules: dict, seen_running: set[str]) -> dict[str, str]:
    """Everything that is wrong right now: {key: message}."""
    out: dict[str, str] = {}
    h = snap.get("host") or {}
    on = {k: r["enabled"] for k, r in rules.items()}
    t = h.get("temp")
    if on["temp_high"] and t is not None and t >= rules["temp_high"]["threshold"]:
        out["temp_high"] = f"CPU temperature {t:.1f}°C (limit {rules['temp_high']['threshold']}°C)"
    if on["cpu_high"] and h.get("cpu", 0) >= rules["cpu_high"]["threshold"]:
        out["cpu_high"] = f"CPU at {h['cpu']:.0f}%"
    mem = (h.get("mem") or {}).get("pct", 0)
    if on["mem_high"] and mem >= rules["mem_high"]["threshold"]:
        out["mem_high"] = f"Memory at {mem:.0f}%"
    disk = (h.get("disk") or {}).get("pct", 0)
    if on["disk_high"] and disk >= rules["disk_high"]["threshold"]:
        out["disk_high"] = f"Disk at {disk:.0f}%"
    th = h.get("throttle")
    if on["throttle"] and th and not th.get("ok", True):
        out["throttle"] = "Pi reports: " + ", ".join(a for a in th["active"] if "now" in a)
    if on["service_down"]:
        need = max(1, int(rules["service_down"]["threshold"]))
        for s in snap.get("services") or []:
            recent = s.get("recent") or []
            if len(recent) >= need and not any(recent[-need:]):
                out[f"service_down:{s['name']}"] = f"{s['name']} is down ({s.get('detail', '')})"
    if on["container_down"]:
        for c in snap.get("containers") or []:
            if c["name"] in seen_running and (
                c["state"] != "running" or c.get("health") == "unhealthy"
            ):
                out[f"container_down:{c['name']}"] = (
                    f"Container {c['name']} is {c.get('health') or c['state']}"
                )
    return out


class Alerts:
    def __init__(self, rules: dict):
        self.rules = rules
        self.pending: dict[str, int] = {}
        self.active: dict[str, dict] = {}
        self.seen_running: set[str] = set()

    def evaluate(self, snap: dict, now_ms: int) -> list[dict]:
        """Returns events: {'type': 'fired'|'resolved', 'key', 'msg', 'ts'}."""
        for c in snap.get("containers") or []:
            if c["state"] == "running":
                self.seen_running.add(c["name"])
        now_bad = conditions(snap, self.rules, self.seen_running)
        events = []
        for key, msg in now_bad.items():
            rule = self.rules[key.split(":")[0]]
            since = self.pending.setdefault(key, now_ms)
            if key not in self.active and now_ms - since >= rule["for_s"] * 1000:
                self.active[key] = {"key": key, "msg": msg, "since": since, "label": rule["label"]}
                events.append({"type": "fired", "key": key, "msg": msg, "ts": now_ms})
            elif key in self.active:
                self.active[key]["msg"] = msg
        for key in list(self.pending):
            if key not in now_bad:
                self.pending.pop(key)
                if key in self.active:
                    gone = self.active.pop(key)
                    events.append(
                        {
                            "type": "resolved",
                            "key": key,
                            "msg": f"Resolved: {gone['msg']}",
                            "ts": now_ms,
                        }
                    )
        return events


async def notify_telegram(
    token: str, chat_id: str, text: str, client: httpx.AsyncClient | None = None
) -> bool:
    """Optional. Errors are logged without the URL, which contains the token."""
    if not (token and chat_id):
        return False
    own = client is None
    client = client or httpx.AsyncClient(timeout=10)
    try:
        r = await client.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            data={"chat_id": chat_id, "text": text},
        )
        return r.status_code == 200
    except httpx.HTTPError as e:
        log.warning("telegram notify failed: %s", type(e).__name__)
        return False
    finally:
        if own:
            await client.aclose()
