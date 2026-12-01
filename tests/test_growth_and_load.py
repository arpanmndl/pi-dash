"""Growing the dashboard without code changes (labels), the restart list, and going easy on the Pi."""

import asyncio
import importlib.util
import time
from dataclasses import replace
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from pidash import config
from pidash.actions import HostConf, parse_host_conf
from pidash.app import create_app
from pidash.demo import DemoChecker, DemoDocker
from pidash.docker_api import DockerClient, exit_code
from pidash.engine import Engine

WRITE = {"Tailscale-User-Login": "you@example.com", "X-Pi-Dash": "1"}


def ct(name, **labels):
    return {"name": name, "state": "running", "labels": labels}


def test_labels_become_checks():
    found = config.checks_from_labels(
        [
            ct("site", **{"pidash.check": "http://127.0.0.1:8080/", "pidash.name": "My site"}),
            ct("db", **{"pidash.check": "tcp://127.0.0.1:5432", "pidash.interval": "5"}),
            ct("worker", **{"pidash.check": "container"}),
            ct("odd", **{"pidash.check": "ftp://nope"}),
            ct("plain"),
            ct("n8n-copy", **{"pidash.check": "container", "pidash.name": "n8n"}),
        ],
        {"n8n"},
    )
    by = {c["name"]: c for c in found}
    assert set(by) == {"My site", "db", "worker", "n8n (n8n-copy)"}  # odd and plain: skipped
    assert by["My site"]["type"] == "http" and by["My site"]["expect"] == "200-399"
    assert by["db"]["type"] == "tcp" and by["db"]["port"] == 5432 and by["db"]["interval"] == 10
    assert by["worker"]["type"] == "container" and by["worker"]["container"] == "worker"
    assert all(c["source"] == "label" for c in found)


def test_bad_expect_falls_back():
    [c] = config.checks_from_labels(
        [ct("s", **{"pidash.check": "http://x/", "pidash.expect": "2xx; rm -rf"})], set()
    )
    assert c["expect"] == "200-399"


def test_only_pidash_labels_and_exit_codes_reach_the_page():
    def handler(request):
        if request.url.path == "/containers/json":
            return httpx.Response(
                200,
                json=[
                    {
                        "Id": "c" * 64,
                        "Names": ["/web"],
                        "Image": "nginx",
                        "State": "exited",
                        "Status": "Exited (137) 2 hours ago",
                        "Created": 1,
                        "Labels": {"pidash.check": "container", "secret.token": "abc"},
                    }
                ],
            )
        return httpx.Response(404)

    client = DockerClient(
        "http://p", httpx.AsyncClient(base_url="http://p", transport=httpx.MockTransport(handler))
    )
    [c] = asyncio.run(client.containers(0.0))
    assert c["labels"] == {"pidash.check": "container"} and c["exit_code"] == 137
    assert exit_code("Up 3 days") is None


def test_dashboard_reads_the_same_restart_list_as_the_helper(tmp_path):
    spec = importlib.util.spec_from_file_location(
        "helper", Path(__file__).parent.parent / "host" / "pi-dash-actions.py"
    )
    helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)
    f = tmp_path / "actions.conf"
    f.write_text("allow_reboot = no  # off\nrestartable = n8n, pihole, bad name\n")
    ours, theirs = parse_host_conf(f.read_text()), helper.load_conf(f)
    assert ours["reboot"] is theirs["allow_reboot"] is False
    assert set(ours["restartable"]) == theirs["restartable"] == {"n8n", "pihole"}
    assert HostConf(tmp_path / "missing.conf").get() is None  # unknown, not "nothing allowed"


def make(tmp_path, conf_text=None):
    conf = tmp_path / "actions.conf"
    if conf_text is not None:
        conf.write_text(conf_text)
    s = replace(
        config.Settings(),
        data_dir=tmp_path / "data",
        requests_dir=tmp_path / "req",
        results_dir=tmp_path / "res",
        allowed_logins=("you@example.com",),
        services=tuple(config.load_services(None)),
        actions_conf=conf,
    )
    eng = Engine(s, docker=DemoDocker(), checker=DemoChecker())
    asyncio.run(eng.step_docker())
    asyncio.run(eng.step_checks())
    eng.latest = eng.host.sample()
    return eng, TestClient(create_app(s, eng))


def test_restart_list_greys_out_and_blocks(tmp_path):
    eng, c = make(tmp_path, "allow_reboot = yes\nrestartable = n8n\n")
    snap = c.get("/api/snapshot", headers=WRITE).json()
    assert snap["power"] == {"helper": True, "reboot": True, "restartable": ["n8n"]}
    r = c.post("/api/actions", headers=WRITE, json={"action": "restart", "target": "pihole"})
    assert r.status_code == 403 and "restart list" in r.json()["error"]
    r = c.post(
        "/api/actions", headers=WRITE, json={"action": "restart", "target": "n8n", "confirm": "n8n"}
    )
    assert r.status_code == 200


def test_new_labelled_container_shows_up_as_a_service(tmp_path):
    eng, c = make(tmp_path)
    names = [s["name"] for s in c.get("/api/snapshot", headers=WRITE).json()["services"]]
    assert "Portfolio site" in names  # from the demo container's pidash.* labels
    svc = next(s for s in eng.service_list() if s["name"] == "Portfolio site")
    assert svc["source"] == "label" and svc["owner"] == "portfolio"


def test_levels_follow_the_alert_rules(tmp_path):
    eng, c = make(tmp_path)
    lv = c.get("/api/snapshot", headers=WRITE).json()["levels"]
    assert lv["temp"] == [65, 75] and lv["cpu"] == [72, 90] and lv["disk"] == [75, 85]
    c.put("/api/settings/alerts", headers=WRITE, json={"rules": {"temp_high": {"threshold": 70}}})
    assert c.get("/api/snapshot", headers=WRITE).json()["levels"]["temp"] == [60, 70]


def test_engine_rests_when_nobody_watches(tmp_path):
    eng, _ = make(tmp_path)
    assert not eng.watching()
    eng.viewer_joined()
    assert eng.watching() and eng.viewers == 1
    eng.viewer_left()
    assert not eng.watching()
    eng.polled()  # a page that polls counts as watching for a short while
    assert eng.watching()
    eng._last_poll = time.monotonic() - 60
    assert not eng.watching()


def test_idle_sleep_wakes_up_for_a_new_viewer(tmp_path):
    eng, _ = make(tmp_path)

    async def scenario():
        t0 = time.monotonic()
        task = asyncio.create_task(eng._rest(0.01, 5.0))
        await asyncio.sleep(0.05)
        eng.viewer_joined()
        await task
        return time.monotonic() - t0

    assert asyncio.run(scenario()) < 1.0


def test_one_json_per_tick(tmp_path):
    eng, _ = make(tmp_path)
    a = eng.snapshot_json()
    assert eng.snapshot_json() is a  # cached: every viewer gets the same string
    eng._bump()
    assert eng.snapshot_json() is not a
