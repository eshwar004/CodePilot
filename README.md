# CodePilot AI

CodePilot AI indexes public Python GitHub repositories and answers developer questions with citations to the indexed source. It combines Python AST and Tree-sitter analysis, hierarchical code chunks, static dependency edges, PostgreSQL full-text search, pgvector search, hybrid ranking, bounded dependency expansion, evidence checks, MMR selection, and a grounded OpenAI answer.

The project is being completed phase by phase. No retrieval quality, token savings, or accuracy improvement is claimed until a controlled evaluation establishes it.

## Architecture

```mermaid
flowchart TD
    A[GitHub URL] --> B[Clone to temporary directory]
    B --> C[Discover Python files]
    C --> D[Tree-sitter and AST]
    D --> E[Hierarchical chunks and dependencies]
    E --> F[Enriched embeddings]
    F --> G[(PostgreSQL and pgvector)]
    Q[Developer question] --> K[Keyword search]
    Q --> S[Semantic search]
    K --> R[RRF and weighted ranking]
    S --> R
    R --> X[Dependency expansion and sufficiency]
    X --> M[Adaptive retrieval]
    M --> Ctx[MMR and token budget]
    Ctx --> L[Grounded answer with source citations]
    G --> K
    G --> S
```

### Main components

- `app/services/repository_service.py`: GitHub URL validation, shallow clone, source-file discovery and bounded reads.
- `app/services/parser_service.py`: Tree-sitter structure with Python AST details.
- Each file is parsed in an isolated subprocess with a 30-second default timeout. Files that exceed it are skipped so the job can continue; progress reports the skipped count. Set `PARSER_FILE_TIMEOUT_SECONDS` to change the limit.
- `app/services/semantic_chunking_service.py`: module/class/function hierarchy and large-function subchunks.
- `app/services/dependency_service.py`: local imports, calls, inheritance and class-reference edges.
- `app/services/ingestion_orchestrator.py`: indexing pipeline and progress updates.
- `app/services/retrieval/`: PostgreSQL FTS, pgvector search, RRF, ranking, dependency expansion, sufficiency checks, adaptive retrieval and context selection.
- `app/services/generation/answer_generator.py`: structured final answer with validated chunk, path, line and quote citations.
- `app/services/evaluation/`: three independent strategies, persistent evaluation runs, dataset runner and exports.
- `app/services/conversation_orchestrator.py`: persistent conversation lifecycle, isolated approach histories, bounded hybrid history, and per-call usage persistence.

## Technology

Python 3.12, FastAPI, Pydantic Settings v2, SQLAlchemy 2, Alembic, PostgreSQL 16 with pgvector, GitPython, Tree-sitter, Python AST, OpenAI embeddings and chat completions.

## Setup

Create a local environment file without overwriting any existing one:

```sh
if [ ! -f .env ]; then cp .env.example .env; fi
```

If `.env` already exists, keep it and merge any needed example settings into it manually. Set a local PostgreSQL connection and an OpenAI key in `.env` if you want to perform real embedding or answer calls. Do not commit `.env` or paste its contents into logs. The application does not execute code, setup scripts, or package managers from cloned repositories.

For local development, provide a PostgreSQL 16 server with the pgvector extension installed, then create a Python environment and install dependencies:

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload
```

Set `DATABASE_URL` to a psycopg SQLAlchemy URL, for example `postgresql+psycopg://user:password@localhost:5432/codepilot`. The initial Alembic migration enables the PostgreSQL `vector` extension and creates the registered ORM tables and indexes.

The repository indexer writes temporary clones under `REPOSITORY_STORAGE_PATH` and removes them when the job ends. The clone is not executed. Ingestion runs as an in-process FastAPI background task, so a server restart can interrupt a running job.

## Docker

Docker Compose starts FastAPI and PostgreSQL with pgvector, waits for database health, runs Alembic migrations, and exposes the API on port 8000. PostgreSQL data and repository working storage use named volumes.

```sh
if [ ! -f .env ]; then cp .env.example .env; fi
# Change POSTGRES_PASSWORD and set OPENAI_API_KEY if using live AI calls.
docker compose up --build
```

If an existing `.env` has no PostgreSQL variables, Docker Compose uses the local-only password `codepilot-local-only`. Set `POSTGRES_PASSWORD` explicitly for any shared environment.

## Frontend

The React + TypeScript frontend lives in `frontend/`. It uses the Vite development proxy to forward `/api` and `/health` requests to the FastAPI server at `http://localhost:8000`, so local development does not require a backend CORS change.

Start the backend first, then run:

```sh
cd frontend
npm install
npm run dev
```

Open the local URL printed by Vite (usually `http://localhost:5173`). Set `VITE_API_PROXY_TARGET` in `frontend/.env.local` if the backend is running at another origin. `VITE_API_BASE_URL` can be used for a direct API origin in deployments where CORS or a same-origin reverse proxy is configured.

The API currently has no repository-list endpoint. The dashboard and repository page therefore show repositories submitted in the current browser only; indexing status is refreshed from the existing per-repository status endpoint. The API also does not return the indexed commit SHA from its status endpoint, so the frontend displays that field as unavailable.

Ask CodePilot conversations are stored in PostgreSQL and therefore persist across browser addresses and refreshes. The Phase 1 conversation API is documented below. The conversation features are intentionally kept out of the existing single-turn Evaluation page.

Open `http://localhost:8000/docs`. Check `http://localhost:8000/health`. Stop with `docker compose down`; the named database volume is retained. To delete local database data, use `docker compose down -v`.

The Compose health check confirms the API process responds. PostgreSQL has its own readiness check. The API image runs migrations before starting Uvicorn. For manual migration operations, run `docker compose exec api alembic upgrade head`.

## API

### Health

`GET /health`

### Index a repository

`POST /api/repositories/index`

```json
{"github_url":"https://github.com/owner/project","branch":"main"}
```

Returns repository and ingestion-job IDs. Poll `GET /api/repositories/{repository_id}/status` until the status is `completed` or `failed`. The legacy `POST /clone_repo` endpoint remains for the original URL-only request shape.

Indexing can be cooperatively paused and resumed with `POST /api/repositories/{repository_id}/pause` and `/resume`. A pause takes effect at the next pipeline checkpoint, after the current operation finishes. Use `POST /api/repositories/{repository_id}/retry` to requeue a job whose worker is no longer active; it preserves the previous completed index until the new attempt succeeds. Parsing progress is checkpointed during the file loop. If the API restarts while a job is paused, Resume safely rebuilds the index from the start. `DELETE /api/repositories/{repository_id}` removes the repository, its jobs, documents, chunks, embeddings, dependency records, and evaluation history. If indexing is active, the worker stops at its next checkpoint; an in-flight Git or OpenAI request may finish first. These management endpoints have no authentication, so keep the API on a trusted network.

### Ask a question

`POST /api/repositories/{repository_id}/query`

```json
{
  "question": "Why does refreshToken() return a 401 error?",
  "token_budget": 6000,
  "mode": "normal"
}
```

Normal mode runs Experiment 3 only. It returns the answer, root cause, source citations, confidence, evidence sufficiency, retrieved/selected IDs, retrieval and generation timing, retrieval iterations, and token usage. The repository must be indexed first.

Set `mode` to `evaluation` to run all three strategies independently and persist a side-by-side evaluation run. Optional `ground_truth_chunk_ids` or `expected_relevant_file_ranges` enable retrieval precision/recall. Exact expected answer facts are stored as evaluation metadata; they are not automatically scored as correctness.

### Persistent conversations and adaptive context (Phases 1–11)

All conversation routes require an indexed repository. Create a normal chat with one approach or a comparison chat with three isolated approach histories:

- `POST /api/conversations` — `{ "repository_id": "<uuid>", "mode": "normal", "approach": "experiment_3", "token_budget": 6000 }`. Use `mode: "comparison"` to create all three branches.
- `GET /api/repositories/{repository_id}/conversations` — list conversations for a repository.
- `GET /api/conversations/{conversation_id}` — load conversation turns and saved responses.
- `PATCH /api/conversations/{conversation_id}` — rename with `{ "title": "..." }`.
- `DELETE /api/conversations/{conversation_id}` — delete conversation, turns, and usage data.
- `POST /api/conversations/{conversation_id}/turns` — submit `{ "question": "...", "token_budget": 6000, "idempotency_key": "<unique-key>" }`.
- `GET /api/conversations/{conversation_id}/turns/{turn_number}` — retrieve one turn.
- `GET /api/conversations/{conversation_id}/metrics` — cumulative token, latency, cost, failure, and API-call information.

Traditional RAG includes the full preceding history and reports an explicit failure if the prompt cannot fit its budget. Hybrid RAG and conversational Complete CodePilot use the latest four whole turns by default (`CONVERSATION_SLIDING_WINDOW_TURNS`, configurable from 1 to 50) and can retrieve up to three older relevant turns from a semantic memory index. Memories are isolated by conversation, repository, and approach; the minimum cosine similarity defaults to 0.45. Long memory text is stored as a bounded excerpt (`CONVERSATION_MEMORY_MAX_CHARS=4000`) and marked as truncated. Memories are passed as conversational context, never as repository evidence or citations. Ask CodePilot exposes retrieved memory turns, similarity, source commit, indexing/retrieval status, and latency. Memory embedding calls are recorded and priced in the existing usage ledger. Configure `CONVERSATION_MEMORY_TOP_K` and `CONVERSATION_MEMORY_MIN_SIMILARITY` to tune retrieval.

In conversational Complete CodePilot, a deterministic check skips rewriting for self-contained questions and topic changes; clear follow-ups are rewritten into a standalone repository retrieval query. The original question remains the one sent for answer generation. Ask CodePilot exposes the original question, retrieval query, rewrite status, reason, token usage, and latency. Rewrite calls and their cost are recorded separately; if rewriting fails or the history exceeds its input limit, the original query is used and the fallback is shown. Set `CONVERSATION_QUERY_REWRITE_INPUT_TOKEN_LIMIT` to configure the rewriter input cap (default 4000 estimated tokens). Query rewriting is not used by the two baselines or the single-turn Evaluation page. Older conversation turns can be summarized incrementally with source role/turn/quote validation. Complete CodePilot can deduplicate exact conversation messages and repeated code within the same file, allocate a question-aware history budget, and reuse exact repeated standalone retrieval only when the conversation branch, repository commit, and all active chunk IDs match. The Ask CodePilot form exposes six ablation presets for new Complete CodePilot conversations: disable rewrite, memory, summary, history dedup, dynamic allocation (fixed window), or repository evidence reuse. An exploratory repeated ablation study and its limitations are in [`docs/PHASE_11_ABLATION_RESULTS.md`](docs/PHASE_11_ABLATION_RESULTS.md); it does not establish an answer-quality improvement. Stage traces and component token estimates are shown alongside persisted provider usage and estimated costs. Comparison calls run in sequence; the Ask CodePilot screen refreshes the persisted turn while the request is running so one completed approach can appear while the others continue. Provider usage is shown per recorded call, and unpriced/unknown costs remain `N/A`.

Evaluation mode is intended for development and research. Authentication is out of scope, so do not expose evaluation endpoints publicly without access controls.

## Database overview

- `repositories`: GitHub identity, branch, current commit and status.
- `documents`: source content and hash for each indexed Python file.
- `code_chunks`: hierarchy, symbol metadata, source ranges and FTS index.
- `embeddings`: fixed 1536-dimension vectors, model metadata and HNSW cosine index.
- `dependencies`: resolved and unresolved local static edges.
- `ingestion_jobs`: ingestion progress and errors.
- `evaluation_runs` and `experiment_results`: historical three-way query comparisons and per-strategy metrics.
- `conversations`, `conversation_threads`, `conversation_turns`, `conversation_messages`, and `conversation_usage_records`: persistent chat state, independent approach responses, turn metrics, and stage-wise API-call records.

## Tests

Install `requirements.txt`, then run:

```sh
python -m pytest
```

Unit tests mock embedding and answer clients and do not require an OpenAI key. Retrieval/API integration tests require the declared Python dependencies and a PostgreSQL database with pgvector. Test fixtures under `tests/fixtures/synthetic_repo` are deliberately small and are not performance benchmarks.

## Evaluation methodology

Evaluation mode runs the same repository commit, exact question, chat model, output settings and total context budget through three isolated paths in deterministic order:

1. **Experiment 1 — Traditional Top-K:** semantic retrieval only, top-K by cosine similarity, deterministic relevance-order budget fit. No keyword search, RRF, dependency expansion, sufficiency checking, adaptive retrieval or MMR.
2. **Experiment 2 — Hybrid + Weighted Ranking:** keyword and semantic search, RRF, weighted ranking, deterministic relevance-order budget fit. No dependency expansion, sufficiency checking, adaptive retrieval or MMR.
3. **Experiment 3 — Complete CodePilot:** hybrid ranking, dependency and semantic expansion where available, rule-first/LLM-fallback sufficiency, bounded adaptive retrieval, MMR, dependency coverage, hierarchy-aware selection and token budgeting.

All strategies share one cached query embedding within an evaluation run when the configured embedding model and question are identical. They do not share retrieved chunks, assessments or selected contexts. Experiment results are committed as each strategy finishes; a failure is stored without preventing later strategies. Re-running a question creates a new historical run.

Precision is relevant retrieved chunks divided by retrieved chunks. Recall is relevant retrieved chunks divided by expected relevant chunks. When chunk labels are unavailable, expected file/line ranges are matched against overlapping retrieved ranges. Without ground truth, these metrics are null. Correctness scoring is not automated; expected facts and reference answers are retained for human review.

Token counts use API usage metadata when available and otherwise the documented UTF-8 byte estimate. The recorded answer-token metrics do not include unreported token usage from a sufficiency-checker call. API cost is null unless a pricing rate table is configured; a pricing identifier alone is not a rate table. Indexing-time embeddings, shared query embeddings and chat generation are separate cost categories. No cost is fabricated.

### One-query evaluation

Send `mode: "evaluation"` to the repository query endpoint. The response includes one result per experiment, per-query metric comparison, shared query-embedding call count, commit SHA, timing and token usage. If ground-truth chunk IDs are supplied, precision/recall are computed in the response and persisted.

### Dataset evaluation

Create a JSON array at `EVALUATION_DATASET_PATH` (default `./evaluation_dataset.json`):

```json
[
  {
    "question_id": "auth-001",
    "repository_id": "00000000-0000-0000-0000-000000000000",
    "commit_sha": "0123456789abcdef0123456789abcdef01234567",
    "question": "Why does refreshToken() return 401?",
    "expected_relevant_chunk_ids": [],
    "expected_relevant_file_ranges": [
      {"file_path":"app/auth/token.py","start_line":20,"end_line":45}
    ],
    "expected_answer_facts": ["The token expiry check rejects the refresh token."],
    "reference_answer": null,
    "category": "authentication",
    "difficulty": "medium"
  }
]
```

The repository must already be indexed at the exact `commit_sha`. Run the full file or select stable question IDs:

```sh
python scripts/run_evaluation_dataset.py evaluation_dataset.json evaluation-results/run.json
python scripts/run_evaluation_dataset.py evaluation_dataset.json evaluation-results/selected.csv --question-id auth-001
```

The runner preserves each query as a new database run and exports raw JSON/CSV plus a `.summary.json` file with mean, median and population standard deviation over available metrics. Regressions and failed runs stay visible. Synthetic fixture outcomes are never presented as production results.

## Configuration highlights

`DEFAULT_TOKEN_BUDGET` is the total query context budget. `EVALUATION_OUTPUT_TOKEN_LIMIT` reserves answer tokens. `MAX_RETRIEVAL_ITERATIONS` defaults to three, `RRF_K` to 60, Experiment 1 top-K to 8, and Experiment 2 candidate limit to 20. Experiment 2 weights are JSON in `EXPERIMENT2_RANKING_WEIGHTS` and default to RRF 0.55, symbol match 0.25, query-term relevance 0.15 and code importance 0.05. Conversation history uses `CONVERSATION_SLIDING_WINDOW_TURNS=4`; semantic memory uses `CONVERSATION_MEMORY_TOP_K=3`, `CONVERSATION_MEMORY_MIN_SIMILARITY=0.45`, and `CONVERSATION_MEMORY_MAX_CHARS=4000`. `CONVERSATION_QUERY_REWRITE_INPUT_TOKEN_LIMIT=4000` sets the Complete CodePilot rewrite guard. Context token counts use a deterministic 4-UTF-8-bytes-per-token estimate where provider usage is unavailable.

### Current limitations

- Python repositories only; no authentication, multi-user ownership, incremental indexing, webhooks, Redis or Celery.
- Ingestion uses in-process background tasks and can be interrupted by a restart.
- PostgreSQL with pgvector and OpenAI credentials are needed for live indexing and query generation. Pure unit tests use mocks.
- Evaluation precision and recall can be calculated at file level when expected relevant repo-relative file paths are supplied; API clients may also submit expected chunk IDs or line ranges.
- Evaluation API costs are estimates from configured per-million-token rates. Conversation analytics aggregate persisted usage for auxiliary and answer calls, count shared calls once, and report N/A if any billable usage or price is unknown. Prompt component token categories are estimates; provider call totals are preferred when present.
- Conversation cost estimates are based on persisted stage-wise provider usage or marked estimates. If a call fails before usage is returned, the affected total can be unavailable; a pricing identifier by itself is not treated as a bill.
- Conversation execution is synchronous with polling and has no durable job queue or account ownership. Exact-query evidence reuse is limited to unchanged full commits and active chunk IDs; partial file-level invalidation is not available. Context allocation uses deterministic intent heuristics and has not been experimentally calibrated.
- Evaluation is a research tool; correctness labels need human review. No accuracy or cost savings are claimed.
- This deployment has no authentication and should remain on a trusted network until access controls are added.


## Multi-turn experiment runner

Run the provided API-backed scenario (requires a healthy local API, a completed repository matching the scenario UUID, and provider credentials):

```sh
.venv/bin/python scripts/run_conversation_experiment.py datasets/conversations/context_followups.json
```

Each run exports raw JSON and CSV under `evaluation_runs/`. To summarize repeat runs descriptively:

```sh
.venv/bin/python scripts/analyze_conversation_runs.py evaluation_runs/*/metrics.csv --output evaluation_runs/repeat-summary.json
```

Supply `expected_relevant_files` in a turn or scenario to compute precision/recall/F1 over unique normalized **cited file paths**. Without labels, metrics are `N/A`; this runner does not currently score retrieved/ranked/selected file candidates or human answer quality. Repeat summaries are descriptive, not significance tests.

### Repeated Complete CodePilot ablations

Phase 11 compares the full pipeline with one component removed at a time. The protocol and rating definitions are in [`docs/ABLATION_PROTOCOL.md`](docs/ABLATION_PROTOCOL.md). Inspect the randomized run plan without making API calls:

```sh
.venv/bin/python scripts/run_ablation_study.py datasets/conversations/context_followups.json --replicates 3 --seed 42 --dry-run
```

After checking provider configuration and the planned call volume, run all seven conditions (full plus six ablations):

```sh
.venv/bin/python scripts/run_ablation_study.py datasets/conversations/context_followups.json --replicates 3 --seed 42
```

The default is 21 scenario runs and 210 turn submissions, plus provider calls inside each turn. Each condition uses a new Complete CodePilot conversation; conditions are shuffled within each replicate. Exports include a manifest, raw API responses, metrics, and a blank human-rating CSV. The analyzer accepts both metrics and filled rating CSVs and reports condition summaries plus paired differences from `full`; it does not claim statistical significance. A completed study still needs independent file labels and reviewer scores for quality conclusions.
