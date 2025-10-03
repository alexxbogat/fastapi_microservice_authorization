import enum
from datetime import datetime

from sqlalchemy import String, DateTime, func, Boolean, Integer
from sqlalchemy.dialects.postgresql import ENUM
from sqlalchemy.ext.asyncio import AsyncAttrs
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, validates


class BlockReason(enum.Enum):
    SPAM = 'Spam'
    WITHOUT_REASON = 'Without reason'
    ADMIN_REASON = 'By decision of the administrator'
    SUSPICIOUS = 'Suspicious activity'


class Base(AsyncAttrs, DeclarativeBase):
    pass


class User(Base):
    __tablename__ = 'users'

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String, nullable=False, index=True, unique=True)
    password: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_activity_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                       server_default=func.now(),
                                                       onupdate=func.now())
    is_blocked: Mapped[bool] = mapped_column(Boolean, default=False)
    blocked_timeout: Mapped[int | None] = mapped_column(Integer, default=None)
    block_reason: Mapped[BlockReason] = mapped_column(ENUM(BlockReason,
                                                           name='block_reason',
                                                           values_callable=lambda x: [e.value for e in x]),
                                                      nullable=False,
                                                      default=BlockReason.WITHOUT_REASON.value)
    block_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=True)
    is_deleted: Mapped[bool | None] = mapped_column(Boolean, default=None)

    @validates('blocked_timeout')
    def validate_blocked_timeout(self, key, value):
        if value is not None and value < 0:
            raise ValueError('Blocked timeout cannot be negative')
        return value
