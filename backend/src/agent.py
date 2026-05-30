"""Microsoft Agent Framework agent factory."""

import os

from agent_framework import Agent
from agent_framework.openai import OpenAIChatCompletionClient
from dotenv import load_dotenv

_ = load_dotenv()


def create_agent() -> Agent:
    """Create and return a configured MAF Agent instance.

    Uses Bailian's qwen3.6-flash via OpenAI-compatible API.
    Created once at startup — not per-request.
    """
    api_key = os.environ.get("DASHSCOPE_API_KEY")
    if not api_key:
        raise RuntimeError(
            "DASHSCOPE_API_KEY environment variable is not set. Create a backend/.env file with DASHSCOPE_API_KEY=sk-..."
        )

    client = OpenAIChatCompletionClient(
        model="qwen3.6-flash",
        base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
        api_key=api_key,
    )

    return Agent(
        client=client,
        name="Assistant",
        instructions="You are a helpful AI assistant. Provide clear, concise answers.",
    )
