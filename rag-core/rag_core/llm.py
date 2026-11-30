from typing import NamedTuple, Optional, Any


class LLMClients(NamedTuple):
    client         : Any            # primary chat client (Groq, or Ollama when LLM_BACKEND=ollama)
    chat_model     : str            # model name for `client`
    fallback_client: Optional[Any]  # local Ollama client used on Groq 429s, or None
    fallback_model : Optional[str]


def build_llm_clients(*, backend: str, groq_api_key: str, chat_model: str,
                      ollama_base_url: str, ollama_chat_model: str) -> LLMClients:
    """Build the primary chat client and the optional local fallback.

    Ollama speaks the OpenAI chat-completions API, which mirrors the Groq SDK's
    `.chat.completions.create(...)`, so both are drop-in interchangeable.
    """
    from openai import OpenAI

    if backend == "ollama":
        # Already local — nothing to fall back to.
        return LLMClients(
            OpenAI(base_url=ollama_base_url, api_key="ollama"),
            ollama_chat_model, None, None,
        )

    from groq import Groq
    return LLMClients(
        Groq(api_key=groq_api_key),
        chat_model,
        # Local model that serves requests when Groq rate-limits (429).
        OpenAI(base_url=ollama_base_url, api_key="ollama"),
        ollama_chat_model,
    )
