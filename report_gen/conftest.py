"""Pytest bootstrap: make ``report_gen`` importable regardless of CWD.

Adds the repository root (the parent of this ``report_gen`` package) to
``sys.path`` so ``import report_gen...`` works whether tests are launched from
the repo root or from inside ``report_gen/``.
"""

import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))
