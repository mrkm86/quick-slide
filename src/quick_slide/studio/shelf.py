"""一覧のカードの操作: 題名の変更・複製・ピン留め・アーカイブ・削除。印も控えも、作業フォルダの中だけに置く。

- ピン留め・アーカイブの印は、資料のフォルダの `.slide/` の空のファイル（台帳は作らない。更新日も描き直しも動かない）
- 削除は消さずに、作業フォルダの `.trash/<日時>/<元の場所>` へ移す。控えを空にする操作は持たない
"""

from __future__ import annotations

import json
import re
import shutil
import time
from pathlib import Path

from .engine import deckio, edit, places

MARKS = {"pin": ("pinned", "ピン留めした", "ピン留めを解除した"), "archive": ("archived", "アーカイブした", "アーカイブから戻した")}
COPIED = ("pictures", "hidden")                 # 複製で写す `.slide/` の中身（描いた絵と、隠したページの控えの絵）。直しの履歴や印は写さない
DATE = re.compile(r"^\d{4}-\d\d-\d\d_")


def marked(root: Path, do: str) -> bool:
    return (places.work(root) / MARKS[do][0]).is_file()


def title_of(root: Path) -> str:
    try:
        return str(json.loads((root / "deck.json").read_text(encoding="utf-8")).get("title") or root.name)
    except (OSError, ValueError, AttributeError):
        return root.name


def apply(work: Path, root: Path, do: str, value) -> tuple[str, Path | None]:
    """(伝える 1 文, 複製でできたフォルダ)。作業フォルダそのものが資料なら、複製と削除はできない。"""
    title = title_of(root)
    if do in ("copy", "trash") and root == work:
        raise deckio.DeckError("この画面は 1 冊の資料のフォルダを開いているので、複製と削除はできない。その上のフォルダを開いた画面で行う")
    try:
        if do in MARKS:
            name, on, off = MARKS[do]
            f = places.work(root) / name
            if value:
                f.parent.mkdir(parents=True, exist_ok=True)
                f.touch()
            else:
                f.unlink(missing_ok=True)
            return f"「{title}」を{on if value else off}", None
        if do == "rename":
            to = " ".join(str(value or "").split())
            if not to:
                raise deckio.DeckError("題名を書く")
            edit.apply_all(root, [{"do": "set", "key": "title", "value": to}])
            return f"題名を「{to}」に変えた", None
        if do == "copy":
            made = copy(root)
            return f"「{title_of(made)}」を作った", made
        if do == "trash":
            trash(work, root)
            return f"「{title}」を削除した（作業フォルダの .trash に残る）", None
    except OSError as e:                          # 場所は出さない
        raise deckio.DeckError(f"ファイルを動かせなかった（{e.strerror or type(e).__name__}）。資料を開いている物を閉じて、もう一度") from None
    raise deckio.DeckError("知らない操作")


def copy(root: Path) -> Path:
    """今日の日付_元の名前 へ写す（重なれば -2, -3）。書き出した物（out/）は写さず、開いたときに作り直す。"""
    name, n = f"{time.strftime('%Y-%m-%d')}_{DATE.sub('', root.name)}", 1
    to = root.parent / name
    while to.exists():
        n += 1
        to = root.parent / f"{name}-{n}"
    part = root.parent / f".copying-{to.name}"       # 点で始まる名前は一覧に出ない。写し終えてから、名前を付ける

    def skip(base: str, names: list[str]) -> list[str]:
        here = Path(base)
        if here == root:
            return [x for x in names if x == "out"]
        return [x for x in names if x not in COPIED] if here == places.work(root) else []
    with edit.alone(root):                           # 直している途中の形を写さない
        try:
            shutil.copytree(root, part, symlinks=True, ignore=skip)
            f = part / "deck.json"
            raw = json.loads(f.read_text(encoding="utf-8"))
            raw["title"] = f"{raw.get('title') or root.name}（コピー）"
            f.write_text(json.dumps(raw, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
            part.rename(to)
        except ValueError:
            raise deckio.DeckError("deck.json が読めないので、複製できない") from None
        finally:
            shutil.rmtree(part, ignore_errors=True)
    return to


def trash(work: Path, root: Path) -> None:
    stamp, n = time.strftime("%Y%m%d-%H%M%S"), 1
    to = work / ".trash" / stamp / root.relative_to(work)
    while to.exists():
        n += 1
        to = work / ".trash" / f"{stamp}-{n}" / root.relative_to(work)
    with edit.alone(root):                           # ほかの直しが終わるのを待つ。移すのは鍵を放してから（握ったままだと Windows で移せない）
        pass
    to.parent.mkdir(parents=True, exist_ok=True)
    root.rename(to)                                  # 写して消す動き（shutil.move）にしない。移せなければ、そのまま残す
