#!/usr/bin/env python3
"""btc-lotto settings website (stdlib only).

Safety design:
  * Only answers devices on your home network (private / link-local / Tailscale addresses).
  * Only answers to its own names (blocks DNS-rebinding tricks from websites you visit), plus the
    shared address all Dockies take turns answering at, which only ever shows the "pick your
    Dockie" page: no login, no forms, nothing that changes anything.
  * Login with the PIN shown on the e-ink screen; 5 wrong tries = 10 minute lock.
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
from urllib.parse import parse_qs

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
    np = f.get("new_pin", "")
    if np and not (np.isdigit() and 6 <= len(np) <= 8):
        e.append("New PIN must be 6-8 digits.")
    out["new_pin"] = np
    return out, e


# ---------------- pages ----------------
CSS = """
:root{--bg:#f3efe8;--card:#fff;--ink:#1f1c17;--muted:#6d665a;--line:#e3dccf;--accent:#d9622b;--accent-ink:#fff;
--eink:#e8e6de;--eink-ink:#191919;--good:#2e7d32;--warn:#b26a00;--bad:#b3261e;--field:#fff;--field-line:#cfc6b5;
--okbg:#e6f3e7;--errbg:#fbe7e4}
@media(prefers-color-scheme:dark){:root{--bg:#14120e;--card:#1f1c16;--ink:#eee8dc;--muted:#a59d8e;
--line:#363026;--eink:#d9d6cc;--field:#17150f;--field-line:#4a4436;--okbg:#1d3320;--errbg:#3d1d18;--good:#7cc47f;--warn:#e0a24a;--bad:#f08a80}}
*{box-sizing:border-box}html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.45 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
main{max-width:640px;margin:0 auto;padding:12px 16px 40px}
a{color:var(--accent)}
.top{display:flex;align-items:center;gap:8px;margin:4px 0 14px}
.brand{font-weight:800;font-size:19px;margin-right:auto;display:flex;align-items:center;gap:8px}
.tabs{display:flex;gap:4px;background:var(--card);border:1px solid var(--line);border-radius:999px;padding:3px}
.tabs a{padding:6px 14px;border-radius:999px;text-decoration:none;color:var(--muted);font-weight:600;font-size:14px}
.tabs a.on{background:var(--ink);color:var(--bg)}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:16px;margin:0 0 14px}
.card h2{font-size:13px;letter-spacing:.06em;text-transform:uppercase;color:var(--muted);margin:0 0 10px}
.eink{background:var(--eink);color:var(--eink-ink);border-radius:10px;padding:14px 16px;border:6px solid #2a2a2a;
box-shadow:inset 0 0 0 1px rgba(0,0,0,.08)}
.eink .row1{display:flex;justify-content:space-between;font:700 13px ui-monospace,Menlo,Consolas,monospace;
border-bottom:1.5px solid #191919;padding-bottom:4px}
.eink .mid{display:flex;align-items:center;gap:12px;padding:10px 0 6px}
.eink .face{flex:none;width:clamp(110px,32vw,150px)}.eink .face svg{display:block;width:100%;height:auto;fill:#191919;color:#191919}.eink .face .w{fill:var(--eink)}
.eink .rate{font-weight:800;font-size:clamp(22px,6vw,30px);line-height:1.1}
.eink .small{font-size:13px}
.eink .say{font-weight:700;font-style:italic;font-size:14px;margin-top:8px;line-height:1.25}
.eink .right{min-width:0}.eink .mid{align-items:flex-start}
.eink .row2{display:flex;justify-content:space-between;gap:8px;font:11px ui-monospace,Menlo,Consolas,monospace;
border-top:1.5px solid #191919;padding-top:4px;white-space:nowrap;overflow:hidden}
.upd{border-radius:14px;padding:14px 16px;margin:0 0 14px;border:2px solid var(--accent);background:var(--card)}
.upd p{margin:6px 0 0;font-size:14px;color:var(--muted)}.upd button{margin-top:12px}
.upd .uh{display:flex;align-items:center;gap:8px}.pill{background:var(--accent);color:var(--accent-ink);font:800 11px system-ui,sans-serif;
letter-spacing:.06em;border-radius:999px;padding:3px 8px}
.upd.busy{border-color:var(--warn)}.upd.bad{border-color:var(--bad)}
table.herd{width:100%;border-collapse:collapse;font-size:15px}
table.herd th{text-align:left;font-size:12px;letter-spacing:.06em;text-transform:uppercase;color:var(--muted);font-weight:600;padding:0 0 4px}
table.herd td{padding:7px 0;border-top:1px solid var(--line)}
table.herd td+td,table.herd th+th{text-align:right}
table.herd tr.me td{font-weight:700}
.picks{display:flex;flex-direction:column;gap:8px}
a.pick{display:flex;align-items:center;gap:12px;padding:12px 14px;border:1px solid var(--line);border-radius:12px;color:inherit;text-decoration:none}
a.pick:hover{border-color:var(--muted)}
a.pick.off{opacity:.55}
a.pick small{display:block;font-size:12px;color:var(--muted);font-weight:400;margin-top:2px}
.pn{flex:1;font-weight:700;font-size:17px;min-width:0;overflow-wrap:anywhere}
.pn small{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.pr{white-space:nowrap}
.pr{text-align:right;font-weight:600}
.go{font-size:22px;color:var(--muted)}
.charts{display:grid;gap:16px}@media(min-width:560px){.charts{grid-template-columns:1fr 1fr}}
.chart .ch{display:flex;justify-content:space-between;align-items:baseline;font-size:14px;color:var(--muted)}
.chart .ch b{color:var(--ink);font-size:17px}
.chart svg{display:block;width:100%;height:auto;margin-top:6px;overflow:visible}
.chart .ln{fill:none;stroke:var(--accent);stroke-width:2;vector-effect:non-scaling-stroke;stroke-linejoin:round;stroke-linecap:round}
.chart .area{fill:var(--accent);opacity:.12}.chart .base{stroke:var(--line);stroke-width:1;vector-effect:non-scaling-stroke}
.chart .end{fill:var(--accent);stroke:var(--card);stroke-width:2;vector-effect:non-scaling-stroke}
.chart .hit{fill:transparent}.chart .hit:hover{fill:var(--accent);opacity:.35}
.chart .ax{display:flex;justify-content:space-between;font-size:12px;color:var(--muted);margin-top:4px}
.dot{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:6px;vertical-align:1px}
.dot.good{background:var(--good)}.dot.warn{background:var(--warn)}.dot.bad{background:var(--bad)}
.status{margin:12px 2px 0;font-weight:600}
.tiles{display:grid;grid-template-columns:repeat(2,1fr);gap:10px;margin:0 0 14px}
.tile small{display:block;color:var(--muted);font-size:12px;margin-top:2px}
.sec{font-size:13px;letter-spacing:.06em;text-transform:uppercase;color:var(--muted);margin:18px 2px 8px}
.unit{font-size:14px;font-weight:600}
.win{display:flex;gap:14px;align-items:flex-start;background:var(--card);border:2px solid var(--line);border-radius:14px;padding:16px;margin:0 0 14px}
.win .tick{flex:none;width:56px;height:56px;border:3px solid var(--muted);border-radius:10px;display:flex;align-items:center;
justify-content:center;font-size:40px;line-height:1;color:var(--muted)}
.win .wq{color:var(--muted);font-weight:600;font-size:14px}.win .wa{font-size:26px;font-weight:800;line-height:1.2}
.win p{margin:6px 0 0;font-size:14px;color:var(--muted)}
.win.yes{background:#1f7a33;border-color:#1f7a33;color:#fff}.win.yes .tick{background:#fff;color:#1f7a33;border-color:#fff}
.win.yes .wq,.win.yes p{color:#e6f6e9}.win button.seen{background:#fff;color:#1f7a33;margin-top:12px}.win.yes a{color:#fff;font-weight:700}
@media(min-width:600px){.tiles{grid-template-columns:repeat(4,1fr)}}
.tile{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:12px}
.tile span{display:block;color:var(--muted);font-size:13px}.tile b{font-size:20px;display:block;overflow-wrap:anywhere}
.kv{display:grid;grid-template-columns:auto 1fr;gap:8px 14px}.kv dt{color:var(--muted)}.kv dd{margin:0;text-align:right;font-weight:600}
.big{font-size:26px;font-weight:800;margin:2px 0 8px}
.addr{font:14px ui-monospace,Menlo,Consolas,monospace;overflow-wrap:anywhere;background:var(--bg);border-radius:8px;padding:8px 10px}
.muted{color:var(--muted);font-size:14px}
label{display:block;font-weight:600;margin:14px 0 5px}
.hint{color:var(--muted);font-size:13px;margin:5px 0 0}
input,select{width:100%;padding:11px 12px;border:1px solid var(--field-line);border-radius:10px;font:inherit;background:var(--field);color:var(--ink)}
input:focus,select:focus{outline:2px solid var(--accent);outline-offset:1px}
.check{display:flex;align-items:center;gap:10px;font-weight:600;margin-top:14px}.check input{width:22px;height:22px;accent-color:var(--accent)}
.row{display:grid;grid-template-columns:1fr 1fr;gap:12px}
button,.btn{display:block;width:100%;margin-top:16px;padding:13px;border:0;border-radius:10px;background:var(--accent);
color:var(--accent-ink);font:700 16px system-ui,sans-serif;cursor:pointer;text-align:center;text-decoration:none}
.btn.alt,button.alt{background:transparent;color:var(--ink);border:1px solid var(--field-line)}
.save{position:sticky;bottom:0;padding:10px 0 4px;background:linear-gradient(transparent,var(--bg) 30%)}
.err,.ok{border-radius:10px;padding:11px 13px;margin:0 0 14px;font-weight:600}
.err{background:var(--errbg);color:var(--bad)}.ok{background:var(--okbg);color:var(--good)}
.cta{border:2px dashed var(--accent)}
details summary{cursor:pointer;font-weight:700}
footer{color:var(--muted);font-size:13px;text-align:center;margin-top:18px}
footer form{display:inline}footer button{display:inline;width:auto;margin:0;padding:0;background:none;color:var(--accent);
font:inherit;text-decoration:underline}
"""


def page(title, body, refresh=None):
    meta = f'<meta http-equiv="refresh" content="{int(refresh)}">' if refresh else ""
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">{meta}<meta name="color-scheme" content="light dark">
<title>{html.escape(title)}</title><style>{CSS}</style></head><body><main>{body}</main></body></html>"""


def top(name, tab):
    n = html.escape(name)
    if tab is None:
        return f'<div class="top"><div class="brand">{n}</div></div>'
    on = lambda t: ' class="on"' if t == tab else ""
    return (f'<div class="top"><div class="brand">{n}</div><nav class="tabs">'
            f'<a href="/"{on("status")}>Status</a><a href="/settings"{on("settings")}>Settings</a></nav></div>')


def footer(csrf):
    return (f'<footer>Dockie v{html.escape(VERSION)} · only reachable on your home network · <form method="post" action="/logout">'
            f'<input type="hidden" name="csrf" value="{csrf}"><button>Log out</button></form></footer>')


def login_page(msg=""):
    c = load_cfg()
    name = c.get("display", "name", fallback="Dockie")
    n = html.escape(name)
    body = f"""{top(name, None)}
<div class="eink"><div class="row1"><span>{n}&gt;</span><span>locked</span></div>
<div class="mid"><div class="face">{svg_eyes("happy")}</div><div><div class="rate">Hello!</div>
<div class="small">Type the PIN to come in.</div></div></div></div>
<div class="card" style="margin-top:14px">
{f'<div class="err">{html.escape(msg)}</div>' if msg else ''}
<form method="post" action="/login"><label for="pin">PIN</label>
<input id="pin" name="pin" inputmode="numeric" pattern="[0-9]*" autocomplete="one-time-code" maxlength="8" autofocus required>
<p class="hint">It was on {n}'s screen when you first set it up. Forgotten it? On the Pi run:
<code>sudo cat /var/lib/btc-lotto-web/pin</code></p>
<label class="check"><input type="checkbox" name="remember" value="yes" checked>Remember me on this device</label>
<p class="hint">Stays logged in for a year, even when {n} restarts or updates. Untick it on a shared computer.</p>
<button>Unlock</button></form></div>"""
    return page("Log in", body)


try:
    VERSION = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "VERSION")).read().strip()[:8]
except OSError:
    VERSION = "?"
UPDATE_STATUS = os.environ.get("BTC_LOTTO_UPDATE_STATUS", "/var/lib/btc-lotto-update/status.json")


def link_for(p):
    """Where to send someone who clicks another Dockie: its own name if it told us, else its address."""
    if p.get("host"):
        return f"http://{p['host']}.local/"
    return f"http://{p['ip']}/"


def picker_page(local_ip):
    c = load_cfg()
    st = read_stats(c) or {}
    sh = shared_name(c)
    mh = herd.my_host()
    mine = {"name": c.get("display", "name", fallback="Dockie"), "host": mh, "ip": local_ip, "v": VERSION,
            "rate": st.get("hashrate", 0), "total": st.get("lifetime_hashes", 0), "asleep": False}
    others = herd.peers() if herd_on(c) else []
    every = sorted([mine] + others, key=lambda p: (p["asleep"], p["name"].lower()))
    awake = [p for p in every if not p["asleep"]]
    rows = "".join(
        f'<a class="pick{" off" if p["asleep"] else ""}" href="{html.escape(link_for(p), quote=True)}">'
        f'<span class="pn">{html.escape(p["name"])}<small>{html.escape((p["host"] + ".local") if p.get("host") else p["ip"])}</small></span>'
        f'<span class="pr">{"asleep" if p["asleep"] else html.escape(short(p["rate"], "H/s"))}'
        f'<small>{"" if p["asleep"] else html.escape(words(p["total"], True)) + " guesses · "}v{html.escape(p["v"])}</small></span>'
        f'<span class="go">›</span></a>' for p in every)
    together = (f'<p class="muted" style="margin:14px 2px 0">{len(awake)} awake, guessing '
                f'{html.escape(short(sum(_n(p["rate"]) for p in awake), "H/s"))} between them.</p>') if len(awake) > 1 else ""
    body = f"""<div class="top"><div class="brand">Your Dockies</div></div>
<div class="card"><h2>Pick one</h2>
<div class="picks">{rows}</div>{together}
<p class="hint">You're at <b>{html.escape(sh)}.local</b>, the address all your Dockies share - whichever
one is switched on answers it. Each Dockie still has its own PIN; tick "Remember me" and you'll
only type it once per phone or computer.</p></div>
<footer>Dockie v{html.escape(VERSION)} · only reachable on your home network</footer>"""
    return page("Your Dockies", body, refresh=30)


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
    """A small 24-hour line chart as inline SVG (no scripts). points: [(time, value)]."""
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
    dots = "".join(f'<circle cx="{X(t)}" cy="{Y(v)}" r="6" class="hit"><title>'
                   f'{time.strftime("%H:%M", time.localtime(t))}: {html.escape(fmt(v))}</title></circle>' for t, v in pts)
    lt, lv = pts[-1]
    return (f'<div class="chart"><div class="ch"><span>{label}</span><b>{html.escape(fmt(lv))}</b></div>'
            f'<svg viewBox="0 0 {W_} {H_}" role="img" aria-label="{label}, last 24 hours, '
            f'from {html.escape(fmt(min(vals)))} to {html.escape(fmt(max(vals)))}">'
            f'<line x1="0" y1="{H_ - 0.5}" x2="{W_}" y2="{H_ - 0.5}" class="base"/>'
            f'<polygon points="{area}" class="area"/><polyline points="{line}" class="ln"/>'
            f'<circle cx="{X(lt)}" cy="{Y(lv)}" r="4" class="end"/>{dots}</svg>'
            f'<div class="ax"><span>24 h ago</span><span>{unit_note}</span><span>now</span></div></div>')


def status_page(csrf, rotated=False, seen=False):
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
    n = html.escape(name)
    a = html.escape(addr)
    msgs = '<div class="ok">Flipped! The screen redraws in a few seconds.</div>' if rotated else ""
    if seen:
        msgs += f'<div class="ok">{n} is back to its normal screen. The win stays recorded on this page.</div>'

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
              + f"  {st.get('active_threads', 0)}/{st.get('threads', 0)} cores")
    eink = f"""<div class="eink"><div class="row1"><span>{n}&gt;{f"  day {age}" if age else ""}</span><span>{"●" if st.get("connected") else "○"} {time.strftime("%H:%M")}</span></div>
<div class="mid"><div class="face">{svg_eyes(md, (0, 0, -1, 0, 0, 1)[tick % 6])}</div>
<div class="right"><div class="rate">{short(st.get("hashrate", 0), "H/s")}</div>
<div class="small">{words(st.get("hashrate", 0), True)} guesses/sec</div>
<div class="small">total <b>{words(st.get("lifetime_hashes", 0), True)}</b></div>
<div class="say">{html.escape(saying(st, tick // 6))}</div></div></div>
<div class="row2"><span>{html.escape(bottom)}</span><span>{html.escape(pool)}  v{html.escape(VERSION)}</span></div></div>
<p class="status"><span class="dot {dot}"></span>{html.escape(state)} · <span class="muted">{html.escape(MOOD_WORDS[md])}</span>
{'<br><span class="muted">No screen fitted - this is what it would be showing.</span>' if c.get("display", "model", fallback="") == "none" else ""}</p>"""

    # ---- stats ----
    hist = st.get("history") or []
    rates = [h[1] for h in hist if h[1]]
    avg = sum(rates) / len(rates) if rates else None
    shares = int(st.get("lifetime_shares", 0) or 0)
    best = st.get("best_difficulty") or 0
    tiles = [("Speed now", short(st.get("hashrate", 0), "H/s"), f"{words(st.get('hashrate', 0))} guesses a second"),
             ("24-hour average", short(avg, "H/s") if avg else "-", "steady is good" if avg else "fills in over the day"),
             ("Guesses made", words(st.get("lifetime_hashes", 0)), "every guess is a lottery ticket"),
             ("Closest guess", words(best) if best else "-", f"beaten {st.get('bests_count', 0)} times"),
             ("Practice guesses", f"{shares:,}", "accepted by the pool"),
             ("Time mining", long_duration(st.get("lifetime_uptime", 0)), f"{age} day{'s' if age != 1 else ''} old" if age else ""),
             ("Temperature", f"{temp:.0f} °C" if temp else "-", "easing off to cool down" if temp and st.get("active_threads", 0) < st.get("threads", 0) else "fine" if temp else ""),
             ("Since restart", long_duration(st.get("uptime", 0)) if st.get("time") else "-", f"using {st.get('active_threads', 0)} of {st.get('threads', 0)} cores")]
    done_html = "".join(f'<div class="tile"><span>{k}</span><b>{html.escape(v)}</b>'
                        f'{f"<small>{html.escape(s_)}</small>" if s_ else ""}</div>' for k, v, s_ in tiles)
    charts = (chart([(h[0], h[1]) for h in hist], lambda v: short(v, "H/s"), "Speed", "hover a point for the time", floor=0)
              + chart([(h[0], h[2]) for h in hist], lambda v: f"{v:.0f} °C", "Temperature", "eases off if it gets too warm", floor=30, ceil=80))

    # ---- the herd: other Dockies on this home network ----
    hp = herd.peers() if herd_on(c) else []
    if hp:
        ht = herd.totals(st)
        rows = "".join(
            f'<tr><td>{"💤 " if p["asleep"] else ""}<a href="{html.escape(link_for(p), quote=True)}">{html.escape(p["name"])}</a></td>'
            f'<td>{html.escape(short(p["rate"], "H/s") if not p["asleep"] else "asleep")}</td>'
            f'<td>{html.escape(words(p["total"], True))}</td><td>v{html.escape(p["v"])}</td></tr>' for p in hp)
        ho = odds(dict(st, hashrate=ht["rate"]))
        herd_html = f"""<div class="card"><h2>The herd - {ht["count"]} Dockies</h2>
<div class="tiles" style="margin-bottom:12px">
<div class="tile"><span>Together</span><b>{html.escape(short(ht["rate"], "H/s"))}</b><small>{html.escape(words(ht["rate"]))} guesses a second</small></div>
<div class="tile"><span>Guesses between them</span><b>{html.escape(words(ht["total"]))}</b><small>since they were first switched on</small></div>
<div class="tile"><span>Chance together</span><b>{html.escape("1 in " + words(1 / ho[0]) if ho else "-")}</b><small>of a win today</small></div></div>
<table class="herd"><tr><th>Dockie</th><th>Speed</th><th>Guesses</th><th></th></tr>
<tr class="me"><td>{n} (this one)</td><td>{html.escape(short(st.get("hashrate", 0), "H/s"))}</td>
<td>{html.escape(words(st.get("lifetime_hashes", 0), True))}</td><td>v{html.escape(VERSION)}</td></tr>
{rows}</table>
<p class="hint">Found by themselves on your home network. Click a name to open that one's page,
or open <b>{html.escape(shared_name(c))}.local</b> on any phone or computer to pick from all of them.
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
               ("Born", time.strftime("%d %b %Y", time.localtime(born)) if born else "-")]
    machine_html = "".join(f"<dt>{k}</dt><dd>{html.escape(v)}</dd>" for k, v in machine)

    headless = c.get("display", "model", fallback="epd2in13_V4") == "none"
    screen_card = "" if headless else f"""<div class="card"><h2>Screen</h2>
<form method="post" action="/rotate"><input type="hidden" name="csrf" value="{csrf}">
<p class="muted" style="margin:0">Picture upside down in the case? Flip it.</p>
<button class="alt">&#8634; Rotate the screen 180&deg;</button></form></div>"""
    auto = c.get("update", "auto", fallback="yes").strip().lower() in ("yes", "true", "1", "on")
    ask_for_update_check()
    body = f"""{top(name, "status")}{update_banner(csrf, name, auto)}{msgs}{win}{eink}
<h2 class="sec">Stats</h2><div class="tiles">{done_html}</div>
<div class="card"><h2>Last 24 hours</h2><div class="charts">{charts}</div></div>
{herd_html}
{odds_html}{closest}{payout}
<div class="card"><h2>Machine</h2><dl class="kv">{machine_html}</dl>
<p class="hint">"Practice guesses" are easier guesses sent to the pool to prove {n} is really working. They don't win anything.</p></div>
{screen_card}
<p class="muted" style="text-align:center">This page updates itself every 15 seconds.</p>
{footer(csrf)}"""
    # while an update check or install is running, refresh sooner so the answer shows up quickly
    return page(f"{name} - status", body, refresh=5 if update_state()[0] in ("checking", "installing") else 15)


def settings_page(csrf, errors=(), saved=False, form=None, rotated=False, checking=False):
    c = load_cfg()
    ustate, uinfo = update_state()
    m, dsp = c["miner"], c["display"]
    pools = [p.strip() for p in m.get("pools", "public-pool.io:21496, solo.ckpool.org:3333").split(",") if p.strip()]
    v = form or {
        "name": dsp.get("name", "Dockie"), "address": m.get("address", ""), "pool1": pools[0] if pools else "",
        "pool2": pools[1] if len(pools) > 1 else "", "worker": m.get("worker", "lotto"), "threads": m.get("threads", "4"),
        "temp_limit": m.get("temp_limit", "75"), "model": dsp.get("model", "epd2in13_V4"),
        "rotate": dsp.get("rotate", "no"), "extra": dsp.get("extra_screens", "15"),
        "auto_update": c.get("update", "auto", fallback="yes"),
        "herd": c.get("herd", "enabled", fallback="yes"),
        "shared": c.get("herd", "shared", fallback="yes")}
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
    if checking:
        msgs += '<div class="ok">Checking for updates now. Refresh this page in a minute or two to see the result.</div>'
    name = dsp.get("name", "Dockie")
    body = f"""{top(name, "settings")}{msgs}
<form method="post" action="/save"><input type="hidden" name="csrf" value="{csrf}">
<div class="card"><h2>Where winnings go</h2>
<label for="address">Your Bitcoin receiving address</label>
<input id="address" name="address" value="{e('address')}" maxlength="90" autocomplete="off" autocapitalize="off" spellcheck="false" placeholder="bc1q...">
<p class="hint">From your wallet's <b>Receive</b> button (starts bc1). Never type your 12 secret words here or anywhere else.</p></div>

<div class="card"><h2>Personality</h2>
<label for="name">Name</label><input id="name" name="name" value="{e('name')}" maxlength="12" required>
<p class="hint">Up to 12 letters. Shown on the screen.</p></div>

<div class="card"><h2>Screen</h2>
<label for="extra">Show odds, network and log book screens</label><select id="extra" name="extra">{sel(EXTRAS, v.get("extra"))}</select>
<p class="hint">The rest of the time it shows the home screen (eyes, speed, total), updating every 5 seconds.</p>
<label class="check"><input type="checkbox" name="rotate" value="yes"{" checked" if v.get("rotate") == "yes" else ""}>Turn the picture upside down</label>
<label for="model">Screen model</label><select id="model" name="model">{sel(MODELS, v.get("model"))}</select></div>

<div class="card"><h2>Mining</h2>
<div class="row"><div><label for="threads">CPU cores</label><select id="threads" name="threads">{copts}</select></div>
<div><label for="temp_limit">Ease off at (°C)</label><input id="temp_limit" name="temp_limit" type="number" inputmode="numeric" min="55" max="85" value="{e('temp_limit')}"></div></div>
<details style="margin-top:14px"><summary>Pools (advanced)</summary>
<label for="pool1">Solo pool</label><input id="pool1" name="pool1" value="{e('pool1')}" maxlength="120" autocapitalize="off" spellcheck="false">
<label for="pool2">Backup pool (optional)</label><input id="pool2" name="pool2" value="{e('pool2')}" maxlength="120" autocapitalize="off" spellcheck="false">
<label for="worker">Worker name</label><input id="worker" name="worker" value="{e('worker')}" maxlength="20" autocapitalize="off">
<p class="hint">Changing anything in this card restarts the miner (takes a few seconds).</p></details></div>

<div class="card"><h2>More Dockies</h2>
<label class="check"><input type="checkbox" name="herd" value="yes"{" checked" if v.get("herd", "yes") == "yes" else ""}>Let my Dockies find each other</label>
<p class="hint">Dockies on this home network say hello to each other every few seconds, and this page
adds up their speed. Nothing leaves your home network, and one Dockie can't change another.
To add one: set up another Pi the same way and give it the same Bitcoin address.</p>
<label class="check"><input type="checkbox" name="shared" value="yes"{" checked" if v.get("shared", "yes") == "yes" else ""}>Answer at the shared address, http://{html.escape(shared_name(c))}.local</label>
<p class="hint">One address for all your Dockies: whichever is switched on answers it and lets you
pick. {shared_note(c)}</p></div>

<div class="card"><h2>Updates</h2>
<label class="check"><input type="checkbox" name="auto_update" value="yes"{" checked" if v.get("auto_update", "yes") == "yes" else ""}>Install updates automatically (overnight)</label>
{update_status(csrf)}</div>

<div class="card"><h2>Security</h2>
<label for="new_pin">New PIN (optional)</label><input id="new_pin" name="new_pin" inputmode="numeric" pattern="[0-9]*" maxlength="8" autocomplete="new-password" placeholder="leave empty to keep it">
<p class="hint">6-8 digits. Changing it logs out every other phone or computer.</p></div>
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
            if self.path.split("?")[0] != "/":
                return self.send(303, "", {"Location": "/"})
            li = self.connection.getsockname()[0].split("%")[0]
            return self.send(200, picker_page(li[7:] if li.startswith("::ffff:") else li))
        if self.path.split("?")[0] not in ("/", "/settings"):
            return self.send(404, page("Not found", "<h1>Not found</h1><p><a href='/'>Settings</a></p>"))
        tok, s = self.session()
        if not s:
            return self.send(200, login_page())
        path, _, q = self.path.partition("?")
        if path == "/settings":
            return self.send(200, settings_page(s["csrf"], saved=q == "saved=1", checking=q == "checking=1"))
        self.send(200, status_page(s["csrf"], rotated=q == "rotated=1", seen=q == "seen=1"))

    def do_POST(self):
        if not self.guard():
            return
        if self.picker():                        # no logging in or saving at the shared address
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
                ask_for_update_check(force=True)
                return self.send(303, "", {"Location": "/",
                    "Set-Cookie": f"lotto={tok}; HttpOnly; SameSite=Strict; Path=/" + (f"; Max-Age={life}" if remember else "")})
            with lock:
                fails["n"] += 1
                if fails["n"] >= 5:
                    fails.update(n=0, until=now + 600)
            time.sleep(1)
            return self.send(401, login_page("That PIN isn't right."))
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
            save_cfg(c)
            start_herd()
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


def start_herd():
    """Say hello to the other Dockies on this home network (once, and only if it's switched on)."""
    if _herd_started or not herd_on():
        return
    _herd_started.append(herd.start(lambda: read_stats(load_cfg()) or {},
                                    lambda: load_cfg().get("display", "name", fallback="Dockie"),
                                    WEB_DIR, VERSION, os.path.join(WEB_DIR, "herd.json"),
                                    get_shared=lambda: shared_name() if shared_on() else None))


def main():
    get_pin()
    load_sessions()
    start_herd()
    try:
        srv = Server(("::", PORT), Handler)
    except OSError:
        Server.address_family = socket.AF_INET
        srv = Server(("0.0.0.0", PORT), Handler)
    print(f"btc-lotto settings page on port {PORT}", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
