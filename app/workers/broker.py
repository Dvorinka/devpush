"""Taskiq broker and task registry.

Replaces ARQ as the job queue. All tasks are registered here and dispatched
via the compatibility wrapper in workers/queue.py.
"""

import asyncio
import logging
from taskiq import AsyncTaskiqDecoratedTask, TaskiqEvents
from taskiq_redis import RedisAsyncResultBackend, ListQueueBroker

from config import get_settings

logger = logging.getLogger(__name__)

settings = get_settings()

result_backend = RedisAsyncResultBackend(
    redis_url=settings.redis_url,
)

broker = ListQueueBroker(
    url=settings.redis_url,
).with_result_backend(result_backend)

# Import task functions
from workers.tasks.deployment import (
    start_deployment as _start_deployment,
    reconcile_edge_network as _reconcile_edge_network,
    finalize_deployment as _finalize_deployment,
    fail_deployment as _fail_deployment,
    delete_container as _delete_container,
    cleanup_inactive_containers as _cleanup_inactive_containers,
)
from workers.tasks.project import delete_project as _delete_project
from workers.tasks.reconcile import reconcile_deployments_tick as _reconcile_deployments_tick
from workers.tasks.storage import provision_storage as _provision_storage, deprovision_storage as _deprovision_storage, reset_storage as _reset_storage
from workers.tasks.team import delete_team as _delete_team
from workers.tasks.user import delete_user as _delete_user
from workers.tasks.cron import cron_tick as _cron_tick
from workers.tasks.registry import (
    pull_runner_image as _pull_runner_image,
    pull_all_runner_images as _pull_all_runner_images,
    clear_runner_image as _clear_runner_image,
    clear_all_runner_images as _clear_all_runner_images,
)

# Register all tasks with the broker.
# Task names match the strings used in enqueue_job calls.
_task_registry: dict[str, AsyncTaskiqDecoratedTask] = {}


def _register(func, name: str | None = None):
    """Register a function as a taskiq task and add to registry.

    Wraps the function to inject a dummy context dict as the first argument,
    maintaining compatibility with the ARQ-style `ctx` parameter.
    """
    import functools

    task_name = name or func.__name__

    @functools.wraps(func)
    async def _wrapper(*args, **kwargs):
        return await func({}, *args, **kwargs)

    decorated = broker.register_task(_wrapper, task_name=task_name)
    _task_registry[task_name] = decorated
    return decorated


start_deployment = _register(_start_deployment)
reconcile_edge_network = _register(_reconcile_edge_network)
finalize_deployment = _register(_finalize_deployment)
fail_deployment = _register(_fail_deployment)
delete_container = _register(_delete_container)
cleanup_inactive_containers = _register(_cleanup_inactive_containers)
delete_project = _register(_delete_project)
delete_team = _register(_delete_team)
delete_user = _register(_delete_user)
provision_storage = _register(_provision_storage)
deprovision_storage = _register(_deprovision_storage)
reset_storage = _register(_reset_storage)
pull_runner_image = _register(_pull_runner_image)
pull_all_runner_images = _register(_pull_all_runner_images)
clear_runner_image = _register(_clear_runner_image)
clear_all_runner_images = _register(_clear_all_runner_images)
reconcile_deployments_tick = _register(_reconcile_deployments_tick)
cron_tick = _register(_cron_tick)


def get_task(task_name: str) -> AsyncTaskiqDecoratedTask | None:
    """Look up a registered task by name."""
    return _task_registry.get(task_name)


# --- Worker startup event: cron schedulers ---

async def _reconcile_scheduler():
    """Run reconcile_deployments_tick on a fixed interval."""
    interval = max(1, settings.reconcile_interval_seconds)
    logger.info(f"Reconcile scheduler started with interval={interval}s")
    while True:
        try:
            await _reconcile_deployments_tick({})
        except Exception as e:
            logger.error(f"Reconcile tick failed: {e}", exc_info=True)
        await asyncio.sleep(interval)


async def _cron_scheduler():
    """Run cron_tick every 5 minutes."""
    logger.info("Cron scheduler started (5 min interval)")
    while True:
        try:
            await _cron_tick({})
        except Exception as e:
            logger.error(f"Cron tick failed: {e}", exc_info=True)
        await asyncio.sleep(300)


async def _worker_startup(state):
    """Called when the taskiq worker starts."""
    await _reconcile_edge_network({})
    asyncio.create_task(_reconcile_scheduler())
    asyncio.create_task(_cron_scheduler())


broker.add_event_handler(TaskiqEvents.WORKER_STARTUP, _worker_startup)
