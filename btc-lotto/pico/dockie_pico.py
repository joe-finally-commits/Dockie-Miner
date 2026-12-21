# Dockie herd display for a Raspberry Pi Pico (or Pico H) with the Waveshare Pico-ePaper-2.13.
#
# Plug the Pico into any Dockie's USB port and it shows the whole herd. The Dockie draws the
# picture and sends it down the USB cable; this program only shows it - so the Pico needs no
# Wi-Fi, no settings and no updates of its own.
#
# The BOOTSEL button (the only button on the Pico):
#   press it            -> turn the picture upside down (and remember)
#   hold it 5 seconds   -> switch between the two versions of the screen (V4 / V3) (and remember)
import framebuf, machine, micropython, select, sys, time, ubinascii
from machine import Pin, SPI
try:
    import rp2
    _boot = rp2.bootsel_button
except (ImportError, AttributeError):
    _boot = lambda: 0

VERSION = "2"
W, H = 250, 128          # the panel's memory is 250 x 128; 122 rows of it are visible
LOST = 300               # seconds without a picture before saying the Dockie has gone quiet
SETTINGS = "dockie-settings.txt"

V3_LUT = b'\x80J@\x00\x00\x00\x00\x00\x00\x00\x00\x00@J\x80\x00\x00\x00\x00\x00\x00\x00\x00\x00\x80J@\x00\x00\x00\x00\x00\x00\x00\x00\x00@J\x80\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x0f\x00\x00\x00\x00\x00\x00\x0f\x00\x00\x0f\x00\x00\x02\x0f\x00\x00\x00\x00\x00\x00\x01\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00""""""\x00\x00\x00"\x17A\x0026'


class Panel:
    """The 2.13" e-paper panel, used the long way round (250 wide, 122 tall)."""
    def __init__(self, v3=False):
        self.v3 = v3
        # The SPI bus first: setting it up also claims pin 8 (its unused "data in" line), which is
        # the screen's DC pin - so DC has to be made an ordinary output AFTER this, or it never moves.
        self.spi = SPI(1, baudrate=4_000_000, sck=Pin(10), mosi=Pin(11))
        self.rst = Pin(12, Pin.OUT)
        self.dc = Pin(8, Pin.OUT)
        self.cs = Pin(9, Pin.OUT, value=1)
        self.busy = Pin(13, Pin.IN, Pin.PULL_UP)

    def cmd(self, c, data=None):
        self.dc(0); self.cs(0); self.spi.write(bytes([c])); self.cs(1)
        if data is not None:
            self.dc(1); self.cs(0); self.spi.write(data); self.cs(1)

    def wait(self, limit=10000):
        t = time.ticks_ms()
        time.sleep_ms(10)
        while self.busy() == 1 and time.ticks_diff(time.ticks_ms(), t) < limit:
            time.sleep_ms(10)

    def init(self):
        self.rst(1); time.sleep_ms(20); self.rst(0); time.sleep_ms(2); self.rst(1); time.sleep_ms(20)
        time.sleep_ms(100)
        self.wait()
        self.cmd(0x12)                                # software reset
        self.wait()
        self.cmd(0x01, b"\xf9\x00\x00")               # 250 gate lines
        self.cmd(0x11, b"\x07")                       # landscape: fill down the columns
        self.cmd(0x44, b"\x00\x0f")                   # RAM window: x 0..15 bytes
        self.cmd(0x45, b"\x00\x00\xf9\x00")           # y 0..249
        self.cmd(0x4e, b"\x00")
        self.cmd(0x4f, b"\x00\x00")
        self.cmd(0x3c, b"\x05")                       # border
        self.cmd(0x21, b"\x00\x80")
        self.cmd(0x18, b"\x80")                       # built-in temperature sensor
        self.wait()
        if self.v3:                                   # the V3 panel brings its own waveform
            self.cmd(0x32, V3_LUT[:153]); self.wait()
            self.cmd(0x3f, V3_LUT[153:154])
            self.cmd(0x03, V3_LUT[154:155])
            self.cmd(0x04, V3_LUT[155:158])
            self.cmd(0x2c, V3_LUT[158:159])

    def show(self, stream):
        """stream: 4000 bytes in the panel's own order. A full refresh (it flashes once)."""
        self.init()
        self.cmd(0x4e, b"\x00"); self.cmd(0x4f, b"\x00\x00")
        self.cmd(0x24, stream)
        self.cmd(0x22, b"\xc7" if self.v3 else b"\xf7")
        self.cmd(0x20)
        self.wait()
        self.cmd(0x10, b"\x01")                       # deep sleep between pictures: no ghosting, no wear


_REV = bytes(sum(((i >> k) & 1) << (7 - k) for k in range(8)) for i in range(256))


class Screen:
    def __init__(self):
        self.flip, self.v3 = self.load()
        self.panel = Panel(self.v3)
        self.buf = bytearray(W * H // 8)              # what's on screen, landscape, rows 0..121 used
        self.fb = framebuf.FrameBuffer(self.buf, W, H, framebuf.MONO_VLSB)
        self.last = None

    @staticmethod
    def load():
        try:
            s = open(SETTINGS).read()
            return "flip" in s, "v3" in s
        except OSError:
            return False, False

    def save(self):
        try:
            with open(SETTINGS, "w") as f:
                f.write(("flip " if self.flip else "") + ("v3" if self.v3 else "v4"))
        except OSError:
            pass

    def stream(self):
        # The panel takes the picture in bands of 8 rows, bottom band first, and shows rows 6..127
        # of its memory. Upright, the picture moves down 6 rows; turned round, each band is taken
        # top band first, back to front, with its bits reversed (which lands it in rows 6..127).
        if self.flip:
            b = self.buf
            return b"".join(bytes(_REV[v] for v in reversed(b[j * W:(j + 1) * W])) for j in range(H // 8))
        out = bytearray(W * H // 8)
        o = framebuf.FrameBuffer(out, W, H, framebuf.MONO_VLSB)
        o.fill(1)
        o.blit(self.fb, 0, 6)
        return b"".join(out[j * W:(j + 1) * W] for j in range(H // 8 - 1, -1, -1))

    def show(self, force=False):
        s = self.stream()
        if force or s != self.last:
            self.panel.show(s)
            self.last = s


def big(fb, text, x, y, scale, c=0):
    """The built-in 8x8 letters, made bigger."""
    one = bytearray(8)
    g = framebuf.FrameBuffer(one, 8, 8, framebuf.MONO_HLSB)
    for ch in text:
        g.fill(0); g.text(ch, 0, 0, 1)
        for yy in range(8):
            for xx in range(8):
                if g.pixel(xx, yy):
                    fb.fill_rect(x + xx * scale, y + yy * scale, scale, scale, c)
        x += 8 * scale


def eyes(fb, x, y, shut=False):
    """Dockie's two eyes."""
    for ex in (x, x + 34):
        if shut:
            fb.fill_rect(ex, y + 18, 26, 5, 0)
        else:
            fb.fill_rect(ex + 3, y, 20, 40, 0)
            fb.fill_rect(ex, y + 3, 26, 34, 0)
            fb.fill_rect(ex + 13, y + 7, 7, 9, 1)     # the shine


def note(scr, title, lines, shut=False):
    fb = scr.fb
    fb.fill(1)
    eyes(fb, 12, 22, shut)
    big(fb, title, 86, 14, 2)
    for i, ln in enumerate(lines):
        fb.text(ln, 86, 42 + i * 12, 0)
    fb.hline(0, 106, W, 0)
    fb.text("BOOTSEL: turn round", 6, 111, 0)
    fb.text("v" + VERSION, W - 20, 111, 0)
    scr.show()


def waiting(scr):
    note(scr, "Hello!", ["I'm a Dockie herd", "display. Plug me", "into a Dockie's", "USB port."])


def lost(scr):
    note(scr, "Zzz", ["Haven't heard from", "my Dockie for a", "while. Is it on?", "Check the cable."], shut=True)


def check_button(scr):
    """Short press: turn the picture round. Hold 5 seconds: switch V4/V3 screen type."""
    if not _boot():
        return
    t = time.ticks_ms()
    while _boot():
        if time.ticks_diff(time.ticks_ms(), t) > 5000:
            scr.v3 = not scr.v3
            scr.panel.v3 = scr.v3
            scr.save()
            note(scr, "V3" if scr.v3 else "V4", ["Screen type changed.", "Hold BOOTSEL 5 s", "to change back."])
            while _boot():
                time.sleep_ms(50)
            return "type"
        time.sleep_ms(20)
    scr.flip = not scr.flip
    scr.save()
    scr.show(force=True)
    return "flip"


def main():
    micropython.kbd_intr(-1)          # pictures are plain text, but never let them stop the program
    scr = Screen()
    waiting(scr)
    poll = select.poll()
    poll.register(sys.stdin, select.POLLIN)
    heard = None
    while True:
        check_button(scr)
        if poll.poll(200):
            line = sys.stdin.readline().strip()
            if line.startswith("DOCKIE?"):
                sys.stdout.write("DOCKIE-PICO %s %s %s\n" % (VERSION, "v3" if scr.v3 else "v4", "flip" if scr.flip else "up"))
            elif line.startswith("DOCKIE-BOOT"):
                # get ready for a new program without anyone holding BOOTSEL: the Pico restarts as
                # the RPI-RP2 drive, and whatever it is plugged into can copy a new .uf2 onto it
                sys.stdout.write("BOOT\n")
                time.sleep_ms(300)
                machine.bootloader()
            elif line.startswith("F "):
                try:
                    data = ubinascii.a2b_base64(line[2:])
                except ValueError:
                    data = b""
                if len(data) == len(scr.buf):
                    scr.buf[:] = data
                    scr.show()
                    heard = time.time()
                    sys.stdout.write("OK\n")
                else:
                    sys.stdout.write("BAD\n")
        if heard and time.time() - heard > LOST:
            lost(scr)
            heard = None


if __name__ == "__main__":
    main()
