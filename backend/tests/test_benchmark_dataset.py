import json
import os
import pytest
import pymupdf
from app.services.vector_store import FakeVectorStore, DocumentChunk

EVAL_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "eval")
DATASET_PATH = os.path.join(EVAL_DIR, "benchmark_dataset.jsonl")
CORPUS_DIR = os.path.join(EVAL_DIR, "corpus")

REQUIRED_TYPES = {
    "factual",
    "paraphrase",
    "multi-page",
    "table",
    "near-miss-unanswerable",
    "adversarial",
}

EXPECTED_CORPUS_FILES = {
    "virtual_memory_paging.pdf",
    "crispr_gene_editing.pdf",
    "monetary_policy_central_banking.pdf",
    "quantum_mechanics_foundations.pdf",
    "ocean_circulation_climate.pdf",
}


def test_dataset_exists_and_count():
    assert os.path.exists(DATASET_PATH), f"Benchmark dataset missing at {DATASET_PATH}"
    count = 0
    with open(DATASET_PATH, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                count += 1
    assert count >= 100, f"Expected 100+ questions in dataset, got {count}"


def test_dataset_schema_and_types():
    seen_ids = set()
    found_types = set()
    found_authors = set()

    with open(DATASET_PATH, "r", encoding="utf-8") as f:
        for line_num, line in enumerate(f, start=1):
            if not line.strip():
                continue
            item = json.loads(line)

            # Check required keys
            for key in ["id", "question", "type", "expected_file", "expected_pages", "author"]:
                assert key in item, f"Line {line_num} missing key: '{key}'"

            # Check unique ID
            qid = item["id"]
            assert qid not in seen_ids, f"Duplicate question ID '{qid}' at line {line_num}"
            seen_ids.add(qid)

            # Check question and author
            assert item["question"].strip(), f"Empty question at line {line_num}"
            assert item["author"].strip(), f"Empty author at line {line_num}"
            found_authors.add(item["author"])

            # Check type
            q_type = item["type"]
            assert q_type in REQUIRED_TYPES, f"Invalid type '{q_type}' at line {line_num}"
            found_types.add(q_type)

            # Check expected_file and expected_pages
            if q_type in ["near-miss-unanswerable", "adversarial"]:
                assert item["expected_file"] is None, (
                    f"Unanswerable question {qid} should have expected_file=None, got {item['expected_file']}"
                )
                assert item["expected_pages"] == [], (
                    f"Unanswerable question {qid} should have expected_pages=[], got {item['expected_pages']}"
                )
            else:
                assert item["expected_file"] in EXPECTED_CORPUS_FILES, (
                    f"Invalid expected_file '{item['expected_file']}' at line {line_num}"
                )
                assert isinstance(item["expected_pages"], list) and len(item["expected_pages"]) > 0, (
                    f"Answerable question {qid} missing non-empty expected_pages"
                )
                for p in item["expected_pages"]:
                    assert isinstance(p, int) and p >= 1, f"Invalid page number {p} in question {qid}"

    # Verify all 6 required types exist
    assert found_types == REQUIRED_TYPES, f"Missing types: {REQUIRED_TYPES - found_types}"
    # Verify author field has multiple distinct authors
    assert len(found_authors) >= 3, f"Expected multiple distinct authors, got {found_authors}"


def test_corpus_files_exist_and_multipage():
    assert os.path.exists(CORPUS_DIR), f"Corpus directory missing at {CORPUS_DIR}"
    for filename in EXPECTED_CORPUS_FILES:
        filepath = os.path.join(CORPUS_DIR, filename)
        assert os.path.exists(filepath), f"Missing corpus file: {filepath}"

        doc = pymupdf.open(filepath)
        page_count = doc.page_count
        doc.close()
        assert page_count >= 3, f"Corpus file {filename} has {page_count} pages; expected at least 3 pages"


@pytest.mark.asyncio
async def test_vector_store_search_modes():
    """Verify BaseVectorStore and FakeVectorStore accept and handle search mode parameter."""
    vstore = FakeVectorStore()
    chunk1 = DocumentChunk(
        chunk_index=0,
        text="The Translation Lookaside Buffer accelerates virtual memory translation.",
        page=1,
        file_id="f1",
        file_name="virtual_memory_paging.pdf",
        unit_id="u1",
        course_id="c1",
    )
    chunk2 = DocumentChunk(
        chunk_index=1,
        text="SpCas9 endonuclease creates blunt double-strand breaks.",
        page=2,
        file_id="f2",
        file_name="crispr_gene_editing.pdf",
        unit_id="u2",
        course_id="c1",
    )
    await vstore.upsert_chunks(
        course_id="c1",
        unit_id="u1",
        file_id="f1",
        file_name="virtual_memory_paging.pdf",
        chunks=[chunk1],
    )
    await vstore.upsert_chunks(
        course_id="c1",
        unit_id="u2",
        file_id="f2",
        file_name="crispr_gene_editing.pdf",
        chunks=[chunk2],
    )

    # Test all three search modes
    for mode in ["dense", "bm25", "hybrid"]:
        results = await vstore.search(
            course_id="c1",
            query="Translation Lookaside Buffer",
            top_k=2,
            mode=mode,
        )
        assert len(results) > 0
        assert results[0].file_name == "virtual_memory_paging.pdf"
        assert results[0].page == 1
