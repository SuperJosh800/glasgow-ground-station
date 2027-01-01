#!/usr/bin/env python3
"""Record, decode and archive every Meteor-M pass automatically.

Usage (on the Pi):
  nohup python3 scripts/auto_record.py > ~/recordings/auto_record.log 2>&1 &
  python3 scripts/auto_record.py --dry-run     # show the next passes, record nothing
  python3 scripts/auto_record.py --test FILE.u8   # run analyse + decode on an existing
                                                  # recording (nothing deleted or synced)

For each pass:
  1. download fresh orbit data (TLEs), find the next pass above MIN_ELEVATION
  2. sleep until a minute before it rises, then record it with rtl_sdr
  3. measure the signal (dB over time at 137.1 / 137.9 MHz) and draw a waterfall
  4. if there was a signal, decode it with SatDump (docker) into images
  5. delete the raw recording (unless KEEP_RAW says otherwise) and SatDump's big
     .soft file. A failed decode keeps only FAILED_KEEP_MIN minutes around the
     strongest signal, so it can be retried without a 4 GB file. The .cadu (decoded data frames, a few MB) is kept: SatDump can
     re-make the images from it later
  6. write pass.json: pass details, ground track, signal timeline, decode result
  7. run scripts/sync_to_laptop.sh to move everything off the SD card

Each pass ends up in its own folder, e.g. recordings/20261226_1525_M2-4_27deg/
Settings come from config/station.env (or station.env.example).
"""
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone

from skyfield.api import load, wgs84

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analyse_pass  # noqa: E402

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
CENTRE_HZ = int(CFG.get("CENTRE_HZ", "137500000"))
SAMPLE_RATE = int(CFG.get("SAMPLE_RATE", "2048000"))
GAIN_DB = CFG.get("GAIN_DB", "40")
DECODE_MIN_DB = float(CFG.get("DECODE_MIN_DB", 3))   # don't bother decoding below this
KEEP_RAW = CFG.get("KEEP_RAW", "none")                # none | good | all
GOOD_DB = float(CFG.get("GOOD_DB", 6))                # "good" pass, for KEEP_RAW=good
FAILED_KEEP_MIN = float(CFG.get("FAILED_KEEP_MIN", 4))  # failed decode: keep this many minutes
                                                        # around the peak (0 = keep it all)
SATDUMP_IMAGE = CFG.get("SATDUMP_IMAGE", "satdump")


def log(msg):
    print(f"{datetime.now():%Y-%m-%d %H:%M:%S} {msg}", flush=True)


def compass(az):
    points = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
              "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]
    return points[int((az + 11.25) // 22.5) % 16]


def load_sats():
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
                        "norad_id": SATS[name],
                        "rise": rise.utc_datetime(),
                        "peak": peak.utc_datetime(),
                        "set": t.utc_datetime(),
                        "max_elevation_deg": round(el, 1),
                        "rise_dir": compass((sat - here).at(rise).altaz()[1].degrees),
                        "peak_dir": compass(az_peak),
                        "set_dir": compass((sat - here).at(t).altaz()[1].degrees),
                        "_sat": sat,
                    })
                rise = peak = None
    return sorted(found, key=lambda p: p["rise"])


def ground_track(ts, here, sat, start, end, step_s=15):
    """Satellite position every step_s seconds: for maps and trackers."""
    track = []
    t = start
    while t <= end:
        st = ts.from_datetime(t)
        sub = wgs84.subpoint_of(sat.at(st))
        alt, az, dist = (sat - here).at(st).altaz()
        track.append({"time": t.isoformat(), "lat": round(sub.latitude.degrees, 3),
                      "lon": round(sub.longitude.degrees, 3),
                      "elevation_deg": round(alt.degrees, 1), "azimuth_deg": round(az.degrees, 1),
                      "range_km": round(dist.km, 1)})
        t += timedelta(seconds=step_s)
    return track


def record(p, raw):
    seconds = int((p["set"] - datetime.now(timezone.utc)).total_seconds()) + 60
    log(f"recording {os.path.basename(raw)} for {seconds}s")
    started = datetime.now(timezone.utc)
    subprocess.run(["timeout", str(seconds), "rtl_sdr", "-f", str(CENTRE_HZ), "-s", str(SAMPLE_RATE),
                    "-g", GAIN_DB, raw], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return started


def decode(raw, pass_dir, freq_mhz):
    """Run SatDump in docker on the recording. Returns (ok, image list, seconds)."""
    shift = CENTRE_HZ - int(round(freq_mhz * 1e6))   # e.g. 137.9 MHz -> -400000: moves it to the middle
    out = os.path.join(pass_dir, "decoded")
    shutil.rmtree(out, ignore_errors=True)           # start clean, so old images aren't counted
    t0 = time.time()
    cmd = ["docker", "run", "--rm", "--user", f"{os.getuid()}:{os.getgid()}", "-e", "HOME=/tmp",
           "-v", f"{pass_dir}:/data", SATDUMP_IMAGE,
           "satdump", "pipeline", "meteor_m2-x_lrpt", "baseband", f"/data/{os.path.basename(raw)}",
           "/data/decoded", f"--samplerate={SAMPLE_RATE}", "--baseband_format=cu8",
           f"--freq_shift={shift}", "--dc_block=true"]
    with open(os.path.join(pass_dir, "satdump.log"), "w") as lf:
        result = subprocess.run(cmd, stdout=lf, stderr=subprocess.STDOUT)
    seconds = round(time.time() - t0)
    images = []
    if os.path.isdir(out):
        for root, _, files in os.walk(out):
            for f in files:
                full = os.path.join(root, f)
                if f.endswith(".soft"):
                    os.remove(full)                      # big intermediate file, not needed
                elif f.endswith(".png") and os.path.getsize(full) > 10_000:
                    images.append(os.path.relpath(full, pass_dir))
    return result.returncode == 0 and len(images) > 0, sorted(images), seconds


def trim_raw(raw, peak_s, minutes):
    """Cut the recording down to `minutes` centred on the strongest signal.
    Saves ~75% of the space on a 16 minute pass, and the part that matters is kept.
    Returns where the kept piece starts (seconds into the original) and its length."""
    bytes_per_s = SAMPLE_RATE * 2                    # cu8: one byte I + one byte Q per sample
    total_s = os.path.getsize(raw) // bytes_per_s
    keep_s = int(minutes * 60)
    if keep_s <= 0 or keep_s >= total_s:
        return 0, total_s                            # nothing to cut
    start_s = int(peak_s) - keep_s // 2
    start_s = max(0, min(start_s, total_s - keep_s))  # stay inside the recording
    tmp = raw + ".trim"
    with open(raw, "rb") as src, open(tmp, "wb") as dst:
        src.seek(start_s * bytes_per_s)
        for _ in range(keep_s):                      # copy one second at a time (4 MB)
            dst.write(src.read(bytes_per_s))
    os.replace(tmp, raw)
    return start_s, keep_s


def process(ts, here, p, pass_dir, raw, started):
    meta = {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in p.items() if k != "_sat"}
    meta.update(centre_hz=CENTRE_HZ, sample_rate=SAMPLE_RATE, gain_db=float(GAIN_DB),
                recording_started=started.isoformat(),
                raw_size_bytes=os.path.getsize(raw) if os.path.exists(raw) else 0)
    meta["track"] = ground_track(ts, here, p["_sat"], p["rise"], p["set"])

    if meta["raw_size_bytes"] == 0:
        log("WARNING empty recording - is the dongle plugged in, or in use by another program?")
        meta["signal"] = None
        meta["decode"] = {"ran": False, "reason": "empty recording"}
    else:
        log("analysing signal")
        profile = analyse_pass.signal_profile(raw, CENTRE_HZ, SAMPLE_RATE)
        meta["signal"] = dict(analyse_pass.summarise(profile), profile=profile)
        analyse_pass.waterfall(raw, os.path.join(pass_dir, "waterfall.png"), CENTRE_HZ, SAMPLE_RATE)
        peak = meta["signal"]["peak_snr_db"] or 0
        log(f"peak {peak} dB at {meta['signal']['frequency_mhz']} MHz")
        if peak >= DECODE_MIN_DB and shutil.which("docker"):
            log("decoding with SatDump")
            ok, images, secs = decode(raw, pass_dir, meta["signal"]["frequency_mhz"])
            meta["decode"] = {"ran": True, "ok": ok, "images": images, "seconds": secs}
            log(f"decode {'ok' if ok else 'FAILED (see satdump.log)'}: {len(images)} images in {secs}s")
        else:
            reason = "signal too weak" if peak < DECODE_MIN_DB else "docker not found"
            meta["decode"] = {"ran": False, "reason": reason}
            log(f"not decoding: {reason}")

    peak = (meta["signal"] or {}).get("peak_snr_db") or 0
    keep = KEEP_RAW == "all" or (KEEP_RAW == "good" and peak >= GOOD_DB)
    if meta["decode"].get("ran") and not meta["decode"].get("ok"):
        keep = True   # there was a signal but SatDump failed: keep the raw so it can be retried
    meta["raw_kept"] = bool(keep and os.path.exists(raw))
    # failed decode (and not kept in full for another reason): only keep the strong part,
    # so it syncs to the laptop in minutes rather than an hour
    if (meta["raw_kept"] and KEEP_RAW != "all" and not (KEEP_RAW == "good" and peak >= GOOD_DB)
            and meta["signal"].get("peak_t_s") is not None and FAILED_KEEP_MIN > 0):
        start_s, secs = trim_raw(raw, meta["signal"]["peak_t_s"], FAILED_KEEP_MIN)
        meta["raw_trimmed"] = {"start_s": start_s, "seconds": secs}
        log(f"kept {secs}s of the recording from {start_s}s in ({os.path.getsize(raw) // 1_000_000} MB)")
    if not keep and os.path.exists(raw):
        os.remove(raw)
    with open(os.path.join(pass_dir, "pass.json"), "w") as f:
        json.dump(meta, f, indent=2)


def test_pipeline(src):
    """Analyse + decode an existing recording, to check the pipeline works on this machine."""
    name = os.path.splitext(os.path.basename(src))[0]
    test_dir = os.path.join(os.path.dirname(REC_DIR.rstrip("/")), "recordings_test", name)
    os.makedirs(test_dir, exist_ok=True)
    raw = os.path.join(test_dir, name + ".u8")
    if not os.path.exists(raw):
        try:
            os.link(src, raw)            # instant, no extra space (same disk)
        except OSError:
            shutil.copy(src, raw)
    log(f"testing on {src} in {test_dir}")
    profile = analyse_pass.signal_profile(raw, CENTRE_HZ, SAMPLE_RATE)
    summary = analyse_pass.summarise(profile)
    log(f"signal: {summary}")
    analyse_pass.waterfall(raw, os.path.join(test_dir, "waterfall.png"), CENTRE_HZ, SAMPLE_RATE)
    log("waterfall saved")
    if not shutil.which("docker"):
        log("FAIL: docker not found")
    elif (summary["peak_snr_db"] or 0) < DECODE_MIN_DB:
        log(f"signal below {DECODE_MIN_DB} dB, the recorder would not decode this one")
    else:
        log("decoding with SatDump (a few minutes)...")
        ok, images, secs = decode(raw, test_dir, summary["frequency_mhz"])
        log(f"decode {'OK' if ok else 'FAILED'}: {len(images)} images in {secs}s")
        for i in images:
            log(f"  {i}")
        if not ok:
            log("last lines of satdump.log:")
            for line in open(os.path.join(test_dir, "satdump.log")).read().splitlines()[-15:]:
                print("    " + line)
    os.remove(raw)                       # removes only the test link, not your recording
    log(f"results in {test_dir}")


def main():
    if "--test" in sys.argv:
        test_pipeline(os.path.expanduser(sys.argv[sys.argv.index("--test") + 1]))
        return
    os.makedirs(REC_DIR, exist_ok=True)
    ts = load.timescale()
    here = wgs84.latlon(float(CFG.get("STATION_LAT", 55.86)), float(CFG.get("STATION_LON", -4.25)),
                        elevation_m=float(CFG.get("STATION_ALT_M", 40)))
    log(f"auto_record started: min elevation {MIN_EL} deg, decode above {DECODE_MIN_DB} dB, "
        f"keep raw: {KEEP_RAW}, saving to {REC_DIR}")
    done = set()  # passes already recorded (or tried), so a failed recording isn't retried in a loop
    while True:
        passes = upcoming_passes(ts, here, load_sats())
        if DRY_RUN:
            for p in passes:
                log(f"{p['satellite']} rises {p['rise'].astimezone():%a %H:%M} "
                    f"max {p['max_elevation_deg']} deg {p['rise_dir']}->{p['peak_dir']}->{p['set_dir']}")
            return
        nxt = next((p for p in passes if p["rise"] > datetime.now(timezone.utc) + timedelta(seconds=30)
                    and (p["satellite"], p["rise"].strftime("%Y%m%d%H%M")) not in done), None)
        if nxt is None:
            log("no passes found, checking again in an hour")
            time.sleep(3600)
            continue
        log(f"next: {nxt['satellite']} rises {nxt['rise'].astimezone():%a %H:%M}, "
            f"max {nxt['max_elevation_deg']} deg {nxt['rise_dir']}->{nxt['peak_dir']}->{nxt['set_dir']}")
        done.add((nxt["satellite"], nxt["rise"].strftime("%Y%m%d%H%M")))
        # Sleep in short steps and re-check the real clock each time. The Pi has no clock
        # battery: if it syncs its time over the network after we start waiting, one long
        # sleep would wake up late and miss the pass.
        start = nxt["rise"] - timedelta(seconds=60)
        while datetime.now(timezone.utc) < start:
            time.sleep(min(30, (start - datetime.now(timezone.utc)).total_seconds()))
        if datetime.now(timezone.utc) > nxt["set"] - timedelta(seconds=60):
            log(f"missed {nxt['satellite']} {nxt['rise'].astimezone():%H:%M} (woke up after it had set), skipping")
            continue

        sat_short = nxt["satellite"].replace("METEOR-", "").replace(" ", "-")
        name = f"{nxt['rise'].astimezone():%Y%m%d_%H%M}_{sat_short}_{nxt['max_elevation_deg']:.0f}deg"
        pass_dir = os.path.join(REC_DIR, name)
        os.makedirs(pass_dir, exist_ok=True)
        raw = os.path.join(pass_dir, name + ".u8")
        started = record(nxt, raw)
        try:
            process(ts, here, nxt, pass_dir, raw, started)
        except Exception as e:
            log(f"processing failed: {e!r} (raw kept)")
        log("syncing to laptop")
        result = subprocess.run(["timeout", "1200", os.path.join(HERE, "sync_to_laptop.sh")])
        log("sync ok" if result.returncode == 0 else f"sync failed (code {result.returncode}), will retry after next pass")


if __name__ == "__main__":
    main()
