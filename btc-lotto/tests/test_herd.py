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

print(f"ALL {ok} HERD CHECKS PASSED")
