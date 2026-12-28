"""Run: python3 tests/test_records.py   - lifetime records survive a power cut, a damaged file and a new card."""
import configparser, importlib, json, os, sys, tempfile, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["BTC_LOTTO_WEB_DIR"] = tempfile.mkdtemp()
import miner, records as R

n = [0]
def check(cond, what):
    assert cond, "FAILED: " + what
    n[0] += 1
    print("  ok -", what)

ADDR = "bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t4"
B1, B2, L1, L2, L3 = "1" * 16, "2" * 16, "a" * 16, "b" * 16, "c" * 16
NOW = int(time.time())

# ---- on its own card ----
d = tempfile.mkdtemp(); f = os.path.join(d, "best.json")
def put(path, v): open(path, "w").write(v)
def make(**k): return R.tidy(dict({"diff": 15.0, "when": NOW - 99, "total_hashes": 1000, "shares": 5, "uptime": 50, "bests": 3, "born": NOW - 9999}, **k))
R.save(f, make())
check(json.load(open(f)) == json.load(open(f + ".copy")), "two copies are kept on the card")
put(f, open(f).read()[:40])
b, note = R.load(f)
check(b["total_hashes"] == 1000 and b["diff"] == 15.0 and note == "second copy used", "first copy cut short: the second one is used")
check(os.path.exists(f + ".damaged"), "...and the damaged one is put aside, not thrown away")
for junk in ("", "\0" * 300, "null", "[1]", "{"):
    R.save(f, make()); put(f, junk)
    assert R.load(f)[0]["total_hashes"] == 1000, junk
check(True, "...whatever the damage looks like (empty, all zeros, half a file)")
R.save(f, make()); os.remove(f)
check(R.load(f)[0]["total_hashes"] == 1000, "first copy missing altogether: the second one is used")
R.save(f, make()); R.write(f, make(total_hashes=2000))
check(R.load(f)[0]["total_hashes"] == 2000, "power cut between the two: the newer one is used")
put(f, "x"); put(f + ".copy", "x")
b, note = R.load(f)
check(b["total_hashes"] == 0 and note == "damaged" and R.ID.fullmatch(b["life"]), "both damaged: starts again, and says so")
put(f, json.dumps({"diff": 6.5, "when": None, "total_hashes": 169e9, "shares": 12, "rejected": 0, "uptime": 5.5, "bests": 2, "born": NOW - 50, "blocks": []}))
os.remove(f + ".copy"); b, note = R.load(f)
check((b["total_hashes"], b["diff"], b["shares"], b["born"], note) == (169e9, 6.5, 12, NOW - 50, "") and b["life"], "records from before v2.18 carry on untouched")
b = R.tidy({"total_hashes": 5e9, "diff": "lots", "blocks": [{"when": 5}, 7], "born": float("nan"), "was": ["x", L1]})
check(b["total_hashes"] == 5e9 and b["diff"] == 0 and len(b["blocks"]) == 1 and b["was"] == [L1], "one silly value doesn't lose the rest")

# ---- carrying on ----
def stats(life=L1, total=1000, **k):
    return dict({"life": life, "was": [], "lifetime_hashes": total, "lifetime_shares": 5, "lifetime_rejected": 0, "lifetime_uptime": 50.7,
                 "best_difficulty": 15.123456789012, "best_when": NOW - 99.5, "bests_count": 3, "born": NOW - 9999.9, "block_list": []}, **k)
def rec(board=B1, name="Lucky", **k): return json.loads(json.dumps(R.pack(stats(**k), name, board)))
old = R.unpack(rec(total=169 * 10 ** 9, block_list=[[NOW - 500, 1e14]]))
check(old and old["total_hashes"] == 169 * 10 ** 9 and old["name"] == "Lucky" and old["blocks"] == [(NOW - 500, 1e14)], "records survive the trip")
new = R.carry_on(make(life=L2, total_hashes=700, diff=2.0, shares=1, bests=2), old)
check(new["total_hashes"] == 169 * 10 ** 9 + 700 and new["shares"] == 6 and new["diff"] == 15.12345679 and new["bests"] == 3 and new["born"] == NOW - 10000,
      "a new card: the old life is added, and the closest guess and birthday come back")
check(new["life"] == L2 and new["was"] == [L1] and new["restored"]["name"] == "Lucky", "...and it remembers that it has done so")
check(R.carry_on(new, old) is None, "...so the same copy can never be added twice")
check(new["blocks"][0]["copied"] and len(new["blocks"]) == 1, "...a win comes back marked as an old one")
new = R.carry_on(make(life=L2, diff=99.0, when=5), old)
check(new["diff"] == 99.0 and new["when"] == 5 and new["bests"] == 4, "a new card that has already guessed closer keeps its own")
now = make(life=L1, total_hashes=100, diff=15.5)
new = R.carry_on(now, R.unpack(rec(total=130)))
check(new["total_hashes"] == 130 and new["diff"] == 15.5 and "restored" not in new, "the same life, a bit behind after a power cut: moved up, not added")
check(R.carry_on(make(life=L1, total_hashes=200, diff=15.5), R.unpack(rec(total=130))) is None, "...and never moved back")

# ---- messages ----
good = rec()
for what, bad in {"not a list": {}, "too short": good[:-1], "other kind": [2] + good[1:], "bad life": good[:2] + ["zz"] + good[3:],
                  "negative": good[:4] + [-1] + good[5:], "huge": good[:4] + [10 ** 400] + good[5:], "text": good[:4] + ["1"] + good[5:],
                  "true": good[:4] + [True] + good[5:], "not a number": good[:4] + [float("nan")] + good[5:],
                  "born tomorrow week": good[:11] + [NOW + 7 * 86400] + good[12:], "name": good[:3] + ["<b>"] + good[4:],
                  "name with a line break": good[:3] + ["Lucky\n"] + good[4:], "wins": good[:12] + [[[1, 2, 3]]] + good[13:],
                  "many wins": good[:12] + [[[1, 2]] * 4] + good[13:], "was itself": good[:13] + [[L1]]}.items():
    assert R.unpack(bad) is None, what
check(R.unpack(good) is not None, "15 kinds of bad record are all refused")
m = json.loads(R.message("keep", "f" * 16, good, ADDR, [L2]))
check(R.opened(m, ADDR)["life"] == L1 and m["has"] == [L2[:8]] and ADDR not in json.dumps(m), "a message is sealed, and never holds the Bitcoin address")
check(R.opened(m, ADDR[:-1] + "5") is None and R.opened(m, "") is None, "one from someone else's Dockie is ignored")
check(R.opened(dict(m, r=rec(total=5)), ADDR) is None and R.opened(dict(m, has=[]), ADDR) is None and R.opened(dict(m, ask="back"), ADDR) is None
      and R.opened(dict(m, m=None), ADDR) is None and R.opened(dict(m, m="é" * 32), ADDR) is None, "one that's been changed on the way is ignored")
big = R.pack(stats(total=10 ** 23, lifetime_shares=10 ** 12, lifetime_rejected=10 ** 12, lifetime_uptime=10 ** 10, best_difficulty=1.23456789012e14, bests_count=10 ** 4,
             was=[f"{i:016x}" for i in range(9)], block_list=[[NOW, 1.23456789012e14]] * 9), "Dockie number", B1)
data = R.message("keep", "f" * 16, big, ADDR, [f"{i:016x}" for i in range(32)])
check(len(data) <= 600 and R.opened(json.loads(data), ADDR), f"the biggest possible message still fits ({len(data)} of 600 bytes)")

# ---- keeping copies for the others ----
t = [1000.0]
kf = os.path.join(d, "copies.json")
k = R.Keeper(kf, lambda: t[0])
check(k.keep(rec(total=1000)) == [] and k.names() == [L1] and len(json.load(open(kf))["copies"]) == 1, "a new Dockie's records are kept, on the card straight away")
size = os.stat(kf).st_mtime_ns
for i in range(20): t[0] += 60; k.keep(rec(total=1001 + i)); k.store()
check(os.stat(kf).st_mtime_ns == size, "...then not written every minute (that would wear the card out)")
t[0] += 900; k.store()
check(json.load(open(kf))["copies"][0][4] == 1020, "...but every half hour")
check([r[4] for r in k.keep(rec(total=900))] == [1020], "a Dockie that lost a few minutes is sent the newer copy")
check(k.keep(rec(life=L2, total=5, lifetime_uptime=60)) == [], "a card that was heard from a moment ago is never given to another Pi")
t[0] += 700
back = k.keep(rec(life=L2, total=10, lifetime_uptime=120))
check(len(back) == 1 and back[0][2] == L1, "a new card in a Pi it knows: the old records are sent back")
check(k.keep(rec(life=L3, board=B2, lifetime_uptime=9)) == [], "a brand new Pi isn't given anyone's records")
check(R.Keeper(kf, lambda: t[0]).names() == [L1, L2, L3], "copies survive a restart")
check(k.keep(rec(life=L2, was=[L1], total=1040)) == [] and L1 not in k.names(), "once they've been used, the old copy goes")
k2 = R.Keeper(os.path.join(d, "c2"), lambda: t[0])
k2.keep(rec(life=L1, board=B1)); t[0] += 700; k2.keep(rec(life=L1, board=B2)); t[0] += 700
check(k2.keep(rec(life=L2, board=B1, lifetime_uptime=5)) == [], "a card moved to another Pi takes its records with it: they aren't doubled up")
k2.keep(rec(life=L1, board=B1)); t[0] += 700
check(k2.keep(rec(life=L2, board=B1, lifetime_uptime=30 * 86400)) == [], "two well-used cards swapped over: neither gets the other's")
check(k2.keep(rec(life=L3, board="")) == [] and k2.keep(rec(life="d" * 16, board="")) == [], "something without a serial number is never matched")
for i in range(60): k2.keep(rec(life=f"{i:016x}", board=f"{i:016x}"))
check(len(k2.names()) == R.MAX_COPIES, f"at most {R.MAX_COPIES} copies are kept")

# ---- getting one's own back ----
rf = os.path.join(d, "restore.json")
me = stats(life=L2, total=10, lifetime_uptime=100)
check(k.offered(rec(total=1000), me, B1) and not k.offered(rec(total=1000), me, B2), "a copy that comes back is noted, if it's this Pi's")
check(not k.hand_over(rf, me, B1) and not os.path.exists(rf), "...it waits a couple of minutes for the rest")
k.offered(rec(total=1020), me, B1); k.offered(rec(total=990), me, B1); t[0] += R.GATHER
check(k.hand_over(rf, me, B1) and [u["total_hashes"] for u in R.handed(rf)] == [1020], "...then the newest is handed to the miner")
check(not k.hand_over(rf, dict(me, was=[L1]), B1) and not os.path.exists(rf), "...and cleared away once it's used")
check(not k.offered(rec(total=1020), dict(me, lifetime_uptime=30 * 86400), B1), "a Dockie with weeks behind it isn't a new card")
put(rf, "junk"); check(R.handed(rf) == [] and R.handed(rf + "x") == [], "a damaged or missing file is simply ignored")

# ---- the miner ----
cfg = configparser.ConfigParser()
sd = tempfile.mkdtemp()
cfg.read_dict({"miner": {"address": ADDR, "threads": "1"}, "paths": {"state_dir": sd}})
q = miner.Miner(cfg); q.hash_total = 500; q._save_best()
life = q.best["life"]
q = miner.Miner(cfg)
check(q.best["life"] == life and q.lifetime()["total_hashes"] == 500, "the miner carries on across a restart")
q.hash_total = 250
R.write(miner.HANDED, {"copies": [rec(total=10 ** 9, block_list=[[NOW - 500, 1e14]])]}, 0o644)
q.take_back(); q.take_back(); q.hash_total += 7; q.write_stats()
st = json.load(open(os.path.join(sd, "stats.json")))
check(st["lifetime_hashes"] == 10 ** 9 + 757 and st["was"] == [L1] and st["restored"]["total"] == 10 ** 9 and st["best_difficulty"] == 15.12345679,
      "old records come back into a running miner, once, without stopping it")
q = miner.Miner(cfg); q.take_back()
check(q.lifetime()["total_hashes"] == 10 ** 9 + 750 and q.block_found, "...and they're still there, and not added again, after a restart")
import moods
check(st["block_found"] and moods.wins(st) == 0, "an old win stays on the page, without a second 'YOU WON' message")

sent = []
q.sock = type("S", (), {"sendall": lambda s, b: sent.append(json.loads(b)), "close": lambda s: None})()
q.connected, q.net_diff, q.pool_diff, q.line = True, 1e6, 1e30, 0
real = R.write
def broken(*a, **k):
    order.append("card"); raise OSError(30, "Read-only file system")
order = []; R.write = broken
q.send = lambda *a: (order.append("pool"), sent.append(a), 1)[2]
q.on_result(("find", 0, q.gen, "job9", "00", "00", 1, 5e6))
check(order[0] == "pool" and sent[-1][0] == "mining.submit" and len(order) >= 2, "the card fails just as a block is found: the win goes to the pool first, whatever")
q.write_stats(); st = json.load(open(os.path.join(sd, "stats.json")))
check(st["unsaved"] and st["block_found"] and moods.wins(st) == 1, "...mining carries on, and the page is told about the card")
R.write = real; q._save_best(); q.write_stats()
check(json.load(open(os.path.join(sd, "stats.json")))["unsaved"] is None, "...and told again when it's working")
def lost(*a): raise ConnectionError("gone")
q.send = lost
try: q.on_result(("find", 0, q.gen, "job9", "00", "00", 1, 6e6)); raised = False
except ConnectionError: raised = True
check(raised and json.load(open(q.best_path))["blocks"][-1]["diff"] == 6e6, "the line drops just as a block is found: it's still written down")

# ---- the page ----
conf = os.path.join(d, "c.ini"); put(conf, f"[miner]\naddress = {ADDR}\n[paths]\nstate_dir = {sd}\nstats_dir = {sd}\n[display]\nname = Dockie\n")
os.environ["BTC_LOTTO_CONF"] = conf
import web, herd
herd._me = "e" * 16
herd._peers.clear()
for i, nm in (("1" * 16, "Lucky"), ("2" * 16, "wonder")):
    herd.remember(herd.parse(json.dumps({"dockie": 1, "id": i, "name": nm, "v": "2.18", "rate": 1}).encode(), "192.168.1.9"))
base = json.load(open(os.path.join(sd, "stats.json"))); base.update(restored=None, time=time.time(), connected=True)
web.read_stats = lambda c: dict(base)
page = web.status_page("x")
check("<dt>Records kept on</dt><dd>its own card</dd>" in page and "wearing out" not in page and "Records restored" not in page, "page: where the records are kept")
has = base["life"]
for i in ("1" * 16, "2" * 16): web.records_in(json.loads(R.message("keep", i, rec(life=L3, board=B2), ADDR, [has])))
check("its own card, Lucky and wonder</dd>" in web.status_page("x"), "...including the other Dockies, once they've said they have a copy")
base.update(unsaved=time.time(), restored={"at": time.time(), "name": "Lucky<", "total": 169e9})
page = web.status_page("x")
check("SD card may be wearing out" in page and "safe on Lucky and wonder" in page and "<dd>Lucky and wonder</dd>" in page, "page: says so when the card can't be written to")
check("carried on from its 169 billion guesses" in page and "called Lucky&lt;" in page, "page: says so when records have come back")
out = web.records_out()
check(len(out) == 1 and R.opened(json.loads(out[0]), ADDR)["name"] == "Dockie" and ADDR.encode() not in out[0], "what it sends the others is sealed, and has no address in it")
check(web.records_in(json.loads(R.message("keep", "1" * 16, rec(), ADDR[:-1] + "5"))) == [] and L1 not in web.keeper().names(), "a visitor's Dockie isn't kept or answered")
print(f"\nALL {n[0]} RECORDS CHECKS PASSED")
