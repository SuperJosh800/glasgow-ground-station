#!/usr/bin/env python3
"""One line per recorded pass: when, how high, where, how strong, decoded or not.

Usage: python3 scripts/summary.py [folder]
  folder defaults to ~/ground-station-data/recordings (the laptop copy).
  On the Pi use ~/recordings.
"""
import glob
import json
import os
import sys

folder = os.path.expanduser(sys.argv[1] if len(sys.argv) > 1 else "~/ground-station-data/recordings")
rows = []
for path in sorted(glob.glob(os.path.join(folder, "*", "pass.json"))):
    try:
        d = json.load(open(path))
    except (OSError, ValueError) as e:
        print(f"could not read {path}: {e}")
        continue
    sig = d.get("signal") or {}
    dec = d.get("decode") or {}
    if dec.get("ran"):
        result = f"decoded, {len(dec.get('images', []))} images" if dec.get("ok") else "decode FAILED"
    else:
        result = dec.get("reason", "-")
    peak = sig.get("peak_snr_db")
    rows.append((d.get("rise", "")[:16].replace("T", " "), d.get("satellite", "?").replace("METEOR-", ""),
                 d.get("max_elevation_deg", 0), d.get("peak_dir", "?"),
                 "-" if peak is None else f"{peak:.1f}", result))

if not rows:
    print(f"no passes found in {folder}")
    sys.exit()
print(f"{'rise (UTC)':<17} {'sat':<6} {'max el':>6}  {'peak dir':<8} {'peak dB':>7}  result")
for r in rows:
    print(f"{r[0]:<17} {r[1]:<6} {r[2]:>5.0f}°  {r[3]:<8} {r[4]:>7}  {r[5]}")
