import dns.resolver
import logging
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from config import Settings
from models import Deployment, CloudflareConnection, Alias
from services.cloudflare import CloudflareService

logger = logging.getLogger(__name__)


class DomainService:
    def __init__(self, settings: Settings):
        self.server_ip = settings.server_ip
        self.deploy_domain = settings.deploy_domain
        self.settings = settings

    def _is_apex_domain(self, hostname: str) -> bool:
        """Check if domain is apex (no subdomain)"""
        parts = hostname.split(".")
        return len(parts) == 2

    async def verify_domain(
        self,
        hostname: str,
        project_id: str,
        environment_id: str,
        db: AsyncSession,
    ) -> tuple[bool, str, str | None]:
        try:
            has_succeeded_deployment = (
                await db.execute(
                    select(Deployment.id).where(
                        Deployment.project_id == project_id,
                        Deployment.environment_id == environment_id,
                        Deployment.conclusion == "succeeded",
                    )
                )
            ).scalars().first() is not None
            if not has_succeeded_deployment:
                return (
                    False,
                    "Deployment required",
                    f'No successful deployment found for environment "{environment_id}". Deploy this environment first, then verify again.',
                )

            if self._is_apex_domain(hostname):
                # Apex domain: check A record points to server IP
                a_records = dns.resolver.resolve(hostname, "A")
                a_record_ip = str(a_records[0])

                if a_record_ip != self.server_ip:
                    return (
                        False,
                        "A record mismatch",
                        f"A record points to {a_record_ip}, expected {self.server_ip}. "
                        f"Add an A record pointing to {self.server_ip} or use ANAME/ALIAS if your DNS provider supports it.",
                    )
            else:
                # Subdomain: check CNAME points to environment alias
                try:
                    cname_records = dns.resolver.resolve(hostname, "CNAME")
                    cname_target = str(cname_records[0]).rstrip(".")

                    # Check if CNAME points to our deploy domain
                    if not cname_target.endswith(f".{self.deploy_domain}"):
                        return (
                            False,
                            "CNAME target mismatch",
                            f"CNAME points to {cname_target}, expected to point to a subdomain of {self.deploy_domain}. "
                            f"Add a CNAME record pointing to your environment alias.",
                        )
                except dns.resolver.NXDOMAIN:
                    return (
                        False,
                        "CNAME record not found",
                        f"No CNAME record found for {hostname}. "
                        f"Add a CNAME record pointing to your environment alias.",
                    )
                except dns.resolver.NoAnswer:
                    return (
                        False,
                        "CNAME record not found",
                        f"No CNAME record found for {hostname}. "
                        f"Add a CNAME record pointing to your environment alias.",
                    )

            return True, "Domain verified successfully", None

        except Exception as e:
            return False, "Verification failed", str(e)

    async def assign_dns_via_cloudflare(
        self,
        hostname: str,
        project_id: str,
        environment_id: str,
        team_id: str,
        db: AsyncSession,
    ) -> tuple[bool, str, dict | None]:
        """Create or update DNS record via Cloudflare API.

        Returns:
            (success, message, cloudflare_info) where cloudflare_info
            contains zone_id and record_id on success.
        """
        # Get team's Cloudflare connection
        cf_result = await db.execute(
            select(CloudflareConnection).where(
                CloudflareConnection.team_id == team_id
            )
        )
        cf_conn = cf_result.scalar_one_or_none()

        if not cf_conn:
            return False, "Cloudflare not connected for this team", None

        # Get the environment alias for CNAME target
        alias_result = await db.execute(
            select(Alias)
            .join(Deployment, Alias.deployment_id == Deployment.id)
            .where(
                Deployment.project_id == project_id,
                Alias.type == "environment_id",
                Alias.value == environment_id,
            )
        )
        alias = alias_result.scalar_one_or_none()

        if not alias:
            return False, "No active deployment for this environment", None

        is_apex = self._is_apex_domain(hostname)

        if is_apex:
            target = self.server_ip
        else:
            target = f"{alias.subdomain}.{self.deploy_domain}"

        cf = CloudflareService(cf_conn.api_token)
        result = await cf.create_or_update_dns_record(
            hostname=hostname,
            target=target,
            proxied=self.settings.cloudflare_default_proxied,
        )

        if result:
            return True, "DNS record created via Cloudflare", result
        else:
            return False, "Failed to create DNS record via Cloudflare", None
