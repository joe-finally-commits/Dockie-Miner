"""End to end: web page save -> miner picks it up. Run: python3 tests/test_flow.py"""
import configparser, json, os, socket, subprocess, sys, tempfile, threading, time
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, ".."))
import web
d = tempfile.mkdtemp(); conf = os.path.join(d, "btc-lotto.ini")
srv = socket.socket(); srv.bind(("127.0.0.1", 0)); srv.listen(5); port = srv.getsockname()[1]
def pool():                                  # minimal pool: accept, subscribe, authorize, one job
    while True:
        c, _ = srv.accept(); f = c.makefile("rwb")
        def tx(o): f.write((json.dumps(o) + "\n").encode()); f.flush()
        try:
            for line in f:
                m = json.loads(line)
                if m["method"] == "mining.subscribe": tx({"id": m["id"], "result": [[], "00", 4], "error": None})
                elif m["method"] == "mining.authorize":
                    tx({"id": m["id"], "result": True, "error": None})
                    tx({"id": None, "method": "mining.notify", "params": ["j", "00" * 32, "01", "02", [], "20000000", "1d00ffff", "6560a0b1", True]})
        except Exception:
            pass
threading.Thread(target=pool, daemon=True).start()
c = configparser.ConfigParser()
c.read_dict({"miner": {"address": "", "pools": f"127.0.0.1:{port}", "threads": "1", "worker": "lotto", "temp_limit": "75"},
             "display": {"name": "Dockie"}, "paths": {"state_dir": d, "stats_dir": d}})
with open(conf, "w") as f: c.write(f)
p = subprocess.Popen([sys.executable, os.path.join(HERE, "..", "miner.py"), conf], stderr=subprocess.PIPE, text=True)
time.sleep(7)
assert p.poll() is None and not os.path.exists(os.path.join(d, "stats.json")), "miner should wait for an address"
print("  ok - with no address the miner waits (doesn't crash or mine)")
os.environ["BTC_LOTTO_CONF"] = conf
web.CONF = conf
c = web.load_cfg(); c["miner"]["address"] = "bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq"; web.save_cfg(c)
for _ in range(40):
    time.sleep(0.5)
    try:
        st = json.load(open(os.path.join(d, "stats.json")))
        if st["connected"]: break
    except Exception: pass
assert st["connected"] and st["pool"].endswith(str(port)), st
print("  ok - after the address is saved it starts mining by itself")
time.sleep(1.2)
c = web.load_cfg(); c["display"]["name"] = "Changed"; c["display"]["rotate"] = "yes"; web.save_cfg(c)
time.sleep(8)
assert p.poll() is None, "renaming/rotating must not restart the miner"
print("  ok - renaming or rotating the screen doesn't interrupt mining")
c = web.load_cfg(); c["miner"]["threads"] = "2"; web.save_cfg(c)
p.wait(timeout=20)
assert p.returncode == 0, p.returncode
print("  ok - changing a setting makes the miner exit cleanly so systemd restarts it with the new settings")
print("FLOW TEST PASSED")
