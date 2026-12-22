import ctypes
import sys
from typing import Any, Dict, List, Optional, Tuple
from PIL import Image, ImageGrab
import pyautogui
from config.settings import settings
from app.logging.logger import logger

try:
    import win32api
    import win32con
    import win32gui
    import win32ui
    HAS_WIN32 = True
except ImportError:
    HAS_WIN32 = False


def attach_to_interactive_desktop():
    """Ensure current thread is attached to the active interactive user desktop (WinSta0\\Default)."""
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


# Ensure main thread attaches immediately
attach_to_interactive_desktop()


class ScreenCaptureManager:
    """Multi-monitor aware screen capture and observation manager with resilient fallbacks."""

    def __init__(self):
        self.config = settings.screen

    def get_virtual_screen_bounds(self) -> Tuple[int, int, int, int]:
        """
        Get bounding box of the entire multi-monitor desktop: (left, top, right, bottom).
        """
        user32 = ctypes.windll.user32
        x = user32.GetSystemMetrics(76)  # SM_XVIRTUALSCREEN
        y = user32.GetSystemMetrics(77)  # SM_YVIRTUALSCREEN
        width = user32.GetSystemMetrics(78)  # SM_CXVIRTUALSCREEN
        height = user32.GetSystemMetrics(79)  # SM_CYVIRTUALSCREEN

        if width <= 0 or height <= 0:
            try:
                w, h = pyautogui.size()
                return 0, 0, w, h
            except Exception:
                return 0, 0, 1920, 1080

        return x, y, x + width, y + height

    def get_monitors(self) -> List[Dict[str, Any]]:
        """Enumerate all connected monitors with coordinates and primary flag."""
        monitors = []
        if HAS_WIN32:
            try:
                mon_handles = win32api.EnumDisplayMonitors()
                for i, (hmon, hdc, rect) in enumerate(mon_handles):
                    info = win32api.GetMonitorInfo(hmon)
                    mon_rect = info.get("Monitor", rect)
                    is_primary = bool(info.get("Flags", 0) & 1)
                    monitors.append({
                        "index": i,
                        "left": mon_rect[0],
                        "top": mon_rect[1],
                        "right": mon_rect[2],
                        "bottom": mon_rect[3],
                        "width": mon_rect[2] - mon_rect[0],
                        "height": mon_rect[3] - mon_rect[1],
                        "is_primary": is_primary,
                    })
                if monitors:
                    return monitors
            except Exception as e:
                logger.warning(f"Error enumerating monitors with win32api: {e}")

        # Fallback to single monitor
        try:
            w, h = pyautogui.size()
        except Exception:
            w, h = 1920, 1080

        return [{
            "index": 0,
            "left": 0,
            "top": 0,
            "right": w,
            "bottom": h,
            "width": w,
            "height": h,
            "is_primary": True,
        }]

    def get_cursor_monitor(self) -> Dict[str, Any]:
        """Determine which monitor contains the mouse cursor."""
        try:
            pos = pyautogui.position()
            cx, cy = pos.x, pos.y
        except Exception:
            cx, cy = 0, 0

        monitors = self.get_monitors()
        for m in monitors:
            if m["left"] <= cx < m["right"] and m["top"] <= cy < m["bottom"]:
                return m
        return monitors[0] if monitors else {}

    def _win32_gdi_capture(self, left: int, top: int, width: int, height: int) -> Optional[Image.Image]:
        """Capture screen region directly using Win32 GDI BitBlt."""
        if not HAS_WIN32:
            return None
        hwnd = win32gui.GetDesktopWindow()
        hwnd_dc = win32gui.GetWindowDC(hwnd)
        mfc_dc = win32ui.CreateDCFromHandle(hwnd_dc)
        save_dc = mfc_dc.CreateCompatibleDC()

        save_bitmap = win32ui.CreateBitmap()
        save_bitmap.CreateCompatibleBitmap(mfc_dc, width, height)
        save_dc.SelectObject(save_bitmap)

        try:
            save_dc.BitBlt((0, 0), (width, height), mfc_dc, (left, top), win32con.SRCCOPY)
            bmp_info = save_bitmap.GetInfo()
            bmp_str = save_bitmap.GetBitmapBits(True)
            img = Image.frombuffer(
                "RGB",
                (bmp_info["bmWidth"], bmp_info["bmHeight"]),
                bmp_str,
                "raw",
                "BGRX",
                0,
                1,
            )
            return img
        except Exception as e:
            logger.warning(f"Win32 GDI BitBlt capture error: {e}")
            return None
        finally:
            try:
                win32gui.DeleteObject(save_bitmap.GetHandle())
                save_dc.DeleteDC()
                mfc_dc.DeleteDC()
                win32gui.ReleaseDC(hwnd, hwnd_dc)
            except Exception:
                pass

    def capture_full_screen(self, all_screens: bool = True) -> Image.Image:
        """
        Capture complete desktop screenshot with multi-level resilient fallback.
        1. PIL ImageGrab (all_screens=True)
        2. PIL ImageGrab (default)
        3. Win32 GDI BitBlt
        4. PyAutoGUI screenshot
        5. Synthetic mock canvas if no display session exists (e.g. background CI)
        """
        attach_to_interactive_desktop()
        left, top, right, bottom = self.get_virtual_screen_bounds()
        w = max(100, right - left)
        h = max(100, bottom - top)

        # Level 1: Direct full screen grab (most reliable across multi-monitors)
        try:
            if all_screens:
                return ImageGrab.grab(all_screens=True)
            else:
                return ImageGrab.grab()
        except Exception:
            pass

        # Level 2: Grab with explicit virtual screen bounds
        try:
            return ImageGrab.grab(bbox=(left, top, right, bottom), all_screens=all_screens)
        except Exception:
            pass

        # Level 3: Win32 GDI BitBlt
        try:
            gdi_img = self._win32_gdi_capture(left, top, w, h)
            if gdi_img:
                return gdi_img
        except Exception:
            pass

        # Level 4: PyAutoGUI
        try:
            return pyautogui.screenshot()
        except Exception:
            pass

        # Level 5: Synthetic fallback canvas
        logger.warning("All desktop screen capture methods failed. Creating fallback synthetic canvas.")
        img = Image.new("RGB", (w, h), color=(30, 30, 30))
        return img

    def capture_monitor(self, monitor_index: int = 0) -> Image.Image:
        """Capture screenshot of a specific monitor."""
        monitors = self.get_monitors()
        if 0 <= monitor_index < len(monitors):
            m = monitors[monitor_index]
            bbox = (m["left"], m["top"], m["right"], m["bottom"])
            try:
                return ImageGrab.grab(bbox=bbox, all_screens=True)
            except Exception:
                gdi = self._win32_gdi_capture(m["left"], m["top"], m["width"], m["height"])
                if gdi:
                    return gdi
        return self.capture_full_screen()

    def capture_crop(self, bbox: Tuple[int, int, int, int]) -> Image.Image:
        """Capture a specific cropped region: (x1, y1, x2, y2)."""
        try:
            return ImageGrab.grab(bbox=bbox, all_screens=True)
        except Exception:
            full = self.capture_full_screen()
            return full.crop(bbox)

    def capture_window(self, title_query: str) -> Optional[Image.Image]:
        """Capture screenshot of a specific window by title query."""
        if HAS_WIN32:
            try:
                def enum_cb(h, found):
                    if title_query.lower() in win32gui.GetWindowText(h).lower() and win32gui.IsWindowVisible(h):
                        found.append(h)
                found_hwnds = []
                win32gui.EnumWindows(enum_cb, found_hwnds)
                if found_hwnds:
                    hwnd = found_hwnds[0]
                    rect = win32gui.GetWindowRect(hwnd)
                    w = rect[2] - rect[0]
                    h = rect[3] - rect[1]
                    if w > 10 and h > 10:
                        return self._win32_gdi_capture(rect[0], rect[1], w, h)
            except Exception as e:
                logger.warning(f"Failed capturing window '{title_query}': {e}")
        return None


# Global screen manager instance
screen = ScreenCaptureManager()
