#!/usr/bin/env python3
"""Measure the signal in a recording and draw its waterfall.

Usage: python3 scripts/analyse_pass.py FILE.u8 [centre_MHz] [samplerate]
Prints the signal strength over time at 137.1 and 137.9 MHz, the peak,
and writes FILE.png (waterfall). auto_record.py uses the same functions.
"""
import os
import sys

import numpy as np
from PIL import Image, ImageDraw

BANDS_HZ = {"137.1": 137.1e6, "137.9": 137.9e6}
BAND_HALF_WIDTH = 60e3   # LRPT is about 120 kHz wide
SLICE_S = 10             # one measurement every 10 s


def _read_psd(fh, offset_bytes, nfft, n_avg):
    """Averaged power spectrum (fft-shifted) of n_avg FFTs starting at offset_bytes."""
    fh.seek(offset_bytes & ~1)
    raw = np.frombuffer(fh.read(nfft * 2 * n_avg), dtype=np.uint8)
    n = len(raw) // (nfft * 2)
    if n == 0:
        return None
    iq = raw[: n * nfft * 2].astype(np.float32) - 127.5
    iq = (iq[0::2] + 1j * iq[1::2]).reshape(n, nfft)
    psd = np.mean(np.abs(np.fft.fft(iq * np.hanning(nfft), axis=1)) ** 2, axis=0)
    return np.fft.fftshift(psd)


def signal_profile(path, centre=137.5e6, fs=2.048e6):
    """How far each Meteor band stands above the noise floor (dB), every SLICE_S seconds."""
    nfft, n_avg = 4096, 200
    bytes_per_s = int(fs) * 2
    total_s = os.path.getsize(path) / bytes_per_s
    freqs = np.fft.fftshift(np.fft.fftfreq(nfft, 1 / fs)) + centre
    masks = {k: np.abs(freqs - f) < BAND_HALF_WIDTH for k, f in BANDS_HZ.items()}
    # noise reference: away from both bands, the DC spike and the band edges
    noise = (np.abs(freqs - centre) > 30e3) & (np.abs(freqs - centre) < 0.8 * fs / 2)
    for f in BANDS_HZ.values():
        noise &= np.abs(freqs - f) > 2 * BAND_HALF_WIDTH
    profile = []
    with open(path, "rb") as fh:
        t = 0.0
        while t < total_s:
            psd = _read_psd(fh, int(t * bytes_per_s), nfft, n_avg)
            if psd is None:
                break
            floor = np.median(psd[noise])
            row = {"t_s": round(t)}
            for k, m in masks.items():
                row[k] = round(float(10 * np.log10(np.mean(psd[m]) / floor)), 2)
            profile.append(row)
            t += SLICE_S
    return profile


def summarise(profile):
    """Pick the band the satellite was on and its peak."""
    if not profile:
        return {"frequency_mhz": None, "peak_snr_db": None, "peak_t_s": None}
    best = max(BANDS_HZ, key=lambda k: max(r[k] for r in profile))
    peak = max(profile, key=lambda r: r[best])
    return {"frequency_mhz": float(best), "peak_snr_db": peak[best], "peak_t_s": peak["t_s"]}


def waterfall(path, out_png, centre=137.5e6, fs=2.048e6):
    """Frequency left to right, time top to bottom (0.5 s per row)."""
    nfft, row_s, n_avg = 2048, 0.5, 16
    bytes_per_s = int(fs) * 2
    rows = int(os.path.getsize(path) / bytes_per_s / row_s)
    img = np.zeros((max(rows, 1), nfft), dtype=np.float32)
    with open(path, "rb") as fh:
        for r in range(rows):
            psd = _read_psd(fh, int(r * row_s * bytes_per_s), nfft, n_avg)
            img[r] = 10 * np.log10(psd + 1e-9) if psd is not None else img[r - 1]
    img -= np.median(img, axis=0)
    lo, hi = np.percentile(img, 5), np.percentile(img, 99.9)
    norm = np.clip((img - lo) / max(hi - lo, 1e-6), 0, 1)
    stops = np.array([[0, 0, 30], [0, 90, 160], [0, 200, 200], [255, 220, 0], [255, 255, 255]], float)
    pos = norm * (len(stops) - 1)
    i = np.minimum(pos.astype(int), len(stops) - 2)
    f = (pos - i)[..., None]
    rgb = (stops[i] * (1 - f) + stops[i + 1] * f).astype(np.uint8)
    top = 30
    canvas = Image.new("RGB", (nfft, rows + top), (0, 0, 0))
    canvas.paste(Image.fromarray(rgb), (0, top))
    d = ImageDraw.Draw(canvas)
    for label, hz in BANDS_HZ.items():
        x = int((hz - centre) / fs * nfft + nfft / 2)
        d.line([(x, top - 10), (x, top - 1)], fill=(255, 220, 0), width=3)
        d.text((x + 6, 4), f"{label} MHz", fill=(255, 220, 0))
    for m in range(0, int(rows * row_s / 60) + 1):
        y = top + int(m * 60 / row_s)
        d.text((6, y + 2), f"{m} min", fill=(200, 200, 200))
        d.line([(0, y), (40, y)], fill=(200, 200, 200))
    canvas.save(out_png)


if __name__ == "__main__":
    path = sys.argv[1]
    centre = float(sys.argv[2]) * 1e6 if len(sys.argv) > 2 else 137.5e6
    fs = float(sys.argv[3]) if len(sys.argv) > 3 else 2.048e6
    prof = signal_profile(path, centre, fs)
    print(f"{'time':>6}  " + "  ".join(f"{k + ' MHz':>10}" for k in BANDS_HZ))
    for r in prof:
        print(f"{r['t_s'] // 60:3d}:{r['t_s'] % 60:02d}  " + "  ".join(f"{r[k]:7.1f} dB" for k in BANDS_HZ))
    print(summarise(prof))
    out = os.path.splitext(path)[0] + ".png"
    waterfall(path, out, centre, fs)
    print(f"saved {out}")
