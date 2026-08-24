"""AI-powered code and infrastructure audit service.

Analyzes deployments, container health, logs, and project configs
to identify issues and suggest fixes. Exposed via MCP-style endpoint
for external agent integration.
"""

import logging
import httpx
from typing import Any

from config import Settings, get_settings

logger = logging.getLogger(__name__)


class AIAuditService:
    """Service for AI-powered auditing of code and infrastructure."""

    def __init__(self, settings: Settings | None = None):
        self.settings = settings or get_settings()
        self.enabled = self.settings.ai_chat_enabled
        self.api_key = self.settings.ai_chat_api_key
        self.api_url = self.settings.ai_chat_api_url
        self.model = self.settings.ai_chat_model

    async def audit_deployment(
        self,
        deployment: Any,
        logs: str | None = None,
    ) -> dict[str, Any]:
        """Audit a deployment for issues and suggest fixes."""
        if not self.enabled:
            return {
                "enabled": False,
                "message": "AI audit is not enabled. Set AI_CHAT_ENABLED=true.",
            }

        context = self._build_deployment_context(deployment, logs)
        prompt = self._build_audit_prompt(context, type="deployment")

        return await self._call_ai(prompt)

    async def audit_project(
        self,
        project: Any,
        deployments: list[Any] | None = None,
    ) -> dict[str, Any]:
        """Audit a project configuration and recent deployments."""
        if not self.enabled:
            return {
                "enabled": False,
                "message": "AI audit is not enabled.",
            }

        context = self._build_project_context(project, deployments)
        prompt = self._build_audit_prompt(context, type="project")

        return await self._call_ai(prompt)

    async def audit_infra(
        self,
        nodes: list[Any] | None = None,
        stats: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Audit infrastructure health — nodes, containers, resources."""
        if not self.enabled:
            return {
                "enabled": False,
                "message": "AI audit is not enabled.",
            }

        context = self._build_infra_context(nodes, stats)
        prompt = self._build_audit_prompt(context, type="infrastructure")

        return await self._call_ai(prompt)

    async def suggest_fix(self, error: str, context: dict[str, Any]) -> dict[str, Any]:
        """Suggest a fix for a specific error."""
        if not self.enabled:
            return {"enabled": False, "message": "AI audit is not enabled."}

        prompt = f"""You are a DevOps expert. Analyze the following error and suggest a fix.

Error:
{error}

Context:
- Project: {context.get('project_name', 'unknown')}
- Branch: {context.get('branch', 'unknown')}
- Build command: {context.get('build_command', 'unknown')}
- Start command: {context.get('start_command', 'unknown')}
- Runner: {context.get('runner', 'unknown')}

Provide:
1. Root cause analysis (1-2 sentences)
2. Recommended fix (concrete steps)
3. Prevention tips (1-2 sentences)

Respond in JSON format:
{{"root_cause": "...", "fix": "...", "prevention": "..."}}"""

        return await self._call_ai(prompt)

    def _build_deployment_context(self, deployment: Any, logs: str | None) -> str:
        parts = [
            f"Deployment ID: {deployment.id}",
            f"Status: {deployment.status}",
            f"Conclusion: {deployment.conclusion}",
            f"Branch: {deployment.branch}",
            f"Commit: {deployment.commit_sha}",
            f"Trigger: {deployment.trigger}",
        ]
        if hasattr(deployment, 'project') and deployment.project:
            p = deployment.project
            parts.append(f"Project: {p.name}")
            parts.append(f"Runner: {p.config.get('runner', 'unknown')}")
            parts.append(f"Build command: {p.config.get('build_command', 'none')}")
            parts.append(f"Start command: {p.config.get('start_command', 'none')}")
            parts.append(f"Preset: {p.config.get('preset', 'none')}")
        if logs:
            parts.append(f"Recent logs:\n{logs[-3000:]}")
        if deployment.error:
            parts.append(f"Error: {deployment.error}")
        return "\n".join(parts)

    def _build_project_context(self, project: Any, deployments: list[Any] | None) -> str:
        parts = [
            f"Project: {project.name}",
            f"Repo: {project.repo_provider}/{project.repo_full_name}",
            f"Status: {project.status}",
            f"Hostname: {project.hostname}",
            f"Runner: {project.config.get('runner', 'unknown')}",
            f"Preset: {project.config.get('preset', 'none')}",
            f"Build command: {project.config.get('build_command', 'none')}",
            f"Start command: {project.config.get('start_command', 'none')}",
        ]
        if deployments:
            recent = deployments[:10]
            parts.append(f"\nRecent deployments ({len(recent)}):")
            for d in recent:
                parts.append(
                    f"  - {d.created_at}: {d.status}/{d.conclusion} "
                    f"branch={d.branch} trigger={d.trigger}"
                )
        return "\n".join(parts)

    def _build_infra_context(
        self, nodes: list[Any] | None, stats: dict[str, Any] | None
    ) -> str:
        parts = ["Infrastructure overview:"]
        if stats:
            for k, v in stats.items():
                parts.append(f"  {k}: {v}")
        if nodes:
            parts.append(f"\nNodes ({len(nodes)}):")
            for n in nodes:
                parts.append(f"  - {n.name}: {n.status} ({n.host})")
        return "\n".join(parts)

    def _build_audit_prompt(self, context: str, type: str = "deployment") -> str:
        return f"""You are a DevOps and infrastructure expert. Audit the following {type} and identify potential issues, risks, and improvements.

Context:
{context}

Provide your analysis in JSON format:
{{
  "issues": [
    {{"severity": "critical|warning|info", "category": "security|performance|reliability|config", "description": "...", "recommendation": "..."}}
  ],
  "summary": "Overall health assessment in 1-2 sentences",
  "score": 0-100
}}"""

    async def _call_ai(self, prompt: str) -> dict[str, Any]:
        """Call the AI API with a prompt."""
        if not self.api_key or not self.api_url:
            return {
                "enabled": True,
                "error": "AI API not configured. Set AI_CHAT_API_KEY and AI_CHAT_API_URL.",
            }

        try:
            async with httpx.AsyncClient(timeout=30) as client:
                resp = await client.post(
                    self.api_url,
                    headers={
                        "Authorization": f"Bearer {self.api_key}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": self.model,
                        "messages": [
                            {
                                "role": "system",
                                "content": "You are a DevOps expert assistant. Always respond in valid JSON.",
                            },
                            {"role": "user", "content": prompt},
                        ],
                        "temperature": 0.3,
                    },
                )
                resp.raise_for_status()
                data = resp.json()
                content = (
                    data.get("choices", [{}])[0]
                    .get("message", {})
                    .get("content", "")
                )
                return {"enabled": True, "analysis": content}
        except httpx.HTTPError as e:
            logger.error(f"AI audit API error: {e}")
            return {"enabled": True, "error": str(e)}
        except Exception as e:
            logger.error(f"AI audit error: {e}")
            return {"enabled": True, "error": str(e)}
