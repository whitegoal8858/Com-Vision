import asyncio
import os
from pathlib import Path
from typing import Any, Dict, List, Optional
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from app.agent.orchestrator import AgentOrchestrator
from app.agent.state import AgentAction
from app.config import settings
from app.logging.logger import logger
from app.providers import get_llm_provider
from app.safety.approval import approval_gate

UI_DIR = Path(__file__).parent
STATIC_DIR = UI_DIR / "static"

app = FastAPI(title="AI Computer-Use Agent Live Dashboard")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount static files
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

# Shared orchestrator instance
active_provider = get_llm_provider()
orchestrator = AgentOrchestrator(provider=active_provider)

# Active WebSocket connections
connected_clients: List[WebSocket] = []
loop_instance: Optional[asyncio.AbstractEventLoop] = None


class StartTaskRequest(BaseModel):
    goal: str
    provider: Optional[str] = None
    api_key: Optional[str] = None


class AIConfigRequest(BaseModel):
    provider: str
    gemini_api_key: Optional[str] = None
    openai_api_key: Optional[str] = None
    gemini_model: Optional[str] = None


@app.get("/api/config/ai")
async def get_ai_config():
    return {
        "provider": settings.ai_provider,
        "has_gemini_key": bool(settings.gemini_api_key or os.getenv("GEMINI_API_KEY")),
        "has_openai_key": bool(settings.openai_api_key or os.getenv("OPENAI_API_KEY")),
        "gemini_model": settings.gemini_model,
        "active_provider_name": type(orchestrator.provider).__name__,
    }


@app.post("/api/config/ai")
async def update_ai_config(req: AIConfigRequest):
    if req.gemini_api_key is not None and req.gemini_api_key.strip():
        settings.gemini_api_key = req.gemini_api_key.strip()
        os.environ["GEMINI_API_KEY"] = req.gemini_api_key.strip()

    if req.openai_api_key is not None and req.openai_api_key.strip():
        settings.openai_api_key = req.openai_api_key.strip()
        os.environ["OPENAI_API_KEY"] = req.openai_api_key.strip()

    if req.gemini_model:
        settings.gemini_model = req.gemini_model

    settings.ai_provider = req.provider

    try:
        env_lines = []
        if os.path.exists(".env"):
            with open(".env", "r", encoding="utf-8") as f:
                env_lines = f.readlines()

        keys_set = set()
        new_lines = []
        for line in env_lines:
            if line.startswith("AI_PROVIDER="):
                new_lines.append(f"AI_PROVIDER={settings.ai_provider}\n")
                keys_set.add("AI_PROVIDER")
            elif line.startswith("GEMINI_API_KEY="):
                new_lines.append(f"GEMINI_API_KEY={settings.gemini_api_key or ''}\n")
                keys_set.add("GEMINI_API_KEY")
            elif line.startswith("GEMINI_MODEL="):
                new_lines.append(f"GEMINI_MODEL={settings.gemini_model}\n")
                keys_set.add("GEMINI_MODEL")
            else:
                new_lines.append(line)

        if "AI_PROVIDER" not in keys_set:
            new_lines.append(f"AI_PROVIDER={settings.ai_provider}\n")
        if "GEMINI_API_KEY" not in keys_set:
            new_lines.append(f"GEMINI_API_KEY={settings.gemini_api_key or ''}\n")
        if "GEMINI_MODEL" not in keys_set:
            new_lines.append(f"GEMINI_MODEL={settings.gemini_model}\n")

        with open(".env", "w", encoding="utf-8") as f:
            f.writelines(new_lines)
    except Exception as e:
        logger.warning(f"Could not persist .env: {e}")

    new_provider = get_llm_provider(settings.ai_provider)
    orchestrator.set_provider(new_provider)

    return {
        "status": "updated",
        "provider": settings.ai_provider,
        "active_provider_name": type(orchestrator.provider).__name__,
    }


class ApprovalDecisionRequest(BaseModel):
    approved: bool


@app.get("/")
async def get_index():
    return FileResponse(str(STATIC_DIR / "index.html"))


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    global loop_instance
    await websocket.accept()
    connected_clients.append(websocket)
    loop_instance = asyncio.get_event_loop()

    # Send initial state and immediate live screenshot
    from app.perception.screenshot import screen
    from app.perception.vision import vision

    init_payload = {
        "status": orchestrator.current_state.status.value if orchestrator.current_state else "IDLE",
        "goal": orchestrator.current_state.goal if orchestrator.current_state else "",
        "completed_steps": orchestrator.current_state.completed_steps if orchestrator.current_state else [],
        "current_step": orchestrator.current_state.current_step if orchestrator.current_state else "Agent ready for tasks",
        "last_feedback": orchestrator.current_state.last_feedback if orchestrator.current_state else "",
        "overall_confidence": orchestrator.current_state.overall_confidence if orchestrator.current_state else 1.0,
        "attempt_count": orchestrator.current_state.attempt_count if orchestrator.current_state else 0,
        "active_provider_name": type(orchestrator.provider).__name__,
    }

    try:
        cur_screen = screen.capture_full_screen()
        init_payload["screenshot_b64"] = vision.to_base64_jpeg(cur_screen, quality=60)
    except Exception as e:
        logger.warning(f"Error capturing initial screen for WS: {e}")

    await websocket.send_json({
        "type": "state_update",
        "payload": init_payload,
    })

    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        if websocket in connected_clients:
            connected_clients.remove(websocket)


def broadcast_state(payload: Dict[str, Any]):
    """Send state updates to all connected web sockets."""
    if not connected_clients:
        return

    msg = {"type": "state_update", "payload": payload}

    async def _send():
        disconnected = []
        for ws in connected_clients:
            try:
                await ws.send_json(msg)
            except Exception:
                disconnected.append(ws)
        for d in disconnected:
            if d in connected_clients:
                connected_clients.remove(d)

    try:
        if loop_instance and loop_instance.is_running():
            asyncio.run_coroutine_threadsafe(_send(), loop_instance)
    except Exception as e:
        logger.warning(f"Error broadcasting to WS clients: {e}")


def handle_approval_ui_notification(action: AgentAction):
    """Notify web UI that human approval is required."""
    msg = {"type": "approval_request", "action": action.model_dump()}

    async def _send():
        for ws in connected_clients:
            try:
                await ws.send_json(msg)
            except Exception:
                pass

    if loop_instance and loop_instance.is_running():
        asyncio.run_coroutine_threadsafe(_send(), loop_instance)


# Hook up orchestrator & approval gate to broadcast
orchestrator.register_ui_listener(broadcast_state)
approval_gate.register_ui_callback(handle_approval_ui_notification)


@app.post("/api/task/start")
async def start_task(req: StartTaskRequest):
    logger.info(f"API received start task: '{req.goal}'")
    if req.api_key and req.api_key.strip():
        clean_key = req.api_key.strip()
        settings.gemini_api_key = clean_key
        os.environ["GEMINI_API_KEY"] = clean_key
        settings.ai_provider = req.provider or "gemini"
        new_p = get_llm_provider(settings.ai_provider, api_key=clean_key)
        orchestrator.set_provider(new_p)
    elif req.provider and req.provider != settings.ai_provider:
        settings.ai_provider = req.provider
        new_p = get_llm_provider(settings.ai_provider)
        orchestrator.set_provider(new_p)

    state = orchestrator.start_task(req.goal, run_in_background=True)
    return {
        "status": "started",
        "state": state.model_dump(),
        "active_provider_name": type(orchestrator.provider).__name__,
    }


@app.post("/api/task/pause")
async def pause_task():
    orchestrator.pause()
    return {"status": "paused"}


@app.post("/api/task/resume")
async def resume_task():
    orchestrator.resume()
    return {"status": "resumed"}


@app.post("/api/task/stop")
async def stop_task():
    orchestrator.stop()
    return {"status": "stopped"}


@app.post("/api/task/approval")
async def submit_approval(req: ApprovalDecisionRequest):
    approval_gate.submit_decision(req.approved)
    return {"status": "recorded", "approved": req.approved}


class UserFeedbackRequest(BaseModel):
    feedback_type: str  # "correct" | "wrong"
    correct_target: Optional[str] = None
    reason: Optional[str] = None


@app.post("/api/task/feedback")
async def submit_user_feedback(req: UserFeedbackRequest):
    orchestrator.record_user_feedback(
        feedback_type=req.feedback_type,
        correct_target=req.correct_target,
        reason=req.reason,
    )
    return {"status": "recorded", "feedback_type": req.feedback_type}


@app.post("/api/task/take_control")
async def take_control_endpoint():
    orchestrator.take_control()
    return {"status": "take_control_activated"}


@app.post("/api/task/resume_ai")
async def resume_ai_endpoint():
    orchestrator.resume_ai()
    return {"status": "ai_resumed"}


@app.get("/api/memory/stats")
async def get_memory_stats():
    from app.memory.experience_store import experience_store
    from app.memory.mistake_memory import mistake_memory
    from app.memory.success_memory import success_memory

    return {
        "total_experiences": experience_store.count(),
        "total_mistakes": mistake_memory.count(),
        "total_skills": success_memory.count(),
        "recent_mistakes": mistake_memory.get_all_mistakes()[:5],
        "learned_skills": success_memory.get_all_skills()[:5],
    }


@app.get("/api/screen/live.jpg")
async def get_live_screen_jpeg():
    """Direct JPEG endpoint for current screen capture."""
    import io
    from fastapi.responses import Response
    from app.perception.screenshot import screen

    img = screen.capture_full_screen()
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=65)
    return Response(content=buf.getvalue(), media_type="image/jpeg")


@app.on_event("startup")
async def start_background_stream():
    """Background task to continuously keep live screen stream updated on connected dashboards."""
    async def _stream_loop():
        from app.perception.screenshot import screen
        from app.perception.vision import vision

        while True:
            await asyncio.sleep(1.2)
            if connected_clients:
                try:
                    img = screen.capture_full_screen()
                    b64 = vision.to_base64_jpeg(img, quality=55)
                    broadcast_state({"screenshot_b64": b64})
                except Exception:
                    pass

    asyncio.create_task(_stream_loop())
