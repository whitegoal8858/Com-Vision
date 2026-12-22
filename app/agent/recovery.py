import time
from typing import Any, Dict, List, Optional
from PIL import Image
from app.actions.desktop import desktop
from app.actions.keyboard import keyboard
from app.agent.state import ActionType, AgentAction, RiskLevel, TaskState
from app.logging.logger import logger
from app.perception.ocr import ocr
from app.perception.ui_detection import ui_detector
from app.perception.vision import vision


class RecoveryManager:
    """Manages failure recovery, popup handling, and alternative perception retries."""

    POPUP_COMMON_DISMISS = ["accept", "agree", "ok", "got it", "close", "dismiss", "continue"]

    def __init__(self, max_retries: int = 3):
        self.max_retries = max_retries

    def handle_failure(
        self,
        failed_action: AgentAction,
        task_state: TaskState,
        current_screen: Image.Image,
    ) -> Optional[AgentAction]:
        """
        Evaluate failed action and attempt an intelligent recovery strategy:
        1. Check for unexpected dialogs or popups
        2. Try alternative OCR location
        3. Try UI automation control
        4. Reassess or wait with backoff
        """
        task_state.attempt_count += 1
        logger.warning(
            f"Action failed verification: {failed_action.action_type.value} on '{failed_action.target}'. "
            f"Attempt {task_state.attempt_count}/{self.max_retries}"
        )

        if task_state.attempt_count >= self.max_retries:
            logger.error("Max retries exceeded for this step. Reassessing task or aborting.")
            return None

        # Strategy 1: Check if an unexpected modal/popup appeared (e.g. cookie dialog, update notice)
        popup_dismiss = self.detect_and_handle_popup(current_screen)
        if popup_dismiss:
            return popup_dismiss

        # Strategy 2: If target was an element/text, re-locate via OCR
        if failed_action.target:
            ocr_match = ocr.find_text(failed_action.target, current_screen)
            if ocr_match:
                cx, cy = ocr_match.center
                logger.info(f"Recovery found target '{failed_action.target}' via OCR at ({cx}, {cy})")
                return AgentAction(
                    action_type=ActionType.CLICK,
                    target=failed_action.target,
                    parameters={"x": cx, "y": cy},
                    reason=f"Recovery: Re-located target '{failed_action.target}' via OCR",
                    confidence=0.85,
                    requires_verification=True,
                )

        # Strategy 3: Check UI Automation controls
        if failed_action.target:
            control = ui_detector.find_control(failed_action.target)
            if control:
                cx, cy = control.center
                logger.info(f"Recovery found control '{control.name}' via UI Automation at ({cx}, {cy})")
                return AgentAction(
                    action_type=ActionType.CLICK,
                    target=control.name,
                    parameters={"x": cx, "y": cy},
                    reason=f"Recovery: Re-located via UI Automation control '{control.name}'",
                    confidence=0.88,
                    requires_verification=True,
                )

        # Strategy 4: Fallback gentle wait and retry
        backoff_seconds = 1.0 * task_state.attempt_count
        time.sleep(backoff_seconds)
        return AgentAction(
            action_type=ActionType.WAIT,
            target="Recovery Pause",
            parameters={"seconds": backoff_seconds},
            reason=f"Waiting for UI stabilization (attempt {task_state.attempt_count})",
            confidence=0.70,
        )

    def detect_and_handle_popup(self, current_screen: Image.Image) -> Optional[AgentAction]:
        """Detect and return action to dismiss routine, safe popups."""
        for kw in self.POPUP_COMMON_DISMISS:
            box = ocr.find_text(kw, current_screen)
            if box and box.confidence > 0.80:
                cx, cy = box.center
                logger.info(f"Detected popup button '{box.text}' at ({cx}, {cy}). Attempting safe dismissal.")
                return AgentAction(
                    action_type=ActionType.CLICK,
                    target=f"Popup Dismiss: {box.text}",
                    parameters={"x": cx, "y": cy},
                    reason="Dismissing unexpected overlay popup to unblock main workflow",
                    confidence=0.90,
                    requires_verification=True,
                    risk_level=RiskLevel.SAFE,
                )
        return None
