"""
Messaging & Communication Domain Knowledge Base (WhatsApp, Telegram, Slack).
Contains contact extraction heuristics, message parsing, and reliable keyboard automation rules.
"""

import re
from typing import Dict, Optional


def parse_messaging_intent(text: str) -> Dict[str, Optional[str]]:
    """
    Extract contact name, message content, and application from natural language command.
    Works seamlessly across English, Hindi, and Hinglish.
    """
    text_lower = text.lower()
    
    # 1. Detect application
    app = "whatsapp"
    if "telegram" in text_lower:
        app = "telegram"
    elif "slack" in text_lower:
        app = "slack"

    # 2. Extract message text
    # Pattern 1: message after bhejo / send (e.g. "ko message bhejo meeting at 5pm" or "bhejo hello")
    m_after = re.search(r'(?:bhejo|send\s*karo|send|likho|type)\s*[:]?\s*(.+)$', text, re.IGNORECASE)
    if m_after and m_after.group(1).strip():
        after_cand = m_after.group(1).strip()
        after_cand = re.sub(r'^(?:ki|that|text|message|msg|them|him|her|to|ko|unhe|unko)\s+', '', after_cand, flags=re.IGNORECASE).strip()
        if after_cand and after_cand.lower() not in ["bhejo", "send", "karo", "them", "him", "her", ""]:
            message = after_cand

    # Pattern 2: [message] in quotes
    if not message:
        m_send = re.search(r"""["']([^"']+)["']\s+(?:bhejo|send|type|message)""", text, re.IGNORECASE)
        if m_send:
            message = m_send.group(1).strip()
    
    # Pattern 3: [message] before bhejo
    if not message:
        m_bhejo = re.search(r'(?:usko|unhe|unko|ko|them|him|her)\s+(.+?)\s+(?:bhejo|send\s*karo|likho|type\s*karo)', text, re.IGNORECASE)
        if m_bhejo:
            cand = m_bhejo.group(1).strip()
            cand = re.sub(r'^(?:ek|a|an|message|msg)\s+', '', cand, flags=re.IGNORECASE).strip()
            if cand and cand.lower() not in ["bhejo", "send", "karo", "message", "msg", ""]:
                message = cand

    if not message:
        m_fwd = re.search(r"""(?:send\s+(?:them|him|her|to)?|message\s+(?:them|him|her|to)?|bhejo\s+)\s*["']?([a-zA-Z0-9\s,!?.@#]+?)["']?(?:\s+(?:and|aur|fir|then|$)|$)""", text, re.IGNORECASE)
        if m_fwd:
            cand = m_fwd.group(1).strip()
            cand = re.sub(r'^(?:them|him|her|ko|unhe|unko)\s+', '', cand, flags=re.IGNORECASE).strip()
            if cand and len(cand) > 0 and cand.lower() not in ["them", "him", "her", "ko"]:
                message = cand

    if not message:
        for greet in ["hii", "hi", "hello", "hey", "namaste", "good morning", "ok", "done"]:
            if re.search(r'\b' + greet + r'\b', text_lower):
                message = greet
                break

    # 3. Extract contact name
    contact = None
    
    m_search = re.search(r"""(?:search\s+(?:for\s+)?|contact\s+|search\s+contact\s+)(["']?([a-zA-Z0-9\s_.-]+?)["']?)(?:\s+(?:and|aur|fir|then|ko|pe|par|me|usko)|$)""", text, re.IGNORECASE)
    if m_search:
        cand = m_search.group(1).strip().strip("\"'")
        cand = re.sub(r'^(?:for|contact|a|an|ek)\s+', '', cand, flags=re.IGNORECASE).strip()
        if cand and cand.lower() not in ["whatsapp", "telegram", "contact", "ek contact", ""]:
            contact = cand

    if not contact:
        m_ko = re.search(r"""(?:in\s+whatsapp|whatsapp\s+me|whatsapp\s+par|whatsapp\s+pe|whatsapp\s+kholo\s+and\s+usme)?\s*([a-zA-Z0-9\s_.-]+?)\s+ko\s+(?:message|msg|hii|hello|[a-zA-Z0-9]+)?\s*(?:bhejo|send)""", text, re.IGNORECASE)
        if m_ko:
            cand = m_ko.group(1).strip().strip("\"'")
            cand = re.sub(r'^(?:whatsapp\s+me|whatsapp\s+par|whatsapp\s+pe|kholo|open|and|usme|in|search|dhundo)\s+', '', cand, flags=re.IGNORECASE).strip()
            if cand and len(cand) > 1 and cand.lower() not in ["whatsapp", "contact", "unhe", "unko", "usko", "ek contact"]:
                contact = cand

    return {
        "app": app,
        "contact": contact,
        "message": message,
    }


def get_messaging_system_prompt_addition() -> str:
    """System prompt instructions for multimodal LLMs handling WhatsApp/Messaging."""
    return (
        "\n=========================================================\n"
        "WHATSAPP & DESKTOP MESSAGING AUTOMATION RULES:\n"
        "1. OPENING WHATSAPP: To open WhatsApp, emit OPEN_APPLICATION with parameters={'command': 'whatsapp'}.\n"
        "   Do not click random taskbar pixels or try to find small icons unless requested.\n"
        "2. SEARCHING CONTACTS: On WhatsApp desktop and web, ALWAYS use the universal shortcut HOTKEY with keys=['ctrl', 'f'] "
        "   to immediately focus the 'Search or start new chat' bar.\n"
        "   Then emit TYPE_TEXT with the contact's name, followed by PRESS_KEY with key='enter' to open that contact's chat.\n"
        "3. SENDING MESSAGES: Once a chat conversation is opened, the message input box ('Type a message') is automatically active.\n"
        "   Emit TYPE_TEXT with parameters={'text': 'message'} followed by PRESS_KEY with key='enter' to send the message.\n"
        "4. NEVER CLICK RANDOM LETTERS/TABS: Do not click arbitrary buttons or tabs like 'o', 'x', or Chrome tabs when operating WhatsApp.\n"
        "5. COMPLETION: When the message has been typed and sent via Enter, and visible in the chat conversation, emit COMPLETE_TASK.\n"
        "=========================================================\n"
    )
