"""Taskiq worker configuration.

Tasks and startup event handlers are registered in workers/broker.py.
This module exists for backwards compatibility — the worker entrypoint
is `taskiq worker workers.broker:broker`.

To run the worker:
    taskiq worker workers.broker:broker
"""

# Importing broker triggers all task registrations and event handler setup.
from workers.broker import broker  # noqa: F401
