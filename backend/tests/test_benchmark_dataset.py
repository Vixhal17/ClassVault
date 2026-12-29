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


def _load_score_required_groups():
    import sys
    backend_dir = os.path.dirname(os.path.dirname(__file__))
    if backend_dir not in sys.path:
        sys.path.insert(0, backend_dir)
    from eval.compare_models import score_required_groups
    return score_required_groups


def test_required_groups_alternative_pages_score_once():
    """Any page inside a single group satisfies it; nDCG credits the group only once."""
    import math
    from types import SimpleNamespace
    score_required_groups = _load_score_required_groups()

    retrieved = [
        SimpleNamespace(file_name="doc.pdf", page=25),
        SimpleNamespace(file_name="doc.pdf", page=29),
        SimpleNamespace(file_name="doc.pdf", page=99),
    ]
    res = score_required_groups(retrieved, "doc.pdf", [[25, 29]], k=5)
    assert res["hit_any_top1"] is True
    assert res["hit_any_topk"] is True
    assert res["hit_all_topk"] is True
    assert res["match_rank"] == 1
    assert res["rr"] == 1.0
    assert math.isclose(res["ndcg"], 1.0, rel_tol=1e-6)


def test_required_groups_multi_group_needs_every_group():
    """When groups = [[25, 29], [32]], finding only 25 satisfies 1 of 2 groups."""
    import math
    from types import SimpleNamespace
    score_required_groups = _load_score_required_groups()

    # Case 1: Only group 1 satisfied (p25 and p29 both from group 1!)
    retrieved_partial = [
        SimpleNamespace(file_name="doc.pdf", page=25),
        SimpleNamespace(file_name="doc.pdf", page=29),
        SimpleNamespace(file_name="doc.pdf", page=10),
    ]
    r1 = score_required_groups(retrieved_partial, "doc.pdf", [[25, 29], [32]], k=5)
    assert r1["hit_any_topk"] is True
    assert r1["hit_all_topk"] is False
    assert r1["satisfied_groups"] == 1
    assert r1["total_groups"] == 2
    expected_idcg = 1.0 + (1.0 / math.log2(3))
    assert math.isclose(r1["ndcg"], 1.0 / expected_idcg, rel_tol=1e-6)

    # Case 2: Both groups satisfied (p29 satisfies [25,29] at rank 1, p32 satisfies [32] at rank 2)
    retrieved_full = [
        SimpleNamespace(file_name="doc.pdf", page=29),
        SimpleNamespace(file_name="doc.pdf", page=32),
    ]
    r2 = score_required_groups(retrieved_full, "doc.pdf", [[25, 29], [32]], k=5)
    assert r2["hit_any_top1"] is True
    assert r2["hit_all_topk"] is True
    assert r2["satisfied_groups"] == 2
    assert math.isclose(r2["ndcg"], 1.0, rel_tol=1e-6)


def test_required_groups_cross_document_dict_entries():
    """Supports {'file': ..., 'page': ...} entries from a second document (e.g. nptel_004 / nptel_008)."""
    import math
    from types import SimpleNamespace
    score_required_groups = _load_score_required_groups()

    groups = [[13, 15, {"file": "os_lec2_syscalls_p2.pdf", "page": 3}]]
    retrieved = [
        SimpleNamespace(file_name="other.pdf", page=13),
        SimpleNamespace(file_name="os_lec2_syscalls_p2.pdf", page=3),
    ]
    res = score_required_groups(retrieved, "os_lec1_syscalls_p1.pdf", groups, k=5)
    assert res["hit_any_top1"] is False
    assert res["hit_any_topk"] is True
    assert res["hit_all_topk"] is True
    assert res["match_rank"] == 2
    assert res["rr"] == 0.5
    assert math.isclose(res["ndcg"], 1.0 / math.log2(3), rel_tol=1e-6)


def test_deterministic_hybrid_tiebreak():
    """Exact RRF score ties are broken deterministically by (file_name, page, chunk_id)."""
    import sys
    from types import SimpleNamespace
    backend_dir = os.path.dirname(os.path.dirname(__file__))
    if backend_dir not in sys.path:
        sys.path.insert(0, backend_dir)
    from eval.compare_models import deterministic_rerank_tiebreak

    a = SimpleNamespace(file_name="b.pdf", page=1, chunk_id="c2", score=0.5)
    b = SimpleNamespace(file_name="a.pdf", page=5, chunk_id="c9", score=0.5)
    c = SimpleNamespace(file_name="a.pdf", page=2, chunk_id="c3", score=0.5)
    d = SimpleNamespace(file_name="a.pdf", page=2, chunk_id="c1", score=0.5)

    out1 = deterministic_rerank_tiebreak([a, b, c, d], k=5)
    out2 = deterministic_rerank_tiebreak([d, a, b, c], k=5)
    assert [x.chunk_id for x in out1] == ["c1", "c3", "c9", "c2"]
    assert [x.chunk_id for x in out1] == [x.chunk_id for x in out2]
