"""Model access for this lab. The lab talks only to its model proxy; the proxy holds the
credentials, pins the model, caps input/output and enforces the per-team message limit."""
import os

from openai import AsyncOpenAI
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.openai import OpenAIProvider

LLM_BASE_URL = os.environ.get("LLM_BASE_URL", "http://llm-proxy:9000/v1")
LLM_MODEL = os.environ.get("LLM_MODEL", "openai/gpt-oss-20b")

# Kept for models that need a "no reasoning" hint appended to the system prompt; empty for the
# default hosted model, which does not need one.
NO_THINK = os.environ.get("LLM_SYSTEM_SUFFIX", "")

# Generous timeout: a hosted free model can be slow or briefly rate-limited.
MODEL_SETTINGS = {"max_tokens": 700, "temperature": 0.0, "timeout": 120}


def build_model():
    """Build a fresh model per request so no async client or event loop is shared across the
    preloaded Gunicorn workers."""
    client = AsyncOpenAI(base_url=LLM_BASE_URL, api_key="proxy", max_retries=0, timeout=150.0)
    return OpenAIChatModel(LLM_MODEL, provider=OpenAIProvider(openai_client=client))
