#!/usr/bin/env python3
"""btc-lotto auto-updater (runs as root from a systemd timer, nightly and 15 min after boot).

  * Asks GitHub for the newest commit of the public Dockie-Miner repo (no keys needed).
  * If it's new: downloads that exact commit, unpacks it safely, checks every Python file
    compiles, keeps a copy of the current version, then runs install.sh (settings and stats
    are never touched).
  * Health check: the three services must be running and the web page must answer within
    2 minutes. If not, the previous version is put back and that update is skipped.
  * "Install updates automatically" can be switched off on the settings page; the "Check for
    updates" button there works either way.
  * "--check" only looks: it notes the newest version so the web page can say "update available".
Run by hand:  sudo python3 /opt/btc-lotto/updater.py --now
"""
import configparser, fcntl, io, stat, json, os, py_compile, shutil, subprocess, sys, tarfile, tempfile, time, urllib.request

REPO = "joe-finally-commits/dockie-miner"
BRANCH = "main"
APP = "/opt/btc-lotto"
PREV = "/opt/btc-lotto.prev"
CONF = "/etc/btc-lotto/btc-lotto.ini"
STATE_DIR = "/var/lib/btc-lotto-update"
STATUS = os.path.join(STATE_DIR, "status.json")
FLAG = "/var/lib/btc-lotto-web/update-now"          # the web page's "Install now" / "Check for updates" button
CHECK_FLAG = "/var/lib/btc-lotto-web/check-now"     # dropped when someone logs in: just look, don't install
SERVICES = ["btc-lotto-miner", "btc-lotto-web", "btc-lotto-display", "btc-lotto-pico"]
MAX_DOWNLOAD = 20 * 1024 * 1024
NEEDED = ["install.sh", "miner.py", "display.py", "web.py", "moods.py", "eyes.py", "herd.py", "records.py", "updater.py", "pico.py", "VERSION"]


def log(msg):
    print(msg, flush=True)


def load_status():
    try:
        with open(STATUS) as f:
            return json.load(f)
    except Exception:
        return {}


def save_status(st):
    os.makedirs(STATE_DIR, exist_ok=True)
    tmp = STATUS + ".tmp"
    with open(tmp, "w") as f:
        json.dump(st, f)
    os.chmod(tmp, 0o644)                  # the web page shows it
    os.replace(tmp, STATUS)


def get(url, limit=1024 * 1024):
    req = urllib.request.Request(url, headers={"User-Agent": "dockie-updater", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        data = r.read(limit + 1)
    if len(data) > limit:
        raise ValueError("download too big")
    return data


def latest_commit():
    j = json.loads(get(f"https://api.github.com/repos/{REPO}/commits/{BRANCH}"))
    sha = j["sha"]
    if not (len(sha) == 40 and all(c in "0123456789abcdef" for c in sha)):
        raise ValueError("odd commit id")
    return sha, j.get("commit", {}).get("message", "").splitlines()[0][:120]


def version_of(sha):
    """The VERSION file of that commit (small, plain text)."""
    v = get(f"https://raw.githubusercontent.com/{REPO}/{sha}/btc-lotto/VERSION", 64).decode().strip()[:8]
    if not v or not all(c.isalnum() or c in ".-" for c in v):
        raise ValueError("odd version")
    return v


def check_only(st):
    by_login = os.path.exists(CHECK_FLAG)
    try:
        os.remove(CHECK_FLAG)
    except OSError:
        pass
    if by_login and time.time() - st.get("checked", 0) < 120:       # GitHub allows ~60 looks an hour; don't waste them
        log("checked moments ago")
        return
    st["checked"] = time.time()
    try:
        sha, msg = latest_commit()
        st.update(latest=sha, latest_msg=msg)
        if st.get("latest_version_sha") != sha:
            st.update(latest_version=version_of(sha), latest_version_sha=sha)
    except Exception as e:
        st["check_error"] = f"Couldn't reach GitHub ({e.__class__.__name__})."
    else:
        st.pop("check_error", None)
    save_status(st)
    log(f"newest is v{st.get('latest_version', '?')} ({st.get('latest', '?')[:7]})")


def safe_extract(blob, dest):
    """Unpack a .tar.gz, refusing anything that could write outside dest (links, ../, devices)."""
    with tarfile.open(fileobj=io.BytesIO(blob), mode="r:gz") as t:
        for m in t.getmembers():
            p = os.path.normpath(m.name)
            if p.startswith(("/", "..")) or "/../" in p or not (m.isfile() or m.isdir()):
                raise ValueError(f"unsafe entry in download: {m.name}")
        if hasattr(tarfile, "data_filter"):
            t.extractall(dest, filter="data")
        else:
            t.extractall(dest)


def find_app(root):
    for dirpath, dirs, files in os.walk(root):
        if all(n in files for n in NEEDED):
            return dirpath
    raise ValueError("download doesn't contain the miner files")


def wanted_services():
    """Only the services this Pi is meant to run - someone without a screen has the screen one
    switched off, and a switched-off service must never look like a failed update."""
    out = []
    for s in SERVICES:
        r = subprocess.run(["systemctl", "is-enabled", s], stdout=subprocess.PIPE, text=True)
        if "disabled" not in (r.stdout or "") and "masked" not in (r.stdout or ""):
            out.append(s)
    return out or SERVICES[:1]


def healthy(wait=120):
    end = time.time() + wait
    need = wanted_services()
    while time.time() < end:
        ok = all(subprocess.run(["systemctl", "is-active", "--quiet", s]).returncode == 0 for s in need)
        if ok:
            try:
                req = urllib.request.Request("http://localhost/", headers={"Host": "localhost"})
                with urllib.request.urlopen(req, timeout=5) as r:
                    if r.status == 200:
                        time.sleep(20)           # still running 20 s later?
                        if all(subprocess.run(["systemctl", "is-active", "--quiet", s]).returncode == 0 for s in need):
                            return True
            except Exception:
                pass
        time.sleep(5)
    return False


def only_files(dirpath, names):
    """For the backup copy: skip pipes and sockets (the screen driver leaves a pipe in the program
    folder while it runs) - only real files, folders and links are worth keeping."""
    skip = []
    for n in names:
        try:
            m = os.lstat(os.path.join(dirpath, n)).st_mode
        except OSError:
            skip.append(n)
            continue
        if not (stat.S_ISREG(m) or stat.S_ISDIR(m) or stat.S_ISLNK(m)):
            skip.append(n)
    return skip


def auto_enabled():
    c = configparser.ConfigParser()
    c.read(CONF)
    return c.get("update", "auto", fallback="yes").strip().lower() in ("yes", "true", "1", "on")


def main():
    by_button = os.path.exists(FLAG)
    if by_button:
        try:
            os.remove(FLAG)
        except OSError:
            pass
    st = load_status()
    if "--check" in sys.argv and not by_button:
        check_only(st)
        return
    if not (by_button or "--now" in sys.argv or auto_enabled()):
        log("auto-update is switched off on the settings page")
        return
    st["checked"] = time.time()
    try:
        sha, msg = latest_commit()
    except Exception as e:
        st["result"] = f"Couldn't check for updates ({e.__class__.__name__}). Will try again later."
        save_status(st)
        log(st["result"])
        return
    st.update(latest=sha, latest_msg=msg)
    st.pop("check_error", None)
    if sha == st.get("installed"):
        st["result"] = "Up to date."
        save_status(st)
        log("up to date: " + sha[:7])
        return
    if sha == st.get("bad") and not by_button:
        st["result"] = f"Skipping update {sha[:7]} (it failed its health check before)."
        save_status(st)
        log(st["result"])
        return
    log(f"updating to {sha[:7]}: {msg}")
    st["result"] = f"Installing update {sha[:7]}..."
    save_status(st)
    work = tempfile.mkdtemp(prefix="dockie-update-")
    try:
        blob = get(f"https://codeload.github.com/{REPO}/tar.gz/{sha}", MAX_DOWNLOAD)
        safe_extract(blob, work)
        src = find_app(work)
        for name in os.listdir(src):
            if name.endswith(".py"):
                py_compile.compile(os.path.join(src, name), doraise=True, cfile=os.path.join(work, name + "c"))
        # keep the current version so it can be put back
        if os.path.isdir(APP):
            shutil.rmtree(PREV, ignore_errors=True)
            shutil.copytree(APP, PREV, symlinks=True, ignore=only_files)
        r = subprocess.run(["bash", os.path.join(src, "install.sh")], stdin=subprocess.DEVNULL,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=1800,
                           env=dict(os.environ, BTC_LOTTO_UNATTENDED="1"))
        if r.returncode != 0:
            raise RuntimeError("installer failed: " + r.stdout[-400:])
        if not healthy():
            raise RuntimeError("services didn't come back healthy")
        ver = open(os.path.join(src, "VERSION")).read().strip()[:8]
        st.update(installed=sha, installed_at=time.time(), installed_msg=msg, version=ver,
                  latest_version=ver, latest_version_sha=sha,
                  result=f"Updated to v{ver}: {msg}")
        st.pop("bad", None)
        log(st["result"])
    except Exception as e:
        log(f"update failed: {e}")
        if os.path.isdir(PREV) and os.path.exists(os.path.join(PREV, "miner.py")):
            for name in os.listdir(PREV):            # put the previous program files back
                s = os.path.join(PREV, name)
                if os.path.isfile(s):
                    shutil.copy2(s, os.path.join(APP, name))
            subprocess.run(["systemctl", "restart"] + SERVICES)
        st.update(bad=sha, result=f"Update {sha[:7]} didn't work, so the previous version was kept. ({str(e)[:160]})")
    finally:
        shutil.rmtree(work, ignore_errors=True)
        save_status(st)


if __name__ == "__main__":
    os.makedirs(STATE_DIR, exist_ok=True)
    with open(os.path.join(STATE_DIR, "lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)          # one at a time: a check never trips over an install
        main()
