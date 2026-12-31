"""ブラウザの起動に失敗しても、プロセスとプロフィールを残さない。"""

from __future__ import annotations

import contextlib
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from helpers import REPO
from live import browser, watch


class FakeProc:
    """終わらせる時を試験が決める、本物でない子。"""

    pid = 999999999

    def __init__(self) -> None:
        self.rc = None

    def poll(self):
        return self.rc

    def wait(self, timeout=None):
        if self.rc is None:
            raise subprocess.TimeoutExpired("fake", timeout)
        return self.rc

    def kill(self) -> None:
        pass


class PlatformFlagTests(unittest.TestCase):
    def test_mock_keychain_is_only_for_mac(self) -> None:
        for name, want in (("darwin", ["--use-mock-keychain"]), ("linux", []), ("win32", [])):
            with patch.object(browser.sys, "platform", name):
                self.assertEqual(browser.platform_flags(), want, name)


class BrowserRetryTests(unittest.TestCase):
    """止められなかった後の再試行が、ほかのプロセスに作用しない（Chrome は起こさない・合図も送らない）。"""

    def make(self) -> "browser.Browser":
        b = browser.Browser.__new__(browser.Browser)
        b.profile = Path(tempfile.mkdtemp(prefix="quick-slide-chrome-"))
        self.addCleanup(shutil.rmtree, b.profile, True)
        b.pages, b.proc, b._stop_failed = [], FakeProc(), False
        browser._open.append(b)
        self.addCleanup(lambda: b in browser._open and browser._open.remove(b))
        return b

    def windows(self, sent: list):
        """Windows を模擬する。taskkill は記録するだけで実行しない。"""
        def run(cmd, **kw):
            sent.append(cmd)
            return subprocess.CompletedProcess(cmd, 0)

        for patcher in (patch.object(browser.oscompat, "WINDOWS", True), patch.object(browser.oscompat, "group_kwargs", dict),
                        patch.object(browser.oscompat.subprocess, "run", run)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_windows_retry_without_job(self):
        """Job を作れず親が終わった後は、止まったと確認できない。プロファイルと登録を残す。"""
        b, sent = self.make(), []
        self.windows(sent)
        with self.assertRaises(RuntimeError):
            b.close()
        self.assertTrue(b.profile.exists() and b in browser._open)
        self.assertEqual([c[-1] for c in sent], [str(FakeProc.pid)])          # 生きている間は自分の PID だけ
        b.proc.rc = 1
        with self.assertRaisesRegex(RuntimeError, "確認できない"):
            b.close()
        self.assertEqual(len(sent), 1, "終わった PID に taskkill を送った")
        self.assertTrue(b.profile.exists() and b in browser._open)

    def test_windows_retry_after_closing_job(self):
        """持っていた Job を閉じた後は、中は止まっている。片付けて、何も送らない。"""
        b, sent = self.make(), []
        self.windows(sent)
        b.proc._oscompat_job = 1
        kernel = patch.object(browser.oscompat, "_k32", create=True)
        kernel.start()
        self.addCleanup(kernel.stop)
        with patch.object(browser.oscompat, "stop_group", lambda proc, **kw: False), self.assertRaises(RuntimeError):
            b.close()
        self.assertTrue(b.profile.exists() and b in browser._open)
        b.proc.rc = 1
        b.close()
        self.assertEqual(sent, [])
        self.assertFalse(b.profile.exists() or b in browser._open)

    @unittest.skipIf(os.name == "nt", "mac・Linux の形")
    def test_posix_retry_after_reap_sends_nothing(self):
        b, stops, alive = self.make(), [], [True]
        with patch.object(browser.oscompat, "stop_group", lambda proc, **kw: bool(stops.append(1))), \
                patch.object(browser.oscompat, "group_alive", lambda pid: alive[0]):
            with self.assertRaises(RuntimeError):
                b.close()
            b.proc.rc = 1                      # 親は回収済み。番号は使い回されうるので、見るだけ
            with self.assertRaises(RuntimeError):
                b.close()
            self.assertEqual(len(stops), 1)
            self.assertTrue(b.profile.exists() and b in browser._open)
            alive[0] = False
            b.close()
        self.assertFalse(b.profile.exists() or b in browser._open)


class BrowserStartupTests(unittest.TestCase):
    def launch(self, script):
        real_spawn = browser.oscompat.popen_group
        children, profiles = [], []

        def spawn(cmd, **kwargs):
            profiles.append(Path(next(arg.split("=", 1)[1] for arg in cmd if arg.startswith("--user-data-dir="))))
            child = real_spawn([sys.executable, "-c", script], **kwargs)
            children.append(child)
            self.addCleanup(browser.oscompat.kill_group, child)
            return child

        return spawn, children, profiles

    def test_timeout_reaps_child_and_removes_profile(self):
        spawn, children, profiles = self.launch("import time; time.sleep(60)")
        with patch.object(browser, "chrome_path", return_value=sys.executable), \
                patch.object(browser.oscompat, "popen_group", side_effect=spawn), \
                patch.object(browser.Browser, "_wait_for_port", side_effect=RuntimeError("startup timeout")):
            with self.assertRaisesRegex(RuntimeError, "startup timeout"):
                browser.Browser()
        self.assertIsNotNone(children[0].poll())
        self.assertFalse(profiles[0].exists())

    def test_early_exit_reports_stderr_and_removes_profile(self):
        spawn, children, profiles = self.launch("import sys; print('startup diagnostic', file=sys.stderr); sys.exit(3)")
        with patch.object(browser, "chrome_path", return_value=sys.executable), \
                patch.object(browser.oscompat, "popen_group", side_effect=spawn):
            with self.assertRaisesRegex(RuntimeError, "(?s)exit 3.*startup diagnostic"):
                browser.Browser()
        self.assertIsNotNone(children[0].poll())
        self.assertFalse(profiles[0].exists())


START = """import sys, unittest, time, signal
from pathlib import Path
from live import browser
ROOT = Path(sys.argv[1])
def start():
    b = browser.Browser()
    b.open("data:text/html,x")
    return b
def ready():
    (ROOT / "ready").write_text("x")
    time.sleep(60)
"""


# 本物の Chrome の代わりに、SIGTERM のあと少しかかって終わる子を起こす（停止の途中に合図を送るため）
SLOW_CHROME = """import os
SLOW = (
    "import os, signal, sys, time\\n"
    "def term(*a):\\n"
    "    open(sys.argv[1] + '/stopping', 'w').close(); time.sleep(3); os._exit(0)\\n"
    "signal.signal(signal.SIGTERM, term)\\n"
    "open(sys.argv[1] + '/pid', 'w').write(str(os.getpid()))\\n"
    "time.sleep(40)\\n")
real_popen = browser.oscompat.popen_group
browser.oscompat.popen_group = lambda cmd, **kw: real_popen([sys.executable, "-c", SLOW, str(ROOT)], **kw)
def port(self):
    while not (ROOT / "pid").exists() or not (ROOT / "pid").read_text():
        time.sleep(0.02)
    return 1
browser.Browser._wait_for_port = port
"""


@unittest.skipIf(os.name == "nt", "Windows では未確認")
@unittest.skipUnless(browser.available(), "Chrome が無い環境")
class BrowserCleanupTests(unittest.TestCase):
    """呼び側が close しなくても・途中で落ちても・止められても、Chrome とプロファイルが残らない。"""

    def run_script(self, r, body: str) -> None:
        env = r.env(PYTHONPATH=os.pathsep.join([str(REPO / "tests"), str(REPO / "src")]))
        r.start([sys.executable, "-c", START + body, str(r.root)], env)

    def check(self, body: str, rc: int = 1) -> None:
        with watch.run() as r:
            self.run_script(r, body)
            self.assertEqual(r.finish(), rc, r.said())

    def stopped(self, body: str, sig: int, *, group: bool = False, rc: int | None = None) -> None:
        with watch.run() as r:
            self.run_script(r, body)
            r.until("Chrome の起動", lambda: (r.root / "ready").exists() and r.chrome_up())
            (os.killpg if group else os.kill)(r.proc.pid, sig)
            got = r.finish()
            self.assertEqual(got, -sig if rc is None else rc, r.said())

    def test_browser_normal(self):
        self.check("b = start(); b.close(); b.close()", rc=0)

    def test_browser_start_timeout(self):
        self.check("""real = browser.Browser._wait_for_port
def late(self):
    time.sleep(0.5)
    return real(self, 0)
browser.Browser._wait_for_port = late
browser.Browser()""")

    def test_browser_exception_without_close(self):
        self.check("start(); start(); raise RuntimeError('failed')")

    def test_class_setup_failure_with_teardown_only(self):
        self.check("""class T(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.b = start()
        raise RuntimeError("setUpClass failed")
    @classmethod
    def tearDownClass(cls):
        cls.b.close()
    def test_x(self):
        pass
unittest.main(argv=["t"])""")

    def test_browser_sigterm(self):
        self.stopped("a = start(); b = start(); ready()", signal.SIGTERM)

    def test_sigterm_while_chrome_is_starting(self):
        self.stopped("""def waiting(self):
    ready()
browser.Browser._wait_for_port = waiting
browser.Browser()""", signal.SIGTERM)

    def test_sigterm_inside_a_test_method_ends_the_process(self):
        """unittest は試験の中の SystemExit を失敗にして先へ進むので、信号のまま終わることを見る。"""
        self.stopped("""class T(unittest.TestCase):
    def test_a(self):
        start(); ready()
    def test_b(self):
        time.sleep(60)
unittest.main(argv=["t"])""", signal.SIGTERM)

    def test_group_sighup(self):
        self.stopped("start(); ready()", signal.SIGHUP, group=True)

    def test_second_sigterm_during_cleanup(self):
        """後片付けの最中にもう 1 度届いても、閉じ終えてから終わる。"""
        with watch.run() as r:
            self.run_script(r, """real = browser.oscompat.stop_group
def slow(proc, **kw):
    (ROOT / "closing").write_text("x")
    time.sleep(1)
    return real(proc, **kw)
browser.oscompat.stop_group = slow
start(); start(); ready()""")
            r.until("Chrome の起動", lambda: (r.root / "ready").exists() and r.chrome_up())
            os.kill(r.proc.pid, signal.SIGTERM)
            r.until("後片付け", lambda: (r.root / "closing").exists())
            os.kill(r.proc.pid, signal.SIGTERM)
            self.assertEqual(r.finish(), -signal.SIGTERM, r.said())

    def test_failing_page_close_does_not_stop_cleanup(self):
        self.check("""def boom():
    raise RuntimeError("page close failed")
a = start(); b = start()
a.pages[0].close = boom
a.close(); b.close()""", rc=0)

    def test_failing_page_close_at_exit(self):
        self.check("""def boom():
    raise RuntimeError("page close failed")
a = start(); b = start()
a.pages[0].close = boom
b.pages[0].close = boom""", rc=0)

    def test_interrupted_close_is_retried_at_exit(self):
        """停止の途中で Ctrl+C が来ても、終わるときにもう一度閉じる。"""
        self.check("""real = browser.oscompat.stop_group
def once(proc, **kw):
    browser.oscompat.stop_group = real
    raise KeyboardInterrupt
b = start()
browser.oscompat.stop_group = once
try:
    b.close()
except KeyboardInterrupt:
    sys.exit(0)
sys.exit(3)""", rc=0)

    def test_interrupt_twice_during_close(self):
        """停止中の Ctrl+C は、閉じ終わってから届く。呼び側が捕まえて生き続けても、何も残っていない。"""
        with watch.run() as r:
            self.run_script(r, SLOW_CHROME + """b = browser.Browser()
try:
    b.close()
except KeyboardInterrupt:
    left = (browser.oscompat.group_alive(int((ROOT / "pid").read_text())), b.profile.exists(), b.proc, list(browser._open))
    print(left)
    sys.exit(0 if left == (False, False, None, []) else 3)
sys.exit(4)""")
            r.until("停止の開始", lambda: (r.root / "stopping").exists())
            for _ in range(2):
                time.sleep(0.4)
                with contextlib.suppress(ProcessLookupError):      # 先に終わっていれば、終了コードで分かる
                    os.kill(r.proc.pid, signal.SIGINT)
            self.assertEqual(r.finish(chrome=False), 0, r.said())

    def test_failed_stop_keeps_registration(self):
        """停止が失敗（例外・False）したら呼び側に伝え、登録とプロファイルを残す。次の close で片付く。"""
        for fail in ("raise RuntimeError('stop failed')", "return False"):
            with self.subTest(fail), watch.run() as r:
                self.run_script(r, f"""real, real_end, ended = browser.oscompat.stop_group, browser.oscompat.end_group, []
def once(proc, **kw):
    browser.oscompat.stop_group = real
    {fail}
browser.oscompat.end_group = lambda proc: (ended.append(1), real_end(proc))[1]
b = start()
browser.oscompat.stop_group = once
told = False
try:
    b.close()
except RuntimeError:
    told = True
state = (told, b in browser._open, b.proc is not None, bool(ended), b.profile.exists(),
         b.proc is not None and browser.oscompat.group_alive(b.proc.pid))
print(state)
b.close()
sys.exit(0 if all(state) and b not in browser._open and not b.profile.exists() else 3)""")
                self.assertEqual(r.finish(), 0, f"{fail}\\n{r.said()}")

    def test_second_close_does_not_stop_again(self):
        """Windows で、終わった PID に taskkill を送らない。"""
        self.check("""calls = []
for name in ("stop_group", "kill_group"):
    real = getattr(browser.oscompat, name)
    setattr(browser.oscompat, name, lambda proc, _real=real, **kw: (calls.append(1), _real(proc, **kw))[1])
b = start()
b.close()
first = len(calls)
b.close()
sys.exit(0 if len(calls) == first else 3)""", rc=0)

    def test_spawn_failure_removes_profile_at_once(self):
        with watch.run() as r:
            self.run_script(r, """import tempfile
def fail(*a, **k):
    raise OSError("spawn failed")
browser.oscompat.popen_group = fail
try:
    browser.Browser()
except OSError:
    left = list(Path(tempfile.gettempdir()).glob("quick-slide-chrome-*"))
    sys.exit(0 if not left and not browser._open else 3)
sys.exit(4)""")
            self.assertEqual(r.finish(chrome=False), 0, r.said())

    def test_group_sigint(self):
        self.stopped("start(); ready()", signal.SIGINT, group=True)

    def test_ignored_sighup_is_kept(self):
        self.check("""signal.signal(signal.SIGHUP, signal.SIG_IGN)
start()
sys.exit(0 if signal.getsignal(signal.SIGHUP) == signal.SIG_IGN else 3)""", rc=0)

    def test_existing_sigterm_handler_is_kept(self):
        self.check("""mine = lambda *a: None
signal.signal(signal.SIGTERM, mine)
start()
sys.exit(0 if signal.getsignal(signal.SIGTERM) is mine else 3)""", rc=0)


if __name__ == "__main__":
    unittest.main()
