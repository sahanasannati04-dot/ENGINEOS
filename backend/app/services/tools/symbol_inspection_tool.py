
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.code_chunk import CodeChunk

def inspect_symbol(
    db: Session,
    repository_id: int,
    symbol_name: str,
    file_path: str | None = None,
) -> dict:
    """
    Inspect indexed code chunks matching a specific symbol.

    An optional repository-relative file path can restrict
    the search to a particular file.
    """

    if not symbol_name.strip():
        return {
            "repository_id": repository_id,
            "symbol_name": symbol_name,
            "exists": False,
            "matches": [],
            "match_count": 0,
        }

    statement = select(CodeChunk).where(
        CodeChunk.repository_id == repository_id,
        CodeChunk.symbol_name == symbol_name.strip(),
    )

    if file_path is not None:
        normalized_path = file_path.strip().replace("\\", "/")

        while normalized_path.startswith("./"):
            normalized_path = normalized_path[2:]

        if (
            not normalized_path
            or normalized_path.startswith("/")
            or ":" in normalized_path
            or "\x00" in normalized_path
            or ".." in normalized_path.split("/")
        ):
            raise ValueError(
                "Expected a valid repository-relative file path."
            )

        windows_path = normalized_path.replace("/", "\\")

        statement = statement.where(
            CodeChunk.path.in_(
                [normalized_path, windows_path]
            )
        )

    statement = statement.order_by(
        CodeChunk.path,
        CodeChunk.start_line,
    )

    chunks = list(db.scalars(statement))

    return {
        "repository_id": repository_id,
        "symbol_name": symbol_name,
        "exists": bool(chunks),
        "matches": [
            {
                "path": chunk.path,
                "chunk_type": chunk.chunk_type,
                "symbol_name": chunk.symbol_name,
                "start_line": chunk.start_line,
                "end_line": chunk.end_line,
                "content": chunk.content,
            }
            for chunk in chunks
        ],
        "match_count": len(chunks),
    }