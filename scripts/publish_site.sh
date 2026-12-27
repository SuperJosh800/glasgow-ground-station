#!/usr/bin/env bash
# Build the website from the laptop's pass folders and deploy it to Cloudflare Pages.
#
# Usage: scripts/publish_site.sh            (run it from cron every 15 min, see README)
#        DRY_RUN=1 scripts/publish_site.sh  (build only, don't deploy)
#
# Cloudflare login: either an existing `wrangler login` on this machine, or a file
# ~/.config/ground-station/cloudflare.env (NEVER in the repo) with:
#   CLOUDFLARE_API_TOKEN=...      a token with "Cloudflare Pages: Edit" permission
#   CLOUDFLARE_ACCOUNT_ID=...
# Deploys only when a pass was added or changed, or every 6 h to refresh the
# upcoming-pass predictions, to stay well inside Cloudflare's deploy limits.
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
DATA="${DATA_DIR:-$HOME/ground-station-data/recordings}"
OUT="${SITE_DIR:-$HOME/gs-site}"
PROJECT="${CF_PROJECT:-glasgow-ground-station}"
STATE="$HOME/.cache/ground-station"
mkdir -p "$STATE"

python3 "$REPO/scripts/build_site.py" --out "$OUT" "$DATA" "$REPO/passes"

# fingerprint of everything except the upcoming-pass predictions
new=$(cd "$OUT" && find . -type f ! -path ./data/upcoming.json -printf '%P %s\n' | sort | sha256sum | cut -d' ' -f1)
old=$(cat "$STATE/site.hash" 2>/dev/null || true)
age=$(( $(date +%s) - $(stat -c %Y "$STATE/site.hash" 2>/dev/null || echo 0) ))
if [ "$new" = "$old" ] && [ "$age" -lt 21600 ]; then
  echo "$(date '+%F %T') no new passes, not deploying"
  exit 0
fi

if [ -n "${DRY_RUN:-}" ]; then
  echo "$(date '+%F %T') DRY_RUN: would deploy $OUT to Cloudflare Pages project $PROJECT"
  exit 0
fi

# use the token file if there is one; otherwise wrangler uses an existing login
# (wrangler login) or CLOUDFLARE_API_TOKEN already set in the environment
if [ -f "$HOME/.config/ground-station/cloudflare.env" ]; then
  set -a; source "$HOME/.config/ground-station/cloudflare.env"; set +a
fi
npx --yes wrangler pages deploy "$OUT" --project-name="$PROJECT" --branch=main --commit-dirty=true
echo "$new" > "$STATE/site.hash"
echo "$(date '+%F %T') deployed"
