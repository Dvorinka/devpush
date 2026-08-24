# /dev/push

An open-source and self-hostable alternative to Vercel, Render, Netlify and the likes. It allows you to build and deploy any app (Python, Node.js, PHP, ...) with zero-downtime updates, real-time logs, team management, customizable environments and domains, etc.

> **This is a fork of [hunvreus/devpush](https://github.com/hunvreus/devpush)** that integrates community pull requests and bug fixes ahead of upstream. It tracks upstream `main` and adds the following improvements:
>
> - **Network isolation** (from PR [#51](https://github.com/hunvreus/devpush/pull/51)): per-deployment edge networks and per-team workspace networks, replacing the shared `devpush_runner` network. Deployments are only reachable via their own edge network (for Traefik) and a workspace-scoped private network (for same-team traffic). Legacy fallback remains for deployments created before this change.
> - **Deployment reconciliation and restart policies** (from PR [#57](https://github.com/hunvreus/devpush/pull/57)): observed-state tracking on deployments, a reconciliation loop (ARQ cron + CLI + API endpoint), and configurable Docker restart policies for deployment containers.
> - **Bug fix: team dashboard 500 error** (from issue [#66](https://github.com/hunvreus/devpush/issues/66)): `team_index` crashed with `MissingGreenlet` because `Deployment.project` was lazy-loaded during synchronous template rendering. Fixed by eager-loading the relationship.
> - **Bug fix: storage reset failure leaves status active** (from issue [#69](https://github.com/hunvreus/devpush/issues/69)): a failed storage reset incorrectly set the status back to `active`, making a failed reset look successful. Fixed by setting status to `error` (new enum value, backed by a migration).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://devpu.sh/media/screenshot-dark.png">
  <source media="(prefers-color-scheme: light)" srcset="https://devpu.sh/media/screenshot-light.png">
  <img alt="A screenshot of a deployment in /dev/push." src="https://devpu.sh/media/screenshot-dark.png">
</picture>

## Key features

- **Git-based deployments**: Push to deploy from GitHub or Gitea with zero-downtime rollouts and instant rollback.
- **Multi-language support**: Python, Node.js, PHP... basically anything that can run on Docker.
- **Environment management**: Multiple environments with branch mapping and encrypted environment variables.
- **Real-time monitoring**: Live and searchable build and runtime logs.
- **Team collaboration**: Role-based access control with team invitations and permissions.
- **Custom domains**: Support for custom domain and automatic Let's Encrypt SSL certificates.
- **Network isolation**: Per-deployment edge networks and per-team workspace networks prevent lateral movement between deployments.
- **Deployment reconciliation**: Observed-state tracking and a reconciliation loop keep deployment status accurate even when containers crash or are removed externally. Configurable Docker restart policies auto-recover failed containers.
- **Self-hosted and open source**: Run on your own servers, MIT licensed.

## Documentation

See [devpu.sh/docs](https://devpu.sh/docs) for installation, configuration, and usage. For technical details, see [ARCHITECTURE.md](ARCHITECTURE.md).

## Prerequisites

- **Server**: Ubuntu 20.04+ or Debian 11+ with SSH access and sudo privileges. A [Hetzner CPX31](https://devpu.sh/docs/guides/create-hetzner-server) works well.
- **DNS**: We recommend [Cloudflare](https://cloudflare.com).
- **GitHub account**: You'll create a GitHub App for login and repository access. Gitea instances can also be connected via Personal Access Tokens.
- **Email provider**: A [Resend](https://resend.com) account or SMTP credentials for login emails and invitations.

## Quickstart

> Supported on Ubuntu/Debian. Other distros may work but aren't officially supported (yet).

1. **Install** on a fresh server:

```bash
curl -fsSL https://install.devpu.sh | sudo bash
```

2. **Create a GitHub App** at [devpu.sh/docs/guides/create-github-app](https://devpu.sh/docs/guides/create-github-app)

3. **Configure** by editing `/var/lib/devpush/.env` with: `APP_HOSTNAME`, `DEPLOY_DOMAIN`, `LE_EMAIL`, `EMAIL_SENDER_ADDRESS`, `RESEND_API_KEY` (or SMTP settings), and your GitHub App credentials.

4. **Set DNS**:
   - `A` `example.com` -> server IP (app hostname)
   - `A` `*.example.com` -> server IP (deployments)

5. **Start** the service:

```bash
sudo systemctl start devpush.service
```

For more information, including manual installation or updates, refer to [the documentation](https://devpu.sh/docs/installation).

## Development

### Dev Container & Codespaces

The easiest way to get started is using [GitHub Codespaces](https://github.com/features/codespaces).

[![Open in GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/hunvreus/devpush)

The [.devcontainer.json](.devcontainer.json) in GitHub Codespaces setup provides a pre-configured environment with:
- **Debian GNU/Linux 13 (trixie)** with pre-installed tools and a full bash shell.
- **Python 3.13** pre-installed development environment.
- **Docker & Docker Compose v2+** support (via Docker-outside-Docker).
- **GitHub CLI** and **Git LFS** integrated with the devpush repository cloned and ready to use.
- **VS Code Extensions** for ShellCheck, YAML support, Spell Checker, and Docker tools.
- **Development Mode**: devpush automatically runs in development mode with hot-reload.
- **devpush Setup**: A `data/.env` file ready to be edited (add your GitHub App credentials here).

**Codespaces** can run entirely in your browser (simplest, zero-footprint) or connected to VS Code on your desktop for a native IDE experience. Both approaches use the same pre-configured environment.

### Manual Setup

**Prerequisites**: Docker and Docker Compose v2+. On macOS, [Colima](https://github.com/abiosoft/colima) works well as an alternative to Docker Desktop.

```bash
git clone https://github.com/Dvorinka/devpush.git
cd devpush
mkdir -p data
cp .env.dev.example data/.env
# Edit data/.env with your GitHub App credentials
```

### Running Locally

Start the stack:

```bash
./scripts/start.sh
```

The stack auto-detects development mode on macOS or Codespaces and enables hot reloading. Data is stored in `./data/`.

### Debugging

To enable interactive debugging with VS Code:

1.  Launch the stack:
    ```bash
    ./scripts/start.sh
    ```
    The app service will start with `debugpy` listening on port 5678.
2.  In VS Code, go to the **Run and Debug** view.
3.  Select **Python: Remote Attach** from the dropdown configuration list.
4.  Press **F5** or click the play button to attach the debugger.

You can now set breakpoints in the `/app` directory and inspect variables, call stacks, etc.

## Registry catalog

Default runner/preset definitions ship in `registry/` and are copied to `DATA_DIR/registry/` during install/update.
See `registry/README.md` for the catalog format and override rules.

**Key scripts**:

- `./scripts/start.sh` / `stop.sh` / `restart.sh` — manage the full stack or selected components (`--components <csv>`)
- `./scripts/compose.sh logs -f app` — view logs
- `./scripts/db-generate.sh` — create database migration
- `./scripts/clean.sh` — remove all Docker resources and data
- `./scripts/update.sh` — update by ref (defaults to `app` only; use `--all` / `--components` / `--full` to expand scope)
- `./scripts/reconcile.sh` — run a one-off deployment reconciliation (observed state)
- `./scripts/network-reconcile.sh` — enqueue an edge network reconciliation job

See [ARCHITECTURE.md](ARCHITECTURE.md) for codebase structure.

## Scripts

| Script                     | What it does                                                                                                                                                                      |
| -------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `scripts/backup.sh`        | Create backup of data directory, database, and code metadata (`--output <file>`, `--verbose`)                                                                                     |
| `scripts/clean.sh`         | Stop stack and remove all Docker resources and data (`--keep-docker`, `--keep-data`, `--yes`)                                                                                     |
| `scripts/compose.sh`       | Docker compose wrapper with correct files/env (`--`)                                                                                                                              |
| `scripts/db-generate.sh`   | Generate Alembic migration (prompts for message)                                                                                                                                  |
| `scripts/db-migrate.sh`    | Apply Alembic migrations (`--timeout <sec>`)                                                                                                                                      |
| `scripts/install.sh`       | Server setup: Docker, user, clone repo, .env, systemd (`--repo <url>`, `--ref <ref>`, `--yes`, `--no-telemetry`, `--verbose`)                                                     |
| `scripts/network-reconcile.sh` | Enqueue an edge network reconciliation job for Traefik (`--deployment-id <id>`)                                                                                              |
| `scripts/reconcile.sh`     | Run a one-off deployment reconciliation for observed state (`--deployment <id>`, `--full`)                                                                                        |
| `scripts/restart.sh`       | Restart services (`--components <csv>`, `--no-migrate`)                                                                                                                            |
| `scripts/restore.sh`       | Restore from backup archive (`--archive <file>`, `--no-db`, `--no-data`, `--no-code`, `--no-restart`, `--no-backup`, `--remove-runners`, `--timeout <sec>`, `--yes`, `--verbose`) |
| `scripts/start.sh`         | Start stack (`--components <csv>`, `--no-migrate`, `--timeout <sec>`, `--verbose`)                                                                                                 |
| `scripts/status.sh`        | Show stack status                                                                                                                                                                 |
| `scripts/stop.sh`          | Stop services (`--components <csv>`, `--hard`)                                                                                                                                     |
| `scripts/uninstall.sh`     | Uninstall from server (`--yes`, `--skip-backup`, `--no-telemetry`, `--verbose`)                                                                                                   |
| `scripts/update.sh`        | Update by tag (default updates `app` only; use `--all`, `--full`, or `--components <csv>` to expand scope) (`--ref <tag>`, `--all`, `--full`, `--components <csv>`, `--no-migrate`, `--no-telemetry`, `--yes`, `--verbose`) |

## Environment variables

| Variable                            | Description                                                                                                                              |
| ----------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------- |
| `SECRET_KEY`                        | App secret for sessions/CSRF. Auto-generated by install.sh.                                                                              |
| `ENCRYPTION_KEY`                    | Fernet key for encrypting secrets. Auto-generated by install.sh.                                                                         |
| `POSTGRES_PASSWORD`                 | PostgreSQL password. Auto-generated by install.sh.                                                                                       |
| `SERVICE_UID`                       | Container user UID. Auto-set to match host user.                                                                                         |
| `SERVICE_GID`                       | Container user GID. Auto-set to match host user.                                                                                         |
| `SERVER_IP`                         | Public IP of the server. Auto-detected by install.sh.                                                                                    |
| `CERT_CHALLENGE_PROVIDER`           | ACME challenge provider: `default` (HTTP-01) or `cloudflare`, `route53`, `gcloud`, `digitalocean`, `azure` (DNS-01). Default: `default`. |
| `GITHUB_APP_ID`                     | GitHub App ID.                                                                                                                           |
| `GITHUB_APP_NAME`                   | GitHub App name.                                                                                                                         |
| `GITHUB_APP_PRIVATE_KEY`            | GitHub App private key (PEM format, use `\n` for newlines).                                                                              |
| `GITHUB_APP_WEBHOOK_SECRET`         | GitHub webhook secret.                                                                                                                   |
| `GITHUB_APP_CLIENT_ID`              | GitHub OAuth client ID.                                                                                                                  |
| `GITHUB_APP_CLIENT_SECRET`          | GitHub OAuth client secret.                                                                                                              |
| `GITEA_WEBHOOK_SECRET`              | Shared secret for verifying Gitea webhook payloads (optional, required if using Gitea).                                                  |
| `APP_HOSTNAME`                      | Domain for the app (e.g., `example.com`).                                                                                                |
| `DEPLOY_DOMAIN`                     | Domain for deployments (wildcard root). No default - set explicitly (e.g., `deploy.example.com`).                                       |
| `LE_EMAIL`                          | Email for Let's Encrypt notifications.                                                                                                   |
| `EMAIL_SENDER_ADDRESS`              | Email sender for invites/login.                                                                                                          |
| `RESEND_API_KEY`                    | API key for [Resend](https://resend.com). Optional if SMTP is configured.                                                               |
| `SMTP_HOST`                         | SMTP host. When set with username/password, SMTP is used instead of Resend.                                                             |
| `SMTP_PORT`                         | SMTP port. Default: `587`.                                                                                                              |
| `SMTP_USERNAME`                     | SMTP username. Required when using SMTP.                                                                                                |
| `SMTP_PASSWORD`                     | SMTP password. Required when using SMTP.                                                                                                |
| `GOOGLE_CLIENT_ID`                  | Google OAuth client ID (optional).                                                                                                       |
| `GOOGLE_CLIENT_SECRET`              | Google OAuth client secret (optional).                                                                                                   |
| `APP_NAME`                          | Display name. Default: `/dev/push`.                                                                                                      |
| `APP_DESCRIPTION`                   | App description.                                                                                                                         |
| `EMAIL_SENDER_NAME`                 | Sender display name. Default: `/dev/push`.                                                                                               |
| `POSTGRES_DB`                       | Database name. Default: `devpush`.                                                                                                       |
| `POSTGRES_USER`                     | Database user. Default: `devpush-app`.                                                                                                   |
| `REDIS_URL`                         | Redis URL. Default: `redis://redis:6379`.                                                                                                |
| `DOCKER_HOST`                       | Docker API. Default: `tcp://docker-proxy:2375`.                                                                                          |
| `DATA_DIR`                          | Data directory. Default: `/var/lib/devpush`.                                                                                             |
| `APP_DIR`                           | Code directory. Default: `/opt/devpush`.                                                                                                 |
| `DEFAULT_CPUS`                      | Default CPU limit per deployment. No limit if not provided.                                                                              |
| `MAX_CPUS`                          | Maximum allowed CPU override per project. Used only when `DEFAULT_CPUS` is set. Required to let user customize CPU.                      |
| `DEFAULT_MEMORY_MB`                 | Default memory limit (MB) per deployment. No limit if not provided.                                                                      |
| `MAX_MEMORY_MB`                     | Maximum allowed memory override per project. Used only when `DEFAULT_MEMORY_MB` is set. Required to let user customize memory.           |
| `JOB_TIMEOUT_SECONDS`               | Job timeout (seconds). Default: `320`.                                                                                                   |
| `JOB_MAX_TRIES`                     | Max retries per background job. Default: `3`.                                                                                            |
| `RECONCILE_INTERVAL_SECONDS`        | Reconcile interval (seconds) for observed deployment state. Default: `60`.                                                               |
| `DEPLOYMENT_TIMEOUT_SECONDS`        | Deployment timeout (seconds). Default: `300`.                                                                                            |
| `DEPLOYMENT_RESTART_POLICY`         | Docker restart policy for deployment containers. Default: `on-failure`.                                                                   |
| `DEPLOYMENT_RESTART_MAX_RETRIES`    | Max retries when restart policy is `on-failure`. Default: `5`.                                                                            |
| `CONTAINER_DELETE_GRACE_SECONDS`    | Wait before deleting containers after stop/failure to let logs ship. Default: `3`.                                                       |
| `LOG_STREAM_GRACE_SECONDS`          | Grace window for deployment log streaming (when to connect/close SSE around terminal states). Default: `5`.                              |
| `LOG_LEVEL`                         | Logging level. Default: `WARNING`.                                                                                                       |
| `MAGIC_LINK_TTL_SECONDS`            | Magic link validity (seconds). Default: `900`.                                                                                           |
| `AUTH_TOKEN_TTL_DAYS`               | Auth cookie/JWT lifetime (days). Default: `30`.                                                                                          |
| `AUTH_TOKEN_REFRESH_THRESHOLD_DAYS` | Refresh auth token when expiring within N days. Default: `1`.                                                                            |
| `AUTH_TOKEN_ISSUER`                 | JWT issuer for auth_token. Default: `devpush-app`.                                                                                       |
| `AUTH_TOKEN_AUDIENCE`               | JWT audience for auth_token. Default: `devpush-web`.                                                                                     |

## Fork changes

This fork (`Dvorinka/devpush`) tracks upstream `main` and adds the following:

### Merged community pull requests

| PR | Title | Status |
| -- | ----- | ------ |
| [#51](https://github.com/hunvreus/devpush/pull/51) | Network isolation for deployments (edge + workspace networks) | Merged |
| [#57](https://github.com/hunvreus/devpush/pull/57) | Deployment reconciliation, observed status tracking, and restart policy controls | Merged |

### Bug fixes

| Issue | Description | Fix |
| ----- | ----------- | --- |
| [#66](https://github.com/hunvreus/devpush/issues/66) | `team_index` returns 500 (`MissingGreenlet`) due to lazy-loaded `Deployment.project` in sync template rendering | Eager-load `Deployment.project` via `selectinload` in the deployments query |
| [#69](https://github.com/hunvreus/devpush/issues/69) | Storage reset failure leaves status `active`, making a failed reset look successful | Set status to `error` on failure (new enum value, migration `edfa1de408be`) |

### Not merged (evaluated, deferred)

| PR | Reason |
| -- | ------ |
| [#62](https://github.com/hunvreus/devpush/pull/62) (Gitea integration) | Large feature, 35 files. Valuable but better tracked as a separate branch. |
| [#58](https://github.com/hunvreus/devpush/pull/58) (Codespaces/devcontainer) | Conflicts with current `main`. DX improvement, lower priority. |
| [#40](https://github.com/hunvreus/devpush/pull/40) (Multiple themes) | Conflicts, 6700 deletions. Cosmetic. |
| [#35](https://github.com/hunvreus/devpush/pull/35) (Team webhooks + deploy tokens) | Conflicts. Overlaps with issue #34. |

### Open issues evaluated

| Issue | Assessment |
| ----- | ---------- |
| [#67](https://github.com/hunvreus/devpush/issues/67) (Advanced deployments) | Feature request. Large scope. Tracked in roadmap. |
| [#59](https://github.com/hunvreus/devpush/issues/59) (NestJS support) | Registry preset addition. Low effort, tracked in roadmap. |
| [#56](https://github.com/hunvreus/devpush/issues/56) (IaC env var management) | Install script improvement. Tracked in roadmap. |
| [#55](https://github.com/hunvreus/devpush/issues/55) (Disable TLS/HTTPS redirects) | Feature request. Tracked in roadmap. |
| [#50](https://github.com/hunvreus/devpush/issues/50) (SSO/OIDC) | Feature request. Large scope. Tracked in roadmap. |
| [#46](https://github.com/hunvreus/devpush/issues/46) (Additional databases) | Feature request. Overlaps with roadmap "Database" item. |
| [#34](https://github.com/hunvreus/devpush/issues/34) (Webhook support for deployment events) | Overlaps with PR #35. Tracked in roadmap. |
| [#29](https://github.com/hunvreus/devpush/issues/29) (Self-hosted GitLab) | Overlaps with PR #62 (Gitea). Tracked in roadmap. |
| [#68](https://github.com/hunvreus/devpush/issues/68) (Chat with AI on docs) | Low priority. |

## Syncing with upstream

This fork tracks upstream `main`. To sync:

```bash
git remote add upstream https://github.com/hunvreus/devpush.git
git fetch upstream main
git merge upstream/main
```

Resolve any conflicts in the migration chain (this fork adds `edfa1de408be` and `6b0c7d2a9e1f` after upstream's `4fe4c96ad3dd`).

## Support the project

- [Contribute code](/CONTRIBUTING.md)
- [Report issues](https://github.com/hunvreus/devpush/issues)
- [Sponsor the upstream maintainer](https://github.com/sponsors/hunvreus)
- [Star the project on GitHub](https://github.com/hunvreus/devpush)
- [Join the Discord chat](https://devpu.sh/chat)

## License

[MIT](/LICENSE.md)
