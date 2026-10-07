## Now

- [x] **Database**: Allow users to create SQLite databases and make them available to projects/environments.
- [x] **Storage**: Persistent storage (volumes) per project/environment. Support 3rd party storage (S3, R2, Cloudinary).
- [x] **Monitoring**: Prometheus metrics endpoint (/metrics) with HTTP request counters, duration histograms, deployment counters. Prometheus container in compose stack with 30-day retention.
- [x] **Reconciliation UI**: Surface `computed_status` (from PR #57 observed-state tracking) in the deployment UI. Manual reconcile button in deployment header.
- [x] **Configurable app port**: `config.port` (default 8000) drives the Traefik load-balancer port, monitor readiness probe, and `PORT` env var. Editable in project build settings and via presets.
- [x] **Next.js preset**: Detection via `next.config.*` or `"next"` in package.json; `next start` bound to the configured port.

## Next

- [x] **Cancel and skip**: Allow users to cancel ongoing deployments, skip deployments on rapid commits.
- [x] **Dependency caching**: Add caching for dependencies (volumes for .npm, .cache/pip, bun, go mod, composer, cargo) per project.
- [x] **Better error logging**: Structured 5xx error logging middleware, deployment error context with exc_info, worker crash logging.
- [x] **Remote nodes**: RemoteNode model with TLS support, per-project node assignment, admin management UI, health checks. Deployment worker resolves Docker URL from project's assigned node.
- [x] **Deployment settings**: Granular deployment rules — auto-deploy toggle, branch filters, ignored commit authors, max concurrent deployments, skip merge commits. Enforced in webhook handlers.
- [x] **Rate limiting**: Redis-based sliding window rate limiter middleware. Configurable via RATE_LIMIT_ENABLED, RATE_LIMIT_REQUESTS, RATE_LIMIT_WINDOW_SECONDS.
- [x] **Migrate away from ARQ**: Migrated to taskiq with ListQueueBroker + RedisAsyncResultBackend. Compatibility wrapper preserves enqueue_job API. All 86 call sites unchanged. Worker entrypoint changed to `taskiq worker workers.broker:broker`. Cron scheduling via asyncio scheduler tasks.
- [x] **Deployment webhooks**: Fire webhooks on deployment state changes (started, success, failure, canceled, skipped). (Issue #34, PR #35.)
- [x] **Advanced deployments**: Override image (pre-built external image), build from Dockerfile, override entrypoint command. (Issue #67.)
- [x] **NestJS preset**: NestJS preset in registry catalog with nest-cli.json detection, start:prod and migration:run extraction. (Issue #59.)
- [x] **Disable TLS option**: DISABLE_TLS setting for running behind TLS-terminating proxies. (Issue #55.)
- [x] **IaC-friendly env vars**: --merge-env flag for install.sh that merges missing secrets into existing .env. (Issue #56.)
- [x] **AI chat help widget**: Configurable AI chat widget for in-app documentation assistance. (Issue #68.)
- [x] **Cloudflare DNS + Tunnel integration**: Team-level Cloudflare connection via OAuth (click button) or API token (fallback). Cloudflare Tunnel (cloudflared) routes traffic to the server via outbound connections — no public IP or port-forwarding needed. Custom domains get CNAME records pointing to the tunnel endpoint. Multiple domains and subdomains supported. Works with or without a dedicated IP.

## Later

- [x] **API & CLI**: REST API with API key authentication (ak_ tokens). Endpoints: GET /api/v1/projects, GET /api/v1/projects/{id}/deployments, GET /api/v1/deployments/{id}. API key management in user settings.
- [x] **AI & MCP**: AIAuditService for deployment, project, and infrastructure auditing. MCP-style endpoint at /api/mcp with tools listing and invocation. Uses existing AI_CHAT config for LLM calls. Supports external agent integration via API key auth.
- [x] **GitLab support**: Self-hosted GitLab via PAT, GitlabConnection model, GitlabService API v4 client. (Issue #29.)
- [x] **Gitea/Forgejo support**: Per-user connections with PAT, webhook endpoint, provider-agnostic deploy pipeline. (PR #62.)
- [x] **BitBucket support**: BitbucketConnection model, BitbucketService API v2.0 client, webhook handler for repo:push events, repo selection UI.
- [x] **Enterprise/self-hosted git provider support**: GitHub Enterprise via GITHUB_ENTERPRISE_API_URL config. GitHubService uses configurable API base URL for all requests.
- [x] **SSO/OIDC**: Generic OIDC provider support via OIDC_CLIENT_ID/SECRET/DISCOVERY_URL. Works with Keycloak, Auth0, Okta, Dex. (Issue #50.)
- [x] **Additional databases**: PostgreSQL, MongoDB, and Redis as Docker-based provisionable databases. SQLite remains default. (Issue #46.)
- [x] **Project webhook**: ProjectWebhook model with per-project webhook endpoints, event subscriptions, HMAC signatures. Delivery integrated into deployment webhook service.
- [x] **Cron**: CronJob model with simple interval scheduling. Worker cron_tick runs every 5 minutes, checks due jobs, triggers deployments.
- [x] **Queue + Worker**: QueueWorker model for provisionable Redis databases and worker processes. Settings UI with add/delete. REDIS_URL injected as env var.
- [x] **Java support**: Java 21 runner + Spring Boot preset in registry catalog. Maven/Gradle detection, package-based build.
- [x] **Granular permissions**: ProjectPermission model with per-project role overrides and action-level permissions (deploy, view_logs, manage_settings, manage_env_vars, manage_domains, delete). Settings UI with add/delete.
- [x] **Export**: Project export/import as JSON (config, env vars, redirect rules). Import via file upload.
- [x] **Deploy on /dev/push**: `/deploy` route with repo_url param, button generator in project settings with markdown snippet.
- [x] **Notifications**: In-app notification model for deployment success/failure events. Bell icon dropdown with unread badge. Mark-all-as-read endpoint.
- [x] **Audit logs**: AuditLog model with user/team/project context. Login, logout, and deployment events logged. Admin viewer in settings.
- [x] **Redirects**: RedirectRule model with path-level redirect rules. Traefik redirectRegex middleware integration. Settings UI with add/delete.
- [x] **devpush.json**: Repo-root config file override for build_command, pre_deploy_command, start_command. jq-based runtime detection.
- [x] **Logs improvements**: Copy logs button, enhanced log level parsing (err, fail, panic, trace, verbose), severity field.
- [x] **Codespaces/devcontainer**: One-click cloud development setup with relative URLs and dynamic base URL resolution. (PR #58.)
- [x] **Multiple themes**: Additional UI themes (supabase, t3chat, etc.). (PR #40.)
