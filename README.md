<div align="center">

# CodePilot AI

### Cost-Aware Adaptive Repository Intelligence & Conversational Context Optimization

**Explore a codebase, retrieve evidence, and carry only useful context into the next turn.**

[![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-API-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![pgvector](https://img.shields.io/badge/pgvector-vector%20search-4169E1)](https://github.com/pgvector/pgvector)
[![OpenAI](https://img.shields.io/badge/OpenAI-embeddings%20%26%20generation-412991?logo=openai&logoColor=white)](https://platform.openai.com/docs/)
[![Tree--sitter](https://img.shields.io/badge/Tree--sitter-Python%20parsing-2F7D95)](https://tree-sitter.github.io/tree-sitter/)
[![SQLAlchemy](https://img.shields.io/badge/SQLAlchemy-ORM-D71F00?logo=sqlalchemy&logoColor=white)](https://www.sqlalchemy.org/)
[![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)](https://docs.docker.com/compose/)
[![React](https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=20232A)](https://react.dev/)
[![TypeScript](https://img.shields.io/badge/TypeScript-5.6-3178C6?logo=typescript&logoColor=white)](https://www.typescriptlang.org/)

[Overview](#overview) · [Features](#capabilities) · [Architecture](#system-architecture) · [Algorithms](#retrieval-and-context-algorithms) · [Experiments](#research-and-experiments) · [Getting Started](#getting-started)

</div>

---

## Overview

CodePilot AI is a repository question-answering and conversational context research project. It indexes public GitHub repositories, parses Python source into syntax-aware chunks, retrieves code with lexical and semantic search, and generates answers tied to selected source evidence. Persistent conversations add follow-up query rewriting, scoped historical memory, summaries, context allocation, and usage tracking.

Large repositories are difficult to navigate because useful behavior spans files, symbols, and dependencies. Long developer conversations add another challenge: sending every prior turn can consume context, while retaining only a fixed recent window can lose relevant decisions. CodePilot implements and compares retrieval and memory strategies to study these trade-offs.

> **Research principle** · Retrieve what is necessary, preserve what is relevant, and avoid processing redundant context.

The project does not assume that adaptive retrieval always improves answer quality or reduces tokens, latency, or cost. Those outcomes require controlled runs, labels, and human review; the measurements currently available are described in [Evaluation and results](#evaluation-and-results).

## Capabilities

<table>
<tr>
<td width="50%"><strong>Repository intelligence</strong><br />Public GitHub ingestion · Tree-sitter and Python AST parsing · hierarchical module/class/function chunks · static dependency edges · OpenAI embeddings</td>
<td width="50%"><strong>Evidence retrieval</strong><br />PostgreSQL full-text search · pgvector cosine search · Reciprocal Rank Fusion · weighted code ranking · bounded dependency expansion</td>
</tr>
<tr>
<td><strong>Context optimization</strong><br />Rule-first evidence sufficiency · adaptive retrieval · Maximal Marginal Relevance selection · token-budget-aware evidence · citation validation</td>
<td><strong>Conversational context</strong><br />Persistent strategy-specific threads · follow-up rewriting · semantic older-turn memory · versioned summaries · exact-history deduplication · turn-level usage and cost ledger</td>
</tr>
</table>

### What is implemented

- **Indexing:** repository ingestion, file filtering, parsing, chunk creation, dependency extraction, embedding generation, and PostgreSQL persistence are connected in the indexing pipeline.
- **Single-turn retrieval:** three query strategies are implemented: semantic Top-K, hybrid retrieval with weighted ranking, and the complete adaptive pipeline.
- **Conversation:** three isolated branches persist their own message histories. Hybrid and Complete use a recent-turn window and may retrieve older semantic memories; Complete additionally applies query rewriting and dynamic history allocation.
- **Evaluation:** single-turn evaluation runs all three query strategies on the same question. Scenario runners export multi-turn traces and file-level scores when expected paths are supplied. Ablation presets are available for the Complete conversation strategy.
- **Accounting:** provider usage is recorded where returned; token estimates and configured-rate API cost are labelled estimates. Shared query embeddings in a single-turn comparison are accounted for once.

---

## System architecture

### Repository indexing

```mermaid
flowchart LR
    D[Developer] --> UI[React and TypeScript UI]
    UI --> API[FastAPI routes]
    API --> ING[Repository ingestion]
    GH[Public GitHub repository] --> ING
    ING --> DISC[File discovery and filtering]
    DISC --> PARSE[Tree-sitter structure plus Python AST enrichment]
    PARSE --> CHUNK[Hierarchical semantic chunks]
    CHUNK --> DEP[Static dependency extraction]
    CHUNK --> EMB[OpenAI embedding batches]
    ING --> DB[(PostgreSQL and pgvector)]
    CHUNK --> DB
    DEP --> DB
    EMB --> DB
    DB --> API
```

The current ingestion allowlist indexes **Python (`.py`) source files** plus selected project files (`README.md`, `requirements.txt`, and `pyproject.toml`). Tree-sitter C++ is a dependency, but C++ is not in the active file allowlist. The API records the checked-out commit SHA. Indexing replaces a repository snapshot; content hashes are stored, but incremental indexing is not currently implemented.

### Query processing

```mermaid
flowchart TD
    Q[Developer question] --> MODE{Selected strategy}
    MODE -->|Traditional| SEM[Repository-scoped semantic Top-K]
    MODE -->|Hybrid| HYB[Keyword plus semantic retrieval]
    MODE -->|Complete| ADAPT[Adaptive retrieval orchestrator]
    HYB --> FUSE[Reciprocal Rank Fusion]
    FUSE --> RANK[Weighted ranking]
    ADAPT --> HYB
    ADAPT --> SUFF[Rule-first sufficiency check]
    SUFF -->|Insufficient and limits allow| EXPAND[Additional retrieval and dependency expansion]
    EXPAND --> SUFF
    SUFF -->|Sufficient, uncertain, or stopped| RANK
    SEM --> SELECT[Token-budgeted context selection]
    RANK --> SELECT
    SELECT --> MMR[MMR diversity selection in Complete]
    MMR --> GEN[LLM answer generation]
    SELECT --> GEN
    GEN --> VALID[Validate citations against selected evidence]
    VALID --> OUT[Answer with source paths and line spans]
```

For Complete CodePilot, initial retrieval counts as iteration one. Further retrieval stops when evidence is sufficient, the configured maximum of **3 iterations** is reached, the estimated context-token budget is exhausted, or no new candidates are found. When evidence is insufficient, the system can abstain or qualify its answer rather than treating conversation memory as repository proof. The rule-based sufficiency check can use a structured LLM fallback when configured and needed.

### Conversational context

Repository evidence and conversation history are separate sources. Conversation memories and summaries can help resolve a follow-up, but the answer's repository citations must come from indexed, selected code chunks.

```mermaid
flowchart LR
    Q[New turn] --> LOAD[Load strategy-specific thread]
    LOAD --> DEP{Follow-up depends on earlier context?}
    DEP -->|Yes| HIST[Recent whole turns]
    DEP -->|Yes, Hybrid or Complete| MEM[Retrieve scoped semantic older-turn memories]
    HIST --> SUM{Hybrid or Complete and summary eligible?}
    MEM --> SUM
    SUM -->|Eligible| SUMMARY[Update or load validated versioned summary]
    SUM -->|Not eligible| CTX[Construct conversation context]
    SUMMARY --> CTX
    HIST --> CTX
    MEM --> CTX
    DEP -->|No| CTX
    CTX --> ALLOC{Complete strategy?}
    ALLOC -->|Yes| DEDUP[Deduplicate and allocate conversation tokens]
    ALLOC -->|No| RETAIN[Use strategy history policy]
    DEDUP --> REWRITE[Rewrite retrieval query when useful]
    RETAIN --> REWRITE
    REWRITE --> CACHE[Check exact-query evidence reuse policy]
    CACHE --> RET[Repository retrieval pipeline]
    RET --> BUILD[Combine current repository evidence and permitted conversation context]
    BUILD --> ANSWER[Generate answer and validate repository citations]
    ANSWER --> SAVE[Persist turn, branch messages, evidence, stage usage]
    SAVE --> METRICS[Per-turn and conversation usage metrics]
```

Some stages are conditional. For example, rewriting runs only in the Complete strategy; semantic memory and summaries are limited to Hybrid and Complete; exact-query evidence reuse is considered for standalone questions and validated against the repository commit and active chunks. The dynamic conversation allocator applies to Complete CodePilot, not to all three branches.

### Database architecture

The schema has repository-index entities and persistent conversation/evaluation entities. The following Mermaid diagram summarizes the current ORM foreign-key relationships; the full schema remains in the SQLAlchemy models and migrations.

```mermaid
erDiagram
    repositories ||--o{ documents : indexes
    repositories ||--o{ ingestion_jobs : tracks
    repositories ||--o{ code_chunks : scopes
    repositories ||--o{ evaluation_runs : evaluates
    repositories ||--o{ conversations : hosts
    documents ||--o{ code_chunks : contains
    code_chunks ||--o| embeddings : vector
    code_chunks ||--o{ dependencies : source
    code_chunks o|--o{ dependencies : target
    code_chunks o|--o{ code_chunks : parent
    evaluation_runs ||--o{ experiment_results : records
    conversations ||--o{ conversation_threads : branches
    conversations ||--o{ conversation_turns : records
    conversation_threads ||--o{ conversation_messages : contains
    conversation_turns ||--o{ conversation_messages : produces
    conversation_turns ||--o{ conversation_usage_records : accounts
    conversation_messages o|--o{ conversation_usage_records : details
    conversations ||--o{ conversation_memories : scopes
    repositories ||--o{ conversation_memories : grounds
    conversation_turns ||--o{ conversation_memories : source
    conversations ||--o{ conversation_summaries : versions
```

<details>
<summary>What the principal tables store</summary>

| Entity | Responsibility |
|---|---|
| `repositories`, `ingestion_jobs` | Repository identity and ingestion lifecycle/progress. |
| `documents`, `code_chunks`, `dependencies`, `embeddings` | Parsed source files, hierarchical chunks, static edges, and 1,536-dimensional vectors. |
| `evaluation_runs`, `experiment_results` | Evaluation snapshot, configuration, per-strategy answer, evidence, metrics, and errors. |
| `conversations`, `conversation_threads`, `conversation_turns`, `conversation_messages` | Conversation metadata, strategy branches, ordered questions, and branch-specific answers. |
| `conversation_memories`, `conversation_summaries` | Scoped embedded historical turn summaries and immutable versioned summary records. |
| `conversation_usage_records` | Per-stage provider/model usage, attempts, estimated cost, latency, and request metadata. |

</details>

### Use cases

```mermaid
flowchart LR
    Dev[Developer] --> Index[Submit and manage an index]
    Dev --> Ask[Ask about indexed code]
    Ask --> Evidence[Inspect file and line evidence]
    Eval[Evaluator] --> Compare[Compare retrieval strategies]
    subgraph CodePilot AI
        Index
        Ask
        Evidence
        Compare
    end
```

---

## Repository intelligence pipeline

### Ingestion and parsing

The indexing endpoint validates and normalizes a public GitHub URL, clones the requested branch, discovers files within configured limits, and schedules an in-process FastAPI background task. The job records its stage, current file, counters, and final commit. The worker isolates parsing per file with a timeout so one problematic file does not have to block the entire parser run. Because the job runner is in-process, a process restart can interrupt active work; retry/resume endpoints are provided.

Tree-sitter extracts Python declarations and import structure; Python's AST enriches those nodes with docstrings, parameters, base classes, calls, and class references. Parser records include source locations and byte ranges. Structured parsing makes it possible to retain code boundaries and symbol metadata that arbitrary fixed-size text splitting would lose.

### Hierarchical chunks

```text
Repository
└── Module
    ├── Function
    │   ├── Function subchunk (when oversized)
    │   └── Function subchunk
    └── Class
        └── Method / nested function
```

The chunker creates module, class, function, and `function_subchunk` records with file paths, line/byte spans, symbol metadata, and parent IDs. Functions longer than **80 lines** are considered for subchunking. Their top-level AST body statements are grouped toward a **40-line target**; statements are not split, and a subchunk is created only when grouping produces multiple groups. Parent/child containment is retained for retrieval and context selection.

### Static dependency analysis

The dependency service attempts to resolve repository-local imports, calls, method calls, inheritance, and class references. Resolved links point from a source chunk to a target chunk; unresolved references are retained as unresolved edges where applicable. This is a bounded **static** approximation, not a complete runtime call graph: dynamic dispatch, reflection, generated code, and runtime-dependent behavior may not resolve.

Complete retrieval expands dependencies to at most **depth 2** and **10 additional chunks** by default, with a **0.7 depth-decay** factor. These are configuration values, not claims about measured retrieval quality.

### Embeddings and storage

CodePilot uses OpenAI `text-embedding-3-small` embeddings with **1,536 dimensions**, stores vectors in PostgreSQL through pgvector, and uses cosine distance for semantic retrieval. Embedding text is enriched with repository/file/symbol/type and related structural metadata in addition to source code. The HNSW cosine index is declared on the embedding column. Embedding batches default to 64 items; provider limits and retries are configurable.

---

## Retrieval and context algorithms

### Hybrid retrieval

Keyword retrieval uses PostgreSQL `websearch_to_tsquery`, `to_tsvector`, and `ts_rank_cd`, with symbol and class-name matches. Semantic retrieval embeds the query and searches repository-scoped vectors by cosine distance. Candidate lists are fused by rank; the implementation does **not** use BM25.

### Reciprocal Rank Fusion

RRF combines ordinal positions from keyword and semantic search rather than comparing their differently scaled raw scores:

\[
\operatorname{RRF}(d)=\sum_{r \in R}\frac{1}{k+\operatorname{rank}_{r}(d)}
\]

The configured default is **`k = 60`**. A chunk absent from a result list contributes no term for that list.

### Weighted code ranking

The Hybrid ranker normalizes each candidate's RRF score by the maximum RRF in that candidate set, then combines it with symbol overlap, query-term coverage, and a structural importance prior:

\[
S(d)=0.55\,RRF_{norm}(d)+0.25\,SymbolMatch(d)+0.15\,QueryRelevance(d)+0.05\,CodeImportance(d)
\]

| Signal | Default weight | Implementation |
|---|---:|---|
| Normalized RRF | 0.55 | Candidate RRF divided by the strongest candidate RRF. |
| Symbol-name match | 0.25 | Query identifier-token overlap with symbol and class names. |
| Query relevance | 0.15 | Query-token coverage across symbol, class, module, path, and source. |
| Code importance | 0.05 | Type prior: function 1.0, subchunk 0.85, class 0.75, module 0.55, otherwise 0.5. |

These values are configurable. They describe current defaults, not learned coefficients or empirically optimized weights.

### Adaptive retrieval and sufficiency

Complete CodePilot begins with hybrid retrieval, assesses whether the candidates address the requested symbols/files and requested behavior, and may fetch additional evidence or expand dependencies. The checker is rule-first with an optional structured LLM fallback. Retrieval is bounded by the iteration, candidate token, and no-new-evidence stop conditions shown above. The code-size estimate used inside adaptive retrieval is based on approximately four UTF-8 bytes per token; this is not provider-reported usage.

### MMR and token-aware selection

The Complete pipeline uses Maximal Marginal Relevance to balance upstream relevance with diversity. Relevance uses the normalized final ranking score; redundancy is estimated with cosine similarity over identifier/code term-count vectors because the retrieval records do not retain candidate vectors for this step. A selected dependency type can earn a small coverage bonus, and parent/child links can receive a hierarchy bonus.

The default trade-off parameter is **`λ = 0.72`**:

\[
MMR(d)=\lambda\,Relevance(d)-(1-\lambda)\,Redundancy(d)+CoverageBonus(d)+HierarchyBonus(d)
\]

Selection respects an answer-context budget after reserving system instructions, the question, and output tokens. It removes exact duplicate source text within the same file and selects whole chunks that fit; it does not claim to measure actual provider tokenizer counts during this selection step.

### Grounded generation

The answer generator receives selected repository evidence and emits file/line citations with quoted source. Validation checks that cited chunks were selected and that quotes match selected source; invalid citations trigger a retry and can result in a rejected response. This guards citation membership and quote fidelity, but does not establish that every generated inference is complete or correct. Conversation history, summaries, and semantic memories are not repository citations.

---

## Adaptive conversational context

Conversation state is persisted per repository. In comparison mode, each strategy has an independent thread, so one branch cannot borrow another branch's answers as its history. A follow-up such as “Which function validates the token?” can use earlier conversation context to resolve what “the token” refers to, while source facts still have to be retrieved from the repository.

An illustrative sequence might be:

1. “How does the authentication system work?”
2. “Which function validates the token?”
3. “What happens when the token expires?”
4. “How could we optimize this logic?”
5. “Which files would need to change?”

### Conversation strategies

| Strategy | History policy | Repository pipeline | Additional context behavior |
|---|---|---|---|
| Traditional Conversational RAG (`experiment_1`) | Full branch history | Semantic Top-K | No semantic conversation memory, summary, or adaptive allocator. |
| Hybrid Conversational RAG (`experiment_2`) | Recent window (default 4 turns) | Hybrid retrieval and weighted ranking | For dependent turns, may retrieve older semantic memory and update/load summaries. |
| Complete CodePilot Conversational AI (`experiment_3`) | Recent window plus eligible context | Complete adaptive retrieval | May rewrite dependent retrieval query; uses semantic memory and summaries; deduplicates/allocates context; considers validated evidence reuse. |

Retrieval strategy and conversation-memory policy are distinct dimensions. Hybrid does use semantic older-turn memory when a follow-up has eligible older memories; it is not merely a sliding-window baseline.

### Memory and summarization behavior

- **Recent history:** Hybrid and Complete default to the latest four turns. Traditional loads full branch history, subject to the generator's prompt-budget selection behavior.
- **Semantic memory:** For dependent questions, Hybrid and Complete can embed the question/history and retrieve up to three older turn memories scoped to the same conversation, repository, and strategy branch. Default minimum similarity is **0.45**; retrieved memory is capped at **4,000 characters**. This is conversation context, not source-code evidence.
- **Query rewriting:** Complete may rewrite a dependent follow-up into a retrieval-friendly standalone query. The original user question remains the answer-generation question. Rewriting is gated and has a configurable input limit (default **4,000 estimated tokens**).
- **Summaries:** Hybrid and Complete can maintain immutable, versioned summaries of older turns. By default, summarization becomes eligible after at least **4 unsummarized turns** or an older-history estimate reaches **2,400 tokens**; it is skipped for standalone questions. Summary facts retain source-turn references and verbatim quotes checked against the transcript. A summary can still omit nuance, so original conversation records remain persisted.
- **Dynamic allocation:** Complete allocates a fraction of the available conversation-history budget using intent and follow-up heuristics, after reserving the configured system instructions, output budget, and current question. Dependent turns prioritize summary/memory and then recent whole messages; standalone turns retain a smaller history share. This is deterministic heuristic allocation, not a learned policy. Remaining budget is left for repository evidence.
- **Deduplication:** Complete can remove exact duplicate role/content history messages. Context selection also removes identical code within the same file; MMR reduces near-duplicate context heuristically.
- **Evidence reuse:** A prior ranked candidate set may be reused for an exact standalone query only when repository identity, commit SHA, and active chunk IDs still validate. Context-dependent questions skip this cache. A different commit invalidates the reuse.
- **Conditional execution:** Rewriting, older-memory lookup, summarization, and evidence reuse are gated by strategy and question conditions. They are not all called on every turn.

### Usage and cost accounting

The usage ledger records stage, attempt, provider/model, status, reported or estimated input/output tokens, cached input where returned, latency, and configured-rate cost. It aggregates auxiliary calls such as embeddings, memory search, rewriting, summaries, sufficiency checks, and answer generation where they occur. The response also exposes per-turn and conversation metrics.

Provider-reported usage is used where available. When it is unavailable, token estimates are marked as estimates. Dollar amounts are **estimated API costs from configured rates**, not invoice or billing-provider totals; unknown usage/cost remains unavailable rather than zero. A shared query embedding in a single-turn comparison is counted once in the combined evaluation summary.

---

## Research and experiments

CodePilot separates repository question-answering comparisons from multi-turn conversation experiments. Each is a different study with different control conditions and metrics.

### Study A · Single-turn repository retrieval

Evaluation sends one question and repository snapshot through three strategies. The same prompt budget, answer model, temperature, and source commit are intended for the comparison; a shared query embedding can be reused and accounted once.

| Capability | Traditional Top-K | Hybrid + Weighted Ranking | Complete CodePilot |
|---|---|---|---|
| Semantic retrieval | Yes | Yes | Yes |
| PostgreSQL keyword retrieval | — | Yes | Yes |
| RRF fusion | — | Yes | Yes |
| Weighted code ranking | — | Yes | Yes |
| Dependency expansion | — | — | Yes, bounded |
| Evidence sufficiency check | — | — | Yes |
| Adaptive retrieval | — | — | Yes, bounded |
| MMR context selection | — | — | Yes |
| Token-budgeted context | Yes | Yes | Yes |
| Citation/quote validation | Yes | Yes | Yes |

The middle strategy isolates the contribution of lexical search and weighted fusion from the additional dependency, sufficiency, adaptive retrieval, and diversity-selection stages in the Complete pipeline. It is a comparison configuration, not a claim that one strategy is inherently superior.

### Study B · Multi-turn conversational retrieval

Conversation comparisons run three separately persisted branches through the same ordered turns. Retrieval and conversation-history policies are listed separately because, for example, Hybrid combines a recent-turn window with semantic older-memory retrieval.

| Capability | Traditional Conversational RAG | Hybrid Conversational RAG | Complete CodePilot Conversational AI |
|---|---|---|---|
| Repository retrieval | Semantic Top-K | Hybrid plus weighted ranking | Complete adaptive retrieval |
| Full branch history | Yes | — | — |
| Recent window (default 4) | — | Yes | Yes |
| Semantic older-turn memory | — | Conditional | Conditional |
| Follow-up query rewriting | — | — | Conditional |
| Versioned summaries | — | Conditional | Conditional |
| Exact message deduplication | — | — | Yes (unless ablated) |
| Dynamic history allocation | — | — | Yes (unless ablated) |
| Commit-validated evidence reuse | Considered for eligible standalone queries | Considered for eligible standalone queries | Considered for eligible standalone queries |
| Dependency-aware repository retrieval | — | — | Yes |
| Evidence sufficiency and adaptive retrieval | — | — | Yes |
| Per-turn usage/cost records | Yes | Yes | Yes |

These paths compare design configurations, not isolated single factors. Use the ablation protocol below to study individual Complete-pipeline components.

#### Conversation-token illustrations

<p align="center">
  <img src="./docs/assets/tokens-per-turn.png" alt="Conceptual input tokens per conversation turn for full history, sliding window, and adaptive context" width="850" />
</p>
<p align="center"><em>Input tokens per turn</em></p>

<p align="center">
  <img src="./docs/assets/cumulative-token-consumption.png" alt="Conceptual cumulative input token consumption for full history, sliding window, and adaptive context" width="850" />
</p>
<p align="center"><em>Cumulative input token consumption</em></p>

> These graphs show conceptual token-consumption behavior for full-history, sliding-window, and adaptive-context policies; they are not measured CodePilot benchmark results. The labels describe general context policies, not a claim that the implemented Hybrid strategy is a pure sliding window: Hybrid also uses scoped semantic historical memory.

### Ablation study · exploratory results

The stored Phase 11 study ran **7 conditions × 3 randomized replicates = 21 scenario runs**, with the same 10-turn scenario (210 completed turns), repository commit `512514a36aeb40d2ae468dc3bdb7acedcb2d7df2`, `gpt-4o-mini`, and `text-embedding-3-small`. Values below are descriptive means across 30 matched turn observations per condition. Cost uses the recorded pricing configuration and is not a bill.

| Condition | Mean tokens / turn | Estimated cost / turn | Mean server latency |
|---|---:|---:|---:|
| Full pipeline | 4,573.6 | $0.00085380 | 5,923.8 ms |
| Disable query rewriting | 4,574.0 | $0.00080026 | 5,121.5 ms |
| Disable semantic memory | 4,604.2 | $0.00084567 | 5,815.1 ms |
| Disable summaries | 4,625.4 | $0.00080665 | 5,271.3 ms |
| Disable history deduplication | 4,530.6 | $0.00084515 | 5,653.7 ms |
| Fixed window (no dynamic allocation) | 4,604.9 | $0.00084832 | 5,617.7 ms |
| Disable evidence reuse | 4,572.7 | $0.00084847 | 5,812.5 ms |

The valid study's combined estimated API cost was **$0.17545**. Three replicates on one repository and one scenario do not establish general or causal effects. Some ablations used fewer tokens or had lower latency than the full configuration; these results do not show that the removed components are unnecessary. The scenario had no independent expected-file labels or completed reviewer scores, so no answer-quality gain is claimed. Raw manifests, traces, metrics, and reviewer templates are retained under `evaluation_runs/ablations/`.

### Metrics and interpretation

The evaluation code supports retrieval/ranked/selected chunk counts, stage latencies, retrieval iterations, token usage, cached usage, estimated API costs, file-level scores when expected file paths are supplied, and optional human-review fields. The scenario runner normalizes repository-relative paths and deduplicates them before computing cited-file precision, recall, and F1.

Chunk-level precision/recall require independently labelled relevant chunk IDs; file-level labels are **not** converted into chunk ground truth. Human answer correctness, evidence grounding, citation correctness, and appropriate-abstention scores require reviewer input. If labels or ratings are absent, these values are unavailable (`N/A`), not zero. Historical citations and evaluation counts cannot by themselves prove answer quality.

**Reproduction:**

```bash
# Run a single-turn dataset against indexed repositories
./.venv/bin/python scripts/run_evaluation_dataset.py datasets/<dataset>.json <output>.json

# Inspect the conversational ablation plan without calling the provider
./.venv/bin/python scripts/run_ablation_study.py \
  datasets/conversations/context_followups.json --replicates 3 --seed 42 --dry-run

# Run one multi-turn scenario against the local API
./.venv/bin/python scripts/run_conversation_experiment.py \
  datasets/conversations/context_followups.json
```

The repeated ablation study makes 21 runs and 210 turn submissions for the supplied 10-turn scenario, plus any internal provider calls. Review provider settings and budget before running it. The runner exports raw responses, metrics, and blank reviewer-rating templates; it does not generate human quality ratings.

---

## Use cases

- Understand an unfamiliar Python repository and locate the source of a behavior.
- Trace statically detectable imports, calls, class references, and inheritance.
- Ask follow-ups while preserving relevant conversation context.
- Inspect file and line citations alongside a generated answer.
- Compare retrieval/context configurations and review their per-stage accounting.

Illustrative questions (not example outputs):

> “How does a repository indexing job move from clone to embeddings, and where are failures recorded?”
>
> “Which function validates an access token, and what path handles an expired token?”
>
> “How does the query pipeline choose and budget source chunks before answer generation?”

---

## Technology stack

| Layer | Technology | Role |
|---|---|---|
| API | Python 3.12, FastAPI, Pydantic | HTTP routes, validation, and response schemas. |
| Parsing | Tree-sitter Python, Python AST | Syntax structure and semantic enrichment. |
| AI provider | OpenAI API | Embeddings and chat generation/sufficiency tasks. |
| Relational/vector store | PostgreSQL 16, pgvector | Repository, evaluation, conversation, and vector persistence. |
| ORM/migrations | SQLAlchemy, Alembic, psycopg | Data access and schema evolution. |
| Frontend | React, TypeScript, Vite | Repository, question, evaluation, and conversation UI. |
| Local infrastructure | Docker Compose | API and PostgreSQL development services. |
| Tests | pytest | Unit tests and API integration tests. |

---

## Project structure

```text
.
├── app/
│   ├── api/routes/           # Repository, query, and conversation HTTP routes
│   ├── core/                 # Settings and supported-file constants
│   └── services/             # Ingestion, parsing, retrieval, generation, evaluation, memory
├── database/                 # SQLAlchemy base, engine, and sessions
├── datasets/                 # Evaluation and conversational scenarios
├── docs/                     # Research, ablation protocol, and results
├── frontend/                 # React + TypeScript application
├── migrations/               # Alembic revisions
├── models/                   # SQLAlchemy persistence models
├── scripts/                  # Dataset, conversation, and ablation runners/analyzers
├── tests/                    # Unit and API integration tests
├── docker-compose.yml
├── Dockerfile
├── requirements.txt
└── README.md
```

---

## Getting started

### Prerequisites

- Git and Docker with the Docker Compose plugin.
- An OpenAI API key for live embedding and answer generation.
- Node.js and npm only if running the frontend outside Docker.

### Docker Compose quick start

```bash
git clone https://github.com/eshwar004/CodePilot.git
cd CodePilot
cp .env.example .env
```

Add your key to `.env` as `OPENAI_API_KEY`. Change the local PostgreSQL password before using this setup beyond a personal development machine. Then start the API and database:

```bash
docker compose up --build -d
docker compose ps
```

Compose waits for PostgreSQL health, applies `alembic upgrade head`, then starts Uvicorn on port **8000**. The repository includes a backend Dockerfile and database service; the frontend is run separately:

```bash
cd frontend
npm ci
npm run dev
```

Vite listens on port **5173** by default and proxies `/api` and `/health` to `http://localhost:8000` unless `VITE_API_PROXY_TARGET` is set. Open [http://localhost:5173](http://localhost:5173). The API's Swagger UI is at [http://localhost:8000/docs](http://localhost:8000/docs).

To stop the local services while retaining the named database/repository volumes:

```bash
docker compose down
```

<details>
<summary>Run the backend directly with a local Python environment</summary>

Use Python 3.12 and a reachable PostgreSQL instance with the pgvector extension installed. Configure `DATABASE_URL`, `OPENAI_API_KEY`, and other settings in `.env`, then:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

</details>

### Configuration

Copy `.env.example` to `.env`; never commit real credentials. Values below are defaults or safe local examples from the current configuration.

<details>
<summary>Environment variables</summary>

| Variable | Required | Description / default |
|---|---:|---|
| `DATABASE_URL` | Yes | SQLAlchemy PostgreSQL URL; Docker Compose supplies its internal service URL. |
| `OPENAI_API_KEY` | For live AI calls | Provider credential; leave blank only when not invoking provider-backed functionality. |
| `OPENAI_EMBEDDING_MODEL` | No | `text-embedding-3-small`. |
| `OPENAI_CHAT_MODEL` | No | `gpt-4o-mini`. |
| `SQL_ECHO` | No | SQL logging; default `false` in Compose. |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | No | Local Compose database values; use private values outside local development. |
| `MAX_REPOSITORY_SIZE_MB`, `MAX_FILES`, `MAX_FILE_SIZE_MB` | No | Ingestion limits; defaults 500 MB, 5,000 files, 2 MB per file. |
| `CLONE_TIMEOUT_SECONDS`, `PARSER_FILE_TIMEOUT_SECONDS` | No | Defaults 180 and 30 seconds. |
| `DEFAULT_TOKEN_BUDGET`, `EVALUATION_OUTPUT_TOKEN_LIMIT` | No | Default context budget 6,000 in Compose; output reserve 1,200. |
| `MAX_RETRIEVAL_ITERATIONS`, `RRF_K` | No | Defaults 3 and 60. |
| `EXPERIMENT1_TOP_K`, `EXPERIMENT2_CANDIDATE_LIMIT` | No | Defaults 8 and 20. |
| `EXPERIMENT2_RANKING_WEIGHTS` | No | JSON weights for RRF, symbol overlap, query relevance, and code importance. |
| `CONVERSATION_SLIDING_WINDOW_TURNS` | No | Defaults to 4 recent turns. |
| `CONVERSATION_MEMORY_TOP_K`, `CONVERSATION_MEMORY_MIN_SIMILARITY`, `CONVERSATION_MEMORY_MAX_CHARS` | No | Defaults 3, 0.45, and 4,000. |
| `CONVERSATION_SUMMARY_MIN_UNSUMMARIZED_TURNS`, `CONVERSATION_SUMMARY_TRIGGER_TOKENS`, `CONVERSATION_SUMMARY_INPUT_TOKEN_LIMIT` | No | Defaults 4, 2,400, and 12,000. |
| `LLM_PRICING_CONFIG_ID`, `CHAT_*_COST_PER_MILLION_TOKENS`, `EMBEDDING_COST_PER_MILLION_TOKENS` | No | Labels and configured rates used for estimated API cost, not billed amounts. |
| `CODEPILOT_PORT` | No | Compose host port for API; default 8000. |
| `VITE_API_PROXY_TARGET` | No | Frontend dev proxy target; default `http://localhost:8000`. |
| `VITE_API_BASE_URL` | No | Optional API base URL used by the frontend API client. |

</details>

---

## API overview

Interactive OpenAPI documentation is available at `/docs` when the API is running.

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/health` | Health check. |
| `POST` | `/api/repositories/index` | Queue indexing of a public GitHub repository and branch. |
| `GET` | `/api/repositories/{id}/status` | Read latest ingestion progress and current file. |
| `POST` | `/api/repositories/{id}/pause` | Request a pause for active indexing. |
| `POST` | `/api/repositories/{id}/resume` | Resume or restart an interrupted active job. |
| `POST` | `/api/repositories/{id}/retry` | Create a retry job after a previous job is no longer active. |
| `DELETE` | `/api/repositories/{id}` | Delete a repository and its cascaded data. |
| `POST` | `/api/repositories/{id}/query` | Ask a question; select evaluation mode in the request for the three-strategy comparison. |
| `POST` | `/api/conversations` | Create a persistent conversation. |
| `GET` | `/api/repositories/{id}/conversations` | List conversations for a repository. |
| `GET`, `PATCH`, `DELETE` | `/api/conversations/{id}` | Retrieve, rename, or delete a conversation. |
| `POST` | `/api/conversations/{id}/turns` | Submit a turn to its configured strategy branch/branches. |
| `GET` | `/api/conversations/{id}/turns/{turn_number}` | Retrieve a persisted turn. |
| `GET` | `/api/conversations/{id}/metrics` | Read usage and latency metrics. |

The evaluation UI uses the repository query route with evaluation mode; there is no separate evaluation-run HTTP endpoint. Ablations are selected when creating a conversation and are not exposed as a dedicated API route.

<details>
<summary>Example: queue repository indexing</summary>

```bash
curl -X POST http://localhost:8000/api/repositories/index \
  -H 'Content-Type: application/json' \
  -d '{"github_url":"https://github.com/owner/repository","branch":"main"}'
```

</details>

---

## Tests and reproducibility

Run the unit suite from the project root:

```bash
python -m pytest tests/unit
```

The repository also contains API integration tests under `tests/integration/`. They require the corresponding test database/provider mocking setup. Inspect test fixtures before running integration tests against a local environment. Avoid invoking live provider calls unintentionally.

For repeated multi-turn experiments and ablations, preserve the exported manifest, raw responses, metrics, repository commit, seed, provider/model settings, pricing configuration, expected-file labels, and completed reviewer sheets. The current ablation analysis is descriptive; the analyzer does not run significance tests or establish causality. See [`docs/ABLATION_PROTOCOL.md`](docs/ABLATION_PROTOCOL.md) and [`docs/PHASE_11_ABLATION_RESULTS.md`](docs/PHASE_11_ABLATION_RESULTS.md).

---

## Limitations and next steps

### Current limitations

- Repository ingestion currently allows Python source and a small set of project metadata/documentation files, not arbitrary languages or every file type.
- Dependency extraction is static and cannot guarantee runtime call relationships.
- Indexing is a full snapshot rebuild; stored content hashes do not yet enable incremental indexing.
- The ingestion worker runs as an in-process background task. Durable distributed job execution and concurrency/recovery hardening remain future work.
- GitHub ingestion is designed for public repositories; no private-repository authentication flow is documented in the current UI/API.
- OpenAI embeddings and chat behavior depend on external provider availability, rate limits, model changes, and supplied credentials.
- Semantic memory and extractive-validated summaries can miss context or nuance; they are strategy-scoped aids, not substitutes for source evidence.
- Context allocation uses heuristics and approximate token estimates in some stages. It has not been empirically tuned across a broad dataset.
- Citation validation checks selected-chunk membership and quote fidelity, not complete factual correctness.
- The exploratory ablation study covers one repository snapshot and one ten-turn scenario. Independent quality labels and reviewer ratings are still needed.
- Authentication, authorization, multi-tenant isolation, deployment security, and accessibility need a broader production review before exposing a shared deployment.

### Roadmap

| Status | Work |
|---|---|
| Implemented | Python repository indexing, three single-turn strategies, persistent conversation branches, scoped semantic memory, versioned summaries, usage traces, and exploratory ablations. |
| In progress | Curated labelled evaluation scenarios, independent human answer/citation review, repeated multi-repository experiments, and integration/recovery validation. |
| Planned | Broader language support, durable background jobs, incremental snapshots, production authentication/authorization, and expanded operational/accessibility hardening. |

---

## Research and engineering contributions

CodePilot integrates established information-retrieval and language-modeling techniques in a repository-focused workflow. The engineering contribution is the implementation and comparison of this pipeline: syntax-aware hierarchical code units, static dependency metadata, hybrid code retrieval, bounded evidence expansion, diverse token-budgeted context, and branch-specific conversation context policies with observable usage. The project does **not** claim to have invented RAG, RRF, MMR, embeddings, or semantic search.

## Authors and acknowledgements

**Project team**

- Eshwar Boora
- Lalith Siddardh Tulasi
- Palash Das
- Ankur Sinha

**Mentor:** Dr. Azra Nazir · **University:** University of Petroleum and Energy Studies (UPES), Dehradun.

The project builds on the work of the researchers and open-source maintainers listed below. No license is stated here because a repository license file was not verified.

## References

1. Patrick Lewis et al. [Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks](https://arxiv.org/abs/2005.11401). NeurIPS, 2020.
2. Gordon V. Cormack, Charles L. A. Clarke, and Stefan Büttcher. [Reciprocal Rank Fusion outperforms Condorcet and individual Rank Learning Methods](https://doi.org/10.1145/1571941.1572114). SIGIR, 2009.
3. Jaime Carbonell and Jade Goldstein. [The Use of MMR, Diversity-Based Reranking for Reordering Documents and Producing Summaries](https://doi.org/10.1145/290941.291025). SIGIR, 1998.
4. [Tree-sitter documentation](https://tree-sitter.github.io/tree-sitter/).
5. [PostgreSQL text search documentation](https://www.postgresql.org/docs/current/textsearch.html).
6. [pgvector](https://github.com/pgvector/pgvector).

---

<div align="center">

**CodePilot AI** · Repository understanding through adaptive evidence and context

</div>
