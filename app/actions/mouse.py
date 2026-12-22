import ctypes
import math
import random
import time
from typing import Optional, Tuple
import pyautogui
from config.settings import settings
from app.logging.logger import logger

# Ensure Windows DPI awareness is active so coordinates map 1:1 to physical pixels
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

try:
    import win32gui
    HAS_WIN32 = True
except ImportError:
    HAS_WIN32 = False

# Ensure PyAutoGUI failsafe is enabled
pyautogui.FAILSAFE = True
pyautogui.PAUSE = 0.02


def cubic_bezier_point(p0: Tuple[float, float], p1: Tuple[float, float], p2: Tuple[float, float], p3: Tuple[float, float], t: float) -> Tuple[float, float]:
    """Calculate (x, y) on a cubic Bezier curve at parameter t in [0, 1]."""
    u = 1 - t
    tt = t * t
    uu = u * u
    uuu = uu * u
    ttt = tt * t

    x = uuu * p0[0] + 3 * uu * t * p1[0] + 3 * u * tt * p2[0] + ttt * p3[0]
    y = uuu * p0[1] + 3 * uu * t * p1[1] + 3 * u * tt * p2[1] + ttt * p3[1]
    return x, y


def generate_control_points(start: Tuple[int, int], end: Tuple[int, int], deviation_scale: float = 0.18) -> Tuple[Tuple[float, float], Tuple[float, float]]:
    """Generate natural control points for cubic Bezier curve with slight deviation mimicking human forearm pivot."""
    dx = end[0] - start[0]
    dy = end[1] - start[1]
    dist = math.hypot(dx, dy)

    if dist < 10:
        return start, end

    # Orthogonal direction
    nx = -dy / dist
    ny = dx / dist

    # Random natural deviation
    deviation = (random.random() - 0.48) * dist * deviation_scale

    p1 = (start[0] + dx * 0.28 + nx * deviation, start[1] + dy * 0.28 + ny * deviation)
    p2 = (start[0] + dx * 0.72 + nx * deviation * 0.4, start[1] + dy * 0.72 + ny * deviation * 0.4)
    return p1, p2


def ease_in_out_quad(t: float) -> float:
    """Quadratic easing in/out for natural acceleration and deceleration."""
    if t < 0.5:
        return 2 * t * t
    else:
        return -1 + (4 - 2 * t) * t


class MouseController:
    """Controls the real Windows mouse with smooth, human-like trajectories and micro-delays."""

    def __init__(self):
        self.config = settings.mouse

    def get_position(self) -> Tuple[int, int]:
        """Get current real mouse cursor position."""
        pos = pyautogui.position()
        return int(pos.x), int(pos.y)

    def move_mouse_smoothly(
        self,
        target_x: int,
        target_y: int,
        duration: Optional[float] = None,
        jitter: Optional[float] = None,
    ):
        """
        Move real mouse cursor to (target_x, target_y) using a smooth cubic Bezier curve.
        """
        target_x = int(round(target_x))
        target_y = int(round(target_y))
        duration = duration if duration is not None else self.config.movement_duration
        jitter = jitter if jitter is not None else self.config.movement_jitter

        start_x, start_y = self.get_position()

        if (start_x, start_y) == (target_x, target_y):
            return

        dist = math.hypot(target_x - start_x, target_y - start_y)
        # Crisp human movement scaling: short distance takes ~0.06-0.10s, medium ~0.08-0.16s, large ~0.14-0.22s
        if dist < 120:
            effective_duration = max(0.06, min(0.10, duration * 0.7))
        elif dist < 600:
            effective_duration = max(0.08, min(0.16, duration * (dist / 400.0) ** 0.5))
        else:
            effective_duration = max(0.14, min(0.22, duration * (dist / 800.0) ** 0.5))

        p0 = (float(start_x), float(start_y))
        p3 = (float(target_x), float(target_y))
        p1, p2 = generate_control_points((start_x, start_y), (target_x, target_y))

        # Steps calculation based on duration (approx 60 fps)
        steps = max(6, int(effective_duration * 60))
        dt = effective_duration / steps

        start_time = time.perf_counter()
        for i in range(1, steps + 1):
            raw_t = i / steps
            eased_t = ease_in_out_quad(raw_t)

            bx, by = cubic_bezier_point(p0, p1, p2, p3, eased_t)

            # Apply micro jitter except near the very end
            if raw_t < 0.88 and jitter > 0:
                jx = (random.random() - 0.5) * jitter
                jy = (random.random() - 0.5) * jitter
                bx += jx
                by += jy

            try:
                pyautogui.moveTo(int(round(bx)), int(round(by)), _pause=False)
            except pyautogui.FailSafeException:
                logger.warning("Emergency mouse failsafe triggered in corner!")
                raise

            elapsed = time.perf_counter() - start_time
            expected_time = i * dt
            sleep_time = expected_time - elapsed
            if sleep_time > 0.001:
                time.sleep(sleep_time)

        # Ensure exact final coordinate reached
        pyautogui.moveTo(target_x, target_y, _pause=False)

    def click(
        self,
        x: Optional[int] = None,
        y: Optional[int] = None,
        button: str = "left",
        clicks: int = 1,
        interval: float = 0.08,
    ):
        """Smoothly move to (x, y) if given, pause naturally, then click."""
        if x is not None and y is not None:
            self.move_mouse_smoothly(x, y)

        # Small natural pause before clicking
        time.sleep(self.config.click_delay)

        # Ensure target window has focus
        if x is not None and y is not None and HAS_WIN32:
            try:
                hwnd_target = win32gui.WindowFromPoint((x, y))
                if hwnd_target:
                    root_hwnd = win32gui.GetAncestor(hwnd_target, 2)
                    if root_hwnd and root_hwnd != win32gui.GetForegroundWindow():
                        win32gui.SetForegroundWindow(root_hwnd)
                        time.sleep(0.03)
            except Exception:
                pass

        for c in range(clicks):
            pyautogui.mouseDown(button=button)
            time.sleep(0.025)  # Fast, crisp, reliable human button-press duration
            pyautogui.mouseUp(button=button)
            if c < clicks - 1:
                time.sleep(interval)

        logger.log("MOUSE_CLICKED", {"button": button, "clicks": clicks, "x": x, "y": y})

        # Small pause after clicking
        time.sleep(self.config.action_delay)

    def double_click(self, x: Optional[int] = None, y: Optional[int] = None):
        """Perform double click at (x, y)."""
        self.click(x, y, button="left", clicks=2, interval=self.config.double_click_interval)

    def right_click(self, x: Optional[int] = None, y: Optional[int] = None):
        """Perform right click at (x, y)."""
        self.click(x, y, button="right", clicks=1)

    def drag(
        self,
        start_x: int,
        start_y: int,
        end_x: int,
        end_y: int,
        duration: Optional[float] = None,
        button: str = "left",
    ):
        """Smoothly drag from (start_x, start_y) to (end_x, end_y)."""
        duration = duration or self.config.drag_duration
        self.move_mouse_smoothly(start_x, start_y)
        time.sleep(self.config.click_delay)

        pyautogui.mouseDown(button=button)
        try:
            self.move_mouse_smoothly(end_x, end_y, duration=duration)
            time.sleep(0.05)
        finally:
            pyautogui.mouseUp(button=button)

        logger.log("MOUSE_DRAGGED", {"from": (start_x, start_y), "to": (end_x, end_y)})
        time.sleep(self.config.action_delay)

    def scroll(self, clicks: int, x: Optional[int] = None, y: Optional[int] = None):
        """Scroll vertical wheel at coordinate."""
        if x is not None and y is not None:
            self.move_mouse_smoothly(x, y)
        pyautogui.scroll(clicks)
        logger.log("MOUSE_SCROLLED", {"clicks": clicks, "x": x, "y": y})
        time.sleep(self.config.action_delay)


# Global mouse controller instance
mouse = MouseController()
