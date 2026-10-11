from pathlib import Path

from sqlalchemy import select

from app.database.session import SessionLocal
from app.models.document import Document as DocumentModel

from app.schemas import (
    Document,
    Function,
    Class,
    Chunk,
    EmbeddedChunk,
)

from app.services.repository_service import RepositoryService


def main():

    db = SessionLocal()

    try:

        # --------------------------------------------------
        # GET REPOSITORY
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

        # ==================================================
        # VERSION 1
        # ==================================================

        document_v1 = Document(
            path=Path("app/reindex_rollback_test.py"),
            content=(
                "class CodePilot:\n"
                "    def search(self):\n"
                "        return 'version 1'\n"
            ),
            classes=[
                Class(
                    name="CodePilot",
                    start_byte=0,
                    end_byte=75,
                )
            ],
            functions=[
                Function(
                    name="search",
                    class_name="CodePilot",
                    start_byte=20,
                    end_byte=75,
                )
            ],
            imports=[],
        )

        db_document_v1 = RepositoryService.replace_document(
            db,
            repository.id,
            document_v1,
        )

        RepositoryService.save_document_metadata(
            db,
            db_document_v1,
            document_v1,
        )

        chunk_v1 = Chunk(
            id="rollback-v1-chunk",
            code=(
                "def search(self):\n"
                "    return 'version 1'"
            ),
            file_path=Path("app/reindex_rollback_test.py"),
            function_name="search",
            class_name="CodePilot",
            start_byte=20,
            end_byte=75,
        )

        db_chunk_v1 = RepositoryService.save_chunk(
            db,
            db_document_v1,
            chunk_v1,
        )

        embedding_v1 = EmbeddedChunk(
            chunk=chunk_v1,
            embedding=[0.1] * 1536,
            embedding_model="test-model",
            embedding_dimension=1536,
        )

        RepositoryService.save_embedding(
            db,
            db_chunk_v1,
            embedding_v1,
        )

        # Commit V1
        db.commit()

        document_v1_id = db_document_v1.id

        print("\nVERSION 1 SAVED")
        print("Document ID:", document_v1_id)

        # ==================================================
        # VERSION 2
        # ==================================================

        document_v2 = Document(
            path=Path("app/reindex_rollback_test.py"),
            content=(
                "class CodePilot:\n"
                "    def search(self):\n"
                "        return 'version 2'\n"
            ),
            classes=[
                Class(
                    name="CodePilot",
                    start_byte=0,
                    end_byte=75,
                )
            ],
            functions=[
                Function(
                    name="search",
                    class_name="CodePilot",
                    start_byte=20,
                    end_byte=75,
                )
            ],
            imports=[],
        )

        db_document_v2 = RepositoryService.replace_document(
            db,
            repository.id,
            document_v2,
        )

        RepositoryService.save_document_metadata(
            db,
            db_document_v2,
            document_v2,
        )

        chunk_v2 = Chunk(
            id="rollback-v2-chunk",
            code=(
                "def search(self):\n"
                "    return 'version 2'"
            ),
            file_path=Path("app/reindex_rollback_test.py"),
            function_name="search",
            class_name="CodePilot",
            start_byte=20,
            end_byte=75,
        )

        db_chunk_v2 = RepositoryService.save_chunk(
            db,
            db_document_v2,
            chunk_v2,
        )

        print("\nVERSION 2 CREATED")
        print("Document ID:", db_document_v2.id)

        # ==================================================
        # DELIBERATE FAILURE
        # ==================================================

        print("\nCreating invalid embedding...")

        embedding_v2 = EmbeddedChunk(
            chunk=chunk_v2,
            embedding=[0.2] * 100,   # WRONG: should be 1536
            embedding_model="test-model",
            embedding_dimension=100,
        )

        RepositoryService.save_embedding(
            db,
            db_chunk_v2,
            embedding_v2,
        )

        # This should NEVER execute
        db.commit()

        print("\nTEST FAILED")
        print("Invalid embedding was accepted.")

    except ValueError as e:

        print("\nExpected error:")
        print(e)

        # ----------------------------------------------
        # Rollback V2
        # ----------------------------------------------

        db.rollback()

        # ----------------------------------------------
        # Check whether V1 came back
        # ----------------------------------------------

        remaining = db.scalar(
            select(DocumentModel).where(
                DocumentModel.id == document_v1_id
            )
        )

        if (
            remaining is not None
            and "version 1" in remaining.content
        ):
            print("\nREINDEX ROLLBACK TEST PASSED")
            print("Version 1 was restored after rollback.")
        else:
            print("\nREINDEX ROLLBACK TEST FAILED")
            print("Version 1 was not restored.")

    except Exception as e:

        print("\nUNEXPECTED ERROR:")
        print(type(e).__name__)
        print(e)

        db.rollback()

    finally:

        db.close()


if __name__ == "__main__":
    main()