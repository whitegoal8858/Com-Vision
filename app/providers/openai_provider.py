import json
import os
from typing import Any, Dict, List, Optional
from PIL import Image
from openai import OpenAI
from config.settings import settings
from app.agent.state import ActionType, AgentAction, RiskLevel, TaskState
from app.logging.logger import logger
from app.perception.vision import vision
from app.providers.base import BaseLLMProvider
from app.agent.fine_tuner import fine_tuner


class OpenAIProvider(BaseLLMProvider):
    """OpenAI GPT-4o / GPT-4o-mini Vision and Planning Provider."""

    def __init__(self, api_key: Optional[str] = None, model: Optional[str] = None):
        self.api_key = api_key or settings.openai_api_key or os.getenv("OPENAI_API_KEY")
        self.model = model or settings.openai_model or "gpt-4o"
        self.client = OpenAI(api_key=self.api_key) if self.api_key else None

    def plan_next_action(
        self,
        goal: str,
        task_state: TaskState,
        screenshot: Image.Image,
        ocr_text: Optional[str] = None,
        active_window: Optional[str] = None,
        accessibility_tree: Optional[Dict[str, Any]] = None,
    ) -> AgentAction:
        if not self.client:
            raise ValueError("OpenAI API Key is not configured. Set OPENAI_API_KEY in .env or choose 'mock' provider.")

        # Prepare optimized downscaled screenshot
        img_prep, scale = vision.prepare_observation_image(screenshot, max_dimension=1280)
        b64_img = vision.to_base64_jpeg(img_prep)

        # Build prompt
        system_prompt = (
            "You are a human-like, ultra-fast Windows AI Computer Agent.\n"
            "Think like a real human: Observe screen -> Apply human shortcut/heuristic -> Act.\n"
            "Return STRICT COMPACT JSON matching this schema:\n"
            "{\n"
            '  "thought": "Brief 1-2 sentence human reasoning (<25 words): [See] screen state -> [Why] shortcut/decision -> [Do] immediate micro-step",\n'
            '  "action_type": "CLICK" | "DOUBLE_CLICK" | "RIGHT_CLICK" | "MOVE_MOUSE" | "TYPE_TEXT" | "PRESS_KEY" | "HOTKEY" | "SCROLL" | "DRAG" | "WAIT" | "OPEN_APPLICATION" | "FOCUS_WINDOW" | "NAVIGATE_BROWSER" | "COMPLETE_TASK" | "FAIL_TASK",\n'
            '  "target": "description of target UI element",\n'
            '  "parameters": { "x": int, "y": int, "text": "str", "key": "str", "keys": ["str"], "command": "str", "url": "str", "clicks": int },\n'
            '  "reason": "short explanation of why this action was chosen",\n'
            '  "confidence": float between 0.0 and 1.0,\n'
            '  "requires_verification": bool,\n'
            '  "expected_state": "what the desktop should show if action succeeds"\n'
            "}\n"
            "HUMAN OPERATING RULES:\n"
            "1. HUMAN SHORTCUTS: Prefer fast hotkeys over slow mouse clicks (Ctrl+L for address bar, Ctrl+T for new tab, Enter to submit, Alt+F4 to close).\n"
            "2. Coordinates x and y MUST be in image coordinates corresponding to the provided image dimensions.\n"
            "3. BROWSER PROFILES: If profile selection dialog is shown, click profile card or press Enter.\n"
            + fine_tuner.get_fine_tuned_prompt_section(goal, getattr(task_state, "memory_context", None))
        )

        completed_summary = "\n".join([f"- {s}" for s in task_state.completed_steps[-5:]]) or "None yet"
        user_message_content = [
            {
                "type": "text",
                "text": (
                    f"Task Goal: {goal}\n"
                    f"Active Window: {active_window or 'Unknown'}\n"
                    f"Recently Completed Steps:\n{completed_summary}\n"
                    f"Attempt Count for Current Step: {task_state.attempt_count}\n"
                    f"Image Dimensions: {img_prep.width}x{img_prep.height}\n"
                    f"Visible OCR Text Summary: {ocr_text[:300] if ocr_text else 'N/A'}\n"
                    "Formulate rapid thought and select next action now."
                ),
            },
            {
                "type": "image_url",
                "image_url": {
                    "url": f"data:image/jpeg;base64,{b64_img}",
                    "detail": "high",
                },
            },
        ]

        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_message_content},
                ],
                response_format={"type": "json_object"},
                temperature=0.1,
                max_tokens=220,
            )

            raw_json = response.choices[0].message.content
            data = json.loads(raw_json)

            # Rescale coordinates if present
            params = data.get("parameters", {})
            if "x" in params and "y" in params:
                real_x, real_y = vision.scale_coordinates_to_screen(params["x"], params["y"], scale)
                params["x"] = real_x
                params["y"] = real_y

            action_type_val = data.get("action_type", "WAIT").upper()
            try:
                action_type = ActionType(action_type_val)
            except ValueError:
                action_type = ActionType.WAIT

            thought_text = str(data.get("thought", "")).strip()
            if thought_text:
                logger.info(f"[THOUGHT] {thought_text}")
                task_state.last_thought = thought_text

            return AgentAction(
                action_type=action_type,
                target=data.get("target", ""),
                parameters=params,
                reason=data.get("reason", thought_text or "Decided by OpenAI Vision model"),
                thought=thought_text,
                confidence=float(data.get("confidence", 0.85)),
                requires_verification=bool(data.get("requires_verification", True)),
                expected_state=data.get("expected_state", ""),
            )
        except Exception as e:
            logger.error(f"OpenAI planning failed: {e}")
            return AgentAction(
                action_type=ActionType.WAIT,
                target="Error Fallback",
                parameters={"seconds": 1.0},
                reason=f"OpenAI error fallback: {str(e)}",
                confidence=0.1,
            )

    def verify_action_result(
        self,
        action: AgentAction,
        before_image: Image.Image,
        after_image: Image.Image,
        expected_state: Optional[str] = None,
    ) -> Dict[str, Any]:
        if not self.client:
            return {"success": True, "confidence": 0.8, "observations": "OpenAI not configured; skipping vision diff"}

        b64_after = vision.to_base64_jpeg(vision.prepare_observation_image(after_image)[0])
        prompt = (
            f"Action performed: {action.action_type.value} on '{action.target}'\n"
            f"Expected state: {expected_state or action.expected_state or 'Success'}\n"
            "Did the action succeed? Respond with JSON: {\"success\": bool, \"confidence\": float, \"observations\": \"str\"}"
        )

        try:
            res = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "user", "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64_after}"}}
                    ]}
                ],
                response_format={"type": "json_object"},
                temperature=0.1,
                max_tokens=200,
            )
            return json.loads(res.choices[0].message.content)
        except Exception as e:
            logger.warning(f"OpenAI verification call failed: {e}")
            return {"success": True, "confidence": 0.7, "observations": str(e)}
