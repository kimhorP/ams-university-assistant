"""Unit tests for LLMClient agent logic with mocked LLM / DB / Silo / Chroma."""

from unittest.mock import MagicMock, patch

import pytest

from llm.llm import DocumentClassification, LLMClient


@pytest.fixture()
def client():
    """LLMClient with __init__ skipped so no external services are touched."""
    c = object.__new__(LLMClient)
    c.llm = MagicMock()
    c.postgres = MagicMock()
    c.silo = MagicMock()
    c.chromadb = MagicMock()
    return c


def _llm_reply(text: str):
    reply = MagicMock()
    reply.content = text
    return reply


class TestDetectIntentAgent:
    def test_returns_stripped_content(self, client):
        client.llm.invoke.return_value = _llm_reply("  General Information \n")
        assert client.detect_intent_agent("what is AMS?") == "General Information"

    def test_prompt_contains_query(self, client):
        client.llm.invoke.return_value = _llm_reply("General Information")
        client.detect_intent_agent("how many credits are in year 5?")
        prompt = client.llm.invoke.call_args[0][0]
        assert "how many credits are in year 5?" in prompt

    def test_file_keywords_skip_llm(self, client):
        assert client.detect_intent_agent("what about statistics exercise") == "Document Request"
        assert client.detect_intent_agent("send me TD3 pdf") == "Document Request"
        client.llm.invoke.assert_not_called()

    def test_curriculum_question_is_not_a_file_request(self, client):
        client.llm.invoke.return_value = _llm_reply("General Information")
        assert client.detect_intent_agent("curriculum of AMS in year 4") == "General Information"
        client.llm.invoke.assert_called_once()

    def test_history_is_included_for_follow_ups(self, client):
        client.llm.invoke.return_value = _llm_reply("General Information")
        history = [("user", "curriculum of AMS in year 3"), ("assistant", "Year 3 list...")]
        client.detect_intent_agent("what about year 4?", history)
        prompt = client.llm.invoke.call_args[0][0]
        assert "curriculum of AMS in year 3" in prompt
        assert "what about year 4?" in prompt


class TestDocumentAgent:
    def test_valid_json_classification_flows_through(self, client):
        client.llm.invoke.side_effect = [
            _llm_reply('{"category": "Statistics", "sub_type": "Exercise"}'),
            _llm_reply("You have requested the following files: TD1.pdf"),
        ]
        client.postgres.get_documents_by_category_and_subtype.return_value = [
            {"file_name": "TD1.pdf", "file_path": "Statistics/TD1.pdf"}
        ]
        client.silo.get_presigned_url.return_value = "https://silo/tok"

        result = client.document_agent("statistics exercise files")

        client.postgres.get_documents_by_category_and_subtype.assert_called_once_with(
            category="Statistics", sub_type="Exercise"
        )
        assert client.silo.get_presigned_url.call_args[0][0] == "Statistics/TD1.pdf"
        # Final answer is produced by a second LLM call that includes the links.
        final_prompt = client.llm.invoke.call_args[0][0]
        assert "TD1.pdf: https://silo/tok" in final_prompt
        assert result == "You have requested the following files: TD1.pdf"

    def test_json_embedded_in_prose_is_parsed(self, client):
        client.llm.invoke.return_value = _llm_reply(
            'Sure! Here is the classification: {"category": "PGM", "sub_type": "Lecture"} done.'
        )
        client.postgres.get_documents_by_category_and_subtype.return_value = []
        client.silo.get_presigned_url.return_value = None

        client.document_agent("pgm lectures")

        client.postgres.get_documents_by_category_and_subtype.assert_called_once_with(
            category="PGM", sub_type="Lecture"
        )

    def test_invalid_classification_falls_back_to_pgm_exercise(self, client):
        client.llm.invoke.return_value = _llm_reply("not json at all")
        client.postgres.get_documents_by_category_and_subtype.return_value = []
        client.silo.get_presigned_url.return_value = None

        client.document_agent("nonsense")

        client.postgres.get_documents_by_category_and_subtype.assert_called_once_with(
            category="PGM", sub_type="Exercise"
        )

    def test_invalid_category_value_falls_back(self, client):
        client.llm.invoke.return_value = _llm_reply('{"category": "Biology", "sub_type": "Exercise"}')
        client.postgres.get_documents_by_category_and_subtype.return_value = []
        client.silo.get_presigned_url.return_value = None

        client.document_agent("biology files")

        client.postgres.get_documents_by_category_and_subtype.assert_called_once_with(
            category="PGM", sub_type="Exercise"
        )

    def test_no_documents_returns_apology(self, client):
        client.llm.invoke.return_value = _llm_reply('{"category": "PGM", "sub_type": "Syllabus"}')
        client.postgres.get_documents_by_category_and_subtype.return_value = []

        result = client.document_agent("pgm syllabus")

        assert result == "Sorry, I couldn't find any documents matching your request."
        client.silo.get_presigned_url.assert_not_called()

    def test_failed_presigned_url_is_skipped(self, client):
        client.llm.invoke.return_value = _llm_reply('{"category": "PGM", "sub_type": "Exercise"}')
        client.postgres.get_documents_by_category_and_subtype.return_value = [
            {"file_name": "TP1.pdf", "file_path": "PGM/TP1.pdf"},
            {"file_name": "TP2.pdf", "file_path": "PGM/TP2.pdf"},
        ]
        client.silo.get_presigned_url.side_effect = [None, "https://silo/tp2"]

        client.document_agent("pgm exercises")

        final_prompt = client.llm.invoke.call_args[0][0]
        assert "TP2.pdf: https://silo/tp2" in final_prompt
        assert "TP1.pdf" not in final_prompt


class TestContextAgent:
    def test_includes_chroma_context_and_question(self, client):
        client.chromadb.get_context.return_value = "AMS curriculum year 5 content"
        client.llm.invoke.return_value = _llm_reply("The answer is 42.")

        result = client.context_agent("how many credits in year 5?")

        client.chromadb.get_context.assert_called_once_with("how many credits in year 5?")
        messages = client.llm.invoke.call_args[0][0]
        assert "AMS curriculum year 5 content" in messages[0].content
        assert messages[-1].content == "how many credits in year 5?"
        assert result == "The answer is 42."

    def test_follow_up_is_condensed_before_retrieval(self, client):
        client.chromadb.get_context.return_value = "Year 4 content"
        client.llm.invoke.side_effect = [
            _llm_reply("What subjects are in Year 4 Semester 2?"),
            _llm_reply("Economics for Engineers and more."),
        ]
        history = [("user", "What is in Year 3?"), ("assistant", "Statistics, OOP...")]

        client.context_agent("and year 4 semester 2?", history)

        client.chromadb.get_context.assert_called_once_with(
            "What subjects are in Year 4 Semester 2?"
        )
        condense_prompt = client.llm.invoke.call_args_list[0][0][0]
        assert "What is in Year 3?" in condense_prompt
        assert "and year 4 semester 2?" in condense_prompt

    def test_first_question_skips_condense_call(self, client):
        client.chromadb.get_context.return_value = "ctx"
        client.llm.invoke.return_value = _llm_reply("ok")

        client.context_agent("what is ITC?")

        assert client.llm.invoke.call_count == 1
        client.chromadb.get_context.assert_called_once_with("what is ITC?")

    def test_history_is_trimmed_to_token_budget(self, client):
        client.chromadb.get_context.return_value = "ctx"
        client.llm.invoke.return_value = _llm_reply("ok")
        long_turn = "word " * 400  # roughly 500 tokens per message
        history = []
        for i in range(20):
            history.append(("user", f"question {i} {long_turn}"))
            history.append(("assistant", f"answer {i} {long_turn}"))

        client.context_agent("final question", history)

        messages = client.llm.invoke.call_args[0][0]
        past = [m for m in messages[1:-1]]
        assert 0 < len(past) < len(history)
        assert past[0].type == "human"
        assert messages[-1].content == "final question"

    def test_stream_answer_yields_text_chunks(self, client):
        client.chromadb.get_context.return_value = "ctx"
        client.llm.stream.return_value = [
            MagicMock(content="Hel"),
            MagicMock(content=""),
            MagicMock(content="lo"),
        ]

        assert list(client.stream_answer("hi")) == ["Hel", "lo"]

    def test_stream_answer_handles_structured_content(self, client):
        client.chromadb.get_context.return_value = "ctx"
        client.llm.stream.return_value = [
            MagicMock(content=[{"type": "text", "text": "Part "}, {"type": "text", "text": "two"}]),
        ]

        assert list(client.stream_answer("hi")) == ["Part two"]


class TestDocumentClassification:
    def test_valid_values(self):
        doc = DocumentClassification(category="PGM", sub_type="Lecture Notes")
        assert doc.category == "PGM"
        assert doc.sub_type == "Lecture Notes"

    def test_invalid_category_rejected(self):
        with pytest.raises(Exception):
            DocumentClassification(category="Biology", sub_type="Exercise")

    def test_invalid_sub_type_rejected(self):
        with pytest.raises(Exception):
            DocumentClassification(category="PGM", sub_type="Video")


class TestChatModelSelection:
    def test_uses_gemini_when_gemini_key_is_set(self, monkeypatch):
        from llm import llm as llm_module

        monkeypatch.setenv("GEMINI_API_KEY", "test-key")
        monkeypatch.setenv("GEMINI_MODEL", "gemini-test-model")
        with patch.object(llm_module, "ChatGoogleGenerativeAI") as gemini:
            llm_module.build_chat_model()
        gemini.assert_called_once_with(
            model="gemini-test-model", google_api_key="test-key", timeout=60, max_retries=1
        )

    def test_falls_back_to_openrouter_without_gemini_key(self, monkeypatch):
        from llm import llm as llm_module

        monkeypatch.delenv("GEMINI_API_KEY", raising=False)
        with patch.object(llm_module, "ChatOpenRouter") as openrouter:
            llm_module.build_chat_model()
        openrouter.assert_called_once()
