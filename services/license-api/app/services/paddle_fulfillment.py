"""Verified Paddle checkout -> pending local license (no customer delivery yet).

This service deliberately does NOT subscribe to simulator events and does NOT
activate licenses. Webhook wiring, refund checks, and delivery are separate steps.
"""
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import Settings
from app.models.license import License
from app.services.paddle_issuance import create_pending_paddle_license
from app.services.paddle_verification import PaddleVerificationClient


class PaddleFulfillment:
    def __init__(self, db: Session, settings: Settings, verifier: PaddleVerificationClient):
        self.db = db
        self.settings = settings
        self.verifier = verifier

    def stage_purchase(self, transaction_id: str) -> tuple[License, bool]:
        """Stage one transaction once after Paddle API confirms its payment.

        Returns (license row, created). No plaintext key leaves this service.
        No database changes for unverified transactions.
        """
        verified_id, email = self.verifier.verify_main_purchase(transaction_id)
        if verified_id != transaction_id:
            raise ValueError("verified transaction mismatch")
        row = self.db.scalar(select(License).where(
            License.provider == "paddle", License.provider_order_id == verified_id,
        ))
        if row is not None:
            return row, False
        if not self.settings.license_key_pepper or not self.settings.license_encryption_key:
            raise ValueError("local license secrets are not configured")
        try:
            row, _unused_key = create_pending_paddle_license(
                self.db, transaction_id=verified_id, email=email,
                email_pepper=self.settings.email_hash_pepper,
                license_pepper=self.settings.license_key_pepper,
                encryption_key=self.settings.license_encryption_key,
            )
            self.db.commit()
        except IntegrityError:
            self.db.rollback()
            row = self.db.scalar(select(License).where(
                License.provider == "paddle", License.provider_order_id == verified_id,
            ))
            if row is None:
                raise
            return row, False
        return row, True
