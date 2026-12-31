"""open-slide のページの段の CSS を、データから作る道具（skills/motion-slide/scripts/steps_css.py）。"""
import json
import runpy
import subprocess
import sys

from common import ROOT, check, tmp

SCRIPT = ROOT / "skills" / "motion-slide" / "scripts" / "steps_css.py"
EXAMPLE = ROOT / "skills" / "motion-slide" / "examples" / "steps"


def tool():
    return runpy.run_path(str(SCRIPT), run_name="steps_css")


def run(text):
    return subprocess.run([sys.executable, "-B", str(SCRIPT), "-"], input=text.encode("utf-8"), capture_output=True, timeout=60)


def rule(marker, element, *lines, root="stage"):
    body = "".join(f"  {line};\n" for line in lines)
    return f'.{root}:has([data-osd-step="revealed"] > .{marker}) .{element} {{\n{body}}}\n'


def t_steps_css_matches_handwritten():
    """手で書いた CSS と全文が一致する。段の小さい順・同じ段は入力順・プロパティは入力順"""
    data = {"root": "stage", "markers": ["q1", "q2"], "elements": {
        "car": {"2": {"opacity": "0.5"},
                "1": {"transform": "translateX(10px)", "fill": "var(--accent)",
                      "transition-duration": "300ms", "transition-delay": ".1s"}},
        "lamp": {"1": {"border-color": "#c00"}}}}
    want = """.stage:has([data-osd-step="revealed"] > .q1) .car {
  transform: translateX(10px);
  fill: var(--accent);
  transition-duration: 300ms;
  transition-delay: .1s;
}
.stage:has([data-osd-step="revealed"] > .q1) .lamp {
  border-color: #c00;
}
.stage:has([data-osd-step="revealed"] > .q2) .car {
  opacity: 0.5;
}
"""
    got = tool()["generate"](data)
    check(got == want, got)
    out = run(json.dumps(data))
    check(out.returncode == 0 and out.stdout.decode("utf-8") == want, out.stderr.decode("utf-8", "replace"))


def t_steps_css_car_lane():
    """車 6 台 × 4 段は数行のデータで 24 規則になり、後の段の規則が後ろに並ぶ"""
    data = {"root": "lane", "markers": [f"q{s}" for s in range(1, 5)], "elements": {
        f"car{c}": {str(s): {"transform": f"translateX({s * 200 - c * 30}px)"} for s in range(1, 5)} for c in range(1, 7)}}
    got = tool()["generate"](data)
    want = "".join(rule(f"q{s}", f"car{c}", f"transform: translateX({s * 200 - c * 30}px)", root="lane")
                   for s in range(1, 5) for c in range(1, 7))
    check(got == want and got.count(":has(") == 24, got)


def t_steps_css_errors():
    """誤った入力は、場所を標準エラーに出して終了コード 2。CSS は一部も出さない"""
    ok = {"root": "stage", "markers": ["q1"], "elements": {"a": {"1": {"opacity": "1"}}}}

    def with_(**kw):
        return json.dumps({**ok, **kw})

    def decl(d):
        # 正しい部品の後ろに誤りを置く（途中まで出さないことを見る）
        return with_(elements={"a": {"1": {"opacity": "1"}}, "b": {"1": d}})

    bad = [
        "{", "[]", with_(extra=1), json.dumps({"root": "stage"}),
        with_(root="a b"), with_(markers=[]), with_(markers=["q1", "q1"]), with_(markers=["1q"]), with_(elements={}),
        with_(elements={"q1": {"1": {"opacity": "1"}}}), with_(elements={"stage": {"1": {"opacity": "1"}}}),
        with_(elements={"a": {}}), with_(elements={"a": {"0": {"opacity": "1"}}}), with_(elements={"a": {"2": {"opacity": "1"}}}),
        with_(elements={"a": {"01": {"opacity": "1"}}}), decl({}), decl({"Opacity": "1"}), decl({"opacity": 1}),
        decl({"opacity": "2"}), decl({"opacity": "nan"}), decl({"fill": " "}), decl({"fill": "red; x: y"}), decl({"fill": "a}b"}),
        decl({"fill": "a{b"}), decl({"fill": "a\nb"}), decl({"fill": "`"}), decl({"fill": "${x}"}), decl({"fill": "a /* b"}),
        decl({"transition-delay": "100"}), decl({"transition-duration": "-1s"}),
        '{"root":"stage","root":"stage","markers":["q1"],"elements":{"a":{"1":{"opacity":"1"}}}}',
    ]
    for text in bad:
        out = run(text)
        check(out.returncode == 2 and not out.stdout and out.stderr.startswith(b"NG: "),
              f"{text!r}: {out.returncode} {out.stdout!r} {out.stderr.decode('utf-8', 'replace')}")
    missing = subprocess.run([sys.executable, "-B", str(SCRIPT), str(tmp() / "none.json")], capture_output=True, timeout=60)
    check(missing.returncode == 2 and not missing.stdout, str(missing.stderr))
    check(run(json.dumps(ok)).returncode == 0, "正しい入力は通る")


def t_steps_css_inherits_and_scopes():
    """後の段で省いたプロパティは書き足さない（前の段の規則が残る）。規則はページの根の class に閉じる"""
    data = {"root": "page-b", "markers": ["q1", "q2"], "elements": {
        "a": {"1": {"transform": "scale(2)", "transition-delay": "100ms"}, "2": {"opacity": "0"}}}}
    got = tool()["generate"](data)
    check(got == rule("q1", "a", "transform: scale(2)", "transition-delay: 100ms", root="page-b")
          + rule("q2", "a", "opacity: 0", root="page-b"), got)
    check(all(line.startswith(".page-b:has(") for line in got.splitlines() if ":has(" in line), got)


def t_steps_css_example_in_sync():
    """見本の index.tsx の生成範囲は、states.json から道具が出す物と同じ"""
    source = (EXAMPLE / "index.tsx").read_text(encoding="utf-8")
    begin, end = "/* steps-css:begin */\n", "/* steps-css:end */"
    check(source.count(begin) == 1 and source.count(end) == 1, "生成範囲の印が 1 組ある")
    block = source.split(begin)[1].split(end)[0]
    got = tool()["generate"](json.loads((EXAMPLE / "states.json").read_text(encoding="utf-8")))
    check(block == got, f"states.json から作り直して貼る:\n{got}")


def read_failure(out, name, message):
    """終了コード 2・標準出力は空・標準エラーは日本語の 1 行（全文一致）で、英語の例外の断片が無い"""
    err = out.stderr.decode("utf-8", "replace")
    check(out.returncode == 2 and not out.stdout, f"{out.returncode} {out.stdout!r} {err}")
    check(err == f"NG: {name}: {message}\n", repr(err))
    for part in ("Expecting", "Errno", "codec", "decode", "Traceback", "Error"):
        check(part not in err.replace(str(name), ""), repr(err))


def run_file(path):
    return subprocess.run([sys.executable, "-B", str(SCRIPT), str(path)], capture_output=True, timeout=60)


SYNTAX = "JSON として読めません（2 行目の 1 文字目。途中で切れていないか確かめてください）"


def t_steps_css_read_failures_are_japanese():
    """読み込みの失敗は、種類ごとに日本語の 1 行"""
    folder = tmp()
    broken, binary, missing = folder / "bad.json", folder / "bin.json", folder / "nothere.json"
    broken.write_bytes(b'{"a":\n')
    binary.write_bytes(b"\xff\xfe{}")
    read_failure(run_file(broken), broken, SYNTAX)
    read_failure(run_file(missing), missing, "ファイルがありません（パスを確かめてください）")
    read_failure(run('{"a":\n'), "標準入力", SYNTAX)
    read_failure(run_file(folder), folder, "フォルダです。JSON のファイルを渡してください")
    read_failure(run_file(binary), binary, "UTF-8 の文字ではありません。UTF-8 で保存し直してください")
    # 中身の誤りの文は変えず、標準入力の表示名だけ替わる
    read_failure(run("[]"), "標準入力", "入力: キーは root・markers・elements の 3 つ")


# 起こしにくい失敗は、子プロセスの中で読み込みの関数を差し替えて起こす
INJECT = """
import builtins, json, runpy, sys
script, path, target, raised = sys.argv[1:]
main = runpy.run_path(script, run_name="steps_css")["main"]
error = eval(raised)
def fail(*args, **kwargs):
    raise error
setattr({"open": builtins, "loads": json}[target], target, fail)
sys.exit(main([path]))
"""


def injected(path, target, raised):
    return subprocess.run([sys.executable, "-B", "-c", INJECT, str(SCRIPT), str(path), target, raised],
                          capture_output=True, timeout=60)


def t_steps_css_read_failures_injected():
    """権限・Windows のフォルダ（PermissionError になる）・残りの ValueError と OSError"""
    folder = tmp()
    file = folder / "states.json"
    file.write_bytes(b"{}")
    denied = "PermissionError(13, 'Permission denied')"
    read_failure(injected(folder, "open", denied), folder, "フォルダです。JSON のファイルを渡してください")
    read_failure(injected(file, "open", denied), file, "読めません（権限）")
    read_failure(injected(file, "loads", "ValueError('Exceeds the limit for integer string conversion')"),
                 file, "JSON の値を読めません。入力を確かめてください")
    out = injected(file, "open", "OSError('first line\\nsecond line')")
    err = out.stderr.decode("utf-8", "replace")
    check(out.returncode == 2 and not out.stdout and err == f"NG: {file}: 読めません（first line second line）\n", repr(err))
