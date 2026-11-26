#!/usr/bin/env bash
# Ejecutar UNA VEZ en la EC2 (con sudo) si el servidor se queda sin respuesta al compilar.
# Añade 2 GB de swap: cuando se acaba la RAM, el kernel usa disco en vez de matar SSH/nginx.
#
#   sudo ./scripts/setup-server-swap.sh
set -euo pipefail

SWAPFILE="${SWAPFILE:-/swapfile}"
SWAP_GB="${SWAP_GB:-2}"

if swapon --show 2>/dev/null | grep -q "$SWAPFILE"; then
  echo "Swap ya activo en $SWAPFILE"
  swapon --show
  exit 0
fi

if [[ "$(id -u)" -ne 0 ]]; then
  echo "Ejecuta con sudo: sudo $0" >&2
  exit 1
fi

echo "→ Creando swap de ${SWAP_GB}G en $SWAPFILE ..."
fallocate -l "${SWAP_GB}G" "$SWAPFILE" || dd if=/dev/zero of="$SWAPFILE" bs=1M count=$((SWAP_GB * 1024)) status=progress
chmod 600 "$SWAPFILE"
mkswap "$SWAPFILE"
swapon "$SWAPFILE"

if ! grep -qF "$SWAPFILE" /etc/fstab 2>/dev/null; then
  echo "$SWAPFILE none swap sw 0 0" >> /etc/fstab
fi

echo "→ Swap activo:"
swapon --show
free -h
