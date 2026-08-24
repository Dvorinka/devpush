"""Redis-based rate limiting middleware."""

import logging
import time

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from config import get_settings

logger = logging.getLogger(__name__)

EXEMPT_PATHS = frozenset(
    {
        "/health",
        "/ping",
        "/api/health",
    }
)


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Sliding window rate limiter using Redis.

    Limits requests per IP address across all routes. Exempts health
    check endpoints and static asset paths.
    """

    async def dispatch(self, request: Request, call_next):
        settings = get_settings()

        if not settings.rate_limit_enabled:
            return await call_next(request)

        path = request.url.path
        if path in EXEMPT_PATHS or path.startswith("/static/"):
            return await call_next(request)

        client_ip = request.client.host if request.client else "unknown"
        key = f"rate_limit:{client_ip}"

        try:
            redis = getattr(request.app.state, "redis_pool", None)
            if redis is None:
                return await call_next(request)

            now = int(time.time())
            window = settings.rate_limit_window_seconds
            limit = settings.rate_limit_requests

            pipe = redis.pipeline()
            pipe.zremrangebyscore(key, 0, now - window)
            pipe.zadd(key, {str(now): now})
            pipe.zcard(key)
            pipe.expire(key, window)
            results = await pipe.execute()

            count = results[2]

            if count > limit:
                retry_after = window - (now - (now - window))
                logger.warning(
                    "Rate limit exceeded for %s: %d/%d in %ds window",
                    client_ip,
                    count,
                    limit,
                    window,
                )
                return JSONResponse(
                    {"error": "Rate limit exceeded. Please try again later."},
                    status_code=429,
                    headers={
                        "Retry-After": str(max(retry_after, 1)),
                        "X-RateLimit-Limit": str(limit),
                        "X-RateLimit-Remaining": "0",
                    },
                )

            response = await call_next(request)
            response.headers["X-RateLimit-Limit"] = str(limit)
            response.headers["X-RateLimit-Remaining"] = str(
                max(limit - count, 0)
            )
            return response

        except Exception as e:
            logger.warning(f"Rate limit check failed: {e}")
            return await call_next(request)
