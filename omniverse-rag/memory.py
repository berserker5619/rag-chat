"""
3-Tier Context Memory Engine for Omniverse (PostgreSQL + pgvector).

Combines:
  1. Working Memory  — Contextual query rewriting for follow-up questions.
  2. Recall Scoring  — Composite similarity + exponential recency decay + importance.
  3. Mem0 Reconciler — Extracts durable user facts/preferences/spoiler limits and
                       reconciles against existing memories via ADD/UPDATE/DELETE/NOOP
                       with bi-temporal `valid_until` closing (Zep style).
"""

import json
import math
import re
import logging
from datetime import datetime, timezone
from typing import Any, Callable, Optional

log = logging.getLogger("omniverse-memory")

VALID_MEMORY_TYPES = {"preference", "fact", "spoiler_boundary", "episode"}


# ── 1. Working Memory: Contextual Query Rewriting ─────────────────────────────

def rewrite_query(question: str, history: list[dict], llm_fn: Callable[[str, int], str]) -> str:
    """
    Rewrite a follow-up question into a standalone search query using recent
    conversation turns. Zero overhead on turn 1 (empty history).
    """
    if not history:
        return question

    recent = "\n".join(
        f"{m['role']}: {m['content'][:400]}" for m in history[-4:]
    )
    prompt = f"""Rewrite the user's latest message into a concise, standalone search query that resolves all pronouns and references using the conversation history.
If the latest message is already standalone, return it unchanged. Output ONLY the rewritten query text, nothing else.

Conversation:
{recent}

Latest message: {question}

Standalone query:"""

    try:
        rewritten = (llm_fn(prompt, 90) or "").strip().strip('"').strip("'")
        if rewritten and 2 <= len(rewritten) <= 400:
            return rewritten
    except Exception as e:
        log.warning(f"Query rewrite failed (using original): {e}")
    return question


# ── 2. Composite Recall Scoring (Generative Agents style) ────────────────────

def score_memory(
    similarity: float,
    last_accessed: Optional[datetime],
    importance: float,
    now: Optional[datetime] = None,
    decay_lambda: float = 0.05,
) -> float:
    """
    Composite score:
      0.65 * cosine_similarity + 0.20 * exp(-lambda * days_since_access) + 0.15 * importance
    """
    now_dt = now or datetime.now(timezone.utc)
    if last_accessed is None:
        days = 0.0
    else:
        la = last_accessed if last_accessed.tzinfo else last_accessed.replace(tzinfo=timezone.utc)
        days = max(0.0, (now_dt - la).total_seconds() / 86400.0)
    recency = math.exp(-decay_lambda * days)
    sim = max(0.0, min(1.0, float(similarity)))
    imp = max(0.0, min(1.0, float(importance)))
    return 0.65 * sim + 0.20 * recency + 0.15 * imp


def recall_memories(
    store: Any,
    user_id: Optional[str],
    query_embedding: Optional[list[float]],
    universe: str = "all",
    top_k: int = 5,
    min_score: float = 0.35,
) -> list[dict]:
    """Retrieve, composite-score, and touch the top active memories for `user_id`."""
    if store is None or not user_id:
        return []
    candidates = store.search_memories(
        user_id=user_id,
        query_embedding=query_embedding,
        universe=universe,
        limit=15,
    )
    if not candidates:
        return []

    now = datetime.now(timezone.utc)
    scored: list[tuple[float, dict]] = []
    for m in candidates:
        s = score_memory(m.get("similarity", 0.0), m.get("last_accessed"), m.get("importance", 0.6), now=now)
        if s >= min_score:
            scored.append((s, {**m, "score": round(s, 4)}))

    scored.sort(key=lambda x: x[0], reverse=True)
    top = [m for _, m in scored[:top_k]]
    if top:
        try:
            store.touch_memories([m["id"] for m in top])
        except Exception as e:
            log.warning(f"touch_memories failed: {e}")
    return top


def format_memories_block(memories: list[dict]) -> str:
    if not memories:
        return ""
    lines = [f"- [{m.get('memory_type', 'fact')}] {m['content']}" for m in memories]
    return "\nUser Memory & Preferences (apply these to your answer):\n" + "\n".join(lines) + "\n"


# ── 3. Mem0-Style Extractor & Reconciler (ADD / UPDATE / DELETE / NOOP) ──────

def _parse_json_block(raw: str) -> Any:
    """Extract JSON array/object from LLM output even if wrapped in markdown fences."""
    text = raw.strip()
    fence = re.search(r"```(?:json)?\s*([\s\S]+?)```", text)
    if fence:
        text = fence.group(1).strip()
    return json.loads(text)


def extract_and_reconcile(
    store: Any,
    user_id: Optional[str],
    universe: str,
    user_msg: str,
    assistant_msg: str,
    llm_fn: Callable[[str, int], str],
    embed_fn: Callable[[str], Optional[list[float]]],
) -> list[dict]:
    """
    Extract durable user memories from a conversation turn and reconcile them
    against existing active memories using ADD / UPDATE / DELETE / NOOP.
    Returns a list of applied operations (useful for logging and testing).
    """
    if store is None or not user_id or not user_msg.strip():
        return []

    extract_prompt = f"""Analyze the user's message below and extract ONLY durable personal memories worth remembering in future conversations:
- preferences (e.g. "Prefers Star Wars Legends over Canon", "Likes concise bullet answers")
- spoiler_boundary (e.g. "Has not watched Ahsoka yet — no spoilers")
- fact (e.g. "Favorite character is Grand Admiral Thrawn", "Writing a Gotham RPG campaign")
- episode (only if the user states a major ongoing goal or milestone)

If the user is just asking a normal trivia/lore question with no personal preference, fact, or spoiler rule, return an empty JSON array: []

Return STRICT JSON array of objects:
[{{"memory_type": "preference|fact|spoiler_boundary|episode", "content": "<short standalone statement>", "importance": 0.1-1.0}}]

User message: {user_msg}
Assistant reply (context only): {assistant_msg[:400]}

JSON:"""

    try:
        raw_extracted = llm_fn(extract_prompt, 300)
        candidates = _parse_json_block(raw_extracted)
        if not isinstance(candidates, list) or not candidates:
            return []
    except Exception as e:
        log.debug(f"Memory extraction skipped: {e}")
        return []

    applied: list[dict] = []
    for item in candidates[:3]:
        if not isinstance(item, dict):
            continue
        content = str(item.get("content", "")).strip()
        if len(content) < 5:
            continue
        mtype = str(item.get("memory_type", "fact")).lower()
        if mtype not in VALID_MEMORY_TYPES:
            mtype = "fact"
        try:
            importance = max(0.1, min(1.0, float(item.get("importance", 0.6))))
        except (TypeError, ValueError):
            importance = 0.6

        emb = embed_fn(content)
        existing = store.search_memories(
            user_id=user_id, query_embedding=emb, universe=universe, limit=5,
        )

        # Fast path: no existing memories -> ADD directly without a second LLM call
        if not existing:
            mid = store.add_memory(user_id, universe, mtype, content, importance, emb)
            applied.append({"action": "ADD", "id": mid, "content": content})
            continue

        existing_lines = "\n".join(
            f"- id={m['id']} | [{m['memory_type']}] {m['content']}" for m in existing
        )
        reconcile_prompt = f"""Decide how to reconcile a NEW user memory with EXISTING active memories.
Choose ONE action:
- "ADD": genuinely new information not covered by existing memories
- "UPDATE": supersedes or corrects an existing memory (provide target_id and updated content)
- "DELETE": user explicitly revoked or outgrew an existing memory (provide target_id)
- "NOOP": already captured by existing memories

Existing memories:
{existing_lines}

New candidate: [{mtype}] {content}

Return STRICT JSON object:
{{"action": "ADD|UPDATE|DELETE|NOOP", "target_id": "<uuid or null>", "content": "<final content or null>"}}"""

        try:
            decision = _parse_json_block(llm_fn(reconcile_prompt, 180))
            if not isinstance(decision, dict):
                continue
        except Exception as e:
            log.warning(f"Memory reconciliation parse failed: {e}")
            continue

        action = str(decision.get("action", "NOOP")).upper()
        target_id = decision.get("target_id")
        final_content = str(decision.get("content") or content).strip()

        if action == "ADD":
            mid = store.add_memory(user_id, universe, mtype, final_content, importance, emb)
            applied.append({"action": "ADD", "id": mid, "content": final_content})
        elif action == "UPDATE" and target_id:
            store.close_memory(str(target_id), user_id)
            upd_emb = embed_fn(final_content) if final_content != content else emb
            mid = store.add_memory(user_id, universe, mtype, final_content, importance, upd_emb)
            applied.append({"action": "UPDATE", "closed_id": str(target_id), "id": mid, "content": final_content})
        elif action == "DELETE" and target_id:
            store.close_memory(str(target_id), user_id)
            applied.append({"action": "DELETE", "closed_id": str(target_id)})
        else:
            applied.append({"action": "NOOP", "content": content})

    return applied
