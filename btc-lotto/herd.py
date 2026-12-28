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

The shared address (http://btc-lotto.local): exactly one awake Dockie answers at that name and
shows a "pick your Dockie" page. They agree who without any setup:
  * whoever already holds it keeps it (no flip-flopping);
  * if nobody holds it, the awake Dockie with the lowest id takes it, after listening for a bit;
  * if two ever hold it at once (say the Wi-Fi split and rejoined), the higher id lets go;
  * nobody takes it while a Dockie that is actually *called* btc-lotto has been heard from in the
    last 15 minutes - that one answers by itself, and a second claim would knock it off its name.
The name is published with avahi (avahi-publish), and only counted as held once avahi says it is
established. If avahi is missing or the claim fails, the Dockie simply doesn't hold it and tries
again in 5 minutes. Nothing here can be told what to do by another machine.
"""
import ipaddress, json, os, re, secrets, select, shutil, socket, subprocess, threading, time

PORT = 54545
TARGETS = ["255.255.255.255"]      # the tests point this at 127.0.0.1
EVERY = 10                         # seconds between shouts
GONE = 90                          # not heard of for this long: shown as asleep
FORGET = 15 * 60                   # not heard of for this long: dropped from the list
MAX_PEERS = 16
MAX_PACKET = 600
GRACE = 25                         # listen this long after starting before claiming the shared name
BACKOFF = 300                      # after a failed claim, wait this long before trying again
PUBLISH = ["avahi-publish", "-a", "-R"]   # the tests swap in a stand-in
LABEL = re.compile(r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$")
SPARK = 12                         # hourly speeds shared for the little trend line
STATES = ("mining", "looking", "stopped")
POWER = ("low", "saving")          # short of power; or resting some cores because of it
MOODS = ("work", "happy", "proud", "party", "hot", "sleepy", "lost", "lucky", "grumpy", "glum")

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


def my_host():
    """This Pi's own name (the part before .local), if it's a sensible one."""
    h = socket.gethostname().split(".")[0].strip().lower()
    return h if LABEL.match(h) else ""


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
    host = m.get("host")
    host = host.lower() if isinstance(host, str) and LABEL.match(host.lower()) else ""
    cores = m.get("cores")
    cores = [int(_num(cores[0], 256)), int(_num(cores[1], 256))] if isinstance(cores, list) and len(cores) == 2 else None
    hist = m.get("hist")
    hist = [None if x is None else _num(x) for x in hist[:SPARK]] if isinstance(hist, list) else []
    state = m.get("state") if m.get("state") in STATES else ""
    md = m.get("mood") if isinstance(m.get("mood"), str) and m.get("mood") in MOODS else ""
    return {"id": pid, "ip": ip, "name": name or "Dockie", "v": ver, "host": host,
            "temp": _num(m.get("temp"), 150) or None, "lim": _num(m.get("lim"), 150) or None,
            "cores": cores, "power": m.get("power") if m.get("power") in POWER else "", "state": state, "mood": md, "hist": hist,
            "pool": _clean(m.get("pool"), ".-_", 24), "pico": parse_pico(m.get("pico")),
            "lead": m.get("lead") is True or m.get("lead") == 1, "can": m.get("can") is True or m.get("can") == 1,
            "rate": _num(m.get("rate")), "total": _num(m.get("total")), "best": _num(m.get("best")),
            "up": _num(m.get("up"), 1e10), "won": 1 if m.get("won") else 0, "seen": time.time()}


def spark(history, now=None, hours=SPARK):
    """Average speed for each of the last few hours (oldest first; None where nothing was recorded)."""
    now = now or time.time()
    out = []
    for k in range(hours, 0, -1):
        lo, hi = now - k * 3600, now - (k - 1) * 3600
        v = [h[1] for h in history or [] if isinstance(h, (list, tuple)) and len(h) > 1
             and isinstance(h[0], (int, float)) and lo <= h[0] < hi and isinstance(h[1], (int, float))]
        out.append(round(sum(v) / len(v)) if v else None)
    return out


def state_of(st):
    if st.get("connected"):
        return "mining"
    if st.get("stale") or not st.get("time"):
        return "stopped"
    return "looking"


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


# ---- "update all": one Dockie asks the rest to install the official update now ----
# The request carries nothing but "please update": each Dockie then fetches the same published
# version it would have installed by itself overnight. It is only listened to from the home
# network, from a Dockie we already know, and at most once every ten minutes.
ASK_EVERY = 600
_ask = {"at": 0.0, "by": "", "hook": None}


def update_asked():
    """When an "update all" last went round (0 if never), and who asked."""
    return _ask["at"], _ask["by"]


def parse_ask(data, ip):
    if len(data) > 200 or not _from_home_network(ip):
        return None
    try:
        m = json.loads(data.decode("utf-8", "strict"))
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(m, dict) or m.get("dockie") != 2 or m.get("ask") != "update":
        return None
    pid = m.get("id")
    if not (isinstance(pid, str) and len(pid) == 16 and all(c in "0123456789abcdef" for c in pid)):
        return None
    return pid


def _heard_ask(pid):
    now = time.time()
    with _lock:
        peer = _peers.get(pid)
    if pid == _me or not peer or now - peer["seen"] > GONE or now - _ask["at"] < ASK_EVERY:
        return False
    _ask.update(at=now, by=peer["name"])
    if _ask["hook"]:
        try:
            _ask["hook"]()
        except Exception:
            pass
    return True


def _send_soon(data, times=3):
    def go():
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            for _ in range(times):
                try:
                    for t in TARGETS:
                        s.sendto(data, (t, PORT))
                except OSError:
                    pass
                if times > 1:
                    time.sleep(1.5)
            s.close()
        except OSError:
            pass
    threading.Thread(target=go, daemon=True).start()


def ask_update(name="this Dockie"):
    """Tell every Dockie on the home network to update now. Sent a few times, as UDP can get lost."""
    _ask.update(at=time.time(), by=name)
    _send_soon(json.dumps({"dockie": 2, "ask": "update", "id": _me}, separators=(",", ":")).encode())


# ---- one win-alert channel for all your Dockies ----
# A Dockie whose owner has saved the win alert tells the others its channel name now and then.
# Another Dockie takes it on only if it pays into the same Bitcoin address ("own" is a scrambled
# form of the address, never the address itself) and the sender's setting is newer than its own.
ALERT_EVERY = 60
TOPIC = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
_al = {"get": None, "hook": None}
_owners = {}                       # id -> scrambled address, for telling our own Dockies from a guest's


def alert_packet():
    try:
        a = _al["get"]() if _al["get"] else None
    except Exception:
        a = None
    if not a or not a.get("own") or not a.get("at") or not TOPIC.match(a.get("topic") or ""):
        return None
    return json.dumps({"dockie": 2, "ask": "alert", "id": _me, "topic": a["topic"], "on": 1 if a.get("on") else 0,
                       "at": int(a["at"]), "own": a["own"]}, separators=(",", ":")).encode()


def parse_alert(data, ip):
    if len(data) > MAX_PACKET or not _from_home_network(ip):
        return None
    try:
        m = json.loads(data.decode("utf-8", "strict"))
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(m, dict) or m.get("dockie") != 2 or m.get("ask") != "alert":
        return None
    pid, topic, own, at = m.get("id"), m.get("topic"), m.get("own"), m.get("at")
    if not (isinstance(pid, str) and len(pid) == 16 and all(c in "0123456789abcdef" for c in pid)):
        return None
    if not (isinstance(topic, str) and TOPIC.match(topic)):
        return None
    if not (isinstance(own, str) and len(own) == 16 and all(c in "0123456789abcdef" for c in own)):
        return None
    if isinstance(at, bool) or not isinstance(at, int) or at <= 0 or at > time.time() + 300:
        return None
    return {"id": pid, "topic": topic, "on": m.get("on") in (1, True), "at": at, "own": own}


def _heard_alert(a):
    with _lock:
        peer = _peers.get(a["id"])
    if a["id"] == _me or not peer or time.time() - peer["seen"] > GONE or not _al["hook"]:
        return False
    with _lock:
        _owners.pop(a["id"], None)
        _owners[a["id"]] = a["own"]
        while len(_owners) > MAX_PEERS:
            _owners.pop(next(iter(_owners)))
    try:
        return bool(_al["hook"](a["topic"], a["on"], a["at"], a["own"]))
    except Exception:
        return False


# ---- each Dockie keeps a copy of the others' records (records.py has the how and why) ----
RECORDS_EVERY = 60
_rec = {"get": None, "hook": None}


def parse_records(data, ip):
    """A message about records, if it's the right shape. Whether to believe it is for on_records to say."""
    if len(data) > MAX_PACKET or not _from_home_network(ip):
        return None
    try:
        m = json.loads(data.decode("utf-8", "strict"))
    except (ValueError, UnicodeDecodeError, RecursionError):
        return None
    if not isinstance(m, dict) or m.get("dockie") != 2 or m.get("ask") not in ("keep", "back"):
        return None
    pid = m.get("id")
    return m if isinstance(pid, str) and re.fullmatch(r"[0-9a-f]{16}", pid) else None


def _heard_records(m):
    with _lock:
        peer = _peers.get(m["id"])
    if m["id"] == _me or not peer or time.time() - peer["seen"] > GONE or not _rec["hook"]:
        return
    try:
        for data in _rec["hook"](m) or []:
            _send_soon(data, times=1)
    except Exception:
        pass


def owned_by(own):
    """The Dockies (heard from lately) that pay into the same address as us."""
    with _lock:
        mine = {i for i, o in _owners.items() if own and o == own}
    return [p for p in peers() if p["id"] in mine]


def not_owned_by(own):
    with _lock:
        return [i for i, o in _owners.items() if o != own]


def tell_alert():
    """Tell the other Dockies the win-alert setting straight away (after it's saved)."""
    data = alert_packet()
    if data:
        _send_soon(data)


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
        elif not p:
            pid = parse_ask(data, addr[0])
            if pid:
                _heard_ask(pid)
            else:
                a = parse_alert(data, addr[0])
                m = None if a else parse_records(data, addr[0])
                if a:
                    _heard_alert(a)
                elif m:
                    _heard_records(m)
    s.close()


def pico_packet(p):
    """A Pico display on this Dockie, for the hello: [screen type, program version, upside down, seconds
    since its last picture]. 0 when there's none."""
    if not p:
        return 0
    if not isinstance(p, dict):
        return 1
    age = time.time() - p["shown"] if _num(p.get("shown")) else -1
    return [_clean(p.get("kind"), "", 4), _clean(p.get("fw"), ".", 8), 1 if p.get("flip") else 0,
            int(min(max(age, -1), 1e7))]


def parse_pico(v):
    """The other side of pico_packet: a dict (maybe empty, from a v2.6 Dockie) or None."""
    if v == 1 or v is True:
        return {}
    if isinstance(v, list) and len(v) == 4:
        age = _num(v[3], 1e7) if isinstance(v[3], (int, float)) and v[3] >= 0 else None
        return {"kind": _clean(v[0], "", 4).lower(), "fw": _clean(v[1], ".", 8), "flip": v[2] == 1,
                "shown": time.time() - age if age is not None else 0}
    return None


def hello_for(st, name, version):
    """The packet this Dockie shouts: its stats, kept under MAX_PACKET so older Dockies still read it."""
    try:
        from moods import mood
        md = mood(st)
    except Exception:
        md = ""
    m = {"dockie": 1, "id": _me, "name": name[:12], "v": version,
         "rate": round(_num(st.get("hashrate")), 1),
         "total": round(_num(st.get("lifetime_hashes"))),
         "best": round(_num(st.get("best_difficulty")), 3),
         "up": round(_num(st.get("uptime"), 1e10)),
         "won": 1 if st.get("block_found") else 0,
         "host": my_host(), "lead": 1 if shared_status()["held"] else 0,
         "can": 1 if _shared["can"] else 0,
         "temp": round(_num(st.get("temp"), 150), 1) or None, "lim": round(_num(st.get("temp_limit"), 150)) or None,
         "cores": [int(_num(st.get("active_threads"), 256)), int(_num(st.get("threads"), 256))],
         "power": st.get("power") if st.get("power") in POWER else "",
         "state": state_of(st), "mood": md if md in MOODS else "",
         "pico": pico_packet(st.get("pico")),
         "pool": (st.get("pool") or "").split(":")[0][:24],
         "hist": spark(st.get("history"))}
    data = json.dumps(m, separators=(",", ":")).encode()
    while len(data) > MAX_PACKET and m["hist"]:          # never too big for an older Dockie to read
        m["hist"] = m["hist"][1:]
        data = json.dumps(m, separators=(",", ":")).encode()
    return data


def _shout(stop, get_stats, get_name, version, snap_path):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    told, kept = 0.0, time.monotonic() - RECORDS_EVERY + 2 * EVERY        # (let them get to know us first)
    while not stop.is_set():
        if _rec["get"] and time.monotonic() - kept >= RECORDS_EVERY:
            kept = time.monotonic()
            try:
                for data in _rec["get"]() or []:
                    for t in TARGETS:
                        s.sendto(data, (t, PORT))
            except Exception:
                pass
        if time.time() - told >= ALERT_EVERY:
            told = time.time()
            al = alert_packet()
            for t in (TARGETS if al else ()):
                try:
                    s.sendto(al, (t, PORT))
                except OSError:
                    pass
        st = {}
        try:
            st = get_stats() or {}
        except Exception:
            pass
        msg = hello_for(st, get_name(), version)
        for t in TARGETS:
            try:
                s.sendto(msg, (t, PORT))
            except OSError:
                pass
        if snap_path:
            snapshot(snap_path, st, get_name(), version)
        stop.wait(EVERY)
    s.close()


# ---------------- the shared address ----------------
_shared = {"name": None, "held": False, "can": False, "why": "off", "proc": None, "ip": None, "retry": 0.0}


def decide(me, host, name, holding, others):
    """Should this Dockie hold the shared name? Returns (yes/no, why). Pure, so it can be tested."""
    if not name:
        return False, "off"
    if host == name:
        return False, "native"                       # we ARE btc-lotto: answer as ourselves
    if any(p.get("host") == name for p in others):
        return False, "taken"                        # a Dockie called that is about: leave it be
    awake = [p for p in others if not p.get("asleep")]
    holders = [p for p in awake if p.get("lead")]
    if holding:
        if any(p["id"] < me for p in holders):
            return False, "handover"                 # two of us: the lower id keeps it
        return True, "holding"
    if holders:
        return False, "other"
    lowest = min([p["id"] for p in awake if p.get("can")] + [me])
    return (lowest == me), ("mine" if lowest == me else "other")


def my_ip():
    """The address other machines on the home network reach this Pi at."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.254.254.254", 1))             # nothing is sent: this just picks the route
        ip = s.getsockname()[0]
        return ip if _from_home_network(ip) and not ip.startswith("127.") else None
    except OSError:
        return None
    finally:
        s.close()


def _release():
    p = _shared["proc"]
    if p:
        try:
            p.terminate()
            p.wait(5)
        except Exception:
            try:
                p.kill()
            except Exception:
                pass
    with _lock:
        _shared.update(proc=None, held=False, ip=None)


def _claim(name, ip):
    """Ask avahi to answer NAME.local with our address. Held only once avahi says it's established."""
    try:
        p = subprocess.Popen(PUBLISH + [name + ".local", ip], stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    except OSError:
        return False
    with _lock:
        _shared["proc"] = p
    want = f"Established under name '{name}.local'"
    end = time.time() + 8
    while time.time() < end:
        ready, _, _ = select.select([p.stderr], [], [], max(0.0, end - time.time()))
        line = p.stderr.readline() if ready else ""
        if want in line:
            with _lock:
                _shared.update(held=True, ip=ip)
            return True
        if not ready or not line or p.poll() is not None:
            break
    _release()
    return False


def _steward(stop, get_shared, started):
    me, host = _me, my_host()
    while not stop.wait(EVERY / 2):
        name = None
        try:
            name = get_shared()
        except Exception:
            pass
        name = name if isinstance(name, str) and LABEL.match(name) else None
        have_tool = bool(shutil.which(PUBLISH[0]))
        now = time.time()
        with _lock:
            _shared["name"] = name
            _shared["can"] = bool(name) and have_tool and host != name and now >= _shared["retry"]
            proc = _shared["proc"]
        if proc and proc.poll() is not None:             # avahi-publish stopped by itself
            _release()
            with _lock:
                _shared["retry"] = now + BACKOFF
            continue
        want, why = decide(me, host, name, _shared["held"], peers())
        if name and not have_tool:
            want, why = False, "no-avahi"
        elif want and not _shared["held"] and (now - started < GRACE or now < _shared["retry"]):
            want, why = False, "waiting"
        if want:
            ip = my_ip()
            if _shared["held"] and ip == _shared["ip"]:
                pass
            else:
                if _shared["held"]:
                    _release()                           # our address changed: say the new one
                if not ip or not _claim(name, ip):
                    with _lock:
                        _shared["retry"] = time.time() + BACKOFF
                    why = "clash" if ip else "no-network"
        elif _shared["held"] or _shared["proc"]:
            _release()
        with _lock:
            _shared["why"] = "holding" if _shared["held"] else why
    _release()


def shared_status():
    """For the web page: the shared name, whether we hold it, and which awake Dockie does."""
    with _lock:
        st = {k: _shared[k] for k in ("name", "held", "why")}
    holder = None if st["held"] else next((p for p in peers() if p.get("lead") and not p["asleep"]), None)
    st["holder"] = holder["name"] if holder else None
    return st


def start(get_stats, get_name, state_dir, version="?", snap_path=None, get_shared=None, on_update=None,
          get_alert=None, on_alert=None, get_records=None, on_records=None):
    """Begin shouting and listening (and, given get_shared, looking after the shared address).
    Returns the stop flag (set it to stop)."""
    my_id(state_dir)
    _ask["hook"] = on_update
    _al.update(get=get_alert, hook=on_alert)
    _rec.update(get=get_records, hook=on_records)
    stop = threading.Event()
    jobs = [lambda: _listen(stop), lambda: _shout(stop, get_stats, get_name, version, snap_path)]
    if get_shared:
        started = time.time()
        jobs.append(lambda: _steward(stop, get_shared, started))
    for fn in jobs:
        t = threading.Thread(target=fn, daemon=True)
        t.start()
    return stop
