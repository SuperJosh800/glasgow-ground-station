#!/usr/bin/env python3
"""Make a waterfall PNG from an rtl_sdr recording (unsigned 8-bit IQ).

Usage: python3 waterfall.py FILE [centre_MHz] [samplerate]
Writes FILE.png: frequency left to right, time top to bottom (0.5 s per row).
Yellow ticks mark 137.1 and 137.9 MHz.
"""
import sys
import os
import numpy as np
from PIL import Image, ImageDraw

path = sys.argv[1]
centre = float(sys.argv[2]) * 1e6 if len(sys.argv) > 2 else 137.5e6
fs = float(sys.argv[3]) if len(sys.argv) > 3 else 2.048e6

NFFT = 2048           # frequency columns (1 kHz each at 2.048 MS/s)
ROW_S = 0.5           # seconds per row
AVG = 16              # FFTs averaged per row

bytes_per_s = int(fs) * 2
rows = int(os.path.getsize(path) / bytes_per_s / ROW_S)
window = np.hanning(NFFT).astype(np.float32)
img = np.empty((rows, NFFT), dtype=np.float32)

with open(path, "rb") as fh:
    for r in range(rows):
        fh.seek(int(r * ROW_S * bytes_per_s) & ~1)
        raw = np.frombuffer(fh.read(NFFT * 2 * AVG), dtype=np.uint8)
        n = len(raw) // (NFFT * 2)
        if n == 0:
            img[r] = img[r - 1]
            continue
        iq = raw[: n * NFFT * 2].astype(np.float32) - 127.5
        iq = (iq[0::2] + 1j * iq[1::2]).reshape(n, NFFT)
        psd = np.mean(np.abs(np.fft.fft(iq * window, axis=1)) ** 2, axis=0)
        img[r] = 10 * np.log10(np.fft.fftshift(psd) + 1e-9)

# flatten the receiver's own response so faint signals stand out
img -= np.median(img, axis=0)
lo, hi = np.percentile(img, 5), np.percentile(img, 99.9)
norm = np.clip((img - lo) / max(hi - lo, 1e-6), 0, 1)

# simple dark-blue -> cyan -> yellow -> white colour map
stops = np.array([[0, 0, 30], [0, 90, 160], [0, 200, 200], [255, 220, 0], [255, 255, 255]], float)
pos = norm * (len(stops) - 1)
i = np.minimum(pos.astype(int), len(stops) - 2)
f = (pos - i)[..., None]
rgb = (stops[i] * (1 - f) + stops[i + 1] * f).astype(np.uint8)

top = 30
canvas = Image.new("RGB", (NFFT, rows + top), (0, 0, 0))
canvas.paste(Image.fromarray(rgb), (0, top))
d = ImageDraw.Draw(canvas)
for mhz in (137.1, 137.9):
    x = int((mhz * 1e6 - centre) / fs * NFFT + NFFT / 2)
    d.line([(x, top - 10), (x, top - 1)], fill=(255, 220, 0), width=3)
    d.text((x + 6, 4), f"{mhz} MHz", fill=(255, 220, 0))
d.text((6, 4), f"{(centre - fs/2)/1e6:.2f} MHz", fill=(200, 200, 200))
d.text((NFFT - 90, 4), f"{(centre + fs/2)/1e6:.2f} MHz", fill=(200, 200, 200))
for m in range(0, int(rows * ROW_S / 60) + 1):
    y = top + int(m * 60 / ROW_S)
    d.text((6, y + 2), f"{m} min", fill=(200, 200, 200))
    d.line([(0, y), (40, y)], fill=(200, 200, 200))

out = os.path.splitext(path)[0] + ".png"
canvas.save(out)
print(f"Saved {out}  ({NFFT}x{rows + top})")
