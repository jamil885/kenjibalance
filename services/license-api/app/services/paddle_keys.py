"""Generate opaque KenjiBalance-owned license keys for Paddle purchases.

This module does not issue licenses, alter the database, or process webhooks.
"""
import secrets


def generate_license_key() -> str:
    """Return a high-entropy, URL-safe key prefixed for KenjiBalance."""
    return "KB-" + secrets.token_urlsafe(32)
