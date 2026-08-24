"""MCP (Model Context Protocol) style endpoint for external AI agents.

Provides structured access to deployment data, project configs, and
infrastructure state for agent-driven auditing and remediation.
"""

import logging
from fastapi import APIRouter, Request, Depends, HTTPException, Header
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from db import get_db
from models import Project, Deployment, RemoteNode, User, TeamMember, ApiKey
from config import Settings, get_settings
from services.ai_audit import AIAuditService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/mcp", tags=["mcp"])


async def _authenticate(
    request: Request,
    authorization: str | None = Header(None),
    db: AsyncSession = Depends(get_db),
) -> User:
    """Authenticate via API key (same as REST API)."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing API key. Use 'Bearer ak_xxxxx'.")
    raw = authorization[7:]
    if not raw.startswith("ak_"):
        raise HTTPException(status_code=401, detail="Invalid API key format.")
    token_hash = ApiKey.hash_token(raw)
    result = await db.execute(
        select(ApiKey).where(
            ApiKey._token == token_hash,
            ApiKey.status == "active",
        )
    )
    key = result.scalar_one_or_none()
    if not key:
        raise HTTPException(status_code=401, detail="Invalid or revoked API key.")
    user_result = await db.execute(select(User).where(User.id == key.user_id))
    user = user_result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=401, detail="User not found.")
    return user


@router.get("/tools", name="mcp_list_tools")
async def list_tools(
    request: Request,
    user: User = Depends(_authenticate),
):
    """List available MCP tools."""
    return {
        "tools": [
            {
                "name": "list_projects",
                "description": "List all accessible projects",
                "parameters": {},
            },
            {
                "name": "get_project",
                "description": "Get project details by ID",
                "parameters": {"project_id": "string"},
            },
            {
                "name": "list_deployments",
                "description": "List deployments for a project",
                "parameters": {"project_id": "string", "limit": "int (default 20)"},
            },
            {
                "name": "get_deployment",
                "description": "Get deployment details by ID",
                "parameters": {"deployment_id": "string"},
            },
            {
                "name": "audit_deployment",
                "description": "AI-audit a deployment for issues and fixes",
                "parameters": {"deployment_id": "string"},
            },
            {
                "name": "audit_project",
                "description": "AI-audit a project configuration",
                "parameters": {"project_id": "string"},
            },
            {
                "name": "audit_infra",
                "description": "AI-audit infrastructure health",
                "parameters": {},
            },
            {
                "name": "list_nodes",
                "description": "List remote deployment nodes",
                "parameters": {},
            },
        ]
    }


@router.post("/invoke", name="mcp_invoke")
async def invoke_tool(
    request: Request,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
    user: User = Depends(_authenticate),
):
    """Invoke an MCP tool by name with parameters."""
    body = await request.json()
    tool = body.get("tool")
    params = body.get("parameters", {})

    if tool == "list_projects":
        result = await db.execute(
            select(Project)
            .join(TeamMember, TeamMember.team_id == Project.team_id)
            .where(TeamMember.user_id == user.id)
            .order_by(Project.created_at.desc())
        )
        projects = result.scalars().all()
        return {
            "result": [
                {
                    "id": p.id,
                    "name": p.name,
                    "status": p.status,
                    "hostname": p.hostname,
                    "repo": f"{p.repo_provider}/{p.repo_full_name}",
                }
                for p in projects
            ]
        }

    elif tool == "get_project":
        project = await db.get(Project, params.get("project_id"))
        if not project:
            raise HTTPException(status_code=404, detail="Project not found")
        return {
            "result": {
                "id": project.id,
                "name": project.name,
                "status": project.status,
                "hostname": project.hostname,
                "config": project.config,
                "repo_provider": project.repo_provider,
                "repo_full_name": project.repo_full_name,
            }
        }

    elif tool == "list_deployments":
        project_id = params.get("project_id")
        limit = min(params.get("limit", 20), 100)
        result = await db.execute(
            select(Deployment)
            .where(Deployment.project_id == project_id)
            .order_by(Deployment.created_at.desc())
            .limit(limit)
        )
        deployments = result.scalars().all()
        return {
            "result": [
                {
                    "id": d.id,
                    "status": d.status,
                    "conclusion": d.conclusion,
                    "branch": d.branch,
                    "commit_sha": d.commit_sha,
                    "trigger": d.trigger,
                    "created_at": d.created_at.isoformat() if d.created_at else None,
                    "url": d.url,
                }
                for d in deployments
            ]
        }

    elif tool == "get_deployment":
        result = await db.execute(
            select(Deployment)
            .options(selectinload(Deployment.project))
            .where(Deployment.id == params.get("deployment_id"))
        )
        deployment = result.scalar_one_or_none()
        if not deployment:
            raise HTTPException(status_code=404, detail="Deployment not found")
        return {
            "result": {
                "id": deployment.id,
                "project": deployment.project.name if deployment.project else None,
                "status": deployment.status,
                "conclusion": deployment.conclusion,
                "branch": deployment.branch,
                "commit_sha": deployment.commit_sha,
                "error": deployment.error,
                "container_id": deployment.container_id,
                "container_status": deployment.container_status,
                "url": deployment.url,
            }
        }

    elif tool == "audit_deployment":
        result = await db.execute(
            select(Deployment)
            .options(selectinload(Deployment.project))
            .where(Deployment.id == params.get("deployment_id"))
        )
        deployment = result.scalar_one_or_none()
        if not deployment:
            raise HTTPException(status_code=404, detail="Deployment not found")
        service = AIAuditService(settings)
        audit = await service.audit_deployment(deployment)
        return {"result": audit}

    elif tool == "audit_project":
        project = await db.get(Project, params.get("project_id"))
        if not project:
            raise HTTPException(status_code=404, detail="Project not found")
        dep_result = await db.execute(
            select(Deployment)
            .where(Deployment.project_id == project.id)
            .order_by(Deployment.created_at.desc())
            .limit(10)
        )
        deployments = dep_result.scalars().all()
        service = AIAuditService(settings)
        audit = await service.audit_project(project, deployments)
        return {"result": audit}

    elif tool == "audit_infra":
        nodes_result = await db.execute(
            select(RemoteNode).order_by(RemoteNode.name)
        )
        nodes = nodes_result.scalars().all()
        service = AIAuditService(settings)
        audit = await service.audit_infra(nodes=nodes)
        return {"result": audit}

    elif tool == "list_nodes":
        result = await db.execute(
            select(RemoteNode).order_by(RemoteNode.name)
        )
        nodes = result.scalars().all()
        return {
            "result": [
                {
                    "id": n.id,
                    "name": n.name,
                    "host": n.host,
                    "status": n.status,
                    "max_deployments": n.max_deployments,
                }
                for n in nodes
            ]
        }

    else:
        raise HTTPException(status_code=400, detail=f"Unknown tool: {tool}")
