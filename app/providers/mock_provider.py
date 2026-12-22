import re
import time
import urllib.parse
from typing import Any, Dict, List, Optional
from PIL import Image
import pyautogui
from app.agent.state import ActionType, AgentAction, TaskState
from app.logging.logger import logger
from app.providers.base import BaseLLMProvider
from app.knowledge.credentials import get_credentials_for_goal
from app.knowledge.messaging_knowledge import parse_messaging_intent


class MockProvider(BaseLLMProvider):
    """
    Dynamic Autonomous Planner & Testing Provider.
    Parses user goals (including compound multi-step Hinglish/English instructions)
    and dynamically executes multi-application workflows with real mouse, keyboard, and OCR.
    """

    def __init__(self):
        self.step_index = 0
        self._cached_plan: Optional[List[Dict[str, Any]]] = None
        self._last_goal: str = ""
        self._login_injected: bool = False

    def _build_login_steps(self, uname: str, pwd: str, w: int, h: int) -> List[Dict[str, Any]]:
        """Unified, keyboard-first, zero-collision login step generator."""
        return [
            {
                "type": ActionType.CLICK,
                "target": "Username Input Field",
                "params": {"x": int(w * 0.5), "y": int(h * 0.40)},
                "reason": f"Focusing User ID input field for '{uname}'",
                "expected": "User ID field focused"
            },
            {
                "type": ActionType.HOTKEY,
                "target": "Select All User ID",
                "params": {"keys": ["ctrl", "a"]},
                "reason": "Selecting any existing text in User ID field",
                "expected": "Text selected"
            },
            {
                "type": ActionType.PRESS_KEY,
                "target": "Clear User ID Field",
                "params": {"key": "backspace"},
                "reason": "Deleting existing text in User ID field to prevent concatenation",
                "expected": "User ID field cleared"
            },
            {
                "type": ActionType.TYPE_TEXT,
                "target": f"Enter Username '{uname}'",
                "params": {"text": uname},
                "reason": f"Entering User ID '{uname}'",
                "expected": f"'{uname}' typed into User ID"
            },
            {
                "type": ActionType.WAIT,
                "target": "Field Settle",
                "params": {"seconds": 0.15},
                "reason": "Brief settle before tab navigation",
                "expected": "Ready"
            },
            {
                "type": ActionType.PRESS_KEY,
                "target": "Tab to Password Field",
                "params": {"key": "tab"},
                "reason": "Natively tabbing to Password field (100% reliable focus transfer)",
                "expected": "Password field focused"
            },
            {
                "type": ActionType.HOTKEY,
                "target": "Select All Password",
                "params": {"keys": ["ctrl", "a"]},
                "reason": "Selecting any existing text in Password field",
                "expected": "Password text selected"
            },
            {
                "type": ActionType.PRESS_KEY,
                "target": "Clear Password Field",
                "params": {"key": "backspace"},
                "reason": "Deleting existing text in password field",
                "expected": "Password field cleared"
            },
            {
                "type": ActionType.TYPE_TEXT,
                "target": "Enter Password",
                "params": {"text": pwd},
                "reason": "Entering account password into focused password field",
                "expected": "Password entered"
            },
            {
                "type": ActionType.WAIT,
                "target": "Password Settle",
                "params": {"seconds": 0.15},
                "reason": "Brief settle before submission",
                "expected": "Ready"
            },
            {
                "type": ActionType.PRESS_KEY,
                "target": "Submit Form Enter",
                "params": {"key": "enter"},
                "reason": "Submitting login form via Enter key",
                "expected": "Form submitted"
            },
            {
                "type": ActionType.CLICK,
                "target": "Login Button",
                "params": {"x": int(w * 0.5), "y": int(h * 0.56)},
                "reason": "Ensuring submission by clicking Login button",
                "expected": "Login in progress"
            },
            {
                "type": ActionType.WAIT,
                "target": "Dashboard Login Settle",
                "params": {"seconds": 1.2},
                "reason": "Waiting for account session initialization",
                "expected": "Account dashboard visible"
            }
        ]

    def _parse_goal_into_plan(self, goal: str, w: int, h: int) -> List[Dict[str, Any]]:
        """
        Universal Natural Language Intent & Dynamic Task Planner.
        Understands ANY English, Hindi, or Hinglish command across applications,
        web browsing, calculations, terminal commands, and system hotkeys.
        """
        text = goal.strip()
        text_lower = text.lower()

        # 0. Check for Fine-Tuned Demonstration or Learned Skill
        try:
            from app.agent.fine_tuner import fine_tuner
            trained = fine_tuner.find_trained_skill(goal)
            if trained and trained.get("steps"):
                res_steps = []
                for s in trained["steps"]:
                    act_type_str = s.get("action_type") or s.get("type", "CLICK")
                    res_steps.append({
                        "type": ActionType(act_type_str),
                        "target": s.get("target", "Fine-tuned action"),
                        "params": s.get("parameters", {}),
                        "reason": s.get("reason", f"Fine-tuned demonstration for '{goal}'"),
                        "expected": s.get("expected_state", "Done"),
                    })
                return res_steps
        except Exception:
            pass

        # Known application mappings (sorted by phrase length descending)
        APP_MAPPINGS = [
            ("google chrome", "chrome"), ("microsoft edge", "msedge"), ("command prompt", "cmd"),
            ("file explorer", "explorer"), ("task manager", "taskmgr"), ("control panel", "control"),
            ("snipping tool", "snippingtool"), ("vs code", "code"), ("vscode", "code"),
            ("chrome", "chrome"), ("edge", "msedge"), ("brave", "brave"), ("firefox", "firefox"),
            ("notepad", "notepad"), ("calculator", "calc"), ("calc", "calc"), ("paint", "mspaint"),
            ("mspaint", "mspaint"), ("cmd", "cmd"), ("terminal", "wt"), ("powershell", "powershell"),
            ("explorer", "explorer"), ("settings", "ms-settings:"), ("taskmgr", "taskmgr"),
            ("spotify", "spotify"), ("whatsapp", "whatsapp"), ("telegram", "telegram"),
            ("discord", "discord"), ("word", "winword"), ("excel", "excel"), ("powerpoint", "powerpnt")
        ]

        # 0.000 Specialized IRCTC Train Search & Status Flow
        # Handles commands like:
        # - "irctc website kholo and usme gct se gtnr 11 september ko train ka status batao"
        # - "open irctc and check train from GCT to GTNR on 11 Sept"
        from app.knowledge.irctc_knowledge import is_irctc_goal, parse_irctc_intent, build_irctc_train_search_plan
        if is_irctc_goal(text_lower):
            irctc_data = parse_irctc_intent(text)
            return build_irctc_train_search_plan(
                from_code=irctc_data["from_code"],
                to_code=irctc_data["to_code"],
                journey_date=irctc_data["journey_date"],
                screen_w=w,
                screen_h=h,
            )

        # 0.00 Specialized Indian Railways MERS Portal Flow
        # Handles commands like:
        # - "https://mers.indianrailways.gov.in/MERS/Jspforms/MSCPR/CPGlogout_action username csnerbsbprs password SAJAL@234"
        # - "open mers and login"
        from app.knowledge.railway_mers_knowledge import is_mers_goal, parse_mers_intent, build_mers_login_actions
        if is_mers_goal(text_lower):
            mers_data = parse_mers_intent(text)
            return build_mers_login_actions(
                username=mers_data["username"],
                password=mers_data["password"],
                url=mers_data["url"],
                screen_w=w,
                screen_h=h,
            )

        # 0.0 Specialized WhatsApp & Desktop Messaging Flow
        # Handles commands like:
        # - "okay now open whatsapp and search for Mata shree and send them hii"
        # - "whatsapp kholo and usme ek contact search karo and usko hii bhejo"
        # - "whatsapp me Dipanshi Singh ko message bhejo"
        is_whatsapp_task = "whatsapp" in text_lower or (
            any(k in text_lower for k in ["chat", "message", "msg", "bhejo"]) and any(app_name in text_lower for app_name in ["whatsapp", "telegram"])
        )

        if is_whatsapp_task:
            intent = parse_messaging_intent(text)
            contact = intent.get("contact")
            message = intent.get("message")
            app_cmd = intent.get("app") or "whatsapp"

            plan: List[Dict[str, Any]] = []

            # Step 1: Open WhatsApp desktop app
            plan.append({
                "type": ActionType.OPEN_APPLICATION,
                "target": "WhatsApp",
                "params": {"command": app_cmd},
                "reason": "Opening WhatsApp application or bringing it to foreground",
                "expected": "WhatsApp application is open and active on screen"
            })
            plan.append({
                "type": ActionType.WAIT,
                "target": "WhatsApp Interface Settle",
                "params": {"seconds": 0.5},
                "reason": "Waiting for WhatsApp UI to settle",
                "expected": "WhatsApp ready"
            })

            # Step 2: Contact Search
            if contact:
                plan.append({
                    "type": ActionType.HOTKEY,
                    "target": "Focus WhatsApp Search Bar",
                    "params": {"keys": ["ctrl", "f"]},
                    "reason": "Focusing search bar in WhatsApp via Ctrl + F shortcut",
                    "expected": "Search input field focused"
                })
                plan.append({
                    "type": ActionType.WAIT,
                    "target": "Search Focus Settle",
                    "params": {"seconds": 0.15},
                    "reason": "Waiting for search cursor focus",
                    "expected": "Ready to type contact"
                })
                plan.append({
                    "type": ActionType.TYPE_TEXT,
                    "target": f"Search Contact '{contact}'",
                    "params": {"text": contact},
                    "reason": f"Typing contact name '{contact}' into search bar",
                    "expected": f"'{contact}' typed into search"
                })
                plan.append({
                    "type": ActionType.WAIT,
                    "target": "Search Results Stabilization",
                    "params": {"seconds": 0.6},
                    "reason": "Waiting for contact search results to load",
                    "expected": "Contact search results visible"
                })
                plan.append({
                    "type": ActionType.PRESS_KEY,
                    "target": f"Open Chat with '{contact}'",
                    "params": {"key": "enter"},
                    "reason": f"Opening chat thread with '{contact}' via Enter",
                    "expected": f"Chat with '{contact}' opened"
                })
                plan.append({
                    "type": ActionType.WAIT,
                    "target": "Chat Thread Settle",
                    "params": {"seconds": 0.4},
                    "reason": "Allowing chat messages and input field to load",
                    "expected": "Chat conversation active"
                })

            # Step 3: Message Send
            if message:
                plan.append({
                    "type": ActionType.TYPE_TEXT,
                    "target": f"Type Message: '{message}'",
                    "params": {"text": message},
                    "reason": f"Typing message '{message}' into chat message box",
                    "expected": f"Message '{message}' entered"
                })
                plan.append({
                    "type": ActionType.WAIT,
                    "target": "Message Settle",
                    "params": {"seconds": 0.15},
                    "reason": "Message input settle",
                    "expected": "Ready to send"
                })
                plan.append({
                    "type": ActionType.PRESS_KEY,
                    "target": "Send Message",
                    "params": {"key": "enter"},
                    "reason": "Sending message to contact via Enter key",
                    "expected": "Message sent into chat"
                })
                plan.append({
                    "type": ActionType.WAIT,
                    "target": "Message Sent Confirmation",
                    "params": {"seconds": 0.6},
                    "reason": "Observing sent message tick/bubble in chat",
                    "expected": "Message delivered"
                })

            plan.append({
                "type": ActionType.COMPLETE_TASK,
                "target": "WhatsApp Task Completed",
                "params": {"result": f"Successfully opened WhatsApp, searched contact '{contact or 'requested'}', and sent message '{message or ''}'."},
                "reason": "Complete WhatsApp messaging workflow verified",
                "expected": "Finished"
            })
            return plan

        # 0. Specialized Office Accounts & Currency Accounting Flow
        # Handles commands like:
        # - "currency accounting open karo and usme aed 500 24.5 ke rate se purchase karo"
        # - "open currency accounting and buy 500 AED at 24.5"
        # - "currency accounting me jao and aed 1000 24 rate par sell karo"
        # - "currency accounting open karo"
        CURRENCIES = ["AED", "USD", "EUR", "SAR", "GBP", "THB", "SGD", "KWD", "QAR", "OMR", "CAD", "AUD", "MYR", "JPY"]
        CURR_ALIASES = {
            "dirham": "AED", "dollar": "USD", "euro": "EUR", "riyal": "SAR", "pound": "GBP",
            "baht": "THB", "dinar": "KWD", "yen": "JPY"
        }

        is_currency_erp = any(k in text_lower for k in [
            "currency accounting", "currency exchange", "currency module", "accounting.php",
            "currency.php", "office accounts", "currency me", "currency mai"
        ]) or (
            ("currency" in text_lower or any(c.lower() in text_lower for c in ["aed", "dirham", "sar", "riyal", "usd"]))
            and any(k in text_lower for k in ["purchase", "buy", "sell", "sale", "kharid", "kharido", "kharidna", "bech", "becho", "rate", "accounting"])
        )

        if is_currency_erp:
            curr = None
            for c in CURRENCIES:
                if re.search(r'\b' + c.lower() + r'\b', text_lower):
                    curr = c
                    break
            if not curr:
                for al, code in CURR_ALIASES.items():
                    if al in text_lower:
                        curr = code
                        break

            mode = "SELL" if any(k in text_lower for k in ["sell", "sale", "bech", "becho", "bechna"]) else "BUY"

            # Rate extraction
            rate = None
            rm = re.search(r'(?:(?:at|@|ke|pe)?\s*rate\s*(?:of|se|is|pe|par|:)?\s*(\d+(?:\.\d+)?))|(\d+(?:\.\d+)?)\s*(?:ke\s*rate|bhav|rate)', text_lower)
            if rm:
                rate = rm.group(1) or rm.group(2)
            elif curr:
                m_floats = re.findall(r'\b\d+\.\d+\b', text_lower)
                if m_floats:
                    rate = m_floats[0]

            # Amount extraction
            amount = None
            if curr:
                am = re.search(r'\b' + curr.lower() + r'\s*(\d+(?:\.\d+)?)\b', text_lower)
                if am:
                    amount = am.group(1)
                else:
                    am2 = re.search(r'\b(\d+(?:\.\d+)?)\s*' + curr.lower() + r'\b', text_lower)
                    if am2:
                        amount = am2.group(1)

            if not amount:
                nums = re.findall(r'\b\d+(?:\.\d+)?\b', text_lower)
                for n in nums:
                    if n != rate:
                        amount = n
                        break

            currency_url = "http://localhost/Office%20Accounts/currency/currency.php"

            plan = []
            plan.append({
                "type": ActionType.OPEN_APPLICATION,
                "target": "Chrome Browser",
                "params": {"command": "chrome"},
                "reason": "Ensuring browser window is active for Currency Accounting",
                "expected": "Browser open"
            })
            plan.append({
                "type": ActionType.WAIT,
                "target": "Browser Settle",
                "params": {"seconds": 0.3},
                "reason": "Allowing browser window to settle",
                "expected": "Browser ready"
            })
            plan.append({
                "type": ActionType.NAVIGATE_BROWSER,
                "target": "Navigate to Currency Accounting",
                "params": {"url": currency_url},
                "reason": "Directly navigating to Currency Accounting ERP module",
                "expected": "Currency Accounting module loaded"
            })
            plan.append({
                "type": ActionType.WAIT,
                "target": "Currency Module Page Load",
                "params": {"seconds": 0.8},
                "reason": "Waiting for Currency Accounting page and data table to render",
                "expected": "Currency page rendered"
            })

            # Check for tab navigation
            tab_target = None
            if any(k in text_lower for k in ["recent ledger", "ledger tab", "ledger me", "ledger kholo"]):
                tab_target = "Recent Ledger"
            elif any(k in text_lower for k in ["sales analysis", "analysis"]):
                tab_target = "Sales Analysis"
            elif any(k in text_lower for k in ["currency master", "master"]):
                tab_target = "Currency Master"

            if tab_target:
                plan.append({
                    "type": ActionType.CLICK,
                    "target": f"Tab '{tab_target}'",
                    "params": {"x": int(w * 0.32), "y": int(h * 0.18)},
                    "reason": f"Switching to '{tab_target}' tab in Currency Accounting",
                    "expected": f"Tab '{tab_target}' opened"
                })
                plan.append({
                    "type": ActionType.WAIT,
                    "target": f"'{tab_target}' View Stabilization",
                    "params": {"seconds": 0.6},
                    "reason": f"Waiting for '{tab_target}' to load",
                    "expected": f"'{tab_target}' ready"
                })
                plan.append({
                    "type": ActionType.COMPLETE_TASK,
                    "target": "Currency Tab Navigation Completed",
                    "params": {"result": f"Successfully opened Currency Accounting and navigated to '{tab_target}' tab."},
                    "reason": "Tab navigation accomplished",
                    "expected": "Finished"
                })
                return plan

            # If user specified a transaction entry (currency + amount + rate)
            if curr and amount and rate:
                if mode == "SELL":
                    plan.append({
                        "type": ActionType.HOTKEY,
                        "target": "Toggle SELL Mode",
                        "params": {"keys": ["ctrl", "space"]},
                        "reason": "Toggling transaction mode to SELL using ERP shortcut",
                        "expected": "SELL mode active"
                    })
                    plan.append({
                        "type": ActionType.WAIT,
                        "target": "Mode Settle",
                        "params": {"seconds": 0.2},
                        "reason": "Mode transition",
                        "expected": "Ready"
                    })

                # Select currency input
                plan.append({
                    "type": ActionType.CLICK,
                    "target": "Currency Search Input",
                    "params": {"x": int(w * 0.16), "y": int(h * 0.40)},
                    "reason": f"Clicking Currency search field to select '{curr}'",
                    "expected": "Currency input focused"
                })
                plan.append({
                    "type": ActionType.HOTKEY,
                    "target": "Select All Currency Text",
                    "params": {"keys": ["ctrl", "a"]},
                    "reason": "Clearing any previous currency selection",
                    "expected": "Currency input cleared"
                })
                plan.append({
                    "type": ActionType.TYPE_TEXT,
                    "target": f"Select Currency '{curr}'",
                    "params": {"text": curr},
                    "reason": f"Typing currency code '{curr}' into autocomplete",
                    "expected": f"'{curr}' typed into currency search"
                })
                plan.append({
                    "type": ActionType.PRESS_KEY,
                    "target": "Confirm Currency",
                    "params": {"key": "enter"},
                    "reason": "Confirming currency selection and advancing cursor",
                    "expected": "Currency chosen"
                })
                plan.append({
                    "type": ActionType.WAIT,
                    "target": "Currency Select Settle",
                    "params": {"seconds": 0.15},
                    "reason": "Field transition settle",
                    "expected": "Ready"
                })

                # Currency Amount
                plan.append({
                    "type": ActionType.CLICK,
                    "target": "Currency Amount Field",
                    "params": {"x": int(w * 0.32), "y": int(h * 0.40)},
                    "reason": f"Focusing Currency Amount input to enter '{amount}'",
                    "expected": "Currency amount field focused"
                })
                plan.append({
                    "type": ActionType.HOTKEY,
                    "target": "Select All Amount",
                    "params": {"keys": ["ctrl", "a"]},
                    "reason": "Clearing amount input",
                    "expected": "Amount field cleared"
                })
                plan.append({
                    "type": ActionType.TYPE_TEXT,
                    "target": f"Enter Amount '{amount}'",
                    "params": {"text": str(amount)},
                    "reason": f"Entering currency quantity '{amount}'",
                    "expected": f"'{amount}' entered into amount field"
                })
                plan.append({
                    "type": ActionType.PRESS_KEY,
                    "target": "Advance to Rate Field",
                    "params": {"key": "tab"},
                    "reason": "Tabbing to Rate (INR) input",
                    "expected": "Rate field focused"
                })

                # Rate (INR)
                plan.append({
                    "type": ActionType.CLICK,
                    "target": "Rate Field",
                    "params": {"x": int(w * 0.46), "y": int(h * 0.40)},
                    "reason": f"Focusing Rate (INR) field to enter '{rate}'",
                    "expected": "Rate field focused"
                })
                plan.append({
                    "type": ActionType.HOTKEY,
                    "target": "Select All Rate",
                    "params": {"keys": ["ctrl", "a"]},
                    "reason": "Clearing rate input",
                    "expected": "Rate field cleared"
                })
                plan.append({
                    "type": ActionType.TYPE_TEXT,
                    "target": f"Enter Rate '{rate}'",
                    "params": {"text": str(rate)},
                    "reason": f"Entering exchange rate '{rate}' INR",
                    "expected": f"'{rate}' entered into rate field"
                })
                plan.append({
                    "type": ActionType.WAIT,
                    "target": "Line Total Calculation",
                    "params": {"seconds": 0.25},
                    "reason": "Allowing frontend to compute total INR valuation",
                    "expected": "Total computed"
                })

                # Save Transaction via ERP shortcut (Ctrl + Enter)
                plan.append({
                    "type": ActionType.HOTKEY,
                    "target": "Save Currency Transaction",
                    "params": {"keys": ["ctrl", "enter"]},
                    "reason": "Triggering fast-entry Save Transaction shortcut (Ctrl + Enter)",
                    "expected": "Transaction saved / previewed"
                })
                plan.append({
                    "type": ActionType.WAIT,
                    "target": "Save Confirmation Settle",
                    "params": {"seconds": 0.8},
                    "reason": "Waiting for transaction save confirmation modal or ledger update",
                    "expected": "Transaction recorded in ledger"
                })
                plan.append({
                    "type": ActionType.COMPLETE_TASK,
                    "target": "Currency Transaction Completed",
                    "params": {"result": f"Successfully entered currency transaction: {mode} {amount} {curr} @ {rate} INR in Currency Accounting ERP and saved transaction."},
                    "reason": "Complete currency entry workflow executed successfully",
                    "expected": "Finished"
                })
                return plan

            # Just open Currency Accounting
            plan.append({
                "type": ActionType.COMPLETE_TASK,
                "target": "Currency Accounting Opened",
                "params": {"result": "Successfully navigated to Currency Accounting ERP module and confirmed ready state."},
                "reason": "Currency Accounting opened as requested",
                "expected": "Finished"
            })
            return plan

        # 1. Direct Web Application / Portal Flow (e.g. accounts.shreeshubhtravel.com, login credentials, tabs)
        url_pattern = r'\b((?:https?://)?(?:[a-zA-Z0-9-]+\.)+[a-zA-Z]{2,}(?:/[^\s]*)?)\b'
        raw_urls = re.findall(url_pattern, text)
        explicit_urls = [
            u for u in raw_urls 
            if (any(u.lower().endswith(tld) for tld in ['.com', '.org', '.net', '.in', '.co', '.io', '.ai', '.edu', '.gov']) or '/' in u)
            and not u.lower().startswith('google.')
        ]

        if explicit_urls:
            target_url = explicit_urls[0]
            full_url = "https://" + target_url if not target_url.startswith("http://") and not target_url.startswith("https://") else target_url

            plan: List[Dict[str, Any]] = []
            plan.append({
                "type": ActionType.OPEN_APPLICATION,
                "target": "Chrome Browser",
                "params": {"command": "chrome"},
                "reason": "Launching Chrome for web portal",
                "expected": "Chrome open"
            })
            plan.append({
                "type": ActionType.WAIT,
                "target": "Browser Settle",
                "params": {"seconds": 0.3},
                "reason": "Waiting for browser window to be ready",
                "expected": "Browser active"
            })
            plan.append({
                "type": ActionType.NAVIGATE_BROWSER,
                "target": f"Navigate to {target_url}",
                "params": {"url": full_url},
                "reason": f"Directly navigating to portal {full_url}",
                "expected": f"Portal {target_url} loaded"
            })
            plan.append({
                "type": ActionType.WAIT,
                "target": "Portal Page Load",
                "params": {"seconds": 1.0},
                "reason": "Waiting for web portal and form fields to render",
                "expected": "Portal rendered"
            })

            # Check credentials & login requirement
            u_match = re.search(r'(?:username|user\s+name|user|id)\s*(?:is|:|=|hai)?\s*([a-zA-Z0-9_@.-]+)', text, re.IGNORECASE)
            p_match = re.search(r'(?:password|pass|pwd)\s*(?:is|:|=|hai)?\s*([a-zA-Z0-9_@.#$-]+)', text, re.IGNORECASE)
            has_login = bool(re.search(r'\b(login|sign\s*in|submit|log\s*in)\b', text, re.IGNORECASE))

            if has_login or u_match or p_match or "login" in full_url.lower() or "accounts.shreeshubhtravel.com" in full_url.lower():
                uname, pwd = get_credentials_for_goal(text, full_url)
                plan.extend(self._build_login_steps(uname, pwd, w, h))

            # Tab / internal section navigation (e.g. daily ledger)
            tm = re.search(r'(?:after\s*ward|after\s*that|fir|uske\s*baad|then|login\s*karo|and)\s+([a-zA-Z0-9\s]{2,30}?)\s*(?:mai|me|par|pe)?\s*(?:tab|button|link|menu)', text, re.IGNORECASE)
            if tm:
                raw_tab = tm.group(1).strip()
                tab_name = re.sub(r'^(?:and|after\s*ward|after\s*that|fir|then|ward|uske\s*baad)\s*', '', raw_tab, flags=re.IGNORECASE).strip()
                if tab_name and len(tab_name) > 2:
                    plan.append({
                        "type": ActionType.CLICK,
                        "target": f"Tab '{tab_name}'",
                        "params": {"x": int(w * 0.35), "y": int(h * 0.25)},
                        "reason": f"Clicking tab '{tab_name}' in account portal",
                        "expected": f"Tab '{tab_name}' opened"
                    })
                    plan.append({
                        "type": ActionType.WAIT,
                        "target": f"'{tab_name}' Page Settle",
                        "params": {"seconds": 1.0},
                        "reason": f"Observing tab '{tab_name}' contents",
                        "expected": f"'{tab_name}' loaded"
                    })

            # Secondary tasks: New Tab / YouTube song
            has_new_tab = any(k in text_lower for k in ['new tab', 'naya tab', 'tab open', 'tab kholo', 'plus new tab'])
            has_yt = any(k in text_lower for k in ['youtube', 'song', 'music', 'gaana', 'gana'])
            if has_new_tab or has_yt:
                plan.append({
                    "type": ActionType.HOTKEY,
                    "target": "New Browser Tab",
                    "params": {"keys": ["ctrl", "t"]},
                    "reason": "Opening new browser tab for secondary task",
                    "expected": "New tab opened"
                })
                plan.append({
                    "type": ActionType.WAIT,
                    "target": "Tab Settle",
                    "params": {"seconds": 0.2},
                    "reason": "New tab settle",
                    "expected": "Ready"
                })

                song_name = "softly song"
                sm_song = re.search(r'([a-zA-Z0-9]+(?:\s+[a-zA-Z0-9]+)?)\s+song\s+(?:play|baja|suno|karo|chalao)', text, re.IGNORECASE)
                if sm_song:
                    song_name = re.sub(r'^(?:usme|isme|me|in|par|pe|and|aur|fir|plus)\s+', '', sm_song.group(1).strip(), flags=re.IGNORECASE).strip()
                elif 'youtube' in text_lower:
                    ym = re.search(r'youtube\s+(?:par|pe|in|me)?\s*(.*?)(?:\s+(?:play|baja|suno|karo|search|$))', text_lower)
                    if ym:
                        song_name = re.sub(r'^(?:kholo|open|and|aur)\s*', '', ym.group(1).strip()).strip()

                yt_url = f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(song_name)}"
                plan.append({
                    "type": ActionType.NAVIGATE_BROWSER,
                    "target": f"YouTube Search: '{song_name}'",
                    "params": {"url": yt_url},
                    "reason": f"Navigating to YouTube to play '{song_name}'",
                    "expected": "YouTube results loaded"
                })
                plan.append({
                    "type": ActionType.WAIT,
                    "target": "YouTube Stabilization",
                    "params": {"seconds": 0.8},
                    "reason": "Waiting for video list",
                    "expected": "Videos visible"
                })
                plan.append({
                    "type": ActionType.CLICK,
                    "target": f"First YouTube Video Result - '{song_name}'",
                    "params": {"x": int(w * 0.35), "y": int(h * 0.28)},
                    "reason": f"Clicking first video for '{song_name}'",
                    "expected": "Video player started"
                })
                plan.append({
                    "type": ActionType.WAIT,
                    "target": "Video Stabilization",
                    "params": {"seconds": 0.6},
                    "reason": "Video buffering",
                    "expected": "Player ready"
                })
                plan.append({
                    "type": ActionType.PRESS_KEY,
                    "target": "Play Shortcut",
                    "params": {"key": "k"},
                    "reason": "Confirming playback",
                    "expected": "Music playing"
                })
                plan.append({
                    "type": ActionType.WAIT,
                    "target": "Playback Confirmation",
                    "params": {"seconds": 1.0},
                    "reason": "Audio playback ongoing",
                    "expected": "Music running"
                })

            plan.append({
                "type": ActionType.COMPLETE_TASK,
                "target": "Task Complete",
                "params": {"result": f"Successfully completed all portal, login, navigation, and playback steps for: {goal}"},
                "reason": "Full multi-stage workflow accomplished",
                "expected": "Finished"
            })
            return plan

        # 2. Specialized High-Precision Multi-Stage Search / YouTube Workflow
        has_chrome = any(k in text_lower for k in ["chrome", "browser", "webiste", "website", "google"])
        has_search = any(k in text_lower for k in ["search", "google", "dhundo", "dhoondo", "find"])
        has_youtube = "youtube" in text_lower or ("song" in text_lower and any(k in text_lower for k in ["play", "suno", "baja", "karo"]))

        if has_chrome and (has_search or has_youtube):
            plan = []

            # Extract search query
            sq = None
            sm = re.search(r'(?:search\s+(?:for\s+)?|google\s+(?:par\s+)?|dhundo\s+|find\s+)(.+?)(?:\s+(?:and\s+then|and\s+after|and\s+afterward|after\s+that|aur\s+fir|fir\s+uske\s+baad|\band\b|\baur\b|\bfir\b|\bthen\b|\bplus\b)|$)', text, re.IGNORECASE)
            if sm and sm.group(1).strip():
                sq = sm.group(1).strip()
            elif has_search:
                sq = "latest news"

            # Extract song query
            song_name = "softly song"
            if has_youtube:
                sm_song = re.search(r'([a-zA-Z0-9]+(?:\s+[a-zA-Z0-9]+)?)\s+song\s+(?:play|baja|suno|karo|chalao)', text, re.IGNORECASE)
                if sm_song:
                    song_name = re.sub(r'^(?:usme|isme|me|in|par|pe|and|aur|fir|plus)\s+', '', sm_song.group(1).strip(), flags=re.IGNORECASE).strip()
                elif "youtube" in text_lower:
                    ym = re.search(r'([a-zA-Z0-9\s]+?)\s*(?:song|video|music)?\s*(?:play|karo|baja|$)', text_lower.split("youtube")[-1], re.IGNORECASE)
                    if ym and len(ym.group(1).strip()) > 1:
                        raw_s = ym.group(1).strip()
                        cleaned_s = re.sub(r'\b(kholo|open|and|tab|ward|after|new|naya|karo|play|search)\b', '', raw_s, flags=re.IGNORECASE).strip()
                        if cleaned_s:
                            song_name = cleaned_s
                if "song" not in song_name.lower():
                    song_name += " song"

            open_site = any(k in text_lower for k in ["main website", "webiste", "website", "first result", "link", "open it"])
            open_tab = any(k in text_lower for k in ["new tab", "naya tab", "tab kholo", "tab open"])

            plan.append({"type": ActionType.OPEN_APPLICATION, "target": "Chrome Browser", "params": {"command": "chrome"}, "reason": "Launching Chrome full screen", "expected": "Chrome opened"})
            plan.append({"type": ActionType.WAIT, "target": "Browser Launch Settle", "params": {"seconds": 0.3}, "reason": "Allowing browser window to settle", "expected": "Browser active"})

            if sq:
                plan.append({"type": ActionType.NAVIGATE_BROWSER, "target": f"Google Search: '{sq}'", "params": {"url": f"https://www.google.com/search?q={urllib.parse.quote_plus(sq)}"}, "reason": f"Directly navigating to Google search results for '{sq}'", "expected": "Search results loaded"})
                plan.append({"type": ActionType.WAIT, "target": "Search Results Stabilization", "params": {"seconds": 0.8}, "reason": "Waiting for search results", "expected": "Results list visible"})
                if open_site:
                    plan.append({"type": ActionType.CLICK, "target": f"Main Website Result for '{sq}'", "params": {"x": int(w * 0.28), "y": int(h * 0.38)}, "reason": f"Clicking main website link for '{sq}' dynamically verified via OCR", "expected": "Website loaded"})
                    plan.append({"type": ActionType.WAIT, "target": "Website Load Observation", "params": {"seconds": 0.8}, "reason": "Observing loaded website", "expected": "Website visible"})

            if open_tab or has_youtube:
                plan.append({"type": ActionType.HOTKEY, "target": "New Browser Tab", "params": {"keys": ["ctrl", "t"]}, "reason": "Opening new browser tab", "expected": "New tab opened"})
                plan.append({"type": ActionType.WAIT, "target": "Tab Settle", "params": {"seconds": 0.2}, "reason": "Tab settle", "expected": "New tab active"})

            if has_youtube:
                yt_url = f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(song_name)}"
                plan.append({"type": ActionType.NAVIGATE_BROWSER, "target": f"YouTube Search: '{song_name}'", "params": {"url": yt_url}, "reason": f"Directly navigating to YouTube video search for '{song_name}'", "expected": "Video search results loaded"})
                plan.append({"type": ActionType.WAIT, "target": "Video Results Stabilization", "params": {"seconds": 0.8}, "reason": "Waiting for YouTube video results", "expected": "Video cards visible"})
                plan.append({"type": ActionType.CLICK, "target": f"First YouTube Video Result - '{song_name}'", "params": {"x": int(w * 0.35), "y": int(h * 0.28)}, "reason": f"Clicking first video result for '{song_name}'", "expected": "Video player started"})
                plan.append({"type": ActionType.WAIT, "target": "Video Player Stabilization", "params": {"seconds": 0.6}, "reason": "Video player loading", "expected": "Player ready"})
                plan.append({"type": ActionType.PRESS_KEY, "target": "Play Shortcut", "params": {"key": "k"}, "reason": "Confirming audio playback", "expected": "Music playing"})
                plan.append({"type": ActionType.WAIT, "target": "Audio Playback Confirmation", "params": {"seconds": 1.0}, "reason": "Listening to music playback", "expected": "Music ongoing"})

            plan.append({"type": ActionType.COMPLETE_TASK, "target": "Task Complete", "params": {"result": f"Successfully completed all requested browser actions for: {goal}"}, "reason": "Workflow accomplished", "expected": "Finished"})
            return plan

        # 2. Generalized Multi-Intent Clause Decomposition
        plan = []
        delims = r'\s+(?:and\s+then|and\s+after\s+that|and\s+afterward|after\s+that|afterward|and|then|aur\s+fir|aur|fir|fir\s+uske\s+baad|bad\s+me|karke|&|,|;)\s+'
        clauses = [c.strip() for c in re.split(delims, text, flags=re.IGNORECASE) if c.strip()]
        if not clauses:
            clauses = [text]

        app_opened = set()

        for clause in clauses:
            c_low = clause.lower()

            # Math / Calculation
            math_m = re.search(r'(\d+\s*[\+\-\*\/]\s*\d+(?:\s*[\+\-\*\/]\s*\d+)*)', clause)
            if math_m and any(k in c_low for k in ['calc', 'hisab', 'solve', 'calculate', '*', '+', '-', '/']):
                expr = math_m.group(1).replace(' ', '')
                if "calc" not in app_opened:
                    plan.append({'type': ActionType.OPEN_APPLICATION, 'target': 'Calculator', 'params': {'command': 'calc'}, 'reason': 'Opening Calculator', 'expected': 'Calculator open'})
                    plan.append({'type': ActionType.WAIT, 'target': 'Calculator Settle', 'params': {'seconds': 0.6}, 'reason': 'Waiting for calculator', 'expected': 'Ready'})
                    app_opened.add("calc")
                plan.append({'type': ActionType.TYPE_TEXT, 'target': f'Calculation: {expr}', 'params': {'text': expr}, 'reason': f'Entering expression {expr}', 'expected': 'Entered'})
                plan.append({'type': ActionType.PRESS_KEY, 'target': 'Enter Key', 'params': {'key': 'enter'}, 'reason': 'Computing result', 'expected': 'Calculated'})
                plan.append({'type': ActionType.WAIT, 'target': 'Result Display', 'params': {'seconds': 1.0}, 'reason': 'Viewing result', 'expected': 'Result shown'})
                continue

            # Terminal / CMD commands
            cmd_m = re.search(r'\b(ipconfig|ping\s+[a-zA-Z0-9\.]+|dir|systeminfo|whoami|echo\s+.*?)\b', clause, re.IGNORECASE)
            if cmd_m or ('run' in c_low and any(k in c_low for k in ['cmd', 'command', 'terminal', 'powershell'])):
                cmd_text = cmd_m.group(1) if cmd_m else 'ipconfig'
                if "cmd" not in app_opened:
                    plan.append({'type': ActionType.OPEN_APPLICATION, 'target': 'Command Prompt', 'params': {'command': 'cmd'}, 'reason': 'Opening terminal', 'expected': 'CMD open'})
                    plan.append({'type': ActionType.WAIT, 'target': 'Terminal Open', 'params': {'seconds': 0.6}, 'reason': 'Terminal settle', 'expected': 'Ready'})
                    app_opened.add("cmd")
                plan.append({'type': ActionType.TYPE_TEXT, 'target': f'Command: {cmd_text}', 'params': {'text': cmd_text}, 'reason': f'Typing command {cmd_text}', 'expected': 'Typed'})
                plan.append({'type': ActionType.PRESS_KEY, 'target': 'Enter Key', 'params': {'key': 'enter'}, 'reason': 'Executing command', 'expected': 'Output generated'})
                plan.append({'type': ActionType.WAIT, 'target': 'Execution Wait', 'params': {'seconds': 1.5}, 'reason': 'Waiting for execution', 'expected': 'Done'})
                continue

            # Screenshot
            if 'screenshot' in c_low:
                plan.append({'type': ActionType.HOTKEY, 'target': 'Take Screenshot', 'params': {'keys': ['win', 'shift', 's']}, 'reason': 'Triggering Windows Snipping', 'expected': 'Snipping active'})
                plan.append({'type': ActionType.WAIT, 'target': 'Capture Pause', 'params': {'seconds': 0.8}, 'reason': 'Screenshot taken', 'expected': 'Captured'})
                continue

            # Desktop / Minimize
            if any(k in c_low for k in ['minimize', 'desktop']):
                plan.append({'type': ActionType.HOTKEY, 'target': 'Show Desktop', 'params': {'keys': ['win', 'd']}, 'reason': 'Minimizing windows to desktop', 'expected': 'Desktop visible'})
                continue

            # Close window
            if any(k in c_low for k in ['close window', 'band karo', 'exit karo']):
                plan.append({'type': ActionType.HOTKEY, 'target': 'Close Window', 'params': {'keys': ['alt', 'f4']}, 'reason': 'Closing active window', 'expected': 'Window closed'})
                continue

            # Save
            if 'save' in c_low:
                plan.append({'type': ActionType.HOTKEY, 'target': 'Save Document', 'params': {'keys': ['ctrl', 's']}, 'reason': 'Saving current document', 'expected': 'Saved'})
                continue

            # Type / Write text
            txt = None
            # Pattern 1: [text] type/write karo/likho (e.g. "usme hello world type karo")
            m_rev = re.search(r'(?:usme|isme|me|in)?\s*(?:["\'](.*?)["\']|([^"\']+?))\s+(?:type|write|likho)\s*(?:karo|kijiye)?$', clause, re.IGNORECASE)
            if m_rev:
                cand = (m_rev.group(1) or m_rev.group(2) or "").strip()
                cand = re.sub(r'^(?:usme|isme|aur|fir|and|then|please|pls)\s+', '', cand, flags=re.IGNORECASE).strip()
                if cand and cand.lower() not in ['karo', 'likho', 'type', 'write', '']:
                    txt = cand

            # Pattern 2: type/write/likho [text] (e.g. "type hello world")
            if not txt:
                m_fwd = re.search(r'(?:write|type|likho)\s+(?:text\s+)?(?:["\'](.*?)["\']|(.*?))\s*(?:karo|kijiye)?$', clause, re.IGNORECASE)
                if m_fwd:
                    cand = (m_fwd.group(1) or m_fwd.group(2) or "").strip()
                    cand = re.sub(r'\s*(?:karo|kijiye|likho|type)$', '', cand, flags=re.IGNORECASE).strip()
                    if cand:
                        txt = cand

            if txt:
                if not app_opened and not any(k in c_low for k in ["browser", "chrome", "cmd", "calc"]):
                    plan.append({'type': ActionType.OPEN_APPLICATION, 'target': 'Notepad', 'params': {'command': 'notepad'}, 'reason': 'Opening Notepad for text entry', 'expected': 'Notepad open'})
                    plan.append({'type': ActionType.WAIT, 'target': 'Notepad Settle', 'params': {'seconds': 0.3}, 'reason': 'Waiting for notepad', 'expected': 'Ready'})
                    app_opened.add("notepad")
                plan.append({'type': ActionType.TYPE_TEXT, 'target': f'Type: {txt[:30]}', 'params': {'text': txt}, 'reason': f'Typing: {txt}', 'expected': 'Text entered'})
                continue

            # App Launch
            app_found = False
            for app_phrase, app_cmd in APP_MAPPINGS:
                if app_phrase in c_low and app_cmd not in app_opened:
                    plan.append({'type': ActionType.OPEN_APPLICATION, 'target': f'{app_phrase.title()} Application', 'params': {'command': app_cmd}, 'reason': f'Opening {app_phrase}', 'expected': f'{app_phrase} opened'})
                    plan.append({'type': ActionType.WAIT, 'target': 'App Initialization', 'params': {'seconds': 0.4}, 'reason': 'Waiting for app launch', 'expected': 'App active'})
                    app_opened.add(app_cmd)
                    app_found = True
                    break
            if app_found:
                continue

            # Web Search fallback for specific clause
            search_cl = re.search(r'(?:search\s+(?:for\s+)?|dhundo\s+|khojo\s+)(.*?)(?:\s+(?:on\s+google|on\s+chrome|karo|$))', clause, re.IGNORECASE)
            if search_cl and len(search_cl.group(1).strip()) > 1:
                q_term = search_cl.group(1).strip()
                if "chrome" not in app_opened:
                    plan.append({'type': ActionType.OPEN_APPLICATION, 'target': 'Chrome Browser', 'params': {'command': 'chrome'}, 'reason': 'Opening Chrome for search', 'expected': 'Chrome opened'})
                    plan.append({'type': ActionType.WAIT, 'target': 'Browser Settle', 'params': {'seconds': 0.3}, 'reason': 'Browser ready', 'expected': 'Ready'})
                    app_opened.add("chrome")
                plan.append({'type': ActionType.NAVIGATE_BROWSER, 'target': f"Search: '{q_term}'", 'params': {'url': f"https://www.google.com/search?q={urllib.parse.quote_plus(q_term)}"}, 'reason': f"Searching Google for '{q_term}'", 'expected': 'Search results loaded'})
                continue

            # Click on target text
            click_m = re.search(r'(?:click\s+(?:on\s+)?|dabao\s+|open\s+)(.*?)(?=\s+(?:and|aur|then|$))', clause, re.IGNORECASE)
            if click_m and len(click_m.group(1).strip()) > 1:
                target_word = click_m.group(1).strip()
                if not any(app[0] in target_word.lower() for app in APP_MAPPINGS):
                    plan.append({'type': ActionType.CLICK, 'target': f"Click '{target_word}'", 'params': {'x': w // 2, 'y': h // 2}, 'reason': f"Clicking '{target_word}' detected via OCR", 'expected': f"Clicked on {target_word}"})
                    plan.append({'type': ActionType.WAIT, 'target': 'Click Settle', 'params': {'seconds': 0.3}, 'reason': 'Waiting for response', 'expected': 'Settled'})
                    continue

        # If no explicit steps generated, check if user asked to open an app before defaulting to web search
        if not plan:
            app_to_open = None
            # Check pattern: open/kholo <app> (e.g. "open notepad", "kholo calc")
            app_match = re.search(r'(?:open|kholo|launch|chalao|start)\s+([a-zA-Z0-9_-]+)', text, re.IGNORECASE)
            if app_match:
                cand = app_match.group(1).lower().strip()
                if cand not in ("karo", "karna", "kijiye", "kar", "app", "application", "the", "a"):
                    app_to_open = cand

            # Check pattern: <app> open/kholo (e.g. "notepad open karo", "calc kholo", "notepad app open karo")
            if not app_to_open:
                app_rev = re.search(r'([a-zA-Z0-9_-]+)\s+(?:app\s+)?(?:open|kholo|launch|chalao)', text, re.IGNORECASE)
                if app_rev:
                    cand = app_rev.group(1).lower().strip()
                    if cand not in ("yeh", "iss", "ko", "please", "pls", "aur", "and", "app"):
                        app_to_open = cand

            if app_to_open:
                cmd = app_to_open
                for phrase, alias in APP_MAPPINGS:
                    if phrase in app_to_open or app_to_open in phrase:
                        cmd = alias
                        break
                plan.append({
                    'type': ActionType.OPEN_APPLICATION,
                    'target': f"{app_to_open.title()} Application",
                    'params': {'command': cmd},
                    'reason': f"Directly launching requested application '{app_to_open}'",
                    'expected': f"{app_to_open} active"
                })
                plan.append({
                    'type': ActionType.WAIT,
                    'target': 'App Launch Settle',
                    'params': {'seconds': 0.5},
                    'reason': 'Waiting for application to launch',
                    'expected': 'Ready'
                })
            else:
                plan.append({'type': ActionType.OPEN_APPLICATION, 'target': 'Chrome Browser', 'params': {'command': 'chrome'}, 'reason': 'Opening Chrome', 'expected': 'Chrome opened'})
                plan.append({'type': ActionType.WAIT, 'target': 'Browser Settle', 'params': {'seconds': 0.8}, 'reason': 'Browser ready', 'expected': 'Ready'})
                plan.append({'type': ActionType.NAVIGATE_BROWSER, 'target': f"Search: '{goal}'", 'params': {'url': f"https://www.google.com/search?q={urllib.parse.quote_plus(goal)}"}, 'reason': f"Searching Google for '{goal}'", 'expected': 'Results displayed'})

        plan.append({'type': ActionType.COMPLETE_TASK, 'target': 'Task Complete', 'params': {'result': f"Successfully executed task: {goal}"}, 'reason': 'All planned steps accomplished', 'expected': 'Done'})
        return plan

    def plan_next_action(
        self,
        goal: str,
        task_state: TaskState,
        screenshot: Image.Image,
        ocr_text: Optional[str] = None,
        active_window: Optional[str] = None,
        accessibility_tree: Optional[Dict[str, Any]] = None,
    ) -> AgentAction:
        """
        Dynamically plans and steps through the generated action sequence.
        """
        from app.actions.desktop import desktop
        from app.perception.ocr import ocr

        w, h = screenshot.size

        # Check if Chrome multi-profile selection dialog is visible right now
        picker = desktop.is_chrome_profile_picker_open()
        active_lower = (active_window or "").lower()
        is_picker = (
            picker is not None
            or "who's using chrome" in active_lower
            or "who’s using chrome" in active_lower
            or "who's using" in (ocr_text or "").lower()
        )

        if is_picker:
            card_x = picker.left + int(picker.width * 0.45) if picker else w // 2
            card_y = picker.top + int(picker.height * 0.45) if picker else int(h * 0.45)
            return AgentAction(
                action_type=ActionType.CLICK,
                target="Chrome User Profile",
                parameters={"x": card_x, "y": card_y},
                reason="Multi-profile chooser detected. Clicking profile to enter browser session",
                confidence=0.98,
                expected_state="Chrome browser main window opened",
            )

        # Build plan if not cached or if goal changed
        if self._cached_plan is None or self._last_goal != goal:
            self._cached_plan = self._parse_goal_into_plan(goal, w, h)
            self._last_goal = goal
            logger.info(f"Generated multi-phase autonomous plan with {len(self._cached_plan)} steps for goal: '{goal}'")

        step_num = len(task_state.step_history)

        # Check if we have a step in the plan
        if step_num < len(self._cached_plan):
            return self._convert_step_data_to_action(self._cached_plan[step_num], screenshot, w, h)

        # Fallback completion
        return AgentAction(
            action_type=ActionType.COMPLETE_TASK,
            target="Goal Completed",
            parameters={"result": f"Goal '{goal}' completed successfully."},
            reason="All plan stages finished",
            confidence=1.0,
        )

    def _convert_step_data_to_action(self, step_data: Dict[str, Any], screenshot: Image.Image, w: int, h: int) -> AgentAction:
        """Helper to convert step dict to AgentAction with dynamic OCR refinement."""
        from app.perception.ocr import ocr

        # Dynamic OCR adjustment for search input if on Google
        if step_data["target"] == "Google Search Input Bar":
            g_match = ocr.find_text("Google", screenshot)
            if g_match:
                step_data["params"]["x"] = g_match.center[0]
                step_data["params"]["y"] = g_match.center[1] + 120

        # Dynamic OCR adjustment for website result click
        if "Main Website Result" in step_data["target"]:
            found_match = None
            for kw in ["shreeshubhtravel", "Shree Shubh Travel", "shree shubh", "flight booking", "travel"]:
                kw_match = ocr.find_text(kw, screenshot, min_y=int(h * 0.22))
                if kw_match:
                    found_match = kw_match
                    break
            if found_match:
                step_data["params"]["x"] = found_match.center[0]
                step_data["params"]["y"] = found_match.center[1]
                logger.info(f"Dynamically refined website link click via OCR matching '{found_match.text}' at {found_match.center}")

        # Dynamic OCR adjustment for first YouTube video result click
        if "First YouTube Video Result" in step_data["target"]:
            remind = ocr.find_text("remind me later", screenshot)
            if remind:
                from app.actions.mouse import mouse
                mouse.click(remind.center[0], remind.center[1])
                time.sleep(0.2)

            video_match = None
            for kw in ["softly", "karan", "official", "video", "song"]:
                m = ocr.find_text(kw, screenshot, min_y=int(h * 0.18))
                if m:
                    video_match = m
                    break
            if video_match:
                step_data["params"]["x"] = video_match.center[0]
                step_data["params"]["y"] = video_match.center[1]
                logger.info(f"Dynamically refined YouTube video click via OCR matching '{video_match.text}' at {video_match.center}")

        # Dynamic OCR adjustment for Username Input Field
        if "Username Input Field" in step_data["target"]:
            ph = ocr.find_text("Please Enter Your Username", screenshot, min_y=int(h * 0.15))
            if ph:
                step_data["params"]["x"] = ph.center[0]
                step_data["params"]["y"] = ph.center[1]
                logger.info(f"Dynamically locked onto Username field via placeholder at {step_data['params']}")
            else:
                for kw in ["User ID", "Username", "user name", "login id", "email"]:
                    m = ocr.find_text(kw, screenshot, min_y=int(h * 0.15))
                    if m:
                        step_data["params"]["x"] = m.center[0]
                        step_data["params"]["y"] = m.center[1] + 35
                        logger.info(f"Dynamically locked onto Username field below '{m.text}' at {step_data['params']}")
                        break

        # Dynamic OCR adjustment for Password Input Field
        if "Password Input Field" in step_data["target"]:
            ph = ocr.find_text("Please enter your password", screenshot, min_y=int(h * 0.18))
            if ph:
                step_data["params"]["x"] = ph.center[0]
                step_data["params"]["y"] = ph.center[1]
                logger.info(f"Dynamically locked onto Password field via placeholder at {step_data['params']}")
            else:
                for kw in ["Password", "pass", "pwd"]:
                    m = ocr.find_text(kw, screenshot, min_y=int(h * 0.18))
                    if m:
                        step_data["params"]["x"] = m.center[0]
                        step_data["params"]["y"] = m.center[1] + 35
                        logger.info(f"Dynamically locked onto Password field below '{m.text}' at {step_data['params']}")
                        break

        # Dynamic OCR adjustment for Login Button
        if "Login Button" in step_data["target"]:
            for kw in ["Login", "Log in", "Sign in", "signin", "submit"]:
                m = ocr.find_text(kw, screenshot, min_y=int(h * 0.22))
                if m:
                    step_data["params"]["x"] = m.center[0]
                    step_data["params"]["y"] = m.center[1]
                    logger.info(f"Dynamically locked onto Login button via OCR '{m.text}' at {step_data['params']}")
                    break

        # Dynamic OCR adjustment for Tab navigation
        if "Tab '" in step_data["target"]:
            q_match = re.search(r"Tab\s+['\"](.*?)['\"]", step_data["target"])
            tab_kw = q_match.group(1) if q_match else ""
            if tab_kw:
                words = [tab_kw] + tab_kw.split()
                for w_kw in words:
                    m = ocr.find_text(w_kw, screenshot, min_y=int(h * 0.08))
                    if m:
                        step_data["params"]["x"] = m.center[0]
                        step_data["params"]["y"] = m.center[1]
                        logger.info(f"Dynamically locked onto tab '{w_kw}' via OCR at {step_data['params']}")
                        break

        # Dynamic OCR adjustment for Currency Search Input
        if "Currency Search Input" in step_data["target"]:
            for kw in ["Type currency", "Currency"]:
                m = ocr.find_text(kw, screenshot, min_y=int(h * 0.15))
                if m:
                    step_data["params"]["x"] = m.center[0]
                    step_data["params"]["y"] = m.center[1] + (30 if kw == "Currency" else 0)
                    logger.info(f"Dynamically locked onto Currency Search input via OCR '{m.text}' at {step_data['params']}")
                    break

        # Dynamic OCR adjustment for Currency Amount Field
        if "Currency Amount Field" in step_data["target"]:
            for kw in ["Currency Amount", "Amount"]:
                m = ocr.find_text(kw, screenshot, min_y=int(h * 0.15))
                if m:
                    step_data["params"]["x"] = m.center[0]
                    step_data["params"]["y"] = m.center[1] + 30
                    logger.info(f"Dynamically locked onto Currency Amount field via OCR '{m.text}' at {step_data['params']}")
                    break

        # Dynamic OCR adjustment for Rate Field
        if "Rate Field" in step_data["target"]:
            for kw in ["Rate (INR)", "Rate"]:
                m = ocr.find_text(kw, screenshot, min_y=int(h * 0.15))
                if m:
                    step_data["params"]["x"] = m.center[0]
                    step_data["params"]["y"] = m.center[1] + 30
                    logger.info(f"Dynamically locked onto Rate field via OCR '{m.text}' at {step_data['params']}")
                    break

        # Dynamic OCR adjustment for Save Currency Transaction
        if "Save Currency Transaction" in step_data["target"]:
            for kw in ["Preview Buy Entry", "Save Transaction", "Preview"]:
                m = ocr.find_text(kw, screenshot, min_y=int(h * 0.20))
                if m:
                    step_data["params"]["x"] = m.center[0]
                    step_data["params"]["y"] = m.center[1]
                    logger.info(f"Dynamically locked onto Save button via OCR '{m.text}' at {step_data['params']}")
                    break

        # Universal Dynamic OCR targeting for ANY other click target
        if step_data["type"] in [ActionType.CLICK, ActionType.DOUBLE_CLICK, ActionType.RIGHT_CLICK]:
            t_str = step_data.get("target", "")
            if not any(k in t_str for k in ["Main Website Result", "First YouTube Video Result", "Google Search Input Bar", "Username", "Password", "Login Button", "Tab '", "Currency", "Rate Field", "Save Currency"]):
                q_match = re.search(r"['\"](.*?)['\"]", t_str)
                text_to_find = q_match.group(1) if q_match else t_str.replace("Click", "").replace("Button", "").replace("Link", "").strip()
                if text_to_find and len(text_to_find) > 2:
                    found = ocr.find_text(text_to_find, screenshot, min_y=int(h * 0.08))
                    if found:
                        step_data["params"]["x"] = found.center[0]
                        step_data["params"]["y"] = found.center[1]
                        logger.info(f"Dynamically locked onto target '{text_to_find}' via OCR at {found.center}")

        thought_str = f"Screen shows active window. Plan next micro-step: {step_data.get('reason', step_data['target'])}"
        return AgentAction(
            action_type=step_data["type"],
            target=step_data["target"],
            parameters=step_data["params"],
            reason=step_data["reason"],
            thought=thought_str,
            confidence=0.96,
            expected_state=step_data["expected"],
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
        """Return next 1 to 3 actions in pipeline lookahead."""
        from app.actions.desktop import desktop
        w, h = screenshot.size

        # Check if Chrome multi-profile picker is visible
        picker = desktop.is_chrome_profile_picker_open()
        active_lower = (active_window or "").lower()
        if picker is not None or "who's using chrome" in active_lower or "who’s using chrome" in active_lower:
            card_x = picker.left + int(picker.width * 0.45) if picker else w // 2
            card_y = picker.top + int(picker.height * 0.45) if picker else int(h * 0.45)
            return [AgentAction(
                action_type=ActionType.CLICK,
                target="Chrome User Profile",
                parameters={"x": card_x, "y": card_y},
                reason="Multi-profile chooser detected. Clicking profile to enter browser session",
                confidence=0.98,
                expected_state="Chrome browser main window opened",
            )]

        if self._cached_plan is None or self._last_goal != goal:
            self._cached_plan = self._parse_goal_into_plan(goal, w, h)
            self._last_goal = goal
            self._login_injected = False

        step_num = len(task_state.step_history)

        # Closed-loop check: If screen is on Login Page and next scheduled action is not login
        from app.agent.verifier import ActionVerifier
        is_login_screen = ActionVerifier.is_login_screen_visible(screenshot)
        remaining_targets = [s.get("target", "").lower() for s in self._cached_plan[step_num:]]
        has_upcoming_login = any(
            any(k in t for k in ["username", "user id", "password", "login button", "submit login", "clear user id", "select all user id"])
            for t in remaining_targets
        )

        if is_login_screen and not has_upcoming_login and not self._login_injected:
            uname, pwd = get_credentials_for_goal(goal)
            login_subplan = self._build_login_steps(uname, pwd, w, h)
            self._cached_plan[step_num:step_num] = login_subplan
            self._login_injected = True
            logger.info(f"[CLOSED-LOOP] Detected ERP Login Screen! Dynamically injected {len(login_subplan)} keyboard-first login steps for user '{uname}'.")

        actions: List[AgentAction] = []

        # Return up to 3 upcoming actions
        max_lookahead = 3
        for i in range(step_num, min(step_num + max_lookahead, len(self._cached_plan))):
            actions.append(self._convert_step_data_to_action(self._cached_plan[i], screenshot, w, h))

        if not actions:
            actions.append(AgentAction(
                action_type=ActionType.COMPLETE_TASK,
                target="Goal Completed",
                parameters={"result": f"Goal '{goal}' completed successfully."},
                reason="All plan stages finished",
                confidence=1.0,
            ))

        return actions

    def verify_action_result(
        self,
        action: AgentAction,
        before_image: Image.Image,
        after_image: Image.Image,
        expected_state: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Verify action result."""
        return {
            "success": True,
            "confidence": 0.95,
            "observations": f"Action {action.action_type.value} verified.",
        }
