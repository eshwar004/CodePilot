"""Repository-scoped pgvector cosine-distance retrieval."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.services.embedding_service import EmbeddingService
from models.chunk import CodeChunk
from models.embedding import Embedding

from .schemas import RetrievedChunk, from_chunk


class SemanticRetriever:
    def __init__(self, db: Session, embedding_service: EmbeddingService | None = None):
        self.db = db
        self.embedding_service = embedding_service or EmbeddingService()

    def retrieve(self, repository_id, query: str, limit: int = 20) -> list[RetrievedChunk]:
        if limit <= 0:
            raise ValueError("Retrieval limit must be greater than zero.")
        if not query.strip():
            return []

        query_vector = self.embedding_service.embed_query(query)
        distance = Embedding.embedding.cosine_distance(query_vector)
        statement = (
            select(CodeChunk, distance.label("distance"))
            .join(Embedding, Embedding.chunk_id == CodeChunk.id)
            .where(
                CodeChunk.repository_id == repository_id,
                Embedding.embedding_model == self.embedding_service.embedding_model,
                Embedding.embedding_dimension == self.embedding_service.embedding_dimension,
            )
            .order_by(distance.asc())
            .limit(limit)
        )
        rows = self.db.execute(statement).all()
        return [from_chunk(chunk, 1.0 - float(distance_value)) for chunk, distance_value in rows]
