#!/bin/sh
set -e

exec uv run taskiq worker workers.broker:broker
