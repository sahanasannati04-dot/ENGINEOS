
import math

from app.services.repository_intelligence.embedding_checkpoint import (
    generate_checkpointed_embeddings,
)
from numbers import Real

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.models.code_chunk import CodeChunk
from app.services.repository_intelligence.chunker import chunk_repository
from app.services.repository_intelligence.embeddings import (
    EmbeddingProvider,
    GeminiEmbeddingProvider,
)

EMBEDDING_DIMENSIONS = 128

def _validate_embeddings(
    chunks: list,
    embeddings: list[list[float]],
) -> None:
    if len(embeddings) != len(chunks):
        raise ValueError(
            "Embedding count does not match chunk count: "
            f"expected {len(chunks)}, received {len(embeddings)}."
        )

    for index, embedding in enumerate(embeddings):
        if len(embedding) != EMBEDDING_DIMENSIONS:
            raise ValueError(
                f"Embedding {index} has {len(embedding)} dimensions; "
                f"expected {EMBEDDING_DIMENSIONS}."
            )

        for value in embedding:
            if (
                isinstance(value, bool)
                or not isinstance(value, Real)
                or not math.isfinite(value)
            ):
                raise ValueError(
                    f"Embedding {index} contains an invalid numeric value."
                )

def ingest_repository_chunks(
    db: Session,
    repository_id: int,
    repository_path: str,
    embedding_provider: EmbeddingProvider | None = None,
) -> dict[str, int]:
    provider = (
        embedding_provider
        or GeminiEmbeddingProvider(
            model="gemini-embedding-2",
            dimensions=EMBEDDING_DIMENSIONS,
        )
    )

    chunks = chunk_repository(repository_path)

    if not chunks:
        raise ValueError(
            "Repository contains no indexable code chunks."
        )

    # Generate and validate all embeddings before modifying existing data.
    if embedding_provider is None:
        embeddings = generate_checkpointed_embeddings(
            repository_id=repository_id,
            provider=provider,
            texts=[chunk.content for chunk in chunks],
        )
    else:
        embeddings = provider.embed_texts(
            [chunk.content for chunk in chunks]
        )

    _validate_embeddings(chunks, embeddings)

    database_chunks = [
        CodeChunk(
            repository_id=repository_id,
            chunk_id=chunk.chunk_id,
            path=chunk.path,
            content=chunk.content,
            chunk_type=chunk.chunk_type,
            symbol_name=chunk.symbol_name,
            start_line=chunk.start_line,
            end_line=chunk.end_line,
            embedding=embedding,
        )
        for chunk, embedding in zip(chunks, embeddings)
    ]

    try:
        db.execute(
            delete(CodeChunk).where(
                CodeChunk.repository_id == repository_id
            )
        )

        if database_chunks:
            db.add_all(database_chunks)

        db.commit()

    except Exception:
        db.rollback()
        raise

    return {
        "repository_id": repository_id,
        "chunks_created": len(database_chunks),
    }