"""Run: python3 tests/test_miner.py   (no network needed)"""
import hashlib, json, os, socket, sys, tempfile, threading, time, configparser
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import miner

def dsha(b): return hashlib.sha256(hashlib.sha256(b).digest()).digest()

# 1) Genesis block: known header must give the famous hash, and scan() must find its nonce.
hdr = bytes.fromhex("01000000" + "00" * 32 +
    "3ba3edfd7a7b12b27ac72c3e67768f617fc81bc3888a51323a9fb8aa4b1e5e4a" + "29ab5f49" + "ffff001d" + "1dac2b7c")
assert dsha(hdr)[::-1].hex() == "000000000019d6689c085ae165831e934ff763ae46a2a6c172b3f1b60a8ce26f"
n0 = 0x7c2bac1d
hits = list(miner.scan(hdr[:76], n0 - 5000, n0 + 5000))
assert any(n == n0 and d > 1 for n, d in hits), hits
assert abs(miner.DIFF1 / miner.nbits_to_target("1d00ffff") - 1.0) < 1e-9
print("genesis ok")

# 2) Stratum header building, checked against an independent re-implementation.
job = {"job_id": "j1", "prevhash": "".join("%08x" % i for i in range(8)), "coinb1": "01000000aa",
       "coinb2": "bbccffffffff", "branch": ["11" * 32, "22" * 32], "version": "20000000",
       "nbits": "1d00ffff", "ntime": "6560a0b1"}
en1, en2 = "deadbeef", "01000000"
root = dsha(bytes.fromhex(job["coinb1"] + en1 + en2 + job["coinb2"]))
for b in job["branch"]: root = dsha(root + bytes.fromhex(b))
pv = bytes.fromhex(job["prevhash"]); pv = b"".join(pv[i:i+4][::-1] for i in range(0, 32, 4))
ref = bytes.fromhex("00000020") + pv + root + bytes.fromhex("b1a06065") + bytes.fromhex("ffff001d")
assert miner.header_prefix(job, en1, en2) == ref
print("header ok")

# 3) Full run against a fake pool that checks every submitted share itself.
DIFF = 0.0002
got = {"shares": 0, "bad": 0}
srv = socket.socket(); srv.bind(("127.0.0.1", 0)); srv.listen(1); port = srv.getsockname()[1]
def pool():
    c, _ = srv.accept(); f = c.makefile("rwb")
    def tx(o): f.write((json.dumps(o) + "\n").encode()); f.flush()
    while True:
        line = f.readline()
        if not line: return
        m = json.loads(line)
        if m["method"] == "mining.subscribe":
            tx({"id": m["id"], "result": [[], en1, 4], "error": None})
        elif m["method"] == "mining.authorize":
            tx({"id": m["id"], "result": True, "error": None})
            tx({"id": None, "method": "mining.set_difficulty", "params": [DIFF]})
            tx({"id": None, "method": "mining.notify", "params": ["j1", job["prevhash"], job["coinb1"], job["coinb2"],
                job["branch"], job["version"], job["nbits"], job["ntime"], True]})
        elif m["method"] == "mining.submit":
            user, jid, e2, nt, nonce = m["params"]
            r = dsha(bytes.fromhex(job["coinb1"] + en1 + e2 + job["coinb2"]))
            for b in job["branch"]: r = dsha(r + bytes.fromhex(b))
            h = bytes.fromhex("00000020") + pv + r + bytes.fromhex(nt)[::-1] + bytes.fromhex("ffff001d") + bytes.fromhex(nonce)[::-1]
            ok = miner.DIFF1 / int.from_bytes(dsha(h), "little") >= DIFF and user.startswith("bc1qtest")
            got["shares" if ok else "bad"] += 1
            tx({"id": m["id"], "result": ok, "error": None if ok else "bad share"})
threading.Thread(target=pool, daemon=True).start()

d = tempfile.mkdtemp()
cfg = configparser.ConfigParser()
cfg.read_dict({"miner": {"address": "bc1qtest", "pools": f"127.0.0.1:{port}", "threads": "2"}, "paths": {"state_dir": d}})
m = miner.Miner(cfg)
t = threading.Thread(target=m.run, daemon=True); t.start()
end = time.time() + 40
while time.time() < end and got["shares"] < 3: time.sleep(0.5)
time.sleep(6)
m.stop = True; t.join(10)
st = json.load(open(os.path.join(d, "stats.json")))
print("shares ok/bad:", got, "| miner says accepted", st["accepted"], "| rate %.0f H/s" % st["hashrate"], "| best %.6f" % st["best_difficulty"])
assert got["shares"] >= 3 and got["bad"] == 0 and st["accepted"] >= 3 and st["best_difficulty"] >= DIFF
assert os.path.exists(os.path.join(d, "best.json"))
b = json.load(open(os.path.join(d, "best.json")))
assert 3 <= b["shares"] <= got["shares"] and b["total_hashes"] > 0 and b["born"] and b["bests"] >= 1, b
m2 = miner.Miner(cfg)                       # a "reboot": lifetime totals carry over
assert m2.lifetime()["shares"] == b["shares"] and m2.lifetime()["total_hashes"] == b["total_hashes"]
print("lifetime totals ok:", {k: b[k] for k in ("shares", "total_hashes", "bests")})
# a block-level find is remembered for ever (even after a restart)
assert m2.block_found is False
m2.net_diff, m2.pool_diff, m2.connected = 1.0, 1e30, False
m2.on_result(("find", 0, m2.gen, "job1", "00", "00", 0, 5.0))
assert m2.block_found and json.load(open(os.path.join(d, "best.json")))["blocks"][0]["diff"] == 5.0
m3 = miner.Miner(cfg)
assert m3.block_found, "the win must survive a restart"
print("block win remembered across restarts ok")
# low power: read from the Pi, then find the fastest number of cores by trying
pd = tempfile.mkdtemp(); hw = os.path.join(pd, "hwmon1"); os.mkdir(hw)
miner.HWMON, miner.FIRMWARE = os.path.join(pd, "hwmon*"), os.path.join(pd, "fw")
def put(f, v): open(f, "w").write(v)
assert miner.low_power() is None, "no sensor: say nothing"
put(os.path.join(hw, "name"), "rpi_volt\n"); put(os.path.join(hw, "in0_lcrit_alarm"), "1\n")
assert miner.low_power() is True
put(os.path.join(hw, "in0_lcrit_alarm"), "0\n"); assert miner.low_power() is False
put(miner.FIRMWARE, "50005\n"); assert miner.low_power() is True
put(miner.FIRMWARE, "50000\n"); assert miner.low_power() is False, "low in the past isn't low now"

class Flag: value = 0
def pi(holds, threads=4, hot=None, again=None):
    """A pretend Pi whose power only holds up with `holds` cores or fewer. Returns the miner after an hour."""
    c = configparser.ConfigParser()
    c.read_dict({"miner": {"address": "bc1qtest", "threads": "1"}, "paths": {"state_dir": tempfile.mkdtemp()}})
    q = miner.Miner(c); q.threads = q.active = q.cap = threads; q.paused = [Flag() for _ in range(threads)]
    h = [holds]; miner.low_power = lambda: q.active > h[0]
    q.seen_power = set()
    def go(secs, t0):
        for k in range(0, secs, 10):
            q.rate = q.active * (600 if q.active > h[0] else 1400) * 58
            if hot and hot(k): q.active = max(1, q.cap - 1)
            q.power_check(t0 + k); q.seen_power.add(q.power)
    go(3600, q.started)
    if again is not None: h[0] = again; go(2 * 86400, q.started + 3600)
    return q
q = pi(4); assert q.active == 4 and q.power == "" and q.seen_power == {""}, "good power: nothing changes"
q = pi(3); assert q.active == q.cap == 3 and q.power == "saving" and [p.value for p in q.paused] == [0, 0, 0, 1]
q = pi(2); assert q.active == 2 and q.power == "saving", "keeps going past 3 slow cores to find 2 fast ones"
q = pi(1); assert q.active == 4 and q.power == "low", "one fast core is slower than four slow ones: use them all"
q = pi(0); assert q.active == 4 and q.power == "low" and all(p.value == 0 for p in q.paused)
q = pi(2, again=4); assert q.active == 4 and q.power == "", "a better power supply is noticed within a day"
q = pi(2, hot=lambda k: k > 200); assert q.trial is None and q.cap == 4, "heat comes first"
q = pi(3); q.trial = {"at": 0, "seen": {}}; q.end_trial(5); assert q.cap == 4 and q.next_trial == 5
print("low power ok")
print("ALL TESTS PASSED")
