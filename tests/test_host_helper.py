"""The root helper on the Pi: it must refuse anything that isn't a fresh, well-formed, allowed request."""

import importlib.util
import json
import os
import subprocess
import time
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location(
    "helper", Path(__file__).parent.parent / "host" / "pi-dash-actions.py"
)
helper = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(helper)
RID = "a" * 32
CONF = {"allow_reboot": True, "restartable": {"pihole", "n8n"}}


def req(**kw):
    return {
        "id": RID,
        "action": "reboot",
        "target": "",
        "by": "you@example.com",
        "ts": int(time.time()),
        **kw,
    }


def test_validate_accepts_only_known_fresh_requests():
    now = time.time()
    assert helper.validate(req(), CONF, now, RID) == ("reboot", "")
    assert helper.validate(req(action="restart", target="pihole"), CONF, now, RID) == (
        "restart",
        "pihole",
    )
    for bad in (
        req(action="rm"),
        req(action="restart", target="sshd"),
        req(action="restart", target="a;rm -rf /"),
        req(ts=int(now) - 3600),
        req(id="b" * 32),
    ):
        with pytest.raises(ValueError):
            helper.validate(bad, CONF, now, RID)
    with pytest.raises(ValueError):
        helper.validate(req(), {"allow_reboot": False, "restartable": set()}, now, RID)


def test_read_request_rejects_links_big_files_and_strangers(tmp_path):
    good = tmp_path / f"{RID}.json"
    good.write_text(json.dumps(req()))
    assert helper.read_request(good, dash_uid=os.getuid())["action"] == "reboot"
    link = tmp_path / "link.json"
    link.symlink_to(good)
    with pytest.raises(OSError):
        helper.read_request(link, dash_uid=os.getuid())
    big = tmp_path / "big.json"
    big.write_text(" " * 5000)
    with pytest.raises(ValueError):
        helper.read_request(big, dash_uid=os.getuid())
    if os.getuid() != 0:
        with pytest.raises(ValueError):
            helper.read_request(good, dash_uid=os.getuid() + 1)


def test_config_parsing(tmp_path):
    f = tmp_path / "actions.conf"
    f.write_text("allow_reboot = no\nrestartable = n8n, pihole, bad name, # comment\n")
    conf = helper.load_conf(f)
    assert conf["allow_reboot"] is False and conf["restartable"] == {"n8n", "pihole"}


def test_run_restart_and_reboot_commands(tmp_path, monkeypatch):
    monkeypatch.setattr(helper, "STAMP", tmp_path / "last-reboot")
    calls = []

    def fake_run(cmd, **kw):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, "", "")

    assert helper.run("restart", "pihole", runner=fake_run) == (True, "pihole restarted")
    assert calls[-1] == ["docker", "restart", "--time", "20", "pihole"]
    ok, _ = helper.run("reboot", "", runner=fake_run)
    assert ok and calls[-1][0] == "systemd-run" and calls[-1][-1] == "reboot"
    ok, msg = helper.run("reboot", "", runner=fake_run)  # second one within 10 minutes
    assert not ok and "10 minutes" in msg


def test_main_end_to_end(tmp_path, monkeypatch):
    base = tmp_path / "lib"
    (base / "requests").mkdir(parents=True)
    monkeypatch.setattr(helper, "REQUESTS", base / "requests")
    monkeypatch.setattr(helper, "RESULTS", base / "results")
    monkeypatch.setattr(helper, "STAMP", base / "last-reboot")
    monkeypatch.setattr(helper, "DASH_UID", os.getuid())
    monkeypatch.setattr(helper, "load_conf", lambda: CONF)
    done = []
    monkeypatch.setattr(
        helper, "run", lambda action, target: done.append((action, target)) or (True, "ok")
    )
    good = "c" * 32
    (base / "requests" / f"{good}.json").write_text(
        json.dumps(req(id=good, action="restart", target="n8n"))
    )
    (base / "requests" / f"{RID}.json").write_text(json.dumps(req(action="restart", target="sshd")))
    assert helper.main() == 0
    assert done == [("restart", "n8n")]
    assert not list((base / "requests").glob("*.json"))
    assert json.loads((base / "results" / f"{good}.json").read_text())["status"] == "done"
    assert json.loads((base / "results" / f"{RID}.json").read_text())["status"] == "rejected"
