import datetime
import threading
import time
from typing import Any, Callable, Dict, List, Optional
from PIL import Image
import pyautogui
from app.actions.desktop import desktop
from app.agent.state import ActionType, AgentAction, ExperienceTier, TaskState
from app.logging.logger import logger
from app.memory.experience_store import experience_store
from app.memory.mistake_memory import mistake_memory
from app.memory.success_memory import success_memory
from app.perception.ocr import ocr
from app.perception.screenshot import screen


class LearningManager:
    """
    Manages Learning / Teaching Mode, Demonstration Recording,
    and Human Corrections ('Take Control' / 'Resume AI').
    """

    def __init__(self):
        self.is_teaching_mode: bool = False
        self.is_taking_control: bool = False
        self._demonstration_steps: List[Dict[str, Any]] = []
        self._last_screen_state: Optional[Image.Image] = None
        self._monitor_thread: Optional[threading.Thread] = None
        self._stop_monitor = threading.Event()

    def enable_learning_mode(self, task_goal: str):
        """Turn on dedicated teaching / demonstration recording mode."""
        self.is_teaching_mode = True
        self._demonstration_steps = []
        self._last_screen_state = screen.capture_full_screen()
        logger.info(f"LEARNING MODE ENABLED for task: '{task_goal}'")

    def disable_learning_mode(self, task_goal: str) -> Optional[Dict[str, Any]]:
        """Turn off learning mode, package recorded demonstrations, and save as reusable skill."""
        self.is_teaching_mode = False
        if not self._demonstration_steps:
            logger.info("Learning mode finished with 0 recorded steps.")
            return None

        app_title = desktop.get_active_window_title() or "Desktop"
        skill = success_memory.record_successful_workflow(
            goal=task_goal,
            application=app_title,
            steps=self._demonstration_steps,
            skill_name=f"Learned: {task_goal[:45]}",
        )
        logger.info(f"Saved {len(self._demonstration_steps)} demonstration steps as learned skill: '{skill['name']}'")
        return skill

    def take_control(self, task_state: TaskState):
        """
        User pauses AI execution and takes manual physical control.
        AI ceases outputs but remains observant.
        """
        from app.agent.human_watcher import human_watcher
        self.is_taking_control = True
        task_state.is_take_control_active = True
        self._demonstration_steps = []
        human_watcher.clear_recorded_steps()
        self._last_screen_state = screen.capture_full_screen()
        logger.info("[TAKE CONTROL] User took manual control. AI outputs halted. Monitoring and recording human demonstration...")

    def resume_ai(self, task_state: TaskState, task_goal: str) -> List[Dict[str, Any]]:
        """
        User returns control back to AI.
        Demonstrated steps are converted into learned guidance and saved to experience store.
        """
        from app.agent.human_watcher import human_watcher
        self.is_taking_control = False
        task_state.is_take_control_active = False

        # Gather steps from watcher
        watcher_steps = human_watcher.finish_demonstration(task_goal)
        all_steps = self._demonstration_steps + watcher_steps

        if all_steps:
            logger.info(f"[RESUME AI] Ingesting {len(all_steps)} human demonstration steps...")
            app_title = desktop.get_active_window_title() or "Desktop"
            for s in all_steps:
                experience_store.record_experience(
                    task=task_goal,
                    application=app_title,
                    action={"type": s.get("action_type", "CLICK"), "target": s.get("target", "Human Action"), "parameters": s.get("parameters", {})},
                    target=s.get("target"),
                    confidence=1.0,
                    expected_result="Human demonstration step completed",
                    verification_result={"success": True, "result": "Demonstrated by human"},
                    quality_tier=ExperienceTier.HUMAN_CORRECTION,
                )

        logger.info("[RESUME AI] AI control resumed with updated experience context.")
        return all_steps

    def record_human_correction(
        self,
        task_goal: str,
        wrong_action: AgentAction,
        correct_action_text: str,
        reason: Optional[str] = None,
        screenshot: Optional[Image.Image] = None,
    ) -> Dict[str, Any]:
        """
        Record instant user correction (e.g. user clicked '[✗ WRONG]').
        Associates wrong prediction with the human-specified correct target/action.
        """
        app_title = desktop.get_active_window_title() or "Desktop"
        scr = screenshot or screen.capture_full_screen()
        ocr_boxes = ocr.extract_text_boxes(scr)
        visual_context = " | ".join([b.text for b in ocr_boxes[:15]])

        # 1. Record in Mistake Memory
        mistake_entry = mistake_memory.record_mistake(
            application=app_title,
            task_type="user_correction",
            task=task_goal,
            target=wrong_action.target,
            mistake=f"Agent planned: {wrong_action.action_type.value} on '{wrong_action.target}'",
            correct_action=correct_action_text,
            reason=reason or f"User flagged wrong action on '{wrong_action.target}'",
            confidence_at_failure=wrong_action.confidence,
            visual_context=visual_context,
            human_correction=True,
        )

        # 2. Record in Experience Store
        experience_store.record_experience(
            task=task_goal,
            application=app_title,
            action=wrong_action.model_dump(),
            target=wrong_action.target,
            confidence=wrong_action.confidence,
            expected_result=wrong_action.expected_state,
            verification_result={"success": False, "result": "User rejected action"},
            human_feedback="WRONG",
            error_type="HumanFlaggedMistake",
            correction={"correct_action": correct_action_text, "reason": reason},
            quality_tier=ExperienceTier.HUMAN_CORRECTION,
        )

        logger.info(f"Human correction logged: Wrong='{wrong_action.target}' -> Correct='{correct_action_text}'")
        return mistake_entry

    def capture_demonstration_step(
        self,
        action_type: str,
        target_name: str,
        parameters: Dict[str, Any],
        expected_state: str = "",
    ):
        """Record an individual demonstrated action with before/after state."""
        step = {
            "order": len(self._demonstration_steps) + 1,
            "action_type": action_type,
            "target": target_name,
            "parameters": parameters,
            "expected_state": expected_state,
            "timestamp": datetime.datetime.now().isoformat(),
        }
        self._demonstration_steps.append(step)
        logger.info(f"Captured demonstration step #{step['order']}: {action_type} -> {target_name}")


# Global singleton
learning_manager = LearningManager()
