#!/bin/bash
# Installs the pi-dash action helper on the Pi. Run once with sudo from the pi-dash folder:
#   sudo ./host/install-host-helper.sh
set -euo pipefail
cd "$(dirname "$0")"
DASH_UID=10002

install -d -m 0755 /usr/local/lib/pi-dash /etc/pi-dash
install -m 0755 pi-dash-actions.py /usr/local/lib/pi-dash/pi-dash-actions.py
[ -f /etc/pi-dash/actions.conf ] || install -m 0644 actions.conf /etc/pi-dash/actions.conf

# requests: the dashboard (uid 10002) may write here; results: it may only read
install -d -m 0755 -o root -g root /var/lib/pi-dash
install -d -m 0770 -o root -g "$DASH_UID" /var/lib/pi-dash/requests
install -d -m 0750 -o root -g "$DASH_UID" /var/lib/pi-dash/results

install -m 0644 pi-dash-actions.path pi-dash-actions.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now pi-dash-actions.path
systemctl status pi-dash-actions.path --no-pager | head -5
echo "pi-dash action helper installed. Edit /etc/pi-dash/actions.conf to change what is allowed."
