#!/bin/sh
# Rebuild dockie-herd-display.uf2: MicroPython 1.24.1 for the Raspberry Pi Pico with the herd
# display program built in, so the Pico needs nothing but this one file dragged onto it.
# Needs (Debian/Ubuntu): git cmake gcc-arm-none-eabi libnewlib-arm-none-eabi build-essential python3
# Usage: sh build-uf2.sh            (uses ./micropython, cloning it the first time)
#        MP_DIR=/path/to/micropython sh build-uf2.sh
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
MP_DIR=${MP_DIR:-$HERE/micropython}
if [ ! -d "$MP_DIR" ]; then
    git clone --depth 1 --branch v1.24.1 https://github.com/micropython/micropython.git "$MP_DIR"
fi
make -C "$MP_DIR/mpy-cross" -j4
make -C "$MP_DIR/ports/rp2" BOARD=RPI_PICO submodules
B="$MP_DIR/ports/rp2/boards/DOCKIE_PICO"
mkdir -p "$B"
cp "$HERE"/board/* "$B/"
cat > "$B/manifest.py" <<M
include("\$(PORT_DIR)/boards/manifest.py")
module("dockie_pico.py", base_path="$HERE")
module("main.py", base_path="$HERE")
M
make -C "$MP_DIR/ports/rp2" BOARD=DOCKIE_PICO -j4
cp "$MP_DIR/ports/rp2/build-DOCKIE_PICO/firmware.uf2" "$HERE/dockie-herd-display.uf2"
echo "Built $HERE/dockie-herd-display.uf2"
