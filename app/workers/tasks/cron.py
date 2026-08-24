"""Cron job scheduler for scheduled deployments."""

import logging
from datetime import datetime, timezone, timedelta

from workers.queue import TaskiqQueue as ArqRedis
from sqlalchemy import select, update as sa_update
from db import AsyncSessionLocal

from config import get_settings
from dependencies import get_redis_client
from models import CronJob, Project, Deployment
from services.deployment import DeploymentService

logger = logging.getLogger(__name__)


def _parse_schedule(schedule: str) -> int:
    """Parse simple schedule strings to interval in minutes.

    Supports:
    - "every N minutes" -> N
    - "every N hours" -> N * 60
    - "every N" -> N (assumes minutes)
    - cron-like "*/N * * * *" -> N minutes
    - plain number -> N minutes
    """
    s = schedule.strip().lower()
    if s.startswith("every "):
        parts = s.split()
        try:
            n = int(parts[1])
            if len(parts) > 2 and "hour" in parts[2]:
                return n * 60
            return n
        except (ValueError, IndexError):
            return 0
    if s.startswith("*/"):
        try:
            return int(s.split("*")[1].split()[0])
        except (ValueError, IndexError):
            return 0
    try:
        return int(s)
    except ValueError:
        return 0


async def cron_tick(ctx):
    """Check for due cron jobs and trigger deployments."""
    now = datetime.now(timezone.utc)
    logger.debug(f"[CronTick] Checking for due jobs at {now.isoformat()}")

    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(CronJob).where(
                CronJob.enabled == True,
                CronJob.next_run_at <= now,
            )
        )
        due_jobs = result.scalars().all()

        if not due_jobs:
            return

        logger.info(f"[CronTick] {len(due_jobs)} cron job(s) due.")

        queue: ArqRedis = ctx["redis"]
        deployment_service = DeploymentService()

        for job in due_jobs:
            try:
                project_result = await db.execute(
                    select(Project).where(Project.id == job.project_id)
                )
                project = project_result.scalar_one_or_none()
                if not project or project.status != "active":
                    logger.warning(f"[CronTick] Project {job.project_id} not active, skipping.")
                    job.enabled = False
                    continue

                commit_data = {
                    "sha": "cron-trigger",
                    "message": f"Cron deployment: {job.name}",
                    "author": "cron",
                    "url": "",
                    "author_date": now.isoformat(),
                }

                deployment = await deployment_service.create(
                    project=project,
                    branch=job.branch,
                    commit=commit_data,
                    db=db,
                    redis_client=get_redis_client(),
                    trigger="cron",
                )
                queued = await queue.enqueue_job("start_deployment", deployment.id)
                deployment.job_id = queued.job_id
                await db.commit()

                job.last_run_at = now
                interval = _parse_schedule(job.schedule)
                if interval > 0:
                    job.next_run_at = now + timedelta(minutes=interval)
                else:
                    job.enabled = False
                    logger.warning(f"[CronTick] Invalid schedule '{job.schedule}', disabling job {job.id}.")

                logger.info(f"[CronTick] Triggered deployment {deployment.id} for cron job {job.name}")

            except Exception as e:
                logger.error(f"[CronTick] Failed to run cron job {job.id}: {e}", exc_info=True)

        await db.commit()
