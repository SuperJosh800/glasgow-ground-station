# Rules for working in this repo

This repo is public. Most of the code is written with Claude, so these rules apply to every change.

## Location privacy

- Never put the station's real location in this repo: no home address, postcode, street, house photos, or precise coordinates.
- Use the rough Glasgow city-centre coordinates in `config/station.env.example` (55.86 N, -4.25 W). They are accurate enough for pass prediction (a few km makes no practical difference to pass times).
- Real coordinates, if ever needed, go in `config/station.env`, which is git-ignored and never committed.
- Before committing, check that no file, log, image metadata or screenshot reveals the real location.

## Never commit

- Raw recordings (`*.u8`, `*.cu8`, `*.cs16`, `*.wav`, `*.ziq`) - they are gigabytes each.
- Secrets: API keys, passwords, Wi-Fi details, SSH keys, Cloudflare tokens. Use `.env` files, which are git-ignored.

## Code

- Keep code simple enough that Josh can explain every line in an interview.
- Every script starts with a short comment saying what it does and how to run it.
- Test scripts on a synthetic recording before giving them to Josh to run on the Pi.
- The Pi is a Raspberry Pi 4 (4 GB, 64-bit Raspberry Pi OS Lite). Don't run heavy jobs on it during a satellite pass: they cause dropped samples.
