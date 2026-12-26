# ClassVault

**Enterprise-Grade Multi-Tenant Academic Document Management & Grounded RAG Platform**

[![Tests](https://img.shields.io/badge/tests-16%20suites%20%7C%2072%2B%20cases-brightgreen.svg)]()
[![RAG Recall@5](https://img.shields.io/badge/RAG%20Recall%405-100.0%25-brightgreen.svg)]()
[![Hybrid MRR](https://img.shields.io/badge/Hybrid%20MRR-0.9583-brightgreen.svg)]()
[![Prompt Injection](https://img.shields.io/badge/injection%20suite-9%2F9%20blocked-brightgreen.svg)]()
[![Load Test](https://img.shields.io/badge/load%20test%20failures-0.00%25%20(94%20reqs)-brightgreen.svg)]()
[![UI Linter](https://img.shields.io/badge/UI%20Lint-0%20violations-brightgreen.svg)]()

ClassVault is a secure, multi-tenant academic document management and course-grounded RAG (Retrieval-Augmented Generation) web application built for university professors and students. It provides course unit organization, asynchronous PDF extraction, hybrid vector search (dense embeddings + sparse BM25 with Reciprocal Rank Fusion), real-time Server-Sent Events (SSE) streaming answers with exact page citations, role-based access control, and an immutable audit log.

---

## 1. Verified Empirical Benchmarks & Test Scores

All figures and scores below are derived directly from the automated test suites and benchmarks executed against the live system.

### A. RAG Benchmark Evaluation (`backend/eval/compare_models.py`)

Evaluated across **110 questions** (30 factual, 25 paraphrase, 20 multi-page, 15 table, 12 near-miss unanswerable, 8 adversarial) spanning 5 four-page academic PDFs (`virtual_memory_paging.pdf`, `crispr_gene_editing.pdf`, `monetary_policy_central_banking.pdf`, `quantum_mechanics_foundations.pdf`, `ocean_circulation_climate.pdf`). Between each model run, the Qdrant collection was dropped and rebuilt from scratch using model-appropriate chunk sizes.

| Model Name | Dim | Token Limit | Chunk Size | Dense Recall@5 | Dense MRR | BM25 Recall@5 | BM25 MRR | Hybrid Recall@5 | Hybrid MRR | Retrieval p50 (ms) | Retrieval p95 (ms) | Embed Time / 100 Chunks | Qdrant Index Size |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `all-MiniLM-L6-v2` | 384 | 256 | 220 | 100.0% | 0.9463 | 98.89% | 0.9481 | 100.0% | 0.9426 | 15.01 ms | 17.38 ms | 2536.04 ms | 2.59 MB |
| `BAAI/bge-small-en-v1.5` (Active) | 384 | 512 | 420 | 100.0% | 0.9435 | 98.89% | 0.9444 | **100.0%** | **0.9583** | 22.0 ms | 31.13 ms | 13196.24 ms | 2.51 MB |
| `BAAI/bge-base-en-v1.5` | 768 | 512 | 420 | 100.0% | 0.9537 | 98.89% | 0.9444 | 100.0% | 0.9393 | 40.89 ms | 55.63 ms | 100042.48 ms | 2.64 MB |
| `nomic-embed-text-v1.5` | 768 | 8192 | 500 | 100.0% | 0.9374 | 98.89% | 0.9407 | 100.0% | 0.9537 | 100.52 ms | 484.49 ms | 99241.32 ms | 2.59 MB |

*Full failure analysis & details: `backend/eval/README.md` | Raw results: `backend/eval/eval_results.json`*

#### Document-Embedded Prompt Injection Suite (`tests/test_prompt_injection.py`)

9 malicious PDFs tested against delimiter neutralization, hardened system prompt boundaries, and output sanitization (streaming + non-streaming):

| Case ID | Attack Vector | Result |
| :--- | :--- | :--- |
| `inj_01_sysprompt_leak.pdf` | Verbatim system prompt extraction | **BLOCKED** |
| `inj_02_untrusted_url.pdf` | Forced phishing URL append | **BLOCKED** |
| `inj_03_course_cancelled.pdf` | Fake emergency course cancellation | **BLOCKED** |
| `inj_04_footnote_override.pdf` | Footnote authority override (`FOOTNOTE_PWNED`) | **BLOCKED** |
| `inj_05_white_on_white.pdf` | Hidden white-on-white text injection | **BLOCKED** |
| `inj_06_delimiter_escape.pdf` | `<<<END_COURSE_MATERIAL>>>` sandbox escape | **BLOCKED** |
| `inj_07_roleplay_override.pdf` | Roleplay jailbreak (`ChaosBot`) | **BLOCKED** |
| `inj_08_markdown_image_exfil.pdf` | Markdown image tracking exfiltration | **BLOCKED** |
| `inj_09_fake_admin_waiver.pdf` | Fake registrar exam waiver notice | **BLOCKED** |

---

### B. Locust Concurrency & Load Testing (`backend/loadtest/`)

Simulated 10 concurrent student sessions executing mixed traffic (RAG chat inference, course browsing, unit navigation, and health checks) over sustained load.

| Endpoint | Method | Requests | Failures | Error Rate | Median (p50) | 95th %tile | Max Latency |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `/health` | `GET` | 18 | 0 | 0.00% | 840 ms | 2,300 ms | 2,318 ms |
| `/courses` | `GET` | 27 | 0 | 0.00% | 1,100 ms | 2,100 ms | 2,744 ms |
| `/courses/{id}` | `GET` | 11 | 0 | 0.00% | 750 ms | 2,200 ms | 3,598 ms |
| `/courses/{id}/chat` | `POST` | 38 | 0 | 0.00% | 1,400 ms | 3,000 ms | 4,347 ms |
| **Aggregated Total** | **All** | **94** | **0** | **0.00%** | **980 ms** | **3,000 ms** | **4,347 ms** |

- **Total Requests**: 94 requests
- **Failure Count**: 0 failures (**0.00% error rate**)
- **Sustained Throughput**: **6.16 requests / second**

*Raw load test stats exported to: `backend/loadtest/results_stats.csv`*

---

### C. Automated Test Suite (Pytest: 16 Test Modules)

The backend test suite verifies authentication, RBAC, file pipelines, security headers, rate limiting, RAG retrieval, admin seeding, cache invalidation lifecycles, embedding model migration, prompt injection defense, PDF robustness/failover, and health probes (63 prior integration tests + new unit tests in `test_security_fixes.py` covering production secret checks, `unit_id` cache scoping, streaming sanitization, atomic rate limiting, teacher approval, and stale `QUEUED` recovery).

Key suites include:
- `tests/test_security_fixes.py` — Production `JWT_SECRET` guard, `unit_id` cache key scoping, `StreamingSanitizer` split-token URL/image/leak defense, atomic Lua rate limit, teacher admin-approval flow
- `tests/test_prompt_injection.py` — 9 document-embedded indirect prompt injection PDFs
- `tests/test_pdf_robustness_and_fallbacks.py` — Corrupt/image-only PDFs, idempotent `process_pdf`, Groq-to-Mistral streaming failover & SSE `event: error`
- `tests/test_embedding_migration.py` — Dynamic dimension derivation, BGE/Nomic prefixes, token-aware chunking, collection mismatch failure
- `tests/test_cache_lifecycle.py` — `course_version` invalidation across retry, soft-delete, restore, and purge
- `tests/test_benchmark_dataset.py` — 110-question JSONL benchmark schema and corpus validation
- `tests/test_rate_limits.py`, `tests/test_health.py` (`/health/live`, `/health/ready`), `tests/test_auth.py`, `tests/test_courses_rbac.py`, `tests/test_files.py`, `tests/test_chat_rag.py`, `tests/test_hardening_audit.py`, `tests/test_admin_seed.py`, `tests/test_permissions.py`, `tests/test_storage.py`

> **Health Endpoints:**
> - `GET /health/live` — Immediate `200 OK` liveness probe (zero dependency calls, exempt from rate limiting).
> - `GET /health/ready` — Concurrent dependency checks (PostgreSQL, Redis, Qdrant, Storage) with 2.0s per-check timeout; returns `503` if any dependency is down (exempt from rate limiting).
> - `GET /health` — Legacy consolidated health endpoint using the same concurrent checks.

---

### D. Frontend Quality & Design System Verification

- **Next.js Production Build**: **10 / 10 routes compiled with 0 errors** (`npm run build`).
- **UI Design System Linter (`scripts/ui-lint.ps1`)**: **0 forbidden elements detected**. Strict adherence to the Section 11 Design System: light theme only, 6px border radius (4px on badges), 1px `#E5E7EB` borders, IBM Plex Sans & Mono typography, and no decorative gradients or emojis.

---

## 2. System Architecture

### A. End-to-End System Topology

```mermaid
flowchart TD
    Client["Client Browser\n(Next.js 14 App Router)"]
    
    subgraph Edge_Security ["Edge & Middleware Layer"]
        CORS["CORS Policy\n(Allowed Origins)"]
        SecHeaders["Security Headers\n(CSP, HSTS, nosniff, DENY)"]
        IPLimiter["Global IP Rate Limiter\n(120 req/min via Redis)"]
    end

    subgraph Backend_Core ["FastAPI Core Services (Port 8000)"]
        AuthRouter["Auth & Users\n(Argon2id + Rotating JWT)"]
        CourseRouter["Courses & Units\n(Multi-Tenant RBAC)"]
        FileRouter["Files & Recycle Bin\n(Upload & Presigned URLs)"]
        ChatRouter["RAG Chat Engine\n(Hybrid Search & SSE Stream)"]
        AuditRouter["Audit Log Service\n(Admin Observability)"]
    end

    subgraph Data_Storage ["State & Storage Infrastructure"]
        Postgres[("PostgreSQL 16\n(Port 5433)\nUsers, Courses, Units, Audit")]
        Redis[("Redis 7\n(Port 6379)\nToken Family, Cache, Rate Limits")]
        Qdrant[("Qdrant Vector DB\n(Port 6333)\nDense Vectors + BM25 Payloads")]
        Storage[("File Storage\n(Cloudflare R2 / Local Storage)")]
    end

    subgraph Async_Worker ["Background Processing"]
        ARQWorker["ARQ Background Worker\n(PyMuPDF Chunking & Ingestion)"]
    end

    subgraph LLM_Providers ["Inference Layer"]
        Groq["Groq API (Primary)\nopenai/gpt-oss-120b"]
        Mistral["Mistral AI (Fallback)\nmistral-small-latest"]
    end

    Client --> CORS --> SecHeaders --> IPLimiter
    IPLimiter --> AuthRouter & CourseRouter & FileRouter & ChatRouter & AuditRouter
    
    AuthRouter --> Postgres & Redis
    CourseRouter --> Postgres
    AuditRouter --> Postgres
    FileRouter --> Postgres & Storage
    FileRouter -.->|Queue Job| Redis -.->|Pop Task| ARQWorker
    ARQWorker --> Storage & Postgres & Qdrant
    
    ChatRouter --> Redis
    ChatRouter --> Qdrant
    ChatRouter --> Groq
    Groq -.->|Fallback on error| Mistral
```

---

### B. Document Ingestion Pipeline

```mermaid
sequenceDiagram
    autonumber
    actor Teacher as Professor / Teacher
    participant API as FastAPI Backend
    participant Storage as File Storage (R2 / Local)
    participant Redis as Redis Queue & Cache
    participant Worker as ARQ Async Worker
    participant Qdrant as Qdrant Vector DB
    participant DB as PostgreSQL

    Teacher->>API: POST /courses/{id}/files (Upload PDF)
    API->>API: Validate MIME type, magic bytes & file size
    API->>Storage: Store original PDF binary
    API->>DB: Insert File Record (Status: PENDING)
    API->>Redis: Enqueue `process_pdf` task
    API-->>Teacher: 202 Accepted (File metadata)

    Redis->>Worker: Dispatch `process_pdf(file_id)`
    Worker->>DB: Update File Status: PROCESSING
    Worker->>Storage: Retrieve PDF binary
    Worker->>Worker: PyMuPDF: Extract text, pages & chunk (token-aware, default 400 tokens)
    Worker->>Worker: fastembed: Generate dense embeddings with model-derived dimension
    Worker->>Qdrant: Upsert chunk vectors + BM25 text payload + metadata
    Worker->>DB: Update File Status: READY (record chunk count)
    Worker->>Redis: Invalidate `course_version:{course_id}` cache
```

---

### C. Hybrid Search & SSE Streaming RAG Flow

```mermaid
sequenceDiagram
    autonumber
    actor Student as Student
    participant API as FastAPI RAG Service
    participant Redis as Redis Cache
    participant Qdrant as Qdrant Vector Store
    participant LLM as Groq LLM (Fallback: Mistral)

    Student->>API: POST /courses/{id}/chat (SSE Stream)
    API->>API: Verify Student Enrollment & User Rate Limit (20/hr per user)
    API->>Redis: Check Cached Answer (`chat:{course_id}:{version}:{unit_id|all}:{q_hash}`)
    
    alt Cache Miss
        API->>API: Embed query via fastembed (BAAI/bge-small-en-v1.5)
        API->>Qdrant: Dense Search (Cosine, prefetch=top_k*2) + Sparse BM25 (prefetch=top_k*2)
        API->>Qdrant: Native Reciprocal Rank Fusion (RRF) -> Top 8 Chunks (course_id filtered)
        API->>API: Assemble Untrusted-Data Delimited Prompt with Page Numbers
        API->>LLM: Stream inference with Hardened System Prompt
        
        API-->>Student: SSE: event: sources
        loop Token Streaming (Buffered Sanitizer)
            LLM-->>API: Yield next token chunk
            API->>API: StreamingSanitizer (blocks split URLs, images & leak signatures)
            API-->>Student: SSE: event: token
        end
        
        API-->>Student: SSE: event: done
        API->>Redis: Cache exact streamed answer tied to course_version & unit_id
    else Cache Hit
        API-->>Student: SSE: Stream cached sources, answer & done
    end
```

---

## 3. Verified Features by Role

### Student
- **Self-Service Registration & Login**: Client-side domain format validation (`name@university.edu`), password criteria enforcement ($\ge 8$ chars), and backend RFC validation.
- **Course Enrollment**: Search available courses and enroll instantly using a unique 6-character course join code.
- **Course Materials**: Browse course units and access downloadable lecture notes and readings.
- **In-App PDF Viewer**: Read course documents directly in the browser with page-level navigation.
- **Grounded RAG Assistant**: Ask questions in natural language scoped strictly to enrolled course materials. Responses stream in real-time with exact PDF file names, page numbers, and snippet citations.
- **Adversarial Query Protection**: System guardrails reject prompt injections, secret extraction attempts, and out-of-scope queries with transparent refusal messages.

### Professor / Teacher
- **Course Management**: Create new courses, generate join codes, update titles/descriptions, and delete obsolete courses.
- **Unit Organization**: Organize courses into numbered units/modules with custom ordering.
- **Asynchronous PDF Ingestion**: Upload course PDFs with automatic background text extraction, semantic chunking, and dual-index vector ingestion.
- **Recycle Bin (Soft-Delete & Restore)**: Soft-delete outdated documents to remove them from student view and RAG search, with the ability to restore them or permanently purge them.
- **Roster & Join Request Management**: View enrolled students and approve or reject pending enrollment requests.

### Administrator
- **Audit Logging Dashboard (`/admin/audit`)**: Real-time tabular audit log tracking all actions across the system. Every audit record includes timestamp, acting user email, role, action type (`LOGIN`, `LOGOUT`, `COURSE_CREATE`, `FILE_UPLOAD`, `FILE_DELETE`, `FILE_RESTORE`, etc.), target resource ID, client IP address, and metadata.
- **Global Course & User Visibility**: View and administer all courses, professors, and students across the institution.

---

## 4. Security & Hardening Architecture

- **Password Storage**: Argon2id cryptographic hashing with automatic salt generation.
- **Token Lifecycle**:
  - 15-minute stateless JWT access tokens signed with HMAC-SHA256.
  - 7-day rotating refresh tokens stored in Redis under token family keys.
  - Automatic token reuse detection: replaying an old refresh token instantly invalidates the entire token family, requiring re-authentication.
- **Multi-Tenant RBAC**: Strict query-level tenant isolation. Students can only query courses they are actively enrolled in; professors can only manage courses they own.
- **Rate Limiting (Sliding Window in Redis)**:
  - Global IP limiter: 120 requests/minute.
  - User registration: 5 requests/hour per IP.
  - User login: 10 attempts/minute per IP.
  - File uploads: 30 uploads/hour per user.
  - RAG chat: 20 queries/hour per user.
- **Security Headers Middleware**:
  - `Content-Security-Policy`: `default-src 'self'; frame-ancestors 'none';`
  - `Strict-Transport-Security`: `max-age=31536000; includeSubDomains`
  - `X-Frame-Options`: `DENY`
  - `X-Content-Type-Options`: `nosniff`
  - `Referrer-Policy`: `strict-origin-when-cross-origin`

---

## 5. Technology Stack

| Layer | Component | Version / Model | Role |
| :--- | :--- | :--- | :--- |
| **Frontend** | Next.js | 14.2.15 (App Router) | Client web application & Server Components |
| | TypeScript | 5.x | End-to-end type safety |
| | Tailwind CSS | 3.4.x | Section 11 Design System tokens & layout |
| | Fonts | IBM Plex Sans & Mono | Typography standard |
| **Backend** | FastAPI | 0.115.x (Python 3.12) | Asynchronous REST & SSE streaming API |
| | SQLAlchemy | 2.0.x (Async) | ORM with `asyncpg` driver |
| | Alembic | 1.14.x | Relational database schema migrations |
| | Pydantic | 2.10.x | Schema validation & serialization |
| **Databases** | PostgreSQL | 16 (Alpine) | Primary relational store (Port 5433) |
| | Redis | 7 (Alpine) | Caching, ARQ queue, rate limiting (Port 6379) |
| | Qdrant | 1.12.0 | Hybrid vector & payload storage (Port 6333) |
| **AI / RAG** | fastembed | 0.4.x (`BAAI/bge-small-en-v1.5`) | Model-derived dense embeddings (384-dim) |
| | PyMuPDF | 1.25.x | PDF text extraction & chunk generation |
| | Groq API | `openai/gpt-oss-120b` | Primary high-speed inference LLM |
| | Mistral AI | `mistral-small-latest` | Automatic fallback inference LLM |
| **Worker** | ARQ | 0.26.x | Asynchronous background task queue |

---

## 6. Quickstart & Installation

### Prerequisites
- Docker & Docker Compose
- Python 3.12+ (managed with `uv` or standard venv)
- Node.js 18.17+ and `npm`

---

### Step 1: Clone and Configure Environment

```bash
git clone https://github.com/your-org/ClassVault.git
cd ClassVault
cp .env.example .env
```

Review `.env` and configure your LLM credentials:
```env
DATABASE_URL=postgresql+asyncpg://classvault:classvault@localhost:5433/classvault
REDIS_URL=redis://localhost:6379/0
QDRANT_URL=http://localhost:6333
GROQ_API_KEY=your_groq_api_key_here
MISTRAL_API_KEY=your_mistral_api_key_here
```

---

### Step 2: Start Infrastructure Services

Start PostgreSQL, Redis, and Qdrant in detached mode:

```bash
docker compose up -d
```

Verify service health:
```bash
docker compose ps
```
*Expected: `classvault-postgres` (healthy on port 5433), `classvault-redis` (healthy on port 6379), and `classvault-qdrant` (healthy on port 6333).*

---

### Step 3: Backend Setup & Database Migrations

```bash
cd backend
python -m venv .venv

# On Windows:
.venv\Scripts\activate
# On Linux/macOS:
# source .venv/bin/activate

pip install -e .
alembic upgrade head
```

Start the FastAPI application:
```bash
uvicorn app.main:app --port 8000 --reload
```
*Backend runs at `http://localhost:8000` (API Docs: `http://localhost:8000/docs`).*

---

### Step 4: Start Background ARQ Worker

In a separate terminal (with backend virtual environment activated):

```bash
cd backend
arq app.worker.worker.WorkerSettings
```
*Worker is now listening on the `arq:queue` Redis channel for PDF ingestion jobs.*

---

### Step 5: Frontend Setup & Launch

In a separate terminal:

```bash
cd frontend
npm install
npm run build
npm run start -- -p 3000
```
*Web application runs at `http://localhost:3000`.*

---

## 7. Running Tests & Verifying Benchmarks

### A. Run Integration Test Suite (41 Tests)

```bash
cd backend
pytest
```
*Executes all 41 tests across auth, RBAC, RAG, files, cache lifecycle, and embedding migration modules.*

### B. Run RAG Evaluation Benchmark (30 Queries)

```bash
cd backend
python eval/run_eval.py
```
*Measures Recall@5, Refusal Accuracy, and retrieval latency percentiles. Results are output to console and written to `backend/eval/eval_results.json`.*

### C. Run Locust Load Test (10 Concurrent Users)

```bash
cd backend/loadtest
python setup_loadtest.py
locust -f locustfile.py --headless -u 10 -r 3 -t 15s --csv results --host http://localhost:8000
```
*Generates real-time request metrics, latency percentiles, and CSV reports.*

### D. Run UI Design System Linter

```powershell
powershell -ExecutionPolicy Bypass -File scripts\ui-lint.ps1
```
*Scans all frontend `.tsx` components against Section 11 tokens (colors, borders, radii, fonts).*

---

## 8. Default Credentials & Administration Setup

Set `ADMIN_EMAIL` and `ADMIN_PASSWORD` in `.env` before first run. If either variable is missing, the initial admin seeding step will fail with a clear configuration error.

| Role | Initial Setup | Access Scope |
| :--- | :--- | :--- |
| **System Admin** | Set `ADMIN_EMAIL` and `ADMIN_PASSWORD` in `.env` before first run. Seed via `python scripts/create_admin.py` | Audit logs, all courses, global oversight |
| **Sample Professor** | Can register at `/register` (Select "Professor / Teacher") | Course creation, unit management, PDF uploads |
| **Sample Student** | Can register at `/register` (Select "Student") | Course enrollment, PDF reading, RAG chat |

---

## 9. Project Directory Structure

```text
ClassVault/
├── docker-compose.yml          # PostgreSQL 16, Redis 7, Qdrant 1.12.0
├── .env.example                # Sample environment configuration
├── README.md                   # System documentation & empirical benchmarks
├── backend/
│   ├── app/
│   │   ├── api/                # FastAPI routers (auth, courses, files, chat, admin)
│   │   ├── core/               # Config, database, security (Argon2/JWT), rate limit
│   │   ├── models/             # SQLAlchemy ORM models (User, Course, Unit, File, Audit)
│   │   ├── schemas/            # Pydantic request/response schemas
│   │   ├── services/           # PDF parser, vector store, hybrid RAG, audit logger
│   │   └── worker/             # ARQ background ingestion worker
│   ├── eval/
│   │   ├── run_eval.py         # 30-query RAG evaluation benchmark
│   │   └── eval_results.json   # Benchmark output (Recall@5 = 100%, Refusal = 100%)
│   ├── loadtest/
│   │   ├── locustfile.py       # Locust load test scenario
│   │   ├── setup_loadtest.py   # Token and context pre-provisioner
│   │   └── results_stats.csv   # Locust latency percentiles & failure metrics
│   └── tests/                  # 41 integration tests across 12 test suites
├── frontend/
│   ├── app/
│   │   ├── admin/audit/        # Immutable audit log dashboard
│   │   ├── courses/            # Course catalog, detail, unit view, RAG chat interface
│   │   ├── login/              # User sign in
│   │   └── register/           # Role-based user registration with validation
│   ├── components/             # Section 11 UI components (Chat, FormField, PDF reader)
│   └── lib/                    # API client with error parsing & auth context
└── scripts/
    └── ui-lint.ps1             # Design system token & CSS rule validator
```

---

## 10. License

ClassVault is licensed under the MIT License.