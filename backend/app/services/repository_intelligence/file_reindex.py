from pathlib import Path

from sqlalchemy import delete, func

from app.models.code_chunk import CodeChunk
from app.services.repository_intelligence.chunker import (
    chunk_python_file,
    split_large_chunk,
)
from app.services.repository_intelligence.chunk_ingestion import (
    _validate_embeddings,
)
from app.services.repository_intelligence.embeddings import (
    GeminiEmbeddingProvider,
)



def refresh_file_index(
    db,
    repository_id,
    repository_path,
    file_path,
    *,
    deleted=False,
    embedding_provider=None,
):
    """Refresh one file inside the caller's database transaction."""

    root = Path(repository_path).resolve()
    relative = Path(file_path.replace("\\", "/"))

    if (
        relative.is_absolute()
        or relative.drive
        or ".." in relative.parts
        or ":" in str(relative)
    ):
        raise ValueError("Invalid repository file path.")

    if relative.suffix.lower() != ".py":
        return 0

    target = root / relative

    for parent in (target, *target.parents):
        if parent == root:
            break
        if parent.is_symlink() or parent.is_junction():
            raise ValueError("Unsafe repository file path.")

    if not target.resolve().is_relative_to(root):
        raise ValueError("File is outside the repository.")

    chunks = []

    if deleted:
        if target.exists():
            raise ValueError("Deleted file still exists.")
    else:
        if not target.is_file():
            raise FileNotFoundError("Modified file is unavailable.")

        for chunk in chunk_python_file(
            str(target),
            str(root),
        ):
            chunks.extend(split_large_chunk(chunk))

    embeddings = []

    if chunks:
        provider = embedding_provider or GeminiEmbeddingProvider(
            model="gemini-embedding-2",
            dimensions=128,
        )

        texts = [chunk.content for chunk in chunks]

        embeddings = provider.embed_texts(texts)

        _validate_embeddings(chunks, embeddings)

    normalized_path = relative.as_posix()

    db.execute(
        delete(CodeChunk).where(
            CodeChunk.repository_id == repository_id,
            func.replace(
                CodeChunk.path,
                chr(92),
                "/",
            ) == normalized_path,
        )
    )

    records = [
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

    if records:
        db.add_all(records)

    return len(records)
