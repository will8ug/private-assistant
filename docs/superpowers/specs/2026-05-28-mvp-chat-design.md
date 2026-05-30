# MVP Chat Application — Design Spec

**Date**: 2026-05-28  
**Status**: Draft  
**Scope**: Basic streaming chat with LLM, separate frontend/backend

---

## 1. Overview

A minimal chat application that demonstrates end-to-end streaming from an LLM to a web UI. The frontend (Next.js + TypeScript) communicates with a Python backend (FastAPI + Microsoft Agent Framework), which proxies requests to Alibaba Bailian's `qwen3.6-flash` model via an OpenAI-compatible API.

### Goals

- Streaming chat: user types a message, sees the assistant's response appear token-by-token
- Uses `qwen3.6-flash` on Bailian (Alibaba Cloud) as the LLM provider
- Backend built with Microsoft Agent Framework (MAF)
- Server-side conversation memory via MAF's `AgentSession` + `InMemoryHistoryProvider`

### Non-Goals (deferred)

- A2A protocol / multi-agent orchestration
- Agent Skills / tool use / function calling
- Conversation persistence or user authentication
- Markdown rendering, file uploads, rich media

---

## 2. Architecture

```
┌──────────────────────────────────────────────────────┐
│  Frontend: Next.js (TypeScript)    localhost:3000    │
│  ┌──────────┐   POST /chat   ┌────────────────────┐  │
│  │ ChatInput │───────────────→│ SSE ReadableStream │  │
│  └──────────┘                └────────────────────┘  │
└──────────────────────────────────────────────────────┘
         │                              ▲
         │  { message, session_id }     │  SSE: data: {text}\n\n
         ▼                              │
┌──────────────────────────────────────────────────────┐
│  Backend: FastAPI + MAF          localhost:8000      │
│  POST /chat → StreamingResponse                      │
│       │                                               │
│  ┌────▼──────────────────────────────────────────┐   │
│  │  Session Manager (in-memory dict)              │   │
│  │  session_id → AgentSession                     │   │
│  └────┬───────────────────────────────────────────┘   │
│  ┌────▼──────────────────────────────────────────┐   │
│  │  MAF Agent + AgentSession                      │   │
│  │  - OpenAIChatCompletionClient                  │   │
│  │  - model: qwen3.6-flash                        │   │
│  │  - base_url: dashscope.aliyuncs.com            │   │
│  │  - InMemoryHistoryProvider (auto-injected)     │   │
│  │  - stream: true                                │   │
│  └────┬───────────────────────────────────────────┘   │
└───────┼───────────────────────────────────────────────┘
        │  OpenAI-compatible SSE
┌───────▼───────────────────────────────────────────────┐
│  Bailian (Alibaba Cloud)                              │
│  dashscope.aliyuncs.com/compatible-mode/v1            │
│  Model: qwen3.6-flash                                 │
└───────────────────────────────────────────────────────┘
```

**Key architectural decisions:**

- Frontend calls backend (not Bailian directly) — backend owns LLM config and API key
- Streaming is end-to-end: Bailian → MAF async generator → FastAPI SSE → Next.js ReadableStream
- Server-side conversation memory via MAF's `AgentSession` + auto-injected `InMemoryHistoryProvider` — frontend sends a single message + `session_id`, MAF maintains full history per session
- Sessions stored in an in-memory dict on the backend — no database needed for MVP
- Frontend generates a random `session_id` on page load, sends it with every message

---

## 3. Project Layout

```
private-assistant/
├── frontend/                  # Next.js + TypeScript
│   ├── src/
│   │   └── app/
│   │       ├── layout.tsx     # Root layout (server component)
│   │       ├── page.tsx       # Chat page (client component)
│   │       └── globals.css    # Global styles
│   ├── package.json
│   └── tsconfig.json
├── backend/                   # Python + uv
│   ├── src/
│   │   ├── __init__.py
│   │   ├── main.py            # FastAPI app + /chat endpoint
│   │   └── agent.py           # MAF agent factory
│   ├── tests/
│   │   └── test_main.py       # Backend tests
│   ├── pyproject.toml
│   └── .env                   # DASHSCOPE_API_KEY (gitignored)
└── docs/
    └── superpowers/
        └── specs/
            └── 2026-05-28-mvp-chat-design.md
```

---

## 4. Backend Design

### 4.1 Tech Stack

| Component | Choice | Version |
|-----------|--------|---------|
| Runtime | Python | 3.12+ |
| Package manager | uv | latest |
| Web framework | FastAPI | 0.115+ |
| ASGI server | uvicorn | 0.34+ |
| Agent framework | agent-framework (MAF) | 1.7+ |
| Env management | python-dotenv | 1.0+ |

### 4.2 Dependencies (`pyproject.toml`)

```toml
[project]
name = "private-assistant-backend"
version = "0.1.0"
requires-python = ">=3.12"
dependencies = [
    "fastapi>=0.115",
    "uvicorn[standard]>=0.34",
    "agent-framework>=1.7",
    "python-dotenv>=1.0",
]
```

`agent-framework` transitively brings the `openai` Python SDK.

### 4.3 MAF Agent Factory (`src/agent.py`)

```python
import os
from agent_framework import Agent
from agent_framework.openai import OpenAIChatCompletionClient

def create_agent() -> Agent:
    client = OpenAIChatCompletionClient(
        model="qwen3.6-flash",
        base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
        api_key=os.environ["DASHSCOPE_API_KEY"],
    )
    return Agent(
        client=client,
        name="Assistant",
        instructions="You are a helpful AI assistant.",
    )
```

- Agent created once at startup (singleton, not per-request)
- `base_url` points to Bailian's OpenAI-compatible endpoint
- API key from `DASHSCOPE_API_KEY` environment variable

### 4.4 Chat Endpoint (`src/main.py`)

```python
from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from agent_framework import AgentSession
from .agent import create_agent

app = FastAPI()
agent = create_agent()

# In-memory session store (dict for MVP — no database)
sessions: dict[str, AgentSession] = {}

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_methods=["POST"],
    allow_headers=["Content-Type"],
)

class ChatRequest(BaseModel):
    message: str
    session_id: str

@app.post("/chat")
async def chat(request: ChatRequest):
    # Get or create session
    session = sessions.get(request.session_id)
    if session is None:
        session = agent.create_session(session_id=request.session_id)
        sessions[request.session_id] = session

    async def event_stream():
        try:
            async for update in agent.run(
                request.message, session=session, stream=True
            ):
                if update.text:
                    yield f"data: {update.text}\n\n"
            yield "data: [DONE]\n\n"
        except Exception as e:
            yield f"data: [ERROR] {str(e)}\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")
```

**SSE format**: `data: {text_chunk}\n\n`, terminated by `data: [DONE]\n\n`.

**Session flow**: Frontend generates a UUID `session_id` on page load. Sends it with each message. Backend creates an `AgentSession` on first message, reuses it for subsequent messages. MAF's `InMemoryHistoryProvider` auto-injects and maintains conversation history in `session.state`.

### 4.5 Configuration

```env
# backend/.env (gitignored)
DASHSCOPE_API_KEY=sk-xxxxxxxx
```

---

## 5. Frontend Design

### 5.1 Tech Stack

| Component | Choice |
|-----------|--------|
| Framework | Next.js (App Router) |
| Language | TypeScript |
| Styling | CSS Modules (Next.js built-in) |

### 5.2 Component Tree

```
src/app/
├── layout.tsx          # Root layout (server component, metadata)
├── page.tsx            # Chat page (client component, stateful)
│   ├── ChatInput       # Text input + send button
│   └── MessageList     # Scrollable message container
│       └── Message     # Single message bubble
└── globals.css         # Base styles
```

`page.tsx` is a client component (`"use client"`) — it holds the chat state.

### 5.3 State Model

```typescript
type Message = {
  role: "user" | "assistant";
  content: string;
};

// Component state:
const [messages, setMessages] = useState<Message[]>([]);
const [sessionId] = useState(() => crypto.randomUUID()); // generated once on mount
const [isLoading, setIsLoading] = useState(false);
```

- `messages` array holds displayed conversation — for UI rendering only
- `sessionId` is a UUID generated on page load, reused for the entire conversation
- `isLoading` disables input and shows streaming indicator while assistant responds

### 5.4 Streaming Flow

```
Page loads → generate session_id (crypto.randomUUID())
User submits message
  → Append {role:"user", content} to local display messages
  → POST http://localhost:8000/chat { message: "...", session_id: "abc123" }
  → Backend looks up/creates AgentSession, MAF loads prior history
  → Backend calls agent.run(message, session=session, stream=True)
  → Get ReadableStream from response.body
  → Read chunks with reader.read()
  → Parse SSE lines: "data: {text}\n\n"
  → Append text to accumulating assistant message
  → Update messages array (React state)
  → On "data: [DONE]\n\n": finalize, re-enable input
```

```typescript
async function sendMessage(message: string, sessionId: string): Promise<Response> {
  const res = await fetch("http://localhost:8000/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message, session_id: sessionId }),
  });
  if (!res.ok) {
    const err = await res.json();
    throw new Error(err.detail || "Request failed");
  }
  return res;
}

// Stream consumption (inside component):
const response = await sendMessage(input, sessionId);
const reader = response.body!.getReader();
const decoder = new TextDecoder();
let buffer = "";
let assistantContent = "";

// Add empty assistant message placeholder
setMessages(prev => [...prev, { role: "assistant", content: "" }]);

while (true) {
  const { done, value } = await reader.read();
  if (done) break;
  buffer += decoder.decode(value, { stream: true });

  // Process complete SSE events in buffer
  const lines = buffer.split("\n");
  buffer = lines.pop() || "";

  for (const line of lines) {
    if (line.startsWith("data: ")) {
      const data = line.slice(6);
      if (data === "[DONE]") break;
      if (data.startsWith("[ERROR]")) throw new Error(data.slice(8));
      assistantContent += data;
      setMessages(prev => {
        const updated = [...prev];
        updated[updated.length - 1] = {
          role: "assistant",
          content: assistantContent,
        };
        return updated;
      });
    }
  }
}
```

- `messages` array holds full conversation — sent as request body each time
- `isLoading` disables input and shows streaming indicator while assistant responds

### 5.4 Streaming Flow

```
User submits message
  → Append {role:"user", content} to messages
  → POST http://localhost:8000/chat { messages: [...] }
  → Get ReadableStream from response.body
  → Read chunks with reader.read()
  → Parse SSE lines: "data: {text}\n\n"
  → Append text to accumulating assistant message
  → Update messages array (React state)
  → On "data: [DONE]\n\n": finalize, re-enable input
```

```typescript
async function sendMessage(messages: Message[]): Promise<Response> {
  const res = await fetch("http://localhost:8000/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ messages }),
  });
  if (!res.ok) {
    const err = await res.json();
    throw new Error(err.detail || "Request failed");
  }
  return res;
}

// Stream consumption (inside component):
const response = await sendMessage(messages);
const reader = response.body!.getReader();
const decoder = new TextDecoder();
let buffer = "";
let assistantContent = "";

// Add empty assistant message placeholder
setMessages(prev => [...prev, { role: "assistant", content: "" }]);

while (true) {
  const { done, value } = await reader.read();
  if (done) break;
  buffer += decoder.decode(value, { stream: true });

  // Process complete SSE events in buffer
  const lines = buffer.split("\n");
  buffer = lines.pop() || "";  // Keep incomplete line

  for (const line of lines) {
    if (line.startsWith("data: ")) {
      const data = line.slice(6);
      if (data === "[DONE]") break;
      if (data.startsWith("[ERROR]")) throw new Error(data.slice(8));
      assistantContent += data;
      // Update last message in-place
      setMessages(prev => {
        const updated = [...prev];
        updated[updated.length - 1] = {
          role: "assistant",
          content: assistantContent,
        };
        return updated;
      });
    }
  }
}
```

### 5.5 UI Layout

```
┌──────────────────────────────────┐
│  Private Assistant               │  ← Header
├──────────────────────────────────┤
│                                  │
│  [User] Hello!                   │
│                        [Asst] Hi │  ← MessageList (flex-grow, scrollable)
│  ...                             │
│                                  │
├──────────────────────────────────┤
│  [Type a message...      ] [→]   │  ← ChatInput (fixed bottom)
└──────────────────────────────────┘
```

- Single chat view, no sidebar or conversation list
- Messages stack vertically, newest at bottom, auto-scroll
- Input disabled while `isLoading` is true
- Assistant messages show a blinking cursor during streaming

---

## 6. Error Handling

### 6.1 Backend

| Scenario | HTTP Status | Behavior |
|----------|-------------|----------|
| Invalid request body (missing `message` or `session_id`) | 422 | Pydantic validation error |
| Missing `DASHSCOPE_API_KEY` | 500 at startup | App fails to start (fail-fast) |
| Bailian API error (auth, etc.) | 502 | `HTTPException` before streaming starts |
| Bailian rate limit | 429 | Error surfaced via MAF exception |
| Stream interrupted mid-response | N/A | SSE ends without `[DONE]`, frontend treats as partial |

**Constraint**: HTTP status can only be set before the first SSE chunk is yielded. Errors mid-stream are communicated via `data: [ERROR] ...\n\n` in the SSE stream.

### 6.2 Frontend

| Scenario | Handling |
|----------|----------|
| Network error / backend unreachable | Show error message in UI, re-enable input |
| Non-2xx response | Parse error body, display in chat |
| SSE ends without `[DONE]` | Treat accumulated text as complete, show warning |
| Empty response | Display "[No response received]" |

---

## 7. Testing

### Backend

```python
# tests/test_main.py
import pytest
from httpx import AsyncClient, ASGITransport
from src.main import app

@pytest.mark.anyio
async def test_chat_missing_fields():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post("/chat", json={})
        assert response.status_code == 422

@pytest.mark.anyio
async def test_chat_valid_request():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post("/chat", json={
            "message": "Hello",
            "session_id": "test-session-1"
        })
        assert response.status_code == 200
        assert "text/event-stream" in response.headers["content-type"]
```

### Frontend

Manual testing for MVP. Verify:
- Message input and send works
- Streaming text appears incrementally
- Error states render correctly
- Input disabled during loading

---

## 8. Constraints & Gotchas

1. **Bailian streaming + tools are mutually exclusive**: `stream=True` cannot be used with `tools` parameter. This is fine for MVP since we don't use tools, but important for future phases.
2. **`OpenAIChatCompletionClient` uses `OPENAI_API_KEY` env var by default**: We pass `api_key` explicitly to avoid confusion.
3. **MAF streaming returns `AgentResponseUpdate` objects**: Access `.text` for the text delta. Other fields (`.tool_calls`, `.reasoning`) are unused in MVP.
4. **Bailian rate limits**: 600 RPM / 600 TPM for standard models. Sufficient for demo use.
5. **CORS required for local dev**: Frontend on `:3000`, backend on `:8000` — different origins.
6. **Session storage is in-memory only**: Sessions are lost on backend restart. For MVP this is acceptable; production would persist `session.to_dict()` to a database.
7. **`agent.run()` with session takes a string message**, not a message list. MAF handles adding the user message to history via the `InMemoryHistoryProvider`.
