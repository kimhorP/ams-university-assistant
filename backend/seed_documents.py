"""Rebuild the documents metadata table from the objects stored in Silo.

Objects live at backend/storage/silo/documents/<category>/<file_name>.
sub_type is inferred from the file name since it was never persisted elsewhere.

Run inside the backend container:

    docker compose exec backend python seed_documents.py
"""

import re
from pathlib import Path

import psycopg2

SILO_DIR = Path("/app/storage/silo/documents")
VALID_SUB_TYPES = {"Lecture", "Exercise", "Reference", "Syllabus", "Lecture Notes"}

RULES: list[tuple[str, str]] = [
    (r"syllabus", "Syllabus"),
    (r"\btd\b|^td\d|\btd\d", "Exercise"),
    (r"^tp\d|\btp\b|\btp\d", "Exercise"),
    (r"(?<![a-z])note(?![a-z])", "Lecture Notes"),
    (r"^(basic_|elementary_|probability_)", "Reference"),
    (r"chapter", "Lecture"),
]

FALLBACK = "Lecture"


def classify(file_name: str) -> str:
    stem = file_name.lower()
    for pattern, sub_type in RULES:
        if re.search(pattern, stem):
            assert sub_type in VALID_SUB_TYPES
            return sub_type
    return FALLBACK


def main() -> None:
    rows: list[tuple[str, str, str, str]] = []
    for category_dir in sorted(SILO_DIR.iterdir()):
        if not category_dir.is_dir():
            continue
        category = category_dir.name
        for object_dir in sorted(category_dir.iterdir()):
            if not object_dir.is_dir():
                continue
            file_name = object_dir.name
            rows.append((file_name, f"{category}/{file_name}", category, classify(file_name)))

    if not rows:
        raise SystemExit(f"No objects found under {SILO_DIR}")

    conn = psycopg2.connect(
        "postgresql://itc:0000@postgres:5432/ams"
    )
    conn.autocommit = False
    try:
        with conn.cursor() as cur:
            cur.execute("TRUNCATE documents RESTART IDENTITY")
            cur.executemany(
                """
                INSERT INTO documents (file_name, file_path, category, sub_type)
                VALUES (%s, %s, %s, %s)
                """,
                rows,
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    print(f"Seeded {len(rows)} documents:")
    for file_name, file_path, category, sub_type in sorted(rows):
        print(f"  {category:<11} {sub_type:<13} {file_name}")


if __name__ == "__main__":
    main()
