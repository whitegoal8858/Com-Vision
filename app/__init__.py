"""AI Computer-Use Agent for Windows."""
import sys

__version__ = "1.0.0"

def attach_to_interactive_desktop():
    """Attach current thread to interactive Windows desktop (WinSta0\\Default)."""
    if sys.platform == "win32":
        try:
            import ctypes
            user32 = ctypes.windll.user32
            hwinsta = user32.OpenWindowStationW("WinSta0", False, 0x000F037F)
            if hwinsta:
                user32.SetProcessWindowStation(hwinsta)
                hdesk = user32.OpenDesktopW("Default", 0, False, 0x000F01FF)
                if hdesk:
                    user32.SetThreadDesktop(hdesk)
        except Exception:
            pass

        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass

# Immediately attach process on package import
attach_to_interactive_desktop()
