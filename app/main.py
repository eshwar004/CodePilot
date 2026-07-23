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
        result = RepositoryService.clone(request.url)
        return result
    except RepositoryAlreadyExistsError as e:
        return {"message": str(e)}
