# Security and privacy model

**Who can open it.** The app listens on `127.0.0.1` only. Tailscale Serve is the only way in, and it
adds the signed-in user's login (`Tailscale-User-Login`) to each request, removing any copy a client
tries to send. With `REQUIRE_TAILSCALE=1`, requests without that header get 403. Only logins in
`ALLOWED_LOGINS` (plus optional `VIEW_LOGINS`, view only) can open the page. Tailscale Funnel
(public) is off unless you turn it on for port 8443 and set `PUBLIC_LOGIN=1` (see below).

**The optional password login.** With `PUBLIC_LOGIN=1`, a visitor with no Tailscale identity gets a
sign-in page instead of a 403. The password is kept only as a scrypt hash (`DASH_PASSWORD_HASH`).
A correct password sets a signed cookie (HttpOnly, Secure, SameSite=Strict, 12 hours); a new
password signs every browser out. Five wrong tries per visitor, or 30 in all, block sign-in for 15
minutes. This login can only look unless `PUBLIC_CAN_ACT=1`. Tailscale users never see it.

**Who can change anything.** Reboot, container restart and alert settings need a login in
`ALLOWED_LOGINS`, a custom `X-Pi-Dash` header and a same-origin `Origin` (blocks cross-site
requests). Reboot and restart open one confirmation dialog (Cancel has the focus, so Enter alone
does nothing); the request carries a confirm field the server checks. Reboot: once every 10 minutes;
restart: once per container every 30 seconds. The page greys out containers that aren't in
`actions.conf`.

**What the container can do.** It reads Docker through a proxy that only allows GET requests
(`POST=0`), and keeps only `pidash.*` labels from what it reads. It can read `/etc/pi-dash` (the
restart list) through a read-only mount. It runs as user 10002 with a read-only file system, no
Linux capabilities and `no-new-privileges`. It cannot reboot anything itself: it writes a small JSON
request file.

**The root helper.** `pi-dash-actions.py` runs only when a request file appears. It opens files
without following symlinks, accepts only files owned by uid 10002, under 1 KB, less than 2 minutes
old, whose id matches the file name, and only the actions `reboot` and `restart <name>` for names
listed in `/etc/pi-dash/actions.conf`. It calls `systemctl` and `docker` with fixed arguments, never
a shell.

**Never collected or shown.** Container environment variables, process command lines, request bodies
in logs. Log lines are displayed with `textContent`, never as HTML. The page loads nothing from
other sites (fonts are bundled) and sends a strict Content-Security-Policy.

**Kept on the Pi.** One-minute averages, check results and events for 7 days in `data/pidash.db`.
Container logs are read live from Docker and not stored.

**Known trade-offs.** `pid: host` lets the app see process names and usage on the host. Any local
process on the Pi can reach `127.0.0.1:2375` (read-only Docker API) and `127.0.0.1:9000`. Anyone you
add to your tailnet, or share the Pi with, gets a Tailscale identity: keep `ALLOWED_LOGINS` short.
With Funnel on, the sign-in page is reachable by anyone on the internet and the password is the only
lock: use a long, unique one.
