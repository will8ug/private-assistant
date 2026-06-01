# Private Assistant — Backend

Python backend using FastAPI + Microsoft Agent Framework, connected to Bailian's LLMs.

## Setup

```bash
uv sync
```

## Configuration

Copy your Bailian API key into `.env`:

```
DASHSCOPE_API_KEY=sk-your-key
```

## Run

```bash
uv run run.py
```

Server starts at `http://127.0.0.1:8000`.

## Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/chat` | POST | Streaming chat (SSE). Body: `{message, session_id}` |
| `/health` | GET | Health check |

## Test

```bash
uv run pytest tests/ -v
```