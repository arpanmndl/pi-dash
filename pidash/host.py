"""Host stats: CPU, memory, temperature, throttling, disk, network, uptime (psutil + Raspberry Pi sysfs)."""

import os
import platform
import time
from pathlib import Path

import psutil

THERMAL = Path("/sys/class/thermal/thermal_zone0/temp")
THROTTLED = Path("/sys/devices/platform/soc/soc:firmware/get_throttled")
MODEL = Path("/proc/device-tree/model")
CPU_FREQ = Path("/sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq")

# Raspberry Pi firmware throttle bits: (bit, key, meaning)
THROTTLE_BITS = [
    (0, "undervoltage", "Under-voltage now"),
    (1, "freq_capped", "Arm frequency capped now"),
    (2, "throttled", "Throttled now"),
    (3, "soft_temp_limit", "Soft temperature limit now"),
    (16, "undervoltage_seen", "Under-voltage has occurred"),
    (17, "freq_capped_seen", "Frequency capping has occurred"),
    (18, "throttled_seen", "Throttling has occurred"),
    (19, "soft_temp_limit_seen", "Soft temperature limit has occurred"),
]


def read_text(path: Path) -> str | None:
    try:
        return path.read_text().strip("\x00\n ")
    except OSError:
        return None


def decode_throttled(raw: str | None) -> dict | None:
    """'0x50005' -> flags. None when the Pi firmware file isn't there (not a Pi, or not exposed)."""
    if raw is None:
        return None
    try:
        value = int(raw, 16) if raw.lower().startswith("0x") else int(raw, 16)
    except ValueError:
        return None
    flags = {key: bool(value >> bit & 1) for bit, key, _ in THROTTLE_BITS}
    active = [text for bit, _, text in THROTTLE_BITS if value >> bit & 1]
    return {"raw": hex(value), "ok": value & 0xF == 0, "active": active, **flags}


def temperature_c() -> float | None:
    raw = read_text(THERMAL)
    if raw and raw.lstrip("-").isdigit():
        return round(int(raw) / 1000, 1)
    temps = getattr(psutil, "sensors_temperatures", lambda: {})() or {}
    for entries in temps.values():
        if entries:
            return round(entries[0].current, 1)
    return None


class HostCollector:
    """Call sample() every couple of seconds; rates are worked out from the previous sample."""

    def __init__(self, disk_path: str = "/"):
        self.disk_path = disk_path
        self.boot = psutil.boot_time()
        self.model = (read_text(MODEL) or platform.machine()).replace("\x00", "")
        self._net = psutil.net_io_counters(pernic=True)
        self._disk = psutil.disk_io_counters()
        self._t = time.monotonic()
        psutil.cpu_percent(percpu=True)  # prime the counters

    def static(self) -> dict:
        u = platform.uname()
        return {
            "model": self.model,
            "kernel": u.release,
            "arch": u.machine,
            "os": _os_name(),
            "cores": psutil.cpu_count() or 0,
            "boot": int(self.boot * 1000),
        }

    def sample(self) -> dict:
        now = time.monotonic()
        dt = max(0.5, now - self._t)
        per_core = psutil.cpu_percent(percpu=True)
        vm = psutil.virtual_memory()
        sw = psutil.swap_memory()
        du = psutil.disk_usage(self.disk_path)
        load = os.getloadavg() if hasattr(os, "getloadavg") else (0.0, 0.0, 0.0)
        freq = read_text(CPU_FREQ)

        net_now = psutil.net_io_counters(pernic=True)
        stats = psutil.net_if_stats()
        nics = []
        for name, c in net_now.items():
            if name == "lo" or name.startswith(("veth", "br-", "docker")):
                continue
            prev = self._net.get(name, c)
            nics.append(
                {
                    "name": name,
                    "up": bool(stats.get(name) and stats[name].isup),
                    "rx": max(0, (c.bytes_recv - prev.bytes_recv) / dt),
                    "tx": max(0, (c.bytes_sent - prev.bytes_sent) / dt),
                    "rx_total": c.bytes_recv,
                    "tx_total": c.bytes_sent,
                }
            )
        disk_now = psutil.disk_io_counters()
        read_bps = write_bps = 0.0
        if disk_now and self._disk:
            read_bps = max(0, (disk_now.read_bytes - self._disk.read_bytes) / dt)
            write_bps = max(0, (disk_now.write_bytes - self._disk.write_bytes) / dt)
        self._net, self._disk, self._t = net_now, disk_now, now

        cpu = round(sum(per_core) / len(per_core), 1) if per_core else 0.0
        return {
            "ts": int(time.time() * 1000),
            "cpu": cpu,
            "cores": [round(x, 1) for x in per_core],
            "load": [round(x, 2) for x in load],
            "freq_mhz": round(int(freq) / 1000) if freq and freq.isdigit() else None,
            "mem": {
                "total": vm.total,
                "used": vm.total - vm.available,
                "pct": round(vm.percent, 1),
                "cached": getattr(vm, "cached", 0),
                "available": vm.available,
            },
            "swap": {"total": sw.total, "used": sw.used, "pct": round(sw.percent, 1)},
            "temp": temperature_c(),
            "throttle": decode_throttled(read_text(THROTTLED)),
            "disk": {
                "total": du.total,
                "used": du.used,
                "pct": round(du.percent, 1),
                "read": read_bps,
                "write": write_bps,
            },
            "net": sorted(nics, key=lambda n: -(n["rx"] + n["tx"])),
            "net_rx": sum(n["rx"] for n in nics),
            "net_tx": sum(n["tx"] for n in nics),
            "uptime": int(time.time() - self.boot),
            "procs": len(psutil.pids()),
        }


def top_processes(limit: int = 8) -> list[dict]:
    """Name, CPU and memory only: command lines can hold secrets, so they are never collected."""
    out = []
    for p in psutil.process_iter(["pid", "name", "cpu_percent", "memory_percent", "username"]):
        info = p.info
        out.append(
            {
                "pid": info["pid"],
                "name": (info["name"] or "?")[:40],
                "cpu": round(info["cpu_percent"] or 0.0, 1),
                "mem": round(info["memory_percent"] or 0.0, 1),
            }
        )
    out.sort(key=lambda x: (-x["cpu"], -x["mem"]))
    return out[:limit]


def _os_name() -> str:
    # In Docker, the host's file is mounted at /host/os-release (the container's own describes the image).
    for path in (Path("/host/os-release"), Path("/etc/os-release")):
        try:
            for line in path.read_text().splitlines():
                if line.startswith("PRETTY_NAME="):
                    return line.split("=", 1)[1].strip('"')
        except OSError:
            continue
    return platform.system()
