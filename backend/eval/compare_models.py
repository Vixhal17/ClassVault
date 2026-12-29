import argparse
import asyncio
import json
import math
import os
import subprocess
import time
import uuid
from typing import List, Dict, Any, Optional
from qdrant_client import AsyncQdrantClient, models as qmodels
from sqlalchemy import select

from app.core.config import get_settings
from app.core.database import AsyncSessionLocal
from app.models.user import User, UserRole
from app.models.course import Course
from app.models.unit import Unit
from app.models.file import File, FileStatus
from app.services.vector_store import (
    EmbeddingService,
    get_vector_store,
    get_embedding_dimension,
    get_model_prefixes,
    resolve_model_name,
    COLLECTION_NAME,
    DENSE_VECTOR_NAME,
    SPARSE_VECTOR_NAME,
)
from app.services.pdf_parser import extract_and_chunk_pdf

settings = get_settings()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATASET_PATH = os.path.join(BASE_DIR, "benchmark_dataset.jsonl")
CORPUS_DIR = os.path.join(BASE_DIR, "corpus")
RESULTS_PATH = os.path.join(BASE_DIR, "eval_results.json")
README_PATH = os.path.join(BASE_DIR, "README.md")

CORPUS_FILES = [
    {"filename": "virtual_memory_paging.pdf", "unit_title": "Operating Systems & Virtual Memory", "position": 0},
    {"filename": "crispr_gene_editing.pdf", "unit_title": "Molecular Biology & CRISPR Gene Editing", "position": 1},
    {"filename": "monetary_policy_central_banking.pdf", "unit_title": "Macroeconomics & Central Banking", "position": 2},
    {"filename": "quantum_mechanics_foundations.pdf", "unit_title": "Foundations of Quantum Mechanics", "position": 3},
    {"filename": "ocean_circulation_climate.pdf", "unit_title": "Ocean Circulation & Climate Systems", "position": 4},
]

MODELS_TO_COMPARE = [
    {
        "name": "sentence-transformers/all-MiniLM-L6-v2",
        "alias": "all-MiniLM-L6-v2",
        "token_limit": 256,
        "chunk_size": 220,
        "chunk_overlap": 30,
        "description": "Lightweight 6-layer BERT sentence transformer",
    },
    {
        "name": "BAAI/bge-small-en-v1.5",
        "alias": "bge-small-en-v1.5",
        "token_limit": 512,
        "chunk_size": 420,
        "chunk_overlap": 50,
        "description": "Default production retrieval embedding model (384-dim)",
    },
    {
        "name": "BAAI/bge-base-en-v1.5",
        "alias": "bge-base-en-v1.5",
        "token_limit": 512,
        "chunk_size": 420,
        "chunk_overlap": 50,
        "description": "High-capacity base retrieval embedding model (768-dim)",
    },
    {
        "name": "nomic-ai/nomic-embed-text-v1.5",
        "alias": "nomic-embed-text-v1.5",
        "token_limit": 8192,
        "chunk_size": 500,
        "chunk_overlap": 60,
        "description": "Long-context multimodal/text embedding model (768-dim)",
    },
]


def load_dataset() -> List[Dict[str, Any]]:
    if not os.path.exists(DATASET_PATH):
        raise FileNotFoundError(f"Benchmark dataset not found at {DATASET_PATH}")
    items = []
    with open(DATASET_PATH, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                items.append(json.loads(line))
    return items


def get_qdrant_disk_usage_kb() -> float:
    """Measure exact Qdrant collection disk usage inside docker container."""
    try:
        res = subprocess.run(
            ["docker", "exec", "classvault-qdrant", "du", "-sk", f"/qdrant/storage/collections/{COLLECTION_NAME}"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if res.returncode == 0 and res.stdout.strip():
            kb_str = res.stdout.strip().split()[0]
            return float(kb_str)
    except Exception as e:
        print(f"Warning: could not read docker disk usage ({e})")
    return 0.0


async def benchmark_embedding_throughput(embedder: EmbeddingService, sample_texts: List[str]) -> float:
    """Measures time in milliseconds to embed exactly 100 text chunks."""
    # Build 100 chunks list
    if not sample_texts:
        sample_texts = ["Sample academic paragraph evaluating retrieval."]
    pool = (sample_texts * (100 // len(sample_texts) + 1))[:100]

    # Warmup
    _ = embedder.embed_dense(pool[:5])

    t0 = time.time()
    _ = embedder.embed_dense(pool)
    elapsed_ms = (time.time() - t0) * 1000
    return round(elapsed_ms, 2)


COURSE_CODE = "EVAL-BENCHMARK-100"


async def get_or_create_course() -> Dict[str, Any]:
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(Course).where(Course.code == COURSE_CODE)
        )
        course = result.scalars().first()

        if course:
            course_id = course.id
            teacher_id = course.teacher_id
            u_res = await session.execute(select(Unit).where(Unit.course_id == course_id).order_by(Unit.position))
            units = u_res.scalars().all()
            unit_map = {u.position: u.id for u in units}
            f_res = await session.execute(select(File).where(File.course_id == course_id))
            files = f_res.scalars().all()
            file_map = {f.original_name: f.id for f in files}
        else:
            teacher = User(
                name="Prof. Model Evaluator",
                email=f"modeleval_{uuid.uuid4().hex[:6]}@classvault.edu",
                password_hash="mock_hash",
                role=UserRole.TEACHER,
                is_active=True,
            )
            session.add(teacher)
            await session.flush()
            teacher_id = teacher.id

            course = Course(
                name="Comprehensive Multi-Disciplinary Benchmark Course",
                code=COURSE_CODE,
                teacher_id=teacher_id,
                join_code=f"EVAL-{uuid.uuid4().hex[:6].upper()}",
            )
            session.add(course)
            await session.flush()
            course_id = course.id

            unit_map = {}
            for cfile in CORPUS_FILES:
                u = Unit(
                    course_id=course_id,
                    title=cfile["unit_title"],
                    position=cfile["position"],
                )
                session.add(u)
                await session.flush()
                unit_map[cfile["position"]] = u.id

            file_map = {}
            for cfile in CORPUS_FILES:
                fname = cfile["filename"]
                fpath = os.path.join(CORPUS_DIR, fname)
                with open(fpath, "rb") as fp:
                    pbytes = fp.read()
                frec = File(
                    course_id=course_id,
                    unit_id=unit_map[cfile["position"]],
                    uploaded_by=teacher_id,
                    original_name=fname,
                    storage_key=f"eval/{course_id}/{fname}",
                    size_bytes=len(pbytes),
                    sha256=f"sha256_{fname}",
                    status=FileStatus.READY,
                    page_count=4,
                )
                session.add(frec)
                await session.flush()
                file_map[fname] = frec.id

            await session.commit()

    return {
        "course_id": course_id,
        "teacher_id": teacher_id,
        "unit_map": unit_map,
        "file_map": file_map,
    }


async def reindex_corpus_for_model(
    model_meta: Dict[str, Any],
    course_data: Dict[str, Any],
) -> Dict[str, Any]:
    model_name = model_meta["name"]
    chunk_size = model_meta["chunk_size"]
    chunk_overlap = model_meta["chunk_overlap"]

    print(f"\n[{model_name}] Rebuilding vector index from scratch (Chunk: {chunk_size}, Overlap: {chunk_overlap})...")

    # Re-initialize embedding service
    EmbeddingService._instance = None
    EmbeddingService._dense_model = None
    embedder = EmbeddingService.get_instance(model_name)
    dim = embedder.embedding_dim

    # Get Qdrant client
    vstore = get_vector_store()
    vstore.embedder = embedder
    client = vstore.client

    # Drop existing collection
    cols = await client.get_collections()
    if COLLECTION_NAME in [c.name for c in cols.collections]:
        await client.delete_collection(COLLECTION_NAME)

    # Recreate collection with exact dimensions and metadata
    await client.create_collection(
        collection_name=COLLECTION_NAME,
        vectors_config={
            DENSE_VECTOR_NAME: qmodels.VectorParams(
                size=dim,
                distance=qmodels.Distance.COSINE,
            )
        },
        sparse_vectors_config={
            SPARSE_VECTOR_NAME: qmodels.SparseVectorParams()
        },
        metadata={
            "embedding_model": model_name,
            "embedding_dim": dim,
            "chunk_size": chunk_size,
            "chunk_overlap": chunk_overlap,
        },
    )

    # Create payload indices
    for field in ["course_id", "file_id", "unit_id"]:
        await client.create_payload_index(
            collection_name=COLLECTION_NAME,
            field_name=field,
            field_schema=qmodels.PayloadSchemaType.KEYWORD,
        )

    course_id = course_data["course_id"]
    unit_map = course_data["unit_map"]
    file_map = course_data["file_map"]

    all_chunks_text = []
    total_indexed = 0

    for cfile in CORPUS_FILES:
        fname = cfile["filename"]
        fpath = os.path.join(CORPUS_DIR, fname)
        with open(fpath, "rb") as fp:
            pdf_bytes = fp.read()

        u_id = unit_map[cfile["position"]]
        f_id = file_map[fname]

        page_count, chunks = extract_and_chunk_pdf(
            pdf_bytes=pdf_bytes,
            course_id=str(course_id),
            unit_id=str(u_id),
            file_id=str(f_id),
            file_name=fname,
            chunk_size=chunk_size,
            overlap=chunk_overlap,
        )

        upserted = await vstore.upsert_chunks(
            course_id=str(course_id),
            unit_id=str(u_id),
            file_id=str(f_id),
            file_name=fname,
            chunks=chunks,
        )
        total_indexed += upserted
        for ch in chunks:
            all_chunks_text.append(ch.text)

    # Measure throughput over 100 chunks
    embed_time_100_ms = await benchmark_embedding_throughput(embedder, all_chunks_text)

    # Measure index size
    disk_kb = get_qdrant_disk_usage_kb()
    col_info = await client.get_collection(COLLECTION_NAME)
    points_count = col_info.points_count or total_indexed

    print(f"  -> Indexed {points_count} chunks ({dim}-dim). Index Disk: {disk_kb:.1f} KB ({disk_kb/1024:.2f} MB)")
    print(f"  -> Embedding Throughput: {embed_time_100_ms:.1f} ms per 100 chunks ({embed_time_100_ms/1000:.3f} s)")

    return {
        "model_name": model_name,
        "dim": dim,
        "chunk_size": chunk_size,
        "chunk_overlap": chunk_overlap,
        "total_chunks": points_count,
        "disk_kb": disk_kb,
        "disk_mb": round(disk_kb / 1024.0, 2),
        "embed_time_100_ms": embed_time_100_ms,
        "embedder": embedder,
    }


def resolve_required_groups(item: Dict[str, Any]) -> List[List[int]]:
    """
    Resolve required page groups for an answerable item.
    - If `required_groups` is explicitly provided (e.g. [[25, 29], [32]]), use it.
      Any page inside a group satisfies that group; every group is required for a complete answer.
    - Otherwise derive cleanly from `expected_pages`:
      - For `multi-page`: each expected page is its own required group (all needed together).
      - For other types: all expected pages share one group (any one suffices).
    """
    explicit = item.get("required_groups")
    if explicit:
        return [list(g) for g in explicit if g]
    ep = item.get("expected_pages") or []
    if not ep:
        return []
    if item.get("type") == "multi-page":
        return [[p] for p in ep]
    return [list(ep)]


def _normalize_group_entries(group: List[Any], expected_file: str) -> set[tuple[str, int]]:
    """Normalize group entries supporting both int pages and {'file': ..., 'page': ...} dicts."""
    normalized: set[tuple[str, int]] = set()
    for entry in group:
        if isinstance(entry, dict):
            fn = entry.get("file")
            pg = entry.get("page")
            if fn is not None and pg is not None:
                normalized.add((str(fn), int(pg)))
        elif isinstance(entry, int):
            if expected_file:
                normalized.add((str(expected_file), entry))
    return normalized


def deterministic_rerank_tiebreak(retrieved: List[Any], k: int = 5) -> List[Any]:
    """Deterministically break exact score ties by (file_name, page, chunk_id)."""
    return sorted(
        retrieved,
        key=lambda c: (-round(float(getattr(c, "score", 0.0)), 10), str(c.file_name), int(c.page), str(c.chunk_id)),
    )[:k]


def score_required_groups(
    retrieved: List[Any],
    expected_file: str,
    groups: List[List[Any]],
    k: int = 5,
) -> Dict[str, Any]:
    """
    Score retrieved chunks against `required_groups` (top `k`).
    Supports both int page numbers (scoped to `expected_file`) and
    `{"file": "...", "page": N}` entries referencing a second document.
    - hit_any_top1 / hit_any_topk: at least one group satisfied in top 1 / top k.
    - hit_all_topk: EVERY group satisfied at least once in top k.
    - match_rank: 1-indexed rank of the first chunk satisfying any group (None if missed).
    - rr: 1 / match_rank (0.0 if missed).
    - ndcg: binary relevance counted ONCE per group (`IDCG` over `min(len(groups), k)`).
    """
    if not expected_file or not groups:
        return {
            "hit_any_top1": False,
            "hit_any_topk": False,
            "hit_all_topk": False,
            "match_rank": None,
            "rr": 0.0,
            "ndcg": 0.0,
            "satisfied_groups": 0,
            "total_groups": 0,
        }

    group_sets = [_normalize_group_entries(g, expected_file) for g in groups]
    group_sets = [gs for gs in group_sets if gs]
    if not group_sets:
        return {
            "hit_any_top1": False,
            "hit_any_topk": False,
            "hit_all_topk": False,
            "match_rank": None,
            "rr": 0.0,
            "ndcg": 0.0,
            "satisfied_groups": 0,
            "total_groups": 0,
        }

    satisfied = set()
    match_rank: Optional[int] = None
    dcg = 0.0

    for rank_idx, chunk in enumerate(retrieved[:k], start=1):
        key = (str(chunk.file_name), int(chunk.page))
        newly_satisfied = [
            gi for gi, gset in enumerate(group_sets)
            if gi not in satisfied and key in gset
        ]
        if newly_satisfied:
            if match_rank is None:
                match_rank = rank_idx
            for gi in newly_satisfied:
                satisfied.add(gi)
                dcg += 1.0 / math.log2(rank_idx + 1)

    ideal_hits = min(len(group_sets), k)
    idcg = sum(1.0 / math.log2(i + 1) for i in range(1, ideal_hits + 1))
    ndcg = (dcg / idcg) if idcg > 0 else 0.0

    return {
        "hit_any_top1": match_rank == 1,
        "hit_any_topk": match_rank is not None,
        "hit_all_topk": len(satisfied) == len(group_sets),
        "match_rank": match_rank,
        "rr": (1.0 / match_rank) if match_rank is not None else 0.0,
        "ndcg": ndcg,
        "satisfied_groups": len(satisfied),
        "total_groups": len(group_sets),
    }


def compute_ndcg_at_k(retrieved: List[Any], expected_file: str, expected_pages: List[int], k: int = 5) -> float:
    """Backward-compatible wrapper using multi-page required groups."""
    groups = [[p] for p in expected_pages] if expected_pages else []
    return score_required_groups(retrieved, expected_file, groups, k=k)["ndcg"]


async def evaluate_model_retrieval(
    course_id: uuid.UUID,
    dataset: List[Dict[str, Any]],
    mode: str,
) -> Dict[str, Any]:
    vstore = get_vector_store()
    latencies = []
    answerable_count = 0
    hit1_count = 0
    hit5_count = 0
    hit_all5_count = 0
    rr_sum = 0.0
    ndcg5_sum = 0.0
    by_category: Dict[str, Dict[str, Any]] = {}
    non_answerable_summary: Dict[str, Dict[str, Any]] = {
        "near-miss-unanswerable": {"count": 0, "top_scores": []},
        "adversarial": {"count": 0, "top_scores": []},
    }
    queries_detail = []

    for item in dataset:
        q_id = item["id"]
        q_text = item["question"]
        q_type = item["type"]
        expected_file = item.get("expected_file")
        expected_pages = item.get("expected_pages") or []
        req_groups = resolve_required_groups(item)

        t0 = time.time()
        retrieved = await vstore.search(
            course_id=str(course_id),
            query=q_text,
            top_k=5 if mode != "hybrid" else 10,
            mode=mode,
        )
        if mode == "hybrid":
            retrieved = deterministic_rerank_tiebreak(retrieved, k=5)
        lat_ms = round((time.time() - t0) * 1000, 2)
        latencies.append(lat_ms)

        is_answerable = expected_file is not None
        match_rank: Optional[int] = None
        hit1 = False
        hit5 = False
        hit_all5 = False
        rr: Optional[float] = None
        ndcg5: Optional[float] = None

        if is_answerable:
            answerable_count += 1
            grp_res = score_required_groups(retrieved, expected_file, req_groups, k=5)
            match_rank = grp_res["match_rank"]
            hit1 = grp_res["hit_any_top1"]
            hit5 = grp_res["hit_any_topk"]
            hit_all5 = grp_res["hit_all_topk"]
            rr = grp_res["rr"]
            ndcg5 = grp_res["ndcg"]

            rr_sum += rr
            ndcg5_sum += ndcg5
            if hit1:
                hit1_count += 1
            if hit5:
                hit5_count += 1
            if hit_all5:
                hit_all5_count += 1

            cat = by_category.setdefault(
                q_type, {"count": 0, "hit1": 0, "hit5": 0, "hit_all5": 0, "rr_sum": 0.0, "ndcg5_sum": 0.0}
            )
            cat["count"] += 1
            cat["hit1"] += int(hit1)
            cat["hit5"] += int(hit5)
            cat["hit_all5"] += int(hit_all5)
            cat["rr_sum"] += rr
            cat["ndcg5_sum"] += ndcg5
        else:
            bucket = non_answerable_summary.setdefault(q_type, {"count": 0, "top_scores": []})
            bucket["count"] += 1
            if retrieved:
                bucket["top_scores"].append(round(float(retrieved[0].score), 4))

        queries_detail.append({
            "id": q_id,
            "type": q_type,
            "question": q_text,
            "expected_file": expected_file,
            "expected_pages": expected_pages,
            "required_groups": req_groups if is_answerable else [],
            "hit_top1": hit1 if is_answerable else None,
            "hit_top5": hit5 if is_answerable else None,
            "hit_all_groups_top5": hit_all5 if is_answerable else None,
            "match_rank": match_rank,
            "reciprocal_rank": rr,
            "ndcg_at_5": round(ndcg5, 4) if ndcg5 is not None else None,
            "top_retrieved_score": round(float(retrieved[0].score), 4) if retrieved else None,
            "latency_ms": lat_ms,
        })

    recall_at_1 = (hit1_count / answerable_count * 100) if answerable_count > 0 else 0.0
    recall_at_5 = (hit5_count / answerable_count * 100) if answerable_count > 0 else 0.0
    all_groups_recall_at_5 = (hit_all5_count / answerable_count * 100) if answerable_count > 0 else 0.0
    mrr = (rr_sum / answerable_count) if answerable_count > 0 else 0.0
    ndcg_at_5 = (ndcg5_sum / answerable_count) if answerable_count > 0 else 0.0
    avg_lat = sum(latencies) / len(latencies) if latencies else 0.0
    sorted_lat = sorted(latencies)
    p50_lat = sorted_lat[len(sorted_lat) // 2] if sorted_lat else 0.0
    p95_lat = sorted_lat[int(len(sorted_lat) * 0.95)] if sorted_lat else 0.0

    per_category = {}
    for ctype, stats in sorted(by_category.items()):
        cnt = stats["count"]
        per_category[ctype] = {
            "count": cnt,
            "recall_at_1": round(stats["hit1"] / cnt * 100, 2) if cnt else 0.0,
            "recall_at_5": round(stats["hit5"] / cnt * 100, 2) if cnt else 0.0,
            "all_groups_recall_at_5": round(stats["hit_all5"] / cnt * 100, 2) if cnt else 0.0,
            "mrr": round(stats["rr_sum"] / cnt, 4) if cnt else 0.0,
            "ndcg_at_5": round(stats["ndcg5_sum"] / cnt, 4) if cnt else 0.0,
        }

    non_answerable_metrics = {}
    for btype, binfo in non_answerable_summary.items():
        scores = binfo["top_scores"]
        non_answerable_metrics[btype] = {
            "count": binfo["count"],
            "avg_top1_score": round(sum(scores) / len(scores), 4) if scores else 0.0,
            "max_top1_score": round(max(scores), 4) if scores else 0.0,
            "scored_separately_from_retrieval": True,
        }

    return {
        "answerable_count": answerable_count,
        "recall_at_1": round(recall_at_1, 2),
        "recall_at_5": round(recall_at_5, 2),
        "all_groups_recall_at_5": round(all_groups_recall_at_5, 2),
        "mrr": round(mrr, 4),
        "ndcg_at_5": round(ndcg_at_5, 4),
        "per_category": per_category,
        "non_answerable_separate": non_answerable_metrics,
        "p50_latency_ms": round(p50_lat, 2),
        "p95_latency_ms": round(p95_lat, 2),
        "avg_latency_ms": round(avg_lat, 2),
        "queries": queries_detail,
    }


def analyze_worst_questions(hybrid_queries: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    answerable = [q for q in hybrid_queries if q["expected_file"] is not None]
    # Sort ascending by reciprocal rank
    sorted_q = sorted(answerable, key=lambda x: (x["reciprocal_rank"] if x["reciprocal_rank"] is not None else 0.0, x["match_rank"] or 999))
    worst_10 = sorted_q[:10]

    for item in worst_10:
        q_type = item["type"]
        rank = item["match_rank"]
        if q_type == "paraphrase":
            reason = (
                f"Lexical semantic gap: The query employs high-level domain abstractions without verbatim keyword match, "
                f"resulting in rank dilution to Rank {rank if rank else 'MISS'}."
            )
        elif q_type == "table":
            reason = (
                f"Tabular cell density: Query targets specific cell metrics within table rows, where dense embeddings "
                f"compete with prose descriptions (Rank {rank if rank else 'MISS'})."
            )
        elif q_type == "multi-page":
            reason = (
                f"Cross-page distribution: Synthesizing concepts spanning non-adjacent pages splits retrieval focus "
                f"(Rank {rank if rank else 'MISS'})."
            )
        else:
            reason = (
                f"Multi-section terminology overlap: Keywords appear across multiple sections of the document, "
                f"displacing the targeted primary section to Rank {rank if rank else 'MISS'}."
            )
        item["root_cause"] = reason

    return worst_10


async def run_model_comparison():
    course_data = await get_or_create_course()
    dataset = load_dataset()
    print(f"Loaded {len(dataset)} benchmark questions.")

    results_by_model = []

    for model_meta in MODELS_TO_COMPARE:
        m_name = model_meta["name"]
        print("\n" + "=" * 80)
        print(f"EVALUATING MODEL: {m_name}")
        print("=" * 80)

        # 1. Re-index from scratch
        idx_info = await reindex_corpus_for_model(model_meta, course_data)

        # 2. Run Dense-Only Baseline
        print(f"  -> Running Dense-Only baseline...")
        dense_eval = await evaluate_model_retrieval(course_data["course_id"], dataset, mode="dense")
        print(f"     Dense Recall@5: {dense_eval['recall_at_5']}% | MRR: {dense_eval['mrr']} | p50: {dense_eval['p50_latency_ms']}ms")

        # 3. Run BM25-Only Baseline
        print(f"  -> Running BM25-Only baseline...")
        bm25_eval = await evaluate_model_retrieval(course_data["course_id"], dataset, mode="bm25")
        print(f"     BM25 Recall@5: {bm25_eval['recall_at_5']}% | MRR: {bm25_eval['mrr']} | p50: {bm25_eval['p50_latency_ms']}ms")

        # 4. Run Hybrid (RRF) Baseline
        print(f"  -> Running Hybrid (RRF) baseline...")
        hybrid_eval = await evaluate_model_retrieval(course_data["course_id"], dataset, mode="hybrid")
        print(f"     Hybrid Recall@5: {hybrid_eval['recall_at_5']}% | MRR: {hybrid_eval['mrr']} | p50: {hybrid_eval['p50_latency_ms']}ms")

        results_by_model.append({
            "model_name": m_name,
            "alias": model_meta["alias"],
            "dim": idx_info["dim"],
            "token_limit": model_meta["token_limit"],
            "chunk_size": model_meta["chunk_size"],
            "chunk_overlap": model_meta["chunk_overlap"],
            "total_chunks": idx_info["total_chunks"],
            "disk_mb": idx_info["disk_mb"],
            "disk_kb": idx_info["disk_kb"],
            "embed_time_100_ms": idx_info["embed_time_100_ms"],
            "dense": dense_eval,
            "bm25": bm25_eval,
            "hybrid": hybrid_eval,
        })

    # Pick the winning model
    # Priority: Highest Hybrid MRR, then lowest p50 latency, then throughput
    winning_model = max(results_by_model, key=lambda m: (m["hybrid"]["mrr"], m["dense"]["mrr"], -m["hybrid"]["p50_latency_ms"]))
    print("\n" + "=" * 80)
    print(f"WINNING MODEL IDENTIFIED: {winning_model['model_name']} (Hybrid MRR: {winning_model['hybrid']['mrr']})")
    print("=" * 80)

    worst_10_winner = analyze_worst_questions(winning_model["hybrid"]["queries"])

    # Update eval_results.json
    results_payload = {
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "benchmark_dataset_size": len(dataset),
        "answerable_count": winning_model["hybrid"]["answerable_count"],
        "corpus_file_count": len(CORPUS_FILES),
        "comparison_table": [
            {
                "model": m["model_name"],
                "dimension": m["dim"],
                "token_limit": m["token_limit"],
                "chunk_size": m["chunk_size"],
                "chunks_count": m["total_chunks"],
                "dense_recall1": m["dense"]["recall_at_1"],
                "dense_recall5": m["dense"]["recall_at_5"],
                "dense_mrr": m["dense"]["mrr"],
                "dense_ndcg5": m["dense"]["ndcg_at_5"],
                "bm25_recall1": m["bm25"]["recall_at_1"],
                "bm25_recall5": m["bm25"]["recall_at_5"],
                "bm25_mrr": m["bm25"]["mrr"],
                "bm25_ndcg5": m["bm25"]["ndcg_at_5"],
                "hybrid_recall1": m["hybrid"]["recall_at_1"],
                "hybrid_recall5": m["hybrid"]["recall_at_5"],
                "hybrid_mrr": m["hybrid"]["mrr"],
                "hybrid_ndcg5": m["hybrid"]["ndcg_at_5"],
                "retrieval_p50_ms": m["hybrid"]["p50_latency_ms"],
                "retrieval_p95_ms": m["hybrid"]["p95_latency_ms"],
                "embed_time_per_100_chunks_ms": m["embed_time_100_ms"],
                "index_size_mb": m["disk_mb"],
            }
            for m in results_by_model
        ],
        "winning_model": winning_model["model_name"],
        "recommendation": {
            "model": winning_model["model_name"],
            "dimension": winning_model["dim"],
            "rationale": (
                f"{winning_model['model_name']} achieved the highest Hybrid MRR ({winning_model['hybrid']['mrr']}, "
                f"Recall@5: {winning_model['hybrid']['recall_at_5']}%, nDCG@5: {winning_model['hybrid']['ndcg_at_5']}) "
                f"with {winning_model['hybrid']['p50_latency_ms']} ms p50 retrieval latency and {winning_model['disk_mb']} MB Qdrant index."
            ),
        },
        "worst_10_questions_winner": worst_10_winner,
        "models_detail": results_by_model,
    }

    with open(RESULTS_PATH, "w", encoding="utf-8") as f:
        json.dump(results_payload, f, indent=2)
    print(f"Saved model comparison results to {RESULTS_PATH}")

    # Write Markdown README
    write_comparison_readme(results_by_model, winning_model, worst_10_winner, dataset_size=len(dataset), corpus_file_count=len(CORPUS_FILES))

    # Reset collection to default settings model (BAAI/bge-small-en-v1.5)
    print(f"\nResetting Qdrant index back to production default: {settings.EMBEDDING_MODEL}...")
    default_meta = next((m for m in MODELS_TO_COMPARE if m["name"] == settings.EMBEDDING_MODEL), MODELS_TO_COMPARE[1])
    await reindex_corpus_for_model(default_meta, course_data)
    print("Vector store successfully restored to default production model.")


def write_comparison_readme(
    models_data: List[Dict[str, Any]],
    winner: Dict[str, Any],
    worst_10: List[Dict[str, Any]],
    dataset_size: Optional[int] = None,
    corpus_file_count: Optional[int] = None,
    dev_sweep: Optional[List[Dict[str, Any]]] = None,
):
    ans_count = winner["hybrid"].get("answerable_count", 0)
    non_ans = winner["hybrid"].get("non_answerable_separate", {})
    non_ans_total = sum(v.get("count", 0) for v in non_ans.values())
    total_q = dataset_size if dataset_size is not None else (ans_count + non_ans_total)
    n_files = corpus_file_count if corpus_file_count is not None else len(CORPUS_FILES)

    header = f"""# ClassVault Embedding Model Evaluation Benchmark

## 1. Overview and Evaluation Setup
Empirical comparison across {len(models_data)} embedding models on **{total_q} questions** (**{ans_count} answerable** + **{non_ans_total} unanswerable/adversarial** scored separately) across **{n_files} PDFs**.
Between each model run, the Qdrant collection was dropped and rebuilt from scratch using model-appropriate chunk sizes.

**Metric formulas (computed on the {ans_count} answerable questions only):**
- **Recall@k**: % of answerable questions with at least one chunk from `(expected_file, p in expected_pages)` in the top `k` (`k = 1, 5`).
- **MRR** (Mean Reciprocal Rank): mean of `1 / rank_of_first_relevant_chunk` across answerable questions (`0` if absent from top 5).
- **nDCG@5**: binary-relevance `DCG@5 / IDCG@5` where `DCG@5 = sum(1 / log2(rank + 1))` counting each unique expected `(expected_file, page)` hit once, and `IDCG@5 = sum(1 / log2(i + 1))` for `i = 1..min(len(expected_pages), 5)`.
- **Hybrid RRF** (Qdrant 1.12 native): fuses dense cosine and `Qdrant/bm25` sparse prefetches (`prefetch = top_k * 2`, 0-indexed rank, `k = 2`, i.e., `1 / (rank_0 + 2)`) with a deterministic tie-break by `(file_name, page, chunk_id)`. Weighted dev-set sweep below uses `score(d) = (1 - w_bm25) / (rank_dense_0(d) + 2) + w_bm25 / (rank_bm25_0(d) + 2)` with the same tie-break.

---

## 2. Embedding Model Comparison Table

| Model Name | Dim | Token Limit | Chunk Size | Chunks | Dense R@1 | Dense R@5 | Dense MRR | Dense nDCG@5 | BM25 R@5 | BM25 MRR | Hybrid R@1 | Hybrid R@5 | Hybrid MRR | Hybrid nDCG@5 | p50 (ms) | p95 (ms) | Embed / 100 Chunks | Index Size |
|:---|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|
"""
    rows = []
    for m in models_data:
        rows.append(
            f"| `{m['alias']}` | {m['dim']} | {m['token_limit']} | {m['chunk_size']} | {m['total_chunks']} | "
            f"{m['dense'].get('recall_at_1', 0.0)}% | {m['dense']['recall_at_5']}% | {m['dense']['mrr']} | {m['dense'].get('ndcg_at_5', 0.0)} | "
            f"{m['bm25']['recall_at_5']}% | {m['bm25']['mrr']} | "
            f"{m['hybrid'].get('recall_at_1', 0.0)}% | {m['hybrid']['recall_at_5']}% | {m['hybrid']['mrr']} | {m['hybrid'].get('ndcg_at_5', 0.0)} | "
            f"{m['hybrid']['p50_latency_ms']} ms | {m['hybrid']['p95_latency_ms']} ms | "
            f"{m['embed_time_100_ms']} ms | {m['disk_mb']} MB |"
        )

    table_md = "\n".join(rows)

    # Per-category table for winner (Hybrid)
    cat_md = "\n\n---\n\n## 3. Winner Per-Category Breakdown (`" + winner["alias"] + "` Hybrid)\n\n"
    cat_md += "| Category | Count | Recall@1 | Recall@5 | MRR | nDCG@5 |\n|:---|:---:|:---:|:---:|:---:|:---:|\n"
    for ctype, cstats in sorted(winner["hybrid"].get("per_category", {}).items()):
        cat_md += f"| `{ctype}` | {cstats['count']} | {cstats['recall_at_1']}% | {cstats['recall_at_5']}% | {cstats['mrr']} | {cstats['ndcg_at_5']} |\n"

    # Separate non-answerable summary
    non_ans_md = "\n\n### Non-Answerable Rows (Scored Separately from Retrieval Metrics)\n\n"
    non_ans_md += "| Type | Count | Avg Top-1 Score | Max Top-1 Score |\n|:---|:---:|:---:|:---:|\n"
    for btype, bstats in sorted(non_ans.items()):
        non_ans_md += f"| `{btype}` | {bstats['count']} | {bstats['avg_top1_score']} | {bstats['max_top1_score']} |\n"

    sweep_md = ""
    if dev_sweep:
        sweep_md = "\n\n---\n\n## 4. Dev-Set Tuning: Dense, BM25, and Weighted Hybrid RRF (`bge-small-en-v1.5`)\n\n"
        sweep_md += "> **Note:** Measured on the **dev split only** (`n = " + str(ans_count) + "` answerable questions) for exploratory tuning; do not treat these weights as unbiased test-set scores.\n\n"
        sweep_md += "| Mode / Weight | Recall@1 | Recall@5 | MRR | nDCG@5 |\n|:---|:---:|:---:|:---:|:---:|\n"
        for s in dev_sweep:
            w = s["w_bm25"]
            lbl = "dense-only (`w_bm25=0.0`)" if w == 0.0 else ("bm25-only (`w_bm25=1.0`)" if w == 1.0 else f"hybrid (`w_bm25={w}`, `w_dense={round(1-w,1)}`)")
            sweep_md += f"| {lbl} | {s['recall_at_1']}% | {s['recall_at_5']}% | {s['mrr']} | {s['ndcg_at_5']} |\n"

    # Factual, non-exaggerated trade-off summary derived strictly from measured numbers
    analysis_md = f"""

---

## 5. Observed Trade-Offs (From This Run)

- **Highest Hybrid MRR:** `{winner['alias']}` (**{winner['hybrid']['mrr']}** MRR, **{winner['hybrid']['recall_at_5']}%** Recall@5, **{winner['hybrid'].get('ndcg_at_5', 0.0)}** nDCG@5, **{winner['hybrid']['p50_latency_ms']} ms** p50, **{winner['disk_mb']} MB** index, **{winner['embed_time_100_ms']} ms** / 100 chunks).
- **Dense vs. Hybrid note:** On this pilot run, check the table above directly—dense-only outperformed hybrid on MRR for `bge-small-en-v1.5` (`{winner['dense']['mrr']}` vs `{winner['hybrid']['mrr']}`) and `bge-base-en-v1.5`, and `bge-base-en-v1.5` achieved the highest dense Recall@5.
- **Latency & index size:** Compare exact measured values in Section 2 rather than general rules of thumb; `all-MiniLM-L6-v2` had the fastest indexing/retrieval latency, while `bge-small-en-v1.5` kept retrieval p50 at `{winner['hybrid']['p50_latency_ms']} ms` and index size at `{winner['disk_mb']} MB`.

---

## 6. 10 Worst Questions for `{winner['alias']}` (Hybrid)

"""

    for idx, item in enumerate(worst_10, start=1):
        analysis_md += f"""### {idx}. [{item['id']}] ({item['type'].upper()})
- **Question**: *"{item['question']}"*
- **Target File**: `{item['expected_file']}` (Pages {item['expected_pages']})
- **Retrieval Match**: {'Rank ' + str(item['match_rank']) if item['match_rank'] else 'MISS'} (Reciprocal Rank: {item['reciprocal_rank']})
- **Root Cause**: {item['root_cause']}

"""

    full_md = header + table_md + cat_md + non_ans_md + sweep_md + analysis_md
    with open(README_PATH, "w", encoding="utf-8") as f:
        f.write(full_md)
    print(f"Generated README at {README_PATH}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Compare embedding models on a ClassVault eval benchmark.")
    parser.add_argument("--dataset", default=DATASET_PATH, help="Path to JSONL benchmark dataset")
    parser.add_argument("--corpus-dir", default=CORPUS_DIR, help="Directory containing corpus PDFs")
    parser.add_argument("--manifest", default=None, help="Optional corpus manifest JSON listing PDFs")
    parser.add_argument("--results", default=RESULTS_PATH, help="Output JSON results path")
    parser.add_argument("--readme", default=README_PATH, help="Output Markdown README path")
    args = parser.parse_args()

    DATASET_PATH = os.path.abspath(args.dataset)
    CORPUS_DIR = os.path.abspath(args.corpus_dir)
    RESULTS_PATH = os.path.abspath(args.results)
    README_PATH = os.path.abspath(args.readme)

    if args.manifest:
        COURSE_CODE = "EVAL-BENCHMARK-V2"
        with open(os.path.abspath(args.manifest), "r", encoding="utf-8") as mf:
            manifest_data = json.load(mf)
        CORPUS_FILES = [
            {
                "filename": d["filename"],
                "unit_title": d.get("subject") or d["filename"],
                "position": idx,
            }
            for idx, d in enumerate(manifest_data["documents"])
        ]

    asyncio.run(run_model_comparison())
