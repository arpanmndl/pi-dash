"""The engine: background loops that collect, check, alert and keep history. The web app only reads it."""

import asyncio
import contextlib
import json
import logging
import time

from . import host as hostmod
from .actions import Actions, HostConf
from .alerts import Alerts, merge_rules, notify_telegram
from .checks import Checker
from .config import Settings, checks_from_labels
from .demo import DemoChecker, DemoDocker, demo_temperature
from .docker_api import DockerClient, DockerError
from .history import History

log = logging.getLogger("pidash")
# With the page open: fresh numbers every 2 s. With nobody watching, the Pi gets a rest:
# host every 5 s and Docker every 15 s (still fast enough for every alert's hold time).
HOST_EVERY, IDLE_HOST_EVERY = 2.0, 5.0
DOCKER_EVERY, IDLE_DOCKER_EVERY = 5.0, 15.0
FLUSH_EVERY = 60.0
SLOW_MS = 1000  # a check that answers, but slower than this, shows amber
WATCH_GRACE_S = 15.0  # a page that polls instead of streaming counts as watching for this long


class Engine:
    def __init__(self, s: Settings, docker=None, checker=None):
        self.s = s
        self.host = hostmod.HostCollector()
        self.static = {**self.host.static(), "name": s.display_name}
        self.history = History(s.data_dir / "pidash.db")
        self.alerts = Alerts(merge_rules(self.history.get_setting("alerts", {})))
        self.notify = self.history.get_setting("notify", {"telegram": False})
        self.docker = docker or (DemoDocker() if s.demo else DockerClient(s.docker_url))
        self.checker = checker or (DemoChecker() if s.demo else Checker())
        self.actions = Actions(s.requests_dir, s.results_dir, demo=s.demo)
        self.host_conf = HostConf(s.actions_conf)
        self.viewers = 0
        self._last_poll = -1e9
        self._wake = asyncio.Event()
        self._snap_cache: tuple[int, str] | None = None
        self.latest: dict | None = None
        self.containers: list[dict] = []
        self.docker_status = {"ok": False, "error": "starting", "info": None}
        self.services: dict[str, dict] = {}
        self.procs: list[dict] = []
        self.tick = 0
        self._event = asyncio.Event()
        self._tasks: list[asyncio.Task] = []
        self._next_check: dict[str, float] = {}

    # ---------------------------------------------------------------- lifecycle
    def start(self) -> None:
        for coro in (
            self._host_loop(),
            self._docker_loop(),
            self._checks_loop(),
            self._flush_loop(),
        ):
            self._tasks.append(asyncio.create_task(coro))

    async def stop(self) -> None:
        for t in self._tasks:
            t.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        self.history.flush()
        await self.docker.close()

    # ---------------------------------------------------------------- loops
    def watching(self) -> bool:
        return self.viewers > 0 or time.monotonic() - self._last_poll < WATCH_GRACE_S

    def viewer_joined(self) -> None:
        self.viewers += 1
        self._wake.set()  # skip the rest of an idle sleep: fresh numbers for the new viewer

    def viewer_left(self) -> None:
        self.viewers = max(0, self.viewers - 1)

    def polled(self) -> None:
        was = self.watching()
        self._last_poll = time.monotonic()
        if not was:
            self._wake.set()

    async def _rest(self, busy: float, idle: float) -> None:
        if self.watching():
            await asyncio.sleep(busy)
            return
        self._wake.clear()
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(self._wake.wait(), idle)

    async def _host_loop(self) -> None:
        n = 0
        while True:
            try:
                await self.step_host(n)
            except Exception:
                log.exception("host sample failed")
            n += 1
            await self._rest(HOST_EVERY, IDLE_HOST_EVERY)

    async def step_host(self, n: int) -> None:
        sample = await asyncio.to_thread(self.host.sample)
        if self.s.demo and sample["temp"] is None:
            sample["temp"] = demo_temperature()
            sample["throttle"] = {"raw": "0x0", "ok": True, "active": []}
        self.latest = sample
        self.history.add_host(sample)
        if n % 3 == 0 and self.watching():  # the process list is only for eyes: skip it when idle
            self.procs = await asyncio.to_thread(hostmod.top_processes, 10)
        await self._evaluate_alerts(sample["ts"])
        self._bump()

    async def _docker_loop(self) -> None:
        while True:
            await self.step_docker()
            await self._rest(DOCKER_EVERY, IDLE_DOCKER_EVERY)

    async def step_docker(self) -> None:
        try:
            now = time.monotonic()
            self.containers = await self.docker.containers(now)
            if self.docker_status["info"] is None:
                self.docker_status["info"] = await self.docker.info()
            self.docker_status.update(ok=True, error=None)
            self.history.add_containers(int(time.time() * 1000), self.containers)
        except DockerError as e:
            self.docker_status.update(ok=False, error=str(e))
        except Exception as e:
            log.exception("docker poll failed")
            self.docker_status.update(ok=False, error=type(e).__name__)

    async def _checks_loop(self) -> None:
        while True:
            await self.step_checks()
            await asyncio.sleep(1)

    async def step_checks(self, now: float | None = None) -> None:
        now = now or time.monotonic()
        due = [c for c in self.checks() if self._next_check.get(c["name"], 0) <= now]
        if not due:
            return
        for c in due:
            self._next_check[c["name"]] = now + float(c.get("interval", 30))
        results = await asyncio.gather(*(self.checker.run(c, self.containers) for c in due))
        for r in results:
            self.services[r["name"]] = r
            self.history.add_check(r)

    async def _flush_loop(self) -> None:
        while True:
            await asyncio.sleep(FLUSH_EVERY)
            try:
                await asyncio.to_thread(self.history.flush)
            except Exception:
                log.exception("history flush failed")

    # ---------------------------------------------------------------- alerts
    async def _evaluate_alerts(self, now_ms: int) -> None:
        snap = {"host": self.latest, "containers": self.containers, "services": self.service_list()}
        for ev in self.alerts.evaluate(snap, now_ms):
            level = "alert" if ev["type"] == "fired" else "ok"
            self.history.add_event(ev["ts"], level, ev["key"], ev["msg"])
            if self.notify.get("telegram"):
                icon = "ALERT" if level == "alert" else "OK"
                asyncio.create_task(
                    notify_telegram(
                        self.s.telegram_token,
                        self.s.telegram_chat_id,
                        f"[{self.static['name']}] {icon}: {ev['msg']}",
                    )
                )

    def set_rules(self, rules: dict) -> None:
        self.alerts.rules = rules
        self._snap_cache = None

    def checks(self) -> list[dict]:
        """services.json first, then checks declared with pidash.* labels on running containers."""
        static = list(self.s.services)
        return static + checks_from_labels(self.containers, {c["name"] for c in static})

    def levels(self) -> dict:
        """Amber and red limits for the page's colours, taken from the alert rules."""
        r = self.alerts.rules
        cpu, mem = r["cpu_high"]["threshold"], r["mem_high"]["threshold"]
        temp, disk = r["temp_high"]["threshold"], r["disk_high"]["threshold"]
        return {
            "cpu": [round(cpu * 0.8), cpu],
            "mem": [round(mem * 0.85), mem],
            "temp": [temp - 10, temp],
            "disk": [disk - 10, disk],
            "slow_ms": SLOW_MS,
        }

    def power(self) -> dict:
        conf = self.host_conf.get()
        return {
            "helper": conf is not None,
            "reboot": self.s.allow_reboot and (conf is None or conf["reboot"]),
            "restartable": None if conf is None else conf["restartable"],
        }

    # ---------------------------------------------------------------- views
    def _bump(self) -> None:
        self.tick += 1
        old, self._event = self._event, asyncio.Event()
        old.set()

    async def wait_tick(self, last: int, timeout: float) -> int:
        if self.tick != last:
            return self.tick
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(self._event.wait(), timeout)
        return self.tick

    def service_list(self) -> list[dict]:
        out = []
        for c in self.checks():
            r = self.services.get(c["name"])
            # 1 = good, 2 = good but slow, 0 = failed (alerts only care whether it is truthy)
            recent = [
                (2 if (x["ms"] or 0) >= SLOW_MS else 1) if x["ok"] else 0
                for x in self.history.checks_live.get(c["name"], [])
            ]
            out.append(
                {
                    "name": c["name"],
                    "type": c["type"],
                    "target": _target(c),
                    "ok": r["ok"] if r else None,
                    "detail": r["detail"] if r else "waiting",
                    "ms": r["ms"] if r else None,
                    "ts": r["ts"] if r else None,
                    "recent": recent[-30:],
                    "uptime": self.history.uptime(c["name"]),
                    "interval": c.get("interval", 30),
                    "source": c.get("source", "file"),
                    "owner": c.get("owner"),
                }
            )
        return out

    def snapshot(self) -> dict:
        services = self.service_list()
        running = [c for c in self.containers if c["state"] == "running"]
        down = sum(1 for s in services if s["ok"] is False)
        problems = len(self.alerts.active) + down + (0 if self.docker_status["ok"] else 1)
        status = (
            "ok"
            if problems == 0
            else "down"
            if down >= 2 or not self.docker_status["ok"]
            else "warn"
        )
        return {
            "ts": int(time.time() * 1000),
            "tick": self.tick,
            "demo": self.s.demo,
            "static": self.static,
            "host": self.latest,
            "procs": self.procs,
            "containers": self.containers,
            "docker": {k: self.docker_status[k] for k in ("ok", "error")},
            "services": services,
            "alerts": list(self.alerts.active.values()),
            "levels": self.levels(),
            "power": self.power(),
            "watching": self.viewers,
            "summary": {
                "status": status,
                "problems": problems,
                "services_up": sum(1 for s in services if s["ok"]),
                "services_total": len(services),
                "containers_running": len(running),
                "containers_total": len(self.containers),
            },
        }

    def snapshot_json(self) -> str:
        """One JSON string per tick, shared by every open page (serialised once, not per viewer)."""
        if self._snap_cache and self._snap_cache[0] == self.tick:
            return self._snap_cache[1]
        body = json.dumps(self.snapshot(), separators=(",", ":"))
        self._snap_cache = (self.tick, body)
        return body


def _target(c: dict) -> str:
    return {
        "http": c.get("url", ""),
        "tcp": f"{c.get('host')}:{c.get('port')}",
        "dns": f"{c.get('query')} @ {c.get('server', '127.0.0.1')}",
        "container": c.get("container", ""),
        "interface": c.get("interface", ""),
    }.get(c["type"], "")
