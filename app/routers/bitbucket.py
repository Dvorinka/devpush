"""Bitbucket webhook handler and connection management."""

import logging
from fastapi import APIRouter, Request, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from workers.queue import TaskiqQueue as ArqRedis

from dependencies import (
    get_current_user,
    TemplateResponse,
    flash,
    get_db,
    get_translation as _,
    get_redis_client,
    get_queue,
)
from models import User, BitbucketConnection, Project
from services.bitbucket import BitbucketService
from services.deployment import DeploymentService
from config import get_settings, Settings

router = APIRouter(prefix="/api/bitbucket")

logger = logging.getLogger(__name__)


@router.get("/repo-select", name="bitbucket_repo_select")
async def bitbucket_repo_select(
    request: Request,
    connection_id: int | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Repository selection for project creation from Bitbucket."""
    result = await db.execute(
        select(BitbucketConnection)
        .where(BitbucketConnection.user_id == current_user.id)
        .order_by(BitbucketConnection.created_at.desc())
    )
    connections = result.scalars().all()

    selected_connection = None
    if connections:
        if connection_id:
            selected_connection = next(
                (c for c in connections if c.id == connection_id), connections[0]
            )
        else:
            selected_connection = connections[0]

    repos = []
    if selected_connection:
        try:
            service = BitbucketService(selected_connection.token)
            repos = await service.get_repositories(selected_connection.workspace)
            await service.close()
        except Exception as e:
            logger.error(f"Failed to fetch Bitbucket repos: {e}")
            flash(request, _("Failed to fetch repositories: %s") % str(e), "error")

    return TemplateResponse(
        request=request,
        name="bitbucket/partials/_repo-select.html",
        context={
            "current_user": current_user,
            "connections": connections,
            "selected_connection": selected_connection,
            "repos": repos,
        },
    )


@router.post("/webhook", name="bitbucket_webhook")
async def bitbucket_webhook(
    request: Request,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
    job_queue: ArqRedis = Depends(get_queue),
):
    """Handle Bitbucket push webhooks."""
    try:
        payload = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON payload.")

    event = request.headers.get("X-Event-Key", "")
    if event != "repo:push":
        return Response(status_code=200)

    repo = payload.get("repository", {})
    workspace = repo.get("workspace", {}).get("slug", "")
    repo_slug = repo.get("name", "")
    repo_full_name = f"{workspace}/{repo_slug}"

    push = payload.get("push", {})
    changes = push.get("changes", [])

    if not changes:
        return Response(status_code=200)

    change = changes[0]
    branch = change.get("new", {}).get("name", "")
    commit_sha = change.get("new", {}).get("target", {}).get("hash", "")

    if not branch or not commit_sha:
        return Response(status_code=200)

    # Find projects matching this repo
    result = await db.execute(
        select(Project).where(
            Project.repo_provider == "bitbucket",
            Project.repo_full_name == repo_full_name,
            Project.status == "active",
        )
    )
    projects = result.scalars().all()

    if not projects:
        return Response(status_code=200)

    redis_client = get_redis_client()
    deployment_service = DeploymentService()

    for project in projects:
        try:
            # Check deployment rules
            rules = project.config.get("deployment_rules", {})
            if not rules.get("auto_deploy", True):
                continue

            deploy_branches = rules.get("deploy_branches", "main,master")
            if deploy_branches.strip() != "*":
                allowed = [b.strip() for b in deploy_branches.split(",") if b.strip()]
                if branch not in allowed:
                    continue

            commit_data = {
                "sha": commit_sha,
                "message": change.get("new", {}).get("target", {}).get("message", ""),
                "author": change.get("new", {}).get("target", {}).get("author", {}).get("user", {}).get("display_name", ""),
                "url": "",
                "author_date": change.get("new", {}).get("target", {}).get("date", ""),
            }

            deployment = await deployment_service.create(
                project=project,
                branch=branch,
                commit=commit_data,
                db=db,
                redis_client=redis_client,
                trigger="webhook",
            )
            job = await job_queue.enqueue_job("start_deployment", deployment.id)
            deployment.job_id = job.job_id
            await db.commit()

            logger.info(
                f"Deployment {deployment.id} created for Bitbucket commit {commit_sha} on project {project.name}"
            )
        except Exception as e:
            logger.error(
                f"Failed to create deployment for project {project.name}: {e}",
                exc_info=True,
            )
            continue

    return Response(status_code=200)
