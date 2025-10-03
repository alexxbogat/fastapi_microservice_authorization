import enum
from datetime import datetime
from decimal import Decimal

from sqlalchemy import String, DateTime, func, Numeric, CheckConstraint
from sqlalchemy.dialects.postgresql import ENUM
from sqlalchemy.ext.asyncio import AsyncAttrs
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, validates


class Role(enum.Enum):
    USER = 'user'
    ADMIN = 'admin'


class BlockReason(enum.Enum):
    SPAM = 'Spam'
    WITHOUT_REASON = 'Without reason'
    ADMIN_REASON = 'By decision of the administrator'
    SUSPICIOUS = 'Suspicious activity'


class Base(AsyncAttrs, DeclarativeBase):
    pass


class Profile(Base):
    __tablename__ = 'profiles'

    user_id: Mapped[int] = mapped_column(primary_key=True)
    first_name: Mapped[str | None] = mapped_column(String(30), default=None)
    last_name: Mapped[str | None] = mapped_column(String(30), default=None)
    role: Mapped[Role] = mapped_column(ENUM(Role, name='role', values_callable=lambda x: [e.value for e in x]),
                                       nullable=False,
                                       default=Role.USER.value)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True),
                                                        default=None,
                                                        onupdate=func.now())
    balance: Mapped[Decimal] = mapped_column(Numeric(precision=10, scale=2), default=0.00)

    __table_args__ = (
        CheckConstraint('balance >= 0.00'),
    )

    @validates('balance')
    def validate_balance(self, key, value):
        if value < 0:
            raise ValueError('Balance cannot be negative')
        return value
