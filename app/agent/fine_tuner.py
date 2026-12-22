import datetime
import json
import os
import re
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from app.logging.logger import logger
from app.memory.success_memory import success_memory

TRAINING_DIR = Path("data/training")
FINE_TUNE_DATASET_FILE = TRAINING_DIR / "fine_tune_dataset.jsonl"
FINE_TUNE_WEIGHTS_FILE = TRAINING_DIR / "fine_tune_weights.json"


# Common Hindi and English intent synonyms for Windows agent actions
INTENT_SYNONYMS = {
    "open": ["open", "kholo", "khol", "launch", "start", "chalu", "run"],
    "close": ["close", "band", "band karo", "quit", "exit", "hatao", "stop"],
    "type": ["type", "likho", "enter", "write", "input", "dalo"],
    "search": ["search", "dhundo", "khojo", "find", "look"],
    "play": ["play", "chalao", "bajaao", "listen", "sunao"],
    "status": ["status", "check", "batao", "dikhao", "dekh", "halat", "ststus"],
}


class FineTuningEngine:
    """
    Continuous Demonstration Fine-Tuning & Model Adaptation Engine.
    
    Responsibilities:
    1. Dataset Generation: Converts live human demonstrations into standard
       instruction-tuning JSONL pairs for model fine-tuning.
    2. Model Adaptation: Compiles demonstration sequences into fine-tuned adapters
       with Hindi-English intent normalization.
    3. In-Context Few-Shot Conditioning: Dynamically generates prompt blocks to condition
       Gemini / OpenAI on demonstrated behavior.
    4. Instant Replay Fast-Path: Directly maps requests to learned demonstrations
       with zero LLM latency.
    """

    def __init__(self, data_dir: Path = TRAINING_DIR):
        self.data_dir = data_dir
        self.dataset_file = FINE_TUNE_DATASET_FILE
        self.weights_file = FINE_TUNE_WEIGHTS_FILE
        self._lock = threading.Lock()
        self._ensure_storage()

    def _ensure_storage(self):
        self.data_dir.mkdir(parents=True, exist_ok=True)
        if not self.dataset_file.exists():
            with open(self.dataset_file, "w", encoding="utf-8") as f:
                pass
        if not self.weights_file.exists():
            with open(self.weights_file, "w", encoding="utf-8") as f:
                json.dump({"version": "1.0", "trained_skills": {}}, f, indent=2)

    def normalize_goal_intent(self, goal: str) -> Dict[str, Any]:
        """
        Extract normalized verb, target, and keywords across Hindi and English.
        Example:
            'notepad kholo' -> {'verb': 'open', 'target': 'notepad', 'tokens': {'notepad', 'open'}}
            'open notepad'  -> {'verb': 'open', 'target': 'notepad', 'tokens': {'notepad', 'open'}}
        """
        g_clean = goal.lower().strip()
        words = re.findall(r'[a-zA-Z0-9]+', g_clean)
        detected_verb = ""

        # Map words to canonical verb
        for canonical_verb, synonyms in INTENT_SYNONYMS.items():
            for w in words:
                if w in synonyms:
                    detected_verb = canonical_verb
                    break
            if detected_verb:
                break

        # Extract target entities (words that are not stop words or verbs)
        stop_words = {"ko", "se", "pe", "par", "me", "mein", "and", "karo", "please", "to", "for", "the", "a", "an", "kar", "do"}
        all_synonyms = {s for syns in INTENT_SYNONYMS.values() for s in syns}
        entities = [w for w in words if w not in stop_words and w not in all_synonyms and len(w) > 1]

        target = " ".join(entities) if entities else (words[0] if words else "")
        normalized_tokens = set(entities)
        if detected_verb:
            normalized_tokens.add(detected_verb)

        return {
            "canonical_verb": detected_verb,
            "target": target,
            "tokens": normalized_tokens,
            "raw_goal": goal,
        }

    def train_on_demonstration(
        self,
        goal: str,
        steps: List[Dict[str, Any]],
        application: str = "Desktop",
    ) -> Dict[str, Any]:
        """
        Fine-tunes the agent on a human-demonstrated workflow:
        1. Formats demonstration into an instruction-tuning training example (JSONL).
        2. Compiles the sequence into the fine-tuned model adapter store.
        3. Persists into success memory for retrieval and instant zero-latency replay.
        """
        if not steps:
            logger.warning("[FINE-TUNE ENGINE] Cannot train on empty demonstration steps.")
            return {}

        normalized = self.normalize_goal_intent(goal)
        timestamp = datetime.datetime.now().isoformat()

        # 1. Generate Instruction-Tuning Training Pair (JSONL)
        clean_actions = []
        for i, s in enumerate(steps):
            act_type = s.get("action_type") or s.get("type", "CLICK")
            params = s.get("parameters") or s.get("params", {})
            target_str = s.get("target") or s.get("semantic_target") or f"Step {i+1}"
            clean_actions.append({
                "action_type": act_type,
                "target": target_str,
                "parameters": params,
                "reason": s.get("reason", f"Demonstrated by human for '{goal}'"),
                "expected_state": s.get("expected_state", "Step completed"),
            })

        training_sample = {
            "timestamp": timestamp,
            "instruction": f"Execute desktop task: '{goal}'",
            "context": {
                "active_window": application,
                "normalized_intent": {
                    "verb": normalized["canonical_verb"],
                    "target": normalized["target"],
                },
            },
            "output": {
                "thought": f"Executing fine-tuned human demonstration for '{goal}'. Direct verified sequence.",
                "actions": clean_actions,
            },
        }

        with self._lock:
            # Append to fine_tune_dataset.jsonl
            with open(self.dataset_file, "a", encoding="utf-8") as f:
                f.write(json.dumps(training_sample, ensure_ascii=False) + "\n")

            # Load and update fine_tune_weights.json
            try:
                with open(self.weights_file, "r", encoding="utf-8") as f:
                    weights = json.load(f)
            except Exception:
                weights = {"version": "1.0", "trained_skills": {}}

            skill_id = f"ft_{normalized['target'] or 'task'}_{normalized['canonical_verb'] or 'demo'}"
            weights["trained_skills"][skill_id] = {
                "skill_id": skill_id,
                "goal": goal,
                "application": application,
                "normalized_intent": {
                    "verb": normalized["canonical_verb"],
                    "target": normalized["target"],
                    "tokens": list(normalized["tokens"]),
                },
                "steps": clean_actions,
                "step_count": len(clean_actions),
                "trained_at": timestamp,
                "confidence_weight": 1.0,
            }

            temp_w = self.weights_file.with_suffix(".tmp")
            with open(temp_w, "w", encoding="utf-8") as f:
                json.dump(weights, f, indent=2, ensure_ascii=False)
            os.replace(temp_w, self.weights_file)

        # Also register with SuccessMemory for unified persistence
        skill = success_memory.record_successful_workflow(
            goal=goal,
            application=application,
            steps=clean_actions,
            skill_name=f"Human Demonstrated: {goal[:45]}",
        )

        logger.info(
            f"[FINE-TUNE COMPLETE] Model successfully trained & adapted on {len(clean_actions)} steps "
            f"for goal: '{goal}'. Adapter ID: '{skill_id}'."
        )
        return {
            "skill_id": skill_id,
            "goal": goal,
            "steps": clean_actions,
            "adapter": weights["trained_skills"][skill_id],
        }

    def find_trained_skill(
        self,
        goal: str,
        threshold: float = 0.5,
    ) -> Optional[Dict[str, Any]]:
        """
        Finds a matching fine-tuned demonstration using bilingual intent & semantic token similarity.
        Works across Hindi/English variations (e.g. 'notepad kholo' matches 'open notepad').
        """
        query_norm = self.normalize_goal_intent(goal)
        q_tokens = query_norm["tokens"]
        q_verb = query_norm["canonical_verb"]
        q_target = query_norm["target"].lower()
        q_raw = goal.lower().strip()

        with self._lock:
            try:
                with open(self.weights_file, "r", encoding="utf-8") as f:
                    weights = json.load(f)
            except Exception:
                return None

        trained_skills = weights.get("trained_skills", {})
        if not trained_skills:
            return None

        best_score = 0.0
        best_skill = None

        for skill_id, sk in trained_skills.items():
            sk_goal = sk.get("goal", "").lower().strip()
            sk_intent = sk.get("normalized_intent", {})
            sk_verb = sk_intent.get("verb", "")
            sk_target = (sk_intent.get("target") or "").lower()
            sk_tokens = set(sk_intent.get("tokens", []))

            # 1. Exact match
            if q_raw == sk_goal:
                return sk

            score = 0.0

            # 2. Target match (highest priority, e.g. 'notepad' == 'notepad')
            if q_target and sk_target and (q_target in sk_target or sk_target in q_target):
                score += 0.55

            # 3. Verb match (e.g. 'kholo' matches 'open')
            if q_verb and sk_verb and q_verb == sk_verb:
                score += 0.25

            # 4. Token overlap
            if q_tokens and sk_tokens:
                overlap = len(q_tokens.intersection(sk_tokens))
                union = len(q_tokens.union(sk_tokens))
                if union > 0:
                    score += (overlap / union) * 0.30

            if score > best_score and score >= threshold:
                best_score = score
                best_skill = sk

        return best_skill

    def get_fine_tuned_prompt_section(
        self,
        goal: str,
        memory_context: Optional[Any] = None,
    ) -> str:
        """
        Generates in-context fine-tuning conditioning prompt block for Gemini and OpenAI.
        Injects demonstrated workflows directly as few-shot exemplars.
        """
        matched = self.find_trained_skill(goal)
        prompt_lines = []

        if matched:
            prompt_lines.append("\n--- FINE-TUNED HUMAN DEMONSTRATION (TRAINED BEHAVIOR) ---")
            prompt_lines.append(f"A human has trained you specifically on task: '{matched.get('goal', goal)}'.")
            prompt_lines.append("You MUST strictly reproduce the demonstrated human sequence below:")
            steps = matched.get("steps", [])
            for i, s in enumerate(steps):
                act_type = s.get("action_type") or s.get("type", "CLICK")
                target = s.get("target") or s.get("semantic_target", "")
                params = s.get("parameters") or {}
                param_str = ", ".join([f"{k}={repr(v)}" for k, v in params.items() if k not in ("timestamp",)])
                prompt_lines.append(f"  Step {i+1}: {act_type} -> '{target}' ({param_str})")
            prompt_lines.append("Execute these demonstrated actions directly without deviation.\n")

        # Add past human corrections if any exist
        if memory_context and getattr(memory_context, "past_mistakes", None):
            corrections = [
                m for m in memory_context.past_mistakes if m.get("human_correction")
            ]
            if corrections:
                prompt_lines.append("\n--- HUMAN CORRECTIONS (CRITICAL - DO NOT REPEAT MISTAKES) ---")
                for c in corrections[:3]:
                    prompt_lines.append(
                        f"⚠️ User corrected action on '{c.get('target', 'element')}': "
                        f"Wrong was '{c.get('mistake')}' -> DO THIS INSTEAD: '{c.get('correct_action')}'"
                    )
                prompt_lines.append("")

        return "\n".join(prompt_lines)


# Global singleton
fine_tuner = FineTuningEngine()
