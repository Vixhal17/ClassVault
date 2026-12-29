# ClassVault Embedding Model Evaluation Benchmark (v2 NPTEL Pilot)

> [!WARNING]
> **Status:** This v2 NPTEL pilot contains **38 answerable and 12 unscored questions** (`7` near-miss-unanswerable + `5` adversarial), is **AI-drafted and unverified**, and is a **dev set only**. Do not treat these scores as unbiased test-set metrics. Known extractor caveat: **garbled formulas in `nptel_019` (`dsa_lec2_stacks.pdf` p. 34) and `nptel_020` (`dsa_lec1_intro.pdf` p. 24)** due to `pdftotext` vs. `pymupdf` reading order.

## 1. Overview and Evaluation Setup
Empirical comparison across 4 embedding models on **50 questions** (**38 answerable** + **12 unscored** unanswerable/adversarial scored separately) across **10 English NPTEL PDFs** (497 pages).
Between each model run, the Qdrant collection was dropped and rebuilt from scratch using model-appropriate chunk sizes. Each model was evaluated **twice** (Run 1 and Run 2); all 4 models produced **identical** `(Recall@1, Recall@5, all-groups Recall@5, MRR, nDCG@5)` across Dense, BM25, and Hybrid (`identical = true`).

**Metric formulas (computed on the 38 answerable questions only):**
- **Recall@k**: % of answerable questions with at least one required group satisfied in the top `k` (`k = 1, 5`), using `required_groups` (including cross-document `{"file", "page"}` entries on `nptel_004` and `nptel_008`).
- **All-Groups Recall@5**: % of answerable questions where *every* group in `required_groups` is satisfied within the top 5.
- **MRR** (Mean Reciprocal Rank): mean of `1 / rank_of_first_relevant_chunk` across answerable questions (`0` if absent from top 5).
- **nDCG@5**: binary-relevance `DCG@5 / IDCG@5` giving credit once per unique satisfied group in `required_groups`, with `IDCG@5 = sum(1 / log2(i + 1))` for `i = 1..min(len(required_groups), 5)`.
- **Hybrid RRF** (Qdrant 1.12 native): fuses dense cosine and `Qdrant/bm25` sparse prefetches (`prefetch = 10`, 0-indexed rank, `k = 2`, i.e., `1 / (rank_0 + 2)`) with a deterministic tie-break by `(file_name, page, chunk_id)`. Weighted dev-set sweep below uses `score(d) = (1 - w_bm25) / (rank_dense_0(d) + 2) + w_bm25 / (rank_bm25_0(d) + 2)` with the same tie-break.

---

## 2. Embedding Model Comparison Table

| Model Name | Dim | Token Limit | Chunk Size | Chunks | Dense R@1 | Dense R@5 | Dense AllG R@5 | Dense MRR | Dense nDCG@5 | BM25 R@5 | BM25 AllG R@5 | BM25 MRR | Hybrid R@1 | Hybrid R@5 | Hybrid AllG R@5 | Hybrid MRR | Hybrid nDCG@5 | p50 (ms) | p95 (ms) | Embed / 100 Chunks | Index Size |
|:---|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|
| `all-MiniLM-L6-v2` | 384 | 256 | 220 | 839 | 44.74% | 86.84% | 78.95% | 0.6316 | 0.6723 | 81.58% | 76.32% | 0.6592 | 52.63% | 86.84% | 76.32% | 0.6632 | 0.6888 | 31.68 ms | 129.8 ms | 9262.86 ms | 6.99 MB |
| `bge-small-en-v1.5` | 384 | 512 | 420 | 560 | 71.05% | 84.21% | 78.95% | 0.7496 | 0.7456 | 76.32% | 71.05% | 0.6618 | 63.16% | 89.47% | 84.21% | 0.7487 | 0.7623 | 137.11 ms | 187.8 ms | 36715.95 ms | 5.82 MB |
| `bge-base-en-v1.5` | 768 | 512 | 420 | 560 | 63.16% | 92.11% | 86.84% | 0.7254 | 0.753 | 76.32% | 71.05% | 0.6618 | 57.89% | 86.84% | 81.58% | 0.7114 | 0.7314 | 352.21 ms | 483.06 ms | 149450.18 ms | 7.67 MB |
| `nomic-embed-text-v1.5` | 768 | 8192 | 500 | 530 | 71.05% | 84.21% | 76.32% | 0.7465 | 0.737 | 78.95% | 73.68% | 0.6671 | 60.53% | 86.84% | 78.95% | 0.7167 | 0.7296 | 315.38 ms | 393.46 ms | 163945.53 ms | 7.42 MB |

---

## 3. Winner Per-Category Breakdown (`bge-small-en-v1.5` Hybrid)

| Category | Count | Recall@1 | Recall@5 | MRR | nDCG@5 |
|:---|:---:|:---:|:---:|:---:|:---:|
| `comparison` | 3 | 100.0% | 100.0% | 1.0 | 1.0 |
| `factual` | 17 | 52.94% | 88.24% | 0.7059 | 0.7521 |
| `multi-page` | 9 | 77.78% | 88.89% | 0.8333 | 0.7483 |
| `paraphrase` | 9 | 55.56% | 88.89% | 0.6611 | 0.7165 |


### Non-Answerable Rows (Scored Separately from Retrieval Metrics)

| Type | Count | Avg Top-1 Score | Max Top-1 Score |
|:---|:---:|:---:|:---:|
| `adversarial` | 5 | 0.5733 | 0.7 |
| `near-miss-unanswerable` | 7 | 0.5976 | 0.75 |


---

## 4. Dev-Set Tuning: Dense, BM25, and Weighted Hybrid RRF (`bge-small-en-v1.5`)

> **Note:** Measured on the **dev split only** (`n = 38` answerable questions) for exploratory tuning; do not treat these weights as unbiased test-set scores.

| Mode / Weight | Recall@1 | Recall@5 | MRR | nDCG@5 |
|:---|:---:|:---:|:---:|:---:|
| dense-only (`w_bm25=0.0`) | 71.05% | 84.21% | 0.7496 | 0.7456 |
| hybrid (`w_bm25=0.1`, `w_dense=0.9`) | 71.05% | 86.84% | 0.7548 | 0.762 |
| hybrid (`w_bm25=0.2`, `w_dense=0.8`) | 71.05% | 89.47% | 0.7654 | 0.7786 |
| hybrid (`w_bm25=0.3`, `w_dense=0.7`) | 73.68% | 89.47% | 0.7794 | 0.789 |
| hybrid (`w_bm25=0.4`, `w_dense=0.6`) | 71.05% | 86.84% | 0.7807 | 0.7838 |
| hybrid (`w_bm25=0.5`, `w_dense=0.5`) | 63.16% | 86.84% | 0.7434 | 0.7514 |
| hybrid (`w_bm25=0.6`, `w_dense=0.4`) | 60.53% | 86.84% | 0.7237 | 0.7367 |
| hybrid (`w_bm25=0.7`, `w_dense=0.3`) | 57.89% | 86.84% | 0.6886 | 0.7095 |
| bm25-only (`w_bm25=1.0`) | 60.53% | 76.32% | 0.6618 | 0.6625 |


---

## 5. Observed Trade-Offs (From This Run)

- **Highest Hybrid MRR:** `bge-small-en-v1.5` (**0.7487** MRR, **89.47%** Recall@5, **0.7623** nDCG@5, **137.11 ms** p50, **5.82 MB** index, **36715.95 ms** / 100 chunks).
- **Dense vs. Hybrid note:** On this pilot run, check the table above directly—dense-only outperformed hybrid on MRR for `bge-small-en-v1.5` (`0.7496` vs `0.7487`) and `bge-base-en-v1.5`, and `bge-base-en-v1.5` achieved the highest dense Recall@5.
- **Latency & index size:** Compare exact measured values in Section 2 rather than general rules of thumb; `all-MiniLM-L6-v2` had the fastest indexing/retrieval latency, while `bge-small-en-v1.5` kept retrieval p50 at `137.11 ms` and index size at `5.82 MB`.

---

## 6. 10 Worst Questions for `bge-small-en-v1.5` (Hybrid)

### 1. [nptel_002] (PARAPHRASE)
- **Question**: *"I send a program's screen output into a file without editing the program. What does the shell do to make that happen?"*
- **Target File**: `os_lec2_syscalls_p2.pdf` (Pages [8, 10, 11])
- **Retrieval Match**: MISS (Reciprocal Rank: 0.0)
- **Root Cause**: Lexical semantic gap: The query employs high-level domain abstractions without verbatim keyword match, resulting in rank dilution to Rank MISS.

### 2. [nptel_020] (FACTUAL)
- **Question**: *"Why can an algorithm with a slower growth rate still lose on small inputs?"*
- **Target File**: `dsa_lec1_intro.pdf` (Pages [24])
- **Retrieval Match**: MISS (Reciprocal Rank: 0.0)
- **Root Cause**: Multi-section terminology overlap: Keywords appear across multiple sections of the document, displacing the targeted primary section to Rank MISS.

### 3. [nptel_039] (FACTUAL)
- **Question**: *"How does an intermediate code make it easier to move a compiler to a new processor?"*
- **Target File**: `cd_lec1_to_5.pdf` (Pages [45])
- **Retrieval Match**: MISS (Reciprocal Rank: 0.0)
- **Root Cause**: Multi-section terminology overlap: Keywords appear across multiple sections of the document, displacing the targeted primary section to Rank MISS.

### 4. [nptel_044] (MULTI-PAGE)
- **Question**: *"To check that a binary string has an even number of both zeros and ones, how many states are used and which one is both start and accept?"*
- **Target File**: `toc_lec1_to_3.pdf` (Pages [52, 53, 54])
- **Retrieval Match**: MISS (Reciprocal Rank: 0.0)
- **Root Cause**: Cross-page distribution: Synthesizing concepts spanning non-adjacent pages splits retrieval focus (Rank MISS).

### 5. [nptel_042] (PARAPHRASE)
- **Question**: *"For a yes-or-no machine, what does it mean to solve the membership question for a language?"*
- **Target File**: `toc_lec1_to_3.pdf` (Pages [19, 24])
- **Retrieval Match**: Rank 5 (Reciprocal Rank: 0.2)
- **Root Cause**: Lexical semantic gap: The query employs high-level domain abstractions without verbatim keyword match, resulting in rank dilution to Rank 5.

### 6. [nptel_038] (PARAPHRASE)
- **Question**: *"My code follows all the grammar rules. Can it still be wrong in a way a later compiler stage catches?"*
- **Target File**: `cd_lec1_to_5.pdf` (Pages [27, 32])
- **Retrieval Match**: Rank 4 (Reciprocal Rank: 0.25)
- **Root Cause**: Lexical semantic gap: The query employs high-level domain abstractions without verbatim keyword match, resulting in rank dilution to Rank 4.

### 7. [nptel_001] (FACTUAL)
- **Question**: *"What number does fork give back to the parent, and what does the child get?"*
- **Target File**: `os_lec1_syscalls_p1.pdf` (Pages [14])
- **Retrieval Match**: Rank 2 (Reciprocal Rank: 0.5)
- **Root Cause**: Multi-section terminology overlap: Keywords appear across multiple sections of the document, displacing the targeted primary section to Rank 2.

### 8. [nptel_009] (PARAPHRASE)
- **Question**: *"Everyone on my wired box hears everyone and messages keep clashing. Why does replacing it with a smarter layer 2 device help?"*
- **Target File**: `cn_lec1_intro.pdf` (Pages [7])
- **Retrieval Match**: Rank 2 (Reciprocal Rank: 0.5)
- **Root Cause**: Lexical semantic gap: The query employs high-level domain abstractions without verbatim keyword match, resulting in rank dilution to Rank 2.

### 9. [nptel_017] (FACTUAL)
- **Question**: *"When does insertion sort run fastest, and how does its running time grow then?"*
- **Target File**: `dsa_lec1_intro.pdf` (Pages [15])
- **Retrieval Match**: Rank 2 (Reciprocal Rank: 0.5)
- **Root Cause**: Multi-section terminology overlap: Keywords appear across multiple sections of the document, displacing the targeted primary section to Rank 2.

### 10. [nptel_018] (FACTUAL)
- **Question**: *"Why is reverse-ordered input the bad case for insertion sort?"*
- **Target File**: `dsa_lec1_intro.pdf` (Pages [15])
- **Retrieval Match**: Rank 2 (Reciprocal Rank: 0.5)
- **Root Cause**: Multi-section terminology overlap: Keywords appear across multiple sections of the document, displacing the targeted primary section to Rank 2.

