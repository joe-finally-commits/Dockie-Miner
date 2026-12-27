# Dockie-Miner

A tiny **Bitcoin lottery miner** for a Raspberry Pi Zero 2 W with a Waveshare 2.13" e-paper HAT,
in a 3D-printed shipping-container case. It solo-mines (a real, if astronomically unlikely, shot at
a whole block reward), shows a friendly face and its hash rate on the e-paper screen, and has a
phone-friendly status and settings page at `http://<hostname>.local`.

![screen](btc-lotto/eyes-on-screen.png)

* `btc-lotto/` — the software: miner, e-paper display, web page, auto-updater, installer, tests.
  Start with [`btc-lotto/SETUP-GUIDE.md`](btc-lotto/SETUP-GUIDE.md).
* `case/` — the container case (OpenSCAD source + STLs). `body-fan30.stl` adds a 30 mm fan mount.

## Install (on the Pi)
```
sudo apt-get install -y git
git clone https://github.com/joe-finally-commits/dockie-miner
cd dockie-miner/btc-lotto && sudo bash install.sh
```
Then open `http://<hostname>.local` on your phone and type the PIN shown on the screen.

**Raspberry Pi 3, no screen?** Use the one-paste
[quick build](btc-lotto/SETUP-GUIDE.md#quick-build-a-raspberry-pi-3-with-no-screen).

## Updates
Installed miners check this repository every night and update themselves: download the exact
commit, check it, install, health-check, and roll back if anything fails. Your settings, PIN and
stats are never touched. The version (e.g. `v1.4`) shows in the bottom corner of the screen.
Switch updates off, or check now, on the Settings page.

Only your Bitcoin **receiving address** is ever used; no keys or seed words go on the Pi.
