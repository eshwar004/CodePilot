# CodePilot AI

**AI-powered code search and repository understanding with token-efficient retrieval.**

CodePilot AI helps developers understand large codebases by retrieving relevant code, identifying dependencies, and providing context-aware answers while minimizing unnecessary LLM token usage and API costs.

Instead of sending an entire repository to an LLM, CodePilot analyzes the developer's query, retrieves relevant code, constructs a focused context, and checks whether the available evidence is sufficient to answer the question.

## Table of Contents

- [Overview](#overview)
- [Key Features](#key-features)
- [System Architecture](#system-architecture)
- [How It Works](#how-it-works)
- [Token Minimization](#token-minimization)
- [Example Use Case](#example-use-case)
- [Technology Stack](#technology-stack)
- [Getting Started](#getting-started)
- [Project Structure](#project-structure)
- [Evaluation Metrics](#evaluation-metrics)
- [Limitations](#limitations)
- [Future Improvements](#future-improvements)

## Overview

Understanding an unfamiliar or large codebase can be time-consuming. Developers often need to trace function calls, identify dependencies, investigate bugs, and understand how different components interact.

Traditional LLM-based approaches may send large amounts of source code to the model, increasing token consumption, latency, and API costs.

CodePilot AI addresses this challenge through **code-aware retrieval and adaptive context selection**.

The system aims to retrieve the minimum sufficient code needed to answer a developer's query while maintaining answer quality and grounding responses in repository evidence.

## Key Features

- **Repository Indexing:** Analyze source code and organize it into searchable units.
- **Structural Code Parsing:** Use Tree-sitter to identify code structures such as functions and classes.
- **Query Analysis:** Determine the intent behind a developer's question.
- **Hybrid Retrieval:** Combine keyword-based and semantic retrieval where appropriate.
- **Context Selection:** Select relevant code while respecting a configurable token budget.
- **Dependency-Aware Retrieval:** Include related functions, classes, and dependencies when necessary.
- **Adaptive Retrieval:** Retrieve additional evidence when the initial context is insufficient.
- **Evidence-Grounded Answers:** Generate responses based on retrieved repository code.
- **Token Minimization:** Avoid sending irrelevant or redundant code to the LLM.

> Feature availability depends on the current implementation. Features that are still under development should be identified accordingly.

## System Architecture

```mermaid
flowchart TD
    A[GitHub Repository] --> B[Repository Ingestion]
    B --> C[Tree-sitter Parser]
    C --> D[Structural Code Chunks]
    D --> E[Embedding Generation]
    D --> F[Keyword Index]
    E --> G[Vector Index]
    F --> H[Retrieval Engine]
    G --> H

    I[Developer Query] --> J[Query Analyzer]
    J --> H

    H --> K[Candidate Code Retrieval]
    K --> L[Context Selection]
    L --> M{Sufficient Evidence?}

    M -- No --> N[Retrieve Additional Context]
    N --> L

    M -- Yes --> O[LLM Answer Generation]
    O --> P[Answer with Code Evidence]
```

The architecture separates repository indexing, query understanding, retrieval, context construction, and answer generation. This separation makes individual components easier to test, optimize, and extend.

## How It Works

### 1. Repository Ingestion

The system accepts a code repository as input and prepares its source files for indexing.

Typical ingestion tasks include:

- Discovering supported source files.
- Excluding irrelevant files and generated artifacts.
- Reading source code.
- Preparing files for structural parsing.

### 2. Structural Code Parsing

Tree-sitter parses source code into meaningful structural units rather than treating the entire file as an undifferentiated text document.

Depending on the language and parser support, these units can include:

- Functions and methods.
- Classes and interfaces.
- Imports and declarations.
- Code blocks and associated metadata.

Structural chunks help preserve meaningful code boundaries and make retrieval more precise.

### 3. Indexing and Embeddings

The parsed code is prepared for retrieval using suitable indexing methods.

**Keyword retrieval** can identify exact function names, identifiers, error messages, and symbols.

**Vector retrieval** can identify code that is semantically related to a natural-language query, even when the wording differs.

A hybrid retrieval strategy can combine these complementary approaches.

### 4. Query Analysis

When a developer submits a question, the Query Analyzer identifies its likely intent and determines what kind of evidence may be required.

Example query categories include:

| Query intent | Example |
|---|---|
| Code discovery | Where is the refresh token validated? |
| Code explanation | What does `refreshToken()` do? |
| Debugging | Why does `refreshToken()` return a 401 error? |
| Architecture exploration | How does authentication work across the repository? |

The query intent can guide retrieval strategy, context size, and dependency exploration.

### 5. Relevant Code Retrieval

The retrieval engine searches indexed code to identify candidate chunks relevant to the query.

Depending on the query and available implementation, retrieval may use keyword search, semantic search, or hybrid search.

The system can then rank candidates and prioritize the most useful evidence.

### 6. Context Selection

The retrieved candidates are not necessarily sent to the LLM immediately.

The context-selection stage aims to choose the most relevant code while considering:

- Query relevance.
- Code dependencies.
- Duplicate or overlapping information.
- Available token budget.
- Whether important evidence is missing.

This helps prevent unrelated code from consuming the model's context window.

### 7. Evidence Sufficiency Check

The system evaluates whether the selected context is sufficient to address the query.

If the evidence is insufficient, it can retrieve additional code, such as a caller, dependency, implementation, or related function.

If the evidence is sufficient, the selected context is passed to the LLM for answer generation.

### 8. Answer Generation

The LLM receives the developer's question and the selected repository context.

The goal is to generate a useful, code-grounded answer without requiring the model to process the entire repository for every query.

## Token Minimization

Token minimization is a central design objective of CodePilot AI.

A straightforward repository-question-answering system may retrieve a large amount of code and send it to the LLM, even when only a small subset is relevant.

CodePilot aims to reduce this overhead through selective and adaptive context construction.

### Token-Minimization Strategies

1. **Structural chunking:** Retrieve meaningful functions and classes instead of arbitrary sections of source files.
2. **Relevance-based selection:** Prioritize code that directly answers the query.
3. **Dependency-aware expansion:** Include related code when understanding the target requires it.
4. **Context deduplication:** Avoid including overlapping or redundant chunks unnecessarily.
5. **Token-budget enforcement:** Keep the selected context within a configurable limit.
6. **Adaptive retrieval:** Expand the context when evidence is insufficient rather than retrieving everything upfront.
7. **Early stopping:** Stop retrieving when sufficient evidence has been collected.

### Adaptive Retrieval Loop

```mermaid
flowchart TD
    A[Developer Query] --> B[Retrieve Initial Candidates]
    B --> C[Rank and Select Code]
    C --> D[Estimate Context Tokens]
    D --> E{Evidence Sufficient?}
    E -- No --> F[Retrieve Missing Dependencies]
    F --> C
    E -- Yes --> G[Generate Answer]
```

The objective is not simply to minimize the number of tokens. It is to minimize unnecessary token usage **without sacrificing answer correctness or essential context**.

A smaller context is not always better: removing a critical dependency can make an answer incomplete or incorrect.

## Example Use Case

Consider a developer investigating the following issue:

**Query:** Why does `refreshToken()` return a 401 error?

A possible retrieval workflow is:

1. Analyze the query and identify it as a debugging question.
2. Search for `refreshToken()` and related authentication code.
3. Retrieve the function implementation and relevant token-validation logic.
4. Check whether the retrieved code explains the error.
5. Retrieve additional dependencies if necessary.
6. Send the selected context to the LLM.
7. Generate an explanation grounded in the available code evidence.

Instead of sending the entire authentication module or repository, the system aims to include only the code needed to investigate the issue.

This example describes the intended workflow; actual behavior depends on the implemented retrieval and sufficiency-checking mechanisms.

## Technology Stack

The project is designed around the following technologies. Confirm the repository's current dependencies before treating every item as implemented.

| Component | Technology | Purpose |
|---|---|---|
| Programming language | Python | Backend and retrieval logic |
| Code parsing | Tree-sitter | Structural source-code analysis |
| Backend API | FastAPI | Expose application functionality |
| Data validation | Pydantic | Validate request and response data |
| Relational database | PostgreSQL | Persist repository metadata and related records |
| Vector search | pgvector | Store and search code embeddings |
| ORM | SQLAlchemy | Database access and modeling |
| Database migrations | Alembic | Manage schema changes |
| Embeddings | Embedding model | Represent code for semantic retrieval |
| Retrieval | BM25, vector search, or hybrid search | Find relevant code |
| LLM | Configured language model | Generate repository-grounded answers |

## Getting Started

### Prerequisites

Before running the project, ensure you have the tools and services required by the current implementation.

- Python.
- Git.
- PostgreSQL with pgvector, if vector persistence is enabled.
- An API key for the configured embedding or language model, if required.

### 1. Clone the Repository

```bash
git clone <repository-url>
cd <repository-directory>
```

Replace the placeholders with the actual repository URL and directory name.

### 2. Create a Virtual Environment

```bash
python -m venv .venv
```

Activate it on macOS or Linux:

```bash
source .venv/bin/activate
```

On Windows:

```bash
.venv\Scripts\activate
```

### 3. Install Dependencies

Use the dependency file maintained by the project:

```bash
pip install -r requirements.txt
```

If the repository uses a different dependency manager, follow its existing configuration instead.

### 4. Configure Environment Variables

Create a `.env` file based on the environment configuration supported by the project.

Example placeholders:

```env
DATABASE_URL=your_database_url
EMBEDDING_API_KEY=your_embedding_api_key
LLM_API_KEY=your_llm_api_key
```

Use only the variables actually required by the application. Never commit API keys, passwords, or other secrets.

### 5. Set Up the Database

If the project uses PostgreSQL and Alembic migrations, configure the database connection and run the migrations using the project's actual setup.

```bash
alembic upgrade head
```

### 6. Run the Application

Start the backend using the application's configured entry point.

For a FastAPI application whose entry point is `app.main:app`, the command would be:

```bash
uvicorn app.main:app --reload
```

Adjust the module path if the repository uses a different entry point.

Refer to the actual application configuration and API documentation for the supported ingestion and query workflows.

## Project Structure

The following is an illustrative logical structure, not a guarantee of the current repository layout.

```text
CodePilot-AI/
├── app/
│   ├── api/                 # API routes
│   ├── ingestion/           # Repository ingestion
│   ├── parsing/             # Structural code parsing
│   ├── indexing/            # Index creation and persistence
│   ├── retrieval/           # Keyword and semantic retrieval
│   ├── query_analysis/      # Query intent analysis
│   ├── context/             # Context selection and token budgeting
│   ├── generation/          # LLM answer generation
│   ├── db/                  # Database models and configuration
│   └── main.py              # Application entry point
├── migrations/              # Database migrations
├── tests/                   # Automated tests
├── requirements.txt         # Python dependencies
├── .env.example             # Environment template
└── README.md
```

Update this tree to match the actual files and modules in the repository.

## Evaluation Metrics

Token minimization should be evaluated alongside retrieval quality and answer correctness.

| Metric | What it measures |
|---|---|
| Input tokens per query | Context size sent to the LLM |
| Estimated API cost | Cost associated with model usage |
| Retrieval precision | How relevant the retrieved code is |
| Retrieval recall | How much of the required evidence is retrieved |
| Answer correctness | Whether the generated answer addresses the question correctly |
| Groundedness | Whether the answer is supported by repository evidence |
| Latency | Time required to process a query |
| Retrieval iterations | Number of retrieval-and-sufficiency cycles |

Where possible, compare CodePilot's adaptive retrieval against a baseline that sends a fixed amount of retrieved code to the LLM.

Measure token usage and answer quality on the same query set. Report actual experimental results rather than assuming that fewer tokens automatically imply better performance.

## Limitations

Potential limitations to consider include:

- Parsing quality depends on supported languages and parser configuration.
- Semantic retrieval may miss exact identifiers or subtle relationships.
- Query classification may select an unsuitable retrieval strategy.
- Dependency expansion can increase latency and token usage.
- Sufficiency checks can stop too early or retrieve more context than necessary.
- LLM-generated answers may still be incorrect despite relevant evidence.
- Token savings and answer quality depend on the repository, query, model, and retrieval configuration.

## Future Improvements

Possible future directions include:

- Improved multi-language repository support.
- More accurate code dependency graphs.
- Incremental indexing when source files change.
- Adaptive retrieval policies based on query intent and evidence quality.
- Better reranking of candidate code chunks.
- Automated evaluation using curated repository questions.
- Token-budget optimization using measured answer quality.
- Retrieval observability, tracing, and cost analysis.
- Support for larger repositories and concurrent queries.

These items should be presented as planned work unless they have already been implemented.

## Project Goal

CodePilot AI explores how code-aware retrieval and adaptive context selection can make LLM-based repository understanding more efficient.

Its central objective is:

**Retrieve the minimum sufficient code needed to answer a developer's question accurately, reducing unnecessary token usage and cost while preserving answer quality.**
