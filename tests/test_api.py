"""API endpoint tests. The LLMClient is mocked so no external services are needed."""

import json
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client():
    with patch("llm.llm.LLMClient") as mock_llm_cls:
        mock_llm_cls.return_value = MagicMock()
        # Import inside the patch so main.py picks up the mock at module load.
        import sys

        sys.modules.pop("main", None)
        import main

        llm = main.llm_client
        llm.postgres.get_history.return_value = []
        with TestClient(main.app) as c:
            yield c, llm
        sys.modules.pop("main", None)


def _parse_sse(text: str) -> list[tuple[str, dict]]:
    events = []
    for block in text.strip().split("\n\n"):
        event, data = None, None
        for line in block.split("\n"):
            if line.startswith("event: "):
                event = line[len("event: "):]
            elif line.startswith("data: "):
                data = json.loads(line[len("data: "):])
        events.append((event, data))
    return events


def test_health_check(client):
    c, _ = client
    resp = c.get("/")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "healthy"
    assert body["message"] == "API is running"


def test_ask_routes_document_request(client):
    c, llm = client
    llm.detect_intent_agent.return_value = " Document Request "
    llm.document_agent.return_value = "Here are your files."

    resp = c.post("/ask", json={"query": "give me statistics exercises"})

    assert resp.status_code == 200
    body = resp.json()
    assert body["intent"] == "Document Request"
    assert body["response"] == "Here are your files."
    llm.document_agent.assert_called_once_with("give me statistics exercises")
    llm.stream_answer.assert_not_called()


def test_ask_general_information_joins_streamed_tokens(client):
    c, llm = client
    llm.detect_intent_agent.return_value = "General Information"
    llm.stream_answer.return_value = iter(["Year 3 ", "Semester 1 ", "includes Statistics."])

    resp = c.post("/ask", json={"query": "what courses in year 3?"})

    assert resp.status_code == 200
    body = resp.json()
    assert body["intent"] == "General Information"
    assert body["response"] == "Year 3 Semester 1 includes Statistics."
    llm.stream_answer.assert_called_once_with("what courses in year 3?", [])
    llm.document_agent.assert_not_called()


def test_ask_unknown_intent_returns_fallback(client):
    c, llm = client
    llm.detect_intent_agent.return_value = "Something Else"

    resp = c.post("/ask", json={"query": "what is the weather"})

    assert resp.status_code == 200
    body = resp.json()
    assert body["intent"] == "Something Else"
    assert body["response"] == "Sorry, I couldn't understand your request."
    llm.document_agent.assert_not_called()
    llm.stream_answer.assert_not_called()


def test_ask_missing_query_is_validation_error(client):
    c, _ = client
    resp = c.post("/ask", json={})
    assert resp.status_code == 422


def test_ask_query_too_long_is_rejected(client):
    c, _ = client
    resp = c.post("/ask", json={"query": "x" * 2001})
    assert resp.status_code == 422


def test_ask_invalid_thread_id_is_rejected(client):
    c, _ = client
    resp = c.post("/ask", json={"query": "hi", "thread_id": "../../etc"})
    assert resp.status_code == 422


def test_ask_empty_query_still_reaches_llm(client):
    c, llm = client
    llm.detect_intent_agent.return_value = "General Information"
    llm.stream_answer.return_value = iter(["I don't know."])

    resp = c.post("/ask", json={"query": ""})

    assert resp.status_code == 200
    assert llm.detect_intent_agent.call_args[0][0] == ""


def test_ask_with_thread_loads_history_and_saves_turn(client):
    c, llm = client
    llm.postgres.get_history.return_value = [("user", "Year 3?"), ("assistant", "Statistics...")]
    llm.detect_intent_agent.return_value = "General Information"
    llm.stream_answer.return_value = iter(["Year 4 has Graph Theory."])

    resp = c.post("/ask", json={"query": "and year 4?", "thread_id": "t-1"})

    assert resp.status_code == 200
    llm.postgres.get_history.assert_called_once_with("t-1")
    llm.stream_answer.assert_called_once_with(
        "and year 4?", [("user", "Year 3?"), ("assistant", "Statistics...")]
    )
    llm.postgres.append_turn.assert_called_once_with(
        "t-1", "and year 4?", "Year 4 has Graph Theory."
    )


def test_ask_without_thread_does_not_touch_memory(client):
    c, llm = client
    llm.detect_intent_agent.return_value = "General Information"
    llm.stream_answer.return_value = iter(["ok"])

    c.post("/ask", json={"query": "hello"})

    llm.postgres.get_history.assert_not_called()
    llm.postgres.append_turn.assert_not_called()


def test_stream_emits_meta_tokens_and_done(client):
    c, llm = client
    llm.detect_intent_agent.return_value = "General Information"
    llm.stream_answer.return_value = iter(["Hel", "lo"])

    resp = c.post("/ask/stream", json={"query": "what is ITC?", "thread_id": "t-2"})

    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/event-stream")
    assert resp.headers["x-accel-buffering"] == "no"
    events = _parse_sse(resp.text)
    assert events == [
        ("meta", {"intent": "General Information"}),
        ("token", {"text": "Hel"}),
        ("token", {"text": "lo"}),
        ("done", {}),
    ]
    llm.postgres.append_turn.assert_called_once_with("t-2", "what is ITC?", "Hello")


def test_stream_document_request_sends_single_token(client):
    c, llm = client
    llm.detect_intent_agent.return_value = "Document Request"
    llm.document_agent.return_value = "TD1.pdf: https://silo/x"

    resp = c.post("/ask/stream", json={"query": "td files"})

    events = _parse_sse(resp.text)
    assert events[1] == ("token", {"text": "TD1.pdf: https://silo/x"})
    assert events[-1] == ("done", {})


def test_stream_error_hides_internal_details(client):
    c, llm = client
    llm.detect_intent_agent.return_value = "General Information"

    def boom(*_args, **_kwargs):
        raise RuntimeError("secret upstream detail")
        yield  # pragma: no cover

    llm.stream_answer.side_effect = boom

    resp = c.post("/ask/stream", json={"query": "what is ITC?"})

    events = _parse_sse(resp.text)
    assert events[-1][0] == "error"
    assert "secret upstream detail" not in resp.text
    assert ("done", {}) not in events


def test_cors_allows_origin(client):
    c, _ = client
    resp = c.get("/", headers={"Origin": "http://localhost:8080"})
    assert resp.headers.get("access-control-allow-origin") is not None


def test_greeting_skips_llm_and_retrieval(client):
    c, llm = client
    resp = c.post("/ask", json={"query": "Hi!"})
    assert resp.status_code == 200
    assert resp.json()["intent"] == "General Information"
    assert resp.json()["response"].startswith("Hello!")
    llm.detect_intent_agent.assert_not_called()
    llm.stream_answer.assert_not_called()


def test_greeting_is_saved_to_thread(client):
    c, llm = client
    c.post("/ask/stream", json={"query": "thanks", "thread_id": "t-9"})
    llm.postgres.append_turn.assert_called_once()
    assert llm.postgres.append_turn.call_args[0][0] == "t-9"


def test_real_question_is_not_treated_as_greeting(client):
    c, llm = client
    llm.detect_intent_agent.return_value = "General Information"
    llm.stream_answer.return_value = iter(["ok"])
    c.post("/ask", json={"query": "hi, what are the attendance rules?"})
    llm.detect_intent_agent.assert_called_once()


def test_empty_stream_falls_back_to_non_streaming_answer(client):
    c, llm = client
    llm.detect_intent_agent.return_value = "General Information"
    llm.stream_answer.return_value = iter([])
    llm.context_agent.return_value = "Recovered answer."

    resp = c.post("/ask", json={"query": "what are the attendance rules?"})

    assert resp.json()["response"] == "Recovered answer."
    assert llm.context_agent.call_args[0][0] == "what are the attendance rules?"
