"""The herd: Dockies on the same home network find each other and add up what they're doing.

Every 10 seconds each Dockie shouts one small line on the local network (UDP broadcast, port
54545) saying its name, speed and totals, and listens for the others. That's all it is:

  * nothing leaves your home network, and nothing is sent to the internet;
  * it only ever says "here I am", it can't be told to do anything, so a message from another
    machine can't change a setting, start a program or touch your wallet;
  * anything that arrives is treated as junk until it has been checked (right shape, sensible
    numbers, from a home-network address), and at most 16 Dockies are remembered.

Mining itself is unchanged: each Dockie still guesses on its own. Two Dockies simply means twice
as many guesses a second, all paying into the same Bitcoin address.
"""
import ipaddress, json, os, secrets, socket, threading, time

PORT = 54545
TARGETS = ["255.255.255.255"]      # the tests point this at 127.0.0.1
EVERY = 10                         # seconds between shouts
GONE = 90                          # not heard of for this long: shown as asleep
FORGET = 15 * 60                   # not heard of for this long: dropped from the list
MAX_PEERS = 16
MAX_PACKET = 600

_lock = threading.Lock()
_peers = {}                        # id -> dict
_me = None


def my_id(state_dir):
    """A short random id that stays the same across restarts, so renaming doesn't make a twin."""
    global _me
    if _me:
        return _me
    path = os.path.join(state_dir, "herd-id")
    try:
        with open(path) as f:
            v = f.read().strip()
        if len(v) == 16 and all(c in "0123456789abcdef" for c in v):
            _me = v
            return _me
    except OSError:
        pass
    _me = secrets.token_hex(8)
    try:
        os.makedirs(state_dir, exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w") as f:
            f.write(_me)
        os.replace(tmp, path)
    except OSError:
        pass
    return _me


def _num(v, cap=1e21):
    """A number we're willing to believe: finite, not negative, not silly."""
    try:
        f = float(v)
    except (TypeError, ValueError):
        return 0.0
    if f != f or f in (float("inf"), float("-inf")) or f < 0 or f > cap:
        return 0.0
    return f


def _clean(v, also="", cap=12):
    """Keep the leading run of sensible characters, drop the rest - a name is just a name."""
    if not isinstance(v, str):
        return ""
    out = []
    for ch in v.strip()[:cap * 2]:
        if ch.isalnum() or ch in also:
            out.append(ch)
        else:
            break
    return "".join(out).strip()[:cap]


def _from_home_network(ip):
    try:
        a = ipaddress.ip_address(ip.split("%")[0])
    except ValueError:
        return False
    if getattr(a, "ipv4_mapped", None):
        a = a.ipv4_mapped
    return a.is_private or a.is_loopback or a.is_link_local


def parse(data, ip):
    """Turn a received packet into a peer, or None if it isn't a Dockie saying hello."""
    if len(data) > MAX_PACKET or not _from_home_network(ip):
        return None
    try:
        m = json.loads(data.decode("utf-8", "strict"))
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(m, dict) or m.get("dockie") != 1:
        return None
    pid = m.get("id")
    if not (isinstance(pid, str) and len(pid) == 16 and all(c in "0123456789abcdef" for c in pid)):
        return None
    name = _clean(m.get("name"), " -_", 12) or "Dockie"
    ver = _clean(m.get("v"), ".", 8) or "?"
    return {"id": pid, "ip": ip, "name": name or "Dockie", "v": ver,
            "rate": _num(m.get("rate")), "total": _num(m.get("total")), "best": _num(m.get("best")),
            "up": _num(m.get("up"), 1e10), "won": 1 if m.get("won") else 0, "seen": time.time()}


def remember(peer):
    with _lock:
        _peers[peer["id"]] = peer
        now = time.time()
        for k in [k for k, v in _peers.items() if now - v["seen"] > FORGET]:
            _peers.pop(k)
        while len(_peers) > MAX_PEERS:                 # keep the ones heard from most recently
            _peers.pop(min(_peers, key=lambda k: _peers[k]["seen"]))


def peers(include_asleep=True):
    now = time.time()
    with _lock:
        out = [dict(p, asleep=now - p["seen"] > GONE) for p in _peers.values()]
    return sorted((p for p in out if include_asleep or not p["asleep"]), key=lambda p: p["name"].lower())


def totals(own):
    """Own stats + every awake peer, as one herd."""
    live = [p for p in peers() if not p["asleep"]]
    return {"count": len(live) + 1,
            "rate": _num(own.get("hashrate")) + sum(p["rate"] for p in live),
            "total": _num(own.get("lifetime_hashes")) + sum(p["total"] for p in live),
            "won": (1 if own.get("block_found") else 0) + sum(p["won"] for p in live)}


def snapshot(path, own, name, version):
    """A small file the screen program reads, so it can show the herd too."""
    try:
        tmp = path + ".tmp"
        with open(tmp, "w") as f:
            json.dump({"when": time.time(), "me": {"name": name, "v": version,
                                                   "rate": _num(own.get("hashrate")),
                                                   "total": _num(own.get("lifetime_hashes"))},
                       "peers": [p for p in peers() if not p["asleep"]],
                       "totals": totals(own)}, f)
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except OSError:
        pass


def _listen(stop):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    if hasattr(socket, "SO_REUSEPORT"):
        try:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
        except OSError:
            pass
    try:
        s.bind(("", PORT))
    except OSError:
        return                                        # another program has the port: no herd
    s.settimeout(5.0)                                 # wake rarely: this runs beside the mining
    while not stop.is_set():
        try:
            data, addr = s.recvfrom(MAX_PACKET + 64)
        except socket.timeout:
            continue
        except OSError:
            time.sleep(1)
            continue
        p = parse(data, addr[0])
        if p and p["id"] != _me:                      # ignore our own shout coming back
            remember(p)
    s.close()


def _shout(stop, get_stats, get_name, version, snap_path):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    while not stop.is_set():
        st = {}
        try:
            st = get_stats() or {}
        except Exception:
            pass
        msg = json.dumps({"dockie": 1, "id": _me, "name": get_name()[:12], "v": version,
                          "rate": round(_num(st.get("hashrate")), 1),
                          "total": round(_num(st.get("lifetime_hashes"))),
                          "best": round(_num(st.get("best_difficulty")), 3),
                          "up": round(_num(st.get("uptime"), 1e10)),
                          "won": 1 if st.get("block_found") else 0}).encode()
        for t in TARGETS:
            try:
                s.sendto(msg, (t, PORT))
            except OSError:
                pass
        if snap_path:
            snapshot(snap_path, st, get_name(), version)
        stop.wait(EVERY)
    s.close()


def start(get_stats, get_name, state_dir, version="?", snap_path=None):
    """Begin shouting and listening. Returns the stop flag (set it to stop)."""
    my_id(state_dir)
    stop = threading.Event()
    for fn in (lambda: _listen(stop), lambda: _shout(stop, get_stats, get_name, version, snap_path)):
        t = threading.Thread(target=fn, daemon=True)
        t.start()
    return stop
