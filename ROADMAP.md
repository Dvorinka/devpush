## Now

- [x] **Database**: Allow users to create SQLite databases and make them available to projects/environments.
- [x] **Storage**: Persistent storage (volumes) per project/environment. Support 3rd party storage (S3, R2, Cloudinary).
- [ ] **Monitoring**: Add Prometheus to track I/O, network, memory, CPU, etc. Add dashboard.
- [x] **Reconciliation UI**: Surface `computed_status` (from PR #57 observed-state tracking) in the deployment UI. Manual reconcile button in deployment header.

## Next

- [x] **Cancel and skip**: Allow users to cancel ongoing deployments, skip deployments on rapid commits.
- [x] **Dependency caching**: Add caching for dependencies (volumes for .npm, .cache/pip, bun, go mod, composer, cargo) per project.
- [x] **Better error logging**: Structured 5xx error logging middleware, deployment error context with exc_info, worker crash logging.
- [ ] **Remote nodes**: Ability to add multiple remote nodes to deploy apps.
- [ ] **Deployment settings**: Provide more granular rules for deployments (triggers, # concurrent events, commit author, etc).
- [x] **Rate limiting**: Redis-based sliding window rate limiter middleware. Configurable via RATE_LIMIT_ENABLED, RATE_LIMIT_REQUESTS, RATE_LIMIT_WINDOW_SECONDS.
- [ ] **Migrate away from ARQ**: ARQ is deprecated, move over to https://github.com/taskiq-python/taskiq or similar.
- [x] **Deployment webhooks**: Fire webhooks on deployment state changes (started, success, failure, canceled, skipped). (Issue #34, PR #35.)
- [x] **Advanced deployments**: Override image (pre-built external image), build from Dockerfile, override entrypoint command. (Issue #67.)
- [x] **NestJS preset**: NestJS preset in registry catalog with nest-cli.json detection, start:prod and migration:run extraction. (Issue #59.)
- [x] **Disable TLS option**: DISABLE_TLS setting for running behind TLS-terminating proxies. (Issue #55.)
- [x] **IaC-friendly env vars**: --merge-env flag for install.sh that merges missing secrets into existing .env. (Issue #56.)
- [x] **AI chat help widget**: Configurable AI chat widget for in-app documentation assistance. (Issue #68.)
- [x] **Cloudflare DNS + Tunnel integration**: Team-level Cloudflare connection via OAuth (click button) or API token (fallback). Cloudflare Tunnel (cloudflared) routes traffic to the server via outbound connections — no public IP or port-forwarding needed. Custom domains get CNAME records pointing to the tunnel endpoint. Multiple domains and subdomains supported. Works with or without a dedicated IP.

## Later

- [ ] **API & CLI**: REST API for projects + deployments. Leverage it to create a CLI.
- [ ] **AI & MCP**: integrating an agent to actively audit and fix code/infra.
- [x] **GitLab support**: Self-hosted GitLab via PAT, GitlabConnection model, GitlabService API v4 client. (Issue #29.)
- [x] **Gitea/Forgejo support**: Per-user connections with PAT, webhook endpoint, provider-agnostic deploy pipeline. (PR #62.)
- [ ] **BitBucket support**:
- [ ] **Enterprise/self-hosted git provider support**: for example GitHub Enterprise.
- [x] **SSO/OIDC**: Generic OIDC provider support via OIDC_CLIENT_ID/SECRET/DISCOVERY_URL. Works with Keycloak, Auth0, Okta, Dex. (Issue #50.)
- [x] **Additional databases**: PostgreSQL, MongoDB, and Redis as Docker-based provisionable databases. SQLite remains default. (Issue #46.)
- [ ] **Project webhook**
- [ ] **Cron**
- [ ] **Queue + Worker**
- [x] **Java support**: Java 21 runner + Spring Boot preset in registry catalog. Maven/Gradle detection, package-based build.
- [ ] **Granular permissions**
- [x] **Export**: Project export/import as JSON (config, env vars, redirect rules). Import via file upload.
- [x] **Deploy on /dev/push**: `/deploy` route with repo_url param, button generator in project settings with markdown snippet.
- [x] **Notifications**: In-app notification model for deployment success/failure events. Bell icon dropdown with unread badge.
- [x] **Audit logs**: AuditLog model with user/team/project context. Login, logout, and deployment events logged. Admin viewer in settings.
- [x] **Redirects**: RedirectRule model with path-level redirect rules. Traefik redirectRegex middleware integration. Settings UI with add/delete.
- [x] **devpush.json**: Repo-root config file override for build_command, pre_deploy_command, start_command. jq-based runtime detection.
- [x] **Logs improvements**: Copy logs button, enhanced log level parsing (err, fail, panic, trace, verbose), severity field.
- [x] **Codespaces/devcontainer**: One-click cloud development setup with relative URLs and dynamic base URL resolution. (PR #58.)
- [x] **Multiple themes**: Additional UI themes (supabase, t3chat, etc.). (PR #40.)
