"""置き場（設定・出力・描いた絵のキャッシュ）。image-slide の ADR 0016。

根っこは Quick Slide のデータの置き場で、ここ1か所だけで決める（環境変数 QUICK_SLIDE_HOME・既定 ~/.quick-slide）。
エンジンごとの設定と、--out を省いたときの出力は、その下の engines/<スキル>/ に置く。
描いた絵のキャッシュは OS のキャッシュの置き場（macOS は ~/Library/Caches/quick-slide/<スキル>）。
どれも環境変数（<スキル>_CONFIG・<スキル>_CACHE。例: IMAGE_SLIDE_CONFIG）か設定（out・cache_dir）で変えられる。
スライドの 3 つのスキルに共通の設定は slide。まだ無ければ、前からある html-slide の設定（字体・Chrome・Node の場所）を読む（ADR 0040）。
"""
from __future__ import annotations

import hashlib
import json
import os
import pathlib
import re
import sys
import tempfile
import time

APP = "quick-slide"
FALLBACK = {"slide": "html-slide"}


def _env(skill: str, what: str) -> str | None:
    return os.environ.get(skill.upper().replace("-", "_") + "_" + what) or None


def home() -> pathlib.Path:
    """Quick Slide のデータの置き場。"""
    return pathlib.Path(os.environ.get("QUICK_SLIDE_HOME") or pathlib.Path.home() / f".{APP}").expanduser()


def config_path(skill: str) -> pathlib.Path:
    return pathlib.Path(_env(skill, "CONFIG") or home() / "engines" / skill / "config.yaml").expanduser()


def load_config(skill: str) -> dict:
    path = config_path(skill)
    if not path.is_file() and skill in FALLBACK and not _env(skill, "CONFIG"):
        path = config_path(FALLBACK[skill])
    if not path.is_file():
        return {}
    import yaml
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return raw if isinstance(raw, dict) else {}


def work(root: pathlib.Path) -> pathlib.Path:
    """資料ごとの控え（直しの前の形・直しの案）。資料のフォルダの中に置く。"""
    return pathlib.Path(root) / ".slide"


def open_slide_run(run_id: str) -> pathlib.Path:
    """open-slide に足す 1 回の実行の置き場（記録・描いた絵・仕上げた絵）。続きを流すので、キャッシュの外に置く。"""
    return home() / "engines" / "image-slide" / "open-slide-runs" / run_id


def open_slide_root(base: pathlib.Path | None = None) -> pathlib.Path:
    """open-slide の作業場所と、起動の記録・ロック・ログを置くフォルダ。base は置き場（省けば home()）。"""
    return (pathlib.Path(base) if base else home()) / "open-slide"


def open_slide_workspace(base: pathlib.Path | None = None) -> pathlib.Path:
    """Quick Slide が作る open-slide の作業場所（docs/adr/0063）。"""
    return open_slide_root(base) / "workspace"


def open_slide_check_run(deck: str, parent: pathlib.Path | None = None) -> pathlib.Path:
    """open-slide の検査 1 回分の PNG の置き場を、新しく作って返す。parent を省けばデータの置き場の下（docs/adr/0065）。"""
    name = re.sub(r"[^A-Za-z0-9_-]+", "_", deck)[:60] or "deck"
    parent = parent or home() / "open-slide-check"
    parent.mkdir(parents=True, exist_ok=True)
    return pathlib.Path(tempfile.mkdtemp(prefix=f"{name}-{time.strftime('%Y%m%d-%H%M%S')}-", dir=parent))


def open_slide_check_profile() -> pathlib.Path:
    """open-slide の検査 1 回分の Chrome のプロファイルの置き場を、新しく作って返す。終わったら呼んだ側が消す。"""
    parent = home() / "open-slide-check-profiles"
    parent.mkdir(parents=True, exist_ok=True)
    return pathlib.Path(tempfile.mkdtemp(dir=parent))


def here(root: pathlib.Path) -> tuple[pathlib.Path, pathlib.Path]:
    """`--here`: 書き込みを資料のフォルダの中だけにするときの (出力, 描いた絵)。"""
    return pathlib.Path(root) / "out", work(root) / "pictures"


def out_mark(root: pathlib.Path) -> str:
    """どの資料の出力かの印（deck-info.json の from）。場所そのものは書かない。"""
    return hashlib.sha256(str(pathlib.Path(root).resolve()).encode("utf-8")).hexdigest()[:12]


def default_out(skill: str, cfg: dict, root: pathlib.Path) -> pathlib.Path:
    """--out を省いたときの、この資料の出力。同じ名前の別の資料が先に使っていれば、名前に印を足して分ける。"""
    to = out_root(skill, cfg) / pathlib.Path(root).name
    owner = None
    for f in (to / "deck-info.json", to / "review" / "deck-info.json"):       # review だけで使っていることもある
        try:
            owner = owner or json.loads(f.read_text(encoding="utf-8")).get("from")
        except (OSError, ValueError, AttributeError):
            continue
    return to if owner in (None, out_mark(root)) else to.with_name(f"{to.name}-{out_mark(root)[:6]}")


def out_root(skill: str, cfg: dict) -> pathlib.Path:
    """--out を省いたときの出力の根っこ。"""
    return pathlib.Path(str(cfg.get("out") or home() / "engines" / skill / "output")).expanduser()


def cache_root(skill: str, cfg: dict) -> pathlib.Path:
    env = _env(skill, "CACHE")
    if env:
        return pathlib.Path(env).expanduser()
    if cfg.get("cache_dir"):
        return pathlib.Path(str(cfg["cache_dir"])).expanduser()
    if sys.platform == "darwin":
        return pathlib.Path.home() / "Library" / "Caches" / APP / skill
    return pathlib.Path(os.environ.get("XDG_CACHE_HOME") or pathlib.Path.home() / ".cache").expanduser() / APP / skill
