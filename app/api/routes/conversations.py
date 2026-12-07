"""Persistent repository conversations and their three isolated approach threads."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.schemas import (
    ConversationCreateRequest,
    ConversationMetricsResponse,
    ConversationRenameRequest,
    ConversationResponse,
    ConversationSummaryResponse,
    ConversationTurnRequest,
    ConversationTurnResponse,
)
from app.services.conversation_orchestrator import (
    ConversationBusyError,
    ConversationNotFoundError,
    ConversationOrchestrator,
)
from database.session import get_db

router = APIRouter(tags=["conversations"])


@router.post("/api/conversations", response_model=ConversationResponse, status_code=status.HTTP_201_CREATED)
def create_conversation(request: ConversationCreateRequest, db: Session = Depends(get_db)):
    try:
        return ConversationOrchestrator(db).create(request)
    except ConversationNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/api/repositories/{repository_id}/conversations", response_model=list[ConversationSummaryResponse])
def list_conversations(repository_id: UUID, db: Session = Depends(get_db)):
    return ConversationOrchestrator(db).list_for_repository(repository_id)


@router.get("/api/conversations/{conversation_id}", response_model=ConversationResponse)
def get_conversation(conversation_id: UUID, db: Session = Depends(get_db)):
    try:
        return ConversationOrchestrator(db).get(conversation_id)
    except ConversationNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.patch("/api/conversations/{conversation_id}", response_model=ConversationResponse)
def rename_conversation(conversation_id: UUID, request: ConversationRenameRequest, db: Session = Depends(get_db)):
    try:
        return ConversationOrchestrator(db).rename(conversation_id, request)
    except ConversationNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.delete("/api/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_conversation(conversation_id: UUID, db: Session = Depends(get_db)):
    try:
        ConversationOrchestrator(db).delete(conversation_id)
    except ConversationNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return None


@router.post("/api/conversations/{conversation_id}/turns", response_model=ConversationTurnResponse)
def submit_conversation_turn(conversation_id: UUID, request: ConversationTurnRequest, db: Session = Depends(get_db)):
    try:
        return ConversationOrchestrator(db).submit_turn(conversation_id, request)
    except ConversationNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ConversationBusyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/api/conversations/{conversation_id}/turns/{turn_number}", response_model=ConversationTurnResponse)
def get_conversation_turn(conversation_id: UUID, turn_number: int, db: Session = Depends(get_db)):
    try:
        return ConversationOrchestrator(db).get_turn(conversation_id, turn_number)
    except ConversationNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/api/conversations/{conversation_id}/metrics", response_model=ConversationMetricsResponse)
def get_conversation_metrics(conversation_id: UUID, db: Session = Depends(get_db)):
    try:
        return ConversationOrchestrator(db).metrics(conversation_id)
    except ConversationNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
