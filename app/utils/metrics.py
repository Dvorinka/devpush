"""Prometheus metrics for /dev/push."""

from prometheus_client import Counter, Histogram, Gauge, generate_latest, CONTENT_TYPE_LATEST

# HTTP metrics
http_requests_total = Counter(
    "devpush_http_requests_total",
    "Total HTTP requests",
    ["method", "path", "status"],
)

http_request_duration_seconds = Histogram(
    "devpush_http_request_duration_seconds",
    "HTTP request duration in seconds",
    ["method", "path"],
)

# Deployment metrics
deployments_total = Counter(
    "devpush_deployments_total",
    "Total deployments by status",
    ["status", "project_id"],
)

deployments_active = Gauge(
    "devpush_deployments_active",
    "Currently active deployments",
)

deployments_build_duration_seconds = Histogram(
    "devpush_deployment_build_duration_seconds",
    "Deployment build duration in seconds",
    ["project_id"],
)

# Container metrics
containers_active = Gauge(
    "devpush_containers_active",
    "Currently active containers",
)

# Database connection pool
db_pool_size = Gauge(
    "devpush_db_pool_size",
    "Database connection pool size",
)

# Redis queue
queue_jobs_pending = Gauge(
    "devpush_queue_jobs_pending",
    "Pending jobs in Redis queue",
)


def get_metrics() -> str:
    """Return Prometheus-formatted metrics."""
    return generate_latest()


def metrics_content_type() -> str:
    return CONTENT_TYPE_LATEST
