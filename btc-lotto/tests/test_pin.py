"""Run: python3 tests/test_pin.py   - the PIN comes up on a Dockie's own screen (or the Pico plugged
into it) when its login page is opened, and goes again. The web page, the screen program and the Pico
program are the real ones, sharing a folder as they do on a Pi; only the panels are pretend."""
import base64, http.client, json, os, pty, socket, subprocess, sys, tempfile, threading, time, tty
from urllib.parse import urlencode
HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.join(HERE, "..")
sys.path.insert(0, APP)
d = tempfile.mkdtemp()
WEB = os.path.join(d, "web")
CONF = os.path.join(d, "c.ini")
os.makedirs(WEB)
os.environ.update(BTC_LOTTO_CONF=CONF, BTC_LOTTO_WEB_DIR=WEB, BTC_LOTTO_HERD=os.path.join(d, "herd.json"))
from PIL import Image  # noqa: E402
import display as D  # noqa: E402
import pico  # noqa: E402
import web  # noqa: E402

ok = 0
def check(cond, what):
    global ok
    if not cond:
        raise SystemExit("FAIL: " + what)
    ok += 1
    print("  ok -", what)


def conf(model, address="bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq"):
    with open(CONF + ".t", "w") as f:
        f.write(f"[miner]\naddress = {address}\n[display]\nname = Kitchen\nmodel = {model}\nrotate = no\n"
                f"extra_screens = off\n[herd]\nenabled = no\n[paths]\nstate_dir = {d}\nstats_dir = {d}\n")
    os.replace(CONF + ".t", CONF)


def until(f, t=15):
    end = time.time() + t
    while time.time() < end:
        if f():
            return True
        time.sleep(0.1)
    return False


conf("epd2in13_V4")
with open(os.path.join(d, "stats.json"), "w") as f:
    json.dump({"time": time.time() + 900, "connected": True, "hashrate": 154000, "lifetime_hashes": 3.2e11,
               "threads": 4, "active_threads": 4}, f)
s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
shot = os.path.join(d, "shot.png")
SCREEN = f"""
import sys; sys.path.insert(0, {APP!r})
import os, display as D
def show(self, img, full=False):
    img.save({shot!r} + ".t", "PNG"); os.replace({shot!r} + ".t", {shot!r})
D.Screen.__init__ = lambda self, model, rotate: self.__dict__.update(model=model, rotate=rotate, epd=None)
D.Screen.show = show
D.main()
"""
procs = [subprocess.Popen([sys.executable, os.path.join(APP, "web.py")], env=dict(os.environ, BTC_LOTTO_PORT=str(port)),
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL),
         subprocess.Popen([sys.executable, "-c", SCREEN])]
PHONE = {"User-Agent": "Mozilla/5.0 (iPhone)", "Accept": "text/html,application/xhtml+xml,*/*;q=0.8"}
WANTED = os.path.join(WEB, "pin-wanted")


def req(method, path, body=None, headers=PHONE, host=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    h = dict(headers, Host=host or f"127.0.0.1:{port}")
    if body is not None:
        body, h["Content-Type"] = urlencode(body), "application/x-www-form-urlencoded"
    c.request(method, path, body=body, headers=h)
    r = c.getresponse(); b = r.read().decode(); c.close()
    return r, b


def showing():
    try:
        return Image.open(shot).convert("1").tobytes()
    except OSError:
        return None


try:
    check(until(lambda: os.path.exists(os.path.join(WEB, "pin")) and showing()), "web page and screen are up")
    PIN = D.read_pin()
    pinpic = D.pin_screen("Kitchen").tobytes()
    check(showing() != pinpic, "the PIN is not on the screen to begin with")

    # things that are not a person at the login page
    for what, m, h in [("a monitoring tool", "GET", {"User-Agent": "Uptime-Kuma/1.23", "Accept": "text/html"}),
                       ("curl", "GET", {"User-Agent": "curl/8.5", "Accept": "*/*"}), ("no browser name at all", "GET", {}),
                       ("a HEAD check", "HEAD", PHONE), ("a page loaded ahead of time", "GET", dict(PHONE, **{"Sec-Purpose": "prefetch;prerender"})),
                       ("a website using it as a picture", "GET", dict(PHONE, Accept="image/avif,image/webp,*/*;q=0.8"))]:
        r, b = req(m, "/", headers=h)
        check(r.status == 200 and not os.path.exists(WANTED), f"{what} doesn't put the PIN up")
    req("GET", "/", host="btc-lotto.local")
    check(not os.path.exists(WANTED), "looking at the shared dashboard doesn't put the PIN up")
    r, _ = req("GET", "/", host="evil.example.com")
    check(r.status == 421 and not os.path.exists(WANTED), "nor does a wrong address")

    r, b = req("GET", "/")
    check("Look at Kitchen" in b and PIN not in b, "opening the login page says to look at the screen, and never contains the PIN")
    t0 = time.time()
    check(until(lambda: showing() == pinpic, 3), f"the PIN is on the screen {time.time() - t0:.1f} s later")
    time.sleep(6)
    check(showing() == pinpic, "it stays up")
    r, b = req("POST", "/login", {"pin": "000000" if PIN != "000000" else "111111"})
    check(r.status == 401 and "Look at Kitchen" in b and os.path.exists(WANTED), "a wrong PIN leaves it up for another go")
    r, _ = req("POST", "/login", {"pin": PIN})
    check(r.status == 303 and not os.path.exists(WANTED), "logging in takes it down")
    check(until(lambda: showing() != pinpic, 3), "...and the screen goes back to Dockie's face")
    cookie = r.getheader("Set-Cookie").split(";")[0]
    r, b = req("GET", "/", headers=dict(PHONE, Cookie=cookie))
    check("Unlock" not in b and not os.path.exists(WANTED), "someone already logged in doesn't bring it up")

    req("GET", "/")
    check(until(lambda: showing() == pinpic, 3), "it comes up again next time")
    old = time.time() - D.PIN_SHOW - 1
    os.utime(WANTED, (old, old))
    check(until(lambda: showing() != pinpic, 3), "nobody logged in: it goes by itself after two minutes")
    os.remove(WANTED)

    for _ in range(5):
        req("POST", "/login", {"pin": "99999999"})
    os.path.exists(WANTED) and os.remove(WANTED)
    r, b = req("GET", "/")
    check("Look at" not in b and not os.path.exists(WANTED), "locked out after 5 wrong tries: the PIN isn't put up")

    # no screen: nowhere to show it, unless there's a Pico
    conf("none")
    web.PICO_STATE = os.path.join(d, "pico.json")
    check(web.pin_place() == "", "no screen and no Pico: the page doesn't claim to show it")
    check("sudo cat" in web.login_page() and "Look at" not in web.login_page(), "...it says how to find it instead")

    # a pretend Pico on the end of a pretend cable
    master, slave = pty.openpty()
    tty.setraw(slave)
    got = []
    def fake_pico():
        buf = b""
        while True:
            try:
                buf += os.read(master, 8192)
            except OSError:
                return
            while b"\n" in buf:
                ln, buf = buf.split(b"\n", 1)
                if ln.strip() == b"DOCKIE?":
                    os.write(master, b"DOCKIE-PICO 2 v4 up\n")
                elif ln.startswith(b"F "):
                    got.append(base64.b64decode(ln[2:]))
                    os.write(master, b"OK\n")
    threading.Thread(target=fake_pico, daemon=True).start()
    PICO = f"import sys; sys.path.insert(0, {APP!r}); import pico; pico.FIND = [{os.ttyname(slave)!r}]; " \
           f"pico.STATE = {web.PICO_STATE!r}; pico.run()"
    procs.append(subprocess.Popen([sys.executable, "-c", PICO], stdout=subprocess.DEVNULL))
    framed = pico.frame(D.pin_screen("Kitchen"))
    check(until(lambda: len(got) == 1 and web.pico_on()), "the Pico is found and shows the herd")
    check(got[0] != framed and web.pin_place() == "pico", "a Dockie with only a Pico shows its PIN there")
    check("little Pico screen" in web.login_page(where="pico"), "...and the login page says so")
    web.show_pin()
    check(until(lambda: len(got) == 2, 4) and got[1] == framed, "the PIN goes to the Pico within a few seconds")
    web.show_pin(False)
    check(until(lambda: len(got) == 3, 4) and got[2] != framed, "...and the herd comes back once they're in")
    conf("epd2in13_V4")
    web.show_pin()
    time.sleep(3)
    check(len(got) == 3, "a Dockie with its own screen leaves its Pico showing the herd")
    conf("none")
    check(until(lambda: len(got) == 4, 12) and got[3] == framed, "(PIN on the Pico again)")
    procs[-1].terminate(); procs[-1].wait(20)
    check(len(got) == 5 and got[4] != framed, "stopping (an update, a reboot) doesn't leave the PIN stuck on the Pico")
finally:
    for p in procs:
        if p.poll() is None:
            p.terminate()
    for p in procs:
        try:
            p.wait(timeout=20)
        except subprocess.TimeoutExpired:
            p.kill()
print(f"\n{ok} passed")
