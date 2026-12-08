"""Lazy MongoDB connection helpers for server-side features.

Credentials are intentionally read only from deployment environment variables;
this module never logs or embeds a connection string.
"""

import os
from functools import lru_cache


def _uri():
    """Resolve the complete connection string from the deployment environment."""
    value = os.environ.get("MONGODB_URI", "").strip()
    if value:
        return value
    raise RuntimeError("MongoDB is not configured. Set the MONGODB_URI environment variable.")


@lru_cache(maxsize=1)
def client():
    try:
        from pymongo import MongoClient
    except ImportError as error:
        raise RuntimeError("MongoDB support is not installed on the server.") from error
    return MongoClient(
        _uri(),
        appname="Gen3DModel",
        connectTimeoutMS=3000,
        serverSelectionTimeoutMS=3000,
    )


def database(name=None):
    """Return the configured database without contacting MongoDB eagerly."""
    database_name = (name or os.environ.get("MONGODB_DATABASE", "Gen3DModel")).strip()
    if not database_name:
        raise RuntimeError("MONGODB_DATABASE is empty.")
    return client()[database_name]


def ping():
    """Verify connectivity; returns True or raises a useful RuntimeError."""
    try:
        client().admin.command("ping")
    except Exception as error:
        raise RuntimeError("MongoDB is unavailable.") from error
    return True
