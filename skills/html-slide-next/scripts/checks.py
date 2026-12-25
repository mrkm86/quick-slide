"""検査の結果をまとめる（ADR 0003）。測るのは measure.mjs・pixels.mjs。ここは、資料全体を見ないと分からない警告を足し、書き出す。

段階は error（rc=2）／warn（rc は変えない。書き手が決める）／info。
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import oscompat as OS

LEVEL = {"error": "誤り", "warn": "警告", "info": "情報"}
ORDER = {"error": 0, "warn": 1, "info": 2}
# 規則の名前（人が読むもの）。references/checks.md の表と同じ並び
RULES = {
    "stage-overflow": "舞台の外", "safe-margin": "安全な余白の外", "text-clipped": "切れた文字", "box-overflow": "箱からのあふれ",
    "text-overlap": "文字どうしの重なり", "figure-overlap": "文字と図の重なり", "part-overlap": "文字と絵の部品の重なり", "hidden-text": "見えない文字", "small-text": "小さい字",
    "low-contrast": "コントラスト不足", "missing-asset": "読めない画像", "missing-font": "読めない字体", "external-ref": "外への参照",
    "script": "スクリプト", "page-root": "ページの外側", "page-file": "ページのファイル", "deck": "deck.json", "slot": "絵の枠の書き方",
    "off-taste-color": "テイストに無い色", "off-taste-font": "テイストに無い字体", "off-taste-size": "テイストに無い字の大きさ",
    "same-boxes": "同じ箱の横並び", "nested-boxes": "箱の中の箱", "icon-cards": "アイコンの箱のくり返し", "side-line-box": "片側だけの色の線",
    "numbering": "順番の無い番号", "emoji": "絵文字", "too-much-text": "文字が多い", "title-not-claim": "主張になっていない見出し",
    "same-layout": "同じ組み方の連続", "media": "動画・音声", "empty-slot": "まだ描いていない絵", "part-cropped": "舞台の端で切れた部品", "characters": "キャラ", "talk-steps": "語りの段の数",
    "css-dropped": "使わない CSS", "image-size": "粗い画像", "logo": "ロゴ", "brand": "ブランドの色", "font-fallback": "代わりの字体", "font-embed": "字体の埋め込み",
}
TOPIC = re.compile(r"(について|とは|概要|背景|目次|まとめ|はじめに|課題|現状|目的|結果|結論|提案|効果|計画|スケジュール|体制|今後)$")
FREE_ROLES = {"cover", "section", "quote", "closing", "agenda"}


def claims(title: str) -> bool:
    """見出しが主張の文になっているか（機械で分かる範囲。迷うものは主張とみなす）。"""
    t = re.sub(r"[\s。．.!！?？」』）)]+$", "", re.sub(r"\s+", "", title))
    if not t:
        return True
    if TOPIC.search(t) and not re.search(r"[はがをもに]", t[:-2]):
        return False
    if re.search(r"[ぁ-ん]$", t):            # 言い切り・動詞で終わる
        return True
    return bool(re.search(r"[はがをもへにで]", t))   # 体言で終わっても、助詞があれば文とみなす


def collect(deck, result: dict, notes: list[str], brand_notes: list[str] = ()) -> dict:
    pages = []
    for p, r in zip(deck.pages, result["pages"]):
        fs = list(p.findings)
        if not p.broken:
            fs += r["findings"]
            for kind, rule, what, fix in (("color", "off-taste-color", "色", "役割の変数（--ink・--key・--sub など）を使う。薄くするなら color-mix(in srgb, var(--key) 20%, var(--bg))"),
                                          ("font", "off-taste-font", "字体", "var(--font-head)・var(--font-body)・var(--font-num) を使う"),
                                          ("size", "off-taste-size", "字の大きさ", "字の段（--t-head・--t-lead・--t-body など）を使う")):
                ls = [x for x in r["literals"] if x["kind"] == kind]
                if ls:
                    fs.append({"level": "warn", "rule": rule, "target": ls[0]["where"], "detail": f"テイストの変数から来ていない{what}が {len(ls)} か所: " + " ／ ".join(x["text"] for x in ls[:3]), "fix": fix})
            screens = len(r.get("steps", [])) + 1
            if p.staged and p.talks and len(p.talks) != screens:
                fs.append({"level": "warn", "rule": "talk-steps", "target": "talk", "detail": f"語りが {len(p.talks)} 段ぶんあるのに、画面は {screens} 段（最初の画面＋data-step の {screens - 1} 段）", "fix": "talk の配列を段の数にそろえるか、1 つの文にまとめる（語らない段は空の文字にする）"})
            exempt = p.no == 1 or r.get("role") in FREE_ROLES or r.get("title_ok")
            if p.title and not exempt and not claims(p.title):
                fs.append({"level": "warn", "rule": "title-not-claim", "target": p.title, "detail": f"見出し「{p.title}」が主張の文になっていない", "fix": "「何がどうだ」と言い切る 1 文にする（章扉などなら section に data-role=\"section\"）"})
        pages.append({"no": p.no, "id": p.id, "title": p.title, "findings": fs, "chars": r.get("chars"), "cells": r.get("cells")})
    # 同じ組み方が 3 枚続く
    def like(a, b):
        if not a or not b:
            return 0.0
        both = sum(1 for x, y in zip(a, b) if x or y)
        return sum(1 for x, y in zip(a, b) if (x or y) and x == y) / both if both else 0.0
    for i in range(2, len(pages)):
        if like(pages[i]["cells"], pages[i - 1]["cells"]) >= 0.8 and like(pages[i - 1]["cells"], pages[i - 2]["cells"]) >= 0.8:
            pages[i]["findings"].append({"level": "warn", "rule": "same-layout", "target": "", "detail": "同じ組み方のページが 3 枚続いている", "fix": "中身に合わせて、見せ方（図・数字・絵・文）を変える"})
    doc = [*result["doc"], *({"level": "info", "rule": "brand", "target": "", "detail": n, "fix": ""} for n in brand_notes)]
    for want, used in (result.get("fonts") or {}).items():
        generic = {"serif", "sans-serif", "monospace", "system-ui"}
        if want not in generic and used and not any(want.replace(" ", "").lower() in u.replace(" ", "").lower() for u in used):
            doc.append({"level": "info", "rule": "font-fallback", "target": want, "detail": f"{want} が無いので {used[0]} で描いた", "fix": "同じ見た目にするなら、字体のファイルを設定の fonts に書く"})
    doc += [{"level": "info", "rule": "font-embed", "target": "", "detail": n, "fix": ""} for n in notes]
    for p in pages:
        p.pop("cells")
        p["findings"].sort(key=lambda f: ORDER[f["level"]])
        for f in p["findings"]:
            f.setdefault("target", ""), f.setdefault("fix", ""), f.setdefault("rect", None), f.setdefault("px", None)
    every = doc + [f for p in pages for f in p["findings"]]
    return {"title": deck.title, "errors": sum(f["level"] == "error" for f in every), "warnings": sum(f["level"] == "warn" for f in every),
            "doc": doc, "pages": pages, "chrome": result.get("chrome")}


def line(f: dict) -> str:
    t = f" {f['target']}:" if f.get("target") else ""
    return f"[{f['rule']}] {RULES.get(f['rule'], f['rule'])}:{t} {f['detail']}" + (f" → {f['fix']}" if f.get("fix") else "")


def say(rep: dict, out) -> None:
    for f in rep["doc"]:
        print(f"{'NG' if f['level'] == 'error' else LEVEL[f['level']]}: 全体: {line(f)}", file=out)
    for p in rep["pages"]:
        for f in p["findings"]:
            if f["level"] != "info":
                print(f"{'NG' if f['level'] == 'error' else '警告'}: {p['no']}枚目({p['id']}): {line(f)}", file=out)


def markdown(rep: dict, outputs: dict | None = None) -> str:
    L = [f"# 検査の結果 — {rep['title']}", "", f"誤り {rep['errors']} 件・警告 {rep['warnings']} 件（{len(rep['pages'])} ページ）", ""]
    if outputs:
        L += ["## 出力", ""] + [f"- {k}: {v}" for k, v in outputs.items()] + [""]
    if rep["doc"]:
        L += ["## 全体", ""] + [f"- **{LEVEL[f['level']]}** {line(f)}" for f in rep["doc"]] + [""]
    for p in rep["pages"]:
        L += [f"## {p['no']}枚目 — {p['title'] or '（題なし）'}（{p['id']}）", ""]
        L += [f"- **{LEVEL[f['level']]}** {line(f)}" for f in p["findings"]] or ["- 問題なし"]
        L.append("")
    return "\n".join(L)


def write(rep: dict, out: Path, outputs: dict | None = None) -> None:
    out.mkdir(parents=True, exist_ok=True)
    for name, text in (("inspect.json", json.dumps({**rep, "outputs": outputs or {}}, ensure_ascii=False, indent=1) + "\n"), ("inspect.md", markdown(rep, outputs))):
        tmp = out / (name + ".tmp")
        tmp.write_text(text, encoding="utf-8")
        OS.replace(tmp, out / name)
