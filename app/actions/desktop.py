import os
import subprocess
import time
from typing import Any, Dict, List, Optional, Tuple
import pygetwindow as gw
from config.settings import settings
from app.logging.logger import logger

try:
    import win32api
    import win32con
    import win32gui
    import win32process
    HAS_WIN32 = True
except ImportError:
    HAS_WIN32 = False

from app.perception.screenshot import attach_to_interactive_desktop


class DesktopController:
    """Controls Windows desktop applications, windows management, and process launching."""

    def __init__(self):
        self.config = settings.desktop

    def get_active_window_title(self) -> str:
        """Get the title of currently active/focused window."""
        attach_to_interactive_desktop()
        try:
            if HAS_WIN32:
                hwnd = win32gui.GetForegroundWindow()
                return win32gui.GetWindowText(hwnd)
            win = gw.getActiveWindow()
            return win.title if win else ""
        except Exception:
            return ""

    def list_windows(self) -> List[Dict[str, Any]]:
        """List all visible desktop windows with positions and titles."""
        attach_to_interactive_desktop()
        result = []
        try:
            windows = gw.getAllWindows()
            for w in windows:
                if w.title and w.visible and w.width > 50 and w.height > 50:
                    result.append({
                        "title": w.title,
                        "left": w.left,
                        "top": w.top,
                        "width": w.width,
                        "height": w.height,
                        "is_active": w.isActive,
                    })
        except Exception as e:
            logger.warning(f"Error listing windows: {e}")
        return result

    def find_window(self, title_query: str) -> Optional[gw.Win32Window]:
        """
        Find the best matching window by substring or case-insensitive search.
        Prefers larger, visible main application windows over background helper windows.
        """
        attach_to_interactive_desktop()
        query_lower = title_query.lower()
        windows = gw.getAllWindows()
        matching = []
        for w in windows:
            if w.title and query_lower in w.title.lower():
                matching.append(w)
        if matching:
            # Sort by area descending so real active/main windows (e.g. '(82) WhatsApp') are prioritized
            matching.sort(key=lambda win: (win.visible, win.width * win.height), reverse=True)
            return matching[0]
        return None

    def focus_window(self, title_query: str) -> bool:
        """
        Activate/Bring to foreground a window matching title_query.
        Bypasses Windows Win32 SetForegroundWindow restrictions.
        """
        attach_to_interactive_desktop()
        target = self.find_window(title_query)
        if not target:
            logger.warning(f"Window matching '{title_query}' not found.")
            return False

        try:
            if HAS_WIN32:
                hwnd = target._hWnd
                try:
                    # Windows SetForegroundWindow unlock via VK_MENU (Alt key) pulse
                    win32api.keybd_event(win32con.VK_MENU, 0, 0, 0)
                    win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
                    win32gui.ShowWindow(hwnd, win32con.SW_SHOWMAXIMIZED)
                    win32gui.SetForegroundWindow(hwnd)
                    win32api.keybd_event(win32con.VK_MENU, 0, win32con.KEYEVENTF_KEYUP, 0)
                except Exception:
                    win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
                    win32gui.SetForegroundWindow(hwnd)
            else:
                target.activate()

            time.sleep(self.config.focus_delay)
            logger.log("WINDOW_FOCUSED", {"title": target.title})
            return True
        except Exception as e:
            logger.warning(f"Could not focus window '{title_query}': {e}")
            return False

    def maximize_window(self, title_query: Optional[str] = None) -> bool:
        """Maximize window (target or current active)."""
        attach_to_interactive_desktop()
        try:
            target = self.find_window(title_query) if title_query else gw.getActiveWindow()
            if target:
                if HAS_WIN32:
                    hwnd = target._hWnd
                    win32gui.ShowWindow(hwnd, win32con.SW_SHOWMAXIMIZED)
                else:
                    target.maximize()
                time.sleep(0.2)
                return True
        except Exception as e:
            logger.warning(f"Failed to maximize window: {e}")
        return False

    def wait_for_window(self, title_query: str, timeout: float = 3.0, poll_interval: float = 0.04) -> Optional[gw.Win32Window]:
        """Actively polls for a window matching title_query, returning immediately when found."""
        start = time.time()
        while time.time() - start < timeout:
            w = self.find_window(title_query)
            if w and w.visible:
                return w
            time.sleep(poll_interval)
        return None

    def find_chrome_executable(self) -> Optional[str]:
        """Find the exact path of chrome.exe on Windows."""
        paths = [
            os.path.join(os.environ.get("PROGRAMFILES", ""), "Google", "Chrome", "Application", "chrome.exe"),
            os.path.join(os.environ.get("PROGRAMFILES(X86)", ""), "Google", "Chrome", "Application", "chrome.exe"),
            os.path.join(os.environ.get("LOCALAPPDATA", ""), "Google", "Chrome", "Application", "chrome.exe"),
        ]
        for p in paths:
            if os.path.exists(p):
                return p
        return None

    def is_chrome_profile_picker_open(self) -> Optional[gw.Win32Window]:
        """Check if Chrome's profile selection ('Who's using Chrome?') window is visible."""
        try:
            windows = gw.getAllWindows()
            for w in windows:
                if not w.visible:
                    continue
                t = w.title.lower()
                if "who's using chrome" in t or "who’s using chrome" in t:
                    return w
                # Profile picker might be titled 'Google Chrome' with modal aspect ratio
                if t in ["google chrome", "chrome"] and (w.width < 1200 and w.height < 800 and not w.isMaximized):
                    has_tab_chrome = any(" - google chrome" in other.title.lower() for other in windows if other != w)
                    if not has_tab_chrome:
                        return w
        except Exception:
            pass
        return None

    def handle_chrome_profile_picker(self, timeout: float = 0.8) -> bool:
        """Detect and automatically select the profile in Chrome multi-profile picker with instant exit."""
        start_time = time.time()
        while time.time() - start_time < timeout:
            picker = self.is_chrome_profile_picker_open()
            if picker:
                logger.log("CHROME_PROFILE_PICKER_DETECTED", {"title": picker.title, "rect": (picker.left, picker.top, picker.width, picker.height)})
                try:
                    # Bring profile picker to front
                    if HAS_WIN32:
                        hwnd = picker._hWnd
                        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
                        win32gui.SetForegroundWindow(hwnd)
                    else:
                        picker.activate()
                    time.sleep(0.08)

                    # Smoothly move to the first/primary profile card (center-left of picker window)
                    card_x = picker.left + int(picker.width * 0.45)
                    card_y = picker.top + int(picker.height * 0.45)

                    from app.actions.mouse import mouse
                    from app.actions.keyboard import keyboard

                    logger.info(f"Moving mouse and clicking Chrome profile card at ({card_x}, {card_y})...")
                    mouse.click(card_x, card_y)
                    time.sleep(0.08)
                    keyboard.press_key("enter")
                    logger.info("Chrome profile selected successfully.")
                    time.sleep(0.2)
                    return True
                except Exception as e:
                    logger.warning(f"Error selecting profile via click: {e}")
                    from app.actions.keyboard import keyboard
                    keyboard.press_key("enter")
                    time.sleep(0.2)
                    return True

            # If regular Chrome with active tab is already visible, no picker is present
            try:
                windows = gw.getAllWindows()
                if any(" - google chrome" in w.title.lower() for w in windows if w.visible):
                    return False
            except Exception:
                pass

            time.sleep(0.04)
        return False

    def open_application(self, app_command: str) -> bool:
        """
        Open a desktop application visibly (e.g. 'chrome', 'notepad', 'calc', or path).
        Uses instant window detection without artificial delays.
        """
        logger.log("OPENING_APP", {"command": app_command})
        try:
            cmd_lower = app_command.lower().strip()
            # Check if application window is already open on desktop
            target_query = "notepad" if "notepad" in cmd_lower else ("calculator" if "calc" in cmd_lower else ("settings" if "setting" in cmd_lower else ("paint" if "paint" in cmd_lower else "")))
            if target_query:
                existing_w = self.find_window(target_query)
                if existing_w:
                    self.focus_window(existing_w.title)
                    return True

            if cmd_lower in ["chrome", "google chrome"]:
                profile = getattr(settings.browser, "profile_directory", "Default") or "Default"
                chrome_exe = self.find_chrome_executable()

                if chrome_exe:
                    subprocess.Popen([chrome_exe, f"--profile-directory={profile}", "--start-maximized", "--new-window"])
                else:
                    subprocess.Popen(f'cmd /c start chrome --profile-directory="{profile}" --start-maximized --new-window', shell=True)

                # Real-time event wait: poll until Chrome window appears (instant check every 40ms)
                self.wait_for_window("Chrome", timeout=2.5, poll_interval=0.04)
                self.handle_chrome_profile_picker(timeout=0.6)
                self.maximize_window("Google Chrome")
                self.focus_window("Chrome")

            elif cmd_lower in ["notepad"]:
                subprocess.Popen(["notepad.exe"])
                w = self.wait_for_window("Notepad", timeout=2.5, poll_interval=0.04)
                time.sleep(0.25)
                if w:
                    self.focus_window(w.title)
            elif cmd_lower in ["calc", "calculator"]:
                subprocess.Popen(["calc.exe"])
                w = self.wait_for_window("Calculator", timeout=2.5, poll_interval=0.04)
                time.sleep(0.25)
                if w:
                    self.focus_window(w.title)
            elif cmd_lower in ["paint", "mspaint"]:
                subprocess.Popen(["mspaint.exe"])
                w = self.wait_for_window("Paint", timeout=2.5, poll_interval=0.04)
                time.sleep(0.25)
                if w:
                    self.focus_window(w.title)
            elif cmd_lower in ["settings", "setting", "ms-settings:"]:
                subprocess.Popen(["cmd", "/c", "start", "ms-settings:"], shell=True)
                w = self.wait_for_window("Settings", timeout=3.0, poll_interval=0.05)
                time.sleep(0.35)
                if w:
                    self.focus_window(w.title)
            elif cmd_lower in ["edge", "msedge"]:
                subprocess.Popen(["cmd", "/c", "start", "msedge"], shell=True)
                w = self.wait_for_window("Edge", timeout=2.5, poll_interval=0.04)
                time.sleep(0.25)
                if w:
                    self.focus_window(w.title)
            elif cmd_lower in ["whatsapp", "whatsapp desktop"]:
                # Check 1: If WhatsApp window is already open/running, bring to foreground directly
                w = self.find_window("whatsapp")
                if w:
                    self.focus_window("whatsapp")
                    self.maximize_window("whatsapp")
                    return True

                # Check 2: Launch via registered Windows URI protocol (standard for WhatsApp Store/MSIX app)
                subprocess.Popen("cmd /c start whatsapp:", shell=True)
                w = self.wait_for_window("whatsapp", timeout=3.0, poll_interval=0.05)
                if w:
                    self.focus_window("whatsapp")
                    self.maximize_window("whatsapp")
                    return True

                # Check 3: Launch via Windows Start Menu search (Universal fallback for Store/UWP apps)
                try:
                    import pyautogui
                    pyautogui.FAILSAFE = False
                    pyautogui.press("win")
                    time.sleep(0.4)
                    pyautogui.write("WhatsApp", interval=0.04)
                    time.sleep(0.3)
                    pyautogui.press("enter")
                    w = self.wait_for_window("whatsapp", timeout=3.0, poll_interval=0.05)
                    if w:
                        self.focus_window("whatsapp")
                        self.maximize_window("whatsapp")
                        return True
                except Exception as ex:
                    logger.warning(f"Start menu launch fallback error: {ex}")

                # Check 4: Fallback to WhatsApp Web
                logger.info("WhatsApp desktop app not found; opening WhatsApp Web in browser.")
                subprocess.Popen("cmd /c start chrome https://web.whatsapp.com", shell=True)
                self.wait_for_window("Chrome", timeout=3.0, poll_interval=0.05)
                self.maximize_window("Google Chrome")
            else:
                subprocess.Popen(f'start "" {app_command}', shell=True)
                time.sleep(0.2)

            return True
        except Exception as e:
            logger.error(f"Failed to open application '{app_command}': {e}")
            return False


# Global desktop controller instance
desktop = DesktopController()
