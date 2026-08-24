"""Compatibility wrapper that mimics the ARQ ArqRedis API.

Allows existing enqueue_job call sites to work with taskiq without changes.
"""

import asyncio
import logging
import uuid
from typing import Any

from redis.asyncio import Redis

logger = logging.getLogger(__name__)


class JobResult:
    """Mimics ARQ's Job return from enqueue_job."""

    def __init__(self, job_id: str):
        self.job_id = job_id


class JobInfo:
    """Mimics ARQ's JobInfo."""

    def __init__(self, success: bool | None, status: str = "in_progress"):
        self.success = success
        self.status = status


class Job:
    """Mimics ARQ's Job class for abort/info operations."""

    def __init__(self, job_id: str, redis: "TaskiqQueue"):
        self.job_id = job_id
        self._redis = redis
        self._redis_client = redis._redis

    async def info(self) -> JobInfo | None:
        """Check job status via Redis."""
        # Check if the job has been completed
        result_key = f"taskiq:result:{self.job_id}"
        exists = await self._redis_client.exists(result_key)
        if exists:
            # Job has a result — check if it was successful
            raw = await self._redis_client.get(result_key)
            if raw and b'"is_err":false' in raw:
                return JobInfo(success=True, status="complete")
            return JobInfo(success=False, status="complete")
        # Check if abort was requested
        abort_key = f"devpush:abort:{self.job_id}"
        aborted = await self._redis_client.exists(abort_key)
        if aborted:
            return JobInfo(success=False, status="aborted")
        # Job is still in progress
        return JobInfo(success=None, status="in_progress")

    async def abort(self) -> bool:
        """Signal job cancellation via Redis flag."""
        abort_key = f"devpush:abort:{self.job_id}"
        await self._redis_client.set(abort_key, "1", ex=3600)
        logger.info(f"Abort requested for job {self.job_id}")
        return True


class TaskiqQueue:
    """Drop-in replacement for ArqRedis.

    Provides enqueue_job() with the same signature as ARQ,
    dispatching to taskiq tasks under the hood.
    """

    def __init__(self, redis_url: str):
        self._redis = Redis.from_url(redis_url)
        self._redis_url = redis_url

    async def enqueue_job(
        self,
        task_name: str,
        *args: Any,
        _defer_by: int | float | None = None,
        **kwargs: Any,
    ) -> JobResult | None:
        """Enqueue a task by name, mimicking ARQ's enqueue_job.

        Args:
            task_name: Name of the registered task.
            *args: Positional arguments passed to the task.
            _defer_by: Seconds to delay execution (ARQ compatibility).
            **kwargs: Keyword arguments passed to the task.

        Returns:
            JobResult with job_id, or None if task not found.
        """
        from workers.broker import get_task
        task = get_task(task_name)
        if task is None:
            logger.error(f"Task '{task_name}' not found in registry")
            return None

        job_id = str(uuid.uuid4())

        if _defer_by and _defer_by > 0:
            # Schedule deferred execution via asyncio
            async def _deferred():
                await asyncio.sleep(_defer_by)
                try:
                    await task.kiq(*args, task_id=job_id, **kwargs)
                except Exception as e:
                    logger.error(f"Deferred task '{task_name}' failed: {e}")

            asyncio.create_task(_deferred())
        else:
            try:
                await task.kiq(*args, task_id=job_id, **kwargs)
            except Exception as e:
                logger.error(f"Failed to enqueue task '{task_name}': {e}")
                return None

        return JobResult(job_id=job_id)

    async def close(self):
        """Close the Redis connection."""
        await self._redis.aclose()

    def pipeline(self):
        """Expose Redis pipeline for compatibility (e.g. rate limiter)."""
        return self._redis.pipeline()

    @property
    def redis(self) -> Redis:
        """Expose underlying Redis client for compatibility."""
        return self._redis


async def create_queue(redis_url: str) -> TaskiqQueue:
    """Create and initialize a TaskiqQueue (replaces arq.create_pool)."""
    queue = TaskiqQueue(redis_url)
    return queue
