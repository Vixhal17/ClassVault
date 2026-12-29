# ClassVault v2 NPTEL 300-Question Benchmark (`BAAI/bge-small-en-v1.5` + Cross-Encoder Rerank)

> [!WARNING]
> **Status:** **300 total questions** (**50 dev** from frozen `benchmark_dataset_v2_nptel_pilot.jsonl` + **250 held-out test** from `benchmark_dataset_v2_nptel_test.jsonl`), **248 answerable** + **52 unscored** (`31` near-miss-unanswerable, `21` adversarial). **AI-drafted and unverified.** Raw supporting passages are kept gitignored under `backend/eval/local_passages/`.

## 1. Results by Split (Recall@5, MRR, nDCG@5)

### Dev Split (50 Q / 38 answerable)

| Pipeline | Recall@5 | MRR | nDCG@5 | Rerank p50 / p95 |
| :--- | :---: | :---: | :---: | :---: |
| Dense-only (`bge-small`) | 84.21% | 0.7496 | 0.7456 | — |
| BM25-only (`Qdrant/bm25`) | 76.32% | 0.6618 | 0.6625 | — |
| Hybrid (native RRF `k=2`) | 89.47% | 0.7487 | 0.7623 | — |
| Hybrid top-20 + `ms-marco-MiniLM-L-6-v2` | 89.47% | 0.7368 | 0.758 | 240.91 / 298.52 ms |
| Hybrid top-20 + `ms-marco-MiniLM-L-12-v2` | 89.47% | 0.7575 | 0.771 | 504.44 / 2655.89 ms |

### Held-Out Test Split (250 Q / 210 answerable)

| Pipeline | Recall@5 | MRR | nDCG@5 | Rerank p50 / p95 |
| :--- | :---: | :---: | :---: | :---: |
| Dense-only (`bge-small`) | 88.57% | 0.6859 | 0.7332 | — |
| BM25-only (`Qdrant/bm25`) | 79.52% | 0.5825 | 0.6323 | — |
| Hybrid (native RRF `k=2`) | 88.1% | 0.6898 | 0.7358 | — |
| Hybrid top-20 + `ms-marco-MiniLM-L-6-v2` | 88.1% | 0.7117 | 0.7538 | 240.91 / 298.52 ms |
| Hybrid top-20 + `ms-marco-MiniLM-L-12-v2` | 88.1% | 0.7339 | 0.7705 | 504.44 / 2655.89 ms |

### Combined (300 Q / 248 answerable)

| Pipeline | Recall@5 | MRR | nDCG@5 | Rerank p50 / p95 |
| :--- | :---: | :---: | :---: | :---: |
| Dense-only (`bge-small`) | 87.9% | 0.6956 | 0.7351 | — |
| BM25-only (`Qdrant/bm25`) | 79.03% | 0.5946 | 0.6369 | — |
| Hybrid (native RRF `k=2`) | 88.31% | 0.6988 | 0.7399 | — |
| Hybrid top-20 + `ms-marco-MiniLM-L-6-v2` | 88.31% | 0.7156 | 0.7545 | 240.91 / 298.52 ms |
| Hybrid top-20 + `ms-marco-MiniLM-L-12-v2` | 88.31% | 0.7375 | 0.7706 | 504.44 / 2655.89 ms |

## 2. Notes
- All 210 answerable held-out test passages were verified verbatim against `pymupdf + clean_text` (0 missing anchors, 0 duplicates, 0 high lexical-overlap flags `>= 0.65`).
- Production app defaults remain unchanged until you approve integrating a reranker.
