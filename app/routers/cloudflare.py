"""Cloudflare connection router — connect, disconnect, and automated DNS.

Allows teams to connect a Cloudflare account via API token. Once
connected, custom domains assigned to deployments automatically get
their DNS records created/updated via the Cloudflare API. This
eliminates the need for manual DNS configuration or a dedicated IP.
"""

import logging

from fastapi import APIRouter, Request, Depends, HTTPException
from fastapi.responses import RedirectResponse
from sqlalchemy import select, delete
from sqlalchemy.ext.asyncio import AsyncSession

from config import get_settings, Settings
from db import get_db
from dependencies import (
    get_current_user,
    get_team_by_slug,
    get_db as _get_db,
    flash,
    get_translation as _,
    get_access,
    TemplateResponse,
)
from models import User, Team, TeamMember, CloudflareConnection, Domain
from services.cloudflare import CloudflareService
from utils.urls import get_relative_url

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/cloudflare")


@router.post("/{team_slug}/connect", name="cloudflare_connect")
async def cloudflare_connect(
    request: Request,
    team_and_membership: tuple[Team, TeamMember] = Depends(get_team_by_slug),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """Connect a Cloudflare account to the team via API token."""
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

    # Verify token with Cloudflare
    cf = CloudflareService(api_token)
    account_info = await cf.verify_token()

    if not account_info:
        flash(request, _("Failed to verify Cloudflare API token. Check the token has the required permissions."), "error")
        return RedirectResponse(
            url=str(get_relative_url(request, "team_settings", team_slug=team.slug)),
            status_code=303,
        )

    # Check if connection already exists for this team + account
    existing = await db.execute(
        select(CloudflareConnection).where(
            CloudflareConnection.team_id == team.id,
            CloudflareConnection.account_id == account_info["id"],
        )
    )
    existing_conn = existing.scalar_one_or_none()

    if existing_conn:
        existing_conn.api_token = api_token
        existing_conn.account_name = account_info["name"]
    else:
        conn = CloudflareConnection(
            team_id=team.id,
            account_id=account_info["id"],
            account_name=account_info["name"],
            created_by_user_id=current_user.id,
        )
        conn.api_token = api_token
        db.add(conn)

    await db.commit()
    flash(request, _("Cloudflare account connected successfully."), "success")

    return RedirectResponse(
        url=str(get_relative_url(request, "team_settings", team_slug=team.slug)),
        status_code=303,
    )


@router.post("/{team_slug}/disconnect", name="cloudflare_disconnect")
async def cloudflare_disconnect(
    request: Request,
    team_and_membership: tuple[Team, TeamMember] = Depends(get_team_by_slug),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Disconnect the Cloudflare account from the team."""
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

    if conn:
        # Clear Cloudflare record references from domains
        await db.execute(
            Domain.__table__.update()
            .where(Domain.cloudflare_record_id.isnot(None))
            .values(cloudflare_zone_id=None, cloudflare_record_id=None)
        )
        await db.execute(
            delete(CloudflareConnection).where(CloudflareConnection.id == conn.id)
        )
        await db.commit()
        flash(request, _("Cloudflare account disconnected."), "success")
    else:
        flash(request, _("No Cloudflare connection found."), "error")

    return RedirectResponse(
        url=str(get_relative_url(request, "team_settings", team_slug=team.slug)),
        status_code=303,
    )


@router.get("/{team_slug}/zones", name="cloudflare_zones")
async def cloudflare_zones(
    request: Request,
    team_and_membership: tuple[Team, TeamMember] = Depends(get_team_by_slug),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List available Cloudflare zones for the team's connection."""
    team, membership = team_and_membership

    result = await db.execute(
        select(CloudflareConnection).where(CloudflareConnection.team_id == team.id)
    )
    conn = result.scalar_one_or_none()

    if not conn:
        raise HTTPException(status_code=404, detail="Cloudflare not connected")

    cf = CloudflareService(conn.api_token)
    zones = await cf.list_zones()

    return {
        "zones": [
            {
                "id": z["id"],
                "name": z["name"],
                "status": z.get("status", ""),
            }
            for z in zones
        ]
    }


@router.post(
    "/{team_slug}/domains/{domain_id}/assign-dns",
    name="cloudflare_assign_dns",
)
async def cloudflare_assign_dns(
    request: Request,
    domain_id: int,
    team_and_membership: tuple[Team, TeamMember] = Depends(get_team_by_slug),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """Automatically create/update the DNS record for a custom domain via Cloudflare.

    This creates a CNAME (for subdomains) or A record (for apex domains)
    pointing to the deployment's alias on the deploy domain. With
    Cloudflare proxy enabled, traffic routes through Cloudflare — no
    dedicated IP or port-forwarding needed.
    """
    team, membership = team_and_membership

    # Get Cloudflare connection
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

    # Get the domain
    domain_result = await db.execute(
        select(Domain).where(Domain.id == domain_id)
    )
    domain = domain_result.scalar_one_or_none()

    if not domain:
        flash(request, _("Domain not found."), "error")
        return RedirectResponse(
            url=str(get_relative_url(request, "team_settings", team_slug=team.slug)),
            status_code=303,
        )

    # Build the target: CNAME to the environment alias on deploy domain
    # For apex domains, use A record to server IP
    cf = CloudflareService(cf_conn.api_token)

    # Determine target based on domain type
    is_apex = len(domain.hostname.split(".")) == 2

    if is_apex:
        # Apex domain: A record to server IP
        target = settings.server_ip
    else:
        # Subdomain: CNAME to the environment alias
        # The alias format is: <project-slug>-<env-id>.<deploy_domain>
        # We need to find the alias for this domain's environment
        from models import Alias, Deployment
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
            flash(
                request,
                _("No active deployment found for this domain's environment. Deploy first, then assign DNS."),
                "error",
            )
            return RedirectResponse(
                url=str(get_relative_url(request, "team_settings", team_slug=team.slug)),
                status_code=303,
            )

        target = f"{alias.subdomain}.{settings.deploy_domain}"

    proxied = settings.cloudflare_default_proxied

    result = await cf.create_or_update_dns_record(
        hostname=domain.hostname,
        target=target,
        proxied=proxied,
    )

    if result:
        domain.cloudflare_zone_id = result["zone_id"]
        domain.cloudflare_record_id = result["record_id"]
        domain.status = "active"
        domain.last_checked_at = None
        domain.message = None
        await db.commit()

        flash(
            request,
            _("DNS record created via Cloudflare. Domain is now active."),
            "success",
        )
    else:
        domain.status = "failed"
        domain.message = "Cloudflare DNS record creation failed. Check the zone exists and the token has DNS edit permissions."
        await db.commit()
        flash(request, _("Failed to create DNS record via Cloudflare."), "error")

    return RedirectResponse(
        url=str(get_relative_url(request, "team_settings", team_slug=team.slug)),
        status_code=303,
    )


@router.post(
    "/{team_slug}/domains/{domain_id}/remove-dns",
    name="cloudflare_remove_dns",
)
async def cloudflare_remove_dns(
    request: Request,
    domain_id: int,
    team_and_membership: tuple[Team, TeamMember] = Depends(get_team_by_slug),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Remove the DNS record created by Cloudflare for a domain."""
    team, membership = team_and_membership

    domain_result = await db.execute(
        select(Domain).where(Domain.id == domain_id)
    )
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

    cf = CloudflareService(cf_conn.api_token)
    deleted = await cf.delete_dns_record(domain.cloudflare_zone_id, domain.cloudflare_record_id)

    if deleted:
        domain.cloudflare_zone_id = None
        domain.cloudflare_record_id = None
        domain.status = "pending"
        await db.commit()
        flash(request, _("Cloudflare DNS record removed."), "success")
    else:
        flash(request, _("Failed to remove Cloudflare DNS record."), "error")

    return RedirectResponse(
        url=str(get_relative_url(request, "team_settings", team_slug=team.slug)),
        status_code=303,
    )
