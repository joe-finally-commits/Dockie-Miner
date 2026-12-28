"""Run as root: python3 tests/test_newcard.py   - three real Dockies on a pretend home network; one gets a new card.
Each has its own network, its own "Pi" (serial number) and its own card (folder). OLD=<folder> runs a fourth on older code."""
import json, os, shutil, socket, subprocess, sys, tempfile, threading, time
HERE = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
ADDR = "bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t4"

if "--web" in sys.argv:                      # the real web.py, with the waits shortened
    sys.path.insert(0, sys.argv[-1])
    import herd, web
    herd.EVERY = 1
    if hasattr(web, "records"):
        herd.RECORDS_EVERY, web.records.SILENT, web.records.GATHER = 2, 6, 5
        def tick():
            while True:
                web.records_check(); time.sleep(1)
        threading.Thread(target=tick, daemon=True).start()
    web.main()
    sys.exit()
if "--pool" in sys.argv:
    def serve(c):
        f = c.makefile("rwb")
        def tx(o): f.write((json.dumps(o) + "\n").encode()); f.flush()
        for line in f:
            m = json.loads(line)
            tx({"id": m["id"], "result": [[], "deadbeef", 4] if m["method"] == "mining.subscribe" else True, "error": None})
            if m["method"] == "mining.authorize":
                tx({"id": None, "method": "mining.set_difficulty", "params": [1000]})
                tx({"id": None, "method": "mining.notify", "params": ["j1", "0" * 64, "01000000aa", "bbccffffffff", [], "20000000", "1d00ffff", "6560a0b1", True]})
    s = socket.create_server(("0.0.0.0", 3333))
    while True: threading.Thread(target=serve, args=(s.accept()[0],), daemon=True).start()

if os.geteuid() or not shutil.which("ip") or subprocess.run(["ip", "netns", "add", "dkprobe"], capture_output=True).returncode:
    print("skipped: this one needs root and the ip command"); sys.exit()
subprocess.run(["ip", "netns", "del", "dkprobe"])

n = [0]
def check(cond, what):
    assert cond, "FAILED: " + what
    n[0] += 1
    print("  ok -", what, flush=True)
def sh(*a): subprocess.run(a, check=True)
T = tempfile.mkdtemp(); procs = {}; nets = ["dkhub"]
def go(ns, tag, *cmd, serial="0", env=None):
    cpu = os.path.join(T, ns + ".cpuinfo"); open(cpu, "w").write(f"Hardware\t: BCM2835\nSerial\t\t: {serial}\n")
    p = subprocess.Popen(["ip", "netns", "exec", ns, "unshare", "-m", "sh", "-c", f'mount --bind {cpu} /proc/cpuinfo; exec "$@"', "x", sys.executable, *cmd],
                         env=dict(os.environ, **(env or {})), stdout=open(os.path.join(T, ns + tag + ".log"), "a"), stderr=subprocess.STDOUT)
    procs[ns, tag] = p
def card(ns, name, best=None):
    c = os.path.join(T, ns); shutil.rmtree(c, ignore_errors=True); os.makedirs(c + "/state"); os.makedirs(c + "/web")
    open(c + "/c.ini", "w").write(f"[miner]\naddress = {ADDR}\nthreads = 1\nengine = python\npools = 10.77.0.1:3333\n[paths]\nstate_dir = {c}/state\nstats_dir = {c}/state\n"
                                  f"[display]\nname = {name}\nmodel = none\n[herd]\nshared = no\n")
    if best: json.dump(best, open(c + "/state/best.json", "w"))
def on(ns, serial, code=HERE):
    c = os.path.join(T, ns); e = {"BTC_LOTTO_CONF": c + "/c.ini", "BTC_LOTTO_WEB_DIR": c + "/web", "BTC_LOTTO_PORT": "8080"}
    go(ns, "miner", os.path.join(code, "miner.py"), c + "/c.ini", serial=serial, env=e)
    go(ns, "web", os.path.abspath(__file__), "--web", code, serial=serial, env=e)
def off(ns, sig="kill"):                     # the plug is pulled
    for k in [k for k in procs if k[0] == ns and k[1] != "pool"]:
        p = procs.pop(k); subprocess.run(["pkill", "-9", "-P", str(p.pid)]); getattr(p, sig)(); p.wait()
def st(ns):
    try: return json.load(open(os.path.join(T, ns, "state/stats.json")))
    except (OSError, ValueError): return {}
def kept(ns):
    try: return {r[2]: r for r in json.load(open(os.path.join(T, ns, "web/copies.json")))["copies"]}
    except (OSError, ValueError): return {}
def until(cond, secs):
    end = time.time() + secs
    while time.time() < end:
        if cond(): return True
        time.sleep(0.3)
    return False
try:
    sh("ip", "netns", "add", "dkhub"); hub = ["ip", "netns", "exec", "dkhub"]
    sh(*hub, "ip", "link", "add", "br0", "type", "bridge"); sh(*hub, "ip", "addr", "add", "10.77.0.1/24", "dev", "br0"); sh(*hub, "ip", "link", "set", "br0", "up"); sh(*hub, "ip", "link", "set", "lo", "up")
    old = os.environ.get("OLD")
    for i, ns in enumerate(["dka", "dkb", "dkc"] + (["dkd"] if old else [])):
        nets.append(ns); sh("ip", "netns", "add", ns)
        sh("ip", "link", "add", "h" + ns, "netns", "dkhub", "type", "veth", "peer", "name", "eth0", "netns", ns)
        sh(*hub, "ip", "link", "set", "h" + ns, "master", "br0", "up")
        for a in (["addr", "add", f"10.77.0.{i + 10}/24", "dev", "eth0"], ["link", "set", "eth0", "up"], ["link", "set", "lo", "up"], ["route", "add", "default", "via", "10.77.0.1"]):
            sh("ip", "netns", "exec", ns, "ip", *a)
    go("dkhub", "pool", os.path.abspath(__file__), "--pool"); time.sleep(1)
    born = int(time.time()) - 20 * 86400
    card("dka", "Lucky", {"diff": 15.5, "when": born + 99, "total_hashes": 169 * 10 ** 9, "shares": 40, "rejected": 1, "uptime": 9e5, "bests": 7, "born": born, "blocks": []})
    card("dkb", "wonder", {"diff": 66.0, "when": born, "total_hashes": 88 * 10 ** 9, "shares": 9, "rejected": 0, "uptime": 8e5, "bests": 9, "born": born, "blocks": []})
    card("dkc", "Loft")
    on("dka", "00000000aaaa1111"); on("dkb", "00000000bbbb2222"); on("dkc", "00000000cccc3333")
    if old: card("dkd", "Older"); on("dkd", "00000000dddd4444", old)
    check(until(lambda: st("dka").get("life") in kept("dkb") and st("dka").get("life") in kept("dkc") and st("dkb").get("life") in kept("dka"), 40), "the Dockies keep copies of each other's records")
    page = lambda ns: subprocess.run(["ip", "netns", "exec", ns, "curl", "-s", "-m", "5", "http://localhost:8080/"], capture_output=True, text=True).stdout
    a, was = st("dka"), st("dka")["life"]
    check(a["lifetime_hashes"] >= 169 * 10 ** 9 and a["best_difficulty"] == 15.5, "Lucky carries on from the records it had before v2.18")
    off("dka"); time.sleep(1); shutil.rmtree(os.path.join(T, "dka"))                # the card dies
    time.sleep(7)
    card("dka", "Dockie"); on("dka", "00000000aaaa1111")                            # a blank one, in the same Pi
    check(until(lambda: 0 < st("dka").get("lifetime_hashes", 0) < 10 ** 9, 30), "a new card starts from zero...")
    check(until(lambda: st("dka").get("lifetime_hashes", 0) >= 169 * 10 ** 9, 40), "...and a little later it has Lucky's guesses back")
    b = st("dka")
    check(b["best_difficulty"] == 15.5 and b["born"] == born and b["lifetime_shares"] >= 40 and b["was"] == [was] and b["life"] != was and b["restored"]["name"] == "Lucky", "...with its closest guess, birthday and name")
    check(until(lambda: was not in kept("dkb") and b["life"] in kept("dkb") and not os.path.exists(os.path.join(T, "dka/web/restore.json")), 20), "the others swap the old copy for the new one, and it's tidied away")
    time.sleep(12); c1 = st("dka")["lifetime_hashes"]
    check(c1 < 170 * 10 ** 9, "...and it isn't added again")
    check(st("dkb")["was"] == [] and st("dkc")["was"] == [] and st("dkc")["lifetime_hashes"] < 10 ** 9, "nobody else's records were touched")
    off("dka"); f = os.path.join(T, "dka/state/best.json")
    for p in (f, f + ".copy"): open(p, "w").write("\0" * 200)                        # both copies ruined, same card
    time.sleep(7); on("dka", "00000000aaaa1111")
    check(until(lambda: st("dka").get("lifetime_hashes", 0) >= 169 * 10 ** 9 and st("dka")["life"] != b["life"], 60), "both copies on the card ruined by a power cut: they come back too")
    check(st("dka")["lifetime_hashes"] < 170 * 10 ** 9 and st("dka")["best_difficulty"] == 15.5, "...once")
    if old:
        check(until(lambda: st("dkd").get("connected"), 10) and "Dockie" in page("dkd"), "an older Dockie on the same network isn't bothered by any of it")
    logs = "".join(open(os.path.join(T, x)).read() for x in os.listdir(T) if x.endswith(".log"))
    check("Traceback" not in logs, "no errors in anyone's log")
    print(f"\nALL {n[0]} NEW-CARD CHECKS PASSED")
except BaseException:
    for x in sorted(os.listdir(T)):
        if x.endswith(".log"): print("-----", x); print(open(os.path.join(T, x)).read()[-1500:])
    raise
finally:
    for k in list(procs): p = procs.pop(k); subprocess.run(["pkill", "-9", "-P", str(p.pid)]); p.kill(); p.wait()
    for x in nets: subprocess.run(["ip", "netns", "del", x], capture_output=True)
    shutil.rmtree(T, ignore_errors=True)
