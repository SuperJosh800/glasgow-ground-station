#!/usr/bin/env python3
"""List upcoming Meteor-M passes over the station.

Usage: python3 scripts/passes.py [hours] [min_elevation_deg]
  e.g. python3 scripts/passes.py 24 30

Gets orbit data (TLEs) from CelesTrak (at most every 6 h, see tle.py), then prints each pass:
rise time, time and height of the highest point, set time, and the direction
of the rise, the highest point and the set.
Times are UK local time. Uses the station coords from config/station.env
(or the rough city-centre ones in station.env.example).
Needs: pip install skyfield  (or: sudo apt install python3-skyfield)
"""
import os
import sys
from datetime import timedelta
from zoneinfo import ZoneInfo

from skyfield.api import load, wgs84

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tle import get_sat  # noqa: E402

HOURS = float(sys.argv[1]) if len(sys.argv) > 1 else 24
MIN_EL = float(sys.argv[2]) if len(sys.argv) > 2 else 10
SATS = {"METEOR-M2 3": 57166, "METEOR-M2 4": 59051}
UK = ZoneInfo("Europe/London")


def read_config():
    """Settings from config/station.env, falling back to the example."""
    here = os.path.join(os.path.dirname(__file__), "..", "config")
    cfg = {}
    for name in ("station.env", "station.env.example"):
        path = os.path.join(here, name)
        if os.path.exists(path):
            for line in open(path):
                if "=" in line and not line.startswith("#"):
                    k, v = line.strip().split("=", 1)
                    cfg[k] = v
            break
    return cfg


def station(cfg):
    """The station's lat/lon/alt."""
    return wgs84.latlon(float(cfg.get("STATION_LAT", 55.86)),
                        float(cfg.get("STATION_LON", -4.25)),
                        elevation_m=float(cfg.get("STATION_ALT_M", 40)))


def compass(az):
    points = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
              "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]
    return points[int((az + 11.25) // 22.5) % 16]


def main():
    ts = load.timescale()
    cfg = read_config()
    here = station(cfg)
    cache = cfg.get("RECORD_DIR", "~/recordings")   # share auto_record.py's saved orbit data
    t0 = ts.now()
    t1 = ts.from_datetime(t0.utc_datetime() + timedelta(hours=HOURS))

    passes = []
    for name, norad in SATS.items():
        sat = get_sat(norad, cache)
        times, events = sat.find_events(here, t0, t1, altitude_degrees=10.0)
        rise = peak = None
        for t, e in zip(times, events):
            if e == 0:
                rise = t
            elif e == 1:
                peak = t
            elif e == 2 and rise is not None and peak is not None:
                el, az_peak = [a.degrees for a in (sat - here).at(peak).altaz()[:2]]
                az_rise = (sat - here).at(rise).altaz()[1].degrees
                az_set = (sat - here).at(t).altaz()[1].degrees
                if el >= MIN_EL:
                    passes.append((rise, peak, t, el, name, az_rise, az_peak, az_set))
                rise = peak = None

    fmt = lambda t: t.utc_datetime().astimezone(UK).strftime("%a %H:%M")
    print(f"{'satellite':<12} {'rises':<10} {'highest':<10} {'max':>4}  {'sets':<10} path (rise -> highest -> set)")
    for rise, peak, set_, el, name, azr, azp, azs in sorted(passes, key=lambda p: p[0].tt):
        print(f"{name:<12} {fmt(rise):<10} {fmt(peak):<10} {el:3.0f}°  {fmt(set_):<10} "
              f"{compass(azr)} -> {compass(azp)} -> {compass(azs)}")


if __name__ == "__main__":
    main()
