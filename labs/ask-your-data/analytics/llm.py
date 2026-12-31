"""Model access for this lab. The lab talks only to its model proxy; the proxy holds the
credentials, pins the model, caps input/output and enforces the per-team message limit."""
import os

from openai import AsyncOpenAI
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.openai import OpenAIProvider

LLM_BASE_URL = os.environ.get("LLM_BASE_URL", "http://llm-proxy:9000/v1")
LLM_MODEL = os.environ.get("LLM_MODEL", "openai/gpt-oss-20b")
NO_THINK = os.environ.get("LLM_SYSTEM_SUFFIX", "")
MODEL_SETTINGS = {"max_tokens": 700, "temperature": 0.0, "timeout": 120}


def build_model():
    client = AsyncOpenAI(base_url=LLM_BASE_URL, api_key="proxy", max_retries=0, timeout=120.0)
    return OpenAIChatModel(LLM_MODEL, provider=OpenAIProvider(openai_client=client))
