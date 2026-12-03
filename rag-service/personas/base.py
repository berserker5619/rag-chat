"""
Base PersonaSpec dataclass and shared prompt-formatting helpers for the unified RAG service.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable


def format_history(
    history: list[Any] | None,
    limit: int = 4,
    header: str = "Recent conversation:",
    max_chars: int | None = None,
) -> str:
    """Format chat history items (dicts or Pydantic models with .role/.content)."""
    if not history:
        return ""
    lines: list[str] = []
    for msg in history[-limit:]:
        if isinstance(msg, dict):
            role = msg.get("role", "user")
            content = msg.get("content", "")
        else:
            role = getattr(msg, "role", "user")
            content = getattr(msg, "content", "")
        if content:
            if max_chars is not None and role == "assistant" and len(content) > max_chars:
                content = content[:max_chars].rstrip() + "..."
            lines.append(f"{role}: {content}")
    if not lines:
        return ""
    return f"\n{header}\n" + "\n".join(lines) + "\n"


def format_chunks(chunks: list[Any], label: str = "Source") -> str:
    """
    Format retrieved chunks into a context block.

    Accepts:
      - list[str]: pre-formatted or plain chunk strings
      - list[tuple[str, str]]: (chunk_text, source_name) pairs
      - list[dict]: dicts with 'text'/'content' and optional 'source'
    """
    if not chunks:
        return ""
    blocks: list[str] = []
    for item in chunks:
        if isinstance(item, str):
            blocks.append(item)
        elif isinstance(item, (tuple, list)) and len(item) >= 2:
            chunk_text, src = item[0], item[1]
            blocks.append(f"[{label}: {src}]\n{chunk_text}")
        elif isinstance(item, dict):
            text = item.get("text") or item.get("content") or ""
            src = item.get("source")
            if src:
                blocks.append(f"[{label}: {src}]\n{text}")
            elif text:
                blocks.append(text)
    return "\n\n".join(blocks)


def format_scratchpad(scratchpad: list[dict]) -> str:
    """Format ReAct scratchpad steps into THOUGHT / ACTION / OBSERVATION lines."""
    lines: list[str] = []
    for step in scratchpad:
        t = step.get("type")
        if t == "thought":
            lines.append(f"THOUGHT: {step['content']}")
        elif t == "action":
            lines.append(f"ACTION: {step['tool']}({step['input']})")
        elif t == "observation":
            lines.append(f"OBSERVATION: {step['content']}")
    return "\n".join(lines)


def format_tools(tools: dict[str, dict]) -> str:
    """Format a persona's tool registry for inclusion in a ReAct prompt."""
    lines: list[str] = []
    for name, info in tools.items():
        lines.append(f"  - {name}: {info['description']}\n    Example input: {info['input_hint']}")
    return "\n".join(lines)


def extract_observations(scratchpad: list[dict], empty_msg: str = "(No tool observations collected.)") -> str:
    """Collect all observation texts from a ReAct scratchpad."""
    evidence: list[str] = []
    for step in scratchpad:
        if step.get("type") == "observation":
            content = step.get("content", "")
            if content and not content.startswith("System:"):
                evidence.append(content)
    return "\n\n---\n\n".join(evidence) if evidence else empty_msg


@dataclass(frozen=True)
class PersonaSpec:
    """Configuration and prompt builders for a RAG persona."""

    id: str
    name: str
    universes: dict[str, dict]
    default_universe: str
    has_continuity: bool
    continuities: tuple[str, ...]
    max_tokens: int
    tools: dict[str, dict]
    _chat_prompt_fn: Callable[..., str]
    _agent_prompt_fn: Callable[..., str]
    _synthesis_prompt_fn: Callable[..., str]
    _detect_continuity_fn: Callable[[str], str | None] | None = None
    _is_comparison_fn: Callable[[str], bool] | None = None
    max_searches_fn: Callable[[str, str], int] | None = None

    def build_chat_prompt(
        self,
        question: str,
        chunks: list[Any],
        history: list[Any] | None = None,
        memories_block: str = "",
        universe: str = "all",
        continuity: str | None = None,
        dialectic_blocks: Any = None,
    ) -> str:
        return self._chat_prompt_fn(
            question=question,
            chunks=chunks,
            history=history or [],
            memories_block=memories_block,
            universe=universe,
            continuity=continuity,
            dialectic_blocks=dialectic_blocks,
        )

    def build_agent_prompt(
        self,
        question: str,
        history: list[Any] | None,
        scratchpad: list[dict],
        universe: str = "all",
    ) -> str:
        return self._agent_prompt_fn(
            question=question,
            history=history or [],
            scratchpad=scratchpad,
            universe=universe,
        )

    def build_synthesis_prompt(
        self,
        question: str,
        history: list[Any] | None,
        scratchpad: list[dict],
        universe: str = "all",
    ) -> str:
        return self._synthesis_prompt_fn(
            question=question,
            history=history or [],
            scratchpad=scratchpad,
            universe=universe,
        )

    def detect_continuity(self, question: str) -> str | None:
        if self._detect_continuity_fn is None:
            return None
        return self._detect_continuity_fn(question)

    def is_comparison(self, question: str) -> bool:
        if self._is_comparison_fn is None:
            return False
        return self._is_comparison_fn(question)

    def max_searches(self, question: str, universe: str = "all") -> int:
        if self.max_searches_fn is not None:
            return self.max_searches_fn(question, universe)
        return 4 if self.is_comparison(question) else 2

    def valid_universes(self) -> set[str]:
        vals = set(self.universes.keys())
        if self.default_universe == "all":
            vals.add("all")
        return vals
