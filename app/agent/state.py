from enum import Enum
from typing import Any, Dict, List, Optional, Tuple
from pydantic import BaseModel, Field


class AgentStatus(str, Enum):
    IDLE = "IDLE"
    OBSERVING = "OBSERVING"
    PLANNING = "PLANNING"
    ACTION_READY = "ACTION_READY"
    EXECUTING = "EXECUTING"
    VERIFYING = "VERIFYING"
    RECOVERING = "RECOVERING"
    WAITING_FOR_USER = "WAITING_FOR_USER"
    LEARNING = "LEARNING"
    RUNNING = "RUNNING"  # General active state alias
    PAUSED = "PAUSED"
    WAITING_APPROVAL = "WAITING_APPROVAL"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    STOPPED = "STOPPED"


class ActionType(str, Enum):
    CLICK = "CLICK"
    DOUBLE_CLICK = "DOUBLE_CLICK"
    RIGHT_CLICK = "RIGHT_CLICK"
    MOVE_MOUSE = "MOVE_MOUSE"
    TYPE_TEXT = "TYPE_TEXT"
    PRESS_KEY = "PRESS_KEY"
    HOTKEY = "HOTKEY"
    SCROLL = "SCROLL"
    DRAG = "DRAG"
    WAIT = "WAIT"
    OPEN_APPLICATION = "OPEN_APPLICATION"
    FOCUS_WINDOW = "FOCUS_WINDOW"
    NAVIGATE_BROWSER = "NAVIGATE_BROWSER"
    SELECT_TEXT = "SELECT_TEXT"
    COPY = "COPY"
    PASTE = "PASTE"
    SCREENSHOT = "SCREENSHOT"
    COMPLETE_TASK = "COMPLETE_TASK"
    FAIL_TASK = "FAIL_TASK"


class RiskLevel(str, Enum):
    SAFE = "SAFE"
    UNKNOWN = "UNKNOWN"
    SENSITIVE = "SENSITIVE"
    DANGEROUS = "DANGEROUS"


class ExperienceTier(str, Enum):
    HIGH_VALUE_SUCCESS = "HIGH_VALUE_SUCCESS"
    NORMAL_SUCCESS = "NORMAL_SUCCESS"
    UNCERTAIN = "UNCERTAIN"
    FAILURE = "FAILURE"
    HUMAN_CORRECTION = "HUMAN_CORRECTION"


class TargetCandidate(BaseModel):
    name: str
    bbox: Tuple[int, int, int, int]
    confidence: float = Field(default=0.85, ge=0.0, le=1.0)
    source: str = "vision+ocr"
    safe_click_point: Tuple[int, int]
    element_type: str = "element"


class StructuredObservation(BaseModel):
    application: str = "Desktop"
    window_title: str = ""
    elements: List[Dict[str, Any]] = Field(default_factory=list)
    ocr_text: str = ""
    cursor_pos: Tuple[int, int] = (0, 0)
    previous_action: Optional[Dict[str, Any]] = None
    previous_expected_state: Optional[str] = None
    visual_hash: Optional[str] = None


class MemoryContext(BaseModel):
    similar_tasks_count: int = 0
    known_mistakes_count: int = 0
    past_mistakes: List[Dict[str, Any]] = Field(default_factory=list)
    relevant_skills: List[Dict[str, Any]] = Field(default_factory=list)
    guidance_notes: List[str] = Field(default_factory=list)


class AgentAction(BaseModel):
    action_type: ActionType
    target: Optional[str] = Field(default=None, description="Descriptive target or element name")
    parameters: Dict[str, Any] = Field(default_factory=dict, description="Action arguments (e.g. x, y, text, key)")
    reason: str = Field(default="", description="Brief reasoning for this action")
    thought: Optional[str] = Field(default=None, description="Human-like rapid chain-of-thought analysis")
    confidence: float = Field(default=0.85, ge=0.0, le=1.0)
    requires_verification: bool = Field(default=True)
    expected_state: Optional[str] = Field(default=None, description="Expected outcome after execution")
    risk_level: RiskLevel = Field(default=RiskLevel.SAFE)
    target_candidate: Optional[TargetCandidate] = None


class StepRecord(BaseModel):
    step_number: int
    action: AgentAction
    timestamp: str
    verified: bool = False
    verification_details: str = ""
    details: str = ""
    feedback: str = ""
    error: Optional[str] = None


class TaskState(BaseModel):
    goal: str
    status: AgentStatus = AgentStatus.IDLE
    completed_steps: List[str] = Field(default_factory=list)
    step_history: List[StepRecord] = Field(default_factory=list)
    current_step: Optional[str] = None
    last_thought: Optional[str] = None
    last_feedback: Optional[str] = None
    next_expected_state: Optional[str] = None
    attempt_count: int = 0
    max_attempts_per_step: int = 3
    overall_confidence: float = 1.0
    pending_approval_action: Optional[AgentAction] = None
    final_result: Optional[str] = None
    memory_context: MemoryContext = Field(default_factory=MemoryContext)
    is_take_control_active: bool = False
    is_learning_mode_active: bool = False

    def get_confidence_category(self) -> str:
        if self.overall_confidence >= 0.90:
            return "Very confident"
        elif self.overall_confidence >= 0.75:
            return "Confident"
        elif self.overall_confidence >= 0.50:
            return "Uncertain"
        else:
            return "Low confidence - Risky"

    def get_confidence_tier(self) -> str:
        if self.overall_confidence >= 0.95:
            return "VERY HIGH"
        elif self.overall_confidence >= 0.85:
            return "HIGH"
        elif self.overall_confidence >= 0.70:
            return "MEDIUM"
        elif self.overall_confidence >= 0.50:
            return "LOW"
        else:
            return "RISKY - DO NOT ACT"


    def record_step(self, action: AgentAction, verified: bool, details: str = "", error: Optional[str] = None, feedback: str = ""):
        import datetime
        fb = feedback or details
        record = StepRecord(
            step_number=len(self.step_history) + 1,
            action=action,
            timestamp=datetime.datetime.now().isoformat(),
            verified=verified,
            verification_details=details,
            details=details,
            feedback=fb,
            error=error,
        )
        self.step_history.append(record)
        self.last_feedback = fb
        badge = "✅ Verified" if verified else ("⚠️ Blocked" if "redirect" in fb.lower() or "auth" in fb.lower() else "❌ Failed")
        summary = f"{badge} - {action.action_type.value}: {action.target or ''} [{fb}]"
        self.completed_steps.append(summary)

    def is_terminal(self) -> bool:
        return self.status in [AgentStatus.COMPLETED, AgentStatus.FAILED, AgentStatus.STOPPED]

