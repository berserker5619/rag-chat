"""Shared building blocks for the RAG services (onepiece-rag, foundation-rag, ...).

Only code that is genuinely identical across services lives here. Anything a
persona tunes (prompts, regexes, token limits, retry policy) stays in the
service and is passed in as a parameter.
"""
from .llm import LLMClients, build_llm_clients
from .sse import sse
from .text import tokenize

__all__ = ["LLMClients", "build_llm_clients", "sse", "tokenize"]
