# A pretend Pico for tests: the e-paper panel is replaced by a recorder. Every picture the program
# sends to the panel's memory (command 0x24) is saved as panel-NNN.bin when the panel is told to
# show it (command 0x20), with the screen-type setting used (0x22) in panel-NNN.txt.
import os
_n = [len([f for f in os.listdir(".") if f.endswith(".bin")])]   # carry on counting after a restart
_pins = {}
_taken = set()            # pins the SPI bus has claimed for itself, as the real chip does


class Pin:
    OUT, IN, PULL_UP = 1, 0, 2

    def __init__(self, n, mode=0, pull=None, value=None):
        self.n, self.v = n, value or 0
        _pins[n] = self
        _taken.discard(n)         # made after the SPI bus: an ordinary pin again

    def __call__(self, v=None):
        if v is None:
            return 0          # BUSY never busy
        self.v = v

    value = __call__


class SPI:
    def __init__(self, *a, **k):
        self.cmd, self.data, self.ram, self.mode = None, bytearray(), b"", b""
        if "miso" not in k:
            _taken.add(8)         # SPI1's default "data in" pin - also the screen's DC pin

    def write(self, b):
        if 8 in _taken:              # DC was set up before the bus: on a real Pico it would not move
            return
        if _pins[8].v == 0:          # DC low: a command
            self._done()
            self.cmd, self.data = b[0], bytearray()
            if self.cmd == 0x20:
                _n[0] += 1
                with open("panel-%03d.bin" % _n[0], "wb") as f:
                    f.write(self.ram)
                with open("panel-%03d.txt" % _n[0], "w") as f:
                    f.write("%02x" % self.mode[0])
        else:
            self.data.extend(b)

    def _done(self):
        if self.cmd == 0x24:
            self.ram = bytes(self.data)
        elif self.cmd == 0x22:
            self.mode = bytes(self.data)


def bootloader():
    open("bootloader", "w").close()      # the real one restarts the Pico as the RPI-RP2 drive
    raise SystemExit
