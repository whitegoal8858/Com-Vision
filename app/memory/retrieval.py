from typing import Any, Dict, List, Optional
from app.agent.state import MemoryContext
from app.logging.logger import logger
from app.memory.experience_store import experience_store
from app.memory.mistake_memory import mistake_memory
from app.memory.success_memory import success_memory


class RetrievalEngine:
    """
    Context-Aware Experience Retrieval Engine.
    Retrieves previous successes, failures, and human corrections to guide
    current decision-making and prevent repeating past mistakes.
    """

    def __init__(self):
        self.experiences = experience_store
        self.mistakes = mistake_memory
        self.skills = success_memory

    def retrieve_context(
        self,
        goal: str,
        application: str = "Desktop",
        current_target: Optional[str] = None,
    ) -> MemoryContext:
        """
        Query experience memories to produce a structured MemoryContext for the agent.
        """
        # 1. Retrieve similar past mistakes
        relevant_mistakes = self.mistakes.find_similar_mistakes(
            application=application,
            task=goal,
            target=current_target,
            limit=5,
        )

        # 2. Retrieve matching learned skills
        matching_skills = self.skills.find_matching_skills(
            goal=goal,
            application=application,
            limit=3,
        )

        # 3. Retrieve past successful experiences
        similar_experiences = self.experiences.find_experiences_by_task(goal, limit=5)
        similar_tasks_count = len(similar_experiences) + len(matching_skills)
        known_mistakes_count = len(relevant_mistakes)

        # 4. Synthesize active guidance notes
        guidance_notes: List[str] = []

        if relevant_mistakes:
            for m in relevant_mistakes[:3]:
                note = f"⚠️ [PREVIOUS MISTAKE DETECTED] in '{m['application']}': {m['mistake']}. Correction: {m['correct_action']}"
                guidance_notes.append(note)

        if matching_skills:
            top_skill = matching_skills[0]
            guidance_notes.append(
                f"💡 [LEARNED SKILL AVAILABLE] '{top_skill['name']}' ({len(top_skill['steps'])} proven steps, used {top_skill.get('success_count', 1)} times)."
            )

        context = MemoryContext(
            similar_tasks_count=similar_tasks_count,
            known_mistakes_count=known_mistakes_count,
            past_mistakes=relevant_mistakes,
            relevant_skills=matching_skills,
            guidance_notes=guidance_notes,
        )

        logger.info(
            f"[RETRIEVAL] Goal: '{goal[:40]}' | Found {similar_tasks_count} past experiences, "
            f"{known_mistakes_count} known mistakes"
        )
        return context

    def check_action_risk(
        self,
        action_target: str,
        application: str,
        task: str,
    ) -> Dict[str, Any]:
        """
        Inspect whether an upcoming action matches a known past failure.
        Returns:
            {
                "is_risky": bool,
                "reason": str,
                "required_confidence_boost": float,
                "recommended_correction": str
            }
        """
        similar = self.mistakes.find_similar_mistakes(
            application=application,
            task=task,
            target=action_target,
            limit=1,
        )

        if similar:
            m = similar[0]
            return {
                "is_risky": True,
                "reason": f"Target '{action_target}' previously failed in '{application}' ({m['mistake']}). Reason: {m['reason']}",
                "required_confidence_boost": 0.15,
                "recommended_correction": m.get("correct_action", ""),
            }

        return {
            "is_risky": False,
            "reason": "",
            "required_confidence_boost": 0.0,
            "recommended_correction": "",
        }


# Global singleton
retrieval_engine = RetrievalEngine()
