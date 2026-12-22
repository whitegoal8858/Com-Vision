import json
import logging
import os
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional
from PIL import Image
from rich.console import Console
from rich.logging import RichHandler

console = Console()


class AgentLogger:
    """Structured logger with replay recording and privacy controls."""

    def __init__(self, log_level: str = "INFO", replay_mode: bool = True, replay_dir: str = "replays"):
        self.log_level = getattr(logging, log_level.upper(), logging.INFO)
        self.replay_mode = replay_mode
        self.replay_base = Path(replay_dir)
        self.current_session_dir: Optional[Path] = None
        self.session_id: str = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.step_counter: int = 0

        # Setup standard python logger with Rich formatting
        self.logger = logging.getLogger("AIComputerAgent")
        self.logger.setLevel(self.log_level)
        self.logger.handlers.clear()

        rich_handler = RichHandler(
            console=console,
            show_time=True,
            show_path=False,
            rich_tracebacks=True,
        )
        formatter = logging.Formatter("[%(asctime)s] %(message)s", datefmt="%H:%M:%S")
        rich_handler.setFormatter(formatter)
        self.logger.addHandler(rich_handler)

        if self.replay_mode:
            self._init_replay_session()

    def _init_replay_session(self):
        """Initialize replay session folder."""
        self.current_session_dir = self.replay_base / f"session_{self.session_id}"
        self.current_session_dir.mkdir(parents=True, exist_ok=True)
        (self.current_session_dir / "screenshots").mkdir(exist_ok=True)

    def log(self, event_type: str, details: Optional[Dict[str, Any]] = None):
        """Log a structured event."""
        detail_str = ""
        if details:
            items = [f"{k}={v}" for k, v in details.items() if v is not None]
            detail_str = f" | {', '.join(items)}" if items else ""

        msg = f"{event_type.upper()}{detail_str}"
        self.logger.info(msg)

        # Write to JSONL if replay mode enabled
        if self.replay_mode and self.current_session_dir:
            log_file = self.current_session_dir / "events.jsonl"
            record = {
                "timestamp": datetime.now().isoformat(),
                "event": event_type,
                "details": details or {},
            }
            try:
                with open(log_file, "a", encoding="utf-8") as f:
                    f.write(json.dumps(record, ensure_ascii=False) + "\n")
            except Exception as e:
                self.logger.warning(f"Could not append to JSONL log: {e}")

    def info(self, msg: str):
        self.logger.info(msg)

    def warning(self, msg: str):
        self.logger.warning(msg)

    def error(self, msg: str):
        self.logger.error(msg)

    def save_replay_step(
        self,
        action: Dict[str, Any],
        before_img: Optional[Image.Image] = None,
        after_img: Optional[Image.Image] = None,
        ocr_result: Optional[Any] = None,
        targets: Optional[Any] = None,
        confidence: float = 1.0,
        verification: Optional[Dict[str, Any]] = None,
    ):
        """Save full replay record for debugging."""
        if not self.replay_mode or not self.current_session_dir:
            return

        self.step_counter += 1
        step_id = f"step_{self.step_counter:03d}"
        img_dir = self.current_session_dir / "screenshots"

        before_path = None
        after_path = None

        if before_img:
            before_file = img_dir / f"{step_id}_before.png"
            before_img.save(before_file, format="PNG")
            before_path = str(before_file.relative_to(self.current_session_dir))

        if after_img:
            after_file = img_dir / f"{step_id}_after.png"
            after_img.save(after_file, format="PNG")
            after_path = str(after_file.relative_to(self.current_session_dir))

        replay_record = {
            "step": self.step_counter,
            "timestamp": datetime.now().isoformat(),
            "action": action,
            "before_screenshot": before_path,
            "after_screenshot": after_path,
            "ocr_result": ocr_result,
            "detected_targets": targets,
            "confidence": confidence,
            "verification": verification,
        }

        step_file = self.current_session_dir / "replay_steps.jsonl"
        with open(step_file, "a", encoding="utf-8") as f:
            f.write(json.dumps(replay_record, ensure_ascii=False) + "\n")

    def cleanup_old_sessions(self, max_days: int = 7):
        """Retain sessions up to max_days, delete older ones for privacy."""
        if not self.replay_base.exists():
            return
        now = datetime.now()
        for session_folder in self.replay_base.glob("session_*"):
            if session_folder.is_dir():
                mtime = datetime.fromtimestamp(session_folder.stat().st_mtime)
                if (now - mtime).days > max_days:
                    try:
                        shutil.rmtree(session_folder)
                    except Exception:
                        pass


# Global logger instance
logger = AgentLogger()
