from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings
from pathlib import Path

class Chunk(BaseModel):
    id: str
    code: str
    file_path: Path
    function_name: str 
    class_name: str | None = None
    start_byte: int 
    end_byte: int

class EmbeddedChunk(BaseModel):
    chunk: Chunk
    embedding: list[float]

    embedding_model: str
    embedding_dimension: int
    

class RepositoryRequest(BaseModel):
    url: str 

class Function(BaseModel):
    name: str
    class_name: str | None = None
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