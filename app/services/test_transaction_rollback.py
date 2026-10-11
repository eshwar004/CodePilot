from pathlib import Path

from sqlalchemy import select

from app.database.session import SessionLocal
from app.models.document import Document as DocumentModel
from app.schemas import (
    Document,
    Function,
    Class,
    Import,
    Chunk,
    EmbeddedChunk,
)
from app.services.repository_service import RepositoryService


def main():

    db = SessionLocal()

    test_path = "app/rollback_test.py"

    try:

        # 1. Find repository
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

        # 2. Create document
        document = Document(
            path=Path(test_path),
            content=(
                "class CodePilot:\n"
                "    def search(self):\n"
                "        pass"
            ),
            classes=[
                Class(
                    name="CodePilot",
                    start_byte=0,
                    end_byte=55,
                )
            ],
            functions=[
                Function(
                    name="search",
                    class_name="CodePilot",
                    start_byte=20,
                    end_byte=55,
                )
            ],
            imports=[],
        )

        # 3. Save document + metadata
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

        # 4. Save chunk
        chunk = Chunk(
            id="rollback-chunk",
            code=(
                "def search(self):\n"
                "    pass"
            ),
            file_path=Path(test_path),
            function_name="search",
            class_name="CodePilot",
            start_byte=20,
            end_byte=55,
        )

        db_chunk = RepositoryService.save_chunk(
            db,
            db_document,
            chunk,
        )

        print("Document created:", db_document.id)
        print("Chunk created:", db_chunk.id)

        # 5. Deliberately use WRONG embedding dimension
        embedded_chunk = EmbeddedChunk(
            chunk=chunk,
            embedding=[0.1] * 100,
            embedding_model="test-model",
            embedding_dimension=100,
        )

        RepositoryService.save_embedding(
            db,
            db_chunk,
            embedded_chunk,
        )

        # We should NEVER reach here.
        db.commit()

    except Exception as e:

        print("\nExpected error:")
        print(type(e).__name__)
        print(e)

        # Rollback entire transaction
        db.rollback()

        # Verify document does NOT exist
        stmt = select(DocumentModel).where(
            DocumentModel.id == db_document.id
        )

        remaining_document = db.scalar(stmt)

        if remaining_document is None:
            print("\nROLLBACK TEST PASSED")
            print("Document was removed after rollback.")
        else:
            print("\nROLLBACK TEST FAILED")
            print("Document still exists.")

    finally:
        db.close()


if __name__ == "__main__":
    main()