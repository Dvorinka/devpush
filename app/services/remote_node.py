"""Remote node management service."""

import logging
import aiodocker
from typing import Any

from config import get_settings

logger = logging.getLogger(__name__)


class RemoteNodeService:
    """Service for managing remote Docker nodes."""

    @staticmethod
    async def check_node_health(docker_url: str) -> bool:
        """Check if a remote Docker node is reachable."""
        try:
            async with aiodocker.Docker(url=docker_url) as client:
                info = await client.system.info()
                return info is not None
        except Exception as e:
            logger.warning(f"Remote node health check failed for {docker_url}: {e}")
            return False

    @staticmethod
    async def get_node_info(docker_url: str) -> dict[str, Any] | None:
        """Get Docker system info from a remote node."""
        try:
            async with aiodocker.Docker(url=docker_url) as client:
                info = await client.system.info()
                return {
                    "containers": info.get("Containers", 0),
                    "running": info.get("ContainersRunning", 0),
                    "paused": info.get("ContainersPaused", 0),
                    "stopped": info.get("ContainersStopped", 0),
                    "images": info.get("Images", 0),
                    "memory": info.get("MemTotal", 0),
                    "cpus": info.get("NCPU", 0),
                    "os": info.get("OperatingSystem", ""),
                    "architecture": info.get("Architecture", ""),
                    "kernel": info.get("KernelVersion", ""),
                    "docker_version": info.get("ServerVersion", ""),
                    "name": info.get("Name", ""),
                }
        except Exception as e:
            logger.error(f"Failed to get node info from {docker_url}: {e}")
            return None

    @staticmethod
    async def get_docker_url_for_project(project, settings) -> str:
        """Get the Docker URL for a project's assigned node, or the default."""
        if not project.remote_node_id:
            return settings.docker_host

        from db import AsyncSessionLocal
        from models import RemoteNode

        async with AsyncSessionLocal() as db:
            node = await db.get(RemoteNode, project.remote_node_id)
            if node and node.status == "online":
                return node.get_docker_url(settings)
            logger.warning(f"Remote node {project.remote_node_id} not available, falling back to local.")
            return settings.docker_host
