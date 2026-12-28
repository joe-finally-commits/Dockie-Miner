#!/bin/bash
# btc-lotto installer for Raspberry Pi OS (Pi Zero 2 W + Waveshare 2.13" e-Paper HAT).
#   sudo bash install.sh        (safe to run again to update; keeps your settings and stats)
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "Run with sudo:  sudo bash install.sh"; exit 1; }
HERE="$(cd "$(dirname "$0")" && pwd)"
APP=/opt/btc-lotto
CDIR=/etc/btc-lotto
CONF=$CDIR/btc-lotto.ini

echo "==> Installing packages"
PKGS="python3 python3-pil python3-spidev python3-gpiozero fonts-dejavu-core git avahi-daemon unattended-upgrades"
# when the updater runs this and everything is already there, leave apt alone: it may be busy with
# the Pi's own security updates, and a busy or offline apt must never make an update fail
if [ "${BTC_LOTTO_UNATTENDED:-}" = 1 ] && dpkg -s $PKGS >/dev/null 2>&1; then
  echo "    (already installed)"
else
  for try in 1 2 3; do
    apt-get update -qq || true
    if apt-get install -y -qq $PKGS python3-rpi.gpio python3-lgpio >/dev/null 2>&1 \
       || apt-get install -y -qq $PKGS >/dev/null; then break; fi
    [ "$try" = 3 ] && { echo "Couldn't install packages (is apt busy or the internet down?)"; exit 1; }
    echo "    apt is busy - trying again in a minute"; sleep 60
  done
fi
systemctl enable --now avahi-daemon >/dev/null 2>&1 || true    # makes http://<name>.local work
# avahi-utils lets the Dockies share one address (http://btc-lotto.local). It's a nice-to-have:
# if apt is busy or offline it's simply tried again at the next update, and nothing else waits on it
if ! command -v avahi-publish >/dev/null 2>&1; then
  apt-get install -y -qq avahi-utils >/dev/null 2>&1 \
    || echo "    (couldn't add avahi-utils just now - the shared address turns on after the next update)"
fi

# a screen is optional: without one, Dockie runs on the web page alone
SCREEN=yes
if [ -f "$CONF" ] && grep -q '^ *model *= *none' "$CONF"; then SCREEN=no; fi
if [ "${BTC_LOTTO_UNATTENDED:-}" != 1 ] && [ ! -f "$CONF" ]; then
  read -rp "Have you got the e-paper screen fitted? [Y/n]: " A || true
  case "${A:-y}" in [Nn]*) SCREEN=no ;; esac
fi
[ "${BTC_LOTTO_SCREEN:-}" = no ] && SCREEN=no

mkdir -p "$APP"
if [ "$SCREEN" = yes ]; then
  echo "==> Turning on SPI (the screen's connection)"
  raspi-config nonint do_spi 0 || true
  echo "==> Getting the Waveshare screen driver"
else
  echo "==> No screen: skipping the screen driver"
fi
if [ "$SCREEN" = yes ] && [ ! -d "$APP/waveshare_epd" ]; then
  T=$(mktemp -d)
  git clone -q --depth 1 --filter=blob:none --sparse https://github.com/waveshareteam/e-Paper "$T/ep"
  git -C "$T/ep" sparse-checkout set RaspberryPi_JetsonNano/python/lib/waveshare_epd
  cp -r "$T/ep/RaspberryPi_JetsonNano/python/lib/waveshare_epd" "$APP/"
  rm -rf "$T"
fi

echo "==> Installing btc-lotto"
install -m 755 "$HERE/miner.py" "$HERE/display.py" "$HERE/web.py" "$HERE/pico.py" "$APP/"
install -m 644 "$HERE/moods.py" "$HERE/eyes.py" "$HERE/herd.py" "$HERE/records.py" "$APP/"
install -m 755 "$HERE/updater.py" "$APP/"
install -m 644 "$HERE/VERSION" "$APP/"

# "Faster guessing" (on unless it's switched off on the settings page) needs one small file built for this Pi. It's a
# nice-to-have: if it can't be built, Dockie simply guesses the normal way and nothing else changes
echo "==> Building the fast guesser"
build_fast() {
  command -v gcc >/dev/null 2>&1 || apt-get install -y -qq gcc >/dev/null 2>&1 || return 1
  local new="$APP/fasthash.so.new" wide=""
  # a 32-bit system doesn't use the chip's wide registers unless it's told to
  if [ "$(dpkg --print-architecture)" = armhf ] && grep -qiE 'neon|asimd' /proc/cpuinfo; then
    wide="-march=armv7-a -mfpu=neon-vfpv4"
  fi
  nice gcc -O3 $wide -ffreestanding -nostdlib -shared -fPIC -o "$new" "$HERE/fasthash.c" 2>/dev/null && chmod 755 "$new" && mv -f "$new" "$APP/fasthash.so"
}
build_fast || { rm -f "$APP/fasthash.so" "$APP/fasthash.so.new"; echo "    (couldn't build it - guessing stays at normal speed)"; }
id btclotto >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin btclotto

# settings live in /etc/btc-lotto/ (the settings page may write there, nothing else)
install -d -m 775 -o root -g btclotto "$CDIR"
[ -f /etc/btc-lotto.ini ] && [ ! -f "$CONF" ] && mv /etc/btc-lotto.ini "$CONF"
if [ ! -f "$CONF" ]; then
  cp "$HERE/btc-lotto.ini.example" "$CONF"
  read -rp "Your Bitcoin RECEIVING address (or press Enter to add it on the settings page later): " ADDR || true
  if [[ "${ADDR:-}" =~ ^(bc1[02-9ac-hj-np-z]{11,71}|[13][1-9A-HJ-NP-Za-km-z]{25,34})$ ]]; then
    sed -i "s|^address =.*|address = $ADDR|" "$CONF"
  elif [ -n "${ADDR:-}" ]; then
    echo "   That doesn't look like a Bitcoin address - add it on the settings page instead."
  fi
  read -rp "Name your miner (press Enter for Dockie): " NAME || true
  NAME="$(echo "${NAME:-Dockie}" | tr -cd 'A-Za-z0-9 _-' | cut -c1-12)"
  sed -i "s|^name =.*|name = ${NAME:-Dockie}|" "$CONF"
fi
[ "$SCREEN" = no ] && sed -i "s|^model =.*|model = none|" "$CONF"
grep -q '^stats_dir' "$CONF" || sed -i 's|^\[paths\]|[paths]\nstats_dir = /run/btc-lotto|' "$CONF"
grep -q '^\[paths\]' "$CONF" || printf '\n[paths]\nstate_dir = /var/lib/btc-lotto\nstats_dir = /run/btc-lotto\n' >> "$CONF"
chown btclotto:btclotto "$CONF"; chmod 644 "$CONF"

cat > /etc/systemd/system/btc-lotto-miner.service <<UNIT
[Unit]
Description=btc-lotto solo Bitcoin miner
StartLimitIntervalSec=0
After=network-online.target
Wants=network-online.target

[Service]
ExecStart=/usr/bin/python3 $APP/miner.py $CONF
Restart=always
RestartSec=3
Nice=15
DynamicUser=yes
StateDirectory=btc-lotto
RuntimeDirectory=btc-lotto
RuntimeDirectoryMode=0755
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
PrivateDevices=yes
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX

[Install]
WantedBy=multi-user.target
UNIT

cat > /etc/systemd/system/btc-lotto-web.service <<UNIT
[Unit]
Description=btc-lotto settings page
StartLimitIntervalSec=0
After=network-online.target

[Service]
ExecStart=/usr/bin/python3 $APP/web.py
Environment=BTC_LOTTO_CONF=$CONF
Restart=always
RestartSec=3
User=btclotto
Group=btclotto
AmbientCapabilities=CAP_NET_BIND_SERVICE
CapabilityBoundingSet=CAP_NET_BIND_SERVICE
StateDirectory=btc-lotto-web
StateDirectoryMode=0755
ReadWritePaths=$CDIR
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
PrivateDevices=yes
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectControlGroups=yes
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX
MemoryMax=80M

[Install]
WantedBy=multi-user.target
UNIT

cat > /etc/systemd/system/btc-lotto-display.service <<UNIT
[Unit]
Description=btc-lotto e-paper display
StartLimitIntervalSec=0
After=btc-lotto-miner.service btc-lotto-web.service

[Service]
WorkingDirectory=$APP
Environment=PYTHONPATH=$APP
ExecStart=/usr/bin/python3 $APP/display.py
Restart=always
RestartSec=15

[Install]
WantedBy=multi-user.target
UNIT

# the Pico herd display: sends the herd picture to a Pico plugged into any USB port. It runs as a
# throwaway user whose only extra right is the serial-port group, and only says anything more than
# hello to a device that answers. (No device allow-list: one naming USB serial ports is ignored when
# the service starts before the first Pico is ever plugged in, which locked the Pico out.)
cat > /etc/systemd/system/btc-lotto-pico.service <<UNIT
[Unit]
Description=btc-lotto Pico herd display
StartLimitIntervalSec=0
After=btc-lotto-miner.service btc-lotto-web.service
ConditionPathExists=$APP/pico.py

[Service]
WorkingDirectory=$APP
Environment=PYTHONPATH=$APP
ExecStart=/usr/bin/python3 $APP/pico.py
Restart=always
RestartSec=15
Nice=10
DynamicUser=yes
RuntimeDirectory=btc-lotto-pico
RuntimeDirectoryMode=0755
SupplementaryGroups=dialout
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
PrivateNetwork=yes
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectControlGroups=yes
MemoryMax=80M

[Install]
WantedBy=multi-user.target
UNIT

cat > /etc/systemd/system/btc-lotto-update.service <<UNIT
[Unit]
Description=btc-lotto auto-update (checks GitHub for a new version)
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
ExecStart=/usr/bin/python3 $APP/updater.py
Nice=10
TimeoutStartSec=45min
UNIT

cat > /etc/systemd/system/btc-lotto-update.timer <<UNIT
[Unit]
Description=Check for btc-lotto updates nightly and soon after boot

[Timer]
OnBootSec=15min
OnCalendar=*-*-* 03:20
RandomizedDelaySec=40min
Persistent=true

[Install]
WantedBy=timers.target
UNIT

# every few hours, just LOOK for a new version so the web page can say "update available"
cat > /etc/systemd/system/btc-lotto-update-check.service <<UNIT
[Unit]
Description=btc-lotto: see if a new version is out (installs nothing)
Wants=network-online.target
After=network-online.target

[Service]
Type=oneshot
ExecStart=/usr/bin/python3 $APP/updater.py --check
UNIT

cat > /etc/systemd/system/btc-lotto-update-check.timer <<UNIT
[Unit]
Description=Look for btc-lotto updates every few hours

[Timer]
OnBootSec=5min
OnUnitActiveSec=4h
RandomizedDelaySec=20min

[Install]
WantedBy=timers.target
UNIT

# logging in to the web page drops this file, so Dockie looks for a new version straight away
cat > /etc/systemd/system/btc-lotto-update-check.path <<UNIT
[Unit]
Description=btc-lotto: look for an update when someone logs in to the web page

[Path]
PathExists=/var/lib/btc-lotto-web/check-now
Unit=btc-lotto-update-check.service

[Install]
WantedBy=multi-user.target
UNIT

# the settings page's "Check for updates now" button drops this file
cat > /etc/systemd/system/btc-lotto-update.path <<UNIT
[Unit]
Description=btc-lotto "check for updates now" button

[Path]
PathExists=/var/lib/btc-lotto-web/update-now

[Install]
WantedBy=multi-user.target
UNIT
mkdir -p /var/lib/btc-lotto-update

echo "==> Set-and-forget tweaks"
# never give up restarting a service (StartLimitIntervalSec=0 above); and if the whole Pi ever
# freezes, the hardware watchdog reboots it, and everything starts again by itself
mkdir -p /etc/systemd/system.conf.d /etc/systemd/journald.conf.d
printf '[Manager]\nRuntimeWatchdogSec=15s\nRebootWatchdogSec=2min\n' > /etc/systemd/system.conf.d/btc-lotto-watchdog.conf
# keep logs small so the SD card never fills up
printf '[Journal]\nSystemMaxUse=50M\n' > /etc/systemd/journald.conf.d/btc-lotto.conf
systemctl restart systemd-journald || true
# Wi-Fi power saving makes Pi Zeros drop off the network now and then - turn it off
if [ -d /etc/NetworkManager/conf.d ]; then
  printf '[connection]\nwifi.powersave = 2\n' > /etc/NetworkManager/conf.d/btc-lotto-wifi.conf
  systemctl reload NetworkManager 2>/dev/null || true
fi
# security updates install themselves (no automatic reboots)
printf 'APT::Periodic::Update-Package-Lists "1";\nAPT::Periodic::Unattended-Upgrade "1";\n' > /etc/apt/apt.conf.d/20auto-upgrades
systemctl daemon-reexec

systemctl daemon-reload
systemctl enable btc-lotto-miner btc-lotto-web btc-lotto-display btc-lotto-pico >/dev/null
systemctl enable --now btc-lotto-update.timer btc-lotto-update.path btc-lotto-update-check.timer btc-lotto-update-check.path >/dev/null 2>&1 || true
systemctl restart btc-lotto-web btc-lotto-miner btc-lotto-display btc-lotto-pico
sleep 3
# the web page makes the PIN the first time it starts, which can take a while on a small Pi
PIN=/var/lib/btc-lotto-web/pin
for _ in $(seq "${BTC_LOTTO_PIN_WAIT:-40}"); do [ -s "$PIN" ] && break; sleep 1; done
if [ "$SCREEN" = yes ]; then NOPIN='see the screen'; else NOPIN="not ready yet - in a minute, run:  sudo cat $PIN"; fi
echo
if [ "$SCREEN" = yes ]; then
  echo "Done! In about a minute the screen shows the settings address and PIN:"
else
  echo "Done! No screen, so open the page below. WRITE THE PIN DOWN - there's no screen to show it"
  echo "(it's also kept in /var/lib/btc-lotto-web/pin):"
fi
echo "    http://$(hostname).local     (or http://$(hostname -I | awk '{print $1}'))"
echo "    All your Dockies, whichever is switched on:  http://btc-lotto.local"
echo "    PIN: $(cat "$PIN" 2>/dev/null || echo "$NOPIN")"
echo "Logs:  journalctl -u btc-lotto-miner -f     (Ctrl+C to stop)"
echo "Everything starts by itself after a power cut or reboot - no need to log in again."
[ "$SCREEN" = yes ] && echo "If the screen stays blank, run:  sudo reboot"
exit 0
