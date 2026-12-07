"""Repository-scoped natural-language code query endpoint."""

import logging
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.schemas import EvaluationQueryResponse, RepositoryQueryRequest, RepositoryQueryResponse
from app.services.evaluation.orchestrator import EvaluationOrchestrator, EvaluationRunError
from app.services.generation.answer_generator import UngroundedAnswerError
from app.services.query_orchestrator import (
    QueryOrchestrator,
    RepositoryNotReadyError,
)
from database.session import get_db
from models.repository import Repository

router = APIRouter(prefix="/api/repositories", tags=["queries"])
logger = logging.getLogger(__name__)


@router.post(
    "/{repository_id}/query",
    response_model=RepositoryQueryResponse | EvaluationQueryResponse,
)
def query_repository(
    repository_id: UUID,
    request: RepositoryQueryRequest,
    db: Session = Depends(get_db),
) -> RepositoryQueryResponse | EvaluationQueryResponse:
    repository = db.get(Repository, repository_id)
    if repository is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Repository not found.")
    try:
        if request.mode == "evaluation":
            try:
                return EvaluationOrchestrator(db).run(repository, request)
            except Exception:
                logger.exception("Evaluation request failed for repository %s.", repository_id)
                raise
        return QueryOrchestrator(db).execute(repository, request)
    except RepositoryNotReadyError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except EvaluationRunError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except UngroundedAnswerError as exc:
        logger.warning("Rejected an answer with invalid repository citations: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The answer could not be validated against selected repository evidence.",
        ) from exc
    except ValueError as exc:
        if "OPENAI_API_KEY" in str(exc):
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Answer generation is not configured.",
            ) from exc
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
