"""Rebuild the Chroma index from the source knowledge base in data/.

Run inside the backend container:

    docker compose exec backend python ingest.py
"""

import re
from pathlib import Path

from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_huggingface import HuggingFaceEmbeddings

DATA_DIR = Path(__file__).resolve().parent / "data"
CHUNK_TARGET = 1000
CHUNK_MAX = 1400
CHUNK_MIN = 300

DOC_TITLES = {
    "ams_curriculum.txt": "AMS (Applied Mathematics and Statistics) curriculum",
    "regulation.txt": "ITC student regulations",
    "itc_article.txt": "ITC overview",
}


def _is_heading(paragraph: str) -> bool:
    """Short lines like "Year 5, Semester 1:" or "Article 65: Promotion" label what follows."""
    return len(paragraph) <= 80 and paragraph.endswith(":") and "\n" not in paragraph


def chunk_file(path: Path) -> list[str]:
    """Split a source file on blank lines, merging small paragraphs up to CHUNK_TARGET.

    Headings such as "Year 5, Semester 1:" stay with their content, and any
    chunk produced by a later split inherits its section heading, so retrieval
    never returns a course list without knowing which year it belongs to.
    """
    paragraphs = [p.strip() for p in path.read_text().split("\n\n") if p.strip()]

    raw: list[str] = []
    current = ""
    for para in paragraphs:
        if _is_heading(para) and current:
            raw.append(current)
            current = ""
        candidate = f"{current}\n\n{para}" if current else para
        if current and (len(candidate) > CHUNK_TARGET or len(para) > CHUNK_MAX):
            if _is_heading(current):
                current = candidate  # never leave a heading on its own
            else:
                raw.append(current)
                current = para
        else:
            current = candidate
    if current:
        raw.append(current)

    # Any paragraph still oversized gets split on line boundaries.
    chunks: list[str] = []
    for chunk in raw:
        if len(chunk) <= CHUNK_MAX:
            chunks.append(chunk)
            continue
        buf = ""
        for line in chunk.split("\n"):
            if buf and len(buf) + len(line) + 1 > CHUNK_MAX:
                chunks.append(buf)
                buf = line
            else:
                buf = f"{buf}\n{line}" if buf else line
        if buf:
            chunks.append(buf)

    # Tiny chunks match almost any query in cosine search, so merge them.
    merged: list[str] = []
    for chunk in chunks:
        if (
            merged
            and len(chunk) < CHUNK_MIN
            and len(merged[-1]) + len(chunk) + 2 <= CHUNK_TARGET
        ):
            merged[-1] = f"{merged[-1]}\n\n{chunk}"
        else:
            merged.append(chunk)
    chunks = merged

    # Prefix each chunk with its section heading when it does not already have it.
    labelled: list[str] = []
    active = ""
    for chunk in chunks:
        first = chunk.split("\n", 1)[0].strip()
        if _is_heading(first):
            active = first
        elif active and not chunk.startswith(active):
            chunk = f"{active}\n\n{chunk}"
        labelled.append(chunk)
    return labelled


def year_flags(text: str) -> dict[str, bool]:
    """Boolean metadata so retrieval can filter by the year named in a question."""
    years = {int(y) for y in re.findall(r"Year\s*(\d)", text)}
    return {f"year_{n}": n in years for n in range(1, 8)}


def main() -> None:
    embeddings = HuggingFaceEmbeddings(
        model_name="sentence-transformers/all-MiniLM-L6-v2"
    )
    store = Chroma(
        collection_name="documents",
        persist_directory="/app/storage/chroma",
        embedding_function=embeddings,
    )

    store.delete_collection()
    store = Chroma(
        collection_name="documents",
        persist_directory="/app/storage/chroma",
        embedding_function=embeddings,
    )

    documents: list[Document] = []
    for path in sorted(DATA_DIR.glob("*.txt")):
        for i, text in enumerate(chunk_file(path)):
            documents.append(
                Document(
                    page_content=text,
                    metadata={
                        "source": path.name,
                        "chunk": i,
                        "title": DOC_TITLES.get(path.name, path.stem),
                        **year_flags(text),
                    },
                )
            )

    if not documents:
        raise SystemExit(f"No source text found in {DATA_DIR}")

    store.add_documents(documents)
    print(f"Indexed {len(documents)} chunks into collection 'documents':")
    for doc in documents:
        print(f"  {doc.metadata['source']}#{doc.metadata['chunk']} ({len(doc.page_content)} chars)")


if __name__ == "__main__":
    main()
