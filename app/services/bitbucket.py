"""Bitbucket API v2.0 service for repository access and webhook management."""

import logging
import httpx
from typing import Any

logger = logging.getLogger(__name__)

BITBUCKET_API = "https://api.bitbucket.org/2.0"


class BitbucketService:
    """Client for Bitbucket Cloud API v2.0."""

    def __init__(self, access_token: str):
        self.token = access_token
        self.headers = {
            "Authorization": f"Bearer {access_token}",
            "Accept": "application/json",
        }

    async def get_repositories(self, workspace: str) -> list[dict[str, Any]]:
        """List repositories in a workspace."""
        async with httpx.AsyncClient(timeout=15) as client:
            repos: list[dict[str, Any]] = []
            url = f"{BITBUCKET_API}/repositories/{workspace}"
            params = {"pagelen": 50}
            while url:
                resp = await client.get(url, headers=self.headers, params=params)
                resp.raise_for_status()
                data = resp.json()
                for repo in data.get("values", []):
                    repos.append({
                        "full_name": repo.get("full_name", ""),
                        "name": repo.get("name", ""),
                        "uuid": repo.get("uuid", ""),
                        "scm": repo.get("scm", "git"),
                        "description": repo.get("description", ""),
                        "html_url": repo.get("links", {}).get("html", {}).get("href", ""),
                        "clone_url": next(
                            (c["href"] for c in repo.get("links", {}).get("clone", [])
                             if c.get("name") == "https"),
                            "",
                        ),
                    })
                url = data.get("next")
                params = {}
            return repos

    async def get_branches(self, workspace: str, repo_slug: str) -> list[dict[str, Any]]:
        """List branches in a repository."""
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.get(
                f"{BITBUCKET_API}/repositories/{workspace}/{repo_slug}/refs/branches",
                headers=self.headers,
                params={"pagelen": 50},
            )
            resp.raise_for_status()
            data = resp.json()
            return [
                {
                    "name": b.get("name", ""),
                    "target_sha": b.get("target", {}).get("hash", ""),
                }
                for b in data.get("values", [])
            ]

    async def get_commit(self, workspace: str, repo_slug: str, sha: str) -> dict[str, Any]:
        """Get commit details."""
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.get(
                f"{BITBUCKET_API}/repositories/{workspace}/{repo_slug}/commit/{sha}",
                headers=self.headers,
            )
            resp.raise_for_status()
            data = resp.json()
            return {
                "sha": data.get("hash", ""),
                "message": data.get("message", ""),
                "author": data.get("author", {}).get("user", {}).get("display_name", ""),
                "url": data.get("links", {}).get("html", {}).get("href", ""),
                "date": data.get("date", ""),
            }

    async def create_webhook(
        self,
        workspace: str,
        repo_slug: str,
        callback_url: str,
        events: list[str] | None = None,
    ) -> dict[str, Any]:
        """Create a webhook on a repository."""
        if events is None:
            events = ["repo:push"]
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.post(
                f"{BITBUCKET_API}/repositories/{workspace}/{repo_slug}/hooks",
                headers=self.headers,
                json={
                    "description": "devpush deployment webhook",
                    "url": callback_url,
                    "active": True,
                    "events": events,
                },
            )
            resp.raise_for_status()
            return resp.json()

    async def delete_webhook(
        self, workspace: str, repo_slug: str, webhook_id: str
    ) -> bool:
        """Delete a webhook."""
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.delete(
                f"{BITBUCKET_API}/repositories/{workspace}/{repo_slug}/hooks/{webhook_id}",
                headers=self.headers,
            )
            return resp.status_code == 204

    async def list_webhooks(self, workspace: str, repo_slug: str) -> list[dict[str, Any]]:
        """List webhooks on a repository."""
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.get(
                f"{BITBUCKET_API}/repositories/{workspace}/{repo_slug}/hooks",
                headers=self.headers,
                params={"pagelen": 50},
            )
            resp.raise_for_status()
            data = resp.json()
            return data.get("values", [])

    async def close(self):
        pass
