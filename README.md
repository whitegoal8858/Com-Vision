# Production-Quality AI Computer-Use Agent for Windows 🚀

An autonomous, modular, reliable, and extensible **AI Computer-Use Agent for Windows**.
This agent observes your real Windows desktop screen, plans actions using Vision/LLMs, moves the **real mouse smoothly with natural human-like trajectories**, types realistically on your keyboard, verifies every action outcome, recovers from unexpected UI changes, and provides a **Live Web Dashboard with an instant Emergency STOP Kill-Switch**.

---

## 🌟 Key Capabilities

1. **Real Windows Desktop Control**:
   - Cursor movement is visibly seen on screen using natural Cubic Bézier curves, ease-in/ease-out acceleration, and micro-jitter.
   - Realistic typing cadence and micro-delays before clicking.
   - PyAutoGUI corner failsafe enabled (`(0,0)` mouse slam stops execution).
2. **Multi-Monitor Screen Observation**:
   - Supports multi-monitor setups and negative coordinates.
   - Smart observation: downscales for high-level reasoning and takes high-res crops for text/OCR refinement.
3. **Hybrid Perception (Vision + OCR + UI Automation)**:
   - Vision-capable reasoning (OpenAI GPT-4o / Gemini 1.5 Pro).
   - Complementary OCR bounding-box detection.
   - Windows UI Automation and foreground window tracking.
4. **Observe → Reason → Act → Verify → Recover Loop**:
   - Pre-action and post-action screen state comparison.
   - Intelligent retry with backoff and popup auto-dismissal.
5. **Safety & Human Approval Gate**:
   - Automatic classification: `SAFE`, `UNKNOWN`, `SENSITIVE`, `DANGEROUS`.
   - Sensitive actions (like email sending, deleting files, purchasing) trigger an interactive approval prompt on the Web Dashboard and CLI.
6. **Live Control Dashboard**:
   - Real-time monitor screenshot streaming.
   - Status, confidence meter, and progress checklist.
   - **🛑 EMERGENCY STOP**, **⏸️ PAUSE**, and **▶️ RESUME** controls.
7. **Modular & Local-First**:
   - Easily swap between `mock` (offline testing), `openai`, and `gemini` providers via `.env` or config file.

---

## 📁 Project Structure

```text
ai-computer-agent/
│
├── config/
│   ├── default_config.yaml         # Mouse speed, retry limits, delays, thresholds
│   └── settings.py                 # Pydantic Settings & YAML loader
│
├── app/
│   ├── __init__.py
│   ├── main.py                     # CLI & Web Dashboard entrypoint
│   ├── config.py                   # Configuration singleton
│   │
│   ├── agent/                      # Core Intelligence
│   │   ├── orchestrator.py         # Autonomous loop runner & kill-switch
│   │   ├── planner.py              # Multi-modal action planning
│   │   ├── state.py                # TaskState, AgentAction, confidence scores
│   │   ├── verifier.py             # Action verification & visual diffing
│   │   └── recovery.py             # Error recovery & popup handler
│   │
│   ├── perception/                 # Screen & Perception
│   │   ├── screenshot.py           # Multi-monitor screenshot manager
│   │   ├── vision.py               # Image scaling & crop utilities
│   │   ├── ocr.py                  # OCR perception layer
│   │   └── ui_detection.py         # Windows UI element inspection
│   │
│   ├── actions/                    # Real Desktop & Browser Control
│   │   ├── mouse.py                # Human-like Bézier curves & clicks
│   │   ├── keyboard.py             # Typing cadence, hotkeys, clipboard
│   │   ├── desktop.py              # Windows focus, maximize, app launching
│   │   └── browser.py              # Hybrid Playwright / Desktop browser
│   │
│   ├── providers/                  # Modular AI Providers
│   │   ├── base.py                 # Abstract LLMProvider interface
│   │   ├── openai_provider.py      # OpenAI GPT-4o Vision provider
│   │   ├── gemini_provider.py      # Google Gemini 1.5 Vision provider
│   │   └── mock_provider.py        # Offline testing provider
│   │
│   ├── safety/                     # Risk & Permissions
│   │   ├── permissions.py          # Action risk level analyzer
│   │   └── approval.py             # Human-in-the-loop approval gate
│   │
│   ├── ui/                         # Live Web Dashboard
│   │   ├── dashboard.py            # FastAPI + WebSocket server
│   │   ├── overlay.py              # Visual target highlight box
│   │   └── static/                 # Frontend assets (HTML, CSS, JS)
│   │
│   └── logging/
│       └── logger.py               # Structured logs & JSONL replay recorder
│
├── tests/                          # Automated pytest suite
├── .env.example                    # Environment template
├── requirements.txt                # Dependencies
└── run.py                          # Easy launcher script
```

---

## ⚡ Quick Start (English & Hinglish Guide)

### 1. Requirements Setup

Terminal open karke folder me navigate karein:
```bash
cd d:\xampp\htdocs\ai-computer-agent
pip install -r requirements.txt
```

### 2. Configuration (.env)

`.env.example` ko copy karke `.env` banayein:
```bash
copy .env.example .env
```

`.env` me aap apna pasandida provider set kar sakte hain:
- **Mock (Testing / Offline)**: `AI_PROVIDER=mock` (Bina kisi API key ke offline chalega)
- **OpenAI**: `AI_PROVIDER=openai` aur `OPENAI_API_KEY=your_key`
- **Gemini**: `AI_PROVIDER=gemini` aur `GEMINI_API_KEY=your_key`

### 3. Launch Live Web Dashboard 🖥️

Web Dashboard start karne ke liye:
```bash
python run.py --ui
```
Ab browser me open karein: `http://localhost:8000`

Dashboard me aapko dikhega:
- **Live Screen Stream**: Agent aapke monitor par kya dekh raha hai.
- **Task Control**: Goal enter karke "Start Task" dabayein.
- **Controls**: **🛑 STOP**, **⏸️ PAUSE**, **▶️ RESUME** buttons.
- **Real-time Logs**: Kaunsa step chal raha hai, confidence meter, aur verification status.

### 4. Run via CLI

Direct command line se task run karne ke liye:
```bash
python run.py --goal "Open Chrome and search OpenAI"
```

Notepad test karne ke liye:
```bash
python run.py --goal "Open Notepad and type test message"
```

---

## 🧪 Running Automated Tests

Sabhi unit tests aur integration tests run karne ke liye:
```bash
pytest tests/ -v
```

Tests cover karte hain:
- Smooth mouse Bézier curves, velocity easing, aur bounds.
- Multi-monitor coordinates aur screenshot capture.
- TaskState transitions, confidence categories, aur step recording.
- Safety permission risk classification aur approval triggers.
- Full autonomous loop execution aur emergency stop mechanism.

---

## 🛡️ Safety & Failsafes

1. **Instant Stop Button**: Web dashboard par hamesha ek prominent `STOP` button hota hai jo turant saare mouse aur keyboard actions halt kar deta hai.
2. **Corner Failsafe**: PyAutoGUI ka default failsafe active hai—agar aap cursor ko screen ke kisi bhi corner me tezi se le jayenge, agent turant interrupt ho jayega.
3. **Sensitive Action Prompt**: Sensitive actions (file deletion, passwords, financial actions) par execution pause ho jata hai jab tak aap dashboard ya terminal se **APPROVE** nahi karte...
