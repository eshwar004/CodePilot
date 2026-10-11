from pathlib import Path

from app.database.session import SessionLocal
from app.schemas import (Document,Function,Class,Import,Chunk,EmbeddedChunk, )
from app.services.repository_service import RepositoryService


def main():

    db = SessionLocal()

    try:
        # --------------------------------
        # 1. Find or create repository
        # --------------------------------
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

        # --------------------------------
        # 2. Create Pydantic Document
        # --------------------------------
        document = Document(
            path=Path("app/test_metadata_v5.py"),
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
            imports=[
                Import(
                    module="os",
                    symbol=None,
                ),
                Import(
                    module="pathlib",
                    symbol="Path",
                ),
            ],
            
        )
        chunk = Chunk(
            id="chunk-001",
            code=(
                "def search(self):\n"
                "    pass"
            ),
            file_path=Path("app/test_metadata_v5.py"),
            function_name="search",
            class_name="CodePilot",
            start_byte=20,
            end_byte=55,
        )

        # --------------------------------
        # 3. Save document
        # --------------------------------
        db_document = RepositoryService.save_document(
            db,
            repository.id,
            document,
        )

        # --------------------------------
        # 4. Save classes/functions/imports
        # --------------------------------
        RepositoryService.save_document_metadata(
            db,db_document,document,
        )
        db_chunk = RepositoryService.save_chunk(
            db,db_document,chunk,
        )

        print("\nChunk:")
        print(" - ID:", db_chunk.id)
        print(" - Function ID:", db_chunk.function_id)
        print(" - Code:", db_chunk.code)

        embedded_chunk = EmbeddedChunk(
            chunk=chunk,
            embedding=[0.1] * 1536,
            embedding_model="test-model",
            embedding_dimension=1536,
        )

        db_embedding = RepositoryService.save_embedding(
            db,
            db_chunk,
            embedded_chunk,
        )

        print("\nEmbedding:")
        print(" - ID:", db_embedding.id)
        print(" - Chunk ID:", db_embedding.chunk_id)
        print(" - Model:", db_embedding.embedding_model)
        print(" - Dimension:", db_embedding.embedding_dimension)
        print(" - Vector length:", len(db_embedding.embedding))

        # --------------------------------
        # 5. Commit everything
        # --------------------------------
        db.commit()

        # --------------------------------
        # 6. Print result
        # --------------------------------
        print("\nDocument saved successfully!")
        print("Repository ID:", repository.id)
        print("Document ID:", db_document.id)
        print("Path:", db_document.path)

        print("\nClasses:")
        for class_data in document.classes:
            print(" -", class_data.name)

        print("\nFunctions:")
        for function_data in document.functions:
            print(
                " -",
                function_data.name,
                "-> class:",
                function_data.class_name,
            )

        print("\nImports:")
        for import_data in document.imports:
            print(
                " -",
                import_data.module,
                "-> symbol:",
                import_data.symbol,
            )

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()


if __name__ == "__main__":
    main()