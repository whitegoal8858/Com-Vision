import json
import os
import re
from pathlib import Path
from typing import Any, Dict, Optional, Tuple
from app.logging.logger import logger

CREDENTIALS_FILE = Path(__file__).resolve().parent.parent.parent / "config" / "erp_credentials.json"

DEFAULT_CREDENTIALS = {
    "currency": {
        "module_name": "Currency Accounting",
        "username": "Currency",
        "password": "123",
    },
    "office_accounts": {
        "module_name": "Office Accounts Portal",
        "username": "1604as",
        "password": "123",
    },
    "admin": {
        "module_name": "System Admin",
        "username": "admin",
        "password": "123",
    }
}


def load_erp_credentials() -> Dict[str, Any]:
    """Load credentials from JSON config file with fallback to defaults."""
    if CREDENTIALS_FILE.exists():
        try:
            with open(CREDENTIALS_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            logger.warning(f"Failed to read {CREDENTIALS_FILE}: {e}")
    return DEFAULT_CREDENTIALS


def get_credentials_for_goal(goal: str, target_url: str = "") -> Tuple[str, str]:
    """
    Extracts or retrieves appropriate credentials for the task goal.
    1. If user explicitly provided credentials in the prompt (e.g. 'username 1604as password 123'), use them.
    2. Otherwise, look up module-specific persistent credentials (e.g. Currency -> 'Currency' / '123').
    """
    text = (goal + " " + target_url).lower()

    # 1. Check for explicit user-provided credentials in goal
    u_match = re.search(r'(?:username|user\s+name|user|id)\s*(?:is|:|=|hai)?\s*([a-zA-Z0-9_@.-]+)', goal, re.IGNORECASE)
    p_match = re.search(r'(?:password|pass|pwd)\s*(?:is|:|=|hai)?\s*([a-zA-Z0-9_@.#$-]+)', goal, re.IGNORECASE)

    explicit_user = u_match.group(1).strip() if u_match else None
    explicit_pass = p_match.group(1).strip() if p_match else None

    if explicit_user and explicit_pass:
        return explicit_user, explicit_pass

    creds_data = load_erp_credentials()

    # 2. Check for Indian Railways MERS Portal match
    if any(k in text for k in ["mers", "indian railways", "railway", "cpglogout_action", "indianrailways"]):
        mers_cfg = creds_data.get("mers_railway", {
            "username": "csnerbsbprs",
            "password": "SAJAL@234"
        })
        u = explicit_user or mers_cfg.get("username", "csnerbsbprs")
        p = explicit_pass or mers_cfg.get("password", "SAJAL@234")
        return u, p

    # 3. Check for Currency module match
    if any(k in text for k in ["currency", "aed", "dirham", "forex", "exchange", "purchase", "kharid"]):
        curr_cfg = creds_data.get("currency", DEFAULT_CREDENTIALS["currency"])
        u = explicit_user or curr_cfg.get("username", "Currency")
        p = explicit_pass or curr_cfg.get("password", "123")
        return u, p

    # 3. Check for Admin module match
    if any(k in text for k in ["admin.php", "system admin", "admin"]):
        admin_cfg = creds_data.get("admin", DEFAULT_CREDENTIALS["admin"])
        u = explicit_user or admin_cfg.get("username", "admin")
        p = explicit_pass or admin_cfg.get("password", "123")
        return u, p

    # 4. Default to Office Accounts Portal
    oa_cfg = creds_data.get("office_accounts", DEFAULT_CREDENTIALS["office_accounts"])
    u = explicit_user or oa_cfg.get("username", "1604as")
    p = explicit_pass or oa_cfg.get("password", "123")
    return u, p
