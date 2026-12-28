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
  min). The setup screen (web address + PIN) only shows until a Bitcoin address is saved. After that,
  opening a Dockie's login page puts its PIN on its own screen for two minutes, or until you're in.
* `fasthash.c` — the guessing loop in C, one nonce at a time or four side by side. `miner.py` checks it
  against Python and times it before using it, and works out every find again itself.
* `moods.py` — the faces, moods and sayings, shared by the screen and the web page.
* `web.py` — status dashboard (live face, stats, odds, log book, rotate button; refreshes itself)
  and a settings page. Home-network only, PIN login with lockout, CSRF tokens, strict input
  checks, no JavaScript. Saving restarts the miner only when a mining setting changed.
* `updater.py` — nightly auto-update from GitHub (public repo, no keys): exact commit download,
  safe unpack, compile check, install, health check, automatic rollback. Can be switched off.
  It also *looks* (installs nothing) every 4 hours and when you open the web page, so the page can
  show "Update available" with an **Install now** button.
* `herd.py` — finds other Dockies on the same home network (UDP broadcast on 54545, LAN only,
  read-only "here I am"); the web page adds up their speed, totals and odds.
* `records.py` — keeps lifetime totals safe: two copies on the Pi's own card, and one on each of your other
  Dockies. A new card in the same Pi (known by a scrambled form of its serial number) carries on from the
  newest copy. Messages are sealed with a key made from your Bitcoin address, which is never sent.
* `install.sh` — installs it all as services that start at boot (safe to re-run).

## Install
1. Flash **Raspberry Pi OS Lite (64-bit)** with Raspberry Pi Imager (set Wi-Fi, a username, SSH on).
2. Copy this folder to the Pi and run:  `sudo bash install.sh`  (it asks for your BTC address).

Settings live in `/etc/btc-lotto/btc-lotto.ini` (easiest to change on the settings page). Logs: `journalctl -u btc-lotto-miner -f`.
Test without a Pi: `python3 tests/test_miner.py` (fake pool), `tests/test_web.py` (63 security/function
checks on the settings page), `tests/test_flow.py` (page save -> miner restarts), and
`python3 display.py --png stats.json` (draws the screens to PNG files).

Speed: about 3 MH/s on a Pi Zero 2 W or a Pi 3, with the guessing done in compiled code (`fasthash.c`, built on
the Pi by the installer). Without it (**Faster guessing** switched off in Settings, or no compiler to build it
with) it's plain Python and about 0.24 MH/s. That's still a tiny number
against the ~1 ZH/s network, so the novelty stays the same.

## More than one Dockie
Set up a second Pi exactly the same way and give it the **same Bitcoin address**. They find each
other on the home network within about 10 seconds and the status page grows a **The herd** card:
combined speed, combined guesses, combined odds, and a row per Dockie you can click through to.
Give each one a different name on its settings page. Switch it off with **Settings → More Dockies**.

Solo mining doesn't pool work - each Dockie guesses on its own - so two Dockies simply means twice
as many guesses a second, both paying into the same address.

## One address for all of them: http://btc-lotto.local
Every Dockie also answers, when it's its turn, at **http://btc-lotto.local** - one dashboard
for all of them: the speed of the whole herd, who is pulling what, and a card per Dockie with its
eyes, speed, 12-hour trend, temperature and cores. Whichever Dockie is switched on answers it, so
the address keeps working when one is unplugged. Looking needs no PIN; **Manage** on a card opens
that Dockie's own page, which asks for its own PIN.

![The shared dashboard](preview-picker.png)

On a Dockie with a screen, the herd also gets its own page in the rotation: a row per Dockie with
its eyes and a bar for its speed.

![The herd on the e-ink screen](preview-herd-screen.png)

* **Who answers:** the one already answering keeps it; if none is, the awake Dockie with the
  lowest id takes it after listening for 25 seconds; if two ever answer at once, the higher id
  lets go. A hand-over after unplugging takes about a minute and a half.
* **Safe by design:** at the shared address there's only the dashboard - no PIN box, no forms,
  nothing that changes anything. Logging in and settings happen on each Dockie's own address,
  and each Dockie keeps its own PIN.
* **Needs:** `avahi-utils` (the installer adds it; if apt is busy it's tried again at the next
  update and the rest of Dockie carries on). Switch it off under **Settings → More Dockies**.
* **Don't call a Pi `btc-lotto` itself.** A Pi with that hostname answers there by itself, so the
  others leave the name alone while they've heard from it in the last 15 minutes. To share the
  address, give that Pi its own name (run on it, then wait a minute):
```
sudo hostnamectl set-hostname btc-lotto-zero
sudo sed -i 's/^127\.0\.1\.1.*/127.0.1.1\tbtc-lotto-zero/' /etc/hosts
sudo reboot
```
  Its own page then moves to http://btc-lotto-zero.local (SSH too:
  `ssh YOURUSER@btc-lotto-zero.local`). Settings, PIN, stats and wins all stay as they are.

## Update all, win alert and the guide (v2.0 - v2.3)
- **Update all.** When a newer version is out, the dashboard and each status page show which Dockies
  are behind and an **Update all** button. It asks for one PIN, then that Dockie updates itself and
  asks the others on the home network to do the same. A Dockie only listens to a request from a
  Dockie it already knows on the home network, at most once every ten minutes, and all the request
  can do is start the normal update (the official release, with automatic roll-back).
- **Check for updates on the home page (v2.2).** When nothing is known to be behind, the dashboard
  and each status page show the versions and a **Check for updates** button: every Dockie looks for
  a newer official version and installs it if there is one. From v2.3 the button on the shared address
  needs no PIN: it is the one thing that page can do, it can only start the normal update, and at most
  once every ten minutes.
- **Quiet and too-hot alerts (v2.11).** The same switch and channel also tell you when a Dockie hasn't
  been heard from for 10 minutes (and when it's back), or has spent 10 minutes at or above its
  ease-off temperature. The other Dockies notice the quiet one, and only one of them sends the
  message, so it needs at least two Dockies in the herd; if they all lose power at once, nobody is
  left to tell you.
- **Low power (v2.13).** If the Pi isn't getting enough volts it slows its chip to 600 MHz. Dockie
  notices, times itself with all its cores and then with one fewer at a time (a few minutes), and
  keeps whichever is fastest; it looks again once a day and after a restart. The dashboard shows
  **Low power** and, with phone alerts on, you get one message. The real fix is a short, thick cable
  and the official power supply for that Pi.
- **Win alert.** Off by default. **Settings → Phone alerts** gives you a random secret channel name:
  install the free [ntfy](https://ntfy.sh) app, subscribe to that name, tick the box and save. If a
  Dockie ever wins, your phone gets "Dockie WON a Bitcoin block!". The message never contains your
  Bitcoin address. **Send a test alert** checks it works.
  **One channel for all your Dockies (v2.1):** set it up on one and the others copy the channel name
  and the on/off switch within a minute or two. A Dockie only copies from a Dockie on the home
  network that pays into the same Bitcoin address (they compare a scrambled form of the address,
  never the address itself), and the newest saved setting wins.
- **Guide.** A new **Guide** tab has a picture of Dockie's screen - tap any part to see what it
  means - plus every mood and plain-English meanings for "closest guess", "practice guesses",
  "the odds" and the rest. It's also linked from the bottom of the shared dashboard.

![The guide](preview-guide.png)

## Pico herd display (v2.4, fixed in v2.5)
A Raspberry Pi Pico (or Pico H) with the Waveshare **Pico-ePaper-2.13** screen becomes a little desk
screen for the whole herd: the combined speed, total guesses, the closest guess, and every Dockie
with its eyes and speed. Plug it into any Dockie's USB port; that Dockie powers it and sends it the
picture. The Pico needs no Wi-Fi, no settings and no updates of its own.

![Pico herd display: first switch-on, then the herd](preview-pico.png)

**Set it up (once, about two minutes, on any Windows PC or Mac):**
1. Push the screen onto the Pico's pins. The screen board has a drawing of the Pico on it; line the
   Pico's USB end up with the drawing's USB end.
2. Download **[dockie-herd-display.uf2](pico/dockie-herd-display.uf2)** (on GitHub, click the file,
   then the download button).
3. **Hold down the white BOOTSEL button** on the Pico, and while holding it, plug the Pico into the
   PC with a USB cable. Let go. A drive called **RPI-RP2** opens, like a USB stick.
4. Drag **dockie-herd-display.uf2** onto that drive. The drive closes by itself after a few seconds
   (Windows may say it was removed badly - that's normal). The screen flashes and says **Hello!**
5. Unplug it from the PC and plug it into a Dockie running v2.4 or newer (press **Check for updates**
   on the home page if it's older). The herd appears within half a minute, and updates every three
   minutes (sooner when a Dockie joins, leaves or wins). The screen flashes black and white when it
   changes: that's normal for e-paper.

**Which USB port:** a Pi 3 - any of the big USB ports. A Pi Zero - the micro-USB port marked **USB**
(the middle one, not PWR), with a micro-USB OTG adapter or an OTG cable. Use a cable that carries
data: some phone-charging cables only carry power, and then nothing appears.

**The BOOTSEL button, once it's set up:**
- **Upside down?** Press BOOTSEL once to turn the picture round. It remembers.
- **Blank, very faint or a mess?** Hold BOOTSEL for **5 seconds**: it switches between the two
  versions of this screen (V4, the newest, and V3), and says which on the screen. It remembers.
- **"Zzz"** means it hasn't heard from its Dockie for five minutes: check the Dockie is on and the
  cable is a data cable.

Only one Dockie needs a Pico; it shows every Dockie it can see on the home network. From v2.6 the
herd list marks the Dockie that has a Pico display plugged in. From v2.8 the shared dashboard shows
the Pico as a slim e-ink strip under the Dockie it's plugged into (the herd's name count and total
speed), with when it last changed and its screen type. Hover over it or tap it and (from v2.9) the pill itself grows into
the full picture, where it is plugged in, its screen and its program. A Dockie never
sends anything but a short hello to a USB device until that device answers as a herd display.
**v2.5:** the first .uf2 never drove the screen (the Pico answered the Dockie but the screen stayed
blank), and a Dockie that was switched on before a Pico was first plugged in could not open it. Both
are fixed: put the new .uf2 on the Pico the same way as before, and update the Dockie.

To rebuild the .uf2 yourself: `sh pico/build-uf2.sh` (MicroPython 1.24.1 with
`pico/dockie_pico.py` built in).

## No screen?
Dockie runs perfectly well without the e-paper HAT - the web page becomes the display.

* **New install:** the installer asks "Have you got the e-paper screen fitted?". Answer **n**.
  It then skips SPI and the Waveshare driver, and prints the PIN at the end (write it down -
  there's no screen to show it; it's also in `/var/lib/btc-lotto-web/pin`). With a Pico herd display
  plugged in, the PIN comes up on that when you open the login page.
  Unattended: `BTC_LOTTO_SCREEN=no sudo -E bash install.sh`.
* **Already installed:** **Settings → Screen → "No screen - this web page only"**. Takes effect
  within seconds, no reboot.
* **Fitting a screen later:** pick the model on the same page; it starts drawing straight away.

With no screen the screen program sits idle instead of restarting over and over, the rotate
button disappears, and the status page's little screen picture is labelled as "what it would be
showing". Updates still work: a switched-off screen service no longer counts as a failed update.
