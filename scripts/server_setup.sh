#!/usr/bin/env bash
# Zenvio — yangi Ubuntu serverni bir marta sozlash (Eskiz VPS 2, 2 GB).
# Ishlatish: sudo bash scripts/server_setup.sh
set -euo pipefail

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

echo "==> Firewall: faqat SSH, HTTP, HTTPS ochiq"
ufw allow OpenSSH
ufw allow 80/tcp
ufw allow 443/tcp
ufw --force enable

echo "==> Tayyor. Endi: cd /opt/zenvio && docker compose up -d --build"
