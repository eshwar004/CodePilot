from pydantic import BaseModel, Field
from pathlib import Path

class RepositoryRequest(BaseModel):
    url: str 


class Function(BaseModel):
    name: str
    start_byte: int
    end_byte: int
class Class(BaseModel):
    name: str
    start_byte: int
    end_byte: int

class Import(BaseModel):
    module: str 
    symbol: str | None=None


class Document(BaseModel):
    path: Path
    content: str

    functions: list[Function] = Field(default_factory=list)
    classes: list[Class] = Field(default_factory=list)
    imports: list[Import] = Field(default_factory=list)