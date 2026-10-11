from pathlib import Path

from sqlalchemy import select, func

from app.database.session import SessionLocal
from app.models.document import Document as DocumentModel
from app.models.class_model import Class as ClassModel
from app.models.function import Function as FunctionModel
from app.models.import_model import Import as ImportModel
from app.models.chunk import Chunk as ChunkModel
from app.models.embedding import Embedding as EmbeddingModel

from app.schemas import (
    Document,
    Function,
    Class,
    Import,
    Chunk,
    EmbeddedChunk,
)

from app.services.repository_service import RepositoryService


def count_rows(db, model):
    return db.scalar(
        select(func.count()).select_from(model)
    )


def main():

    db = SessionLocal()

    test_path = "app/cascade_test.py"

    try:

        # --------------------------------------------------
        # 1. Get/Create repository
        # --------------------------------------------------

        repository = RepositoryService.get_repository_by_url(
            db,
            "https://github.com/example/codepilot",
        )

        if repository is None:
            repository = RepositoryService.create_repository(
                db,
                "CodePilot",
                "https://github.com/example/codepilot",
            )

        # --------------------------------------------------
        # 2. Create document
        # --------------------------------------------------

        document = Document(
            path=Path(test_path),
            content=(
                "from math import sqrt\n\n"
                "class CodePilot:\n"
                "    def search(self):\n"
                "        pass\n"
            ),
            classes=[
                Class(
                    name="CodePilot",
                    start_byte=20,
                    end_byte=75,
                )
            ],
            functions=[
                Function(
                    name="search",
                    class_name="CodePilot",
                    start_byte=50,
                    end_byte=75,
                )
            ],
            imports=[
                Import(
                    module="math",
                    symbol="sqrt",
                )
            ],
        )

        db_document = RepositoryService.save_document(
            db,
            repository.id,
            document,
        )

        RepositoryService.save_document_metadata(
            db,
            db_document,
            document,
        )

        # --------------------------------------------------
        # 3. Create chunk
        # --------------------------------------------------

        chunk = Chunk(
            id="cascade-chunk",
            code=(
                "def search(self):\n"
                "    pass"
            ),
            file_path=Path(test_path),
            function_name="search",
            class_name="CodePilot",
            start_byte=50,
            end_byte=75,
        )

        db_chunk = RepositoryService.save_chunk(
            db,
            db_document,
            chunk,
        )

        # --------------------------------------------------
        # 4. Create embedding
        # --------------------------------------------------

        embedded_chunk = EmbeddedChunk(
            chunk=chunk,
            embedding=[0.1] * 1536,
            embedding_model="test-model",
            embedding_dimension=1536,
        )

        RepositoryService.save_embedding(
            db,
            db_chunk,
            embedded_chunk,
        )

        # --------------------------------------------------
        # 5. Commit test data
        # --------------------------------------------------

        db.commit()

        document_id = db_document.id
        chunk_id = db_chunk.id

        print("\nBefore deletion:")

        print("Documents:", count_rows(db, DocumentModel))
        print("Classes:", count_rows(db, ClassModel))
        print("Functions:", count_rows(db, FunctionModel))
        print("Imports:", count_rows(db, ImportModel))
        print("Chunks:", count_rows(db, ChunkModel))
        print("Embeddings:", count_rows(db, EmbeddingModel))

        # --------------------------------------------------
        # 6. Delete document
        # --------------------------------------------------

        RepositoryService.delete_document(
            db,
            document_id,
        )

        db.commit()

        # --------------------------------------------------
        # 7. Verify cascade
        # --------------------------------------------------

        document_exists = db.scalar(
            select(DocumentModel).where(
                DocumentModel.id == document_id
            )
        )

        print("\nAfter deletion:")

        print("Document exists:", document_exists is not None)

        # Check children belonging to this document
        class_count = db.scalar(
            select(func.count()).select_from(ClassModel).where(
                ClassModel.document_id == document_id
            )
        )

        function_count = db.scalar(
            select(func.count()).select_from(FunctionModel).where(
                FunctionModel.document_id == document_id
            )
        )

        import_count = db.scalar(
            select(func.count()).select_from(ImportModel).where(
                ImportModel.document_id == document_id
            )
        )

        chunk_count = db.scalar(
            select(func.count()).select_from(ChunkModel).where(
                ChunkModel.document_id == document_id
            )
        )

        embedding_count = db.scalar(
            select(func.count()).select_from(EmbeddingModel).where(
                EmbeddingModel.chunk_id == chunk_id
            )
        )

        print("Classes remaining:", class_count)
        print("Functions remaining:", function_count)
        print("Imports remaining:", import_count)
        print("Chunks remaining:", chunk_count)
        print("Embeddings remaining:", embedding_count)

        # --------------------------------------------------
        # 8. Final assertion
        # --------------------------------------------------

        if (
            document_exists is None
            and class_count == 0
            and function_count == 0
            and import_count == 0
            and chunk_count == 0
            and embedding_count == 0
        ):
            print("\nCASCADE DELETE TEST PASSED")
        else:
            print("\nCASCADE DELETE TEST FAILED")

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()


if __name__ == "__main__":
    main()