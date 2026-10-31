"""Apply already-verified Paddle refunds/disputes; never trust webhook payload alone.

Call only after a separate process has confirmed the adverse adjustment with
Paddle's API. This module does not fetch or validate provider adjustments.
"""
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.device import Device
from app.models.license import License
from app.models.purchase import LicensePurchase


class PaddleRefundReconciliationRequired(ValueError):
    """Paddle transaction needs human reconciliation before marking event handled."""



def revoke_verified_paddle_purchase(db: Session, transaction_id: str) -> str:
    """Revoke a verified adverse transaction, idempotently.

    A base-license transaction revokes the license and its active devices.
    An extra-slot transaction reverses one completed slot purchase, and
    revokes newest active devices exceeding the new limit.
    Unknown transactions are kept for later reconciliation, not acknowledged.
    """
    if not isinstance(transaction_id, str) or not transaction_id.startswith("txn_") or len(transaction_id) > 128:
        raise ValueError("invalid Paddle transaction ID")
    now = datetime.now(UTC)

    # Lock purchase first, then license: the same ordering as other grants
    # is not guaranteed; operators must serialize refund processing per order.
    purchase = db.scalar(select(LicensePurchase).where(
        LicensePurchase.provider_order_id == transaction_id,
    ).with_for_update())
    if purchase is not None:
        license_row = db.scalar(select(License).where(
            License.id == purchase.license_id,
            License.provider == "paddle",
        ).with_for_update())
        if license_row is None or purchase.type != "EXTRA_DEVICE":
            raise PaddleRefundReconciliationRequired("Paddle refund purchase record is inconsistent")
        if purchase.status == "REFUNDED":
            return "ALREADY_REVOKED"
        if purchase.status != "COMPLETED" or purchase.quantity != 1:
            raise PaddleRefundReconciliationRequired("Paddle extra-device purchase is not completed")
        purchase.status = "REFUNDED"
        license_row.extra_device_slots = max(0, license_row.extra_device_slots - 1)
        license_row.updated_at = now
        active = list(db.scalars(select(Device).where(
            Device.license_id == license_row.id, Device.status == "ACTIVE",
        ).order_by(Device.activated_at.desc())))
        for device in active[:max(0, len(active) - license_row.effective_device_limit)]:
            device.status = "REVOKED"
            device.deactivated_at = now
            device.last_seen_at = now
        db.commit()
        return "EXTRA_DEVICE_REVOKED"

    license_row = db.scalar(select(License).where(
        License.provider == "paddle",
        License.provider_order_id == transaction_id,
    ).with_for_update())
    if license_row is None:
        raise PaddleRefundReconciliationRequired("Paddle transaction has not been fulfilled locally")
    if license_row.status == "REFUNDED":
        return "ALREADY_REVOKED"
    if license_row.status not in {"ACTIVE", "PENDING"}:
        raise PaddleRefundReconciliationRequired("unexpected Paddle license state")
    license_row.status = "REFUNDED"
    license_row.updated_at = now
    for device in db.scalars(select(Device).where(
        Device.license_id == license_row.id, Device.status == "ACTIVE",
    )):
        device.status = "REVOKED"
        device.deactivated_at = now
        device.last_seen_at = now
    db.commit()
    return "LICENSE_REVOKED"
