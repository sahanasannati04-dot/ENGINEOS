import hashlib
import json
import logging
import math

from numbers import Real
from sqlalchemy import text

from app.db.session import engine


logger = logging.getLogger(__name__)


def validate_vector(vector, dimensions):
    if not isinstance(vector, list) or len(vector) != dimensions:
        raise ValueError("Invalid checkpoint embedding dimensions.")

    if any(
        isinstance(value, bool)
        or not isinstance(value, Real)
        or not math.isfinite(value)
        for value in vector
    ):
        raise ValueError("Invalid checkpoint embedding value.")

    return vector


def generate_checkpointed_embeddings(
    repository_id,
    provider,
    texts,
):
    namespace = (
        f"gemini:v1:{provider.model}:{provider.dimensions}"
    )

    vectors = []
    cache = {}
    generated = 0
    reused = 0
    total = len(texts)

    logger.info(
        "Starting checkpointed indexing: repository=%s chunks=%s",
        repository_id,
        total,
    )

    for index, content in enumerate(texts, start=1):
        digest = hashlib.sha256(
            content.encode("utf-8")
        ).hexdigest()

        params = {
            "repository_id": repository_id,
            "namespace": namespace,
            "digest": digest,
        }

        if digest in cache:
            vector = cache[digest]
            reused += 1
        else:
            with engine.connect() as connection:
                saved = connection.execute(
                    text("""
                        SELECT embedding
                        FROM embedding_checkpoints
                        WHERE repository_id = :repository_id
                        AND namespace = :namespace
                        AND content_hash = :digest
                    """),
                    params,
                ).scalar_one_or_none()

            if saved is not None:
                vector = validate_vector(
                    json.loads(saved),
                    provider.dimensions,
                )
                reused += 1
            else:
                vector = validate_vector(
                    provider.embed_text(content),
                    provider.dimensions,
                )

                with engine.begin() as connection:
                    connection.execute(
                        text("""
                            INSERT INTO embedding_checkpoints
                            (
                                repository_id,
                                namespace,
                                content_hash,
                                embedding
                            )
                            VALUES
                            (
                                :repository_id,
                                :namespace,
                                :digest,
                                :embedding
                            )
                            ON CONFLICT
                            (
                                repository_id,
                                namespace,
                                content_hash
                            )
                            DO NOTHING
                        """),
                        {
                            **params,
                            "embedding": json.dumps(
                                vector,
                                allow_nan=False,
                            ),
                        },
                    )

                generated += 1

            cache[digest] = vector

        vectors.append(list(vector))

        if index % 10 == 0 or index == total:
            logger.info(
                "Indexing repository=%s: %s/%s "
                "(%.1f%%), generated=%s, reused=%s, remaining=%s",
                repository_id,
                index,
                total,
                index * 100 / total,
                generated,
                reused,
                total - index,
            )

    return vectors
