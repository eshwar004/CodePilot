from pathlib import Path

from sqlalchemy.orm import Session

from app.services.repository_service import RepositoryService
from app.services.parser_service import ParserService
from app.services.semantic_chunking_service import SemanticChunkingService
from app.services.embedding_service import EmbeddingService


class IndexingService:

    def __init__(self):
        self.parser_service = ParserService()
        self.chunking_service = SemanticChunkingService()
        self.embedding_service = EmbeddingService()

    def index_repository(
        self,
        db: Session,
        git_url: str,
    ):

        # ---------------------------------------------
        # 1. Clone / reuse repository
        # ---------------------------------------------

        repo_path = RepositoryService.clone(git_url)

        # ---------------------------------------------
        # 2. Get or create repository record
        # ---------------------------------------------

        repository = RepositoryService.get_repository_by_url(
            db,
            git_url,
        )

        if repository is None:

            repository = RepositoryService.create_repository(
                db,
                name=Path(repo_path).name,
                git_url=git_url,
            )

        # ---------------------------------------------
        # 3. Read current source files
        # ---------------------------------------------

        files = RepositoryService.get_source_files(repo_path)

        documents = RepositoryService.read_file(files)

        # Convert filesystem paths to repository-relative paths
        for document in documents:
            document.path = document.path.relative_to(repo_path)

        # ---------------------------------------------
        # 4. Get documents already in DB
        # ---------------------------------------------

        existing_documents = (
            RepositoryService.get_documents_by_repository(
                db,
                repository.id,
            )
        )

        existing_map = {
            document.path: document
            for document in existing_documents
        }

        # ---------------------------------------------
        # 5. Detect changes
        # ---------------------------------------------

        current_paths = set()

        new_documents = []
        changed_documents = []
        unchanged_documents = []

        for document in documents:

            path = str(document.path)

            current_paths.add(path)

            existing_document = existing_map.get(path)

            if existing_document is None:

                new_documents.append(document)

            elif existing_document.content != document.content:

                changed_documents.append(document)

            else:

                unchanged_documents.append(document)

        # ---------------------------------------------
        # 6. Detect deleted files
        # ---------------------------------------------

        deleted_documents = []

        for path, db_document in existing_map.items():

            if path not in current_paths:

                deleted_documents.append(db_document)

        print("=" * 60)
        print("INDEXING ANALYSIS")
        print("=" * 60)

        print(f"New files       : {len(new_documents)}")
        print(f"Changed files   : {len(changed_documents)}")
        print(f"Unchanged files : {len(unchanged_documents)}")
        print(f"Deleted files   : {len(deleted_documents)}")

        print("=" * 60)

        # ---------------------------------------------
        # 7. Parse ONLY new + changed documents
        # ---------------------------------------------

        documents_to_process = (
            new_documents + changed_documents
        )

        for document in documents_to_process:

            self.parser_service.parse_document(document)

        # ---------------------------------------------
        # 8. Create chunks ONLY for changed/new files
        # ---------------------------------------------

        chunks = self.chunking_service.create_chunks(
            documents_to_process
        )

        # ---------------------------------------------
        # 9. Generate embeddings ONLY for new/changed
        # ---------------------------------------------

        embedded_chunks = self.embedding_service.embed(
            chunks
        )

        # ---------------------------------------------
        # 10. DATABASE TRANSACTION
        # ---------------------------------------------

        try:

            # Delete files that no longer exist
            for db_document in deleted_documents:

                RepositoryService.delete_document(
                    db,
                    db_document.id,
                )

            # Replace changed documents
            for document in changed_documents:

                RepositoryService.replace_document(
                    db,
                    repository.id,
                    document,
                )

            # Insert new documents
            for document in new_documents:

                RepositoryService.save_document(
                    db,
                    repository.id,
                    document,
                )

            db.flush()

            # -----------------------------------------
            # 11. Re-fetch documents after replacement
            # -----------------------------------------

            current_documents = (
                RepositoryService.get_documents_by_repository(
                    db,
                    repository.id,
                )
            )

            document_map = {
                document.path: document
                for document in current_documents
            }

            # -----------------------------------------
            # 12. Save metadata
            # -----------------------------------------

            for document in documents_to_process:

                db_document = document_map[
                    str(document.path)
                ]

                RepositoryService.save_document_metadata(
                    db,
                    db_document,
                    document,
                )

            # -----------------------------------------
            # 13. Save chunks + embeddings
            # -----------------------------------------

            for embedded_chunk in embedded_chunks:

                document_path = str(
                    embedded_chunk.chunk.file_path
                )

                db_document = document_map[
                    document_path
                ]

                db_chunk = RepositoryService.save_chunk(
                    db,
                    db_document,
                    embedded_chunk.chunk,
                )

                RepositoryService.save_embedding(
                    db,
                    db_chunk,
                    embedded_chunk,
                )

            # -----------------------------------------
            # 14. Commit
            # -----------------------------------------

            db.commit()

        except Exception:

            db.rollback()
            raise

        return {
            "repository_id": str(repository.id),
            "repository": repository.name,
            "new_files": len(new_documents),
            "changed_files": len(changed_documents),
            "unchanged_files": len(unchanged_documents),
            "deleted_files": len(deleted_documents),
            "chunks_created": len(chunks),
            "embeddings_created": len(embedded_chunks),
        }