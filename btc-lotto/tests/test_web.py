"""Run: python3 tests/test_web.py   - starts the settings page on a spare port and attacks it."""
import configparser, http.client, json, os, re, shutil, socket, subprocess, sys, tempfile, time
from urllib.parse import urlencode
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import web

ok = 0
def check(cond, what):
    global ok
    if not cond:
        raise SystemExit("FAIL: " + what)
    ok += 1
    print("  ok -", what)

# --- unit checks: who may connect, which Host names are accepted ---
for ip, want in [("192.168.1.40", True), ("10.0.0.5", True), ("172.16.3.4", True), ("127.0.0.1", True),
                 ("::ffff:192.168.1.40", True), ("fe80::1%eth0", True), ("100.101.102.103", True),
                 ("8.8.8.8", False), ("::ffff:8.8.8.8", False), ("2a00:1450::1", False), ("garbage", False)]:
    check(web.client_allowed(ip) == want, f"client {ip} allowed={want}")
import ipaddress
home = [ipaddress.ip_network("2a0e:97c0:3e1:4400::/64"), ipaddress.ip_network("192.168.1.0/24")]
for ip, want in [("2a0e:97c0:3e1:4400:1c2b:3d4e:5f60:7a8b", True), ("2a0e:97c0:3e1:9999::5", False),
                 ("2001:4860:4860::8888", False), ("192.168.1.40", True), ("81.2.69.160", False)]:
    check(web.client_allowed(ip, home) == want, f"client {ip} on/off the home network: allowed={want}")
me = socket.gethostname()
for host, want in [(f"{me}.local", True), (f"{me}.local:8088", True), (me, True), ("192.168.1.10", True),
                   ("192.168.1.10:80", True), ("evil.com", False), (f"{me}.local.evil.com", False), ("", False)]:
    check(web.host_allowed(host, "192.168.1.10") == want, f"Host '{host}' accepted={want}")

# --- start the real server ---
d = tempfile.mkdtemp()
conf = os.path.join(d, "conf", "btc-lotto.ini"); os.makedirs(os.path.dirname(conf))
shutil.copy(os.path.join(HERE, "..", "btc-lotto.ini.example"), conf)
before = open(conf).read()
s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
env = dict(os.environ, BTC_LOTTO_CONF=conf, BTC_LOTTO_WEB_DIR=os.path.join(d, "web"), BTC_LOTTO_PORT=str(port))
srv = subprocess.Popen([sys.executable, os.path.join(HERE, "..", "web.py")], env=env, stderr=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
time.sleep(1.5)
PIN = open(os.path.join(d, "web", "pin")).read().strip()
check(re.fullmatch(r"\d{6}", PIN) is not None, "a 6-digit PIN was created")

def req(method, path, body=None, cookie=None, host=None, ctype="application/x-www-form-urlencoded"):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    h = {"Host": host or f"{me}.local:{port}"}
    if cookie: h["Cookie"] = cookie
    if body is not None:
        body = body if isinstance(body, (bytes, str)) else urlencode(body)
        h["Content-Type"] = ctype
    c.request(method, path, body=body, headers=h)
    r = c.getresponse(); data = r.read().decode(); c.close()
    return r, data

try:
    r, b = req("GET", "/")
    check(r.status == 200 and "PIN" in b and "Dockie" in b, "login page shows")
    check("default-src 'none'" in r.getheader("Content-Security-Policy", "") and r.getheader("X-Frame-Options") == "DENY", "security headers set")
    r, _ = req("GET", "/", host="evil.example.com")
    check(r.status == 421, "wrong Host name refused (DNS-rebinding protection)")
    r, b = req("GET", "/")
    check("lotto" not in (r.getheader("Set-Cookie") or ""), "no session without the PIN")
    r, _ = req("POST", "/save", {"name": "Hacked"})
    check(r.status == 303 and open(conf).read() == before, "saving without logging in does nothing")

    r, b = req("POST", "/login", {"pin": "000000" if PIN != "000000" else "111111"})
    check(r.status == 401 and "PIN isn" in b, "wrong PIN refused")
    r, _ = req("POST", "/login", {"pin": PIN})
    cookie = (r.getheader("Set-Cookie") or "").split(";")[0]
    sc = r.getheader("Set-Cookie") or ""
    check(r.status == 303 and cookie.startswith("lotto=") and "HttpOnly" in sc and "SameSite=Strict" in sc, "right PIN logs in with a safe cookie")
    r, b = req("GET", "/", cookie=cookie)
    csrf = re.search(r'name="csrf" value="([^"]+)"', b).group(1)
    check(r.status == 200 and "Rotate the screen" in b and 'http-equiv="refresh"' in b and "Add your Bitcoin address" in b,
          "status page shows when logged in (self-updating, asks for an address)")
    check("Found a Bitcoin block?" in b and "Not yet" in b and "YES!" not in b, "win box says 'Not yet'")
    r, b = req("GET", "/settings", cookie=cookie)
    check(r.status == 200 and "Bitcoin receiving address" in b and 'name="extra"' in b, "settings page shows when logged in")

    good = {"csrf": csrf, "name": "Dockie", "address": "bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq",
            "pool1": "public-pool.io:21496", "pool2": "solo.ckpool.org:3333", "worker": "lotto", "threads": "2",
            "temp_limit": "70", "model": "epd2in13_V4", "extra": "15", "new_pin": "", "auto_update": "yes", "fast": "yes"}
    r, _ = req("POST", "/save", dict(good, csrf="forged"), cookie=cookie)
    check(r.status == 403 and open(conf).read() == before, "forged form (bad CSRF token) refused")
    r, _ = req("POST", "/save", dict(good, csrf=""), cookie=cookie)
    check(r.status == 403, "form with no CSRF token refused")

    attacks = {
        "address": ["bc1qbad!", "hello", "bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq\n[miner]\naddress = 1Evil"],
        "name": ["<script>alert(1)</script>", "x" * 13, "Dock\n[paths]"],
        "pool1": ["evil.com:99999", "a b:1", "pool.io:21496\npools = evil:1", "http://x.com:80"],
        "worker": ["w;rm -rf /", ""], "threads": ["0", "99", "two"], "temp_limit": ["200", "-5"],
        "model": ["../../etc/passwd", "epd9in7"], "extra": ["1", "99999", "<b>"], "new_pin": ["12", "abcdef"],
    }
    for field, vals in attacks.items():
        for v in vals:
            r, b = req("POST", "/save", dict(good, **{field: v}), cookie=cookie)
            check(r.status == 400 and open(conf).read() == before and "<script>alert" not in b,
                  f"bad {field} {v[:30]!r} refused, file unchanged, nothing echoed raw")
    r, _ = req("POST", "/save", b"x" * 20000, cookie=cookie)
    check(r.status == 400, "oversized request refused")
    r, _ = req("POST", "/save", '{"name":"x"}', cookie=cookie, ctype="application/json")
    check(r.status == 400, "non-form request refused")

    r, _ = req("POST", "/save", dict(good, name="Satoshi_2", rotate="yes"), cookie=cookie)
    c = configparser.ConfigParser(); c.read(conf)
    check(r.status == 303 and c["display"]["name"] == "Satoshi_2" and c["miner"]["address"] == good["address"]
          and c["miner"]["threads"] == "2" and c["display"]["rotate"] == "yes"
          and c["miner"]["pools"] == "public-pool.io:21496, solo.ckpool.org:3333"
          and c["paths"]["stats_dir"] == "/run/btc-lotto" and c["display"]["extra_screens"] == "15"
          and not c.has_option("display", "seconds_per_screen"), "valid settings saved exactly (and other settings kept)")
    check(oct(os.stat(conf).st_mode & 0o777) == "0o644", "config file stays readable by the miner (644)")
    r, b = req("GET", "/settings?saved=1", cookie=cookie)
    check("Saved!" in b and 'value="Satoshi_2"' in b, "page confirms the save")
    r, b = req("GET", "/", cookie=cookie)
    check(good["address"] in b and "mempool.space/address/" + good["address"] in b and "Satoshi_2" in b,
          "status page shows the payout address with a balance-check link")
    r, _ = req("POST", "/save", dict(good, extra="off", rotate="yes", name="Satoshi_2"), cookie=cookie)
    c = configparser.ConfigParser(); c.read(conf)
    check(r.status == 303 and c["display"]["extra_screens"] == "off", "extra screens can be turned off")

    r, b = req("GET", "/settings", cookie=cookie)
    check('name="auto_update" value="yes" checked' in b and "Check for updates" in b, "updates card shows (auto on by default)")
    r, _ = req("POST", "/update", {"csrf": "forged"}, cookie=cookie)
    check(r.status == 403 and not os.path.exists(os.path.join(d, "web", "update-now")), "update button needs a valid CSRF token")
    r, _ = req("POST", "/update", {"csrf": csrf}, cookie=cookie)
    check(r.status == 303 and os.path.exists(os.path.join(d, "web", "update-now")), "update button asks the updater to check now")
    r, b = req("GET", "/settings?checking=1", cookie=cookie)
    check("Checking for updates now" in b, "page confirms the check")
    nf = {k: v for k, v in dict(good, name="Satoshi_2", rotate="yes").items() if k != "auto_update"}
    r, _ = req("POST", "/save", nf, cookie=cookie)
    c = configparser.ConfigParser(); c.read(conf)
    check(c["update"]["auto"] == "no", "unticking automatic updates is saved")
    r, _ = req("POST", "/save", dict(good, name="Satoshi_2", rotate="yes", auto_update="yes"), cookie=cookie)
    c = configparser.ConfigParser(); c.read(conf)
    check(c["update"]["auto"] == "yes", "ticking automatic updates is saved")
    r, _ = req("POST", "/rotate", {"csrf": csrf}, cookie=cookie)
    c = configparser.ConfigParser(); c.read(conf)
    check(r.status == 303 and c["display"]["rotate"] == "no" and c["miner"]["address"] == good["address"], "rotate button flips the screen (and keeps other settings)")
    r, _ = req("POST", "/rotate", {"csrf": "forged"}, cookie=cookie)
    c = configparser.ConfigParser(); c.read(conf)
    check(r.status == 403 and c["display"]["rotate"] == "no", "rotate needs a valid CSRF token")
    r, b = req("GET", "/?rotated=1", cookie=cookie)
    check("Flipped!" in b and "Rotate the screen" in b, "page shows the rotate button and confirmation")
    def engine():
        c = configparser.ConfigParser(); c.read(conf)
        return c["miner"].get("engine")
    check(engine() is None, "saving other settings leaves faster guessing as it was: on")
    req("POST", "/save", dict(good, fast=""), cookie=cookie)
    check(engine() == "python", "faster guessing can be switched off")
    req("POST", "/save", good, cookie=cookie)
    check(engine() is None, "...and on again")
    t = open(conf).read(); open(conf, "w").write(t.replace("[miner]", "[miner]\nengine = fast", 1))
    req("POST", "/save", good, cookie=cookie)
    check(engine() == "fast", "one that was switched on in v2.16 isn't disturbed (that would restart its miner)")
    open(conf, "w").write(t)
    r, _ = req("POST", "/save", dict(good, new_pin="24681357"), cookie=cookie)
    check(open(os.path.join(d, "web", "pin")).read() == "24681357", "PIN can be changed")
    r, _ = req("POST", "/login", {"pin": PIN})
    check(r.status == 401, "old PIN no longer works")
    for i in range(5):
        req("POST", "/login", {"pin": "99999999"})
    r, b = req("POST", "/login", {"pin": "24681357"})
    check(r.status == 429 and "Too many" in b, "5 wrong PINs lock the login (even the right PIN waits)")

    r, _ = req("POST", "/logout", {"csrf": csrf}, cookie=cookie)
    r, b = req("GET", "/", cookie=cookie)
    check("Unlock" in b, "log out ends the session")
    r, _ = req("GET", "/../../etc/passwd")
    check(r.status in (404, 400), "no file paths served")

    # the shared address: anyone at home can see the "pick one" page, but nothing else happens there
    r, b = req("GET", "/", host="btc-lotto.local")
    check(r.status == 200 and "Your Dockies" in b and "Pick one" in b and 'name="pin"' not in b
          and b.count("<form") == b.count('action="/check"') == 1 and not r.getheader("Set-Cookie"),
          "btc-lotto.local shows the picker: no PIN box, and one button only (check for updates)")
    un_ = os.path.join(d, "web", "update-now")
    if os.path.exists(un_): os.remove(un_)          # left by an earlier check in this file
    r2, _ = req("POST", "/check", urlencode({"t": "0" * 32}), host="btc-lotto.local")
    check(r2.status == 303 and not os.path.exists(un_), "pressing that button from another website (no valid token) does nothing")
    r2, _ = req("POST", "/save", urlencode({"t": re.search(r'name="t" value="([0-9a-f]{32})"', b).group(1), "name": "Hacked"}), host="btc-lotto.local")
    check(r2.status == 303 and not os.path.exists(un_) and "Hacked" not in open(conf).read(), "...and nothing else can be posted to the shared address")
    r2, _ = req("POST", "/check", urlencode({"t": re.search(r'name="t" value="([0-9a-f]{32})"', b).group(1)}), host="btc-lotto.local")
    check(r2.status == 303 and os.path.exists(un_), "the real button starts the update check without a PIN")
    os.remove(un_)
    check(f'href="http://{me.lower()}.local/"' in b or 'href="http://127.0.0.1/"' in b, "...with a link to this Dockie's own page")
    check(r.getheader("Content-Security-Policy") and "default-src 'none'" in r.getheader("Content-Security-Policy"),
          "...with the same strict security headers")
    r, b = req("GET", "/", host="BTC-LOTTO.local.:80")
    check(r.status == 200 and "Pick one" in b, "...however the address is typed")
    r, _ = req("GET", "/settings", host="btc-lotto.local", cookie=cookie)
    check(r.status == 303 and r.getheader("Location") == "/", "settings can't be opened at the shared address")
    r, _ = req("POST", "/login", {"pin": "24681357"}, host="btc-lotto.local")
    check(r.status == 303 and not r.getheader("Set-Cookie"), "no logging in at the shared address (so no PIN guessing there either)")
    r, _ = req("GET", "/", host="btc-lotto.local.evil.com")
    check(r.status == 421, "look-alike names are still refused")
finally:
    srv.terminate()

# --- "Remember me": survives a restart of the web page; without it, it doesn't ---
def start():
    p_ = subprocess.Popen([sys.executable, os.path.join(HERE, "..", "web.py")], env=env, stderr=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
    time.sleep(1.5); return p_
srv.wait(); srv = start()
try:
    PIN = open(os.path.join(d, "web", "pin")).read().strip()
    r, b = req("GET", "/")
    check('name="remember" value="yes" checked' in b, "login page has a 'Remember me' box, ticked")
    r, _ = req("POST", "/login", {"pin": PIN, "remember": "yes"})
    keep = (r.getheader("Set-Cookie") or "").split(";")[0]
    check("Max-Age=31536000" in (r.getheader("Set-Cookie") or ""), "'Remember me' cookie lasts a year")
    r, _ = req("POST", "/login", {"pin": PIN})
    brief = (r.getheader("Set-Cookie") or "").split(";")[0]
    check("Max-Age" not in (r.getheader("Set-Cookie") or ""), "without it, the cookie ends when the browser closes")
    sf = os.path.join(d, "web", "sessions.json")
    check(os.stat(sf).st_mode & 0o777 == 0o600 and keep.split("=", 1)[1] not in open(sf).read() and len(json.load(open(sf))) == 1,
          "remembered logins are stored privately, as fingerprints only")
finally:
    srv.terminate(); srv.wait()
srv = start()
try:
    r, b = req("GET", "/", cookie=keep)
    check("Rotate the screen" in b, "'Remember me' login still works after Dockie restarts")
    r, b = req("GET", "/", cookie=brief)
    check("Unlock" in b, "a login without it is forgotten on restart")
    csrf = re.search(r'name="csrf" value="([^"]+)"', req("GET", "/", cookie=keep)[1]).group(1)
    req("POST", "/logout", {"csrf": csrf}, cookie=keep)
    check(json.load(open(sf)) == {}, "logging out forgets the remembered login")
finally:
    srv.terminate()
# the win box turns green when a block is found
web.CONF = conf
web.read_stats = lambda c: {"connected": True, "time": time.time(), "block_found": True, "block_when": time.time(),
                            "hashrate": 1.2e6, "lifetime_hashes": 3.2e11}
page_html = web.status_page("x")
check('class="win yes"' in page_html and "WON!" in page_html and "Not yet" not in page_html, "win box turns green and says YES")
check("I've checked my wallet" in page_html and 'action="/seen"' in page_html, "a win asks the owner to check their wallet")
cfg_ = web.load_cfg(); cfg_.add_section("win") if not cfg_.has_section("win") else None; cfg_["win"]["seen"] = "1"; web.save_cfg(cfg_)
page_html = web.status_page("x", seen=True)
check("WON!" in page_html and "I've checked my wallet" not in page_html and "back to its normal screen" in page_html,
      "after 'I've checked', the win stays on the page but the button goes")
cfg_["win"]["seen"] = "0"; web.save_cfg(cfg_)
check("320 billion" in page_html and "1.2 million guesses a second" in page_html, "stats in plain English")

# update banner + login check + 24-hour charts
ud = tempfile.mkdtemp()
web.UPDATE_STATUS = os.path.join(ud, "status.json"); web.WEB_DIR = ud
def ustatus(**k): json.dump(k, open(web.UPDATE_STATUS, "w"))
ustatus(checked=time.time(), latest="f" * 40, latest_version=web.VERSION)
check("Update available" not in web.status_page("x"), "no update banner when up to date")
ustatus(checked=time.time(), latest="f" * 40, latest_version="99.0", latest_msg="Dockie-Miner v99.0: shiny new eyes")
p_ = web.status_page("x")
check("Update available: v99.0" in p_ and "Install now" in p_ and "Shiny new eyes" in p_ and 'name="back" value="status"' in p_,
      "banner says an update is available, with an Install now button")
check("v99.0 is available" in web.settings_page("x"), "settings page says which version is available")
ustatus(checked=time.time(), latest="f" * 40, latest_version="99.0", result="Installing update fffffff...")
check("Updating" in web.status_page("x"), "banner says it's installing")
ustatus(checked=time.time() - 7200, latest_version=web.VERSION)
web.status_page("x")
check(os.path.exists(os.path.join(ud, "check-now")), "opening the page asks for a fresh look when the last one is old")
os.remove(os.path.join(ud, "check-now")); ustatus(checked=time.time(), latest_version=web.VERSION)
web.status_page("x")
check(not os.path.exists(os.path.join(ud, "check-now")), "...but not when it looked recently")
web.ask_for_update_check(force=True)
check(os.path.exists(os.path.join(ud, "check-now")), "logging in always asks for a look")
p_ = web.status_page("x")
check("Looking for updates" in p_ and 'content="5;' in p_, "while it looks, the home page says so and refreshes in 5 seconds")
os.remove(os.path.join(ud, "check-now"))
now = time.time()
web.read_stats = lambda c: {"connected": True, "time": now, "hashrate": 1.2e6, "lifetime_hashes": 3.2e11, "temp": 60,
                            "history": [[now - 3600 * i, 1.2e6 + i * 1000, 55 + i % 5] for i in range(24, 0, -1)]}
# running with no screen at all
# faster guessing: on unless it's switched off
_rs = web.read_stats
check('name="fast" value="yes" checked' in web.settings_page("x"), "'Faster guessing' is a switch in settings, on to begin with")
cfg_ = web.load_cfg(); cfg_["miner"]["engine"] = "python"; web.save_cfg(cfg_)
check('name="fast" value="yes" checked' not in web.settings_page("x") and "Switched off" in web.fast_note(web.load_cfg()), "...and it says so when it's off")
_f = {"name": ["D"], "worker": ["w"], "threads": ["1"], "temp_limit": ["70"], "model": ["none"], "extra": ["15"], "pool1": ["a.com:1"]}
check(web.validate(dict(_f, fast=["yes"]))[0]["fast"] is True and web.validate(_f)[0]["fast"] is False
      and web.validate(dict(_f, fast=["fast\npools = evil:1"]))[0]["fast"] is False, "...which can only be on or off")
cfg_ = web.load_cfg(); cfg_["miner"]["engine"] = "fast"; web.save_cfg(cfg_)
for _st, _say in (({"engine": "fast", "engine_wanted": "fast", "engine_gain": 6.24}, "about 6.2 times faster"),
                  ({"engine": "python", "engine_wanted": "fast", "engine_gain": 1.0}, "guessing the normal way"),
                  ({"engine": "python", "engine_wanted": "python"}, "within about half a minute"), (None, "within about half a minute"),
                  ({"engine": "fast", "engine_wanted": "fast", "engine_gain": "<b>x"}, "about 0.0 times")):
    web.read_stats = lambda c, _st=_st: _st
    check(_say in web.fast_note(web.load_cfg()) and "<b>x" not in web.fast_note(web.load_cfg()), f"settings says how it's going: {_say}")
web.read_stats = _rs
check('name="fast" value="yes" checked' in web.settings_page("x"), "the switch stays on once it's on")
cfg_ = web.load_cfg(); cfg_.remove_option("miner", "engine"); web.save_cfg(cfg_)
cfg_ = web.load_cfg(); cfg_["display"]["model"] = "none"; web.save_cfg(cfg_)
p_ = web.status_page("x")
check("No screen fitted" in p_ and "Rotate the screen" not in p_, "with no screen, the page says so and drops the rotate button")
check('value="none"' in web.settings_page("x") and "No screen" in web.settings_page("x"), "'No screen' is an option in settings")
v_, e_ = web.validate({"name": ["Dockie"], "address": ["bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq"],
                       "pool1": ["public-pool.io:21496"], "worker": ["lotto"], "threads": ["2"],
                       "temp_limit": ["75"], "model": ["none"], "extra": ["15"]})
check(not e_ and v_["model"] == "none", "'No screen' saves without complaint")
cfg_["display"]["model"] = "epd2in13_V4"; web.save_cfg(cfg_)
check("Rotate the screen" in web.status_page("x"), "...and the rotate button comes back with a screen")

# the herd card
import herd
herd._peers.clear()
cfg_ = web.load_cfg()
if not cfg_.has_section("herd"): cfg_.add_section("herd")
cfg_["herd"]["enabled"] = "yes"; web.save_cfg(cfg_)
check("The herd" not in web.status_page("x"), "no herd card when this is the only Dockie")
herd.remember(herd.parse(json.dumps({"dockie": 1, "id": "b" * 16, "name": "Loft", "v": "1.7",
                                     "rate": 1e6, "total": 1e11}).encode(), "192.168.1.51"))
p_ = web.status_page("x")
check("The herd - 2 Dockies" in p_ and "Loft" in p_ and 'href="http://192.168.1.51/"' in p_,
      "another Dockie on the home network shows up, with a link to it")
check("2.2MH/s" in p_ or "2.23MH/s" in p_, "the herd's speeds are added up")
cfg_["herd"]["enabled"] = "no"; web.save_cfg(cfg_)
check("The herd" not in web.status_page("x"), "turning the herd off hides it")
cfg_["herd"]["enabled"] = "yes"; web.save_cfg(cfg_)
check('name="herd"' in web.settings_page("x"), "settings has a switch for it")

# which Dockie has a Pico herd display plugged in
import tempfile as _tf
_pd = _tf.mkdtemp(); web.PICO_STATE = os.path.join(_pd, "pico.json")
check(not web.pico_on() and "Pico display" not in web.status_page("x"), "no Pico badge when none is plugged in")
with open(web.PICO_STATE, "w") as _f:
    json.dump({"on": 1, "at": int(time.time()), "fw": "2", "kind": "v4", "flip": True, "shown": int(time.time()) - 130}, _f)
check(web.pico_on() and web.herd_stats(web.load_cfg())["pico"]["kind"] == "v4", "a plugged-in Pico is noticed and told to the herd")
p_ = web.status_page("x")
check(p_.count("Pico display") == 1 and "(this one) <span" in p_, "the herd list marks this Dockie as having the Pico")
_was_me = herd._me; herd._me = herd._me or "d" * 16
_pk = herd.parse(herd.hello_for(dict(web.herd_stats(web.load_cfg())), "Kitchen", "2.7"), "192.168.1.52")["pico"]
check(_pk["kind"] == "v4" and _pk["fw"] == "2" and _pk["flip"] is True and 120 < time.time() - _pk["shown"] < 140,
      "the hello packet carries it, and its details, to the other Dockies")
herd._me = _was_me
herd.remember(herd.parse(json.dumps({"dockie": 1, "id": "c" * 16, "name": "Shed", "v": "2.6", "pico": 1,
                                     "rate": 1e5, "total": 1e10}).encode(), "192.168.1.53"))
check(web.status_page("x").count("Pico display") == 2, "...and another Dockie's Pico shows on this one's list")
_pk = web.picker_page("192.168.1.60")
_cards = _pk.split('<div class="dev')[1:]
check(_pk.count('class="pico-on') == 2 and 'class="dev pico"' not in _pk and "pcb" not in _pk,
      "the shared dashboard draws each Pico under its own Dockie, not as a tile of its own")
check(all(("pico-on" in c) == ("Shed" in c.split("</div>")[0] or "(this one)" in c or "Answering here" in c) for c in _cards),
      "...inside the card of the Dockie it's plugged into")
check("2m ago · V4" in _pk and "Desk display" in _pk and "THE HERD" in _pk and "<script" not in _pk,
      "...saying when it last changed and which screen, no scripts")
check('class="ptg"' in _pk and "ppill" in _pk and "pmore" in _pk and "V4, mounted upside down" in _pk and "<dd>Shed</dd>" in _pk
      and "<dd>v2</dd>" in _pk and "BOOTSEL" in _pk, "the strip opens (no scripts) to the full screen and its details")
check(len(set(re.findall(r'id="(pk-[a-z0-9]*)"', _pk))) == _pk.count('class="ptg"'), "...each with its own switch")
check('class="pe flip"' not in _pk, "...drawn the right way up even when the real one is turned round")
for _sz in ("half", "strip"):
    web.PICO_SIZE = _sz
    check(f"pico-{_sz}" in web.picker_page("192.168.1.60"), f"the {_sz} size draws too")
web.PICO_SIZE = "strip"
check(herd.parse(json.dumps({"dockie": 1, "id": "e" * 16, "name": "Old", "v": "2.6", "pico": [1, 2]}).encode(),
                 "192.168.1.54")["pico"] is None, "a muddled Pico field from the network is ignored")
with open(web.PICO_STATE, "w") as _f: json.dump({"on": 1, "at": int(time.time()) - 600}, _f)
check(not web.pico_on(), "a Pico not heard of for a while is no longer shown")
with open(web.PICO_STATE, "w") as _f: _f.write("rubbish")
check(not web.pico_on(), "a broken state file is ignored")
herd._peers.clear()

# the shared address, in-process
check(web.host_allowed("btc-lotto.local", "192.168.1.10") and web.host_allowed("btc-lotto.local:80", "192.168.1.10"),
      "btc-lotto.local is accepted as a name")
check(web.is_picker("btc-lotto.local") == (herd.my_host() != "btc-lotto"), "the picker shows there, unless this Pi IS btc-lotto")
real_host = herd.my_host
herd.my_host = lambda: "btc-lotto"
check(not web.is_picker("btc-lotto.local"), "a Pi actually called btc-lotto shows its own normal page at its own name")
herd.my_host = real_host
herd.remember(herd.parse(json.dumps({"dockie": 1, "id": "c" * 16, "name": "Loft", "v": "1.8", "host": "btc-lotto-pi3",
                                     "rate": 2e6, "total": 4e11}).encode(), "192.168.1.52"))
herd.remember(herd.parse(json.dumps({"dockie": 1, "id": "e" * 16, "name": "Old", "v": "1.7",
                                     "rate": 1e5, "total": 1e9}).encode(), "192.168.1.53"))
pk = web.picker_page("192.168.1.60")
check('href="http://btc-lotto-pi3.local/"' in pk and 'href="http://192.168.1.53/"' in pk,
      "picker links by name when a Dockie gives one, by address for older ones")
check(pk.count('<a class="pick') == 3 and "3 awake" in pk, "picker lists every Dockie, this one included")
# v1.9: the shared address is a read-only dashboard - stats for every Dockie, PIN to change anything
herd.remember(herd.parse(json.dumps({"dockie": 1, "id": "f" * 16, "name": "Shed", "v": "1.9", "host": "btc-lotto-shed",
                                     "rate": 3e6, "total": 5e11, "best": 12345.6, "up": 7200, "temp": 66.4, "lim": 70,
                                     "cores": [3, 4], "state": "mining", "mood": "hot",
                                     "hist": [None, 2.9e6, 3e6, 3.1e6, 3e6]}).encode(), "192.168.1.54"))
pk = web.picker_page("192.168.1.60")
check("66 °C" in pk and "3 of 4" in pk and "warm" in pk, "the dashboard shows each Dockie's temperature and cores")
_c = lambda state: web.dev_card(dict(herd.parse(json.dumps({"dockie": 1, "id": "f" * 16, "name": "Shed", "v": "1.9", "rate": 3e6,
                                     "state": state, "hist": [3e6, 3e6]}).encode(), "192.168.1.54"), asleep=False), here=True)
check("Mining" not in _c("mining") and web.chip("looking") in _c("looking") and web.chip("stopped") in _c("stopped"),
      "a card says when a Dockie isn't mining, and nothing extra when it is")
check(all(_c(x).count("Answering here") == 1 for x in ("mining", "looking")), "...and marks the one answering, once")
check(pk.count('class="spark"') >= 1 and 'class="meter"' in pk, "...with a speed trend and meters")
check("Manage Shed" in pk and 'href="http://btc-lotto-shed.local/"' in pk and pk.count("<form") == pk.count('action="/check"') and 'name="pin"' not in pk,
      "Manage opens that Dockie's own page (its own PIN); nothing can be changed from the dashboard")
check(pk.count('<a class="pick') == 4 and "4 awake" in pk, "every Dockie gets a card")
check('class="enter"' in pk and 'content="30;url=/?live=1"' in pk, "it plays its entrance once and refreshes quietly")
check('class="enter"' not in web.picker_page("192.168.1.60", live=True), "...and the quiet refresh doesn't replay it")
check("Answering here" in pk, "the Dockie answering at the shared address is marked")
check(web.herd_stats(web.load_cfg())["temp_limit"] == web.load_cfg().getfloat("miner", "temp_limit"), "this Dockie tells the others the temperature it eases off at")
herd._peers.pop("f" * 16, None)
p_ = web.status_page("x")
check('class="enter"' in p_ and 'class="enter"' not in web.status_page("x", live=True),
      "status page: entrance animation on arrival only")
check("Speed now" in p_ and 'class="fig"' in p_, "status page leads with one big speed figure")
# v2.0: win alert, update all, guide
sp = web.settings_page("x")
check('name="alert"' in sp and 'name="alert" value="yes" checked' not in sp and 'name="topic" value="dockie-' in sp,
      "win alert is off until switched on, with a random channel name ready")
check(web.alert_topic(web.load_cfg()) == web.alert_topic(web.load_cfg(), make=True), "the channel name stays the same between visits")
clean_, err_ = web.validate({"name": ["Dockie"], "address": [""], "pool1": ["public-pool.io:21496"], "pool2": [""],
                             "worker": ["lotto"], "threads": ["1"], "temp_limit": ["75"], "model": ["none"], "extra": ["15"],
                             "alert": ["yes"], "topic": ["my topic/../x"]})
check(err_ and clean_["topic"] == "", "a channel name with odd characters is refused")
sent = []
real_send = web.send_alert
web.send_alert = lambda topic, title, text, **k: sent.append((topic, title, text)) or True
rs_keep = web.read_stats
base_ = dict(web.read_stats(web.load_cfg()) or {})
def fake_wins(n):
    web.read_stats = lambda c: dict(base_, block_found=True, blocks=n)
for f_ in ("alerted",):
    try: os.remove(os.path.join(web.WEB_DIR, f_))
    except OSError: pass
tp_ = web.alert_topic(web.load_cfg(), make=True)
web.alert_set(tp_, False)
fake_wins(1)
check(not web.alert_check() and not sent, "switched off: a win sends nothing anywhere")
web.alert_set(tp_, True)
check(not web.alert_check() and not sent, "wins from before it was switched on don't set it off")
fake_wins(2)
check(web.alert_check() and len(sent) == 1 and "WON" in sent[0][1], "a new win sends one alert")
check("bc1" not in sent[0][1] + sent[0][2], "...which never contains the Bitcoin address")
check(not web.alert_check() and len(sent) == 1, "...and only once")
web.send_alert = lambda *a, **k: False
fake_wins(3)
check(not web.alert_check(), "if the alert can't get out...")
web.send_alert = lambda topic, title, text, **k: sent.append((topic, title, text)) or True
check(web.alert_check() and len(sent) == 2, "...it tries again until it does")
web.send_alert = real_send
check(not web.send_alert("bad topic!", "t", "x"), "nothing is ever posted to a malformed channel name")
web.read_stats = rs_keep
# one channel for all your Dockies
cfg_ = web.load_cfg(); cfg_["miner"]["address"] = "bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t4"; web.save_cfg(cfg_)
mine_ = web.owner_key()
check(len(mine_) == 16 and "bc1" not in mine_ and web.alert_to_share()["own"] == mine_, "Dockies recognise each other by a scrambled form of the address")
herd._al.update(get=web.alert_to_share, hook=web.alert_heard)
pkt_ = herd.alert_packet()
check(pkt_ and b"bc1q" not in pkt_ and len(pkt_) < herd.MAX_PACKET, "the shared channel message never carries the address itself")
later_ = int(time.time()) + 5
def al_(**k):
    return json.dumps(dict({"dockie": 2, "ask": "alert", "id": "9" * 16, "topic": "dockie-fromtheother1", "on": 1,
                            "at": later_, "own": mine_}, **k)).encode()
herd.remember(herd.parse(json.dumps({"dockie": 1, "id": "9" * 16, "name": "Other", "v": "2.1"}).encode(), "192.168.1.58"))
check(herd.parse_alert(al_(), "8.8.8.8") is None, "a channel message from outside the home network is ignored")
check(herd.parse_alert(al_(topic="bad topic/.."), "192.168.1.58") is None and herd.parse_alert(al_(at=int(time.time()) + 99999), "192.168.1.58") is None,
      "...as is one with an odd channel name or a date in the future")
check(not herd._heard_alert(herd.parse_alert(al_(id="7" * 16), "192.168.1.58")), "...or from a stranger, not a known Dockie")
check(not herd._heard_alert(herd.parse_alert(al_(own="0" * 16), "192.168.1.58")) and web.alert_topic(web.load_cfg()) == tp_,
      "a Dockie paying into a different address can't change the channel")
check(not herd._heard_alert(herd.parse_alert(al_(at=5), "192.168.1.58")) and web.alert_topic(web.load_cfg()) == tp_,
      "an older setting doesn't overwrite a newer one")
conf_before = open(web.CONF).read()
check(herd._heard_alert(herd.parse_alert(al_(), "192.168.1.58")) and web.alert_topic(web.load_cfg()) == "dockie-fromtheother1" and web.alert_on(),
      "your other Dockie's newer channel is taken on automatically")
check(open(web.CONF).read() == conf_before, "...without touching the settings file (so the miner isn't restarted)")
check(not herd._heard_alert(herd.parse_alert(al_(), "192.168.1.58")), "...and only once")
check("dockie-fromtheother1" in web.settings_page("x") and "any of my Dockies" in web.settings_page("x"), "the settings page shows the shared channel")

# v2.11: the same channel says when a Dockie goes quiet or stays too hot
_real_on, _real_me, _real_peers = web.herd_on, herd._me, dict(herd._peers)
web.herd_on = lambda c=None: True
A_, B_, G_ = "9" * 16, "8" * 16, "7" * 16              # two of ours and a guest's
out_, up_ = [], [True]
web.send_alert = lambda topic, title, text, **k: up_[0] and (out_.append((topic, title, text)) or True)
_tick = [0]
def hello_(i, name, v="2.11"):
    _tick[0] += 1
    herd.remember(dict(herd.parse(json.dumps({"dockie": 1, "id": i, "name": name, "v": v}).encode(), "192.168.1.58"),
                       seen=time.time() - 1 + _tick[0] / 1000))
def own_(i, own=None):
    herd._heard_alert(herd.parse_alert(al_(id=i, own=own or mine_), "192.168.1.58"))
def fresh_(me):
    herd._me = me; web._quiet.update(seen=None, wait=0.0); herd._peers.clear(); herd._owners.clear(); out_.clear()
    if os.path.exists(os.path.join(web.WEB_DIR, "known.json")): os.remove(os.path.join(web.WEB_DIR, "known.json"))
fresh_("1" * 16)
hello_(A_, "Shed"); hello_(G_, "Guest"); own_(A_); own_(G_, "0" * 16)
web.quiet_check(1000); web.quiet_check(1500)
check(not out_, "a Dockie quiet for a few minutes (a restart, an update) sends nothing")
up_[0] = False; web.quiet_check(1610); up_[0] = True; web.quiet_check(1640)
check(not out_, "a message that couldn't be sent isn't retried straight away")
web.quiet_check(1800)
check(len(out_) == 1 and out_[0][1] == "Shed has gone quiet" and "bc1" not in str(out_) and "192.168" not in str(out_),
      "after 10 minutes the owner is told, by name only; a guest's Dockie is left alone")
web.quiet_check(9000); web._quiet["seen"] = None; herd._peers.clear(); web.quiet_check(9100); web.quiet_check(9900)
check(len(out_) == 1, "...once, even if this Dockie restarts in between")
hello_(A_, "Shed"); web.quiet_check(9910); web.quiet_check(9920)
check(len(out_) == 2 and out_[1][1] == "Shed is back", "...and once when it's back")
web._quiet["seen"] = None; herd._peers.clear(); web.quiet_check(50000); web.quiet_check(50300)
check(len(out_) == 2, "starting up after a power cut doesn't report the others straight away")
def third_(me, ver="2.11"):
    fresh_(me); hello_(A_, "Shed"); hello_(B_, "Loft", ver); own_(A_); own_(B_)
    web.quiet_check(1000); hello_(B_, "Loft", ver); web.quiet_check(1590); hello_(B_, "Loft", ver); web.quiet_check(1700)
    return len(out_)
check(third_("1" * 16) == 1 and third_("f" * 16) == 0, "with several Dockies awake, only one sends the message")
check(third_("f" * 16, "2.10") == 1, "...and never leaves it to one too old to send it")
fresh_("1" * 16); hello_(A_, "Shed"); own_(A_); web.alert_set(tp_, False)
web.quiet_check(1000); web.quiet_check(1700); web.alert_set(tp_, True); web.quiet_check(1800)
hello_(A_, "Shed"); web.quiet_check(1810)
check(not out_, "switched off: nothing is sent, then or later")
fresh_("1" * 16); hello_(A_, "Shed"); own_(A_); web.quiet_check(1000); own_(A_, "0" * 16); web.quiet_check(1700)
check(not out_, "a Dockie that moves to someone else's address isn't watched any more")
_real_rs = web.read_stats; _t = [80]
web.read_stats = lambda c: {"temp": _t[0], "connected": True}
lim_ = web.temp_limit(web.load_cfg()); _t[0] = lim_ + 3
web._hot.update(since=None, sent=None, wait=0.0); out_.clear()
web.hot_check(100); web.hot_check(600); _t[0] = lim_ - 1; web.hot_check(650); _t[0] = lim_ + 3; web.hot_check(700); web.hot_check(1200)
check(not out_, "warm spells that easing off fixes send nothing")
check(web.hot_check(1310) and "too hot" in out_[0][1] and not web.hot_check(5000) and len(out_) == 1, "10 minutes too hot sends one message")
check(web.hot_check(1310 + 6 * 3600), "...and another only after 6 hours")
# v2.13: low power
_st = {"connected": True, "power": "low", "active_threads": 4, "threads": 4, "temp": 40}
web.read_stats = lambda c: dict(_st); out_.clear()
check(not web.power_check(1000) and not web.power_check(1800) and web.power_check(1910) and "short of power" in out_[0][1],
      "weak power that lasts sends one message")
web._power.update(since=None, ok=None)
check(not web.power_check(2000) and not web.power_check(9000) and len(out_) == 1, "...and not again, even after a restart")
_st["power"] = ""; web.power_check(10000); web.power_check(13700); _st["power"] = "saving"; web.power_check(14000)
check(web.power_check(15000) and "resting some cores" in out_[1][2], "...until it has been fine for an hour")
_st.update(active_threads=3)
check("Low power." in web.status_page("x") and "3 of its 4 cores" in web.status_page("x") and "resting some to save power" in web.status_page("x"),
      "the status page explains it and what to do")
_hp = herd.parse(herd.hello_for(_st, "Shed", "2.13"), "192.168.1.58")
check(_hp["power"] == "saving" and "Low power" in web.dev_card(dict(_hp, asleep=False)) and "Low power" not in web.dev_card(dict(_hp, asleep=False, power="")),
      "...and so does its card on every Dockie's dashboard")
check(herd.parse(json.dumps({"dockie": 1, "id": "e" * 16, "power": ["<b>"]}).encode(), "192.168.1.58")["power"] == "", "an odd power value from the network is ignored")
web.read_stats = _real_rs; web.send_alert = real_send; web.herd_on = _real_on
fresh_(_real_me); herd._peers.update(_real_peers)
check("goes quiet, gets too hot or is short of power" in web.settings_page("x"), "the settings page says what the alerts cover")
herd._al.update(get=None, hook=None); herd._peers.pop("9" * 16, None)
cfg_["miner"]["address"] = ""; web.save_cfg(cfg_)
check(web.alert_to_share() is None, "with no Bitcoin address set, nothing is shared")
web.alert_set(tp_, False)

herd.remember(herd.parse(json.dumps({"dockie": 1, "id": "9" * 16, "name": "Newer", "v": "99.1", "rate": 1e6,
                                     "total": 1e9}).encode(), "192.168.1.58"))
pk = web.picker_page("192.168.1.60")
check("Update available: v99.1" in pk and "Update all" in pk and pk.count("<form") == 1 and 'action="/check"' in pk,
      "the dashboard offers Update all when a Dockie is behind - its one and only button")
ua = web.update_all_page("tok")
check('action="/update-all"' in ua and 'value="tok"' in ua, "the Update all page asks to confirm, with a CSRF token")
check('name="next" value="update-all"' in web.login_page(nxt="update-all") and 'name="next"' not in web.login_page(nxt="http://evil"),
      "login remembers you were heading to Update all (and nothing else)")
got = []
herd._ask.update(at=0.0, hook=lambda: got.append(1))
ask = json.dumps({"dockie": 2, "ask": "update", "id": "9" * 16}).encode()
check(herd.parse_ask(ask, "8.8.8.8") is None, "an update request from outside the home network is ignored")
check(herd.parse_ask(ask, "192.168.1.58") == "9" * 16 and herd.parse(ask, "192.168.1.58") is None,
      "an update request is its own kind of message (older Dockies ignore it)")
check(not herd._heard_ask("7" * 16) and not got, "a request from a stranger (not a known Dockie) does nothing")
check(herd._heard_ask("9" * 16) and got == [1], "a request from a known Dockie starts the update")
check(not herd._heard_ask("9" * 16) and got == [1], "...at most once every ten minutes")
check("Updating your Dockies" in web.picker_page("192.168.1.60"), "the dashboard then shows progress")
herd._ask.update(at=0.0, hook=None)
herd._peers.pop("9" * 16, None)

keep_peers = dict(herd._peers); herd._peers.clear()
herd.remember(herd.parse(json.dumps({"dockie": 1, "id": "9" * 16, "name": "Same", "v": web.VERSION}).encode(), "192.168.1.58"))
pk = web.picker_page("192.168.1.60")
check("Check for updates" in pk and pk.count("<form") == 1 and 'action="/check"' in pk and pk.count("<input") == 1 and 'name="pin"' not in pk,
      "with nothing behind, the dashboard has a Check for updates button - no PIN, and nothing else to press")
upn_ = os.path.join(web.WEB_DIR, "update-now")
try: os.remove(upn_)
except OSError: pass
herd._ask.update(at=0.0)
real_ask = herd.ask_update; asked_ = []
herd.ask_update = lambda name="x": (asked_.append(name), herd._ask.update(at=time.time(), by=name))
check(web.check_all() and os.path.exists(upn_) and len(asked_) == 1, "pressing it starts the update check here and asks the other Dockies")
os.remove(upn_)
check(not web.check_all() and not os.path.exists(upn_) and len(asked_) == 1, "...at most once every ten minutes")
check("Checking for updates" in web.picker_page("192.168.1.60"), "...and the dashboard says it is checking")
check(web.check_token() == web.check_token() and len(web.check_token()) == 32 and web.check_token() != web.check_token(5), "the button carries a token that changes, so another website can't press it")
herd.ask_update = real_ask; herd._ask.update(at=0.0)
p_ = web.status_page("tok")
check("Check for updates" in p_ and 'action="/update-all"' in p_, "each Dockie's own home page has the button too")
ua = web.update_all_page("tok")
check("Check for updates" in ua and "Check all 2 now" in ua and 'value="tok"' in ua, "the confirm page says it will look for an update")
herd._peers.clear(); herd._peers.update(keep_peers)

g = web.guide_page("x")
check(g.count('class="hot"') >= 8 and 'id="g-speed"' in g and 'href="#g-speed"' in g and "<script" not in g,
      "the guide has a tappable picture of the screen (plain links, no scripts)")
check(g.count('class="mood"') == 10 and "Closest guess" in g and "Practice guesses" in g, "...every mood, and the words explained")
check("<form" not in web.guide_page(None), "the guide at the shared address has no forms")
lp = web.login_page()
check('class="narrow"' in lp and "Unlock" in lp and "<script" not in lp, "login is a small centred card")
p_ = web.status_page("x")
check('href="http://btc-lotto-pi3.local/"' in p_ and "btc-lotto.local</b> on any phone" in p_,
      "the herd card links by name too, and mentions the shared address")
sp = web.settings_page("x")
check('name="shared"' in sp and "http://btc-lotto.local" in sp, "settings has a switch for the shared address")
clean_, err_ = web.validate({"name": ["Dockie"], "address": [""], "pool1": ["public-pool.io:21496"], "pool2": [""],
                             "worker": ["lotto"], "threads": ["1"], "temp_limit": ["75"], "model": ["none"], "extra": ["15"],
                             "herd": ["yes"]})
check(not err_ and clean_["shared"] == "no", "an unticked shared-address box saves as off")
cfg_ = web.load_cfg(); cfg_["herd"]["shared"] = "no"; web.save_cfg(cfg_)
check(not web.shared_on() and "Turned off" in web.settings_page("x"), "turned off, the page says so")
cfg_["herd"]["shared"] = "yes"; cfg_["herd"]["enabled"] = "no"; web.save_cfg(cfg_)
check(not web.shared_on(), "it needs the herd: with the herd off, the shared address is off too")
cfg_["herd"]["enabled"] = "yes"; web.save_cfg(cfg_)
herd._peers.clear()

p_ = web.status_page("x")
check(p_.count('class="ln"') == 2 and "24-hour average" in p_ and "<script" not in p_, "speed and temperature charts drawn (no scripts)")
print(f"ALL {ok} WEB CHECKS PASSED")
