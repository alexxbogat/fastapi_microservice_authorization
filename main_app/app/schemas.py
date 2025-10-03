from pydantic import BaseModel, SecretStr, Field, field_validator, ConfigDict
from decimal import Decimal
from datetime import datetime
from enum import Enum

from main_app.app.db.models import BlockReason


def _check_password(password: str) -> None:
    if not any(c.islower() for c in password):
        raise ValueError("Password must contain at least one lowercase letter")
    if not any(c.isupper() for c in password):
        raise ValueError("Password must contain at least one uppercase letter")
    if not any(c.isdigit() for c in password):
        raise ValueError("Password must contain at least one digit")
    if not any(not c.isalnum() for c in password):
        raise ValueError("Password must contain at least one special character")
    if any(c in '@\"\'<>' for c in password):
        raise ValueError('Password contains forbidden characters: @ " \' < >')


class ShowProfile(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user_id: int
    first_name: str | None = None
    last_name: str | None = None
    balance: Decimal


class UserChangePassword(BaseModel):
    old_password: SecretStr
    new_password: SecretStr = Field(max_length=24, min_length=8, examples=['A4578Text325_!'])

    @field_validator('new_password', mode='after')
    @classmethod
    def check_passwords_match(cls, value: SecretStr) -> SecretStr:
        _check_password(value.get_secret_value())
        return value


class ResponseModel(BaseModel):
    success: bool
    message: str
    data: dict | None = None
    access_token: str | None = None
    refresh_token: str | None = None


class BalanceWithdrawRequest(BaseModel):
    money: Decimal


class RoleEnum(str, Enum):
    user = 'user'
    admin = 'admin'


class UpdateUser(BaseModel):
    first_name: str | None = None
    last_name: str | None = None
    role: RoleEnum | None = None
    balance: Decimal | None = None

    @field_validator('balance')
    @classmethod
    def check_admin_balance(cls, v, info):
        if v is not None and info.data.get('role') == RoleEnum.admin and v > 0:
            raise ValueError('Admin cannot have positive balance')
        return v


class ShowUpdateUser(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user_id: int
    first_name: str
    last_name: str
    role: RoleEnum
    updated_at: datetime
    balance: Decimal


class UserSort(BaseModel):
    user_id: int | None = None
    first_name: str | None = None
    last_name: str | None = None
    is_blocked: bool | None = None
    sort_by: str = 'user_id'
    sort_type: str = 'asc'

    @field_validator('sort_by', mode='after')
    @classmethod
    def check_sort_by_match(cls, value: str) -> str:
        if value not in ('user_id', 'balance', 'last_activity_at'):
            raise ValueError(f"Cannot sort by {value}")
        return value.lower()

    @field_validator('sort_type', mode='after')
    @classmethod
    def check_sort_type_match(cls, value: str) -> str:
        if value not in ('asc', 'desc'):
            raise ValueError(f"Invalid sort type {value}")
        return value.lower()


class ShowProfileSort(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user_id: int
    first_name: str | None = None
    last_name: str | None = None
    updated_at: datetime | None = None
    role: RoleEnum
    balance: Decimal


class ProfileSortResponse(BaseModel):
    profiles: list[ShowProfileSort]


class BlockUser(BaseModel):
    """
    Schema for blocking or unblocking a user.

    Attributes:
        user_id (int): ID of the user to be blocked/unblocked.
        is_blocked (bool | None): Desired block status.
            - True → block user
            - False → unblock user
            - None → do not change current status
        blocked_timeout (int | None): Optional timeout after which the block will expire.
        block_reason (BlockReason): Reason for blocking (enum).
        update_blocked_timeout (bool): Whether to update the block timeout explicitly.
    """
    user_id: int = Field(gt=0)
    is_blocked: bool | None = None
    blocked_timeout: int | None = None
    block_reason: BlockReason
    update_blocked_timeout: bool = False

    @field_validator('blocked_timeout')
    @classmethod
    def check_blocked_timeout(cls, value: int | None) -> int | None:
        if value is not None and value < 0:
            raise ValueError('Blocked timeout cannot be negative')
        return value

    model_config = ConfigDict(from_attributes=True, use_enum_values=True)


class CreateProfileRequest(BaseModel):
    user_id: int


class NotificationProfileRequest(BaseModel):
    user_email: str
    msg: str


class ShowFilterProfile(BaseModel):
    user_id: int
    first_name: str | None = None
    last_name: str | None = None
    created_at: datetime
    updated_at: datetime | None = None
    last_activity_at: datetime | None = None
    is_blocked: bool | None = None
    blocked_timeout: int | None = None
    block_at: datetime | None = None
    role: RoleEnum
    balance: Decimal


class UserSortResponse(BaseModel):
    profiles: list[ShowFilterProfile]
