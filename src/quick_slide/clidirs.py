"""CLI の置き場を探す 1 か所。正本は芯の `core/slidecore/clidirs.py`（ここは名前だけ。写しは持たない）。"""
import sys
from pathlib import Path

_CORE = str(Path(__file__).resolve().parents[2] / "core")
if _CORE not in sys.path:
    sys.path.append(_CORE)
from slidecore import clidirs as _module  # noqa: E402

sys.modules[__name__] = _module
