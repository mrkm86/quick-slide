"""open-slide のデッキの全ページを、起動中の画面で撮って測る（docs/adr/0065）。標準ライブラリだけで書く。

    slide.py open-slide-check <デッキの id> [--workspace <作業場所>] [--url <画面の URL>] [--out <PNG の置き場>]

測るのは core/web の open-slide-check.mjs（Node と puppeteer-core）。開発サーバは起こさず、止めない。
終了コード: 0=流れた（指摘があっても、測れなくても）/ 2=引数の誤り
"""
from __future__ import annotations

import argparse
import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
from pathlib import Path

from . import browser as B
from . import open_slide_workspace as WS
from . import oscompat as OS
from . import places as PL
from .oserrors import describe, reason

DRIVER = Path(__file__).resolve().parents[1] / "web" / "open-slide-check.mjs"
# 字の下限 22px は、open-slide の同梱スキル（slide-authoring）の字の尺度の、注記の下限。コントラストは 4.5:1（大きい字は 3:1）
# safe は、端に接する・ほぼ接する字だけを拾う幅。下端の定型の足（端から 20px ほど）は拾わない（docs/adr/0065）
LIMITS = {"min_text": 22, "contrast": 4.5, "contrast_large": 3, "large": 36, "large_bold": 28, "safe": 12}
OPEN_TIMEOUT = 20      # 画面を開いて、描けたと分かるまで（秒）
PAGE_TIMEOUT = 90      # 1 ページを撮って測り終わるまで（秒）
SPARE_TIMEOUT = 60     # Chrome の起動・起こし直しの余裕（秒）。PAGE_TIMEOUT と足した間、何も出なければ打ち切る
STOP_TIMEOUT = 10      # node に後始末を頼んで待つ時間（秒）
SHOWN = 5              # 1 ページで同じ種類を並べる件数
NOT_RUNNING = "open-slide の画面が起動していません（`slide.py open-slide` で開いてから、もう一度流してください）"


class Unmeasured(Exception):
    pass


def _one_line(text: object) -> str:
    if isinstance(text, OSError):
        text = describe(text, "処理に失敗した")
    return " ".join(str(text).split())[:300]


def _say(line: str, file=None) -> None:
    """1 行出す。画面の側が絵文字の途中で切った字（片割れ）は、そのまま書くと例外になるので置き換える。"""
    print(line.encode("utf-8", "replace").decode("utf-8"), file=file, flush=True)


def _reason(text: str, deck: str) -> str:
    """測れない理由を出す形にする。デッキが無いときの open-slide の英語の文だけ、日本語にする。"""
    # 画面の側は 160 字で切る（open-slide-check.mjs の oneLine）。長いデッキの名前でも置き換わるように、切った後の形と比べる
    return f"そのデッキがありません（{deck}）" if text.strip() == f"Slide not found: {deck}"[:160] else text


def _given_url(url: str) -> str:
    u = urllib.parse.urlsplit(url)
    u.port  # noqa: B018 - 数でないポートはここで ValueError
    if u.scheme not in ("http", "https") or not u.hostname or u.query or u.fragment:
        raise Unmeasured(f"URL が正しくありません（{url}）")
    return url.rstrip("/")


def _served_url(workspace: Path) -> str:
    """作業場所の server.json が指す画面の URL。いま、この作業場所の画面として答える口だけを使う。"""
    found = WS.identify_server(workspace.resolve())
    if found is None:
        raise Unmeasured(NOT_RUNNING)
    info, hosts = found
    url = str(info.get("url") or f"http://localhost:{info['port']}/")
    if urllib.parse.urlsplit(url).hostname not in ("localhost", *hosts):
        raise Unmeasured(NOT_RUNNING)
    return url.rstrip("/")


def _events(job: dict, env: dict, node: str, log: list[str], left: list[str] | None = None):
    """node を起こし、経過を 1 つずつ返し、最後に終了コードを {"exit": rc} で返す。黙ったままなら打ち切る。

    node の標準入力は開いたままにする。閉じる（この呼び出しを抜ける・この Python が落ちる）と、node は Chrome を閉じて終わる。
    子の組を止められなかった理由は left に足す。
    """
    try:
        proc = OS.popen_group([node, str(DRIVER)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              encoding="utf-8", errors="replace", env=env)
    except OSError as e:
        e.launch = True                          # 起こせなかった失敗。文は受ける側の describe が作る
        raise
    lines: queue.Queue = queue.Queue()

    def read() -> None:
        for line in proc.stdout:
            lines.put(line)
        lines.put(None)

    reader = threading.Thread(target=read, daemon=True)
    drain = threading.Thread(target=lambda: log.extend(proc.stderr), daemon=True)
    reader.start()
    drain.start()
    done = False
    try:
        try:
            proc.stdin.write(json.dumps(job) + "\n")
            proc.stdin.flush()
        except OSError:
            pass                                  # すぐ終わった。理由は stderr
        while True:
            try:
                line = lines.get(timeout=PAGE_TIMEOUT + SPARE_TIMEOUT)
            except queue.Empty:
                raise Unmeasured("時間内に応答がありません")
            if line is None:
                try:
                    code = proc.wait(timeout=STOP_TIMEOUT)
                except subprocess.TimeoutExpired:
                    raise Unmeasured("測る処理が終わりません")
                done = True
                yield {"exit": code}
                return
            if line.startswith("@@ "):
                yield json.loads(line[3:])
    finally:
        try:
            try:
                proc.stdin.close()                # Chrome は node が閉じる
            except OSError:
                pass
            if proc.poll() is None:               # この待ちは、合図で打ち切れる
                try:
                    proc.wait(timeout=STOP_TIMEOUT)
                except subprocess.TimeoutExpired:
                    pass
        finally:                                  # 打ち切られても、必ず止める
            _, stuck = OS.stop_reported(proc, done=done)
            if stuck and left is not None:
                left.append(stuck)
        drain.join(timeout=2)


def _remove_profile(profile: str, chromes: list[int]) -> str:
    """起こした Chrome が終わるのを待ってから（信号は送らない）、この回のプロファイルを消す。消し残したら理由と場所を返す。"""
    deadline = time.monotonic() + STOP_TIMEOUT
    while (alive := [pid for pid in chromes if OS.pid_alive(pid)]) and time.monotonic() < deadline:
        time.sleep(0.1)
    if alive:
        return f"Chrome（PID {'・'.join(map(str, alive))}）の終了を確認できないので、プロファイルを消していません（{profile}）"
    why = "消した後にまた現れます"
    for _ in range(10):                   # PID を知る前に落ちた Chrome が、まだ書いていることがある
        try:
            shutil.rmtree(profile)
        except FileNotFoundError:
            pass
        except OSError as e:
            why = reason(e)
        time.sleep(0.1)
        if not os.path.lexists(profile):
            return ""
    return f"プロファイルを消せません: {why}（{profile}）"


def _measure(base: str, deck: str, out: Path, left: list[str]) -> tuple[int, dict[int, dict], str]:
    """(全ページ数, {ページ番号: {"found": [...]} か {"error": "..."}}, 正しく終わらなかった理由か空)。全体が測れなければ Unmeasured。

    正しく終わったとするのは、完了の知らせと終了コード 0 がそろったときだけ。片付けの残りは left に足す。
    """
    cfg = B.core_cfg()
    lack = B.missing(cfg)
    if lack:
        raise Unmeasured("・".join(lack) + "。" + B.SETUP_HINT)
    job = {"base": base, "id": urllib.parse.quote(deck, safe=""), "out": str(out), "limits": LIMITS,
           "open_ms": int(OPEN_TIMEOUT * 1000), "page_ms": int(PAGE_TIMEOUT * 1000)}
    total, pages, log, done, rc, why = None, {}, [], False, None, ""
    job["profile"] = str(PL.open_slide_check_profile().resolve())
    chromes: list[int] = []
    try:
        for event in _events(job, B.child_env(cfg), B.node(cfg)[0], log, left):
            if "total" in event:
                total = event["total"]
            elif "page" in event:
                pages[event["page"]] = event
            elif "fatal" in event:
                why = event["fatal"]
            elif event.get("done"):
                done = True
            elif "chrome" in event:
                chromes.append(event["chrome"])
            elif "exit" in event:
                rc = event["exit"]
    except (Unmeasured, OSError, ValueError) as e:
        why = _one_line(e) if isinstance(e, OSError) else str(e)
    finally:
        remains = _remove_profile(job["profile"], chromes)    # この回に作った物だけ。node が消せなかったときの分
        if remains:
            left.append(remains)
    if total is None:
        tail = next((ln.strip() for ln in reversed(log) if ln.strip()), "")
        raise Unmeasured(_reason(why, deck) or tail or "測る処理が始まりませんでした")
    broken = ""
    if not (done and rc == 0):                    # 結果の無いページは、測れなかったページにする
        broken = why or "測る処理が途中で終わりました"
        for no in range(1, total + 1):
            pages.setdefault(no, {"error": broken})
    return total, pages, broken


def _report(total: int, pages: dict[int, dict], broken: str, out: Path) -> list[str]:
    failed = [no for no in range(1, total + 1) if "found" not in pages.get(no, {})]
    if len(failed) == total:
        raise Unmeasured(f"p1: {pages.get(1, {}).get('error', '結果がありません')}")
    lines, count = [], 0
    for no in range(1, total + 1):
        if no in failed:
            lines.append(f"p{no}: 測れなかった: {_one_line(pages.get(no, {}).get('error', '結果がありません'))}")
            continue
        kinds: dict[str, list[str]] = {}
        for line in pages[no]["found"]:
            kinds.setdefault(line.split("「")[0], []).append(line)
            count += 1
        for kind, found in kinds.items():
            lines += [f"p{no}: {line}" for line in found[:SHOWN]]
            if len(found) > SHOWN:
                lines.append(f"p{no}: {kind} ほか {len(found) - SHOWN} 件")
    if failed:
        lines.append(f"{total} ページ中、測れた {total - len(failed)}・測れなかった {len(failed)}・指摘 {count} 件。全ページの検査は未完了です。"
                     f"PNG（測れなかったページは欠けることがあります）: {out}")
    elif broken:
        lines.append(f"測る処理が正しく終わりませんでした（{_one_line(broken)}）。結果は {total} ページ分・指摘 {count} 件。"
                     f"全ページの検査は未完了です。PNG: {out}")
    else:
        lines.append(f"{total} ページ・指摘 {count} 件。PNG: {out}")
    return lines


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="slide.py open-slide-check",
                                 description="open-slide のデッキの全ページを、起動中の画面で撮って測る（画面は起こさず、止めない）")
    ap.add_argument("id", help="slides/ の下のフォルダ名")
    ap.add_argument("--workspace", help="open-slide の作業場所（省けば Quick Slide の既定の場所）")
    ap.add_argument("--url", help="起動中の画面の URL（指定すれば、作業場所の記録より先に使う）")
    ap.add_argument("--out", help="PNG の置き場の親フォルダ。この下に実行ごとの新しいフォルダを作る（省けばデータの置き場の下）")
    return ap


def _run(a: argparse.Namespace, left: list[str]) -> list[str]:
    if a.id in ("", ".", ".."):
        raise Unmeasured("デッキの id（slides/ の下のフォルダ名）を指定してください")
    if a.url is not None:
        base = _given_url(a.url)
    else:
        base = _served_url(Path(a.workspace).expanduser() if a.workspace else PL.open_slide_workspace())
    out = PL.open_slide_check_run(a.id, Path(a.out).expanduser() if a.out else None).resolve()
    try:
        return _report(*_measure(base, a.id, out, left), out)
    except BaseException:
        try:
            out.rmdir()                           # この回に作った、空のフォルダだけ消す
        except OSError:
            pass
        raise


def main(argv: list[str]) -> int:
    a = parser().parse_args(argv)
    left: list[str] = []
    restore = OS.exit_on_stop()      # 止められても、測る node の組を止めて終わる
    try:
        lines, unmeasured = _run(a, left), False
    except Exception as e:  # noqa: BLE001 - 検査は資料づくりを止めない。理由を 1 行出して 0 で終わる
        lines, unmeasured = [f"測れなかった: {_one_line(e) or type(e).__name__}"], True
    except BaseException:                       # 中断でも、残した物は言う
        for remains in left:
            _say(f"片付けが終わっていません: {remains}", sys.stderr)
        raise
    finally:
        restore()
    if left:                                    # 最後の行だけ読んでも、正常に終わったと読めないようにする
        note = f"片付けが終わっていません: {' / '.join(left)}"
        lines = [f"{lines[0]} {note}"] if unmeasured else [*lines, note]
    for line in lines:
        _say(line)
    return 0
