"""Dockie's moods, faces and sayings - shared by the e-ink screen and the settings page.
Plain Python, no extra packages."""
import time

# Faces: each mood has a few frames; the face changes every few seconds.
FACES = {
    "work":   ["( ◕‿◕)", "(◕‿◕ )", "(◕‿‿◕)", "(•‿‿•)"],
    "happy":  ["(^‿‿^)", "(◕‿‿◕)"],
    "proud":  ["(⌐■_■)", "(✜‿‿✜)"],
    "party":  ["(♥‿‿♥)", "(☼‿‿☼)"],
    "hot":    ["(°▃▃°)", "(◉_◉)"],
    "sleepy": ["(-_-)", "(ᴗ_ᴗ)"],
    "lost":   ["(×_×)", "(☉_☉ )"],
    "lucky":  ["(✜‿‿✜)", "(◕‿‿◕)"],
    "grumpy": ["(¬_¬)", "(¬_¬ )"],
    "glum":   ["(╥_╥)", "(-_-)"],
}
SAYS = {
    "work":   ["Hauling hashes...", "Every guess is a lottery ticket!", "Feeling lucky today.",
               "Crunching numbers...", "One of these is the one!", "Just me and SHA-256.",
               "Rolling the dice {r} times a sec"],
    "happy":  ["Share accepted!", "The pool likes me!", "Nailed one!"],
    "proud":  ["NEW PERSONAL BEST!", "Look at that number!", "Best hash ever!"],
    "party":  ["I FOUND A BLOCK!!!", "WE'RE RICH?!"],
    "hot":    ["Phew, it's warm in here", "Taking it easy, too hot", "Need a breeze..."],
    "sleepy": ["No pool... zzz", "Waiting for Wi-Fi...", "Napping till it's back"],
    "lost":   ["Can't reach any pool", "Is the internet down?"],
    "lucky":  ["I'm on a roll!", "Lucky streak, don't jinx it", "Today's my day, I can feel it"],
    "grumpy": ["The dice hate me.", "No new best in {d} days...", "Luck's due any minute now"],
    "glum":   ["{d} days without a best...", "Is anyone else this unlucky?", "Still believing. Just about."],
}
MOOD_WORDS = {
    "work": "Mining away", "happy": "Happy - a share was accepted", "proud": "Proud - new personal best!",
    "party": "FOUND A BLOCK!", "hot": "Too warm - easing off", "sleepy": "Waiting for the pool",
    "lost": "Can't reach a pool", "lucky": "Lucky streak", "grumpy": "Grumpy - no new best for days",
    "glum": "Glum - a long dry spell",
}


def human(n, unit=""):
    n = n or 0
    for u in ["", "k", "M", "G", "T", "P", "E", "Z"]:
        if abs(n) < 1000:
            return f"{n:.3g}{u}{unit}" if n < 100 else f"{n:.0f}{u}{unit}"
        n /= 1000
    return f"{n:.3g}Y{unit}"


def duration(sec):
    sec = max(0, sec or 0)
    if sec < 3600:
        return f"{sec/60:.0f}m"
    if sec < 86400:
        return f"{sec/3600:.1f}h"
    if sec < 86400 * 365:
        return f"{sec/86400:.1f}d"
    y = sec / (86400 * 365.25)
    for big, name in [(1e12, "trillion"), (1e9, "billion"), (1e6, "million"), (1e3, "thousand")]:
        if y >= big:
            return f"{y/big:.3g} {name} yrs"
    return f"{y:.3g} yrs"


def luck_days(st):
    """Days since the last new personal best (or since it was born, if it has none yet)."""
    t = st.get("best_when") or st.get("born")
    return (time.time() - t) / 86400 if t else None


def mood(st):
    now = time.time()
    if st.get("block_found"):
        return "party"
    if not st.get("connected"):
        return "lost" if st.get("time") and now - st["time"] > 900 else "sleepy"
    if st.get("new_best_at") and now - st["new_best_at"] < 600:
        return "proud"
    if st.get("temp") and st["temp"] > 72:
        return "hot"
    if st.get("last_share") and now - st["last_share"] < 300:
        return "happy"
    days = luck_days(st)
    if days is not None:
        if days < 1:
            return "lucky"
        if days >= 7:
            return "glum"
        if days >= 3:
            return "grumpy"
    return "work"


def face(st, tick=0):
    f = FACES[mood(st)]
    return f[tick % len(f)]


def saying(st, tick=0):
    s = SAYS[mood(st)]
    return s[tick % len(s)].format(d=int(luck_days(st) or 0), r=words(st.get("hashrate", 0), True))


def odds(st):
    """(chance of a block per day, expected seconds to a block) or None."""
    rate, nd = st.get("hashrate") or 0, st.get("network_difficulty") or 0
    if rate <= 0 or not nd:
        return None
    secs = nd * 2 ** 32 / rate
    return 86400 / secs, secs


BIG = [(1e18, "quintillion", "qn"), (1e15, "quadrillion", "qd"), (1e12, "trillion", "tn"),
       (1e9, "billion", "bn"), (1e6, "million", "m"), (1e3, "thousand", "k")]


def words(n, short=False):
    """320000000000 -> '320 billion' (or '320bn' with short=True)."""
    n = n or 0
    for big, name, ab in BIG:
        if n >= big:
            v = n / big
            v = f"{v:.3g}" if v < 100 else f"{v:.0f}"
            return f"{v}{ab}" if short else f"{v} {name}"
    return f"{n:,.0f}"


def long_duration(sec):
    """'3 days 2 hours', '5 hours 10 minutes', '12 minutes'."""
    sec = int(max(0, sec or 0))
    d, h, m = sec // 86400, sec % 86400 // 3600, sec % 3600 // 60
    pl = lambda n, w: f"{n} {w}" + ("" if n == 1 else "s")
    if d:
        return pl(d, "day") + (" " + pl(h, "hour") if h else "")
    if h:
        return pl(h, "hour") + (" " + pl(m, "minute") if m else "")
    return pl(m, "minute")
