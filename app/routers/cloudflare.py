"""Cloudflare connection router — OAuth, API token, tunnel, and DNS management.

Endpoints:
- GET  /{team_slug}/oauth/start  — redirect to Cloudflare OAuth
- GET  /{team_slug}/oauth/callback — handle OAuth redirect
- POST /{team_slug}/connect-token — connect via API token (fallback)
- POST /{team_slug}/disconnect — disconnect and tear down tunnel
- GET  /{team_slug}/zones — list available zones
- POST /{team_slug}/domains/{domain_id}/assign-dns — create DNS + tunnel ingress
- POST /{team_slug}/domains/{domain_id}/remove-dns — remove DNS + tunnel ingress
"""

import logging
import secrets as _secrets
from datetime import timedelta

from fastapi import APIRouter, Request, Depends, HTTPException
from fastapi.responses import RedirectResponse
from sqlalchemy import select, delete
from sqlalchemy.ext.asyncio import AsyncSession

from config import get_settings, Settings
from db import get_db
from dependencies import (
    get_current_user,
    get_team_by_slug,
    flash,
    get_translation as _,
    get_access,
    TemplateResponse,
)
from models import User, Team, TeamMember, CloudflareConnection, Domain, Alias, Deployment
from services.cloudflare import CloudflareService, utc_now
from services.tunnel import TunnelService
from utils.urls import get_relative_url, get_absolute_url

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/cloudflare")


def _oauth_redirect_uri(request: Request, team_slug: str) -> str:
    """Build the OAuth callback URI."""
    return str(get_absolute_url(
        request,
        "cloudflare_oauth_callback",
        team_slug=team_slug,
    ))


# ── OAuth flow ────────────────────────────────────────────────────────

@router.get("/{team_slug}/oauth/start", name="cloudflare_oauth_start")
async def cloudflare_oauth_start(
    request: Request,
    team_and_membership: tuple[Team, TeamMember] = Depends(get_team_by_slug),
    current_user: User = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
):
    """Redirect user to Cloudflare OAuth authorization page."""
    team, membership = team_and_membership

    if not get_access(membership.role, "admin"):
        flash(request, _("Only team admins can connect Cloudflare."), "error")
        return RedirectResponse(
            url=str(get_relative_url(request, "team_settings", team_slug=team.slug)),
            status_code=303,
        )

    if not settings.cloudflare_oauth_client_id:
        flash(request, _("Cloudflare OAuth is not configured. Use an API token instead, or ask the admin to set up OAuth."), "error")
        return RedirectResponse(
            url=str(get_relative_url(request, "team_settings", team_slug=team.slug)),
            status_code=303,
        )

    state = _secrets.token_urlsafe(32)
    request.session["cloudflare_oauth_state"] = state
    request.session["cloudflare_oauth_team_slug"] = team.slug

    redirect_uri = _oauth_redirect_uri(request, team.slug)
    authorize_url = CloudflareService.get_oauth_authorize_url(
        client_id=settings.cloudflare_oauth_client_id,
        redirect_uri=redirect_uri,
        state=state,
    )

    return RedirectResponse(url=authorize_url, status_code=302)


@router.get("/{team_slug}/oauth/callback", name="cloudflare_oauth_callback")
async def cloudflare_oauth_callback(
    request: Request,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    team_and_membership: tuple[Team, TeamMember] = Depends(get_team_by_slug),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """Handle OAuth callback from Cloudflare."""
    team, membership = team_and_membership

    if error:
        flash(request, _("Cloudflare authorization was denied: %(error)s", error=error), "error")
        return RedirectResponse(
            url=str(get_relative_url(request, "team_settings", team_slug=team.slug)),
            status_code=303,
        )

    stored_state = request.session.pop("cloudflare_oauth_state", None)
    if not state or state != stored_state:
        flash(request, _("OAuth state mismatch. Please try again."), "error")
        return RedirectResponse(
            url=str(get_relative_url(request, "team_settings", team_slug=team.slug)),
            status_code=303,
        )

    if not code:
        flash(request, _("No authorization code received from Cloudflare."), "error")
        return RedirectResponse(
            url=str(get_relative_url(request, "team_settings", team_slug=team.slug)),
            status_code=303,
        )

    redirect_uri = _oauth_redirect_uri(request, team.slug)
    token_data = await CloudflareService.exchange_oauth_code(
        code=code,
        client_id=settings.cloudflare_oauth_client_id,
        client_secret=settings.cloudflare_oauth_client_secret,
        redirect_uri=redirect_uri,
    )

    if not token_data or "access_token" not in token_data:
        flash(request, _("Failed to exchange OAuth code for token."), "error")
        return RedirectResponse(
            url=str(get_relative_url(request, "team_settings", team_slug=team.slug)),
            status_code=303,
        )

    access_token = token_data["access_token"]
    cf = CloudflareService(access_token)
    account_info = await cf.verify_token()

    if not account_info:
        flash(request, _("Failed to verify Cloudflare account."), "error")
        return RedirectResponse(
            url=str(get_relative_url(request, "team_settings", team_slug=team.slug)),
            status_code=303,
        )

    # Create or update connection
    existing = await db.execute(
        select(CloudflareConnection).where(
            CloudflareConnection.team_id == team.id,
            CloudflareConnection.account_id == account_info["id"],
        )
    )
    conn = existing.scalar_one_or_none()

    if conn:
        conn.api_token = access_token
        conn.auth_method = "oauth"
        conn.account_name = account_info["name"]
    else:
        conn = CloudflareConnection(
            team_id=team.id,
            account_id=account_info["id"],
            account_name=account_info["name"],
            auth_method="oauth",
            created_by_user_id=current_user.id,
        )
        conn.api_token = access_token
        db.add(conn)

    if token_data.get("refresh_token"):
        conn.oauth_refresh_token = token_data["refresh_token"]
    conn.oauth_expires_at = utc_now() + timedelta(seconds=token_data.get("expires_in", 3600))

    await db.commit()

    # Create tunnel
    await _ensure_tunnel(conn, db, settings)

    flash(request, _("Cloudflare account connected via OAuth. Tunnel is active."), "success")
    return RedirectResponse(
        url=str(get_relative_url(request, "team_settings", team_slug=team.slug)),
        status_code=303,
    )


# ── API token fallback ────────────────────────────────────────────────

@router.post("/{team_slug}/connect-token", name="cloudflare_connect_token")
async def cloudflare_connect_token(
    request: Request,
    team_and_membership: tuple[Team, TeamMember] = Depends(get_team_by_slug),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """Connect a Cloudflare account via API token (fallback for OAuth)."""
    team, membership = team_and_membership

    if not get_access(membership.role, "admin"):
        flash(request, _("Only team admins can connect Cloudflare."), "error")
        return RedirectResponse(
            url=str(get_relative_url(request, "team_settings", team_slug=team.slug)),
            status_code=303,
        )

    form = await request.form()
    api_token = form.get("api_token", "").strip()

    if not api_token:
        flash(request, _("API token is required."), "error")
        return RedirectResponse(
            url=str(get_relative_url(request, "team_settings", team_slug=team.slug)),
            status_code=303,
        )

    cf = CloudflareService(api_token)
    account_info = await cf.verify_token()

    if not account_info:
        flash(request, _("Failed to verify Cloudflare API token. Ensure it has Zone:DNS:Edit, Zone:Zone:Read, Account:Tunnel:Edit, and Account:Account Settings:Read permissions."), "error")
        return RedirectResponse(
            url=str(get_relative_url(request, "team_settings", team_slug=team.slug)),
            status_code=303,
        )

    existing = await db.execute(
        select(CloudflareConnection).where(
            CloudflareConnection.team_id == team.id,
            CloudflareConnection.account_id == account_info["id"],
        )
    )
    conn = existing.scalar_one_or_none()

    if conn:
        conn.api_token = api_token
        conn.auth_method = "api_token"
        conn.account_name = account_info["name"]
    else:
        conn = CloudflareConnection(
            team_id=team.id,
            account_id=account_info["id"],
            account_name=account_info["name"],
            auth_method="api_token",
            created_by_user_id=current_user.id,
        )
        conn.api_token = api_token
        db.add(conn)

    await db.commit()

    # Create tunnel
    await _ensure_tunnel(conn, db, settings)

    flash(request, _("Cloudflare account connected via API token. Tunnel is active."), "success")
    return RedirectResponse(
        url=str(get_relative_url(request, "team_settings", team_slug=team.slug)),
        status_code=303,
    )


# ── Disconnect ────────────────────────────────────────────────────────

@router.post("/{team_slug}/disconnect", name="cloudflare_disconnect")
async def cloudflare_disconnect(
    request: Request,
    team_and_membership: tuple[Team, TeamMember] = Depends(get_team_by_slug),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """Disconnect Cloudflare, delete tunnel, stop cloudflared, clear DNS refs."""
    team, membership = team_and_membership

    if not get_access(membership.role, "admin"):
        flash(request, _("Only team admins can disconnect Cloudflare."), "error")
        return RedirectResponse(
            url=str(get_relative_url(request, "team_settings", team_slug=team.slug)),
            status_code=303,
        )

    result = await db.execute(
        select(CloudflareConnection).where(CloudflareConnection.team_id == team.id)
    )
    conn = result.scalar_one_or_none()

    if not conn:
        flash(request, _("No Cloudflare connection found."), "error")
        return RedirectResponse(
            url=str(get_relative_url(request, "team_settings", team_slug=team.slug)),
            status_code=303,
        )

    # Stop cloudflared container
    tunnel_svc = TunnelService(settings)
    await tunnel_svc.stop_tunnel_container(conn.team_id)

    # Delete tunnel via API
    if conn.tunnel_id:
        token = await CloudflareService.get_valid_token(conn, settings, db)
        if token:
            cf = CloudflareService(token)
            await cf.delete_tunnel(conn.account_id, conn.tunnel_id)

    # Clear domain references
    await db.execute(
        Domain.__table__.update()
        .where(Domain.cloudflare_record_id.isnot(None))
        .values(cloudflare_zone_id=None, cloudflare_record_id=None)
    )

    await db.execute(
        delete(CloudflareConnection).where(CloudflareConnection.id == conn.id)
    )
    await db.commit()

    flash(request, _("Cloudflare account disconnected. Tunnel deleted."), "success")
    return RedirectResponse(
        url=str(get_relative_url(request, "team_settings", team_slug=team.slug)),
        status_code=303,
    )


# ── Zones ─────────────────────────────────────────────────────────────

@router.get("/{team_slug}/zones", name="cloudflare_zones")
async def cloudflare_zones(
    request: Request,
    team_and_membership: tuple[Team, TeamMember] = Depends(get_team_by_slug),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """List available Cloudflare zones."""
    team, _ = team_and_membership

    result = await db.execute(
        select(CloudflareConnection).where(CloudflareConnection.team_id == team.id)
    )
    conn = result.scalar_one_or_none()

    if not conn:
        raise HTTPException(status_code=404, detail="Cloudflare not connected")

    token = await CloudflareService.get_valid_token(conn, settings, db)
    if not token:
        raise HTTPException(status_code=401, detail="Failed to get valid Cloudflare token")

    cf = CloudflareService(token)
    zones = await cf.list_zones()

    return {
        "zones": [
            {"id": z["id"], "name": z["name"], "status": z.get("status", "")}
            for z in zones
        ]
    }


# ── Domain DNS + Tunnel assignment ────────────────────────────────────

@router.post("/{team_slug}/domains/{domain_id}/assign-dns", name="cloudflare_assign_dns")
async def cloudflare_assign_dns(
    request: Request,
    domain_id: int,
    team_and_membership: tuple[Team, TeamMember] = Depends(get_team_by_slug),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """Create DNS record (CNAME to tunnel) and add tunnel ingress rule.

    When a tunnel exists, all domains get CNAME records pointing to
    <tunnel-id>.cfargotunnel.com. The tunnel routes all hostnames to
    Traefik, which handles internal routing to the deployment.
    """
    team, membership = team_and_membership

    cf_result = await db.execute(
        select(CloudflareConnection).where(CloudflareConnection.team_id == team.id)
    )
    cf_conn = cf_result.scalar_one_or_none()

    if not cf_conn:
        flash(request, _("Cloudflare is not connected for this team."), "error")
        return RedirectResponse(
            url=str(get_relative_url(request, "team_settings", team_slug=team.slug)),
            status_code=303,
        )

    domain_result = await db.execute(select(Domain).where(Domain.id == domain_id))
    domain = domain_result.scalar_one_or_none()

    if not domain:
        flash(request, _("Domain not found."), "error")
        return RedirectResponse(
            url=str(get_relative_url(request, "team_settings", team_slug=team.slug)),
            status_code=303,
        )

    # Get valid token (refresh OAuth if needed)
    token = await CloudflareService.get_valid_token(cf_conn, settings, db)
    if not token:
        flash(request, _("Failed to authenticate with Cloudflare."), "error")
        return RedirectResponse(
            url=str(get_relative_url(request, "team_settings", team_slug=team.slug)),
            status_code=303,
        )

    cf = CloudflareService(token)

    # Determine DNS target
    if cf_conn.has_tunnel:
        # Tunnel mode: CNAME to tunnel endpoint
        dns_target = f"{cf_conn.tunnel_id}.cfargotunnel.com"
    else:
        # Direct mode (no tunnel): CNAME to environment alias or A record to server IP
        is_apex = len(domain.hostname.split(".")) == 2
        if is_apex:
            dns_target = settings.server_ip
        else:
            alias_result = await db.execute(
                select(Alias)
                .join(Deployment, Alias.deployment_id == Deployment.id)
                .where(
                    Deployment.project_id == domain.project_id,
                    Alias.type == "environment_id",
                    Alias.value == domain.environment_id,
                )
            )
            alias = alias_result.scalar_one_or_none()
            if not alias:
                flash(request, _("No active deployment for this domain's environment."), "error")
                return RedirectResponse(
                    url=str(get_relative_url(request, "team_settings", team_slug=team.slug)),
                    status_code=303,
                )
            dns_target = f"{alias.subdomain}.{settings.deploy_domain}"

    proxied = settings.cloudflare_default_proxied

    # Create/update DNS record
    result = await cf.create_or_update_dns_record(
        hostname=domain.hostname,
        target=dns_target,
        proxied=proxied,
    )

    if not result:
        domain.status = "failed"
        domain.message = "Cloudflare DNS record creation failed."
        await db.commit()
        flash(request, _("Failed to create DNS record via Cloudflare."), "error")
        return RedirectResponse(
            url=str(get_relative_url(request, "team_settings", team_slug=team.slug)),
            status_code=303,
        )

    domain.cloudflare_zone_id = result["zone_id"]
    domain.cloudflare_record_id = result["record_id"]

    # If tunnel exists, update ingress rules to include this hostname
    if cf_conn.has_tunnel:
        await _update_tunnel_ingress(cf_conn, cf, db, settings)

    domain.status = "active"
    domain.last_checked_at = None
    domain.message = None
    await db.commit()

    flash(request, _("DNS configured via Cloudflare. Domain is now active."), "success")
    return RedirectResponse(
        url=str(get_relative_url(request, "team_settings", team_slug=team.slug)),
        status_code=303,
    )


@router.post("/{team_slug}/domains/{domain_id}/remove-dns", name="cloudflare_remove_dns")
async def cloudflare_remove_dns(
    request: Request,
    domain_id: int,
    team_and_membership: tuple[Team, TeamMember] = Depends(get_team_by_slug),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """Remove DNS record and tunnel ingress for a domain."""
    team, _ = team_and_membership

    domain_result = await db.execute(select(Domain).where(Domain.id == domain_id))
    domain = domain_result.scalar_one_or_none()

    if not domain or not domain.cloudflare_zone_id or not domain.cloudflare_record_id:
        flash(request, _("No Cloudflare DNS record found for this domain."), "error")
        return RedirectResponse(
            url=str(get_relative_url(request, "team_settings", team_slug=team.slug)),
            status_code=303,
        )

    cf_result = await db.execute(
        select(CloudflareConnection).where(CloudflareConnection.team_id == team.id)
    )
    cf_conn = cf_result.scalar_one_or_none()

    if not cf_conn:
        flash(request, _("Cloudflare is not connected."), "error")
        return RedirectResponse(
            url=str(get_relative_url(request, "team_settings", team_slug=team.slug)),
            status_code=303,
        )

    token = await CloudflareService.get_valid_token(cf_conn, settings, db)
    if not token:
        flash(request, _("Failed to authenticate with Cloudflare."), "error")
        return RedirectResponse(
            url=str(get_relative_url(request, "team_settings", team_slug=team.slug)),
            status_code=303,
        )

    cf = CloudflareService(token)
    deleted = await cf.delete_dns_record(domain.cloudflare_zone_id, domain.cloudflare_record_id)

    if deleted:
        domain.cloudflare_zone_id = None
        domain.cloudflare_record_id = None
        domain.status = "pending"

        # Update tunnel ingress to remove this hostname
        if cf_conn.has_tunnel:
            await _update_tunnel_ingress(cf_conn, cf, db, settings)

        await db.commit()
        flash(request, _("Cloudflare DNS record removed."), "success")
    else:
        flash(request, _("Failed to remove Cloudflare DNS record."), "error")

    return RedirectResponse(
        url=str(get_relative_url(request, "team_settings", team_slug=team.slug)),
        status_code=303,
    )


# ── Helpers ───────────────────────────────────────────────────────────

async def _ensure_tunnel(
    conn: CloudflareConnection,
    db: AsyncSession,
    settings: Settings,
) -> None:
    """Create a Cloudflare Tunnel and start cloudflared if not already present."""
    if conn.has_tunnel:
        return

    token = await CloudflareService.get_valid_token(conn, settings, db)
    if not token:
        logger.error("Cannot create tunnel: no valid token")
        return

    cf = CloudflareService(token)
    tunnel_name = f"devpush-{conn.team_id[:8]}"

    tunnel = await cf.create_tunnel(conn.account_id, tunnel_name)
    if not tunnel:
        logger.error("Failed to create Cloudflare Tunnel")
        return

    conn.tunnel_id = tunnel["id"]
    conn.tunnel_name = tunnel["name"]
    conn.tunnel_token = tunnel["token"]
    await db.commit()

    # Start cloudflared container
    tunnel_svc = TunnelService(settings)
    container_id = await tunnel_svc.start_tunnel_container(
        tunnel_token=tunnel["token"],
        tunnel_name=tunnel_name,
        team_id=conn.team_id,
    )
    if container_id:
        conn.tunnel_container_id = container_id
        await db.commit()


async def _update_tunnel_ingress(
    conn: CloudflareConnection,
    cf: CloudflareService,
    db: AsyncSession,
    settings: Settings,
) -> None:
    """Update tunnel ingress rules to include all active Cloudflare-managed domains."""
    if not conn.has_tunnel:
        return

    # Get all domains managed via Cloudflare for this team's projects
    from models import Project
    domains_result = await db.execute(
        select(Domain)
        .join(Project, Domain.project_id == Project.id)
        .where(
            Project.team_id == conn.team_id,
            Domain.status == "active",
            Domain.cloudflare_record_id.isnot(None),
        )
    )
    domains = domains_result.scalars().all()
    hostnames = [d.hostname for d in domains]

    await cf.update_tunnel_ingress(
        account_id=conn.account_id,
        tunnel_id=conn.tunnel_id,
        hostnames=hostnames,
    )
