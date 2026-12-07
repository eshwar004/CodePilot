"""Repository indexing and ingestion progress endpoints."""

from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.schemas import (
    IndexRepositoryRequest,
    IngestionStatusResponse,
    RepositoryDeleteResponse,
    RepositoryIndexResponse,
    RepositoryRequest,
)
from app.services.ingestion_orchestrator import is_ingestion_job_running, run_ingestion_job
from app.services.repository_service import RepositoryInputError, RepositoryService
from database.session import get_db
from models.ingestion_job import IngestionJob
from models.repository import Repository

router = APIRouter(prefix="/api/repositories", tags=["repositories"])
legacy_router = APIRouter(tags=["repositories"])
ACTIVE_JOB_STATUSES = ("pending", "processing", "pausing", "paused")


def _status_response(repository_id: UUID, job: IngestionJob) -> IngestionStatusResponse:
    return IngestionStatusResponse(
        repository_id=repository_id,
        ingestion_job_id=job.id,
        status=job.status,
        current_stage=job.current_stage,
        progress=job.progress,
        files_processed=job.files_processed,
        files_skipped=job.files_skipped,
        total_files=job.total_files,
        current_file_path=job.current_file_path,
        chunks_created=job.chunks_created,
        error_message=job.error_message,
    )


def _queue_index(
    github_url: str,
    branch: str,
    background_tasks: BackgroundTasks,
    db: Session,
) -> RepositoryIndexResponse:
    try:
        normalized_url, _owner, repo_name = RepositoryService.normalize_github_url(github_url)
        normalized_branch = RepositoryService.validate_branch(branch)
    except RepositoryInputError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    repository = db.scalar(select(Repository).where(Repository.github_url == normalized_url))
    if repository is None:
        repository = Repository(
            name=repo_name,
            github_url=normalized_url,
            branch=normalized_branch,
            status="pending",
        )
        db.add(repository)
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            repository = db.scalar(select(Repository).where(Repository.github_url == normalized_url))
            if repository is None:
                raise HTTPException(status_code=409, detail="Repository registration conflicted; retry the request.")

    active_job = db.scalar(
        select(IngestionJob)
        .where(IngestionJob.repository_id == repository.id)
        .where(IngestionJob.status.in_(ACTIVE_JOB_STATUSES))
        .order_by(IngestionJob.created_at.desc())
        .limit(1)
    )
    if active_job is not None:
        return RepositoryIndexResponse(
            repository_id=repository.id,
            ingestion_job_id=active_job.id,
            status=active_job.status,
            message="An indexing job is already active for this repository.",
        )
    repository.branch = normalized_branch
    repository.status = "pending"

    job = IngestionJob(repository_id=repository.id, status="pending", current_stage="queued", progress=0)
    db.add(job)
    db.commit()
    db.refresh(job)
    db.refresh(repository)
    background_tasks.add_task(run_ingestion_job, job.id)
    return RepositoryIndexResponse(
        repository_id=repository.id,
        ingestion_job_id=job.id,
        status=job.status,
        message="Repository indexing was queued.",
    )


@router.post("/index", response_model=RepositoryIndexResponse, status_code=status.HTTP_202_ACCEPTED)
def index_repository(
    request: IndexRepositoryRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
) -> RepositoryIndexResponse:
    return _queue_index(request.github_url, request.branch, background_tasks, db)


@legacy_router.post("/clone_repo", response_model=RepositoryIndexResponse, status_code=status.HTTP_202_ACCEPTED)
def legacy_clone_repo(
    request: RepositoryRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
) -> RepositoryIndexResponse:
    """Compatibility path for the original prototype request shape."""
    return _queue_index(request.url, "main", background_tasks, db)


@router.get("/{repository_id}/status", response_model=IngestionStatusResponse)
def get_repository_status(repository_id: UUID, db: Session = Depends(get_db)) -> IngestionStatusResponse:
    repository = db.get(Repository, repository_id)
    if repository is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Repository not found.")
    job = db.scalar(
        select(IngestionJob)
        .where(IngestionJob.repository_id == repository_id)
        .order_by(IngestionJob.created_at.desc())
    )
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No ingestion job exists for this repository.")
    return _status_response(repository_id, job)


@router.post("/{repository_id}/pause", response_model=IngestionStatusResponse)
def pause_repository_indexing(repository_id: UUID, db: Session = Depends(get_db)) -> IngestionStatusResponse:
    repository = db.get(Repository, repository_id)
    if repository is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Repository not found.")
    job = db.scalar(
        select(IngestionJob)
        .where(IngestionJob.repository_id == repository_id)
        .order_by(IngestionJob.created_at.desc())
        .limit(1)
        .with_for_update()
    )
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No ingestion job exists for this repository.")
    if job.status == "pending":
        # The task may not have started yet; a paused pending job is still
        # picked up safely by its already-scheduled worker, or by Resume later.
        job.status = "paused"
        db.commit()
        db.refresh(job)
    elif job.status == "processing":
        job.status = "pausing"
        db.commit()
        db.refresh(job)
    elif job.status not in ("pausing", "paused"):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Only active indexing jobs can be paused.")
    return _status_response(repository_id, job)


@router.post("/{repository_id}/resume", response_model=IngestionStatusResponse)
def resume_repository_indexing(
    repository_id: UUID,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
) -> IngestionStatusResponse:
    repository = db.get(Repository, repository_id)
    if repository is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Repository not found.")
    job = db.scalar(
        select(IngestionJob)
        .where(IngestionJob.repository_id == repository_id)
        .order_by(IngestionJob.created_at.desc())
        .limit(1)
        .with_for_update()
    )
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No ingestion job exists for this repository.")
    if job.status in ("paused", "pausing"):
        job.status = "processing"
        repository.status = "processing"
        db.commit()
        db.refresh(job)
        # If the in-process worker was lost during an API restart, re-run this job.
        # Index replacement is atomic, so rebuilding from the clone is safe.
        if not is_ingestion_job_running(job.id):
            background_tasks.add_task(run_ingestion_job, job.id)
    elif job.status not in ("pending", "processing"):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Only active indexing jobs can be resumed.")
    return _status_response(repository_id, job)


@router.post("/{repository_id}/retry", response_model=RepositoryIndexResponse, status_code=status.HTTP_202_ACCEPTED)
def retry_repository_indexing(
    repository_id: UUID,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
) -> RepositoryIndexResponse:
    repository = db.scalar(
        select(Repository).where(Repository.id == repository_id).with_for_update()
    )
    if repository is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Repository not found.")

    previous_job = db.scalar(
        select(IngestionJob)
        .where(IngestionJob.repository_id == repository_id)
        .order_by(IngestionJob.created_at.desc())
        .limit(1)
        .with_for_update()
    )
    if previous_job is not None and previous_job.status in ACTIVE_JOB_STATUSES:
        if is_ingestion_job_running(previous_job.id):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The indexing worker is still active. Pause it or wait for its current stage before restarting.",
            )
        previous_job.status = "failed"
        previous_job.error_message = "The previous indexing worker was no longer active; a retry was started."
        previous_job.completed_at = datetime.now(timezone.utc)

    repository.status = "pending"
    job = IngestionJob(repository_id=repository_id, status="pending", current_stage="queued", progress=0)
    db.add(job)
    db.commit()
    db.refresh(job)
    background_tasks.add_task(run_ingestion_job, job.id)
    return RepositoryIndexResponse(
        repository_id=repository_id,
        ingestion_job_id=job.id,
        status=job.status,
        message="A new indexing attempt was queued. Any previous completed index is preserved until this attempt succeeds.",
    )


@router.delete("/{repository_id}", response_model=RepositoryDeleteResponse)
def delete_repository(repository_id: UUID, db: Session = Depends(get_db)) -> RepositoryDeleteResponse:
    repository = db.get(Repository, repository_id)
    if repository is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Repository not found.")
    job = db.scalar(
        select(IngestionJob)
        .where(IngestionJob.repository_id == repository_id)
        .where(IngestionJob.status.in_(ACTIVE_JOB_STATUSES))
        .order_by(IngestionJob.created_at.desc())
        .limit(1)
        .with_for_update()
    )
    if job is not None:
        job.status = "cancelled"
    db.delete(repository)
    db.commit()
    return RepositoryDeleteResponse(repository_id=repository_id, message="Repository and its indexed data were deleted.")
