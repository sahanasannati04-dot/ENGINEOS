import json
import os

from arq import ArqRedis, create_pool

from app.services.queue.redis import get_redis_settings

RENDER_INDEXER = os.getenv("ENGINEOS_RENDER_INDEXER") == "1"
QUEUE_NAME = (
    "engineos:render:json:v1" if RENDER_INDEXER else "ai-engineering-platform"
)


def encode_job(data):
    return json.dumps(data, allow_nan=False).encode("utf-8")


def queue_codec():
    if RENDER_INDEXER:
        return {"job_serializer": encode_job, "job_deserializer": json.loads}
    return {}


async def get_queue() -> ArqRedis:
    return await create_pool(
        get_redis_settings(),
        default_queue_name=QUEUE_NAME,
        **queue_codec(),
    )


async def enqueue_repository_ingestion(repository_id: int) -> str:
    redis = await get_queue()
    try:
        job = await redis.enqueue_job(
            "ingest_repository_job",
            repository_id,
            _queue_name=QUEUE_NAME,
        )
        if job is None:
            raise RuntimeError("Repository ingestion job could not be queued.")
        return job.job_id
    finally:
        await redis.aclose()
