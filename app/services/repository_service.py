from urllib.parse import urlparse
from git import Repo
from pathlib import Path
from app.exception import RepositoryAlreadyExistsError
from app.core.constants import IGNORED_DIRECTORIES, ALLOWED_EXTENSIONS, SPECIAL_FILES
from Git.app.schemas import Function, Document, Import, Class

class RepositoryService:

    @staticmethod
    def clone(url: str):
        base_path = Path("repositories")
        base_path.mkdir(exist_ok=True)


        parsed_url = urlparse(url)
        original_path = parsed_url.path
        original_path = original_path.lstrip('/')
        parts = original_path.split("/")
        owner = parts[0]
        repo = parts[1]

        destination_path = base_path / owner /repo

        print(type(destination_path))
        print(destination_path)

        if(destination_path.exists()):
            raise RepositoryAlreadyExistsError(original_path)
        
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
        



