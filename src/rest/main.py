import uuid
import asyncio
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from src.core.orchestrator import Orchestrator
from src.core.exceptions import SuspendExecution
from src.core.memory.chat_store import ChatStore

app = FastAPI(title="Trip Planner API")

chat_store = ChatStore()
sessions: dict[str, dict] = {}  # Runtime state only


class ChatRequest(BaseModel):
    user_id: str = Field(description="User ID from auth layer")
    session_id: str | None = Field(default=None, description="Session ID. Omit to create new session.")
    message: str = Field(description="User message")


class Message(BaseModel):
    role: str  # user, assistant, system
    content: str


class ChatState(BaseModel):
    session_id: str
    status: str  # idle, processing, needs_input, collecting, researching, awaiting_feedback, complete, error
    messages: list[Message] = []
    error: str | None = None


class SessionListItem(BaseModel):
    session_id: str
    title: str | None
    is_active: bool
    agent_state: str
    created_at: str
    updated_at: str


class SessionListResponse(BaseModel):
    user_id: str
    sessions: list[SessionListItem]


def make_ask_callback(session_id: str):
    async def ask_callback(question: str, context: str | None = None):
        raise SuspendExecution(question, context)
    return ask_callback


def get_or_create_session(user_id: str, session_id: str | None) -> tuple[str, dict]:
    # Check if already in memory
    if session_id and session_id in sessions:
        return session_id, sessions[session_id]

    # Try to restore from database
    if session_id:
        db_session = chat_store.get_session(session_id)
        if db_session and db_session.user_id == user_id:
            orchestrator = Orchestrator(
                ask_callback=make_ask_callback(session_id),
                chat_store=chat_store
            )
            orchestrator.bind_session(session_id)
            sessions[session_id] = {
                "orchestrator": orchestrator,
                "status": "idle",
                "error": None,
            }
            return session_id, sessions[session_id]

    # Create new session
    new_id = chat_store.create_session(user_id, session_id)
    orchestrator = Orchestrator(
        ask_callback=make_ask_callback(new_id),
        chat_store=chat_store
    )
    sessions[new_id] = {
        "orchestrator": orchestrator,
        "status": "idle",
        "error": None,
    }
    return new_id, sessions[new_id]


def add_message(session_id: str, role: str, content: str):
    # Messages now stored in chat_store by orchestrator
    pass


async def process_message(session_id: str, user_id: str, message: str):
    session = sessions.get(session_id)
    if not session:
        return

    session["status"] = "processing"
    session["error"] = None
    orchestrator: Orchestrator = session["orchestrator"]

    try:
        result = await orchestrator.send_message(user_id, message, session_id=session_id)
        status = result.get("status", "unknown")
        session["status"] = status

        if result.get("error"):
            session["error"] = result["error"]

    except SuspendExecution as e:
        session["status"] = "needs_input"
        # Question is stored by orchestrator

    except Exception as e:
        session["status"] = "error"
        session["error"] = str(e)


@app.post("/chat", status_code=202)
async def chat(request: ChatRequest):
    session_id, session = get_or_create_session(request.user_id, request.session_id)

    if session["status"] == "processing":
        raise HTTPException(status_code=409, detail="Session is already processing a message")

    asyncio.create_task(process_message(session_id, request.user_id, request.message))

    return JSONResponse(
        status_code=202,
        content={"session_id": session_id, "status": "accepted"}
    )


@app.get("/chat/{session_id}", response_model=ChatState)
async def get_chat(session_id: str):
    db_session = chat_store.get_session(session_id)
    if not db_session:
        raise HTTPException(status_code=404, detail="Session not found")

    runtime = sessions.get(session_id, {})
    messages = chat_store.get_messages(session_id)

    return ChatState(
        session_id=session_id,
        status=runtime.get("status", db_session.agent_state),
        messages=[Message(role=m.role, content=m.content) for m in messages],
        error=runtime.get("error"),
    )


@app.delete("/session/{session_id}")
async def delete_session(session_id: str):
    db_session = chat_store.get_session(session_id)
    if not db_session:
        raise HTTPException(status_code=404, detail="Session not found")

    chat_store.delete_session(session_id)
    if session_id in sessions:
        del sessions[session_id]

    return {"status": "deleted", "session_id": session_id}


@app.get("/users/{user_id}/sessions", response_model=SessionListResponse)
async def list_user_sessions(user_id: str, limit: int = 50):
    """List all sessions for a user."""
    db_sessions = chat_store.list_sessions(user_id, limit=limit)
    return SessionListResponse(
        user_id=user_id,
        sessions=[
            SessionListItem(
                session_id=s.id,
                title=s.title,
                is_active=s.is_active,
                agent_state=s.agent_state,
                created_at=s.created_at.isoformat(),
                updated_at=s.updated_at.isoformat(),
            )
            for s in db_sessions
        ],
    )


@app.post("/users/{user_id}/sessions/{session_id}/activate")
async def activate_session(user_id: str, session_id: str):
    """Set a session as active for the user."""
    db_session = chat_store.get_session(session_id)
    if not db_session or db_session.user_id != user_id:
        raise HTTPException(status_code=404, detail="Session not found")

    chat_store.set_active_session(user_id, session_id)

    # Clear runtime cache to force reload on next request
    if session_id in sessions:
        del sessions[session_id]

    return {"status": "activated", "session_id": session_id}


@app.get("/health")
async def health():
    return {"status": "ok"}


def main():
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)


if __name__ == "__main__":
    main()
