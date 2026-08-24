"""Cloudflare Tunnel container management via Docker API.

Manages cloudflared containers that establish outbound tunnels to
Cloudflare's network. Each CloudflareConnection gets its own cloudflared
container connected to the default network, routing traffic to Traefik.
"""

import logging

import aiodocker

from config import Settings

logger = logging.getLogger(__name__)

CLOUDFLARED_IMAGE = "cloudflare/cloudflared:latest"
CLOUDFLARED_NETWORK = "devpush_default"
TRAEFIK_URL = "http://traefik:80"


class TunnelService:
    """Manages cloudflared Docker containers for Cloudflare Tunnels."""

    def __init__(self, settings: Settings):
        self.settings = settings

    async def start_tunnel_container(
        self,
        tunnel_token: str,
        tunnel_name: str,
        team_id: str,
    ) -> str | None:
        """Start a cloudflared container for the given tunnel.

        Returns the container ID, or None on failure.
        """
        container_name = f"cloudflared-{team_id}"

        try:
            async with aiodocker.Docker(url=self.settings.docker_host) as docker:
                # Remove existing container with same name if present
                try:
                    old = await docker.containers.get(container_name)
                    await old.stop()
                    await old.delete()
                except aiodocker.DockerError:
                    pass

                container = await docker.containers.create(
                    {
                        "Image": CLOUDFLARED_IMAGE,
                        "Cmd": ["tunnel", "run", "--token", tunnel_token],
                        "Name": container_name,
                        "RestartPolicy": {"Name": "always"},
                        "HostConfig": {
                            "NetworkMode": CLOUDFLARED_NETWORK,
                            "RestartPolicy": {"Name": "always"},
                        },
                        "Labels": {
                            "devpush.managed": "true",
                            "devpush.type": "cloudflared",
                            "devpush.team_id": team_id,
                            "devpush.tunnel_name": tunnel_name,
                        },
                    }
                )
                await container.start()
                container_id = container._id
                logger.info(f"Started cloudflared container {container_name} (id={container_id})")
                return container_id
        except Exception as e:
            logger.error(f"Failed to start cloudflared container: {e}")
            return None

    async def stop_tunnel_container(self, team_id: str) -> bool:
        """Stop and remove the cloudflared container for a team."""
        container_name = f"cloudflared-{team_id}"

        try:
            async with aiodocker.Docker(url=self.settings.docker_host) as docker:
                try:
                    container = await docker.containers.get(container_name)
                    await container.stop()
                    await container.delete()
                    logger.info(f"Removed cloudflared container {container_name}")
                    return True
                except aiodocker.DockerError as e:
                    if e.status == 404:
                        return True
                    logger.error(f"Failed to stop cloudflared container: {e}")
                    return False
        except Exception as e:
            logger.error(f"Failed to connect to Docker: {e}")
            return False

    async def get_tunnel_container_status(self, team_id: str) -> str:
        """Get the status of the cloudflared container for a team."""
        container_name = f"cloudflared-{team_id}"

        try:
            async with aiodocker.Docker(url=self.settings.docker_host) as docker:
                try:
                    container = await docker.containers.get(container_name)
                    info = await container.show()
                    return info.get("State", {}).get("Status", "unknown")
                except aiodocker.DockerError:
                    return "not_found"
        except Exception:
            return "error"

    async def restart_tunnel_container(self, team_id: str, tunnel_token: str, tunnel_name: str) -> str | None:
        """Restart the cloudflared container (e.g., after token change)."""
        await self.stop_tunnel_container(team_id)
        return await self.start_tunnel_container(tunnel_token, tunnel_name, team_id)
