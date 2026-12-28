"""Records: what a Dockie has done in its whole life (guesses, closest guess, birthday, wins), kept safe.

Three layers, so a worn-out SD card or a power cut doesn't send it back to zero:

  1. two copies on its own card, each written in full before it takes the old one's place;
  2. a copy on every other Dockie at home that pays into the same Bitcoin address;
  3. a new card in the same Pi hears about those copies and carries on from the newest.

How a new card is recognised: "board" is a scrambled form of the Pi's own serial number, which
stays the same whatever card is in it. "life" is a random number made when a set of records begins.
A new card starts a new life on an old board, so the others send the old life back; it's added to
the new one once, and its number goes on the "was" list so it can never be added twice.

What travels is only these numbers and the Dockie's name, on the home network. Each message is
sealed with a key made from the Bitcoin address (which is never sent), so only your own Dockies can
write one. The worst a bad one could do is show a wrong total: it can't change a setting.
"""
import hashlib, hmac, json, os, re, secrets, threading, time

ID = re.compile(r"[0-9a-f]{16}")
SUMS = ("total_hashes", "shares", "rejected", "uptime")
CAP = 1e24
FRESH = 7 * 86400          # only a Dockie with less mining behind it than this can be a new card
SILENT = 600               # a life heard from this lately is still going on some other Pi: not up for grabs
GATHER = 130               # wait this long for every Dockie's copy to come in, then use the newest
WRITE_EVERY = 1800         # copies kept for others go to the card this often (sooner if it matters)
MAX_COPIES = 32
MAX_WAS = 50


def new_life():
    return secrets.token_hex(8)


def board_id():
    """This Pi's own number, scrambled. The same whatever card is in it; "" if it hasn't got one."""
    serial = ""
    for path in ("/sys/firmware/devicetree/base/serial-number", "/proc/device-tree/serial-number"):
        try:
            with open(path, "rb") as f:
                serial = f.read(64).decode("ascii", "ignore")
            break
        except OSError:
            pass
    if not serial:
        try:
            with open("/proc/cpuinfo") as f:
                m = re.search(r"^Serial\s*:\s*(\S+)", f.read(), re.M)
            serial = m.group(1) if m else ""
        except OSError:
            pass
    serial = serial.strip("\0 \n\t").lower().lstrip("0")
    return hashlib.sha256(("dockie-board:" + serial).encode()).hexdigest()[:16] if len(serial) >= 4 else ""


# ---------------- on its own card ----------------
def _ok(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= CAP       # (also says no to NaN)


def tidy(b):
    """Saved records with anything missing or nonsensical filled in, field by field."""
    out = dict(b)
    for k in SUMS + ("diff", "bests"):
        if not _ok(out.get(k)):
            out[k] = 0
    if not (_ok(out.get("born")) and out["born"]):
        out["born"] = time.time()
    if not _ok(out.get("when")):
        out["when"] = None
    out["blocks"] = [w for w in (out.get("blocks") if isinstance(out.get("blocks"), list) else [])
                     if isinstance(w, dict) and _ok(w.get("when"))]
    if not (isinstance(out.get("life"), str) and ID.fullmatch(out["life"])):
        out["life"] = new_life()
    was = out.get("was") if isinstance(out.get("was"), list) else []
    out["was"] = [w for w in was if isinstance(w, str) and ID.fullmatch(w)][-MAX_WAS:]
    return out


def _read(path):
    try:
        with open(path) as f:
            b = json.load(f)
        return b if isinstance(b, dict) else None
    except (OSError, ValueError, RecursionError):
        return None


def load(path):
    """-> (records, note). Uses whichever copy is whole and has done the most; note says what was wrong, if anything."""
    first, second = _read(path), _read(path + ".copy")
    damaged = first is None and os.path.exists(path)
    if damaged:
        try:
            os.replace(path, path + ".damaged")          # kept, in case anyone wants to look
        except OSError:
            pass
    whole = [b for b in (first, second) if b is not None]
    if not whole:
        return tidy({}), "damaged" if damaged else ""
    best = max(whole, key=lambda b: b["total_hashes"] if _ok(b.get("total_hashes")) else -1)
    return tidy(best), "second copy used" if best is second and first is None else ""


def write(path, data, mode=0o600):
    """Write a file so that a power cut leaves either the old one or the new one, never half of one."""
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f)
        f.flush()
        os.fsync(f.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, path)
    d = os.open(os.path.dirname(path) or ".", os.O_RDONLY)
    try:
        os.fsync(d)
    finally:
        os.close(d)


def save(path, b):
    """Both copies, one after the other. Raises OSError if either couldn't be written (after trying both)."""
    bad = None
    for p in (path, path + ".copy"):
        try:
            write(p, b)
        except OSError as e:
            bad = e
    if bad:
        raise bad


def carry_on(now, r):
    """The records to go on with, given a copy another Dockie kept - or None if it adds nothing."""
    if r["life"] in now["was"]:
        return None
    out = dict(now, blocks=list(now["blocks"]), was=list(now["was"]))
    have = {int(w["when"]) for w in out["blocks"]}
    wins = [{"when": w, "diff": d, "job": "", "copied": True} for w, d in r["blocks"] if w not in have]
    if r["life"] == now["life"]:                         # the same life, a little further on than this card knew
        if r["total_hashes"] <= now["total_hashes"] and r["diff"] <= now["diff"] and not wins:
            return None
        for k in SUMS + ("bests",):
            out[k] = max(now[k], r[k])
    else:                                                # a new card: the old life, plus what this one has done
        for k in SUMS:
            out[k] = now[k] + r[k]
        out["bests"] = r["bests"] + (1 if now["diff"] > r["diff"] else 0)
        out["born"] = min(r["born"], now["born"]) if now["was"] else r["born"]
        out["was"] = (out["was"] + [w for w in r["was"] if w not in out["was"]] + [r["life"]])[-MAX_WAS:]
        out["restored"] = {"at": time.time(), "name": r["name"], "total": r["total_hashes"]}
    if r["diff"] > now["diff"]:
        out["diff"], out["when"] = r["diff"], r["when"] or None
    out["blocks"] = sorted(out["blocks"] + wins, key=lambda w: w["when"])
    return out


# ---------------- what's sent to the others ----------------
def pack(st, name, board):
    """A Dockie's records as a short list, from its live stats. None if it hasn't any yet."""
    if not (st and isinstance(st.get("life"), str) and ID.fullmatch(st["life"])):
        return None
    n = lambda k: st[k] if _ok(st.get(k)) else 0
    wins = [[int(w[0]), float("%.10g" % w[1])] for w in (st.get("block_list") or [])[-3:]]
    name = re.sub(r"[^\w -]", "", name)[:12] or "Dockie"
    return [1, board, st["life"], name, int(n("lifetime_hashes")), int(n("lifetime_shares")), int(n("lifetime_rejected")),
            int(n("lifetime_uptime")), float("%.10g" % n("best_difficulty")), int(n("best_when")), int(n("bests_count")),
            int(n("born")), wins, [w for w in st.get("was") or [] if isinstance(w, str) and ID.fullmatch(w)][-4:]]


def unpack(r):
    """The other way round, trusting nothing. None if any of it isn't right."""
    if not (isinstance(r, list) and len(r) == 14 and r[0] == 1):
        return None
    _, board, life, name, *nums, wins, was = r
    if not (isinstance(board, str) and (board == "" or ID.fullmatch(board)) and isinstance(life, str) and ID.fullmatch(life)):
        return None
    if not (isinstance(name, str) and re.fullmatch(r"[\w -]{1,12}", name)) or not all(_ok(v) for v in nums):
        return None
    total, shares, rejected, uptime, diff, when, bests, born = nums
    soon = time.time() + 86400
    if not (born and born < soon and when < soon and isinstance(wins, list) and len(wins) <= 3 and isinstance(was, list) and len(was) <= 4):
        return None
    if not all(isinstance(w, list) and len(w) == 2 and _ok(w[0]) and _ok(w[1]) and w[0] < soon for w in wins):
        return None
    if not all(isinstance(w, str) and ID.fullmatch(w) for w in was) or life in was:
        return None
    return {"board": board, "life": life, "name": name, "total_hashes": total, "shares": shares, "rejected": rejected,
            "uptime": uptime, "diff": diff, "when": when, "bests": bests, "born": born,
            "blocks": [(int(w), d) for w, d in wins], "was": was}


def seal(address, kind, r):
    key = hashlib.sha256(("dockie-records:" + address).encode()).digest()
    return hmac.new(key, (kind + json.dumps(r, separators=(",", ":"))).encode(), hashlib.sha256).hexdigest()[:32]


def message(kind, me, r, address, has=(), limit=600):
    """kind: "keep" (please keep this copy of mine) or "back" (here's the copy I kept of yours)."""
    has = [h[:8] for h in has]                           # the copies this Dockie holds, so the others know theirs are safe
    while True:
        m = {"dockie": 2, "ask": kind, "id": me, "r": r, "has": has, "m": seal(address, kind, [r, has])}
        data = json.dumps(m, separators=(",", ":"), ensure_ascii=False).encode()
        if len(data) <= limit or not has:
            return data
        has = has[1:]


def opened(m, address):
    """The records in a message, if one of our own Dockies sealed it. Otherwise None."""
    if not address or m.get("ask") not in ("keep", "back") or not isinstance(m.get("m"), str):
        return None
    r = m.get("r")
    try:
        if not hmac.compare_digest(seal(address, m["ask"], [r, m.get("has")]).encode(), m["m"].encode()):
            return None
    except (TypeError, ValueError):
        return None
    return unpack(r)


# ---------------- keeping copies for the others, and getting one's own back ----------------
class Keeper:
    """The copies this Dockie keeps for the others (in one small file), and any the others have sent back."""

    def __init__(self, path, clock=time.monotonic):
        self.path, self.clock, self.lock = path, clock, threading.RLock()
        self.copies = {}                    # life -> {"r": list, "u": unpacked, "heard": when}
        self.offers = {}                    # life -> list: copies of our own records that have come back
        self.since = None                   # when the first of those came
        self.holders = {}                   # Dockie id -> when it last said it has a copy of ours
        self.dirty, self.saved = False, clock()
        for r in (_read(path) or {}).get("copies") or []:
            u = unpack(r)
            if u:
                self.copies[u["life"]] = {"r": r, "u": u, "heard": self.saved}

    def store(self, now=False):
        """Put the copies on the card: straight away if something matters, else every half hour."""
        with self.lock:
            if not self.dirty or not (now or self.clock() - self.saved >= WRITE_EVERY):
                return
            self.dirty, self.saved = False, self.clock()
            try:
                write(self.path, {"copies": [c["r"] for c in self.copies.values()]})
            except OSError:
                self.dirty = True           # try again in half an hour

    def keep(self, r):
        """Another Dockie's records: keep them, and return any copies it ought to have back."""
        u, t = unpack(r), self.clock()
        if not u:
            return []
        with self.lock:
            matters = [self.copies.pop(w) for w in u["was"] if w in self.copies]        # it has those now
            old, back = self.copies.get(u["life"]), []
            if old and old["u"]["board"] == u["board"] and old["u"]["total_hashes"] > u["total_hashes"]:
                old["heard"] = t                                       # it has lost a little: ours is newer
                back.append(old["r"])
            else:
                matters = matters or not old or any(old["u"][k] != u[k] for k in ("board", "diff", "blocks", "was"))
                self.copies[u["life"]] = {"r": r, "u": u, "heard": t}
                self.dirty = True
            if u["board"] and u["uptime"] < FRESH:                     # a new card in a Pi we knew before?
                back += [c["r"] for c in self.copies.values() if c["u"]["life"] != u["life"]
                         and c["u"]["board"] == u["board"] and t - c["heard"] >= SILENT]
            while len(self.copies) > MAX_COPIES:
                self.copies.pop(min(self.copies, key=lambda k: self.copies[k]["heard"]))
            self.store(now=bool(matters))
            return back

    def names(self):
        with self.lock:
            return list(self.copies)

    @staticmethod
    def wanted(u, st, board):
        """Would this copy add anything to what this Dockie has?"""
        if not st or not st.get("life"):
            return False
        if u["life"] == st["life"]:
            return u["total_hashes"] > (st.get("lifetime_hashes") or 0)
        return bool(board) and u["board"] == board and u["life"] not in (st.get("was") or []) and (st.get("lifetime_uptime") or 0) < FRESH

    def offered(self, r, st, board):
        """A copy of our own records has come back from another Dockie: note it, if it's any use."""
        u = unpack(r)
        if not u or not self.wanted(u, st, board):
            return False
        with self.lock:
            had = self.offers.get(u["life"])
            if not had or unpack(had)["total_hashes"] < u["total_hashes"]:
                self.offers[u["life"]] = r
            self.since = self.clock() if self.since is None else self.since
        return True

    def hand_over(self, path, st, board):
        """Give the miner the copies that came back, once they've all had time to arrive. The file goes
        again when it has used them."""
        with self.lock:
            left = {k: r for k, r in self.offers.items() if self.wanted(unpack(r), st, board)}
            if not left:
                self.offers, self.since = {}, None
                try:
                    os.remove(path)
                except OSError:
                    pass
                return False
            self.offers = left
            if self.clock() - self.since < GATHER:
                return False
            if (_read(path) or {}).get("copies") != list(left.values()):
                write(path, {"copies": list(left.values())}, 0o644)
            return True


def handed(path):
    """For the miner: the copies waiting in that file."""
    out = [unpack(r) for r in ((_read(path) or {}).get("copies") or [])]
    return [u for u in out if u]
