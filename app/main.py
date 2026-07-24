from fastapi import FastAPI
from app.models import RepositoryRequest
from app.services.repository_service import RepositoryService
from git import Repo
from app.exception import RepositoryAlreadyExistsError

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
        return repo_path
    except RepositoryAlreadyExistsError as e:
        return {"message": str(e)}
