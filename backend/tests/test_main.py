"""Tests for the FastAPI chat endpoint."""

import os
from typing import cast

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

app: FastAPI = cast(FastAPI, getattr(__import__("src.main", fromlist=["app"]), "app"))  # pyright: ignore[reportAny]


@pytest.mark.anyio
async def test_health_endpoint():
    """GET /health returns ok status."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/health")
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}


@pytest.mark.anyio
async def test_chat_missing_fields():
    """POST /chat with empty body returns 422 validation error."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post("/chat", json={})
        assert response.status_code == 422


@pytest.mark.anyio
async def test_chat_invalid_message_type():
    """POST /chat with message as number returns 422."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            "/chat",
            json={"message": 123, "session_id": "test"},
        )
        assert response.status_code == 422


@pytest.mark.anyio
async def test_chat_returns_sse_content_type():
    """POST /chat with valid fields returns text/event-stream content type.

    Note: This test will fail if DASHSCOPE_API_KEY is not set to a valid key,
    since agent.run() will attempt to call Bailian. For CI without a real key,
    this test should be skipped or the agent should be mockable.
    """

    if not os.environ.get("DASHSCOPE_API_KEY"):
        pytest.skip("DASHSCOPE_API_KEY not set — skipping integration test")

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            "/chat",
            json={
                "message": "Say hi in one word.",
                "session_id": "test-session-1",
            },
        )
        assert response.status_code == 200
        assert "text/event-stream" in response.headers["content-type"]
