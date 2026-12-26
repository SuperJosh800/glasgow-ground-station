#!/usr/bin/env python3
"""Record every Meteor-M pass automatically, then move each recording to the laptop.

Usage (on the Pi):
  nohup python3 scripts/auto_record.py > ~/recordings/auto_record.log 2>&1 &
  python3 scripts/auto_record.py --dry-run     # show the next passes, record nothing

Loop:
  1. download fresh orbit data (TLEs), find the next pass above MIN_ELEVATION
  2. sleep until a minute before it rises
  3. record it with rtl_sdr into ~/recordings/
  4. write a .json next to it with the pass details (satellite, max elevation, ...)
     so we can later compare signal strength against elevation and direction
  5. run scripts/sync_to_laptop.sh to move the files off the SD card
Settings come from config/station.env (or station.env.example).
"""
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone

from skyfield.api import load, wgs84

HERE = os.path.dirname(os.path.abspath(__file__))
SATS = {"METEOR-M2 3": 57166, "METEOR-M2 4": 59051}
DRY_RUN = "--dry-run" in sys.argv


def read_config():
    cfg = {}
    for name in ("station.env", "station.env.example"):
        path = os.path.join(HERE, "..", "config", name)
        if os.path.exists(path):
            for line in open(path):
                line = line.strip()
                if "=" in line and not line.startswith("#"):
                    k, v = line.split("=", 1)
                    cfg[k] = v
            break
    return cfg


CFG = read_config()
REC_DIR = os.path.expanduser(CFG.get("RECORD_DIR", "~/recordings"))
MIN_EL = float(CFG.get("MIN_ELEVATION", 10))
CENTRE_HZ = CFG.get("CENTRE_HZ", "137500000")
SAMPLE_RATE = CFG.get("SAMPLE_RATE", "2048000")
GAIN_DB = CFG.get("GAIN_DB", "40")


def log(msg):
    print(f"{datetime.now():%Y-%m-%d %H:%M:%S} {msg}", flush=True)


def compass(az):
    points = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
              "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]
    return points[int((az + 11.25) // 22.5) % 16]


def load_sats(ts):
    """Fresh TLEs from CelesTrak; fall back to the last download if offline."""
    sats = {}
    for name, norad in SATS.items():
        url = f"https://celestrak.org/NORAD/elements/gp.php?CATNR={norad}&FORMAT=TLE"
        fname = os.path.join(REC_DIR, f"tle_{norad}.txt")
        try:
            sats[name] = load.tle_file(url, filename=fname, reload=True)[0]
        except Exception as e:
            log(f"TLE download failed for {name} ({e}), using cached copy")
            sats[name] = load.tle_file(fname)[0]
    return sats


def upcoming_passes(ts, here, sats, hours=24):
    """All passes in the next `hours` that rise above MIN_EL, soonest first."""
    t0 = ts.now()
    t1 = ts.from_datetime(t0.utc_datetime() + timedelta(hours=hours))
    found = []
    for name, sat in sats.items():
        times, events = sat.find_events(here, t0, t1, altitude_degrees=0.0)
        rise = peak = None
        for t, e in zip(times, events):
            if e == 0:
                rise = t
            elif e == 1:
                peak = t
            elif e == 2 and rise is not None and peak is not None:
                el, az_peak = [a.degrees for a in (sat - here).at(peak).altaz()[:2]]
                if el >= MIN_EL:
                    found.append({
                        "satellite": name,
                        "rise": rise.utc_datetime(),
                        "peak": peak.utc_datetime(),
                        "set": t.utc_datetime(),
                        "max_elevation_deg": round(el, 1),
                        "rise_dir": compass((sat - here).at(rise).altaz()[1].degrees),
                        "peak_dir": compass(az_peak),
                        "set_dir": compass((sat - here).at(t).altaz()[1].degrees),
                    })
                rise = peak = None
    return sorted(found, key=lambda p: p["rise"])


def record(p):
    start = p["rise"].astimezone()
    name = f"{start:%Y%m%d_%H%M}_{p['satellite'].replace('METEOR-', '').replace(' ', '-')}_{p['max_elevation_deg']:.0f}deg"
    base = os.path.join(REC_DIR, name)
    seconds = int((p["set"] - datetime.now(timezone.utc)).total_seconds()) + 60
    log(f"recording {name} for {seconds}s")
    subprocess.run(["timeout", str(seconds), "rtl_sdr", "-f", CENTRE_HZ, "-s", SAMPLE_RATE,
                    "-g", GAIN_DB, base + ".u8"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    meta = dict(p, centre_hz=int(CENTRE_HZ), sample_rate=int(SAMPLE_RATE), gain_db=float(GAIN_DB),
                file=name + ".u8", size_bytes=os.path.getsize(base + ".u8") if os.path.exists(base + ".u8") else 0)
    for k in ("rise", "peak", "set"):
        meta[k] = p[k].isoformat()
    with open(base + ".json", "w") as f:
        json.dump(meta, f, indent=2)
    if meta["size_bytes"] == 0:
        log(f"WARNING {name}: empty recording - is the dongle plugged in, or in use by another program?")
    else:
        log(f"done {name}: {meta['size_bytes'] / 1e9:.2f} GB")


def main():
    os.makedirs(REC_DIR, exist_ok=True)
    ts = load.timescale()
    here = wgs84.latlon(float(CFG.get("STATION_LAT", 55.86)), float(CFG.get("STATION_LON", -4.25)),
                        elevation_m=float(CFG.get("STATION_ALT_M", 40)))
    log(f"auto_record started: min elevation {MIN_EL} deg, saving to {REC_DIR}")
    done = set()  # passes already recorded (or tried), so a failed recording isn't retried in a loop
    while True:
        passes = upcoming_passes(ts, here, load_sats(ts))
        if DRY_RUN:
            for p in passes:
                log(f"{p['satellite']} rises {p['rise'].astimezone():%a %H:%M} "
                    f"max {p['max_elevation_deg']} deg {p['rise_dir']}->{p['peak_dir']}->{p['set_dir']}")
            return
        # skip a pass that has already started; wait for the next one
        nxt = next((p for p in passes if p["rise"] > datetime.now(timezone.utc) + timedelta(seconds=30)
                    and (p["satellite"], p["rise"].strftime("%Y%m%d%H%M")) not in done), None)
        if nxt is None:
            log("no passes found, checking again in an hour")
            time.sleep(3600)
            continue
        start = nxt["rise"] - timedelta(seconds=60)
        log(f"next: {nxt['satellite']} rises {nxt['rise'].astimezone():%a %H:%M}, "
            f"max {nxt['max_elevation_deg']} deg {nxt['rise_dir']}->{nxt['peak_dir']}->{nxt['set_dir']}")
        wait = (start - datetime.now(timezone.utc)).total_seconds()
        if wait > 0:
            time.sleep(wait)
        done.add((nxt["satellite"], nxt["rise"].strftime("%Y%m%d%H%M")))
        record(nxt)
        log("syncing to laptop")
        result = subprocess.run(["timeout", "1200", os.path.join(HERE, "sync_to_laptop.sh")])
        log("sync ok" if result.returncode == 0 else f"sync failed (code {result.returncode}), will retry after next pass")


if __name__ == "__main__":
    main()
