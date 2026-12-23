#!/usr/bin/env bash
set -euo pipefail

# Create dedicated non-root system user
if ! id -u ephor >/dev/null 2>&1; then
  useradd --system --home /opt/ephor --shell /usr/sbin/nologin ephor
fi

mkdir -p /etc/ephor /var/backups/ephor
chown -R ephor:ephor /opt/ephor /etc/ephor /var/backups/ephor

if [ -f /etc/ephor/config.env ]; then
  chmod 600 /etc/ephor/config.env
  chown ephor:ephor /etc/ephor/config.env
fi

if command -v systemctl >/dev/null 2>&1; then
  systemctl daemon-reload || true
  systemctl enable ephor.service || true
  systemctl enable ephor-pg-backup.timer || true
fi

echo "Ephor installed in /opt/ephor. Edit /etc/ephor/config.env and run: systemctl start ephor"
