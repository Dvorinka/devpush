## Now

- [ ] **Database**: Allow users to create SQLite databases and make them available to projects/environments.
- [ ] **Storage**: Persistent storage (volumes) per project/environment. Support 3rd party storage (S3, R2, Cloudinary).
- [ ] **Monitoring**: Add Prometheus to track I/O, network, memory, CPU, etc. Add dashboard.
- [ ] **Reconciliation UI**: Surface `computed_status` (from PR #57 observed-state tracking) in the deployment UI. Add SSE handler for `deployment_observed_update` events. Add manual action endpoints (restart/stop/cleanup).

## Next

- [ ] **Cancel and skip**: Allow users to cancel ongoing deployments, skip deployments on rapid commits.
- [ ] **Dependency caching**: Add caching for dependencies (i.e. volumes for .venv, node_modules, etc) per project.
- [ ] **Better error logging**: improve error logging for deployments (e.g., when errors aren't captured by Loki, like a worker-jobs crash).
- [ ] **Remote nodes**: Ability to add multiple remote nodes to deploy apps.
- [ ] **Deployment settings**: Provide more granular rules for deployments (triggers, # concurrent events, commit author, etc).
- [ ] **Rate limiting**: Add Traefik protections for auth + sensitive endpoints (env-flagged).
- [ ] **Migrate away from ARQ**: ARQ is deprecated, move over to https://github.com/taskiq-python/taskiq or similar.
- [ ] **Deployment webhooks**: Fire webhooks on deployment state changes (started, success, failure) so users can send notifications to Discord, Slack, or custom endpoints. Include payload: status, project, branch, commit, timestamp, logs URL. (Issue #34, overlaps PR #35.)
- [ ] **Advanced deployments**: Override image (pre-built external image), build from Dockerfile, override entrypoint command. (Issue #67.)
- [ ] **NestJS preset**: Add NestJS runner/preset to the registry catalog with framework detection, build commands, and env var templates. (Issue #59.)
- [ ] **Disable TLS option**: Allow running behind a TLS-terminating proxy (e.g., Cloudflare Zero Trust Tunnel) without local TLS or HTTPS redirects. (Issue #55.)
- [ ] **IaC-friendly env vars**: Let install.sh accept a pre-existing `.env` instead of overwriting it, or support merging user-provided values. (Issue #56.)

## Later

- [ ] **API & CLI**: REST API for projects + deployments. Leverage it to create a CLI.
- [ ] **AI & MCP**: integrating an agent to actively audit and fix code/infra.
- [ ] **GitLab & BitBucket support**:
- [ ] **Gitea/Forgejo support**: Per-user connections with PAT, webhook endpoint, provider-agnostic deploy pipeline. (PR #62, issue #29.)
- [ ] **Enterprise/self-hosted git provider support**: for example GitHub Enterprise.
- [ ] **SSO/OIDC**: Plug in external identity providers (Keycloak, Google, etc.) via OIDC. (Issue #50.)
- [ ] **Additional databases**: Support PostgreSQL, MongoDB, Redis, etc. as provisionable databases per project. (Issue #46.)
- [ ] **Project webhook**
- [ ] **Cron**
- [ ] **Queue + Worker**
- [ ] **Java support**
- [ ] **Granular permissions**
- [ ] **Export**: Project export/import.
- [ ] **Deploy on /dev/push**: Button/link to deploy on /dev/push (w/ configurable values).
- [ ] **Notifications**: Send notifications on events (e.g., error/success)
- [ ] **Audit logs**: Implement basic audit logs (especially logins and deployments).
- [ ] **Redirects**: Redirect rules (incl. bulk import).
- [ ] **devpush.json**: Configuration file to override project settings.
- [ ] **Logs improvements**: Copy button, better out of logs errors handling, improve log type parsing (e.g. error/warning/success).
- [ ] **Codespaces/devcontainer**: One-click cloud development setup with relative URLs and dynamic base URL resolution. (PR #58.)
- [ ] **Multiple themes**: Additional UI themes (supabase, t3chat, etc.). (PR #40.)
