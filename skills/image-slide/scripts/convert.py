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
    if root.is_file() or root.is_dir() and any(root.iterdir()):
        raise S.ScriptError(f"変換先は、空のフォルダか新しい名前にする: {root}（中にある物を上書きしない）")
    lays, notes, pages, seen, copied = Y.load(layouts or []), [], [], set(), {}
    (root / "assets").mkdir(parents=True, exist_ok=True)

    def bring(src, name: str) -> str:
        src = Path(src)
        dest = root / "assets" / f"{name}{src.suffix.lower()}"
        shutil.copy2(src, dest)
        return dest.relative_to(root).as_posix()

    def bring_layout(name: str) -> str:
        """レイアウトの YAML と構図の見本を資料の中に写す（この機械での場所を、deck.json に残さない）。"""
        import yaml
        if name not in copied:
            lay, no = lays[name], len(copied) + 1
            made = {"name": lay["name"], "composition": lay["composition"], **({"reference": Path(bring(lay["reference"], f"layout{no}-ref")).name} if lay["reference"] else {}), **({"parts": lay["parts"]} if lay["parts"] else {})}
            (root / "assets" / f"layout{no}.yaml").write_text(yaml.safe_dump(made, allow_unicode=True, sort_keys=False), encoding="utf-8")
            copied[name] = f"assets/layout{no}.yaml"
        return copied[name]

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
            spec["_layout"] = {"file": bring_layout(lay["name"]), "parts": lay["parts"]}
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
