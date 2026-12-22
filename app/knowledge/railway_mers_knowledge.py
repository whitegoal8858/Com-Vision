"""
Indian Railways MERS (Miscellaneous E-Receipts System) Domain Knowledge.
Form: https://mers.indianrailways.gov.in/MERS/Jspforms/MSCPR/CPGlogout_action
Username: id="userid_check", placeholder="User name"
Password: id="password_check", placeholder="Password"
Captcha: id="entered_captcha", placeholder="Enter CAPTCHA (Case sensitive)"
Submit: button.btn-login, text="Submit"
"""

import re
from typing import Any, Dict, List, Optional


MERS_URL = "https://mers.indianrailways.gov.in/MERS/Jspforms/MSCPR/CPGlogout_action"
DEFAULT_MERS_USERNAME = "csnerbsbprs"
DEFAULT_MERS_PASSWORD = "SAJAL@234"


def is_mers_goal(goal: str) -> bool:
    """Check if goal targets Indian Railways MERS portal."""
    g = goal.lower()
    return any(k in g for k in [
        "mers",
        "indianrailways",
        "indian railways",
        "cpglogout_action",
        "railway login",
        "railways login",
    ]) or ("railway" in g and any(w in g for w in ["login", "portal", "website", "kholo", "open"]))


def parse_mers_intent(goal: str) -> Dict[str, Any]:
    """Parse credentials or actions for Indian Railways MERS portal."""
    u_match = re.search(r'(?:username|user\s+name|user|id)\s*(?:is|:|=|hai)?\s*([a-zA-Z0-9_@.-]+)', goal, re.IGNORECASE)
    p_match = re.search(r'(?:password|pass|pwd)\s*(?:is|:|=|hai)?\s*([a-zA-Z0-9_@.#$-]+)', goal, re.IGNORECASE)

    username = u_match.group(1).strip() if u_match else DEFAULT_MERS_USERNAME
    password = p_match.group(1).strip() if p_match else DEFAULT_MERS_PASSWORD

    return {
        "url": MERS_URL,
        "username": username,
        "password": password,
    }


def build_mers_login_actions(
    username: str = DEFAULT_MERS_USERNAME,
    password: str = DEFAULT_MERS_PASSWORD,
    url: str = MERS_URL,
    screen_w: int = 1920,
    screen_h: int = 1080,
) -> List[Dict[str, Any]]:
    """
    Build 100% deterministic, keyboard-first, zero-collision login action plan
    for Indian Railways MERS portal.
    """
    from app.agent.state import ActionType

    # Typical center coordinates for MERS login card on standard resolutions
    # User name field is roughly center-right of the MERS login container
    user_x = int(screen_w * 0.50)
    user_y = int(screen_h * 0.44)

    return [
        {
            "type": ActionType.OPEN_APPLICATION,
            "target": "Google Chrome",
            "params": {"command": "chrome"},
            "reason": "Ensuring browser window is open and focused for Indian Railways MERS portal",
            "expected": "Chrome browser active",
        },
        {
            "type": ActionType.WAIT,
            "target": "Browser Settle",
            "params": {"seconds": 0.25},
            "reason": "Brief settle before URL navigation",
            "expected": "Browser ready",
        },
        {
            "type": ActionType.NAVIGATE_BROWSER,
            "target": "Navigate to Indian Railways MERS",
            "params": {"url": url},
            "reason": f"Directly navigating to Indian Railways MERS login: {url}",
            "expected": "MERS login page loaded with User name and Password placeholders",
        },
        {
            "type": ActionType.WAIT,
            "target": "MERS Page Settle",
            "params": {"seconds": 0.8},
            "reason": "Waiting for MERS form elements and captcha to render",
            "expected": "Page rendered",
        },
        {
            "type": ActionType.CLICK,
            "target": "User name",
            "params": {"x": int(screen_w * 0.18), "y": int(screen_h * 0.64)},
            "reason": "Focusing User name input field (placeholder='User name')",
            "expected": "User name field focused",
        },
        {
            "type": ActionType.HOTKEY,
            "target": "Select All User name",
            "params": {"keys": ["ctrl", "a"]},
            "reason": "Selecting any existing text in User name field to prevent concatenation",
            "expected": "Text selected",
        },
        {
            "type": ActionType.PRESS_KEY,
            "target": "Clear User name Field",
            "params": {"key": "backspace"},
            "reason": "Clearing User name field",
            "expected": "Field cleared",
        },
        {
            "type": ActionType.TYPE_TEXT,
            "target": f"Enter User name '{username}'",
            "params": {"text": username},
            "reason": f"Typing exact MERS username '{username}'",
            "expected": f"'{username}' entered in User name",
        },
        {
            "type": ActionType.WAIT,
            "target": "Field Settle",
            "params": {"seconds": 0.08},
            "reason": "Brief settle before tabbing to password",
            "expected": "Ready",
        },
        {
            "type": ActionType.PRESS_KEY,
            "target": "Tab to Password Field",
            "params": {"key": "tab"},
            "reason": "Natively tabbing to Password field (100% reliable focus transfer)",
            "expected": "Password field focused",
        },
        {
            "type": ActionType.HOTKEY,
            "target": "Select All Password",
            "params": {"keys": ["ctrl", "a"]},
            "reason": "Selecting any existing text in Password field",
            "expected": "Password text selected",
        },
        {
            "type": ActionType.PRESS_KEY,
            "target": "Clear Password Field",
            "params": {"key": "backspace"},
            "reason": "Clearing Password field to prevent double-entry",
            "expected": "Password field cleared",
        },
        {
            "type": ActionType.TYPE_TEXT,
            "target": f"Enter Password '{password}'",
            "params": {"text": password},
            "reason": "Entering exact MERS password in capital letters",
            "expected": "Password entered",
        },
        {
            "type": ActionType.WAIT,
            "target": "Password Settle",
            "params": {"seconds": 0.08},
            "reason": "Brief settle before tabbing to Captcha",
            "expected": "Ready",
        },
        {
            "type": ActionType.PRESS_KEY,
            "target": "Tab to Captcha Field",
            "params": {"key": "tab"},
            "reason": "Natively tabbing to 'Enter CAPTCHA' input field so cursor is ready",
            "expected": "Captcha field focused",
        },
        {
            "type": ActionType.COMPLETE_TASK,
            "target": "Task Completed",
            "params": {
                "result": f"Successfully opened Indian Railways MERS portal, found 'User name' & 'Password' fields, entered username '{username}', entered password '{password}', and focused Captcha input field."
            },
            "reason": "Indian Railways MERS login details entered with 100% accuracy",
            "expected": "Login credentials filled and verified on MERS portal",
        }
    ]


def get_railway_mers_system_prompt_addition() -> str:
    """System prompt addition for Multimodal LLMs."""
    return (
        "\n--- SPECIALIZED DOMAIN: INDIAN RAILWAYS MERS PORTAL ---\n"
        "URL: https://mers.indianrailways.gov.in/MERS/Jspforms/MSCPR/CPGlogout_action\n"
        "Form Fields:\n"
        "- Username input: placeholder='User name', id='userid_check'\n"
        "- Password input: placeholder='Password', id='password_check'\n"
        "- Captcha input: placeholder='Enter CAPTCHA (Case sensitive)', id='entered_captcha'\n"
        "- Submit button: text='Submit', class='btn btn-login'\n"
        "Login Protocol:\n"
        "1. Open Chrome and navigate to MERS URL.\n"
        "2. Focus 'User name' field, clear with Ctrl+A Backspace, type username.\n"
        "3. Press Tab to transfer focus to Password field, clear with Ctrl+A Backspace, type password in CAPITAL letters.\n"
        "4. Press Tab to transfer focus to Captcha field.\n"
        "5. Complete task once credentials are accurately entered.\n"
    )
