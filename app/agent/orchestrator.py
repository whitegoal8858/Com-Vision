import threading
import time
from typing import Any, Callable, Dict, List, Optional
from PIL import Image
import pyautogui
from config.settings import settings
from app.actions.browser import browser
from app.actions.desktop import desktop
from app.actions.keyboard import keyboard
from app.actions.mouse import mouse
from app.agent.learning import learning_manager
from app.agent.planner import TaskPlanner
from app.agent.recovery import RecoveryManager
from app.agent.state import ActionType, AgentAction, AgentStatus, ExperienceTier, RiskLevel, TaskState
from app.agent.verifier import ActionVerifier
from app.logging.logger import logger
from app.memory.experience_store import experience_store
from app.memory.mistake_memory import mistake_memory
from app.memory.retrieval import retrieval_engine
from app.memory.success_memory import success_memory
from app.perception.screenshot import screen
from app.providers.base import BaseLLMProvider
from app.safety.approval import approval_gate
from app.safety.permissions import permissions


class AgentOrchestrator:
    """
    Main Autonomous Agent Loop:
    Observe -> Retrieve Memory -> Plan One Action -> Act -> Verify -> Learn/Recover.
    Supports real-time execution, thread-safe STOP/PAUSE/RESUME, Take Control,
    and live UI callbacks.
    """

    def __init__(self, provider: BaseLLMProvider):
        self.provider = provider
        self.planner = TaskPlanner(provider)
        self.verifier = ActionVerifier(provider)
        self.recovery = RecoveryManager(max_retries=settings.agent.retry_limit)

        self.current_state: Optional[TaskState] = None
        self._stop_event = threading.Event()
        self._pause_event = threading.Event()
        self._pause_event.set()  # Not paused by default
        self._worker_thread: Optional[threading.Thread] = None

        self._last_screenshot_b64: Optional[str] = None

        # Callbacks for UI updates
        self._on_update_callback: Optional[Callable[[Dict[str, Any]], None]] = None

        # Register Hardware Safety Watchdog and Human Take-Control Listeners
        from app.agent.human_watcher import human_watcher
        from app.safety.hardware_watchdog import hardware_watchdog
        hardware_watchdog.register_emergency_handler(self.stop)
        human_watcher.set_take_control_callback(self._on_human_take_control)
        human_watcher.set_auto_compiled_callback(self._on_demonstration_auto_compiled)

    def set_provider(self, provider: BaseLLMProvider):
        """Dynamically update the active AI provider."""
        self.provider = provider
        self.planner.provider = provider
        self.verifier.provider = provider
        logger.info(f"Orchestrator AI Provider switched to: {type(provider).__name__}")

    def register_ui_listener(self, callback: Callable[[Dict[str, Any]], None]):
        """Register callback for live UI dashboard updates."""
        self._on_update_callback = callback

    def _notify_ui(self, screenshot: Optional[Image.Image] = None):
        """Send state and screenshot to UI listeners."""
        if not self._on_update_callback or not self.current_state:
            return

        payload = {
            "status": self.current_state.status.value,
            "goal": self.current_state.goal,
            "current_step": self.current_state.current_step,
            "last_thought": self.current_state.last_thought or "",
            "last_feedback": self.current_state.last_feedback or "",
            "completed_steps": self.current_state.completed_steps,
            "overall_confidence": self.current_state.overall_confidence,
            "confidence_category": self.current_state.get_confidence_category(),
            "attempt_count": self.current_state.attempt_count,
            "final_result": self.current_state.final_result,
            "memory_stats": {
                "similar_tasks": self.current_state.memory_context.similar_tasks_count,
                "known_mistakes": self.current_state.memory_context.known_mistakes_count,
                "guidance_notes": self.current_state.memory_context.guidance_notes,
            },
            "is_take_control_active": self.current_state.is_take_control_active,
            "is_learning_mode_active": self.current_state.is_learning_mode_active,
        }

        # Only encode and attach screenshot_b64 when a fresh screenshot is provided
        if screenshot:
            from app.perception.vision import vision
            self._last_screenshot_b64 = vision.to_base64_jpeg(screenshot, quality=60)
            payload["screenshot_b64"] = self._last_screenshot_b64

        try:
            self._on_update_callback(payload)
        except Exception as e:
            logger.warning(f"UI notification error: {e}")

    def _on_demonstration_auto_compiled(self, goal: str, steps: List[Dict[str, Any]]):
        """Called automatically when human leaves mouse untouched for 5s during recording."""
        if self.current_state:
            self.current_state.is_take_control_active = False
            self.current_state.status = AgentStatus.COMPLETED
            msg = f"✅ Learned & compiled {len(steps)} steps! Next time this command executes instantly."
            self.current_state.last_feedback = msg
            self.current_state.final_result = f"Demonstration compiled successfully ({len(steps)} steps)."
            logger.info(f"[AUTO COMPILED] {msg}")
            self._notify_ui()

    def _on_human_take_control(self):
        """Invoked automatically when human physically moves mouse or presses key during task execution."""
        if self.current_state and self.current_state.status == AgentStatus.RUNNING:
            logger.warning("🛑 [AUTO TAKE-CONTROL] Human physical touch detected! Halting AI and recording demonstration.")
            self.pause()
            learning_manager.take_control(self.current_state)
            self.current_state.status = AgentStatus.LEARNING
            self.current_state.last_feedback = "Auto Take-Control: Human touch detected! AI paused and recording demonstration. (Stop moving for 5s to auto-save)."
            self._notify_ui()

    def start_task(self, goal: str, run_in_background: bool = True) -> TaskState:
        """Start a new autonomous computer task."""
        self.stop()  # Stop any previous task
        self._stop_event.clear()
        self._pause_event.set()
        self.planner.clear_queue()

        # Context-aware memory retrieval before task
        active_window = desktop.get_active_window_title() or "Desktop"
        mem_ctx = retrieval_engine.retrieve_context(goal, application=active_window)

        self.current_state = TaskState(
            goal=goal,
            status=AgentStatus.RUNNING,
            memory_context=mem_ctx,
        )
        logger.log("TASK_STARTED", {
            "goal": goal,
            "known_mistakes": mem_ctx.known_mistakes_count,
            "similar_tasks": mem_ctx.similar_tasks_count,
        })

        # Start Hardware Watchdog and Human Activity Watcher with current goal
        from app.agent.human_watcher import human_watcher
        from app.safety.hardware_watchdog import hardware_watchdog
        hardware_watchdog.start()
        human_watcher.start_listening(goal=goal)

        if run_in_background:
            self._worker_thread = threading.Thread(target=self._run_loop, daemon=True)
            self._worker_thread.start()
        else:
            self._run_loop()

        return self.current_state

    def pause(self):
        """Pause agent execution."""
        if self.current_state and not self.current_state.is_terminal():
            self._pause_event.clear()
            self.current_state.status = AgentStatus.PAUSED
            logger.log("AGENT_PAUSED")
            self._notify_ui()

    def resume(self):
        """Resume agent execution from pause."""
        if self.current_state and self.current_state.status in (AgentStatus.PAUSED, AgentStatus.LEARNING):
            # If resuming from take-control learning, finalize demonstration
            if self.current_state.is_take_control_active:
                learning_manager.resume_ai(self.current_state, self.current_state.goal)

            self._pause_event.set()
            self.current_state.status = AgentStatus.RUNNING
            logger.log("AGENT_RESUMED")
            self._notify_ui()

    def stop(self):
        """Emergency Stop / Kill Switch. Instantly halts any further actions."""
        self._stop_event.set()
        self._pause_event.set()  # Unblock if paused so thread can exit
        self.planner.clear_queue()

        # Stop Human Input Listener
        from app.agent.human_watcher import human_watcher
        human_watcher.stop_listening()

        if self._worker_thread and self._worker_thread.is_alive():
            self._worker_thread.join(timeout=1.0)

        if self.current_state and not self.current_state.is_terminal():
            self.current_state.status = AgentStatus.STOPPED
            logger.log("AGENT_STOPPED_EMERGENCY")
            self._notify_ui()

    def take_control(self):
        """Allow user to manually operate the computer while agent watches and learns."""
        if not self.current_state:
            return
        self.pause()
        learning_manager.take_control(self.current_state)
        self.current_state.status = AgentStatus.LEARNING
        self.current_state.last_feedback = "Take Control Mode: User is manually operating. AI watching."
        self._notify_ui()

    def resume_ai(self):
        """Return control from human back to AI."""
        if not self.current_state:
            return
        learning_manager.resume_ai(self.current_state, self.current_state.goal)
        self.current_state.status = AgentStatus.RUNNING
        self.current_state.last_feedback = "AI control resumed with human demonstrations recorded."
        self._pause_event.set()
        self._notify_ui()

    def record_user_feedback(
        self,
        feedback_type: str,
        correct_target: Optional[str] = None,
        reason: Optional[str] = None,
    ):
        """Process real-time human feedback: '[✓ CORRECT]' or '[✗ WRONG]'."""
        if not self.current_state or not self.current_state.step_history:
            return

        last_step = self.current_state.step_history[-1]
        fb_type = feedback_type.lower()

        if "correct" in fb_type:
            last_step.feedback = "✅ Human Confirmed Correct"
            self.current_state.last_feedback = "User confirmed action was correct."
            experience_store.record_experience(
                task=self.current_state.goal,
                application=desktop.get_active_window_title() or "Desktop",
                action=last_step.action.model_dump(),
                target=last_step.action.target,
                confidence=1.0,
                expected_result=last_step.action.expected_state,
                verification_result={"success": True, "result": "Human verified"},
                human_feedback="CORRECT",
                quality_tier=ExperienceTier.HIGH_VALUE_SUCCESS,
            )
            logger.info("Human confirmed action was CORRECT.")

        elif "wrong" in fb_type:
            # User flagged action as WRONG: pause immediately, record mistake and correction
            self.pause()
            self.planner.clear_queue()
            corr_text = correct_target or "User flagged target as incorrect"
            learning_manager.record_human_correction(
                task_goal=self.current_state.goal,
                wrong_action=last_step.action,
                correct_action_text=corr_text,
                reason=reason or "User clicked WRONG button",
            )
            last_step.verified = False
            last_step.feedback = f"❌ Human Flagged WRONG (Correction: {corr_text})"
            self.current_state.last_feedback = f"Mistake recorded. Next time: {corr_text}"
            self.current_state.status = AgentStatus.WAITING_FOR_USER
            logger.warning(f"Human flagged action as WRONG: {last_step.action.target} -> {corr_text}")

        self._notify_ui()

    def _run_loop(self):
        """Main autonomous execution loop: Observe -> Plan -> Act -> Observe -> Verify -> Learn/Recover."""
        from app.perception.screenshot import attach_to_interactive_desktop
        attach_to_interactive_desktop()

        state = self.current_state
        step_index = 0
        max_steps = settings.agent.max_steps

        # Safeguard: if cursor is resting at corner (0,0), move it slightly away
        try:
            cur_pos = pyautogui.position()
            if cur_pos.x <= 1 and cur_pos.y <= 1:
                pyautogui.moveTo(200, 200, _pause=False)
        except Exception:
            pass

        after_screenshot = None
        try:
            while not self._stop_event.is_set() and step_index < max_steps:
                # Handle Pause / Take Control
                self._pause_event.wait()
                if self._stop_event.is_set():
                    break

                step_index += 1
                state.attempt_count = 0

                # 1. OBSERVE (State A): Reuse fresh post-action screenshot from previous step or capture fresh
                state.status = AgentStatus.OBSERVING
                if after_screenshot is not None:
                    before_screenshot = after_screenshot
                else:
                    before_screenshot = screen.capture_full_screen()
                    self._notify_ui(before_screenshot)

                # 2. REASON / PLAN: Plan ONE verified next action
                state.status = AgentStatus.PLANNING
                state.current_step = f"Planning action for '{state.goal}' (Step {step_index})"
                self._notify_ui()

                action = self.planner.decide_next_action(
                    goal=state.goal,
                    task_state=state,
                    current_screen=before_screenshot,
                )

                if action.thought:
                    state.last_thought = action.thought
                    logger.info(f"[Step {step_index}] [THOUGHT] {action.thought}")

                if self._stop_event.is_set():
                    break

                # Check for Terminal Actions
                if action.action_type == ActionType.COMPLETE_TASK:
                    state.status = AgentStatus.VERIFYING
                    goal_check = self.verifier.verify_goal_completion(
                        goal=state.goal,
                        current_screen=before_screenshot,
                        task_state=state,
                    )
                    if not goal_check.get("complete", False):
                        reason = goal_check.get("reason", "Task goal verification rejected.")
                        feedback_msg = f"❌ [FEEDBACK FAILED] {reason}"
                        logger.error(f"[GATEKEEPER REJECTED] {feedback_msg}")
                        state.record_step(
                            action,
                            verified=False,
                            details=reason,
                            error=reason,
                            feedback=feedback_msg
                        )
                        state.last_feedback = feedback_msg
                        state.status = AgentStatus.FAILED
                        state.final_result = reason
                        self.planner.clear_queue()
                        self._notify_ui(screen.capture_full_screen())
                        return

                    # Only if verified complete: Record successful skill to memory!
                    state.status = AgentStatus.COMPLETED
                    state.final_result = action.parameters.get("message") or action.parameters.get("result") or "Goal accomplished and verified on live screen!"
                    feedback_msg = f"✅ [FEEDBACK VERIFIED] {goal_check.get('reason', 'Completed')}"
                    state.record_step(action, verified=True, details=state.final_result, feedback=feedback_msg)

                    # Persist entire successful workflow as learned skill
                    app_title = desktop.get_active_window_title() or "Desktop"
                    completed_actions = [s.action.model_dump() for s in state.step_history if s.verified]
                    success_memory.record_successful_workflow(
                        goal=state.goal,
                        application=app_title,
                        steps=completed_actions,
                    )

                    logger.info(f"[TASK_COMPLETED_VERIFIED] {feedback_msg} - Result: {state.final_result}")
                    self._notify_ui(screen.capture_full_screen())
                    return

                if action.action_type == ActionType.FAIL_TASK:
                    state.status = AgentStatus.FAILED
                    state.final_result = action.parameters.get("error", "Task failed by agent decision.")
                    state.record_step(action, verified=False, error=state.final_result, feedback=f"❌ {state.final_result}")
                    logger.error(f"Task aborted: {state.final_result}")
                    self._notify_ui(screen.capture_full_screen())
                    return

                # 3. CONFIDENCE & SAFETY CHECK
                state.status = AgentStatus.ACTION_READY
                # If confidence is below DO NOT ACT threshold (< 0.50), pause and alert
                if action.confidence < 0.50 and action.action_type not in (ActionType.WAIT, ActionType.COMPLETE_TASK):
                    logger.warning(f"Confidence too low ({action.confidence:.2f}) on '{action.target}'. Pausing for user safety.")
                    state.status = AgentStatus.WAITING_FOR_USER
                    state.last_feedback = f"Low confidence ({int(action.confidence*100)}%) on '{action.target}'. Please verify target."
                    self._notify_ui(before_screenshot)
                    self._pause_event.clear()
                    self._pause_event.wait()
                    if self._stop_event.is_set():
                        break

                state.current_step = f"Executing: {action.action_type.value} -> {action.target or ''}"
                if permissions.requires_approval(action):
                    state.status = AgentStatus.WAITING_APPROVAL
                    state.pending_approval_action = action
                    self._notify_ui(before_screenshot)

                    approved = approval_gate.request_approval(action)
                    state.pending_approval_action = None

                    if not approved:
                        logger.warning("Action rejected by human. Skipping or replanning.")
                        state.status = AgentStatus.RUNNING
                        continue

                # 4. ACT: Execute action on real computer
                if self._stop_event.is_set():
                    break

                state.status = AgentStatus.EXECUTING
                self._notify_ui()
                self.execute_action(action)

                # Adaptive Settle Delay
                time.sleep(settings.mouse.action_delay)

                # 5. OBSERVE FRESH SCREEN (State B)
                state.status = AgentStatus.OBSERVING
                after_screenshot = screen.capture_full_screen()
                self._notify_ui(after_screenshot)

                # 6. VERIFY: Compare State B ≈ Expected State B
                state.status = AgentStatus.VERIFYING
                verification = self.verifier.verify(
                    action=action,
                    before_img=before_screenshot,
                    after_img=after_screenshot,
                    expected_state=action.expected_state,
                    goal=state.goal,
                )

                feedback_text = verification.get("details", "")
                is_verified = verification.get("success", True)
                is_auth_req = verification.get("is_auth_required", False)
                active_app = desktop.get_active_window_title() or "Desktop"

                # 7. PERSIST EXPERIENCE IN MEMORY
                experience_store.record_experience(
                    task=state.goal,
                    application=active_app,
                    action=action.model_dump(),
                    target=action.target,
                    confidence=action.confidence,
                    expected_result=action.expected_state,
                    verification_result=verification,
                    quality_tier=ExperienceTier.HIGH_VALUE_SUCCESS if is_verified else ExperienceTier.FAILURE,
                )

                # Log Replay Step
                logger.save_replay_step(
                    action=action.model_dump(),
                    before_img=before_screenshot,
                    after_img=after_screenshot,
                    confidence=action.confidence,
                    verification=verification,
                )

                if is_auth_req:
                    self.planner.clear_queue()
                    logger.warning(f"[FEEDBACK ⚠️ REDIRECT] {feedback_text}")
                    state.record_step(action, verified=True, details=feedback_text, feedback=f"⚠️ {feedback_text}")
                elif is_verified:
                    state.record_step(action, verified=True, details=feedback_text, feedback=f"✅ {feedback_text}")
                    logger.info(f"[FEEDBACK ✅] Step {step_index}: {feedback_text}")
                else:
                    # Verification failed: record mistake and trigger intelligent recovery
                    state.status = AgentStatus.RECOVERING
                    self.planner.clear_queue()
                    logger.warning(f"[FEEDBACK ❌ FAIL] Step {step_index}: {feedback_text}")

                    mistake_memory.record_mistake(
                        application=active_app,
                        task_type="action_verification_failure",
                        task=state.goal,
                        target=action.target,
                        mistake=f"Failed {action.action_type.value} on '{action.target}'",
                        reason=feedback_text,
                        confidence_at_failure=action.confidence,
                    )

                    recovered_action = self.recovery.handle_failure(action, state, after_screenshot)
                    if recovered_action:
                        logger.info(f"Executing recovery action: {recovered_action.action_type.value}")
                        self.execute_action(recovered_action)
                        time.sleep(0.3)
                        state.record_step(recovered_action, verified=True, details="Recovery executed", feedback="Recovery executed")
                    else:
                        state.record_step(action, verified=False, error=feedback_text, feedback=f"❌ {feedback_text}")
                    after_screenshot = None

                state.status = AgentStatus.RUNNING
                self._notify_ui()

            if self._stop_event.is_set():
                state.status = AgentStatus.STOPPED
                self._notify_ui()
            elif step_index >= max_steps and not state.is_terminal():
                state.status = AgentStatus.FAILED
                state.final_result = "Exceeded maximum allowed steps without completing goal."
                logger.error(state.final_result)
                self._notify_ui()


        except pyautogui.FailSafeException:
            logger.warning("Emergency corner mouse failsafe triggered. Halting agent immediately.")
            if state:
                state.status = AgentStatus.STOPPED
                state.final_result = "Agent stopped via corner mouse failsafe."
                self._notify_ui()
        except Exception as e:
            logger.error(f"Fatal error in agent loop: {e}")
            if state:
                state.status = AgentStatus.FAILED
                state.final_result = f"Error: {str(e)}"
                self._notify_ui()


    def execute_action(self, action: AgentAction):
        """Execute a single unified action on real desktop or browser."""
        from app.agent.human_watcher import human_watcher
        a_type = action.action_type
        p = action.parameters
        logger.log("EXECUTING_ACTION", {"type": a_type.value, "target": action.target, "params": p})

        human_watcher.is_ai_acting = True
        try:
            if a_type == ActionType.CLICK:
                x, y = p.get("x"), p.get("y")
                button = p.get("button", "left")
                mouse.click(x=x, y=y, button=button)

            elif a_type == ActionType.DOUBLE_CLICK:
                x, y = p.get("x"), p.get("y")
                mouse.double_click(x=x, y=y)

            elif a_type == ActionType.RIGHT_CLICK:
                x, y = p.get("x"), p.get("y")
                mouse.right_click(x=x, y=y)

            elif a_type == ActionType.MOVE_MOUSE:
                x, y = p.get("x"), p.get("y")
                duration = p.get("duration", settings.mouse.movement_duration)
                mouse.move_mouse_smoothly(x, y, duration=duration)

            elif a_type == ActionType.DRAG:
                mouse.drag(
                    start_x=p["start_x"],
                    start_y=p["start_y"],
                    end_x=p["end_x"],
                    end_y=p["end_y"],
                    duration=p.get("duration"),
                )

            elif a_type == ActionType.SCROLL:
                clicks = p.get("clicks", -300)
                x, y = p.get("x"), p.get("y")
                mouse.scroll(clicks=clicks, x=x, y=y)

            elif a_type == ActionType.TYPE_TEXT:
                text = p.get("text")
                if text is None or text == "":
                    text = action.target or ""
                keyboard.type_text(text)

            elif a_type == ActionType.PRESS_KEY:
                key = p.get("key") or (action.target if action.target in getattr(pyautogui, "KEYBOARD_KEYS", []) else "enter")
                keyboard.press_key(key)

            elif a_type == ActionType.HOTKEY:
                keys = p.get("keys", [])
                if keys:
                    keyboard.hotkey(*keys)

            elif a_type == ActionType.WAIT:
                seconds = p.get("seconds", 0.5)
                target = action.target or p.get("target") or p.get("condition") or ""
                # Real-Time Smart Event Wait: poll OCR/screen every 40ms instead of sitting idle
                ignorable = ["initialization", "browser settle", "username settle", "password settle", "wait", "settle", "ready"]
                if target and not any(ign in target.lower() for ign in ignorable):
                    from app.perception.ocr import ocr
                    start_t = time.time()
                    timeout = max(seconds, 2.0)
                    while time.time() - start_t < timeout:
                        scr = screen.capture_full_screen()
                        if ocr.find_text(target, scr):
                            logger.info(f"Smart Event Wait: Target '{target}' appeared within {time.time()-start_t:.2f}s; resuming immediately!")
                            break
                        time.sleep(0.04)
                else:
                    time.sleep(min(seconds, 0.35))

            elif a_type == ActionType.OPEN_APPLICATION:
                app_cmd = p.get("command") or action.target or ""
                desktop.open_application(app_cmd)

            elif a_type == ActionType.FOCUS_WINDOW:
                title = p.get("title") or action.target or ""
                desktop.focus_window(title)

            elif a_type == ActionType.NAVIGATE_BROWSER:
                url = p.get("url") or action.target or ""
                browser.navigate(url)

            elif a_type == ActionType.COPY:
                keyboard.copy()

            elif a_type == ActionType.PASTE:
                keyboard.paste(p.get("text"))

            elif a_type == ActionType.SCREENSHOT:
                screen.capture_full_screen()

        except Exception as e:
            logger.error(f"Error executing action {a_type.value}: {e}")
            raise
        finally:
            human_watcher.is_ai_acting = False
