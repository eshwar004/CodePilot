from fastapi import FastAPI
from app.models import RepositoryRequest
from app.services.repository_service import RepositoryService
from git import Repo
from app.exception import RepositoryAlreadyExistsError
from app.services.parser_service import ParserService
from app.services.semantic_chunking_service import SemanticChunkingService

app = FastAPI()

@app.get("/")
def home():
    return {"message": "Hello, World!"} 

@app.post("/clone_repo")
def clone_repo(request: RepositoryRequest):
    try:
        repo_path = RepositoryService.clone(request.url)

        files = RepositoryService.get_source_files(repo_path)
        for file in files:
            print(file)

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
        for chunk in chunks:
            print("=" * 80)
            print(chunk.function_name)
            print(chunk.class_name)
            print(chunk.file_path)
            print(chunk.code)

        return repo_path
    except RepositoryAlreadyExistsError as e:
        return {"message": str(e)}
