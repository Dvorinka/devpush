# Architecture

This document describes the high‑level architecture of /dev/push, how the main services interact, and the end‑to‑end deployment flow. It reflects the current implementation in this repo.

## Stack

- Docker & [Docker Compose](https://github.com/docker/compose)
- [Traefik](https://github.com/traefik/traefik)
- [Loki](https://github.com/grafana/loki)
- [Alloy](https://github.com/grafana/alloy)
- [PostgreSQL](https://www.postgresql.org/)
- [Redis](https://redis.io/)
- [FastAPI](https://fastapi.tiangolo.com/)
- [arq](https://arq-docs.helpmanual.io/)
- [HTMX](https://htmx.org)
- [Alpine.js](https://alpinejs.dev/)
- [Basecoat](https://basecoatui.com)

## Overview

- **App**: The app handles all of the user-facing logic (managing teams/projects, authenticating, searching logs...). It communicates with the workers via Redis.
- **Workers**: When we create a new deployment, we queue a deploy job using arq (`app/workers/jobs.py`). It will start a container, then delegate monitoring to a separate background worker (`app/workers/monitor.py`), before wrapping things back with yet another job. These workers are also used to run certain batch jobs (e.g. deleting a team, cleaning up inactive deployments and their containers). Deployment lifecycle statuses: `prepare → deploy → finalize → completed` (with `conclusion`: succeeded/failed/canceled/skipped; `fail` is transient for failure handling).
- **Logs**: build and runtime logs are streamed from Loki and served to the user via an SSE endpoint in the app.
- **Runners**: User apps run inside runner containers pulled from the registry catalog (e.g. `ghcr.io/devpushhq/runner-python-3.12:1.0.0`). The deploy job (`app/workers/tasks/deployment.py`) creates the container and runs the configured build/start commands.
- **Reverse proxy**: We have Traefik sitting in front of both app and the deployed runner containers. All routing is done using Traefik labels, and we also maintain environment and branch aliases (e.g. `my-project-env-staging.devpush.app`) using Traefik config files.

## File structure

- `app/`: The main FastAPI application (see README file).
- `app/workers`: The workers (`jobs` and `monitor`)
- `docker/`: Container definitions and entrypoint scripts for the app/workers and local development.
- `scripts/`: Helper scripts for local (macOS) and production environments
- `compose/`: Container orchestration with Docker Compose. Files: `base.yml`, `override.yml`, `override.dev.yml`, and SSL provider-specific files (`ssl-default.yml`, `ssl-cloudflare.yml`, etc.).

Operational script notes:
- `start.sh`, `stop.sh`, and `restart.sh` support component-scoped operations via `--components <csv>`.
- `update.sh` defaults to updating `app` only; use `--all`, `--components`, `--full`, or `scripts/upgrades/*.json` metadata to widen update scope.

## System Diagram

```mermaid
flowchart TB
  subgraph External
    GH[GitHub]
    DNS[DNS/Cloudflare]
    ACME[Let's Encrypt]
  end

  subgraph Proxy
    T[Traefik]
  end

  subgraph Core
    A[FastAPI App]
    W[Jobs Worker]
    M[Monitor Worker]
  end

  subgraph Data
    PG[(PostgreSQL)]
    R[(Redis)]
    AL[Alloy]
    L[(Loki)]
  end

  subgraph Runtime
    DP[Docker Socket Proxy]
    RC[Runner Containers]
  end

  GH -- webhooks/OAuth --> A
  DNS -- routes --> T
  ACME -- certs --> T
  T -- HTTP --> A
  T -- HTTP --> RC
  A -- SQL --> PG
  A -- enqueue/jobs --> R
  W -- consume/jobs --> R
  M -- read/write --> R
  W -- Docker API --> DP
  M -- Docker API --> DP
  DP -- create/manage --> RC
  RC -- logs --> AL
  AL -- ingest --> L
  A -- query logs --> L
```

Notes:

- Runner containers write logs locally; Alloy tails those files and ships them to Loki. The app queries Loki to stream build/runtime logs to clients (SSE).
- Traefik routes both the app and user deployments. Dynamic file configuration is generated for aliases and custom domains.
- When Cloudflare Tunnel is active, traffic flows: User → Cloudflare edge → Tunnel → cloudflared container → Traefik → deployment. No public IP needed.

## Components

### App (FastAPI)

- Web app and webhook API, allowing users to login and manage teams/projects/deployments.
- Processes GitHub, Gitea, and GitLab webhooks; creates deployments; serves SSE for project updates and deployment logs.
- Authentication: magic link, Google OAuth, and generic OIDC/SSO (Keycloak, Auth0, Okta, Dex).
- Rate limiting: Redis-based sliding window middleware (configurable via env vars).
- AI chat: optional in-app help widget backed by any OpenAI-compatible API.
- Files: `app/main.py`, `app/routers/*`, `app/services/*`, `app/models.py`, `app/middleware/rate_limit.py`.

### Workers

#### Jobs

- Background jobs for deployments and cleanup.
- Jobs: `start_deployment`, `finalize_deployment`, `fail_deployment`, `delete_container`, `delete_*`.
- Files: `app/workers/jobs.py`, `app/workers/tasks/deployment.py`, `app/workers/tasks/project.py`, `app/workers/tasks/team.py`, `app/workers/tasks/user.py`.

#### Monitor

- Polls running deployments every ~2s, probes the configured app port (`config.port`, default 8000) over the workspace or `devpush_runner` network.
- On success enqueues `finalize_deployment`; on failure enqueues `fail_deployment`; cancellations enqueue `delete_container` to clean up runners after a grace.
- File: `app/workers/monitor.py`.

### Traefik

- Reverse proxy with Docker and file providers; TLS via ACME.
- Routes: app (`APP_HOSTNAME`) and deployments (by Docker labels and dynamic file for aliases/domains).
- Catch-all router: `deployment-not-found` redirects unknown deployment subdomains to a "deployment not found" page.
- Certificate challenge provider selection: Determines which `ssl-*.yml` compose file is loaded; configured via `CERT_CHALLENGE_PROVIDER` in `.env`.

### Docker Socket Proxy

- `tecnativa/docker-socket-proxy` exposing a limited Docker API used by workers and Traefik.

### PostgreSQL

- Primary datastore (users, teams, projects, deployments, aliases, domains, GitHub installations).

### Redis

- ARQ job queue and Redis Streams for real‑time updates to the UI.
- Rate limiting: sliding window counters per IP address.

### Storage

- Per-team provisionable storage: databases (SQLite, PostgreSQL, MongoDB), volumes (persistent file storage), and KV stores (Redis).
- Docker-based databases (PostgreSQL, MongoDB) run in dedicated containers with per-storage networks and persistent data volumes.
- Connection info (host, port, credentials) stored in `storage.config` and injected into deployment env vars.
- SQLite databases are file-based under `DATA_DIR/storage/<team>/database/<name>/`.

### Loki

- Centralized logs for deployments (build/runtime). Queried by the app for streaming.

## Deployment Flow

1) Trigger
  - Webhook: GitHub -> `/api/github/webhook` (verify, resolve project) -> create DB record -> enqueue `start_deployment`.
  - Manual: user selects commit/env -> create DB record -> enqueue `start_deployment`.

2) `start_deployment`
  - Create runner container (language image, env vars, resource limits, Traefik labels; Alloy tails container logs). App port is configurable via `config.port` (default 8000) and exposed to the app as `PORT`.
  - Mount per-project dependency cache volume (npm, pip, bun, go mod, composer, cargo).
  - Inside container: clone repo at commit, run optional build/pre‑deploy commands, then start app.
  - Advanced options: override_image (skip runner, use external image), dockerfile_path (build from Dockerfile), entrypoint (override start command).
  - Mark deployment `in_progress`, set `container_id=…`, emit Redis Stream update.

3) Monitor
  - Probe container IP on `devpush_runner:8000/`.
  - On ready -> enqueue `finalize_deployment`. On exit/error -> enqueue `fail_deployment`.

4) Finalize:
  a) finalize_deployment (success)
    - Mark `status=completed`, `conclusion=succeeded`.
    - Create/update aliases: branch, environment, environment_id.
    - Regenerate Traefik dynamic config for aliases and custom domains.
    - Enqueue `cleanup_inactive_containers` and emit Redis Stream updates.

  b) fail_deployment (error)
    - Stop/remove container if present; mark `conclusion=failed` and emit updates.

## Data Model (Simplified)

```mermaid
erDiagram
  USER ||--o{ USER_IDENTITY : has
  USER ||--o{ TEAM_MEMBER : belongs
  TEAM ||--o{ TEAM_MEMBER : has
  TEAM ||--o{ PROJECT : owns
  PROJECT ||--o{ DEPLOYMENT : has
  DEPLOYMENT ||--o{ ALIAS : exposes
  PROJECT ||--o{ DOMAIN : maps
  GITHUB_INSTALLATION ||--o{ PROJECT : authorizes
  GITEA_CONNECTION ||--o{ PROJECT : authorizes
  GITLAB_CONNECTION ||--o{ PROJECT : authorizes
  TEAM ||--|| CLOUDFLARE_CONNECTION : has
  TEAM ||--o{ STORAGE : owns
  STORAGE ||--o{ STORAGE_PROJECT : links
  PROJECT ||--o{ STORAGE_PROJECT : uses
```

Notes:

- Project env vars and OAuth tokens are encrypted at rest (Fernet).
- Deployment captures a snapshot of project config/env at creation time.
- Aliases track current and previous deployment to support instant rollback.

## Networking

- `devpush_default`: public (Traefik, app, Loki).
- `devpush_internal`: internal (DB, Redis, Docker proxy, Traefik file provider).
- `devpush_edge_<deployment-id>`: per-deployment edge network for Traefik routing and probes. Created on deployment start, cleaned up on container removal.
- `devpush_workspace_<team-id>`: per-team workspace network for east/west traffic between a team's deployments. Monitor attaches on demand to probe.
- `devpush_runner`: legacy runner network. Fallback for deployments created before edge/workspace networks.

## Observability

- Logs: runner containers -> Loki; app queries `Loki /loki/api/v1/query_range` and streams via SSE.
- Status: Redis Streams power SSE for project and deployment updates.
- Reconciliation: an ARQ cron job (`reconcile_deployments_tick`) inspects Docker containers and updates `observed_*` fields on deployments. The `computed_status` property derives a user-facing status from observed and expected state. Changes emit `deployment_observed_update` events on Redis Streams.
- Health: app `/health`; ARQ `--check`; Docker Compose healthchecks for services.

## Security

- Sessions: signed cookies with CSRF protection (no Redis session storage).
- Secrets: Fernet encryption for env vars and tokens.
- Docker: access via socket proxy with limited capabilities; runner containers run as non‑root with resource limits.
- Network isolation: each deployment gets its own edge network (`devpush_edge_<id>`); same-team deployments share a workspace network (`devpush_workspace_<team-id>`). Lateral movement between deployments is prevented. Traefik attaches to edge networks via a reconciliation job that survives container restarts.
- Rate limiting: Redis-based sliding window rate limiter middleware (configurable via RATE_LIMIT_* env vars). Exempts health checks and static assets.
- TLS: ACME via Traefik; DISABLE_TLS option for reverse proxy setups (Cloudflare Zero Trust, external LB).
- SSO/OIDC: generic OIDC provider support for enterprise identity providers.
- Cloudflare DNS + Tunnel: team-level Cloudflare connection via OAuth (click button) or API token (fallback). Cloudflare Tunnel (cloudflared) creates outbound connections to Cloudflare's network — no public IP or port-forwarding needed. Custom domains get CNAME records pointing to `<tunnel-id>.cfargotunnel.com`. Tunnel ingress routes all hostnames to Traefik, which handles internal routing to deployment containers. Multiple domains and subdomains supported. OAuth tokens are encrypted at rest and auto-refreshed.

## Scaling

- App and workers can scale horizontally behind Traefik.
- DB and Redis can be sized independently; cleanup tasks keep unused containers down.

## Implementation Notes

- Traefik dynamic config for aliases/domains is written to `TRAEFIK_DIR` per project (`DeploymentService.update_traefik_config`).
- Runner images are language‑specific (e.g., Python, Node). Selection and commands come from project config.
- SSE endpoints: `app/routers/event.py` for project updates and deployment logs.
