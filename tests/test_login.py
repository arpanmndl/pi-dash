"""The optional password login (PUBLIC_LOGIN=1): hashing, sessions, lockout, and who may do what."""

import asyncio
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from pidash import auth, config
from pidash.app import create_app
from pidash.demo import DemoChecker, DemoDocker
from pidash.engine import Engine

PASSWORD = "correct horse battery staple"
HASH = auth.hash_password(PASSWORD)
HDR = {"X-Pi-Dash": "1"}
TS = {"Tailscale-User-Login": "you@example.com", "Tailscale-User-Name": "You"}


@pytest.fixture(autouse=True)
def fast(monkeypatch):
    monkeypatch.setattr(auth, "FAIL_DELAY_S", 0)
    monkeypatch.delenv("VIEW_LOGINS", raising=False)


def make(tmp_path, **over):
    s = replace(
        config.Settings(),
        data_dir=tmp_path / "data",
        requests_dir=tmp_path / "req",
        results_dir=tmp_path / "res",
        allowed_logins=("you@example.com",),
        services=tuple(config.DEFAULT_SERVICES),
        public_login=True,
        password_hash=HASH,
        **over,
    )
    eng = Engine(s, docker=DemoDocker(), checker=DemoChecker())
    asyncio.run(eng.step_docker())
    asyncio.run(eng.step_checks())
    eng.latest = eng.host.sample()
    # https, because the session cookie is marked Secure
    return s, TestClient(create_app(s, eng), base_url="https://pi.example.ts.net:8443")


def sign_in(c, password=PASSWORD, **headers):
    return c.post("/api/login", json={"password": password}, headers={**HDR, **headers})


# ------------------------------------------------------------------ hashing
def test_hash_roundtrip_and_format():
    assert auth.verify_password(PASSWORD, HASH)
    assert not auth.verify_password("wrong", HASH)
    assert HASH.startswith("scrypt:") and "$" not in HASH and " " not in HASH
    assert auth.hash_password(PASSWORD) != HASH  # a fresh salt every time


@pytest.mark.parametrize(
    "bad", ["", "plain", "scrypt:1:2:3:a:b", "md5:16384:8:1:AAAA:BBBB", "scrypt:x:8:1:AA:BB"]
)
def test_malformed_hash_never_verifies(bad):
    assert not auth.is_valid_hash(bad)
    assert not auth.verify_password(PASSWORD, bad)


# ------------------------------------------------------------------ switched off
def test_login_is_off_by_default(tmp_path):
    s, c = make(tmp_path)
    off = TestClient(
        create_app(replace(s, public_login=False), c.app.state.engine),
        base_url="https://pi.example.ts.net:8443",
    )
    assert off.get("/").status_code == 403
    assert sign_in(off).status_code == 403  # the guard stops it before the route even exists


def test_public_login_without_a_hash_refuses_to_start(tmp_path):
    s, c = make(tmp_path)
    with pytest.raises(SystemExit) as e:
        create_app(replace(s, password_hash=""), c.app.state.engine)
    assert "pidash.passwd" in str(e.value)


def test_settings_read_the_environment(monkeypatch):
    monkeypatch.setenv("PUBLIC_LOGIN", "1")
    monkeypatch.setenv("DASH_PASSWORD_HASH", HASH)
    monkeypatch.setenv("PUBLIC_CAN_ACT", "1")
    s = config.load()
    assert s.public_login and s.public_can_act and s.password_hash == HASH


# ------------------------------------------------------------------ signing in
def test_signed_out_visitors_get_the_login_page_and_no_data(tmp_path):
    _, c = make(tmp_path)
    page = c.get("/")
    assert page.status_code == 200 and "Sign in" in page.text and "PI//COMMAND" in page.text
    assert "default-src 'self'" in page.headers["content-security-policy"]
    assert c.get("/static/login.js").status_code == 200
    for path in ("/api/snapshot", "/api/me", "/api/stream"):
        assert c.get(path).status_code == 401, path
    assert c.post("/api/actions", json={}, headers=HDR).status_code == 401
    assert c.get("/api/healthz").status_code in (200, 503)  # Docker's check never needs a login


def test_right_password_gives_a_secure_cookie_and_view_access(tmp_path):
    _, c = make(tmp_path)
    r = sign_in(c)
    assert r.status_code == 200
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "secure" in cookie and "samesite=strict" in cookie
    assert c.get("/api/snapshot").status_code == 200
    me = c.get("/api/me").json()
    assert me["via"] == "password" and me["can_act"] is False
    assert me["actions"] == {"reboot": False, "restart": False}


def test_wrong_password_and_bad_bodies(tmp_path):
    _, c = make(tmp_path)
    assert sign_in(c, "nope").status_code == 401
    assert c.post("/api/login", json={"password": ""}, headers=HDR).status_code == 400
    assert c.post("/api/login", json={"password": 5}, headers=HDR).status_code == 400
    assert c.post("/api/login", content=b"not json", headers=HDR).status_code == 400
    assert c.post("/api/login", json={"password": "x" * 300}, headers=HDR).status_code == 400
    assert (
        c.post("/api/login", json={"password": PASSWORD}).status_code == 403
    )  # no X-Pi-Dash header
    cross = sign_in(c, Origin="https://evil.example")
    assert cross.status_code == 403
    assert c.get("/api/snapshot").status_code == 401  # none of these signed anyone in


def test_cookie_is_checked(tmp_path):
    s, c = make(tmp_path)
    token = auth.Sessions(s.data_dir, HASH).issue()

    def status(value):
        c.cookies.clear()
        c.cookies.set(auth.COOKIE, value)
        return c.get("/api/snapshot").status_code

    assert status(token) == 200
    assert status(token[:-3] + "AAA") == 401
    assert status("1.2.3") == 401
    assert status(auth.Sessions(s.data_dir, HASH).issue(now=1_000)) == 401  # expired long ago


def test_new_password_signs_everyone_out(tmp_path):
    s, _ = make(tmp_path)
    token = auth.Sessions(s.data_dir, HASH).issue()
    assert auth.Sessions(s.data_dir, HASH).valid(token)
    assert not auth.Sessions(s.data_dir, auth.hash_password("another long password")).valid(token)


def test_session_key_file_is_private(tmp_path):
    s, _ = make(tmp_path)
    key = s.data_dir / "session.key"
    assert key.exists() and oct(key.stat().st_mode)[-3:] == "600" and key.stat().st_size == 32


def test_logout_clears_the_cookie(tmp_path):
    _, c = make(tmp_path)
    sign_in(c)
    r = c.post("/api/logout", headers=HDR)
    assert r.status_code == 200 and "pidash_session" in r.headers["set-cookie"]
    c.cookies.clear()
    assert c.get("/api/snapshot").status_code == 401


# ------------------------------------------------------------------ lockout
def test_five_wrong_tries_lock_that_visitor_even_with_the_right_password(tmp_path):
    _, c = make(tmp_path)
    ip = {"X-Forwarded-For": "203.0.113.9"}
    for _ in range(auth.MAX_FAILS):
        assert sign_in(c, "nope", **ip).status_code == 401
    locked = sign_in(c, PASSWORD, **ip)
    assert locked.status_code == 429 and int(locked.headers["retry-after"]) > 0
    assert (
        sign_in(c, PASSWORD, **{"X-Forwarded-For": "198.51.100.7"}).status_code == 200
    )  # others fine


def test_a_forged_first_address_does_not_dodge_the_limit(tmp_path):
    _, c = make(tmp_path)
    for i in range(auth.MAX_FAILS):  # the proxy's own address is always last
        sign_in(c, "nope", **{"X-Forwarded-For": f"10.0.0.{i}, 203.0.113.9"})
    assert sign_in(c, PASSWORD, **{"X-Forwarded-For": "10.0.0.99, 203.0.113.9"}).status_code == 429


def test_limiter_unit():
    lim = auth.LoginLimiter()
    for i in range(auth.MAX_FAILS_ALL):  # many different visitors
        lim.failed(f"ip{i}", now=1000 + i)
    assert lim.wait("brand-new", now=1100) > 0  # everyone waits
    assert lim.wait("brand-new", now=1000 + auth.WINDOW_S + auth.MAX_FAILS_ALL + 5) == 0
    lim2 = auth.LoginLimiter()
    lim2.failed("a", now=1000)
    lim2.succeeded("a")
    assert lim2.wait("a", now=1001) == 0


# ------------------------------------------------------------------ rights
def test_tailscale_users_still_skip_the_login(tmp_path):
    _, c = make(tmp_path)
    assert c.get("/api/snapshot", headers=TS).status_code == 200
    me = c.get("/api/me", headers=TS).json()
    assert me["via"] == "tailscale" and me["can_act"] is True
    assert (
        c.get("/api/snapshot", headers={"Tailscale-User-Login": "stranger@example.com"}).status_code
        == 403
    )


def test_password_login_cannot_act_by_default(tmp_path):
    _, c = make(tmp_path)
    sign_in(c)
    r = c.post(
        "/api/actions", json={"action": "reboot", "target": "", "confirm": "reboot"}, headers=HDR
    )
    assert r.status_code == 403 and "PUBLIC_CAN_ACT" in r.json()["error"]
    assert c.put("/api/alerts", json={"rules": {}}, headers=HDR).status_code in (403, 405)


def test_password_login_can_act_only_when_switched_on(tmp_path):
    s, c = make(tmp_path, public_can_act=True)
    sign_in(c)
    me = c.get("/api/me").json()
    assert me["can_act"] is True
    r = c.post(
        "/api/actions", json={"action": "restart", "target": "n8n", "confirm": "n8n"}, headers=HDR
    )
    assert r.status_code not in (401, 403), r.text
    assert any(f.suffix == ".json" for f in s.requests_dir.iterdir())
    assert "password login" in (next(s.requests_dir.iterdir()).read_text())


def test_demo_and_no_tailscale_mode_ignore_the_login(tmp_path):
    s, c = make(tmp_path)
    plain = TestClient(create_app(replace(s, require_tailscale=False), c.app.state.engine))
    assert plain.get("/api/snapshot").status_code == 200
