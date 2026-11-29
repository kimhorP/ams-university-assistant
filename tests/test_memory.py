"""Thread memory storage in DBClient, with a mocked psycopg2 connection."""

from unittest.mock import MagicMock

import pytest

from services.postgre_client import DBClient


def _make_db(rows=None):
    db = object.__new__(DBClient)
    db.conn = MagicMock()
    cur = MagicMock()
    cur.fetchall.return_value = rows or []
    db.conn.cursor.return_value.__enter__.return_value = cur
    return db, cur


def test_get_history_returns_role_content_pairs_oldest_first():
    db, cur = _make_db(rows=[("user", "Year 3?"), ("assistant", "Statistics...")])

    history = db.get_history("thread-1", limit=10)

    assert history == [("user", "Year 3?"), ("assistant", "Statistics...")]
    sql, params = cur.execute.call_args[0]
    assert "WHERE thread_id = %s" in sql
    assert params == ("thread-1", 10)


def test_get_history_is_scoped_to_thread():
    db, cur = _make_db(rows=[])

    db.get_history("other-thread")

    assert cur.execute.call_args[0][1] == ("other-thread", 20)


def test_append_turn_inserts_both_roles_and_commits():
    db, cur = _make_db()

    db.append_turn("thread-1", "what is ITC?", "ITC is an institute.")

    rows = cur.executemany.call_args[0][1]
    assert rows == [
        ("thread-1", "user", "what is ITC?"),
        ("thread-1", "assistant", "ITC is an institute."),
    ]
    db.conn.commit.assert_called_once()
    db.conn.rollback.assert_not_called()


def test_append_turn_rolls_back_on_failure():
    db, cur = _make_db()
    cur.executemany.side_effect = RuntimeError("db down")

    with pytest.raises(RuntimeError):
        db.append_turn("thread-1", "q", "a")

    db.conn.rollback.assert_called_once()
    db.conn.commit.assert_not_called()
