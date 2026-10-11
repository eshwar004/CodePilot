from sqlalchemy import select, func

from app.database.session import SessionLocal

from app.models.repository import Repository
from app.models.document import Document
from app.models.class_model import Class
from app.models.function import Function
from app.models.import_model import Import
from app.models.chunk import Chunk
from app.models.embedding import Embedding


def main():

    db = SessionLocal()

    try:

        repository_count = db.scalar(
            select(func.count()).select_from(Repository)
        )

        document_count = db.scalar(
            select(func.count()).select_from(Document)
        )

        class_count = db.scalar(
            select(func.count()).select_from(Class)
        )

        function_count = db.scalar(
            select(func.count()).select_from(Function)
        )

        import_count = db.scalar(
            select(func.count()).select_from(Import)
        )

        chunk_count = db.scalar(
            select(func.count()).select_from(Chunk)
        )

        embedding_count = db.scalar(
            select(func.count()).select_from(Embedding)
        )

        print("=" * 60)
        print("CODEPILOT DATABASE VERIFICATION")
        print("=" * 60)

        print(f"Repositories : {repository_count}")
        print(f"Documents    : {document_count}")
        print(f"Classes      : {class_count}")
        print(f"Functions    : {function_count}")
        print(f"Imports      : {import_count}")
        print(f"Chunks       : {chunk_count}")
        print(f"Embeddings   : {embedding_count}")

        print("=" * 60)

    finally:
        db.close()


if __name__ == "__main__":
    main()