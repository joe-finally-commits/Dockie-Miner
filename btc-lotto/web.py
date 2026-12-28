#!/usr/bin/env python3
"""btc-lotto settings website (stdlib only).

Safety design:
  * Only answers devices on your home network (private / link-local / Tailscale addresses).
  * Only answers to its own names (blocks DNS-rebinding tricks from websites you visit), plus the
    shared address all Dockies take turns answering at, which only ever shows the "pick your
    Dockie" page: no login, no forms, nothing that changes anything.
  * Login with the PIN; 5 wrong tries = 10 minute lock. Opening the login page in a browser puts the
    PIN on that Dockie's own screen for two minutes: you have to be in the room to read it. The PIN
    itself is never sent to any page.
  * Session cookie is random, HttpOnly, SameSite=Strict; every form carries a CSRF token.
  * Every setting is checked against a strict whitelist before it is saved; nothing is ever
    run as a command. Saving writes the config file atomically; the miner restarts itself.
  * No JavaScript, strict Content-Security-Policy, no framing.
"""
import configparser, hashlib, hmac, html, http.server, ipaddress, json, os, re, secrets, socket, sys, threading, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from moods import MOOD_WORDS, duration, human as short, long_duration, mood, odds, saying, wins, words  # noqa: E402
from eyes import svg_eyes  # noqa: E402
import herd  # noqa: E402
import records  # noqa: E402
from urllib.parse import parse_qs
import urllib.request

CONF = os.environ.get("BTC_LOTTO_CONF", "/etc/btc-lotto/btc-lotto.ini")
WEB_DIR = os.environ.get("BTC_LOTTO_WEB_DIR", "/var/lib/btc-lotto-web")
PORT = int(os.environ.get("BTC_LOTTO_PORT", "80"))
SESSION_HOURS = 24 * 30          # without "Remember me": a month, but forgotten when Dockie restarts
REMEMBER_DAYS = 365              # with "Remember me": a year, and it survives restarts and updates
MAX_BODY = 8192

ADDR_RE = re.compile(r"^(bc1[02-9ac-hj-np-z]{11,71}|[13][1-9A-HJ-NP-Za-km-z]{25,34})$")
HOST_RE = re.compile(r"^(?=.{1,253}$)([A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)*[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?$")
NAME_RE = re.compile(r"^[A-Za-z0-9 _-]{1,12}$")
WORKER_RE = re.compile(r"^[A-Za-z0-9_-]{1,20}$")
TOPIC_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
NTFY = "https://ntfy.sh/"        # the only place an alert is ever sent (free, no account)
EXTRAS = {"off": "Never - home screen only", "5": "Every 5 minutes", "15": "Every 15 minutes",
          "30": "Every 30 minutes", "60": "Every hour"}
MODELS = {"epd2in13_V4": "Waveshare 2.13\" V4 (current)", "epd2in13_V3": "Waveshare 2.13\" V3 (older)",
          "none": "No screen - this web page only"}
TAILSCALE = ipaddress.ip_network("100.64.0.0/10")

sessions = {}            # sha256(token) -> {"exp": t, "csrf": str, "keep": bool}


def skey(tok):
    return hashlib.sha256(tok.encode()).hexdigest()


def sessions_file():
    return os.path.join(WEB_DIR, "sessions.json")


def save_sessions():
    """Only "Remember me" logins are written down, and only as a fingerprint of the cookie, so the
    file alone can't be used to log in. Call with the lock held."""
    now = time.time()
    keep = {k: v for k, v in sessions.items() if v.get("keep") and v["exp"] > now}
    try:
        tmp = sessions_file() + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(keep, f)
        os.replace(tmp, sessions_file())
    except OSError:
        pass


def load_sessions():
    try:
        with open(sessions_file()) as f:
            d = json.load(f)
        now = time.time()
        with lock:
            for k, v in d.items():
                if isinstance(v, dict) and v.get("exp", 0) > now and isinstance(v.get("csrf"), str) and len(k) == 64:
                    sessions[k] = {"exp": float(v["exp"]), "csrf": v["csrf"], "keep": True}
    except Exception:
        pass
fails = {"n": 0, "until": 0.0}
lock = threading.Lock()


# ---------------- helpers ----------------
def pin_path():
    return os.path.join(WEB_DIR, "pin")


def get_pin():
    try:
        with open(pin_path()) as f:
            p = f.read().strip()
            if p.isdigit() and 6 <= len(p) <= 8:
                return p
    except OSError:
        pass
    p = "%06d" % secrets.randbelow(10 ** 6)
    set_pin(p)
    return p


def set_pin(p):
    os.makedirs(WEB_DIR, exist_ok=True)
    tmp = pin_path() + ".tmp"
    with open(tmp, "w") as f:
        f.write(p)
    os.chmod(tmp, 0o644)          # the display (on this device) shows it on the screen
    os.replace(tmp, pin_path())


def pin_wanted_path():
    return os.path.join(WEB_DIR, "pin-wanted")


def pin_place():
    """Where this Dockie can show its PIN: its own screen, a Pico plugged into it, or nowhere."""
    if load_cfg().get("display", "model", fallback="epd2in13_V4") != "none":
        return "screen"
    return "pico" if pico_on() else ""


def show_pin(on=True):
    """Ask the screen to put the PIN up (it takes it down by itself after two minutes)."""
    try:
        if on:
            with open(pin_wanted_path(), "w") as f:
                f.write(str(int(time.time())))
        else:
            os.unlink(pin_wanted_path())
    except OSError:
        pass


def load_cfg():
    c = configparser.ConfigParser()
    c.read(CONF)
    for s in ("miner", "display", "paths"):
        if not c.has_section(s):
            c.add_section(s)
    return c


def save_cfg(c):
    d = os.path.dirname(CONF) or "."
    tmp = os.path.join(d, ".btc-lotto.ini.tmp")
    with open(tmp, "w") as f:
        f.write("# Managed by the btc-lotto settings page. Edit there or here.\n")
        c.write(f)
    os.chmod(tmp, 0o644)
    os.replace(tmp, CONF)


def read_stats(c):
    path = os.path.join(c.get("paths", "stats_dir", fallback=c.get("paths", "state_dir", fallback="/run/btc-lotto")), "stats.json")
    try:
        with open(path) as f:
            st = json.load(f)
        if time.time() - st.get("time", 0) > 120:
            st["connected"] = False
            st["stale"] = True
        return st
    except Exception:
        return None


def human(n, unit=""):
    for u in ["", "k", "M", "G", "T", "P", "E"]:
        if abs(n) < 1000:
            return f"{n:.3g} {u}{unit}"
        n /= 1000
    return f"{n:.3g} Z{unit}"


_nets = {"at": 0.0, "list": []}


def local_networks():
    """The networks this Pi is directly connected to (IPv4 and IPv6), read from the kernel.
    Home broadband often gives phones public-looking IPv6 addresses; they are still 'home'
    when they share the Pi's own network prefix."""
    if time.time() - _nets["at"] < 60:
        return _nets["list"]
    nets = []
    try:
        with open("/proc/net/if_inet6") as f:
            for line in f:
                p = line.split()
                addr = ":".join(p[0][i:i + 4] for i in range(0, 32, 4))
                n = ipaddress.ip_network(f"{addr}/{int(p[2], 16)}", strict=False)
                if 32 <= n.prefixlen <= 128 and not n.is_loopback:
                    nets.append(n)
    except (OSError, ValueError, IndexError):
        pass
    try:
        with open("/proc/net/route") as f:
            for line in list(f)[1:]:
                p = line.split()
                if p[2] == "00000000" and p[1] != "00000000":          # directly-connected subnets
                    d = ipaddress.IPv4Address(int.from_bytes(bytes.fromhex(p[1]), "little"))
                    m = ipaddress.IPv4Address(int.from_bytes(bytes.fromhex(p[7]), "little"))
                    n = ipaddress.ip_network(f"{d}/{m}", strict=False)
                    if n.prefixlen >= 8:
                        nets.append(n)
    except (OSError, ValueError, IndexError):
        pass
    _nets.update(at=time.time(), list=nets)
    return nets


def client_allowed(ip, nets=None):
    try:
        a = ipaddress.ip_address(ip.split("%")[0])
    except ValueError:
        return False
    if getattr(a, "ipv4_mapped", None):
        a = a.ipv4_mapped
    if a.is_loopback or a.is_private or a.is_link_local or (a.version == 4 and a in TAILSCALE):
        return True
    return any(a.version == n.version and a in n for n in (local_networks() if nets is None else nets))


def bare_host(host):
    """The Host header without port, brackets, trailing dot or capitals."""
    h = (host or "").strip().lower()
    if h.startswith("["):                                   # [ipv6]:port
        h = h[1:h.find("]")] if "]" in h else h
    elif h.count(":") == 1:
        h = h.split(":")[0]
    return h.rstrip(".")


def shared_name(c=None):
    """The address all the Dockies share (btc-lotto, so http://btc-lotto.local)."""
    try:
        c = load_cfg() if c is None else c
        n = c.get("herd", "shared_name", fallback="btc-lotto").strip().lower()
    except Exception:
        n = "btc-lotto"
    return n if herd.LABEL.match(n) else "btc-lotto"


def shared_on(c=None):
    c = load_cfg() if c is None else c
    return herd_on(c) and c.get("herd", "shared", fallback="yes").strip().lower() in ("yes", "true", "1", "on")


def is_picker(host):
    """Opened at the shared address, and this Pi isn't itself called that: show the picker."""
    n = shared_name()
    return bare_host(host) in (n, n + ".local") and herd.my_host() != n


def host_allowed(host, local_ip):
    if not host:
        return False
    h = bare_host(host)
    me = socket.gethostname().lower()
    sh = shared_name()
    names = {me, me + ".local", sh, sh + ".local", "localhost", "127.0.0.1", "::1"}
    li = local_ip.split("%")[0].lower()
    if li.startswith("::ffff:"):
        li = li[7:]
    names.add(li)
    return h in names or h.split("%")[0] == li


def validate(form):
    """Returns (clean dict, errors list). Only whitelisted values pass."""
    f = {k: (v[0] if v else "").strip() for k, v in form.items()}
    e, out = [], {}
    name = f.get("name", "")
    if not NAME_RE.match(name):
        e.append("Name: 1-12 letters, numbers, spaces, - or _.")
    out["name"] = name
    addr = f.get("address", "")
    if addr and not ADDR_RE.match(addr):
        e.append("Bitcoin address doesn't look right (it should start bc1, 1 or 3). Use your RECEIVING address.")
    out["address"] = addr
    pools = []
    for key in ("pool1", "pool2"):
        p = f.get(key, "")
        if not p:
            continue
        host, _, port = p.rpartition(":")
        if not (HOST_RE.match(host) and port.isdigit() and 1 <= int(port) <= 65535):
            e.append(f"Pool '{p[:60]}' must look like host.name:1234.")
        else:
            pools.append(f"{host}:{int(port)}")
    if not pools:
        e.append("Give at least one pool.")
    out["pools"] = ", ".join(pools)
    w = f.get("worker", "")
    if not WORKER_RE.match(w):
        e.append("Worker name: 1-20 letters, numbers, - or _.")
    out["worker"] = w
    try:
        t = int(f.get("threads", ""))
        assert 1 <= t <= (os.cpu_count() or 4)
        out["threads"] = str(t)
    except (ValueError, AssertionError):
        e.append(f"CPU cores must be 1-{os.cpu_count() or 4}.")
    try:
        tl = int(f.get("temp_limit", ""))
        assert 55 <= tl <= 85
        out["temp_limit"] = str(tl)
    except (ValueError, AssertionError):
        e.append("Temperature limit must be 55-85 °C.")
    out["fast"] = f.get("fast") == "yes"
    m = f.get("model", "")
    if m not in MODELS:
        e.append("Pick a screen model from the list.")
    out["model"] = m
    out["rotate"] = "yes" if f.get("rotate") == "yes" else "no"
    x = f.get("extra", "")
    if x not in EXTRAS:
        e.append("Pick how often the extra screens show.")
    out["extra"] = x
    out["auto_update"] = "yes" if f.get("auto_update") == "yes" else "no"
    out["herd"] = "yes" if f.get("herd") == "yes" else "no"
    out["shared"] = "yes" if f.get("shared") == "yes" else "no"
    out["alert"] = "yes" if f.get("alert") == "yes" else "no"
    tp = f.get("topic", "").strip()
    if tp and not TOPIC_RE.match(tp):
        e.append("Alert channel name: 8-64 letters, numbers, - or _ (no spaces).")
    out["topic"] = tp if TOPIC_RE.match(tp) else ""
    np = f.get("new_pin", "")
    if np and not (np.isdigit() and 6 <= len(np) <= 8):
        e.append("New PIN must be 6-8 digits.")
    out["new_pin"] = np
    return out, e


# ---------------- pages ----------------
CSS = """
:root{--bg:#f4f1ea;--card:#fffdf8;--ink:#1c1915;--muted:#6b6457;--faint:#a39a8b;--line:#e6decf;
--accent:#d9622b;--accent-ink:#fff;--soft:rgba(217,98,43,.10);--eink:#e9e7df;--eink-ink:#161616;
--good:#2f8a47;--warn:#a86808;--bad:#c2372a;--field:#fff;--field-line:#d3c9b6;--okbg:#e5f2e7;--errbg:#fbe6e2;
--track:#ebe3d5;--slab:#1c1915;--slab-ink:#f6f1e7;--slab-muted:#a8a091;--slab-line:#3a352c;--shadow:none}
@media(prefers-color-scheme:dark){:root{--bg:#0f0e0b;--card:#1a1813;--ink:#f2ede3;--muted:#a69e8f;--faint:#6f685c;
--line:#2d2920;--accent:#ef7a3f;--soft:rgba(239,122,63,.13);--eink:#dcd9cf;--field:#13120e;--field-line:#3f3a2f;
--okbg:#17301d;--errbg:#3a1a15;--good:#6fc483;--warn:#e7a447;--bad:#f0877b;--track:#2a261e;
--slab:#e9e5d9;--slab-ink:#161512;--slab-muted:#5f594d;--slab-line:#cfc8b8}}
*{box-sizing:border-box}html{-webkit-text-size-adjust:100%}
body{margin:0;color:var(--ink);font:16px/1.45 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;
background:var(--bg) radial-gradient(var(--line) 1px,transparent 1.2px) 0 0/22px 22px;min-height:100vh}
main{max-width:1180px;margin:0 auto;padding:14px 16px 44px}
main.narrow{max-width:440px;padding-top:7vh}
a{color:var(--accent)}
h1{font-size:clamp(24px,4vw,30px);letter-spacing:-.02em;margin:0;line-height:1.1}

/* header */
.top{display:flex;align-items:center;gap:10px;margin:2px 0 18px;flex-wrap:wrap}
.brand{font-weight:800;font-size:20px;letter-spacing:-.01em;margin-right:auto;display:flex;align-items:center;gap:10px;min-width:0}
.logo{flex:none;width:38px;height:28px;border-radius:9px;background:var(--ink);display:grid;place-items:center}
.logo svg{width:24px;height:16px;fill:var(--bg);transform-origin:50% 50%;animation:blink 7s infinite}
.tabs{display:flex;gap:4px;background:var(--card);border:1px solid var(--line);border-radius:999px;padding:4px}
.tabs a{padding:7px 16px;border-radius:999px;text-decoration:none;color:var(--muted);font-weight:650;font-size:14px;transition:background .2s,color .2s}
.tabs a:hover{color:var(--ink)}.tabs a.on{background:var(--ink);color:var(--bg)}
.chip{display:inline-flex;align-items:center;gap:7px;font-size:13px;font-weight:650;padding:5px 11px;border-radius:999px;
background:var(--card);border:1px solid var(--line);white-space:nowrap}
.chip.good{color:var(--good)}.chip.warn{color:var(--warn)}.chip.bad{color:var(--bad)}.chip.off{color:var(--muted)}

/* cards, sections */
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:18px;margin:0 0 16px}
.card h2,.sec,.lab{font:600 11px/1.3 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;letter-spacing:.09em;text-transform:uppercase;color:var(--muted);margin:0 0 12px}
.sec{margin:26px 2px 12px;display:flex;align-items:center;gap:12px}.sec::after{content:"";flex:1;height:1px;background:var(--line)}
.lab{margin:0}
.muted{color:var(--muted);font-size:14px}.hint{color:var(--muted);font-size:13px;margin:6px 0 0}
.layout{display:grid;grid-template-columns:minmax(0,1fr);gap:0;align-items:start}
.layout>div{min-width:0}
@media(min-width:980px){.layout{grid-template-columns:minmax(340px,400px) minmax(0,1fr);grid-template-rows:auto 1fr;column-gap:22px}
.mainc{grid-column:2;grid-row:1/span 2}.tail{grid-column:1;grid-row:2}}
.two{display:grid;gap:16px}.two>.card{margin:0}
@media(min-width:700px){.two{grid-template-columns:1fr 1fr}}
.two+.card,.two+.two{margin-top:16px}

/* the slab: one inverted panel per page, holding the one big number */
.slab{position:relative;overflow:hidden;background:var(--slab);color:var(--slab-ink);border-radius:18px;padding:22px 22px 0;margin:0 0 16px}
.slab .lab{color:var(--slab-muted);display:flex;align-items:center;gap:9px}
.sg{display:grid;gap:22px 36px;align-items:end}
@media(min-width:760px){.sg{grid-template-columns:auto minmax(0,1fr)}}
.fig{font-weight:800;font-size:clamp(60px,10vw,104px);letter-spacing:-.05em;line-height:.9;margin:16px 0 10px;white-space:nowrap}
.fig .u{font-size:.3em;letter-spacing:0;margin-left:8px;color:var(--accent);font-weight:750}
.sub{color:var(--slab-muted);font-size:15px;max-width:34ch}
.sr{min-width:0;padding-bottom:4px}
.share{display:flex;gap:3px;margin-top:12px}
.share div{min-width:0;flex-basis:0}
.share i{display:block;height:16px;border-radius:3px;background:var(--slab-ink)}
.share div:first-child i{background:var(--accent)}
.share b{display:block;font-size:13px;margin-top:8px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.share small{display:block;color:var(--slab-muted);font-size:12px}
.slab .meter{background:var(--slab-line)}.slab .meter b{background:var(--slab-ink)}
.slab .mrow{color:var(--slab-muted)}.slab .mrow strong{color:var(--slab-ink)}
.slab .meters{display:grid;gap:16px}
.facts{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));margin:22px -22px 0;border-top:1px solid var(--slab-line)}
@media(min-width:760px){.facts{grid-template-columns:repeat(4,minmax(0,1fr))}}
.facts div{padding:14px 22px;border-right:1px solid var(--slab-line);border-bottom:1px solid var(--slab-line);min-width:0}
.facts span{display:block;font:600 10.5px/1.3 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;letter-spacing:.09em;text-transform:uppercase;color:var(--slab-muted)}
.facts b{display:block;font-size:19px;font-weight:750;letter-spacing:-.01em;margin-top:4px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.facts small{display:block;color:var(--slab-muted);font-size:12px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.ticker{margin:0 -22px;padding:9px 0;overflow:hidden;white-space:nowrap;font:11.5px ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;color:var(--slab-muted);
-webkit-mask-image:linear-gradient(90deg,transparent,#000 10%,#000 90%,transparent);mask-image:linear-gradient(90deg,transparent,#000 10%,#000 90%,transparent)}
.ticker span{display:inline-block;padding-left:22px;animation:ticker 70s linear infinite}
.ticker em{font-style:normal;color:var(--accent)}
.nofacts{height:22px}

/* live dot */
.dot{display:inline-block;flex:none;width:9px;height:9px;border-radius:50%;background:currentColor}
.dot.good{background:var(--good);color:var(--good)}.dot.warn{background:var(--warn);color:var(--warn)}.dot.bad{background:var(--bad);color:var(--bad)}
.dot.off{background:var(--faint);color:var(--faint)}
.dot.pulse{animation:pulse 2s infinite}
.status{margin:12px 4px 18px;font-weight:650;display:flex;gap:8px;align-items:baseline;flex-wrap:wrap}

/* stat tiles */
.tiles{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;margin:0 0 16px}
@media(min-width:760px){.tiles{grid-template-columns:repeat(3,minmax(0,1fr))}.tiles.four{grid-template-columns:repeat(4,minmax(0,1fr))}}
.tile{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:14px 16px;min-width:0}
.tile span{display:block;font:600 10.5px/1.3 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;letter-spacing:.09em;text-transform:uppercase;color:var(--muted)}
.tile b{font-size:21px;display:block;overflow-wrap:anywhere;font-weight:750;letter-spacing:-.015em;margin-top:6px}
.card .tile b{font-size:18px}
.tile small{display:block;color:var(--muted);font-size:12px;margin-top:3px}
.spark{display:block;width:100%;height:26px;margin-top:8px;overflow:visible}
.spark polyline{fill:none;stroke:var(--faint);stroke-width:1.6;vector-effect:non-scaling-stroke;stroke-linejoin:round;stroke-linecap:round}
.spark .pt{stroke:var(--accent);stroke-width:6;stroke-linecap:round;vector-effect:non-scaling-stroke}

/* meters */
.meter{position:relative;height:8px;border-radius:99px;background:var(--track);margin-top:9px}
.meter i{position:absolute;inset:0 auto 0 0;border-radius:99px;background:var(--accent)}
.meter i.warn{background:var(--warn)}.meter i.bad{background:var(--bad)}
.meter b{position:absolute;top:-3px;bottom:-3px;width:2px;border-radius:2px;background:var(--muted);opacity:.7}
.mrow{display:flex;justify-content:space-between;gap:8px;font-size:13px;color:var(--muted)}
.mrow strong{color:var(--ink);font-weight:700}

/* e-ink device */
.device{background:#211f1b;border-radius:16px;padding:10px;box-shadow:inset 0 0 0 1px rgba(255,255,255,.07)}
.eink{background:var(--eink);color:var(--eink-ink);border-radius:8px;padding:12px 14px;
background-image:radial-gradient(rgba(0,0,0,.035) 1px,transparent 1px);background-size:3px 3px}
.eink .row1{display:flex;justify-content:space-between;font:700 13px ui-monospace,Menlo,Consolas,monospace;border-bottom:1.5px solid #191919;padding-bottom:4px}
.eink .mid{display:flex;align-items:flex-start;gap:12px;padding:10px 0 6px}
.face{flex:none;width:clamp(110px,32vw,150px)}
.face svg{display:block;width:100%;height:auto;fill:var(--eink-ink);color:var(--eink-ink)}.face .w{fill:var(--eink)}
.blink svg{transform-origin:50% 48%;animation:blink 6s infinite}
.glance{animation:glance 11s ease-in-out infinite}
.eink .rate{font-weight:800;font-size:clamp(22px,6vw,30px);line-height:1.1}
.eink .small{font-size:13px}.eink .right{min-width:0}
.eink .say{font-weight:700;font-style:italic;font-size:14px;margin-top:8px;line-height:1.25}
.eink .row2{display:flex;justify-content:space-between;gap:8px;font:11px ui-monospace,Menlo,Consolas,monospace;
border-top:1.5px solid #191919;padding-top:4px;white-space:nowrap;overflow:hidden}

/* win box */
.win{display:flex;gap:14px;align-items:flex-start;background:var(--card);border:1px solid var(--line);border-radius:14px;padding:16px;margin:0 0 16px}
.win .tick{flex:none;width:52px;height:52px;border:3px solid var(--line);border-radius:12px;display:grid;place-items:center;font-size:36px;line-height:1;color:var(--muted)}
.win .wq{color:var(--muted);font-weight:650;font-size:14px}.win .wa{font-size:26px;font-weight:800;line-height:1.2;letter-spacing:-.01em}
.win p{margin:6px 0 0;font-size:14px;color:var(--muted)}
.win.yes{background:linear-gradient(120deg,#1f7a33,#2a9a46,#1f7a33);background-size:200% 100%;animation:shine 4s ease-in-out infinite;border-color:#1f7a33;color:#fff}
.win.yes .tick{background:#fff;color:#1f7a33;border-color:#fff;animation:bounce 1.6s ease-in-out infinite}
.win.yes .wq,.win.yes p{color:#e6f6e9}.win button.seen{background:#fff;color:#1f7a33;margin-top:12px}.win.yes a{color:#fff;font-weight:700}

/* update banner, messages */
.upd{border-radius:14px;padding:16px 18px;margin:0 0 16px;border:2px solid var(--accent);background:var(--card)}
.upd p{margin:6px 0 0;font-size:14px;color:var(--muted)}.upd button{margin-top:12px}
.upd .uh{display:flex;align-items:center;gap:8px}
.pill{background:var(--accent);color:var(--accent-ink);font:800 11px system-ui,sans-serif;letter-spacing:.06em;border-radius:999px;padding:3px 8px}
.upd.quiet{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:10px 18px;border:1px solid var(--line)}
.upd.quiet .ua,.upd.quiet button{margin-top:0;width:auto;padding:11px 18px}.upd.quiet form{margin:0}
.upd.busy{border-color:var(--warn)}.upd.bad{border-color:var(--bad)}
.err,.ok{border-radius:12px;padding:12px 14px;margin:0 0 16px;font-weight:650}
.err{background:var(--errbg);color:var(--bad)}.ok{background:var(--okbg);color:var(--good)}

/* charts */
.charts{display:grid;gap:20px}@media(min-width:620px){.charts{grid-template-columns:1fr 1fr}}
.chart .ch{display:flex;justify-content:space-between;align-items:baseline;font:600 10.5px/1.3 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;letter-spacing:.09em;text-transform:uppercase;color:var(--muted)}
.chart .ch b{color:var(--ink);font:750 18px system-ui,sans-serif;letter-spacing:-.01em;text-transform:none}
.chart svg{display:block;width:100%;height:auto;margin-top:8px;overflow:visible}
.chart .ln{fill:none;stroke:var(--accent);stroke-width:2;vector-effect:non-scaling-stroke;stroke-linejoin:round;stroke-linecap:round}
.chart .area{fill:var(--accent);opacity:.10}.chart .base{stroke:var(--line);stroke-width:1;vector-effect:non-scaling-stroke}
.chart .end{fill:var(--accent);stroke:var(--card);stroke-width:2;vector-effect:non-scaling-stroke}
.chart .hp rect{fill:transparent}.chart .hp line{stroke:var(--muted);stroke-width:1;vector-effect:non-scaling-stroke;opacity:0}
.chart .hp circle{fill:var(--accent);stroke:var(--card);stroke-width:2;vector-effect:non-scaling-stroke;opacity:0}
.chart .hp:hover line,.chart .hp:hover circle{opacity:1}
.chart .ax{display:flex;justify-content:space-between;font-size:12px;color:var(--muted);margin-top:6px}

/* herd table */
table.herd{width:100%;border-collapse:collapse;font-size:15px}
table.herd th{text-align:left;font-size:12px;letter-spacing:.06em;text-transform:uppercase;color:var(--muted);font-weight:650;padding:0 0 6px}
table.herd td{padding:9px 0;border-top:1px solid var(--line)}
table.herd td+td,table.herd th+th{text-align:right;font-variant-numeric:tabular-nums}
table.herd tr.me td{font-weight:700}

/* dashboard: every Dockie drawn as the little device it is */
.devs{display:grid;gap:18px;grid-template-columns:repeat(auto-fill,minmax(min(100%,300px),1fr))}
.dev{display:flex;flex-direction:column;background:var(--card);border:1px solid var(--line);border-radius:18px;padding:8px}
.dev .device{border-radius:12px;padding:8px}
.dev .eink{padding:9px 11px}.dev .eink .mid{padding:8px 0 6px;align-items:center}
.dev .face{width:96px}.dev .eink .rate{font-size:25px}
.dev.off .device{opacity:.55}
.devs>:nth-child(2) .blink svg{animation-delay:-2.2s}.devs>:nth-child(3) .blink svg{animation-delay:-4.1s}.devs>:nth-child(4) .blink svg{animation-delay:-1.1s}
.devs>:nth-child(2) .glance{animation-delay:-3.5s}.devs>:nth-child(3) .glance{animation-delay:-7s}.devs>:nth-child(4) .glance{animation-delay:-5.2s}
.db{display:flex;flex-direction:column;flex:1;padding:14px 10px 8px}
.ds{display:flex;align-items:center;justify-content:space-between;gap:10px;min-height:30px}
.tag{font:600 10.5px/1.3 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;letter-spacing:.09em;text-transform:uppercase;color:var(--accent)}
.trend{margin-top:14px}.trend .spark{height:36px;margin-top:6px}
/* cards in a row are the same height: a card with less in it gets a taller speed chart, not a gap */
.dev .trend{flex:1;display:flex;flex-direction:column}.dev .trend .spark{flex:1 0 36px}.dev .trend~.spacer{flex:none}
.dev .db>:first-child{margin-top:0}.trend .lab{display:flex;justify-content:space-between;gap:10px}
.dev .meters{display:grid;gap:14px;margin-top:16px}
dl.mini{display:grid;grid-template-columns:1fr 1fr;gap:10px 12px;margin:16px 0 0;padding-top:14px;border-top:1px solid var(--line)}
dl.mini div{min-width:0}dl.mini dt{font:600 10.5px/1.3 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;letter-spacing:.09em;text-transform:uppercase;color:var(--muted)}
dl.mini dd{margin:4px 0 0;font-weight:700;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.dev .spacer{flex:1;min-height:16px}
/* a Pico desk display, drawn under the Dockie it's plugged into, in the same frame */
.pico-on{margin-top:8px;padding-top:8px;border-top:1px dashed rgba(255,255,255,.14)}
.pico-on .pe{width:100%}
.pico-half .pe{width:72%;margin:0 auto}.pico-half .pf{font-size:24px}.pico-half .pr{font-size:9.5px;grid-template-columns:16px 1fr auto;gap:0 4px}.pico-half .pr i svg{width:16px}.pico-half .pb{min-height:80px}
.pcap{display:flex;justify-content:space-between;gap:8px;align-items:center;margin-top:7px;padding:0 2px;
  font:600 10px/1.3 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;letter-spacing:.08em;text-transform:uppercase;color:#a9a397}
.pcap .dot{width:7px;height:7px;margin-right:6px;vertical-align:0}.pcap span{white-space:nowrap}.pcap span:last-child{color:#8c877c}
.pstrip{display:flex;align-items:center;gap:10px;background:var(--eink);color:var(--eink-ink);border-radius:5px;padding:5px 8px;
  font:700 11px/1 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;animation:epd 1.1s steps(1,end) .35s both}
.pstrip .pt{padding:3px 5px;border-radius:2px}.pstrip b{font-size:15px;margin-left:auto}.pstrip i{font-style:normal;font-weight:600;opacity:.75}
/* the pill grows over the card rather than pushing it about, so no card ever changes size */
.pexp{position:relative;z-index:3}.pexp .ppill{position:absolute;top:8px;left:0;right:0;margin:0}.ppill .pstrip{height:29px;box-sizing:border-box}
.pexp .pcap{margin-top:36px}
.ptg{position:absolute;opacity:0;width:1px;height:1px;pointer-events:none}.ptg:focus-visible+.ppill{outline:2px solid var(--accent);outline-offset:2px}
/* the pill itself grows into the full screen: one e-ink surface, the strip folds away as the picture opens */
.ppill{display:block;background:var(--eink);color:var(--eink-ink);border-radius:18px;overflow:hidden;cursor:pointer;user-select:none;
  transition:border-radius .4s ease,box-shadow .4s ease}
.ppill .pstrip{animation:none;background:none;border-radius:0;padding:6px 10px}
.pfold,.pmore{display:grid;transition:grid-template-rows .45s cubic-bezier(.3,.7,.2,1),opacity .3s ease}
.pfold{grid-template-rows:1fr}.pmore{grid-template-rows:0fr;opacity:0}
.pfold>span,.pmore>span{overflow:hidden;min-height:0;display:block}
.pexp:hover .ppill,.ptg:checked+.ppill{border-radius:6px;box-shadow:0 6px 18px rgba(0,0,0,.35)}
.pexp:hover .pfold,.ptg:checked+.ppill .pfold{grid-template-rows:0fr;opacity:0}
.pexp:hover .pmore,.ptg:checked+.ppill .pmore{grid-template-rows:1fr;opacity:1}
.pchev{width:7px;height:7px;border-right:2px solid currentColor;border-bottom:2px solid currentColor;transform:translateY(-2px) rotate(45deg);margin-left:2px}
.ppill .pe{border-radius:0;animation:none}
/* under the picture, the details sit on the device's own dark, not on the e-ink, so it's clear what's screen */
.ppill .pmore>span{background:#2b2924;color:#e9e5dc}
.pspec{display:grid;grid-template-columns:1fr 1fr;gap:8px 12px;margin:0;padding:10px 10px 6px}
.pspec dt{font:600 9.5px/1.3 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;letter-spacing:.08em;text-transform:uppercase;color:#8c877c}
.pspec dd{margin:2px 0 0;font-weight:700;font-size:13px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.phint{display:block;font-size:11.5px;line-height:1.45;color:#a9a397;padding:2px 10px 10px}.phint b{color:#e9e5dc}
.pe{background:var(--eink);color:var(--eink-ink);border-radius:5px;overflow:hidden;font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;
  animation:epd 1.1s steps(1,end) .35s both}
.pt{display:flex;justify-content:space-between;background:var(--eink-ink);color:var(--eink);font:700 10.5px/1 ui-monospace,Menlo,Consolas,monospace;
  letter-spacing:.06em;padding:4px 7px}
.pb{display:grid;grid-template-columns:47% 53%;min-height:96px}
.pl{padding:7px 8px;border-right:1.5px solid var(--eink-ink)}
.pf{font:800 30px/1 ui-sans-serif,system-ui,sans-serif;letter-spacing:-.02em}.pf small{font-size:12px;font-weight:700;margin-left:2px}
.pc{font-size:9.5px;margin-top:4px}
.prs{display:flex;flex-direction:column;justify-content:space-around;padding:4px 7px}
.pr{display:grid;grid-template-columns:22px 1fr auto;align-items:center;gap:0 6px;font-size:10.5px;font-weight:700}
.pr i svg{width:22px;height:auto;display:block}.pr .pn{overflow:hidden;white-space:nowrap;text-overflow:ellipsis}
.pr b{grid-column:2/4;height:4px;border:1px solid var(--eink-ink);margin-top:2px;position:relative}
.pr b::after{content:"";position:absolute;inset:0 auto 0 0;width:var(--w);background:var(--eink-ink)}
.pm{font-size:9.5px;font-weight:700;text-align:right}
/* the e-paper's full refresh: a flash to black and back, once, as the page opens */
@keyframes epd{0%{filter:invert(1)}30%{filter:none}55%{filter:invert(1)}80%,100%{filter:none}}
a.manage{margin-top:0;display:flex;align-items:center;justify-content:center;gap:8px;background:transparent;color:var(--ink);
border:1px solid var(--field-line);box-shadow:none}
a.manage:hover{background:var(--ink);color:var(--bg);border-color:var(--ink);filter:none}
.lock{width:14px;height:14px;fill:currentColor;flex:none}
.note{display:flex;gap:10px;align-items:flex-start;color:var(--muted);font-size:14px;margin:22px 4px 0;max-width:80ch}
.note .lock{margin-top:3px}

.ul{margin:12px 0 0;padding:0;list-style:none;font-size:14px}
.ul li{display:flex;justify-content:space-between;gap:12px;padding:8px 0;border-top:1px solid var(--line)}
a.ua{display:inline-flex;align-items:center;gap:8px;width:auto;padding:12px 20px;margin-top:12px}
ol.steps{margin:10px 0 0;padding-left:20px;color:var(--muted);font-size:14px}ol.steps li{margin:4px 0}
/* guide */
a.hot{color:inherit;text-decoration:none;border-radius:6px;padding:0 2px;margin:0 -2px;transition:background .2s}
a.hot:hover,a.hot:focus{background:rgba(217,98,43,.22);outline:none}
a.hot i{display:inline-grid;place-items:center;width:17px;height:17px;border-radius:50%;background:var(--accent);color:#fff;
font:700 10px system-ui,sans-serif;font-style:normal;vertical-align:middle;margin-left:4px;animation:pop 2.4s ease-in-out infinite}
.gdev{max-width:560px;margin:0 auto}.gdev .face{width:clamp(110px,30vw,160px)}.gdev .face a{display:block;position:relative}
.gdev .face a i{position:absolute;right:-4px;top:-2px;margin:0}
.gdev .row2{flex-wrap:wrap;gap:2px 10px}.gdev .row2 span{white-space:nowrap}
.gis{display:grid;gap:10px;margin-top:16px}@media(min-width:820px){.gis{grid-template-columns:1fr 1fr}}
.gi{display:flex;gap:12px;align-items:flex-start;border:1px solid var(--line);border-radius:12px;padding:12px 14px;background:var(--card);
scroll-margin-top:16px;transition:border-color .3s,background .3s}
.gi:target{border-color:var(--accent);background:var(--soft);animation:flash 1.2s ease-out}
.gi .num{flex:none;display:grid;place-items:center;width:24px;height:24px;border-radius:50%;background:var(--ink);color:var(--bg);font:700 12px system-ui,sans-serif}
.gi b{display:block}.gi p{margin:3px 0 0;color:var(--muted);font-size:14px}
.moods{display:grid;gap:10px}@media(min-width:820px){.moods{grid-template-columns:1fr 1fr}}
.mood{display:flex;gap:14px;align-items:center;border:1px solid var(--line);border-radius:12px;padding:10px 14px;background:var(--card)}
.mood .face{width:84px;background:var(--eink);border-radius:10px;padding:4px 6px}
.mood b{display:block}.mood p{margin:2px 0 0;color:var(--muted);font-size:14px}.mood em{color:var(--ink)}
dl.terms{margin:0;display:grid;gap:14px}@media(min-width:820px){dl.terms{grid-template-columns:1fr 1fr;gap:16px 28px}}
dl.terms dt{font-weight:750}dl.terms dd{margin:3px 0 0;color:var(--muted);font-size:14px}
@keyframes pop{0%,80%,100%{transform:scale(1)}90%{transform:scale(1.25)}}
@keyframes flash{from{box-shadow:0 0 0 6px var(--soft)}to{box-shadow:0 0 0 0 transparent}}
/* key/value lists, misc */
.kv{display:grid;grid-template-columns:auto 1fr;gap:10px 14px;margin:0;font-size:15px}.kv dt{color:var(--muted)}.kv dd{margin:0;text-align:right;font-weight:650}
.big{font-size:30px;font-weight:800;letter-spacing:-.02em;margin:2px 0 8px}
.addr{font:14px ui-monospace,Menlo,Consolas,monospace;overflow-wrap:anywhere;background:var(--track);border-radius:10px;padding:10px 12px}
.cta{border:2px dashed var(--accent)}

/* forms */
.sgrid>.card{break-inside:avoid}
@media(min-width:900px){.sgrid{column-count:2;column-gap:16px}}
label{display:block;font-weight:650;margin:14px 0 6px}
.card h2+label{margin-top:0}
input,select{width:100%;padding:12px 13px;border:1px solid var(--field-line);border-radius:12px;font:inherit;background:var(--field);color:var(--ink);
transition:border-color .2s,box-shadow .2s}
input:focus,select:focus{outline:none;border-color:var(--accent);box-shadow:0 0 0 4px var(--soft)}
.check{display:flex;align-items:center;gap:10px;font-weight:650;margin-top:14px}.check input{width:22px;height:22px;accent-color:var(--accent);flex:none}
.row{display:grid;grid-template-columns:1fr 1fr;gap:12px}
button,.btn{display:block;width:100%;margin-top:16px;padding:13px;border:0;border-radius:12px;background:var(--accent);
color:var(--accent-ink);font:700 16px system-ui,sans-serif;cursor:pointer;text-align:center;text-decoration:none;
transition:transform .15s,filter .2s,background .2s,color .2s}
button:hover,.btn:hover{filter:brightness(1.06)}button:active,.btn:active{transform:scale(.98)}
.btn.alt,button.alt{background:transparent;color:var(--ink);border:1px solid var(--field-line);box-shadow:none}
.btn.alt:hover,button.alt:hover{border-color:var(--ink)}
.save{position:sticky;bottom:0;z-index:2;margin:16px -16px 0;padding:12px 16px calc(12px + env(safe-area-inset-bottom));
background:color-mix(in srgb,var(--bg) 82%,transparent);-webkit-backdrop-filter:blur(10px);backdrop-filter:blur(10px);border-top:1px solid var(--line)}
.save button{max-width:420px;margin:0 auto}
details summary{cursor:pointer;font-weight:700;margin-top:14px}
footer{color:var(--muted);font-size:13px;text-align:center;margin-top:26px}
footer form{display:inline}footer button{display:inline;width:auto;margin:0;padding:0;background:none;color:var(--accent);font:inherit;text-decoration:underline;box-shadow:none}

/* login */
.login .device{margin-bottom:16px}

/* motion: entrances only on a fresh visit (the page's own refresh adds ?live=1 and skips them) */
@keyframes rise{from{opacity:0;transform:translateY(14px)}to{opacity:1;transform:none}}
@keyframes blink{0%,93%,100%{transform:scaleY(1)}95.5%{transform:scaleY(.08)}}
@keyframes glance{0%,38%,100%{transform:translateX(0)}42%,52%{transform:translateX(-6%)}57%,67%{transform:translateX(6%)}71%{transform:translateX(0)}}
@keyframes pulse{0%{box-shadow:0 0 0 0 currentColor}70%,100%{box-shadow:0 0 0 9px transparent}}
@keyframes draw{from{stroke-dasharray:0 1}to{stroke-dasharray:1 0}}
@keyframes grow{from{transform:scaleX(0)}}
@keyframes fade{from{opacity:0}}
@keyframes ticker{to{transform:translateX(-50%)}}
@keyframes shine{50%{background-position:100% 0}}
@keyframes bounce{50%{transform:translateY(-4px) rotate(-4deg)}}
.enter .top,.enter .card,.enter .tile,.enter .dev,.enter .win,.enter .side>.device,.enter .login .device,.enter .slab,.enter .upd,.enter .ok,.enter .err{animation:rise .6s cubic-bezier(.2,.75,.25,1) both}
.enter .tiles>:nth-child(2),.enter .devs>:nth-child(2),.enter .sgrid>:nth-child(2){animation-delay:.06s}
.enter .tiles>:nth-child(3),.enter .devs>:nth-child(3),.enter .sgrid>:nth-child(3){animation-delay:.12s}
.enter .tiles>:nth-child(4),.enter .devs>:nth-child(4),.enter .sgrid>:nth-child(4){animation-delay:.18s}
.enter .tiles>:nth-child(5),.enter .devs>:nth-child(5),.enter .sgrid>:nth-child(5){animation-delay:.24s}
.enter .tiles>:nth-child(6),.enter .devs>:nth-child(6),.enter .sgrid>:nth-child(6){animation-delay:.3s}
.enter .tiles>:nth-child(7),.enter .devs>:nth-child(7),.enter .sgrid>:nth-child(7){animation-delay:.36s}
.enter .tiles>:nth-child(n+8),.enter .devs>:nth-child(n+8),.enter .sgrid>:nth-child(n+8){animation-delay:.42s}
.enter .ln{animation:draw 1.4s .3s cubic-bezier(.4,0,.2,1) both}
.enter .spark polyline{animation:draw 1.2s .35s ease-out both}
.enter .area,.enter .end,.enter .spark .pt{animation:fade .6s 1.2s both}
.enter .share i{transform-origin:left;animation:grow .9s .35s cubic-bezier(.2,.75,.25,1) both}
.enter .meter i{transform-origin:left;animation:grow 1s .3s cubic-bezier(.2,.75,.25,1) both}
.enter .fig{animation:rise .7s .1s cubic-bezier(.2,.75,.25,1) both}
@media(prefers-reduced-motion:reduce){*,*::before,*::after{animation:none!important;transition:none!important}}
@media(max-width:420px){.card{padding:16px}}
"""


def page(title, body, refresh=None, again="/", live=False, narrow=False):
    """One whole page. Its own refresh goes to ?live=1, so the entrance animations only play when you
    arrive, not every 15 seconds."""
    meta = (f'<meta http-equiv="refresh" content="{int(refresh)};url={html.escape(again, quote=True)}?live=1">'
            if refresh else "")
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">{meta}<meta name="color-scheme" content="light dark">
<title>{html.escape(title)}</title><style>{CSS}</style></head><body{"" if live else ' class="enter"'}><main{' class="narrow"' if narrow else ""}>{body}</main></body></html>"""


LOGO = ('<span class="logo"><svg viewBox="0 0 24 16" aria-hidden="true"><rect x="2" y="1" width="8" height="14" rx="3.5"/>'
        '<rect x="14" y="1" width="8" height="14" rx="3.5"/></svg></span>')
LOCK = ('<svg class="lock" viewBox="0 0 16 16" aria-hidden="true"><path d="M4.5 7V5a3.5 3.5 0 0 1 7 0v2h.5a1 1 0 0 1 1 1v6a1 1 0 0 1-1 1H4'
        'a1 1 0 0 1-1-1V8a1 1 0 0 1 1-1zm1.6 0h3.8V5a1.9 1.9 0 0 0-3.8 0z"/></svg>')


def top(name, tab, extra=""):
    n = html.escape(name)
    brand = f'<div class="brand">{LOGO}<span>{n}</span></div>'
    if tab is None:
        return f'<div class="top">{brand}{extra}</div>'
    on = lambda t: ' class="on"' if t == tab else ""
    return (f'<div class="top">{brand}{extra}<nav class="tabs">'
            f'<a href="/"{on("status")}>Status</a><a href="/settings"{on("settings")}>Settings</a>'
            f'<a href="/help"{on("help")}>Guide</a></nav></div>')


def footer(csrf):
    return (f'<footer>Dockie v{html.escape(VERSION)} · only reachable on your home network · <form method="post" action="/logout">'
            f'<input type="hidden" name="csrf" value="{csrf}"><button>Log out</button></form></footer>')


def split_rate(v):
    """'2.23MH/s' -> ('2.23', 'MH/s'), so the number can be big and the unit small."""
    s = short(v or 0, "H/s")
    m = re.match(r"^([0-9][0-9.,]*)\s*(.*)$", s)
    return (m.group(1), m.group(2)) if m else (s, "")


def sparkline(vals):
    """A tiny trend line (no axes): the last few hours, the latest point picked out."""
    pts = [(i, float(v)) for i, v in enumerate(vals or []) if isinstance(v, (int, float))]
    if len(pts) < 2:
        return ""
    W_, H_, pad = 120, 26, 3
    lo, hi = min(v for _, v in pts), max(v for _, v in pts)
    span = max(hi - lo, abs(hi) * 0.08, 1e-9)
    lo, hi = lo - span * 0.15, hi + span * 0.15
    last = max(len(vals) - 1, 1)
    X = lambda i: round(pad + (W_ - 2 * pad) * i / last, 1)
    Y = lambda v: round(H_ - pad - (H_ - 2 * pad) * (v - lo) / (hi - lo), 1)
    line = " ".join(f"{X(i)},{Y(v)}" for i, v in pts)
    i, v = pts[-1]
    return (f'<svg class="spark" viewBox="0 0 {W_} {H_}" preserveAspectRatio="none" aria-hidden="true">'
            f'<polyline pathLength="1" points="{line}"/><path class="pt" d="M{X(i)},{Y(v)}h0"/></svg>')


def meter(val, lo, hi, warn=None, bad=None, mark=None, label=""):
    pct = lambda x: max(0.0, min(100.0, (x - lo) / (hi - lo) * 100))
    sev = "bad" if bad is not None and val >= bad else "warn" if warn is not None and val >= warn else ""
    tick = f'<b style="left:calc({pct(mark):.1f}% - 1px)"></b>' if mark is not None else ""
    return (f'<div class="meter" role="img" aria-label="{html.escape(label, quote=True)}">'
            f'<i class="{sev}" style="width:{pct(val):.1f}%"></i>{tick}</div>')


def temp_limit(c):
    """The temperature the miner eases off at (from the settings)."""
    try:
        return min(max(c.getfloat("miner", "temp_limit", fallback=75.0), 40.0), 95.0)
    except (ValueError, configparser.Error):
        return 75.0


def temp_word(temp, lim):
    lim = lim or 75
    return "easing off to cool down" if temp >= lim else "warm" if temp >= lim - 8 else "fine"


def cores_word(act, thr, power=""):
    """Why some cores are resting, if they are."""
    if act >= thr:
        return ""
    return " · resting some to save power" if power == "saving" else " · easing off to cool down"


def temp_meter(temp, lim):
    lim = lim or 75
    return meter(temp, 30, 90, warn=lim - 8, bad=lim, mark=lim,
                 label=f"{temp:.0f} °C, eases off at {lim:.0f} °C")


CHIPS = {"mining": ("good", "Mining"), "looking": ("warn", "Looking for a pool"), "stopped": ("bad", "Stopped"),
         "asleep": ("off", "Asleep"), "": ("good", "Awake")}


def chip(state, pulse=True):
    cls, word = CHIPS.get(state, CHIPS[""])
    return (f'<span class="chip {cls}"><span class="dot {cls}{" pulse" if pulse and cls == "good" else ""}"></span>'
            f'{word}</span>')


def ticker():
    """Guesses flying past (for show: the real ones go by far too fast to print)."""
    items = []
    for _ in range(14):
        z = secrets.choice((1, 2, 2, 3, 3, 4))
        items.append(f'<em>{"0" * z}</em>{secrets.token_hex(10)[z:]}')
    s = "&nbsp;&nbsp;·&nbsp;&nbsp;".join(items)
    return f'<div class="ticker" aria-hidden="true"><span>{s}&nbsp;&nbsp;·&nbsp;&nbsp;{s}&nbsp;&nbsp;·&nbsp;&nbsp;</span></div>'


def login_page(msg="", nxt="", where=""):
    """where: the PIN has just been put on this Dockie's "screen" or its "pico" (see show_pin)."""
    c = load_cfg()
    name = c.get("display", "name", fallback="Dockie")
    n = html.escape(name)
    cmd = "<code>sudo cat /var/lib/btc-lotto-web/pin</code>"
    if where:
        spot = f"{n}'s screen" if where == "screen" else f"the little Pico screen plugged into {n}"
        hint = (f"<b>Look at {spot}.</b> The PIN comes up in a few seconds and stays for two minutes. "
                f"Gone again? Reload this page.</p><p class=\"hint\">Can't see the screen? On the Pi run: {cmd}")
    else:
        hint = f"It was shown when {n} was first set up. Forgotten it? On the Pi run: {cmd}"
    body = f"""<div class="login">{top(name, None)}
<div class="device"><div class="eink"><div class="row1"><span>{n}&gt;</span><span>locked</span></div>
<div class="mid"><div class="face blink"><div class="glance">{svg_eyes("happy")}</div></div><div class="right"><div class="rate">Hello!</div>
<div class="small">Type the PIN to come in.</div></div></div></div></div>
<div class="card">
{f'<div class="err">{html.escape(msg)}</div>' if msg else ''}
<form method="post" action="/login">{'<input type="hidden" name="next" value="update-all">' if nxt == "update-all" else ""}<label for="pin">PIN</label>
<input id="pin" name="pin" inputmode="numeric" pattern="[0-9]*" autocomplete="one-time-code" maxlength="8" autofocus required>
<p class="hint">{hint}</p>
<label class="check"><input type="checkbox" name="remember" value="yes" checked>Remember me on this device</label>
<p class="hint">Stays logged in for a year, even when {n} restarts or updates. Untick it on a shared computer.</p>
<button>Unlock</button></form></div></div>"""
    return page("Log in", body, narrow=True)


try:
    VERSION = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "VERSION")).read().strip()[:8]
except OSError:
    VERSION = "?"
UPDATE_STATUS = os.environ.get("BTC_LOTTO_UPDATE_STATUS", "/var/lib/btc-lotto-update/status.json")


def ver_key(v):
    """'1.10' -> (1, 10), so versions compare as numbers."""
    return tuple(int(x) for x in re.findall(r"\d+", str(v))[:4]) or (0,)


# ---------------- win alert (off until switched on) ----------------
def alert_state(c=None):
    """The win-alert setting: channel name, on/off and when it was last saved. Kept beside the PIN
    (not in the settings file), so changing it - here or from another of your Dockies - never
    restarts the miner."""
    try:
        with open(os.path.join(WEB_DIR, "alert.json")) as fh:
            d = json.load(fh)
        if isinstance(d, dict) and TOPIC_RE.match(str(d.get("topic", ""))):
            return {"topic": d["topic"], "on": d.get("on") is True, "at": int(d.get("at") or 0)}
    except (OSError, ValueError, TypeError):
        pass
    c = c or load_cfg()
    t = c.get("alert", "topic", fallback="").strip()           # v2.0 kept these in the settings file
    if not TOPIC_RE.match(t):
        try:
            t = open(os.path.join(WEB_DIR, "alert-topic")).read().strip()
        except OSError:
            t = ""
    return {"topic": t if TOPIC_RE.match(t) else "",
            "on": c.get("alert", "enabled", fallback="no").strip().lower() in ("yes", "true", "1", "on"), "at": 0}


def alert_set(topic, on, at=None):
    if not TOPIC_RE.match(topic or ""):
        return False
    path = os.path.join(WEB_DIR, "alert.json")
    try:
        os.makedirs(WEB_DIR, exist_ok=True)
        with open(path + ".tmp", "w") as fh:
            json.dump({"topic": topic, "on": bool(on), "at": int(at or time.time())}, fh)
        os.chmod(path + ".tmp", 0o600)
        os.replace(path + ".tmp", path)
        return True
    except OSError:
        return False


def alert_on(c=None):
    return alert_state(c)["on"]


def alert_topic(c, make=False):
    """The secret channel name, or (make=True) one made up at random the first time the settings
    page is opened."""
    t = alert_state(c)["topic"]
    if t or not make:
        return t
    t = "dockie-" + "".join(secrets.choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(14))
    path = os.path.join(WEB_DIR, "alert-topic")
    try:
        os.makedirs(WEB_DIR, exist_ok=True)
        with open(path, "w") as fh:
            fh.write(t)
        os.chmod(path, 0o600)
    except OSError:
        pass
    return t


def owner_key(c=None):
    """A scrambled form of the Bitcoin address: how Dockies tell they belong to the same person
    without ever sending the address itself."""
    c = c or load_cfg()
    addr = c.get("miner", "address", fallback="").strip()
    return hashlib.sha256(("dockie-owner:" + addr).encode()).hexdigest()[:16] if addr else ""


def alert_to_share():
    c = load_cfg()
    a = alert_state(c)
    own = owner_key(c)
    return dict(a, own=own) if a["at"] and a["topic"] and own else None


def alert_heard(topic, on, at, own):
    """Another Dockie's win-alert setting: take it on if it's one of ours and newer than our own."""
    c = load_cfg()
    mine = owner_key(c)
    if not mine or own != mine or not TOPIC_RE.match(topic or "") or at > time.time() + 300:
        return False
    if at <= alert_state(c)["at"]:
        return False
    return alert_set(topic, on, at)


def send_alert(topic, title, text, tags="tada", priority="5"):
    """Post one short message to the channel. It never contains the Bitcoin address."""
    if not TOPIC_RE.match(topic or ""):
        return False
    try:
        req = urllib.request.Request(NTFY + topic, data=text.encode(), method="POST",
                                     headers={"Title": title.encode("ascii", "ignore").decode(), "Tags": tags,
                                              "Priority": priority, "User-Agent": "dockie"})
        with urllib.request.urlopen(req, timeout=8) as r:
            return 200 <= r.status < 300
    except Exception:
        return False


def alert_check():
    """Send the win alert once per win; keep trying until it gets through. Returns True if sent."""
    c = load_cfg()
    n = wins(read_stats(c) or {})
    mark = os.path.join(WEB_DIR, "alerted")
    try:
        done = int(open(mark).read().strip() or 0)
    except (OSError, ValueError):
        done = None
    def note(v):
        try:
            os.makedirs(WEB_DIR, exist_ok=True)
            with open(mark, "w") as fh:
                fh.write(str(v))
        except OSError:
            pass
    if done is None or not alert_on(c):      # first run, or switched off: wins so far don't count
        if done != n:
            note(n)
        return False
    if n <= done:
        return False
    name = c.get("display", "name", fallback="Dockie")
    if send_alert(alert_topic(c), f"{name} WON a Bitcoin block!",
                  "Check your wallet. About 3.125 BTC is on its way."):
        note(n)
        return True
    return False


# ---- the same channel also says when a Dockie goes quiet, or stays too hot ----
QUIET_FOR = 10 * 60        # not heard from for this long: tell the owner (long enough for a restart or an update)
HOT_FOR = 10 * 60          # at or over its "ease off" temperature for this long: easing off isn't enough
HOT_AGAIN = 6 * 3600       # at most one "too hot" message in this long
SEND_AGAIN = 120           # after a message that couldn't be sent, wait this long and look again
ALERTS_FROM = (2, 11)      # older Dockies don't send these, so they can't be the one to do it
_quiet = {"seen": None, "wait": 0.0}      # seen: id -> {name, stamp, heard, told}
_hot = {"since": None, "sent": None, "wait": 0.0}


def _quiet_load(now):
    """Who we knew before a restart. The clock starts again from now, so a power cut that takes out
    the whole house doesn't make every Dockie report the others as they all start up."""
    out = {}
    try:
        with open(os.path.join(WEB_DIR, "known.json")) as fh:
            for i, v in list(json.load(fh).items())[:herd.MAX_PEERS]:
                if re.fullmatch(r"[0-9a-f]{16}", i):
                    out[i] = {"name": str(v["name"])[:12], "told": int(v["told"]), "stamp": 0, "heard": now}
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        pass
    return out


def _quiet_save():
    path = os.path.join(WEB_DIR, "known.json")
    try:
        os.makedirs(WEB_DIR, exist_ok=True)
        with open(path + ".tmp", "w") as fh:
            json.dump({i: {"name": v["name"], "told": v["told"]} for i, v in _quiet["seen"].items()}, fh)
        os.replace(path + ".tmp", path)
    except OSError:
        pass


def quiet_check(now=None):
    """Tell the owner when one of their Dockies stops saying hello, and when it's back. Every Dockie
    keeps count, but only one (the awake one with the lowest id) sends the message.
    now is a steady clock, not the time of day: a Pi's time of day jumps when it starts up."""
    now = time.monotonic() if now is None else now
    c = load_cfg()
    if not herd_on(c) or not herd._me:
        _quiet["seen"] = None
        return
    if _quiet["seen"] is None:
        _quiet["seen"] = _quiet_load(now)
    seen, on, topic = _quiet["seen"], alert_on(c), alert_topic(c)
    before = {i: (v["name"], v["told"]) for i, v in seen.items()}
    ours = herd.owned_by(owner_key(c))
    for p in ours:
        v = seen.setdefault(p["id"], {"name": p["name"], "told": 0, "stamp": 0, "heard": now})
        if p["seen"] != v["stamp"]:
            v.update(name=p["name"], stamp=p["seen"], heard=now)
    for i in herd.not_owned_by(owner_key(c)):     # pays into another address now: not ours to watch
        seen.pop(i, None)
    while len(seen) > herd.MAX_PEERS:
        seen.pop(min(seen, key=lambda i: seen[i]["heard"]))
    here = [i for i, v in seen.items() if v["stamp"] and now - v["heard"] <= herd.GONE]
    able = {p["id"] for p in ours if ver_key(p["v"]) >= ALERTS_FROM}
    for i, v in seen.items():
        gone = now - v["heard"] >= QUIET_FOR
        back = v["told"] and i in here
        if not (gone and not v["told"]) and not back:
            continue
        # told: 0 = nothing to say, 1 = the owner was told it's gone, 2 = gone while alerts were off
        if on and v["told"] != 2 and herd._me == min([herd._me] + [j for j in here if j != i and j in able]):
            if now < _quiet["wait"]:
                continue
            if gone:
                sent = send_alert(topic, f"{v['name']} has gone quiet",
                                  f"No word from {v['name']} for {int((now - v['heard']) // 60)} minutes. "
                                  "Check its power and Wi-Fi.", tags="zzz", priority="4")
            else:
                sent = send_alert(topic, f"{v['name']} is back", f"{v['name']} is saying hello again.",
                                  tags="wave", priority="2")
            if not sent:                     # maybe it's our own internet that's down: look again later
                _quiet["wait"] = now + SEND_AGAIN
                continue
        v["told"] = 0 if back else 1 if on else 2
    if before != {i: (v["name"], v["told"]) for i, v in seen.items()}:
        _quiet_save()


def hot_check(now=None):
    """Each Dockie watches its own temperature, so this works with the herd switched off too."""
    now = time.monotonic() if now is None else now
    c = load_cfg()
    st = read_stats(c) or {}
    t, lim = st.get("temp"), temp_limit(c)
    if st.get("stale") or not isinstance(t, (int, float)) or t < lim:
        _hot["since"] = None
        return False
    if _hot["since"] is None:
        _hot["since"] = now
    if (now - _hot["since"] < HOT_FOR or not alert_on(c) or now < _hot["wait"]
            or (_hot["sent"] is not None and now - _hot["sent"] < HOT_AGAIN)):
        return False
    name = c.get("display", "name", fallback="Dockie")
    if send_alert(alert_topic(c), f"{name} is too hot",
                  f"{t:.0f} C for {int((now - _hot['since']) // 60)} minutes, even after easing off at {lim:.0f} C. "
                  "Check its fan and give it some air.", tags="fire", priority="4"):
        _hot["sent"] = now
        return True
    _hot["wait"] = now + SEND_AGAIN
    return False


POWER_FOR = 15 * 60        # long enough for the miner to have tried its own fix
POWER_CLEAR = 3600
_power = {"since": None, "ok": None, "wait": 0.0}


def power_check(now=None):
    """Tell the owner once when this Pi's power supply is too weak, and not again until it's been
    fine for an hour. The note is kept in a file, as weak power also makes a Pi restart."""
    now = time.monotonic() if now is None else now
    c = load_cfg()
    st = read_stats(c) or {}
    mark = os.path.join(WEB_DIR, "power-told")
    if not st.get("connected") or "power" not in st:
        _power.update(since=None, ok=None)
        return False
    if not st["power"]:
        _power["since"] = None
        _power["ok"] = now if _power["ok"] is None else _power["ok"]
        if now - _power["ok"] >= POWER_CLEAR and os.path.exists(mark):
            os.remove(mark)
        return False
    _power["ok"] = None
    _power["since"] = now if _power["since"] is None else _power["since"]
    if now - _power["since"] < POWER_FOR or now < _power["wait"] or not alert_on(c) or os.path.exists(mark):
        return False
    name = c.get("display", "name", fallback="Dockie")
    extra = " It's resting some cores, which is the fastest it can go for now." if st["power"] == "saving" else ""
    if send_alert(alert_topic(c), f"{name} is short of power",
                  f"The Pi isn't getting enough volts, so it's running slowly.{extra} "
                  "Try a short, thick cable and the official power supply.", tags="electric_plug", priority="3"):
        with open(mark, "w") as fh:
            fh.write("1")
        return True
    _power["wait"] = now + SEND_AGAIN
    return False


# ---- every Dockie keeps a copy of the others' records, and gives them back to a new card (records.py) ----
_keep = {"k": None, "board": None}


def keeper():
    if not _keep["k"]:
        _keep.update(k=records.Keeper(os.path.join(WEB_DIR, "copies.json")), board=records.board_id())
    return _keep["k"]


def records_out():
    """This Dockie's own records, for the others to keep. Sent once a minute."""
    c = load_cfg()
    addr, k = c.get("miner", "address", fallback="").strip(), keeper()
    r = records.pack(read_stats(c), c.get("display", "name", fallback="Dockie"), _keep["board"])
    return [records.message("keep", herd._me, r, addr, k.names(), herd.MAX_PACKET)] if addr and r else []


def records_in(m):
    """Another Dockie's records, or a copy it kept of ours. Returns anything to send in answer."""
    c = load_cfg()
    addr, k = c.get("miner", "address", fallback="").strip(), keeper()
    if not records.opened(m, addr):              # not sealed by one of ours
        return []
    st = read_stats(c) or {}
    if m["ask"] == "back":
        k.offered(m["r"], st, _keep["board"])
        return []
    if st.get("life") and st["life"][:8] in m["has"]:
        k.holders[m["id"]] = time.monotonic()
    return [records.message("back", herd._me, r, addr) for r in k.keep(m["r"])]


def records_check():
    c = load_cfg()
    if herd_on(c) and herd._me:
        keeper().hand_over(os.path.join(WEB_DIR, "restore.json"), read_stats(c), _keep["board"])
        keeper().store()


def copies_on():
    """The Dockies that have said lately that they hold a copy of this one's records."""
    now = time.monotonic()
    return [p["name"] for p in herd.peers() if now - keeper().holders.get(p["id"], -1e9) < 600]


def and_list(names):
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def alert_watch():
    while True:
        for check in (alert_check, quiet_check, hot_check, power_check, records_check):
            try:
                check()
            except Exception:
                pass
        time.sleep(30)


# ---------------- update all ----------------
def herd_versions(c, local_ip=""):
    """Every awake Dockie with its version, the newest version known, and who is behind."""
    mine = {"name": c.get("display", "name", fallback="Dockie"), "v": VERSION, "me": True}
    every = [mine] + [p for p in (herd.peers() if herd_on(c) else []) if not p["asleep"]]
    newest = max([str(read_update().get("latest_version") or "")] + [p["v"] for p in every], key=ver_key)
    behind = [p for p in every if ver_key(p["v"]) < ver_key(newest)]
    return every, newest, behind


def my_link(local_ip=""):
    h = herd.my_host()
    return f"http://{h}.local" if h else f"http://{local_ip}"


def fleet_banner(c, action):
    """The 'Update all' banner. action: HTML for the button (a link on the shared page, a form
    once logged in), or '' to show progress only."""
    every, newest, behind = herd_versions(c)
    at, by = herd.update_asked()
    busy = time.time() - at < 900
    if not behind or len(every) < 2:
        return ""
    rows = "".join(f'<li><span>{html.escape(p["name"])}</span><span>'
                   + (f'v{html.escape(p["v"])} → v{html.escape(newest)}' + (" · installing..." if busy else "")
                      if p in behind else f'v{html.escape(p["v"])} ✓ up to date') + '</span></li>' for p in every)
    if busy:
        return (f'<div class="upd busy"><b>Updating your Dockies...</b><ul class="ul">{rows}</ul>'
                f'<p>Each one fetches the update itself and keeps mining meanwhile. This takes a few minutes.</p></div>')
    return (f'<div class="upd new"><div class="uh"><span class="pill">NEW</span><b>Update available: v{html.escape(newest)}</b></div>'
            f'<p>{len(behind)} of your {len(every)} Dockies {"is" if len(behind) == 1 else "are"} behind.</p>'
            f'<ul class="ul">{rows}</ul>{action}</div>')


# The shared address has exactly one button: "check for updates / update all". It needs no PIN
# because all it can do is start the normal update (the official release, at most every ten
# minutes). The token stops another website pressing it for you.
_page_key = secrets.token_bytes(32)


def check_token(off=0):
    return hmac.new(_page_key, str(int(time.time() // 3600) - off).encode(), hashlib.sha256).hexdigest()[:32]


def check_form(label, cls="alt ua"):
    return (f'<form method="post" action="/check"><input type="hidden" name="t" value="{check_token()}">'
            f'<button class="{cls}">{label}</button></form>')


def check_all():
    """Start the update check on this Dockie and ask the others to. False if one ran in the last ten minutes."""
    at, _ = herd.update_asked()
    if time.time() - at < herd.ASK_EVERY:
        return False
    os.makedirs(WEB_DIR, exist_ok=True)
    with open(os.path.join(WEB_DIR, "update-now"), "w") as fh:
        fh.write(str(int(time.time())))
    name = load_cfg().get("display", "name", fallback="Dockie")
    if herd_on():
        herd.ask_update(name)
    else:
        herd._ask.update(at=time.time(), by=name)
    return True


def check_strip(c, action):
    """The quiet strip shown when nothing is known to be behind: versions at a glance, and a
    'Check for updates' button (a link on the shared page, a form once logged in)."""
    every, newest, behind = herd_versions(c)
    if behind and len(every) >= 2:
        return ""
    at, _ = herd.update_asked()
    if time.time() - at < 180:
        return ('<div class="upd quiet busy"><div><b>Checking for updates...</b><p>Each Dockie is asking GitHub for a newer '
                'version. Any that find one install it and keep mining meanwhile.</p></div></div>')
    n = len(every)
    what = f'v{html.escape(VERSION)}' if n == 1 else f'All {n} Dockies are on v{html.escape(newest)}'
    if n > 1 and len({p["v"] for p in every}) > 1:
        what = " · ".join(f'{html.escape(p["name"])} v{html.escape(p["v"])}' for p in every)
    return (f'<div class="upd quiet"><div><b>{what}</b><p>Nothing newer that we know of. They also check by themselves '
            f'every night.</p></div>{action}</div>')


def update_all_page(csrf):
    c = load_cfg()
    name = c.get("display", "name", fallback="Dockie")
    every, newest, behind = herd_versions(c)
    rows = "".join(f'<li><span>{html.escape(p["name"])}</span><span>v{html.escape(p["v"])}'
                   f'{" → v" + html.escape(newest) if p in behind else " ✓"}</span></li>' for p in every)
    body = f"""{top(name, "status")}
<div class="card" style="max-width:640px;margin:0 auto 16px"><h2>{"Update all your Dockies" if behind else "Check for updates"}</h2>
<p style="margin:0">{name_html(name)} will tell every Dockie on your home network to {f"install the newest official version now (v{html.escape(newest)})" if behind else "look for a newer official version now, and install it if there is one"}.
They carry on mining, and each one puts its old version back by itself if anything goes wrong.</p>
<ul class="ul">{rows}</ul>
<form method="post" action="/update-all"><input type="hidden" name="csrf" value="{csrf}">
<button>{f"Update all {len(every)} now" if behind else ("Check now" if len(every) == 1 else f"Check all {len(every)} now")}</button></form>
<a class="btn alt" href="/">Not now</a></div>{footer(csrf)}"""
    return page(f"{name} - update all", body)


def name_html(name):
    return html.escape(name)


def link_for(p):
    """Where to send someone who clicks another Dockie: its own name if it told us, else its address."""
    if p.get("host"):
        return f"http://{p['host']}.local/"
    return f"http://{p['ip']}/"


def dev_card(p, here=False, awake=(), rate=0, size=None):
    """One Dockie on the shared dashboard, drawn as its own little screen, with a way in (its own
    page, its own PIN)."""
    asleep = p["asleep"]
    state = "asleep" if asleep else p.get("state", "")
    md = p.get("mood") if p.get("mood") in MOOD_WORDS else "work"
    eyes = svg_eyes("sleepy", shut=True) if asleep else svg_eyes(md)
    where = (p["host"] + ".local") if p.get("host") else p["ip"]
    nm = html.escape(p["name"])
    if asleep:
        ago = duration(time.time() - p["seen"]) if p.get("seen") else "a while"
        right = f'<div class="rate">Asleep</div><div class="small">last heard {html.escape(ago)} ago</div>'
    else:
        right = (f'<div class="rate">{html.escape(short(p["rate"], "H/s"))}</div>'
                 f'<div class="small">{html.escape(words(p["rate"], True))} guesses/sec</div>')
    right += f'<div class="small">total <b>{html.escape(words(p["total"], True))}</b></div>'
    meters = ""
    t, lim = p.get("temp"), p.get("lim")
    if t and not asleep:
        meters += (f'<div><div class="mrow"><span>Temperature · {html.escape(temp_word(t, lim))}</span>'
                   f'<strong>{t:.0f} °C</strong></div>{temp_meter(t, lim)}</div>')
    co = p.get("cores")
    if co and co[1] and not asleep:
        meters += (f'<div><div class="mrow"><span>Cores working{cores_word(co[0], co[1], p.get("power"))}</span><strong>{co[0]} of {co[1]}</strong></div>'
                   f'{meter(co[0], 0, co[1], label=f"{co[0]} of {co[1]} cores")}</div>')
    sp = "" if asleep else sparkline(p.get("hist"))
    tag = '<span class="tag">Answering here</span>' if here else ""
    trend = f'<div class="trend"><div class="lab">Speed, last 12 hours{tag}</div>{sp}</div>' if sp else ""
    # mining is the normal state, so it goes without saying: only anything else gets a label
    said = "" if state == "mining" else chip(state)
    if p.get("power") and not asleep:
        said += '<span class="chip warn"><span class="dot warn"></span>Low power</span>'
    top_row = f'<div class="ds">{said}{"" if trend else tag}</div>' if said or (tag and not trend) else ""
    mini = [("Closest guess", words(p["best"]) if p.get("best") else "-"),
            ("Up for", duration(p["up"]) if not asleep and p.get("up") else "-")]
    mini_html = "".join(f"<div><dt>{k}</dt><dd>{html.escape(v)}</dd></div>" for k, v in mini)
    pico = pico_part(p, awake, rate, size) if p.get("pico") is not None and not asleep and awake else ""
    return f"""<div class="dev{" off" if asleep else ""}">
<div class="device"><div class="eink"><div class="row1"><span>{nm}&gt;</span><span>{"○" if asleep or state in ("stopped", "looking") else "●"} v{html.escape(p["v"])}</span></div>
<div class="mid"><div class="face{"" if asleep else " blink"}"><div{"" if asleep else ' class="glance"'}>{eyes}</div></div><div class="right">{right}</div></div>
<div class="row2"><span>{html.escape(where)}</span></div></div>{pico}</div>
<div class="db">{top_row}
{trend}{f'<div class="meters">{meters}</div>' if meters else ""}
<dl class="mini">{mini_html}</dl><div class="spacer"></div>
<a class="pick btn manage" href="{html.escape(link_for(p), quote=True)}">{LOCK}Manage {nm}</a></div>
</div>"""


PICO_SIZE = "strip"  # how big the Pico's screen is drawn under its Dockie: full | half | strip


def pico_screen(pk, awake, rate):
    """Roughly what the real Pico shows: the herd's total speed and the fastest few."""
    n = len(awake)
    num, unit = split_rate(rate)
    rows = ""
    for p in sorted(awake, key=lambda p: -_n(p["rate"]))[:4]:
        md = p.get("mood") if p.get("mood") in MOOD_WORDS else "work"
        bar = _n(p["rate"]) / max(max(_n(q["rate"]) for q in awake), 1) * 100
        rows += (f'<div class="pr"><i>{svg_eyes(md)}</i><span class="pn">{html.escape(p["name"])}</span>'
                 f'<span class="ps">{html.escape(short(p["rate"], ""))}</span><b style="--w:{bar:.0f}%"></b></div>')
    more = f'<div class="pm">+{n - 4} more</div>' if n > 4 else ""
    return (f'<div class="pe"><div class="pt"><span>THE HERD</span>'
            f'<span>{n} DOCKIE{"S" if n != 1 else ""} {time.strftime("%H:%M")}</span></div>'
            f'<div class="pb"><div class="pl"><div class="pf">{html.escape(num)}<small>{html.escape(unit)}</small></div>'
            f'<div class="pc">guesses a second{" in all" if n > 1 else ""}</div></div>'
            f'<div class="prs">{rows}{more}</div></div></div>')


def pico_part(p, awake, rate, size=None):
    """The Pico plugged into this Dockie, drawn under its own screen in the same frame, with one
    line saying how it's doing."""
    size = size or PICO_SIZE
    pk = p.get("pico") or {}
    age = time.time() - pk["shown"] if pk.get("shown") else None
    if age is not None and age < 600:
        dot, said = "good pulse", "Desk display"
    elif age is None:
        dot, said = "warn", "Desk display · no picture yet"
    else:
        dot, said = "warn", "Desk display · not updating"
    when = ("just now" if age < 60 else duration(age) + " ago") if age is not None else ""
    kind = (pk.get("kind") or "").upper()
    info = " · ".join(x for x in (when, kind) if x)
    cap = (f'<div class="pcap"><span><span class="dot {dot}"></span>{said}</span>'
           f'<span>{html.escape(info)}</span></div>')
    if size != "strip":
        return f'<div class="pico-on pico-{size}">{pico_screen(pk, awake, rate)}{cap}</div>'
    # the strip opens (hover, or click/tap: a hidden checkbox, so still no scripts) to the full
    # screen and its details
    n = len(awake)
    num, unit = split_rate(rate)
    tid = "pk-" + re.sub(r"[^a-z0-9]", "", (p.get("host") or p.get("ip") or "x").lower())[:24]
    specs = [("Plugged into", p["name"]),
             ("Last picture", when or "-"),
             ("Screen", (kind or "-") + (", mounted upside down" if pk.get("flip") else "")),
             ("Program", ("v" + pk["fw"]) if pk.get("fw") else "-")]
    spec_html = "".join(f"<div><dt>{k}</dt><dd>{html.escape(v)}</dd></div>" for k, v in specs)
    return (f'<div class="pico-on pico-strip pexp"><input type="checkbox" id="{tid}" class="ptg">'
            f'<label for="{tid}" class="ppill" title="The desk display">'
            f'<span class="pfold"><span><span class="pstrip"><span class="pt">THE HERD</span>'
            f'<i>{n} DOCKIE{"S" if n != 1 else ""}</i><b>{html.escape(num)} {html.escape(unit)}</b>'
            f'<span class="pchev" aria-hidden="true"></span></span></span></span>'
            f'<span class="pmore"><span>{pico_screen(pk, awake, rate)}<dl class="pspec">{spec_html}</dl>'
            f'<span class="phint">New picture every 3 minutes. <b>BOOTSEL</b>: press to turn it round, '
            f'hold 5 s to switch V3 / V4.</span></span></span></label>{cap}</div>')


def picker_page(local_ip, live=False):
    """The shared address: how every Dockie is doing, read-only. Changing anything means opening
    that Dockie's own page, which asks for its own PIN."""
    c = load_cfg()
    st = read_stats(c) or {}
    sh = shared_name(c)
    mine = {"name": c.get("display", "name", fallback="Dockie"), "host": herd.my_host(), "ip": local_ip, "v": VERSION,
            "rate": _n(st.get("hashrate")), "total": _n(st.get("lifetime_hashes")), "best": _n(st.get("best_difficulty")),
            "up": _n(st.get("uptime")), "temp": _n(st.get("temp")) or None,
            "lim": temp_limit(c),
            "cores": [int(_n(st.get("active_threads"))), int(_n(st.get("threads")))], "power": "" if st.get("stale") else st.get("power", ""),
            "state": herd.state_of(st), "mood": mood(st) if st else "", "hist": herd.spark(st.get("history")),
            "asleep": False, "me": True, "pico": pico_state()}
    others = herd.peers() if herd_on(c) else []
    every = sorted([mine] + others, key=lambda p: (p["asleep"], p["name"].lower()))
    awake = [p for p in every if not p["asleep"]]
    rate = sum(_n(p["rate"]) for p in awake)
    num, unit = split_rate(rate)
    o = odds(dict(st, hashrate=rate)) if st.get("network_difficulty") else None
    temps = [p["temp"] for p in awake if p.get("temp")]
    hot = max(awake, key=lambda p: p.get("temp") or 0) if temps else None
    facts = [("Awake", f"{len(awake)} of {len(every)}", "Dockies on your network"),
             ("Guesses so far", words(sum(_n(p["total"]) for p in every)), "between all of them"),
             ("Chance together", ("1 in " + words(1 / o[0])) if o else "-", "of a win today"),
             ("Warmest", f"{hot['temp']:.0f} °C" if hot else "-", hot["name"] if hot else "")]
    facts_html = "".join(f'<div><span>{k}</span><b>{html.escape(v)}</b><small>{html.escape(s_)}</small></div>'
                         for k, v, s_ in facts)
    cards = "".join(dev_card(p, p.get("me", False), awake, rate) for p in every)
    mining = any(p.get("state") == "mining" for p in awake)
    pulling = sorted((p for p in awake if _n(p["rate"]) > 0), key=lambda p: -_n(p["rate"]))
    share = "".join(f'<div style="flex-grow:{max(_n(p["rate"]) / rate, 0.04):.3f}"><i></i><b>{html.escape(p["name"])}</b>'
                    f'<small>{_n(p["rate"]) / rate * 100:.0f}%</small></div>' for p in pulling) if rate else ""
    share_html = (f'<div class="sr"><div class="lab">Who is pulling what</div><div class="share" role="img" '
                  f'aria-label="Each Dockie\'s share of the speed">{share}</div></div>') if len(pulling) > 1 else ""
    body = f"""{top("Your Dockies", None, f'<span class="chip good"><span class="dot good pulse"></span>{len(awake)} awake</span>')}
{fleet_banner(c, check_form("Update all", "ua") + '<p>Every Dockie installs the update. They keep mining while it happens.</p>')}{check_strip(c, check_form("Check for updates"))}
<div class="slab"><div class="sg"><div><div class="lab"><span class="dot {"good pulse" if mining else "off"}"></span>All of them together</div>
<div class="fig">{html.escape(num)}<span class="u">{html.escape(unit)}</span></div>
<div class="sub">{html.escape(words(rate))} guesses a second, all paying into your Bitcoin address</div></div>
{share_html}</div>
<div class="facts">{facts_html}</div>{ticker() if mining else ""}</div>
<h2 class="sec">Pick one</h2>
<div class="devs">{cards}</div>
<p class="note">{LOCK}<span>You're at <b>{html.escape(sh)}.local</b>, the address all your Dockies share - whichever one
is switched on answers it. Looking is free; to change anything, tap <b>Manage</b> and type that Dockie's PIN.
Tick "Remember me" and you'll only type it once per phone or computer.</span></p>
<footer>Dockie v{html.escape(VERSION)} · only reachable on your home network · updates itself every 30 seconds ·
<a href="/help">What does it all mean?</a></footer>"""
    return page("Your Dockies", body, refresh=30, live=live)


def _n(v):
    try:
        f = float(v)
        return f if f == f and f >= 0 else 0.0
    except (TypeError, ValueError):
        return 0.0


def shared_note(c):
    """One line for the settings page about who answers at the shared address."""
    sh = html.escape(shared_name(c)) + ".local"
    if not herd_on(c):
        return "Needs <b>Let my Dockies find each other</b> ticked."
    if not shared_on(c):
        return f"Turned off: this Dockie won't answer at {sh}."
    st = herd.shared_status()
    w = st["why"]
    if w == "native":
        return (f"This Pi is itself called {sh}, so that address always opens <b>this</b> Dockie. "
                f"To share it between all of them, give this Pi its own name (see the guide).")
    if st["held"]:
        return f"Right now <b>this Dockie</b> answers at <a href=\"http://{sh}/\">{sh}</a>."
    if st["holder"]:
        return f"Right now <b>{html.escape(st['holder'])}</b> answers at <a href=\"http://{sh}/\">{sh}</a>."
    if w == "taken":
        return (f"Another Dockie is itself called {sh}, so it answers there. Give that Pi its own name "
                f"to share the address between all of them (see the guide).")
    if w == "no-avahi":
        return "Waiting for a small helper program (avahi-utils), which the next update adds."
    if w == "clash":
        return (f"Something else on your network already answers to {sh}, so this Dockie is leaving it "
                f"alone and tries again every 5 minutes.")
    return "Sorting out which Dockie answers - give it a minute."


def herd_on(c=None):
    c = load_cfg() if c is None else c
    return c.get("herd", "enabled", fallback="yes").strip().lower() in ("yes", "true", "1", "on")


def read_update():
    try:
        with open(UPDATE_STATUS) as f:
            return json.load(f)
    except Exception:
        return {}


def ask_for_update_check(force=False):
    """Ask the updater to look at GitHub now (it installs nothing). On login, and when the page is
    opened and the last look is over 30 minutes old. The updater itself never looks more than
    once every 2 minutes this way."""
    u = read_update()
    if not force and time.time() - u.get("checked", 0) < 1800:
        return
    try:
        os.makedirs(WEB_DIR, exist_ok=True)
        with open(os.path.join(WEB_DIR, "check-now"), "w") as fh:
            fh.write(str(int(time.time())))
    except OSError:
        pass


def update_state(u=None):
    """What to tell the user about updates: one of
    installing / failed / available / checking / updated / current / unknown."""
    u = read_update() if u is None else u
    now = time.time()
    latest = u.get("latest_version")
    if str(u.get("result", "")).startswith("Installing") and now - u.get("checked", 0) < 1800:
        return "installing", u
    if os.path.exists(os.path.join(WEB_DIR, "update-now")):
        return "installing", u
    if u.get("bad") and u.get("bad") == u.get("latest") and latest != VERSION:
        return "failed", u
    if latest and latest != VERSION:
        return "available", u
    try:                                         # asked for a look less than 2 minutes ago
        if now - os.path.getmtime(os.path.join(WEB_DIR, "check-now")) < 120:
            return "checking", u
    except OSError:
        pass
    if u.get("installed_at") and now - u["installed_at"] < 86400 and u.get("version") == VERSION:
        return "updated", u
    return ("current", u) if latest else ("unknown", u)


def install_button(csrf, label, cls=""):
    return (f'<form method="post" action="/update"><input type="hidden" name="csrf" value="{csrf}">'
            f'<input type="hidden" name="back" value="status"><button class="{cls}">{label}</button></form>')


def update_banner(csrf, name, auto):
    state, u = update_state()
    n = html.escape(name)
    v = html.escape(str(u.get("latest_version", "")))
    msg = str(u.get("latest_msg", ""))
    msg = html.escape((msg.split(": ", 1)[1] if ": " in msg else msg)[:140])
    msg = msg[:1].upper() + msg[1:]
    if state == "installing":
        return (f'<div class="upd busy"><b>Updating {n}...</b><p>The new version is going on now. '
                f'{n} may go quiet for a minute while it restarts. This page will catch up by itself.</p></div>')
    if state == "failed":
        return (f'<div class="upd bad"><b>Update v{v} didn&#39;t work</b><p>{n} put the old version back and is still mining. '
                f'You can try once more.</p>{install_button(csrf, "Try again", "alt")}</div>')
    if state == "available":
        when = "It will install itself tonight (around 3:20am)." if auto else "Automatic updates are off, so it waits for you."
        return (f'<div class="upd new"><div class="uh"><span class="pill">NEW</span><b>Update available: v{v}</b></div>'
                f'<p>{msg + ". " if msg else ""}{when} You&#39;re on v{html.escape(VERSION)}.</p>'
                f'{install_button(csrf, "Install now")}</div>')
    if state == "checking":
        return (f'<div class="upd busy"><b>Looking for updates...</b><p>{n} is asking GitHub if there is a newer version. '
                f'This page will show the answer in a few seconds.</p></div>')
    if state == "updated":
        return (f'<div class="ok">Updated to v{html.escape(VERSION)} '
                f'{"today" if time.localtime(u["installed_at"]).tm_yday == time.localtime().tm_yday else "yesterday"}.</div>')
    return ""


def update_status(csrf=""):
    state, u = update_state()
    when = lambda t: time.strftime("%d %b %H:%M", time.localtime(t)) if t else "-"
    words_ = {"installing": "Installing now...", "failed": f"v{u.get('latest_version', '?')} failed, old version kept",
              "available": f"v{u.get('latest_version', '?')} is available", "checking": "Looking now...",
              "updated": "Up to date", "current": "Up to date", "unknown": "Not checked yet"}[state]
    rows = (f'<dl class="kv" style="margin-top:12px"><dt>This version</dt><dd>v{html.escape(VERSION)}</dd>'
            f'<dt>Newest version</dt><dd>{html.escape(words_)}</dd>'
            f'<dt>Last updated</dt><dd>{html.escape(when(u.get("installed_at")))}</dd>'
            f'<dt>Last checked</dt><dd>{html.escape(when(u.get("checked")))}</dd></dl>')
    note = u.get("check_error") or u.get("result") or ("The first check happens a few minutes after the Pi starts." if state == "unknown" else "")
    return rows + (f'<p class="hint">{html.escape(str(note)[:200])}</p>' if note else "")


def chart(points, fmt, label, unit_note, floor=None, ceil=None):
    """A 24-hour line chart as inline SVG (no scripts). Hover anywhere for a crosshair and the value.
    points: [(time, value)]."""
    pts = [(t, v) for t, v in points if v is not None]
    if len(pts) < 2:
        return (f'<div class="chart"><div class="ch"><span>{label}</span></div>'
                f'<p class="muted" style="margin:6px 0 0">The chart fills in over the next few hours.</p></div>')
    W_, H_, pad = 300, 96, 4
    now = time.time()
    t0 = now - 86400
    vals = [v for _, v in pts]
    lo, hi = min(vals), max(vals)
    if floor is not None:
        lo = min(lo, floor)                    # a fixed floor keeps small wobbles looking small
    if ceil is not None:
        hi = max(hi, ceil)
    if hi - lo < max(abs(hi) * 0.1, 1e-9):
        lo, hi = lo - max(abs(lo) * 0.1, 1), hi + max(abs(hi) * 0.1, 1)
    X = lambda t: round(pad + (W_ - 2 * pad) * max(0.0, (t - t0) / 86400), 1)
    Y = lambda v: round(H_ - pad - (H_ - 2 * pad) * (v - lo) / (hi - lo), 1)
    line = " ".join(f"{X(t)},{Y(v)}" for t, v in pts)
    area = f"{X(pts[0][0])},{H_} {line} {X(pts[-1][0])},{H_}"
    xs = [X(t) for t, _ in pts]
    hover = []
    for k, (t, v) in enumerate(pts):                # each point owns the strip up to halfway to its neighbours
        a = 0 if k == 0 else (xs[k - 1] + xs[k]) / 2
        b = W_ if k == len(pts) - 1 else (xs[k] + xs[k + 1]) / 2
        hover.append(f'<g class="hp"><rect x="{a:.1f}" y="0" width="{max(b - a, 0.5):.1f}" height="{H_}"/>'
                     f'<line x1="{xs[k]}" y1="0" x2="{xs[k]}" y2="{H_}"/><circle cx="{xs[k]}" cy="{Y(v)}" r="4"/>'
                     f'<title>{time.strftime("%H:%M", time.localtime(t))}: {html.escape(fmt(v))}</title></g>')
    lt, lv = pts[-1]
    return (f'<div class="chart"><div class="ch"><span>{label}</span><b>{html.escape(fmt(lv))}</b></div>'
            f'<svg viewBox="0 0 {W_} {H_}" role="img" aria-label="{label}, last 24 hours, '
            f'from {html.escape(fmt(min(vals)))} to {html.escape(fmt(max(vals)))}">'
            f'<line x1="0" y1="{H_ - 0.5}" x2="{W_}" y2="{H_ - 0.5}" class="base"/>'
            f'<polygon points="{area}" class="area"/><polyline pathLength="1" points="{line}" class="ln"/>'
            f'<circle cx="{X(lt)}" cy="{Y(lv)}" r="4" class="end"/>{"".join(hover)}</svg>'
            f'<div class="ax"><span>24 h ago</span><span>{unit_note}</span><span>now</span></div></div>')


def status_page(csrf, rotated=False, seen=False, live=False, updating=False):
    c = load_cfg()
    name = c.get("display", "name", fallback="Dockie")
    addr = c.get("miner", "address", fallback="").strip()
    st = read_stats(c) or {"connected": False}
    st["win_unseen"] = wins(st) > c.getint("win", "seen", fallback=0)
    md = mood(st)
    tick = int(time.time() // 10)
    if st.get("connected"):
        dot, state = "good", "Mining"
    elif st.get("stale") or not st.get("time"):
        dot, state = "bad", "Miner not running" if addr else "Waiting for your Bitcoin address"
    else:
        dot, state = "warn", "Looking for a pool..."
    born = st.get("born")
    age = int((time.time() - born) // 86400) + 1 if born else None
    temp = st.get("temp")
    lim = temp_limit(c)
    act, thr = int(st.get("active_threads", 0) or 0), int(st.get("threads", 0) or 0)
    n = html.escape(name)
    a = html.escape(addr)
    msgs = '<div class="ok">Flipped! The screen redraws in a few seconds.</div>' if rotated else ""
    if seen:
        msgs += f'<div class="ok">{n} is back to its normal screen. The win stays recorded on this page.</div>'

    if st.get("power") and not st.get("stale"):
        doing = (f"{n} found it's quicker with {act} of its {thr} cores for now, so it's resting the others."
                 if st["power"] == "saving" else f"{n} tries using fewer cores to see if that's quicker, and keeps whatever works best.")
        msgs += (f'<div class="err"><b>Low power.</b> The Pi isn\'t getting enough volts, so it slows itself down. {doing} '
                 'To fix it properly, use a short, thick cable and the official Raspberry Pi power supply for this model.</div>')

    safe = copies_on() if herd_on(c) else []
    if st.get("unsaved") and not st.get("stale"):
        msgs += (f'<div class="err"><b>The SD card may be wearing out.</b> {n} couldn\'t save its records to it. It\'s still '
                 'guessing, but fit a new card soon. '
                 + (f'Its records are safe on {html.escape(and_list(safe))}, and come back by themselves on a new card.' if safe else
                    'There\'s no copy of its records on another Dockie yet.') + '</div>')
    back = st.get("restored")
    if isinstance(back, dict) and 0 <= time.time() - _n(back.get("at")) < 3 * 86400:
        old = str(back.get("name") or "")
        msgs += (f'<div class="ok"><b>Records restored.</b> Your other Dockies remembered this Pi, so {n} carried on from its '
                 f'{html.escape(words(_n(back.get("total"))))} guesses instead of starting again.'
                 + (f' It used to be called {html.escape(old)}: you can change its name in Settings.' if old and old != name else "") + '</div>')

    # ---- the big question: have we won? ----
    if st.get("block_found"):
        bw = st.get("block_when")
        when = time.strftime("%d %b %Y at %H:%M", time.localtime(bw)) if bw else "recently"
        win = f"""<div class="win yes"><div class="tick">✓</div><div>
<div class="wq">Found a Bitcoin block?</div><div class="wa">YES! {n} WON!</div>
<p>{n} found a winning block on {html.escape(when)}. The prize (about 3.125 BTC) goes straight to your wallet.
It can be spent after about 100 more blocks (roughly 17 hours).</p>
{f'<p><a href="https://mempool.space/address/{a}" rel="noreferrer" target="_blank">See it arrive on mempool.space</a></p>' if addr else ''}
{f"""<form method="post" action="/seen"><input type="hidden" name="csrf" value="{csrf}">
<button class="seen">✓ I've checked my wallet</button></form>
<p>{n} keeps showing the win screen until you press this.</p>""" if st["win_unseen"] else ""}
</div></div>"""
    else:
        win = f"""<div class="win"><div class="tick"></div><div>
<div class="wq">Found a Bitcoin block?</div><div class="wa">Not yet</div>
<p>{n} checks every guess. If one ever wins, this box turns green and says YES.</p></div></div>"""

    pool = (st.get("pool") or "no pool").split(":")[0].replace("solo.", "")[:16]
    bottom = (f"UP {duration(st.get('uptime', 0))}" + (f"  {temp:.0f}°C" if temp else "")
              + f"  {act}/{thr} cores")
    headless = c.get("display", "model", fallback="epd2in13_V4") == "none"
    eink = f"""<div class="device"><div class="eink"><div class="row1"><span>{n}&gt;{f"  day {age}" if age else ""}</span><span>{"●" if st.get("connected") else "○"} {time.strftime("%H:%M")}</span></div>
<div class="mid"><div class="face">{svg_eyes(md, (0, 0, -1, 0, 0, 1)[tick % 6])}</div>
<div class="right"><div class="rate">{short(st.get("hashrate", 0), "H/s")}</div>
<div class="small">{words(st.get("hashrate", 0), True)} guesses/sec</div>
<div class="small">total <b>{words(st.get("lifetime_hashes", 0), True)}</b></div>
<div class="say">{html.escape(saying(st, tick // 6))}</div></div></div>
<div class="row2"><span>{html.escape(bottom)}</span><span>{html.escape(pool)}  v{html.escape(VERSION)}</span></div></div></div>
<p class="status"><span class="dot {dot}{" pulse" if dot == "good" else ""}"></span>{html.escape(state)} · <span class="muted">{html.escape(MOOD_WORDS[md])}</span>
{'<br><span class="muted">No screen fitted - this is what it would be showing.</span>' if headless else ""}</p>"""

    # ---- hero: how fast right now ----
    num, unit = split_rate(st.get("hashrate", 0))
    gauges = ""
    if temp:
        gauges += (f'<div><div class="mrow"><span>Temperature · {html.escape(temp_word(temp, lim))}</span>'
                   f'<strong>{temp:.0f} °C</strong></div>{temp_meter(temp, lim)}</div>')
    if thr:
        gauges += (f'<div><div class="mrow"><span>Cores working{cores_word(act, thr, st.get("power")) if temp else ""}</span>'
                   f'<strong>{act} of {thr}</strong></div>{meter(act, 0, thr, label=f"{act} of {thr} cores")}</div>')
    hero = f"""<div class="slab"><div class="sg"><div><div class="lab"><span class="dot {dot}{" pulse" if dot == "good" else ""}"></span>Speed now</div>
<div class="fig">{html.escape(num)}<span class="u">{html.escape(unit)}</span></div>
<div class="sub">{html.escape(words(st.get("hashrate", 0)))} guesses a second</div></div>
{f'<div class="sr"><div class="meters">{gauges}</div></div>' if gauges else ""}</div>
{ticker() if st.get("connected") else '<div class="nofacts"></div>'}</div>"""

    # ---- stats ----
    hist = st.get("history") or []
    rates = [h[1] for h in hist if h[1]]
    avg = sum(rates) / len(rates) if rates else None
    shares = int(st.get("lifetime_shares", 0) or 0)
    best = st.get("best_difficulty") or 0
    tiles = [("24-hour average", short(avg, "H/s") if avg else "-", "steady is good" if avg else "fills in over the day",
              sparkline(herd.spark(hist))),
             ("Guesses made", words(st.get("lifetime_hashes", 0)), "every guess is a lottery ticket", ""),
             ("Closest guess", words(best) if best else "-", f"beaten {st.get('bests_count', 0)} times", ""),
             ("Practice guesses", f"{shares:,}", "accepted by the pool", ""),
             ("Time mining", long_duration(st.get("lifetime_uptime", 0)), f"{age} day{'s' if age != 1 else ''} old" if age else "", ""),
             ("Since restart", long_duration(st.get("uptime", 0)) if st.get("time") else "-", "since it last started", "")]
    tiles_html = "".join(f'<div class="tile"><span>{k}</span><b>{html.escape(v)}</b>'
                         f'{f"<small>{html.escape(s_)}</small>" if s_ else ""}{x}</div>' for k, v, s_, x in tiles)
    charts = (chart([(h[0], h[1]) for h in hist], lambda v: short(v, "H/s"), "Speed", "hover for the time", floor=0)
              + chart([(h[0], h[2]) for h in hist], lambda v: f"{v:.0f} °C", "Temperature", "eases off if it gets too warm", floor=30, ceil=80))

    # ---- the herd: other Dockies on this home network ----
    hp = herd.peers() if herd_on(c) else []
    if hp:
        ht = herd.totals(st)
        rows = "".join(
            f'<tr><td>{"💤 " if p["asleep"] else ""}<a href="{html.escape(link_for(p), quote=True)}">{html.escape(p["name"])}</a>'
            f'{PICO_TAG if p.get("pico") is not None and not p["asleep"] else ""}</td>'
            f'<td>{html.escape(short(p["rate"], "H/s") if not p["asleep"] else "asleep")}</td>'
            f'<td>{html.escape(words(p["total"], True))}</td><td>v{html.escape(p["v"])}</td></tr>' for p in hp)
        ho = odds(dict(st, hashrate=ht["rate"]))
        herd_html = f"""<div class="card"><h2>The herd - {ht["count"]} Dockies</h2>
<div class="tiles four" style="margin-bottom:12px">
<div class="tile"><span>Together</span><b>{html.escape(short(ht["rate"], "H/s"))}</b><small>{html.escape(words(ht["rate"]))} guesses a second</small></div>
<div class="tile"><span>Guesses between them</span><b>{html.escape(words(ht["total"]))}</b><small>since they were first switched on</small></div>
<div class="tile"><span>Chance together</span><b>{html.escape("1 in " + words(1 / ho[0]) if ho else "-")}</b><small>of a win today</small></div>
<div class="tile"><span>Awake</span><b>{ht["count"]} of {len(hp) + 1}</b><small>Dockies on your network</small></div></div>
<table class="herd"><tr><th>Dockie</th><th>Speed</th><th>Guesses</th><th></th></tr>
<tr class="me"><td>{n} (this one){PICO_TAG if pico_on() else ""}</td><td>{html.escape(short(st.get("hashrate", 0), "H/s"))}</td>
<td>{html.escape(words(st.get("lifetime_hashes", 0), True))}</td><td>v{html.escape(VERSION)}</td></tr>
{rows}</table>
<p class="hint">Found by themselves on your home network. Click a name to open that one's page,
or open <b>{html.escape(shared_name(c))}.local</b> on any phone or computer to see all of them at once.
Each Dockie guesses on its own, so two of them means twice as many guesses - and they all pay into
the same Bitcoin address.</p></div>"""
    else:
        herd_html = ""

    o = odds(st)
    nd = st.get("network_difficulty") or 0
    if o:
        per_day, secs = o
        odds_html = f"""<div class="card"><h2>The odds</h2>
<dl class="kv"><dt>Chance of winning today</dt><dd>1 in {words(1 / per_day)}</dd>
<dt>Average wait for a win</dt><dd>{duration(secs)}</dd>
<dt>Prize if it happens</dt><dd>3.125 BTC + fees</dd></dl>
<p class="hint">It's a lottery: every guess has the same tiny chance, and a win can come on any one of them.</p></div>"""
    else:
        odds_html = '<div class="card"><h2>The odds</h2><p class="muted">Worked out once mining starts...</p></div>'

    bw = st.get("best_when")
    closest = f"""<div class="card"><h2>Closest guess so far</h2>
<div class="big">{words(best)}</div>
<p class="hint">A winning guess needs to score <b>{words(nd) if nd else "about 100 trillion"}</b>.
{f"{n} beat its own record {st.get('bests_count', 0)} times; the latest was {duration(time.time() - bw)} ago." if bw else "No record yet."}</p></div>"""

    if not addr:
        payout = """<div class="card cta"><h2>Where winnings go</h2><p>No Bitcoin address yet, so nothing is being mined.</p>
<a class="btn" href="/settings">Add your Bitcoin address</a></div>"""
    else:
        payout = f"""<div class="card"><h2>Where winnings go</h2><div class="addr">{a}</div>
<p class="hint"><a href="https://mempool.space/address/{a}" rel="noreferrer" target="_blank">Check this address on mempool.space</a>
- the real balance, straight from the Bitcoin network.</p></div>"""

    machine = [("Pool", (st.get("pool") or "-").split(":")[0]),
               ("Practice guesses refused", f"{int(st.get('lifetime_rejected') or 0):,}"),
               ("Born", time.strftime("%d %b %Y", time.localtime(born)) if born else "-"),
               ("Records kept on", and_list(([] if st.get("unsaved") else ["its own card"]) + safe or ["nothing yet"]))]
    machine_html = "".join(f"<dt>{k}</dt><dd>{html.escape(v)}</dd>" for k, v in machine)
    machine_card = f"""<div class="card"><h2>Machine</h2><dl class="kv">{machine_html}</dl>
<p class="hint">"Practice guesses" are easier guesses sent to the pool to prove {n} is really working. They don't win anything.</p></div>"""
    screen_card = "" if headless else f"""<div class="card"><h2>Screen</h2>
<form method="post" action="/rotate"><input type="hidden" name="csrf" value="{csrf}">
<p class="muted" style="margin:0">Picture upside down in the case? Flip it.</p>
<button class="alt">&#8634; Rotate the screen 180&deg;</button></form></div>"""
    auto = c.get("update", "auto", fallback="yes").strip().lower() in ("yes", "true", "1", "on")
    ask_for_update_check()
    fast = update_state()[0] in ("checking", "installing")
    fleet = fleet_banner(c, '<a class="btn ua" href="/update-all">Update all</a>') if herd_on(c) else ""
    if updating:
        msgs += '<div class="ok">Asked every Dockie to look for an update. Any that find one install it - give them a few minutes.</div>'
    ub = update_banner(csrf, name, auto)
    if not fleet and (not ub or 'class="ok"' in ub):
        fleet = check_strip(c, f'<form method="post" action="/update-all"><input type="hidden" name="csrf" value="{csrf}">'
                               f'<button class="alt ua">Check for updates</button></form>')
    body = f"""{top(name, "status")}{ub}{fleet}{msgs}
<div class="layout"><div class="side">{win}{eink}{payout}</div>
<div class="mainc">{hero}
<div class="tiles">{tiles_html}</div>
<div class="card"><h2>Last 24 hours</h2><div class="charts">{charts}</div></div>
{herd_html}
<div class="two" style="margin-bottom:16px">{odds_html}{closest}</div></div>
<div class="tail">{machine_card}{screen_card}</div></div>
<p class="muted" style="text-align:center;margin-top:20px">This page updates itself every {5 if fast else 15} seconds.</p>
{footer(csrf)}"""
    # while an update check or install is running, refresh sooner so the answer shows up quickly
    return page(f"{name} - status", body, refresh=5 if fast else 15, live=live)


MOOD_WHEN = {
    "work": "The normal look: mining, nothing special happening.",
    "happy": "For 5 minutes after the pool accepts a practice guess.",
    "proud": "For 10 minutes after a new closest guess.",
    "lucky": "A new closest guess within the last day.",
    "grumpy": "No new closest guess for 3 days.",
    "glum": "No new closest guess for a week.",
    "hot": "Hotter than 72 °C. It rests some cores until it cools.",
    "sleepy": "Not connected to a pool yet (just started, or Wi-Fi dropped).",
    "lost": "Hasn't reached any pool for over 15 minutes. Check the internet.",
    "party": "It found a block! Stays until you press \"I've checked my wallet\".",
}


def guide_page(csrf):
    """What everything on Dockie's screen and on these pages means. Tap a part of the screen to
    jump to its explanation (plain links, no scripts)."""
    c = load_cfg()
    name = c.get("display", "name", fallback="Dockie")
    n = html.escape(name)
    hot = lambda key, num, inner: f'<a class="hot" href="#g-{key}">{inner}<i>{num}</i></a>'
    parts = [
        ("name", f"{n}> day 12", "Its name, and how many days since it was first switched on."),
        ("link", "● and the clock", "A filled dot means it is connected to a pool and mining. A hollow ring means it isn't connected right now."),
        ("eyes", "The eyes", "Its mood. They blink and glance about so you can see it's alive. Every mood is listed below."),
        ("speed", "Speed (MH/s)", "How many guesses it makes each second. kH/s is thousands a second, MH/s is millions. More is better, but it's still a lottery."),
        ("total", "Total", "Every guess it has ever made, added up since day one. bn is billions."),
        ("say", "What it's saying", "Just chat, to match its mood. It changes every minute or so and never means you need to do anything."),
        ("up", "UP 2.0d", "How long it has been running since it last restarted (d = days, h = hours, m = minutes)."),
        ("temp", "53°C and 4/4 cores", "How warm the chip is, and how many of its 4 cores are working. If it gets too warm it rests a core or two - that's normal."),
        ("pool", "Pool and version", "The pool it is talking to, and which version of Dockie it is running."),
    ]
    num = {k: i + 1 for i, (k, _, _) in enumerate(parts)}
    dev = f"""<div class="device gdev"><div class="eink"><div class="row1"><span>{hot("name", num["name"], f"{n}&gt; day 12")}</span>
<span>{hot("link", num["link"], "● 14:05")}</span></div>
<div class="mid"><div class="face"><a class="hot" href="#g-eyes" aria-label="The eyes">{svg_eyes("lucky")}<i class="hs">{num["eyes"]}</i></a></div>
<div class="right"><div class="rate">{hot("speed", num["speed"], "1.23MH/s")}</div>
<div class="small">1.23m guesses/sec</div>
<div class="small">{hot("total", num["total"], "total <b>320bn</b>")}</div>
<div class="say">{hot("say", num["say"], "Today's my day, I can feel it")}</div></div></div>
<div class="row2"><span>{hot("up", num["up"], "UP 2.0d")} {hot("temp", num["temp"], "53°C 4/4 cores")}</span>
<span>{hot("pool", num["pool"], "public-pool.io v" + html.escape(VERSION))}</span></div></div></div>"""
    items = "".join(f'<div class="gi" id="g-{k}"><span class="num">{num[k]}</span><div><b>{html.escape(t)}</b>'
                    f'<p>{html.escape(d)}</p></div></div>' for k, t, d in parts)
    from moods import SAYS
    moods_html = "".join(
        f'<div class="mood"><div class="face">{svg_eyes(m)}</div><div><b>{html.escape(MOOD_WORDS[m])}</b>'
        f'<p>{html.escape(MOOD_WHEN[m])} Says things like <em>"{html.escape(SAYS[m][0].format(d=8, r="1.23m"))}"</em></p></div></div>'
        for m in ("work", "happy", "proud", "lucky", "grumpy", "glum", "hot", "sleepy", "lost", "party"))
    terms = [
        ("A guess", "Bitcoin mining is guessing numbers. Each guess is scrambled into a score, and a high enough score wins the block. Every guess has the same tiny chance."),
        ("Closest guess", "The best score any of its guesses has had so far. A win needs a score around 100 trillion; a closest guess in the thousands or millions is normal. It never 'builds up' towards a win - it's just a personal best."),
        ("Practice guesses", "Easier targets the pool sets, to prove Dockie is really working. Miners call them shares. They don't win anything."),
        ("Pool", "The service that hands Dockie the puzzle and checks its answers. In solo mining a win is paid straight to your own Bitcoin address."),
        ("The odds", "Your chance of a win today, worked out from your speed against every miner in the world. Expect numbers like 1 in a trillion."),
        ("A block / a win", "If one guess scores high enough, Dockie has found a Bitcoin block: about 3.125 BTC, sent to your address by the network. The page turns green and (if you switched it on) your phone gets an alert."),
        ("The herd", "All the Dockies on your home network. Each one guesses on its own, so two means twice the guesses. They share stats with each other, never anything secret."),
        ("Easing off", "When the chip passes the temperature you set, Dockie rests some cores until it cools. Slower for a while, and kinder to the Pi."),
        ("Low power", "The Pi isn't getting enough volts, usually because of a thin cable or a weak plug, so it slows its own chip right down. Dockie tests whether fewer cores go faster and keeps the best, but only a better cable or power supply really fixes it."),
        ("24-hour average", "The speed averaged over the last day. Steady is good; dips usually mean it was warm or the Wi-Fi dropped."),
        ("Time mining / Since restart", "How long it has mined in total, and how long since it last started up (updates and power cuts restart it)."),
    ]
    terms_html = "".join(f"<div><dt>{html.escape(k)}</dt><dd>{html.escape(d)}</dd></div>" for k, d in terms)
    head = top(name, "help") if csrf else top("Your Dockies", None, '<a class="chip" href="/">← Back to the dashboard</a>')
    body = f"""{head}
<div class="card"><h2>{n}'s screen - tap any part</h2>{dev}
<p class="hint" style="text-align:center">Tap a numbered part to see what it means. The same picture is at the top of the Status page.</p>
<div class="gis">{items}</div></div>
<h2 class="sec">The moods</h2><div class="moods">{moods_html}</div>
<h2 class="sec">The words on these pages</h2><div class="card"><dl class="terms">{terms_html}</dl></div>
{footer(csrf) if csrf else f'<footer>Dockie v{html.escape(VERSION)} · only reachable on your home network</footer>'}"""
    return page(f"{name} - guide", body)


def fast_on(c):
    """Faster guessing is on unless it has been switched off."""
    return c.get("miner", "engine", fallback="fast").strip().lower() != "python"


def fast_note(c):
    """How "Faster guessing" is getting on, in plain words (the miner notes it in its stats)."""
    if not fast_on(c):
        return ("Switched off, so it's guessing the slow way. Switch it on for the same guesses, many more of them each "
                "second: about 11 times more on a Pi Zero 2 W. It checks its own sums before it starts.")
    st = read_stats(c) or {}
    if st.get("stale") or st.get("engine_wanted") != "fast":
        return "Switched on. It starts within about half a minute."
    if st.get("engine") == "fast":
        return (f"<b>On and working:</b> about {_n(st.get('engine_gain')):.1f} times faster than the normal way on this Pi. "
                "It may run a little warmer, and still eases off by itself if it gets too hot.")
    return "Switched on, but it can't run on this Pi, so it's guessing the normal way. Nothing is lost."


def settings_page(csrf, errors=(), saved=False, form=None, rotated=False, checking=False, alert=""):
    c = load_cfg()
    ustate, uinfo = update_state()
    m, dsp = c["miner"], c["display"]
    pools = [p.strip() for p in m.get("pools", "public-pool.io:21496, solo.ckpool.org:3333").split(",") if p.strip()]
    v = form or {
        "name": dsp.get("name", "Dockie"), "address": m.get("address", ""), "pool1": pools[0] if pools else "",
        "pool2": pools[1] if len(pools) > 1 else "", "worker": m.get("worker", "lotto"), "threads": m.get("threads", "4"),
        "temp_limit": m.get("temp_limit", "75"), "fast": "yes" if fast_on(c) else "no",
        "model": dsp.get("model", "epd2in13_V4"),
        "rotate": dsp.get("rotate", "no"), "extra": dsp.get("extra_screens", "15"),
        "auto_update": c.get("update", "auto", fallback="yes"),
        "herd": c.get("herd", "enabled", fallback="yes"),
        "shared": c.get("herd", "shared", fallback="yes"),
        "alert": "yes" if alert_on(c) else "no", "topic": alert_topic(c, make=True)}
    e = lambda k: html.escape(str(v.get(k, "")), quote=True)
    sel = lambda opts, cur: "".join(f'<option value="{html.escape(k)}"{" selected" if k == cur else ""}>{html.escape(t)}</option>'
                                    for k, t in opts.items())
    cores = os.cpu_count() or 4
    copts = sel({str(i): f"{i}" + (" (all)" if i == cores else "") for i in range(1, cores + 1)}, v.get("threads"))
    msgs = "".join(f'<div class="err">{html.escape(x)}</div>' for x in errors)
    if saved:
        msgs += '<div class="ok">Saved! The miner and screen pick up the changes within about 15 seconds.</div>'
    if rotated:
        msgs += '<div class="ok">Flipped! The screen redraws in a few seconds.</div>'
    if alert == "ok":
        msgs += '<div class="ok">Test alert sent. It should reach your phone within a few seconds.</div>'
    if alert == "fail":
        msgs += '<div class="err">The test alert could not be sent. Check Dockie has internet and the channel name is saved.</div>'
    if checking:
        msgs += '<div class="ok">Checking for updates now. Refresh this page in a minute or two to see the result.</div>'
    name = dsp.get("name", "Dockie")
    body = f"""{top(name, "settings")}{msgs}
<form method="post" action="/save"><input type="hidden" name="csrf" value="{csrf}">
<div class="sgrid"><div class="card"><h2>Where winnings go</h2>
<label for="address">Your Bitcoin receiving address</label>
<input id="address" name="address" value="{e('address')}" maxlength="90" autocomplete="off" autocapitalize="off" spellcheck="false" placeholder="bc1q...">
<p class="hint">From your wallet's <b>Receive</b> button (starts bc1). Never type your 12 secret words here or anywhere else.</p></div>

<div class="card"><h2>Personality</h2>
<label for="name">Name</label><input id="name" name="name" value="{e('name')}" maxlength="12" required>
<p class="hint">Up to 12 letters. Shown on the screen.</p></div>

<div class="card"><h2>Mining</h2>
<div class="row"><div><label for="threads">CPU cores</label><select id="threads" name="threads">{copts}</select></div>
<div><label for="temp_limit">Ease off at (°C)</label><input id="temp_limit" name="temp_limit" type="number" inputmode="numeric" min="55" max="85" value="{e('temp_limit')}"></div></div>
<label class="check"><input type="checkbox" name="fast" value="yes"{" checked" if v.get("fast") == "yes" else ""}>Faster guessing</label>
<p class="hint">{fast_note(c)}</p>
<details style="margin-top:14px"><summary>Pools (advanced)</summary>
<label for="pool1">Solo pool</label><input id="pool1" name="pool1" value="{e('pool1')}" maxlength="120" autocapitalize="off" spellcheck="false">
<label for="pool2">Backup pool (optional)</label><input id="pool2" name="pool2" value="{e('pool2')}" maxlength="120" autocapitalize="off" spellcheck="false">
<label for="worker">Worker name</label><input id="worker" name="worker" value="{e('worker')}" maxlength="20" autocapitalize="off">
<p class="hint">Changing anything in this card restarts the miner (takes a few seconds).</p></details></div>

<div class="card"><h2>Screen</h2>
<label for="extra">Show odds, network and log book screens</label><select id="extra" name="extra">{sel(EXTRAS, v.get("extra"))}</select>
<p class="hint">The rest of the time it shows the home screen (eyes, speed, total), updating every 5 seconds.</p>
<label class="check"><input type="checkbox" name="rotate" value="yes"{" checked" if v.get("rotate") == "yes" else ""}>Turn the picture upside down</label>
<label for="model">Screen model</label><select id="model" name="model">{sel(MODELS, v.get("model"))}</select></div>

<div class="card"><h2>More Dockies</h2>
<label class="check"><input type="checkbox" name="herd" value="yes"{" checked" if v.get("herd", "yes") == "yes" else ""}>Let my Dockies find each other</label>
<p class="hint">Dockies on this home network say hello to each other every few seconds, and this page
adds up their speed. Nothing leaves your home network, and one Dockie can't change another.
To add one: set up another Pi the same way and give it the same Bitcoin address.</p>
<label class="check"><input type="checkbox" name="shared" value="yes"{" checked" if v.get("shared", "yes") == "yes" else ""}>Answer at the shared address, http://{html.escape(shared_name(c))}.local</label>
<p class="hint">One address for all your Dockies: whichever is switched on answers it and lets you
pick. {shared_note(c)}</p></div>

<div class="card"><h2>Phone alerts</h2>
<label class="check"><input type="checkbox" name="alert" value="yes"{" checked" if v.get("alert") == "yes" else ""}>Tell my phone if any of my Dockies wins, goes quiet, gets too hot or is short of power</label>
<p class="hint"><b>Quiet</b> means the others haven't heard from it for 10 minutes, so it needs two or more Dockies with
<b>More Dockies</b> switched on. <b>Too hot</b> means 10 minutes at its ease-off temperature or above.</p>
<ol class="steps"><li>Install the free <b>ntfy</b> app on your phone (iPhone or Android). No account needed.</li>
<li>In the app tap <b>+</b> and type this secret channel name:</li></ol>
<label for="topic">Channel name</label><input id="topic" name="topic" value="{e('topic')}" maxlength="64" autocapitalize="off" spellcheck="false" autocomplete="off">
<p class="hint">Tick the box and press <b>Save settings</b>. Alerts go through ntfy.sh and only say which Dockie
it is and what happened - never your Bitcoin address. Anyone who knows the channel name could read it, so keep
it to yourself.</p>
<p class="hint"><b>One channel for all your Dockies:</b> save it here and your other Dockies (the ones paying into the same
Bitcoin address, with <b>More Dockies</b> switched on) copy the channel name and the on/off switch within a minute or two.
Change it on any one of them and the rest follow.</p>
<button class="alt" formaction="/alert-test" formnovalidate>Send a test alert</button>
<p class="hint">The test uses the channel name saved last, so save first if you changed it.</p></div>

<div class="card"><h2>Updates</h2>
<label class="check"><input type="checkbox" name="auto_update" value="yes"{" checked" if v.get("auto_update", "yes") == "yes" else ""}>Install updates automatically (overnight)</label>
{update_status(csrf)}</div>

<div class="card"><h2>Security</h2>
<label for="new_pin">New PIN (optional)</label><input id="new_pin" name="new_pin" inputmode="numeric" pattern="[0-9]*" maxlength="8" autocomplete="new-password" placeholder="leave empty to keep it">
<p class="hint">6-8 digits. Changing it logs out every other phone or computer.</p></div></div>
<div class="save"><button>Save settings</button></div></form>
<div class="card"><h2>{"Install the update" if ustate == "available" else "Check for updates now"}</h2><form method="post" action="/update"><input type="hidden" name="csrf" value="{csrf}">
<p class="muted" style="margin:0">{"Puts the new version on straight away. " if ustate == "available" else "Looks for a new version straight away (works even with automatic updates off). It installs by itself if there is one. "}{html.escape(name)} carries on mining, and if anything goes wrong it puts the old version back.</p>
<button class="{"" if ustate == "available" else "alt"}">{"Install v" + html.escape(str(uinfo.get("latest_version", ""))) + " now" if ustate == "available" else "⟳ Check for updates"}</button></form></div>
{footer(csrf)}"""
    return page(f"{name} - settings", body)


# ---------------- server ----------------
class Handler(http.server.BaseHTTPRequestHandler):
    server_version = "btc-lotto"
    sys_version = ""
    timeout = 15

    def log_message(self, fmt, *args):
        sys.stderr.write("%s %s\n" % (self.client_address[0], fmt % args))

    def send(self, code, body="", headers=None, ctype="text/html; charset=utf-8"):
        data = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def guard(self):
        if not client_allowed(self.client_address[0]):
            self.send(403, "Only devices on your home network can open this page.", ctype="text/plain; charset=utf-8")
            return False
        if not host_allowed(self.headers.get("Host", ""), self.connection.getsockname()[0]):
            self.send(421, "Open this page using the address shown on the miner's screen.", ctype="text/plain; charset=utf-8")
            return False
        return True

    def session(self):
        raw = self.headers.get("Cookie", "")
        for part in raw.split(";"):
            k, _, v = part.strip().partition("=")
            if k == "lotto" and v:
                with lock:
                    s = sessions.get(skey(v))
                    if s and s["exp"] > time.time():
                        return v, s
                    if sessions.pop(skey(v), {}).get("keep"):
                        save_sessions()
        return None, None

    def offer_pin(self):
        """Someone is looking at the login page: put the PIN on this Dockie's screen. Only for a real
        browser showing the page to a person, so a home monitoring tool that checks the page every
        minute, a browser loading it ahead of time, or some website using this address as a picture,
        doesn't leave the PIN on show."""
        h = self.headers
        early = h.get("Sec-Purpose", "") + h.get("Purpose", "") + h.get("X-Moz", "")
        if self.command == "HEAD" or not h.get("User-Agent", "").startswith("Mozilla/") \
                or "text/html" not in h.get("Accept", "") or "pre" in early.lower():
            return ""
        with lock:
            if fails["until"] > time.time():      # locked out: the PIN wouldn't work yet anyway
                return ""
        where = pin_place()
        if where:
            show_pin()
        return where

    def form(self):
        try:
            n = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return None
        if n < 0 or n > MAX_BODY:
            return None
        if "application/x-www-form-urlencoded" not in self.headers.get("Content-Type", ""):
            return None
        return parse_qs(self.rfile.read(n).decode("utf-8", "replace"), keep_blank_values=True, max_num_fields=30)

    def do_HEAD(self):
        self.do_GET()

    def picker(self):
        return is_picker(self.headers.get("Host", ""))

    def do_GET(self):
        if not self.guard():
            return
        if self.picker():                        # the shared address: only the "pick one" page
            if self.path.split("?")[0] == "/help":
                return self.send(200, guide_page(None))
            if self.path.split("?")[0] != "/":
                return self.send(303, "", {"Location": "/"})
            li = self.connection.getsockname()[0].split("%")[0]
            return self.send(200, picker_page(li[7:] if li.startswith("::ffff:") else li,
                                              live="live=1" in self.path.partition("?")[2]))
        if self.path.split("?")[0] not in ("/", "/settings", "/help", "/update-all"):
            return self.send(404, page("Not found", "<h1>Not found</h1><p><a href='/'>Settings</a></p>"))
        tok, s = self.session()
        path, _, q = self.path.partition("?")
        if not s:
            return self.send(200, login_page(nxt="update-all" if path == "/update-all" else "",
                                             where=self.offer_pin()))
        if path == "/help":
            return self.send(200, guide_page(s["csrf"]))
        if path == "/update-all":
            return self.send(200, update_all_page(s["csrf"]))
        if path == "/settings":
            return self.send(200, settings_page(s["csrf"], saved=q == "saved=1", checking=q == "checking=1",
                                                alert=q[6:] if q in ("alert=ok", "alert=fail") else ""))
        self.send(200, status_page(s["csrf"], rotated=q == "rotated=1", seen=q == "seen=1", live=q == "live=1",
                                   updating=q == "updating=1"))

    def do_POST(self):
        if not self.guard():
            return
        if self.picker():                        # no logging in or saving at the shared address...
            f = self.form() if self.path == "/check" else None    # ...just the one update button
            t = ((f or {}).get("t") or [""])[0].encode()
            if f and any(hmac.compare_digest(t, check_token(k).encode()) for k in (0, 1)):
                check_all()
            return self.send(303, "", {"Location": "/"})
        path = self.path
        f = self.form()
        if f is None:
            return self.send(400, "Bad request", ctype="text/plain; charset=utf-8")
        if path == "/login":
            now = time.time()
            with lock:
                if fails["until"] > now:
                    wait = int(fails["until"] - now) // 60 + 1
                    return self.send(429, login_page(f"Too many wrong PINs. Try again in {wait} minute(s)."))
            pin = (f.get("pin") or [""])[0].strip()
            if hmac.compare_digest(pin.encode(), get_pin().encode()):
                tok, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
                with lock:
                    fails.update(n=0, until=0.0)
                    for k in [k for k, v in sessions.items() if v["exp"] < now]:
                        sessions.pop(k)
                    remember = (f.get("remember") or [""])[0] == "yes"
                    life = REMEMBER_DAYS * 86400 if remember else SESSION_HOURS * 3600
                    sessions[skey(tok)] = {"exp": now + life, "csrf": csrf, "keep": remember}
                    save_sessions()
                show_pin(False)                  # they're in: take it off the screen
                ask_for_update_check(force=True)
                return self.send(303, "", {"Location": "/update-all" if (f.get("next") or [""])[0] == "update-all" else "/",
                    "Set-Cookie": f"lotto={tok}; HttpOnly; SameSite=Strict; Path=/" + (f"; Max-Age={life}" if remember else "")})
            with lock:
                fails["n"] += 1
                if fails["n"] >= 5:
                    fails.update(n=0, until=now + 600)
            time.sleep(1)
            return self.send(401, login_page("That PIN isn't right.", where=self.offer_pin()))
        tok, s = self.session()
        if not s:
            return self.send(303, "", {"Location": "/"})
        if not hmac.compare_digest(((f.get("csrf") or [""])[0]).encode(), s["csrf"].encode()):
            return self.send(403, "Form expired - go back and reload the page.", ctype="text/plain; charset=utf-8")
        if path == "/logout":
            with lock:
                sessions.pop(skey(tok), None)
                save_sessions()
            return self.send(303, "", {"Location": "/", "Set-Cookie": "lotto=; Max-Age=0; Path=/; HttpOnly; SameSite=Strict"})
        if path == "/rotate":
            c = load_cfg()
            c["display"]["rotate"] = "no" if c["display"].get("rotate", "no").lower() in ("yes", "true", "1") else "yes"
            save_cfg(c)
            return self.send(303, "", {"Location": "/?rotated=1"})
        if path == "/seen":                      # "I've checked my wallet": the win screen can go
            c = load_cfg()
            if not c.has_section("win"):
                c.add_section("win")
            c["win"]["seen"] = str(wins(read_stats(c) or {}))
            save_cfg(c)
            return self.send(303, "", {"Location": "/?seen=1"})
        if path == "/update-all":                # this one updates, and asks the others to
            os.makedirs(WEB_DIR, exist_ok=True)
            with open(os.path.join(WEB_DIR, "update-now"), "w") as fh:
                fh.write(str(int(time.time())))
            if herd_on():
                herd.ask_update(load_cfg().get("display", "name", fallback="Dockie"))
            return self.send(303, "", {"Location": "/?updating=1"})
        if path == "/alert-test":
            c = load_cfg()
            okay = send_alert(alert_topic(c), f"{c.get('display', 'name', fallback='Dockie')} says hello",
                              "Test alert - this is what a win would look like.", tags="wave", priority="3")
            return self.send(303, "", {"Location": "/settings?alert=" + ("ok" if okay else "fail")})
        if path == "/update":
            os.makedirs(WEB_DIR, exist_ok=True)
            with open(os.path.join(WEB_DIR, "update-now"), "w") as fh:    # the updater service is watching for this
                fh.write(str(int(time.time())))
            back = (f.get("back") or [""])[0]
            return self.send(303, "", {"Location": "/" if back == "status" else "/settings?checking=1"})
        if path == "/save":
            clean, errors = validate(f)
            if errors:
                return self.send(400, settings_page(s["csrf"], errors=errors,
                                      form={k: (v[0] if v else "") for k, v in f.items() if k != "new_pin"}))
            c = load_cfg()
            c["miner"].update(address=clean["address"], pools=clean["pools"], worker=clean["worker"],
                              threads=clean["threads"], temp_limit=clean["temp_limit"])
            if not clean["fast"]:
                c["miner"]["engine"] = "python"
            elif not fast_on(c):
                c.remove_option("miner", "engine")
            c["display"].update(name=clean["name"], model=clean["model"], rotate=clean["rotate"],
                                extra_screens=clean["extra"])
            c.remove_option("display", "seconds_per_screen")
            if not c.has_section("update"):
                c.add_section("update")
            c["update"]["auto"] = clean["auto_update"]
            if not c.has_section("herd"):
                c.add_section("herd")
            c["herd"]["enabled"] = clean["herd"]
            c["herd"]["shared"] = clean["shared"]
            was = alert_state(c)
            want = {"topic": clean["topic"] or alert_topic(c, make=True), "on": clean["alert"] == "yes"}
            c.remove_section("alert")
            save_cfg(c)
            start_herd()
            if (was["topic"], was["on"]) != (want["topic"], want["on"]) or (want["on"] and not was["at"]):
                alert_set(want["topic"], want["on"])
            herd.tell_alert()
            if clean["new_pin"]:
                set_pin(clean["new_pin"])
                with lock:                       # new PIN logs everyone else out
                    for k in [k for k in sessions if k != skey(tok)]:
                        sessions.pop(k)
                    save_sessions()
            return self.send(303, "", {"Location": "/settings?saved=1"})
        self.send(404, "Not found", ctype="text/plain; charset=utf-8")


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    address_family = socket.AF_INET6
    request_queue_size = 16

    def server_bind(self):
        try:
            self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
        except OSError:
            pass
        super().server_bind()


_herd_started = []


def update_requested():
    """Another Dockie on the home network pressed "Update all": fetch the official update now."""
    try:
        os.makedirs(WEB_DIR, exist_ok=True)
        with open(os.path.join(WEB_DIR, "update-now"), "w") as fh:
            fh.write(str(int(time.time())))
    except OSError:
        pass


PICO_STATE = "/run/btc-lotto-pico/pico.json"
PICO_TAG = ' <span class="tag">Pico display</span>'


def pico_state():
    """The Pico herd display plugged into this Dockie, if there is one right now (pico.py notes it
    every few seconds): {"kind": "v4", "fw": "2", "flip": False, "shown": <when its last picture went>}."""
    try:
        with open(PICO_STATE) as f:
            s = json.load(f)
        if not (s.get("on") and abs(time.time() - float(s.get("at", 0))) < 90):
            return None
        return {"kind": str(s.get("kind") or "")[:4].lower(), "fw": str(s.get("fw") or "")[:8],
                "flip": s.get("flip") is True, "shown": _n(s.get("shown"))}
    except (OSError, ValueError, TypeError, AttributeError):
        return None


def pico_on():
    return pico_state() is not None


def herd_stats(c):
    """What this Dockie tells the others: its stats, the temperature it eases off at, and whether a
    Pico herd display is plugged into it."""
    return dict(read_stats(c) or {}, temp_limit=temp_limit(c), pico=pico_state())


def start_herd():
    """Say hello to the other Dockies on this home network (once, and only if it's switched on)."""
    if _herd_started or not herd_on():
        return
    _herd_started.append(herd.start(lambda: herd_stats(load_cfg()),
                                    lambda: load_cfg().get("display", "name", fallback="Dockie"),
                                    WEB_DIR, VERSION, os.path.join(WEB_DIR, "herd.json"),
                                    get_shared=lambda: shared_name() if shared_on() else None,
                                    on_update=update_requested,
                                    get_alert=alert_to_share, on_alert=alert_heard,
                                    get_records=records_out, on_records=records_in))


def main():
    get_pin()
    load_sessions()
    start_herd()
    threading.Thread(target=alert_watch, daemon=True).start()
    try:
        srv = Server(("::", PORT), Handler)
    except OSError:
        Server.address_family = socket.AF_INET
        srv = Server(("0.0.0.0", PORT), Handler)
    print(f"btc-lotto settings page on port {PORT}", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
