"""Pure pieces: throttle flags, Docker maths and log parsing, DNS packets, history, alert rules."""

import asyncio
import struct
import time

import httpx
import pytest

from pidash import host
from pidash.alerts import Alerts, conditions, merge_rules, validate_rules
from pidash.checks import Checker, dns_answer_ok, dns_query, parse_expect
from pidash.docker_api import (
    DockerClient,
    DockerError,
    cpu_percent,
    demux_logs,
    memory_bytes,
    split_timestamp,
)
from pidash.history import History, downsample


# ---------------------------------------------------------------- host
def test_throttle_flags():
    ok = host.decode_throttled("0x0")
    assert ok["ok"] and ok["active"] == []
    bad = host.decode_throttled("0x50005")
    assert not bad["ok"] and bad["undervoltage"] and bad["throttled"] and bad["undervoltage_seen"]
    assert "Under-voltage now" in bad["active"]
    assert host.decode_throttled(None) is None and host.decode_throttled("zz") is None


def test_host_sample_shape():
    c = host.HostCollector()
    s = c.sample()
    for key in ("cpu", "cores", "mem", "swap", "disk", "net", "uptime", "load", "temp"):
        assert key in s
    assert 0 <= s["mem"]["pct"] <= 100 and s["uptime"] >= 0
    procs = host.top_processes(5)
    assert len(procs) <= 5 and all(set(p) == {"pid", "name", "cpu", "mem"} for p in procs)


# ---------------------------------------------------------------- docker
def stats(total, system, cpus=4, usage=300 * 2**20, cache=20 * 2**20):
    return {
        "cpu_stats": {
            "cpu_usage": {"total_usage": total},
            "system_cpu_usage": system,
            "online_cpus": cpus,
        },
        "memory_stats": {"usage": usage, "limit": 2**30, "stats": {"inactive_file": cache}},
        "networks": {"eth0": {"rx_bytes": 1000, "tx_bytes": 500}},
        "blkio_stats": {
            "io_service_bytes_recursive": [
                {"op": "read", "value": 10},
                {"op": "write", "value": 20},
            ]
        },
    }


def test_cpu_and_memory_like_docker_stats():
    assert cpu_percent(stats(200, 2000), stats(100, 1000)) == 40.0  # 100/1000 * 4 cores * 100
    assert cpu_percent(stats(200, 2000), None) == 0.0
    assert memory_bytes(stats(0, 0)) == (280 * 2**20, 2**30)


def test_log_demux_and_timestamps():
    frame = lambda kind, text: bytes([kind, 0, 0, 0]) + struct.pack(">I", len(text)) + text  # noqa: E731
    raw = frame(1, b"2026-12-01T10:00:00.123Z hello\n") + frame(
        2, b"2026-12-01T10:00:01.000Z oops\n"
    )
    out = demux_logs(raw)
    assert out == [
        ("stdout", "2026-12-01T10:00:00.123Z hello"),
        ("stderr", "2026-12-01T10:00:01.000Z oops"),
    ]
    ts, text = split_timestamp(out[0][1])
    assert text == "hello" and ts == 1796119200000
    assert demux_logs(b"plain tty line\n") == [("stdout", "plain tty line")]


def test_docker_client_lists_and_computes_rates():
    calls = {"n": 0}

    def handler(request):
        if request.url.path == "/containers/json":
            return httpx.Response(
                200,
                json=[
                    {
                        "Id": "a" * 64,
                        "Names": ["/n8n"],
                        "Image": "n8nio/n8n",
                        "State": "running",
                        "Status": "Up 2 days (healthy)",
                        "Created": 1,
                        "Ports": [],
                        "Labels": {},
                    },
                    {
                        "Id": "b" * 64,
                        "Names": ["/old"],
                        "Image": "nginx",
                        "State": "exited",
                        "Status": "Exited (0)",
                        "Created": 1,
                        "Ports": [],
                        "Labels": {},
                    },
                ],
            )
        if request.url.path.endswith("/stats"):
            calls["n"] += 1
            assert request.url.params["one-shot"] == "true"
            return httpx.Response(200, json=stats(100 * calls["n"], 1000 * calls["n"]))
        return httpx.Response(404)

    client = DockerClient(
        "http://proxy",
        httpx.AsyncClient(base_url="http://proxy", transport=httpx.MockTransport(handler)),
    )
    first = asyncio.run(client.containers(0.0))
    second = asyncio.run(client.containers(5.0))
    assert [c["name"] for c in first] == ["n8n", "old"] and first[0]["health"] == "healthy"
    assert second[0]["cpu"] == 40.0 and second[1]["cpu"] == 0.0


def test_inspect_never_returns_environment():
    def handler(request):
        return httpx.Response(
            200,
            json={
                "Name": "/n8n",
                "Config": {"Image": "n8nio/n8n", "Env": ["SECRET=x"]},
                "State": {"Status": "running"},
                "HostConfig": {},
                "Mounts": [],
            },
        )

    client = DockerClient(
        "http://p", httpx.AsyncClient(base_url="http://p", transport=httpx.MockTransport(handler))
    )
    d = asyncio.run(client.inspect("n8n"))
    assert "SECRET" not in str(d) and d["image"] == "n8nio/n8n"
    with pytest.raises(DockerError):
        asyncio.run(client.inspect("../etc"))


# ---------------------------------------------------------------- checks
def test_dns_packet_round_trip():
    qid, packet = dns_query("pi.hole", qid=0x1234)
    assert packet[:2] == b"\x12\x34" and b"\x02pi\x04hole\x00" in packet
    answer = struct.pack(">HHHHHH", 0x1234, 0x8180, 1, 1, 0, 0)
    assert dns_answer_ok(answer, 0x1234) == (True, "1 answer(s)")
    assert dns_answer_ok(struct.pack(">HHHHHH", 0x1234, 0x8183, 1, 0, 0, 0), 0x1234)[0] is False
    assert dns_answer_ok(answer, 0x9999)[0] is False


def test_checks_http_and_container():
    def handler(request):
        return httpx.Response(200 if request.url.path == "/healthz" else 500)

    chk = Checker(httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    ok = asyncio.run(chk.run({"name": "n8n", "type": "http", "url": "http://x/healthz"}, []))
    bad = asyncio.run(
        chk.run({"name": "y", "type": "http", "url": "http://x/other", "expect": "200-299"}, [])
    )
    assert ok["ok"] and ok["detail"] == "HTTP 200" and not bad["ok"]
    cts = [{"name": "alert-bot", "state": "running", "health": "unhealthy"}]
    r = asyncio.run(chk.run({"name": "b", "type": "container", "container": "alert-bot"}, cts))
    assert not r["ok"] and r["detail"] == "unhealthy"
    assert parse_expect("200-399") == (200, 399) and parse_expect("204") == (204, 204)


# ---------------------------------------------------------------- history
def sample(ts, cpu):
    return {
        "ts": ts,
        "cpu": cpu,
        "mem": {"pct": 30.0},
        "temp": 50.0,
        "disk": {"pct": 40.0},
        "net_rx": 10.0,
        "net_tx": 5.0,
    }


def test_history_minute_rollup_and_uptime(tmp_path):
    h = History(tmp_path / "h.db")
    now = time.time()
    for i in range(10):
        h.add_host(sample(int(now * 1000) + i, 10.0 * i))
    h.add_check({"name": "n8n", "ok": True, "ms": 5, "ts": int(now * 1000)})
    h.add_check({"name": "n8n", "ok": False, "ms": 5, "ts": int(now * 1000)})
    assert h.uptime("n8n", now)["24h"] == 50.0
    h.flush(now)
    assert h.host_series("cpu", "24h", now)[-1][1] == 45.0  # average of 0..90
    assert len(h.host_series("cpu", "30m", now)) == 10
    h.set_setting("alerts", {"temp_high": {"enabled": False}})
    assert h.get_setting("alerts", {})["temp_high"]["enabled"] is False
    h.add_event(int(now * 1000), "alert", "x", "hello")
    assert h.events()[0]["msg"] == "hello"


def test_downsample_keeps_shape():
    pts = [(i, float(i)) for i in range(1000)]
    out = downsample(pts, 100)
    assert len(out) == 100 and out[0][1] == 4.5


# ---------------------------------------------------------------- alerts
def snap(temp=50.0, cpu=10.0, services=(), containers=()):
    return {
        "host": {
            "temp": temp,
            "cpu": cpu,
            "mem": {"pct": 30},
            "disk": {"pct": 40},
            "throttle": None,
        },
        "services": list(services),
        "containers": list(containers),
    }


def test_alert_fires_after_hold_time_and_resolves_once():
    a = Alerts(merge_rules({}))
    assert a.evaluate(snap(temp=80), 0) == []  # pending, 120 s hold
    assert a.evaluate(snap(temp=80), 60_000) == []
    fired = a.evaluate(snap(temp=80), 121_000)
    assert [e["type"] for e in fired] == ["fired"] and "temp_high" in a.active
    assert a.evaluate(snap(temp=81), 130_000) == []  # no repeat
    resolved = a.evaluate(snap(temp=60), 140_000)
    assert [e["type"] for e in resolved] == ["resolved"] and not a.active


def test_service_and_container_conditions():
    rules = merge_rules({})
    svc = {"name": "n8n", "recent": [True, False, False], "detail": "HTTP 502"}
    cond = conditions(snap(services=[svc]), rules, set())
    assert "service_down:n8n" in cond
    ct = {"name": "pihole", "state": "exited", "health": None}
    assert "container_down:pihole" in conditions(snap(containers=[ct]), rules, {"pihole"})
    assert "container_down:pihole" not in conditions(
        snap(containers=[ct]), rules, set()
    )  # never seen running


def test_rule_validation():
    assert validate_rules({"temp_high": {"enabled": False, "threshold": 70}}) == {
        "temp_high": {"enabled": False, "threshold": 70}
    }
    for bad in (
        {"nope": {}},
        {"temp_high": {"threshold": -1}},
        {"temp_high": {"enabled": "yes"}},
        {"cpu_high": {"for_s": 99999}},
    ):
        with pytest.raises(ValueError):
            validate_rules(bad)
