"""直に呼んでも芯（slidecore）が読めるようにする。slidecore を読むモジュールは、先にこれを import する。"""
import sys
from pathlib import Path

_CORE = str(Path(__file__).resolve().parents[3] / "core")
if _CORE not in sys.path:
    sys.path.append(_CORE)
