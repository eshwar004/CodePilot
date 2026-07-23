from urllib.parse import urlparse
from git import Repo
from pathlib import Path
from app.exception import RepositoryAlreadyExistsError


class RepositoryService:

    @staticmethod
    def clone(url: str):
        base_path = Path("repositories")
        base_path.mkdir(exist_ok=True)

        parsed_url = urlparse(url)
        original_path = parsed_url.path
        original_path.lstrip('/')
        parts = original_path.split("/")
        owner = parts[0]
        repo = parts[1]

        destination_path = base_path / owner /repo

        if(destination_path.exists()):
            raise RepositoryAlreadyExistsError(original_path)
        
        try:    
            Repo.clone_from(url, destination_path)
            return {
                "message": "Repository cloned successfully."
            }
        except Exception as e:
            return {
                "message": str(e)
            }


