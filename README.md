# pi-dash · PI//COMMAND

**A private, live dashboard for a Raspberry Pi and the Docker containers on it.**
One page shows what is up, what is busy and what is close to a limit. By default it is reachable only through
[Tailscale](https://tailscale.com), and it exposes no port to the internet. An optional password login (off by default) lets you open a view-only page on devices without Tailscale, using Tailscale Funnel.

![Home screen: status banner, CPU, memory, temperature, disk, network and uptime tiles, and a row of service checks](docs/home.png)

<p align="center">
  <img src="docs/phone.png" alt="The same dashboard on a phone, with a bottom tab bar" height="420">
  &nbsp;&nbsp;
  <img src="docs/confirm.png" alt="The reboot confirmation dialog: what will happen, then Cancel or Reboot now" height="420">
</p>

## What you get

- **Home:** a banner that says "all good" or "3 things near a limit", tiles for CPU, memory, temperature, disk, network and uptime, and every service check at a glance. Tap anything to drill down.
- **System:** live charts with the alert limits drawn on them, top processes, throttling flags, and per-interface network.
- **Containers:** every container Docker runs, with status, CPU, memory against its limit, restarts, and live logs you can filter.
- **Service checks:** HTTP, TCP, DNS, container and network-interface checks with response times and 24-hour uptime.
- **Alerts:** rules with a hold time that fire once and resolve once, a history of events, and optional Telegram messages.
- **Reboot and restart that ask once:** one confirmation dialog that says exactly what will happen, then it goes. Restarts only work for containers you put on a list.
- **Looks:** pixel fonts with a modern finish, dark and light, tooltips after a short pause, animations that respect "reduce motion".

### What the colours mean

Colour is never the only signal: every status also has an icon and a word.

| Colour | Meaning | Default trigger |
|---|---|---|
| Green | OK | Inside its limits |
| Amber | Near a limit | Temperature from 65 °C, CPU from 72%, disk from 75%, a service slower than 1 s |
| Red | Failing | At the alert limit (75 °C, 90% CPU, 85% disk), a failed check, a crashed container |
| Blue | Information | Traffic, starting up, your own actions |
| Violet | Stopped on purpose | A container that exited cleanly |
| Grey | Waiting | No data yet, or switched off |

Red follows your alert rules, so if you change a limit, the colours follow.

### Keyboard

`1` to `6` switch pages · `/` search · `t` theme · `p` pause · `?` help · `Esc` closes a dialog or tooltip.

## How it fits together

```mermaid
flowchart TB
    phone["Your phone or laptop<br/>signed in to your tailnet"] --> serve["Tailscale Serve<br/>HTTPS :8443, tailnet only"]
    serve --> dash["pi-dash<br/>127.0.0.1:9000<br/>non-root, read-only files"]
    dash --> proxy["socket-proxy<br/>127.0.0.1:2375<br/>GET requests only"]
    proxy --> docker[("Docker")]
    dash -. "request file" .-> helper["pi-dash-actions<br/>root helper, run by systemd"]
    helper -. "reboot, or restart<br/>an allowed container" .-> docker
```

| Piece | Where it runs | What it may do |
|---|---|---|
| `pi-dash` (this app) | Docker, host network, listens on `127.0.0.1:9000` | Read stats. Runs as user 10002 with read-only files and no capabilities. |
| `socket-proxy` | Docker, `127.0.0.1:2375` | Reads the Docker API, GET requests only. It can look but never change anything. |
| `pi-dash-actions` | systemd on the Pi, wakes when a request file appears | Reboot, or restart a container named in `/etc/pi-dash/actions.conf`. Nothing else. |
| Tailscale Serve | the Pi's `tailscaled` | Publishes `https://<pi>.<tailnet>.ts.net:8443` to your own devices only. |

Only the logins in `ALLOWED_LOGINS` can reboot, restart or change alerts. See [SECURITY.md](SECURITY.md) for the full model, including what is never collected.

## Try it first (fake containers, real host stats)

You don't need a Pi for this. On a Mac or Linux machine with [uv](https://docs.astral.sh/uv/) installed:

```bash
uv sync
DEMO=1 REQUIRE_TAILSCALE=0 uv run python -m pidash
```

Open <http://127.0.0.1:9000>. The CPU, memory, disk and network numbers are your machine's own. The containers, service checks and temperature are made up, and the header says **DEMO**. One fake container is near its memory limit and one website is slow on purpose, so you can see amber. Reboot and restart go through every step but do nothing. Stop it with `Ctrl+C`.

> `REQUIRE_TAILSCALE=0` switches the login check off. Use it only for a few minutes on your own machine, never on the Pi.

## Install on the Pi

You need a Raspberry Pi with Docker, Tailscale signed in, and MagicDNS and HTTPS certificates switched on in the Tailscale admin console. On the Pi, in this folder:

```bash
cp .env.example .env && chmod 600 .env      # set ALLOWED_LOGINS to your exact Tailscale login
mkdir -p data && sudo chown 10002:10002 data
sudo bash host/install-host-helper.sh       # the reboot and restart helper (read it first)
docker compose up -d --build
sudo tailscale serve --bg --https=8443 http://127.0.0.1:9000
```

Then open `https://<your-pi>.<your-tailnet>.ts.net:8443` on any device signed in to your tailnet.

Settings live in `.env` (see [`.env.example`](.env.example): allowed logins, view-only logins, a display name, optional Telegram alerts). Never commit `.env`.

## Adding more later

New containers show up by themselves: pi-dash lists everything Docker runs, with CPU, memory, logs and a "stopped" alert. **No code changes and no rebuild.** There are three levels:

**1. Nothing to do.** The container appears on the Containers page.

**2. Add a health check.** Put two labels on the new container:

```yaml
labels:
  pidash.check: "http://127.0.0.1:8080/"    # or tcp://127.0.0.1:5432, or container
  pidash.name: "Portfolio site"             # optional; default is the container name
  pidash.interval: "60"                     # optional; seconds, 10 to 3600, default 30
  pidash.expect: "200-399"                  # optional; accepted HTTP status range
```

Or add a line to [`services.json`](services.json) and run `docker compose restart pi-dash` (`up -d` does not re-read that file). Use `127.0.0.1` and the port published on the Pi, because pi-dash runs on the host network and cannot resolve container names.

**3. Allow restarts from the page.** Add the exact container name to `restartable` in `/etc/pi-dash/actions.conf` on the Pi. The file is owned by root and read fresh every time, so the dashboard can never edit its own permissions. Until a name is on the list, its restart button stays faded with a tooltip that says why.

## Devices without Tailscale (optional)

Off by default. Set `PUBLIC_LOGIN=1` and a `DASH_PASSWORD_HASH` in `.env`, then turn on Tailscale Funnel for port 8443. Visitors with no Tailscale identity get a sign-in page. The password login is **view-only** unless you set `PUBLIC_CAN_ACT=1`, and five wrong tries from one visitor pause sign-in for 15 minutes. Tailscale devices never see it. Make the hash with `docker compose run --rm --no-deps pi-dash python -m pidash.passwd`. Full steps, with the checks to run from outside, are in section 6.5 of the guide and in `docs/commands.md`.

## Light on the Pi

| Collected | Page open | Nobody watching |
|---|---|---|
| Pi numbers (CPU, memory, temperature, disk, network) | every 2 s | every 5 s |
| Docker usage | every 5 s | every 15 s |
| Top processes | every 6 s | off |
| Alerts | on | still on |

A page in a background tab disconnects after 10 seconds and reconnects when you return. Every open page shares one JSON snapshot per tick. The container is capped at half a CPU and 256 MB (the memory cap needs one Pi setting, in the guide's step 1.6). History is kept as one-minute averages for 7 days in a small SQLite file, written once a minute.

## Develop

```bash
uv sync
uv run pytest                                  # 59 tests, including the security rules
uv run ruff check . && uv run ruff format --check .
pre-commit install                             # secret scan and lint before every commit
```

Stack: Python 3.13, FastAPI with Server-Sent Events, psutil, SQLite, and a vanilla JavaScript front end with no build step. Fonts (JetBrains Mono, Pixelify Sans, Silkscreen) are bundled under their open licences.

```text
pidash/            the app: engine, Docker client, alerts, history, actions, optional login, static UI
host/              the root helper, its systemd units, the actions.conf template
tests/             unit, API, load and host-helper tests
compose.yaml       pi-dash + the read-only socket proxy
services.json      the service checks that are not labels on a container
```

## Status

Version 1.2.0. Built and tested in demo mode (59 automated tests, checked in Chromium). The optional password login is covered by tests and a browser run in demo mode; the Funnel steps in the guide are for you to verify on your own Pi. The step-by-step build guide, Volume 4 of my Raspberry Pi series, covers every command, check and undo.

Built and documented by Arpan Mandal.
