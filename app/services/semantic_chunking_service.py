from uuid import uuid4
from app.schemas import Document, Chunk


class SemanticChunkingService:

    def create_chunks(self, documents: list[Document])->list[Chunk]:
        chunks=[]

        for document in documents:
            for function in document.functions:
                code = document.content[function.start_byte: function.end_byte]
                chunk = Chunk(
                    id = str(uuid4()),
                    code = code,
                    file_path = document.path,
                    function_name = function.name,
                    class_name = function.class_name,
                    start_byte = function.start_byte,
                    end_byte = function.end_byte
                )
                chunks.append(chunk)
        return chunks
