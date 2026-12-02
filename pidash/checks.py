"""Service checks in the spirit of Uptime Kuma: HTTP, TCP, DNS, container and network-interface checks."""

import asyncio
import random
import socket
import struct
import time

import httpx
import psutil


def parse_expect(spec: str) -> tuple[int, int]:
    lo, _, hi = str(spec or "200-399").partition("-")
    return int(lo), int(hi or lo)


def dns_query(name: str, qid: int | None = None) -> tuple[int, bytes]:
    """A minimal DNS query packet for an A record."""
    qid = random.randint(0, 0xFFFF) if qid is None else qid
    header = struct.pack(">HHHHHH", qid, 0x0100, 1, 0, 0, 0)
    qname = (
        b"".join(bytes([len(p)]) + p.encode("idna") for p in name.strip(".").split(".")) + b"\x00"
    )
    return qid, header + qname + struct.pack(">HH", 1, 1)


def dns_answer_ok(packet: bytes, qid: int) -> tuple[bool, str]:
    if len(packet) < 12:
        return False, "short answer"
    rid, flags, _, ancount, _, _ = struct.unpack(">HHHHHH", packet[:12])
    if rid != qid:
        return False, "wrong id"
    rcode = flags & 0xF
    if rcode != 0:
        return False, f"rcode {rcode}"
    return (ancount > 0, f"{ancount} answer(s)" if ancount else "no answer")


def _dns_blocking(server: str, port: int, name: str, timeout: float) -> tuple[bool, str]:
    qid, packet = dns_query(name)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.settimeout(timeout)
        s.sendto(packet, (server, port))
        data, _ = s.recvfrom(1500)
    return dns_answer_ok(data, qid)


class Checker:
    def __init__(self, http: httpx.AsyncClient | None = None, timeout: float = 4.0):
        self.http = http or httpx.AsyncClient(timeout=timeout, follow_redirects=False)
        self.timeout = timeout

    async def run(self, check: dict, containers: list[dict]) -> dict:
        start = time.perf_counter()
        try:
            ok, detail = await self._run(check, containers)
        except Exception as e:  # any failure is a "down" result, never a crash
            ok, detail = False, type(e).__name__
        ms = round((time.perf_counter() - start) * 1000, 1)
        return {
            "name": check["name"],
            "type": check["type"],
            "ok": ok,
            "detail": detail,
            "ms": ms,
            "ts": int(time.time() * 1000),
        }

    async def _run(self, c: dict, containers: list[dict]) -> tuple[bool, str]:
        kind = c["type"]
        if kind == "http":
            r = await self.http.get(c["url"])
            lo, hi = parse_expect(c.get("expect", "200-399"))
            return lo <= r.status_code <= hi, f"HTTP {r.status_code}"
        if kind == "tcp":
            _, w = await asyncio.wait_for(
                asyncio.open_connection(c["host"], int(c["port"])), self.timeout
            )
            w.close()
            return True, "port open"
        if kind == "dns":
            return await asyncio.to_thread(
                _dns_blocking,
                c.get("server", "127.0.0.1"),
                int(c.get("port", 53)),
                c.get("query", "pi.hole"),
                self.timeout,
            )
        if kind == "container":
            for ct in containers:
                if ct["name"] == c["container"]:
                    if ct["state"] != "running":
                        return False, ct["state"] or "not running"
                    if ct.get("health") == "unhealthy":
                        return False, "unhealthy"
                    return True, ct.get("health") or "running"
            return False, "not found"
        if kind == "interface":
            st = psutil.net_if_stats().get(c["interface"])
            return (bool(st and st.isup), "up" if st and st.isup else "down")
        return False, "unknown check type"
