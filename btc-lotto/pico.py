#!/usr/bin/env python3
"""btc-lotto pico - the herd on a little desk screen.

Plug a Pico herd display (a Raspberry Pi Pico with the Waveshare Pico-ePaper-2.13, running
pico/dockie_pico.py) into any USB port of any Dockie. This program finds it, draws the whole
herd as a picture and sends it down the cable every few minutes. The Pico only shows what it is
sent, so it never needs Wi-Fi, settings or updates of its own: its look improves with Dockie's.

Nothing else is ever written to a USB device: a device must first answer the hello with
"DOCKIE-PICO" before it is sent anything else.
Test without a Pico:  python3 pico.py --png desk.png"""
import base64, glob, json, os, select, signal, sys, termios, time, tty

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from PIL import Image, ImageDraw  # noqa: E402
import display as D  # noqa: E402
from moods import human, mood, odds, words  # noqa: E402

W, H = 250, 122
EVERY = 180              # seconds between pictures (e-paper flashes on each full refresh; this is kind to it)
SOON = 20                # ...but no more than this often when something important changes
FIND = ["/dev/serial/by-id/*Dockie*", "/dev/serial/by-id/*MicroPython*"]
BIG = D.font(34, True)
MID = D.font(15, True)


def text_r(d, x, y, s, f):
    d.text((x - d.textlength(s, font=f), y), s, font=f, fill=0)


def herd_rows(st, h, name):
    me = {"name": name, "rate": st.get("hashrate") or 0, "mood": mood(st), "temp": st.get("temp"),
          "best": st.get("best_difficulty") or 0, "won": 1 if st.get("block_found") else 0, "me": True}
    peers = sorted(h.get("peers", []), key=lambda p: -(p.get("rate") or 0))
    return [me] + peers


def desk_screen(st, h, name="Dockie"):
    """The whole herd on one 250 x 122 picture: the combined speed big on the left, the facts
    under it, and every Dockie down the right with its eyes and its speed."""
    rows = herd_rows(st, h, name)
    winner = next((r for r in rows if r.get("won")), None)
    if winner:
        return D.block_screen(0, str(winner.get("name") or "Dockie")[:12])
    img = Image.new("1", (W, H), 255)
    d = ImageDraw.Draw(img)
    n = len(rows)
    rate = sum(r.get("rate") or 0 for r in rows)
    total = (st.get("lifetime_hashes") or 0) + sum(p.get("total") or 0 for p in h.get("peers", []))
    best = max([r.get("best") or 0 for r in rows] + [0])
    # top bar
    d.rectangle([0, 0, W, 15], fill=0)
    d.text((4, 1), "THE HERD", font=D.F["mb"], fill=255)
    right = f"{n} DOCKIE{'S' if n != 1 else ''}  " + time.strftime("%H:%M")
    d.text((W - 4 - d.textlength(right, font=D.F["sb"]), 2), right, font=D.F["sb"], fill=255)
    # left: the combined speed
    num, unit = split_rate(rate)
    d.text((4, 17), num, font=BIG, fill=0)
    nx = 6 + d.textlength(num, font=BIG)
    d.text((nx, 34), unit, font=MID, fill=0)
    d.text((5, 56), "guesses a second" + (" in all" if n > 1 else ""), font=D.F["xs"], fill=0)
    d.line([4, 70, 116, 70], fill=0)
    o = odds(dict(st, hashrate=rate))
    facts = [("Guesses", words(total, short=True)), ("Closest", human(best)),
             ("Today", f"1 in {human(1 / o[0])}" if o and o[0] > 0 else "-")]
    for i, (k, v) in enumerate(facts):
        y = 74 + i * 15
        d.text((5, y), k, font=D.F["s"], fill=0)
        text_r(d, 116, y, v, D.F["sb"])
    d.line([121, 19, 121, H - 3], fill=0)
    # right: every Dockie (up to 4; more shows "+N more")
    show = rows[:4] if n <= 4 else rows[:3]
    top, bot = 18, H - (12 if n > 4 else 1)
    rh = (bot - top) // len(show)
    fastest = max([r.get("rate") or 0 for r in show] + [1])
    eh = max(10, min(rh - 6, 22))
    ew = int(eh * 122 / 86)
    for i, r in enumerate(show):
        y = top + i * rh
        if i:
            for x in range(126, W - 2, 3):
                d.point((x, y), fill=0)
        cy = y + rh // 2
        img.paste(D.mini_eyes(r.get("mood") or "work", ew, eh), (126, cy - eh // 2))
        tx = 130 + ew
        num, unit = split_rate(r.get("rate") or 0)
        sp = num + unit[:-3]                         # "4.1M": the big number already says H/s
        room = W - 6 - tx - d.textlength(sp, font=D.F["xsb"])
        nm = str(r.get("name") or "Dockie")[:12]
        while nm and d.textlength(nm, font=D.F["sb"]) > room:
            nm = nm[:-1]
        d.text((tx, cy - 11), nm, font=D.F["sb"], fill=0)
        text_r(d, W - 3, cy - 10, sp, D.F["xsb"])
        # a thin bar: this Dockie's speed against the fastest
        bx0, bx1 = tx, W - 3
        d.rectangle([bx0, cy + 3, bx1, cy + 6], outline=0, fill=255)
        f = int((bx1 - bx0 - 2) * min(1.0, (r.get("rate") or 0) / fastest))
        if f > 0:
            d.rectangle([bx0 + 1, cy + 4, bx0 + 1 + f, cy + 5], fill=0)
    if n > 4:
        text_r(d, W - 3, H - 11, f"+{n - 3} more", D.F["xsb"])
    return img


def split_rate(rate):
    """4.1e6 -> ("4.1", "MH/s"), split so the number can be big and the unit small."""
    v, pre = rate or 0, ""
    for p in ("k", "M", "G", "T"):
        if v < 1000:
            break
        v, pre = v / 1000, p
    return (f"{v:.1f}" if v < 100 else f"{v:.0f}"), pre + "H/s"


def frame(img):
    """The picture as the Pico wants it: 250 x 128, 1 bit, in columns of 8 (white = 1)."""
    full = Image.new("1", (W, 128), 255)
    full.paste(img.convert("1"), (0, 0))
    px = full.load()
    out = bytearray(W * 16)
    for page in range(16):
        for x in range(W):
            b = 0
            for bit in range(8):
                if px[x, page * 8 + bit]:
                    b |= 1 << bit
            out[page * W + x] = b
    return bytes(out)


class Pico:
    """One Pico herd display on the end of a USB serial port."""
    def __init__(self, path):
        self.path = path
        self.fd = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        tty.setraw(self.fd)
        a = termios.tcgetattr(self.fd)
        a[3] &= ~termios.ECHO
        termios.tcsetattr(self.fd, termios.TCSANOW, a)
        self.pending = b""

    def close(self):
        try:
            os.close(self.fd)
        except OSError:
            pass

    def line(self, wait):
        end = time.time() + wait
        while time.time() < end:
            if b"\n" in self.pending:
                ln, self.pending = self.pending.split(b"\n", 1)
                return ln.strip().decode("ascii", "replace")
            r, _, _ = select.select([self.fd], [], [], max(0.0, end - time.time()))
            if r:
                chunk = os.read(self.fd, 512)
                if not chunk:
                    raise OSError("unplugged")
                self.pending = (self.pending + chunk)[-4096:]
        return None

    def send(self, data):
        view = memoryview(data)
        while view:
            select.select([], [self.fd], [], 5)
            n = os.write(self.fd, view)
            view = view[n:]

    def hello(self):
        self.pending = b""
        termios.tcflush(self.fd, termios.TCIFLUSH)
        for _ in range(3):
            self.send(b"\nDOCKIE?\n")
            end = time.time() + 2
            while time.time() < end:
                ln = self.line(end - time.time())
                if ln and ln.startswith("DOCKIE-PICO"):
                    return ln
        return None

    def show(self, raw):
        self.send(b"F " + base64.b64encode(raw) + b"\n")
        end = time.time() + 20                      # a full e-paper refresh takes a few seconds
        while time.time() < end:
            ln = self.line(end - time.time())
            if ln in ("OK", "BAD"):
                return ln == "OK"
        return False


def candidates():
    seen, out = set(), []
    for pat in FIND:
        for p in sorted(glob.glob(pat)):
            real = os.path.realpath(p)
            if real not in seen:
                seen.add(real)
                out.append(p)
    return out


def important(st, h, name):
    """What, if it changes, is worth a picture straight away."""
    rows = herd_rows(st, h, name)
    return (len(rows), tuple(sorted(str(r.get("name")) for r in rows)), any(r.get("won") for r in rows))


def pin_here(c):
    """Should the PIN be on the Pico right now? Only if this Dockie has no screen of its own."""
    return c["model"] == "none" and bool(c["address"]) and D.pin_wanted()


STATE = "/run/btc-lotto-pico/pico.json"     # read by the web page: which Dockie has a Pico on it


def note(n, hello="", shown=0.0):
    """Tell this Dockie's web page (and so the herd) about the Pico display plugged in: what it said
    when it answered ("DOCKIE-PICO 2 v4 up") and when it last took a picture."""
    w = (hello or "").split()
    info = {"on": n, "at": int(time.time()),
            "fw": w[1][:8] if len(w) > 1 else "", "kind": w[2][:4] if len(w) > 2 else "",
            "flip": len(w) > 3 and w[3] == "flip", "shown": int(shown or 0)}
    try:
        tmp = STATE + ".tmp"
        with open(tmp, "w") as f:
            json.dump(info, f)
        os.replace(tmp, STATE)
    except OSError:
        pass


def run():
    running = [True]
    signal.signal(signal.SIGTERM, lambda *_: running.__setitem__(0, False))
    picos = {}                       # path -> [Pico, last sent at, last "important", was it the PIN]
    not_ours = {}                                    # path -> when it last failed the hello
    while running[0]:
        for p in candidates():
            if p in picos or time.time() - not_ours.get(p, 0) < 300:
                continue
            try:
                pc = Pico(p)
                hi = pc.hello()
                if hi:
                    pc.said = hi
                    picos[p] = [pc, 0.0, None, False]
                    print(f"herd display found on {p}", flush=True)
                else:
                    pc.close()
                    not_ours[p] = time.time()
            except OSError:
                not_ours[p] = time.time()
        pin = False
        if picos:
            c = D.read_config()
            # no screen of its own: this is where the PIN goes when someone opens the login page
            pin = pin_here(c)
            st, h = D.read_stats(c["stats"]), D.read_herd()
            imp = important(st, h, c["name"])
            raw = None
            for p, slot in list(picos.items()):
                pc, last, was, had_pin = slot
                due = pin != had_pin or time.time() - last >= EVERY \
                    or (imp != was and time.time() - last >= SOON)
                if not due:
                    continue
                try:
                    raw = raw or frame(D.pin_screen(c["name"]) if pin else desk_screen(st, h, c["name"]))
                    if pc.show(raw):
                        slot[1:] = [time.time(), imp, pin]
                    else:
                        hi = pc.hello()                  # maybe it was turned round or switched V3/V4
                        if not hi:
                            raise OSError("stopped answering")
                        pc.said = hi
                except OSError:
                    pc.close()
                    picos.pop(p, None)
                    print(f"herd display on {p} gone", flush=True)
        first = next(iter(picos.values()), None)
        note(len(picos), getattr(first[0], "said", "") if first else "", first[1] if first else 0)
        for _ in range(10):
            if not running[0] or (picos and pin_here(c) != pin):
                break
            time.sleep(1)
    for pc, _, _, had_pin in picos.values():
        if had_pin:                                  # e-paper keeps its picture: don't leave the PIN on it
            try:
                pc.show(frame(desk_screen(D.read_stats(c["stats"]), D.read_herd(), c["name"])))
            except OSError:
                pass
        pc.close()


if __name__ == "__main__":
    if "--png" in sys.argv:
        c = D.read_config()
        desk_screen(D.read_stats(c["stats"]), D.read_herd(), c["name"]).save(sys.argv[sys.argv.index("--png") + 1])
    else:
        run()
