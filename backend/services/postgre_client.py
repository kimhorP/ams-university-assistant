import psycopg2
import os
from dotenv import load_dotenv

load_dotenv()

MEMORY_SCHEMA = """
CREATE TABLE IF NOT EXISTS chat_messages (
    id BIGSERIAL PRIMARY KEY,
    thread_id TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_chat_messages_thread ON chat_messages (thread_id, id);
"""


class DBClient:
    def __init__(self):
        self.conn = psycopg2.connect(os.getenv("POSTGRES_URL"))
        with self.conn.cursor() as cur:
            cur.execute(MEMORY_SCHEMA)
        self.conn.commit()

    def get_documents_by_category_and_subtype(self, category, sub_type):
        with self.conn.cursor() as cur:
            cur.execute("""
                SELECT file_name, file_path 
                FROM documents 
                WHERE category = %s AND sub_type = %s
            """, (category, sub_type))
            rows = cur.fetchall()
            return [{"file_name": r[0], "file_path": r[1]} for r in rows]

    
    def get_documents(self, category, sub_type):
        return self.get_documents_by_category_and_subtype(category, sub_type)

    def get_history(self, thread_id: str, limit: int = 20) -> list[tuple[str, str]]:
        """Return the most recent messages of a thread, oldest first."""
        with self.conn.cursor() as cur:
            cur.execute("""
                SELECT role, content FROM (
                    SELECT id, role, content FROM chat_messages
                    WHERE thread_id = %s
                    ORDER BY id DESC
                    LIMIT %s
                ) recent
                ORDER BY id ASC
            """, (thread_id, limit))
            return [(r[0], r[1]) for r in cur.fetchall()]

    def append_turn(self, thread_id: str, user_text: str, assistant_text: str) -> None:
        """Store one user/assistant exchange atomically."""
        try:
            with self.conn.cursor() as cur:
                cur.executemany(
                    "INSERT INTO chat_messages (thread_id, role, content) VALUES (%s, %s, %s)",
                    [
                        (thread_id, "user", user_text),
                        (thread_id, "assistant", assistant_text),
                    ],
                )
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise
