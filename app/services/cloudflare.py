"""Cloudflare API v4 client with OAuth, DNS management, and Tunnel support.

Two auth methods:
- OAuth: user authenticates on Cloudflare's site, we get access + refresh tokens.
- API token: user pastes a scoped token (fallback).

Tunnel support: creates a Cloudflare Tunnel so traffic reaches the server
without a public IP. cloudflared makes outbound connections to Cloudflare's
network. Custom domains get CNAME records pointing to the tunnel endpoint.
"""

import logging
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from config import Settings
from models import CloudflareConnection

logger = logging.getLogger(__name__)

CLOUDFLARE_API_BASE = "https://api.cloudflare.com/client/v4"
CLOUDFLARE_OAUTH_AUTHORIZE = "https://dash.cloudflare.com/oauth2/auth"
CLOUDFLARE_OAUTH_TOKEN = "https://dash.cloudflare.com/oauth2/token"

# Scopes needed: zone DNS management + tunnel management
OAUTH_SCOPES = [
    "zone:read",
    "dns_records:read",
    "dns_records:edit",
    "account:read",
    "tunnel:edit",
]


class CloudflareService:
    """Cloudflare API client supporting both OAuth and API token auth."""

    def __init__(self, api_token: str):
        self.api_token = api_token
        self._headers = {
            "Authorization": f"Bearer {api_token}",
            "Content-Type": "application/json",
        }

    # ── Auth ──────────────────────────────────────────────────────────

    @staticmethod
    def get_oauth_authorize_url(
        client_id: str,
        redirect_uri: str,
        state: str,
    ) -> str:
        """Build the OAuth authorization URL for redirecting the user."""
        params = urlencode({
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "scope": " ".join(OAUTH_SCOPES),
            "state": state,
        })
        return f"{CLOUDFLARE_OAUTH_AUTHORIZE}?{params}"

    @staticmethod
    async def exchange_oauth_code(
        code: str,
        client_id: str,
        client_secret: str,
        redirect_uri: str,
    ) -> dict | None:
        """Exchange OAuth authorization code for access + refresh tokens."""
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                response = await client.post(
                    CLOUDFLARE_OAUTH_TOKEN,
                    data={
                        "grant_type": "authorization_code",
                        "code": code,
                        "client_id": client_id,
                        "client_secret": client_secret,
                        "redirect_uri": redirect_uri,
                    },
                )
                response.raise_for_status()
                return response.json()
        except Exception as e:
            logger.error(f"OAuth code exchange failed: {e}")
            return None

    @staticmethod
    async def refresh_oauth_token(
        refresh_token: str,
        client_id: str,
        client_secret: str,
    ) -> dict | None:
        """Refresh an expired OAuth access token."""
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                response = await client.post(
                    CLOUDFLARE_OAUTH_TOKEN,
                    data={
                        "grant_type": "refresh_token",
                        "refresh_token": refresh_token,
                        "client_id": client_id,
                        "client_secret": client_secret,
                    },
                )
                response.raise_for_status()
                return response.json()
        except Exception as e:
            logger.error(f"OAuth token refresh failed: {e}")
            return None

    async def verify_token(self) -> dict | None:
        """Verify the token and return account info."""
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                response = await client.get(
                    f"{CLOUDFLARE_API_BASE}/user/tokens/verify",
                    headers=self._headers,
                )
                response.raise_for_status()
                data = response.json()
                if not data.get("success"):
                    return None

                accounts_resp = await client.get(
                    f"{CLOUDFLARE_API_BASE}/accounts",
                    headers=self._headers,
                )
                accounts_resp.raise_for_status()
                accounts = accounts_resp.json().get("result", [])
                if not accounts:
                    return None

                account = accounts[0]
                return {"id": account["id"], "name": account.get("name", "")}
        except Exception as e:
            logger.error(f"Cloudflare token verification failed: {e}")
            return None

    # ── Token refresh helper ──────────────────────────────────────────

    @classmethod
    async def get_valid_token(
        cls,
        connection: CloudflareConnection,
        settings: Settings,
        db: AsyncSession,
    ) -> str | None:
        """Return a valid API token, refreshing OAuth tokens if needed.

        For API token auth, returns the stored token directly.
        For OAuth auth, checks expiry and refreshes if needed.
        """
        if connection.auth_method == "api_token":
            return connection.api_token

        # OAuth: check if token needs refresh (refresh 5 min before expiry)
        now = utc_now()
        if connection.oauth_expires_at and connection.oauth_expires_at > now + timedelta(minutes=5):
            return connection.api_token

        if not connection.oauth_refresh_token:
            logger.error("OAuth token expired and no refresh token available")
            return None

        refreshed = await cls.refresh_oauth_token(
            connection.oauth_refresh_token,
            settings.cloudflare_oauth_client_id,
            settings.cloudflare_oauth_client_secret,
        )
        if not refreshed:
            return None

        connection.api_token = refreshed["access_token"]
        if refreshed.get("refresh_token"):
            connection.oauth_refresh_token = refreshed["refresh_token"]
        connection.oauth_expires_at = now + timedelta(seconds=refreshed.get("expires_in", 3600))
        await db.commit()
        return connection.api_token

    # ── Zones ─────────────────────────────────────────────────────────

    async def list_zones(self) -> list[dict]:
        zones: list[dict] = []
        page = 1
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                while True:
                    response = await client.get(
                        f"{CLOUDFLARE_API_BASE}/zones",
                        headers=self._headers,
                        params={"page": page, "per_page": 50},
                    )
                    response.raise_for_status()
                    batch = response.json().get("result", [])
                    zones.extend(batch)
                    if len(batch) < 50:
                        break
                    page += 1
        except Exception as e:
            logger.error(f"Failed to list Cloudflare zones: {e}")
        return zones

    async def find_zone_for_hostname(self, hostname: str) -> dict | None:
        zones = await self.list_zones()
        if not zones:
            return None
        zones_sorted = sorted(zones, key=lambda z: len(z.get("name", "")), reverse=True)
        for zone in zones_sorted:
            zone_name = zone.get("name", "")
            if hostname == zone_name or hostname.endswith(f".{zone_name}"):
                return zone
        return None

    # ── DNS Records ───────────────────────────────────────────────────

    async def create_dns_record(
        self,
        zone_id: str,
        record_type: str,
        name: str,
        content: str,
        *,
        proxied: bool = True,
        ttl: int = 1,
    ) -> dict | None:
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                response = await client.post(
                    f"{CLOUDFLARE_API_BASE}/zones/{zone_id}/dns_records",
                    headers=self._headers,
                    json={
                        "type": record_type,
                        "name": name,
                        "content": content,
                        "proxied": proxied,
                        "ttl": ttl,
                    },
                )
                response.raise_for_status()
                data = response.json()
                if data.get("success"):
                    return data.get("result")
                return None
        except httpx.HTTPStatusError as e:
            logger.error(f"Failed to create DNS record: {e.response.json().get('errors', [])}")
            return None
        except Exception as e:
            logger.error(f"Failed to create DNS record: {e}")
            return None

    async def delete_dns_record(self, zone_id: str, record_id: str) -> bool:
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                response = await client.delete(
                    f"{CLOUDFLARE_API_BASE}/zones/{zone_id}/dns_records/{record_id}",
                    headers=self._headers,
                )
                response.raise_for_status()
                return response.json().get("success", False)
        except Exception as e:
            logger.error(f"Failed to delete DNS record {record_id}: {e}")
            return False

    async def list_dns_records(self, zone_id: str, name: str | None = None) -> list[dict]:
        records: list[dict] = []
        page = 1
        params: dict = {"per_page": 100}
        if name:
            params["name"] = name
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                while True:
                    params["page"] = page
                    response = await client.get(
                        f"{CLOUDFLARE_API_BASE}/zones/{zone_id}/dns_records",
                        headers=self._headers,
                        params=params,
                    )
                    response.raise_for_status()
                    batch = response.json().get("result", [])
                    records.extend(batch)
                    if len(batch) < 100:
                        break
                    page += 1
        except Exception as e:
            logger.error(f"Failed to list DNS records for zone {zone_id}: {e}")
        return records

    async def create_or_update_dns_record(
        self,
        hostname: str,
        target: str,
        *,
        proxied: bool = True,
    ) -> dict | None:
        """Create or update a DNS record. Returns {zone_id, record_id} or None."""
        zone = await self.find_zone_for_hostname(hostname)
        if not zone:
            logger.error(f"No Cloudflare zone found for hostname {hostname}")
            return None

        zone_id = zone["id"]
        zone_name = zone["name"]
        is_apex = hostname == zone_name
        record_type = "A" if is_apex else "CNAME"

        existing_records = await self.list_dns_records(zone_id, name=hostname)
        existing = next(
            (r for r in existing_records if r.get("type") == record_type and r.get("name") == hostname),
            None,
        )

        if existing:
            record_id = existing["id"]
            try:
                async with httpx.AsyncClient(timeout=15.0) as client:
                    response = await client.put(
                        f"{CLOUDFLARE_API_BASE}/zones/{zone_id}/dns_records/{record_id}",
                        headers=self._headers,
                        json={
                            "type": record_type,
                            "name": hostname,
                            "content": target,
                            "proxied": proxied,
                            "ttl": 1,
                        },
                    )
                    response.raise_for_status()
                    data = response.json()
                    if data.get("success"):
                        return {"zone_id": zone_id, "record_id": record_id}
            except Exception as e:
                logger.error(f"Failed to update DNS record: {e}")
                return None
        else:
            result = await self.create_dns_record(zone_id, record_type, hostname, target, proxied=proxied)
            if result:
                return {"zone_id": zone_id, "record_id": result["id"]}
        return None

    # ── Tunnels ───────────────────────────────────────────────────────

    async def create_tunnel(
        self,
        account_id: str,
        name: str,
    ) -> dict | None:
        """Create a Cloudflare Tunnel. Returns {id, name, token} or None."""
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                response = await client.post(
                    f"{CLOUDFLARE_API_BASE}/accounts/{account_id}/cfd_tunnel",
                    headers=self._headers,
                    json={
                        "name": name,
                        "tunnel_secret": _generate_tunnel_secret(),
                        "config_src": "cloudflare",
                    },
                )
                response.raise_for_status()
                data = response.json()
                if data.get("success"):
                    result = data["result"]
                    # The token is a JWT that encodes the tunnel ID + secret.
                    # It's what cloudflared uses to connect.
                    token = result.get("token")
                    if not token:
                        # Build token from tunnel ID + secret if not provided directly
                        logger.error("Tunnel created but no token returned")
                        return None
                    return {
                        "id": result["id"],
                        "name": result.get("name", name),
                        "token": token,
                    }
                return None
        except httpx.HTTPStatusError as e:
            logger.error(f"Failed to create tunnel: {e.response.json().get('errors', [])}")
            return None
        except Exception as e:
            logger.error(f"Failed to create tunnel: {e}")
            return None

    async def delete_tunnel(self, account_id: str, tunnel_id: str) -> bool:
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                response = await client.delete(
                    f"{CLOUDFLARE_API_BASE}/accounts/{account_id}/cfd_tunnel/{tunnel_id}",
                    headers=self._headers,
                )
                response.raise_for_status()
                return response.json().get("success", False)
        except Exception as e:
            logger.error(f"Failed to delete tunnel {tunnel_id}: {e}")
            return False

    async def get_tunnel_config(self, account_id: str, tunnel_id: str) -> dict | None:
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                response = await client.get(
                    f"{CLOUDFLARE_API_BASE}/accounts/{account_id}/cfd_tunnel/{tunnel_id}/configurations",
                    headers=self._headers,
                )
                response.raise_for_status()
                return response.json().get("result")
        except Exception as e:
            logger.error(f"Failed to get tunnel config: {e}")
            return None

    async def update_tunnel_ingress(
        self,
        account_id: str,
        tunnel_id: str,
        hostnames: list[str],
        traefik_url: str = "http://traefik:80",
    ) -> bool:
        """Update tunnel ingress rules. All hostnames route to Traefik.

        The catch-all rule (http_status:404) must be last.
        """
        ingress = []
        for hostname in hostnames:
            ingress.append({
                "hostname": hostname,
                "service": traefik_url,
            })
        ingress.append({"service": "http_status:404"})

        config = {"config": {"ingress": ingress}}

        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                response = await client.put(
                    f"{CLOUDFLARE_API_BASE}/accounts/{account_id}/cfd_tunnel/{tunnel_id}/configurations",
                    headers=self._headers,
                    json=config,
                )
                response.raise_for_status()
                return response.json().get("success", False)
        except Exception as e:
            logger.error(f"Failed to update tunnel ingress: {e}")
            return False

    async def get_tunnel(self, account_id: str, tunnel_id: str) -> dict | None:
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                response = await client.get(
                    f"{CLOUDFLARE_API_BASE}/accounts/{account_id}/cfd_tunnel/{tunnel_id}",
                    headers=self._headers,
                )
                response.raise_for_status()
                return response.json().get("result")
        except Exception as e:
            logger.error(f"Failed to get tunnel: {e}")
            return None


def _generate_tunnel_secret() -> str:
    """Generate a base64-encoded 32-byte secret for tunnel creation."""
    import secrets as _secrets
    import base64
    return base64.b64encode(_secrets.token_bytes(32)).decode()


def utc_now() -> datetime:
    return datetime.now(timezone.utc)
