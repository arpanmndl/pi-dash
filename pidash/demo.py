"""DEMO=1: believable fake containers and service checks, so the UI can be tried on any computer.
Host stats stay real (psutil); only the temperature is made up when the machine has no sensor."""

import math
import random
import time

PORTFOLIO_LABELS = {  # how a container added later brings its own check (see the guide, Part 8)
    "pidash.check": "http://127.0.0.1:8080/",
    "pidash.name": "Portfolio site",
    "pidash.interval": "60",
}
DEMO_CONTAINERS = [
    ("n8n", "n8nio/n8n", 3.0, 310, 0, "healthy", "n8n", {}),
    ("pihole", "pihole/pihole", 0.8, 88, 0, "healthy", "pihole", {}),
    ("alert-bot", "alert-bot:latest", 0.3, 61, 256, "healthy", "alert-bot", {}),
    ("portfolio", "nginx:alpine", 0.2, 53, 64, None, "portfolio", PORTFOLIO_LABELS),
    ("pi-dash", "pi-dash:latest", 1.2, 52, 256, "healthy", "pi-dash", {}),
    ("socket-proxy", "lscr.io/linuxserver/socket-proxy", 0.1, 14, 64, None, "pi-dash", {}),
]
MB = 1024 * 1024


class DemoDocker:
    def __init__(self):
        self.start = time.time()
        self.stopped = {"test-nginx"}

    async def info(self) -> dict:
        return {
            "ServerVersion": "demo",
            "Containers": 7,
            "ContainersRunning": 6,
            "ContainersStopped": 1,
            "Images": 8,
            "OperatingSystem": "demo",
        }

    async def containers(self, now: float) -> list[dict]:
        t = time.time() - self.start
        out = []
        for i, (name, image, cpu, mem, limit, health, project, labels) in enumerate(
            DEMO_CONTAINERS
        ):
            wave = 1 + 0.35 * math.sin(t / (9 + i * 3)) + random.uniform(-0.1, 0.1)
            spike = 6 if name == "n8n" and int(t) % 60 < 4 else 0
            out.append(
                {
                    "id": f"{i:012x}",
                    "name": name,
                    "image": image,
                    "state": "running",
                    "status": f"Up 12 days ({health})" if health else "Up 2 days",
                    "health": health,
                    "created": int((self.start - 86400 * (12 - i)) * 1000),
                    "ports": [],
                    "project": project,
                    "labels": labels,
                    "exit_code": None,
                    "cpu": round(max(0.02, cpu * wave + spike), 2),
                    "mem": int(mem * MB * (1 + 0.03 * math.sin(t / 40))),
                    "mem_limit": limit * MB,
                    "net_rx": abs(2000 * wave * (i + 1)),
                    "net_tx": abs(900 * wave * (i + 1)),
                    "blk_r": 0.0,
                    "blk_w": abs(1500 * wave) if name in ("n8n", "pihole") else 0.0,
                }
            )
        out.append(
            {
                "id": "0000000000ff",
                "name": "test-nginx",
                "image": "nginx:alpine",
                "state": "exited",
                "status": "Exited (0) 3 days ago",
                "health": None,
                "created": int((self.start - 300000) * 1000),
                "ports": [],
                "project": "",
                "labels": {},
                "exit_code": 0,
                "cpu": 0.0,
                "mem": 0,
                "mem_limit": 0,
                "net_rx": 0.0,
                "net_tx": 0.0,
                "blk_r": 0.0,
                "blk_w": 0.0,
            }
        )
        return out

    async def inspect(self, name: str) -> dict:
        row = next((c for c in DEMO_CONTAINERS if c[0] == name), None)
        if not row:
            return {
                "name": name,
                "image": "nginx:alpine",
                "created": "",
                "started": "",
                "state": "exited",
                "exit_code": 0,
                "restarts": 0,
                "restart_policy": "no",
                "health": None,
                "health_log": [],
                "network_mode": "bridge",
                "read_only": False,
                "mem_limit": 0,
                "cpu_limit": 0,
                "user": "root",
                "mounts": [],
                "ports": ["80/tcp"],
                "labels": {},
            }
        return {
            "name": name,
            "image": row[1],
            "created": "2026-11-19T10:00:00Z",
            "started": "2026-11-19T10:00:05Z",
            "state": "running",
            "exit_code": 0,
            "restarts": 0,
            "restart_policy": "unless-stopped",
            "health": row[5],
            "health_log": ["ok"] if row[5] else [],
            "network_mode": "bridge",
            "read_only": name in ("alert-bot", "pi-dash", "socket-proxy"),
            "mem_limit": row[4] * MB,
            "cpu_limit": 0.5 if row[4] else 0,
            "user": "10001" if name == "alert-bot" else "root",
            "mounts": [
                {"src": f"/docker/{project}/data", "dst": "/data", "rw": True}
                for project in [row[6]]
            ],
            "ports": [],
            "labels": row[7],
        }

    async def logs(self, name: str, tail: int = 200, since: int = 0) -> list[dict]:
        now = int(time.time() * 1000)
        lines = [
            ("stdout", "Application started"),
            ("stdout", "health: ok"),
            ("stdout", "check finished in 41 ms"),
            ("stderr", "warning: slow response from upstream (1.2 s), retrying"),
            ("stdout", "retry ok"),
            ("stdout", "scheduled job ran"),
            ("stdout", "cache refreshed"),
            ("stdout", "health: ok"),
        ]
        out = []
        n = min(tail, 60)
        for k in range(n):
            stream, text = lines[k % len(lines)]
            ts = now - (n - k) * 37_000
            if since and ts // 1000 < since:
                continue
            out.append({"ts": ts, "stream": stream, "line": f"[{name}] {text}"})
        return out

    async def close(self) -> None:
        pass


class DemoChecker:
    async def run(self, check: dict, containers: list[dict]) -> dict:
        ok = random.random() > 0.01
        base = {"http": 12, "tcp": 18, "dns": 3, "container": 0.2, "interface": 0.1}.get(
            check["type"], 5
        )
        if check.get("source") == "label":  # the demo's new site is slow on purpose: amber
            base = 900
        return {
            "name": check["name"],
            "type": check["type"],
            "ok": ok,
            "detail": ("HTTP 200" if check["type"] == "http" else "ok") if ok else "timeout",
            "ms": round(base * random.uniform(0.7, 1.6), 1),
            "ts": int(time.time() * 1000),
        }


def demo_temperature() -> float:
    return round(51 + 4 * math.sin(time.time() / 90) + random.uniform(-0.3, 0.3), 1)
