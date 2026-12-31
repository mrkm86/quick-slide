"""前の形の台本（`--script` で渡す JSON）を、資料のフォルダ（deck.json）に読み替える。元の台本は変えない。

どのページも `mode: image` になり、台本の 1 枚（型とキー）がそのまま `draw` に入る。前の口に渡していた画風（--style・--image-look）・
ロゴ（--logo・--logo-white・--logo-position）・テーマの地と字の色は、資料の中に写して同じ指示になるようにする。あとで 1 ページだけ `mode: html` に替えて、
図解のページを混ぜられる。画像・キャラの絵は資料の assets/ に写す。
"""
from __future__ import annotations

import copy
import json
import shutil
from pathlib import Path

import _core  # noqa: F401  芯を import の道に足す
import layouts as Y
import script_io as S
import styles as ST
from slidecore import deckio as D
from slidecore import image_validation as IV
from slidecore import tastes as T

DROP = {"talk", "id", "transition", "steps", "fx", "role", "overlays"}


def _holders(spec: dict):
    """画像の枠を持つ入れ物（script_io._image_specs と同じ順）。"""
    if spec.get("image") is not None:
        yield spec
    for key in ("items", "members"):
        yield from (it for it in spec.get(key) or [] if isinstance(it, dict) and it.get("image") is not None)
    yield from (spec[k] for k in ("left", "right") if isinstance(spec.get(k), dict) and spec[k].get("image") is not None)


# テーマの色 → テイストの役割の色。主役と差し色は brand.yaml から渡る
TASTE_COLORS = {"background": "--bg", "ink": "--ink", "muted": "--sub", "surface": "--surface"}


def _own_taste(root: Path, theme: dict) -> str:
    """既定のテイストの写しに、テーマの地と字の色を書いた、資料の中の持ち込みテイスト（./taste）。"""
    src, to = T.ROOT / D.DEFAULT_TASTE, root / "taste"
    to.mkdir()
    shutil.copy2(src / "taste.css", to / "taste.css")
    meta = json.loads((src / "taste.json").read_text(encoding="utf-8"))
    meta["colors"].update({role: theme[k] for k, role in TASTE_COLORS.items() if theme.get(k)})
    (to / "taste.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return "./taste"


def convert(script, to, *, theme=None, layouts=None, style=None, look=None, logo=None, logo_white=None, logo_position=None) -> tuple[Path, list[str]]:
    """(資料のフォルダ, 知らせること)。"""
    deck = S.load(script)
    got = ST.load(style)                                   # 誤りは、何も書く前に返す
    if got["one_page"]:
        raise S.ScriptError(f"スタイル {got['name']} は資料全体を 1 枚にするもの。資料のフォルダにはできない")
    logos = {"logo": logo, "logo_white": logo_white}
    for flag, src in logos.items():
        if src and not (Path(src).expanduser().is_file() and Path(src).suffix.lower() in S.IMAGE_EXTS):
            raise S.ScriptError(f"--{flag.replace('_', '-')} の画像が無いか、使えない種類: {src}")
    if logo_white and not logo:
        raise S.ScriptError("--logo-white は --logo と一緒に渡す")
    root = Path(to).expanduser().resolve()
    if root.is_file() or root.is_dir() and any(root.iterdir()):
        raise S.ScriptError(f"変換先は、空のフォルダか新しい名前にする: {root}（中にある物を上書きしない）")
    lays, notes, pages, seen, copied = Y.load(layouts or []), [], [], set(), {}
    # 写す絵は、何も書く前に全部そろえて確かめる（途中の資料を作らない）
    found = [(S.images_of(p["spec"], deck["dir"], p["no"]), S.characters_of(p["spec"], deck["dir"], p["no"]), Y.resolve(p, lays))
             for p in deck["slides"]]
    sources = [Path(src).expanduser() for src in logos.values() if src]
    for images, cast, lay in found:
        sources += [im["path"] for im in images if im["path"]] + [c["path"] for c in cast]
        if lay and lays[lay["name"]]["reference"]:
            sources.append(lays[lay["name"]]["reference"])
    for src in sources:
        problem = IV.user_problem(Path(src))
        if problem:
            raise S.ScriptError(problem)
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

    for p, (images, cast, lay) in zip(deck["slides"], found):
        no, spec = p["no"], copy.deepcopy(p["spec"])
        for holder, im in zip(_holders(spec), images):
            old = holder["image"] if isinstance(holder["image"], dict) else {}
            holder["image"] = {**{k: v for k, v in old.items() if k != "path"}, **({"path": bring(im["path"], f"s{no:02d}-{im['slot']}")} if im["path"] else {})}
        page = {}
        if cast:
            page["_characters"] = [{"name": c["name"], "image": bring(c["path"], f"s{no:02d}-who{i}"), "pose": c["pose"]} for i, c in enumerate(cast, 1)]
        spec.pop("_characters", None)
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
    draw = {"style": style or ST.DEFAULT, **({"look": look} if look else {})}
    if got["path"]:
        shutil.copy2(got["path"], root / "style.yaml")
        draw["style"] = "style.yaml"
    raw = {"title": deck["title"], "mode": "image", "footer": deck["footer"], "page_numbers": deck["page_numbers"], "draw": draw, "pages": pages}
    for key, src in logos.items():
        if src:
            raw[key] = bring(Path(src).expanduser(), key.replace("_", "-"))
    if logo and logo_position:
        raw["logo_position"] = logo_position
    want = theme or deck["theme"]
    if want:
        name = str(want)
        path = Path(name).expanduser() if "/" in name or name.endswith((".yaml", ".yml")) else S.THEMES / f"{name}.yaml"
        path = path if path.is_absolute() else deck["dir"] / path
        colors = S.load_theme(str(path), deck["dir"], {})
        raw["taste"] = _own_taste(root, colors)
        shutil.copy2(path, root / "brand.yaml")
        raw["brand"] = "brand.yaml"
    (root / "deck.json").write_text(json.dumps(raw, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return root, notes
