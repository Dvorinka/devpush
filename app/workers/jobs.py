"""Taskiq worker configuration.

Replaces the ARQ WorkerSettings. Tasks are registered in workers/broker.py.
Cron jobs are handled by a scheduler task that runs alongside the worker.
"""

import asyncio
import logging

from workers.broker import broker
from workers.tasks.reconcile import reconcile_deployments_tick
from workers.tasks.cron import cron_tick
from config import get_settings

logger = logging.getLogger(__name__)

settings = get_settings()


async def _reconcile_scheduler():
    """Run reconcile_deployments_tick on a fixed interval."""
    interval = max(1, settings.reconcile_interval_seconds)
    logger.info(f"Reconcile scheduler started with interval={interval}s")
    while True:
        try:
            await reconcile_deployments_tick(None)
        except Exception as e:
            logger.error(f"Reconcile tick failed: {e}", exc_info=True)
        await asyncio.sleep(interval)


async def _cron_scheduler():
    """Run cron_tick every 5 minutes."""
    logger.info("Cron scheduler started (5 min interval)")
    while True:
        try:
            await cron_tick(None)
        except Exception as e:
            logger.error(f"Cron tick failed: {e}", exc_info=True)
        await asyncio.sleep(300)


async def startup():
    """Called when the taskiq worker starts."""
    from workers.tasks.deployment import reconcile_edge_network
    await reconcile_edge_network({"broker": broker})
    # Start scheduler tasks
    asyncio.create_task(_reconcile_scheduler())
    asyncio.create_task(_cron_scheduler())


# Register startup hook
broker.on_startup(startup)
