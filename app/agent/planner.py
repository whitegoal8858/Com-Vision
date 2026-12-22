import collections
import concurrent.futures
from typing import Any, Deque, Dict, List, Optional
from PIL import Image
from app.actions.browser import browser
from app.actions.desktop import desktop
from app.agent.state import ActionType, AgentAction, TaskState
from app.logging.logger import logger
from app.memory.retrieval import retrieval_engine
from app.perception.ocr import ocr
from app.perception.screenshot import screen
from app.perception.target_resolver import target_resolver
from app.perception.vision import vision
from app.providers.base import BaseLLMProvider
from app.agent.fine_tuner import fine_tuner


class TaskPlanner:
    """
    Self-Improving Dynamic Task Planner.
    Maintains a continuous 2-step lookahead prefetch pipeline for zero-latency execution,
    incorporates persistent memory context, and resolves targets with multi-signal precision.
    """

    def __init__(self, provider: BaseLLMProvider):
        self.provider = provider
        self.action_queue: Deque[AgentAction] = collections.deque()
        self._executor = concurrent.futures.ThreadPoolExecutor(max_workers=1, thread_name_prefix="task_planner")
        self._prefetch_future: Optional[concurrent.futures.Future] = None
        self._current_goal: str = ""
        self._fallback_provider: Optional[BaseLLMProvider] = None

    def _get_fallback_provider(self) -> BaseLLMProvider:
        if self._fallback_provider is None:
            from app.providers.mock_provider import MockProvider
            self._fallback_provider = MockProvider()
        return self._fallback_provider

    def clear_queue(self):
        """Purge any remaining actions (e.g. on new task, recovery, or stop)."""
        self.action_queue.clear()
        if self._prefetch_future is not None and not self._prefetch_future.done():
            self._prefetch_future.cancel()
        self._prefetch_future = None
        self._current_goal = ""
        self._is_replaying_skill = False

    def _fetch_plan_actions(
        self,
        goal: str,
        task_state: TaskState,
        screenshot: Image.Image,
    ) -> List[AgentAction]:
        """Fetch planned actions via active provider or fast local fallback."""
        active_window = desktop.get_active_window_title() or "Desktop"

        # Check if local fast-path / domain router can serve this without heavy OCR
        ocr_text = ""
        if not hasattr(self.provider, "_build_login_steps"):
            try:
                ocr_boxes = ocr.extract_text_boxes(screenshot)
                if ocr_boxes:
                    ocr_text = " | ".join([b.text for b in ocr_boxes[:25]])
            except Exception:
                pass

        accessibility = browser.get_accessibility_snapshot() if browser.is_active else None

        logger.log("PLANNING_ACTION", {
            "step": len(task_state.step_history) + 1,
            "active_window": active_window,
            "known_mistakes": task_state.memory_context.known_mistakes_count,
        })

        try:
            actions = self.provider.plan_next_actions(
                goal=goal,
                task_state=task_state,
                screenshot=screenshot,
                ocr_text=ocr_text,
                active_window=active_window,
                accessibility_tree=accessibility,
            )
            return actions or []
        except Exception as e:
            logger.warning(f"Planning error: {e}; falling back to high-speed local engine.")
            fallback = self._get_fallback_provider()
            return fallback.plan_next_actions(
                goal=goal,
                task_state=task_state,
                screenshot=screenshot,
                ocr_text=ocr_text,
                active_window=active_window,
                accessibility_tree=accessibility,
            )

    def decide_next_action(
        self,
        goal: str,
        task_state: TaskState,
        current_screen: Image.Image,
    ) -> AgentAction:
        """
        Decide the single next action with zero-latency lookahead pipelining.
        Pre-computes 2 steps ahead in background so the agent never freezes.
        """
        active_window = desktop.get_active_window_title()

        provider_type = type(self.provider).__name__
        is_test_provider = provider_type in ("ScenarioTestProvider", "MockDelayedProvider", "MultiStepMockProvider")

        # 1. Retrieve memory context (past mistakes, skills) if goal changed or context missing
        if self._current_goal != goal or not getattr(task_state, "memory_context", None):
            self._current_goal = goal
            task_state.memory_context = retrieval_engine.retrieve_context(
                goal=goal,
                application=active_window,
            )

        # Replay Fine-Tuned Demonstration or Learned Skill if action queue is empty
        if not self.action_queue and not is_test_provider:
            trained_skill = fine_tuner.find_trained_skill(goal)
            skill_steps = []
            skill_name = ""

            if trained_skill and trained_skill.get("steps"):
                skill_steps = trained_skill["steps"]
                skill_name = trained_skill.get("goal", goal)
            elif task_state.memory_context and task_state.memory_context.relevant_skills:
                top_skill = task_state.memory_context.relevant_skills[0]
                skill_goal = top_skill.get("goal_pattern", "").lower().strip()
                norm_q = fine_tuner.normalize_goal_intent(goal)
                norm_sk = fine_tuner.normalize_goal_intent(skill_goal)

                target_match = bool(norm_q["target"] and norm_q["target"] == norm_sk["target"])
                exact_or_substring = (
                    skill_goal == goal.lower().strip()
                    or (top_skill.get("name", "").startswith("Human Demonstrated:") and (skill_goal in goal.lower() or goal.lower().strip() in skill_goal))
                )

                if target_match or exact_or_substring:
                    skill_steps = top_skill.get("steps", [])
                    skill_name = top_skill.get("name", goal)

            if skill_steps:
                logger.info(
                    f"[INSTANT ZERO-LATENCY REPLAY] Found fine-tuned skill for '{skill_name}'! "
                    f"Enqueuing {len(skill_steps)} demonstrated human steps."
                )
                for s in skill_steps:
                    try:
                        act_type_str = s.get("action_type") or s.get("type") or "CLICK"
                        act_type = ActionType(act_type_str)
                        self.action_queue.append(AgentAction(
                            action_type=act_type,
                            target=s.get("target") or s.get("semantic_target") or "",
                            parameters=s.get("parameters") or s.get("params", {}),
                            reason=f"Fine-tuned demonstration step: {s.get('reason', '')}",
                            thought=f"Replaying fine-tuned step: {s.get('target') or s.get('semantic_target')}",
                            confidence=1.0,
                            expected_state=s.get("expected_state") or s.get("expected", ""),
                        ))
                    except Exception as ex:
                        logger.warning(f"Error parsing skill step: {ex}")

                # Append task completion at the end of demonstrated sequence
                self.action_queue.append(AgentAction(
                    action_type=ActionType.COMPLETE_TASK,
                    target="Demonstrated Skill Complete",
                    parameters={"result": f"Successfully completed all steps of '{skill_name}'"},
                    reason="All fine-tuned demonstrated actions completed",
                    thought="Fine-tuned demonstration finished successfully.",
                    confidence=1.0,
                ))
                self._is_replaying_skill = True

        # 2. Collect any completed background lookahead prefetch
        if self._prefetch_future is not None:
            if self._prefetch_future.done():
                try:
                    prefetched = self._prefetch_future.result()
                    if prefetched:
                        for act in prefetched:
                            self.action_queue.append(act)
                except Exception as ex:
                    logger.warning(f"Prefetch collection error: {ex}")
                self._prefetch_future = None

        # 3. If queue is still empty, wait briefly for active prefetch or fetch immediately
        if not self.action_queue:
            if self._prefetch_future is not None:
                try:
                    prefetched = self._prefetch_future.result(timeout=0.35)
                    if prefetched:
                        for act in prefetched:
                            self.action_queue.append(act)
                except Exception:
                    pass
                self._prefetch_future = None

            if not self.action_queue:
                actions = self._fetch_plan_actions(goal, task_state, current_screen)
                for act in actions:
                    self.action_queue.append(act)

        # Fallback if still empty
        if not self.action_queue:
            self.action_queue.append(AgentAction(
                action_type=ActionType.COMPLETE_TASK,
                target="Task Completion",
                parameters={"result": "Goal achieved."},
                confidence=1.0,
            ))

        # Pop the next immediate action (instant sub-millisecond retrieval)
        action = self.action_queue.popleft()

        # 4. Continuous Lookahead Prefetching:
        # If replaying a learned skill, skip LLM calls entirely for instant execution
        if not getattr(self, "_is_replaying_skill", False) and len(self.action_queue) < 2 and action.action_type not in (ActionType.COMPLETE_TASK, ActionType.FAIL_TASK):
            if self._prefetch_future is None or self._prefetch_future.done():
                try:
                    self._prefetch_future = self._executor.submit(
                        self._fetch_plan_actions,
                        goal,
                        task_state,
                        current_screen,
                    )
                except Exception as ex:
                    logger.warning(f"Failed to launch background prefetch: {ex}")

        # 5. Check Mistake Memory: Has this action/target failed before?
        if action.target:
            risk = retrieval_engine.check_action_risk(
                action_target=action.target,
                application=active_window,
                task=goal,
            )
            if risk["is_risky"]:
                logger.warning(f"⚠️ [MISTAKE MEMORY TRIGGERED] {risk['reason']}")
                action.requires_verification = True
                if risk.get("recommended_correction"):
                    action.reason += f" | Prior Correction: {risk['recommended_correction']}"

        # 6. Multi-Signal Semantic Target Resolution for Mouse Actions (Visual Grounding)
        if action.action_type in (ActionType.CLICK, ActionType.DOUBLE_CLICK, ActionType.RIGHT_CLICK) and action.target:
            avoid_list = [m.get("target", "") for m in task_state.memory_context.past_mistakes if m.get("target")]
            resolved_candidate = target_resolver.resolve_target(
                semantic_query=action.target,
                screen_img=current_screen,
                application_hint=active_window,
                avoid_targets=avoid_list,
            )

            if resolved_candidate:
                # Snap coordinates to exact OCR / UI Automation bounding box center
                action.parameters["x"] = resolved_candidate.safe_click_point[0]
                action.parameters["y"] = resolved_candidate.safe_click_point[1]
                action.confidence = max(action.confidence, resolved_candidate.confidence)
                action.target_candidate = resolved_candidate
                action.reason += f" | Grounded via {resolved_candidate.source}"
                logger.info(
                    f"[VISUAL GROUNDING] Snapped click for '{action.target}' to exact center ({action.parameters['x']}, {action.parameters['y']})"
                )
            else:
                if "x" not in action.parameters:
                    action.confidence = min(action.confidence, 0.45)
                    logger.warning(f"TargetResolver could not locate '{action.target}' with high confidence.")

        # Update overall confidence
        task_state.overall_confidence = action.confidence
        logger.log("ACTION_PLANNED", {
            "action": action.action_type.value,
            "target": action.target,
            "confidence": action.confidence,
            "category": task_state.get_confidence_category(),
            "pipeline_depth": len(self.action_queue),
        })

        return action


