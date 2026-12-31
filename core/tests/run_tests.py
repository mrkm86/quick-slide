"""tests/test_*.py の t_ で始まる関数を、別々のプロセスで 8 本まで（CPU の数まで）同時に走らせる。引数を渡すと、名前にその字を含むものだけ。"""
import ast
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUN = ("import sys; sys.dont_write_bytecode = True; sys.path[:0] = [{d!r}]; import isolated; "
       "sys.exit(isolated.run_case(lambda: __import__({m!r}).{f}))")


def cases():
    for file in sorted(HERE.glob("test_*.py")):
        for node in ast.parse(file.read_text(encoding="utf-8")).body:
            if isinstance(node, ast.FunctionDef) and node.name.startswith("t_"):
                yield file.stem, node.name, (ast.get_docstring(node) or node.name).splitlines()[0]


def one(case):
    mod, fn, name = case
    t = time.monotonic()
    r = subprocess.run([sys.executable, "-c", RUN.format(d=str(HERE), m=mod, f=fn)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       timeout=600, env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    return case, r.returncode, r.stdout.decode("utf-8", "replace"), time.monotonic() - t


def main() -> int:
    sys.dont_write_bytecode = True
    import isolated
    isolated.require(run="bash core/tests/run.sh")
    isolated.check_tree(HERE.parents[1])
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8")
    want = sys.argv[1:]
    todo = [c for c in cases() if not want or any(w in f"{c[0]}.{c[1]}" for w in want)]
    bad = skipped = 0
    with ThreadPoolExecutor(min(8, os.cpu_count() or 4)) as ex:
        for (mod, fn, name), rc, out, sec in ex.map(one, todo):
            print(f"  {'✅' if rc == 0 else '⏭️' if rc == isolated.SKIPPED else '❌'} {name}（{mod}.{fn}・{sec:.1f}秒）", flush=True)
            if rc == isolated.SKIPPED:
                skipped += 1
                print("\n".join("     " + ln for ln in out.splitlines() if ln.startswith("skip:")))
            elif rc:
                bad += 1
                print("\n".join("     " + ln for ln in out.splitlines()[-40:]))
    print(f"\npass: {len(todo) - bad - skipped} / skip: {skipped} / fail: {bad}")
    return 1 if bad or not todo else 0


if __name__ == "__main__":
    sys.exit(main())
