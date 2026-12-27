#!/usr/bin/env python3
"""btc-lotto display - draws the miner on a Waveshare 2.13" e-Paper HAT (250x122).

One home screen (face, speed, best, shares) that updates itself
every few seconds with quick partial refreshes, plus an occasional peek at the odds, the
Bitcoin network and the log book. The setup screen (web address + PIN) only shows until a
Bitcoin address has been saved; after that the PIN comes up for a couple of minutes whenever
someone opens this Dockie's login page, and goes as soon as they're in.
Without the screen (or with --png FILE) it saves pictures instead, for testing."""
import configparser, json, os, signal, socket, sys, threading, time, urllib.request
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from moods import human, duration, luck_days, mood, saying, odds, wins, words  # noqa: E402
import eyes  # noqa: E402

W, H = 250, 122
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"

CONF = os.environ.get("BTC_LOTTO_CONF", "/etc/btc-lotto/btc-lotto.ini")
WEB_DIR = os.environ.get("BTC_LOTTO_WEB_DIR", "/var/lib/btc-lotto-web")
PIN_FILE = os.path.join(WEB_DIR, "pin")
PIN_WANTED = os.path.join(WEB_DIR, "pin-wanted")     # the web page touches this when someone needs the PIN
PIN_SHOW = 120              # seconds the PIN stays up
try:
    VERSION = open(os.path.join(HERE, "VERSION")).read().strip()[:8]
except OSError:
    VERSION = "?"
REFRESH = 5                 # seconds between home-screen updates
FULL_EVERY = 600            # a full (flashing) refresh every 10 minutes clears e-ink ghosting
PEEK_SECONDS = 12           # how long each extra screen stays up
EXTRA_CHOICES = {"off": 0, "5": 5, "15": 15, "30": 30, "60": 60}   # minutes between peeks


def font(size, bold=False, path=None):
    try:
        return ImageFont.truetype(path or (BOLD if bold else FONT), size)
    except OSError:
        return ImageFont.load_default()


F = {k: font(*v) for k, v in {"s": (10,), "m": (12,), "mb": (12, True), "l": (16, True),
                              "xl": (22, True), "rate": (20, True), "say": (11, True), "sb": (10, True),
                              "xs": (9,), "xsb": (9, True)}.items()}


def italic(img, xy, text, fnt, slant=0.2):
    """Draw slanted (italic) text: the italic DejaVu font isn't installed on Raspberry Pi OS by
    default, so draw it upright and shear it."""
    tmp = ImageDraw.Draw(Image.new("1", (1, 1)))
    w, h = int(tmp.textlength(text, font=fnt)) + 4, fnt.size + 6
    pad = int(h * slant) + 1
    layer = Image.new("L", (w + pad, h), 0)
    ImageDraw.Draw(layer).text((pad, 0), text, font=fnt, fill=255)
    sheared = layer.transform(layer.size, Image.AFFINE, (1, slant, -slant * h, 0, 1, 0), resample=Image.BILINEAR)
    mask = sheared.point(lambda v: 255 if v > 110 else 0).convert("1")
    img.paste(0, (xy[0] - pad + int(slant * h / 2), xy[1]), mask)


class Net:
    """Network facts from public APIs, fetched in the background (no keys, a few calls an hour)."""
    def __init__(self):
        self.data, self.at, self.busy = {}, 0, False

    def _fetch(self):
        for key, url, pick in [
            ("height", "https://mempool.space/api/blocks/tip/height", lambda j: int(j)),
            ("gbp", "https://api.coingecko.com/api/v3/simple/price?ids=bitcoin&vs_currencies=gbp",
             lambda j: float(j["bitcoin"]["gbp"])),
            ("net_rate", "https://mempool.space/api/v1/mining/hashrate/3d", lambda j: float(j["currentHashrate"])),
        ]:
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "btc-lotto"})
                with urllib.request.urlopen(req, timeout=10) as r:
                    self.data[key] = pick(json.loads(r.read().decode()))
            except Exception:
                pass
        self.busy = False

    def get(self):
        if time.time() - self.at > 600 and not self.busy:
            self.at, self.busy = time.time(), True
            threading.Thread(target=self._fetch, daemon=True).start()
        return self.data


def wrap(d, text, fnt, width, lines=2):
    out, cur = [], ""
    for word in text.split():
        t = (cur + " " + word).strip()
        if d.textlength(t, font=fnt) <= width:
            cur = t
        else:
            if cur:
                out.append(cur)
            cur = word
    if cur:
        out.append(cur)
    return out[:lines]


def blank():
    img = Image.new("1", (W, H), 255)
    return img, ImageDraw.Draw(img)


def top_bar(d, left, st):
    """Top line: text on white, thin rule underneath."""
    d.text((3, 0), left, font=F["mb"], fill=0)
    right = ("● " if st.get("connected") else "○ ") + time.strftime("%H:%M")
    d.text((W - 3 - d.textlength(right, font=F["m"]), 0), right, font=F["m"], fill=0)
    d.line([0, 15, W, 15], fill=0)


LOOKS = [0, 0, 0, -1, 0, 0, 0, 1]                # glance left now and then, then right
BLINKERS = ("work", "hot", "grumpy", "glum")      # moods whose eyes are open normal shapes


def home_screen(st, tick, name="Dockie", shut=False):
    """The main screen: Dockie's eyes on the left; speed, totals and what it's saying on the right."""
    img, d = blank()
    born = st.get("born")
    top_bar(d, name + ">" + (f"  day {int((time.time() - born) // 86400) + 1}" if born else ""), st)
    # the eyes, big, on the left
    eyes.draw(d, mood(st), LOOKS[tick % len(LOOKS)], shut, lambda size: font(size, True))
    # live numbers on the right, in plain words
    x = 132
    d.text((x, 17), human(st.get("hashrate", 0), "H/s"), font=F["rate"], fill=0)
    d.text((x, 39), words(st.get("hashrate", 0), True) + " guesses/sec", font=F["s"], fill=0)
    d.text((x, 53), "total", font=F["xs"], fill=0)
    d.text((x + 26, 53), words(st.get("lifetime_hashes", 0), True), font=F["xsb"], fill=0)
    # what it's saying (right column, under the numbers) - changes every minute or so
    for i, line in enumerate(wrap(d, saying(st, tick // 12), F["say"], W - x - 7, 2)):
        italic(img, (x, 71 + i * 12), line, F["say"])
    # bottom line
    d.line([0, H - 15, W, H - 15], fill=0)
    temp = st.get("temp")
    left = f"UP {duration(st.get('uptime', 0))}" + (f"  {temp:.0f}°C" if temp else "") \
        + f"  {st.get('active_threads', 0)}/{st.get('threads', 0)} cores"
    d.text((3, H - 13), left, font=F["s"], fill=0)
    pool = (st.get("pool") or "no pool").split(":")[0].replace("solo.", "")
    pool = pool[:16]
    right = f"{pool}  v{VERSION}"                 # version shows when an update has landed
    d.text((W - 3 - d.textlength(right, font=F["s"]), H - 13), right, font=F["s"], fill=0)
    return img


def table_screen(title, rows, st):
    img, d = blank()
    top_bar(d, title, st)
    for i, (k, v) in enumerate(rows):
        y = 19 + i * 17
        d.text((3, y), k, font=F["m"], fill=0)
        d.text((W - 3 - d.textlength(v, font=F["mb"]), y), v, font=F["mb"], fill=0)
    return img


def extra_screens(st, net, name="Dockie"):
    """The occasional peeks: odds, the Bitcoin network, the log book."""
    out = []
    img, d = blank()
    top_bar(d, "TODAY'S ODDS", st)
    o = odds(st)
    if o:
        per_day, secs = o
        d.text((3, 20), "Chance of a block today", font=F["m"], fill=0)
        d.text((3, 35), f"1 in {human(1 / per_day)}", font=F["xl"], fill=0)
        d.text((3, 64), "Expected wait for a win", font=F["m"], fill=0)
        d.text((3, 79), duration(secs), font=F["l"], fill=0)
        nd = st.get("network_difficulty") or 0
        share = st.get("hashrate", 0) / ((net.get("net_rate") or nd * 2 ** 32 / 600) or 1)
        d.text((3, H - 13), f"My share of the world: {share:.1e}", font=F["s"], fill=0)
    else:
        d.text((3, 40), "Warming up the dice...", font=F["l"], fill=0)
    out.append(img)
    nd = st.get("network_difficulty") or 0
    out.append(table_screen("BITCOIN NETWORK", [
        ("Block height", f"{net['height']:,}" if net.get("height") else "-"),
        ("Difficulty", human(nd) if nd else "-"),
        ("World hashrate", human(net["net_rate"], "H/s") if net.get("net_rate") else "-"),
        ("BTC price", f"£{net['gbp']:,.0f}" if net.get("gbp") else "-"),
        ("Prize if I win", f"3.125 BTC ≈ £{3.125 * net['gbp']:,.0f}" if net.get("gbp") else "3.125 BTC + fees"),
        ("Hashes tried", human(st.get("lifetime_hashes", 0)))], st))
    bw = st.get("best_when")
    out.append(table_screen(f"{name.upper()}'S LOG BOOK", [
        ("Hashes tried", human(st.get("lifetime_hashes", 0))),
        ("Shares", f"{st.get('lifetime_shares', 0):,}" + (f" ({st['lifetime_rejected']} rej)" if st.get("lifetime_rejected") else "")),
        ("Best ever", human(st.get("best_difficulty", 0)) + (time.strftime("  %d %b", time.localtime(bw)) if bw else "")),
        ("New bests", f"{st.get('bests_count', 0)}  (last {duration(time.time() - bw)} ago)" if bw else "none yet"),
        ("Time mining", duration(st.get("lifetime_uptime", 0))),
        ("Born", time.strftime("%d %b %Y", time.localtime(st["born"])) if st.get("born") else "-")], st))
    h = read_herd()
    if h.get("peers"):                      # only when there are other Dockies to show
        out.append(herd_screen(st, h, name))
    return out


def mini_eyes(md, w, h):
    """Dockie's eyes for a given mood, shrunk to fit a row of the herd screen."""
    big = Image.new("1", (W, H), 255)
    eyes.draw(ImageDraw.Draw(big), md if md in eyes_moods() else "work", 0, False, lambda size: font(size, True))
    small = big.crop((4, 18, 126, 104)).convert("L").resize((w, h), Image.LANCZOS)
    return small.point(lambda v: 255 if v > 150 else 0).convert("1")


def eyes_moods():
    from moods import MOOD_WORDS
    return MOOD_WORDS


def herd_screen(st, h, name="Dockie"):
    """Every Dockie in the house as a row: its eyes, name, a bar for its speed, and the number.
    The bars are drawn against the fastest one, so you can see at a glance who is pulling hardest."""
    img, d = blank()
    t = h.get("totals", {})
    top_bar(d, f"THE HERD  x{t.get('count', 1)}", st)
    me = {"name": name, "rate": st.get("hashrate", 0) or 0, "mood": mood(st), "temp": st.get("temp"),
          "cores": [st.get("active_threads", 0), st.get("threads", 0)], "me": True}
    rows = [me] + sorted(h["peers"], key=lambda p: -(p.get("rate") or 0))[:3]
    top_y, bot_y = 17, H - 16
    rh = (bot_y - top_y) // len(rows)                 # 2 Dockies get tall rows, 4 get slim ones
    fastest = max([r.get("rate") or 0 for r in rows] + [1])
    eh = min(rh - 4, 30)
    ew = int(eh * 122 / 86)
    bx0, bx1 = ew + 76, W - 72
    for i, r in enumerate(rows):
        y = top_y + i * rh
        if i:
            for x in range(3, W - 3, 3):                # a dotted line between rows
                d.point((x, y), fill=0)
        cy = y + rh // 2
        img.paste(mini_eyes(r.get("mood") or "work", ew, eh), (3, cy - eh // 2 + 1))
        nm = str(r.get("name", "Dockie"))[:10]
        sub = []
        if r.get("temp"):
            sub.append(f"{r['temp']:.0f}°C")
        co = r.get("cores")
        if co and co[1]:
            sub.append(f"{co[0]}/{co[1]}")
        if r.get("me"):
            sub.append("me")
        if rh >= 24:
            d.text((ew + 8, cy - 12), nm, font=F["mb"], fill=0)
            d.text((ew + 8, cy + 2), " ".join(sub), font=F["xs"], fill=0)
        else:
            d.text((ew + 8, cy - 6), nm, font=F["sb"], fill=0)
        # the bar: an outline the full width, filled as far as this Dockie's share of the fastest
        bh = 8 if rh >= 24 else 6
        d.rounded_rectangle([bx0, cy - bh // 2, bx1, cy + bh // 2], radius=2, outline=0, fill=255)
        fill = int((bx1 - bx0 - 2) * min(1.0, (r.get("rate") or 0) / fastest))
        if fill > 1:
            d.rectangle([bx0 + 1, cy - bh // 2 + 1, bx0 + 1 + fill, cy + bh // 2 - 1], fill=0)
        v = human(r.get("rate") or 0, "H/s")
        d.text((W - 3 - d.textlength(v, font=F["mb"]), cy - 7), v, font=F["mb"], fill=0)
    d.line([0, H - 15, W, H - 15], fill=0)
    d.text((3, H - 13), "TOGETHER", font=F["sb"], fill=0)
    tot = human(t.get("rate", 0), "H/s")
    o = odds(dict(st, hashrate=t.get("rate", 0)))
    right = tot + (f"   1 in {human(1 / o[0])} today" if o else "")
    d.text((W - 3 - d.textlength(right, font=F["sb"]), H - 13), right, font=F["sb"], fill=0)
    return img


HERD_FILE = os.environ.get("BTC_LOTTO_HERD", "/var/lib/btc-lotto-web/herd.json")


def read_herd():
    """What the web program last heard from the other Dockies (it does the talking)."""
    try:
        with open(HERD_FILE) as f:
            h = json.load(f)
        return h if time.time() - h.get("when", 0) < 120 else {}
    except Exception:
        return {}


def block_screen(tick, name="Dockie"):
    img, d = blank()
    d.rectangle([0, 0, W, 15], fill=0)
    tw = d.textlength("WE WON!", font=F["mb"])
    gap = (W - 3 * tw) / 4                      # three, spread evenly across the bar
    for i in range(3):
        d.text((round(gap + i * (tw + gap)), 0), "WE WON!", font=F["mb"], fill=255)
    eyes.draw(d, "party", LOOKS[tick % len(LOOKS)])
    d.text((132, 22), "I FOUND", font=F["rate"], fill=0)
    d.text((132, 48), "A BLOCK!", font=F["rate"], fill=0)
    d.text((132, 76), "Check your", font=F["mb"], fill=0)
    d.text((132, 90), "wallet!", font=F["mb"], fill=0)
    d.line([0, H - 15, W, H - 15], fill=0)
    d.text((3, H - 13), "Checked? Say so on the web page", font=F["s"], fill=0)
    return img


def my_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("192.0.2.1", 9))          # no packet is sent; just picks the LAN address
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return None


def read_pin():
    try:
        with open(PIN_FILE) as f:
            return f.read().strip()
    except OSError:
        return None


def pin_wanted():
    """Has someone opened the login page in the last couple of minutes (and not got in yet)?"""
    try:
        return abs(time.time() - os.path.getmtime(PIN_WANTED)) < PIN_SHOW
    except OSError:
        return False


def pin_screen(name):
    """Someone is at the login page: the PIN, as big as it will go."""
    img, d = blank()
    d.rectangle([0, 0, W, 15], fill=0)
    d.text((4, 0), f"LOG IN TO {name.upper()}", font=F["mb"], fill=255)
    pin = read_pin() or "------"
    half = (len(pin) + 1) // 2
    parts, gap = (pin[:half], pin[half:]), 12       # in two halves: easier to read and type
    size = 54
    while size > 20 and sum(d.textlength(p, font=font(size, True)) for p in parts) + gap > W - 12:
        size -= 1
    big = font(size, True)
    x = (W - sum(d.textlength(p, font=big) for p in parts) - gap) / 2
    for p in parts:
        d.text((x, 57), p, font=big, fill=0, anchor="lm")
        x += d.textlength(p, font=big) + gap
    t = "Type this PIN on the login page"
    d.text(((W - d.textlength(t, font=F["m"])) / 2, 87), t, font=F["m"], fill=0)
    d.line([0, H - 15, W, H - 15], fill=0)
    d.text((3, H - 13), "Not you? Ignore it - it goes away by itself", font=F["s"], fill=0)
    return img


def setup_screen(name):
    """First run only: where the settings page is, and the PIN to unlock it."""
    img, d = blank()
    top_bar(d, f"HI! I'M {name.upper()}", {"connected": False})
    d.text((3, 19), "Set me up - on your phone open:", font=F["m"], fill=0)
    url = f"http://{socket.gethostname()}.local"
    size = 16 if d.textlength(url, font=F["l"]) < W - 6 else 12
    d.text((3, 35), url, font=font(size, True), fill=0)
    ip = my_ip()
    d.text((3, 56), f"or http://{ip}" if ip else "(not on Wi-Fi yet)", font=F["m"], fill=0)
    pin = read_pin()
    d.text((3, 76), "PIN", font=F["m"], fill=0)
    d.text((33, 70), pin or "starting...", font=F["xl"], fill=0)
    d.line([0, H - 15, W, H - 15], fill=0)
    d.text((3, H - 13), "Add your Bitcoin address there!", font=F["mb"], fill=0)
    return img


class Screen:
    def __init__(self, model, rotate):
        self.rotate = rotate
        self.model = model
        self.epd = None
        self.last = None
        self.full_at = 0
        if model == "none":                       # no screen fitted: the web page is the display
            print("no screen set up - running web-only (change it on the settings page)", flush=True)
            return
        try:
            mod = __import__("waveshare_epd." + model, fromlist=["EPD"])
            self.epd = mod.EPD()
            self.epd.init()
            self.epd.Clear(0xFF)
        except Exception as e:
            print(f"no e-paper screen ({e}); saving pictures to /tmp/btc-lotto-screen.png instead", flush=True)

    def show(self, img, full=False):
        if self.rotate:
            img = img.rotate(180)
        full = full or time.time() - self.full_at > FULL_EVERY
        raw = img.tobytes()
        if raw == self.last and not full:
            return                                  # nothing changed - leave the e-ink alone
        self.last = raw
        if not self.epd:
            if self.model != "none":              # a screen was expected: leave a picture to look at
                img.save("/tmp/btc-lotto-screen.png")
            return
        buf = self.epd.getbuffer(img)
        if full:
            self.epd.init()
            self.epd.displayPartBaseImage(buf)     # full refresh, clears ghosting
            self.full_at = time.time()
        else:
            self.epd.displayPartial(buf)           # quick, no flash

    def off(self, img=None):
        if self.epd:
            if img is not None:
                self.show(img, True)
            self.epd.sleep()


def read_config():
    cfg = configparser.ConfigParser()
    cfg.read(CONF)
    dc = cfg["display"] if cfg.has_section("display") else {}
    extra = str(dc.get("extra_screens", "15")).strip().lower()
    return {
        "model": dc.get("model", "epd2in13_V4"),
        "rotate": dc.get("rotate", "no").lower() in ("yes", "true", "1"),
        "extra": EXTRA_CHOICES.get(extra, 15),
        "name": (dc.get("name", "Dockie") or "Dockie").strip()[:12],
        "address": cfg.get("miner", "address", fallback="").strip(),
        "seen": cfg.getint("win", "seen", fallback=0),      # wins the owner has said they've checked
        "stats": os.path.join(cfg.get("paths", "stats_dir", fallback=cfg.get("paths", "state_dir", fallback="/run/btc-lotto")), "stats.json"),
    }


def read_stats(path):
    try:
        with open(path) as f:
            st = json.load(f)
        if time.time() - st.get("time", 0) > 120:
            st["connected"] = False           # miner not running / restarting
        return st
    except Exception:
        return {"connected": False}


def main():
    if "--png" in sys.argv:                       # test mode: render every screen from a stats file
        st = json.load(open(sys.argv[sys.argv.index("--png") + 1]))
        pics = [home_screen(st, t, "Dockie") for t in (0, 1, 24)] + extra_screens(st, Net().data, "Dockie") \
            + [setup_screen("Dockie"), block_screen(0), pin_screen("Dockie")]
        for i, img in enumerate(pics):
            img.save(f"screen{i + 1}.png")
        return

    c = read_config()
    scr = Screen(c["model"], c["rotate"])
    net = Net()
    running = [True]
    signal.signal(signal.SIGTERM, lambda *_: running.__setitem__(0, False))
    tick, full = 0, True
    next_peek = time.time() + 60 * (c["extra"] or 1)
    peek = []                                     # extra screens waiting to be shown
    conf_mt = None
    while running[0]:
        try:
            mt = os.path.getmtime(CONF)
        except OSError:
            mt = None
        if mt != conf_mt:                         # settings saved: reload and redraw cleanly
            if conf_mt is not None:
                full = True
            conf_mt = mt
            c = read_config()
            if c["model"] != scr.model:            # screen added, removed or changed: start it up
                scr.off()
                scr = Screen(c["model"], c["rotate"])
                full = True
            scr.rotate = c["rotate"]
            next_peek = time.time() + 60 * (c["extra"] or 1)
            peek = []
        if c["model"] == "none":                   # nothing to draw: wait for the settings to change
            for _ in range(10):
                if not running[0]:
                    break
                time.sleep(0.5)
                try:
                    if os.path.getmtime(CONF) != conf_mt:
                        break
                except OSError:
                    pass
            continue
        wait = REFRESH
        asked = pin_wanted()
        if not c["address"]:
            pic = setup_screen(c["name"])         # first run only (it has the PIN on it already)
        elif asked:                               # before anything else, even a win: they need it to get in
            pic = pin_screen(c["name"])
        else:
            st = read_stats(c["stats"])
            # a win stays on screen - through restarts and updates - until the owner presses
            # "I've checked my wallet" on the web page
            st["win_unseen"] = wins(st) > c["seen"]
            if st["win_unseen"]:
                pic, peek = block_screen(tick, c["name"]), []
            elif peek or (c["extra"] and time.time() >= next_peek):
                if not peek:
                    peek = extra_screens(st, net.get(), c["name"])
                pic, wait = peek.pop(0), PEEK_SECONDS
                if not peek:                      # last one: next peek counts from when this ends
                    next_peek = time.time() + PEEK_SECONDS + 60 * c["extra"]
            else:
                if c["extra"]:
                    net.get()                     # keep network facts fresh in the background
                pic = home_screen(st, tick, c["name"])
                # a quick blink now and then (eyes shut for a moment, then open again)
                if tick % 6 == 5 and mood(st) in BLINKERS and not full:
                    scr.show(home_screen(st, tick, c["name"], shut=True))
                    time.sleep(0.15)
        scr.show(pic, full)
        full = False
        tick += 1
        for _ in range(wait * 2):
            if not running[0]:
                break
            time.sleep(0.5)
            if pin_wanted() != asked:             # someone needs the PIN, or has finished with it
                break
            try:
                if os.path.getmtime(CONF) != conf_mt:
                    break
            except OSError:
                pass
    if c["model"] == "none":
        return
    img, d = blank()
    top_bar(d, c["name"] + ">", {"connected": False})
    eyes.draw(d, "sleepy", 0, True, lambda size: font(size, True))
    d.text((132, 34), "Dock closed", font=F["l"], fill=0)
    d.text((132, 54), "for now", font=F["l"], fill=0)
    scr.off(img)


if __name__ == "__main__":
    main()
