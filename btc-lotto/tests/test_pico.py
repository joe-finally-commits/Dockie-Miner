"""Run: python3 tests/test_pico.py   - the Pico herd display, end to end.

The Dockie side (pico.py) is tested for real. The Pico side (pico/dockie_pico.py) is run in real
MicroPython when a `micropython` program is found (on PATH, or MICROPYTHON=/path/to/micropython),
with the e-paper panel swapped for a recorder (tests/fake_pico). The two talk over a pretend USB
cable (a pty), exactly as they do for real. Pictures the panel would show are decoded the way
Waveshare's own driver sends them and compared pixel for pixel."""
import os, pty, shutil, signal, subprocess, sys, tempfile, time
HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.join(HERE, "..")
sys.path.insert(0, APP)
from PIL import Image, ImageChops  # noqa: E402
import pico  # noqa: E402

ok = 0
def check(cond, what):
    global ok
    if not cond:
        raise SystemExit("FAIL: " + what)
    ok += 1
    print("  ok -", what)

OUT = os.environ.get("PICO_PNG_DIR")          # set to keep the pictures for looking at


def stats(rate=4.1e6, **kw):
    s = {"hashrate": rate, "lifetime_hashes": 3.2e12, "best_difficulty": 4210.0, "temp": 48.0,
         "block_found": False, "uptime": 3600}
    s.update(kw)
    return s


def peer(name, rate, **kw):
    p = {"name": name, "rate": rate, "total": 1e11, "best": 900.0, "mood": "work", "won": 0}
    p.update(kw)
    return p


# --- the picture -------------------------------------------------------------------------------
check(pico.split_rate(4.1e6) == ("4.1", "MH/s") and pico.split_rate(950) == ("950", "H/s")
      and pico.split_rate(0) == ("0.0", "H/s") and pico.split_rate(123456) == ("123", "kH/s"),
      "speeds are split into a number and a unit")

for n in (0, 2, 3, 6):
    h = {"peers": [peer(f"Dockie {i}", 1e5 * (i + 1)) for i in range(n)]}
    img = pico.desk_screen(stats(), h, "Kitchen")
    check(img.size == (250, 122) and img.mode == "1", f"the herd picture is 250 x 122 with {n + 1} Dockie(s)")
    if OUT:
        img.save(os.path.join(OUT, f"desk-{n + 1}.png"))

long = {"peers": [peer("A-really-long-dockie-name", 9.9e8)]}
pico.desk_screen(stats(), long, "Another-very-long-name")
check(True, "very long names and big speeds still draw")

won = pico.desk_screen(stats(), {"peers": [peer("Shed", 1e5, won=1)]}, "Kitchen")
check(won.size == (250, 122), "if any Dockie wins, the whole screen says so")

# --- telling the web page a Pico is plugged in ----------------------------------------------------
_sd = tempfile.mkdtemp(); pico.STATE = os.path.join(_sd, "pico.json")
pico.note(1)
import json as _json
with open(pico.STATE) as _f:
    _s = _json.load(_f)
check(_s["on"] == 1 and abs(_s["at"] - time.time()) < 5 and not os.path.exists(pico.STATE + ".tmp"),
      "pico.py notes for the web page that a Pico is plugged in")
pico.STATE = "/nonexistent-dir/pico.json"; pico.note(1)
check(True, "...and carries on quietly if it can't")

# --- packing: 250 x 128, columns of 8 pixels, white = 1 ------------------------------------------
probe = Image.new("1", (250, 122), 255)
for x, y in ((0, 0), (249, 0), (0, 121), (100, 37)):
    probe.putpixel((x, y), 0)
raw = pico.frame(probe)
def bit(raw, x, y):
    return (raw[(y // 8) * 250 + x] >> (y % 8)) & 1
check(len(raw) == 4000, "a frame is 4000 bytes")
check(all(bit(raw, x, y) == 0 for x, y in ((0, 0), (249, 0), (0, 121), (100, 37))), "black pixels land in the right bits")
check(bit(raw, 1, 0) == 1 and bit(raw, 100, 36) == 1 and bit(raw, 5, 125) == 1, "everything else stays white")


# --- what the panel would show -----------------------------------------------------------------
def panel_picture(ram):
    """Undo Waveshare's landscape send (pages 15..0, 250 bytes each) and keep the 122 rows the
    panel actually shows (rows 6..127 of its memory)."""
    img = Image.new("1", (250, 128), 255)
    px = img.load()
    for j in range(16):
        page = 15 - j
        for x in range(250):
            b = ram[j * 250 + x]
            for k in range(8):
                px[x, page * 8 + k] = 255 if (b >> k) & 1 else 0
    return img.crop((0, 6, 250, 128))


def same(a, b):
    return ImageChops.difference(a.convert("L"), b.convert("L")).getbbox() is None


MP = os.environ.get("MICROPYTHON") or shutil.which("micropython")
if not MP:
    print(f"\n{ok} passed (MicroPython not found: the Pico side was not run)")
    sys.exit(0)

work = tempfile.mkdtemp()
env = dict(os.environ, MICROPYPATH=os.path.join(HERE, "fake_pico") + ":" + os.path.join(APP, "pico"))
procs = []


def start():
    master, slave = pty.openpty()
    p = subprocess.Popen([MP, "-c", "import dockie_pico; dockie_pico.main()"], cwd=work, env=env,
                         stdin=master, stdout=master, stderr=subprocess.PIPE, start_new_session=True)
    procs.append(p)
    os.close(master)
    return p, os.ttyname(slave), slave


def frames():
    return sorted(f for f in os.listdir(work) if f.startswith("panel-") and f.endswith(".bin"))


def wait_frames(n, t=10):
    end = time.time() + t
    while time.time() < end and len(frames()) < n:
        time.sleep(0.05)
    return frames()


def last():
    f = frames()[-1]
    with open(os.path.join(work, f), "rb") as fh:
        ram = fh.read()
    with open(os.path.join(work, f.replace(".bin", ".txt"))) as fh:
        mode = fh.read()
    return panel_picture(ram), mode


try:
    p, path, keep = start()
    check(len(wait_frames(1)) == 1, "on power-up the Pico shows its hello screen by itself")
    hello_pic, mode = last()
    if OUT:
        hello_pic.save(os.path.join(OUT, "pico-hello.png"))
    check(mode == "f7", "it drives a V4 screen to begin with")
    check(hello_pic.getbbox() is not None and hello_pic.convert("L").getextrema()[0] == 0, "the hello screen has something on it")

    dev = pico.Pico(path)
    hi = dev.hello()
    check(hi == "DOCKIE-PICO 2 v4 up", "the Pico answers the Dockie's hello: " + str(hi))

    h = {"peers": [peer("Shed", 1.2e5), peer("Loft", 2.4e6, mood="hot")]}
    desk = pico.desk_screen(stats(), h, "Kitchen")
    check(dev.show(pico.frame(desk)), "a herd picture goes down the cable and the Pico says OK")
    got, mode = last()
    check(len(frames()) == 2 and same(got, desk), "the panel shows exactly the picture the Dockie drew, pixel for pixel")
    if OUT:
        got.save(os.path.join(OUT, "pico-desk.png"))

    check(dev.show(pico.frame(desk)) and len(frames()) == 2, "the same picture again does not flash the screen")
    check(dev.show(b"\0" * 10) is False, "a broken picture is refused (BAD) and the screen is left alone")
    check(len(frames()) == 2, "...and nothing new was shown")

    dev.send(b"rubbish\n\x03\x03import os\nF !!!!\n")
    time.sleep(0.3)
    check(dev.hello() == "DOCKIE-PICO 2 v4 up", "junk, Ctrl-C and typed Python do not stop it")
    check(p.poll() is None, "the Pico program is still running")

    # short press of BOOTSEL: turn round
    btn = os.path.join(work, "button")
    open(btn, "w").close(); time.sleep(0.4); os.remove(btn)
    wait_frames(3)
    got, _ = last()
    check(same(got, desk.rotate(180)), "a press of BOOTSEL turns the picture upside down")
    check(dev.hello() == "DOCKIE-PICO 2 v4 flip", "...and the Pico says it is turned round")
    check(dev.show(pico.frame(desk)) and len(frames()) == 3, "new pictures keep the turned-round setting")

    # it remembers after being unplugged
    os.killpg(p.pid, signal.SIGKILL); p.wait(); dev.close(); os.close(keep)
    p, path, keep = start()
    wait_frames(4)
    dev = pico.Pico(path)
    check(dev.hello() == "DOCKIE-PICO 2 v4 flip", "it remembers being turned round after being unplugged")
    check(same(last()[0].rotate(180), hello_pic), "...and its hello screen is turned round too")

    # hold BOOTSEL 5 seconds: the other version of the screen
    n0 = len(frames())
    open(btn, "w").close(); time.sleep(5.6); os.remove(btn)
    wait_frames(n0 + 1)
    check(last()[1] == "c7", "holding BOOTSEL 5 seconds switches to the V3 screen")
    check(dev.hello() == "DOCKIE-PICO 2 v3 flip", "...and the Pico says so")
    check(dev.show(pico.frame(desk)) and last()[1] == "c7" and same(last()[0], desk.rotate(180)),
          "pictures still arrive on the V3 setting")
    dev.send(b"DOCKIE-BOOT\n")
    check(dev.line(3) == "BOOT" and p.wait(5) is not None and os.path.exists(os.path.join(work, "bootloader")),
          "asked to, it restarts ready for a new program with no button held")
    dev.close(); os.close(keep)

    # something that is not a Pico display: the Dockie only ever says hello to it
    master, slave = pty.openpty()
    stranger = pico.Pico(os.ttyname(slave))
    t = time.time()
    check(stranger.hello() is None and time.time() - t < 8, "a device that does not answer is given up on")
    os.set_blocking(master, False)
    heard = b""
    try:
        while True:
            c = os.read(master, 4096)
            if not c:
                break
            heard += c
    except (BlockingIOError, OSError):
        pass
    check(heard.replace(b"\r", b"") == b"\nDOCKIE?\n" * 3, "it was sent nothing but the hello")
    stranger.close(); os.close(master); os.close(slave)
finally:
    for p in procs:
        if p.poll() is None:
            os.killpg(p.pid, signal.SIGKILL)
        err = p.stderr.read().decode(errors="replace").strip()
        if err and "Killed" not in err:
            print("  (Pico said:", err[-600:], ")")
    shutil.rmtree(work, ignore_errors=True)

print(f"\n{ok} passed")
