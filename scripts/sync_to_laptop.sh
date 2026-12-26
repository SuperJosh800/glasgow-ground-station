#!/usr/bin/env bash
# Move finished recordings from the Pi to the laptop, freeing the SD card.
#
# Usage: scripts/sync_to_laptop.sh
# Needs LAPTOP (e.g. superjosh8000@192.168.0.50) in config/station.env,
# and passwordless SSH from the Pi to the laptop (ssh-copy-id).
# Files are only deleted from the Pi after rsync has copied them successfully.
set -euo pipefail

HERE="$(cd "$(dirname "$0")/.." && pwd)"
if [ -f "$HERE/config/station.env" ]; then source "$HERE/config/station.env"; fi
RECORD_DIR="${RECORD_DIR:-$HOME/recordings}"
RECORD_DIR="${RECORD_DIR/#\~/$HOME}"
LAPTOP_DIR="${LAPTOP_DIR:-ground-station-data/recordings}"
: "${LAPTOP:?set LAPTOP=user@laptop-ip in config/station.env}"

# never move a file that rtl_sdr is still writing
if pgrep -x rtl_sdr > /dev/null; then
  echo "rtl_sdr is recording, not syncing now"
  exit 0
fi

ssh -o BatchMode=yes "$LAPTOP" "mkdir -p '$LAPTOP_DIR'"
rsync -av --partial --remove-source-files \
  --include='*.u8' --include='*.json' --exclude='*' \
  "$RECORD_DIR/" "$LAPTOP:$LAPTOP_DIR/"
