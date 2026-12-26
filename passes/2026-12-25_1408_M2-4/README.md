# 25 Dec 2026, 14:09 - Meteor-M N2-4 - first decoded pass

![false colour](preview.jpg)

My first actual image. Meteor-M N2-4, almost straight overhead (~90°), going SSE -> NNW.
Antenna was the V-dipole laid flat in the middle of the patio, Christmas lights off.

## Signal

- LRPT on **137.9 MHz** (137.1 was empty)
- Peak **9.2 dB** above the noise at 14:15, when it was overhead
- Recorded raw with rtl_sdr (2.048 MS/s, gain 40), decoded afterwards with SatDump in docker

![waterfall](waterfall.png)

Waterfall of the whole 13 min recording (frequency left to right, time top to bottom). The satellite is the
bright block under the 137.9 MHz mark, strongest ~7 min in (14:15). The two thin vertical lines are spurs
from the dongle itself, not from space. The dark column above and below the signal is just a side effect of
how my script normalises the brightness, not a real dip.

## Files

| File | What it is |
| --- | --- |
| `waterfall.png` | The raw signal over the whole recording |
| `MSU-MR-1.png` | Channel 1, visible (~0.5-0.7 µm) |
| `MSU-MR-2.png` | Channel 2, near infrared (~0.7-1.1 µm) |
| `MSU-MR-4.png` | Channel 4, infrared (~3.5-4.1 µm) |
| `false_colour_221.png` | My colour composite: red + green = ch2, blue = ch1. Rotated 180° so north is roughly up (the pass was northbound, so the satellite scanned the south end first) |
| `telemetry.json` | MSU-MR instrument housekeeping decoded by SatDump |
| `meteor_m2-x_lrpt.cadu` | The decoded data frames. SatDump can rebuild everything from this |
| `dataset.json`, `product.cbor` | SatDump's product files |

Only 3 of the camera's 6 channels come down over LRPT at a time. In daylight it's usually 1, 2 and an infrared one.

## Telemetry

The satellite sends instrument housekeeping alongside the images, about every 30 lines. A few things in there:

- `msu_mr_set: backup`: the imager is running on its backup set of electronics
- Calibration targets: the "cold body" reads ~263 K and two of the three "hot body" sensors ~318-320 K (their nominal values are 258 K and 313 K). The third hot body sensor reads ~213 K, which looks like a broken or disconnected sensor rather than a real temperature
- Some values (lamp currents, detector temperatures) are raw counts, not converted units
- Channel 5 detector temperature creeps up from 160 to 163 over the pass

The sun was very low (mid-afternoon, late December), which is why the visible channels are dark, especially towards the north.
