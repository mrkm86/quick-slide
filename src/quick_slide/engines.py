"""エンジン（`legacy/html-slide`・`skills/image-slide`・`legacy/motion-slide`）の呼び方の正本。モード → スキル・入口・スタイル・引数。

サーバはエンジンの中身を持たない。台本の決まり（`references/deck-format.md` など）は実行時にここから読み、
検査（`check`）と描くこと（`deck`）は子プロセスで呼ぶ。エンジンの終了コードは
0=成功 / 1=一部できなかった / 2=台本・引数の誤り / 4=依存不足・Codex の認証（3 エンジン共通）。

モードごとの違い（受ける引数・出力・画像の枠・書き出せる形・発表の部品）は `Engine` の項目に集める。
**種類（モード）の持ち方は、デッキの作り方を見直したときに変えうる**ので、モードごとの分岐は呼ぶ側に散らさず、
ここと `motion.py`（motion の台本の読み書き）に閉じ込める。
"""

from __future__ import annotations

import hashlib
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from .paths import engine_path

IMAGE_LOOKS = ("photo", "illustration", "handdrawn")
# 描いた回で作る出力（エンジンの `--format`）。画面に出すのは `slides/slide-NN.png`
FORMATS = "pptx,pdf,png,thumbs"
# motion-slide は PPTX・PDF を作らない（出口は HTML 1枚）
MOTION_FORMATS = "png,thumbs"
# 書き出しの部品（PPTX の部品 JSON）をエンジンに書かせる名前（作業フォルダの中。`render/workspace.py` が回へページごとに分けて控える）
PARTS_FILE = "parts.json"

RC_OK = 0
RC_PARTIAL = 1
RC_SCRIPT = 2
RC_DEPENDENCY = 4


@dataclass(frozen=True)
class Engine:
    mode: str
    skill: str
    entry: str
    styles: tuple[str, ...]
    default_style: str
    # 台本係に読ませる決まり（`skills/` からの相対）。写しを持たず、毎回ここから読む
    contract_docs: tuple[str, ...]
    deck_extra: tuple[str, ...] = ()
    takes_style_note: bool = False
    needs_codex_auth: bool = False
    takes_logo_white: bool = False
    # 検査（check）もロゴ・透かしを受けるか（image-slide はロゴの有無で描く指示の帯が変わるので、検査にも渡す）
    check_takes_brand: bool = False
    label: str = ""
    # --- モードごとの違い（既定は html-slide・image-slide と同じ） ---
    formats: str = FORMATS
    # `--style`・`--image-look` を渡すか。motion-slide はスタイルを持たない（テーマとロゴだけ受ける）
    takes_style: bool = True
    takes_logo_position: bool = True
    takes_watermark: bool = True
    # 台本係が画像の枠（image）を書くか・絵だけを直す（revise）があるか
    has_images: bool = True
    can_revise: bool = True
    # 形だけを先に見る検査（`check --quick`。Chrome を使わず速い）があるか
    quick_check: bool = False
    # 書き出せる形（`enums.EXPORT_FORMATS` の名前）
    exports: tuple[str, ...] = ("pptx", "pdf")
    # 台本のページの呼び名（画面・台本係への指示で使う）。motion は「場面」
    page_word: str = "ページ"
    # ブランドにロゴが無いとき「ロゴなし」をはっきり渡すか。motion-slide は渡さないと機体の設定のロゴを既定に使う
    logo_none_when_absent: bool = False
    # 書き出しの部品（PPTX の部品 JSON）を回に残すか。版の違うページを混ぜた書き出しを組むのに使う（html-slide だけ。
    # image-slide は区画の絵を戻せばエンジンがそのまま組むので要らない。docs/adr/0001-version-pins.md）
    keeps_parts: bool = False
    # 区画に置いた絵を、描く指示（鍵）が変わっていても使わせる口（`deck --keep`）があるか。版を切り替えたページの絵を
    # 描き直させない（image-slide だけ。ブランドの色・スタイルを替えた後でも、その版の絵で組む）
    takes_keep: bool = False

    def entry_path(self, skills_dir: Path) -> Path:
        return engine_path(f"{self.skill}/{self.entry}", skills_dir)

    def style_args(self, args: dict[str, Any]) -> list[str]:
        """スタイル・画風・一言・テーマ（ブランドの配色。P4 の回は `args.look.theme`）。"""
        out: list[str] = []
        if self.takes_style:
            out += ["--style", str(args.get("style") or self.default_style)]
            if args.get("image_look"):
                out += ["--image-look", str(args["image_look"])]
        if self.takes_style_note and args.get("style_note"):
            out += ["--style-note", str(args["style_note"])]
        look = args.get("look") or {}
        if look.get("theme"):
            out += ["--theme", str(look["theme"])]
        return out

    def brand_args(self, args: dict[str, Any]) -> list[str]:
        """ロゴ・ロゴの角・白いロゴ（ピッチとプレゼン）・透かし（P4 の回は `args.look`）。フッタとページ番号は台本に入れる。"""
        look = args.get("look") or {}
        out: list[str] = []
        if look.get("logo"):
            out += ["--logo", str(look["logo"])]
            if self.takes_logo_position:
                out += ["--logo-position", str(look.get("logo_position") or "bottom-right")]
            if self.takes_logo_white and look.get("logo_white"):
                out += ["--logo-white", str(look["logo_white"])]
        elif self.logo_none_when_absent:
            out += ["--logo", "none"]
        if self.takes_watermark and look.get("watermark"):
            out += ["--watermark", str(look["watermark"])]
        return out

    def check_command(self, python: str, skills_dir: Path, script: Path, args: dict[str, Any], *,
                      quick: bool = False) -> list[str]:
        """台本の検査。`quick` は形だけ（`quick_check` のエンジンだけ。Chrome を使わない）。"""
        extra = self.brand_args(args) if self.check_takes_brand else []
        cmd = [python, str(self.entry_path(skills_dir)), "check", "--script", str(script), *self.style_args(args),
               *extra]
        if quick and self.quick_check:
            cmd.append("--quick")
        return cmd

    def parts_args(self, out: Path) -> list[str]:
        return ["--parts", str(out / PARTS_FILE)] if self.keeps_parts else []

    def deck_command(self, python: str, skills_dir: Path, script: Path, out: Path, args: dict[str, Any], *,
                     keep: list[int] | None = None) -> list[str]:
        """描く。`keep` は、区画に置いた絵を鍵が合わなくても使わせるページ（何枚目か。`takes_keep` のエンジンだけ）。"""
        cmd = [python, str(self.entry_path(skills_dir)), "deck", "--script", str(script), "--out", str(out),
               *self.style_args(args), *self.brand_args(args), "--format", self.formats, *self.deck_extra,
               *self.parts_args(out)]
        if keep and self.takes_keep:
            cmd += ["--keep", ",".join(str(n) for n in sorted(keep))]
        return cmd

    def assemble_command(self, python: str, skills_dir: Path, manifest: Path, out: Path) -> list[str] | None:
        """ページごとの部品を並べて PPTX・PDF を書く（`keeps_parts` のエンジンだけ）。"""
        if not self.keeps_parts:
            return None
        return [python, str(self.entry_path(skills_dir)), "assemble", "--manifest", str(manifest), "--out", str(out)]

    def revise_command(self, python: str, skills_dir: Path, script: Path, out: Path, args: dict[str, Any], *,
                       page: int, note: str, remake: bool = False, slot: str | None = None,
                       attach: list[Path] | None = None) -> list[str]:
        """絵だけを直す（`revise`）。deck と同じ引数に、直すページと指示を足す。両エンジンとも、直したら
        PPTX・PDF・ページの画像・サムネイルまで組み直す（image-slide は `finish`、html-slide は `cmd_deck` を呼ぶ）。

        - image-slide: そのページの絵（キャッシュの区画の `slide-NN.png`）だけを描く。既定は微修正（今の絵を土台に）
        - html-slide: そのページの生成の枠 1 つ（`--slot`。枠が 1 つなら省ける）だけを描く
        直す前の絵は、どちらもキャッシュの区画の `history/` に残る（戻すのは Quick Slide の版スタックがする）。
        """
        cmd = [python, str(self.entry_path(skills_dir)), "revise", "--script", str(script), "--out", str(out),
               *self.style_args(args), *self.brand_args(args), "--format", self.formats, *self.deck_extra,
               *self.parts_args(out), "--page", str(page), "--note", note]
        if slot and self.mode == "presentation":
            cmd += ["--slot", slot]
        if remake:
            cmd.append("--remake")
        for p in attach or []:
            cmd += ["--attach", str(p)]
        return cmd

    def auth_command(self, python: str, skills_dir: Path) -> list[str] | None:
        """描く前の確かめ（仕事ごとに 1 回）。ピッチは全ページを Codex で描くので `auth` で ChatGPT のログインを見る。
        プレゼンは画像の枠があるときだけ Codex を使い、要るかどうかはエンジンが決める（`deck` の rc=4 で分かる）。"""
        if not self.needs_codex_auth:
            return None
        return [python, str(self.entry_path(skills_dir)), "auth"]


ENGINES: dict[str, Engine] = {
    # プレゼン: 文字も図形も PowerPoint の部品。LibreOffice での照合（--no-odp で飛ばす）は描く回には要らない
    "presentation": Engine(
        mode="presentation", skill="html-slide", entry="scripts/html_slide.py",
        styles=("standard", "visual"), default_style="standard",
        # 挿絵（画像の枠の image.svg）の書き方は挿絵のスキルの手引き（サーバが PNG にしてから渡す。docs/adr/0011）
        contract_docs=("html-slide/references/deck-format.md", "illust/references/authoring.md"),
        deck_extra=("--no-odp",), keeps_parts=True, takes_logo_white=True, label="プレゼン（編集できて動く PPTX）"),
    # ピッチ: 同じ台本を 1 枚ずつ画像生成で丸ごと描く
    "pitch": Engine(
        mode="pitch", skill="image-slide", entry="scripts/image_slide.py",
        styles=("visual", "standard", "infographic"), default_style="visual",
        contract_docs=("html-slide/references/deck-format.md", "image-slide/references/intake.md"),
        takes_style_note=True, needs_codex_auth=True, takes_logo_white=True, check_takes_brand=True, takes_keep=True,
        label="ピッチ（1 枚ずつ画像生成で描く）"),
    # モーション: クリックで拍が進む Web プレゼン（HTML 1枚）。場面ごとの台本（JSON）を組み、全部の拍を Chrome で検査する。
    # 画像の枠・Codex は使わない。テーマとロゴだけ受ける（スタイル・透かし・ロゴの角は無い）
    "motion": Engine(
        mode="motion", skill="motion-slide", entry="scripts/motion_slide.py", logo_none_when_absent=True,
        styles=("standard",), default_style="standard",
        contract_docs=("motion-slide/references/deck-format.md", "motion-slide/references/authoring.md"),
        formats=MOTION_FORMATS, takes_style=False, takes_logo_position=False, takes_watermark=False,
        has_images=False, can_revise=False, quick_check=True, exports=("html",), page_word="場面",
        label="モーション（クリックで拍が進む Web プレゼン・HTML 1枚）"),
}


def engine_for(mode: str) -> Engine:
    return ENGINES[mode]


# エンジンの印に入れないもの（試験・設計の記録・見本は描く結果に関わらない）
_MARKER_SKIP = {"tests", "docs", "examples", "__pycache__"}


def engine_marker(skills_dir: Path, engine: Engine) -> dict[str, Any]:
    """どのエンジンで描いたかの印（再現の記録）。スキルのフォルダと共通の芯（`core/slidecore`）の中身（試験・文書・見本を除く）の sha256 と、
    取れればリポジトリの HEAD と手を入れた跡（dirty）。配った先に .git が無ければ HEAD は None。"""
    base = engine_path(engine.skill, skills_dir)
    h = hashlib.sha256()
    files = 0
    core = skills_dir.parent / "core" / "slidecore"
    for root, path in [(base, p) for p in sorted(base.rglob("*"))] + [(core.parent, p) for p in sorted(core.rglob("*"))]:
        rel = path.relative_to(root)
        if any(part in _MARKER_SKIP or part.startswith(".") for part in rel.parts) or not path.is_file():
            continue
        if path.suffix in (".pyc", ".pyo"):
            continue
        h.update(rel.as_posix().encode("utf-8") + b"\0")
        h.update(path.read_bytes() + b"\0")
        files += 1
    head = dirty = None
    try:
        r = subprocess.run(["git", "-C", str(base), "rev-parse", "HEAD"], capture_output=True, text=True, timeout=5, encoding="utf-8")
        if r.returncode == 0:
            head = r.stdout.strip()
            d = subprocess.run(["git", "-C", str(base), "status", "--porcelain", "--", "."], capture_output=True,
                               text=True, timeout=5, encoding="utf-8")
            dirty = bool(d.stdout.strip()) if d.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        pass
    return {"skill": engine.skill, "sha256": h.hexdigest(), "files": files, "git_head": head, "git_dirty": dirty}
