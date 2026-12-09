#!/usr/bin/env bash
# Zenvio — yangi Ubuntu serverni bir marta sozlash (Eskiz VPS 2, 2 GB).
# Ishlatish: sudo bash scripts/server_setup.sh            (nginx + certbot rejimi)
#           sudo bash scripts/server_setup.sh --cloudflare (Cloudflare Tunnel rejimi)
set -euo pipefail

CLOUDFLARE_MODE=0
if [[ "${1:-}" == "--cloudflare" ]]; then
  CLOUDFLARE_MODE=1
fi

echo "==> Tizimni yangilash"
apt-get update -y && apt-get upgrade -y
apt-get install -y curl unzip ufw

echo "==> 2 GB swap (zaxira xotira)"
if ! swapon --show | grep -q /swapfile; then
  fallocate -l 2G /swapfile
  chmod 600 /swapfile
  mkswap /swapfile
  swapon /swapfile
  echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

echo "==> Docker o'rnatish"
if ! command -v docker >/dev/null; then
  curl -fsSL https://get.docker.com | sh
fi
systemctl enable --now docker

ufw allow OpenSSH
if [[ "$CLOUDFLARE_MODE" == "1" ]]; then
  # Tunnel chiquvchi ulanish ishlatadi: 80/443 portlarini ochish shart emas.
  echo "==> Firewall: faqat SSH ochiq (Cloudflare Tunnel rejimi)"
else
  echo "==> Firewall: SSH, HTTP, HTTPS ochiq"
  ufw allow 80/tcp
  ufw allow 443/tcp
fi
ufw --force enable

if [[ "$CLOUDFLARE_MODE" == "1" ]]; then
  echo "==> Tayyor. Endi: cd /opt/zenvio && docker compose -f compose.yaml -f compose.cloudflare.yaml up -d --build"
else
  echo "==> Tayyor. Endi: cd /opt/zenvio && docker compose up -d --build"
fi
