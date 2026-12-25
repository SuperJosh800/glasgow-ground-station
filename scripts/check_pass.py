#!/usr/bin/env python3
"""Check an rtl_sdr recording (unsigned 8-bit IQ) for Meteor LRPT signals.

Usage: python3 check_pass.py FILE [centre_MHz] [samplerate]
Prints, for each 30-second slice, how far the 137.1 and 137.9 MHz bands
stand above the noise floor (in dB). Above ~3 dB = something is there.
"""
import sys
import os
import numpy as np

path = sys.argv[1]
centre = float(sys.argv[2]) * 1e6 if len(sys.argv) > 2 else 137.5e6
fs = float(sys.argv[3]) if len(sys.argv) > 3 else 2.048e6

NFFT = 4096
SLICE_S = 30           # one result line per 30 s of recording
AVG_FFTS = 200         # FFTs averaged per line
BAND_HZ = 60e3         # half-width of the LRPT band (~120 kHz wide)

bytes_per_s = int(fs) * 2
total_s = os.path.getsize(path) / bytes_per_s
freqs = np.fft.fftshift(np.fft.fftfreq(NFFT, 1 / fs)) + centre
window = np.hanning(NFFT)

targets = {"137.1 MHz": 137.1e6, "137.9 MHz": 137.9e6}
masks = {k: np.abs(freqs - f) < BAND_HZ for k, f in targets.items()}
# noise reference: bins away from both targets, the DC spike and band edges
noise_mask = (np.abs(freqs - centre) > 30e3) & (np.abs(freqs - centre) < 0.8 * fs / 2)
for m in masks.values():
    noise_mask &= ~(np.abs(freqs - freqs[m].mean()) < 2 * BAND_HZ)

print(f"File: {path}  ({total_s/60:.1f} min)")
print(f"{'time':>6}  " + "  ".join(f"{k:>10}" for k in targets))
with open(path, "rb") as fh:
    t = 0
    while t < total_s:
        fh.seek(int(t * bytes_per_s) & ~1)
        raw = np.frombuffer(fh.read(NFFT * 2 * AVG_FFTS), dtype=np.uint8)
        n = len(raw) // (NFFT * 2)
        if n == 0:
            break
        iq = raw[: n * NFFT * 2].astype(np.float32) - 127.5
        iq = (iq[0::2] + 1j * iq[1::2]).reshape(n, NFFT)
        psd = np.mean(np.abs(np.fft.fft(iq * window, axis=1)) ** 2, axis=0)
        psd = np.fft.fftshift(psd)
        noise = np.median(psd[noise_mask])
        cols = []
        for k in targets:
            snr = 10 * np.log10(np.mean(psd[masks[k]]) / noise)
            bar = "#" * max(0, int(round(snr)))
            cols.append(f"{snr:6.1f} dB {bar:<10}")
        print(f"{int(t//60):3d}:{int(t%60):02d}  " + "  ".join(cols))
        t += SLICE_S
