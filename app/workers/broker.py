"""Taskiq broker and task registry.

Replaces ARQ as the job queue. All tasks are registered here and dispatched
via the compatibility wrapper in workers/queue.py.
"""

import logging
from taskiq import AsyncTaskiqDecoratedTask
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
    start_deployment,
    reconcile_edge_network,
    finalize_deployment,
    fail_deployment,
    delete_container,
    cleanup_inactive_containers,
)
from workers.tasks.project import delete_project
from workers.tasks.reconcile import reconcile_deployments_tick
from workers.tasks.storage import provision_storage, deprovision_storage, reset_storage
from workers.tasks.team import delete_team
from workers.tasks.user import delete_user
from workers.tasks.cron import cron_tick
from workers.tasks.registry import (
    pull_runner_image,
    pull_all_runner_images,
    clear_runner_image,
    clear_all_runner_images,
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


start_deployment = _register(start_deployment)
reconcile_edge_network = _register(reconcile_edge_network)
finalize_deployment = _register(finalize_deployment)
fail_deployment = _register(fail_deployment)
delete_container = _register(delete_container)
cleanup_inactive_containers = _register(cleanup_inactive_containers)
delete_project = _register(delete_project)
delete_team = _register(delete_team)
delete_user = _register(delete_user)
provision_storage = _register(provision_storage)
deprovision_storage = _register(deprovision_storage)
reset_storage = _register(reset_storage)
pull_runner_image = _register(pull_runner_image)
pull_all_runner_images = _register(pull_all_runner_images)
clear_runner_image = _register(clear_runner_image)
clear_all_runner_images = _register(clear_all_runner_images)
reconcile_deployments_tick = _register(reconcile_deployments_tick)
cron_tick = _register(cron_tick)


def get_task(task_name: str) -> AsyncTaskiqDecoratedTask | None:
    """Look up a registered task by name."""
    return _task_registry.get(task_name)
