"""前の形の台本（`--script` で渡す JSON）を、資料のフォルダ（deck.json）に読み替える。元の台本は変えない。

どのページも `mode: image` になり、台本の 1 枚（型とキー）がそのまま `draw` に入る。あとで 1 ページだけ `mode: html` に替えて、
図解のページを混ぜられる。画像・キャラの絵は資料の assets/ に写す。
"""
from __future__ import annotations

import copy
import json
import shutil
from pathlib import Path

import layouts as Y
import script_io as S
from slidecore import deckio as D

DROP = {"talk", "id", "transition", "steps", "fx", "role", "overlays"}


def _holders(spec: dict):
    """画像の枠を持つ入れ物（script_io._image_specs と同じ順）。"""
    if spec.get("image") is not None:
        yield spec
    for key in ("items", "members"):
        yield from (it for it in spec.get(key) or [] if isinstance(it, dict) and it.get("image") is not None)
    yield from (spec[k] for k in ("left", "right") if isinstance(spec.get(k), dict) and spec[k].get("image") is not None)


def convert(script, to, *, theme=None, layouts=None) -> tuple[Path, list[str]]:
    """(資料のフォルダ, 知らせること)。"""
    deck = S.load(script)
    root = Path(to).expanduser().resolve()
    if (root / "deck.json").exists():
        raise S.ScriptError(f"もう資料がある: {root}（上書きしない）")
    lays, notes, pages, seen = Y.load(layouts or []), [], [], set()
    (root / "assets").mkdir(parents=True, exist_ok=True)

    def bring(src, name: str) -> str:
        src = Path(src)
        dest = root / "assets" / f"{name}{src.suffix.lower()}"
        shutil.copy2(src, dest)
        return dest.relative_to(root).as_posix()

    for p in deck["slides"]:
        no, spec = p["no"], copy.deepcopy(p["spec"])
        for holder, im in zip(_holders(spec), S.images_of(p["spec"], deck["dir"], no)):
            old = holder["image"] if isinstance(holder["image"], dict) else {}
            holder["image"] = {**{k: v for k, v in old.items() if k != "path"}, **({"path": bring(im["path"], f"s{no:02d}-{im['slot']}")} if im["path"] else {})}
        page = {}
        cast = S.characters_of(p["spec"], deck["dir"], no)
        if cast:
            page["_characters"] = [{"name": c["name"], "image": bring(c["path"], f"s{no:02d}-who{i}"), "pose": c["pose"]} for i, c in enumerate(cast, 1)]
        spec.pop("_characters", None)
        lay = Y.resolve(p, lays)
        if lay:
            spec["_layout"] = {"file": str(lays[lay["name"]]["path"]), "parts": lay["parts"]}
            notes.append(f"{no}枚目: レイアウトは元の場所のファイルを指している（人に渡すなら、資料の中に写して書き換える）")
        pid = spec.get("id") if isinstance(spec.get("id"), str) and D.ID.fullmatch(spec.get("id")) else f"p{no:02d}"
        pid = pid if pid not in seen else f"p{no:02d}-{no}"
        seen.add(pid)
        lost = sorted(k for k in ("overlays",) if spec.get(k))
        if lost:
            notes.append(f"{no}枚目: {'・'.join(lost)} は、1 枚絵のページには写らない")
        pages.append({"id": pid, "title": S.headline_of(spec), "draw": {k: v for k, v in spec.items() if k not in DROP},
                      **({"talk": spec["talk"]} if spec.get("talk") else {}), **page})
    raw = {"title": deck["title"], "mode": "image", "footer": deck["footer"], "page_numbers": deck["page_numbers"], "pages": pages}
    want = theme or deck["theme"]
    if want:
        name = str(want)
        path = Path(name).expanduser() if "/" in name or name.endswith((".yaml", ".yml")) else S.THEMES / f"{name}.yaml"
        path = path if path.is_absolute() else deck["dir"] / path
        S.load_theme(str(path), deck["dir"], {})
        shutil.copy2(path, root / "brand.yaml")
        raw["brand"] = "brand.yaml"
    (root / "deck.json").write_text(json.dumps(raw, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return root, notes
