
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from app.services.queue.client import (
    QUEUE_NAME,
    get_queue,
    enqueue_repository_ingestion,
)
from app.services.queue.worker import WorkerSettings

def test_client_and_worker_use_same_queue():
    assert QUEUE_NAME == WorkerSettings.queue_name

def test_queue_pool_configuration():
    redis = AsyncMock()

    with patch(
        "app.services.queue.client.create_pool",
        new_callable=AsyncMock,
        return_value=redis,
    ) as mock_pool:
        result = asyncio.run(get_queue())

    assert result is redis
    assert (
        mock_pool.call_args.kwargs["default_queue_name"]
        == QUEUE_NAME
    )

def test_repository_ingestion_uses_correct_queue():
    redis = AsyncMock()
    redis.enqueue_job.return_value = SimpleNamespace(
        job_id="test-job-id"
    )

    with patch(
        "app.services.queue.client.get_queue",
        new_callable=AsyncMock,
        return_value=redis,
    ):
        result = asyncio.run(
            enqueue_repository_ingestion(9)
        )

    assert result == "test-job-id"

    redis.enqueue_job.assert_awaited_once_with(
        "ingest_repository_job",
        9,
        _queue_name=QUEUE_NAME,
    )

    redis.aclose.assert_awaited_once()

def test_queue_closes_when_enqueue_fails():
    redis = AsyncMock()
    redis.enqueue_job.side_effect = RuntimeError(
        "Queue unavailable"
    )

    with patch(
        "app.services.queue.client.get_queue",
        new_callable=AsyncMock,
        return_value=redis,
    ):
        with pytest.raises(
            RuntimeError,
            match="Queue unavailable",
        ):
            asyncio.run(
                enqueue_repository_ingestion(9)
            )

    redis.aclose.assert_awaited_once()

def test_missing_job_is_rejected():
    redis = AsyncMock()
    redis.enqueue_job.return_value = None

    with patch(
        "app.services.queue.client.get_queue",
        new_callable=AsyncMock,
        return_value=redis,
    ):
        with pytest.raises(
            RuntimeError,
            match="could not be queued",
        ):
            asyncio.run(
                enqueue_repository_ingestion(9)
            )

    redis.aclose.assert_awaited_once()