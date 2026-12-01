"""Read-only Docker Engine API client, through the socket proxy (GET requests only)."""

import asyncio
import re
import struct
from datetime import datetime

import httpx

NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")


class DockerError(Exception):
    pass


def cpu_percent(cur: dict, prev: dict | None) -> float:
    """Same formula as `docker stats`, from two samples of /containers/{id}/stats."""
    if not prev:
        return 0.0
    try:
        cpu_delta = (
            cur["cpu_stats"]["cpu_usage"]["total_usage"]
            - prev["cpu_stats"]["cpu_usage"]["total_usage"]
        )
        sys_delta = cur["cpu_stats"]["system_cpu_usage"] - prev["cpu_stats"]["system_cpu_usage"]
        cpus = cur["cpu_stats"].get("online_cpus") or len(
            cur["cpu_stats"]["cpu_usage"].get("percpu_usage") or [1]
        )
    except (KeyError, TypeError):
        return 0.0
    if cpu_delta <= 0 or sys_delta <= 0:
        return 0.0
    return round(cpu_delta / sys_delta * cpus * 100, 2)


def memory_bytes(stats: dict) -> tuple[int, int]:
    """(used, limit). Like `docker stats`: usage minus the page cache that can be dropped."""
    m = stats.get("memory_stats") or {}
    usage = m.get("usage") or 0
    s = m.get("stats") or {}
    cache = s.get("inactive_file", s.get("total_inactive_file", 0)) or 0
    return max(0, usage - cache), m.get("limit") or 0


def net_bytes(stats: dict) -> tuple[int, int]:
    nets = stats.get("networks") or {}
    return (
        sum(n.get("rx_bytes", 0) for n in nets.values()),
        sum(n.get("tx_bytes", 0) for n in nets.values()),
    )


def block_bytes(stats: dict) -> tuple[int, int]:
    entries = (stats.get("blkio_stats") or {}).get("io_service_bytes_recursive") or []
    read = sum(e.get("value", 0) for e in entries if str(e.get("op", "")).lower() == "read")
    write = sum(e.get("value", 0) for e in entries if str(e.get("op", "")).lower() == "write")
    return read, write


def demux_logs(raw: bytes) -> list[tuple[str, str]]:
    """Split Docker's multiplexed log stream into (stream, line). Falls back to plain text (TTY)."""
    out: list[tuple[str, str]] = []
    i = 0
    if len(raw) >= 8 and raw[0] in (0, 1, 2) and raw[1:4] == b"\x00\x00\x00":
        while i + 8 <= len(raw):
            kind = raw[i]
            (size,) = struct.unpack(">I", raw[i + 4 : i + 8])
            chunk = raw[i + 8 : i + 8 + size]
            i += 8 + size
            name = "stderr" if kind == 2 else "stdout"
            for line in chunk.decode("utf-8", "replace").splitlines():
                out.append((name, line))
        return out
    return [("stdout", line) for line in raw.decode("utf-8", "replace").splitlines()]


def exit_code(status: str) -> int | None:
    """'Exited (137) 2 hours ago' -> 137. None while running."""
    m = re.match(r"Exited \((-?\d+)\)", status or "")
    return int(m.group(1)) if m else None


def split_timestamp(line: str) -> tuple[int | None, str]:
    """'2026-12-01T10:00:00.123456789Z message' -> (epoch ms, 'message')."""
    stamp, _, rest = line.partition(" ")
    if len(stamp) >= 20 and stamp[4] == "-" and stamp[10] == "T":
        try:
            base = stamp[:19]
            dt = datetime.fromisoformat(base + "+00:00")
            return int(dt.timestamp() * 1000), rest
        except ValueError:
            pass
    return None, line


class DockerClient:
    def __init__(self, base_url: str, client: httpx.AsyncClient | None = None):
        self.client = client or httpx.AsyncClient(base_url=base_url, timeout=8)
        self._prev: dict[str, dict] = {}
        self._io_prev: dict[str, tuple[float, int, int, int, int]] = {}

    async def _get(self, path: str, **params) -> httpx.Response:
        try:
            r = await self.client.get(path, params=params)
        except httpx.HTTPError as e:
            raise DockerError(f"Docker API unreachable ({type(e).__name__})") from None
        if r.status_code >= 400:
            raise DockerError(f"Docker API {r.status_code} for {path.split('?')[0]}")
        return r

    async def info(self) -> dict:
        d = (await self._get("/info")).json()
        return {
            k: d.get(k)
            for k in (
                "ServerVersion",
                "Containers",
                "ContainersRunning",
                "ContainersStopped",
                "Images",
                "OperatingSystem",
            )
        }

    async def containers(self, now: float) -> list[dict]:
        listing = (await self._get("/containers/json", all="1")).json()
        running = [c for c in listing if c.get("State") == "running"]
        stats = await asyncio.gather(
            *(self._stats(c["Id"]) for c in running), return_exceptions=True
        )
        by_id = {c["Id"]: s for c, s in zip(running, stats, strict=True) if isinstance(s, dict)}
        out = []
        for c in listing:
            cid = c["Id"]
            name = (c.get("Names") or ["/?"])[0].lstrip("/")
            status = c.get("Status", "")
            health = (
                "unhealthy"
                if "(unhealthy)" in status
                else "healthy"
                if "(healthy)" in status
                else "starting"
                if "health: starting" in status
                else None
            )
            item = {
                "id": cid[:12],
                "name": name,
                "image": c.get("Image", ""),
                "state": c.get("State"),
                "status": status,
                "health": health,
                "created": c.get("Created", 0) * 1000,
                "ports": sorted(
                    {
                        f"{p.get('PublicPort') or p.get('PrivatePort')}/{p.get('Type')}"
                        for p in c.get("Ports") or []
                    }
                ),
                "project": (c.get("Labels") or {}).get("com.docker.compose.project", ""),
                # Only our own pidash.* labels are kept: other labels are none of our business.
                "labels": {
                    k: str(v)[:300]
                    for k, v in (c.get("Labels") or {}).items()
                    if k.startswith("pidash.")
                },
                "exit_code": exit_code(status),
                "cpu": 0.0,
                "mem": 0,
                "mem_limit": 0,
                "net_rx": 0.0,
                "net_tx": 0.0,
                "blk_r": 0.0,
                "blk_w": 0.0,
            }
            s = by_id.get(cid)
            if s:
                item["cpu"] = cpu_percent(s, self._prev.get(cid))
                item["mem"], item["mem_limit"] = memory_bytes(s)
                rx, tx = net_bytes(s)
                br, bw = block_bytes(s)
                prev = self._io_prev.get(cid)
                if prev:
                    dt = max(0.5, now - prev[0])
                    item["net_rx"] = max(0, (rx - prev[1]) / dt)
                    item["net_tx"] = max(0, (tx - prev[2]) / dt)
                    item["blk_r"] = max(0, (br - prev[3]) / dt)
                    item["blk_w"] = max(0, (bw - prev[4]) / dt)
                self._prev[cid] = s
                self._io_prev[cid] = (now, rx, tx, br, bw)
            out.append(item)
        return out

    async def _stats(self, cid: str) -> dict:
        return (
            await self._get(f"/containers/{cid}/stats", stream="false", **{"one-shot": "true"})
        ).json()

    async def inspect(self, name: str) -> dict:
        if not NAME_RE.match(name):
            raise DockerError("Bad container name")
        d = (await self._get(f"/containers/{name}/json")).json()
        st, cfg, hc = d.get("State") or {}, d.get("Config") or {}, d.get("HostConfig") or {}
        health = st.get("Health") or {}
        return {  # Environment variables are never returned: they often hold secrets.
            "name": d.get("Name", "").lstrip("/"),
            "image": cfg.get("Image", ""),
            "created": d.get("Created", ""),
            "started": st.get("StartedAt", ""),
            "state": st.get("Status"),
            "exit_code": st.get("ExitCode"),
            "restarts": d.get("RestartCount", 0),
            "restart_policy": (hc.get("RestartPolicy") or {}).get("Name", ""),
            "health": health.get("Status"),
            "health_log": [h.get("Output", "")[:200] for h in (health.get("Log") or [])[-3:]],
            "network_mode": hc.get("NetworkMode", ""),
            "read_only": bool(hc.get("ReadonlyRootfs")),
            "mem_limit": hc.get("Memory") or 0,
            "cpu_limit": (hc.get("NanoCpus") or 0) / 1e9,
            "user": cfg.get("User", "") or "root",
            "mounts": [
                {
                    "src": m.get("Source", ""),
                    "dst": m.get("Destination", ""),
                    "rw": m.get("RW", False),
                }
                for m in d.get("Mounts") or []
            ],
            "ports": [f"{k}" for k in (cfg.get("ExposedPorts") or {})],
            "labels": {
                k: str(v)[:300]
                for k, v in (cfg.get("Labels") or {}).items()
                if k.startswith("pidash.")
            },
        }

    async def logs(self, name: str, tail: int = 200, since: int = 0) -> list[dict]:
        if not NAME_RE.match(name):
            raise DockerError("Bad container name")
        params = {
            "stdout": "1",
            "stderr": "1",
            "timestamps": "1",
            "tail": str(max(1, min(tail, 1000))),
        }
        if since:
            params["since"] = str(since)
        raw = (await self._get(f"/containers/{name}/logs", **params)).content
        out = []
        for stream, line in demux_logs(raw)[-tail:]:
            ts, text = split_timestamp(line)
            out.append({"ts": ts, "stream": stream, "line": text[:2000]})
        return out

    async def close(self) -> None:
        await self.client.aclose()
