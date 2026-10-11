from sqlalchemy import select

from app.database.session import SessionLocal
from app.models.embedding import Embedding


def main():

    db = SessionLocal()

    try:

        embeddings = db.scalars(
            select(Embedding)
        ).all()

        print("=" * 60)
        print("EMBEDDING VERIFICATION")
        print("=" * 60)

        print(f"Total embeddings: {len(embeddings)}")

        for embedding in embeddings[:5]:

            print()
            print(f"ID         : {embedding.id}")
            print(f"Chunk ID    : {embedding.chunk_id}")
            print(f"Model      : {embedding.embedding_model}")
            print(f"Dimension  : {embedding.embedding_dimension}")
            print(f"Vector     : {embedding.embedding[:5]}...")

        print("=" * 60)

    finally:
        db.close()


if __name__ == "__main__":
    main()