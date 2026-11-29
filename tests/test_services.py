"""Unit tests for storage service clients with mocked connections."""

from unittest.mock import MagicMock

from minio.error import S3Error

from services.chromadb_client import ChromaDBClient
from services.silo_client import SiloClient
from services.postgre_client import DBClient


def _make_silo_client():
    c = object.__new__(SiloClient)
    c.client = MagicMock()
    c.presign_client = c.client
    c.bucket = "documents"
    return c


class TestSiloClient:
    def test_get_presigned_url_returns_url(self):
        c = _make_silo_client()
        c.client.presigned_get_object.return_value = "https://silo/obj?sig=x"

        url = c.get_presigned_url("Statistics/TD1.pdf")

        assert url == "https://silo/obj?sig=x"
        c.client.presigned_get_object.assert_called_once_with(
            "documents", "Statistics/TD1.pdf"
        )

    def test_get_presigned_url_returns_none_on_s3_error(self, capsys):
        c = _make_silo_client()
        c.client.presigned_get_object.side_effect = S3Error(
            MagicMock(), "NoSuchKey", "missing", "/documents/x", "rid", "hid"
        )

        assert c.get_presigned_url("missing.pdf") is None
        captured = capsys.readouterr()
        assert "Error generating presigned URL" in captured.out

    def test_bucket_defaults_to_documents_env(self, monkeypatch):
        monkeypatch.setenv("SILO_ENDPOINT", "localhost:9000")
        monkeypatch.setenv("SILO_ACCESS_KEY", "minioadmin")
        monkeypatch.setenv("SILO_SECRET_KEY", "minioadmin")
        monkeypatch.setenv("SILO_SECURE", "false")
        monkeypatch.setenv("SILO_BUCKET", "documents")

        c = SiloClient()
        assert c.bucket == "documents"
        assert c.client._base_url.host == "localhost:9000"


class TestDBClient:
    def _make_db(self, rows):
        c = object.__new__(DBClient)
        c.conn = MagicMock()
        cur = MagicMock()
        cur.fetchall.return_value = rows
        c.conn.cursor.return_value.__enter__.return_value = cur
        return c, cur

    def test_maps_rows_to_dicts(self):
        c, cur = self._make_db(
            [
                ("TD1.pdf", "Statistics/TD1.pdf"),
                ("TD2.pdf", "Statistics/TD2.pdf"),
            ]
        )

        docs = c.get_documents_by_category_and_subtype("Statistics", "Exercise")

        assert docs == [
            {"file_name": "TD1.pdf", "file_path": "Statistics/TD1.pdf"},
            {"file_name": "TD2.pdf", "file_path": "Statistics/TD2.pdf"},
        ]
        cur.execute.assert_called_once()
        sql, params = cur.execute.call_args[0]
        assert "FROM documents" in sql
        assert params == ("Statistics", "Exercise")

    def test_empty_result(self):
        c, _ = self._make_db([])
        assert c.get_documents_by_category_and_subtype("PGM", "Syllabus") == []

    def test_get_documents_is_alias(self):
        c, cur = self._make_db([("a.pdf", "PGM/a.pdf")])
        assert c.get_documents("PGM", "Lecture") == [
            {"file_name": "a.pdf", "file_path": "PGM/a.pdf"}
        ]


class TestChromaContext:
    @staticmethod
    def _doc(text, title=None):
        doc = MagicMock()
        doc.page_content = text
        doc.metadata = {"title": title} if title else {}
        return doc

    def _make(self, base_docs, tagged_docs=None):
        c = object.__new__(ChromaDBClient)
        c.client = MagicMock()
        c.client.similarity_search.side_effect = [base_docs, tagged_docs or []]
        return c

    def test_year_question_puts_tagged_chunks_first(self):
        base = self._doc("unrelated chunk")
        tagged = self._doc("Year 5, Semester 1:\n\nProject Management", "AMS curriculum")
        c = self._make([base], [tagged])

        context = c.get_context("Tell me about the AMS curriculum in year 5")

        assert context.startswith("[AMS curriculum]\nYear 5, Semester 1:")
        assert "unrelated chunk" in context
        second = c.client.similarity_search.call_args_list[1]
        assert second.kwargs["filter"] == {"year_5": True}

    def test_no_year_leaves_single_search(self):
        c = self._make([self._doc("ctx")])
        c.get_context("what are the attendance rules?")
        assert c.client.similarity_search.call_count == 1

    def test_years_in_query(self):
        assert ChromaDBClient._years_in("curriculum in Year 4") == [4]
        assert ChromaDBClient._years_in("year 3 and year 5") == [3, 5]
        assert ChromaDBClient._years_in("hello") == []
