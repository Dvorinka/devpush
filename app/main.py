import logging
import os
from contextlib import asynccontextmanager

from workers.queue import create_queue
from fastapi import FastAPI, Request, Depends, HTTPException, Response
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.middleware import Middleware
from starlette.middleware.sessions import SessionMiddleware
from starlette_wtf import CSRFProtectMiddleware
from middleware.rate_limit import RateLimitMiddleware

from config import get_settings, Settings
from db import get_db, AsyncSessionLocal
from dependencies import get_current_user, TemplateResponse
from models import User, Team, Deployment, Project
from routers import auth, project, github, gitea, google, oidc, team, user, event, admin, api, ai_chat, cloudflare, bitbucket, mcp
from services.loki import LokiService
from utils.urls import get_relative_url

settings = get_settings()


class CachedStaticFiles(StaticFiles):
    async def get_response(self, path: str, scope) -> Response:
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response


log_level = getattr(logging, settings.log_level.upper(), logging.INFO)
logging.basicConfig(level=log_level)
if log_level > logging.DEBUG:
    logging.getLogger("sqlalchemy").setLevel(logging.WARNING)

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    redis_settings = settings.redis_url
    app.state.redis_pool = await create_queue(redis_settings)
    from workers.broker import broker
    await broker.startup()
    app.state.loki_service = LokiService()
    try:
        yield
    finally:
        try:
            await app.state.loki_service.client.aclose()
            await app.state.redis_pool.close()
            from workers.broker import broker
            await broker.shutdown()
        except Exception:
            pass


app = FastAPI(
    lifespan=lifespan,
    middleware=[
        Middleware(
            SessionMiddleware,
            secret_key=settings.secret_key,
            https_only=(settings.url_scheme == "https"),
            same_site="lax",
            max_age=settings.auth_token_ttl_days * 24 * 60 * 60,
        ),
        Middleware(CSRFProtectMiddleware, csrf_secret=settings.secret_key),
        Middleware(RateLimitMiddleware),
    ],
)
app.mount("/assets", CachedStaticFiles(directory="assets"), name="assets")
os.makedirs(settings.upload_dir, exist_ok=True)
app.mount("/upload", StaticFiles(directory=settings.upload_dir), name="upload")


@app.middleware("http")
async def refresh_auth_cookie(request: Request, call_next):
    """Sets auth cookie if dependency flagged refresh."""
    response = await call_next(request)
    refresh = getattr(request.state, "auth_cookie_refresh", None)
    if refresh:
        response.set_cookie(
            "auth_token",
            refresh["value"],
            httponly=True,
            samesite="lax",
            secure=(settings.url_scheme == "https"),
            path="/",
            max_age=refresh["max_age"],
        )
    return response


@app.middleware("http")
async def structured_error_logging(request: Request, call_next):
    """Log 5xx errors with request context for better debugging."""
    import time
    start = time.time()
    response = await call_next(request)
    duration = time.time() - start

    if response.status_code >= 500:
        logger.error(
            "Server error %s %s -> %s | path=%s | method=%s | client=%s | duration=%.3fs",
            request.method,
            request.url.path,
            response.status_code,
            request.url.path,
            request.method,
            request.client.host if request.client else "unknown",
            duration,
        )

    # Record Prometheus metrics (skip /metrics itself to avoid recursion)
    if not request.url.path.startswith("/metrics"):
        try:
            from utils.metrics import http_requests_total, http_request_duration_seconds
            http_requests_total.labels(
                method=request.method,
                path=request.url.path,
                status=str(response.status_code),
            ).inc()
            http_request_duration_seconds.labels(
                method=request.method,
                path=request.url.path,
            ).observe(duration)
        except Exception:
            pass

    return response


@app.get("/metrics")
async def metrics():
    """Prometheus metrics endpoint."""
    from utils.metrics import get_metrics, metrics_content_type
    return Response(
        content=get_metrics(),
        media_type=metrics_content_type(),
    )


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/deployment-not-found/{host}")
async def catch_all_missing_container(
    request: Request,
    host: str,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    current_user = await get_current_user(
        request=request,
        db=db,
        settings=settings,
        redirect_on_fail=False,
    )

    if current_user and host.endswith(settings.deploy_domain):
        import re

        subdomain = host.removesuffix(f".{settings.deploy_domain}")

        match = re.match(
            r"^(?P<project_slug>.+)-id-(?P<short_id>[a-f0-9]{7})$", subdomain
        )
        if match:
            project_slug = match.group("project_slug")
            short_id = match.group("short_id")
            async with AsyncSessionLocal() as db:
                result = await db.execute(
                    select(Deployment, Project, Team)
                    .join(Project, Deployment.project_id == Project.id)
                    .join(Team, Project.team_id == Team.id)
                    .where(
                        Project.slug == project_slug,
                        Deployment.id.startswith(short_id),
                    )
                )
                deployment, project, team = result.first() or (None, None, None)
                if deployment:
                    return TemplateResponse(
                        request=request,
                        name="error/deployment-not-found.html",
                        status_code=404,
                        context={
                            "current_user": current_user,
                            "deployment_url": get_relative_url(
                                request,
                                "project_deployment",
                                team_slug=team.slug,
                                project_name=project.name,
                                deployment_id=deployment.id,
                            ).include_query_params(action="redeploy"),
                            "deployment_id": deployment.id,
                        },
                    )

        return TemplateResponse(
            request=request,
            name="error/deployment-not-found.html",
            status_code=404,
            context={"current_user": current_user},
        )

    return TemplateResponse(
        request=request,
        name="error/deployment-not-found.html",
        status_code=404,
        context={},
    )


@app.get("/", name="root")
async def root(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = await db.execute(
        select(Team.slug).where(Team.id == current_user.default_team_id)
    )
    team_slug = result.scalar_one_or_none()
    if team_slug:
        return RedirectResponse(f"/{team_slug}", status_code=302)


app.include_router(auth.router)
app.include_router(admin.router)
app.include_router(user.router)
app.include_router(project.router)
app.include_router(github.router)
app.include_router(gitea.router)
app.include_router(google.router)
app.include_router(oidc.router)
app.include_router(team.router)
app.include_router(event.router)
app.include_router(api.router)
app.include_router(ai_chat.router)
app.include_router(cloudflare.router)
app.include_router(bitbucket.router)
app.include_router(mcp.router)


@app.exception_handler(404)
async def handle_404(request: Request, exc: HTTPException):
    return TemplateResponse(
        request=request, name="error/404.html", status_code=404, context={}
    )


@app.exception_handler(500)
async def handle_500(request: Request, exc: HTTPException):
    return TemplateResponse(
        request=request, name="error/500.html", status_code=500, context={}
    )
