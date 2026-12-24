#!/usr/bin/env python3
"""轻巡 · Intranet Probe — 单入口脚本，支持 Python 3.8+。"""

import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from probe_app.cli import main  # noqa: E402


if __name__ == "__main__":
    sys.exit(main())
