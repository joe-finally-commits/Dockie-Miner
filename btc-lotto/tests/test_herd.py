"""Run: python3 tests/test_herd.py   - Dockies finding each other, and refusing junk."""
import json, os, sys, tempfile, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import herd

ok = 0
def check(cond, what):
    global ok
    if not cond:
        raise SystemExit("FAIL: " + what)
    ok += 1
    print("  ok -", what)

d = tempfile.mkdtemp()

# the id is random, 16 hex characters, and survives a restart
i1 = herd.my_id(d)
herd._me = None
check(len(i1) == 16 and int(i1, 16) >= 0 and herd.my_id(d) == i1, "each Dockie keeps the same id across restarts")

def hello(**kw):
    m = {"dockie": 1, "id": "a" * 16, "name": "Shed", "v": "1.7", "rate": 150000.0,
         "total": 3.2e11, "best": 4210.0, "up": 3600, "won": 0}
    m.update(kw)
    return json.dumps(m).encode()

check(herd.parse(hello(), "192.168.1.50")["name"] == "Shed", "a hello from the home network is understood")
check(herd.parse(hello(), "81.2.69.160") is None, "a hello from the internet is ignored")
check(herd.parse(b"not json", "192.168.1.50") is None, "junk is ignored")
check(herd.parse(json.dumps({"id": "a" * 16}).encode(), "192.168.1.50") is None, "something that isn't a Dockie is ignored")
check(herd.parse(hello(id="nope"), "192.168.1.50") is None, "a bad id is ignored")
check(herd.parse(b"x" * (herd.MAX_PACKET + 1), "192.168.1.50") is None, "an oversized packet is ignored")
p = herd.parse(hello(name="<script>bad</script>Loft", rate="lots", total=-5, v="1.7; rm -rf /"), "192.168.1.50")
check(p["rate"] == 0.0 and p["total"] == 0.0 and p["name"] == "Dockie" and p["v"] == "1.7" and ";" not in p["v"],
      "silly names, versions and numbers are cleaned up")

# the list of peers
herd._peers.clear()
for i in range(herd.MAX_PEERS + 4):
    herd.remember(herd.parse(hello(id=f"{i:016x}", name=f"D{i}"), "192.168.1.50"))
    time.sleep(0.001)
check(len(herd.peers()) == herd.MAX_PEERS, f"at most {herd.MAX_PEERS} Dockies are remembered")
herd._peers.clear()
herd.remember(herd.parse(hello(id="b" * 16, name="Loft", rate=100000.0, total=1e11), "192.168.1.51"))
old = herd.parse(hello(id="c" * 16, name="Gone"), "192.168.1.52")
old["seen"] = time.time() - 600
herd.remember(old)
awake = [p for p in herd.peers() if not p["asleep"]]
check(len(herd.peers()) == 2 and len(awake) == 1 and awake[0]["name"] == "Loft", "one not heard from for a while shows as asleep")
t = herd.totals({"hashrate": 150000.0, "lifetime_hashes": 2e11})
check(t["count"] == 2 and t["rate"] == 250000.0 and t["total"] == 3e11, "speeds and totals are added up (asleep ones left out)")

# end to end: two Dockies on this machine, talking over the loopback network
herd.TARGETS, herd.EVERY = ["127.0.0.1"], 1
herd._peers.clear()
d2 = tempfile.mkdtemp()
snap = os.path.join(d2, "herd.json")
stop = herd.start(lambda: {"hashrate": 1234.0, "lifetime_hashes": 5e9}, lambda: "Dockie", d2, "1.7", snap)
time.sleep(0.4)
import socket
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
s.sendto(hello(id="d" * 16, name="Garage", rate=99000.0), ("127.0.0.1", herd.PORT))
time.sleep(0.5)
names = [p["name"] for p in herd.peers()]
check("Garage" in names, "a real hello arriving over the network is picked up")
check(herd.my_id(d2) not in [p["id"] for p in herd.peers()], "a Dockie doesn't count itself as a peer")
time.sleep(1.2)
h = json.load(open(snap))
check(h["totals"]["count"] == 2 and h["peers"][0]["name"] == "Garage" and h["me"]["v"] == "1.7",
      "the screen's copy of the herd is written out")
stop.set()
s.close()
time.sleep(0.2)

# ---------------- the shared address (http://btc-lotto.local) ----------------
q = herd.parse(hello(host="Btc-Lotto-PI3", lead=1, can=True), "192.168.1.50")
check(q["host"] == "btc-lotto-pi3" and q["lead"] and q["can"], "a hello carries its own name and whether it holds the shared address")
q = herd.parse(hello(host="evil.com/x", lead="yes", can=5), "192.168.1.50")
check(q["host"] == "" and not q["lead"] and not q["can"], "a bad name or odd flags are ignored")
q = herd.parse(hello(), "192.168.1.50")
check(q["host"] == "" and not q["lead"], "an older Dockie (no name, no flags) still fits in")

P = lambda i, **k: dict({"id": i, "asleep": False, "lead": False, "can": True, "host": ""}, **k)
D = herd.decide
check(D("5" * 16, "pi3", None, False, []) == (False, "off"), "switched off: never holds it")
check(D("5" * 16, "btc-lotto", "btc-lotto", False, []) == (False, "native"), "a Pi actually called btc-lotto never claims it twice")
check(D("5" * 16, "pi3", "btc-lotto", False, [P("1" * 16, host="btc-lotto", asleep=True)])[0] is False,
      "nobody claims it while a Pi called btc-lotto was heard from lately (even if it's rebooting)")
check(D("5" * 16, "pi3", "btc-lotto", False, []) == (True, "mine"), "on its own, a Dockie takes it")
check(D("5" * 16, "pi3", "btc-lotto", False, [P("9" * 16)]) == (True, "mine"), "the lowest id takes it")
check(D("9" * 16, "pi3", "btc-lotto", False, [P("5" * 16)]) == (False, "other"), "a higher id waits")
check(D("5" * 16, "pi3", "btc-lotto", False, [P("9" * 16, can=False)]) == (True, "mine"),
      "a Dockie that can't hold it isn't waited for")
check(D("1" * 16, "pi3", "btc-lotto", False, [P("9" * 16, lead=True)]) == (False, "other"),
      "whoever already holds it keeps it, even if a lower id turns up (no flip-flopping)")
check(D("1" * 16, "pi3", "btc-lotto", False, [P("9" * 16, lead=True, asleep=True)]) == (True, "mine"),
      "if the one holding it goes to sleep, another takes over")
check(D("9" * 16, "pi3", "btc-lotto", True, [P("1" * 16, lead=True)]) == (False, "handover"),
      "two holding it at once: the higher id lets go")
check(D("1" * 16, "pi3", "btc-lotto", True, [P("9" * 16, lead=True)]) == (True, "holding"), "...and the lower id keeps it")

# the steward, end to end, with a stand-in for avahi-publish
fake = os.path.join(d, "fake-publish")
open(fake, "w").write("#!/bin/sh\n[ -f \"$0.fail\" ] && { sleep 30; exit 1; }\n"
                      "echo \"$@\" > \"$0.args\"\necho \"Established under name '$1'\" >&2\nexec sleep 300\n")
os.chmod(fake, 0o755)
herd.PUBLISH, herd.GRACE, herd.EVERY, herd.BACKOFF = [fake], 0, 0.4, 2
herd.my_ip = lambda: "192.168.1.77"
herd._me = "5" * 16
herd._peers.clear()
want = {"name": "btc-lotto"}
def run():
    st = __import__("threading").Event()
    __import__("threading").Thread(target=herd._steward, args=(st, lambda: want["name"], 0), daemon=True).start()
    return st
def wait_for(cond, t=6):
    end = time.time() + t
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.1)
    return False
st = run()
check(wait_for(lambda: herd.shared_status()["held"]), "with nobody else about, this Dockie takes the shared address")
check(open(fake + ".args").read().split() == ["btc-lotto.local", "192.168.1.77"], "...asking avahi for btc-lotto.local at its own address")
proc = herd._shared["proc"]
herd.remember(herd.parse(hello(id="1" * 16, name="Loft", lead=1, can=1), "192.168.1.51"))
check(wait_for(lambda: not herd.shared_status()["held"]) and wait_for(lambda: proc.poll() is not None),
      "when a lower id is found holding it too, this one lets go and stops avahi")
check(herd.shared_status()["holder"] == "Loft", "and says which Dockie holds it")
herd._peers.clear()
check(wait_for(lambda: herd.shared_status()["held"]), "when that one disappears, this one takes it back")
herd.remember(herd.parse(hello(id="2" * 16, name="Zero", host="btc-lotto"), "192.168.1.52"))
check(wait_for(lambda: not herd.shared_status()["held"]) and wait_for(lambda: herd.shared_status()["why"] == "taken"),
      "a Dockie actually called btc-lotto turns up: this one steps aside")
herd._peers.clear()
check(wait_for(lambda: herd.shared_status()["held"]), "...and takes it again once that one has been renamed and forgotten")
want["name"] = None
check(wait_for(lambda: not herd.shared_status()["held"]) and wait_for(lambda: herd.shared_status()["why"] == "off"),
      "switching it off lets go straight away")
st.set(); time.sleep(0.5)
open(fake + ".fail", "w").close()
want["name"] = "btc-lotto"
herd._shared["retry"] = 0
herd.PUBLISH = [fake]
st = run()
t0 = time.time()
check(wait_for(lambda: herd.shared_status()["why"] == "clash", 15) and not herd.shared_status()["held"],
      "if avahi never confirms (the name's in use elsewhere), it isn't counted as held")
check(herd._shared["proc"] is None, "...the attempt is stopped, not left hanging")
st.set(); time.sleep(0.5)
herd.PUBLISH = ["no-such-program-here"]
herd._shared.update(retry=0)
st = run()
check(wait_for(lambda: herd.shared_status()["why"] == "no-avahi"), "without avahi-publish it says so and does nothing")
st.set(); time.sleep(0.5)

# v1.9: the hello carries temperature, cores, state, mood and a 12-hour trend - and still fits
now_ = time.time()
big = {"hashrate": 123456789.1, "lifetime_hashes": 9.9e15, "best_difficulty": 123456789.123, "uptime": 9e8,
       "temp": 71.26, "temp_limit": 75, "active_threads": 3, "threads": 4, "connected": True, "time": now_,
       "pool": "a-very-long-pool-name.example.org:3333",
       "history": [[now_ - k * 600, 123456789.0, 60] for k in range(72)]}
pkt = herd.hello_for(big, "Twelve chars", "1.9")
check(len(pkt) <= herd.MAX_PACKET, f"the fuller hello still fits in one small packet ({len(pkt)} bytes)")
pp = herd.parse(pkt, "192.168.1.77")
check(pp and pp["temp"] == 71.3 and pp["lim"] == 75 and pp["cores"] == [3, 4] and pp["state"] == "mining",
      "temperature, limit, cores and state arrive intact")
check(len(pp["hist"]) == 12 and all(v == 123456789 for v in pp["hist"]), "so does the 12-hour speed trend")
bad = herd.parse(json.dumps({"dockie": 1, "id": "a" * 16, "name": "x", "v": "1", "temp": "hot", "cores": "all",
                             "state": "<script>", "mood": "evil", "hist": ["x", -5, 1e999]}).encode(), "192.168.1.78")
check(bad and bad["temp"] is None and bad["cores"] is None and bad["state"] == "" and bad["mood"] == "",
      "nonsense in the new fields is dropped, not shown")
check(herd.spark([], now_) == [None] * 12, "no history yet gives an empty trend")
import display
img_ = display.herd_screen(dict(big), {"peers": [pp, dict(pp, name="Loft", rate=1e6, mood="sleepy")],
                                       "totals": {"count": 3, "rate": 2.5e8}}, "Dockie")
check(img_.size == (250, 122) and 500 < sum(1 for v in img_.getdata() if v == 0) < 12000,
      "the screen's herd page draws a row per Dockie")

print(f"ALL {ok} HERD CHECKS PASSED")
