"""試験の小道具。"""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import isolated  # noqa: E402

isolated.require(run="bash core/tests/run.sh")

CORE = Path(__file__).resolve().parents[1]
ROOT, WEB = CORE.parent, CORE / "web"
sys.path.insert(0, str(CORE))
from slidecore import oscompat as OS  # noqa: E402
CLI = ROOT / "skills" / "html-slide" / "scripts" / "html_slide.py"
EXAMPLE = ROOT / "samples" / "decks" / "meeting"


def check(ok, why=""):
    if not ok:
        raise AssertionError(why)


def tmp() -> Path:
    return Path(tempfile.mkdtemp(prefix="hsn-"))


def run_probe(cmd: list, **kwargs) -> subprocess.CompletedProcess:
    """`*_probe.mjs` を呼ぶ試験は、みなこれを通す（時間切れの回帰試験 test_stop_interrupted も同じ道を通る）。
    時間切れ・例外・中断では、node が Chrome を閉じる暇を作る（docs/adr/0068）。"""
    restore = OS.exit_on_stop()          # node は別の組なので、試験の Python が黙って落ちないようにする
    try:
        return OS.run_group(cmd, capture_output=True, **kwargs)
    finally:
        restore()


def png(path: Path, color=(200, 60, 40), size=(800, 450), alpha=False) -> Path:
    from PIL import Image
    path.parent.mkdir(parents=True, exist_ok=True)
    im = Image.new("RGBA" if alpha else "RGB", size, color)
    im.save(path)
    return path


def deck(html_of: dict, root: Path | None = None, **top) -> Path:
    """{id: HTML} → 資料のフォルダ。"""
    root = root or tmp()
    (root / "pages").mkdir(parents=True, exist_ok=True)
    (root / "assets").mkdir(exist_ok=True)
    specs = []
    for pid, html in html_of.items():
        extra = {}
        if isinstance(html, tuple):
            html, extra = html
        (root / "pages" / f"{pid}.html").write_text(html, encoding="utf-8")
        specs.append({"id": pid, "file": f"pages/{pid}.html", "title": f"{pid} の題が決まる", **extra})
    (root / "deck.json").write_text(json.dumps({"title": "試験", "footer": "試験の資料", "pages": specs, **top}, ensure_ascii=False), encoding="utf-8")
    return root


def cli(*args, env=None, ok=None):
    r = subprocess.run([sys.executable, str(CLI), *map(str, args)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, env={**os.environ, **(env or {})}, timeout=500)
    out, err = r.stdout.decode("utf-8", "replace"), r.stderr.decode("utf-8", "replace")
    if ok is not None:
        check(r.returncode == ok, f"rc={r.returncode}（{ok} のはず）\n{out}\n{err}")
    return r.returncode, out, err


def inspect(root: Path, *args, rc=None) -> dict:
    out = tmp()
    cli("check", root, "--out", out, *args, ok=rc)
    return json.loads((out / "inspect.json").read_text(encoding="utf-8"))


def rules(rep: dict, pid: str, level="error") -> list:
    p = next(p for p in rep["pages"] if p["id"] == pid)
    return [f["rule"] for f in p["findings"] if f["level"] == level]


def snapshot_all(root: Path) -> dict:
    """root の下の全部（ファイルの内容と更新時刻・リンクの先・フォルダ）。何も除かない。"""
    out = {}
    for base, dirs, files in os.walk(root):
        for name in (*dirs, *files):
            p = Path(base) / name
            key, st = p.relative_to(root).as_posix(), p.lstat()
            if p.is_symlink():
                out[key] = ("link", os.readlink(p), st.st_mtime_ns)
            elif p.is_dir():
                out[key] = ("dir", st.st_mtime_ns)
            elif not p.is_file():                         # 名前付きパイプなどは、読むと止まる
                out[key] = ("other", st.st_mtime_ns)
            else:
                out[key] = (hashlib.sha256(p.read_bytes()).hexdigest(), st.st_mtime_ns)
    return out
