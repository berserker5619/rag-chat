import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from rag_core import build_llm_clients, sse, tokenize


def test_tokenize_lowercases_and_splits_words():
    assert tokenize("Luffy's Gum-Gum Fruit!") == ["luffy", "s", "gum", "gum", "fruit"]


def test_sse_frame_format():
    assert sse({"type": "done"}) == 'data: {"type": "done"}\n\n'


def test_groq_backend_has_ollama_fallback():
    with patch("groq.Groq") as groq, patch("openai.OpenAI") as oai:
        c = build_llm_clients(backend="groq", groq_api_key="k", chat_model="big",
                              ollama_base_url="http://x/v1", ollama_chat_model="small")
    groq.assert_called_once_with(api_key="k")
    oai.assert_called_once_with(base_url="http://x/v1", api_key="ollama")
    assert c.chat_model == "big"
    assert c.fallback_model == "small"
    assert c.fallback_client is not None


def test_ollama_backend_has_no_fallback():
    with patch("openai.OpenAI") as oai:
        c = build_llm_clients(backend="ollama", groq_api_key="", chat_model="big",
                              ollama_base_url="http://x/v1", ollama_chat_model="small")
    oai.assert_called_once_with(base_url="http://x/v1", api_key="ollama")
    assert c.chat_model == "small"
    assert c.fallback_client is None and c.fallback_model is None
