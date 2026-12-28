# Dockie — the desktop Bitcoin lottery miner: full build guide

## 1. What you need

| Part | Notes |
|---|---|
| Raspberry Pi Zero 2 W | **with the GPIO header soldered on** ("Zero 2 WH"), or solder one yourself |
| Waveshare 2.13" e-Paper HAT, V4 (250×122, black/white) | the Pwnagotchi screen; usually comes with standoffs and screws |
| microSD card, 8 GB+ | |
| 5 V 2.5 A micro-USB power supply | |
| **Right-angle (90°) micro-USB cable**, angled DOWN | only 13 mm of space under the board |
| Small heatsink for the Pi's chip, **6 mm tall or less** | it mines 24/7 |
| 4 × M2.5 screws, about 18 mm (self-tapping or machine) | or strong double-sided foam tape instead |
| 1.75 mm 3D-printer filament offcut | two 49 mm pieces become the door hinge pins |

## 2. The case

**Outside: 112 mm long × 48 mm wide × 52 mm tall** (about the size of a deck of cards on its side).
It's a scale model of a 20 ft shipping container.

* Inside space: about 104 × 42 × 47 mm
* Screen window: 50 × 25 mm, in one long side
* Two cargo doors at the back that open, on filament hinge pins
* Lift-off roof (it also keeps the hinge pins in)
* Vents in the roof, back wall and floor; cable exits under the doors

### Print it (PLA is fine)
Layer 0.2 mm, 3 walls, 15 % infill. Container orange, red or blue looks great.

| File | How to place it | Supports |
|---|---|---|
| body.stl | upright, as it opens | none (the window top is a 50 mm bridge) |
| roof.stl | as it opens (the top face is on the bed) | none |
| door_left.stl, door_right.stl | **standing upright** on their bottom edge | none, but use a **brim** |

Clean any stringing out of the hinge holes with a 2 mm drill bit or a straightened paperclip.

## 3. Flash the SD card
1. Install **Raspberry Pi Imager** on your PC.
2. Device: **Raspberry Pi Zero 2 W**. OS: **Raspberry Pi OS (other) → Raspberry Pi OS Lite (64-bit)**. Storage: your SD card.
3. Click **Next → Edit settings**:
   * Hostname: a name of its own, such as **btc-lotto-zero** (this becomes its own web address,
     http://btc-lotto-zero.local). Don't use plain **btc-lotto**: that's the address all your
     Dockies share, see "One address for all of them" below.
   * Username and password: your choice (write them down)
   * Wi-Fi: your network name and password, country **GB**
   * Services tab: **Enable SSH** (use password authentication)
4. **Save → Yes** and let it write the card.

## 4. Put the electronics together (outside the case first)
1. Stick the **heatsink** on the Pi's main chip (the square silver chip in the middle).
2. Screw the standoffs that came with the screen into the Pi's 4 corner holes.
3. Push the **e-Paper HAT** onto the Pi's pins, screen facing away from the Pi.
4. Put in the SD card, plug in power, and wait about 2 minutes for the first start-up.

## 5. Install the software
On your PC (PowerShell), with **btc-lotto.tgz** in Downloads (use the username you picked):
```
cd $HOME\Downloads
scp btc-lotto.tgz YOURUSER@btc-lotto-zero.local:
ssh YOURUSER@btc-lotto-zero.local
```
(First time it asks "continue connecting?": type **yes**. Then your password.)

Then on the Pi:
```
tar xzf btc-lotto.tgz
cd btc-lotto
sudo bash install.sh
```
It asks for your **Bitcoin receiving address** (press Enter to add it later on the web page) and a
**name** (Enter = Dockie). At the end it prints the web address and the PIN. Takes ~10 minutes.

## 6. Set it up from your phone
1. The screen shows **SET ME UP** or **SETTINGS** with the address and a **PIN**.
2. On a phone or PC on the same Wi-Fi, open **http://btc-lotto-zero.local** (the hostname you picked)
   (or the `http://192.168...` address shown under it).
3. Type the PIN, fill in your Bitcoin **receiving** address (copy it from your wallet app), press **Save**.
4. Within a minute Dockie starts mining and the face appears.

If the picture is upside down once it's in the case, tick **Turn the picture upside down** and Save.

## 7. Fit it in the case
1. Unplug the power and lift the roof off.
2. Hold the Pi + screen stack inside, **screen against the window**, with:
   * the Pi's **micro-USB ports at the bottom** (pointing at the floor)
   * the **SD card end towards the closed end** of the container (away from the doors)
3. Fix it: screw the 4 M2.5 screws from the back, through the Pi, the standoffs and the screen board,
   into the 4 posts on the inside of the window wall. Snug, not tight. Or use foam tape.
   If the screen sits off-centre in the window, see "Adjusting the window" below.
4. Plug the **right-angle cable into the port marked PWR IN** (the one nearest the corner, not the
   middle "USB" one), run the cable along the floor and out through the notch under the doors.
5. Hang the doors: line up each door's knuckles with the post's knuckles and push a **49 mm piece of
   filament** down through the hole in the top of the corner post, through all the knuckles.
6. Put the roof back on (its rim drops inside the walls and keeps the pins in). Plug in the power.

## 8. Everyday
* Status and settings: **http://btc-lotto.local** on your phone, then tap your Dockie. When you open its
  login page, the PIN comes up on that Dockie's own screen for two minutes. No screen? On the Pi:
  `sudo cat /var/lib/btc-lotto-web/pin`
* **Settings → Mining → Faster guessing** is on from the start, and tells you how much faster it is on your
  Pi. Switch it off if you'd like it to run a little cooler.
* The home screen (face, speed, best, shares) updates itself every
  5 seconds. Every 15 minutes it peeks at today's odds, the Bitcoin network and the log book for a few
  seconds each - change how often (or turn it off) on the Settings page.
* Live log (on the Pi): `journalctl -u btc-lotto-miner -f` (Ctrl+C to stop)
* Updates install themselves overnight from https://github.com/joe-finally-commits/dockie-miner
  (turn off or "Check for updates" on the Settings page). If an update doesn't start properly it is
  rolled back automatically. Settings and stats are always kept.
* Power: about 2–3 W, a few pounds a year.

## If an SD card dies
Your other Dockies keep a copy of this one's records (guesses, closest guess, birthday, any wins). The
status page says who has one, under **Machine → Records kept on**.
1. Put a new card in the **same Pi** and install Dockie on it as usual (section 5).
2. On its settings page, enter the **same Bitcoin address** as before, and its name.
3. Leave it on with at least one other Dockie running. Its records come back by themselves in about five
   minutes, and the status page says so.

Settings and the PIN aren't copied, so you choose those again. With only one Dockie, there are two copies
on its own card: that covers a power cut or a damaged file, but not a dead card.

## Troubleshooting
| Problem | Fix |
|---|---|
| Screen stays blank | `sudo reboot`; check the HAT is pushed fully onto all 40 pins |
| Screen is garbled | older screen: set **Screen** to V3 on the settings page |
| `btc-lotto.local` won't open | find the Pi's address in your router's device list and open `http://` + that |
| Face says it's hot | check the heatsink; lower **CPU cores** to 3 on the settings page |
| "Can't reach any pool" | Wi-Fi problem; check the Pi is in range |

## Adjusting the window
If the glass sits off-centre, open `btc-container/btc-container.scad`, change `win_dx` (left/right) or
`win_dz` (up/down) in mm, and export the body again:
`openscad -D 'part="body"' -o body.stl btc-container.scad`

## Honest odds
Roughly a 1 in 10,000,000,000,000 chance per day of winning a block (3.125 BTC + fees, paid straight
to your address by the solo pool). It's a lottery ticket that costs pennies, not an investment.

## Adding another Dockie
1. Flash a second Pi and run the same install (`sudo bash install.sh`).
2. On its settings page, paste the **same Bitcoin address** and give it a different name
   ("Loft", "Shed", ...).
3. Within about 10 seconds, each one's status page shows **The herd**: every Dockie, their
   combined speed and their combined odds. Click a name to open that one.

They only talk on your home network, and only to say "here I am - this is my speed". One Dockie
can never change another's settings. Turn it off under **Settings → More Dockies**.

### One address for all of them
Open **http://btc-lotto.local** on any phone or computer at home and you get a list of all your
Dockies - tap one to open its own page (then type its PIN, once per phone). Whichever Dockie is
switched on answers that address, so it keeps working when one is unplugged.

If one of your Pis is itself called **btc-lotto** (the old advice), it keeps that address to
itself. Give it its own name by running this on that Pi, then wait a minute:
```
sudo hostnamectl set-hostname btc-lotto-zero
sudo sed -i 's/^127\.0\.1\.1.*/127.0.1.1\tbtc-lotto-zero/' /etc/hosts
sudo reboot
```
After that its own page is **http://btc-lotto-zero.local**, and http://btc-lotto.local becomes
the shared "pick one" page. Nothing else changes: settings, PIN, stats and wins all stay.

## Quick build: a Raspberry Pi 3 with no screen
No soldering, no screen, no questions during the install. The web page is the display.

**Parts:** Raspberry Pi 3B or 3B+, a microSD card (8 GB+), a proper 5.1 V 2.5 A micro-USB supply (not
a USB hub: a weak supply halves the speed), and optionally a 30 mm 5 V fan. **Case:**
`case/pi3unit-body.stl` and `case/pi3unit-lid.stl` ([how to print and fit it](../case/README.md)).

1. In **Raspberry Pi Imager** choose Raspberry Pi 3, then **Raspberry Pi OS (other) -> Raspberry Pi OS
   Lite (64-bit)**, then your card. In its settings give it a hostname of its own (such as
   **btc-lotto-loft**, not plain btc-lotto), a username and password, your Wi-Fi (country GB), and turn
   on **SSH** with a password. Write the card.
2. Put the card in the Pi, plug it in, wait about 3 minutes, then from your computer run
   `ssh YOURUSER@btc-lotto-loft.local`
3. Paste this one line. It takes about 10 minutes and ends by showing the web address and a **PIN**:
   ```
   sudo apt-get update && sudo apt-get install -y git && git clone https://github.com/joe-finally-commits/Dockie-Miner ~/dockie && cd ~/dockie/btc-lotto && sudo BTC_LOTTO_SCREEN=no bash install.sh < /dev/null
   ```
4. Open that address on your phone, type the PIN, and fill in your Bitcoin **receiving** address and a
   name. It starts mining within a minute. Lost the PIN? `sudo cat /var/lib/btc-lotto-web/pin`

## Running without the screen
Answer **n** to "Have you got the e-paper screen fitted?" during the install, or pick
**Settings → Screen → "No screen - this web page only"** on a Dockie you already have.
Everything else works the same; the web page is the display. Write the PIN down at the end of
the install, because there's no screen to show it (`sudo cat /var/lib/btc-lotto-web/pin` if you
lose it). If a Pico herd display is plugged into it, the PIN comes up there when you open the login page.
