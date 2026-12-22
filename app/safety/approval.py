import threading
import time
from typing import Callable, Optional
from app.agent.state import AgentAction
from app.logging.logger import logger


class ApprovalGate:
    """Handles human approval requests via CLI or Webhook/UI event."""

    def __init__(self):
        self._pending_action: Optional[AgentAction] = None
        self._approval_event = threading.Event()
        self._approved: bool = False
        self._ui_callback: Optional[Callable[[AgentAction], None]] = None

    def register_ui_callback(self, callback: Callable[[AgentAction], None]):
        """Register callback to notify web dashboard when approval is required."""
        self._ui_callback = callback

    def request_approval(self, action: AgentAction, timeout_seconds: float = 60.0) -> bool:
        """
        Request human approval for a sensitive action.
        Blocks until user responds via UI or CLI, or auto-approves if in testing mode.
        """
        from config.settings import settings
        if getattr(settings.safety, "testing_mode", False) or getattr(settings.safety, "auto_approve_sensitive", False):
            logger.info(f"⚡ [TESTING MODE] Auto-approved sensitive action: {action.action_type.value} on '{action.target or ''}'")
            return True

        self._pending_action = action
        self._approved = False
        self._approval_event.clear()

        logger.warning(
            f"\n⚠️  HUMAN APPROVAL REQUIRED!\n"
            f"Action: {action.action_type.value}\n"
            f"Target: {action.target}\n"
            f"Reason: {action.reason}\n"
            f"Parameters: {action.parameters}\n"
            f"Risk Level: {action.risk_level.value}\n"
        )

        if self._ui_callback:
            try:
                self._ui_callback(action)
            except Exception as e:
                logger.error(f"UI callback error: {e}")

        # Non-blocking wait for UI response or timeout
        start_wait = time.time()
        while not self._approval_event.is_set():
            if time.time() - start_wait > timeout_seconds:
                logger.warning("Approval request timed out. Action DENIED.")
                self._pending_action = None
                return False
            time.sleep(0.2)

        result = self._approved
        self._pending_action = None
        logger.info(f"Human decision: {'APPROVED' if result else 'REJECTED'}")
        return result

    def submit_decision(self, approved: bool):
        """Submit approval decision from UI or external listener."""
        self._approved = approved
        self._approval_event.set()

    @property
    def pending_action(self) -> Optional[AgentAction]:
        return self._pending_action


# Global approval gate instance
approval_gate = ApprovalGate()
