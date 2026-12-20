# btc-lotto — a desktop Bitcoin lottery miner

Raspberry Pi Zero 2 W + Waveshare 2.13" e-Paper HAT (V4 or V3), in the 3D-printed shipping
container case (`../btc-container`). It solo-mines Bitcoin through a public solo pool: if it ever
finds a block, the reward (3.125 BTC + fees) goes to your address. The odds are about
1 in 10^13 per day, so treat it as a fun desk toy that costs pennies a year to run.

* `miner.py` — Stratum v1 solo miner using every core, with thermal easing, reconnects, and a
  saved "best difficulty ever". Only your **receiving address** is used; no keys on the Pi.
* `display.py` — live e-ink home screen (face, hashrate, best, shares, saying),
  partial refresh every 5 s (only when something changed), full refresh every 10 min against
  ghosting. Optional peeks at today's odds, the Bitcoin network and the log book (off/5/15/30/60
  min). The setup screen (web address + PIN) only shows until a Bitcoin address is saved.
* `moods.py` — the faces, moods and sayings, shared by the screen and the web page.
* `web.py` — status dashboard (live face, stats, odds, log book, rotate button; refreshes itself)
  and a settings page. Home-network only, PIN login with lockout, CSRF tokens, strict input
  checks, no JavaScript. Saving restarts the miner only when a mining setting changed.
* `updater.py` — nightly auto-update from GitHub (public repo, no keys): exact commit download,
  safe unpack, compile check, install, health check, automatic rollback. Can be switched off.
  It also *looks* (installs nothing) every 4 hours and when you open the web page, so the page can
  show "Update available" with an **Install now** button.
* `install.sh` — installs it all as services that start at boot (safe to re-run).

## Install
1. Flash **Raspberry Pi OS Lite (64-bit)** with Raspberry Pi Imager (set Wi-Fi, a username, SSH on).
2. Copy this folder to the Pi and run:  `sudo bash install.sh`  (it asks for your BTC address).

Settings live in `/etc/btc-lotto/btc-lotto.ini` (easiest to change on the settings page). Logs: `journalctl -u btc-lotto-miner -f`.
Test without a Pi: `python3 tests/test_miner.py` (fake pool), `tests/test_web.py` (63 security/function
checks on the settings page), `tests/test_flow.py` (page save -> miner restarts), and
`python3 display.py --png stats.json` (draws the screens to PNG files).

Speed: pure Python, roughly 0.2–0.5 MH/s on a Pi Zero 2 W. That changes the odds by a factor
or two against the ~1 ZH/s network, so the novelty stays the same.
