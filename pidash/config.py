"""Settings from environment variables, plus the list of service checks (services.json)."""

import json
import os
import re
import socket
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_SERVICES = [
    {"name": "n8n", "type": "http", "url": "http://127.0.0.1:5678/healthz", "expect": "200-299"},
    {"name": "Pi-hole DNS", "type": "dns", "server": "127.0.0.1", "query": "pi.hole"},
    {"name": "Pi-hole web", "type": "http", "url": "http://127.0.0.1/admin/", "expect": "200-399"},
    {"name": "Alert bot", "type": "container", "container": "alert-bot"},
    {"name": "Tailscale", "type": "interface", "interface": "tailscale0"},
    {"name": "Internet", "type": "tcp", "host": "1.1.1.1", "port": 443, "interval": 60},
]
CHECK_TYPES = {"http", "tcp", "dns", "container", "interface"}


def _flag(name: str, default: str = "0") -> bool:
    return os.getenv(name, default).strip().lower() in ("1", "true", "yes", "on")


def _list(name: str) -> tuple[str, ...]:
    return tuple(x.strip().lower() for x in os.getenv(name, "").split(",") if x.strip())


@dataclass(frozen=True)
class Settings:
    host: str = "127.0.0.1"
    port: int = 9000
    docker_url: str = "http://127.0.0.1:2375"
    data_dir: Path = Path("data")
    requests_dir: Path = Path("actions/requests")
    results_dir: Path = Path("actions/results")
    allowed_logins: tuple[str, ...] = ()
    require_tailscale: bool = True
    public_login: bool = False
    password_hash: str = ""
    public_can_act: bool = False
    allow_reboot: bool = True
    allow_restart: bool = True
    telegram_token: str = ""
    telegram_chat_id: str = ""
    demo: bool = False
    display_name: str = field(default_factory=socket.gethostname)
    services: tuple[dict, ...] = ()
    actions_conf: Path = Path("/config/host/actions.conf")


def load_services(path: str | None) -> tuple[dict, ...]:
    raw = json.loads(Path(path).read_text()) if path and Path(path).exists() else DEFAULT_SERVICES
    out = []
    for s in raw:
        if not isinstance(s, dict) or s.get("type") not in CHECK_TYPES or not s.get("name"):
            raise SystemExit(f"Bad entry in services file: {s!r}")
        out.append({"interval": 30, **s, "source": "file"})
    return tuple(out)


EXPECT_RE = re.compile(r"^\d{3}(-\d{3})?$")
HOSTPORT_RE = re.compile(r"^tcp://([A-Za-z0-9.-]{1,253}|\[[0-9A-Fa-f:]+\]):(\d{1,5})$")


def checks_from_labels(containers: list[dict], taken: set[str]) -> list[dict]:
    """Service checks declared on the containers themselves, with Docker labels:

    pidash.check     http://127.0.0.1:8080/health  |  tcp://127.0.0.1:5432  |  container
    pidash.name      the name shown on the dashboard (default: the container name)
    pidash.interval  seconds between checks, 10 to 3600 (default 30)
    pidash.expect    HTTP status range for http checks (default 200-399)

    Bad labels are skipped and reported in the container's details, never fatal."""
    out = []
    for c in containers:
        lab = c.get("labels") or {}
        spec = lab.get("pidash.check", "").strip()
        if not spec:
            continue
        check: dict = {"source": "label", "owner": c["name"]}
        if spec == "container":
            check.update(type="container", container=c["name"])
        elif spec.startswith(("http://", "https://")) and " " not in spec:
            expect = lab.get("pidash.expect", "200-399").strip()
            check.update(
                type="http", url=spec, expect=expect if EXPECT_RE.match(expect) else "200-399"
            )
        elif m := HOSTPORT_RE.match(spec):
            check.update(type="tcp", host=m.group(1).strip("[]"), port=int(m.group(2)))
        else:
            continue
        try:
            interval = int(lab.get("pidash.interval", "30"))
        except ValueError:
            interval = 30
        name = (lab.get("pidash.name") or c["name"]).strip()[:60] or c["name"]
        if name in taken:
            name = f"{name} ({c['name']})"
        taken.add(name)
        out.append({**check, "name": name, "interval": min(3600, max(10, interval))})
    return out


def load() -> Settings:
    return Settings(
        host=os.getenv("PIDASH_HOST", "127.0.0.1"),
        port=int(os.getenv("PIDASH_PORT", "9000")),
        docker_url=os.getenv("DOCKER_URL", "http://127.0.0.1:2375"),
        data_dir=Path(os.getenv("DATA_DIR", "data")),
        requests_dir=Path(os.getenv("REQUESTS_DIR", "actions/requests")),
        results_dir=Path(os.getenv("RESULTS_DIR", "actions/results")),
        allowed_logins=_list("ALLOWED_LOGINS"),
        require_tailscale=_flag("REQUIRE_TAILSCALE", "1"),
        public_login=_flag("PUBLIC_LOGIN"),
        password_hash=os.getenv("DASH_PASSWORD_HASH", "").strip(),
        public_can_act=_flag("PUBLIC_CAN_ACT"),
        allow_reboot=_flag("ALLOW_REBOOT", "1"),
        allow_restart=_flag("ALLOW_RESTART", "1"),
        telegram_token=os.getenv("TELEGRAM_TOKEN", ""),
        telegram_chat_id=os.getenv("TELEGRAM_CHAT_ID", ""),
        demo=_flag("DEMO"),
        display_name=os.getenv("DISPLAY_NAME", "") or socket.gethostname(),
        services=load_services(os.getenv("SERVICES_FILE")),
        actions_conf=Path(os.getenv("ACTIONS_CONF", "/config/host/actions.conf")),
    )
