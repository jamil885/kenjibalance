import uuid
from datetime import datetime

from sqlalchemy import DateTime, Integer, LargeBinary, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class License(Base):
    __tablename__ = "licenses"
    __table_args__ = (
        UniqueConstraint("provider_license_id", name="uq_licenses_provider_license_id"),
        UniqueConstraint("provider_order_id", name="uq_licenses_provider_order_id"),
        UniqueConstraint("license_key_hash", name="uq_licenses_license_key_hash"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    provider: Mapped[str] = mapped_column(String(32), nullable=False, default="lemonsqueezy")
    provider_license_id: Mapped[str] = mapped_column(String(128), nullable=False)
    provider_order_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    provider_license_key_ciphertext: Mapped[str] = mapped_column(String(1024), nullable=False)
    license_key_hash: Mapped[bytes] = mapped_column(LargeBinary(32), nullable=False)
    email_hash: Mapped[bytes] = mapped_column(LargeBinary(32), nullable=False, index=True)
    product: Mapped[str] = mapped_column(String(64), nullable=False, default="kenjibalance")
    generation: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    base_device_limit: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    extra_device_slots: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="ACTIVE")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    @property
    def effective_device_limit(self) -> int:
        return self.base_device_limit + self.extra_device_slots
