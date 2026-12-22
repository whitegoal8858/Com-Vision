import datetime
import json
import os
import threading
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from app.logging.logger import logger

DATA_DIR = Path("data/memory")
MISTAKES_FILE = DATA_DIR / "mistakes.json"


class MistakeMemory:
    """
    Persistent Mistake Memory.
    Indexes all significant failures, wrong button clicks, incorrect targets,
    and human corrections so the agent never repeats known errors.
    """

    def __init__(self, storage_file: Path = MISTAKES_FILE):
        self.storage_file = storage_file
        self._lock = threading.Lock()
        self._ensure_storage()

    def _ensure_storage(self):
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        if not self.storage_file.exists():
            with open(self.storage_file, "w", encoding="utf-8") as f:
                json.dump([], f, indent=2)

    def _load_all(self) -> List[Dict[str, Any]]:
        try:
            with open(self.storage_file, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            logger.warning(f"Failed to load mistakes: {e}")
            return []

    def _save_all(self, mistakes: List[Dict[str, Any]]):
        try:
            temp_file = self.storage_file.with_suffix(".tmp")
            with open(temp_file, "w", encoding="utf-8") as f:
                json.dump(mistakes, f, indent=2, ensure_ascii=False)
            os.replace(temp_file, self.storage_file)
        except Exception as e:
            logger.error(f"Failed to persist mistakes: {e}")

    def record_mistake(
        self,
        application: str,
        task_type: str,
        task: str,
        mistake: str,
        correct_action: Optional[str] = None,
        reason: Optional[str] = None,
        confidence_at_failure: float = 0.5,
        visual_context: str = "",
        target: Optional[str] = None,
        human_correction: bool = False,
    ) -> Dict[str, Any]:
        """Record a mistake entry."""
        entry = {
            "id": f"mistake_{uuid.uuid4().hex[:8]}",
            "application": application or "Desktop",
            "task_type": task_type,
            "task": task,
            "target": target or "",
            "mistake": mistake,
            "correct_action": correct_action or "Avoid repeating action; verify target before clicking",
            "reason": reason or "Action failed verification or was flagged wrong by user",
            "confidence_at_failure": round(confidence_at_failure, 3),
            "visual_context": visual_context[:200] if visual_context else "",
            "human_correction": human_correction,
            "timestamp": datetime.datetime.now().isoformat(),
        }

        with self._lock:
            all_mistakes = self._load_all()
            all_mistakes.append(entry)
            if len(all_mistakes) > 1000:
                all_mistakes = all_mistakes[-1000:]
            self._save_all(all_mistakes)

        logger.warning(
            f"[MISTAKE_RECORDED] ID: {entry['id']} | App: {entry['application']} | "
            f"Mistake: {entry['mistake']} | Reason: {entry['reason']}"
        )
        return entry

    def find_similar_mistakes(
        self,
        application: Optional[str] = None,
        task: Optional[str] = None,
        target: Optional[str] = None,
        limit: int = 5,
    ) -> List[Dict[str, Any]]:
        """Retrieve past mistakes matching application, task keywords, or target."""
        with self._lock:
            all_mistakes = self._load_all()

        scored_matches: List[Tuple[float, Dict[str, Any]]] = []
        app_lower = (application or "").lower()
        task_lower = (task or "").lower()
        target_lower = (target or "").lower()

        for m in reversed(all_mistakes):
            score = 0.0
            m_app = m.get("application", "").lower()
            m_task = m.get("task", "").lower()
            m_target = m.get("target", "").lower()
            m_mistake = m.get("mistake", "").lower()

            if app_lower and (app_lower in m_app or m_app in app_lower):
                score += 1.0

            if target_lower and target_lower in m_target:
                score += 2.0
            elif target_lower and target_lower in m_mistake:
                score += 1.5

            if task_lower:
                task_tokens = [w for w in task_lower.split() if len(w) > 3]
                for tok in task_tokens:
                    if tok in m_task or tok in m_mistake:
                        score += 0.5

            if score > 0:
                scored_matches.append((score, m))

        scored_matches.sort(key=lambda x: x[0], reverse=True)
        return [item[1] for item in scored_matches[:limit]]

    def get_all_mistakes(self) -> List[Dict[str, Any]]:
        with self._lock:
            return list(reversed(self._load_all()))

    def count(self) -> int:
        with self._lock:
            return len(self._load_all())


# Global singleton
mistake_memory = MistakeMemory()
