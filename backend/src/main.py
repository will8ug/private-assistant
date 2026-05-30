"""FastAPI application for MVP chat backend."""

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from agent_framework import AgentSession

from .agent import create_agent

app = FastAPI(title="Private Assistant Backend", version="0.1.0")

# CORS — allow Next.js dev server
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["POST"],
    allow_headers=["Content-Type"],
)

# Singleton agent — created at startup
agent = create_agent()

# In-memory session store (dict for MVP — no database)
sessions: dict[str, AgentSession] = {}


class ChatRequest(BaseModel):
    message: str
    session_id: str


@app.post("/chat")
async def chat(request: ChatRequest):
    """Chat endpoint with SSE streaming.

    Accepts a single message and session_id. MAF maintains
    full conversation history per session via AgentSession.
    """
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

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.get("/health")
async def health():
    return {"status": "ok"}
