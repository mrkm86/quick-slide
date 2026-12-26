"""画面の書き手の CLI を 1 回呼ぶ（Claude Code の `claude -p`・Codex の `codex exec`）。**サブスク枠だけ**。

- 子の環境は `childenv.child_env`（API キーを消す）。指示文は標準入力で渡し、ファイルに書かない
- 道具を使わせない: `claude` は道具を空にし（`--tools ""`）、MCP・スキル・カスタマイズを読ませない。
  `codex` は読み取りだけの砂場（`-s read-only`）でもシェルでディスクを読めるので、シェル・ブラウザ・検索などの道具も切る。
  切れない古い版では呼ばない
- 受信したイベントは各呼び出しの `events.jsonl` に逐次保存する。途中の本文は採用せず、最終結果だけを読む
- 応答から JSON のオブジェクトを 1 つだけ取り出す（説明やコードフェンスは許す。壊れた JSON は直さない）

失敗は `WriterFailed(kind, message)`。`kind` は auth / rate / missing / timeout / stopped / failed / format。
`message` は画面にそのまま出す日本語。
"""

from __future__ import annotations

import json
import re
import threading
from functools import wraps
from pathlib import Path
from typing import Any

from ..worker.proc import run_process

BACKENDS = ("claude", "codex")

_RATE = re.compile(r"usage\s+limit|rate[\s_-]*limit|limit\s+reached|\b429\b|try again (?:at|in)|quota", re.I)
_AUTH = re.compile(r"not logged in|log\s?in required|please (?:run )?/?log\s?in|unauthori[sz]ed|authenticat|\b401\b|"
                   r"invalid api key|oauth token|credential", re.I)

LOGIN_HINT = {
    "claude": "文を書く Claude Code にログインできていません。ターミナルで `claude` を起動して /login してから、もう一度頼んでください。",
    "codex": "文を書く Codex にログインできていません。ターミナルで `codex login`（ChatGPT でログイン）をしてから、もう一度頼んでください。",
}
RATE_HINT = {
    "claude": "文を書く Claude Code の利用枠に達しました。時間をおいてから、もう一度頼んでください。",
    "codex": "文を書く Codex の利用枠に達しました。時間をおいてから、もう一度頼んでください。",
}
NAMES = {"claude": "Claude Code", "codex": "Codex"}
INSTALL_HINT = {
    "claude": "Claude Code（`claude`）を入れてサブスクでログインし",
    "codex": "Codex（`codex`）を入れて `codex login`（ChatGPT でログイン）し",
}

# `claude -p` に付けたい旗。**手元の claude が知らない旗は付けない**（版によって無い。`--help` を読んで決める）
CLAUDE_WANTED_FLAGS = (
    ("--safe-mode",),                    # CLAUDE.md・フック・スキル・プラグイン・MCP を読ませない（認証は普段どおり）
    ("--tools", ""),                     # 道具を 1 つも使わせない
    ("--strict-mcp-config",),            # MCP は --mcp-config で渡したものだけ（渡さない＝無し）
    ("--disable-slash-commands",),       # スキルを使わせない
    ("--no-session-persistence",),       # セッションを残さない
)
_claude_help_cache: dict[str, str] = {}
_help_lock = threading.Lock()
# codex で切る道具（`codex features list` の名前）。手元のものを読める道具と、外へ出る道具を全部切る
CODEX_OFF = ("shell_tool", "unified_exec", "view_image", "image_generation", "browser_use",
                               "browser_use_external", "browser_use_full_cdp_access", "computer_use", "in_app_browser",
                               "in_app_local_automation", "apps", "plugins", "remote_plugin", "multi_agent",
                               "code_mode_host", "skill_mcp_dependency_install")
_codex_help_cache: dict[str, str] = {}


class WriterFailed(Exception):
    def __init__(self, kind: str, message: str) -> None:
        super().__init__(message)
        self.kind = kind
        self.message = message


# ページごとに並べて頼んでも、同時に動く CLI の総数を抑える
MAX_CONCURRENT_CLI = 8
_cli_slots = threading.BoundedSemaphore(MAX_CONCURRENT_CLI)


def _limit_cli(runner):
    @wraps(runner)
    def limited(*args, **kwargs):
        stop = kwargs.get("stop")
        while not _cli_slots.acquire(timeout=0.1):
            if stop is not None and stop.is_set():
                raise WriterFailed("stopped", "画面を止めたので、書くのを中断しました。")
        try:
            if stop is not None and stop.is_set():
                raise WriterFailed("stopped", "画面を止めたので、書くのを中断しました。")
            return runner(*args, **kwargs)
        finally:
            _cli_slots.release()
    return limited


def choose_backend(setting: str, available: dict[str, str | None]) -> str:
    """どの CLI で書くか。`claude` / `codex` に決めてあればそれ（無ければ失敗。黙って替えない）。`auto` なら、手元にあるものを claude → codex の順で。

    ログインできているかは呼んだときに分かる（失敗の文が `claude` の /login・`codex login` を言う）。
    """
    if setting in BACKENDS:
        if not available.get(setting):
            raise WriterFailed("missing", f"文を書く {NAMES[setting]} の CLI が見つかりません（{setting} に決めてあります）。"
                                          f"{INSTALL_HINT[setting]}てください。または、--writer を付けずに開き直してください。")
        return setting
    for name in BACKENDS:
        if available.get(name):
            return name
    raise WriterFailed("missing", "文を書く CLI（claude か codex）が見つかりません。どちらかを入れて、サブスクでログインしてください。")


def extract_json(text: str) -> dict[str, Any]:
    """説明やコードフェンスは許すが、壊れた JSON の修復・2 つ目への逃げはしない。"""
    def unique(pairs):
        out: dict[str, Any] = {}
        for k, v in pairs:
            if k in out:
                raise ValueError("JSON のキーが重複")
            out[k] = v
        return out

    try:
        start = re.search(r"\{", text)
        if start is None:
            raise ValueError("JSON が無い")
        decoder = json.JSONDecoder(object_pairs_hook=unique)
        value, end = decoder.raw_decode(text, start.start())
        rest = text[end:]
        if not isinstance(value, dict) or re.search(r"[\[{]", rest):
            raise ValueError("オブジェクト 1 つではない")
        return value
    except (ValueError, TypeError, RecursionError):
        raise WriterFailed("format", "答えの JSON を読めませんでした") from None


def _classify(backend: str, text: str) -> WriterFailed | None:
    if _AUTH.search(text):
        return WriterFailed("auth", LOGIN_HINT[backend])
    if _RATE.search(text):
        return WriterFailed("rate", RATE_HINT[backend])
    return None


def _help_text(cache: dict[str, str], cmd: list[str], env: dict[str, str], cwd: Path) -> str:
    with _help_lock:
        help_text = cache.get(cmd[0])
        if help_text is None:
            r = run_process(cmd, cwd=cwd, env=env, timeout=30)
            help_text = r.stdout + "\n".join(r.stderr_tail)
            cache[cmd[0]] = help_text
    return help_text


def _knows(help_text: str, flag: str) -> bool:
    return re.search(re.escape(flag) + r"\b", help_text) is not None


def _claude_flags(exe: str, env: dict[str, str], cwd: Path) -> list[str]:
    help_text = _help_text(_claude_help_cache, [exe, "--help"], env, cwd)
    if not (_knows(help_text, "--tools") and _knows(help_text, "--strict-mcp-config")):
        # 「道具なし」を旗で確かめられない版では呼ばない（付けられない旗は黙って省かれるので、道具を持ったまま動いてしまう）
        raise WriterFailed("missing", "文を書く Claude Code が古く、道具を使わせない指定ができません。"
                                      "Claude Code を新しくしてから、もう一度頼んでください。")
    return [x for spec in CLAUDE_WANTED_FLAGS if _knows(help_text, spec[0]) for x in spec]


@_limit_cli
def ask_claude(exe: str, prompt: str, *, job_dir: Path, env: dict[str, str], timeout: float,
               stop: threading.Event | None) -> str:
    job_dir.mkdir(parents=True, exist_ok=True)
    flags = _claude_flags(exe, env, job_dir)
    help_text = _help_text(_claude_help_cache, [exe, "--help"], env, job_dir)
    if not all(_knows(help_text, flag) for flag in ("--verbose", "--include-partial-messages")):
        raise WriterFailed("missing", "文を書く Claude Code が途中経過の出力に対応していません。"
                                      "Claude Code を新しくしてから、もう一度頼んでください。")
    cmd = [exe, "-p", "--output-format", "stream-json", "--verbose", "--include-partial-messages", *flags]
    r = run_process(cmd, cwd=job_dir, env=env, timeout=timeout, stop=stop, stdin_text=prompt,
                    stdout_path=job_dir / "events.jsonl", stderr_path=job_dir / "stderr.txt")
    _raise_for_process(r, "claude")
    answer = None
    try:
        for line in r.stdout.splitlines():
            if not line.strip():
                continue
            event = json.loads(line)
            if isinstance(event, dict) and event.get("type") == "result":
                answer = event
    except ValueError:
        answer = None
    if not isinstance(answer, dict):
        failure = _classify("claude", r.stdout + "\n".join(r.stderr_tail))
        raise failure or WriterFailed("failed", "文を書く Claude Code の応答を読めませんでした。")
    text = answer.get("result")
    if answer.get("is_error") or r.rc != 0 or not isinstance(text, str):
        failure = _classify("claude", json.dumps(answer, ensure_ascii=False) + "\n".join(r.stderr_tail))
        raise failure or WriterFailed("failed", "文を書く Claude Code が途中で止まりました。もう一度頼んでください。")
    return text


def _codex_command(exe: str, job_dir: Path) -> list[str]:
    settings = ["features.plugins=false", "features.hooks=false", "features.apps=false", 'forced_login_method="chatgpt"',
                *(f"features.{name}=false" for name in CODEX_OFF), 'web_search="disabled"']
    flags = [x for setting in settings for x in ("-c", setting)]
    return [exe, *flags, "-a", "never", "exec", "--ignore-user-config", "--ephemeral", "--skip-git-repo-check",
            "-s", "read-only", "-C", str(job_dir), "--color", "never", "--json",
            "-o", str(job_dir / "last-message.txt"), "-"]


@_limit_cli
def ask_codex(exe: str, prompt: str, *, job_dir: Path, env: dict[str, str], timeout: float,
              stop: threading.Event | None) -> str:
    job_dir.mkdir(parents=True, exist_ok=True)
    if not _knows(_help_text(_codex_help_cache, [exe, "--help"], env, job_dir), "--config"):
        # 道具を切る指定は `-c features.<名前>=false`。それを受けない版では、切れないまま呼ばない
        raise WriterFailed("missing", "文を書く Codex が古く、道具を切る設定（-c）に対応していません。"
                                      "Codex を新しくするか、--writer claude で開き直してください。")
    status = run_process([exe, "login", "status"], cwd=job_dir, env=env, timeout=30, stop=stop)
    said = status.stdout + "\n".join(status.stderr_tail)
    if status.rc != 0 or "Logged in using ChatGPT" not in said:
        raise WriterFailed("auth", LOGIN_HINT["codex"])
    last = job_dir / "last-message.txt"
    last.unlink(missing_ok=True)
    r = run_process(_codex_command(exe, job_dir), cwd=job_dir, env=env, timeout=timeout, stop=stop,
                    stdin_text=prompt, stdout_path=job_dir / "events.jsonl", stderr_path=job_dir / "stderr.txt")
    _raise_for_process(r, "codex")
    errors = []
    message = None
    for line in r.stdout.splitlines():
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        if not isinstance(ev, dict):
            continue
        if ev.get("type") in ("error", "turn.failed"):
            errors.append(json.dumps(ev, ensure_ascii=False))
        item = ev.get("item")
        if ev.get("type") == "item.completed" and isinstance(item, dict) and item.get("type") == "agent_message":
            message = item.get("text")
    if r.rc != 0 or errors:
        failure = _classify("codex", "\n".join(errors + r.stderr_tail))
        raise failure or WriterFailed("failed", "文を書く Codex が途中で止まりました。もう一度頼んでください。")
    if last.is_file():
        message = last.read_text(encoding="utf-8", errors="replace")
    if not isinstance(message, str) or not message.strip():
        raise WriterFailed("failed", "文を書く Codex から答えが返りませんでした。もう一度頼んでください。")
    return message


def _raise_for_process(r, backend: str) -> None:
    if r.launch_error:
        raise WriterFailed("missing", f"文を書く {NAMES[backend]} の CLI を起動できませんでした。")
    if r.stopped:
        raise WriterFailed("stopped", "画面を止めたので、書くのを中断しました。")
    if r.timed_out:
        raise WriterFailed("timeout", f"文を書く {NAMES[backend]} が時間内に終わりませんでした。もう一度頼んでください。")


def ask(backend: str, exe: str, prompt: str, *, job_dir: Path, env: dict[str, str], timeout: float,
        stop: threading.Event | None = None) -> dict[str, Any]:
    """1 回書かせて、JSON のオブジェクトを返す。"""
    runner = ask_claude if backend == "claude" else ask_codex
    return extract_json(runner(exe, prompt, job_dir=job_dir, env=env, timeout=timeout, stop=stop))
