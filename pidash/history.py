"""Live history in memory (last 30 min) and one-minute averages in SQLite (7 days).

Writes happen once a minute, in one transaction, to keep wear on the USB drive low."""

import json
import sqlite3
import time
from collections import defaultdict, deque
from pathlib import Path

HOST_KEYS = ("cpu", "mem", "temp", "disk", "rx", "tx")
RANGES = {"30m": 30 * 60, "6h": 6 * 3600, "24h": 24 * 3600, "7d": 7 * 86400}
KEEP_S = 7 * 86400
SCHEMA = """
CREATE TABLE IF NOT EXISTS host_min (ts INTEGER PRIMARY KEY, cpu REAL, mem REAL, temp REAL, disk REAL, rx REAL, tx REAL);
CREATE TABLE IF NOT EXISTS ct_min (ts INTEGER, name TEXT, cpu REAL, mem REAL, PRIMARY KEY (ts, name));
CREATE TABLE IF NOT EXISTS checks (ts INTEGER, name TEXT, ok INTEGER, ms REAL);
CREATE INDEX IF NOT EXISTS checks_name_ts ON checks (name, ts);
CREATE TABLE IF NOT EXISTS events (ts INTEGER, level TEXT, kind TEXT, msg TEXT);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


def host_point(sample: dict) -> dict:
    return {
        "cpu": sample["cpu"],
        "mem": sample["mem"]["pct"],
        "temp": sample["temp"],
        "disk": sample["disk"]["pct"],
        "rx": sample["net_rx"],
        "tx": sample["net_tx"],
    }


def downsample(points: list[tuple[int, float]], max_points: int = 360) -> list[list]:
    if len(points) <= max_points:
        return [[t, v] for t, v in points]
    step = len(points) / max_points
    out = []
    for i in range(max_points):
        chunk = [v for _, v in points[int(i * step) : int((i + 1) * step)] if v is not None]
        t = points[int(i * step)][0]
        out.append([t, round(sum(chunk) / len(chunk), 2) if chunk else None])
    return out


class History:
    def __init__(
        self, db_path: Path, live_s: int = 1800, host_every: float = 2.0, ct_every: float = 5.0
    ):
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(db_path, check_same_thread=False)
        self.db.executescript(SCHEMA)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.host_live: deque = deque(maxlen=int(live_s / host_every))
        self.ct_live: dict[str, deque] = defaultdict(lambda: deque(maxlen=int(live_s / ct_every)))
        self.checks_live: dict[str, deque] = defaultdict(lambda: deque(maxlen=60))
        self._host_acc: list[dict] = []
        self._ct_acc: dict[str, list[tuple[float, int]]] = defaultdict(list)
        self._checks_pending: list[tuple] = []
        self._events_pending: list[tuple] = []
        self._uptime_cache: dict[str, dict] = {}

    # ---------------------------------------------------------------- feed
    def add_host(self, sample: dict) -> None:
        p = host_point(sample)
        self.host_live.append((sample["ts"], p))
        self._host_acc.append(p)

    def add_containers(self, ts: int, containers: list[dict]) -> None:
        for c in containers:
            if c["state"] == "running":
                self.ct_live[c["name"]].append((ts, c["cpu"], c["mem"]))
                self._ct_acc[c["name"]].append((c["cpu"], c["mem"]))

    def add_check(self, result: dict) -> None:
        self.checks_live[result["name"]].append(result)
        self._checks_pending.append((result["ts"], result["name"], int(result["ok"]), result["ms"]))

    def add_event(self, ts: int, level: str, kind: str, msg: str) -> None:
        self._events_pending.append((ts, level, kind, msg))

    # ---------------------------------------------------------------- minute flush
    def flush(self, now: float | None = None) -> None:
        now = now or time.time()
        minute = int(now // 60 * 60 * 1000)
        with self.db:
            if self._host_acc:
                avg = {}
                for k in HOST_KEYS:
                    vals = [p[k] for p in self._host_acc if p[k] is not None]
                    avg[k] = round(sum(vals) / len(vals), 2) if vals else None
                self.db.execute(
                    "INSERT OR REPLACE INTO host_min VALUES (?,?,?,?,?,?,?)",
                    (minute, *(avg[k] for k in HOST_KEYS)),
                )
            for name, vals in self._ct_acc.items():
                if vals:
                    self.db.execute(
                        "INSERT OR REPLACE INTO ct_min VALUES (?,?,?,?)",
                        (
                            minute,
                            name,
                            round(sum(v[0] for v in vals) / len(vals), 2),
                            int(sum(v[1] for v in vals) / len(vals)),
                        ),
                    )
            self.db.executemany("INSERT INTO checks VALUES (?,?,?,?)", self._checks_pending)
            self.db.executemany("INSERT INTO events VALUES (?,?,?,?)", self._events_pending)
            cutoff = int((now - KEEP_S) * 1000)
            for table in ("host_min", "ct_min", "checks", "events"):
                self.db.execute(f"DELETE FROM {table} WHERE ts < ?", (cutoff,))  # noqa: S608
        self._host_acc, self._checks_pending, self._events_pending = [], [], []
        self._ct_acc = defaultdict(list)
        self._uptime_cache = {}

    # ---------------------------------------------------------------- read
    def host_series(self, key: str, rng: str, now: float | None = None) -> list[list]:
        if key not in HOST_KEYS or rng not in RANGES:
            raise ValueError("bad key or range")
        now = now or time.time()
        if rng == "30m":
            return [[t, p[key]] for t, p in self.host_live]
        since = int((now - RANGES[rng]) * 1000)
        # key is one of HOST_KEYS (checked above), never user text
        query = f"SELECT ts, {key} FROM host_min WHERE ts >= ? ORDER BY ts"  # noqa: S608
        rows = self.db.execute(query, (since,))
        return downsample(rows.fetchall())

    def container_series(self, name: str, rng: str, now: float | None = None) -> dict:
        now = now or time.time()
        if rng == "30m":
            live = list(self.ct_live.get(name, []))
            return {"cpu": [[t, c] for t, c, _ in live], "mem": [[t, m] for t, _, m in live]}
        since = int((now - RANGES.get(rng, 86400)) * 1000)
        rows = self.db.execute(
            "SELECT ts, cpu, mem FROM ct_min WHERE name = ? AND ts >= ? ORDER BY ts", (name, since)
        ).fetchall()
        return {
            "cpu": downsample([(t, c) for t, c, _ in rows]),
            "mem": downsample([(t, m) for t, _, m in rows]),
        }

    def uptime(self, name: str, now: float | None = None) -> dict:
        if name in self._uptime_cache:
            return self._uptime_cache[name]
        now = now or time.time()
        out = {}
        for label, secs in (("24h", 86400), ("7d", 7 * 86400)):
            since = int((now - secs) * 1000)
            ok, total = self.db.execute(
                "SELECT COALESCE(SUM(ok),0), COUNT(*) FROM checks WHERE name=? AND ts>=?",
                (name, since),
            ).fetchone()
            pend = [r for r in self._checks_pending if r[1] == name and r[0] >= since]
            ok, total = ok + sum(r[2] for r in pend), total + len(pend)
            out[label] = round(100 * ok / total, 2) if total else None
        self._uptime_cache[name] = out
        return out

    def events(self, limit: int = 100) -> list[dict]:
        rows = self.db.execute(
            "SELECT ts, level, kind, msg FROM events ORDER BY ts DESC LIMIT ?", (limit,)
        ).fetchall()
        pend = sorted(self._events_pending, reverse=True)
        merged = sorted(pend + rows, key=lambda r: -r[0])[:limit]
        return [{"ts": t, "level": lv, "kind": k, "msg": m} for t, lv, k, m in merged]

    # ---------------------------------------------------------------- settings
    def get_setting(self, key: str, default):
        row = self.db.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def set_setting(self, key: str, value) -> None:
        with self.db:
            self.db.execute(
                "INSERT INTO settings VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, json.dumps(value)),
            )
