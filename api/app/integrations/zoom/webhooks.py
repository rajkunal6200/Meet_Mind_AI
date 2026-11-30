"""
Zoom Webhook Verification & Challenge-Response (CRC) validation.
Protects against forgery, tampering, and replay attacks.
"""

import hashlib
import hmac
import time
from typing import Any

from app.core.config import settings
from app.integrations.exceptions import WebhookVerificationError


class ZoomWebhookVerifier:
    """Verifies Zoom webhooks using HMAC-SHA256 and handles URL validation (CRC)."""

    def __init__(self, secret_token: str | None = None):
        self.secret_token = secret_token or settings.ZOOM_WEBHOOK_SECRET_TOKEN

    def handle_crc_challenge(self, payload: dict[str, Any]) -> dict[str, str] | None:
        """
        Handles Zoom endpoint.url_validation CRC challenge.
        Zoom sends a plainToken; the app must return plainToken + encryptedToken (HMAC-SHA256).
        """
        if payload.get("event") == "endpoint.url_validation":
            plain_token = payload.get("payload", {}).get("plainToken")
            if plain_token and self.secret_token:
                encrypted_token = hmac.new(
                    self.secret_token.encode("utf-8"),
                    plain_token.encode("utf-8"),
                    hashlib.sha256,
                ).hexdigest()
                return {
                    "plainToken": plain_token,
                    "encryptedToken": encrypted_token,
                }
        return None

    def verify_signature(self, headers: dict[str, str], body_bytes: bytes) -> bool:
        """
        Verifies the x-zm-signature header using HMAC-SHA256.
        Enforces replay protection within a 5-minute (300 seconds) window.
        """
        if not self.secret_token:
            return False

        # Normalize header keys to lowercase
        headers_lower = {k.lower(): v for k, v in headers.items()}
        signature_header = headers_lower.get("x-zm-signature")
        timestamp_str = headers_lower.get("x-zm-request-timestamp")

        if not signature_header or not timestamp_str:
            return False

        # Replay protection check
        try:
            req_timestamp = int(timestamp_str)
            now = int(time.time())
            if abs(now - req_timestamp) > 300:  # 5 minutes
                return False
        except (ValueError, TypeError):
            return False

        # Compute expected signature: v0={hex_hash}
        message = f"v0:{timestamp_str}:{body_bytes.decode('utf-8', errors='replace')}"
        expected_hash = hmac.new(
            self.secret_token.encode("utf-8"),
            message.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        expected_signature = f"v0={expected_hash}"

        return hmac.compare_digest(signature_header, expected_signature)
