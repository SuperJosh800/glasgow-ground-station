#!/usr/bin/env bash
# Move finished passes from the Pi to the laptop, freeing the SD card.
#
# Usage: scripts/sync_to_laptop.sh
# Needs LAPTOP (e.g. superjosh8000@192.168.0.5) in config/station.env,
# and passwordless SSH from the Pi to the laptop (ssh-copy-id).
# Files are only deleted from the Pi after rsync has copied them successfully.
set -euo pipefail

HERE="$(cd "$(dirname "$0")/.." && pwd)"
if [ -f "$HERE/config/station.env" ]; then source "$HERE/config/station.env"; fi
RECORD_DIR="${RECORD_DIR:-$HOME/recordings}"
RECORD_DIR="${RECORD_DIR/#\~/$HOME}"
LAPTOP_DIR="${LAPTOP_DIR:-ground-station-data/recordings}"
: "${LAPTOP:?set LAPTOP=user@laptop-ip in config/station.env}"

# never move files while rtl_sdr is recording or SatDump is decoding
if pgrep -x rtl_sdr > /dev/null || pgrep -f "satdump pipeline" > /dev/null; then
  echo "recording or decoding in progress, not syncing now"
  exit 0
fi

ssh -o BatchMode=yes "$LAPTOP" "mkdir -p '$LAPTOP_DIR'"
# everything except the recorder's own log and orbit files
rsync -av --partial --remove-source-files \
  --exclude='auto_record.log' --exclude='tle_*.txt' --exclude='*.u8.part' \
  "$RECORD_DIR/" "$LAPTOP:$LAPTOP_DIR/"
# rsync leaves the emptied pass folders behind; tidy them up
find "$RECORD_DIR" -mindepth 1 -type d -empty -delete
