import threading
import time
from typing import Any, Callable, Dict, List, Optional
from PIL import Image
import pynput
from app.actions.desktop import desktop
from app.agent.state import ActionType, AgentAction, ExperienceTier, TaskState
from app.logging.logger import logger
from app.memory.success_memory import success_memory
from app.perception.ocr import ocr
from app.perception.screenshot import screen
from app.agent.fine_tuner import fine_tuner


class HumanActivityWatcher:
    """
    Watches for real physical mouse and keyboard inputs from the user.
    - If user moves mouse (beyond jitter), clicks, or types: immediately halts AI.
    - Observes and records human demonstration steps.
    - 5-Second Inactivity Auto-Compilation: Automatically saves and compiles
      the demonstration into a fast skill after 5 seconds of idle.
    """

    def __init__(self, idle_timeout: float = 5.0):
        self.is_ai_acting: bool = False
        self.is_recording: bool = False
        self.idle_timeout: float = idle_timeout
        self.current_goal: str = ""

        self._mouse_listener: Optional[pynput.mouse.Listener] = None
        self._keyboard_listener: Optional[pynput.keyboard.Listener] = None

        self._recorded_steps: List[Dict[str, Any]] = []
        self._typed_buffer: List[str] = []
        self._last_typed_time: float = 0.0

        self._last_mouse_x: int = -1
        self._last_mouse_y: int = -1
        self._last_click_time: float = 0.0
        self._last_click_x: int = -1
        self._last_click_y: int = -1

        self._idle_timer: Optional[threading.Timer] = None

        self._on_take_control_callback: Optional[Callable[[], None]] = None
        self._on_auto_compiled_callback: Optional[Callable[[str, List[Dict[str, Any]]], None]] = None
        self._lock = threading.Lock()

    def set_take_control_callback(self, callback: Callable[[], None]):
        """Set callback to trigger when human takes physical control."""
        self._on_take_control_callback = callback

    def set_auto_compiled_callback(self, callback: Callable[[str, List[Dict[str, Any]]], None]):
        """Set callback invoked when demonstration auto-compiles after 5s inactivity."""
        self._on_auto_compiled_callback = callback

    def start_listening(self, goal: str = ""):
        """Start listening for physical user inputs."""
        if goal:
            self.current_goal = goal

        if self._mouse_listener is not None and self._mouse_listener.is_alive():
            return

        self._mouse_listener = pynput.mouse.Listener(
            on_move=self._on_mouse_move,
            on_click=self._on_mouse_click,
            on_scroll=self._on_mouse_scroll,
        )
        self._keyboard_listener = pynput.keyboard.Listener(
            on_press=self._on_key_press,
        )

        self._mouse_listener.daemon = True
        self._keyboard_listener.daemon = True
        self._mouse_listener.start()
        self._keyboard_listener.start()
        logger.info("[HUMAN WATCHER] Active with mouse move & click detection + 5s idle auto-compile.")

    def stop_listening(self):
        """Stop input listeners and timers."""
        self._cancel_idle_timer()

        if self._mouse_listener:
            try:
                self._mouse_listener.stop()
            except Exception:
                pass
            self._mouse_listener = None

        if self._keyboard_listener:
            try:
                self._keyboard_listener.stop()
            except Exception:
                pass
            self._keyboard_listener = None

    def _cancel_idle_timer(self):
        with self._lock:
            if self._idle_timer:
                try:
                    self._idle_timer.cancel()
                except Exception:
                    pass
                self._idle_timer = None

    def _reset_idle_timer(self):
        """Reset the 5-second inactivity timer during human recording."""
        self._cancel_idle_timer()
        if self.is_recording or self._recorded_steps:
            with self._lock:
                self._idle_timer = threading.Timer(self.idle_timeout, self._on_idle_timeout)
                self._idle_timer.daemon = True
                self._idle_timer.start()

    def _on_idle_timeout(self):
        """Fires when human has not moved mouse or touched keys for 5 seconds."""
        self._flush_typed_buffer()
        if not self._recorded_steps:
            return

        goal = self.current_goal or "Human Demonstrated Workflow"
        logger.info(
            f"[5S IDLE AUTO-COMPILE] Inactivity detected for {self.idle_timeout}s. "
            f"Compiling {len(self._recorded_steps)} demonstration steps into zero-latency skill for: '{goal}'"
        )
        compiled_steps = self.finish_demonstration(goal)

        if self._on_auto_compiled_callback and compiled_steps:
            try:
                self._on_auto_compiled_callback(goal, compiled_steps)
            except Exception as e:
                logger.warning(f"Auto-compiled callback error: {e}")

    def _handle_user_activity(self):
        """Handle physical touch from user."""
        if self._on_take_control_callback:
            try:
                self._on_take_control_callback()
            except Exception as e:
                logger.warning(f"Take control callback error: {e}")

        self.is_recording = True
        self._reset_idle_timer()

    def _flush_typed_buffer(self):
        """Flush any buffered typed characters into a TYPE_TEXT action."""
        with self._lock:
            if not self._typed_buffer:
                return
            text = "".join(self._typed_buffer)
            self._typed_buffer = []

        active_window = desktop.get_active_window_title() or "Desktop"
        step = {
            "action_type": ActionType.TYPE_TEXT.value,
            "target": f"Type '{text}'",
            "parameters": {"text": text},
            "reason": f"Demonstrated by human typing in '{active_window}'",
            "expected_state": f"'{text}' entered",
            "timestamp": time.time(),
        }
        self._recorded_steps.append(step)
        logger.info(f"[RECORDED DEMO] Typed: '{text}' in '{active_window}'")

    def _on_mouse_move(self, x: int, y: int):
        """Intercept physical mouse movements."""
        if self.is_ai_acting:
            return

        # Initialize position
        if self._last_mouse_x < 0 or self._last_mouse_y < 0:
            self._last_mouse_x = x
            self._last_mouse_y = y
            return

        # Check displacement to ignore micro-jitter/sensor noise (> 20 pixels)
        dx = abs(x - self._last_mouse_x)
        dy = abs(y - self._last_mouse_y)
        if dx + dy > 20:
            self._last_mouse_x = x
            self._last_mouse_y = y
            self._handle_user_activity()

    def _on_mouse_click(self, x: int, y: int, button: Any, pressed: bool):
        """Intercept mouse clicks."""
        if not pressed or self.is_ai_acting:
            return

        self._flush_typed_buffer()
        self._handle_user_activity()

        active_window = desktop.get_active_window_title() or "Desktop"

        # Resolve element label under click using OCR
        target_name = f"Element at ({x}, {y})"
        try:
            scr = screen.capture_full_screen()
            crop_box = (max(0, x - 100), max(0, y - 25), min(scr.width, x + 100), min(scr.height, y + 25))
            cropped = scr.crop(crop_box)
            boxes = ocr.extract_text_boxes(cropped)
            if boxes:
                target_name = f"Button/Text '{boxes[0].text}'"
        except Exception:
            pass

        btn_type = ActionType.RIGHT_CLICK if "right" in str(button).lower() else ActionType.CLICK
        now = time.time()

        # Check for rapid double click at same location (< 400ms, < 8px delta)
        if (
            btn_type == ActionType.CLICK
            and now - self._last_click_time < 0.40
            and abs(x - self._last_click_x) < 8
            and abs(y - self._last_click_y) < 8
            and self._recorded_steps
            and self._recorded_steps[-1].get("action_type") == ActionType.CLICK.value
        ):
            self._recorded_steps[-1]["action_type"] = ActionType.DOUBLE_CLICK.value
            self._recorded_steps[-1]["target"] = f"Double Click on {target_name}"
            self._recorded_steps[-1]["expected_state"] = f"'{target_name}' double-click opened"
            self._last_click_time = 0.0
            logger.info(f"[RECORDED DEMO] Promoted to DOUBLE_CLICK on '{target_name}' at ({x}, {y})")
            return

        self._last_click_time = now
        self._last_click_x = x
        self._last_click_y = y

        step = {
            "action_type": btn_type.value,
            "target": target_name,
            "parameters": {"x": int(x), "y": int(y)},
            "reason": f"Demonstrated by human clicking '{target_name}' in '{active_window}'",
            "expected_state": f"'{target_name}' activated",
            "timestamp": now,
        }
        self._recorded_steps.append(step)
        logger.info(f"[RECORDED DEMO] Click on '{target_name}' at ({x}, {y})")

    def _on_mouse_scroll(self, x: int, y: int, dx: int, dy: int):
        """Intercept mouse wheel scroll."""
        if self.is_ai_acting:
            return

        self._flush_typed_buffer()
        self._handle_user_activity()

        step = {
            "action_type": ActionType.SCROLL.value,
            "target": "Mouse Scroll",
            "parameters": {"direction": "up" if dy > 0 else "down", "amount": abs(dy) * 100},
            "reason": "Demonstrated by human scrolling",
            "expected_state": "View scrolled",
            "timestamp": time.time(),
        }
        self._recorded_steps.append(step)

    def _on_key_press(self, key: Any):
        """Intercept keyboard presses."""
        if self.is_ai_acting:
            return

        self._handle_user_activity()

        try:
            # Regular character key
            if hasattr(key, "char") and key.char:
                with self._lock:
                    self._typed_buffer.append(key.char)
                    self._last_typed_time = time.time()
                return
        except Exception:
            pass

        # Special key (Enter, Tab, Backspace, Esc, Win, Arrow keys, etc.)
        self._flush_typed_buffer()
        key_name = str(key).replace("Key.", "").lower()
        if key_name in ("cmd", "cmd_l", "cmd_r", "winleft", "winright"):
            key_name = "win"
        supported_keys = (
            "enter", "tab", "backspace", "esc", "escape", "space", "f5",
            "win", "delete", "up", "down", "left", "right", "home", "end",
            "page_up", "page_down"
        )
        if key_name in supported_keys:
            step = {
                "action_type": ActionType.PRESS_KEY.value,
                "target": f"Key {key_name}",
                "parameters": {"key": key_name},
                "reason": f"Demonstrated by human pressing '{key_name}'",
                "expected_state": f"Key '{key_name}' pressed",
                "timestamp": time.time(),
            }
            self._recorded_steps.append(step)
            logger.info(f"[RECORDED DEMO] Key Press: '{key_name}'")

    def finish_demonstration(self, goal: str) -> List[Dict[str, Any]]:
        """Flush buffer, package recorded steps, fine-tune model, and persist as learned skill."""
        self._cancel_idle_timer()
        self._flush_typed_buffer()
        self.is_recording = False
        steps = list(self._recorded_steps)
        self._recorded_steps.clear()

        if not steps:
            logger.info("[HUMAN WATCHER] No steps recorded during manual control.")
            return []

        active_window = desktop.get_active_window_title() or "Desktop"

        # Fine-tune model, format training dataset JSONL, and save weights & skill
        fine_tuner.train_on_demonstration(
            goal=goal,
            steps=steps,
            application=active_window,
        )

        logger.info(
            f"[FINE-TUNED & COMPILED] Persisted and adapted on {len(steps)} steps for: '{goal}'. "
            f"Future runs will execute instantly without LLM thinking!"
        )
        return steps

    def get_recorded_steps(self) -> List[Dict[str, Any]]:
        self._flush_typed_buffer()
        return list(self._recorded_steps)

    def clear_recorded_steps(self):
        self._cancel_idle_timer()
        with self._lock:
            self._typed_buffer = []
        self._recorded_steps.clear()


# Global singleton
human_watcher = HumanActivityWatcher(idle_timeout=5.0)
