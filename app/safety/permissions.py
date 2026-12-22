from typing import List, Tuple
from app.agent.state import ActionType, AgentAction, RiskLevel
from config.settings import settings


class PermissionManager:
    """Classifies actions and interruptions into risk tiers."""

    SENSITIVE_KEYWORDS = [
        "delete", "remove", "format", "password", "credit", "card", "pay",
        "purchase", "buy", "transfer", "bank", "send email", "submit payment",
        "shutdown", "restart", "install", "uninstall"
    ]

    DANGEROUS_ACTIONS = [
        "format_disk", "delete_file", "financial_transaction", "change_password", "purchase"
    ]

    def __init__(self):
        self.config = settings.safety

    def assess_risk(self, action: AgentAction) -> RiskLevel:
        """Evaluate the risk tier of a planned agent action."""
        text_context = f"{action.action_type.value} {action.target or ''} {str(action.parameters)} {action.reason}".lower()

        # Check dangerous
        for danger in self.DANGEROUS_ACTIONS:
            if danger in text_context or action.parameters.get("action_name") == danger:
                return RiskLevel.DANGEROUS

        # Check sensitive
        for kw in self.SENSITIVE_KEYWORDS:
            if kw in text_context:
                return RiskLevel.SENSITIVE

        # Actions that are naturally safe
        safe_types = [
            ActionType.CLICK,
            ActionType.DOUBLE_CLICK,
            ActionType.RIGHT_CLICK,
            ActionType.MOVE_MOUSE,
            ActionType.SCROLL,
            ActionType.WAIT,
            ActionType.OPEN_APPLICATION,
            ActionType.FOCUS_WINDOW,
            ActionType.NAVIGATE_BROWSER,
            ActionType.SCREENSHOT,
            ActionType.COMPLETE_TASK,
        ]

        if action.action_type in safe_types:
            return RiskLevel.SAFE

        if action.action_type == ActionType.TYPE_TEXT:
            typed_text = str(action.parameters.get("text", "")).lower()
            if any(kw in typed_text for kw in ["password", "secret", "cvv", "pin"]):
                return RiskLevel.SENSITIVE
            return RiskLevel.SAFE

        return RiskLevel.UNKNOWN

    def requires_approval(self, action: AgentAction) -> bool:
        """Determine if an action requires explicit human confirmation."""
        if not self.config.require_approval_for_sensitive_actions:
            return False

        risk = self.assess_risk(action)
        action.risk_level = risk
        return risk in [RiskLevel.SENSITIVE, RiskLevel.DANGEROUS]


# Global permission manager instance
permissions = PermissionManager()
