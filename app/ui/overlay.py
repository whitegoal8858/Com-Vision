import threading
import time
from typing import Any, Optional, Tuple
from app.logging.logger import logger

try:
    import tkinter as tk
    HAS_TK = True
except ImportError:
    HAS_TK = False


class TargetOverlay:
    """Displays a transient transparent outline around the agent's target coordinate."""

    def __init__(self):
        self._root: Optional[Any] = None

    def show_highlight(self, x: int, y: int, width: int = 60, height: int = 40, duration: float = 0.8):
        """Show subtle highlight box around target point in a non-blocking thread."""
        if not HAS_TK:
            return

        def _draw():
            try:
                root = tk.Tk()
                root.overrideredirect(True)
                root.attributes("-topmost", True)
                # Windows transparent background setup
                root.attributes("-alpha", 0.65)
                root.config(bg="red")

                left = max(0, x - width // 2)
                top = max(0, y - height // 2)
                root.geometry(f"{width}x{height}+{left}+{top}")

                frame = tk.Frame(root, bg="yellow", highlightbackground="red", highlightthickness=2)
                frame.pack(fill=tk.BOTH, expand=True)

                root.after(int(duration * 1000), root.destroy)
                root.mainloop()
            except Exception:
                pass

        t = threading.Thread(target=_draw, daemon=True)
        t.start()


# Global overlay instance
overlay = TargetOverlay()
