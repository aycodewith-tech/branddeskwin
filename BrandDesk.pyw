#!/usr/bin/env pythonw
"""BrandDesk AI - silent desktop launcher (no console window).

Double-click this file (or the desktop shortcut) to open BrandDesk AI in its
own native window.  Anything that goes wrong is written to logs/branddesk.log.
"""
from __future__ import annotations

import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)


def _log_crash() -> None:
    try:
        from app import paths
        with open(paths.LOG_FILE, "a", encoding="utf-8") as fh:
            fh.write("\n[CRASH] desktop launcher failed:\n" + traceback.format_exc() + "\n")
    except Exception:
        pass


def main() -> int:
    try:
        from app import desktop
        return desktop.open_window()
    except Exception:
        _log_crash()
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
