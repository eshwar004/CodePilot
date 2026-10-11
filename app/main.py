from fastapi import FastAPI, Depends
from sqlalchemy.orm import Session

from app.schemas import RepositoryRequest
from app.database.session import SessionLocal

from app.services.indexing_service import IndexingService

app = FastAPI()


def get_db():
    db = SessionLocal()

    try:
        yield db
    finally:
        db.close()


@app.get("/")
def home():
    return {"message": "Hello, World!"}


@app.post("/index_repo")
def index_repo(request: RepositoryRequest,db: Session = Depends(get_db),):

    indexing_service = IndexingService()

    try:
        result = indexing_service.index_repository(
            db,
            request.url,
        )

        return result

    except Exception:
        db.rollback()
        raise