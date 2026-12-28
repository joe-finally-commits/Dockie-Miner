#!/usr/bin/env python3
"""btc-lotto miner - a tiny solo ("lottery") Bitcoin miner for a Raspberry Pi.

Speaks Stratum v1 to a solo pool. Only your *receiving address* is used: no keys or seed
phrases ever touch this device. Writes live stats to STATS_DIR/stats.json for the display and
the settings page, and restarts itself (via systemd) when the config file changes.
"""
import configparser, ctypes, glob, hashlib, json, logging, multiprocessing as mp, os, signal, socket, struct, sys, threading, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import records  # noqa: E402

DIFF1 = 0xFFFF * 2 ** 208
FAST = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fasthash.so")    # built by the installer
HANDED = os.path.join(os.environ.get("BTC_LOTTO_WEB_DIR", "/var/lib/btc-lotto-web"), "restore.json")   # see records.py
log = logging.getLogger("miner")


def sha256d(b):
    return hashlib.sha256(hashlib.sha256(b).digest()).digest()


def swap32(hexstr):                       # stratum prevhash -> header byte order
    b = bytes.fromhex(hexstr)
    return b"".join(b[i:i + 4][::-1] for i in range(0, len(b), 4))


def nbits_to_target(nbits_hex):
    n = int(nbits_hex, 16)
    return (n & 0xFFFFFF) << (8 * ((n >> 24) - 3))


def header_prefix(job, en1, en2):
    """76-byte block header without the nonce."""
    root = sha256d(bytes.fromhex(job["coinb1"] + en1 + en2 + job["coinb2"]))
    for br in job["branch"]:
        root = sha256d(root + bytes.fromhex(br))
    return (bytes.fromhex(job["version"])[::-1] + swap32(job["prevhash"]) + root
            + bytes.fromhex(job["ntime"])[::-1] + bytes.fromhex(job["nbits"])[::-1])


def scan(prefix, start, end):
    """Hash nonces [start, end). Yields (nonce, difficulty) for every hash with difficulty
    >= ~1.5e-5 (cheap pre-filter: top two bytes of the hash are zero)."""
    mid = hashlib.sha256(prefix[:64])
    tail = prefix[64:76]
    pack = struct.Struct("<I").pack
    sha = hashlib.sha256
    for n in range(start, end):
        h = mid.copy()
        h.update(tail + pack(n))
        d = sha(h.digest()).digest()
        if d[31] == 0 and d[30] == 0:
            v = int.from_bytes(d, "little")
            yield n, (DIFF1 / v if v else float("inf"))


def fast_scan(engine, path=None):
    """scan() again, with the guessing done by compiled code (fasthash.c). It only picks out the
    likely ones: each is worked out again here, in Python, before anything is done with it."""
    fn = getattr(ctypes.CDLL(path or FAST), engine)
    fn.restype = ctypes.c_uint32
    fn.argtypes = [ctypes.c_char_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32,
                   ctypes.POINTER(ctypes.c_uint32), ctypes.c_uint32]
    room = 8192
    found = (ctypes.c_uint32 * room)()

    def go(prefix, start, end, mask=0xFFFF):
        whole = (end - start) & ~3                       # it works in fours; the odd ones are done here
        for n in found[:fn(prefix, start, whole, mask, found, room)] if whole else []:
            d = sha256d(prefix + struct.pack("<I", n))
            v = int.from_bytes(d, "little")
            if not int.from_bytes(d[28:], "big") & mask:
                yield n, (DIFF1 / v if v else float("inf"))
        if start + whole < end:
            yield from scan(prefix, start + whole, end)
    return go


def check_engine(engine, path=None):
    """Does the compiled code find exactly what Python finds? Tried on a real block (the very first)
    and on made-up ones."""
    go = fast_scan(engine, path)
    first = bytes.fromhex("01000000" + "00" * 32 + "3ba3edfd7a7b12b27ac72c3e67768f617fc81bc3888a51323a9fb8aa4b1e5e4a"
                          "29ab5f49ffff001d")
    if [n for n, d in go(first, 0x7C2BAC1D - 1001, 0x7C2BAC1D + 1003) if d >= 1] != [0x7C2BAC1D]:
        return False
    for k in range(6):
        head = b"".join(sha256d(bytes([k, j])) for j in range(3))[:76]
        start = (0, (1 << 32) - 2048, 0x7FFFFC00, 1, 0xFFFF, 0x12345678)[k]
        want = [n for n in range(start, start + 2048)
                if not int.from_bytes(sha256d(head + struct.pack("<I", n))[28:], "big") & 0x3F]
        if [n for n, _ in go(head, start, start + 2048, 0x3F)] != want or not want:
            return False
    return True


def engine_test(conn, path=None):
    """Runs on its own, so that if the compiled code can't run on this chip only the test stops.
    Sends back the quickest way to guess on this Pi, and how many times faster than Python it is."""
    try:
        os.nice(10)
        speeds = {}
        head = bytes(range(76))
        for engine in ("python", "scan_one", "scan_four"):
            if engine != "python" and not check_engine(engine, path):
                continue
            go, n, t = (scan if engine == "python" else fast_scan(engine, path)), 4096, 0
            while t < 0.4:                                # keep doubling until it's long enough to time
                n *= 2
                t = time.perf_counter()
                for _ in go(head, 0, n):
                    pass
                t = time.perf_counter() - t
            speeds[engine] = n / t
        best = max(speeds, key=speeds.get)
        conn.send((best, speeds[best] / speeds["python"]))
    except Exception as e:
        conn.send(("python", 1.0))
        print("fast guessing isn't available here:", e, file=sys.stderr, flush=True)


def pick_engine(path=None, wait=90):
    """The quickest way to guess on this Pi that gives the right answers: (name, times faster)."""
    if not os.path.exists(path or FAST):
        return "python", 1.0
    a, b = mp.Pipe()
    p = mp.Process(target=engine_test, args=(b, path), daemon=True)
    p.start()
    b.close()
    try:
        got = a.recv() if a.poll(wait) else None
    except EOFError:                                     # it fell over: not for this chip
        got = None
    if p.is_alive():
        p.kill()
    p.join(10)
    return got or ("python", 1.0)


def worker(idx, conn, results, paused, engine="python"):
    """One CPU core. Receives work, scans the full nonce space, reports hashes + finds."""
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    try:
        os.nice(10)
    except OSError:
        pass
    go = scan if engine == "python" else fast_scan(engine)
    work = None
    batch = 20000
    while True:
        if work is None or conn.poll():
            msg = conn.recv()
            if msg is None:
                return
            work, nonce = msg, 0
        if paused.value:
            time.sleep(1)
            continue
        end = min(nonce + batch, 1 << 32)
        t0 = time.time()
        for n, diff in go(work["prefix"], nonce, end):
            if diff >= work["floor"]:                    # worth nothing to anyone: don't bother passing it on
                results.put(("find", idx, work["gen"], work["job_id"], work["en2"], work["ntime"], n, diff))
        results.put(("hashes", idx, end - nonce))
        nonce = end
        dt = time.time() - t0
        batch = max(2000, min(1 << 26, int(batch * (1.0 / dt if dt > 0 else 2))))  # ~1 s batches
        if nonce >= 1 << 32:
            results.put(("exhausted", idx, work["gen"]))
            work = None


HWMON = "/sys/class/hwmon/hwmon*"
FIRMWARE = "/sys/devices/platform/soc/soc:firmware/get_throttled"
STEP = 100                   # seconds to give each number of cores before judging its speed (the speed is a 60 s average)
TRY_AGAIN = 24 * 3600        # look again this often, in case the power supply has been sorted out


def low_power():
    """Is the Pi short of volts right now? True / False, or None where it can't tell us. When it is,
    the Pi slows its own chip right down (to 600 MHz), whatever we ask for."""
    known = False
    for d in glob.glob(HWMON):
        try:
            with open(os.path.join(d, "name")) as f:
                if f.read().strip() != "rpi_volt":
                    continue
            with open(os.path.join(d, "in0_lcrit_alarm")) as f:
                known = True
                if int(f.read()):
                    return True
        except (OSError, ValueError):
            pass
    try:
        with open(FIRMWARE) as f:
            known = True
            if int(f.read().strip(), 16) & 1:
                return True
    except (OSError, ValueError):
        pass
    return False if known else None


QUIET = 300                  # no new work for this long: the pool (or the line to it) has probably died
FIRST_JOB = 60               # a pool that takes this long to give any work isn't working
MAIN_AGAIN = 1800            # on the backup pool: see if the main one is back this often


class PoolQuiet(ConnectionError):
    """It was working and has gone quiet: try the same pool again first."""


class MainPoolBack(ConnectionError):
    """The main pool is working again: leave the backup one."""


KEEPALIVE = (("TCP_KEEPIDLE", 60), ("TCP_KEEPINTVL", 15), ("TCP_KEEPCNT", 4), ("TCP_USER_TIMEOUT", 120000))


def keep_checking(sock):
    """Have the Pi's own network code ask "still there?" when the line is silent, so a connection that
    was cut without a goodbye (router restarted, Wi-Fi dropped) is noticed in about two minutes."""
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
    for opt, v in KEEPALIVE:
        if hasattr(socket, opt):
            try:
                sock.setsockopt(socket.IPPROTO_TCP, getattr(socket, opt), v)
            except OSError:
                pass


def pool_works(hostport, user, wait=20):
    """Is this pool giving out work right now? Asks on a line of its own."""
    host, port = hostport.rsplit(":", 1)
    end = time.monotonic() + wait
    try:
        with socket.create_connection((host, int(port)), timeout=wait) as s:
            for i, (method, params) in enumerate((("mining.subscribe", ["btc-lotto/1.0"]), ("mining.authorize", [user, "x"]))):
                s.sendall((json.dumps({"id": i + 1, "method": method, "params": params}) + "\n").encode())
            buf = b""
            while time.monotonic() < end and len(buf) < 1 << 20:
                s.settimeout(max(0.1, end - time.monotonic()))
                data = s.recv(65536)
                if not data:
                    return False
                buf += data
                if any(json.loads(ln).get("method") == "mining.notify" for ln in buf.split(b"\n")[:-1] if ln.strip()):
                    return True
    except (OSError, ValueError, AttributeError):
        pass
    return False


HISTORY_EVERY = 600          # seconds between chart points
HISTORY_POINTS = 150         # a bit over 24 hours

class Miner:
    def __init__(self, cfg):
        m = cfg["miner"]
        self.address = m["address"].strip()
        self.user = self.address + "." + m.get("worker", "lotto").strip()
        self.pools = [p.strip() for p in m.get("pools", "public-pool.io:21496").split(",") if p.strip()]
        self.threads = max(1, min(os.cpu_count() or 1, m.getint("threads", fallback=os.cpu_count() or 1)))
        self.temp_limit = m.getfloat("temp_limit", fallback=75.0)
        self.state_dir = cfg.get("paths", "state_dir", fallback="/var/lib/btc-lotto")
        self.stats_dir = cfg.get("paths", "stats_dir", fallback=self.state_dir)
        os.makedirs(self.state_dir, exist_ok=True)
        os.makedirs(self.stats_dir, exist_ok=True)
        self.conf_path, self.conf_mtime, self.conf_snapshot = None, None, None
        self.best_path = os.path.join(self.state_dir, "best.json")
        self.best, wrong = records.load(self.best_path)
        if wrong:
            log.warning("the saved records were damaged: %s", wrong if wrong != "damaged" else "starting again (and asking the other Dockies)")
        self.base = dict(self.best)
        self.unsaved = None              # since when the records couldn't be saved to the card
        self.handed_at = None
        self.started = time.time()
        self.hash_total = 0
        self.rate = 0.0
        self.rate_window = []
        self.accepted = self.rejected = 0
        self.best_session = 0.0
        self.pool_diff = 1.0
        self.net_diff = 0.0
        self.pool = ""
        self.connected = False
        self.block_found = bool(self.best["blocks"])        # a win is remembered for ever
        self.last_share = None
        self.new_best_at = 0
        self.gen = 0
        self.oldest = self.line = 0      # finds from work older than this: no use to the pool / from an earlier connection
        self.job = None
        self.job_at = self.connected_at = self.main_at = 0.0     # steady clock, not the time of day
        self.main_back = False
        self.want_fast = m.get("engine", "fast").strip().lower() != "python"      # on unless switched off
        self.engine, self.gain = "python", 1.0
        self.en1, self.en2_size = "", 4
        self.en2_counter = 0
        self.sock = None
        self.buf = b""
        self.msg_id = 10
        self.pending = {}
        self.results = mp.Queue()
        self.paused = []
        self.pipes = []
        self.procs = []
        self.active = self.threads
        self.cap = self.threads          # cores to use: fewer than the setting only if that's faster (weak power)
        self.lows = []                   # the last minute of low-power readings
        self.trial = None                # {"at", "seen": {cores: speed}} while finding the best number of cores
        self.next_trial = 0
        self.power = ""                  # "", "low", or "saving" (resting cores because it's faster that way)
        self.temp = None
        self.stop = False
        self.history = self._load_history()

    # ---------- persistence ----------
    def lifetime(self):
        """Lifetime totals = what was saved before this run + this run."""
        return {"total_hashes": self.base["total_hashes"] + self.hash_total,
                "shares": self.base["shares"] + self.accepted,
                "rejected": self.base["rejected"] + self.rejected,
                "uptime": self.base["uptime"] + (time.time() - self.started)}

    def _save_best(self):
        """Never lets a worn-out card stop the mining: the page says so instead."""
        self.best.update(self.lifetime())
        try:
            records.save(self.best_path, self.best)
            self.unsaved = None
        except OSError as e:
            if not self.unsaved:
                log.error("couldn't save the records to the card: %s", e)
            self.unsaved = self.unsaved or time.time()

    def take_back(self):
        """Copies of this Pi's records that the other Dockies kept (web.py collects them): carry on from those."""
        try:
            at = os.stat(HANDED).st_mtime_ns
        except OSError:
            return
        if at == self.handed_at:
            return
        self.handed_at = at
        for r in records.handed(HANDED):
            now = dict(self.best, **self.lifetime())
            new = records.carry_on(now, r)
            if not new:
                continue
            for k in records.SUMS:
                self.base[k] += new[k] - now[k]
            self.best = new
            self.block_found = bool(new["blocks"])
            self._save_best()
            log.info("carried on from the copy another Dockie kept: %d guesses in all", new["total_hashes"])

    def _load_history(self):
        try:
            with open(os.path.join(self.state_dir, "history.json")) as f:
                h = json.load(f)
            return [x for x in h if isinstance(x, list) and len(x) == 3][-HISTORY_POINTS:]
        except Exception:
            return []

    def _sample_history(self):
        """Every 10 minutes note the speed and temperature, for the web page's 24-hour chart."""
        now = time.time()
        if self.history and now - self.history[-1][0] < HISTORY_EVERY:
            return
        if not self.rate:
            return
        self.history.append([int(now), round(self.rate), round(self.temp, 1) if self.temp else None])
        self.history = [x for x in self.history if now - x[0] < 86400 + HISTORY_EVERY][-HISTORY_POINTS:]
        tmp = os.path.join(self.state_dir, "history.json.tmp")
        try:
            with open(tmp, "w") as f:
                json.dump(self.history, f)
            os.replace(tmp, os.path.join(self.state_dir, "history.json"))
        except OSError:
            pass

    def write_stats(self):
        self._sample_history()
        s = {
            "history": self.history,
            "time": time.time(), "uptime": time.time() - self.started, "hashrate": self.rate,
            "hashes": self.hash_total, "threads": self.threads, "active_threads": self.active,
            "power": self.power, "engine": "fast" if self.engine != "python" else "python",
            "engine_wanted": "fast" if self.want_fast else "python", "engine_gain": round(self.gain, 1),
            "accepted": self.accepted, "rejected": self.rejected, "pool": self.pool,
            "connected": self.connected, "pool_difficulty": self.pool_diff, "network_difficulty": self.net_diff,
            "best_difficulty": self.best["diff"], "best_when": self.best["when"],
            "best_session": self.best_session, "new_best_at": self.new_best_at,
            "last_share": self.last_share, "block_found": self.block_found, "temp": self.temp,
            "blocks": len(self.best["blocks"]), "block_when": self.best["blocks"][-1]["when"] if self.best["blocks"] else None,
            "born": self.best["born"], "bests_count": self.best["bests"],
            "life": self.best["life"], "was": self.best["was"], "restored": self.best.get("restored"), "unsaved": self.unsaved,
            "block_list": [[w["when"], w.get("diff", 0)] for w in self.best["blocks"]],
            "blocks_copied": sum(1 for w in self.best["blocks"] if w.get("copied")),
            "lifetime_hashes": self.lifetime()["total_hashes"], "lifetime_shares": self.lifetime()["shares"],
            "lifetime_rejected": self.lifetime()["rejected"], "lifetime_uptime": self.lifetime()["uptime"],
        }
        tmp = os.path.join(self.stats_dir, "stats.json.tmp")
        with open(tmp, "w") as f:
            json.dump(s, f)
        os.chmod(tmp, 0o644)
        os.replace(tmp, os.path.join(self.stats_dir, "stats.json"))

    # ---------- workers ----------
    def start_workers(self):
        if self.want_fast:
            self.engine, self.gain = pick_engine()
            log.info("guessing with %s (%.1f times the speed of plain Python)", self.engine, self.gain)
        for i in range(self.threads):
            a, b = mp.Pipe()
            p = mp.Value("b", 0)
            pr = mp.Process(target=worker, args=(i, b, self.results, p, self.engine), daemon=True)
            pr.start()
            self.pipes.append(a)
            self.paused.append(p)
            self.procs.append(pr)

    def give_work(self, i):
        if not self.job:
            return
        en2 = self.en2_counter.to_bytes(self.en2_size, "little").hex()
        self.en2_counter = (self.en2_counter + 1) % (1 << (8 * self.en2_size))
        self.pipes[i].send({"gen": self.gen, "job_id": self.job["job_id"], "en2": en2,
                            "ntime": self.job["ntime"], "prefix": header_prefix(self.job, self.en1, en2),
                            "floor": min(self.pool_diff, self.best_session, self.net_diff or 0.0)})

    def give_all(self):
        for i in range(self.threads):
            self.give_work(i)

    # ---------- stratum ----------
    def send(self, method, params):
        self.msg_id += 1
        self.sock.sendall((json.dumps({"id": self.msg_id, "method": method, "params": params}) + "\n").encode())
        return self.msg_id

    def connect(self, hostport):
        host, port = hostport.rsplit(":", 1)
        log.info("connecting to %s", hostport)
        self.sock = socket.create_connection((host, int(port)), timeout=30)
        keep_checking(self.sock)
        self.sock.settimeout(0.2)
        self.buf = b""
        self.pool = hostport
        self.job = None
        self.oldest = self.line = self.gen + 1     # work from the last connection can't be handed in on this one
        self.connected_at = self.main_at = time.monotonic()
        self.main_back = False
        sub = self.send("mining.subscribe", ["btc-lotto/1.0"])
        auth = self.send("mining.authorize", [self.user, "x"])
        self.pending = {sub: "subscribe", auth: "authorize"}

    def handle(self, msg):
        mid, method = msg.get("id"), msg.get("method")
        if method == "mining.notify":
            p = msg["params"]
            fresh = not self.job or p[1] != self.job["prevhash"] or bool(p[8])
            self.job_at = time.monotonic()
            self.job = {"job_id": p[0], "prevhash": p[1], "coinb1": p[2], "coinb2": p[3], "branch": p[4],
                        "version": p[5], "nbits": p[6], "ntime": p[7]}
            self.net_diff = DIFF1 / nbits_to_target(p[6])
            self.gen += 1                         # always switch to the newest job...
            if fresh:                             # ...but if the block is the same one, what was found
                self.oldest = self.gen            # on the job before still counts
            self.give_all()
        elif method == "mining.set_difficulty":
            self.pool_diff = float(msg["params"][0])
            log.info("pool difficulty %g", self.pool_diff)
        elif method in ("client.reconnect", "mining.set_extranonce"):
            if method == "mining.set_extranonce":
                self.en1, self.en2_size = msg["params"][0], int(msg["params"][1])
        elif mid in self.pending:
            kind = self.pending.pop(mid)
            if kind == "subscribe" and msg.get("result"):
                self.en1, self.en2_size = msg["result"][1], int(msg["result"][2])
                self.connected = True
                log.info("subscribed (extranonce2 size %d)", self.en2_size)
            elif kind == "authorize":
                if not msg.get("result"):
                    log.error("pool refused the address %s: %s", self.address, msg.get("error"))
                    raise ConnectionError("authorize failed")
            elif kind == "submit":
                if msg.get("result"):
                    self.accepted += 1
                    self.last_share = time.time()
                    log.info("share accepted (%d)", self.accepted)
                else:
                    self.rejected += 1
                    log.warning("share rejected: %s", msg.get("error"))

    def read_pool(self):
        try:
            data = self.sock.recv(65536)
        except socket.timeout as e:
            if e.errno:                            # not "nothing yet": the line has died (see keep_checking)
                raise
            return
        if not data:
            raise ConnectionError("pool closed the connection")
        self.buf += data
        while b"\n" in self.buf:
            line, self.buf = self.buf.split(b"\n", 1)
            if line.strip():
                self.handle(json.loads(line))

    def check_pool(self, main):
        """Is this pool still giving us work? Guessing on an old block can't win, and a pool that has
        gone quiet (or a line that has died) looks just like one with nothing new to say."""
        now = time.monotonic()
        if not self.job:
            if now - self.connected_at > FIRST_JOB:
                raise ConnectionError(f"no work after {FIRST_JOB} seconds")
        elif now - self.job_at > QUIET:
            raise PoolQuiet(f"nothing new for {int(now - self.job_at)} seconds")
        if self.pool == main:
            return
        if self.main_back:
            raise MainPoolBack(f"{main} is working again")
        if now - self.main_at > MAIN_AGAIN:
            self.main_at = now
            threading.Thread(target=self.try_main, args=(main,), daemon=True).start()

    def try_main(self, main):
        if pool_works(main, self.user) and self.pool != main:
            self.main_back = True

    def on_result(self, r):
        kind = r[0]
        if kind == "hashes":
            self.hash_total += r[2]
            self.rate_window.append((time.time(), r[2]))
        elif kind == "exhausted":
            if r[2] == self.gen:
                self.give_work(r[1])
        elif kind == "find":
            _, idx, gen, job_id, en2, ntime, nonce, diff = r
            winner = self.net_diff and diff >= self.net_diff and gen >= self.line       # always hand one of these in
            try:                                 # to the pool first: a slow or broken card mustn't hold up a win
                if self.connected and (winner or (diff >= self.pool_diff and gen >= self.oldest)):
                    i = self.send("mining.submit", [self.user, job_id, en2, ntime, "%08x" % nonce])
                    self.pending[i] = "submit"
            finally:
                self.note_find(diff, job_id)

    def note_find(self, diff, job_id):
        self.best_session = max(self.best_session, diff)
        won = self.net_diff and diff >= self.net_diff
        if won:
            self.block_found = True
            self.best["blocks"].append({"when": time.time(), "diff": diff, "job": job_id})
            log.warning("!!! BLOCK-LEVEL SHARE FOUND (difficulty %.6g) !!!", diff)
        best = diff > self.best["diff"]
        if best:
            self.best.update(diff=diff, when=time.time(), bests=self.best["bests"] + 1)
            self.new_best_at = time.time()
            log.info("NEW PERSONAL BEST difficulty %.6g", diff)
        if won or best:
            self._save_best()

    def conf_changed(self):
        """True only when a *mining* setting changed (renaming or rotating the screen doesn't
        interrupt mining)."""
        if not self.conf_path:
            return False
        try:
            mt = os.path.getmtime(self.conf_path)
        except OSError:
            return False
        if mt == self.conf_mtime:
            return False
        self.conf_mtime = mt
        return miner_settings(self.conf_path) != self.conf_snapshot

    def thermal(self):
        try:
            with open("/sys/class/thermal/thermal_zone0/temp") as f:
                self.temp = int(f.read()) / 1000
        except Exception:
            self.temp = None
            return
        if self.temp > self.temp_limit and self.active > 1:
            self.active -= 1
            self.paused[self.active].value = 1
            log.warning("CPU %.0f C - easing off to %d thread(s)", self.temp, self.active)
        elif self.temp < self.temp_limit - 7 and self.active < self.cap:
            self.paused[self.active].value = 0
            self.active += 1

    def use_cores(self, n):
        self.cap = n
        for i, p in enumerate(self.paused):
            p.value = 0 if i < n else 1
        self.active = n

    def power_check(self, now):
        """Short of power, the Pi drops every core to its slowest speed. Resting a core or two can
        save enough for the rest to run flat out, so try it: measure all the cores, then one fewer at
        a time until the power holds up, and keep whichever was fastest."""
        low = low_power()
        if low is None:
            return
        self.lows = (self.lows + [low])[-6:]
        t = self.trial
        if t and self.active < self.cap:             # getting hot: that's more urgent, try again later
            self.end_trial(now + 3600)
        elif t and now - t["at"] >= STEP:
            t["seen"][self.cap] = self.rate
            if any(self.lows) and self.cap > 1:
                self.use_cores(self.cap - 1)
                t["at"], self.lows = now, []
            else:
                seen = t["seen"]
                best = max(seen, key=seen.get)
                if seen[best] < seen[self.threads] * 1.05:        # not worth it: use them all
                    best = self.threads
                self.trial, self.next_trial = None, now + TRY_AGAIN
                if best != self.cap:
                    self.use_cores(best)
                    self.lows = []
                if len(seen) > 1:
                    log.warning("low power - speed by cores %s: using %d",
                                {k: round(v) for k, v in seen.items()}, best)
        elif not t and now >= self.next_trial and self.threads > 1 and now - self.started > 120:
            if self.cap < self.threads or (sum(self.lows) >= 3 and self.active == self.cap):
                self.use_cores(self.threads)
                self.trial, self.lows = {"at": now, "seen": {}}, []
        if self.trial:
            self.power = self.power or "low"
        elif self.cap < self.threads:
            self.power = "saving"
        else:
            self.power = "low" if sum(self.lows) >= (1 if self.power else 3) else ""

    def end_trial(self, again):
        """Stop a test part-way (too hot, or the pool went away) and go back to all the cores."""
        if self.trial:
            self.trial, self.next_trial = None, again
            self.cap = self.threads

    def run(self):
        self._save_best()
        self.start_workers()
        backoff, pool_i = 5, 0
        last_stats = last_temp = 0
        last_save = time.time()
        while not self.stop:
            try:
                self.connect(self.pools[pool_i % len(self.pools)])
                backoff = 5
                while not self.stop:
                    self.read_pool()
                    self.check_pool(self.pools[0])
                    while not self.results.empty():
                        self.on_result(self.results.get_nowait())
                    now = time.time()
                    self.rate_window = [w for w in self.rate_window if now - w[0] < 60]
                    span = min(60, now - self.started)
                    self.rate = sum(w[1] for w in self.rate_window) / span if span > 1 else 0
                    if now - last_temp > 10:
                        self.thermal()
                        self.power_check(now)
                        last_temp = now
                    if now - last_stats > 5:
                        self.take_back()
                        self.write_stats()
                        last_stats = now
                        if not all(p.is_alive() for p in self.procs):
                            log.error("a core stopped guessing - restarting")
                            self.stop = True
                    if self.conf_changed():
                        log.info("settings changed - restarting to use them")
                        self.stop = True
                    if now - last_save > 300:
                        self._save_best()
                        last_save = now
            except (OSError, ConnectionError, ValueError) as e:
                again = isinstance(e, (PoolQuiet, MainPoolBack))       # straight away, no waiting
                log.warning("%s: %s - %s", self.pool or "pool problem", e, "reconnecting" if again else f"retrying in {backoff}s")
                self.connected = False
                self.job = None
                self.end_trial(time.time() + 300)
                self.write_stats()
                try:
                    self.sock and self.sock.close()
                except OSError:
                    pass
                if again:
                    pool_i = pool_i if isinstance(e, PoolQuiet) else 0
                    continue
                pool_i += 1
                end = time.time() + backoff
                while time.time() < end and not self.stop:
                    time.sleep(0.5)
                backoff = min(backoff * 2, 300)
        self._save_best()
        for p in self.pipes:
            p.send(None)


def miner_settings(path):
    c = configparser.ConfigParser()
    c.read(path)
    return {s: dict(c[s]) for s in ("miner", "paths") if c.has_section(s)}


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    path = sys.argv[1] if len(sys.argv) > 1 else "/etc/btc-lotto/btc-lotto.ini"
    stop = [False]
    signal.signal(signal.SIGTERM, lambda *_: stop.__setitem__(0, True))
    signal.signal(signal.SIGINT, lambda *_: stop.__setitem__(0, True))
    waited = False
    while not stop[0]:
        cfg = configparser.ConfigParser()
        mtime = os.path.getmtime(path) if os.path.exists(path) else None
        cfg.read(path)
        if cfg.has_section("miner") and cfg["miner"].get("address", "").strip():
            break
        if not waited:
            log.info("no Bitcoin address yet - add one on the settings page; waiting")
            waited = True
        time.sleep(5)
    if stop[0]:
        return
    m = Miner(cfg)
    m.conf_path, m.conf_mtime, m.conf_snapshot = path, mtime, miner_settings(path)

    def bye(*_):
        m.stop = True
    signal.signal(signal.SIGTERM, bye)
    signal.signal(signal.SIGINT, bye)
    m.run()


if __name__ == "__main__":
    main()
