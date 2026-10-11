from pathlib import Path

from sqlalchemy import select, func

from app.database.session import SessionLocal
from app.models.document import Document as DocumentModel
from app.models.class_model import Class as ClassModel
from app.models.function import Function as FunctionModel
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


def main():

    db = SessionLocal()

    test_path = "app/reindex_test.py"

    try:

        # --------------------------------------------------
        # 1. Get repository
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
            path=Path(test_path),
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
            id="reindex-chunk-v1",
            code=(
                "def search(self):\n"
                "    return 'version 1'"
            ),
            file_path=Path(test_path),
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

        db.commit()

        document_v1_id = db_document_v1.id

        print("\nVERSION 1 SAVED")
        print("Document ID:", document_v1_id)

        # ==================================================
        # VERSION 2
        # ==================================================

        document_v2 = Document(
            path=Path(test_path),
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
            id="reindex-chunk-v2",
            code=(
                "def search(self):\n"
                "    return 'version 2'"
            ),
            file_path=Path(test_path),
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

        embedding_v2 = EmbeddedChunk(
            chunk=chunk_v2,
            embedding=[0.2] * 1536,
            embedding_model="test-model",
            embedding_dimension=1536,
        )

        RepositoryService.save_embedding(
            db,
            db_chunk_v2,
            embedding_v2,
        )

        db.commit()

        print("\nVERSION 2 SAVED")
        print("Document ID:", db_document_v2.id)

        # ==================================================
        # VERIFY
        # ==================================================

        documents = db.scalars(
            select(DocumentModel).where(
                DocumentModel.repository_id == repository.id,
                DocumentModel.path == test_path,
            )
        ).all()

        classes = db.scalars(
            select(ClassModel).where(
                ClassModel.document_id == db_document_v2.id,
            )
        ).all()

        functions = db.scalars(
            select(FunctionModel).where(
                FunctionModel.document_id == db_document_v2.id,
            )
        ).all()

        chunks = db.scalars(
            select(ChunkModel).where(
                ChunkModel.document_id == db_document_v2.id,
            )
        ).all()

        embeddings = db.scalars(
            select(EmbeddingModel)
            .join(
                ChunkModel,
                EmbeddingModel.chunk_id == ChunkModel.id,
            )
            .where(
                ChunkModel.document_id == db_document_v2.id,
            )
        ).all()

        print("\nVERIFICATION")
        print("Documents:", len(documents))
        print("Classes:", len(classes))
        print("Functions:", len(functions))
        print("Chunks:", len(chunks))
        print("Embeddings:", len(embeddings))

        print("Content:", documents[0].content)

        # Version 1 should no longer exist
        old_document = db.scalar(
            select(DocumentModel).where(
                DocumentModel.id == document_v1_id,
            )
        )

        if (
            len(documents) == 1
            and old_document is None
            and len(classes) == 1
            and len(functions) == 1
            and len(chunks) == 1
            and len(embeddings) == 1
            and "version 2" in documents[0].content
        ):
            print("\nREINDEX TEST PASSED")
        else:
            print("\nREINDEX TEST FAILED")

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()


if __name__ == "__main__":
    main()