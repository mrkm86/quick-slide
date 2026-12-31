"""`slide.py export-open-slide` の速い試験。サーバ（作業場所の bin.js）・Vite・Chrome・Node の書き出し役は偽物。

本物の通しは test_open_slide_export_e2e.py（`QUICK_SLIDE_FRESH_E2E=1`）。
"""

from __future__ import annotations

import contextlib
import errno
import io
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from helpers import REPO, temp_dir

sys.path.insert(0, str(REPO / "core"))
from slidecore import cache as K  # noqa: E402
from slidecore import codex_run  # noqa: E402
from slidecore import open_slide_export as X  # noqa: E402
from slidecore import oscompat  # noqa: E402
from slidecore import places as PL  # noqa: E402

SLIDE = REPO / "skills" / "quick-slide" / "scripts" / "slide.py"

# SIGTERM を無視して残る孫。起きたことを標準出力で知らせてから寝る
STUBBORN = "process.on('SIGTERM', () => {}); process.stdout.write('ok'); setInterval(() => {}, 1000);"
PRELUDE = f"""
const fs = require('node:fs');
const cp = require('node:child_process');
const note = (pid) => fs.appendFileSync(process.env.FAKE_PIDS, pid + '\\n');
const grandchild = () => new Promise((ok) => {{
  const c = cp.spawn(process.execPath, ['-e', {json.dumps(STUBBORN)}], {{ stdio: ['ignore', 'pipe', 'ignore'] }});
  note(c.pid);
  c.stdout.once('data', () => {{ c.stdout.destroy(); c.unref(); ok(); }});
}});
note(process.pid);
"""
SERVER = PRELUDE + """
const http = require('node:http');
const said = JSON.parse(fs.readFileSync('qs-user-open-slide.config.ts', 'utf8').split('// fake: ')[1] || '{}');
const port = Number(process.argv[process.argv.indexOf('-p') + 1]);
fs.writeFileSync(process.env.FAKE_PIDS + '.modules', JSON.stringify(fs.readdirSync('node_modules')));
const read = (f) => (fs.existsSync(f) ? fs.readFileSync(f, 'utf8') : null);
fs.writeFileSync(process.env.FAKE_PIDS + '.copy', JSON.stringify({
  linked: read('slides/demo/linked.txt'),
  inFolder: read('slides/demo/assets/kept.txt'),
  scope: fs.existsSync('node_modules/@x') ? fs.readdirSync('node_modules/@x').sort() : null,
  scopeIsLink: fs.existsSync('node_modules/@x') && fs.lstatSync('node_modules/@x').isSymbolicLink(),
}));
(async () => {
  if (said.server === 'die') { console.log('偽のサーバは起きない'); process.exit(3); }
  const chatter = () => setInterval(() => process.stdout.write('x'.repeat(65536)), 10);
  if (said.server === 'chatty') { chatter(); return; }
  if (said.server === 'silent') { await grandchild(); setInterval(() => {}, 1000); return; }
  const server = http.createServer((q, r) => r.end('ok'));
  server.listen(said.server === 'moved' ? 0 : port, 'localhost', () => {
    fs.mkdirSync('node_modules/.open-slide', { recursive: true });
    fs.writeFileSync('node_modules/.open-slide/server.json', JSON.stringify({ port: server.address().port }));
    fs.writeFileSync(process.env.FAKE_PIDS + '.port', String(server.address().port));
  });
})();
"""
VITE = f"const STUBBORN = {json.dumps(STUBBORN)};\n" + """
const fs = require('node:fs');
exports.loadConfigFromFile = async (env, file, root) => {
  const said = JSON.parse(fs.readFileSync(root + '/qs-user-open-slide.config.ts', 'utf8').split('// fake: ')[1] || '{}');
  if (said.broken) throw new Error('Cannot find module ./missing');
  if (said.leaveChild) {
    const c = require('node:child_process').spawn(process.execPath, ['-e', STUBBORN], { stdio: ['ignore', 'pipe', 'ignore'] });
    fs.appendFileSync(process.env.FAKE_PIDS, c.pid + '\\n');
    await new Promise((ok) => c.stdout.once('data', ok));
    c.stdout.destroy();
    c.unref();
  }
  return { config: said };
};
"""
EXPORTER = """
import { createRequire } from 'node:module';
const require = createRequire(import.meta.url);
""" + PRELUDE + """
const job = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const mode = process.env.FAKE_EXPORT || 'ok';
if (mode === 'hang') { await grandchild(); await new Promise(() => setInterval(() => {}, 1000)); }
if (mode === 'leave-child') await grandchild();
if (mode === 'slow') await new Promise((ok) => setTimeout(ok, 800));
if (mode === 'late') await new Promise((ok) => setTimeout(ok, job.timeoutMs + 400));   // 締め切りは過ぎ、猶予の内に成功で終わる
if (mode === 'chatty') { setInterval(() => process.stdout.write('x'.repeat(65536)), 10); await new Promise(() => {}); }
if (mode === 'terminate') { process.kill(process.ppid, 'SIGTERM'); await new Promise(() => setInterval(() => {}, 1000)); }
for (const [i, { format, path }] of job.outputs.entries()) {
  if (mode === 'fail-second' && i === 1) { console.error('偽の書き出しが 2 つ目で失敗'); process.exit(1); }
  fs.writeFileSync(path, `new ${format}`);
}
"""
CHROME = """#!{python}
import os, sys, time
from pathlib import Path
profile = next(a.split("=", 1)[1] for a in sys.argv if a.startswith("--user-data-dir="))
with open(os.environ["FAKE_PIDS"], "a") as f:
    f.write(f"{{os.getpid()}}\\n")
(Path(profile) / "DevToolsActivePort").write_text("1\\n/devtools/browser/fake\\n")
time.sleep(600)
"""


def listening(port: int) -> bool:
    """localhost（::1 と 127.0.0.1 の両方）のどれかで、口が開いているか。Node は ::1 だけで待つことがある。"""
    try:
        socket.create_connection(("localhost", port), timeout=1).close()
    except OSError:
        return False
    return True


# 書き出しの Node の側だけを動かすための偽の puppeteer-core。PDF の生成は、時間切れで失敗する
FAKE_PUPPETEER = """
let print;
const locator = (selector) => ({ setTimeout: () => ({
  wait: async () => {},
  click: async () => { if (selector.includes('Export as PDF')) print(); },
}) });
const page = {
  setDefaultTimeout() {}, async evaluateOnNewDocument() {}, async goto() {}, async close() {}, locator,
  async exposeFunction(name, fn) { print = fn; },
  async pdf({ timeout }) {
    process.stdout.write(`pdf timeout=${timeout}\\n`);
    throw Object.assign(new Error(`Timed out after waiting ${timeout}ms`), { name: 'TimeoutError' });
  },
};
exports.connect = async () => ({
  target: () => ({ createCDPSession: async () => ({ on() {}, async send() {} }) }),
  newPage: async () => page,
  async close() {},
});
"""


class LaunchFailureTests(unittest.TestCase):
    def test_a_command_that_cannot_start_points_at_path(self) -> None:
        def refuse(*args, **kwargs):
            raise PermissionError(errno.EACCES, "Permission denied", "node")

        run = X.Run(30, temp_dir(self, "qs-spawn-"))
        with mock.patch.object(X.OS, "popen_group", refuse), self.assertRaises(X.Stop) as caught:
            run.spawn("config", ["node"], run.scratch, {})
        said = str(caught.exception)
        self.assertIn("config を起こせない（権限がない: node）。PATH と実行の権限", said)
        self.assertNotIn("denied", said)


class PdfLimitTests(unittest.TestCase):
    def run_exporter(self, timeout_ms: int) -> subprocess.CompletedProcess:
        tmp = temp_dir(self, "qs-pdf-limit-")
        (tmp / "puppeteer-core").mkdir()
        (tmp / "puppeteer-core" / "index.js").write_text(FAKE_PUPPETEER, encoding="utf-8")
        job = tmp / "job.json"
        job.write_text(json.dumps({"endpoint": "ws://fake", "url": "http://fake/", "timeoutMs": timeout_ms,
                                   "downloads": str(tmp / "downloads"),
                                   "outputs": [{"format": "pdf", "path": str(tmp / "out.pdf")}]}), encoding="utf-8")
        return subprocess.run([shutil.which("node"), str(X.EXPORTER), str(job)], capture_output=True, encoding="utf-8",
                              timeout=30, env={**os.environ, "HTML_SLIDE_NODE_MODULES": str(tmp)})

    def test_pdf_cap_says_timeout_option_does_not_help(self) -> None:
        got = self.run_exporter(600_000)
        self.assertEqual(got.returncode, 1, got.stderr)
        self.assertIn("pdf timeout=55000", got.stdout)
        self.assertIn("上限の 55 秒を超えた（--timeout を延ばしても変わらない）", got.stderr)
        self.assertNotIn("延ばせる", got.stderr)

    def test_pdf_timeout_within_the_deadline_is_not_called_the_cap(self) -> None:
        got = self.run_exporter(20_000)
        self.assertEqual(got.returncode, 1, got.stderr)
        self.assertNotIn("上限の 55 秒", got.stderr)


@unittest.skipIf(os.name == "nt", "偽の Chrome は shebang で起こす。Windows の停止とリンクは未確認（次の Issue）")
class OpenSlideExportTests(unittest.TestCase):
    def setUp(self) -> None:
        self.assertIsNotNone(shutil.which("node"), "node が無い")
        self.tmp = temp_dir(self, "qs-export-")
        self.ws, self.out, scratch = self.tmp / "ws", self.tmp / "out", self.tmp / "scratch"
        scratch.mkdir()
        self.scratch = scratch
        core = self.ws / "node_modules" / "@open-slide" / "core"
        for folder in (core, self.ws / "node_modules" / "vite", self.ws / "node_modules" / ".vite", self.ws / "slides" / "demo",
                       self.tmp / "modules" / "puppeteer-core"):
            folder.mkdir(parents=True)
        (self.ws / "package.json").write_text(json.dumps({"dependencies": {"@open-slide/core": "2.6.0"}}), encoding="utf-8")
        (core / "package.json").write_text(json.dumps({"version": "2.6.0"}), encoding="utf-8")
        (core / "bin.js").write_text(SERVER, encoding="utf-8")
        (self.ws / "node_modules" / "vite" / "index.js").write_text(VITE, encoding="utf-8")
        (self.ws / "slides" / "demo" / "index.tsx").write_text("export default [];\n", encoding="utf-8")
        self.config()
        state = self.ws / "node_modules" / ".open-slide"
        state.mkdir()
        (state / "server.json").write_bytes(b"sentinel server")
        (state / "current.json").write_bytes(b"sentinel current")
        exporter, chrome = self.tmp / "exporter.mjs", self.tmp / "chrome"
        exporter.write_text(EXPORTER, encoding="utf-8")
        chrome.write_text(CHROME.format(python=sys.executable), encoding="utf-8")
        chrome.chmod(0o755)
        self.pids = self.tmp / "pids"
        self.env = {"HTML_SLIDE_CHROME": str(chrome), "HTML_SLIDE_NODE_MODULES": str(self.tmp / "modules"),
                    "QUICK_SLIDE_HOME": str(self.tmp / "home"), "FAKE_PIDS": str(self.pids), "FAKE_EXPORT": "ok"}
        for patch in (mock.patch.dict(os.environ, self.env), mock.patch.object(X, "EXPORTER", exporter),
                      mock.patch.object(X, "STOP_GRACE", 1.0), mock.patch.object(tempfile, "tempdir", str(scratch))):
            patch.start()
            self.addCleanup(patch.stop)

    def config(self, **said) -> None:
        (self.ws / "open-slide.config.ts").write_text(f"export default {{}};\n// fake: {json.dumps(said)}", encoding="utf-8")

    def export(self, *extra: str, deck: str = "demo", timeout: str = "30") -> tuple[int, str]:
        err, out = io.StringIO(), io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(out):
            rc = X.main(["--workspace", str(self.ws), "--deck", deck, "--out", str(self.out), "--timeout", timeout, *extra])
        return rc, err.getvalue()

    def outputs(self) -> dict:
        return {p.name: p.read_text(encoding="utf-8") for p in self.out.iterdir()} if self.out.exists() else {}

    def old_outputs(self) -> dict:
        self.out.mkdir(exist_ok=True)
        for name in ("demo.pdf", "demo.pptx", "demo.image.pptx"):
            (self.out / name).write_text("old", encoding="utf-8")
        return self.outputs()

    def assert_clean(self, processes: int) -> None:
        """起こした子と孫が残らず、サーバの口が閉じ、使い捨ての場所が消え、元の状態ファイルが変わらない。"""
        pids = [int(x) for x in self.pids.read_text(encoding="utf-8").split()] if self.pids.exists() else []
        self.assertEqual(len(pids), processes, pids)
        end = time.monotonic() + 5
        while any(map(oscompat.pid_alive, pids)) and time.monotonic() < end:
            time.sleep(0.05)
        self.assertEqual([p for p in pids if oscompat.pid_alive(p)], [])
        port = Path(f"{self.pids}.port")
        if port.exists():
            self.assertFalse(listening(int(port.read_text(encoding="utf-8"))), "サーバの口が開いたまま")
        self.assertEqual(list(self.scratch.iterdir()), [])
        state = self.ws / "node_modules" / ".open-slide"
        self.assertEqual(((state / "server.json").read_bytes(), (state / "current.json").read_bytes()),
                         (b"sentinel server", b"sentinel current"))

    def test_kept_candidates_are_not_copied(self) -> None:
        """描き手の残した候補は、絵の置き場が資料の中にあっても、書き出し用の写しに入らない。描いた絵は入る。"""
        decks = {"here": lambda deck: PL.here(deck)[1], "assets-gen": lambda deck: deck / "assets" / "gen"}
        kept = []
        for name, pictures in decks.items():
            deck = self.ws / "assets" / name
            deck.mkdir(parents=True)
            area = K.area_path(pictures(deck), deck)           # --here と、SLIDE_CACHE を資料の assets/gen にしたとき
            with self.assertRaises(codex_run.CodexError), codex_run.attempt_path(area / "gen-a.png") as candidate:
                candidate.write_bytes(b"candidate")
                raise codex_run.CodexError("gen", "kept", keep=True)
            (area / "gen-a.png").write_bytes(b"picture")
            self.assertTrue(candidate.is_file())
            kept.append(((area / "gen-a.png").relative_to(self.ws), candidate.relative_to(self.ws)))
        # 利用者の置いた、名前が似ているだけのフォルダと、試行フォルダと同じ名前の通常ファイルは写す
        mine = [Path("assets") / ".try-moodboard" / "photo.png", Path("assets") / f".try-{'0' * 32}"]
        for path in mine:
            (self.ws / path).parent.mkdir(exist_ok=True)
            (self.ws / path).write_bytes(b"mine")
        seen, real = [], X.start_server

        def look(run, copy, node, env):
            seen.extend((copy / picture).is_file() for picture, _ in kept)
            seen.extend(not (copy / candidate.parent).exists() for _, candidate in kept)
            seen.extend((copy / path).is_file() for path in mine)
            return real(run, copy, node, env)

        with mock.patch.object(X, "start_server", look):
            rc, err = self.export("--format", "pdf")
        self.assertEqual(rc, 0, err)
        self.assertEqual(seen, [True] * 6, "絵か利用者のファイルが写っていないか、候補が写った")
        self.assertTrue(all((self.ws / candidate).is_file() for _, candidate in kept))    # 元は消さない

    def test_all_formats_replace_existing_output(self) -> None:
        self.old_outputs()
        rc, err = self.export()
        self.assertEqual(rc, 0, err)
        self.assertEqual(self.outputs(), {"demo.pdf": "new pdf", "demo.pptx": "new pptx", "demo.image.pptx": "new image-pptx"})
        self.assertNotIn("警告", err)
        self.assert_clean(3)
        modules = json.loads(Path(f"{self.pids}.modules").read_text(encoding="utf-8"))
        self.assertEqual(sorted(modules), ["@open-slide", "vite"])          # ドットで始まるものは持ち込まない

    def omitted(self) -> tuple[int, str]:
        """--workspace なしで流す。"""
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            rc = X.main(["--deck", "demo", "--out", str(self.out), "--timeout", "30"])
        return rc, err.getvalue()

    def test_omitted_workspace_uses_the_default_place(self) -> None:
        shutil.copytree(self.ws, self.tmp / "home" / "open-slide" / "workspace")
        rc, err = self.omitted()
        self.assertEqual(rc, 0, err)
        self.assertEqual(sorted(self.outputs()), ["demo.image.pptx", "demo.pdf", "demo.pptx"])

    def test_omitted_workspace_without_a_default_says_how_to_make_one(self) -> None:
        # Chrome も無くても、先に作業場所を言う
        with mock.patch.dict(os.environ, {"HTML_SLIDE_CHROME": str(self.tmp / "no-chrome")}):
            rc, err = self.omitted()
        self.assertEqual(rc, 4, err)
        self.assertEqual(err.strip().splitlines(), ["NG: open-slide の作業場所がありません。slide.py open-slide で作ってください。"])
        self.assertFalse(self.out.exists())
        self.assertFalse((self.tmp / "home" / "open-slide").exists(), "作らない")

    def test_omitted_workspace_that_is_incomplete_is_checked_as_before(self) -> None:
        (self.tmp / "home" / "open-slide" / "workspace").mkdir(parents=True)
        rc, err = self.omitted()
        self.assertEqual(rc, 2, err)
        self.assertIn("作業場所ではない", err)

    def test_default_timeout(self) -> None:
        self.assertEqual(X.TIMEOUT, 600.0)
        self.assertEqual(X.parser().parse_args(["--workspace", "w", "--deck", "d", "--out", "o"]).timeout, 600.0)
        self.assertIn("既定 600", X.parser().format_help())

    def test_long_wait_is_reported_once(self) -> None:
        with mock.patch.object(X, "SLOW_NOTICE", 0.2), mock.patch.dict(os.environ, {"FAKE_EXPORT": "slow"}):
            rc, err = self.export()
        self.assertEqual(rc, 0, err)
        self.assertEqual(err.count("時間がかかっている"), 1, err)
        self.assertIn(X.SLOW_HINT, err)

    def test_short_export_is_not_reported(self) -> None:
        self.assertEqual(X.SLOW_NOTICE, 60.0)
        rc, err = self.export()
        self.assertEqual(rc, 0, err)
        self.assertNotIn("時間がかかっている", err)

    def long_deck(self, length: int) -> str:
        name = "e" * length
        (self.ws / "slides" / name).mkdir()
        (self.ws / "slides" / name / "index.tsx").write_text("export default [];\n", encoding="utf-8")
        return name

    def test_longest_name_of_each_format_is_exported(self) -> None:
        for fmt, limit in (("pdf", 251), ("pptx", 250), ("image-pptx", 244)):
            name = self.long_deck(limit)
            rc, err = self.export("--format", fmt, deck=name)
            self.assertEqual(rc, 0, err)
            self.assertIn(name + X.FORMATS[fmt], self.outputs())

    def assert_too_long(self, name: str, limit: int, *extra: str) -> None:
        rc, err = self.export(*extra, deck=name)
        self.assertEqual(rc, 2, err)
        self.assertEqual(len(err.strip().splitlines()), 1, err)
        self.assertIn("長すぎる", err)
        self.assertIn(f"ID を {limit} バイトまで", err)
        self.assertFalse(self.pids.exists(), "子を起こした")
        self.assertEqual(list(self.scratch.iterdir()), [])

    def test_name_over_the_limit_stops_before_writing(self) -> None:
        for fmt, limit in (("pdf", 251), ("pptx", 250), ("image-pptx", 244)):
            self.assert_too_long(self.long_deck(limit + 1), limit, "--format", fmt)
            self.assertFalse(self.out.exists(), "出力先を作った")

    def test_one_long_format_keeps_every_existing_output(self) -> None:
        name = self.long_deck(250)          # pdf と pptx は収まり、image.pptx だけが超える
        self.out.mkdir()
        for ext in (".pdf", ".pptx"):
            (self.out / (name + ext)).write_text("old", encoding="utf-8")
        self.assert_too_long(name, 244)
        self.assertEqual(self.outputs(), {name + ".pdf": "old", name + ".pptx": "old"})

    def test_direct_export_checks_the_length_first(self) -> None:
        with self.assertRaisesRegex(X.Stop, "長すぎる"):
            X.export(self.ws, self.ws / "none", "node", "e" * 256, self.out, ["pdf"], 30)
        self.assertFalse(self.out.exists())

    def test_length_is_counted_in_bytes(self) -> None:
        X.check_names("あ" * 83, ["pdf"])          # 249 + 4 バイト
        with self.assertRaisesRegex(X.Stop, "252 バイト"):
            X.check_names("あ" * 84, ["pdf"])      # 84 文字でも 256 バイト

    def test_full_width_name_is_refused_without_writing(self) -> None:
        rc, err = self.export(deck="あ" * 250)
        self.assertEqual(rc, 2, err)
        self.assertEqual(len(err.strip().splitlines()), 1, err)
        self.assertFalse(self.out.exists())

    def test_selected_formats_without_duplicates(self) -> None:
        rc, err = self.export("--format", "image-pptx", "--format", "pdf", "--format", "pdf")
        self.assertEqual(rc, 0, err)
        self.assertEqual(sorted(self.outputs()), ["demo.image.pptx", "demo.pdf"])

    def test_slide_entry_passes_the_subcommand(self) -> None:
        r = subprocess.run([sys.executable, str(SLIDE), "export-open-slide", "--help"], capture_output=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("image-pptx", r.stdout)

    def test_server_on_another_port_is_followed(self) -> None:
        self.config(server="moved")
        rc, err = self.export()
        self.assertEqual(rc, 0, err)
        self.assert_clean(3)

    def test_grandchild_that_ignores_sigterm_is_stopped(self) -> None:
        with mock.patch.dict(os.environ, {"FAKE_EXPORT": "leave-child"}):
            rc, err = self.export()
        self.assertEqual(rc, 0, err)
        self.assert_clean(4)

    def test_other_version_warns_and_continues(self) -> None:
        (self.ws / "node_modules" / "@open-slide" / "core" / "package.json").write_text('{"version": "9.0.0"}', encoding="utf-8")
        rc, err = self.export()
        self.assertEqual(rc, 0, err)
        self.assertRegex(err, r"警告: @open-slide/core 9\.0\.0")

    def test_one_format_failing_keeps_old_outputs(self) -> None:
        old = self.old_outputs()
        with mock.patch.dict(os.environ, {"FAKE_EXPORT": "fail-second"}):
            rc, err = self.export()
        self.assertEqual(rc, 1, err)
        self.assertIn("2 つ目で失敗", err)
        self.assertEqual(self.outputs(), old)                               # 一時ファイルも残らない
        self.assert_clean(3)

    def test_silent_server_times_out(self) -> None:
        self.config(server="silent")
        old = self.old_outputs()
        rc, err = self.export(timeout="3")
        self.assertEqual(rc, 1, err)
        self.assertIn("時間切れ", err)
        self.assertEqual(self.outputs(), old)
        self.assert_clean(2)                                                # サーバと、SIGTERM を無視する孫

    def test_hanging_exporter_times_out(self) -> None:
        with mock.patch.dict(os.environ, {"FAKE_EXPORT": "hang"}):
            rc, err = self.export(timeout="4")
        self.assertEqual(rc, 1, err)
        self.assertIn("時間切れ", err)
        self.assertIn(X.SLOW_HINT, err)
        self.assertEqual(self.outputs(), {})
        self.assert_clean(4)

    def test_sigterm_stops_children(self) -> None:
        with mock.patch.dict(os.environ, {"FAKE_EXPORT": "terminate"}):
            rc, err = self.export()
        self.assertEqual(rc, 1, err)
        self.assertIn("中断", err)
        self.assert_clean(3)

    def test_port_check_sees_a_running_server(self) -> None:
        script = ("const s = require('node:http').createServer(); "
                  "s.listen(0, 'localhost', () => console.log(s.address().port));")
        server = subprocess.Popen(["node", "-e", script], stdout=subprocess.PIPE, encoding="utf-8")
        try:
            port = int(server.stdout.readline())
            self.assertTrue(listening(port))
        finally:
            server.kill()
            server.wait()
            server.stdout.close()
        self.assertFalse(listening(port))

    def test_server_that_exits_fails(self) -> None:
        self.config(server="die")
        rc, err = self.export()
        self.assertEqual(rc, 1, err)
        self.assertIn("偽のサーバは起きない", err)
        self.assert_clean(1)

    def test_unreadable_config_fails(self) -> None:
        self.config(broken=True)
        rc, err = self.export()
        self.assertEqual(rc, 1, err)
        self.assertIn("./missing", err)

    def test_replace_failure_reports_what_was_replaced(self) -> None:
        self.old_outputs()
        real = oscompat.replace

        def second_fails(src, dst):
            if Path(dst).name == "demo.pptx":
                raise PermissionError("つかまれている")
            real(src, dst)

        with mock.patch.object(X.OS, "replace", second_fails):
            rc, err = self.export()
        self.assertEqual(rc, 1, err)
        self.assertRegex(err, r"置き換え済み: .*demo\.pdf")
        self.assertEqual(self.outputs(), {"demo.pdf": "new pdf", "demo.pptx": "old", "demo.image.pptx": "old"})

    def test_replace_without_its_source_names_both_sides(self) -> None:
        self.old_outputs()

        def gone(src, dst):
            raise FileNotFoundError(errno.ENOENT, "No such file or directory", str(src), None, str(dst))

        with mock.patch.object(X.OS, "replace", gone):
            rc, err = self.export("--format", "pdf")
        self.assertEqual(rc, 1, err)
        out = self.out.resolve()
        self.assertIn(f"NG: demo.pdf を置き換えられない（元か先が無い: 元 {out}、先 {out / 'demo.pdf'}）。", err)
        self.assertIn("置き換え済み: なし", err)
        self.assertNotRegex(err, r"\.tmp|Errno|No such")

    def test_input_errors(self) -> None:
        for name, call in (("deck id", lambda: self.export(deck="../x")), ("no deck", lambda: self.export(deck="none")),
                           ("format", lambda: self.export("--format", "html")), ("timeout", lambda: self.export(timeout="0"))):
            with self.subTest(name):
                rc, err = call()
                self.assertEqual(rc, 2, err)
        for bad in ("../outside", "/abs", ".", "node_modules/x"):
            with self.subTest(bad):
                self.config(slidesDir=bad)
                rc, err = self.export()
                self.assertEqual(rc, 2, err)
        (self.ws / "package.json").unlink()
        self.assertEqual(self.export()[0], 2)
        self.assertEqual(self.outputs(), {})

    def test_missing_tools(self) -> None:
        with mock.patch.dict(os.environ, {"HTML_SLIDE_CHROME": str(self.tmp / "none")}):
            rc, err = self.export()
            self.assertEqual(rc, 4, err)
        shutil.rmtree(self.ws / "node_modules" / "@open-slide")
        rc, err = self.export()
        self.assertEqual(rc, 4, err)

    # --- 作業場所の外を指すリンク -----------------------------------------------------------

    def outside(self) -> Path:
        folder = self.tmp / "outside"
        folder.mkdir(exist_ok=True)
        (folder / "secret.txt").write_text("outside", encoding="utf-8")
        return folder

    def refused(self) -> None:
        rc, err = self.export()
        self.assertEqual(rc, 2, err)
        self.assertIn("外を指すリンク", err)
        self.assertEqual(self.outputs(), {})
        self.assert_clean(0)                                                # サーバは起こさない

    def test_folder_linking_outside_is_refused(self) -> None:
        for name in ("slides", "themes", "assets"):
            with self.subTest(name):
                path = self.ws / name
                if name == "slides":
                    path.rename(self.tmp / "slides-real")
                    shutil.copytree(self.tmp / "slides-real", self.outside() / "slides")
                    path.symlink_to(self.outside() / "slides")
                else:
                    path.symlink_to(self.outside())
                self.refused()
                path.unlink()
                if name == "slides":
                    (self.tmp / "slides-real").rename(path)

    def test_entry_linking_outside_is_refused(self) -> None:
        deck = self.ws / "slides" / "demo"
        for name, target in (("file.txt", self.outside() / "secret.txt"), ("folder", self.outside())):
            with self.subTest(name):
                (deck / name).symlink_to(target)
                self.refused()
                (deck / name).unlink()
        for name in ("package.json", "open-slide.config.ts"):
            with self.subTest(name):
                path, moved = self.ws / name, self.outside() / name
                path.rename(moved)
                path.symlink_to(moved)
                self.refused()
                path.unlink()
                moved.rename(path)

    def test_links_inside_the_workspace_are_copied(self) -> None:
        shared = self.ws / "shared"
        shared.mkdir()
        (shared / "kept.txt").write_text("inside", encoding="utf-8")
        (self.ws / "slides" / "demo" / "linked.txt").symlink_to(shared / "kept.txt")
        (self.ws / "slides" / "demo" / "assets").symlink_to(shared)
        rc, err = self.export()
        self.assertEqual(rc, 0, err)
        got = json.loads(Path(f"{self.pids}.copy").read_text(encoding="utf-8"))
        self.assertEqual((got["linked"], got["inFolder"]), ("inside", "inside"))

    def test_link_to_its_own_parent_is_refused(self) -> None:
        (self.ws / "slides" / "demo" / "loop").symlink_to(self.ws / "slides")
        rc, err = self.export()
        self.assertEqual(rc, 2, err)
        self.assert_clean(0)

    # --- scope ---------------------------------------------------------------------------

    def test_scope_is_merged_and_hidden_entries_are_left(self) -> None:
        upper = self.tmp / "node_modules"                                   # core は上のフォルダに入っている作り
        upper.mkdir()
        for name in ("@open-slide", "vite"):
            (self.ws / "node_modules" / name).rename(upper / name)
        for folder in (self.ws / "node_modules" / "@x" / "near", self.ws / "node_modules" / "@x" / ".cache",
                       upper / "@x" / "far", upper / "@x" / ".hidden"):
            folder.mkdir(parents=True)
        sentinel = self.ws / "node_modules" / "@x" / ".cache" / "keep"
        sentinel.write_text("sentinel", encoding="utf-8")
        rc, err = self.export()
        self.assertEqual(rc, 0, err)
        got = json.loads(Path(f"{self.pids}.copy").read_text(encoding="utf-8"))
        self.assertEqual((got["scope"], got["scopeIsLink"]), (["far", "near"], False))
        self.assertEqual(sentinel.read_text(encoding="utf-8"), "sentinel")

    # --- 締め切り ------------------------------------------------------------------------

    def test_success_after_the_deadline_is_not_published(self) -> None:
        old = self.old_outputs()
        with mock.patch.dict(os.environ, {"FAKE_EXPORT": "late"}):
            rc, err = self.export(timeout="4")
        self.assertEqual(rc, 1, err)
        self.assertIn("時間切れ", err)
        self.assertEqual(self.outputs(), old)
        self.assert_clean(3)

    def test_deadline_passes_inside_one_file(self) -> None:
        (self.ws / "slides" / "demo" / "big.bin").write_bytes(b"x" * 400)
        old, reads = self.old_outputs(), []

        class Slow:
            def __init__(self, f):
                self.f = f

            def __enter__(self):
                return self

            def __exit__(self, *a):
                self.f.close()

            def read(self, size):
                reads.append(size)
                time.sleep(0.2)                   # 400 バイトを 4 バイトずつ。全部読むと 20 秒
                return self.f.read(size)

        def slow_open(file, mode="r", *a, **k):
            f = open(file, mode, *a, **k)
            return Slow(f) if mode == "rb" and Path(file).name == "big.bin" else f

        with mock.patch.object(X, "CHUNK", 4), mock.patch.object(X, "open", slow_open, create=True):
            rc, err = self.export(timeout="3")
        self.assertEqual(rc, 1, err)
        self.assertIn("時間切れ", err)
        self.assertTrue(0 < len(reads) < 40, len(reads))
        self.assertEqual(self.outputs(), old)
        self.assert_clean(0)

    def test_named_pipe_is_refused_without_blocking(self) -> None:
        for name in ("slides/demo/pipe", "package.json", "open-slide.config.ts"):
            with self.subTest(name):
                path = self.ws / name
                kept = path.read_bytes() if path.exists() else None
                path.unlink(missing_ok=True)
                os.mkfifo(path)
                r = subprocess.run([sys.executable, str(SLIDE), "export-open-slide", "--workspace", str(self.ws), "--deck", "demo",
                                    "--out", str(self.out)], capture_output=True, encoding="utf-8", timeout=30,
                                   env={**os.environ, "TMPDIR": str(self.scratch)})
                self.assertEqual(r.returncode, 2, r.stderr)
                self.assertEqual(self.outputs(), {})
                self.assert_clean(0)
                path.unlink()
                if kept is not None:
                    path.write_bytes(kept)

    # --- 終わった子とログ ------------------------------------------------------------------

    def test_finished_config_group_is_stopped_before_the_server(self) -> None:
        self.config(leaveChild=True)
        real, seen = X.start_server, []

        def check(run, copy, node, env):
            child = int(self.pids.read_text(encoding="utf-8").split()[0])
            seen.append((oscompat.pid_alive(child), [name for name, _ in run.procs]))
            return real(run, copy, node, env)

        with mock.patch.object(X, "start_server", check):
            rc, err = self.export()
        self.assertEqual(rc, 0, err)
        self.assertEqual(seen, [(False, [])])
        self.assert_clean(4)

    def test_config_group_that_cannot_be_stopped_fails(self) -> None:
        real = oscompat.stop_group

        def stuck(proc, **k):
            real(proc, **k)
            return str(X.CONFIG_READER) not in proc.args

        with mock.patch.object(X.OS, "stop_group", stuck):
            rc, err = self.export()
        self.assertEqual(rc, 1, err)
        self.assertIn("config の子プロセスを止められなかった", err)
        self.assertFalse(self.pids.exists(), "サーバを起こした")

    def test_endless_log_stops_the_export(self) -> None:
        for server, mode, processes in (("chatty", "ok", 1), ("", "chatty", 3)):
            with self.subTest(server=server, export=mode), mock.patch.object(X, "LOG_LIMIT", 300_000), \
                    mock.patch.dict(os.environ, {"FAKE_EXPORT": mode}):
                self.pids.unlink(missing_ok=True)
                self.config(server=server)
                rc, err = self.export()
                self.assertEqual(rc, 1, err)
                self.assertIn("ログが上限", err)
                self.assertLess(len(err), 20_000)
                self.assertEqual(self.outputs(), {})
                end = time.monotonic() + 5
                pids = [int(x) for x in self.pids.read_text(encoding="utf-8").split()]
                while any(map(oscompat.pid_alive, pids)) and time.monotonic() < end:
                    time.sleep(0.05)
                self.assertEqual(len(pids), processes, pids)
                self.assertEqual([p for p in pids if oscompat.pid_alive(p)], [])
                self.assertEqual(list(self.scratch.iterdir()), [])

    # --- 作った直後の合図 ----------------------------------------------------------------

    def test_signal_between_spawn_and_registration(self) -> None:
        real = oscompat.popen_group
        for sig in (signal.SIGTERM, signal.SIGINT):
            for target in ("dev", "--headless", str(X.EXPORTER)):
                with self.subTest(sig=sig.name, target=Path(target).name):
                    started = []

                    def signalled(cmd, **kwargs):
                        p = real(cmd, **kwargs)
                        if target in cmd:
                            started.append(p)
                            self.addCleanup(oscompat.stop_group, p, grace=1.0)
                            os.kill(os.getpid(), sig)
                        return p

                    with mock.patch.object(X.OS, "popen_group", signalled), \
                            mock.patch.dict(os.environ, {"FAKE_EXPORT": "hang"}):
                        rc, err = self.export()
                    self.assertEqual(rc, 1, err)
                    self.assertIn("中断", err)
                    self.assertEqual(len(started), 1)
                    self.assertIsNotNone(started[0].poll(), "子が残った")
                    with self.assertRaises(ProcessLookupError):
                        os.killpg(started[0].pid, 0)
                    self.assertEqual(list(self.scratch.iterdir()), [])
                    self.assertEqual(self.outputs(), {})

    def test_signal_right_after_making_temporaries(self) -> None:
        for name in ("mkdtemp", "mkstemp"):
            with self.subTest(name):
                real = getattr(tempfile, name)

                def signalled(*a, **k):
                    made = real(*a, **k)
                    os.kill(os.getpid(), signal.SIGTERM)
                    return made

                with mock.patch.object(X.tempfile, name, signalled):
                    rc, err = self.export()
                self.assertEqual(rc, 1, err)
                self.assertIn("中断", err)
                self.assertEqual(list(self.scratch.iterdir()), [])
                self.assertEqual(self.outputs(), {})

    def test_signal_while_replacing_finishes_all(self) -> None:
        self.old_outputs()
        real = oscompat.replace

        def signalled(src, dst):
            real(src, dst)
            os.kill(os.getpid(), signal.SIGTERM)

        with mock.patch.object(X.OS, "replace", signalled):
            rc, err = self.export()
        self.assertEqual(rc, 1, err)
        self.assertIn("置き換えは最後まで済んだ", err)
        self.assertEqual(self.outputs(), {"demo.pdf": "new pdf", "demo.pptx": "new pptx", "demo.image.pptx": "new image-pptx"})

    def test_signal_just_before_cleanup(self) -> None:
        old = self.old_outputs()
        real_said, real_deferred, armed = X.Run.said, X.deferred, []

        def said(run, name, lines=8):
            if name == "export":
                armed.append(True)
            return real_said(run, name, lines)

        def signalled():
            if armed:                                   # 失敗が決まったあと、後片付けが保留を始める直前
                armed.clear()
                os.kill(os.getpid(), signal.SIGTERM)
            return real_deferred()

        with mock.patch.object(X.Run, "said", said), mock.patch.object(X, "deferred", signalled), \
                mock.patch.dict(os.environ, {"FAKE_EXPORT": "fail-second"}):
            rc, err = self.export()
        self.assertEqual(rc, 1, err)
        self.assertIn("中断", err)
        self.assertEqual(self.outputs(), old)
        self.assert_clean(3)

    def test_replace_failure_with_a_signal_still_reports(self) -> None:
        self.old_outputs()
        real = oscompat.replace

        def second_fails(src, dst):
            if Path(dst).name == "demo.pptx":
                os.kill(os.getpid(), signal.SIGTERM)
                raise PermissionError("つかまれている")
            real(src, dst)

        with mock.patch.object(X.OS, "replace", second_fails):
            rc, err = self.export()
        self.assertEqual(rc, 1, err)
        self.assertRegex(err, r"置き換え済み: .*demo\.pdf")

    def test_signal_while_stopping_does_not_signal_a_pid_twice(self) -> None:
        old = self.old_outputs()
        real, stopped = oscompat.stop_group, []

        def signalled(proc, **k):
            stopped.append((proc.pid, str(X.EXPORTER) in proc.args))
            done = real(proc, **k)
            if str(X.EXPORTER) in proc.args:
                os.kill(os.getpid(), signal.SIGTERM)
            return done

        with mock.patch.object(X.OS, "stop_group", signalled):
            rc, err = self.export()
        self.assertEqual(rc, 1, err)
        self.assertIn("中断", err)
        pids = [pid for pid, _ in stopped]
        self.assertEqual(len(pids), len(set(pids)), stopped)            # config・サーバ・Chrome・書き出し役の 1 回ずつ
        self.assertEqual(len(pids), 4, stopped)
        self.assertEqual(self.outputs(), old)
        self.assert_clean(3)

    def test_wrapper_overrides_agent_and_download(self) -> None:
        folder = self.tmp / "wrapper"
        folder.mkdir()
        user = ("export default (env) => ({ slidesDir: env.mode, agent: { enabled: true, keep: 1 }, "
                "build: { allowHtmlDownload: false, showSlideUi: false } });\n")
        for form, source in (("function", user), ("object", "export default { agent: { enabled: true, keep: 1 } };\n")):
            with self.subTest(form):
                (folder / f"{form}.mjs").write_text(source, encoding="utf-8")
                (folder / f"wrap-{form}.mjs").write_text(X.WRAPPER.replace("./" + X.USER_CONFIG, f"./{form}.mjs"), encoding="utf-8")
                script = (f"import w from './wrap-{form}.mjs'; process.stdout.write(JSON.stringify(await w({{ mode: 'm' }})));")
                r = subprocess.run(["node", "--input-type=module", "-e", script], cwd=folder, capture_output=True, encoding="utf-8")
                self.assertEqual(r.returncode, 0, r.stderr)
                got = json.loads(r.stdout)
                self.assertEqual((got["agent"], got["build"]["allowHtmlDownload"]), ({"enabled": False, "keep": 1}, True))


if __name__ == "__main__":
    unittest.main()
