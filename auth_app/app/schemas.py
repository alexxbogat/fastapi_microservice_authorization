from datetime import datetime
from pydantic import BaseModel, EmailStr, SecretStr, Field, field_validator, ConfigDict

from auth_app.app.db.models import BlockReason


def _check_password(password: str) -> None:
    if not any(c.islower() for c in password):
        raise ValueError('Password must contain at least one lowercase letter')
    if not any(c.isupper() for c in password):
        raise ValueError('Password must contain at least one uppercase letter')
    if not any(c.isdigit() for c in password):
        raise ValueError('Password must contain at least one digit')
    if not any(not c.isalnum() for c in password):
        raise ValueError('Password must contain at least one special character')
    if any(c in '@\"\'<>' for c in password):
        raise ValueError('Password contains forbidden characters: @ " \' < >')


class CreateUser(BaseModel):
    email: EmailStr
    password: SecretStr = Field(max_length=24, min_length=8, examples=['A4578Text325_!'])

    @field_validator('password', mode='after')
    @classmethod
    def check_passwords_match(cls, value: SecretStr) -> SecretStr:
        _check_password(value.get_secret_value())
        return value


class ShowUser(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: EmailStr


class LoginUser(BaseModel):
    email: EmailStr
    password: SecretStr = Field(max_length=24, min_length=8)


class ResponseModel(BaseModel):
    success: bool
    message: str
    data: dict | None = None
    access_token: str | None = None
    refresh_token: str | None = None


class TokenRequestModel(BaseModel):
    token: str


class UserChangePassword(BaseModel):
    old_password: SecretStr
    new_password: SecretStr = Field(max_length=24, min_length=8, examples=['A4578Text325_!'])

    @field_validator('new_password', mode='after')
    @classmethod
    def check_passwords_match(cls, value: SecretStr) -> SecretStr:
        _check_password(value.get_secret_value())
        return value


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


class UserIDResponse(BaseModel):
    users: list
    data: list | None = None


class IDResponse(BaseModel):
    id: int


class UserSort(BaseModel):
    user_id: list | None = None
    is_blocked: bool | None = None
    sort_by: str | None = None
    sort_type: str | None = None


class ShowFilterUsers(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    created_at: datetime
    last_activity_at: datetime | None = None
    is_blocked: bool | None = None
    blocked_timeout: int | None = None
    block_at: datetime | None = None


class UserSortResponse(BaseModel):
    users: list[ShowFilterUsers]
