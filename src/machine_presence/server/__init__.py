"""HTTP server for Machine Presence SDK."""

from machine_presence.server.app import create_app

__all__ = ["create_app"]
