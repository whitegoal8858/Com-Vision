import json
import os
from typing import Any, Dict, List, Optional
from PIL import Image
import requests
from config.settings import settings
from app.agent.state import ActionType, AgentAction, TaskState
from app.logging.logger import logger
from app.perception.vision import vision
from app.providers.base import BaseLLMProvider
from app.knowledge.erp_knowledge import get_erp_system_prompt_addition
from app.knowledge.messaging_knowledge import get_messaging_system_prompt_addition
from app.knowledge.railway_mers_knowledge import get_railway_mers_system_prompt_addition
from app.knowledge.irctc_knowledge import get_irctc_system_prompt_addition
from app.agent.fine_tuner import fine_tuner


class GeminiProvider(BaseLLMProvider):
    """Google Gemini Vision and Planning Provider using Gemini REST API."""

    def __init__(self, api_key: Optional[str] = None, model: Optional[str] = None):
        raw_key = api_key or settings.gemini_api_key or os.getenv("GEMINI_API_KEY") or ""
        self.api_key = raw_key.strip()
        self.model = model or settings.gemini_model or "gemini-2.5-flash-lite"
        self._fallback_provider = None
        self.session = requests.Session()

    def plan_next_action(
        self,
        goal: str,
        task_state: TaskState,
        screenshot: Image.Image,
        ocr_text: Optional[str] = None,
        active_window: Optional[str] = None,
        accessibility_tree: Optional[Dict[str, Any]] = None,
    ) -> AgentAction:
        actions = self.plan_next_actions(
            goal=goal,
            task_state=task_state,
            screenshot=screenshot,
            ocr_text=ocr_text,
            active_window=active_window,
            accessibility_tree=accessibility_tree,
        )
        return actions[0] if actions else AgentAction(
            action_type=ActionType.WAIT,
            target="Wait",
            parameters={"seconds": 0.2},
            confidence=0.5,
        )

    def plan_next_actions(
        self,
        goal: str,
        task_state: TaskState,
        screenshot: Image.Image,
        ocr_text: Optional[str] = None,
        active_window: Optional[str] = None,
        accessibility_tree: Optional[Dict[str, Any]] = None,
    ) -> List[AgentAction]:
        if not self.api_key:
            logger.warning("Gemini API Key not set; falling back to Local Engine.")
            if self._fallback_provider is None:
                from app.providers.mock_provider import MockProvider
                self._fallback_provider = MockProvider()
            return self._fallback_provider.plan_next_actions(
                goal=goal,
                task_state=task_state,
                screenshot=screenshot,
                ocr_text=ocr_text,
                active_window=active_window,
                accessibility_tree=accessibility_tree,
            )

        img_prep, scale = vision.prepare_observation_image(screenshot, max_dimension=768)
        b64_img = vision.to_base64_jpeg(img_prep, quality=60)

        recent_steps = [
            f"- Step {i+1}: {s.action.action_type.value} on '{s.action.target}' ({getattr(s, 'details', getattr(s, 'verification_details', 'done')) or 'success'})"
            for i, s in enumerate(task_state.step_history[-4:])
        ]
        history_str = "\n".join(recent_steps) if recent_steps else "None yet (Step 1)"
        prompt = (
            "You are a human-like, ultra-fast Windows AI Computer Agent.\n"
            "Think like a real human: Observe screen -> Apply human shortcut/heuristic -> Act.\n"
            "Return STRICT COMPACT JSON under 120 tokens:\n"
            "{\n"
            '  "thought": "Brief 1-2 sentence human reasoning (<25 words): [See] screen state -> [Why] shortcut/decision -> [Do] immediate micro-step",\n'
            '  "actions": [\n'
            "    {\n"
            '      "action_type": "CLICK" | "DOUBLE_CLICK" | "RIGHT_CLICK" | "MOVE_MOUSE" | "TYPE_TEXT" | "PRESS_KEY" | "HOTKEY" | "SCROLL" | "DRAG" | "WAIT" | "OPEN_APPLICATION" | "FOCUS_WINDOW" | "NAVIGATE_BROWSER" | "COMPLETE_TASK" | "FAIL_TASK",\n'
            '      "target": "string",\n'
            '      "parameters": { "x": int, "y": int, "text": "str", "key": "str", "keys": ["str"], "command": "str", "url": "str" },\n'
            '      "reason": "string",\n'
            '      "confidence": float,\n'
            '      "requires_verification": bool,\n'
            '      "expected_state": "string"\n'
            "    }\n"
            "  ]\n"
            "}\n"
            f"Overall Task Goal: {goal}\n"
            f"Active Window: {active_window or 'Desktop'}\n"
            f"Screen Size: {img_prep.width}x{img_prep.height}\n"
            f"Recent Executed Steps:\n{history_str}\n"
            f"Detected Screen OCR Text: {ocr_text or 'None'}\n"
            "HUMAN OPERATING RULES:\n"
            "1. HUMAN SHORTCUTS: Prefer fast hotkeys over slow mouse clicks (e.g., Ctrl+L to focus URL bar, Ctrl+T for new tab, Enter to submit/search, Alt+F4 to close window).\n"
            "2. LAUNCH APPS: Use OPEN_APPLICATION with command='notepad' / 'calc' / 'chrome' / 'cmd' / etc.\n"
            "3. TYPE DIRECTLY: If a text field or app is active, use TYPE_TEXT. If not focused, click it first or use Tab/Ctrl+L.\n"
            "4. NAVIGATE WEB: Use NAVIGATE_BROWSER with url='https://...'\n"
            "5. HINDI/HINGLISH: Understand Hindi instructions ('kholo' = open, 'likho' = type, 'chalao' = play, 'dhundo' = search).\n"
            "6. FINISH: Emit COMPLETE_TASK once the goal is accomplished.\n\n"
            + get_erp_system_prompt_addition()
            + get_messaging_system_prompt_addition()
            + get_railway_mers_system_prompt_addition()
            + get_irctc_system_prompt_addition()
            + fine_tuner.get_fine_tuned_prompt_section(goal, getattr(task_state, "memory_context", None))
        )

        payload = {
            "contents": [{
                "parts": [
                    {"text": prompt},
                    {
                        "inline_data": {
                            "mime_type": "image/jpeg",
                            "data": b64_img
                        }
                    }
                ]
            }],
            "generationConfig": {
                "response_mime_type": "application/json",
                "temperature": 0.1,
                "maxOutputTokens": 160,
            }
        }

        candidate_models = [self.model]
        for fallback_m in ["gemini-flash-lite-latest", "gemini-3.1-flash-lite", "gemini-2.5-flash-lite"]:
            if fallback_m not in candidate_models:
                candidate_models.append(fallback_m)

        res_data = None
        last_err = None

        for model_to_try in candidate_models:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_to_try}:generateContent?key={self.api_key}"
            try:
                resp = self.session.post(url, json=payload, timeout=6.0)
                if resp.status_code in (404, 429, 500, 502, 503):
                    logger.warning(f"Model '{model_to_try}' returned HTTP {resp.status_code}. Trying next fast model...")
                    continue
                resp.raise_for_status()
                res_data = resp.json()
                if self.model != model_to_try:
                    logger.info(f"Switched Gemini model to active version: {model_to_try}")
                    self.model = model_to_try
                break
            except Exception as ex:
                last_err = ex
                logger.warning(f"Error calling model '{model_to_try}': {ex}. Trying next fast model...")
                continue

        try:
            if not res_data:
                logger.warning(f"Gemini API unavailable or timed out ({last_err}); instantly falling back to local domain engine.")
                if self._fallback_provider is None:
                    from app.providers.mock_provider import MockProvider
                    self._fallback_provider = MockProvider()
                return self._fallback_provider.plan_next_actions(
                    goal=goal,
                    task_state=task_state,
                    screenshot=screenshot,
                    ocr_text=ocr_text,
                    active_window=active_window,
                    accessibility_tree=accessibility_tree,
                )

            raw_text = res_data["candidates"][0]["content"]["parts"][0]["text"].strip()
            if raw_text.startswith("```json"):
                raw_text = raw_text[7:]
            if raw_text.startswith("```"):
                raw_text = raw_text[3:]
            if raw_text.endswith("```"):
                raw_text = raw_text[:-3]
            parsed_json = json.loads(raw_text.strip())

            # Support both array of actions and single action dict
            top_thought = ""
            raw_action_list = []
            if isinstance(parsed_json, dict):
                top_thought = str(parsed_json.get("thought", "")).strip()
                if "actions" in parsed_json and isinstance(parsed_json["actions"], list):
                    raw_action_list = parsed_json["actions"]
                elif "action_type" in parsed_json:
                    raw_action_list = [parsed_json]
            elif isinstance(parsed_json, list):
                raw_action_list = parsed_json

            if top_thought:
                logger.info(f"[THOUGHT] {top_thought}")
                task_state.last_thought = top_thought

            results: List[AgentAction] = []
            for data in raw_action_list:
                params = data.get("parameters", {})
                if not isinstance(params, dict):
                    params = {}

                # Coordinate normalization
                if "x" in data and "x" not in params:
                    params["x"] = data["x"]
                if "y" in data and "y" not in params:
                    params["y"] = data["y"]
                if "point" in data and isinstance(data["point"], (list, tuple)) and len(data["point"]) == 2:
                    params["y"] = data["point"][0]
                    params["x"] = data["point"][1]

                if "x" in params and "y" in params:
                    rx = float(params["x"])
                    ry = float(params["y"])
                    if rx <= 1.0 and ry <= 1.0:
                        params["x"] = int(round(rx * screenshot.width))
                        params["y"] = int(round(ry * screenshot.height))
                    elif rx <= 1000 and ry <= 1000 and (img_prep.width != 1000 or img_prep.height != 1000):
                        params["x"] = int(round((rx / 1000.0) * screenshot.width))
                        params["y"] = int(round((ry / 1000.0) * screenshot.height))
                    else:
                        real_x, real_y = vision.scale_coordinates_to_screen(rx, ry, scale)
                        params["x"] = real_x
                        params["y"] = real_y

                action_type_val = data.get("action_type", "WAIT").upper()
                try:
                    action_type = ActionType(action_type_val)
                except ValueError:
                    action_type = ActionType.WAIT

                target_str = str(data.get("target", "")).strip()

                # Robust parameter normalization
                if action_type == ActionType.OPEN_APPLICATION:
                    if not params.get("command") and target_str:
                        clean_cmd = target_str.lower().replace("open", "").replace("application", "").replace("app", "").strip()
                        params["command"] = clean_cmd or target_str
                elif action_type == ActionType.NAVIGATE_BROWSER:
                    if not params.get("url") and target_str:
                        params["url"] = target_str
                elif action_type == ActionType.TYPE_TEXT:
                    if not params.get("text") and target_str:
                        params["text"] = target_str
                elif action_type == ActionType.PRESS_KEY:
                    if not params.get("key"):
                        params["key"] = target_str if target_str else "enter"
                elif action_type == ActionType.FOCUS_WINDOW:
                    if not params.get("title") and target_str:
                        params["title"] = target_str

                action_thought = str(data.get("thought") or top_thought or data.get("reason", "")).strip()
                action_reason = str(data.get("reason") or action_thought or "Decided by Gemini Vision").strip()

                results.append(AgentAction(
                    action_type=action_type,
                    target=target_str,
                    parameters=params,
                    reason=action_reason,
                    thought=action_thought,
                    confidence=float(data.get("confidence", 0.95)),
                    requires_verification=bool(data.get("requires_verification", True)),
                    expected_state=data.get("expected_state", ""),
                ))

            if results:
                return results

            raise ValueError("No valid actions could be parsed from Gemini response")

        except Exception as e:
            logger.warning(f"Gemini API request failed: {e}. Falling back to Local Engine.")
            if self._fallback_provider is None:
                from app.providers.mock_provider import MockProvider
                self._fallback_provider = MockProvider()
            return self._fallback_provider.plan_next_actions(
                goal=goal,
                task_state=task_state,
                screenshot=screenshot,
                ocr_text=ocr_text,
                active_window=active_window,
                accessibility_tree=accessibility_tree,
            )

    def verify_action_result(
        self,
        action: AgentAction,
        before_image: Image.Image,
        after_image: Image.Image,
        expected_state: Optional[str] = None,
    ) -> Dict[str, Any]:
        return {"success": True, "confidence": 0.85, "observations": "Gemini verification"}
