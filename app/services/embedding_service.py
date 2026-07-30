import os
from app.models import Chunk, EmbeddedChunk
from dotenv import load_dotenv
from google import genai
from openai import OpenAI

class EmbeddingService:
    def __init__(self):
        load_dotenv()
        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise ValueError(
                "OPEN_API_KEY environment variable is not set."
            )
        self.client = OpenAI(api_key=api_key)
        self.batch_size = 100

    def _batch_chunks(self, chunks: list[Chunk]) -> list[list[Chunk]]:
        batches: list[list[Chunk]] = []

        for i in range(0, len(chunks), self.batch_size):
            batch = chunks[i:i + self.batch_size]
            batches.append(batch)

        return batches 
    
    def _embed_batch(self, batch:list[Chunk]) -> list[list[float]]:
        texts = []
        for chunk in batch:
            texts.append(chunk.code)
        
        print(f"Batch size: {len(batch)}")
        
        response = self.client.embeddings.create(
            model="text-embedding-3-small",
            input=texts,
        )

        embeddings = []

        for item in response.data:
            embeddings.append(item.embedding)

        if len(embeddings) != len(batch):
            raise ValueError(
                "Number of embeddings does not match number of chunks."
            )

        return embeddings
    
    def _create_embedded_chunks(self, chunks: list[Chunk], embeddings: list[list[float]]) -> list[EmbeddedChunk]:
        embedded_chunks: list[EmbeddedChunk] = []

        for chunk, embeddings in zip(chunks, embeddings):
            embedded_chunk = EmbeddedChunk(
                chunk=chunk,
                embedding=embeddings
            )
            embedded_chunks.append(embedded_chunk)
        return embedded_chunks

    def embed(self, chunks:list[Chunk]) -> list[EmbeddedChunk]:
        batches = self._batch_chunks(chunks)

        embedded_chunks: list[EmbeddedChunk] = []
        for batch in batches:
            embeddings = self._embed_batch(batch)
            batch_embedded_chunks = self._create_embedded_chunks(batch,embeddings)
            embedded_chunks.extend(batch_embedded_chunks)
        return embedded_chunks