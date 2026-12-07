"""PostgreSQL full-text keyword retrieval for indexed code chunks."""

from sqlalchemy import Float, and_, cast, func, or_, select
from sqlalchemy.orm import Session

from models.chunk import CodeChunk

from .schemas import RetrievedChunk, from_chunk


class KeywordRetriever:
    def __init__(self, db: Session, language: str = "english"):
        self.db = db
        self.language = language

    def retrieve(self, repository_id, query: str, limit: int = 20) -> list[RetrievedChunk]:
        if limit <= 0:
            raise ValueError("Retrieval limit must be greater than zero.")
        normalized = query.strip()
        if not normalized:
            return []

        document_query = func.websearch_to_tsquery(self.language, normalized)
        vector = func.to_tsvector(self.language, CodeChunk.source_code)
        text_match = vector.op("@@")(document_query)
        symbol_match = CodeChunk.symbol_name.ilike(f"%{normalized}%")
        class_match = CodeChunk.class_name.ilike(f"%{normalized}%")
        rank = cast(func.ts_rank_cd(vector, document_query), Float)
        statement = (
            select(CodeChunk, rank.label("score"))
            .where(
                and_(
                    CodeChunk.repository_id == repository_id,
                    or_(text_match, symbol_match, class_match),
                )
            )
            .order_by(rank.desc(), CodeChunk.file_path, CodeChunk.start_line)
            .limit(limit)
        )
        rows = self.db.execute(statement).all()
        return [from_chunk(chunk, score) for chunk, score in rows]
