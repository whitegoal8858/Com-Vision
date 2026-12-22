#!/usr/bin/env python
import os
import sys
import ctypes
from pathlib import Path

# 1. Attach process to interactive user desktop (WinSta0\Default)
if sys.platform == "win32":
    try:
        user32 = ctypes.windll.user32
        hwinsta = user32.OpenWindowStationW("WinSta0", False, 0x000F037F)
        if hwinsta:
            user32.SetProcessWindowStation(hwinsta)
            hdesk = user32.OpenDesktopW("Default", 0, False, 0x000F01FF)
            if hdesk:
                user32.SetThreadDesktop(hdesk)
    except Exception:
        pass

    # 2. Set Per-Monitor DPI Awareness
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass

    # 3. Ensure UTF-8 output on Windows consoles
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

# Ensure root directory is on python path
BASE_DIR = Path(__file__).parent.resolve()
sys.path.insert(0, str(BASE_DIR))

from app.main import main

if __name__ == "__main__":
    main()
