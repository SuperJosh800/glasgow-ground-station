"""Get a satellite's orbit data (TLE) from CelesTrak, politely.

Used by auto_record.py, passes.py and build_site.py, e.g.
    from tle import get_sat
    sat = get_sat(57166, "~/.cache/ground-station")

CelesTrak only updates its data every 2 hours and blocks IPs (HTTP 403) that
download the same thing more often than that. So this keeps a saved copy and
only downloads again once the copy is MAX_AGE_HOURS old. If a download fails,
it uses the saved copy: orbit data stays accurate enough for several days.
"""
import os
import time

from skyfield.api import load

MAX_AGE_HOURS = 6


def get_sat(norad, cache_dir):
    cache_dir = os.path.expanduser(cache_dir)
    os.makedirs(cache_dir, exist_ok=True)
    fname = os.path.join(cache_dir, f"tle_{norad}.txt")
    age_h = (time.time() - os.path.getmtime(fname)) / 3600 if os.path.exists(fname) else None

    if age_h is None or age_h > MAX_AGE_HOURS:
        url = f"https://celestrak.org/NORAD/elements/gp.php?CATNR={norad}&FORMAT=TLE"
        try:
            return load.tle_file(url, filename=fname, reload=True)[0]
        except Exception as e:
            if age_h is None:
                raise                       # no saved copy to fall back on
            print(f"orbit data download failed ({e}), using the saved copy "
                  f"from {age_h:.0f} h ago", flush=True)
            os.utime(fname)                 # don't try again for another MAX_AGE_HOURS,
                                            # or a blocked IP stays blocked
    return load.tle_file(fname)[0]
