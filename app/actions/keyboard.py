import random
import time
from typing import List, Optional, Union
import pyautogui
import pyperclip
from config.settings import settings
from app.logging.logger import logger


class KeyboardController:
    """Controls the real Windows keyboard with realistic human-like typing and hotkeys."""

    def __init__(self):
        self.config = settings.keyboard

    def type_text(self, text: str, human_like: bool = True, use_clipboard_for_long: bool = True):
        """
        Type text on active desktop window.
        Uses human-like delays for natural feel, or clipboard paste for long texts.
        """
        if not text:
            return

        # Avoid false corner failsafe if cursor is at (0, 0)
        try:
            if pyautogui.position() == (0, 0):
                pyautogui.moveTo(100, 100, _pause=False)
        except Exception:
            pass

        # If text is long (>60 chars) or contains complex unicode/newlines, paste it for reliability
        if use_clipboard_for_long and (len(text) > 60 or any(ord(c) > 127 or c == "\n" for c in text)):
            old_clip = ""
            try:
                old_clip = pyperclip.paste()
            except Exception:
                pass

            pyperclip.copy(text)
            time.sleep(0.05)
            pyautogui.hotkey("ctrl", "v")
            logger.log("KEYBOARD_PASTED", {"length": len(text)})
            time.sleep(0.1)
            return

        burst_count = 0
        burst_limit = random.randint(3, 6)

        for char in text:
            pyautogui.write(char)
            if human_like:
                base_delay = self.config.typing_delay
                burst_count += 1

                if char in [" ", "-", "_"]:
                    # Word boundary: natural slight human pause
                    time.sleep(base_delay + random.uniform(0.020, 0.040))
                    burst_count = 0
                    burst_limit = random.randint(3, 6)
                elif char in [".", ",", "!", "?", "\n"]:
                    # Punctuation pause
                    time.sleep(base_delay + random.uniform(0.035, 0.060))
                    burst_count = 0
                    burst_limit = random.randint(3, 6)
                elif burst_count >= burst_limit:
                    # Subtle natural hesitation between letter clusters
                    time.sleep(base_delay + random.uniform(0.015, 0.028))
                    burst_count = 0
                    burst_limit = random.randint(3, 6)
                else:
                    # Fluid rapid typing inside word cluster (~75-90 WPM)
                    time.sleep(base_delay + random.uniform(0.005, 0.015))

        logger.log("KEYBOARD_TYPED", {"text_preview": text[:30] + ("..." if len(text) > 30 else "")})

    def press_key(self, key: str, presses: int = 1, interval: float = 0.03):
        """Press a specific key like 'enter', 'tab', 'esc', 'backspace'."""
        pyautogui.press(key, presses=presses, interval=interval)
        logger.log("KEY_PRESSED", {"key": key, "presses": presses})
        time.sleep(self.config.hotkey_delay)

    def hotkey(self, *keys: str):
        """Execute a key combination, e.g. ('ctrl', 'c') or ('alt', 'tab')."""
        pyautogui.hotkey(*keys)
        logger.log("HOTKEY_PRESSED", {"keys": list(keys)})
        time.sleep(self.config.hotkey_delay)

    def select_all(self):
        self.hotkey("ctrl", "a")

    def copy(self) -> str:
        self.hotkey("ctrl", "c")
        time.sleep(0.05)
        try:
            return pyperclip.paste()
        except Exception:
            return ""

    def paste(self, text: Optional[str] = None):
        if text is not None:
            pyperclip.copy(text)
            time.sleep(0.05)
        self.hotkey("ctrl", "v")


# Global keyboard controller instance
keyboard = KeyboardController()
