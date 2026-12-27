"""ページに付けたメモ。画面が集めて、会話がまとめて直す。

資料の `.slide/memos.json` に {id, page, text, at} を並べるだけ。ページの HTML には書かないので、描き直し・更新日・直しの履歴・書き出しに響かない。
ページが消えた分は、読むときに除く（ファイルには残すので、削除を `undo` すればメモも戻る）。1 件も無ければ、ファイルごと消す。
"""

from __future__ import annotations

import json
import secrets
from datetime import datetime
from pathlib import Path

from . import deckio as D
from . import edit
from . import oscompat as OS
from . import places as PL

TEXT = 500                      # 1 件の文の上限


def file(root) -> Path:
    return PL.work(root) / "memos.json"


def stamp(root) -> int:
    """替わったかを見るための印（無ければ 0）。"""
    try:
        return file(root).stat().st_mtime_ns
    except OSError:
        return 0


def _all(root) -> list[dict]:
    try:
        got = json.loads(file(root).read_text(encoding="utf-8"))
        return [{k: str(m[k]) for k in ("id", "page", "text", "at")} for m in got]
    except FileNotFoundError:
        return []
    except (OSError, ValueError, KeyError, TypeError):
        raise D.DeckError("メモのファイル（.slide/memos.json）が読めない")


def live(deck: D.Deck) -> list[dict]:
    """いまの資料にあるページ（非表示も）のメモ。付けた順。読めなければ空。"""
    try:
        rows = _all(deck.root)
    except D.DeckError:
        return []
    have = {p.id for p in (*deck.pages, *deck.hidden)}
    return [m for m in rows if m["page"] in have]


def _write(root, rows: list[dict]) -> None:
    f = file(root)
    if not rows:
        f.unlink(missing_ok=True)
        return
    tmp = f.with_name("memos.tmp")               # 鍵の中で書くので、名前は 1 つでよい
    tmp.write_text(json.dumps(rows, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    OS.replace(tmp, f)


def add(path, page, text) -> dict:
    """page は id か番号。"""
    deck = D.load(path)
    p = D.pick_any(deck, page)
    text = " ".join(str(text or "").split())
    if not text:
        raise D.DeckError("メモの文を書く")
    if len(text) > TEXT:
        raise D.DeckError(f"メモは {TEXT} 字まで")
    with edit.alone(deck.root):                  # 画面と会話が、同じファイルを書く
        m = {"id": secrets.token_hex(3), "page": p.id, "text": text, "at": datetime.now().astimezone().isoformat(timespec="seconds")}
        _write(deck.root, [*_all(deck.root), m])
    return m


def done(path, ids: list[str]) -> None:
    """直した（か、要らなくなった）メモを消す。無い id があれば、何も消さない。"""
    root = D.deck_file(path).parent
    with edit.alone(root):
        rows = _all(root)
        if lost := [i for i in ids if i not in {m["id"] for m in rows}]:
            raise D.DeckError(f"そのメモは無い: {', '.join(lost)}")
        _write(root, [m for m in rows if m["id"] not in ids])
