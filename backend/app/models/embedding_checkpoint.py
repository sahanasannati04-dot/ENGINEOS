from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

class EmbeddingCheckpoint(Base):
    __tablename__ = "embedding_checkpoints"

    repository_id: Mapped[int] = mapped_column(
        ForeignKey(
            "repositories.id",
            ondelete="CASCADE",
        ),
        primary_key=True,
    )

    namespace: Mapped[str] = mapped_column(
        String(255),
        primary_key=True,
    )

    content_hash: Mapped[str] = mapped_column(
        String(64),
        primary_key=True,
    )

    embedding: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )
