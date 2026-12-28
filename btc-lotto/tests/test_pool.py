"""Run: python3 tests/test_pool.py   - pools that go quiet, give no work, vanish or come back. No network
needed. The waits are shortened; everything else is the real miner. As root it also pulls the plug on a
real (pretend) network cable, to check that a line cut without a goodbye is noticed."""
import configparser, json, os, shutil, socket, subprocess, sys, tempfile, threading, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import miner  # noqa: E402

ok = 0
def check(cond, what):
    global ok
    if not cond:
        raise SystemExit("FAIL: " + what)
    ok += 1
    print("  ok -", what)


class Pool:
    """mode: "good" = new work every second, "quiet" = work once and then silence, "nowork" = says hello only."""
    def __init__(self, mode, host="127.0.0.1", port=0):
        self.mode, self.visits, self.lines = mode, 0, []
        self.s = socket.socket(); self.s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.s.bind((host, port)); self.s.listen(8)
        self.addr = "%s:%d" % self.s.getsockname()
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        while True:
            try:
                c, _ = self.s.accept()
            except OSError:
                return
            self.visits += 1; self.lines.append(c)
            threading.Thread(target=self.talk, args=(c, self.visits), daemon=True).start()

    def talk(self, c, n):
        f = c.makefile("rwb")
        def tx(o): f.write((json.dumps(o) + "\n").encode()); f.flush()
        def job(i): tx({"id": None, "method": "mining.notify", "params": [f"{n}-{i}", "00" * 32, "01", "02", [], "20000000", "1d00ffff", "6560a0b1", False]})
        try:
            for _ in range(2):
                m = json.loads(f.readline())
                tx({"id": m["id"], "result": [[], "00", 4] if m["method"] == "mining.subscribe" else True, "error": None})
            if self.mode == "nowork":
                return time.sleep(600)
            tx({"id": None, "method": "mining.set_difficulty", "params": [1e9]}); job(0)
            i = 0
            while self.mode == "good":
                time.sleep(1); i += 1; job(i)
            time.sleep(600)
        except (OSError, ValueError):
            pass


if "--far" in sys.argv:                                  # the far end of the cable, for the last check
    Pool("quiet", sys.argv[-1], 3333)
    time.sleep(90)
    sys.exit()


def start(*pools):
    d = tempfile.mkdtemp()
    c = configparser.ConfigParser()
    c.read_dict({"miner": {"address": "bc1qtest", "pools": ",".join(p if isinstance(p, str) else p.addr for p in pools),
                           "threads": "1"}, "paths": {"state_dir": d}})
    m = miner.Miner(c)
    m.thread = threading.Thread(target=m.run, daemon=True); m.thread.start()
    return m


def until(f, t=15):
    end = time.time() + t
    while time.time() < end:
        if f():
            return True
        time.sleep(0.05)
    return False


def stop(*ms):
    for m in ms: m.stop = True
    for m in ms: m.thread.join(10)


check(miner.QUIET == 300 and miner.FIRST_JOB == 60 and miner.MAIN_AGAIN == 1800, "the real waits: 5 minutes, 1 minute, half an hour")
miner.QUIET, miner.FIRST_JOB, miner.MAIN_AGAIN = 3, 3, 4

# --- goes quiet: same pool again, straight away
quiet, spare, good, never = Pool("quiet"), Pool("good"), Pool("good"), Pool("good")
a, b = start(quiet, spare), start(good, never)
check(until(lambda: a.job and a.connected), "connected, with work")
first = a.job["job_id"]
check(until(lambda: quiet.visits == 2 and a.job and a.job["job_id"] != first, 8), "no new work for a while: it reconnects and gets a fresh job")
check(spare.visits == 0, "...from the same pool, not the backup (it may just have been a dropped line)")
time.sleep(2)
check(good.visits == 1 and b.connected, "a pool that keeps sending work is left alone")

# --- finds from the job before
g = b.gen
sent = []
real, b.send = b.send, lambda method, params: sent.append(params[1]) or 1
b.pool_diff = 1.0; b.net_diff = 1e9
b.on_result(("find", 0, g - 1, "last-job", "00", "00", 1, 2.0))
check(sent == ["last-job"], "a find from the job before, on the same block, is still handed in")
b.on_result(("find", 0, b.oldest - 1, "ancient", "00", "00", 1, 2.0))
check(sent == ["last-job"], "one from an earlier connection isn't")
b.send = real
stop(a, b)
check(b.gen - b.oldest >= 1, "(new work on the same block doesn't throw the last job's finds away)")
n = b.gen
b.sock = type("S", (), {"sendall": lambda *_: None})()
b.handle({"id": None, "method": "mining.notify", "params": ["new", "11" * 32, "01", "02", [], "20000000", "1d00ffff", "6560a0b1", True]})
check(b.oldest == b.gen == n + 1, "a new block does")

# --- gives no work: on to the backup, and back once the main pool works again
main, backup = Pool("nowork"), Pool("good")
c = start(main, backup)
check(until(lambda: c.pool == backup.addr and c.job, 12), "a pool that gives no work is left for the backup")
v = main.visits
check(until(lambda: main.visits > v, 6) and c.pool == backup.addr, "it looks at the main pool now and then without leaving the backup")
main.mode = "good"
check(until(lambda: c.pool == main.addr and c.connected and c.job, 40), "main pool working again: back to it by itself")
stop(c)

# --- the cable is pulled: no goodbye, just nothing
if os.geteuid() == 0 and shutil.which("ip") and subprocess.run(["ip", "netns", "add", "dockie-t"], stderr=subprocess.DEVNULL).returncode == 0:
    try:
        run = lambda s: subprocess.run(s.split(), check=True)
        run("ip link add dk0 type veth peer name dk1"); run("ip link set dk1 netns dockie-t")
        run("ip addr add 10.231.7.1/24 dev dk0"); run("ip link set dk0 up")
        run("ip netns exec dockie-t ip addr add 10.231.7.2/24 dev dk1"); run("ip netns exec dockie-t ip link set dk1 up")
        far = subprocess.Popen(["ip", "netns", "exec", "dockie-t", sys.executable, os.path.abspath(__file__), "--far", "10.231.7.2"])
        time.sleep(1)
        miner.QUIET = 300                                 # so that only the network code can notice
        check(dict(miner.KEEPALIVE)["TCP_USER_TIMEOUT"] == 120000, "the real wait for a dead line: 2 minutes")
        miner.KEEPALIVE = (("TCP_KEEPIDLE", 2), ("TCP_KEEPINTVL", 1), ("TCP_KEEPCNT", 3), ("TCP_USER_TIMEOUT", 5000))
        m = start("10.231.7.2:3333", spare)
        check(until(lambda: m.job and m.connected), "connected down a real network link")
        time.sleep(6)
        check(m.pool == "10.231.7.2:3333" and m.connected, "a quiet but healthy line is left alone")
        run("ip link set dk0 down"); run("ip addr flush dev dk0")
        t = time.time()
        check(until(lambda: not m.connected or m.pool == spare.addr, 20), f"cable pulled: noticed {time.time() - t:.0f} s later")
        check(until(lambda: m.pool == spare.addr and m.job, 45), "...and it carries on with the backup pool")
        stop(m); far.kill(); far.wait()
    finally:
        subprocess.run(["ip", "link", "del", "dk0"], stderr=subprocess.DEVNULL)
        subprocess.run(["ip", "netns", "del", "dockie-t"])
else:
    print("  (the pulled-cable check needs root and `ip`: not run)")
print(f"\nALL {ok} POOL CHECKS PASSED")
