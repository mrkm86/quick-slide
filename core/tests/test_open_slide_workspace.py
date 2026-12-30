"""open-slide の作業場所を作る・起こす・止める（`slide.py open-slide`・docs/adr/0063）。

偽の node・npm・npx と使い捨ての置き場で走らせる。ネットワークも本物の open-slide も使わない。
子プロセスを起こす試験は、Windows では飛ばす（Windows の起動と停止は未確認）。
"""
import contextlib
import hashlib
import io
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from common import ROOT, check, snapshot_all, tmp
from slidecore import open_slide_workspace as W
from slidecore import oscompat as OS
from slidecore import places as PL

SLIDE = ROOT / "skills" / "quick-slide" / "scripts" / "slide.py"
SETUP = ROOT / "skills" / "quick-slide" / "scripts" / "quick_slide_setup.py"
CONFIG = "import type { OpenSlideConfig } from '@open-slide/core';\n\nconst openSlideConfig: OpenSlideConfig = {};\n\nexport default openSlideConfig;\n"

FAKE_NODE = r'''
import json, os, subprocess, sys, time, uuid, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
args = sys.argv[1:]
if args == ["--version"]:
    print(os.environ.get("FAKE_NODE_VERSION", "v22.12.0"))
    sys.exit(0)
mode = os.environ.get("FAKE_DEV", "")
port = int(args[args.index("--port") + 1])
if "--child" not in args:                      # 本物と同じく、親と子の 2 段（server.json の PID は子）
    if mode == "exit":
        sys.exit(1)
    child = subprocess.Popen([sys.executable, __file__, *args, "--child"], stdin=subprocess.DEVNULL)
    sys.exit(child.wait())
with open(os.environ["FAKE_LOG"], "a", encoding="utf-8") as f:
    f.write(f"dev {os.getpid()} {os.getppid()} {sys.stdin.read()!r}\n")
if mode == "slow":                             # 応答するまで時間がかかる
    time.sleep(20)
if mode == "hang":
    time.sleep(600)
if mode == "move":
    port = 0
root = Path.cwd().resolve()


class H(BaseHTTPRequestHandler):
    def do_GET(self):
        path = urllib.parse.unquote(self.path)
        body = b"<html>open-slide</html>"
        if path.startswith("/@fs/"):
            target = Path("/" + path[len("/@fs/"):]).resolve()
            if not target.is_relative_to(root) or not target.is_file():
                self.send_response(403); self.end_headers(); return
            body = target.read_bytes()
        self.send_response(200); self.end_headers(); self.wfile.write(body)

    def log_message(self, *a):
        pass


try:
    server = ThreadingHTTPServer(("127.0.0.1", port), H)
except OSError:
    server = ThreadingHTTPServer(("127.0.0.1", 0), H)
out = root / "node_modules" / ".open-slide"
out.mkdir(parents=True, exist_ok=True)
(out / "tmp").write_text(json.dumps({"port": server.server_address[1], "pid": os.getpid(), "token": uuid.uuid4().hex,
                                     "url": f"http://127.0.0.1:{server.server_address[1]}/"}), encoding="utf-8")
os.replace(out / "tmp", out / "server.json")
server.serve_forever()
'''

FAKE_NPX = r'''
import json, os, sys
from pathlib import Path
with open(os.environ["FAKE_LOG"], "a", encoding="utf-8") as f:
    f.write(f"npx {' '.join(sys.argv[1:])} {sys.stdin.read()!r}\n")
ws = Path(sys.argv[sys.argv.index("init") + 1])
ws.mkdir()
(ws / "package.json").write_text(json.dumps({"dependencies": {"@open-slide/core": "^2.6.0"}}), encoding="utf-8")
(ws / "open-slide.config.ts").write_text(os.environ["FAKE_CONFIG"], encoding="utf-8")
(ws / "slides" / "getting-started").mkdir(parents=True)
(ws / "slides" / "getting-started" / "index.tsx").write_text("export default [];\n", encoding="utf-8")
(ws / "slides" / ".folders.json").write_text("{}\n", encoding="utf-8")
(ws / "AGENTS.md").write_text("# open-slide — Agent Guide\n", encoding="utf-8")
(ws / "CLAUDE.md").symlink_to("AGENTS.md")
'''

FAKE_NPM = r'''
import base64, hashlib, json, os, sys, time
from pathlib import Path
args = sys.argv[1:]
mode = os.environ.get("FAKE_NPM", "")
with open(os.environ["FAKE_LOG"], "a", encoding="utf-8") as f:
    f.write(f"npm {' '.join(args)} {sys.stdin.read()!r}\n")
if args[0] == "pack":                          # 配布ファイルは、決まった中身の 1 ファイルで真似る
    if mode == "pack-fail":
        sys.exit("pack に失敗")
    (Path(args[args.index("--pack-destination") + 1]) / "open-slide-core-2.6.0.tgz").write_bytes(b"tarball")
    sys.exit(0)
if os.environ.get("FAKE_RACE"):
    Path(os.environ["FAKE_RACE"]).mkdir()
core = Path("node_modules/@open-slide/core")
core.mkdir(parents=True)
if os.environ.get("FAKE_NPM_PID"):
    Path(os.environ["FAKE_NPM_PID"]).write_text(str(os.getpid()), encoding="utf-8")
time.sleep(float(os.environ.get("FAKE_NPM_SLEEP", "0")))
if mode == "fail":
    sys.exit("通信に失敗")
(core / "package.json").write_text(json.dumps({"version": "2.6.0"}), encoding="utf-8")
(core / "bin.js").write_text("", encoding="utf-8")
spec = "file:" + args[-1].removeprefix("./")
Path("package.json").write_text(json.dumps({"dependencies": {"@open-slide/core": spec}}), encoding="utf-8")
integrity = "sha512-" + base64.b64encode(hashlib.sha512(Path(args[-1]).read_bytes()).digest()).decode()
if mode == "registry":
    spec = "https://registry.npmjs.org/@open-slide/core/-/core-2.6.0.tgz"
if mode == "integrity":
    integrity = "sha512-" + base64.b64encode(b"other").decode()
Path("package-lock.json").write_text(json.dumps(
    {"packages": {"node_modules/@open-slide/core": {"resolved": spec, "integrity": integrity}}}), encoding="utf-8")
'''


def posix_only() -> bool:
    if os.name == "nt":
        print("skip: Windows の起動と停止は未確認")
        return False
    return True


class Box:
    """使い捨ての置き場（空白と日本語を含むパス）と、偽の道具だけを置いた PATH。"""

    def __init__(self, **extra):
        root = tmp() / "空白 と.点"
        self.bin, self.log, self.qs = root / "bin", root / "log", root / ".quick-slide"
        self.bin.mkdir(parents=True)
        self.log.write_text("", encoding="utf-8")
        for name, body in (("node", FAKE_NODE), ("npm", FAKE_NPM), ("npx", FAKE_NPX)):
            f = self.bin / name
            f.write_text(f"#!{sys.executable}\n{body}", encoding="utf-8")
            f.chmod(0o755)
        self.env = {**os.environ, "QUICK_SLIDE_HOME": str(self.qs), "HOME": str(root), "USERPROFILE": str(root),
                    "PATH": os.pathsep.join([str(self.bin), "/usr/bin", "/bin"]), "QUICK_SLIDE_CLI_DIRS": "",
                    "FAKE_LOG": str(self.log), "FAKE_CONFIG": CONFIG, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUTF8": "1", **extra}
        self.ws = self.qs / "open-slide" / "workspace"
        self.record = self.qs / "open-slide" / "server-record.json"

    def run(self, *args, script=SLIDE, **env):
        cmd = [sys.executable, str(script), *args]
        if script == SLIDE:
            cmd.insert(2, "open-slide")
        r = subprocess.run(cmd, env={**self.env, **env}, stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", timeout=120)
        return r.returncode, r.stdout, r.stderr

    def up(self, port=None, **env):
        return self.run("--no-open", "--port", str(port or free_port()), **env)

    def calls(self, what):
        return [ln for ln in self.log.read_text(encoding="utf-8").splitlines() if ln.startswith(what + " ")]

    def info(self):
        return json.loads((self.ws / "node_modules" / ".open-slide" / "server.json").read_text(encoding="utf-8"))

    def close(self):
        """この箱で起こしたもの（偽のサーバが書き残した PID）だけを止める。"""
        self.run("--stop")
        for line in self.calls("dev"):
            for pid in map(int, line.split()[1:2]):
                if OS.pid_alive(pid):
                    with contextlib.suppress(OSError):
                        os.kill(pid, signal.SIGTERM)


@contextlib.contextmanager
def box(**extra):
    b = Box(**extra)
    try:
        yield b
    finally:
        b.close()


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def url_port(out: str) -> int:
    return int(out.strip().splitlines()[-1].split("localhost:")[1].strip("/"))


def snapshot(ws: Path) -> dict:
    return {p.relative_to(ws).as_posix(): (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns)
            for p in ws.rglob("*") if p.is_file() and ".open-slide" not in p.parts}


def closed(port: int) -> bool:
    for _ in range(100):
        if not W._accepts("127.0.0.1", port):
            return True
        time.sleep(0.1)
    return False


@contextlib.contextmanager
def other_server(family=socket.AF_INET, port=0):
    """関係のないサーバ（何を聞かれても 200 で同じ中身）。"""
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"token": "other"}')

        def log_message(self, *a):
            pass

    cls = type("S", (ThreadingHTTPServer,), {"address_family": family})
    server = cls(("::1" if family == socket.AF_INET6 else "127.0.0.1", port), H)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()


def t_node_range():
    """Node は ^20.19.0 || >=22.12.0 だけ"""
    for v, ok in (("v18.20.0", False), ("v20.18.3", False), ("v20.19.0", True), ("v21.7.0", False), ("v22.11.0", False),
                  ("v22.12.0", True), ("v23.0.0", True), ("v24.1.2", True), ("?", False)):
        check(W.node_ok(v) is ok, v)
    check(W.DEFAULT_PORT == 4970 and W.CORE_VERSION == "2.6.0" and W.CLI_SPEC.endswith("@2.0.1"), "定数が変わった")


def t_stdlib_only():
    """入口は、足したパッケージの無い Python（-S）でも動く"""
    env = {**os.environ, "QUICK_SLIDE_HOME": str(tmp())}
    r = subprocess.run([sys.executable, "-S", str(SLIDE), "open-slide", "--stop"], env=env, stdin=subprocess.DEVNULL,
                       capture_output=True, encoding="utf-8", timeout=60)
    check(r.returncode == 0 and "動いていません" in r.stdout, r.stdout + r.stderr)


def t_places():
    """作業場所は置き場の下の 1 か所で、--home の置き場も受ける"""
    base = tmp()
    check(PL.open_slide_workspace(base) == base / "open-slide" / "workspace", "base を受けていない")
    check(PL.open_slide_workspace() == PL.home() / "open-slide" / "workspace", "既定")


def t_locale_config():
    """locale を入れる場所が 1 つに決まらなければ失敗し、入れた設定は空でも中身があっても、ほかの設定を保つ"""
    f = tmp() / "open-slide.config.ts"
    line = "import { ja } from '@open-slide/core/locale';\n"
    for before in (CONFIG, CONFIG.replace("= {}", "= {\n  slidesDir: 'slides',\n}"), CONFIG.replace("= {}", "= {\n  agent: {},\n}")):
        f.write_text(before, encoding="utf-8")
        W._configure(f)
        after = f.read_text(encoding="utf-8")
        check("\n  locale: ja," in after and after.count(line) == 1, after)
        rest = after.replace(line, "").replace("\n  locale: ja,", "")
        check(rest == before.replace("= {}", "= {\n}"), f"ほかの所が変わった: {after}")
    for bad in ("export default {};\n", CONFIG + CONFIG, CONFIG.replace("= {}", "= { locale: en }"), "import { ja } from './my';\n" + CONFIG):
        f.write_text(bad, encoding="utf-8")
        try:
            W._configure(f)
        except W.Problem as e:
            check(e.rc == 1 and f.read_text(encoding="utf-8") == bad, "書き換えた")
        else:
            check(False, f"受け付けた: {bad}")


def t_create_open_reuse_stop():
    """無ければ作って起こし、2 回目は作り直さず同じサーバを返し、--stop で止まってポートが閉じる"""
    if not posix_only():
        return
    with box() as b:
        rc, out, err = b.up()
        check(rc == 0, out + err)
        check("に導入します（数十秒〜数分かかります）" in out and "エージェント" not in out, out)
        port, pid = url_port(out), b.info()["pid"]
        check(b.calls("npx")[0].endswith("--yes @open-slide/cli@2.0.1 init workspace --no-install --no-git ''"), str(b.calls("npx")))
        pack, install = b.calls("npm")          # 同梱の open-slide を作業場所の中で pack してから、その相対の指定で入れる
        check(pack.startswith("npm pack --ignore-scripts --pack-destination ") and pack.endswith(f" {ROOT / 'open-slide'} ''")
              and f"{os.sep}creating-" in pack and f"{os.sep}workspace " in pack, pack)
        check(install == "npm install --no-audit --no-fund --save-exact ./open-slide-core-2.6.0.tgz ''", install)
        deps = json.loads((b.ws / "package.json").read_text(encoding="utf-8"))["dependencies"]
        check(deps["@open-slide/core"] == "file:open-slide-core-2.6.0.tgz" and (b.ws / "open-slide-core-2.6.0.tgz").is_file(), str(deps))
        check(b.calls("dev")[0].endswith(" ''"), "dev の標準入力が閉じていない")
        check("agent" not in (b.ws / "open-slide.config.ts").read_text(encoding="utf-8"), "agent の設定を足した")
        check(not list((b.qs / "open-slide").glob("creating-*")), "一時フォルダが残った")
        check(OS.pid_alive(pid), "命令が終わるとサーバも終わった")
        before = snapshot(b.ws)
        rc, out2, err = b.up()
        check(rc == 0 and url_port(out2) == port and b.info()["pid"] == pid, out2 + err)
        check(snapshot(b.ws) == before and len(b.calls("npm")) == 2 and len(b.calls("dev")) == 1, "作り直した・二重に起こした")
        rc, out, err = b.run("--stop")
        check(rc == 0 and "停止しました" in out and closed(port) and not b.record.exists(), out + err)
        rc, out, _ = b.run("--stop")
        check(rc == 0 and "動いていません" in out, out)


def t_two_at_once():
    """同時に 2 回開いても、作るのもサーバも 1 つ"""
    if not posix_only():
        return
    with box() as b:
        results = []
        threads = [threading.Thread(target=lambda: results.append(b.up())) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        check([r[0] for r in results] == [0, 0], str(results))
        check(len({url_port(r[1]) for r in results}) == 1 and len(b.calls("npm")) == 2 and len(b.calls("dev")) == 1, str(results))


def t_other_server_on_the_port():
    """指定のポートに別のサーバが居れば開かずに別のポートへ移り、そのサーバは止めない"""
    if not posix_only():
        return
    with box() as b, other_server() as taken:
        rc, out, err = b.up(taken)
        check(rc == 0 and url_port(out) != taken, out + err)
        b.run("--stop")
        check(W._accepts("127.0.0.1", taken), "無関係のサーバが止まった")


def t_other_server_on_ipv6():
    """::1 の側だけに別のサーバが居るポートも使わない"""
    if not posix_only():
        return
    try:
        server = other_server(socket.AF_INET6)
        taken = server.__enter__()
    except OSError:
        print("skip: ::1 が使えない")
        return
    try:
        with box() as b:
            rc, out, err = b.up(taken)
            check(rc == 0 and url_port(out) != taken, out + err)
    finally:
        server.__exit__(None, None, None)


def t_moved_port():
    """dev が別のポートへ移ったら、実際のポートを返して記録する"""
    if not posix_only():
        return
    with box(FAKE_DEV="move") as b:
        asked = free_port()
        rc, out, err = b.up(asked)
        check(rc == 0 and url_port(out) == b.info()["port"] != asked, out + err)
        check(json.loads(b.record.read_text(encoding="utf-8"))["port"] == b.info()["port"], "記録のポート")


def t_stale_and_broken_server_json():
    """前の server.json は信じない。記録のサーバが生きていて照合できなければ、二重に起こさず止まる"""
    if not posix_only():
        return
    with box() as b:
        check(b.up()[0] == 0, "初回")
        b.run("--stop")
        stale = b.ws / "node_modules" / ".open-slide" / "server.json"
        with other_server() as taken:
            stale.write_text(json.dumps({"port": taken, "pid": 2, "token": "old"}), encoding="utf-8")
            rc, out, err = b.up()
            check(rc == 0 and url_port(out) != taken and len(b.calls("dev")) == 2, out + err)
        good = stale.read_text(encoding="utf-8")
        stale.write_text("{", encoding="utf-8")
        rc, out, err = b.up()
        check(rc == 1 and "`--stop` で止めてから開き直してください" in err and len(b.calls("dev")) == 2, f"{rc} {out} {err}")
        stale.write_text(good, encoding="utf-8")


def t_stop_only_what_it_started():
    """開始時刻や組が合わないプロセスには信号を送らない。親が死んで子が残れば、子で照合して止める"""
    if not posix_only():
        return
    with box() as b:
        b.record.parent.mkdir(parents=True)
        dummy = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], **OS.group_kwargs())
        try:
            real = OS.process_start(dummy.pid)
            check(real, "開始時刻が取れない")
            for record in ({"pid": dummy.pid, "pgid": dummy.pid, "start": "違う時刻"},
                           {"pid": dummy.pid, "pgid": dummy.pid + 1, "start": real},
                           {"pid": dummy.pid, "pgid": dummy.pid, "start": None}):
                b.record.write_text(json.dumps(record), encoding="utf-8")
                rc, out, err = b.run("--stop")
                check(rc == 1 and "停止しません" in err and dummy.poll() is None and b.record.exists(), f"{record} {rc} {err}")
            b.record.write_text("壊れた", encoding="utf-8")
            check(b.run("--stop")[0] == 1 and dummy.poll() is None, "壊れた記録")
        finally:
            dummy.kill()
            dummy.wait()
        b.record.write_text(json.dumps({"pid": dummy.pid, "pgid": dummy.pid, "start": real}), encoding="utf-8")
        rc, out, _ = b.run("--stop")                        # 記録のプロセスは死んでいる
        check(rc == 0 and "動いていません" in out and not b.record.exists(), out)
        rc, out, err = b.up()
        check(rc == 0, err)
        record = json.loads(b.record.read_text(encoding="utf-8"))
        os.kill(record["pid"], signal.SIGTERM)              # この試験が起こした親だけ
        for _ in range(100):
            if not OS.pid_alive(record["pid"]):
                break
            time.sleep(0.1)
        check(OS.pid_alive(record["children"][0]["pid"]), "子が残らなかった")
        rc, out, err = b.run("--stop")
        check(rc == 0 and "停止しました" in out and closed(url_port(f"localhost:{record['port']}")), out + err)


def wait_until(done, why):
    for _ in range(200):
        if done():
            return
        time.sleep(0.1)
    check(False, why)


def t_caller_killed_while_starting():
    """起動の途中で呼び出し元と親が死んでも、残った子を見失わない（子の記録の有り・無し）"""
    if not posix_only():
        return
    for recorded in (True, False):
        with box(FAKE_DEV="slow") as b:
            check(b.run("--setup", "--open-slide", script=SETUP)[0] == 0, "導入")
            caller = subprocess.Popen([sys.executable, str(SLIDE), "open-slide", "--no-open", "--port", str(free_port())],
                                      env=b.env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                wait_until(lambda: b.calls("dev") and b.record.exists()
                           and json.loads(b.record.read_text(encoding="utf-8")).get("children"), "子を応答前に記録していない")
            finally:
                caller.kill()                                   # この試験が起こした呼び出し元
                caller.wait()
            child, parent = map(int, b.calls("dev")[0].split()[1:3])
            os.kill(parent, signal.SIGTERM)                     # 偽の親
            wait_until(lambda: not OS.pid_alive(parent), "親が残った")
            record = json.loads(b.record.read_text(encoding="utf-8"))
            if not recorded:                                    # 子を記録する前に死んだ形
                del record["children"]
                b.record.write_text(json.dumps(record), encoding="utf-8")
            check(OS.pid_alive(child), "子が残らなかった")
            rc, out, err = b.up()
            want = "`--stop` で止めてから開き直してください" if recorded else f"PID {child}"
            if rc == 0:                                         # 子の応答が始まっていれば、その画面を開く
                check(len(b.calls("dev")) == 1, f"二重に起こした: {out}")
            else:
                check(rc == 1 and want in err and len(b.calls("dev")) == 1, f"{recorded} {rc} {out} {err}")
            rc, out, err = b.run("--stop")
            if recorded:
                check(rc == 0 and "停止しました" in out, out + err)
                wait_until(lambda: not OS.pid_alive(child), "子が止まらない")
            else:                                               # パスの一致だけでは信号を送らない
                check(rc == 1 and f"PID {child}" in err and OS.pid_alive(child) and b.record.exists(), out + err)


@contextlib.contextmanager
def patched(target, **values):
    old = {k: getattr(target, k) for k in values}
    for k, v in values.items():
        setattr(target, k, v)
    try:
        yield
    finally:
        for k, v in old.items():
            setattr(target, k, v)


def t_signals_only_to_what_still_matches():
    """SIGTERM の後に記録のプロセスが消え、同じ組の番号や PID が使い回されても、強制停止を送らない"""
    ws = tmp().resolve()
    record = {"pid": 5001, "pgid": 5001, "start": "a", "children": [{"pid": 5002, "start": "b"}]}
    for reuse_pid in (False, True):
        sent = []
        after = lambda: bool(sent)          # noqa: E731
        with patched(W, STOP_TIMEOUT=0.2), patched(
                OS, signal_group=lambda pgid, force=False: sent.append(force),
                pid_alive=lambda pid: reuse_pid or not after(),
                process_start=lambda pid: "別のプロセス" if after() else {5001: "a", 5002: "b"}[pid],
                process_group=lambda pid: 5001, group_alive=lambda pgid: True,
                group_members=lambda pgid: [(5001, "/usr/bin/other")]):
            check(W._terminate(record, ws) is False, "止まったことになった")
        check(sent == [False], f"{reuse_pid}: {sent}")
    sent = []                               # SIGTERM で組が空になれば、それで終わり
    with patched(OS, signal_group=lambda pgid, force=False: sent.append(force), pid_alive=lambda pid: not sent,
                 process_start=lambda pid: "a", process_group=lambda pid: 5001, group_alive=lambda pgid: not sent,
                 group_members=lambda pgid: []):
        check(W._terminate(record, ws) is True and sent == [False], str(sent))


def t_unreadable_group_is_not_dead():
    """組に何かが居るのに中身を調べられなければ、--stop の判定では死んだとはみなさない"""
    record = {"pid": 5001, "pgid": 5001, "start": "a"}
    with patched(OS, pid_alive=lambda pid: False, group_alive=lambda pgid: True, group_members=lambda pgid: None):
        check(W._record_state(record, tmp()) == "mismatch", "dead とみなした")


def t_changed_group_is_not_doubled():
    """組の番号だけが違う自分のサーバは、二重に起こさず、PID を示して止まる"""
    if not posix_only():
        return
    with box() as b:
        check(b.up()[0] == 0, "初回")
        record = json.loads(b.record.read_text(encoding="utf-8"))
        good = b.record.read_text(encoding="utf-8")
        server = b.ws / "node_modules" / ".open-slide" / "server.json"
        kept = server.read_text(encoding="utf-8")
        server.write_text("{", encoding="utf-8")            # 画面としては照合できない
        dummy = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], **OS.group_kwargs())
        try:
            b.record.write_text(json.dumps({"pid": dummy.pid, "pgid": dummy.pid + 100000, "start": OS.process_start(dummy.pid)}),
                                encoding="utf-8")
            rc, _, err = b.up()
            check(rc == 1 and f"PID {dummy.pid}" in err and "では止められません" in err and len(b.calls("dev")) == 1, err)
            rc, _, err = b.run("--stop")
            check(rc == 1 and f"PID {dummy.pid}" in err and dummy.poll() is None, err)
        finally:
            dummy.kill()
            dummy.wait()
            b.record.write_text(good, encoding="utf-8")
            server.write_text(kept, encoding="utf-8")
        check(record["pid"] > 1, "記録")


def t_server_json_changes_while_checking():
    """照合の間に server.json の token 以外が変わったら、やり直して新しい内容を返す"""
    ws = tmp()
    file = W._server_file(ws)
    file.parent.mkdir(parents=True)

    def write(port):
        file.write_text(json.dumps({"port": port, "pid": 10, "token": "t"}), encoding="utf-8")

    for changes, want in ((1, 6001), (99, None)):
        seen = []

        def probe(_ws, info):
            seen.append(info["port"])
            if len(seen) <= changes:
                write(6000 + len(seen))
            return ["127.0.0.1"], []

        write(6000)
        with patched(W, _probe=probe):
            found = W.identify_server(ws)
        check((found[0]["port"] if found else None) == want, f"{changes}: {found} {seen}")


def t_commit_never_replaces():
    """作業場所の確定は、先にある場所（空でも）も、直前に入った中身も置き換えない"""
    if not posix_only():
        return
    root = tmp()
    stage, ws = root / "stage", root / "workspace"
    stage.mkdir()
    (stage / "new").write_text("n", encoding="utf-8")
    ws.mkdir()
    inode = ws.stat().st_ino
    check(W._commit(stage, ws) is False and ws.stat().st_ino == inode and (stage / "new").is_file(), "空の場所を置き換えた")
    ws.rmdir()
    real = OS.rename_new

    def race(a, b):
        Path(b).mkdir()
        (Path(b) / "theirs").write_text("t", encoding="utf-8")
        real(a, b)

    with patched(OS, rename_new=race):
        check(W._commit(stage, ws) is False, "置き換えた")
    check([p.name for p in ws.iterdir()] == ["theirs"] and (stage / "new").is_file(), "中身が変わった")
    (ws / "theirs").unlink()
    ws.rmdir()
    check(W._commit(stage, ws) is True and (ws / "new").is_file() and not stage.exists(), "確定できない")
    with box() as b:                       # 導入の間に、ほかが空のフォルダを置く
        rc, _, err = b.up(FAKE_RACE=str(b.ws))
        check(rc == 4 and "作業場所が不完全です" in err, f"{rc} {err}")
        check(b.ws.is_dir() and not list(b.ws.iterdir()) and not list((b.qs / "open-slide").glob("creating-*")), "置き換えた")


CRASH = """
import os, subprocess, sys
sys.path.insert(0, sys.argv[1])
from slidecore import open_slide_workspace as W
where = sys.argv[2]
real = subprocess.Popen
def popen(cmd, *a, **k):
    if "dev" not in cmd:
        return real(cmd, *a, **k)
    if where == "after":
        real(cmd, *a, **k)
    os._exit(9)
if where == "commit":
    W._commit = lambda *a: os._exit(9)
    W.ensure_workspace()
else:
    subprocess.Popen = popen
    W.main(["--no-open", "--port", sys.argv[3]])
"""


def crash(b, where, port=0):
    r = subprocess.run([sys.executable, "-c", CRASH, str(ROOT / "core"), where, str(port)], env=b.env, stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
    check(r.returncode == 9, f"{where}: 落ちる所まで進んでいない rc={r.returncode}")


def t_crash_around_popen():
    """起こす直前・直後に呼び出し元が落ちても、次に開くとき二重に起こさない"""
    if not posix_only():
        return
    with box() as b:
        check(b.run("--setup", "--open-slide", script=SETUP)[0] == 0, "導入")
        crash(b, "after", free_port())
        record = json.loads(b.record.read_text(encoding="utf-8"))
        check("starting" in record and "pid" not in record, str(record))
        rc, out, err = b.up()
        check(rc == 0 and len(b.calls("dev")) == 1 and url_port(out) == b.info()["port"], f"{out} {err} {b.calls('dev')}")
        rc, out, err = b.run("--stop")                          # 記録に PID が無いので止めず、PID を案内する
        check(rc == 1 and "動いていません" not in out and f"PID {b.info()['pid']}" in err and OS.pid_alive(b.info()["pid"]), out + err)
        b.record.unlink()
        rc, out, err = b.run("--stop")                          # 記録が無くても同じ
        check(rc == 1 and "動いていません" not in out and f"PID {b.info()['pid']}" in err, out + err)
    with box() as b:
        check(b.run("--setup", "--open-slide", script=SETUP)[0] == 0, "導入")
        crash(b, "before", free_port())
        record = json.loads(b.record.read_text(encoding="utf-8"))
        check("starting" in record and "pid" not in record and not b.calls("dev"), str(record))
        record["starting"] -= W.START_TIMEOUT - 3              # 残り 3 秒まで進める
        b.record.write_text(json.dumps(record), encoding="utf-8")
        began = time.monotonic()
        rc, out, err = b.up()
        check(rc == 0 and "応答を待っています" in out and time.monotonic() - began > 2 and len(b.calls("dev")) == 1, out + err)


def t_group_left_without_path():
    """作業場所のパスを含まない子だけが組に残れば、起こさず記録も消さない。組の番号の再利用なら開ける"""
    if not posix_only():
        return
    with box() as b:
        check(b.run("--setup", "--open-slide", script=SETUP)[0] == 0, "導入")
        go = "import subprocess,sys;sys.stdin.readline();p=subprocess.Popen(['/bin/sleep','60'],stdout=subprocess.DEVNULL);print(p.pid)"
        leader = subprocess.Popen([sys.executable, "-c", go], stdin=subprocess.PIPE, stdout=subprocess.PIPE, **OS.group_kwargs())
        start = OS.process_start(leader.pid)
        child = int(leader.communicate(b"\n", timeout=30)[0])
        try:
            record = json.dumps({"pid": leader.pid, "pgid": leader.pid, "start": start})
            b.record.write_text(record, encoding="utf-8")
            rc, _, err = b.up()
            check(rc == 1 and f"PID {child}" in err and not b.calls("dev"), err)
            rc, out, err = b.run("--stop")
            check(rc == 1 and f"PID {child}" in err and OS.pid_alive(child), out + err)
            check(b.record.read_text(encoding="utf-8") == record, "記録を変えた")
        finally:
            os.kill(child, signal.SIGTERM)                      # この試験が起こした子
        dummy = subprocess.Popen(["/bin/sleep", "60"], **OS.group_kwargs())
        try:
            b.record.write_text(json.dumps({"pid": dummy.pid, "pgid": dummy.pid, "start": "前のプロセス"}), encoding="utf-8")
            rc, out, err = b.up()
            check(rc == 0 and len(b.calls("dev")) == 1 and dummy.poll() is None, out + err)
        finally:
            dummy.kill()
            dummy.wait()


def t_same_path_gets_no_signal():
    """同じパスを参照する無関係なプロセスには、組の番号が同じでも信号を送らない"""
    if not posix_only():
        return
    with box() as b:
        b.record.parent.mkdir(parents=True)
        ws = b.ws.resolve()
        other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)", f"{ws}{os.sep}slides"], **OS.group_kwargs())
        try:
            check(any(f"{ws}{os.sep}" in c for _, c in OS.group_members(other.pid)), "パスが見えない")
            for start in ("前のプロセス", None):
                b.record.write_text(json.dumps({"pid": other.pid, "pgid": other.pid, "start": start}), encoding="utf-8")
                rc, _, err = b.run("--stop")
                check(rc == 1 and "停止しません" in err and other.poll() is None, err)
        finally:
            other.kill()
            other.wait()
    ws = tmp().resolve()
    sent = []
    with patched(OS, signal_group=lambda *a, **k: sent.append(a), pid_alive=lambda pid: False, group_alive=lambda pgid: True,
                 group_members=lambda pgid: [(7000, f"/usr/bin/tail {ws}{os.sep}log")]):
        record = {"pid": 5001, "pgid": 5001, "start": "a"}
        with patched(W, STOP_TIMEOUT=0.2):
            check(W._record_state(record, ws) == "mismatch" and W._terminate(record, ws) is False and not sent, str(sent))


def t_server_json_changes_while_starting():
    """起こした直後の照合の間に server.json が変わったら、読み直した内容で確かめる"""
    ws = tmp()
    file = W._server_file(ws)
    file.parent.mkdir(parents=True)

    def write(port):
        file.write_text(json.dumps({"port": port, "pid": 10, "token": "new"}), encoding="utf-8")

    class Proc:
        pid = 10

        def poll(self):
            return None

    seen = []

    def probe(_ws, info):
        seen.append(info["port"])
        if len(seen) == 1:
            write(6001)
        return ["127.0.0.1"], []

    write(6000)
    with patched(W, _probe=probe, _note_children=lambda base, record: None), patched(OS, process_group=lambda pid: 10):
        found = W._wait_ready(None, ws, Proc(), {}, "old", time.monotonic() + 5)
    check(found and found[0]["port"] == 6001 and seen == [6000, 6001], f"{found} {seen}")


def t_stop_sees_server_beside_another():
    """もう片方の口にほかのサーバが居ても、token の合うサーバがあれば「動いていません」と言わない"""
    base = tmp()
    file = W._server_file(PL.open_slide_workspace(base).resolve())
    file.parent.mkdir(parents=True)
    file.write_text(json.dumps({"port": 6000, "pid": 4321, "token": "t"}), encoding="utf-8")
    with patched(W, _probe=lambda ws, info: (["127.0.0.1"], ["::1"])):
        try:
            W.stop_server(base)
        except W.Problem as e:
            check(e.rc == 1 and "PID 4321" in str(e), str(e))
        else:
            check(False, "動いていないとした")


def t_stop_during_install():
    """導入中の --stop は「動いていません」と返さず、終わりを待って、起きたサーバを止める"""
    if not posix_only():
        return
    with box(FAKE_NPM_SLEEP="4") as b:
        port = free_port()
        caller = subprocess.Popen([sys.executable, str(SLIDE), "open-slide", "--no-open", "--port", str(port)], env=b.env,
                                  stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8")
        try:
            wait_until(lambda: len(b.calls("npm")) == 2, "導入が始まらない")
            check(not b.record.exists(), "導入中なのに記録がある")
            rc, out, err = b.run("--stop")
            check(rc == 0 and "導入中です" in out and "停止しました" in out and "動いていません" not in out, out + err)
            said, errors = caller.communicate(timeout=60)
            check(caller.returncode == 0, said + errors)
            check(len(b.calls("dev")) == 1 and closed(url_port(said)) and not b.record.exists(), said)
        finally:
            if caller.poll() is None:
                caller.kill()                                   # この試験が起こした呼び出し元
                caller.wait()


def t_stop_gives_up_waiting():
    """ロックを待つ上限を過ぎた --stop は、案内して rc=1"""
    base = tmp()
    root = PL.open_slide_root(base)
    root.mkdir(parents=True)
    fd = os.open(root / "lock", os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0), 0o600)
    saved = os.environ.get("QUICK_SLIDE_HOME")
    os.environ["QUICK_SLIDE_HOME"] = str(base)
    try:
        check(OS.lock_nowait(fd), "ロックが取れない")
        with patched(W, LOCK_TIMEOUT=0.3), contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
            rc = W.main(["--stop"])
        check(rc == 1 and "もう一度 `--stop` を実行してください" in err.getvalue() and "動いていません" not in out.getvalue(),
              f"{rc} {out.getvalue()} {err.getvalue()}")
    finally:
        os.close(fd)
        if saved is None:
            os.environ.pop("QUICK_SLIDE_HOME")
        else:
            os.environ["QUICK_SLIDE_HOME"] = saved


def t_crash_before_commit():
    """確定の直前に落ちても次の実行で作れ、先にある空のフォルダは置き換えない"""
    if not posix_only():
        return
    with box() as b:
        crash(b, "commit")
        check(not b.ws.exists(), "仮の場所が残った")
        rc, out, err = b.run("--setup", "--open-slide", script=SETUP)
        check(rc == 0 and (b.ws / "package-lock.json").is_file(), out + err)
    with box() as b:
        b.ws.mkdir(parents=True)
        inode = b.ws.stat().st_ino
        rc, _, err = b.up()
        check(rc == 4 and b.ws.stat().st_ino == inode and not list(b.ws.iterdir()), err)


def t_rename_unsupported():
    """置き換えない rename が使えなければ、普通の rename に落とさず rc=1"""
    def unsupported(a, b):
        raise OS.RenameUnsupported(1, "x")

    root = tmp()
    (root / "stage").mkdir()
    with patched(OS, rename_new=unsupported):
        try:
            W._commit(root / "stage", root / "workspace")
        except W.Problem as e:
            check(e.rc == 1 and not (root / "workspace").exists(), str(e))
        else:
            check(False, "確定した")


def t_new_workspace_has_no_sample_and_is_japanese():
    """新しく作る作業場所は、空の slides/ と日本語の設定。すでにある作業場所の見本は消さない"""
    if not posix_only():
        return
    with box() as b:
        check(b.up()[0] == 0, "初回")
        check([p.name for p in (b.ws / "slides").iterdir()] == [".folders.json"], "見本が残ったか、ほかを消した")
        config = (b.ws / "open-slide.config.ts").read_text(encoding="utf-8")
        check("locale: ja," in config and "@open-slide/core/locale" in config, config)
        mine = b.ws / "slides" / "getting-started" / "index.tsx"
        mine.parent.mkdir()
        mine.write_text("自分の", encoding="utf-8")
        b.run("--stop")
        before = snapshot(b.ws)
        check(b.up()[0] == 0 and snapshot(b.ws) == before, "すでにある作業場所を変えた")


def t_success_sentences():
    """成功の出力は 1 文で、URL の後ろに何も付けない。起こしたときも再利用も同じ"""
    for opened, no_open, head in ((True, False, "ブラウザで画面を開きました。"), (True, True, "画面の用意ができました。"),
                                  (False, False, "ブラウザを開けませんでした。")):
        with patched(W.webbrowser, open=lambda url: opened), contextlib.redirect_stdout(io.StringIO()) as out:
            W._show(5000, no_open)
        said = out.getvalue()
        check(said.startswith(head) and said.endswith(" http://localhost:5000/\n") and said.count("\n") == 1, said)
    if not posix_only():
        return
    with box() as b:
        first, second = b.up()[1], b.up()[1]
        check(first.splitlines()[-1] == second.splitlines()[-1] and "画面の用意ができました。" in second, first + second)


def t_node_messages():
    """Node が無いのと、今の版では動かないのを、別の 1 行で言う"""
    if not posix_only():
        return
    with box(FAKE_NODE_VERSION="v21.7.0") as b:
        err = b.up()[2]
        check("この Node.js（v21.7.0）では動きません。" in err and "古い" not in err and err.count("\n") == 1, err)
        (b.bin / "node").unlink()
        b.env["PATH"] = str(b.bin)
        err = b.up()[2]
        check("Node.js が見つかりません。" in err and err.count("\n") == 1, err)


def staging(root: Path, name: str, mark: bytes | None = None) -> Path:
    """中身のある一時のフォルダ。mark を省くと、この道具が置くのと同じ印を付ける（b"" なら印なし）。"""
    folder = root / name
    (folder / "workspace").mkdir(parents=True)
    (folder / "workspace" / "file").write_text("x", encoding="utf-8")
    content = W._mark(name) if mark is None else mark
    if content:
        (folder / W.STAGING_MARK).write_bytes(content)
    return folder


def t_leftover_staging_is_swept():
    """途中で終わった導入の一時のフォルダは開くたびに消す。印の無い物・違う物は、同じ名前でも中身ごと残す"""
    if not posix_only():
        return
    with box() as b:
        check(b.up()[0] == 0, "初回")
        root = b.qs / "open-slide"
        outside = tmp() / "outside"
        outside.mkdir()
        (outside / "keep").write_text("k", encoding="utf-8")
        gone = staging(root, "creating-ab12_xyz")
        (gone / "workspace" / "inner-link").symlink_to(outside)
        empty = root / "creating-empty123"                     # 空なら印が無くても消える
        empty.mkdir()
        unmarked = root / "creating-nomark12"                  # 中身があって印が無ければ残る
        unmarked.mkdir()
        (unmarked / "memo.txt").write_text("m", encoding="utf-8")
        extra = staging(root, "creating-extra123")
        (extra / "memo.txt").write_text("m", encoding="utf-8")
        linked = staging(root, "creating-marklink", b"")
        (outside / "mark").write_bytes(W._mark(linked.name))
        (linked / W.STAGING_MARK).symlink_to(outside / "mark")
        kept = [staging(root, "creating-abc12345", b""), staging(root, "creating-wrong123", W._mark("creating-other123")),
                extra, linked, staging(root, "creating-mine"), staging(root, "creating-ab12_xyz-old"),
                staging(root, "my-creating-ab12_xyz")]
        away = staging(outside, "creating-link1234")
        (root / "creating-link1234").symlink_to(away)
        (root / "creating-file1234").write_text("f", encoding="utf-8")
        inner = root / "creating-wslink12"
        inner.mkdir()
        (inner / W.STAGING_MARK).write_bytes(W._mark(inner.name))
        (inner / "workspace").symlink_to(outside)
        check(b.up()[0] == 0, "2 回目")                       # 作業場所がすでにあっても片付ける
        check(not gone.exists() and not empty.exists(), sorted(p.name for p in root.iterdir()))
        check((unmarked / "memo.txt").is_file(), "印の無いフォルダの中身を消した")
        check(all((f / "workspace" / "file").is_file() for f in [*kept, away]), "中身を消した")
        check((root / "creating-link1234").is_symlink() and (root / "creating-file1234").is_file()
              and (inner / "workspace").is_symlink(), "リンクかファイルを消した")
        check((outside / "keep").is_file() and (b.ws / "package.json").is_file(), "外か workspace/ を消した")

        stuck = staging(root, "creating-stuck123")
        (stuck / "workspace").chmod(0o500)                    # 中のファイルを消せない
        try:
            rc, out, err = b.up()                             # 消せなくても開ける
            check(rc == 0 and (stuck / "workspace" / "file").is_file() and (stuck / W.STAGING_MARK).is_file(), out + err)
        finally:
            (stuck / "workspace").chmod(0o700)
        check(b.up()[0] == 0 and not stuck.exists(), "次の回に消えない")

        stuck = staging(root, "creating-rmdir123")
        def refuse(self):
            raise OSError("使用中")
        with patched(W.Path, rmdir=refuse):                   # 最後の rmdir だけが失敗する
            W._sweep(b.qs)
        check(stuck.is_dir() and not list(stuck.iterdir()), "空のフォルダが残るはず")
        W._sweep(b.qs)
        check(not stuck.exists(), "次の回に消えない")


def t_interrupted_install_is_swept():
    """導入を途中で落とした後、次に開くと一時のフォルダが消える（npm の子が残っていても）"""
    if not posix_only():
        return
    with box() as b:
        root, pid_file = b.qs / "open-slide", b.qs.parent / "npm.pid"
        first = subprocess.Popen([sys.executable, str(SLIDE), "open-slide", "--no-open", "--port", str(free_port())],
                                 env={**b.env, "FAKE_NPM_SLEEP": "60", "FAKE_NPM_PID": str(pid_file)},
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        npm = None
        try:
            deadline = time.monotonic() + 30
            while not (pid_file.is_file() and pid_file.read_text(encoding="utf-8")) and time.monotonic() < deadline:
                time.sleep(0.05)
            npm = int(pid_file.read_text(encoding="utf-8"))
            first.kill()
            first.wait(timeout=30)
            left = list(root.glob("creating-*"))
            check(len(left) == 1 and (left[0] / W.STAGING_MARK).is_file(), str(left))
            rc, out, err = b.up()
            check(rc == 0 and not list(root.glob("creating-*")), out + err)
        finally:
            if first.poll() is None:
                first.kill()
                first.wait(timeout=30)
            if npm is not None and OS.pid_alive(npm):         # この試験が起こさせた子だけを止める
                os.kill(npm, signal.SIGTERM)


def t_screen_guide():
    """画面の選び方と、開いた後に言うことが、案内にそろっている"""
    entry = (ROOT / "skills" / "quick-slide" / "SKILL.md").read_text(encoding="utf-8")
    for words in ("画面を開くとき", "聞き返さずに", "open-slide の画面に今までの形の資料は出ない", "まだ資料はありません",
                  "CLI の言葉は利用者に見せない", "`screen` の画面だけの話",
                  "open-slide に出したデッキを「見せて」と言われたときも、open-slide の画面を開く",
                  "- open-slide の画面: open-slide に出したデッキの一覧", "- `screen` の画面: その資料のページ", "`screen <作業フォルダ>`"):
        check(words in entry, words)
    for path in ("skills/quick-slide/references/setup.md", "docs/adr/0063-open-slide-workspace.md", "skills/image-slide/SKILL.md"):
        text = (ROOT / path).read_text(encoding="utf-8")
        check("今までの形の資料" in text, path)
    check("「見せて」と言われたら、その画面を開く" in (ROOT / "skills" / "image-slide" / "SKILL.md").read_text(encoding="utf-8"), "見せて")


def t_install_failures():
    """導入の失敗は rc=1 で何も残さず、不完全な作業場所は消さず直さず rc=4"""
    if not posix_only():
        return
    with box(FAKE_NPM="fail") as b:
        rc, out, err = b.up()
        check(rc == 1 and "通信を確認して" in err and "install.log" in err, f"{rc} {err}")
        check(not b.ws.exists() and not list((b.qs / "open-slide").glob("creating-*")), "残った")
    with box() as b:
        deck = b.ws / "slides" / "mine" / "index.tsx"
        deck.parent.mkdir(parents=True)
        deck.write_text("export default [];\n", encoding="utf-8")
        before = snapshot(b.ws)
        rc, _, err = b.up()
        check(rc == 4 and "作業場所が不完全です（" in err and "open-slide.config.ts" in err, f"{rc} {err}")
        check(snapshot(b.ws) == before and not b.calls("npx") and not b.calls("dev"), "触った")


def t_node_missing_or_old():
    """Node が無い・古いときは、1 行で言って rc=4。何も作らない"""
    if not posix_only():
        return
    for version in ("v18.0.0", "v22.11.0", None):
        with box(**({"FAKE_NODE_VERSION": version} if version else {})) as b:
            if version is None:
                (b.bin / "node").unlink()
                b.env["PATH"] = str(b.bin)
            for args, script in ((("--no-open", "--port", str(free_port())), SLIDE), (("--setup", "--open-slide"), SETUP)):
                rc, out, err = b.run(*args, script=script)
                said = err if script == SLIDE else out
                check(rc == 4 and W.NODE_MESSAGE in said, f"{version} {rc} {out} {err}")
            check(not b.qs.exists() and not b.calls("npx"), "何かを作った")


def t_start_failures():
    """起きないサーバは上限で打ち切り、自分が起こしたものと記録を残さない"""
    if not posix_only():
        return
    for mode in ("exit", "hang"):
        with box(FAKE_DEV=mode) as b:
            old, W.START_TIMEOUT = W.START_TIMEOUT, 3
            saved = dict(os.environ)
            os.environ.update(b.env)
            try:
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as err:
                    began = time.monotonic()
                    rc = W.main(["--no-open", "--port", str(free_port())])
                check(rc == 1 and "サーバを起動できませんでした" in err.getvalue() and time.monotonic() - began < 30, f"{rc} {err.getvalue()}")
                check(not b.record.exists(), "記録が残った")
                for line in b.calls("dev"):
                    check(not OS.pid_alive(int(line.split()[1])), "起こしたものが残った")
            finally:
                W.START_TIMEOUT = old
                os.environ.clear()
                os.environ.update(saved)
    check(W.START_TIMEOUT == 90, "上限は 90 秒")


def t_browser_cannot_open():
    """ブラウザを開けなければ URL を言う"""
    old = W.webbrowser.open
    W.webbrowser.open = lambda url: False
    try:
        with contextlib.redirect_stdout(io.StringIO()) as out:
            W._show(5000, no_open=False)
    finally:
        W.webbrowser.open = old
    check(out.getvalue() == "ブラウザを開けませんでした。次の URL を開いてください: http://localhost:5000/\n", out.getvalue())


def t_arguments():
    """引数の誤りは rc=2 で、何も作らない"""
    b = Box()
    for args in (("--port", "0"), ("--port", "70000"), ("--port", "abc"), ("--stop", "--port", "5000"), ("--stop", "--no-open")):
        check(b.run(*args)[0] == 2, str(args))
    check(not b.qs.exists(), "作った")
    rc, out, _ = b.run("--stop")
    check(rc == 0 and "動いていません" in out and not b.qs.exists(), out)


def t_setup_and_doctor():
    """--setup --open-slide は作るだけ（--yes も受ける）。--doctor は 3 通りを言い、ready を変えず何も書かない"""
    if not posix_only():
        return

    def doctor(b):
        rc, out, _ = b.run("--doctor", script=SETUP)
        data = json.loads(out.strip().splitlines()[-1])
        item = next(c for c in data["checks"] if c["id"] == "open_slide")
        check(data["checks"][-1] is item and item["needed_for"] == [], "末尾に足すだけ")
        return rc, data["ready"], item

    b = Box()
    rc0, ready0, item = doctor(b)
    check("未作成" == item["detail"] and item["level"] == "warn" and not b.qs.exists(), str(item))
    for args in (("--open-slide",), ("--doctor", "--open-slide")):
        rc, out, _ = b.run(*args, script=SETUP)
        check(rc == 2 and "--open-slide は --setup と一緒に使います。" in out and not b.qs.exists(), out)
    for _ in range(2):
        rc, out, err = b.run("--setup", "--open-slide", "--yes", script=SETUP)
        data = json.loads(out.strip().splitlines()[-1])
        check(rc == 0 and data["ok"] and Path(data["open_slide"]).name == "workspace", out + err)
    check(len(b.calls("npm")) == 2 and not b.calls("dev"), "作り直した・起こした")
    rc1, ready1, item = doctor(b)
    check(item["level"] == "ok" and item["detail"].startswith("ok") and (rc1, ready1) == (rc0, ready0), str(item))
    (b.ws / "open-slide.config.ts").unlink()
    rc2, ready2, item = doctor(b)
    check(item["level"] == "ng" and "open-slide.config.ts" in item["detail"] and (rc2, ready2) == (rc0, ready0), str(item))
    other = tmp() / "別の置き場"
    rc, out, err = b.run("--setup", "--open-slide", "--home", str(other), script=SETUP)
    check(rc == 0 and (other / "open-slide" / "workspace" / "package-lock.json").is_file(), out + err)


def nothing_made(b):
    check(not b.ws.exists() and not list((b.qs / "open-slide").glob("creating-*")), "作業場所か一時フォルダが残った")


def t_one_fixed_version():
    """固定する版は 1 か所で、同梱の open-slide の版と一致する"""
    manifest = json.loads((ROOT / "open-slide" / "package.json").read_text(encoding="utf-8"))
    check(W.CORE_SOURCE == ROOT.resolve() / "open-slide" and manifest["version"] == W.CORE_VERSION, str(manifest["version"]))
    check(W.CORE_TARBALL == f"open-slide-core-{W.CORE_VERSION}.tgz" and W.CORE_DEPENDENCY == f"file:{W.CORE_TARBALL}", W.CORE_TARBALL)


@contextlib.contextmanager
def patched_env(env):
    """このプロセスで導入を呼ぶときの、偽の道具と使い捨ての置き場。"""
    saved = dict(os.environ)
    os.environ.clear()
    os.environ.update(env)
    try:
        yield
    finally:
        os.environ.clear()
        os.environ.update(saved)


def t_missing_or_wrong_source():
    """同梱の配布元が無い・版が違うなら、npm を呼ばずに止まり、公開の版に切り替えない"""
    if not posix_only():
        return
    for manifest in (None, {"name": W.CORE_NAME, "version": "0.0.1"}, {"name": "other", "version": W.CORE_VERSION}):
        source = tmp()
        if manifest:
            (source / "package.json").write_text(json.dumps(manifest), encoding="utf-8")
        with box() as b:
            with patched(W, CORE_SOURCE=source), patched_env(b.env):
                try:
                    W.ensure_workspace()
                except W.Problem as e:
                    check(e.rc == 1 and "同梱の open-slide" in str(e) and "通信" not in str(e), str(e))
                else:
                    check(False, f"受け付けた: {manifest}")
            check(not b.calls("npm") and not b.calls("npx") and not b.ws.exists(), "何かを呼んだ")


def t_pack_failure_is_not_a_network_error():
    """pack の失敗は通信とは別の案内で止まり、途中の物を残さない"""
    if not posix_only():
        return
    with box(FAKE_NPM="pack-fail") as b:
        rc, _, err = b.up()
        check(rc == 1 and "配布ファイルを作れませんでした" in err and "通信" not in err, f"{rc} {err}")
        check(len(b.calls("npm")) == 1 and not b.calls("dev"), str(b.calls("npm")))
        nothing_made(b)


def t_install_that_is_not_the_bundled_one():
    """lock が公開の registry を指す・integrity が違う・install の失敗は、作業場所を確定しない"""
    if not posix_only():
        return
    for mode in ("registry", "integrity", "fail"):
        with box(FAKE_NPM=mode) as b:
            rc, _, err = b.up()
            check(rc == 1 and "導入に失敗しました" in err and not b.calls("dev"), f"{mode} {rc} {err}")
            nothing_made(b)


def t_existing_workspace_is_left_alone():
    """公開の版を入れてある作業場所は、pack も検証もせず、中身と時刻を変えない"""
    if not posix_only():
        return
    with box() as b:
        core = b.ws / "node_modules" / "@open-slide" / "core"
        core.mkdir(parents=True)
        (core / "package.json").write_text('{"version": "2.5.0"}', encoding="utf-8")
        (core / "bin.js").write_text("", encoding="utf-8")
        (b.ws / "package.json").write_text('{"dependencies": {"@open-slide/core": "2.5.0"}}', encoding="utf-8")
        (b.ws / "open-slide.config.ts").write_text(CONFIG, encoding="utf-8")
        before = snapshot(b.ws)
        rc, out, err = b.run("--setup", "--open-slide", script=SETUP)
        check(rc == 0, out + err)
        rc, out, err = b.up()
        check(rc == 0 and not b.calls("npm") and snapshot(b.ws) == before, out + err)


def note_lines(path: Path) -> int:
    return path.read_text(encoding="utf-8").count(W.CHECK_NOTE)


def t_check_note_once():
    """新しい作業場所の案内文の末尾に検査の 1 行が 1 回だけ付き、導入をもう一度流しても増えない"""
    if not posix_only():
        return
    with box() as b:
        for _ in range(2):
            rc, out, err = b.run("--setup", "--open-slide", script=SETUP)
            check(rc == 0 and not err, out + err)
        agents = b.ws / "AGENTS.md"
        check((b.ws / "CLAUDE.md").is_symlink() and os.readlink(b.ws / "CLAUDE.md") == "AGENTS.md", "リンクが変わった")
        check(note_lines(agents) == 1 and agents.read_text(encoding="utf-8").endswith(W.CHECK_NOTE + "\n"), agents.read_text(encoding="utf-8"))
        check("slide.py" not in W.CHECK_NOTE and "/" not in W.CHECK_NOTE.split("<!--")[0], "実行ファイルの場所を書いた")


def noted(make) -> tuple[Path, bool]:
    """make で案内文を置いた一時の場所に 1 行を足し、(場所, 見送ったか) を返す。2 回流しても同じ。"""
    stage = tmp()
    make(stage)
    first = W._add_check_note(stage)
    before = snapshot_all(stage)
    check(W._add_check_note(stage) is first and snapshot_all(stage) == before, "2 回目で変わった")
    return stage, first


def t_check_note_shapes():
    """案内文のどの形でも失敗せず、足せる方に 1 回だけ足し、足せない物があれば知らせる。外のファイルは変えない"""
    if not posix_only():
        return
    outer = tmp()
    outside = outer / "outside.md"
    outside.write_text("外\n", encoding="utf-8")
    before = snapshot_all(outer)

    def write(name, body="中身\n"):
        return lambda s: (s / name).write_text(body, encoding="utf-8")

    def link(name, to):
        return lambda s: (s / name).symlink_to(to)

    def both(*makes):
        return lambda s: [m(s) for m in makes]

    def inner(s):
        (s / "docs").mkdir()
        (s / "docs" / "guide.md").write_text("中の別の案内\n", encoding="utf-8")
        (s / "CLAUDE.md").symlink_to("docs/guide.md")

    agents, claude = write("AGENTS.md"), write("CLAUDE.md", "別の中身\n")
    # (置き方, 見送るか, 1 行が入るファイル)
    for n, (make, skipped, added) in enumerate((
            (write("AGENTS.md", "改行なし"), False, ["AGENTS.md"]),
            (both(agents, link("CLAUDE.md", "AGENTS.md")), False, ["AGENTS.md"]),
            (both(agents, claude), False, ["AGENTS.md", "CLAUDE.md"]),
            (both(agents, inner), False, ["AGENTS.md", "docs/guide.md"]),
            (lambda s: None, True, []),
            (claude, True, ["CLAUDE.md"]),
            (both(lambda s: (s / "AGENTS.md").mkdir(), claude), True, ["CLAUDE.md"]),
            (lambda s: os.mkfifo(s / "AGENTS.md"), True, []),
            (both(link("AGENTS.md", outside), link("CLAUDE.md", "AGENTS.md")), True, []),
            (both(agents, link("CLAUDE.md", outside)), True, ["AGENTS.md"]),
            (both(agents, link("CLAUDE.md", "無い.md")), True, ["AGENTS.md"]),
            (both(agents, link("CLAUDE.md", "CLAUDE.md")), True, ["AGENTS.md"]),
            (both(agents, lambda s: (s / "CLAUDE.md").mkdir()), True, ["AGENTS.md"]),
    )):
        stage, said = noted(make)
        check(said is skipped, f"{n}: 見送り {said}")
        files = [p for p in stage.rglob("*") if p.is_file() and not p.is_symlink()]
        got = sorted(p.relative_to(stage).as_posix() for p in files if note_lines(p))
        check(got == added and all(note_lines(p) <= 1 for p in files), f"{n}: {got}")
        check(snapshot_all(outer) == before, f"{n}: 外が変わった")


def t_check_note_io_failures():
    """読み・書き・行き先の解決に失敗しても例外にせず、元の中身を残し、もう片方には足す"""
    if not posix_only():
        return
    for method, broken in (("read_bytes", "AGENTS.md"), ("open", "AGENTS.md"), ("read_bytes", "CLAUDE.md"), ("open", "CLAUDE.md"),
                           ("resolve", "CLAUDE.md")):
        stage = tmp()
        (stage / "AGENTS.md").write_text("a\n", encoding="utf-8")
        (stage / "CLAUDE.md").write_text("c\n", encoding="utf-8")
        real = getattr(Path, method)

        def fail(path, *a, **k):
            mode = a[0] if a else k.get("mode", "r")
            if path.name == broken and (method != "open" or mode == "ab"):
                raise (RuntimeError if method == "resolve" else PermissionError)("注入した失敗")
            return real(path, *a, **k)

        with patched(Path, **{method: fail}):
            said = W._add_check_note(stage)
        other = "CLAUDE.md" if broken == "AGENTS.md" else "AGENTS.md"
        check(said and note_lines(stage / other) == 1 and note_lines(stage / broken) == 0, f"{method} {broken}: {said}")
        check((stage / broken).read_text(encoding="utf-8") == ("a\n" if broken == "AGENTS.md" else "c\n"), "元の中身が変わった")


def t_check_note_same_file():
    """同じ実体でも、AGENTS.md の回で足せなければ CLAUDE.md の側で 1 回だけ足し、知らせは 1 行"""
    if not posix_only():
        return

    def links(s):
        (s / "docs").mkdir()
        (s / "docs" / "guide.md").write_text("案内\n", encoding="utf-8")
        for name in ("AGENTS.md", "CLAUDE.md"):
            (s / name).symlink_to("docs/guide.md")

    stage, said = noted(links)
    check(said and note_lines(stage / "docs" / "guide.md") == 1, str(said))
    for method in ("read_bytes", "open"):                  # AGENTS.md の回の読み・書きだけが失敗する
        stage = tmp()
        (stage / "AGENTS.md").write_text("a\n", encoding="utf-8")
        (stage / "CLAUDE.md").symlink_to("AGENTS.md")
        real, failed = getattr(Path, method), []

        def fail(path, *a, **k):
            if not failed and path.name == "AGENTS.md" and (method != "open" or (a[0] if a else k.get("mode")) == "ab"):
                failed.append(path)
                raise PermissionError("注入した失敗")
            return real(path, *a, **k)

        with patched(Path, **{method: fail}):
            said = W._add_check_note(stage)
        check(said and failed and note_lines(stage / "AGENTS.md") == 1, f"{method}: {said}")


def t_check_note_same_file_setup():
    """2 つのリンクが同じファイルを指す作業場所でも、導入は成功し、1 行が 1 回・知らせが 1 行"""
    if not posix_only():
        return
    with box() as b:
        npx = b.bin / "npx"
        text = npx.read_text(encoding="utf-8")
        changed = text.replace('(ws / "AGENTS.md").write_text', '(ws / "guide.md").write_text').replace(
            '(ws / "CLAUDE.md").symlink_to("AGENTS.md")', '(ws / "CLAUDE.md").symlink_to("guide.md"); (ws / "AGENTS.md").symlink_to("guide.md")')
        check(changed != text, "偽の init を変えられない")
        npx.write_text(changed, encoding="utf-8")
        rc, out, err = b.run("--setup", "--open-slide", script=SETUP)
        check(rc == 0 and err.splitlines() == [W.CHECK_SKIPPED] and note_lines(b.ws / "guide.md") == 1, f"{rc} {out} {err}")


def without_agents(b) -> None:
    """偽の init が AGENTS.md を作らないようにする（CLAUDE.md は行き先の無いリンクになる）。"""
    npx = b.bin / "npx"
    kept = [ln for ln in npx.read_text(encoding="utf-8").splitlines() if '"AGENTS.md").write_text' not in ln]
    npx.write_text("\n".join(kept) + "\n", encoding="utf-8")


def t_check_note_skipped_setup():
    """足せなくても導入は成功し、標準エラーに 1 行だけ出る。もう一度流しても、書かず知らせない"""
    if not posix_only():
        return
    with box() as b:
        without_agents(b)
        rc, out, err = b.run("--setup", "--open-slide", script=SETUP)
        check(rc == 0 and err.splitlines() == [W.CHECK_SKIPPED], f"{rc} {out} {err}")
        check("導入しました" in out and json.loads(out.strip().splitlines()[-1])["ok"] and "案内:" not in out, out)
        check(not (b.ws / "AGENTS.md").exists(), "作った")
        before = snapshot_all(b.ws)
        rc, out, err = b.run("--setup", "--open-slide", script=SETUP)
        check(rc == 0 and not err and snapshot_all(b.ws) == before, f"{rc} {out} {err}")


def t_check_note_skipped_open():
    """画面を開く入口でも同じ 1 行が出て、最後の行は URL の成功文のまま"""
    if not posix_only():
        return
    with box() as b:
        without_agents(b)
        rc, out, err = b.up()
        check(rc == 0 and err.splitlines() == [W.CHECK_SKIPPED] and url_port(out) == b.info()["port"], f"{rc} {out} {err}")
        rc, out, err = b.up()
        check(rc == 0 and not err, err)


RACE = """
import shutil, sys
sys.path.insert(0, sys.argv[1])
from slidecore import open_slide_workspace as W
W._commit = lambda stage, ws: shutil.copytree(stage, ws, symlinks=True) is None
W.ensure_workspace()
"""


def t_check_note_silent_when_beaten():
    """ほかが先に作業場所を置いたら、捨てる側の知らせは出さない"""
    if not posix_only():
        return
    with box() as b:
        without_agents(b)
        r = subprocess.run([sys.executable, "-c", RACE, str(ROOT / "core")], env=b.env, stdin=subprocess.DEVNULL,
                           capture_output=True, encoding="utf-8", timeout=120)
        check(r.returncode == 0 and not r.stderr and b.ws.is_dir(), r.stdout + r.stderr)


def t_existing_workspace_untouched():
    """先にある作業場所は、導入と起動を流しても、ファイルの内容と更新時刻が変わらない"""
    if not posix_only():
        return
    with box() as b:
        core = b.ws / "node_modules" / "@open-slide" / "core"
        core.mkdir(parents=True)
        for path, body in ((b.ws / "package.json", "{}"), (b.ws / "open-slide.config.ts", CONFIG), (b.ws / "AGENTS.md", "自分の案内\n"),
                           (core / "package.json", '{"version": "2.6.0"}'), (core / "bin.js", "")):
            path.write_text(body, encoding="utf-8")
            os.utime(path, (1_600_000_000, 1_600_000_000))
        before = snapshot(b.ws)
        rc, out, err = b.run("--setup", "--open-slide", script=SETUP)
        check(rc == 0, out + err)
        rc, out, err = b.up()
        check(rc == 0, out + err)
        check(snapshot(b.ws) == before and not (b.ws / "CLAUDE.md").exists() and not b.calls("npx"), "既にある作業場所に書いた")


def t_setup_touches_nothing_in_existing_workspace():
    """導入を流す前後で、先にある作業場所は、記録やリンクも含めて何も変わらない"""
    if not posix_only():
        return
    with box() as b:
        core = b.ws / "node_modules" / "@open-slide" / "core"
        core.mkdir(parents=True)
        server = b.ws / "node_modules" / ".open-slide"
        server.mkdir()
        (b.ws / "slides").mkdir()
        for path, body in ((b.ws / "package.json", "{}"), (b.ws / "open-slide.config.ts", CONFIG), (b.ws / "AGENTS.md", "自分の案内\n"),
                           (core / "package.json", '{"version": "2.6.0"}'), (core / "bin.js", ""),
                           (server / "server.json", '{"port": 1, "pid": 2, "token": "old"}')):
            path.write_text(body, encoding="utf-8")
            os.utime(path, (1_600_000_000, 1_600_000_000))
        (b.ws / "CLAUDE.md").symlink_to("AGENTS.md")
        before = snapshot_all(b.ws)
        rc, out, err = b.run("--setup", "--open-slide", script=SETUP)
        check(rc == 0 and not err, out + err)
        check(snapshot_all(b.ws) == before, "既にある作業場所が変わった")
