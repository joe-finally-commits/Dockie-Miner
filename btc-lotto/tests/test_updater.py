"""Run: python3 tests/test_updater.py  - the auto-updater, with GitHub and systemd faked."""
import io, json, os, subprocess, sys, tarfile, tempfile, time
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, ".."))
import updater as U

def tgz(files, extra=None):
    b = io.BytesIO()
    with tarfile.open(fileobj=b, mode="w:gz") as t:
        for name, data in files.items():
            i = tarfile.TarInfo(name); i.size = len(data); t.addfile(i, io.BytesIO(data))
        if extra: t.addfile(extra)
    return b.getvalue()

d = tempfile.mkdtemp()
U.APP, U.PREV, U.STATE_DIR = os.path.join(d, "app"), os.path.join(d, "app.prev"), os.path.join(d, "state")
U.STATUS, U.FLAG, U.CONF = os.path.join(U.STATE_DIR, "status.json"), os.path.join(d, "flag"), os.path.join(d, "conf.ini")
U.CHECK_FLAG = os.path.join(d, "check-flag")
os.makedirs(U.APP)
for n in U.NEEDED: open(os.path.join(U.APP, n), "w").write("# old\n")
os.mkfifo(os.path.join(U.APP, ".lgd-nfy0"))       # the screen driver leaves a pipe like this on a real Pi

# unsafe archives are refused
for bad in [tgz({"../evil.py": b"x"}), tgz({"/etc/evil": b"x"})]:
    try: U.safe_extract(bad, os.path.join(d, "x")); raise SystemExit("FAIL: unsafe archive accepted")
    except ValueError: pass
link = tarfile.TarInfo("repo/link"); link.type = tarfile.SYMTYPE; link.linkname = "/etc/passwd"
try: U.safe_extract(tgz({"repo/a": b"1"}, link), os.path.join(d, "y")); raise SystemExit("FAIL: symlink accepted")
except ValueError: pass
print("  ok - archives with ../, absolute paths or links are refused")

SHA1, SHA2 = "a" * 40, "b" * 40
good = {f"dockie-miner-x/btc-lotto/{n}": (b"print('new')\n" if n.endswith(".py") else b"exit 0\n") for n in U.NEEDED}
state = {"sha": SHA1, "blob": tgz(good), "healthy": True, "installs": 0}
U.latest_commit = lambda: (state["sha"], "test update")
U.get = lambda url, limit=0: state["blob"]
U.healthy = lambda wait=0: state["healthy"]
real_run = subprocess.run
def fake_run(cmd, **kw):
    if cmd[0] == "bash":
        state["installs"] += 1
        for n in U.NEEDED: open(os.path.join(U.APP, n), "w").write("# new\n")
        return subprocess.CompletedProcess(cmd, 0, stdout="")
    return subprocess.CompletedProcess(cmd, 0)
U.subprocess.run = fake_run

U.main(); st = json.load(open(U.STATUS))
assert st["installed"] == SHA1 and state["installs"] == 1 and "Updated" in st["result"], st
print("  ok - a new version is downloaded, checked and installed")
U.main()
assert state["installs"] == 1 and json.load(open(U.STATUS))["result"] == "Up to date."
print("  ok - nothing happens when already up to date")

state.update(sha=SHA2, healthy=False)
U.main(); st = json.load(open(U.STATUS))
assert st["installed"] == SHA1 and st["bad"] == SHA2 and open(os.path.join(U.APP, "miner.py")).read() == "# new\n" and "previous version" in st["result"], st
print("  ok - an update that fails its health check is rolled back")
U.main()
assert state["installs"] == 2, "a known-bad update must not be retried every night"
print("  ok - the bad update isn't retried automatically")

state.update(sha="c" * 40, healthy=True, blob=tgz({**good, "dockie-miner-x/btc-lotto/web.py": b"def broken(:\n"}))
U.main(); st = json.load(open(U.STATUS))
assert state["installs"] == 2 and st["installed"] == SHA1 and st["bad"] == "c" * 40
print("  ok - an update whose code doesn't compile is never installed")

open(U.CONF, "w").write("[update]\nauto = no\n")
state.update(sha="d" * 40, blob=tgz(good))
U.main()
assert state["installs"] == 2
open(U.FLAG, "w").write("1"); U.main()
assert state["installs"] == 3 and not os.path.exists(U.FLAG) and json.load(open(U.STATUS))["installed"] == "d" * 40
print("  ok - with auto-update off, only the 'Check for updates' button installs")
# --check only looks, even with auto-update off, and notes the new version for the web page
state.update(sha="e" * 40); U.version_of = lambda sha: "9.9"
sys.argv = ["updater.py", "--check"]; U.main(); sys.argv = ["updater.py"]
st = json.load(open(U.STATUS))
assert state["installs"] == 3 and st["latest"] == "e" * 40 and st["latest_version"] == "9.9" and st["installed"] == "d" * 40, st
calls = []
U.latest_commit = lambda: calls.append(1) or (_ for _ in ()).throw(OSError("offline"))
open(U.CHECK_FLAG, "w").write("1")
sys.argv = ["updater.py", "--check"]; U.main(); sys.argv = ["updater.py"]
assert not calls and not os.path.exists(U.CHECK_FLAG), "a second look within 2 minutes should be skipped"
st = json.load(open(U.STATUS)); st["checked"] = 0; json.dump(st, open(U.STATUS, "w"))
sys.argv = ["updater.py", "--check"]; U.main(); sys.argv = ["updater.py"]
st = json.load(open(U.STATUS))
assert calls and "check_error" in st and st["latest_version"] == "9.9"
print("  ok - '--check' only notes the newest version (installs nothing), and copes with no internet")
# someone with no screen has the screen service switched off: that must not look like a failure
enabled = {s_: "enabled" for s_ in U.SERVICES}
def fake_systemctl(cmd, **kw):
    if cmd[0] == "bash":
        return fake_run(cmd, **kw)
    if cmd[:2] == ["systemctl", "is-enabled"]:
        return subprocess.CompletedProcess(cmd, 0, stdout=enabled[cmd[2]] + "\n")
    if cmd[:3] == ["systemctl", "is-active", "--quiet"]:
        return subprocess.CompletedProcess(cmd, 0 if enabled[cmd[3]] == "enabled" else 1)
    return subprocess.CompletedProcess(cmd, 0)
U.subprocess.run = fake_systemctl
enabled["btc-lotto-display"] = "disabled"
check_need = U.wanted_services()
assert "btc-lotto-display" not in check_need and "btc-lotto-miner" in check_need, check_need
assert U.healthy(wait=1) is True, "a switched-off screen service must not fail the health check"
print("  ok - with no screen, the switched-off screen service doesn't roll an update back")
U.subprocess.run = fake_run

print("UPDATER TESTS PASSED")
