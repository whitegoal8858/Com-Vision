import datetime
import json
import os
import threading
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional
from app.agent.state import ExperienceTier
from app.logging.logger import logger

DATA_DIR = Path("data/memory")
EXPERIENCES_FILE = DATA_DIR / "experiences.json"


class ExperienceStore:
    """
    Structured Persistent Experience Store.
    Records every action trajectory, screen transitions, verification outcomes,
    and classifies experiences by quality tiers (HIGH_VALUE_SUCCESS, HUMAN_CORRECTION, FAILURE).
    """

    def __init__(self, storage_file: Path = EXPERIENCES_FILE):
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
            logger.warning(f"Failed to load experiences: {e}")
            return []

    def _save_all(self, experiences: List[Dict[str, Any]]):
        try:
            temp_file = self.storage_file.with_suffix(".tmp")
            with open(temp_file, "w", encoding="utf-8") as f:
                json.dump(experiences, f, indent=2, ensure_ascii=False)
            os.replace(temp_file, self.storage_file)
        except Exception as e:
            logger.error(f"Failed to persist experiences: {e}")

    def record_experience(
        self,
        task: str,
        application: str,
        action: Dict[str, Any],
        target: Optional[str],
        confidence: float,
        expected_result: Optional[str],
        verification_result: Dict[str, Any],
        screen_state_before: str = "",
        screen_state_after: str = "",
        human_feedback: Optional[str] = None,
        error_type: Optional[str] = None,
        correction: Optional[Dict[str, Any]] = None,
        quality_tier: Optional[ExperienceTier] = None,
    ) -> Dict[str, Any]:
        """Record an experience entry with quality classification."""
        if quality_tier is None:
            if human_feedback and "wrong" in human_feedback.lower():
                quality_tier = ExperienceTier.HUMAN_CORRECTION
            elif not verification_result.get("success", True):
                quality_tier = ExperienceTier.FAILURE
            elif confidence >= 0.90 and verification_result.get("success", True):
                quality_tier = ExperienceTier.HIGH_VALUE_SUCCESS
            else:
                quality_tier = ExperienceTier.NORMAL_SUCCESS

        record = {
            "id": f"exp_{uuid.uuid4().hex[:8]}",
            "task": task,
            "timestamp": datetime.datetime.now().isoformat(),
            "application": application,
            "screen_state_before": screen_state_before,
            "action": action,
            "target": target or "",
            "confidence": round(confidence, 3),
            "expected_result": expected_result or "",
            "screen_state_after": screen_state_after,
            "verification_result": verification_result,
            "human_feedback": human_feedback,
            "error_type": error_type,
            "correction": correction,
            "quality_tier": quality_tier.value if isinstance(quality_tier, ExperienceTier) else str(quality_tier),
        }

        with self._lock:
            all_exp = self._load_all()
            all_exp.append(record)
            # Retain last 2000 records to maintain responsiveness
            if len(all_exp) > 2000:
                all_exp = all_exp[-2000:]
            self._save_all(all_exp)

        logger.info(f"Recorded experience [{record['id']}] for task '{task}' ({record['quality_tier']})")
        return record

    def get_recent_experiences(self, limit: int = 50) -> List[Dict[str, Any]]:
        with self._lock:
            all_exp = self._load_all()
            return all_exp[-limit:]

    def find_experiences_by_task(self, query: str, limit: int = 10) -> List[Dict[str, Any]]:
        q = query.lower()
        with self._lock:
            all_exp = self._load_all()
            matches = [
                exp for exp in reversed(all_exp)
                if q in exp.get("task", "").lower() or q in exp.get("target", "").lower()
            ]
            return matches[:limit]

    def count(self) -> int:
        with self._lock:
            return len(self._load_all())


# Global singleton
experience_store = ExperienceStore()
