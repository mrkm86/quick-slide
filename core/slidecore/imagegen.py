"""絵の枠（<img data-gen="何を描くか">）を Codex（ChatGPT のサブスク枠）で描いて埋める（ADR 0006・0007）。

- 出どころは 3 つ: 持ち込み（src がある）／置いた絵（assets/gen/<ページ>-<枠>.png などがある）／生成（data-gen だけ）。描くのは生成だけ
- 役: 1 枚絵（指定なし）／背景（data-gen-role="background"）／部品（"object"。透過の PNG で描かせ、透けた周りを切り落とす）。
  data-gen-clear を付けた絵も透過で描かせる（描く物の無い所に、テイストの地が見える）
- 場面（data-gen-scene="名前"）: 同じ名前の絵は 1 つの場面。ほかの部品を「この絵には入れない」と伝え、先に描いた 1 枚を画風の見本に添える
- 生成した絵はキャッシュの区画（資料のフォルダごと）の gen-<鍵>.png。鍵は「何を描くか」から作る。ページ・枠の名前・位置・テイストは入れない
  （並べ替えても、部品を動かしても、テイストを替えても描き直さない。同じ文なら、ほかのページでも同じ絵を使う）。
  テイストやブランドを替えたあとで、絵の画風と色もそろえたいときは fill --restyle
- 直し（revise）は同じ鍵の場所へ上書きし、前の絵を history/ に残す。data-gen の文やキャラを変えると鍵が変わり、直しは引き継がない
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import sys
import time
from pathlib import Path

from . import cache as K
from . import codex_run as X
from . import deckio as D
from . import image_validation as IV
from . import modes as M
from . import oscompat as OS
from . import painter as PT
from . import places as PL
from . import progress as PR
from . import render as R
from . import tastes as T
from .deckio import DeckError
from .oserrors import describe

SKILL = "slide"
EXTS = (".png", ".jpg", ".jpeg", ".webp")
MAX_REFS = 5                 # Codex の画像ツールの上限
PARALLEL, TIMEOUT = 8, 600
CLEAR = {
    "object": "背景は完全な透明（アルファチャンネルつきの PNG）。白・格子模様・色の地で塗らない。床・影・背景の物・飾りは描かない。"
              "描く物は 1 つのまとまりだけにし、全体が画面の中に収まるように、端に触れないで中央に大きく描く。",
    "": "描く物の無い所は完全な透明（アルファチャンネルつきの PNG）にする。白・格子模様・色の地で塗らない（後ろに別の地の色が見える）。",
}
ALPHA_LOW, ALPHA_HIGH = 24, 235     # 透過の絵のにじみを切るしきい値（これより薄い所は透明・濃い所は不透明にする）
NO_TEXT = "文字・数字・ロゴ・透かし・署名は描かない（文字は後から別に載せる）。実在の特定の人物・商品に似せない。"
ROLE = {"": "", "background": "＝背景", "object": "＝部品"}
LEADS = {
    "minor": "改稿（微修正）: 渡された現在の絵を土台にする。次の指示だけを反映し、指示に触れていない要素・配色・配置はそのまま保つ。",
    "remake": "改稿（作り直し）: 渡された参考画像は参考に留め、次の指示に沿ってこの絵を作り直す。参考画像をそのまま写さない。",
}


def log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def characters_of(raw, root: Path, no: int) -> list[dict]:
    """ページの `_characters`（[{name, image, pose}]）。ほかのエンジンと同じ書き方。"""
    if raw is None:
        return []
    if not isinstance(raw, list) or not raw:
        raise DeckError(f"{no}枚目: _characters は [{{name, image, pose}}] の配列で書く")
    out = []
    for i, c in enumerate(raw, 1):
        where = f"{no}枚目: _characters の {i} 人目"
        if not isinstance(c, dict) or set(c) - {"name", "image", "pose"}:
            raise DeckError(f"{where}は {{name, image, pose}} で書く")
        name, pose, image = c.get("name"), c.get("pose", ""), c.get("image")
        if not isinstance(name, str) or not name.strip() or not isinstance(pose, str) or not isinstance(image, str) or not image.strip():
            raise DeckError(f"{where}: name（誰か）と image（絵のパス）が要る。pose は文字")
        if OS.looks_like_url(image):
            raise DeckError(f"{where}: image に URL は使えない")
        q = Path(image).expanduser()
        q = q if q.is_absolute() else root / q
        if q.suffix.lower() not in EXTS or not q.is_file():
            raise DeckError(f"{where}: 絵が無いか、使えない種類（{' '.join(EXTS)}）: {image}")
        out.append({"name": name.strip(), "pose": pose.strip(), "path": str(q.resolve())})
    if len(out) > MAX_REFS - 1:
        raise DeckError(f"{no}枚目: _characters は {MAX_REFS - 1} 人まで（絵に添えられる画像の上限）")
    return out


def _character_words(chars: list[dict]) -> str:
    lines = [f"添付の参照画像{i}は {c['name']}" + (f"（ポーズ・表情: {c['pose']}）" if c["pose"] else "") for i, c in enumerate(chars, 1)]
    return "\n".join(lines) + ("\n上のキャラクターをこの絵に登場させる。造形・顔・髪・服・色・塗りは参照画像のまま描き（画風に合わせて描き直さない）、"
                               "ポーズと表情は参照画像と添えた言葉に合わせる。名前の文字は書き足さない")


def _ratio(slot: dict) -> float:
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*[:/x×]\s*(\d+(?:\.\d+)?)\s*", slot.get("aspect") or "")
    if m and float(m[1]) > 0 and float(m[2]) > 0:
        return float(m[1]) / float(m[2])
    _, _, w, h = slot.get("rect") or (0, 0, 16, 9)
    return w / h if w > 0 and h > 0 else 16 / 9


def _shape(r: float) -> tuple[str, str]:
    """(鍵に入れる形, Codex に伝える形)。"""
    if r >= 1.2:
        return "landscape", f"landscape, about {r:.2f}:1 (width:height)"
    if r <= 1 / 1.2:
        return "portrait", f"portrait, about 1:{1 / r:.2f} (width:height)"
    return "square", "square, about 1:1"


def _style(taste: T.Taste) -> tuple[str, dict]:
    return taste.image_style or "平らな面と細い線の挿絵", {k: taste.colors[k] for k in ("--bg", "--key", "--accent")}


def slots_of(deck, taste: T.Taste, raw_slots: list[dict]) -> list[dict]:
    """engine の slots に、出どころ・鍵・絵の場所・描く指示を足す。"""
    pages = {p.id: p for p in deck.pages}
    area = K.area_path(K.root(SKILL, PL.load_config(SKILL)), deck.root)
    look, col = _style(taste)
    # キャラは、そのページの最初の部品（無ければ最初の生成の枠）に描く
    cast = {}
    for s in raw_slots:
        if not s["own"] and (s["page"] not in cast or (s["role"] == "object" and cast[s["page"]]["role"] != "object")):
            cast[s["page"]] = s
    chars_of = {pid: characters_of(pages[pid].characters, deck.root, pages[pid].no) for pid in cast}
    out = []
    for s in raw_slots:
        p = pages[s["page"]]
        if p.mode == "image":
            out.append(_whole(deck, p, s, taste, area))
            continue
        chars = chars_of[s["page"]] if cast.get(s["page"]) is s else []
        kind, shape = _shape(_ratio(s))
        stamp = hashlib.sha256(json.dumps([s["look"] or look, col], ensure_ascii=False).encode()).hexdigest()[:8]
        # 部品は位置と大きさを CSS で動かすもの。枠の形が変わっても描き直さないように、形は書いたとき（data-aspect）だけ鍵に入れる
        refs = [hashlib.sha256(Path(c["path"]).read_bytes()).hexdigest()[:16] for c in chars]
        who = [[c["name"], c["pose"]] for c in chars]
        key = hashlib.sha256(json.dumps({"v": 2, "what": [s["prompt"], s["space"], s["look"], s["role"], s["clear"], s["scene"]],
                                         "shape": s["aspect"] or ("" if s["role"] == "object" else kind), "cast": who, "refs": refs}, ensure_ascii=False).encode()).hexdigest()[:12]
        others = []
        for x in raw_slots if s["scene"] else []:
            if x["page"] == s["page"] and x["scene"] == s["scene"] and x["prompt"] and x["prompt"] != s["prompt"] and x["prompt"] not in others:
                others.append(x["prompt"])
        text = [s["prompt"] or "（何を描くかが書いていない）"]
        if others:
            text.append("次の物は別の絵として描いて後から重ねるので、この絵には入れない:\n" + "\n".join(f"- {x}" for x in others))
        if s["space"]:
            text.append(f"構図: {s['space']}。空ける所には物を置かず、静かな面にする。")
        text.append(f"画風: {s['look'] or look}。")
        if s["clear"]:
            text += [CLEAR[s["role"] if s["role"] == "object" else ""], f"主な色は {col['--key']} と {col['--accent']} に寄せる（後ろの地の色は {col['--bg']}。その上で見分けられる濃さにする）。"]
        else:
            text.append(f"背景は {col['--bg']} になじむ色、主な色は {col['--key']} と {col['--accent']} に寄せる。")
        text.append(NO_TEXT)
        if chars:
            text.append(_character_words(chars))
        placed = next((q for e in EXTS if (q := deck.root / "assets" / "gen" / f"{s['page']}-{s['slot']}{e}").is_file()), None)
        origin = "own" if s["own"] else "placed" if placed else "generated"
        own = _own(deck.root, p.file, s["src"]) if s["own"] else None
        path = placed or area / f"gen-{key}.png"
        other = False
        if origin == "generated" and path.is_file():
            try:
                other = json.loads(path.with_suffix(".json").read_text(encoding="utf-8")).get("style") not in (None, stamp)
            except (OSError, ValueError):
                pass
        out.append({**s, "no": p.no, "origin": origin, "key": key, "path": (str(own) if own else None) if s["own"] else str(path), "exists": s["own"] or path.is_file(),
                    "shape": shape, "text": "\n".join(text), "refs": [Path(c["path"]) for c in chars], "finish": None, "style": stamp, "other_style": other})
    return out


def _whole(deck, page, s: dict, taste: T.Taste, area: Path) -> dict:
    """1 枚まるごと絵のページの枠（mode: image）。注文は image-slide が作り、置き場・鍵の引き方・描き直しはほかの枠と同じ。"""
    mod = M.image()
    try:
        o = mod.order(deck, page, page.draw, taste)
    except mod.S.ScriptError as e:
        raise DeckError(f"{page.no}枚目: {e}")
    if len(o["refs"]) > MAX_REFS:
        raise DeckError(f"{page.no}枚目: 1 枚絵に添える画像は {MAX_REFS} 枚まで（いま {len(o['refs'])} 枚）")
    placed = next((q for e in EXTS if (q := deck.root / "assets" / "gen" / f"{s['page']}-{s['slot']}{e}").is_file()), None)
    path = placed or area / f"gen-{o['key']}.png"
    other = False
    if not placed and path.is_file():
        try:
            other = json.loads(path.with_suffix(".json").read_text(encoding="utf-8")).get("style") not in (None, o["style"])
        except (OSError, ValueError):
            pass
    return {**s, "no": page.no, "origin": "placed" if placed else "generated", "path": str(path), "exists": path.is_file(), "shape": _shape(16 / 9)[1],
            "key": o["key"], "text": o["text"], "refs": o["refs"], "finish": o["finish"], "style": o["style"], "other_style": other}


def _own(root: Path, page: Path | None, src: str) -> Path | None:
    """持ち込みの絵の場所（画風の見本に添えるため）。資料の中の画像だけ。"""
    for base in (page.parent if page else root, root):
        q = (base / src.split("?")[0].split("#")[0]).resolve()
        if q.is_relative_to(root.resolve()) and q.suffix.lower() in EXTS and q.is_file():
            return q
    return None


def cut_clear(path: Path, role: str) -> None:
    """透過で描かせた絵を確かめて整える: 薄いにじみを消し、部品は透けた周りを切り落とす。透過で返っていなければ CodexError（やり直しへ）。"""
    from PIL import Image, ImageFilter
    with Image.open(path) as im:
        im = im.convert("RGBA")
    a = im.getchannel("A").point([0 if v <= ALPHA_LOW else 255 if v >= ALPHA_HIGH else round((v - ALPHA_LOW) * 255 / (ALPHA_HIGH - ALPHA_LOW)) for v in range(256)])
    h, n = a.histogram(), im.width * im.height
    if h[0] < n * 0.05:
        raise X.CodexError("gen", "透過で返らなかった（背景が塗られている）")
    if n - h[0] < n * 0.005:
        raise X.CodexError("gen", "ほとんど何も描かれていない")
    im.putalpha(a)
    if role == "object":
        corners = [a.getpixel(q) for q in ((0, 0), (im.width - 1, 0), (0, im.height - 1), (im.width - 1, im.height - 1))]
        if sum(v == 0 for v in corners) < 2:
            raise X.CodexError("gen", "部品が画面の端で切れている")
        box = a.point([255 if v > 60 else 0 for v in range(256)]).filter(ImageFilter.MinFilter(3)).getbbox() or a.getbbox()     # ごみの 1 点に枠を広げさせない
        im = im.crop((max(0, box[0] - 4), max(0, box[1] - 4), min(im.width, box[2] + 4), min(im.height, box[3] + 4)))
    im.save(path, "PNG", optimize=True)


def find(deck, taste: T.Taste) -> list[dict]:
    """資料の絵の枠の一覧。data-gen が無ければ Chrome を起こさない。"""
    if not any("data-gen" in p.html for p in deck.pages):
        return []
    job, _ = R.job_of(deck, taste, slots_only=True)
    job["faces"] = []        # 枠の大きさを見るだけ
    got = R.run(job)
    slots = slots_of(deck, taste, got["slots"])
    wrong = {p["id"] for p in got["pages"] if any(f["rule"] == "slot" for f in p["findings"])}      # 枠の書き方の誤りは、直るまで描かない
    for s in slots:
        s["wrong"] = s["page"] in wrong
    if any(s["origin"] == "generated" and s["exists"] for s in slots):
        K.area(SKILL, PL.load_config(SKILL), deck.root)       # 使った時刻を書く（キャッシュの掃除で、使っている資料の絵を消さない）
    return slots


def gen_map(slots: list[dict]) -> dict:
    return {f"{s['page']}/{s['slot']}": s["path"] for s in slots if s["origin"] != "own" and s["exists"]}


def _draw(deck, jobs: list[dict], parallel: int | None, retries: int, *, skill: str = SKILL,
          cli_env: tuple = ("SLIDE_CODEX", "HTML_SLIDE_CODEX")) -> tuple[int, int]:
    """jobs（{slot, text, refs, dest, extra}）を並列に描く。(rc, 描けた数)。認証はここで 1 度だけ。
    skill は設定とキャッシュを読むスキル、cli_env は codex の場所を指す環境変数（資料のフォルダの外から呼ぶ描き方が替える）。"""
    cfg = PL.load_config(skill)
    hand = PT.chosen(cfg)
    if hand == PT.HAND:
        for j in jobs:
            s = j["slot"]
            f = PT.order(deck.root, s, j["text"], j["refs"], deck.root / "assets" / "gen" / f"{s['page']}-{s['slot']}.png")
            log(f"  描く注文: {f}")
        PR.say(f"絵の注文を {len(jobs)} 枚分書いた。描いた絵を置けば、画面に入る")
        log("ここでは描かない（描き手は hand）。注文のとおりに描いて、書いてある所に置いてから build する")
        return 1, 0
    try:
        cli = X.find_cli(cfg, cli_env) if hand == PT.CODEX else hand
        auth = X.check_auth(cli, log=log) if hand == PT.CODEX else None
    except X.CodexError as e:
        log(f"NG: {e.detail}")
        return 4, 0
    K.area(skill, cfg, deck.root)
    for i, j in enumerate(jobs, 1):
        j["no"] = i
        j.setdefault("lead", None)
        log(f"  {i}. {j['slot']['page']} の {j['slot']['slot']}: {j['slot']['prompt'][:40]}")
    tries = 1 + max(0, retries)
    runner = X.Runner(parallel or int(cfg.get("max_parallel") or PARALLEL), tries, log=lambda m: log(re.sub(r"(\d+)枚目", r"\1.", m)))

    drawn = []
    PR.say(f"絵を {len(jobs)} 枚描いている（1 枚に 1〜2 分）")

    def work(j, attempt, last):
        dest, refs, text = Path(j["dest"]), list(j["refs"]), j["text"]
        if j["lead"] and Path(j["lead"]).is_file() and len(refs) < MAX_REFS:
            refs.append(Path(j["lead"]))
            text += (f"\n添付の参照画像{len(refs)}は、同じ場面の別の絵。画風・線の太さ・色・光の向き・見る角度をそろえるための見本で、そこに写っている物はこの絵には描かない。")
        if last is not None and last.kind == "band":
            text += "\n\n" + last.detail["notice"]
        limit = int(cfg.get("timeout") or TIMEOUT)
        try:
            with X.attempt_path(dest) as cand:
                got = (X.generate(cli, auth["snapshot"], text, refs, cand, dest.parent / "logs", timeout=limit, should_stop=runner.stop.is_set,
                                  shape=j["slot"]["shape"], name=dest.name.split(".")[0])
                       if auth else PT.command(cli, text, refs, cand, shape=j["slot"]["shape"], timeout=limit, should_stop=runner.stop.is_set))
                if j["slot"]["clear"]:
                    cut_clear(cand, j["slot"]["role"])
                again = j["slot"]["finish"](cand) if j["slot"]["finish"] else None
                if again:                                           # 1 枚絵の下端の帯が空いていない。回数が残っていれば描き直す
                    if attempt < tries:
                        raise X.CodexError("band", again)
                    log(f"警告: {j['slot']['page']} の {j['slot']['slot']}: 下端の帯（フッタ・ロゴを載せる所）が空いていないまま")
                OS.replace(cand, dest)
        except OSError as e:
            raise X.CodexError("gen", describe(e, "描いた絵を仕上げられなかった"))
        meta = {**{k: j["slot"][k] for k in ("key", "page", "slot", "role", "scene", "clear", "prompt", "shape", "style")}, "text": text}
        dest.with_suffix(".json").write_text(json.dumps({**meta, "at": time.strftime("%Y-%m-%dT%H:%M:%S"), "seconds": got["seconds"], "attempts": attempt, **j.get("extra", {})},
                                                        ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        drawn.append(j)
        PR.say(f"絵を {len(jobs)} 枚中 {len(drawn)} 枚描いた")
        return got

    # 場面の 1 枚目（背景）を先に描く。残りは、それを画風の見本に添えて描く
    first = [j for j in jobs if not (j["lead"] and any(k["dest"] == j["lead"] for k in jobs))]
    results = runner.run(first, work, total=len(jobs))
    rest = [j for j in jobs if j not in first]
    if rest and runner.stop_reason is None:
        results += runner.run(rest, work, before=len(first), total=len(jobs))
    K.trim(skill, cfg, Path(jobs[0]["dest"]).parent, log=log)
    failed = [(j, e) for j, _, e in results if e is not None]
    for j, e in failed:
        log(f"警告: {j['slot']['page']} の {j['slot']['slot']} を描けなかった（{e.kind}: {str(e.detail) if e.keep else str(e.detail)[:200]}）")
    done = len(results) - len(failed)
    if runner.stop_reason is not None and len(results) < len(jobs):
        log(f"警告: 途中で止めたので、{len(jobs) - len(results)} 枚は描いていない")
    rc = 4 if runner.stop_reason is not None and runner.stop_reason.kind == "auth" else 1 if done < len(jobs) else 0
    return rc, done


def _keep(dest: Path) -> Path | None:
    """上書きの前に、いまの絵を history/ に写す。"""
    if not dest.is_file():
        return None
    (dest.parent / "history").mkdir(exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    hist = dest.parent / "history" / f"{dest.stem}-{stamp}.png"
    n = 1
    while hist.exists():
        n += 1
        hist = hist.with_name(f"{dest.stem}-{stamp}-{n}.png")
    shutil.copy2(dest, hist)
    if dest.with_suffix(".json").is_file():
        shutil.copy2(dest.with_suffix(".json"), hist.with_suffix(".json"))
    return hist


def leads(slots: list[dict]) -> dict:
    """(ページ, 場面の名前) → 画風の見本にする絵。そのページの背景（無ければ最初の枠）。場面は 1 ページの中のもので、ほかのページの同じ名前とは別。"""
    out = {}
    for page, scene in {(s["page"], s["scene"]) for s in slots if s["scene"]}:
        same = [s for s in slots if (s["page"], s["scene"]) == (page, scene) and s["path"]]
        if same:
            out[(page, scene)] = min(same, key=lambda s: s["role"] != "background")["path"]
    return out


def fill(deck, slots: list[dict], parallel: int | None = None, retries: int = 1, restyle: bool = False) -> tuple[int, int]:
    """まだ絵の無い生成の枠を描く。(rc, 描いた数)。同じ指示の枠は 1 枚だけ描いて使い回す。"""
    todo, seen, lead = [], set(), leads(slots)
    hand = PT.chosen(PL.load_config(SKILL)) == PT.HAND           # 置いてもらう絵は枠ごとの場所なので、同じ指示でも枠の数だけ注文を書く
    for s in slots:
        if s["origin"] == "generated" and not s["wrong"] and (not s["exists"] or (restyle and s["other_style"])) and (hand or s["key"] not in seen):
            if not s["prompt"]:
                log(f"NG: {s['page']} の {s['slot']}: data-gen に何を描くかが書いていない")
                return 2, 0
            seen.add(s["key"])
            todo.append({"slot": s, "text": s["text"], "refs": s["refs"], "dest": s["path"],
                         "lead": next((x for x in [lead.get((s["page"], s["scene"]))] if x != s["path"]), None)})
    if slots:
        log(f"絵の枠 {len(slots)}（描く {len(todo)}）")
    old = sum(s["other_style"] for s in slots)
    if old and not restyle:
        log(f"情報: {old} 枚は、別のテイストかブランドのときに描いた絵のままで、色や画風が今と違う（そろえて描き直すなら fill --restyle）")
    wrong = sorted({s["page"] for s in slots if s["wrong"]})
    if wrong:
        log(f"NG: 絵の枠の書き方に誤りがあるページは描かない: {'・'.join(wrong)}（check で見る）")
    if not todo:
        return (2 if wrong else 0), 0
    if not hand:
        for j in todo:
            _keep(Path(j["dest"]))
    rc, n = _draw(deck, todo, parallel, retries)
    for s in slots:
        s["exists"] = s["exists"] or bool(s["path"] and Path(s["path"]).is_file())
    return (rc if rc == 4 else 2 if wrong else rc), n          # 強い順に 4 → 2 → 1


def pick(deck, slots: list[dict], page: str, slot: str | None) -> dict:
    """--page（id か番号）と --slot で枠を 1 つ選ぶ。"""
    pid = D.pick(deck, page).id
    mine = [s for s in slots if s["page"] == pid and (slot is None or s["slot"] == slot)]
    if not mine:
        raise DeckError(f"ページ {pid} に絵の枠{f'「{slot}」' if slot else ''}が無い")
    if mine[0]["wrong"]:
        raise DeckError(f"ページ {pid} の絵の枠の書き方に誤りがある。先に直す（check で見る）")
    if len(mine) > 1:
        raise DeckError(f"ページ {pid} には枠が {len(mine)} つある。--slot で選ぶ（{' / '.join(s['slot'] + ROLE[s['role']] for s in mine)}）")
    if mine[0]["origin"] != "generated" and not (mine[0]["origin"] == "placed" and PT.chosen(PL.load_config(SKILL)) == PT.HAND):
        raise DeckError(f"{pid} の {mine[0]['slot']} は持ち込みの絵。直せるのは Codex で描いた絵だけ（差し替えるなら、ファイルか src を替える）")
    return mine[0]


def revise(deck, slots: list[dict], s: dict, note: str, *, remake: bool, attach: list[str], retries: int = 1) -> int:
    dest, how = Path(s["path"]), "remake" if remake else "minor"
    note = (note or "").strip()
    extra = [Path(p).expanduser().resolve() for p in attach]
    for p in extra:
        if not p.is_file() or p.suffix.lower() not in EXTS:
            raise DeckError(f"参考画像（--attach）が無いか、画像ではない: {p.name}")
        problem = IV.user_problem(p)
        if problem:
            raise DeckError(problem)
    if not note and not extra:
        raise DeckError("直す中身が無い。--note か --attach を渡す")
    if how == "minor" and not dest.is_file():
        raise DeckError("まだ描いていないので、微修正の土台が無い。先に fill を流すか、--remake で描く")
    refs = list(s["refs"])
    if len(refs) + (how == "minor") + len(extra) > MAX_REFS:
        raise DeckError(f"添える画像が多い（キャラ・土台・--attach を合わせて {MAX_REFS} 枚まで）")
    same = [f"{x['page']}/{x['slot']}" for x in slots if x["key"] == s["key"] and x is not s and x["origin"] == "generated"]
    if same:
        log(f"注: 同じ指示の枠も一緒に替わる: {'・'.join(same)}（分けたいときは data-gen の文を変える）")
    hist = _keep(dest)
    roles = []
    if how == "minor":
        refs.append(hist)
        roles.append(f"添付の参照画像{len(refs)}は、いまのこの絵（土台）")
    if extra:
        a = len(refs) + 1
        refs += extra
        roles.append(f"添付の参照画像{a}" + (f"〜{len(refs)}" if len(refs) > a else "") + "は、参考画像")
    text = "\n".join([s["text"], "", LEADS[how], *(["渡された画像の役割: " + "。".join(roles) + "。"] if roles else []),
                      f"指示:\n{note}" if note else "文章の指示は無い。参考画像がそのまま指示である。", "指示に無い内容を足さない。"])
    log(f"{s['page']} の {s['slot']} を{'作り直す' if remake else '微修正する'}" + (f"（前の絵: {hist}）" if hist else ""))
    lead = leads(slots).get((s["page"], s["scene"])) if remake else None       # 作り直しは、同じ場面の画風にそろえる（微修正は、いまの絵が土台）
    lead = None if lead == s["path"] else lead
    rec = {"revision": {"mode": how, "note": note, "attach": [p.name for p in extra], "previous": hist.name if hist else None}}
    rc, _ = _draw(deck, [{"slot": s, "text": text, "refs": refs, "dest": str(dest), "extra": rec, "lead": lead}], 1, retries)
    return rc
