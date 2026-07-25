from pydantic import BaseModel
from pathlib import Path

class RepositoryRequest(BaseModel):
    url: str 


class Document(BaseModel):
    path: Path
    content: str 
