#!/usr/bin/env bash
# Record a raw IQ recording of a satellite pass with an RTL-SDR.
#
# Usage: scripts/record_pass.sh MINUTES [NAME]
#   e.g. scripts/record_pass.sh 13 meteor_n24
#
# Writes NAME_YYYYMMDD_HHMM.u8 (unsigned 8-bit IQ) to $RECORD_DIR (default ~/recordings).
# Size: about 245 MB per minute at 2.048 MS/s. Runs in the foreground; use nohup to detach.
set -euo pipefail

MINUTES="${1:?usage: record_pass.sh MINUTES [NAME]}"
NAME="${2:-pass}"

# Settings: config/station.env if present, otherwise the example defaults
HERE="$(cd "$(dirname "$0")/.." && pwd)"
if [ -f "$HERE/config/station.env" ]; then
  source "$HERE/config/station.env"
else
  source "$HERE/config/station.env.example"
fi

RECORD_DIR="${RECORD_DIR:-$HOME/recordings}"
mkdir -p "$RECORD_DIR"
OUT="$RECORD_DIR/${NAME}_$(date +%Y%m%d_%H%M).u8"

echo "Recording ${MINUTES} min at ${CENTRE_HZ} Hz, ${SAMPLE_RATE} S/s, gain ${GAIN_DB} dB -> $OUT"
timeout "${MINUTES}m" rtl_sdr -f "$CENTRE_HZ" -s "$SAMPLE_RATE" -g "$GAIN_DB" "$OUT" || true
ls -lh "$OUT"
