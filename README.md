# pi-dash · PI//COMMAND

A private, live dashboard for a Raspberry Pi and its Docker containers: services up or down, CPU, memory,
temperature and throttling, disk, network, every container's usage and logs, alerts, and a reboot button
that asks once before it acts. Retro pixel look with a modern finish, dark and light. Green is fine, amber is
near a limit, red is failing, blue is information, violet is stopped on purpose, grey is waiting.
Reached only through Tailscale.

## What runs where

| Piece | Where | Rights |
|---|---|---|
| `pi-dash` (this app) | Docker, host network, listens on `127.0.0.1:9000` | Non-root user 10002, read-only files, no capabilities |
| `socket-proxy` | Docker, `127.0.0.1:2375` | Read-only (GET) access to the Docker API |
| `pi-dash-actions` | systemd on the Pi, runs as root when a request file appears | Reboot, or restart a container named in `/etc/pi-dash/actions.conf` |
| Tailscale Serve | the Pi's `tailscaled` | Publishes `https://<pi>.<tailnet>.ts.net:8443` to your tailnet only |

## Set up (summary; the full guide has every step)

On the Pi, in this folder:

    cp .env.example .env && chmod 600 .env      # set ALLOWED_LOGINS to your Tailscale login
    mkdir -p data && sudo chown 10002:10002 data
    sudo bash host/install-host-helper.sh       # the reboot/restart helper
    docker compose up -d --build
    sudo tailscale serve --bg --https=8443 http://127.0.0.1:9000

Then open `https://<your-pi>.<your-tailnet>.ts.net:8443` on any device signed in to your tailnet.

## Adding things later

New containers appear by themselves: pi-dash lists everything Docker runs. For a health check, either add a
line to `services.json` (then `docker compose restart pi-dash`), or put labels on the new container:

    labels:
      pidash.check: "http://127.0.0.1:8080/"   # or tcp://127.0.0.1:5432, or container
      pidash.name: "Portfolio site"            # optional, default: the container name
      pidash.interval: "60"                    # optional, seconds (10 to 3600), default 30

To allow restarts from the page, add the name to `/etc/pi-dash/actions.conf` (root-owned, read fresh each time).

## Light on the Pi

With a page open: host stats every 2 s, Docker every 5 s. With nobody watching: every 5 s and 15 s, and no
process list. A page in a background tab disconnects after 10 s. Every viewer shares one JSON snapshot per tick.

## Try it anywhere first (fake containers, real host stats)

    DEMO=1 REQUIRE_TAILSCALE=0 uv run python -m pidash    # then open http://127.0.0.1:9000

## Develop

    uv sync
    uv run pytest
    uv run ruff check . && uv run ruff format --check .

See SECURITY.md for the security model and what is never collected.
