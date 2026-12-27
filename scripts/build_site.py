#!/usr/bin/env python3
"""Build the ground station website from the pass folders.

Usage: python3 scripts/build_site.py [--out DIR] FOLDER [FOLDER ...]
  e.g. python3 scripts/build_site.py --out ~/gs-site ~/ground-station-data/recordings ~/glasgow-ground-station/passes

Every sub-folder with a pass.json becomes a pass on the site. For each one it
makes web-sized JPGs (full size + thumbnail) of the decoded images and the
waterfall, a false-colour composite when channels 1 and 2 are there, and adds
the pass to data/passes.json. It also predicts the next 24 h of passes into
data/upcoming.json. The page itself is site/ in this repo (index.html + the bundled map library).
Images that already exist in the output are not re-made, so re-runs are quick.
"""
import argparse
import glob
import json
import os
import shutil
import sys
from datetime import datetime, timedelta, timezone

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
SITE_SRC = os.path.join(HERE, "..", "site")
CHANNELS = {
    "MSU-MR-1": "Channel 1 · visible",
    "MSU-MR-2": "Channel 2 · near infrared",
    "MSU-MR-3": "Channel 3 · 1.7 µm infrared",
    "MSU-MR-4": "Channel 4 · 3.7 µm infrared",
    "MSU-MR-5": "Channel 5 · 10.8 µm thermal",
    "MSU-MR-6": "Channel 6 · 12 µm thermal",
    "false_colour_221": "False colour (channels 2-2-1)",
}
SATS = {"METEOR-M2 3": 57166, "METEOR-M2 4": 59051}


def to_jpg(src, dst, max_w, quality=85):
    if os.path.exists(dst) and os.path.getmtime(dst) >= os.path.getmtime(src):
        return
    im = Image.open(src)
    im = im.convert("RGB")
    if im.width > max_w:
        im = im.resize((max_w, round(im.height * max_w / im.width)), Image.LANCZOS)
    im.save(dst, quality=quality)


def false_colour(c1_path, c2_path, out_path, northbound):
    """Red + green = channel 2 (near IR), blue = channel 1 (visible), brightened.
    Gaps where either channel has no data stay black (nothing is filled in)."""
    if os.path.exists(out_path):
        return
    c1 = np.asarray(Image.open(c1_path).convert("L"), dtype=np.float32)
    c2 = np.asarray(Image.open(c2_path).convert("L"), dtype=np.float32)
    if c1.shape != c2.shape:
        return
    missing = (c1 <= 2) | (c2 <= 2)
    if missing.mean() > 0.9:
        return

    def stretch(a):
        v = a[~missing]
        lo, hi = np.percentile(v, 1), np.percentile(v, 99.7)
        return np.clip((a - lo) / max(hi - lo, 1), 0, 1) ** 0.6

    rgb = (np.dstack([stretch(c2), stretch(c2), stretch(c1)]) * 255).astype(np.uint8)
    rgb[missing] = 0
    im = Image.fromarray(rgb)
    if northbound:   # the satellite scanned the south end first: turn it north-up
        im = im.rotate(180)
    im.save(out_path)


def find_images(src_dir, meta):
    """Decoded channel images (and any composite already made) for this pass."""
    found = {}
    candidates = [os.path.join(src_dir, p) for p in (meta.get("decode") or {}).get("images", [])]
    candidates += glob.glob(os.path.join(src_dir, "*.png"))
    candidates += glob.glob(os.path.join(src_dir, "decoded", "**", "*.png"), recursive=True)
    for path in candidates:
        key = os.path.splitext(os.path.basename(path))[0]
        if key in CHANNELS and os.path.exists(path) and os.path.getsize(path) > 10_000:
            found.setdefault(key, path)
    return found


def build_pass(src_dir, out_dir):
    meta = json.load(open(os.path.join(src_dir, "pass.json")))
    name = os.path.basename(os.path.normpath(src_dir))
    pdir = os.path.join(out_dir, "passes", name)
    os.makedirs(pdir, exist_ok=True)
    track = meta.get("track") or []
    northbound = len(track) > 1 and track[-1]["lat"] > track[0]["lat"]

    imgs = find_images(src_dir, meta)
    made_fc = False
    if "MSU-MR-1" in imgs and "MSU-MR-2" in imgs and "false_colour_221" not in imgs:
        if not os.path.exists(os.path.join(pdir, "false_colour_221.jpg")):
            fc = os.path.join(pdir, "false_colour_221.png")
            false_colour(imgs["MSU-MR-1"], imgs["MSU-MR-2"], fc, northbound)
            if os.path.exists(fc):
                imgs["false_colour_221"] = fc
        else:
            made_fc = True                 # made on an earlier run, jpgs already there
    images = []
    keys = sorted(set(imgs) | ({"false_colour_221"} if made_fc else set()),
                  key=lambda k: (k != "false_colour_221", k))
    for key in keys:
        if key in imgs:
            to_jpg(imgs[key], os.path.join(pdir, key + ".jpg"), 1600)
            to_jpg(imgs[key], os.path.join(pdir, key + "_thumb.jpg"), 480, 80)
        images.append({"label": CHANNELS[key], "full": f"passes/{name}/{key}.jpg",
                       "thumb": f"passes/{name}/{key}_thumb.jpg"})
    for f in imgs.values():
        if f.startswith(pdir) and f.endswith(".png"):
            os.remove(f)                   # the site only needs the jpgs

    waterfall = None
    for wf in ("waterfall.png", f"{name}.png"):
        if os.path.exists(os.path.join(src_dir, wf)):
            to_jpg(os.path.join(src_dir, wf), os.path.join(pdir, "waterfall.jpg"), 1024, 80)
            waterfall = f"passes/{name}/waterfall.jpg"
            break

    sig = meta.get("signal") or {}
    dec = meta.get("decode") or {}
    peak = sig.get("peak_snr_db")
    return {
        "name": name,
        "satellite": meta.get("satellite"),
        "rise": meta.get("rise"), "peak": meta.get("peak"), "set": meta.get("set"),
        "max_elevation_deg": meta.get("max_elevation_deg"),
        "rise_dir": meta.get("rise_dir"), "peak_dir": meta.get("peak_dir"), "set_dir": meta.get("set_dir"),
        "peak_snr_db": peak,
        # with no real signal the "strongest band" is just noise: don't name a frequency
        "frequency_mhz": sig.get("frequency_mhz") if peak is not None and peak >= 1 else None,
        "decoded": bool(dec.get("ok")),
        "result": ("decoded" if dec.get("ok") else "decode failed") if dec.get("ran") else dec.get("reason", "not decoded"),
        "antenna": meta.get("antenna"),
        "note": meta.get("note"),
        "profile": sig.get("profile") or [],
        "track": [{"lat": p["lat"], "lon": p["lon"], "el": p.get("elevation_deg")} for p in track[::2]],
        "images": images,
        "waterfall": waterfall,
    }


def upcoming(hours=24, min_el=10):
    """Next passes, from fresh orbit data. Uses the rough city-centre coordinates."""
    try:
        from skyfield.api import load, wgs84
    except ImportError:
        return []
    ts = load.timescale()
    here = wgs84.latlon(55.86, -4.25, elevation_m=40)
    t0 = ts.now()
    t1 = ts.from_datetime(t0.utc_datetime() + timedelta(hours=hours))
    out = []
    cache = os.path.expanduser("~/.cache/ground-station")
    os.makedirs(cache, exist_ok=True)
    for name, norad in SATS.items():
        fname = os.path.join(cache, f"tle_{norad}.txt")
        try:
            sat = load.tle_file(f"https://celestrak.org/NORAD/elements/gp.php?CATNR={norad}&FORMAT=TLE",
                                filename=fname, reload=True)[0]
        except Exception:
            if not os.path.exists(fname):
                continue
            sat = load.tle_file(fname)[0]
        times, events = sat.find_events(here, t0, t1, altitude_degrees=0.0)
        rise = peak = None
        for t, e in zip(times, events):
            if e == 0:
                rise = t
            elif e == 1:
                peak = t
            elif e == 2 and rise is not None and peak is not None:
                el = (sat - here).at(peak).altaz()[0].degrees
                if el >= min_el:
                    out.append({"satellite": name, "rise": rise.utc_datetime().isoformat(),
                                "peak": peak.utc_datetime().isoformat(), "set": t.utc_datetime().isoformat(),
                                "max_elevation_deg": round(el, 1)})
                rise = peak = None
    return sorted(out, key=lambda p: p["rise"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folders", nargs="+")
    ap.add_argument("--out", default=os.path.expanduser("~/gs-site"))
    args = ap.parse_args()
    out = os.path.expanduser(args.out)
    os.makedirs(os.path.join(out, "data"), exist_ok=True)

    passes = []
    for folder in args.folders:
        for pj in sorted(glob.glob(os.path.join(os.path.expanduser(folder), "*", "pass.json"))):
            try:
                passes.append(build_pass(os.path.dirname(pj), out))
            except Exception as e:
                print(f"skipping {pj}: {e!r}", file=sys.stderr)
    passes.sort(key=lambda p: p["rise"] or "", reverse=True)

    data = {"generated": datetime.now(timezone.utc).isoformat(), "passes": passes}
    with open(os.path.join(out, "data", "passes.json"), "w") as f:
        json.dump(data, f, separators=(",", ":"))
    with open(os.path.join(out, "data", "upcoming.json"), "w") as f:
        json.dump({"generated": data["generated"], "passes": upcoming()}, f, separators=(",", ":"))
    shutil.copytree(SITE_SRC, out, dirs_exist_ok=True)   # index.html + vendor/ (map library)
    print(f"built {len(passes)} passes into {out}")


if __name__ == "__main__":
    main()
