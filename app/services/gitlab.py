import httpx
import base64
import logging
from urllib.parse import quote

logger = logging.getLogger(__name__)


class GitlabService:
    """GitLab API client using Personal Access Token authentication."""

    def __init__(self, base_url: str, token: str):
        self.base_url = base_url.rstrip("/")
        self.api_url = f"{self.base_url}/api/v4"
        self.token = token

    def _headers(self) -> dict[str, str]:
        return {"PRIVATE-TOKEN": self.token}

    async def get_current_user(self) -> dict:
        response = httpx.get(
            f"{self.api_url}/user",
            headers=self._headers(),
            timeout=10.0,
        )
        response.raise_for_status()
        return response.json()

    async def list_repos(
        self, query: str | None = None, page: int = 1, limit: int = 50
    ) -> list[dict]:
        params: dict = {"page": page, "per_page": limit, "order_by": "updated_at", "sort": "desc"}
        if query:
            params["search"] = query

        response = httpx.get(
            f"{self.api_url}/projects",
            headers=self._headers(),
            params=params,
            timeout=10.0,
        )
        response.raise_for_status()
        return response.json()

    async def get_repo(self, owner: str, repo: str) -> dict:
        encoded_path = quote(f"{owner}/{repo}", safe="")
        response = httpx.get(
            f"{self.api_url}/projects/{encoded_path}",
            headers=self._headers(),
            timeout=10.0,
        )
        response.raise_for_status()
        return response.json()

    async def get_repo_by_id(self, project_id: int) -> dict:
        response = httpx.get(
            f"{self.api_url}/projects/{project_id}",
            headers=self._headers(),
            timeout=10.0,
        )
        response.raise_for_status()
        return response.json()

    async def list_branches(self, owner: str, repo: str) -> list[dict]:
        encoded_path = quote(f"{owner}/{repo}", safe="")
        branches: list[dict] = []
        page = 1
        limit = 50

        while True:
            response = httpx.get(
                f"{self.api_url}/projects/{encoded_path}/repository/branches",
                headers=self._headers(),
                params={"page": page, "per_page": limit},
                timeout=10.0,
            )
            response.raise_for_status()
            batch = response.json()
            branches.extend(batch)
            if len(batch) < limit:
                break
            page += 1

        return branches

    async def list_commits(
        self,
        owner: str,
        repo: str,
        sha: str | None = None,
        page: int = 1,
        limit: int = 30,
    ) -> list[dict]:
        encoded_path = quote(f"{owner}/{repo}", safe="")
        params: dict = {"page": page, "per_page": limit}
        if sha:
            params["ref_name"] = sha

        response = httpx.get(
            f"{self.api_url}/projects/{encoded_path}/repository/commits",
            headers=self._headers(),
            params=params,
            timeout=10.0,
        )
        response.raise_for_status()
        return response.json()

    async def get_commit(self, owner: str, repo: str, sha: str) -> dict:
        encoded_path = quote(f"{owner}/{repo}", safe="")
        response = httpx.get(
            f"{self.api_url}/projects/{encoded_path}/repository/commits/{sha}",
            headers=self._headers(),
            timeout=10.0,
        )
        response.raise_for_status()
        return response.json()

    async def get_git_tree(
        self, owner: str, repo: str, sha: str = "HEAD", recursive: bool = True
    ) -> dict:
        encoded_path = quote(f"{owner}/{repo}", safe="")
        params = {}
        if recursive:
            params["recursive"] = "true"

        response = httpx.get(
            f"{self.api_url}/projects/{encoded_path}/repository/tree",
            headers=self._headers(),
            params={"ref": sha, **params},
            timeout=10.0,
        )
        response.raise_for_status()
        items = response.json()
        return {
            "tree": [
                {
                    "path": item["path"],
                    "type": "blob" if item["type"] == "blob" else "tree",
                }
                for item in items
            ]
        }

    async def get_file_content(
        self, owner: str, repo: str, path: str, ref: str = "HEAD"
    ) -> str | None:
        encoded_path = quote(f"{owner}/{repo}", safe="")
        encoded_file_path = quote(path, safe="")
        try:
            response = httpx.get(
                f"{self.api_url}/projects/{encoded_path}/repository/files/{encoded_file_path}",
                headers=self._headers(),
                params={"ref": ref},
                timeout=10.0,
            )
            response.raise_for_status()
            data = response.json()
            return base64.b64decode(data["content"]).decode("utf-8")
        except httpx.HTTPStatusError as e:
            if e.response.status_code == 404:
                return None
            raise

    def normalize_commit(self, commit: dict) -> dict:
        return {
            "sha": commit.get("id", ""),
            "commit": {
                "message": commit.get("message", ""),
                "author": {
                    "name": commit.get("author_name", ""),
                    "email": commit.get("author_email", ""),
                    "date": commit.get("authored_date", ""),
                },
            },
            "author": {
                "login": commit.get("author_name", ""),
                "avatar_url": "",
            },
        }
