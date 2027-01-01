#!/usr/bin/env python3
"""`image_slide.py open-slide` のテスト。run.sh が 1 件ずつ起こして全部回す（直接は起こせない。置き場の確かめで止まる）。

ネットワークにも本物の Codex にも触らない。解析は、本物の @babel/parser が返した JSON（fixtures/open-slide.json）を
差し替えて使う。書き直すときと、本物の open-slide で確かめるときは、次の環境変数を付けて run.sh を流す:

    QUICK_SLIDE_OPEN_SLIDE_RECORD=<open-slide を入れた作業場所>   解析を本物に流して、fixtures の JSON を作り直す
    QUICK_SLIDE_OPEN_SLIDE_E2E=1   `e2e`・`e2e_workspace` の試験: 標準の init で使い捨ての作業場所を作り、本物の parser・dev・build で通す
                                   （ネットワークと Node が要る。無ければ skip）
"""
from __future__ import annotations

import contextlib
import hashlib
import http.server
import errno
import io
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from test_logic import ENTRY, SKILL, check, fake_home, runnable, tmpdir  # noqa: E402
import isolated  # noqa: E402  （test_logic が core/tests を探す先に足している）

sys.path.insert(0, str(SKILL / "scripts"))
import image_slide as HOST  # noqa: E402
import open_slide as O  # noqa: E402
import open_slide_tsx as T  # noqa: E402
import script_io as S  # noqa: E402

FIXTURES = HERE / "fixtures" / "open-slide.json"
RECORD = os.environ.get("QUICK_SLIDE_OPEN_SLIDE_RECORD")
REAL_PARSER = T.run_parser
CREATED = "2026-01-01T00:00:00.000Z"

# --- 見本（架空。標準の init のデッキと同じ形を、小さくしたもの）------------------------------

CONFIG = """import type { OpenSlideConfig } from '@open-slide/core';

const openSlideConfig: OpenSlideConfig = {};

export default openSlideConfig;
"""

INIT = """import { type DesignSystem, type Page, type SlideMeta } from '@open-slide/core';
import type { CSSProperties } from 'react';

export const design: DesignSystem = {
  palette: { bg: '#ffffff', text: '#0a0a0a', accent: '#de3b3d' },
  typeScale: { hero: 152, body: 32 },
  radius: 12,
};

const box: CSSProperties = { width: '100%', height: '100%' };

const Cover: Page = () => <div style={box}>{`表紙 ${1 + 1} ]`}</div>;
const Next: Page = () => <div style={box}>export default [ Fake ]; // ] 🙂</div>;

export const notes: (string | undefined)[] = [
  'ようこそ。これは見本です。',
  '2 枚目のノート',
];

export const meta: SlideMeta = {
  title: '見本',
  createdAt: '2026-01-01T00:00:00.000Z',
};

export default [
  Cover,
  Next,
] satisfies Page[];
"""

# 画面の API で直した後の形（design を組み直し、ノートは生の改行を含むテンプレート、並べ替え済み）
EDITED = INIT.replace("""  palette: { bg: '#ffffff', text: '#0a0a0a', accent: '#de3b3d' },
  typeScale: { hero: 152, body: 32 },
  radius: 12,""", """  palette: {
    bg: '#ffffff',
    text: '#0a0a0a',
    accent: '#de3b3d',
  },
  typeScale: {
    hero: 152,
    body: 32,
  },
  radius: 20,""").replace("""  'ようこそ。これは見本です。',
  '2 枚目のノート',""", """  '2 枚目のノート',
  `画面で直した
ノート 🙂`,""").replace("""  Cover,
  Next,
] satisfies""", """  Next,
  Cover,
] satisfies""")

HEAD = "import type { Page } from '@open-slide/core';\n\nconst A: Page = () => <div />;\nconst B: Page = () => <div />;\n"
ACCEPTS = {
    "init": INIT,
    "edited": EDITED,
    "no-notes": HEAD + "\nexport default [A, B] satisfies Page[];\n",
    "short-notes": HEAD + "\nexport const notes = ['a'];\n\nexport default [A, B] as Page[];\n",
    "one-line": HEAD + "export const notes: (string | undefined)[] = [undefined, `b`];\nexport default [A, B];\n",
    "comments": HEAD + "export const notes = [\n  'a' // ] 'x'\n];\nexport default [\n  A,\n  B /* ] , */\n];\n",
    "empty": "export default [];\n",
    "no-imports": "const A = () => <div />;\nexport default [A];\n",
    "bom-crlf": "\ufeff" + INIT.replace("\n", "\r\n"),
    "no-final-newline": INIT.rstrip("\n"),
    "taken-names": "const quickSlideImage_1 = 1;\nconst QuickSlidePage_1 = () => <div />;\nexport default [QuickSlidePage_1];\n",
}
REJECTS = {
    "not-array": (HEAD + "const all = [A];\nexport default all;\n", "配列の形ではない"),
    "spread": (HEAD + "export default [A, ...[B]];\n", "名前でない要素"),
    "hole": (HEAD + "export default [A, , B];\n", "名前でない要素"),
    "call": (HEAD + "export default [A, make(B)];\n", "名前でない要素"),
    "no-default": (HEAD, "1 つに決まらない"),
    "default-as": ("const A = 1;\nexport { A as default };\n", "1 つに決まらない"),
    "export-all": ("export * from './x';\nexport default [];\n", "対応していない"),
    "notes-call": (HEAD + "export const notes = make();\nexport default [A];\n", "notes が配列の形ではない"),
    "notes-spread": (HEAD + "export const notes = [...[]];\nexport default [A];\n", "文字でも undefined でもない"),
    "notes-long": (HEAD + "export const notes = ['a', 'b'];\nexport default [A];\n", "ページの数より多い"),
    "notes-let": (HEAD + "export let notes = [];\nexport default [A];\n", "export const の配列ではない"),
    "notes-list": (HEAD + "const notes = [];\nexport { notes };\nexport default [A];\n", "export const の配列ではない"),
    "notes-local": (HEAD + "const notes = [];\nexport default [A];\n", "export const の配列ではない"),
    "notes-interpolated": (HEAD + "export const notes = [`a${1}`];\nexport default [A];\n", "文字でも undefined でもない"),
    "syntax": ("export default [A,;\n", "構文"),
}
CONFIGS_OK = {
    "plain": (CONFIG, "slides"),
    "custom": ("export default { port: 3000, agent: { enabled: false }, slidesDir: 'talks' };\n", "talks"),
    "spread-before": ("const base = {};\nexport default { ...base, slidesDir: 'talks' } as const;\n", "talks"),
}
CONFIGS_NG = {
    "call": "export default defineConfig({});\n",
    "spread-after": "const base = {};\nexport default { slidesDir: 'talks', ...base };\n",
    "dynamic": "export default { slidesDir: process.env.X };\n",
    "computed": "export default { ['slides' + 'Dir']: 'x' };\n",
    "twice": "export default { slidesDir: 'a', slidesDir: 'b' };\n",
}


def fixtures() -> dict:
    return json.loads(FIXTURES.read_text(encoding="utf-8")) if FIXTURES.is_file() else {}


def parsed(source: bytes) -> dict:
    """本物の解析の代わり。保存した JSON を返す（作り直すときは、本物に流して足す）。解析の失敗も同じ形で持つ。"""
    text = source.decode("utf-8")
    key = hashlib.sha256(source).hexdigest()
    saved = fixtures()
    if RECORD:
        try:
            got = {"ast": REAL_PARSER(shutil.which("node"), pathlib.Path(RECORD) / "node_modules/@open-slide/core/package.json", source)}
        except T.Refused as e:
            got = {"refused": str(e)}
        saved[key] = {"source": text, **got}
        FIXTURES.parent.mkdir(exist_ok=True)
        FIXTURES.write_text(json.dumps(saved, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n")
    check(key in saved, "この内容の解析結果が fixtures に無い。QUICK_SLIDE_OPEN_SLIDE_RECORD で作り直す:\n" + text[:2000])
    if "refused" in saved[key]:
        raise T.Refused(saved[key]["refused"])
    return saved[key]["ast"]


# --- 使い捨ての場と、入口を呼ぶ -----------------------------------------------------------

def stub():
    T.run_parser = lambda node, core, source: parsed(source)
    O.B.node = lambda cfg=None: ("node", "test")
    O.CREATED = lambda: CREATED
    ids = iter(f"{n:012x}" for n in range(1, 100))
    O.secrets.token_hex = lambda n: next(ids)


def workspace(root: pathlib.Path, deck: str | None = None, config: str = CONFIG) -> pathlib.Path:
    ws = root / "ws"
    (ws / "node_modules" / "@open-slide" / "core").mkdir(parents=True)
    (ws / "node_modules" / "@open-slide" / "core" / "package.json").write_text("{}", encoding="utf-8")
    (ws / "package.json").write_text(json.dumps({"dependencies": {"@open-slide/core": "2.6.0"}}), encoding="utf-8")
    (ws / "open-slide.config.ts").write_bytes(config.encode("utf-8"))
    if deck is not None:
        (ws / "slides" / "demo").mkdir(parents=True)
        index = ws / "slides" / "demo" / "index.tsx"
        index.write_bytes(deck.encode("utf-8"))
        old = time.time() - 60
        os.utime(index, (old, old))
    return ws


PAGES = [
    {"type": "cover", "title": "朝の受付を、ひとつに", "talk": ["ご提案です。", "\"引用\" と \u2028 の行。"]},
    {"type": "statement", "headline": "**待ち時間**は半分にできる"},
    {"type": "statement", "headline": "来月から試す", "talk": "来月の1週間だけ試します。"},
]
ALTS = ["朝の受付を、ひとつに", "待ち時間は半分にできる", "来月から試す"]
NOTES = ["ご提案です。\n\"引用\" と \u2028 の行。", "", "来月の1週間だけ試します。"]


def script(root: pathlib.Path, **more) -> pathlib.Path:
    p = root / "script.json"
    p.write_text(json.dumps({"title": "受付の見直し", "slides": PAGES, **more}, ensure_ascii=False), encoding="utf-8")
    return p


PAINTER = """#!/usr/bin/env python3
import json, os, sys
from PIL import Image, ImageDraw
ask = json.loads(sys.stdin.buffer.read().decode("utf-8"))
page = int(os.path.basename(ask["out"])[1:3])
number = 1                                  # 呼び出しごとの番号を、予約ファイルの排他的な作成で取る
while True:
    slot = os.path.join(os.environ["PAINT_LOG"], f"{number:06d}")
    try:
        with open(slot, "x", encoding="utf-8") as f:
            f.write(str(page))
        break
    except FileExistsError:
        number += 1
with open(f"{slot}-page-{page}.json", "x", encoding="utf-8") as f:
    json.dump({"page": page, "refs": ask["refs"], "text": ask["text"]}, f)
if str(page) in os.environ.get("FAIL_PAGES", "").split(","):
    sys.exit("描けない")
size, mode = {1: ((1774, 887), "RGB"), 2: ((1024, 1536), "RGB"), 3: ((1672, 941), "RGBA")}[page]
im = Image.new(mode, size, (250, 250, 250, 0) if mode == "RGBA" else (250, 250, 250))
draw = ImageDraw.Draw(im)
draw.rectangle((size[0] * 0.3, size[1] * 0.2, size[0] * 0.6, size[1] * 0.5), fill=(int(os.environ.get("SHADE", "20")), 60, 100))
if os.environ.get("BUSY"):                  # どの角にも 1 色の地が無い絵
    for x in range(0, size[0], 16):
        for y in range(0, size[1], 16):
            draw.rectangle((x, y, x + 7, y + 7), fill=(0, 0, 0))
im.save(ask["out"], "PNG")
"""


def env(root: pathlib.Path, painter: str = "command", **more) -> pathlib.Path:
    """この試験の置き場を使い捨てにする。painter は command・hand・codex。"""
    cmd = root / "painter.py"
    cmd.write_text(PAINTER, encoding="utf-8")
    cmd.chmod(0o755)
    (root / "painted").mkdir(exist_ok=True)   # 描き手の記録。1 回の呼び出しは、予約（番号だけの名前）と JSON の組
    for k in ("SLIDE_PAINTER", "CODEX_THREAD_ID", "CODEX_SESSION_ID", "CODEX_SANDBOX", "FAIL_PAGES", "FAKE_CODEX_MODE", "SHADE", "BUSY"):
        os.environ.pop(k, None)
    os.environ.update(QUICK_SLIDE_HOME=str(root / "home"), IMAGE_SLIDE_CACHE=str(root / "cache"), IMAGE_SLIDE_CONFIG=str(root / "config.yaml"),
                      PAINT_LOG=str(root / "painted"), CODEX_HOME=str(fake_home(root)), FAKE_CODEX_LOG=str(root / "calls"),
                      IMAGE_SLIDE_CODEX=runnable(HERE / "fake_codex.py"), SLIDE_CODEX=str(root / "never"), HTML_SLIDE_CODEX=str(root / "never"), **more)
    if painter != "codex":
        os.environ["SLIDE_PAINTER"] = "hand" if painter == "hand" else runnable(cmd)
    return root


def call(*args) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = HOST.main(["open-slide", *map(str, args)])
    return rc, out.getvalue(), err.getvalue()


def add(ws, root, *more, deck="demo", **script_keys):
    return call("--workspace", ws, "--deck", deck, "--script", script(root, **script_keys), "--retries", "0", *more)


def run_id(out: str) -> str:
    return re.search(r"実行 ID: ([0-9a-f]{12})", out).group(1)


def run_dir(root: pathlib.Path, rid: str) -> pathlib.Path:
    return root / "home" / "engines" / "image-slide" / "open-slide-runs" / rid


def records(root: pathlib.Path) -> list[dict]:
    """描き手の記録（呼んだ番号順）。読めない記録は飛ばさない。"""
    found = []
    for p in sorted((root / "painted").glob("*.json")):
        try:
            found.append(json.loads(p.read_text(encoding="utf-8")))
        except ValueError as e:
            check(False, f"描き手の記録が読めない: {p.name}: {e} / {reservations(root)}")
    return found


def reservations(root: pathlib.Path) -> str:
    """予約の数と、欠番（予約はあるが JSON が無い番号と、そのページ）。"""
    slots = sorted(p for p in (root / "painted").glob("*") if p.name.isdigit())
    missing = [f"{p.name}（ページ {p.read_text(encoding='utf-8') or '不明'}）"
               for p in slots if not any((root / "painted").glob(f"{p.name}-*.json"))]
    return f"予約 {len(slots)} 件・欠番 {', '.join(missing) or 'なし'}"


def tally(root: pathlib.Path, err: str) -> str:
    """失敗の文に出す、記録の中身。"""
    pages = painted(root)
    counts = {n: pages.count(n) for n in sorted({1, 2, 3, *pages})}
    return f"記録（ページ: 回数）{counts}・{reservations(root)} / err: {err}"


def clear_records(root: pathlib.Path) -> None:
    """記録を予約ごと消す（次の呼び出しは 1 番から）。直前に描いていなければ落とす。"""
    check(records(root), f"消す記録が無い: {reservations(root)}")
    for p in (root / "painted").iterdir():
        p.unlink()


def painted(root: pathlib.Path) -> list[int]:
    return sorted(r["page"] for r in records(root))


def alts(text: str) -> list[str]:
    return [json.loads(x) for x in re.findall(r'alt=\{("(?:[^"\\]|\\.)*")\}', text)]


def refs_exist(index: pathlib.Path) -> bool:
    return all((index.parent / m).is_file() for m in re.findall(r"from '(\./assets/[^']+)'", index.read_text(encoding="utf-8")))


# --- 書き換えの契約（解析の結果を受けて、足す）-------------------------------------------

PICTURES = [{"file": "qs-0-p01.png", "alt": "絵の 1 枚目 \"題\"", "notes": "話すこと\n2 行目 \u2028"},
            {"file": "qs-0-p02.png", "alt": "2 枚目", "notes": ""}]


def t_insert_keeps_everything():
    for name, text in ACCEPTS.items():
        source = text.encode("utf-8")
        new = T.add_pages(source, parsed(source), PICTURES)
        T.check_result(parsed(source), parsed(new), PICTURES)
        old, after = T.read_deck(parsed(source)), T.read_deck(parsed(new))
        check(len(after["pages"]["elements"]) == len(old["pages"]["elements"]) + 2, name)
        out = new.decode("utf-8")
        check(all(line in out for line in text.splitlines() if line.strip() and not line.startswith(("]", "export default", "export const notes"))
                  and "[A, B]" not in line and "[undefined" not in line and line.strip() not in ("'a' // ] 'x'", "B /* ] , */", "Next,", "Cover,")),
              f"{name}: 元の行が変わった")
        check(new.startswith(T.BOM) == source.startswith(T.BOM), f"{name}: BOM")
        if b"\r\n" in source:
            check(new.count(b"\n") == new.count(b"\r\n"), f"{name}: 改行が混ざった")
        else:
            check(b"\r" not in new, f"{name}: CR が入った")
        check(new.endswith(source[-1:]), f"{name}: 末尾の改行が変わった")
        check("\u2028" not in out and "\\u2028" in out, f"{name}: U+2028 がそのまま")
        if old["notes"] is not None:
            count = len(old["pages"]["elements"])
            got = [e.get("value") for e in after["notes"]["elements"]]
            check(len(got) == count + 2 and got[count:] == [PICTURES[0]["notes"], None], f"{name}: notes {got}")
            check(got[:len(old["notes"]["elements"])] == [e.get("value") for e in old["notes"]["elements"]], f"{name}: 前の notes が変わった")
    taken = ACCEPTS["taken-names"].encode("utf-8")
    out = T.add_pages(taken, parsed(taken), PICTURES[:1]).decode("utf-8")
    check("import quickSlideImage_2 " in out and "function QuickSlidePage_2()" in out, "名前がぶつかった")


def t_new_deck():
    data = T.new_deck("題 \"引用\"", CREATED, None, PICTURES)
    ast = parsed(data)
    T.read_deck(ast)
    text = data.decode("utf-8")
    check("theme" not in text and "satisfies Page[]" in text and alts(text) == [p["alt"] for p in PICTURES], text)
    check('export const meta: SlideMeta = {\n  title: "題 \\"引用\\"",\n'
          f'  createdAt: "{CREATED}",\n  kind: \'image\',\n}};' in text, text)
    themed = T.new_deck("題", CREATED, "paper", PICTURES[1:]).decode("utf-8")
    check('  theme: "paper",\n  kind: \'image\',\n};' in themed, themed)
    parsed(themed.encode("utf-8"))
    try:
        T.js_string("\ud800")
    except T.Refused:
        pass
    else:
        check(False, "壊れた文字を通した")


def t_refused_forms():
    for name, (text, why) in REJECTS.items():
        try:
            T.read_deck(parsed(text.encode("utf-8")))
        except T.Refused as e:
            check(why in str(e), f"{name}: {e}")
        else:
            check(False, f"{name}: 受け付けた")


def t_config_forms():
    for name, (text, want) in CONFIGS_OK.items():
        check(T.slides_dir(parsed(text.encode("utf-8"))) == want, name)
    for name, text in CONFIGS_NG.items():
        try:
            got = T.slides_dir(parsed(text.encode("utf-8")))
        except T.Refused:
            continue
        check(False, f"{name}: {got} と読んだ")


# --- 入口（偽の描き手）------------------------------------------------------------------

def t_command_painter_adds_pages():
    stub()
    root = env(tmpdir())
    ws = workspace(root, deck=EDITED)
    from PIL import Image
    Image.new("RGBA", (200, 40), (200, 0, 0, 255)).save(root / "logo.png")
    rc, out, err = add(ws, root, "--logo", root / "logo.png", page_numbers=True)
    check(rc == 0, err)
    index = ws / "slides" / "demo" / "index.tsx"
    text = index.read_text(encoding="utf-8")
    check(alts(text) == ALTS and refs_exist(index), text)
    old = [e.get("value") for e in T.read_deck(parsed(EDITED.encode()))["notes"]["elements"]]
    got = [e.get("value") for e in T.read_deck(parsed(index.read_bytes()))["notes"]["elements"]]
    check(got == old + [n or None for n in NOTES], f"{got}")
    meta = EDITED[EDITED.index("export const meta"):EDITED.index("export default")]
    check(meta in text and "kind" not in text, "既存のデッキの meta を変えた")
    assets = sorted((index.parent / "assets").iterdir())
    check([p.name for p in assets] == [f"qs-{run_id(out)}-p{i:02d}.png" for i in (1, 2, 3)], f"{assets}")
    for p in assets:
        with Image.open(p) as im:
            check(im.size == (1920, 1080) and im.mode == "RGB", f"{p.name}: {im.size} {im.mode}")
    with Image.open(assets[0]) as im:      # 表紙にもロゴを焼く（右下の角）
        check(any(c[0] > 150 and c[1] < 80 for _, c in im.crop((1500, 950, 1920, 1080)).getcolors(100000)), "ロゴが焼かれていない")
    # 同じ台本をもう一度流すと、毎回新しい名前で足す。ページ番号の指定は、絵にも指示にも効かない
    first = [p.read_bytes() for p in assets]
    rc, out2, err = add(ws, root, "--logo", root / "logo.png")
    check(rc == 0, err)
    again = [(index.parent / "assets" / f"qs-{run_id(out2)}-p{i:02d}.png").read_bytes() for i in (1, 2, 3)]
    check(run_id(out2) != run_id(out) and again == first, "ページ番号が焼かれたか、名前が同じ")
    check([p.read_bytes() for p in assets] == first and len(alts(index.read_text(encoding="utf-8"))) == 6, "前の絵かページが変わった")


def t_new_deck_from_command():
    stub()
    root = env(tmpdir())
    ws = workspace(root)
    rc, out, err = add(ws, root)
    index = ws / "slides" / "demo" / "index.tsx"
    check(rc == 0 and "meta.theme は指定が無いので付けていない" in out, err + out)
    text = index.read_text(encoding="utf-8")
    check('title: "受付の見直し"' in text and CREATED in text and "theme" not in text and alts(text) == ALTS, text)
    check("  kind: 'image',\n" in text, text)
    rc, out, err = add(ws, root, "--open-slide-theme", "paper", deck="other")
    check(rc == 0 and 'theme: "paper"' in (ws / "slides" / "other" / "index.tsx").read_text(encoding="utf-8"), err)


def t_partial_failure():
    stub()
    root = env(tmpdir(), FAIL_PAGES="2")
    ws = workspace(root)
    rc, out, err = add(ws, root)
    index = ws / "slides" / "demo" / "index.tsx"
    check(rc == 1 and "NG: 2枚目" in err and f"--resume {run_id(out)}" in err, err)
    check(alts(index.read_text(encoding="utf-8")) == [ALTS[0], ALTS[2]] and refs_exist(index), "描けたページだけになっていない")
    os.environ.pop("FAIL_PAGES")
    clear_records(root)
    rc, _, err = call("--resume", run_id(out))
    check(rc == 0 and painted(root) == [2], f"{err} 描いた: {painted(root)}")
    check(alts(index.read_text(encoding="utf-8")) == [ALTS[0], ALTS[2], ALTS[1]] and refs_exist(index), "末尾に足していない")
    # このデッキはこの実行が作ったので、続きで --open-slide-theme を「使わない」とは言わない
    ws2 = workspace(tmpdir())
    os.environ["FAIL_PAGES"] = "2"
    rc, out3, err = add(ws2, root, "--open-slide-theme", "paper")
    os.environ.pop("FAIL_PAGES")
    os.utime(ws2 / "slides" / "demo" / "index.tsx", (time.time() - 60,) * 2)
    rc, out4, err = call("--resume", run_id(out3))
    check(rc == 0 and "足した: 2枚目" in out4 and "使わない" not in out4, out4 + err)
    rc, out2, _ = call("--resume", run_id(out))
    check(rc == 0 and "追記済み" in out2 and len(alts(index.read_text(encoding="utf-8"))) == 3, out2)


def t_all_failed_makes_nothing():
    stub()
    root = env(tmpdir(), FAIL_PAGES="1,2,3")
    ws = workspace(root)
    rc, _, err = add(ws, root)
    check(rc == 1 and all(f"NG: {i}枚目" in err for i in (1, 2, 3)) and not (ws / "slides").exists(), err)
    os.environ.pop("FAIL_PAGES")
    ws2 = workspace(tmpdir(), deck=INIT)
    os.environ["FAIL_PAGES"] = "1,2,3"
    rc, _, _ = add(ws2, root)
    check(rc == 1 and (ws2 / "slides" / "demo" / "index.tsx").read_bytes() == INIT.encode("utf-8"), "既存のデッキが変わった")


def t_hand_resume():
    stub()
    root = env(tmpdir(), painter="hand")
    ws = workspace(root)
    # 相対の --theme は、台本のフォルダから読む（作業フォルダに同じ名前があっても）。続きでも同じ
    (root / "colors.yaml").write_text('background: "#ffffff"\nink: "#111111"\nprimary: "#0b7a5b"\n', encoding="utf-8")
    elsewhere = tmpdir()
    (elsewhere / "colors.yaml").write_text("broken: true\n", encoding="utf-8")
    os.chdir(elsewhere)
    rc, out, err = add(ws, root, "--theme", "colors.yaml")
    rid = run_id(out)
    index = ws / "slides" / "demo" / "index.tsx"
    check(rc == 1 and not index.exists() and out.count("注文: ") == 3 and f"--resume {rid}" in err, out + err)
    from PIL import Image
    gen = run_dir(root, rid) / "assets" / "gen"
    Image.new("RGB", (1600, 900), "white").save(gen / "p01-image.png")
    Image.new("RGB", (1600, 900), "white").save(gen / "p03-image.png")
    (gen / "p02-image.png").write_bytes(b"not a picture")
    rc, out, err = call("--resume", rid)
    check(rc == 1 and "NG: 2枚目" in err and out.count("注文: ") == 1 and (gen / "p02-image.png").read_bytes() == b"not a picture", out + err)
    check(alts(index.read_text(encoding="utf-8")) == [ALTS[0], ALTS[2]], "置いた分だけになっていない")
    Image.new("RGB", (900, 1600), "white").save(gen / "p02-image.png")
    os.utime(index, (time.time() - 60,) * 2)
    rc, out, err = call("--resume", rid)
    check(rc == 0 and alts(index.read_text(encoding="utf-8")) == [ALTS[0], ALTS[2], ALTS[1]], out + err)


def t_codex_uses_image_slide_config():
    """codex の描き手: 認証と描画は image-slide の設定（timeout・並列・描き手）と IMAGE_SLIDE_CODEX を使う。"""
    stub()
    root = env(tmpdir(), painter="codex")
    ws = workspace(root)
    (root / "config.yaml").write_text("max_parallel: 2\ntimeout: 123\n", encoding="utf-8")
    from slidecore import codex_run as X
    seen, runner, generate = {}, X.Runner, X.generate

    def spy_runner(n, *a, **k):
        seen["parallel"] = n
        return runner(n, *a, **k)

    def spy_generate(*a, **k):
        seen["timeout"] = k["timeout"]
        return generate(*a, **k)

    X.Runner, X.generate = spy_runner, spy_generate
    rc, _, err = add(ws, root)
    X.Runner, X.generate = runner, generate
    check(rc == 0 and seen == {"parallel": 2, "timeout": 123}, f"{seen} {err}")
    check((root / "calls").is_dir() and alts((ws / "slides" / "demo" / "index.tsx").read_text(encoding="utf-8")) == ALTS, err)
    (root / "config.yaml").write_text("painter: hand\n", encoding="utf-8")
    rc, out, _ = add(ws, root, deck="second")
    check(rc == 1 and "注文: " in out, out)
    (root / "config.yaml").unlink()
    os.environ["FAKE_CODEX_MODE"] = "auth"
    rc, out, err = add(ws, root, deck="third")
    check(rc == 4 and not (ws / "slides" / "third").exists() and f"--resume {run_id(out)}" in err, f"{rc} {err}")


def t_write_failure_resumes_with_the_same_picture():
    stub()
    root = env(tmpdir())
    ws = workspace(root, deck=INIT)
    index = ws / "slides" / "demo" / "index.tsx"
    real = O.OS.replace

    def broken(src, dst):
        if pathlib.Path(dst).name == "index.tsx":
            raise PermissionError("置き換えられない")
        real(src, dst)

    O.OS.replace = broken
    rc, out, err = add(ws, root)
    rid = run_id(out)
    check(rc == 1 and "デッキに足せなかった" in err and f"--resume {rid}" in err, err)
    check(index.read_bytes() == INIT.encode("utf-8"), "index.tsx が変わった")
    assets = sorted((index.parent / "assets").iterdir())
    check(len(assets) == 3 and not list(index.parent.glob(".qs-*")), "絵が置けていないか、一時ファイルが残った")
    before = [(p.stat().st_mtime_ns, p.read_bytes()) for p in assets]
    O.OS.replace = real
    clear_records(root)
    rc, _, err = call("--resume", rid)
    check(rc == 0 and painted(root) == [], f"{err} 描き直した: {painted(root)}")
    check([(p.stat().st_mtime_ns, p.read_bytes()) for p in assets] == before, "置いた絵を書き直した")
    check(alts(index.read_text(encoding="utf-8")) == ALTS, "1 回だけ足していない")


def t_stop_after_write_does_not_add_twice():
    stub()
    root = env(tmpdir())
    ws = workspace(root, deck=INIT)
    index = ws / "slides" / "demo" / "index.tsx"
    real, calls = O.save_record, []

    def broken(d, record):
        calls.append(1)
        if len(calls) == 2:
            raise OSError("記録を書けない")
        real(d, record)

    O.save_record = broken
    rc, out, _ = add(ws, root)
    check(rc == 1 and alts(index.read_text(encoding="utf-8")) == ALTS, "書いた後で止まる形になっていない")
    O.save_record = real
    after = index.read_bytes()
    os.utime(index, (time.time() - 60,) * 2)
    rc, out2, err = call("--resume", run_id(out))
    check(rc == 0 and index.read_bytes() == after, err)
    check("足した:" not in out2 and "足していない: 1, 2, 3枚目" in out2, out2)
    check(json.loads((run_dir(root, run_id(out)) / "run.json").read_text(encoding="utf-8"))["added"] == [1, 2, 3], "記録が直らない")


def t_waits_and_rereads():
    stub()
    root = env(tmpdir())
    ws = workspace(root, deck=INIT)
    index = ws / "slides" / "demo" / "index.tsx"
    saved = EDITED.encode("utf-8")
    clock = [time.time()]
    slept = []
    O.NOW = lambda: clock[0]

    def sleep(sec):
        slept.append(sec)
        clock[0] += sec

    O.SLEEP = sleep
    os.utime(index, (clock[0] - 0.5,) * 2)
    real = O.Workspace.parse
    raced = []

    def parse(self, source):
        if source == INIT.encode("utf-8") and slept and not raced:     # 読んだ後・書く前に、画面が保存する
            raced.append(1)
            index.write_bytes(saved)
            os.utime(index, (clock[0] - 0.2,) * 2)
        return real(self, source)

    O.Workspace.parse = parse
    rc, _, err = add(ws, root)
    check(rc == 0 and len(slept) == 2 and 0.9 < slept[0] < 1.2 and 1.2 < slept[1] < 1.5, f"{err} {slept}")
    text = index.read_text(encoding="utf-8")
    check("画面で直した\nノート" in text and "radius: 20" in text and alts(text) == ALTS, "画面の保存が消えた")
    # 書き換わり続けるデッキには、時間を切ってやめる
    O.Workspace.parse = real
    index.write_bytes(INIT.encode("utf-8"))
    O.WRITE_LIMIT = 0.2
    O.SLEEP = lambda sec: os.utime(index, (clock[0],) * 2)
    os.utime(index, (clock[0],) * 2)
    rc, _, err = add(ws, root)
    check(rc == 1 and "書き換わり続けて" in err and index.read_bytes() == INIT.encode("utf-8"), err)


def refused_each(root, cases: list) -> None:
    for ws, deck, why in cases:
        rc, _, err = add(ws, root, deck=deck)
        check(rc == 2 and why in err, f"{why}: rc={rc} {err}")


def t_refuses_symlinks():
    """シンボリックリンクの index.tsx・外を指す assets は、描く前に断る"""
    if os.name == "nt":
        isolated.skip("Windows はリンクを作るのに権限が要る")
    stub()
    root = env(tmpdir())
    linked = workspace(tmpdir(), deck=INIT)
    index = linked / "slides" / "demo" / "index.tsx"
    index.rename(index.with_name("real.tsx"))
    index.symlink_to("real.tsx")
    out = workspace(tmpdir(), deck=INIT)
    (out / "slides" / "demo" / "assets").symlink_to(tmpdir(), target_is_directory=True)
    refused_each(root, [(linked, "demo", "シンボリックリンク"), (out, "demo", "外を指している")])
    check(painted(root) == [], "描いた")


def t_refuses_before_drawing():
    stub()
    root = env(tmpdir())
    cases = []
    bad = workspace(tmpdir(), deck=REJECTS["spread"][0])
    cases.append((bad, "demo", "名前でない要素"))
    cases.append((workspace(tmpdir(), config=CONFIGS_NG["dynamic"]), "demo", "slidesDir"))
    cases.append((workspace(tmpdir(), config="export default { slidesDir: '../out' };\n"), "demo", "外を指している"))
    ws = workspace(tmpdir())
    cases += [(ws, "../x", "ID"), (ws, "a b", "ID"), (tmpdir(), "demo", "作業場所ではない")]
    other = workspace(tmpdir())
    (other / "slides" / "demo").mkdir(parents=True)
    (other / "slides" / "demo" / "index.jsx").write_text("export default [];\n", encoding="utf-8")
    cases.append((other, "demo", "index.tsx でない"))
    refused_each(root, cases)
    check(painted(root) == [] and (bad / "slides" / "demo" / "index.tsx").read_text(encoding="utf-8") == REJECTS["spread"][0], "描いたか、書いた")
    rc, _, err = add(workspace(tmpdir()), root, "--style", "infographic")
    check(rc == 2 and "1 枚にまとめる" in err, err)
    ws = workspace(tmpdir(), config=CONFIGS_OK["custom"][0])
    stub()                       # 実行 ID を振り直す（解析の控えは ID を含むので、上で断った件数に左右されないように）
    rc, out, err = add(ws, root)
    check(rc == 0 and (ws / "talks" / "demo" / "index.tsx").is_file() and "Design パネル" in out, err)


def t_resume_rejects_changed_input():
    stub()
    root = env(tmpdir(), painter="hand")
    ws = workspace(root)
    _, out, _ = add(ws, root)
    rid = run_id(out)
    script(root, title="別の題")
    rc, _, err = call("--resume", rid)
    check(rc == 2 and "変わっている" in err, err)
    for bad in ("../../x", "zzzz", "0" * 12):
        rc, _, err = call("--resume", bad)
        check(rc == 2, f"{bad}: {err}")
    rc, _, err = call("--resume", rid, "--deck", "x")
    check(rc == 2 and "--resume に足せる" in err, err)


def meddle(name: str, data: bytes) -> list:
    """作る直前に、同じ名前の別のファイルを 1 回だけ挟む。"""
    real, done = os.link, []

    def link(src, dst):
        if not done and pathlib.Path(dst).match(name):
            done.append(pathlib.Path(dst))
            pathlib.Path(dst).write_bytes(data)
            os.utime(dst, (time.time() - 60,) * 2)
        real(src, dst)

    os.link = link
    return done


def t_asset_created_by_someone_else():
    stub()
    root = env(tmpdir())
    ws = workspace(root, deck=INIT)
    index = ws / "slides" / "demo" / "index.tsx"
    real = os.link
    done = meddle("*-p01.png", b"someone else")
    rc, _, err = add(ws, root)
    os.link = real
    check(rc == 1 and "別の中身" in err and done and done[0].read_bytes() == b"someone else", f"{rc} {err}")
    check(index.read_bytes() == INIT.encode("utf-8") and not list(done[0].parent.glob(".qs-*")), "デッキが変わったか、一時ファイルが残った")
    # 同じ中身が先にあれば、続きとしてそのまま使う
    stub()
    root = env(tmpdir())
    ws = workspace(root, deck=INIT)
    real = os.link

    def same(src, dst):
        if pathlib.Path(dst).match("*.png"):
            shutil.copyfile(src, dst)
        real(src, dst)

    os.link = same
    rc, _, err = add(ws, root)
    os.link = real
    check(rc == 0 and alts((ws / "slides" / "demo" / "index.tsx").read_text(encoding="utf-8")) == ALTS, err)


def t_new_deck_created_by_someone_else():
    stub()
    root = env(tmpdir())
    ws = workspace(root)
    real = os.link
    done = meddle("index.tsx", INIT.encode("utf-8"))
    rc, out, err = add(ws, root, "--open-slide-theme", "paper")
    os.link = real
    text = (ws / "slides" / "demo" / "index.tsx").read_text(encoding="utf-8")
    check(rc == 0 and done and "2 枚目のノート" in text and alts(text) == ALTS, err)
    check("--open-slide-theme は使わない" in out and "theme:" not in text, out)
    check("created" not in json.loads((run_dir(root, run_id(out)) / "run.json").read_text(encoding="utf-8")), "作った記録が残った")


def t_deck_created_before_resume():
    """デッキを作る前に書き込みが失敗し、続きまでにほかがデッキを作ったら、この実行が作ったとは扱わない。"""
    stub()
    root = env(tmpdir())
    ws = workspace(root)
    index = ws / "slides" / "demo" / "index.tsx"
    def refuse(*a, **k):
        raise OSError("書けない")

    create = O.create
    O.create = lambda path, data: refuse() if path.name == "index.tsx" else create(path, data)
    rc, out, err = add(ws, root, "--open-slide-theme", "paper")
    O.create = create
    check(rc == 1 and not index.exists(), err)
    index.parent.mkdir(parents=True, exist_ok=True)
    index.write_bytes(INIT.encode("utf-8"))
    os.utime(index, (time.time() - 60,) * 2)
    rc, out2, err = call("--resume", run_id(out))
    check(rc == 0 and "--open-slide-theme は使わない" in out2 and alts(index.read_text(encoding="utf-8")) == ALTS, out2 + err)


def t_hard_link_failure_at_the_call():
    """置く所に番号を注入しても、止まり方は rc=1 のままで、理由は番号に合う。"""
    stub()
    real = os.link
    for code, word in ((errno.ENOTSUP, "ハードリンクを使えないので"), (errno.EPERM, "使えないか、権限がないので"),
                       (errno.EDQUOT, "空き容量が足りない"), (errno.EIO, "操作に失敗した"),
                       (errno.EACCES, "権限がない")):
        def link(src, dst, _code=code):
            raise OSError(_code, "injected", str(src), None, str(dst))

        folder = tmpdir()
        os.link = link
        try:
            O.create(folder / "a.png", b"x")
        except O.Stop as e:
            check(e.rc == 1 and word in str(e) and "injected" not in str(e), f"{code}: {e}")
            check(".qs-" not in str(e) and f"元 {folder}、先 {folder}）" not in str(e), f"{code}: {e}")
            if code == errno.EACCES:           # 権限は、元も先も直すのは同じフォルダ。1 回だけ言う
                check(str(e).count(str(folder)) == 1, f"{code}: {e}")
        else:
            check(False, "止まらない")
        finally:
            os.link = real
        check(list(folder.iterdir()) == [], f"{code}: 残った")


def t_parser_launch_failure():
    """解析の node を起こせないときは、PATH を案内する。"""
    real = T.subprocess.run

    def refuse(*a, **k):
        raise PermissionError(errno.EACCES, "Permission denied", "node")

    T.subprocess.run = refuse
    try:
        T.run_parser("node", pathlib.Path("core"), b"x")
    except T.Refused as e:
        check("権限がない: node）。PATH と実行の権限" in str(e) and "denied" not in str(e), str(e))
    else:
        check(False, "失敗していない")
    finally:
        T.subprocess.run = real


def t_without_hard_links():
    """ハードリンクを使えない場所では、画像も index.tsx も作らずに止まる（途中の内容が見える書き方はしない）。"""
    stub()
    root = env(tmpdir())
    real = os.link
    for blocked in ("*.png", "index.tsx"):
        def link(src, dst):
            if pathlib.Path(dst).match(blocked):
                raise PermissionError(1, "ハードリンクは使えない")
            real(src, dst)

        for deck in (None, INIT):
            if deck is not None and blocked == "index.tsx":
                continue                      # 既存の index.tsx は、ハードリンクでなく置き換えで書く
            ws = workspace(tmpdir(), deck=deck)
            os.link = link
            rc, out, err = add(ws, root)
            os.link = real
            folder = ws / "slides" / "demo"
            files = [p for p in folder.rglob("*") if p.is_file()]
            check(rc == 1 and "ハードリンクを使えないか、権限がないので、安全に置けない" in err and f"--resume {run_id(out)}" in err, f"{blocked}: {rc} {err}")
            check(not list(folder.rglob(".qs-*")), f"{blocked}: 一時ファイルが残った {files}")
            if blocked == "index.tsx":        # 先に置いた画像は残る。index.tsx は作らない
                check(not (folder / "index.tsx").exists() and len(files) == 3, f"{files}")
            elif deck is None:
                check(files == [], f"{files}")
            else:
                check(files == [folder / "index.tsx"] and files[0].read_bytes() == INIT.encode("utf-8"), f"{files}")


def t_deck_changes_while_drawing():
    """描いている間にデッキが対応できない形に変わったら、何も置かずに止まる。"""
    stub()
    root = env(tmpdir())
    ws = workspace(root, deck=INIT)
    index = ws / "slides" / "demo" / "index.tsx"
    changed = REJECTS["spread"][0].encode("utf-8")
    real = O.draw

    def draw(*a, **k):
        rc = real(*a, **k)
        index.write_bytes(changed)
        os.utime(index, (time.time() - 60,) * 2)
        return rc

    O.draw = draw
    rc, out, err = add(ws, root)
    O.draw = real
    check(painted(root) == [1, 2, 3], f"描いていない: {tally(root, err)}")
    check(rc == 1 and "名前でない要素" in err and f"--resume {run_id(out)}" in err, f"{rc} {tally(root, err)}")
    check(index.read_bytes() == changed and not (index.parent / "assets").exists(), f"書いたか、画像を置いた: {tally(root, err)}")


def t_drawing_and_writing_both_fail():
    stub()
    root = env(tmpdir(), FAIL_PAGES="2")
    ws = workspace(root, deck=INIT)
    real = O.OS.replace

    def broken(src, dst):
        if pathlib.Path(dst).name == "index.tsx":
            raise PermissionError("置き換えられない")
        real(src, dst)

    O.OS.replace = broken
    rc, out, err = add(ws, root)
    O.OS.replace = real
    check(rc == 1 and "デッキに足せなかった" in err and "NG: 2枚目" in err and f"--resume {run_id(out)}" in err, err)
    check("NG: 1枚目" not in err and (ws / "slides" / "demo" / "index.tsx").read_bytes() == INIT.encode("utf-8"), err)


# --- 1 ページの差し替え ----------------------------------------------------------------

def made(deck: str | None = None) -> tuple[pathlib.Path, pathlib.Path, pathlib.Path]:
    """3 ページを出し終えたデッキ。deck を渡すと、その後ろに足した形。(置き場, 作業場所, index.tsx)。"""
    stub()
    O.NOW = lambda: time.time() + 60          # 直前の保存を待つ所は、t_replace_waits_and_rereads で見る
    root = env(tmpdir())
    ws = workspace(root, deck=deck)
    rc, _, err = add(ws, root)
    check(rc == 0, err)
    clear_records(root)
    return root, ws, ws / "slides" / "demo" / "index.tsx"


def replace(ws, root, page, *more, **script_keys):
    return add(ws, root, "--page", page, *more, **script_keys)


def sources(data: bytes) -> list[str]:
    """デッキの絵の import（書いてある順）。"""
    return re.findall(r"""from ['"](\./assets/[^'"]+)['"]""", data.decode("utf-8"))


def only_swapped(before: bytes, after: bytes, old: str, new: str) -> None:
    check(before.count(old.encode()) == 1 and after == before.replace(old.encode(), new.encode()),
          "画像の指定の 1 か所のほかが変わった")
    check(after.replace(new.encode(), old.encode()) == before, "戻しても元に戻らない")


def asked(root: pathlib.Path) -> list[dict]:
    return records(root)


def snapshot(folder: pathlib.Path) -> dict:
    return {p.name: p.read_bytes() for p in folder.iterdir()}


def runs(root: pathlib.Path) -> list[str]:
    return sorted(p.name for p in (root / "home" / "engines" / "image-slide" / "open-slide-runs").iterdir())


def change_while_drawing(index: pathlib.Path, change) -> tuple:
    real = O.draw

    def draw(*a, **k):
        rc = real(*a, **k)
        change()
        return rc

    O.draw = draw
    return real


def reorder(index: pathlib.Path) -> None:
    """配列の 2 番目を先頭へ（画面の並べ替えと同じ書き換え）。"""
    data = index.read_bytes()
    check(data.count(b"  QuickSlidePage_2,\n") == 1, "並べ替える要素が無い")
    index.write_bytes(data.replace(b"  QuickSlidePage_2,\n", b"").replace(b"export default [\n", b"export default [\n  QuickSlidePage_2,\n"))


def t_replace_changes_only_the_picture():
    variants = {
        "plain": lambda b: b,
        "bom-crlf-emoji": lambda b: T.BOM + "// 🙂 手で直した\n".encode() + b.replace(b"radius: 12", b"radius: 30"),
        "crlf": lambda b: b.replace(b"\n", b"\r\n"),
        "no-final-newline": lambda b: b.rstrip(b"\n"),
        "double-quotes": lambda b: re.sub(rb"from '(\./assets/[^']+)'", rb'from "\1"', b),
        "hand-edited": lambda b: b.replace(b"2 \xe6\x9e\x9a\xe7\x9b\xae\xe3\x81\xae\xe3\x83\x8e\xe3\x83\xbc\xe3\x83\x88", "直した".encode())
                                 .replace(b"  return <img src={quickSlideImage_2}", b"  // \xf0\x9f\x99\x82\n  return <img src={quickSlideImage_2}")
                                 .replace("待ち時間は半分にできる".encode(), "手で直した alt".encode()),
    }
    for name, change in variants.items():
        root, ws, index = made(INIT)
        before = change(index.read_bytes())
        index.write_bytes(before)
        assets = snapshot(index.parent / "assets")
        old = sources(before)[1]
        os.environ["SHADE"] = "200"
        rc, out, err = replace(ws, root, 4, "--script-page", 2)
        check(rc == 0, f"{name}: {err}")
        new = f"./assets/qs-{run_id(out)}-p02.png"
        only_swapped(before, index.read_bytes(), old, new)
        after = snapshot(index.parent / "assets")
        check(set(after) == set(assets) - {old[9:]} | {new[9:]} and all(after[k] == v for k, v in assets.items() if k != old[9:]),
              f"{name}: 前の絵が残ったか、ほかの絵が変わった")
        check(after[new[9:]] != assets[old[9:]] and painted(root) == [2], f"{name}: 描き直していない {painted(root)}")
        check("4 ページ目" in out and "台本の 2 枚目" in out and "alt とノートは変えていない" in out and "再読み込み" in out, out)
        check(not any(w in out + err for w in ("追記済み", "デッキに足", "末尾に入る", "足した:", "警告: 今の画像")), out + err)


def t_replace_note():
    root, ws, index = made()
    first = sources(index.read_bytes())[1]
    first_picture = (index.parent / first).read_bytes()
    raw = run_dir(root, runs(root)[0]) / "assets" / "gen" / "p02-image.png"
    seen = raw.read_bytes()
    for i, (shade, note) in enumerate((("90", "人を右に寄せて"), ("160", "もっと明るく")), 1):
        before, old = index.read_bytes(), sources(index.read_bytes())[1]
        os.environ["SHADE"] = shade
        rc, out, err = replace(ws, root, 2, "--note", note)
        check(rc == 0, f"{i} 回目: {err}")
        only_swapped(before, index.read_bytes(), old, f"./assets/qs-{run_id(out)}-p02.png")
        got = asked(root)[-1]
        base = run_dir(root, run_id(out)) / "base.png"
        check(len(asked(root)) == i and got["refs"] == [str(base)] and base.read_bytes() == seen, f"土台が渡っていない: {got['refs']}")
        check(note in got["text"] and "添付の参照画像1は、いまのこのページの絵" in got["text"], got["text"][-400:])
        seen = (run_dir(root, run_id(out)) / "assets" / "gen" / "p02-image.png").read_bytes()
    check(seen != raw.read_bytes() and not (index.parent / first).exists(), "前の絵が残った")
    before, old = index.read_bytes(), sources(index.read_bytes())[1]
    rc, out, err = replace(ws, root, 2, "--note", "まるで違う感じに", "--remake")
    got = asked(root)[-1]
    check(rc == 0 and got["refs"] == [] and "まるで違う感じに" in got["text"] and "土台" not in got["text"], f"{err} {got['refs']}")
    only_swapped(before, index.read_bytes(), old, f"./assets/qs-{run_id(out)}-p02.png")
    # 今の絵が、仕上げた絵と違えば（手で差し替えた絵）、土台が無いので描かない
    (index.parent / sources(index.read_bytes())[1]).write_bytes(first_picture + b"x")
    before, count, made_runs = index.read_bytes(), len(asked(root)), runs(root)
    rc, _, err = replace(ws, root, 2, "--note", "明るく")
    check(rc == 2 and "--remake --note" in err and len(asked(root)) == count and index.read_bytes() == before and runs(root) == made_runs, err)
    # この口の名前でない画像も、同じ。note 無しなら、台本から新しく描いて差し替えられる
    renamed = index.parent / "assets" / "mine.png"
    renamed.write_bytes(first_picture)
    index.write_bytes(before.replace(sources(before)[1].encode(), b"./assets/mine.png"))
    rc, _, err = replace(ws, root, 2, "--note", "明るく")
    check(rc == 2 and "--remake --note" in err, err)
    rc, _, err = replace(ws, root, 2)
    check(rc == 0 and asked(root)[-1]["refs"] == [] and renamed.is_file(), err)


def t_replace_other_script_page():
    root, ws, index = made()
    before, old = index.read_bytes(), sources(index.read_bytes())[0]
    rc, out, err = replace(ws, root, 1, "--script-page", 3)
    check(rc == 0 and painted(root) == [3], err)
    check("デッキの 1 ページ目（今の alt「朝の受付を、ひとつに」）を、台本の 3 枚目（見出し「来月から試す」）" in out, out)
    check("警告: 今の画像は台本の 1 枚目" in err and "--script-page" in err, err)
    only_swapped(before, index.read_bytes(), old, f"./assets/qs-{run_id(out)}-p03.png")
    check(alts(index.read_text(encoding="utf-8")) == ALTS, "alt が変わった")


def t_replace_logo_without_a_plain_corner():
    root, ws, index = made()
    from PIL import Image
    Image.new("RGBA", (200, 40), (200, 0, 0, 255)).save(root / "logo.png")
    os.environ["BUSY"] = "1"
    rc, _, err = replace(ws, root, 1, "--logo", root / "logo.png")      # 表紙（帯を頼まないページは、角が無ければ置かない）
    check(rc == 0 and "1枚目: ロゴを置ける角に1色の地が無い" in err and "ロゴは置かない" in err, err)


def t_replace_refuses_before_drawing():
    root, ws, index = made()
    good = index.read_bytes()
    made_runs, assets = runs(root), snapshot(index.parent / "assets")

    def refused(why: str, *args, deck: bytes = good, at: str = "demo"):
        index.write_bytes(deck)
        rc, _, err = add(ws, root, *args, deck=at)
        check(rc == 2 and why in err, f"{why} {args}: rc={rc} {err}")
        check(index.read_bytes() == deck and painted(root) == [] and runs(root) == made_runs, f"{why}: 描いたか、書いた")

    for why, args in (("1 から", ("--page", "0")), ("1 から", ("--page", "-1")), ("1 から", ("--page", "1", "--script-page", "0")),
                      ("--note が空", ("--page", "1", "--note", "")), ("--note が空", ("--page", "1", "--note", "  ")),
                      ("--remake は --note", ("--page", "1", "--remake")), ("--page と一緒", ("--script-page", "1")),
                      ("--page と一緒", ("--note", "")), ("--page と一緒", ("--remake",)),
                      ("--open-slide-theme", ("--page", "1", "--open-slide-theme", "paper")), ("4 ページ目は無い", ("--page", "4", "--script-page", "1")),
                      ("台本の 4 枚目は無い", ("--page", "1", "--script-page", "4")), ("台本の 9 枚目は無い", ("--page", "9"))):
        refused(why, *args)
    refused("差し替えるデッキが無い", "--page", "1", at="nothing")

    def swap(old: bytes, new: bytes) -> bytes:
        check(good.count(old) >= 1, f"見本に無い: {old}")
        return good.replace(old, new, 1)

    body = b"  return <img src={quickSlideImage_1}"
    shape = "この口が作る形の画像のページではない"
    for why, old, new in (
            (shape, body, b"  console.log(1);\n" + body),
            (shape, b"objectFit: 'contain' }} />", b"objectFit: 'cover' }} />"),
            (shape, b"objectFit: 'contain' }} />", b"objectFit: 'contain' }} className=\"x\" />"),
            (shape, b"function QuickSlidePage_1() {", b"function QuickSlidePage_1(props) {"),
            (shape, body, b"  return <div src={quickSlideImage_1}"),
            ("ほかの所からも", b"export default [", b"const again = quickSlideImage_1;\nexport default ["),
            ("ほかの所からも", b"export default [", b"const Again = () => <QuickSlidePage_1 />;\nexport default ["),
            ("1 つに決まらない", b"  QuickSlidePage_2,\n", b"  QuickSlidePage_1,\n"),
            ("別の import も", b"\nfunction QuickSlidePage_1", b"import other from './assets/./" + sources(good)[0][9:].encode()
             + b"';\n\nfunction QuickSlidePage_1"),
            ("直下の PNG ではない", sources(good)[0].encode(), b"./assets/sub/a.png"),
            ("通常のファイルではない", sources(good)[0].encode(), b"./assets/gone.png")):
        refused(why, "--page", "1", deck=swap(old, new))
    refused(shape, "--page", "1", deck=INIT.encode("utf-8"))              # 手で書いたページ
    check(snapshot(index.parent / "assets") == assets, "assets が変わった")


def t_replace_refuses_a_linked_picture():
    """差し替え: 画像がシンボリックリンクなら、描く前に断る"""
    if os.name == "nt":
        isolated.skip("Windows はリンクを作るのに権限が要る")
    root, ws, index = made()
    good = index.read_bytes()
    old = sources(good)[0]
    (index.parent / "assets" / "linked.png").symlink_to(old[9:])
    made_runs, assets = runs(root), snapshot(index.parent / "assets")
    deck = good.replace(old.encode(), b"./assets/linked.png", 1)
    index.write_bytes(deck)
    rc, _, err = add(ws, root, "--page", "1", deck="demo")
    check(rc == 2 and "通常のファイルではない" in err, f"rc={rc} {err}")
    check(index.read_bytes() == deck and painted(root) == [] and runs(root) == made_runs and snapshot(index.parent / "assets") == assets,
          "描いたか、書いた")


def t_replace_follows_the_component():
    root, ws, index = made()
    old = sources(index.read_bytes())[0]
    real = change_while_drawing(index, lambda: reorder(index))
    rc, out, err = replace(ws, root, 1)
    O.draw = real
    text = index.read_text(encoding="utf-8")
    check(rc == 0 and "デッキの 2 ページ目の画像" in out, out + err)
    check(sources(index.read_bytes())[0] == f"./assets/qs-{run_id(out)}-p01.png" and old not in text
          and sources(index.read_bytes())[1].endswith("-p02.png"), text)
    # 描く間に、対象が消える・増える・画像や import が変わると、書かない
    for name, change in (
            ("消した", lambda b: b.replace(b"  QuickSlidePage_1,\n", b"  QuickSlidePage_2,\n")),
            ("増やした", lambda b: b.replace(b"  QuickSlidePage_1,\n", b"  QuickSlidePage_1,\n" * 2)),
            ("別の画像", lambda b: b.replace(sources(b)[0].encode(), sources(b)[1].encode())),
            ("改名", lambda b: b.replace(b"quickSlideImage_1", b"renamed")),
            ("中身", None)):
        root, ws, index = made()
        picture = index.parent / sources(index.read_bytes())[0]
        changed = []

        def act(change=change):
            if change:
                index.write_bytes(change(index.read_bytes()))
            else:
                picture.write_bytes(picture.read_bytes() + b"x")
            changed.append(index.read_bytes())

        assets = sorted((index.parent / "assets").iterdir())
        real = change_while_drawing(index, act)
        rc, out, err = replace(ws, root, 1)
        O.draw = real
        check(painted(root) == [1] and rc == 1 and "差し替えられなかった" in err and f"--resume {run_id(out)}" in err, f"{name}: {rc} {err}")
        check(index.read_bytes() == changed[0] and sorted((index.parent / "assets").iterdir()) == assets, f"{name}: 書いた")
        rc, _, err = call("--resume", run_id(out))             # 続きでも、描く前に同じ理由で止まる
        check(rc == 1 and painted(root) == [1] and index.read_bytes() == changed[0], f"{name}: {err}")


def t_replace_resume():
    # 絵を待つ間の並べ替え（hand）
    root, ws, index = made()
    os.environ["SLIDE_PAINTER"] = "hand"
    before = index.read_bytes()
    rc, out, err = replace(ws, root, 1, "--note", "人を右に")
    rid = run_id(out)
    check(rc == 1 and "注文: " in out and "絵がまだ置かれていない" in err and "index.tsx は変えていない" in err and index.read_bytes() == before, out + err)
    for bad in (("--page", "0"), ("--script-page", "0"), ("--note", ""), ("--remake",)):
        rc, _, err = call("--resume", rid, *bad)
        check(rc == 2 and "--resume に足せる" in err, f"{bad}: {err}")
    reorder(index)
    moved = index.read_bytes()
    from PIL import Image
    Image.new("RGB", (1600, 900), "white").save(run_dir(root, rid) / "assets" / "gen" / "p01-image.png")
    rc, out, err = call("--resume", rid)
    check(rc == 0 and "デッキの 2 ページ目の画像" in out, out + err)
    only_swapped(moved, index.read_bytes(), sources(before)[0], f"./assets/qs-{rid}-p01.png")
    order = next((run_dir(root, rid)).rglob("p01-image.md")).read_text(encoding="utf-8")
    check("人を右に" in order and "base.png" in order, order)
    after = index.read_bytes()
    rc, out, err = call("--resume", rid)
    check(rc == 0 and "終わっている" in out and index.read_bytes() == after, out + err)
    # 描けなかった
    root, ws, index = made()
    before = index.read_bytes()
    os.environ["FAIL_PAGES"] = "2"
    rc, out, err = replace(ws, root, 2)
    os.environ.pop("FAIL_PAGES")
    check(rc == 1 and "index.tsx は変えていない" in err and "末尾" not in err and index.read_bytes() == before, err)
    check((index.parent / sources(before)[1]).is_file(), "描けなかったのに、前の絵を消した")
    rc, _, err = call("--resume", run_id(out))
    check(rc == 0 and index.read_bytes() != before, err)
    # 置き換えに失敗した（絵だけが残る）
    root, ws, index = made()
    before, real = index.read_bytes(), O.OS.replace

    def broken(src, dst):
        if pathlib.Path(dst).name == "index.tsx":
            raise PermissionError("置き換えられない")
        real(src, dst)

    O.OS.replace = broken
    rc, out, err = replace(ws, root, 2)
    O.OS.replace = real
    new = index.parent / "assets" / f"qs-{run_id(out)}-p02.png"
    check(rc == 1 and index.read_bytes() == before and new.is_file() and not list(index.parent.glob(".qs-*")), err)
    check((index.parent / sources(before)[1]).is_file(), "置き換えに失敗したのに、前の絵を消した")
    clear_records(root)
    rc, _, err = call("--resume", run_id(out))
    check(rc == 0 and painted(root) == [], err)
    only_swapped(before, index.read_bytes(), sources(before)[1], f"./assets/{new.name}")
    # 書いた直後に止まった
    root, ws, index = made()
    real, calls = O.save_record, []

    def stop(d, record):
        calls.append(1)
        if len(calls) == 2:
            raise OSError("記録を書けない")
        real(d, record)

    O.save_record = stop
    old = index.parent / sources(index.read_bytes())[1]
    rc, out, err = replace(ws, root, 2)
    O.save_record = real
    after, rid = index.read_bytes(), run_id(out)
    check(rc == 1 and f"qs-{rid}-p02.png".encode() in after and old.is_file(), err)
    clear_records(root)
    rc, out, err = call("--resume", rid)
    check(rc == 0 and index.read_bytes() == after and painted(root) == [], err)
    check(json.loads((run_dir(root, rid) / "run.json").read_text(encoding="utf-8"))["replace"]["done"] is True, "記録が直らない")
    # 新しい絵を別の部品が指しているだけでは、済んだことにしない
    root, ws, index = made()
    before = index.read_bytes()
    os.environ["FAIL_PAGES"] = "2"
    _, out, _ = replace(ws, root, 2)
    os.environ.pop("FAIL_PAGES")
    other = (before.replace(sources(before)[0].encode(), f"./assets/qs-{run_id(out)}-p02.png".encode())
             .replace(b"  QuickSlidePage_2,\n", b"  QuickSlidePage_3,\n"))
    index.write_bytes(other)
    rc, _, err = call("--resume", run_id(out))
    check(rc == 1 and "1 つに決まらない" in err and index.read_bytes() == other, f"{rc} {err}")


def t_replace_removes_the_old_picture():
    """差し替え: 前の絵は、どこからも参照されていないときだけ消す。"""
    def run(prepare=None) -> tuple:
        root, ws, index = made()
        old = index.parent / sources(index.read_bytes())[1]
        if prepare:
            prepare(ws, index, old)
        rc, out, err = replace(ws, root, 2)
        check(rc == 0, err)
        return old, out, err

    def put_text(path: pathlib.Path, text: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    old, out, _ = run()
    check(not old.exists() and "前の絵は消した。控え: " in out and "final" in out, out)
    # 名前が出てこない所（node_modules・.git・直下の dist）は数えない
    old, out, _ = run(lambda ws, index, old: [put_text(ws / d / "a.js", old.name + " import.meta.glob")
                                              for d in ("node_modules", ".git", "dist")])
    check(not old.exists(), out)
    for name, prepare in (
            ("別デッキ", lambda ws, i, old: put_text(ws / "slides" / "other" / "index.tsx", f"import x from '../demo/assets/{old.name}';")),
            ("同じデッキの別のファイル", lambda ws, i, old: put_text(i.parent / "parts.tsx", f"import x from './assets/{old.name}';")),
            ("文書", lambda ws, i, old: put_text(ws / "memo.md", old.name)),
            ("直下でない dist", lambda ws, i, old: put_text(ws / "slides" / "dist" / "index.tsx", old.name)),
            ("glob", lambda ws, i, old: put_text(i.parent / "parts.ts", "const all = import.meta.glob('./assets/*.png');")),
            ("組み立てる import", lambda ws, i, old: put_text(i.parent / "parts.ts", "const x = (n) => import(`./assets/${n}.png`);"))):
        old, out, _ = run(prepare)
        check(old.is_file() and "前の絵は assets/ に残る" in out, f"{name}: {out}")
    if os.name != "nt":                      # Windows はリンクを作るのに権限が要る
        def linked(target):
            def prepare(ws, index, old):
                (ws / ".claude" / "skills").mkdir(parents=True)
                to = target(ws)
                to.mkdir(parents=True, exist_ok=True)
                (ws / ".claude" / "skills" / "a").symlink_to(to, target_is_directory=True)
            return prepare
        old, out, _ = run(linked(lambda ws: ws / ".agents" / "skills" / "a"))     # open-slide が作る形
        check(not old.exists(), out)
        old, out, _ = run(linked(lambda ws: ws.parent / "outside"))
        check(old.is_file(), "作業場所の外へのリンクがあるのに消した")
    # 読めない参照元がある
    real = pathlib.Path.read_bytes

    def unreadable(path):
        if path.name == "locked.md":
            raise PermissionError("読めない")
        return real(path)

    pathlib.Path.read_bytes = unreadable
    try:
        old, out, err = run(lambda ws, i, old: put_text(ws / "locked.md", "x"))
    finally:
        pathlib.Path.read_bytes = real
    check(old.is_file() and "警告: 前の絵は残す" in err, out + err)
    # 利用者の名前の絵
    def rename(ws, index, old):
        (old.parent / "mine.png").write_bytes(old.read_bytes())
        index.write_bytes(index.read_bytes().replace(old.name.encode(), b"mine.png"))

    old, out, _ = run(rename)
    check((old.parent / "mine.png").is_file() and old.is_file(), out)


def t_remove_old_keeps_what_it_cannot_prove():
    """前の絵の掃除: 中身が違う・リンク・新しい絵と同じ名前は残し、消すのに失敗したら警告だけ。"""
    root, ws_dir, index = made()
    ws = O.Workspace(str(ws_dir), "demo")
    source = sources(index.read_bytes())[1]
    name = source[9:]
    path = ws.assets / name
    data = path.read_bytes()
    rep = {"source": source, "sha256": O.sha(data)}
    index.write_bytes(index.read_bytes().replace(name.encode(), b"gone.png"))
    path.write_bytes(data + b"x")
    check(not O.remove_old(ws, rep, "new.png") and path.is_file(), "中身が変わった絵を消した")
    final = O.PL.open_slide_run(O.MADE.fullmatch(name).group(1)) / "final" / "p02.png"
    path.write_bytes(data)
    saved = final.read_bytes()
    final.write_bytes(saved + b"x")
    check(not O.remove_old(ws, rep, "new.png") and path.is_file(), "仕上げた絵と違うのに消した")
    final.unlink()
    check(not O.remove_old(ws, rep, "new.png") and path.is_file(), "控えが無いのに消した")
    final.write_bytes(saved)
    check(not O.remove_old(ws, rep, name) and path.is_file(), "新しい絵と同じ名前を消した")
    if os.name != "nt":
        real_file = ws.assets / "real.png"
        path.rename(real_file)
        path.symlink_to(real_file.name)
        with contextlib.redirect_stderr(io.StringIO()):
            check(not O.remove_old(ws, rep, "new.png") and path.is_symlink() and real_file.is_file(), "リンクを消した")
        path.unlink()
        real_file.rename(path)
    real = O.OS.unlink

    def refuse(p):
        raise PermissionError("消せない")

    O.OS.unlink, err = refuse, io.StringIO()
    try:
        with contextlib.redirect_stderr(err):
            check(not O.remove_old(ws, rep, "new.png") and path.is_file(), "消したことになった")
    finally:
        O.OS.unlink = real
    check("警告: 前の絵は残す" in err.getvalue(), err.getvalue())
    check(O.remove_old(ws, rep, "new.png") == final and not path.exists() and final.read_bytes() == data, "条件がそろっても消えない・控えが違う")
    # 消すのに失敗しても、差し替えは成功のまま
    root, ws_dir, index = made()
    old = index.parent / sources(index.read_bytes())[1]
    O.OS.unlink = lambda p: refuse(p) if pathlib.Path(p).name == old.name else real(p)
    try:
        rc, out, err = replace(ws_dir, root, 2)
    finally:
        O.OS.unlink = real
    check(rc == 0 and old.is_file() and "警告: 前の絵は残す" in err and "前の絵は assets/ に残る" in out, out + err)


def t_old_picture_references():
    """前の絵の参照の探し方: 文字コード・エスケープ・組み立て・別名のリンクは残す。書き切った別の絵と説明の文章は数えない。"""
    name = "qs-0123456789ab-p02.png"

    def case(files: dict, links=()) -> bool:
        root = tmpdir() / "ws"
        old = root / "slides" / "demo" / "assets" / name
        old.parent.mkdir(parents=True)
        old.write_bytes(b"picture")
        for rel, content in files.items():
            to = root / rel
            to.parent.mkdir(parents=True, exist_ok=True)
            to.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))
        for link, target in links:
            (root / link).parent.mkdir(parents=True, exist_ok=True)
            (root / link).symlink_to(root / target, target_is_directory=(root / target).is_dir())
        return O.mentioned(root, old)

    check(not case({}), "何も無いのに参照がある")
    stem, rest = name[:8], name[8:]
    for label, source in (
            ("足し算", "const u = new URL('./assets/' + filename, import.meta.url);"),
            ("名前の途中で切った連結", f"const u = './assets/{stem}' + rest;"),
            ("拡張子の途中で切った連結", f"const u = './assets/{name[:-2]}' + 'ng';"),
            ("ディレクトリまで", 'const d = "./assets/";'),
            ("テンプレート", "const u = `./assets/${n}`;"),
            ("assets より前の ${", "const u = `${base}/assets/x.png`;"),
            ("説明のあとの ${", "const u = `assets/, ${n}`;"),
            ("日本語の名前の途中", "const u = './assets/図' + n;"),
            ("x のエスケープ", f"import a from './assets/\\x71{name[1:]}';"),
            ("u のエスケープ", f"import a from './assets/\\u0071{name[1:]}';"),
            ("波括弧のエスケープ", f"import a from './assets/\\u{{71}}{name[1:]}';"),
            ("エスケープした assets", "const u = './\\x61ssets/' + n;")):
        check(case({"slides/demo/parts.ts": source}), f"{label}: 消すことになる（{stem}{rest}）")
    for codec in ("utf-16-le", "utf-16-be", "utf-16"):
        check(case({"memo.txt": f"{name} を使う".encode(codec)}), f"{codec}: 見落とした")
    for label, source in (
            ("書き切った別の絵", "import a from './assets/other.png';\nconst u = './assets/b.svg?url';"),
            ("説明の文章", '<Card lead="Drop files. Everything lands in slides/<id>/assets/, ready to import." />'),
            ("空白が続く文章", "const t = 'assets/ に置く';"),
            ("範囲の外のエスケープ", "const t = '\\u{FFFFFFFF} \\u{D800} \\uD800';")):
        check(not case({"slides/demo/parts.tsx": source}), f"{label}: 残すことになる")
    if os.name == "nt":
        return                                  # Windows はリンクを作るのに権限が要る
    asset = f"slides/demo/assets/{name}"
    check(case({}, [("alias.png", asset)]), "別名のリンクを見落とした")
    check(case({}, [("a.png", asset), ("z/b.png", "a.png")]), "リンクのリンクを見落とした")
    ref = f"import a from './{name}';"
    # 別のリンクの下を指すディレクトリのリンク。実体が作業場所の中なら読み、外なら残す
    check(case({"real/sub/ref.ts": ref}, [("a", "real"), ("b", "a/sub")]), "リンクの下の実体の参照を見落とした")
    check(not case({"real/sub/other.ts": "const x = 1;"}, [("a", "real"), ("b", "a/sub")]), "中を指すリンクだけで残した")
    outside = tmpdir()
    (outside / "sub").mkdir()
    (outside / "sub" / "ref.ts").write_text(ref, encoding="utf-8")
    check(case({"real/keep.txt": ""}, [("real/out", outside), ("b", "real/out/sub")]), "外へ抜けるリンクを見落とした")
    check(case({"node_modules/p/ref.ts": ref}, [("a", "node_modules/p"), ("b", "a")]), "node_modules を指すリンクを見落とした")


def t_replace_waits_and_rereads():
    root, ws, index = made()
    before = index.read_bytes()
    saved = before.replace(b"radius: 12", b"radius: 20").replace("ご提案です。".encode(), "画面で直した".encode())
    check(saved != before, "画面の保存を作れていない")
    clock, slept, raced = [time.time()], [], []
    O.NOW = lambda: clock[0]

    def sleep(sec):
        slept.append(sec)
        clock[0] += sec

    O.SLEEP = sleep
    os.utime(index, (clock[0] - 0.5,) * 2)
    real = O.Workspace.parse

    def parse(self, source):
        if source == before and slept and not raced:          # 読んだ後・書く前に、画面が保存する
            raced.append(1)
            index.write_bytes(saved)
            os.utime(index, (clock[0] - 0.2,) * 2)
        return real(self, source)

    O.Workspace.parse = parse
    rc, out, err = replace(ws, root, 2)
    O.Workspace.parse = real
    check(rc == 0 and len(slept) == 2 and 0.9 < slept[0] < 1.2 and 1.2 < slept[1] < 1.5, f"{err} {slept}")
    only_swapped(saved, index.read_bytes(), sources(saved)[1], f"./assets/qs-{run_id(out)}-p02.png")
    O.WRITE_LIMIT = 0.2
    O.SLEEP = lambda sec: os.utime(index, (clock[0],) * 2)
    os.utime(index, (clock[0],) * 2)
    after = index.read_bytes()
    rc, _, err = replace(ws, root, 2)
    check(rc == 1 and "書き換わり続けて" in err and index.read_bytes() == after, err)


# --- 呼び出し元を守る（足すだけで、変えない）---------------------------------------------

OPTIONS = {
    "check": "--script --theme --logo --logo-white --logo-position --watermark --ref --style --style-note --image-look --layout --prompts",
    "auth": "--quick",
    "deck": "--script --theme --logo --logo-white --logo-position --watermark --ref --style --style-note --image-look --layout --out --parallel "
            "--retries --redo --keep --format",
    "revise": "--script --theme --logo --logo-white --logo-position --watermark --ref --style --style-note --image-look --layout --out --page "
              "--remake --note --attach --retries --format",
    "convert": "--script --theme --layout --style --image-look --logo --logo-white --logo-position",
}
SLIDE_COMMANDS = ("new", "check", "build", "fill", "revise", "edit", "undo", "layers", "images")
# 台本の型 → (前からある使えるキー, 下の帯を出すか, 要るキー)。型とキーは足せる
TYPES = {
    "cover": ("image label layout meta motif subtitle text_side title tone", False, "title"),
    "agenda": ("footnote headline highlight items kicker source sub", True, "items"),
    "section": ("image label layout motif number subtitle text_side title tone", False, "title"),
    "statement": ("body footnote headline kicker source", True, "headline"),
    "big-number": ("footnote headline kicker label note side source sub unit value", True, "headline value"),
    "cards": ("footnote headline items kicker layout source sub takeaway takeaway_icon", True, "headline items"),
    "flow": ("footnote headline items kicker source sub takeaway takeaway_icon", True, "headline items"),
    "compare": ("accent arrow footnote headline kicker left right source sub takeaway takeaway_icon", True, "headline left right"),
    "bar-chart": ("bars callout footnote headline kicker max note source sub takeaway takeaway_icon unit", True, "headline bars"),
    "table": ("align columns dim_rows footnote headline highlight kicker legend rows source sub summary takeaway takeaway_icon widths", True, "headline columns rows"),
    "photo": ("body caption headline hide_text image kicker layout split", False, "headline"),
    "quote": ("by footnote image kicker layout position quote source", True, "quote"),
    "bullets": ("footnote headline image items kicker side source split sub takeaway takeaway_icon", True, "headline items"),
    "timeline": ("current footnote headline items kicker source sub takeaway takeaway_icon", True, "headline items"),
    "closing": ("contact footnote headline image items kicker source sub", True, "headline"),
    "summary": ("footnote headline kicker label layout points source sub takeaway takeaway_icon", True, "headline points"),
    "kpi": ("footnote headline image items kicker source sub takeaway takeaway_icon", True, "headline items"),
    "line-chart": ("callout footnote headline kicker labels max min note series source sub takeaway takeaway_icon unit value_labels", True, "headline labels series"),
    "team": ("footnote headline kicker members source sub", True, "headline members"),
    "matrix": ("callout focus footnote headline items kicker quadrants source sub takeaway takeaway_icon x y", True, "headline x y items"),
    "gallery": ("footnote headline items kicker layout source sub", True, "headline items"),
    "figure": ("caption footnote headline image kicker source sub", True, "headline image"),
    "annotate": ("fit footnote headline image items kicker source sub", True, "headline image items"),
    "equation": ("footnote headline items kicker result source sub takeaway takeaway_icon", True, "headline items result"),
    "hub": ("center footnote headline items kicker source sub takeaway takeaway_icon", True, "headline center items"),
    "pairs": ("bad_label footnote good_label headline items kicker source sub takeaway takeaway_icon", True, "headline items"),
    "notice": ("footnote headline items kicker label_style source sub", True, "headline items"),
    "deflist": ("footnote headline items kicker source sub takeaway takeaway_icon", True, "headline items"),
    "steps": ("current footnote headline items kicker layout source sub takeaway takeaway_icon", True, "headline items"),
    "layers": ("footnote headline kicker links rows source sub takeaway takeaway_icon", True, "headline rows"),
    "free": ("body footnote headline kicker source sub takeaway takeaway_icon", True, "headline body"),
}


def t_default_workspace():
    """--workspace を省くと、足すのも差し替えも既定の作業場所。無ければ rc=4、指定と --resume は今までどおり"""
    stub()
    O.NOW = lambda: time.time() + 60          # 直前の保存を待つ所は、ここでは見ない
    root = tmpdir()
    env(root)

    def default_call(*more):
        return call("--deck", "demo", "--script", script(root), "--retries", "0", *more)

    for more in ((), ("--page", "1")):
        rc, _, err = default_call(*more)
        check(rc == 4 and "quick_slide_setup.py --setup --open-slide" in err, f"{more}: {rc} {err}")
        check(not (root / "home" / "open-slide").exists() and not painted(root), "作った・描いた")
    rc, _, err = call("--script", script(root))
    check(rc == 2 and "--deck・--script が要る" in err, f"{rc} {err}")
    for more in ((), ("--page", "1")):
        rc, _, err = call("--workspace", "", "--deck", "demo", "--script", script(root), *more)
        check(rc == 2, f"空の --workspace: {rc} {err}")
    for more in (("--note", "明るく"), ("--page", "0")):     # 引数の誤りは、作業場所より先
        rc, _, err = default_call(*more)
        check(rc == 2, f"{more}: {rc} {err}")

    ws = workspace(root, deck=INIT)
    default = root / "home" / "open-slide" / "workspace"
    default.parent.mkdir(parents=True)
    ws.rename(default)
    rc, out, err = default_call()
    index = default / "slides" / "demo" / "index.tsx"
    check(rc == 0 and len(list((index.parent / "assets").glob("qs-*.png"))) == 3, out + err)
    check("Download（日本語の画面では「ダウンロード」）" in out, out)

    other = root / "other"
    shutil.copytree(default, other)
    before = index.read_bytes()
    old = sources(before)[1]
    O.secrets.token_hex = lambda n: "000000000002"          # 保存した解析結果と同じ名前にする
    os.environ["SHADE"] = "200"
    page = ("--page", "4", "--script-page", "2")
    rc, out, err = replace(other, root, *page[1:])          # 指定した場所だけが変わる
    check(rc == 0 and index.read_bytes() == before, f"既定の場所が変わった: {err}")
    only_swapped(before, (other / "slides" / "demo" / "index.tsx").read_bytes(), old, "./assets/qs-000000000002-p02.png")
    shutil.rmtree(run_dir(root, "000000000002"))
    assets = snapshot(index.parent / "assets")
    rc, out, err = default_call(*page)                       # 省けば、既定の場所の 1 ページを差し替える
    check(rc == 0, err)
    only_swapped(before, index.read_bytes(), old, "./assets/qs-000000000002-p02.png")
    after = snapshot(index.parent / "assets")
    check(set(after) == set(assets) - {old[9:]} | {"qs-000000000002-p02.png"} and all(after[k] == v for k, v in assets.items() if k != old[9:]),
          "前の絵が残ったか、ほかの絵が変わった")


def t_existing_entries():
    def help_of(entry, *args):
        r = subprocess.run([sys.executable, str(entry), *args, "--help"], capture_output=True, text=True, encoding="utf-8",
                           env={**os.environ, "COLUMNS": "200", "PYTHONIOENCODING": "utf-8"})
        check(r.returncode == 0, f"{args}: {r.stderr}")
        return r.stdout

    for cmd, want in OPTIONS.items():
        # 前の口は --script があるときだけ（無ければ、資料のフォルダの口になる）
        old = ["--script", "x"] if cmd in ("check", "revise") else []
        text = help_of(SKILL / "scripts" / "image_slide.py", cmd, *old)
        have = set(re.findall(r"--[a-z][a-z-]*", text))
        check(set(want.split()) <= have, f"{cmd} の引数が消えた: {set(want.split()) - have}")
    text = help_of(SKILL.parent / "quick-slide" / "scripts" / "slide.py")
    check(all(re.search(rf"\b{c}\b", text) for c in SLIDE_COMMANDS), f"slide.py の入口が消えた: {text}")
    for name, (keys, chrome, required) in TYPES.items():
        check(name in S.TYPES, f"型 {name} が消えた")
        have, got_chrome, got_required = S.TYPES[name]
        check(set(keys.split()) <= have and got_chrome is chrome and list(got_required) == required.split(), f"TYPES の {name} が変わった")
    # ラボレポート・月報・週報が呼ぶ形（台本・ロゴ・テーマ・出力先・形式）で、前の口がそのまま動く
    root = tmpdir()
    env(root, painter="codex")
    from PIL import Image
    Image.new("RGBA", (200, 40), (0, 0, 0, 255)).save(root / "logo.png")
    p = script(root)
    entry = SKILL / "scripts" / "image_slide.py"
    for args in (["check", "--script", p], ["deck", "--script", p, "--theme", "warm", "--logo", root / "logo.png", "--out", root / "out", "--format", "pdf,pptx"],
                 ["revise", "--script", p, "--theme", "warm", "--logo", root / "logo.png", "--out", root / "out", "--page", "2", "--note", "明るく"],
                 ["convert", root / "conv", "--script", p], ["auth", "--quick"]):
        r = subprocess.run([sys.executable, str(entry), *map(str, args)], capture_output=True, text=True, encoding="utf-8")
        check(r.returncode == 0, f"{args[0]}: {r.stderr}")
        if args[0] in ("deck", "revise"):      # 呼ぶ側が読む出力の形
            lines = r.stdout.splitlines()
            check(re.fullmatch(r"slides=3 generated=\d+ cached=\d+ plates=\d+ elapsed=[\d.]+s", lines[0])
                  and all(any(x.startswith(k) for x in lines) for k in ("pdf: ", "png: ", "inspect: "))
                  and pathlib.Path(lines[-1]) == root / "out" / "deck.pptx", f"{args[0]}: {r.stdout}")
    check((root / "out" / "deck.pdf").is_file() and (root / "out" / "deck.pptx").is_file() and (root / "conv" / "deck.json").is_file(), "出力が無い")


def t_e2e_workspace():
    """Quick Slide の命令そのもので、作る → 2 回開く → デッキを足す → 止める"""
    if os.environ.get("QUICK_SLIDE_OPEN_SLIDE_E2E") != "1":
        isolated.skip("QUICK_SLIDE_OPEN_SLIDE_E2E=1 で、本物の open-slide を使って通す")
    import socket
    base = tmpdir()
    root = base / "空白 と.点"
    home, cache = root / "user-home", base / "npm-cache"
    home.mkdir(parents=True)
    env(root)
    os.environ["QUICK_SLIDE_HOME"] = str(root / ".quick-slide")
    quiet = {**os.environ, "HOME": str(home), "USERPROFILE": str(home), "npm_config_cache": str(cache)}
    slide = SKILL.parent / "quick-slide" / "scripts" / "slide.py"

    def run(*args):
        began = time.monotonic()
        r = subprocess.run([sys.executable, str(slide), "open-slide", *args], env=quiet, capture_output=True, encoding="utf-8",
                           stdin=subprocess.DEVNULL, timeout=1000)     # 出力をパイプで受けても命令が戻る
        print(f"open-slide {' '.join(args)}: rc={r.returncode} {time.monotonic() - began:.1f}秒\n{r.stdout}{r.stderr}")
        return r

    class Other(http.server.BaseHTTPRequestHandler):     # 指定のポートに居る、無関係のサーバ
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"other")

        def log_message(self, *a):
            pass

    def doctor() -> str:
        setup = SKILL.parent / "quick-slide" / "scripts" / "quick_slide_setup.py"
        r = subprocess.run([sys.executable, str(setup), "--doctor"], env=quiet, capture_output=True, encoding="utf-8",
                           stdin=subprocess.DEVNULL, timeout=120)
        item = next(c for c in json.loads(r.stdout.splitlines()[-1])["checks"] if c["id"] == "open_slide")
        print("doctor:", item["detail"])
        return item["detail"]

    other = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Other)
    threading.Thread(target=other.serve_forever, daemon=True).start()
    port = other.server_address[1]
    ws = root / ".quick-slide" / "open-slide" / "workspace"
    stopped = False
    try:
        check(doctor() == "未作成", "導入前の doctor")
        first = run("--port", str(port), "--no-open")
        check(first.returncode == 0, first.stderr)
        check(doctor().startswith("ok"), "導入後の doctor")
        server = ws / "node_modules" / ".open-slide" / "server.json"
        info = json.loads(server.read_text(encoding="utf-8"))
        url = re.search(r"http://localhost:\d+/$", first.stdout.strip()).group(0)
        core = json.loads((ws / "node_modules/@open-slide/core/package.json").read_text(encoding="utf-8"))
        check(core["version"] == "2.6.0", core["version"])
        config = (ws / "open-slide.config.ts").read_text(encoding="utf-8")
        check("locale: ja" in config and "agent" not in config, config)
        check((ws / "slides").is_dir() and not [p for p in (ws / "slides").iterdir() if p.is_dir()], "見本のデッキが残っている")
        check(not list(ws.parent.glob("creating-*")), "導入の一時のフォルダが残っている")
        with urllib.request.urlopen(url, timeout=30) as r:
            check(r.status == 200, "命令の後にサーバが動いていない")
        check(info["port"] != port and f":{info['port']}/" in url, f"ほかのサーバが居るポートを使った: {url}")
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=10) as r:
            check(r.read() == b"other", "無関係のサーバが止まった")
        second = run("--port", str(port), "--no-open")
        check(second.returncode == 0 and second.stdout.strip() == first.stdout.strip().splitlines()[-1], second.stdout + second.stderr)
        check(json.loads(server.read_text(encoding="utf-8"))["pid"] == info["pid"], "二重に起こした")
        os.environ["QUICK_SLIDE_HOME"] = str(root / ".quick-slide")
        rc, out, err = call("--deck", "from-default", "--script", script(root), "--retries", "0")
        check(rc == 0 and (ws / "slides" / "from-default" / "index.tsx").is_file(), out + err)
        done = run("--stop")
        stopped = done.returncode == 0
        check(stopped and "停止しました" in done.stdout, done.stderr)
        with socket.socket() as s:
            s.settimeout(2)
            check(s.connect_ex(("127.0.0.1", info["port"])) != 0, "ポートが閉じていない")
    finally:
        if not stopped:
            run("--stop")
        other.shutdown()
        other.server_close()


def t_calls_are_announced_and_capped():
    """描く前に呼び出しの上限を言う。実際の回数はそれを超えない。"""
    def announced(n, r):
        return f"描く {n} 枚は、失敗すると 1 枚につき最大 {r} 回描き直す（描き手の呼び出しは最大 {n * (1 + r)} 回）"

    stub()
    for retries, per_page in ((0, 1), (1, 2), (2, 3), (-1, 1)):
        root = env(tmpdir())
        ws = workspace(root)
        os.environ["FAIL_PAGES"] = "1,2,3"
        rc, out, err = call("--workspace", ws, "--deck", "demo", "--script", script(root), "--retries", str(retries))
        count = len(set(painted(root)))
        check(count > 0 and announced(count, max(0, retries)) in err, f"{retries}: {tally(root, err)}")
        check(len(painted(root)) == count * per_page, f"{retries}: {tally(root, err)}")
    root = env(tmpdir())
    ws = workspace(root)
    rc, out, err = add(ws, root)
    count = len(painted(root))
    check(rc == 0 and announced(count, 0) in err, tally(root, err))
    rc, out, err = call("--resume", run_id(out))
    check(len(painted(root)) == count, f"追記済みの続きは描かない: {tally(root, err)}")
    rc, out, err = add(ws, root, "--page", "1")
    check(rc == 0 and announced(1, 0) in err and len(painted(root)) == count + 1, tally(root, err))
    root = env(tmpdir(), "hand")
    rc, out, err = add(workspace(root), root)
    check("呼び出し 0 回" in err and not painted(root), tally(root, err))


# 本物の入口をそのまま走らせる。解析だけは、ほかの試験と同じ保存した結果に差し替える（node_modules が要らないように）
UNWRITABLE = """
import runpy, sys
sys.path.insert(0, sys.argv[1])
import test_open_slide as t
t.stub()
t.O.secrets.token_hex = lambda n: "00000000000a"
sys.argv = sys.argv[2:]
runpy.run_path(sys.argv[0], run_name="__main__")
"""


def t_unwritable_place_is_said_in_japanese():
    """書けない場所では、日本語の 1 行で止まる（OS の英語も traceback も出さない）。"""
    if os.name == "nt" or os.geteuid() == 0:
        isolated.skip("権限を外せない（Windows・管理者）")   # 外し方が違う・管理者は権限を無視する
    stub()
    for name in ("workspace", "slides", "deck"):
        root = env(tmpdir())
        ws = workspace(root)
        if name == "slides":
            (ws / "slides").mkdir()
        if name == "deck":
            rc, out, err = add(ws, root)
            check(rc == 0, err)
        target = {"workspace": ws, "slides": ws / "slides", "deck": ws / "slides" / "demo"}[name]
        source = script(root)
        mode = target.stat().st_mode
        try:
            target.chmod(0o555)
            r = subprocess.run([sys.executable, "-B", "-c", UNWRITABLE, str(HERE), str(ENTRY), "open-slide", "--workspace", str(ws),
                                "--deck", "demo", "--script", str(source), "--retries", "0"],
                               capture_output=True, encoding="utf-8", env={**os.environ, "IMAGE_SLIDE_CONFIG": ""}, timeout=300)   # 子が読む試験の確かめは外の設定を断る。config.yaml は作っていないので同じ動き
        finally:
            target.chmod(mode)
        said = r.stdout + r.stderr
        check(r.returncode != 0, f"{name}: {said}")
        for english in ("Errno", "Permission denied", "Traceback", "Operation not permitted"):
            check(english not in said, f"{name}: {said}")
        ng = [line for line in r.stderr.splitlines() if line.startswith("NG:")]
        where = str(target.resolve())
        check(len(ng) == 1 and "権限がない" in ng[0] and (f": {where}）" in ng[0] or f": {where}{os.sep}" in ng[0]) and "権限を直して" in ng[0],
              f"{name}: {said}")


def t_os_errors_in_japanese():
    from slidecore.oserrors import describe
    folder = tmpdir()
    path = str(folder / ".a.tmp")
    for code, word in ((errno.EACCES, "権限がない"), (errno.EPERM, "権限がない"), (errno.ENOSPC, "空き容量"),
                       (errno.ENOENT, "無い"), (errno.EIO, "操作に失敗した")):
        line = describe(OSError(code, os.strerror(code), path), "書けなかった")
        check(word in line and os.strerror(code) not in line and "Errno" not in line and "\n" not in line, line)
        check(f": {folder}）" in line and ".a.tmp" not in line, line)
    line = describe(PermissionError(errno.EACCES, "Permission denied", str(folder / "none" / "deeper")), "書けなかった")
    check(f": {folder}）" in line, line)
    line = describe(OSError("cannot identify image file 'x'"), "ロゴが読めない", "x.png", unknown="画像として読めない")
    check(line.startswith("ロゴが読めない（画像として読めない: x.png）") and "identify" not in line, line)
    line = describe(shutil.Error([("a", "b", "[Errno 13] Permission denied: 'a'")]), "写せない")
    check("Errno" not in line and "denied" not in line and "元 a、先 b）" in line, line)


def t_skill_text():
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    at = text.index("## open-slide")
    part = text[at:text.index("\n## ", at + 5)]
    for word in ("open-slide --workspace", "--resume", "talk", "alt", "notes", "再読み込み", "Download", "PDF", "Chrome", "Safari", "zip", "並べ替え", "--page", "--script-page", "--note", "--remake",
                 "ロゴを置ける角に1色の地が無い", "左下の角は 1 色で空ける"):
        check(word in part, f"SKILL.md の節に {word} が無い")
    entry = (SKILL.parent / "quick-slide" / "SKILL.md").read_text(encoding="utf-8")
    check("open-slide に出す" in entry and "image_slide.py open-slide" in entry, "入口の SKILL.md に無い")


# --- 本物の open-slide で通す（環境変数で有効にする）----------------------------------------

def api(base: str, path: str, body: dict) -> None:
    r = urllib.request.Request(base + path, data=json.dumps(body).encode("utf-8"), method="PUT",
                               headers={"content-type": "application/json", "origin": base})
    try:
        got = json.loads(urllib.request.urlopen(r, timeout=20).read())
    except urllib.error.HTTPError as e:
        raise AssertionError(f"{path}: {e.code} {e.read()[:300]}")
    check(got.get("ok"), f"{path}: {got}")


@contextlib.contextmanager
def dev_server(ws: pathlib.Path, home: pathlib.Path):
    """自分で起こした dev だけを、終わりに止める。"""
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    p = O.OS.popen_group([shutil.which("node"), "node_modules/@open-slide/core/bin.js", "dev", "--port", str(port), "--no-skills-check"],
                         cwd=ws, env={**os.environ, "HOME": str(home), "USERPROFILE": str(home)}, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
    base = f"http://localhost:{port}"
    try:
        for _ in range(200):
            try:
                urllib.request.urlopen(base, timeout=2)
                break
            except OSError:
                time.sleep(0.3)
        yield base
    finally:
        O.OS.kill_group(p)
        O.OS.end_group(p)


def t_e2e():
    if os.environ.get("QUICK_SLIDE_OPEN_SLIDE_E2E") != "1":
        isolated.skip("QUICK_SLIDE_OPEN_SLIDE_E2E=1 で、本物の open-slide を使って通す")
    root = tmpdir()
    home, cache = root / "user-home", root / "npm-cache"
    home.mkdir()
    quiet = {**os.environ, "HOME": str(home), "USERPROFILE": str(home), "npm_config_cache": str(cache)}

    def sh(cmd, cwd):
        r = subprocess.run([shutil.which(cmd[0]), *cmd[1:]], cwd=cwd, env=quiet, capture_output=True, text=True, timeout=600,
                           encoding="utf-8", stdin=subprocess.DEVNULL)
        check(r.returncode == 0, f"{cmd}: {r.stdout[-1500:]} {r.stderr[-1500:]}")
        return r.stdout

    sh(["npx", "--yes", "@open-slide/cli", "init", "workspace", "--no-install", "--no-git"], root)
    ws = root / "workspace"
    # Quick Slide の導入と同じく、同梱の open-slide を配布ファイルにして入れる（docs/adr/0066）
    sh(["npm", "pack", "--ignore-scripts", "--pack-destination", str(ws), str(SKILL.parents[1] / "open-slide")], ws)
    sh(["npm", "install", "--no-audit", "--no-fund", "--save-exact", "./open-slide-core-2.6.0.tgz"], ws)
    core = ws / "node_modules" / "@open-slide" / "core" / "package.json"
    deps = json.loads(core.read_text(encoding="utf-8"))["dependencies"]
    check("@babel/parser" in deps, "@babel/parser が core の直接の依存でない")
    node = shutil.which("node")
    for key, saved in fixtures().items():
        source = saved["source"].encode("utf-8")
        check(hashlib.sha256(source).hexdigest() == key, "fixtures の鍵が合わない")
        try:
            got = {"ast": REAL_PARSER(node, core, source)}
        except T.Refused as e:
            got = {"refused": str(e)}
        check(got == {k: v for k, v in saved.items() if k != "source"}, "保存した解析結果が本物と違う:\n" + saved["source"][:500])
    print(f"保存した解析結果 {len(fixtures())} 件が本物と一致")
    for name, (text, why) in REJECTS.items():
        try:
            T.read_deck(REAL_PARSER(node, core, text.encode("utf-8")))
        except T.Refused as e:
            check(why in str(e), f"{name}: {e}")
        else:
            check(False, f"{name}: 受け付けた")

    env(root)
    deck = "getting-started"
    index = ws / "slides" / deck / "index.tsx"
    original = index.read_bytes()

    def count():
        d = T.read_deck(REAL_PARSER(node, core, index.read_bytes()))
        return len(d["pages"]["elements"]), [e.get("value") for e in d["notes"]["elements"]]

    n, notes = count()
    rc, _, err = add(ws, root, deck=deck)
    check(rc == 0 and count() == (n + 3, notes + [x or None for x in NOTES]) and refs_exist(index), err)
    print(f"init 直後の {n} 枚に 3 枚を足した")
    index.write_bytes(original)
    order = [1, 0, *range(2, n)]
    with dev_server(ws, home) as base:
        api(base, "/__notes", {"slideId": deck, "index": 1, "text": "画面で直した\nノート 🙂"})
        api(base, f"/__design?slideId={deck}", {"patch": {"radius": 20}})
        api(base, f"/__slides/{deck}/reorder", {"order": order})
    edited = count()
    time.sleep(2)
    rc, _, err = add(ws, root, deck=deck)
    check(rc == 0 and count() == (n + 3, edited[1] + [x or None for x in NOTES]), err)
    with dev_server(ws, home) as base:
        api(base, "/__notes", {"slideId": deck, "index": n + 1, "text": "足したページに画面で書いた"})
        api(base, f"/__slides/{deck}/reorder", {"order": [n + 1, *range(n + 1), n + 2]})
    check(count()[1][0] == "足したページに画面で書いた", "足したページのノートと並べ替えが効かない")
    time.sleep(2)
    rc, _, err = add(ws, root, deck=deck)
    check(rc == 0 and count()[0] == n + 6, err)
    print("画面の API で直した後のデッキに足し、足したページのノートと並べ替えが効いた")
    rc, _, err = add(ws, root, deck="brand-new", page_numbers=True)
    check(rc == 0, err)
    with dev_server(ws, home) as base:
        api(base, "/__notes", {"slideId": "brand-new", "index": 1, "text": "新しいデッキに書いた"})
    sh(["node", "node_modules/@open-slide/core/bin.js", "build"], ws)
    built = list((ws / "dist" / "assets").glob("qs-*.png"))
    check(len(built) >= 3, f"build に絵が入っていない: {len(built)}")     # 同じ中身の絵は、build が 1 つにまとめる
    print(f"新しいデッキを作り、build が通った（中身の違う絵 {len(built)} 枚）")
    new_index = ws / "slides" / "brand-new" / "index.tsx"
    with dev_server(ws, home) as base:
        api(base, f"/__slides/brand-new/reorder", {"order": [2, 0, 1]})
    for more in ((), ("--note", "明るく")):
        before = new_index.read_bytes()
        os.environ["SHADE"] = str(120 + 60 * len(more))
        time.sleep(2)
        rc, out, err = add(ws, root, "--page", "1", "--script-page", "3", *more, deck="brand-new")
        check(rc == 0, err)
        new = f"./assets/qs-{run_id(out)}-p03.png"
        old = [s for s in sources(before) if s not in sources(new_index.read_bytes())]
        check(len(old) == 1, f"差し替わった指定が 1 つでない: {old}")
        only_swapped(before, new_index.read_bytes(), old[0], new)
    sh(["node", "node_modules/@open-slide/core/bin.js", "build"], ws)
    print("画面で並べ替えたデッキの 1 ページを 2 回差し替え、build が通った")


if __name__ == "__main__":
    for _out in (sys.stdout, sys.stderr):
        _out.reconfigure(encoding="utf-8")
    sys.exit(isolated.run_case(lambda: globals()[f"t_{sys.argv[1]}"]))
