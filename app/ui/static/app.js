let socket = null;

const statusPill = document.getElementById("statusPill");
const statusText = document.getElementById("statusText");
const taskInput = document.getElementById("taskInput");
const startBtn = document.getElementById("startBtn");
const pauseBtn = document.getElementById("pauseBtn");
const resumeBtn = document.getElementById("resumeBtn");
const stopBtn = document.getElementById("stopBtn");
const confidenceVal = document.getElementById("confidenceVal");
const attemptVal = document.getElementById("attemptVal");
const currentActionText = document.getElementById("currentActionText");
const stepsList = document.getElementById("stepsList");
const liveScreen = document.getElementById("liveScreen");

const approvalModal = document.getElementById("approvalModal");
const approvalDetails = document.getElementById("approvalDetails");
const approveBtn = document.getElementById("approveBtn");
const rejectBtn = document.getElementById("rejectBtn");

// AI Engine controls
const providerSelect = document.getElementById("providerSelect");
const geminiApiKey = document.getElementById("geminiApiKey");
const saveKeyBtn = document.getElementById("saveKeyBtn");
const keyStatusMsg = document.getElementById("keyStatusMsg");
const activeEngineBadge = document.getElementById("activeEngineBadge");

function connectWebSocket() {
  const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
  const wsUrl = `${protocol}//${window.location.host}/ws`;

  socket = new WebSocket(wsUrl);

  socket.onopen = () => {
    console.log("Connected to AI Agent control socket");
  };

  socket.onmessage = (event) => {
    try {
      const data = JSON.parse(event.data);
      handleMessage(data);
    } catch (e) {
      console.error("Error parsing WS message:", e);
    }
  };

  socket.onclose = () => {
    console.warn("WebSocket closed; reconnecting in 2s...");
    setTimeout(connectWebSocket, 2000);
  };
}

function handleMessage(data) {
  if (data.type === "state_update") {
    updateStateUI(data.payload);
  } else if (data.type === "approval_request") {
    showApprovalModal(data.action);
  }
}

function updateStateUI(state) {
  const status = state.status || "IDLE";
  statusText.textContent = `Status: ${status}`;

  // Pill styling
  statusPill.className = "pulse-indicator";
  if (status === "RUNNING") statusPill.classList.add("running");
  else if (status === "PAUSED") statusPill.classList.add("paused");
  else if (status === "STOPPED" || status === "FAILED") statusPill.classList.add("stopped");
  else if (status === "WAITING_APPROVAL") statusPill.classList.add("waiting");

  // Buttons state
  const isRunning = status === "RUNNING";
  const isPaused = status === "PAUSED";
  const canStop = isRunning || isPaused;

  startBtn.disabled = isRunning || isPaused;
  pauseBtn.disabled = !isRunning;
  resumeBtn.disabled = !isPaused;
  stopBtn.disabled = !canStop;

  // Metrics
  if (state.overall_confidence) {
    const pct = Math.round(state.overall_confidence * 100);
    confidenceVal.textContent = `${pct}%`;
  }
  attemptVal.textContent = state.attempt_count || 0;

  // Current action
  if (state.current_step) {
    currentActionText.textContent = state.current_step;
  }

  // Live Feedback & Accuracy Assessment
  const liveFeedbackText = document.getElementById("liveFeedbackText");
  const feedbackStatusBadge = document.getElementById("feedbackStatusBadge");
  if (liveFeedbackText && state.last_feedback) {
    liveFeedbackText.textContent = state.last_feedback;
    if (feedbackStatusBadge) {
      const fbLower = state.last_feedback.toLowerCase();
      if (fbLower.includes("fail") || fbLower.includes("reject") || fbLower.includes("error") || fbLower.includes("incomplete")) {
        feedbackStatusBadge.textContent = "REJECTED / FAILED";
        feedbackStatusBadge.style.background = "#7f1d1d";
        feedbackStatusBadge.style.color = "#fca5a5";
      } else if (fbLower.includes("auth") || fbLower.includes("redirect") || fbLower.includes("login")) {
        feedbackStatusBadge.textContent = "AUTH REQUIRED";
        feedbackStatusBadge.style.background = "#78350f";
        feedbackStatusBadge.style.color = "#fcd34d";
      } else {
        feedbackStatusBadge.textContent = "VERIFIED ACCURATE";
        feedbackStatusBadge.style.background = "#064e3b";
        feedbackStatusBadge.style.color = "#6ee7b7";
      }
    }
  }

  // Steps
  if (state.completed_steps && state.completed_steps.length > 0) {
    stepsList.innerHTML = "";
    state.completed_steps.forEach((step) => {
      const li = document.createElement("li");
      li.textContent = step;
      if (step.includes("❌")) {
        li.style.color = "#f87171";
      } else if (step.includes("⚠️")) {
        li.style.color = "#fbbf24";
      } else {
        li.style.color = "#34d399";
      }
      stepsList.appendChild(li);
    });
    stepsList.scrollTop = stepsList.scrollHeight;
  }

  // Memory & Experience Stats
  if (state.memory_stats && memoryBadge) {
    const sCount = state.memory_stats.similar_tasks || 0;
    const mCount = state.memory_stats.known_mistakes || 0;
    memoryBadge.textContent = `${sCount} similar skills | ${mCount} past mistakes`;

    if (memoryGuidance) {
      if (state.memory_stats.guidance_notes && state.memory_stats.guidance_notes.length > 0) {
        memoryGuidance.textContent = state.memory_stats.guidance_notes[0];
        memoryGuidance.style.color = "#fcd34d";
      } else {
        memoryGuidance.textContent = "Clean task context: No past mistakes found.";
        memoryGuidance.style.color = "#94a3b8";
      }
    }
  }

  // Take Control state sync
  if (state.is_take_control_active) {
    if (takeControlBtn) takeControlBtn.style.display = "none";
    if (resumeAiBtn) resumeAiBtn.style.display = "inline-block";
  } else {
    if (takeControlBtn) takeControlBtn.style.display = "inline-block";
    if (resumeAiBtn) resumeAiBtn.style.display = "none";
  }

  // Live Screen
  if (state.screenshot_b64) {
    liveScreen.src = `data:image/jpeg;base64,${state.screenshot_b64}`;
  }
}


function showApprovalModal(action) {
  approvalDetails.textContent = JSON.stringify(action, null, 2);
  approvalModal.classList.remove("hidden");
}

function hideApprovalModal() {
  approvalModal.classList.add("hidden");
}

// AI Engine Config API
async function loadAIConfig() {
  try {
    const res = await fetch("/api/config/ai");
    const data = await res.json();
    if (data.provider && providerSelect) {
      providerSelect.value = data.provider;
    }
    if (activeEngineBadge) {
      activeEngineBadge.textContent = `Model: ${data.active_provider_class || data.provider}`;
    }
    if (keyStatusMsg) {
      if (data.has_gemini_key) {
        keyStatusMsg.textContent = "✅ Gemini API key is configured and active!";
        keyStatusMsg.style.color = "#22c55e";
      } else {
        keyStatusMsg.textContent = "ℹ️ Running on Local Autonomous Engine (offline). To use Google Cloud Gemini, enter your key above.";
        keyStatusMsg.style.color = "#38bdf8";
      }
    }
  } catch (err) {
    console.warn("Failed to load AI config:", err);
  }
}

if (providerSelect) {
  providerSelect.addEventListener("change", () => {
    if (providerSelect.value === "gemini") {
      keyStatusMsg.textContent = "🔑 Gemini Vision selected. If you have a key, enter it above and click 'Set Key'.";
      keyStatusMsg.style.color = "#eab308";
    } else if (providerSelect.value === "mock") {
      keyStatusMsg.textContent = "⚡ Local Autonomous Engine active (Fully offline, fast vision & OCR enabled).";
      keyStatusMsg.style.color = "#22c55e";
    }
  });
}

if (saveKeyBtn) {
  saveKeyBtn.addEventListener("click", async () => {
    const key = geminiApiKey.value.trim();
    const provider = providerSelect.value;
    saveKeyBtn.disabled = true;
    saveKeyBtn.textContent = "Saving...";

    try {
      const res = await fetch("/api/config/ai", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          provider: provider,
          gemini_api_key: key || undefined
        })
      });
      const data = await res.json();
      if (data.status === "ok") {
        keyStatusMsg.textContent = "✅ Configuration updated successfully!";
        keyStatusMsg.style.color = "#22c55e";
        if (activeEngineBadge) {
          activeEngineBadge.textContent = `Model: ${data.provider_class}`;
        }
        geminiApiKey.value = "";
      } else {
        keyStatusMsg.textContent = `❌ ${data.message || "Error saving config"}`;
        keyStatusMsg.style.color = "#ef4444";
      }
    } catch (err) {
      keyStatusMsg.textContent = `❌ Error: ${err.message}`;
      keyStatusMsg.style.color = "#ef4444";
    } finally {
      saveKeyBtn.disabled = false;
      saveKeyBtn.textContent = "💾 Set Key";
    }
  });
}

// Human Feedback & Control Elements
const correctBtn = document.getElementById("correctBtn");
const wrongBtn = document.getElementById("wrongBtn");
const takeControlBtn = document.getElementById("takeControlBtn");
const resumeAiBtn = document.getElementById("resumeAiBtn");
const correctionModal = document.getElementById("correctionModal");
const correctTargetInput = document.getElementById("correctTargetInput");
const correctionReasonInput = document.getElementById("correctionReasonInput");
const submitCorrectionBtn = document.getElementById("submitCorrectionBtn");
const cancelCorrectionBtn = document.getElementById("cancelCorrectionBtn");
const memoryBadge = document.getElementById("memoryBadge");
const memoryGuidance = document.getElementById("memoryGuidance");

// User Actions
startBtn.addEventListener("click", () => {
  const goal = taskInput.value.trim();
  if (!goal) return;

  const selectedProvider = providerSelect ? providerSelect.value : "gemini";
  const apiKey = geminiApiKey ? geminiApiKey.value.trim() : "";

  fetch("/api/task/start", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ 
      goal: goal,
      provider: selectedProvider,
      api_key: apiKey || undefined
    }),
  });
});

pauseBtn.addEventListener("click", () => {
  fetch("/api/task/pause", { method: "POST" });
});

resumeBtn.addEventListener("click", () => {
  fetch("/api/task/resume", { method: "POST" });
});

stopBtn.addEventListener("click", () => {
  fetch("/api/task/stop", { method: "POST" });
});

// Human Feedback [✓ CORRECT]
if (correctBtn) {
  correctBtn.addEventListener("click", () => {
    fetch("/api/task/feedback", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ feedback_type: "correct" }),
    });
  });
}

// Human Feedback [✗ WRONG]
if (wrongBtn) {
  wrongBtn.addEventListener("click", () => {
    if (correctionModal) {
      correctionModal.classList.remove("hidden");
      if (correctTargetInput) correctTargetInput.focus();
    }
  });
}

if (cancelCorrectionBtn) {
  cancelCorrectionBtn.addEventListener("click", () => {
    if (correctionModal) correctionModal.classList.add("hidden");
  });
}

if (submitCorrectionBtn) {
  submitCorrectionBtn.addEventListener("click", () => {
    const target = correctTargetInput ? correctTargetInput.value.trim() : "";
    const reason = correctionReasonInput ? correctionReasonInput.value.trim() : "";

    fetch("/api/task/feedback", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        feedback_type: "wrong",
        correct_target: target || "User flagged mistake",
        reason: reason || "Incorrect target chosen",
      }),
    });

    if (correctionModal) correctionModal.classList.add("hidden");
    if (correctTargetInput) correctTargetInput.value = "";
    if (correctionReasonInput) correctionReasonInput.value = "";
  });
}

// Take Control & Resume AI
if (takeControlBtn) {
  takeControlBtn.addEventListener("click", () => {
    fetch("/api/task/take_control", { method: "POST" });
    takeControlBtn.style.display = "none";
    if (resumeAiBtn) resumeAiBtn.style.display = "inline-block";
  });
}

if (resumeAiBtn) {
  resumeAiBtn.addEventListener("click", () => {
    fetch("/api/task/resume_ai", { method: "POST" });
    resumeAiBtn.style.display = "none";
    if (takeControlBtn) takeControlBtn.style.display = "inline-block";
  });
}

approveBtn.addEventListener("click", () => {
  fetch("/api/task/approval", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ approved: true }),
  });
  hideApprovalModal();
});

rejectBtn.addEventListener("click", () => {
  fetch("/api/task/approval", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ approved: false }),
  });
  hideApprovalModal();
});

// Initialize on page load
connectWebSocket();
loadAIConfig();

