"""In-process background ingestion pipeline with short database transactions."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import logging
from pathlib import Path
import selectors
import subprocess
import sys
import tempfile
from threading import Lock
import time
from uuid import UUID

from sqlalchemy import delete

from app.core.config import settings
from app.schemas import DependencyEdge, Document as SourceDocument
from app.services.dependency_service import DependencyExtractionService
from app.services.embedding_service import EmbeddingService
from app.services.repository_service import RepositoryService
from app.services.semantic_chunking_service import SemanticChunkingService
from database.session import SessionLocal
from models.chunk import CodeChunk
from models.dependency import Dependency
from models.document import Document
from models.embedding import Embedding
from models.ingestion_job import IngestionJob
from models.repository import Repository

logger = logging.getLogger(__name__)
_ACTIVE_JOB_IDS: set[UUID] = set()
_ACTIVE_JOB_IDS_LOCK = Lock()


class IngestionCancelled(Exception):
    """Raised when a repository is deleted while an indexing job is active."""

_STAGE_PROGRESS = {
    "cloning": 5,
    "discovering_files": 15,
    "parsing": 30,
    "chunking": 50,
    "dependency_analysis": 62,
    "generating_embeddings": 78,
    "storing_index": 90,
    "completed": 100,
}


def _set_job_state(
    job_id: UUID,
    stage: str,
    *,
    files_processed: int | None = None,
    files_skipped: int | None = None,
    total_files: int | None = None,
    current_file_path: str | None = None,
    chunks_created: int | None = None,
) -> None:
    while True:
        should_wait = False
        with SessionLocal() as db:
            job = db.get(IngestionJob, job_id, with_for_update=True)
            if job is None or job.status == "cancelled":
                raise IngestionCancelled()
            job.current_stage = stage
            job.progress = _STAGE_PROGRESS[stage]
            if files_processed is not None:
                job.files_processed = files_processed
            if files_skipped is not None:
                job.files_skipped = files_skipped
            if total_files is not None:
                job.total_files = total_files
            job.current_file_path = current_file_path
            if chunks_created is not None:
                job.chunks_created = chunks_created
            if job.status in ("pausing", "paused"):
                job.status = "paused"
                should_wait = True
            else:
                job.status = "completed" if stage == "completed" else "processing"
                if stage == "completed":
                    job.completed_at = datetime.now(timezone.utc)
            db.commit()
        if not should_wait:
            return
        time.sleep(1)


class _ParserWorker:
    """Reuse a parser subprocess and terminate it if a single file exceeds its limit."""

    def __init__(self) -> None:
        self.process: subprocess.Popen[str] | None = None
        self.selector = selectors.DefaultSelector()

    def _start(self) -> None:
        self.process = subprocess.Popen(
            [sys.executable, "-m", "app.services.parser_worker"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            bufsize=1,
        )
        assert self.process.stdout is not None
        self.selector.register(self.process.stdout, selectors.EVENT_READ)

    def _stop(self) -> None:
        if self.process is None:
            return
        if self.process.stdout is not None:
            try:
                self.selector.unregister(self.process.stdout)
            except (KeyError, ValueError):
                pass
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        for stream in (self.process.stdin, self.process.stdout):
            if stream is not None:
                stream.close()
        self.process = None

    def parse(self, document: SourceDocument) -> tuple[SourceDocument | None, str | None]:
        if self.process is None or self.process.poll() is not None:
            self._stop()
            self._start()
        assert self.process is not None
        assert self.process.stdin is not None and self.process.stdout is not None
        try:
            self.process.stdin.write(document.model_dump_json() + "\n")
            self.process.stdin.flush()
            ready = self.selector.select(timeout=settings.parser_file_timeout_seconds)
            if not ready:
                self._stop()
                return None, f"exceeded the {settings.parser_file_timeout_seconds}-second parsing limit"
            output = self.process.stdout.readline()
            if not output:
                return None, "the parser subprocess stopped unexpectedly"
            response = json.loads(output)
            if "error" in response:
                return None, f"the parser reported {response['error']}"
            return SourceDocument.model_validate(response["document"]), None
        except (BrokenPipeError, OSError, ValueError, KeyError, TypeError):
            return None, "the parser subprocess returned invalid output"

    def close(self) -> None:
        if self.process is None:
            self.selector.close()
            return
        if self.process.stdin is not None:
            self.process.stdin.close()
        try:
            self.process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            self.process.terminate()
            try:
                self.process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        if self.process.stdout is not None:
            try:
                self.selector.unregister(self.process.stdout)
            except (KeyError, ValueError):
                pass
            self.process.stdout.close()
        self.process = None
        self.selector.close()

    def __enter__(self) -> "_ParserWorker":
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()


def _persist_index(
    repository_id: UUID,
    commit_sha: str,
    documents: list[SourceDocument],
    chunks: list,
    dependencies: list[DependencyEdge],
    embedded_chunks: list,
) -> None:
    document_rows = [
        Document(
            repository_id=repository_id,
            file_path=doc.path.as_posix(),
            language="python" if doc.path.suffix.lower() == ".py" else "text",
            content=doc.content,
            content_hash=hashlib.sha256(doc.content.encode("utf-8")).hexdigest(),
        )
        for doc in documents
    ]
    vectors_by_chunk_id = {UUID(item.chunk.id): item for item in embedded_chunks}
    chunk_rows: list[CodeChunk] = []
    embeddings: list[Embedding] = []

    with SessionLocal() as db, db.begin():
        repository = db.get(Repository, repository_id)
        if repository is None:
            raise RuntimeError("Repository record disappeared during indexing.")

        # The old snapshot is replaced only after clone, parse, and embedding succeed.
        db.execute(delete(Document).where(Document.repository_id == repository_id))
        db.flush()
        db.add_all(document_rows)
        db.flush()
        document_ids = {row.file_path: row.id for row in document_rows}

        for chunk in chunks:
            file_path = chunk.file_path.as_posix()
            vector_record = vectors_by_chunk_id.get(UUID(chunk.id))
            if vector_record is None:
                raise RuntimeError("An embedding was missing for a generated code chunk.")
            chunk_id = UUID(chunk.id)
            code_row = CodeChunk(
                id=chunk_id,
                repository_id=repository_id,
                document_id=document_ids[file_path],
                parent_chunk_id=UUID(chunk.parent_chunk_id) if chunk.parent_chunk_id else None,
                chunk_type=chunk.chunk_type,
                symbol_name=chunk.symbol_name,
                class_name=chunk.class_name,
                module_name=chunk.module_name,
                file_path=file_path,
                start_line=chunk.start_line,
                end_line=chunk.end_line,
                start_byte=chunk.start_byte,
                end_byte=chunk.end_byte,
                source_code=chunk.code,
                embedding_text=chunk.embedding_text or chunk.code,
            )
            chunk_rows.append(code_row)
            embeddings.append(
                Embedding(
                    chunk_id=chunk_id,
                    embedding=vector_record.embedding,
                    embedding_model=vector_record.embedding_model,
                    embedding_dimension=vector_record.embedding_dimension,
                )
            )

        db.add_all(chunk_rows)
        db.flush()
        db.add_all(
            [
                Dependency(
                    source_chunk_id=UUID(edge.source_chunk_id),
                    target_chunk_id=UUID(edge.target_chunk_id) if edge.target_chunk_id else None,
                    dependency_type=edge.dependency_type,
                    confidence=edge.confidence,
                    resolution_status=edge.resolution_status,
                    unresolved_reference=edge.unresolved_reference,
                )
                for edge in dependencies
            ]
        )
        db.add_all(embeddings)
        repository.commit_sha = commit_sha
        repository.status = "completed"


def is_ingestion_job_running(job_id: UUID) -> bool:
    with _ACTIVE_JOB_IDS_LOCK:
        return job_id in _ACTIVE_JOB_IDS


def run_ingestion_job(job_id: UUID) -> None:
    """Run one job per process; a paused job can be requeued after a restart."""
    with _ACTIVE_JOB_IDS_LOCK:
        if job_id in _ACTIVE_JOB_IDS:
            return
        _ACTIVE_JOB_IDS.add(job_id)
    try:
        _execute_ingestion_job(job_id)
    finally:
        with _ACTIVE_JOB_IDS_LOCK:
            _ACTIVE_JOB_IDS.discard(job_id)


def _execute_ingestion_job(job_id: UUID) -> None:
    """Run clone, discovery, parse, chunk, embedding, and atomic index replacement."""
    current_stage = "cloning"
    try:
        with SessionLocal() as db:
            job = db.get(IngestionJob, job_id)
            if job is None or job.status == "cancelled":
                logger.error("Ingestion job record not found: %s", job_id)
                return
            if job.status in ("failed", "completed"):
                return
            repository_id = job.repository_id
            repository = db.get(Repository, repository_id)
            if repository is None:
                raise RuntimeError("Repository record not found.")
            github_url, branch, repository_name = repository.github_url, repository.branch, repository.name
            if job.started_at is None:
                job.started_at = datetime.now(timezone.utc)
            if job.status not in ("pausing", "paused"):
                repository.status = "processing"
            db.commit()

        _set_job_state(job_id, current_stage)

        settings.repository_storage_path.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(
            prefix="codepilot-", dir=settings.repository_storage_path
        ) as work_dir:
            clone_path = Path(work_dir) / "checkout"
            git_repo = RepositoryService.clone(
                github_url,
                branch,
                clone_path,
                settings.clone_timeout_seconds,
            )
            commit_sha = git_repo.head.commit.hexsha
            RepositoryService.get_repository_size(
                clone_path,
                settings.max_repository_size_mb * 1024 * 1024,
            )

            current_stage = "discovering_files"
            _set_job_state(job_id, current_stage)
            source_files = RepositoryService.get_source_files(clone_path)
            _set_job_state(job_id, current_stage, total_files=len(source_files))

            current_stage = "parsing"
            _set_job_state(job_id, current_stage)
            documents: list[SourceDocument] = []
            files_processed = 0
            files_skipped = 0
            with _ParserWorker() as parser_worker:
                for source_file in source_files:
                    _set_job_state(
                        job_id,
                        current_stage,
                        files_processed=files_processed,
                        files_skipped=files_skipped,
                        total_files=len(source_files),
                        current_file_path=source_file.relative_to(clone_path).as_posix(),
                    )
                    file_documents = RepositoryService.read_file([source_file], clone_path)
                    if not file_documents:
                        files_skipped += 1
                        logger.warning("Skipping unreadable or binary source file %s.", source_file.relative_to(clone_path))
                        continue
                    parsed_document, skip_reason = parser_worker.parse(file_documents[0])
                    if parsed_document is None:
                        files_skipped += 1
                        logger.warning(
                            "Skipping %s because it %s.",
                            file_documents[0].path,
                            skip_reason or "could not be parsed",
                        )
                        continue
                    documents.append(parsed_document)
                    files_processed += 1
            _set_job_state(
                job_id,
                current_stage,
                files_processed=files_processed,
                files_skipped=files_skipped,
                total_files=len(source_files),
                current_file_path=None,
            )

            current_stage = "chunking"
            _set_job_state(job_id, current_stage)
            chunks = SemanticChunkingService().create_chunks(documents)
            _set_job_state(job_id, current_stage, chunks_created=len(chunks))

            current_stage = "dependency_analysis"
            _set_job_state(job_id, current_stage)
            dependencies = DependencyExtractionService().extract(documents, chunks)

            current_stage = "generating_embeddings"
            _set_job_state(job_id, current_stage)
            embedding_service = EmbeddingService()
            embedding_service.enrich_chunks(chunks, documents, dependencies, repository_name)
            embedded_chunks = embedding_service.embed(chunks)

            current_stage = "storing_index"
            _set_job_state(job_id, current_stage)
            _persist_index(repository_id, commit_sha, documents, chunks, dependencies, embedded_chunks)

        current_stage = "completed"
        _set_job_state(job_id, current_stage)
    except IngestionCancelled:
        logger.info("Ingestion job %s stopped because its repository was deleted.", job_id)
    except Exception as exc:
        logger.error("Ingestion failed at stage %s (%s).", current_stage, type(exc).__name__)
        with SessionLocal() as db:
            job = db.get(IngestionJob, job_id)
            if job is not None:
                job.status = "failed"
                job.current_stage = current_stage
                job.error_message = f"Indexing failed during {current_stage}. Check server logs for details."
                job.completed_at = datetime.now(timezone.utc)
                repository = db.get(Repository, job.repository_id)
                if repository is not None:
                    repository.status = "failed"
                db.commit()
