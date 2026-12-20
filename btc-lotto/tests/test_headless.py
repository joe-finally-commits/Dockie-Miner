"""Run: python3 tests/test_headless.py   - Dockie with no e-paper screen fitted (web page only)."""
import os, subprocess, sys, tempfile, time
HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.join(HERE, "..")
PNG = "/tmp/btc-lotto-screen.png"

ok = 0
def check(cond, what):
    global ok
    if not cond:
        raise SystemExit("FAIL: " + what)
    ok += 1
    print("  ok -", what)

d = tempfile.mkdtemp()
conf = os.path.join(d, "c.ini")
open(conf, "w").write(f"""[miner]
address = bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq
[display]
name = Dockie
model = none
rotate = no
extra_screens = 15
[paths]
state_dir = {d}
stats_dir = {d}
""")
open(os.path.join(d, "stats.json"), "w").write(
    '{"time": %f, "connected": true, "hashrate": 154000, "lifetime_hashes": 3.2e11,'
    ' "threads": 4, "active_threads": 4}' % time.time())

if os.path.exists(PNG):
    os.remove(PNG)
env = dict(os.environ, BTC_LOTTO_CONF=conf, BTC_LOTTO_HERD=os.path.join(d, "herd.json"))
p = subprocess.Popen([sys.executable, os.path.join(APP, "display.py")], env=env,
                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
try:
    time.sleep(8)
    check(p.poll() is None, "with no screen the screen program keeps running (it doesn't crash in a loop)")
    check(not os.path.exists(PNG), "...and doesn't sit there drawing pictures nobody will see")
    with open(f"/proc/{p.pid}/stat") as f:
        bits = f.read().split()
    secs = (int(bits[13]) + int(bits[14])) / os.sysconf("SC_CLK_TCK")
    check(secs < 1.0, f"...and uses almost no processor ({secs * 1000:.0f} ms, mostly starting up)")

    # fitting a screen later: choose it on the settings page, no reboot or SSH needed
    open(conf, "w").write(open(conf).read().replace("model = none", "model = epd2in13_V4"))
    time.sleep(9)
    check(p.poll() is None and os.path.exists(PNG),
          "choosing a screen on the settings page starts it drawing straight away")
finally:
    p.terminate()
    try:
        p.wait(timeout=20)
    except subprocess.TimeoutExpired:
        p.kill()
        p.wait(timeout=10)
log = p.stdout.read()
check("no screen set up" in log, "it says plainly in the log that it is running web-only")

print(f"ALL {ok} NO-SCREEN CHECKS PASSED")
