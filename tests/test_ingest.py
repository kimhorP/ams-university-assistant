"""Chunking tests: a section heading must never be split from its content."""

from pathlib import Path

from ingest import chunk_file


def test_every_curriculum_chunk_names_its_semester(tmp_path):
    path = tmp_path / "curriculum.txt"
    path.write_text(
        "Year 3, Semester 1:\n\n    Course A\n    Course B\n\n"
        "Year 5, Semester 1:\n\n    Project Management\n    French\n\n"
        "Year 5, Semester 2:\n\n    Final Year Internship\n"
    )

    chunks = chunk_file(path)

    for chunk in chunks:
        assert chunk.startswith("Year "), chunk
    joined = "\n\n".join(chunks)
    assert "Year 5, Semester 1:" in joined
    assert "Project Management" in joined


def test_large_section_repeats_heading_across_chunks(tmp_path):
    path = tmp_path / "big.txt"
    body = "\n".join(f"    Course number {i} with a long descriptive title" for i in range(80))
    path.write_text(f"Year 4, Semester 2:\n\n{body}\n")

    chunks = chunk_file(path)

    assert len(chunks) > 1
    assert all(chunk.startswith("Year 4, Semester 2:") for chunk in chunks)


def test_document_without_headings_is_unchanged(tmp_path):
    path = tmp_path / "regulation.txt"
    text = "Article 65: Promotion\n\nA student shall be promoted.\n\nArticle 66: Re-examination\n\nRules follow.\n"
    path.write_text(text)

    chunks = chunk_file(path)

    assert any("Promotion" in chunk for chunk in chunks)
    assert any("Re-examination" in chunk for chunk in chunks)
