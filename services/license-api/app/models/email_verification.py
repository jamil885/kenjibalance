import uuid
from datetime import datetime

from sqlalchemy import DateTime, Integer, LargeBinary, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class EmailVerification(Base):
    __tablename__ = "email_verifications"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email_hash: Mapped[bytes] = mapped_column(LargeBinary(32), nullable=False, index=True)
    device_hash: Mapped[bytes] = mapped_column(LargeBinary(32), nullable=False, index=True)
    otp_hash: Mapped[bytes] = mapped_column(LargeBinary(32), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
