import json
import logging
import re
from collections.abc import Iterator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from llm.llm import LLMClient

logger = logging.getLogger("uvicorn.error")

app = FastAPI(title="University Chatbot API", description="RAG-based chatbot for university documents")

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
llm_client = LLMClient()

FALLBACK_RESPONSE = "Sorry, I couldn't understand your request."
# Greetings and thanks skip the LLM and retrieval entirely, so they reply instantly.
SMALL_TALK_REPLIES = [
    (re.compile(r"^\s*(thanks|thank you|thx)[\s!.?]*$", re.IGNORECASE), "You're welcome! Ask me anything about ITC courses, regulations, or course files."),
    (re.compile(r"^\s*(bye|goodbye)[\s!.?]*$", re.IGNORECASE), "Goodbye! Come back any time you have questions about ITC."),
    (re.compile(r"^\s*(hi|hello|hey|yo|good (morning|afternoon|evening))[\s!.?]*$", re.IGNORECASE), "Hello! Ask me about ITC courses, regulations, or course files."),
]


def _small_talk_reply(query: str) -> str | None:
    for pattern, reply in SMALL_TALK_REPLIES:
        if pattern.match(query):
            return reply
    return None
STREAM_ERROR_MESSAGE = "Something went wrong while answering. Please try again."


class QueryRequest(BaseModel):
    query: str = Field(max_length=2000)
    # Conversation id from the client. Enables short-term memory when set.
    thread_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{1,64}$")


@app.get("/")
def health_check():
    return {"status": "healthy", "message": "API is running"}


def _answer_events(query: str, thread_id: str | None) -> Iterator[tuple[str, dict]]:
    """Yield (event, data) pairs for one question: meta, then token chunks.

    The exchange is saved to the thread once the answer is complete.
    """
    reply = _small_talk_reply(query)
    if reply:
        yield "meta", {"intent": "General Information"}
        yield "token", {"text": reply}
        if thread_id:
            llm_client.postgres.append_turn(thread_id, query, reply)
        return

    history = llm_client.postgres.get_history(thread_id) if thread_id else []
    intent = llm_client.detect_intent_agent(query, history).strip()
    yield "meta", {"intent": intent}

    parts: list[str] = []

    if "Document Request" in intent:
        text = llm_client.document_agent(query)
        parts.append(text)
        yield "token", {"text": text}
    elif "General Information" in intent:
        for token in llm_client.stream_answer(query, history):
            parts.append(token)
            yield "token", {"text": token}
        if not parts:
            # A stalled model stream can end with no tokens; retry without streaming.
            text = llm_client.context_agent(query, history)
            parts.append(text)
            yield "token", {"text": text}
    else:
        parts.append(FALLBACK_RESPONSE)
        yield "token", {"text": FALLBACK_RESPONSE}

    if thread_id:
        llm_client.postgres.append_turn(thread_id, query, "".join(parts))


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@app.post("/ask")
def ask(request: QueryRequest):
    intent = None
    parts: list[str] = []
    for event, data in _answer_events(request.query, request.thread_id):
        if event == "meta":
            intent = data["intent"]
        else:
            parts.append(data["text"])
    return {"intent": intent, "response": "".join(parts)}


@app.post("/ask/stream")
def ask_stream(request: QueryRequest):
    def generate() -> Iterator[str]:
        try:
            for event, data in _answer_events(request.query, request.thread_id):
                yield _sse(event, data)
            yield _sse("done", {})
        except Exception:
            logger.exception("Streaming answer failed")
            yield _sse("error", {"message": STREAM_ERROR_MESSAGE})

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
