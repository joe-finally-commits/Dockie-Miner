"""Run: python3 tests/test_fast.py   - "Faster guessing": the compiled code must find exactly what Python
finds, and anything wrong with it must leave the miner guessing the normal way. Needs gcc."""
import configparser, hashlib, json, os, random, shutil, socket, struct, subprocess, sys, tempfile, threading, time
HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.join(HERE, "..")
sys.path.insert(0, APP)
import miner  # noqa: E402

ok = 0
def check(cond, what):
    global ok
    if not cond:
        raise SystemExit("FAIL: " + what)
    ok += 1
    print("  ok -", what)

if not shutil.which("gcc"):
    print("gcc not found: not run"); sys.exit(0)
d = tempfile.mkdtemp()
SRC = open(os.path.join(APP, "fasthash.c")).read()

def build(name, change=None):
    src, out = os.path.join(d, name + ".c"), os.path.join(d, name + ".so")
    with open(src, "w") as f:
        f.write(change(SRC) if change else SRC)
    r = subprocess.run(["gcc", "-O3", "-Wall", "-Wextra", "-ffreestanding", "-nostdlib", "-shared", "-fPIC", "-o", out, src], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    build.said = r.stderr
    return out

good = build("good")
check(build.said == "", "it compiles without a single warning")
check(subprocess.run(["nm", "-D", "--undefined-only", good], capture_output=True, text=True).stdout.split() in ([], ["w", "__gmon_start__"]),
      "it calls nothing outside itself: no files, no network, no memory of its own")
check(miner.check_engine("scan_one", good) and miner.check_engine("scan_four", good), "both versions pass the miner's own check")
random.seed(11)
for eng in ("scan_one", "scan_four"):
    go = miner.fast_scan(eng, good)
    for _ in range(3):
        p, s = random.randbytes(76), random.randrange(2 ** 32 - 300000)
        n = 200000 + random.randrange(9)
        assert list(go(p, s, s + n)) == list(miner.scan(p, s, s + n)), (eng, p.hex(), s, n)
    assert [x for x, _ in go(p, 2 ** 32 - 70001, 2 ** 32)] == [x for x, _ in miner.scan(p, 2 ** 32 - 70001, 2 ** 32)]
    check(True, f"{eng}: the same finds and difficulties as Python over 600,000 guesses, odd lengths and the very end")

# --- things that could go wrong
bad = build("bad", lambda s: s.replace("0x90befffa", "0x90befffb"))
check(not miner.check_engine("scan_four", bad) and miner.pick_engine(bad) == ("python", 1.0), "one wrong digit in its sums: refused")
shy = build("shy", lambda s: s.replace("found[n++] = start + k + i", "n += (i != 2) ? (found[n] = start + k + i, 1) : 0"))
check(not miner.check_engine("scan_four", shy), "missing a quarter of the finds: refused")
check(miner.pick_engine(shy)[0] in ("scan_one", "python"), "...and the other version is used if that one's right")
crash = build("crash", lambda s: s.replace("begin(head, s, r);", "begin(head, s, r); __builtin_trap();"))
check(miner.pick_engine(crash) == ("python", 1.0), "it crashes (made for another chip): only the test stops, guessing goes on")
hang = build("hang", lambda s: s.replace("begin(head, s, r);", "begin(head, s, r); for (volatile int q = 1; q;) ;"))
t = time.time()
check(miner.pick_engine(hang, wait=2) == ("python", 1.0) and time.time() - t < 6, "it hangs: given up on")
junk = os.path.join(d, "junk.so"); open(junk, "w").write("not a program")
check(miner.pick_engine(junk) == ("python", 1.0) and miner.pick_engine(os.path.join(d, "none.so")) == ("python", 1.0), "damaged or missing file: guessing goes on")
liar = miner.fast_scan("scan_one", build("liar", lambda s: s.replace("if (!h && n < room)", "if (k < 50 && n < room)")))
check(list(liar(b"\1" * 76, 0, 4096)) == [], "false finds are thrown away when Python works them out again")

# --- the whole miner, with a pool that works every share out for itself
DIFF = 0.001
got = {"good": 0, "bad": 0}
def dsha(b): return hashlib.sha256(hashlib.sha256(b).digest()).digest()
srv = socket.socket(); srv.bind(("127.0.0.1", 0)); srv.listen(4)
def serve():
    while True:
        c, _ = srv.accept(); threading.Thread(target=pool, args=(c,), daemon=True).start()
def pool(c):
    f = c.makefile("rwb")
    def tx(o): f.write((json.dumps(o) + "\n").encode()); f.flush()
    try:
        for line in f:
            m = json.loads(line); r = True
            if m["method"] == "mining.subscribe": r = [[], "beef", 4]
            if m["method"] == "mining.submit":
                _, _, e2, nt, nonce = m["params"]
                h = bytes.fromhex("00000020") + b"\0" * 32 + dsha(bytes.fromhex("01" + "beef" + e2 + "02")) + bytes.fromhex(nt)[::-1] \
                    + bytes.fromhex("ffff001d") + bytes.fromhex(nonce)[::-1]
                r = miner.DIFF1 / int.from_bytes(dsha(h), "little") >= DIFF
                got["good" if r else "bad"] += 1
            tx({"id": m["id"], "result": r, "error": None})
            if m["method"] == "mining.authorize":
                tx({"id": None, "method": "mining.set_difficulty", "params": [DIFF]})
                tx({"id": None, "method": "mining.notify", "params": ["j", "00" * 32, "01", "02", [], "20000000", "1d00ffff", "6560a0b1", True]})
    except (OSError, ValueError):
        pass
threading.Thread(target=serve, daemon=True).start()

def mine(engine, fast, secs):
    miner.FAST = fast
    got.update(good=0, bad=0)
    sd = tempfile.mkdtemp(); c = configparser.ConfigParser()
    c.read_dict({"miner": {"address": "bc1qtest", "pools": "127.0.0.1:%d" % srv.getsockname()[1], "threads": "1", **engine}, "paths": {"state_dir": sd}})
    m = miner.Miner(c); t = threading.Thread(target=m.run, daemon=True); t.start()
    end = time.time() + secs
    while time.time() < end and (got["good"] < 4 or not m.rate): time.sleep(0.2)
    time.sleep(6); m.stop = True; t.join(10)
    return json.load(open(os.path.join(sd, "stats.json")))
st = mine({"engine": "fast"}, good, 40)
check(st["engine"] == "fast" and st["engine_wanted"] == "fast" and st["engine_gain"] > 1, f"switched on: it's used ({st['engine_gain']} times faster on this computer)")
check(got["good"] >= 4 and got["bad"] == 0 and st["accepted"] >= 4 and st["rejected"] == 0, f"a pool that checks for itself accepts every share ({got['good']} good, 0 bad)")
st = mine({"engine": "fast"}, crash, 30)
check(st["engine"] == "python" and st["engine_wanted"] == "fast" and st["hashrate"] > 0 and got["bad"] == 0, "switched on but can't run here: mining carries on the normal way, and says so")
st = mine({}, good, 40)
check(st["engine"] == "fast" and got["bad"] == 0 and got["good"] >= 4, "nothing said either way: it's on")
st = mine({"engine": "python"}, good, 30)
check(st["engine"] == "python" and st["engine_wanted"] == "python" and st["hashrate"] > 0, "switched off: it guesses the normal way")
print(f"\nALL {ok} FAST CHECKS PASSED")
