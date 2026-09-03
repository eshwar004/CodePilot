from fastapi import FastAPI
from Git.app.schemas import RepositoryRequest
from app.services.repository_service import RepositoryService
from git import Repo
from app.exception import RepositoryAlreadyExistsError
from app.services.parser_service import ParserService
from app.services.semantic_chunking_service import SemanticChunkingService
from app.services.embedding_service import EmbeddingService

app = FastAPI()

@app.get("/")
def home():
    return {"message": "Hello, World!"} 

@app.post("/clone_repo")
def clone_repo(request: RepositoryRequest):
    try:
        repo_path = RepositoryService.clone(request.url)

        files = RepositoryService.get_source_files(repo_path)
        # for file in files:
        #     print(file)

        documents = RepositoryService.read_file(files)
        # for document in documents:
        #     print(document.path)
        #     print(document.content[:100])

        parser_service = ParserService()
        for document in documents:
            parser_service.parse_document(document)
            # print("=" * 80)
            # print(f"Path: {document.path}")

            # print("\nFunctions:")
            # for function in document.functions:
            #     print(f"  • {function.name}")

            # print("\nClasses:")
            # for cls in document.classes:
            #     print(f"  • {cls.name}")

            # print("\nImports:")
            # for imp in document.imports:
            #     print(f"  • {imp.module}")

            # print()
        
        chunking_service = SemanticChunkingService()
        chunks = chunking_service.create_chunks(documents)
        # for chunk in chunks:
        #     print("=" * 80)
        #     print(chunk.id)
        #     print(chunk.function_name)
        #     print(chunk.class_name)
        #     print(chunk.file_path)
        #     print(chunk.code)

        embedding_service = EmbeddingService()
        embedded_chunks = embedding_service.embed(chunks)
        print("=" * 100)
        print(f"Documents        : {len(documents)}")
        print(f"Chunks           : {len(chunks)}")
        print(f"Embedded Chunks  : {len(embedded_chunks)}")
        print("=" * 100)

        for embedded_chunk in embedded_chunks:
            print(f"File      : {embedded_chunk.chunk.file_path}")
            print(f"Function  : {embedded_chunk.chunk.function_name}")
            print(f"Class     : {embedded_chunk.chunk.class_name}")
            print(f"Dimension : {len(embedded_chunk.embedding)}")
            print(f"Vector    : {embedded_chunk.embedding[:5]}...")
            print("-" * 100)

        return repo_path
    except RepositoryAlreadyExistsError as e:
        return {"message": str(e)}
