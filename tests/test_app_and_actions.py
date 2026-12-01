"""The web app's access rules, security headers and the request files the actions create."""

import json
import time
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from pidash import config
from pidash.actions import ActionError, Actions
from pidash.app import create_app
from pidash.demo import DemoChecker, DemoDocker
from pidash.engine import Engine

ME = {"Tailscale-User-Login": "you@example.com", "Tailscale-User-Name": "You"}
WRITE = {**ME, "X-Pi-Dash": "1"}


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.delenv("VIEW_LOGINS", raising=False)
    s = replace(
        config.Settings(),
        data_dir=tmp_path / "data",
        requests_dir=tmp_path / "req",
        results_dir=tmp_path / "res",
        allowed_logins=("you@example.com",),
        services=tuple(config.DEFAULT_SERVICES),
    )
    eng = Engine(s, docker=DemoDocker(), checker=DemoChecker())
    import asyncio

    asyncio.run(eng.step_docker())
    asyncio.run(eng.step_checks())
    eng.latest = eng.host.sample()
    client = TestClient(create_app(s, eng))
    return s, eng, client


def test_only_tailscale_users_get_in(setup):
    _, _, c = setup
    assert c.get("/").status_code == 403
    assert (
        c.get("/api/snapshot", headers={"Tailscale-User-Login": "stranger@example.com"}).status_code
        == 403
    )
    r = c.get("/", headers=ME)
    assert r.status_code == 200 and "PI//COMMAND" in r.text
    assert c.get("/api/healthz").status_code == 200  # Docker's own healthcheck needs no login


def test_security_headers(setup):
    _, _, c = setup
    r = c.get("/api/snapshot", headers=ME)
    assert "default-src 'self'" in r.headers["content-security-policy"]
    assert r.headers["x-frame-options"] == "DENY" and r.headers["referrer-policy"] == "no-referrer"
    snap = r.json()
    # 7 demo containers; 6 checks from services.json + 1 from the portfolio container's labels
    assert snap["summary"]["containers_total"] == 7 and len(snap["services"]) == 7


def test_container_detail_and_logs(setup):
    _, _, c = setup
    d = c.get("/api/containers/n8n", headers=ME).json()
    assert d["detail"]["image"] == "n8nio/n8n" and "cpu" in d["series"]
    assert c.get("/api/containers/n8n/logs?tail=5", headers=ME).json()["lines"]
    assert c.get("/api/containers/bad name", headers=ME).status_code in (400, 404)


def test_reboot_needs_header_confirm_and_writes_one_file(setup):
    s, _, c = setup
    assert (
        c.post(
            "/api/actions", headers=ME, json={"action": "reboot", "confirm": "reboot"}
        ).status_code
        == 403
    )
    assert (
        c.post(
            "/api/actions", headers=WRITE, json={"action": "reboot", "confirm": "nope"}
        ).status_code
        == 400
    )
    cross = c.post(
        "/api/actions",
        headers={**WRITE, "Origin": "https://evil.example"},
        json={"action": "reboot", "confirm": "reboot"},
    )
    assert cross.status_code == 403
    r = c.post("/api/actions", headers=WRITE, json={"action": "reboot", "confirm": "reboot"})
    assert r.status_code == 200
    rid = r.json()["id"]
    files = list(s.requests_dir.glob("*.json"))
    assert [f.name for f in files] == [f"{rid}.json"] and not list(s.requests_dir.glob(".*.tmp"))
    body = json.loads(files[0].read_text())
    assert body["action"] == "reboot" and body["by"] == "you@example.com"
    assert c.get(f"/api/actions/{rid}", headers=ME).json()["status"] == "pending"
    (s.results_dir).mkdir()
    (s.results_dir / f"{rid}.json").write_text(
        json.dumps({"id": rid, "status": "done", "message": "rebooting"})
    )
    assert c.get(f"/api/actions/{rid}", headers=ME).json()["status"] == "done"
    assert (
        c.post(
            "/api/actions", headers=WRITE, json={"action": "reboot", "confirm": "reboot"}
        ).status_code
        == 429
    )


def test_viewer_cannot_act(setup, monkeypatch):
    s, eng, _ = setup
    monkeypatch.setenv("VIEW_LOGINS", "friend@example.com")  # ALLOWED_LOGINS can always view
    c = TestClient(create_app(s, eng))
    friend = {"Tailscale-User-Login": "friend@example.com", "X-Pi-Dash": "1"}
    assert c.get("/api/snapshot", headers=friend).status_code == 200
    assert c.get("/api/me", headers=friend).json()["can_act"] is False
    assert c.get("/api/me", headers=ME).json()["can_act"] is True  # the owner is not locked out
    stranger = {"Tailscale-User-Login": "stranger@example.com"}
    assert c.get("/api/snapshot", headers=stranger).status_code == 403
    assert (
        c.post(
            "/api/actions", headers=friend, json={"action": "reboot", "confirm": "reboot"}
        ).status_code
        == 403
    )


def test_restart_only_existing_container(setup):
    _, _, c = setup
    assert (
        c.post(
            "/api/actions",
            headers=WRITE,
            json={"action": "restart", "target": "ghost", "confirm": "ghost"},
        ).status_code
        == 404
    )
    assert (
        c.post(
            "/api/actions",
            headers=WRITE,
            json={"action": "restart", "target": "pihole", "confirm": "pihole"},
        ).status_code
        == 200
    )


def test_alert_settings_are_validated(setup):
    _, eng, c = setup
    bad = c.put(
        "/api/settings/alerts", headers=WRITE, json={"rules": {"temp_high": {"threshold": "hot"}}}
    )
    assert bad.status_code == 400
    ok = c.put(
        "/api/settings/alerts", headers=WRITE, json={"rules": {"temp_high": {"enabled": False}}}
    )
    assert ok.status_code == 200 and eng.alerts.rules["temp_high"]["enabled"] is False


def test_actions_unit_rules(tmp_path):
    a = Actions(tmp_path / "rq", tmp_path / "rs")
    s = config.Settings()
    with pytest.raises(ActionError):
        a.request("restart", "../x", "me", "../x", s)
    with pytest.raises(ActionError):
        a.request("format-disk", "", "me", "", s)
    rid = a.request("restart", "pihole", "me", "pihole", s, now=time.time())
    assert (tmp_path / "rq" / f"{rid}.json").exists()
    with pytest.raises(ActionError) as e:
        a.request("restart", "pihole", "me", "pihole", s, now=time.time())
    assert e.value.status == 429
    with pytest.raises(ActionError):
        a.request("reboot", "", "me", "reboot", replace(s, allow_reboot=False))
