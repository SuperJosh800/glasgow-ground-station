# glasgow-ground-station

My home satellite ground station in Glasgow. It's a Raspberry Pi 4 + an RTL-SDR dongle + a cheap V-dipole, pulling weather images down from the Russian Meteor-M satellites as they fly over.

The long-term plan is to have it run by itself (predict passes, record, decode, upload), put the results on my portfolio site, and eventually turn it into a SatNOGS station, since there isn't really a working one round here at the moment.

![first decoded image](passes/2026-12-25_1408_M2-4/preview.jpg)

*First decoded image, 25 Dec 2026, Meteor-M N2-4 passing straight overhead. False colour from channels 1 and 2. [More about this pass](passes/2026-12-25_1408_M2-4/)*

![first waterfall](images/2026-12-25_1231_waterfall.png)
*My first ever recording (25 Dec 2026). Not much to look at yet. There's a faint smudge at 137.9 MHz which I'm pretty sure is the satellite.*

## Why

I've always liked space, so I wanted something real to build rather than just reading about it. I'm pretty new to radio signals. A lot of this is me figuring things out as I go, using AI and whatever websites I can find, and writing down what I learn in `notes/`.

## Hardware

Got all of this for Christmas 2026:

- Raspberry Pi 4 (4GB) in a basic case with stick-on heatsinks. Runs warm, around 70°C when it's compiling flat out, but it's fine
- RTL-SDR Blog V3 dongle (from [rtl-sdr.com](https://www.rtl-sdr.com/)), R820T tuner
- The multipurpose dipole kit that comes with it, set up as a V-dipole on the little tripod

## How it fits together

```
Meteor-M (137.9 MHz)
   |
V-dipole antenna  ->  RTL-SDR  --usb-->  Pi 4
                                          |  records raw IQ (~245 MB/min)
                                          |  SatDump (in docker) decodes it
                                          v
                                   laptop / "mission control"  (todo)
```

## What's in here

- `docker/Dockerfile` - SatDump build for the Pi (cli only, no gui)
- `scripts/auto_record.py` - runs the station: predicts each pass, records it, measures the signal, decodes it with SatDump, then moves the results to my laptop
- `scripts/sync_to_laptop.sh` - rsyncs finished passes to the laptop and frees up the SD card
- `scripts/passes.py` - lists upcoming passes
- `scripts/summary.py` - one line per recorded pass
- `scripts/build_site.py` + `site/` - builds the website from the pass folders
- `scripts/publish_site.sh` - builds the site on the laptop and deploys it to Cloudflare Pages when there's a new pass
- `scripts/analyse_pass.py` - signal strength over time + waterfall for a recording
- `scripts/record_pass.sh` - records a pass with rtl_sdr
- `scripts/check_pass.py` - quick check for whether there's actually a signal at 137.1 / 137.9 in a recording
- `scripts/waterfall.py` - turns a recording into a waterfall png
- `config/station.env.example` - settings. Coords are just Glasgow city centre, not my house
- `notes/` - my log of what I tried and what broke
- `passes/` - decoded passes worth keeping: images, telemetry and the raw decoded frames

## Running it

On the Pi:

```bash
sudo apt install -y rtl-sdr python3-numpy python3-pil
scripts/record_pass.sh 13 meteor_n24
python3 scripts/check_pass.py ~/recordings/<file>.u8
python3 scripts/waterfall.py ~/recordings/<file>.u8
```

Recordings are huge (an 8 min pass is ~2GB) so they're gitignored.

## Todo

- [x] get the pi + sdr + antenna working, record a pass
- [x] actually decode an image
- [x] pass prediction + automatic recording
- [x] automatic decoding (SatDump) + sync to laptop
- [ ] laptop side: database + grafana
- [x] website on Cloudflare Pages, updated after every pass
- [ ] SatNOGS
