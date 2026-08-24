import asyncio
import logging
import os
import shutil
import sqlite3
import secrets
from pathlib import Path

import aiodocker
from sqlalchemy import select, delete

from config import get_settings
from db import AsyncSessionLocal
from models import Storage, StorageProject, utc_now

logger = logging.getLogger(__name__)

STORAGE_NETWORK_PREFIX = "devpush_storage_"


def _storage_engine(storage: Storage) -> str:
    return (storage.config or {}).get("engine", "sqlite")


def _storage_container_name(storage: Storage) -> str:
    return f"storage-{storage.id[:12]}"


def _storage_network_name(storage: Storage) -> str:
    return f"{STORAGE_NETWORK_PREFIX}{storage.id[:12]}"


async def provision_storage(ctx, resource_id: str):
    log_prefix = f"[ProvisionStorage:{resource_id}]"
    logger.info(f"{log_prefix} Starting storage provisioning")
    settings = get_settings()

    async with AsyncSessionLocal() as db:
        storage = (
            await db.execute(select(Storage).where(Storage.id == resource_id))
        ).scalar_one_or_none()
        if not storage:
            logger.error(f"{log_prefix} Storage not found")
            return

        try:
            if storage.type == "database":
                engine = _storage_engine(storage)
                if engine == "sqlite":
                    await asyncio.to_thread(_ensure_database_path, settings, storage)
                elif engine in ("postgres", "mongodb"):
                    await _provision_docker_database(settings, storage, engine)
                else:
                    raise ValueError(f"Unsupported database engine: {engine}")
            elif storage.type == "volume":
                await asyncio.to_thread(_ensure_volume_path, settings, storage)
            elif storage.type == "kv":
                await _provision_docker_kv(settings, storage)
            else:
                logger.error(f"{log_prefix} Unsupported storage type: {storage.type}")
                return

            storage.status = "active"
            storage.error = None
            storage.updated_at = utc_now()
            await db.commit()
            logger.info(f"{log_prefix} Storage provisioned")
        except Exception as exc:
            storage.error = {
                "stage": f"provision_{storage.type}",
                "message": str(exc),
                "last_attempt_at": utc_now().isoformat(),
            }
            storage.updated_at = utc_now()
            await db.commit()
            logger.error(f"{log_prefix} Provisioning failed: {exc}", exc_info=True)
            raise


async def deprovision_storage(ctx, resource_id: str):
    log_prefix = f"[DeprovisionStorage:{resource_id}]"
    logger.info(f"{log_prefix} Starting storage deprovisioning")
    settings = get_settings()

    async with AsyncSessionLocal() as db:
        storage = (
            await db.execute(select(Storage).where(Storage.id == resource_id))
        ).scalar_one_or_none()
        if not storage:
            logger.error(f"{log_prefix} Storage not found")
            return

        try:
            if storage.type == "database":
                engine = _storage_engine(storage)
                if engine == "sqlite":
                    await asyncio.to_thread(_remove_database_path, settings, storage)
                elif engine in ("postgres", "mongodb"):
                    await _deprovision_docker_storage(settings, storage)
                else:
                    await asyncio.to_thread(_remove_database_path, settings, storage)
            elif storage.type == "volume":
                await asyncio.to_thread(_remove_volume_path, settings, storage)
            elif storage.type == "kv":
                await _deprovision_docker_storage(settings, storage)
            else:
                logger.error(f"{log_prefix} Unsupported storage type: {storage.type}")
                return

            await db.execute(
                delete(StorageProject).where(StorageProject.storage_id == storage.id)
            )
            await db.execute(delete(Storage).where(Storage.id == storage.id))
            await db.commit()
            logger.info(f"{log_prefix} Storage deprovisioned")
        except Exception as exc:
            storage.error = {
                "stage": f"deprovision_{storage.type}",
                "message": str(exc),
                "last_attempt_at": utc_now().isoformat(),
            }
            storage.updated_at = utc_now()
            await db.commit()
            logger.error(f"{log_prefix} Deprovisioning failed: {exc}", exc_info=True)
            raise


async def reset_storage(ctx, resource_id: str):
    log_prefix = f"[ResetStorage:{resource_id}]"
    logger.info(f"{log_prefix} Starting storage reset")
    settings = get_settings()

    async with AsyncSessionLocal() as db:
        storage = (
            await db.execute(select(Storage).where(Storage.id == resource_id))
        ).scalar_one_or_none()
        if not storage:
            logger.error(f"{log_prefix} Storage not found")
            return

        try:
            storage.status = "resetting"
            storage.error = None
            storage.updated_at = utc_now()
            await db.commit()
            if storage.type == "database":
                engine = _storage_engine(storage)
                if engine == "sqlite":
                    await asyncio.to_thread(_reset_database_path, settings, storage)
                elif engine in ("postgres", "mongodb"):
                    await _reset_docker_storage(settings, storage, engine)
                else:
                    await asyncio.to_thread(_reset_database_path, settings, storage)
            elif storage.type == "volume":
                await asyncio.to_thread(_reset_volume_path, settings, storage)
            elif storage.type == "kv":
                await _reset_docker_storage(settings, storage, "redis")
            else:
                logger.error(f"{log_prefix} Unsupported storage type: {storage.type}")
                return

            storage.status = "active"
            storage.error = None
            storage.updated_at = utc_now()
            await db.commit()
            logger.info(f"{log_prefix} Storage reset")
        except Exception as exc:
            storage.status = "error"
            storage.error = {
                "stage": f"reset_{storage.type}",
                "message": str(exc),
                "last_attempt_at": utc_now().isoformat(),
            }
            storage.updated_at = utc_now()
            await db.commit()
            logger.error(f"{log_prefix} Reset failed: {exc}", exc_info=True)
            raise


async def _provision_docker_database(
    settings, storage: Storage, engine: str
) -> None:
    container_name = _storage_container_name(storage)
    network_name = _storage_network_name(storage)
    password = secrets.token_urlsafe(24)

    image_map = {
        "postgres": "postgres:16-alpine",
        "mongodb": "mongo:7",
    }
    image = image_map.get(engine)
    if not image:
        raise ValueError(f"Unsupported database engine: {engine}")

    env_map = {
        "postgres": {
            "POSTGRES_USER": "devpush",
            "POSTGRES_PASSWORD": password,
            "POSTGRES_DB": storage.name,
        },
        "mongodb": {
            "MONGO_INITDB_ROOT_USERNAME": "devpush",
            "MONGO_INITDB_ROOT_PASSWORD": password,
            "MONGO_INITDB_DATABASE": storage.name,
        },
    }

    data_dir = (
        Path(settings.data_dir) / "storage" / storage.team_id / "database" / storage.name
    )
    data_dir.mkdir(parents=True, exist_ok=True)
    _apply_storage_permissions(settings, data_dir)

    async with aiodocker.Docker(url=settings.docker_host) as docker:
        try:
            await docker.networks.create(
                {"Name": network_name, "CheckDuplicate": True}
            )
        except aiodocker.DockerError:
            pass

        try:
            container = await docker.containers.create_or_replace(
                name=container_name,
                config={
                    "Image": image,
                    "Env": [f"{k}={v}" for k, v in env_map[engine].items()],
                    "Labels": {
                        "devpush.storage_id": storage.id,
                        "devpush.storage_type": "database",
                        "devpush.storage_engine": engine,
                        "devpush.team_id": storage.team_id,
                    },
                    "HostConfig": {
                        "Binds": [f"{data_dir}:/data"],
                        "RestartPolicy": {"Name": "unless-stopped"},
                    },
                },
            )
            await container.start()
        except aiodocker.DockerError as exc:
            raise Exception(f"Failed to start {engine} container: {exc}")

    storage.config = {
        **(storage.config or {}),
        "engine": engine,
        "container_name": container_name,
        "network_name": network_name,
        "host": container_name,
        "port": 5432 if engine == "postgres" else 27017,
        "username": "devpush",
        "password": password,
        "database": storage.name,
    }


async def _provision_docker_kv(settings, storage: Storage) -> None:
    container_name = _storage_container_name(storage)
    network_name = _storage_network_name(storage)
    password = secrets.token_urlsafe(24)

    data_dir = (
        Path(settings.data_dir) / "storage" / storage.team_id / "kv" / storage.name
    )
    data_dir.mkdir(parents=True, exist_ok=True)
    _apply_storage_permissions(settings, data_dir)

    async with aiodocker.Docker(url=settings.docker_host) as docker:
        try:
            await docker.networks.create(
                {"Name": network_name, "CheckDuplicate": True}
            )
        except aiodocker.DockerError:
            pass

        try:
            container = await docker.containers.create_or_replace(
                name=container_name,
                config={
                    "Image": "redis:7-alpine",
                    "Cmd": ["redis-server", "--requirepass", password],
                    "Labels": {
                        "devpush.storage_id": storage.id,
                        "devpush.storage_type": "kv",
                        "devpush.storage_engine": "redis",
                        "devpush.team_id": storage.team_id,
                    },
                    "HostConfig": {
                        "Binds": [f"{data_dir}:/data"],
                        "RestartPolicy": {"Name": "unless-stopped"},
                    },
                },
            )
            await container.start()
        except aiodocker.DockerError as exc:
            raise Exception(f"Failed to start Redis container: {exc}")

    storage.config = {
        **(storage.config or {}),
        "engine": "redis",
        "container_name": container_name,
        "network_name": network_name,
        "host": container_name,
        "port": 6379,
        "password": password,
    }


async def _deprovision_docker_storage(settings, storage: Storage) -> None:
    container_name = _storage_container_name(storage)
    network_name = _storage_network_name(storage)

    async with aiodocker.Docker(url=settings.docker_host) as docker:
        try:
            container = await docker.containers.get(container_name)
            await container.stop()
            await container.delete(force=True)
        except aiodocker.DockerError:
            pass

        try:
            network = await docker.networks.get(network_name)
            await network.delete()
        except aiodocker.DockerError:
            pass

    engine = _storage_engine(storage)
    type_dir = "database" if storage.type == "database" else "kv"
    data_dir = (
        Path(settings.data_dir) / "storage" / storage.team_id / type_dir / storage.name
    )
    if data_dir.exists():
        shutil.rmtree(data_dir)


async def _reset_docker_storage(settings, storage: Storage, engine: str) -> None:
    await _deprovision_docker_storage(settings, storage)
    if storage.type == "database":
        await _provision_docker_database(settings, storage, engine)
    elif storage.type == "kv":
        await _provision_docker_kv(settings, storage)


def _ensure_database_path(settings, storage: Storage) -> None:
    base_dir = (
        Path(settings.data_dir)
        / "storage"
        / storage.team_id
        / "database"
        / storage.name
    )
    db_path = base_dir / "db.sqlite"

    base_dir.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    try:
        conn.execute("PRAGMA journal_mode=WAL;")
    finally:
        conn.close()
    _apply_storage_permissions(settings, base_dir, db_path)


def _ensure_volume_path(settings, storage: Storage) -> None:
    base_dir = (
        Path(settings.data_dir) / "storage" / storage.team_id / "volume" / storage.name
    )
    base_dir.mkdir(parents=True, exist_ok=True)
    _apply_storage_permissions(settings, base_dir)


def _remove_database_path(settings, storage: Storage) -> None:
    base_dir = (
        Path(settings.data_dir)
        / "storage"
        / storage.team_id
        / "database"
        / storage.name
    )
    if base_dir.exists():
        shutil.rmtree(base_dir)


def _remove_volume_path(settings, storage: Storage) -> None:
    base_dir = (
        Path(settings.data_dir) / "storage" / storage.team_id / "volume" / storage.name
    )
    if base_dir.exists():
        shutil.rmtree(base_dir)


def _reset_database_path(settings, storage: Storage) -> None:
    base_dir = (
        Path(settings.data_dir)
        / "storage"
        / storage.team_id
        / "database"
        / storage.name
    )
    if base_dir.exists():
        shutil.rmtree(base_dir)
    _ensure_database_path(settings, storage)


def _reset_volume_path(settings, storage: Storage) -> None:
    base_dir = (
        Path(settings.data_dir) / "storage" / storage.team_id / "volume" / storage.name
    )
    base_dir.mkdir(parents=True, exist_ok=True)
    for entry in base_dir.iterdir():
        if entry.is_dir():
            shutil.rmtree(entry)
        else:
            entry.unlink()
    _apply_storage_permissions(settings, base_dir)


def _apply_storage_permissions(
    settings, base_dir: Path, db_path: Path | None = None
) -> None:
    uid = int(settings.service_uid)
    gid = int(settings.service_gid)
    try:
        os.chown(base_dir, uid, gid)
        os.chmod(base_dir, 0o775)
        if db_path and db_path.exists():
            os.chown(db_path, uid, gid)
            os.chmod(db_path, 0o664)
    except Exception as exc:
        logger.warning("Failed to set storage permissions: %s", exc)
