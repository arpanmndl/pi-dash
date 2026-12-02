# PI//COMMAND: every command, ready to copy

Built and documented by Arpan Mandal. This file has the same commands as the build guide (Volume 4),
in the same order and under the same section numbers, in plain code blocks so each one copies cleanly.

**Read this first**
- Words like `your-pi.tailXXXX.ts.net`, `you@example.com` and `your-username` are placeholders. Replace them with yours.
- A block labelled **On the Pi** goes in an SSH session to the Pi. **On your Mac** goes in the Mac's Terminal.
- Run blocks top to bottom, one at a time. Where the guide shows expected output or a check, use the guide.
- Never paste a password, token or the contents of `.env` into a chat or a public place.
- This list was built from the guide's text. It was not run line by line on a fresh Pi for this file.

---

# Part 1: Pre-flight

## 1.1 The Pi is healthy

**On the Pi (over SSH):**

```bash
docker compose ls                 # n8n, pihole and alert-bot: all "running"
docker version --format '{{.Server.Version}}'
df -h / | tail -1                 # at least 2 GB free for the new image
tailscale status | head -3        # the Pi is online in your tailnet
```

## 1.4 Local ports are free

**On the Pi (over SSH):**

```bash
sudo ss -ltnp | grep -E ':(9000|2375|8443) ' || echo "all free"
```

## 1.6 Container memory limits

**On the Pi (over SSH):**

```bash
grep -qw memory /sys/fs/cgroup/cgroup.controllers && echo on || echo off   # on = skip the rest
sudo cp /boot/firmware/cmdline.txt /boot/firmware/cmdline.txt.bak
sudo sed -i '1 s/$/ cgroup_enable=memory cgroup_memory=1/' /boot/firmware/cmdline.txt
sudo reboot
```

---

# Part 2: How it works

---

# Part 3: Try it on your Mac

## 3.1 Unzip and install

**On your Mac:**

```bash
mkdir -p ~/code && cd ~/code
unzip ~/Downloads/pi-dash.zip         # creates ~/code/pi-dash
cd pi-dash
uv sync                               # Python 3.13 and the pinned libraries from uv.lock
```

## 3.2 Run the tests

**On your Mac:**

```bash
uv run pytest
uv run ruff check . && uv run ruff format --check .
```

## 3.3 Demo mode: the real page, on your Mac

**On your Mac:**

```bash
DEMO=1 REQUIRE_TAILSCALE=0 uv run python -m pidash
```

## 3.4 A private repo with signed commits

**On your Mac:**

```bash
ls ~/.ssh/id_ed25519.pub              # "No such file"? make a key, next line
ssh-keygen -t ed25519 -C "you@example.com"   # skip if the file above exists
git config --global gpg.format ssh
git config --global user.signingkey ~/.ssh/id_ed25519.pub
pbcopy < ~/.ssh/id_ed25519.pub        # copies the public key
```

**On your Mac:**

```bash
uv tool install pre-commit            # once per Mac; skip if `pre-commit --version` already works
git init -b main
pre-commit install                    # secret scan and lint before every commit
git add . && git commit -S -m "pi-dash 1.2.0"
git remote add origin git@github.com:your-username/pi-dash.git
git push -u origin main
git tag -a v1.2.0 -m "first release" && git push --tags
```

---

# Part 4: Deploy on the Pi

## 4.1 A read-only deploy key

**On the Pi (over SSH):**

```bash
ssh-keygen -t ed25519 -f ~/.ssh/pi-dash-deploy -N "" -C "pi-dash deploy key (pi)"
cat ~/.ssh/pi-dash-deploy.pub            # copy this one line
```

File `~/.ssh/config` (add at the end)

```
Host github-pi-dash
  HostName github.com
  User git
  IdentityFile ~/.ssh/pi-dash-deploy
  IdentitiesOnly yes
```

**On the Pi (over SSH):**

```bash
sudo mkdir -p /docker/pi-dash && sudo chown $USER:$USER /docker/pi-dash
git clone github-pi-dash:your-username/pi-dash.git /docker/pi-dash
cd /docker/pi-dash && git log --oneline -1
```

## 4.2 Settings: `.env`

**On the Pi (over SSH):**

```bash
cp .env.example .env && chmod 600 .env
nano .env
```

File `/docker/pi-dash/.env` (the line to change)

```
ALLOWED_LOGINS=you@example.com     # your exact Tailscale login from 1.2
```

## 4.3 Tell it what to check: `services.json`

**On the Pi (over SSH):**

```bash
docker ps --format 'table {{.Names}}\t{{.Ports}}'
```

## 4.4 A data folder it can write to

**On the Pi (over SSH):**

```bash
mkdir -p data && sudo chown 10002:10002 data
```

## 4.5 Build and start

**On the Pi (over SSH):**

```bash
docker compose up -d --build        # the first build takes a few minutes on the Pi
docker compose ps
```

**On the Pi (over SSH):**

```bash
curl -s http://127.0.0.1:9000/api/healthz; echo
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:9000/
curl -s -o /dev/null -w '%{http_code}\n' -X POST http://127.0.0.1:2375/containers/pi-dash/restart
```

---

# Part 5: Install the power helper

## 5.2 Choose what may be restarted

File `/docker/pi-dash/host/actions.conf`:

```
allow_reboot = yes
restartable = n8n, pihole, alert-bot
```

## 5.3 Install

**On the Pi (over SSH):**

```bash
sudo bash host/install-host-helper.sh
```

## 5.4 Prove the watcher works

**On the Pi (over SSH):**

```bash
echo '{}' | sudo tee /var/lib/pi-dash/requests/test.json >/dev/null
sleep 2; sudo ls /var/lib/pi-dash/requests; journalctl -u pi-dash-actions -n 3 --no-pager
```

## 5.5 Change the list later

**On the Pi (over SSH):**

```bash
sudo nano /etc/pi-dash/actions.conf
```

---

# Part 6: Reach it from anywhere

## 6.1 Turn on Serve for port 8443

**On the Pi (over SSH):**

```bash
sudo tailscale serve --bg --https=8443 http://127.0.0.1:9000
tailscale serve status
```

## 6.3 The first real restart

**On the Pi (over SSH):**

```bash
journalctl -u pi-dash-actions --since "5 min ago" --no-pager | tail -2
```

## 6.5 Optional: open it on devices without Tailscale

*1. Make your password line*

**On the Pi (over SSH):**

```bash
cd /docker/pi-dash
docker compose run --rm --no-deps pi-dash python -m pidash.passwd
```

*2. Put it in `.env`*

**On the Pi (over SSH):**

```bash
nano .env
```

File `.env` (add these lines)

```
PUBLIC_LOGIN=1
DASH_PASSWORD_HASH=scrypt:16384:8:1:…the rest of your line…
PUBLIC_CAN_ACT=0
```

*3. Restart it*

**On the Pi (over SSH):**

```bash
docker compose up -d
docker compose logs --tail 5 pi-dash
```

*4. Turn Funnel on for port 8443*

**On the Pi (over SSH):**

```bash
sudo tailscale funnel --bg --https=8443 http://127.0.0.1:9000
tailscale funnel status
```

*5. Prove it, from outside*

**On your Mac:**

```bash
URL=https://your-pi.tailXXXX.ts.net:8443
curl -sw '%{http_code}\n' -o /dev/null $URL/api/snapshot
curl -sw '%{http_code}\n' -o /dev/null -H 'Tailscale-User-Login: you@example.com' $URL/api/snapshot
```

---

# Part 7: Use the dashboard

## 7.6 Alerts and Telegram

File `/docker/pi-dash/.env` (two lines)

```
TELEGRAM_TOKEN=paste-the-alert-bot-token
TELEGRAM_CHAT_ID=your-chat-id
```

**On the Pi (over SSH):**

```bash
docker compose up -d
```

---

# Part 8: Add more later

## 8.2 Give it a check with labels

File `/docker/portfolio/compose.yaml` (example)

```
services:
  portfolio:
    image: nginx:alpine
    container_name: portfolio
    restart: unless-stopped
    ports:
      - "8080:80"                         # the port your app already uses
    mem_limit: 64m
    labels:
      pidash.check: "http://127.0.0.1:8080/"
      pidash.name: "Portfolio site"
      pidash.interval: "60"
```

**On the Pi (over SSH):**

```bash
cd /docker/portfolio && docker compose up -d
```

## 8.3 Or add a line to `services.json`

File `/docker/pi-dash/services.json` (one more line in the list)

```
  {"name": "Router", "type": "http", "url": "http://router-address/", "interval": 60}
```

**On the Pi (over SSH):**

```bash
cd /docker/pi-dash && docker compose restart pi-dash
```

## 8.4 Allow restarts from the page

**On the Pi (over SSH):**

```bash
sudo nano /etc/pi-dash/actions.conf
```

File `/etc/pi-dash/actions.conf`:

```
allow_reboot = yes
restartable = n8n, pihole, alert-bot, portfolio
```

---

# Part 9: Security and privacy

---

# Part 10: Go-live checklist

---

# Part 11: Maintenance and updates

## 11.2 Update day (monthly)

**On your Mac:**

```bash
cd ~/code/pi-dash
uv lock --upgrade && uv sync          # newest versions pyproject.toml allows
uv run pytest && uv run ruff check .  # must stay green
pre-commit autoupdate
git add . && git commit -S -m "chore: monthly dependency update"
git tag -a v1.2.1 -m "monthly update" && git push --follow-tags
```

**On the Pi (over SSH):**

```bash
cd /docker/pi-dash
git pull
docker compose pull socket-proxy      # the proxy image, newest release
docker compose up -d --build
docker image prune -f                 # removes old, unused image layers
```

**On the Pi (over SSH):**

```bash
sudo bash host/install-host-helper.sh
```

## 11.3 Rollback in one line

**On the Pi (over SSH):**

```bash
cd /docker/pi-dash
git checkout v1.2.0 && docker compose up -d --build     # your last good tag
```

## 11.5 Remove it completely

**On the Pi (over SSH):**

```bash
sudo tailscale funnel --https=8443 off     # only if you did 6.5
sudo tailscale serve --https=8443 off
cd /docker/pi-dash && docker compose down --rmi all
sudo systemctl disable --now pi-dash-actions.path
sudo rm /etc/systemd/system/pi-dash-actions.path /etc/systemd/system/pi-dash-actions.service
sudo systemctl daemon-reload
sudo rm -r /usr/local/lib/pi-dash /etc/pi-dash /var/lib/pi-dash
```

---

# Part 12: Troubleshooting and Plan B

**On the Pi (over SSH):**

```bash
docker compose ls                       # every stack: running?
docker stats --no-stream                # CPU and memory per container
vcgencmd measure_temp; vcgencmd get_throttled    # throttled=0x0 is perfect
df -h /; free -h; uptime
sudo reboot                             # last resort
```

---

# Part 13: Golden rules and what's next
