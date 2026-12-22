import datetime
import json
import os
import threading
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from app.logging.logger import logger

DATA_DIR = Path("data/memory")
SKILLS_FILE = DATA_DIR / "skills.json"


class SuccessMemory:
    """
    Persistent Success & Skill Memory.
    Stores verified successful procedures as reusable semantic skills
    (rather than hardcoded pixel coordinates) to survive UI changes and layout variations.
    """

    def __init__(self, storage_file: Path = SKILLS_FILE):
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
            logger.warning(f"Failed to load skills: {e}")
            return []

    def _save_all(self, skills: List[Dict[str, Any]]):
        try:
            temp_file = self.storage_file.with_suffix(".tmp")
            with open(temp_file, "w", encoding="utf-8") as f:
                json.dump(skills, f, indent=2, ensure_ascii=False)
            os.replace(temp_file, self.storage_file)
        except Exception as e:
            logger.error(f"Failed to persist skills: {e}")

    def record_successful_workflow(
        self,
        goal: str,
        application: str,
        steps: List[Dict[str, Any]],
        skill_name: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Record or update a learned semantic skill workflow."""
        s_name = skill_name or goal[:60]
        cleaned_steps = []
        for i, s in enumerate(steps):
            # Extract semantic representations while preserving concrete execution parameters (including x, y)
            raw_params = dict(s.get("parameters", s.get("params", {})))
            cleaned_steps.append({
                "step_order": i + 1,
                "action_type": s.get("action_type") or s.get("type", "UNKNOWN"),
                "semantic_target": s.get("target") or s.get("semantic_target") or "",
                "expected_state": s.get("expected_state") or s.get("expected") or "",
                "parameters": raw_params,
            })

        with self._lock:
            all_skills = self._load_all()
            # Check if skill already exists
            existing = next((sk for sk in all_skills if sk.get("goal_pattern", "").lower() == goal.lower()), None)
            if existing:
                existing["success_count"] = existing.get("success_count", 1) + 1
                existing["last_success"] = datetime.datetime.now().isoformat()
                existing["steps"] = cleaned_steps
                self._save_all(all_skills)
                logger.info(f"Updated skill '{existing['name']}' (count={existing['success_count']})")
                return existing

            skill_entry = {
                "id": f"skill_{uuid.uuid4().hex[:8]}",
                "name": s_name,
                "goal_pattern": goal,
                "application": application or "Desktop",
                "steps": cleaned_steps,
                "success_count": 1,
                "created_at": datetime.datetime.now().isoformat(),
                "last_success": datetime.datetime.now().isoformat(),
            }
            all_skills.append(skill_entry)
            self._save_all(all_skills)

        logger.info(f"Learned new reusable semantic skill [{skill_entry['id']}]: '{s_name}' ({len(cleaned_steps)} steps)")
        return skill_entry

    def find_matching_skills(
        self,
        goal: str,
        application: Optional[str] = None,
        limit: int = 3,
    ) -> List[Dict[str, Any]]:
        """Retrieve skills matching goal keywords and application context."""
        with self._lock:
            all_skills = self._load_all()

        goal_clean = goal.lower().strip()
        goal_words = set([w.lower() for w in goal.split() if len(w) > 2])
        scored: List[Tuple[float, Dict[str, Any]]] = []

        for sk in all_skills:
            score = 0.0
            pattern = sk.get("goal_pattern", "").lower().strip()
            
            # Direct match bonuses
            if pattern == goal_clean:
                score += 10.0
            elif pattern in goal_clean or goal_clean in pattern:
                score += 5.0

            pattern_words = set([w.lower() for w in pattern.split() if len(w) > 2])
            overlap = len(goal_words.intersection(pattern_words))
            if overlap > 0:
                score += overlap * 2.0
            if application and application.lower() in sk.get("application", "").lower():
                score += 1.5

            if str(sk.get("name", "")).startswith("Human Demonstrated:"):
                score += 4.0

            if score > 1.0:
                scored.append((score, sk))

        scored.sort(key=lambda x: x[0], reverse=True)
        return [item[1] for item in scored[:limit]]

    def get_all_skills(self) -> List[Dict[str, Any]]:
        with self._lock:
            return list(self._load_all())

    def count(self) -> int:
        with self._lock:
            return len(self._load_all())


# Global singleton
success_memory = SuccessMemory()
