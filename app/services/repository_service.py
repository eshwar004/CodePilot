from urllib.parse import urlparse
from pathlib import Path

from git import Repo
from sqlalchemy import select, delete
from sqlalchemy.orm import Session

from app.exception import RepositoryAlreadyExistsError
from app.core.constants import (
    IGNORED_DIRECTORIES,
    ALLOWED_EXTENSIONS,
    SPECIAL_FILES,
)
from app.schemas import Function, Document, Import, Class, Chunk, EmbeddedChunk

from app.models.repository import Repository
from app.models.document import Document as DocumentModel
from app.models.class_model import Class as ClassModel
from app.models.function import Function as FunctionModel
from app.models.import_model import Import as ImportModel
from app.models.chunk import Chunk as ChunkModel
from app.models.embedding import Embedding as EmbeddingModel


class RepositoryService:

    @staticmethod
    def clone(url: str):

        base_path = Path("repositories")
        base_path.mkdir(exist_ok=True)

        parsed_url = urlparse(url)

        original_path = parsed_url.path.lstrip("/")

        parts = original_path.split("/")

        owner = parts[0]
        repo = parts[1]

        destination_path = base_path / owner / repo

        if destination_path.exists():
            return destination_path

        try:
            Repo.clone_from(url, destination_path)
            return destination_path

        except Exception as e:
            raise e
    
    @staticmethod
    def traverse(path: Path, files: list[Path]) -> None:

        if(path.is_dir() and path.name in IGNORED_DIRECTORIES):
            return

        if(path.is_file()):
            if(path.suffix in ALLOWED_EXTENSIONS or path.name in SPECIAL_FILES):
                files.append(path)
            return

        for child in path.iterdir():
            RepositoryService.traverse(child, files)
    @staticmethod 
    def get_source_files(path: Path) -> list[Path]:
        files=[]
        RepositoryService.traverse(path, files)
        return files

    @staticmethod
    def read_file(files: list[Path])-> list[Document]:
        documents = []
        for file in files:
            content = file.read_text(encoding="utf-8", errors="ignore")
            documents.append(
            Document(
                path=file,
                content=content,
            )
        )
        return documents
    
    @staticmethod
    def create_repository(db: Session, name: str, git_url: str,) -> Repository:
        repository = Repository( name=name, git_url=git_url,)

        db.add(repository)
        db.flush()

        return repository

    @staticmethod
    def get_repository_by_url(db: Session, git_url: str,) -> Repository | None:
        stmt = select(Repository).where(
            Repository.git_url == git_url
        )

        return db.scalar(stmt)

    @staticmethod
    def save_document(db: Session,repository_id,document: Document,) -> DocumentModel:

        db_document = DocumentModel(
            repository_id=repository_id,
            path=str(document.path),
            content=document.content,
        )

        db.add(db_document)
        db.flush()

        return db_document
    
    @staticmethod
    def save_document_metadata(db: Session,db_document: DocumentModel,document: Document,) -> None:

        class_map = {}

        for class_data in document.classes:

            db_class = ClassModel(
                document_id=db_document.id,
                name=class_data.name,
                start_byte=class_data.start_byte,
                end_byte=class_data.end_byte,
            )

            db.add(db_class)

            # Store class object
            class_map[class_data.name] = db_class

        # Make sure class UUIDs are generated
        db.flush()

        for function_data in document.functions:

            db_class = class_map.get(function_data.class_name)

            db_function = FunctionModel(
                document_id=db_document.id,
                class_id=db_class.id if db_class else None,
                name=function_data.name,
                start_byte=function_data.start_byte,
                end_byte=function_data.end_byte,
            )

            db.add(db_function)

        for import_data in document.imports:

            db_import = ImportModel(
                document_id=db_document.id,
                module=import_data.module,
                symbol=import_data.symbol,
            )

            db.add(db_import)

        db.flush()
    
    @staticmethod
    def save_chunk(db: Session,db_document: DocumentModel,chunk: Chunk,) -> ChunkModel:

        stmt = select(FunctionModel).where(
            FunctionModel.document_id == db_document.id,
            FunctionModel.name == chunk.function_name,
        )

        if chunk.class_name is not None:
            stmt = stmt.where(
                FunctionModel.class_.has(
                    name=chunk.class_name
                )
            )
        else:
            stmt = stmt.where(
                FunctionModel.class_id.is_(None)
            )

        db_function = db.scalar(stmt)

        db_chunk = ChunkModel(
            document_id=db_document.id,
            function_id=db_function.id if db_function else None,
            code=chunk.code,
            start_byte=chunk.start_byte,
            end_byte=chunk.end_byte,
        )

        db.add(db_chunk)
        db.flush()

        return db_chunk
    
    @staticmethod
    def save_embedding(db: Session,db_chunk: ChunkModel,embedded_chunk: EmbeddedChunk,) -> EmbeddingModel:

        if len(embedded_chunk.embedding) != 1536:
            raise ValueError(
                f"Expected 1536-dimensional embedding, "
                f"got {len(embedded_chunk.embedding)}"
            )

        if embedded_chunk.embedding_dimension != len(embedded_chunk.embedding):
            raise ValueError(
                "Embedding dimension metadata does not match "
                "actual embedding length."
            )

        db_embedding = EmbeddingModel(
            chunk_id=db_chunk.id,
            embedding=embedded_chunk.embedding,
            embedding_model=embedded_chunk.embedding_model,
            embedding_dimension=embedded_chunk.embedding_dimension,
        )

        db.add(db_embedding)
        db.flush()

        return db_embedding


    @staticmethod
    def delete_document(
        db: Session,
        document_id,
    ) -> None:
        stmt = delete(DocumentModel).where(
            DocumentModel.id == document_id
        )

        db.execute(stmt)


    #reindexing
    @staticmethod
    def get_document_by_path(
        db: Session,
        repository_id,
        path: str,
    ) -> DocumentModel | None:

        stmt = select(DocumentModel).where(
            DocumentModel.repository_id == repository_id,
            DocumentModel.path == path,
        )

        return db.scalar(stmt)
    @staticmethod
    def replace_document(
        db: Session,
        repository_id,
        document: Document,
    ) -> DocumentModel:

        existing_document = RepositoryService.get_document_by_path(
            db,
            repository_id,
            str(document.path),
        )

        if existing_document is not None:
            RepositoryService.delete_document(
                db,
                existing_document.id,
            )
            db.flush()

        return RepositoryService.save_document(
            db,
            repository_id,
            document,
        )
    
    @staticmethod
    def get_documents_by_repository(
        db: Session,
        repository_id,
    ) -> list[DocumentModel]:

        stmt = select(DocumentModel).where(
            DocumentModel.repository_id == repository_id
        )

        return list(db.scalars(stmt).all())