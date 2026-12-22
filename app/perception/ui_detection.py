import ctypes
from typing import Any, Dict, List, Optional, Tuple
from pydantic import BaseModel, Field
from app.logging.logger import logger

try:
    import win32gui
    import win32process
    HAS_WIN32 = True
except ImportError:
    HAS_WIN32 = False


class UIElement(BaseModel):
    name: str
    control_type: str = "element"
    hwnd: Optional[int] = None
    bbox: Tuple[int, int, int, int]
    is_visible: bool = True

    @property
    def center(self) -> Tuple[int, int]:
        x1, y1, x2, y2 = self.bbox
        return (x1 + x2) // 2, (y1 + y2) // 2


class UIDetector:
    """Detects Windows UI elements, child windows, buttons and controls."""

    def __init__(self):
        pass

    def get_window_controls(self, parent_hwnd: Optional[int] = None) -> List[UIElement]:
        """Enumerate child controls/windows for active or specified parent window."""
        elements: List[UIElement] = []
        if not HAS_WIN32:
            return elements

        target_hwnd = parent_hwnd or win32gui.GetForegroundWindow()
        if not target_hwnd or not win32gui.IsWindow(target_hwnd):
            return elements

        def enum_child_proc(hwnd, lparam):
            if win32gui.IsWindowVisible(hwnd):
                text = win32gui.GetWindowText(hwnd).strip()
                cls = win32gui.GetClassName(hwnd).strip()
                try:
                    rect = win32gui.GetWindowRect(hwnd)
                    # (left, top, right, bottom)
                    w = rect[2] - rect[0]
                    h = rect[3] - rect[1]
                    if w > 4 and h > 4:
                        name = text if text else f"Control_{cls}"
                        elements.append(UIElement(
                            name=name,
                            control_type=cls,
                            hwnd=hwnd,
                            bbox=(rect[0], rect[1], rect[2], rect[3]),
                            is_visible=True,
                        ))
                except Exception:
                    pass
            return True

        try:
            win32gui.EnumChildWindows(target_hwnd, enum_child_proc, None)
        except Exception as e:
            logger.warning(f"Error enumerating window controls: {e}")

        return elements

    def find_control(self, name_or_class: str, parent_hwnd: Optional[int] = None) -> Optional[UIElement]:
        """Find a UI control matching name or class."""
        query = name_or_class.lower()
        controls = self.get_window_controls(parent_hwnd)
        for c in controls:
            if query in c.name.lower() or query in c.control_type.lower():
                return c
        return None


# Global UI detector instance
ui_detector = UIDetector()
