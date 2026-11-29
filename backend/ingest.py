"""Rebuild the Chroma index from the source knowledge base in data/.

Run inside the backend container:

    docker compose exec backend python ingest.py
"""

from pathlib import Path

from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_huggingface import HuggingFaceEmbeddings

DATA_DIR = Path(__file__).resolve().parent / "data"
CHUNK_TARGET = 1000
CHUNK_MAX = 1400


def chunk_file(path: Path) -> list[str]:
    """Split a source file on blank lines, merging small paragraphs up to CHUNK_TARGET."""
    paragraphs = [p.strip() for p in path.read_text().split("\n\n") if p.strip()]

    chunks: list[str] = []
    current = ""
    for para in paragraphs:
        candidate = f"{current}\n\n{para}" if current else para
        if current and (len(candidate) > CHUNK_TARGET or len(para) > CHUNK_MAX):
            chunks.append(current)
            current = para
        else:
            current = candidate
    if current:
        chunks.append(current)

    # Any single paragraph still oversized gets split on line boundaries.
    out: list[str] = []
    for chunk in chunks:
        if len(chunk) <= CHUNK_MAX:
            out.append(chunk)
            continue
        buf = ""
        for line in chunk.split("\n"):
            if buf and len(buf) + len(line) + 1 > CHUNK_MAX:
                out.append(buf)
                buf = line
            else:
                buf = f"{buf}\n{line}" if buf else line
        if buf:
            out.append(buf)
    return out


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
                    metadata={"source": path.name, "chunk": i},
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
