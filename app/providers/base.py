from __future__ import annotations
from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Any, Dict, List, Optional
from PIL import Image

if TYPE_CHECKING:
    from app.agent.state import AgentAction, TaskState


class BaseLLMProvider(ABC):
    """Abstract interface for LLM planning and reasoning providers."""

    @abstractmethod
    def plan_next_action(
        self,
        goal: str,
        task_state: TaskState,
        screenshot: Image.Image,
        ocr_text: Optional[str] = None,
        active_window: Optional[str] = None,
        accessibility_tree: Optional[Dict[str, Any]] = None,
    ) -> AgentAction:
        """Analyze current state and decide the next optimal action."""
        pass

    def plan_next_actions(
        self,
        goal: str,
        task_state: TaskState,
        screenshot: Image.Image,
        ocr_text: Optional[str] = None,
        active_window: Optional[str] = None,
        accessibility_tree: Optional[Dict[str, Any]] = None,
    ) -> List[AgentAction]:
        """
        Analyze current state and return a list of 1 to 3 upcoming actions
        to support pipelined lookahead execution. Default returns [plan_next_action].
        """
        act = self.plan_next_action(
            goal=goal,
            task_state=task_state,
            screenshot=screenshot,
            ocr_text=ocr_text,
            active_window=active_window,
            accessibility_tree=accessibility_tree,
        )
        return [act] if act else []

    @abstractmethod
    def verify_action_result(
        self,
        action: AgentAction,
        before_image: Image.Image,
        after_image: Image.Image,
        expected_state: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Verify whether an action achieved its expected outcome."""
        pass

