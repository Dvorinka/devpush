"""Cloudflare API v4 client for automated DNS management.

Allows /dev/push to create and manage DNS records on behalf of users
so they don't need manual DNS configuration or a dedicated IP. With
Cloudflare's proxy (orange cloud), traffic routes through Cloudflare
to the server, eliminating the need for port-forwarding.
"""

import logging

import httpx

logger = logging.getLogger(__name__)

CLOUDFLARE_API_BASE = "https://api.cloudflare.com/client/v4"


class CloudflareService:
    """Cloudflare API client using a scoped API token."""

    def __init__(self, api_token: str):
        self.api_token = api_token
        self._headers = {
            "Authorization": f"Bearer {api_token}",
            "Content-Type": "application/json",
        }

    async def verify_token(self) -> dict | None:
        """Verify the API token and return account info.

        Returns:
            dict with 'id' and 'name' of the account, or None on failure.
        """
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

                # Get account info
                accounts_resp = await client.get(
                    f"{CLOUDFLARE_API_BASE}/accounts",
                    headers=self._headers,
                )
                accounts_resp.raise_for_status()
                accounts_data = accounts_resp.json()

                accounts = accounts_data.get("result", [])
                if not accounts:
                    return None

                account = accounts[0]
                return {
                    "id": account["id"],
                    "name": account.get("name", ""),
                }
        except Exception as e:
            logger.error(f"Cloudflare token verification failed: {e}")
            return None

    async def list_zones(self) -> list[dict]:
        """List all zones (domains) accessible with this token."""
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
                    data = response.json()
                    batch = data.get("result", [])
                    zones.extend(batch)
                    if len(batch) < 50:
                        break
                    page += 1
        except Exception as e:
            logger.error(f"Failed to list Cloudflare zones: {e}")

        return zones

    async def get_zone(self, zone_id: str) -> dict | None:
        """Get details for a specific zone."""
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                response = await client.get(
                    f"{CLOUDFLARE_API_BASE}/zones/{zone_id}",
                    headers=self._headers,
                )
                response.raise_for_status()
                return response.json().get("result")
        except Exception as e:
            logger.error(f"Failed to get Cloudflare zone {zone_id}: {e}")
            return None

    async def find_zone_for_hostname(self, hostname: str) -> dict | None:
        """Find the zone that manages the given hostname.

        For 'app.example.com', looks for zone 'example.com'.
        """
        zones = await self.list_zones()
        if not zones:
            return None

        # Sort zones by name length descending so we match the most specific zone
        zones_sorted = sorted(zones, key=lambda z: len(z.get("name", "")), reverse=True)

        for zone in zones_sorted:
            zone_name = zone.get("name", "")
            if hostname == zone_name or hostname.endswith(f".{zone_name}"):
                return zone

        return None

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
        """Create a DNS record in the specified zone.

        Args:
            zone_id: Cloudflare zone ID
            record_type: "A" or "CNAME"
            name: Record name (hostname)
            content: Record value (IP for A, target for CNAME)
            proxied: Whether to proxy through Cloudflare (orange cloud)
            ttl: TTL in seconds (1 = automatic)

        Returns:
            The created record dict (includes 'id'), or None on failure.
        """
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
            error_msg = e.response.json().get("errors", [])
            logger.error(f"Failed to create DNS record: {error_msg}")
            return None
        except Exception as e:
            logger.error(f"Failed to create DNS record: {e}")
            return None

    async def delete_dns_record(self, zone_id: str, record_id: str) -> bool:
        """Delete a DNS record."""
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
        """List DNS records in a zone, optionally filtered by name."""
        records: list[dict] = []
        page = 1
        params: dict = {"page": page, "per_page": 100}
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
                    data = response.json()
                    batch = data.get("result", [])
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
        """Create or update a DNS record for the given hostname.

        Automatically finds the right zone, checks for existing records
        with the same name, and creates or updates accordingly.

        Args:
            hostname: The custom domain (e.g., 'app.example.com')
            target: For CNAME, the target hostname; for A, the IP address
            proxied: Whether to proxy through Cloudflare

        Returns:
            dict with zone_id and record_id, or None on failure.
        """
        zone = await self.find_zone_for_hostname(hostname)
        if not zone:
            logger.error(f"No Cloudflare zone found for hostname {hostname}")
            return None

        zone_id = zone["id"]
        zone_name = zone["name"]

        # Determine record type: apex domain gets A record, subdomain gets CNAME
        is_apex = hostname == zone_name
        record_type = "A" if is_apex else "CNAME"

        # Check for existing record with same name and type
        existing_records = await self.list_dns_records(zone_id, name=hostname)
        existing = next(
            (
                r
                for r in existing_records
                if r.get("type") == record_type and r.get("name") == hostname
            ),
            None,
        )

        if existing:
            # Update existing record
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
                        return {
                            "zone_id": zone_id,
                            "record_id": record_id,
                        }
            except Exception as e:
                logger.error(f"Failed to update DNS record: {e}")
                return None
        else:
            # Create new record
            result = await self.create_dns_record(
                zone_id, record_type, hostname, target, proxied=proxied
            )
            if result:
                return {
                    "zone_id": zone_id,
                    "record_id": result["id"],
                }

        return None
