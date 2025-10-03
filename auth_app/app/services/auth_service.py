import logging
from datetime import datetime

from fastapi import Depends, HTTPException
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError
from pydantic import EmailStr
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from auth_app.app.db.models import User
from auth_app.app.services.security_service import hash_secret, verify_access_token
from auth_app.app.services.redis_service import get_redis
from auth_app.app.db.session import get_db_session

oauth2_scheme = OAuth2PasswordBearer(tokenUrl='/login')

logger = logging.getLogger()


class UserAlreadyExistsError(Exception):
    """Raised when trying to create a user with an existing email."""


async def get_current_user(token: str = Depends(oauth2_scheme),
                           redis=Depends(get_redis),
                           db: AsyncSession = Depends(get_db_session)) -> tuple:
    """
    Dependency: Extract and validate the current authenticated user from JWT.

    Args:
        token (str): Bearer token from the Authorization header.
        redis: Redis connection for token revocation checks.
        db (AsyncSession): Database session.

    Returns:
        tuple[User, dict]: The user instance and the decoded JWT payload.
    """
    try:
        payload = await verify_access_token(token, redis)
        user_id = payload.get('sub')
        if not user_id:
            logger.warning('Invalid token payload: "sub" is missing')
            raise HTTPException(status_code=401, detail='Invalid token payload')
        user = await get_user_by_id(user_id, db)
        if not user:
            logger.warning(f'User not found for ID: {user_id}')
            raise HTTPException(status_code=401, detail='User not found')
        logger.info(f'Authenticated user: User ID #{user_id}')
        return user, payload
    except JWTError as e:
        logger.error(f'JWT validation error: {e}')
        raise HTTPException(status_code=401, detail='Invalid token')


async def create_user(email: EmailStr, password: str, db: AsyncSession) -> User:
    """
    Create a new user with a hashed password.

    Args:
        email (EmailStr): The user's email address.
        password (str): The user's plain text password.
        db (AsyncSession): Database session (injected).

    Returns:
        User: The created user instance.
    """
    logger.info(f'Creating user with email: {email}')
    user = await get_user_by_email(email, db)
    hashed_str = await hash_secret(password)

    if user and not user.is_deleted:
        logger.warning(f'User creation failed — already exists: {email}')
        raise UserAlreadyExistsError('User with this email already exists')
    if user and user.is_deleted:
        user.password = hashed_str
        user.updated_at = datetime.now()
    else:
        user = User(email=str(email), password=hashed_str)
    db.add(user)
    try:
        await db.commit()
        await db.refresh(user)
        logger.info(f'User created: {email}')
        return user
    except SQLAlchemyError as e:
        await db.rollback()
        logger.error(f'DB error while creating user {email}: {e}')
        raise


async def get_user_by_email(email: EmailStr, db: AsyncSession) -> User | None:
    """
    Retrieve a user by email.

    Args:
        email (EmailStr): The email address to search for.
        db (AsyncSession): Database session (injected).

    Returns:
        User | None: The user instance if found, otherwise None.
    """
    result = await db.execute(select(User).where(User.email == email))
    return result.scalar_one_or_none()


async def get_user_by_id(user_id: str, db: AsyncSession) -> User | None:
    """
    Retrieve a user by id.

    Args:
        user_id (str): The id to search for.
        db (AsyncSession): Database session (injected).

    Returns:
        User | None: The user instance if found, otherwise None.
    """
    result = await db.execute(select(User).where(User.id == int(user_id)))
    return result.scalar_one_or_none()


async def set_user_activity(user: User, db: AsyncSession, is_online: bool) -> User:
    """
    Update their last activity timestamp.

    Args:
        user (User): The user instance to update.
        db (AsyncSession): Database session (injected).
        is_online (bool): True to mark user as online, False to mark as offline.

    Returns:
        User: The updated user instance.
    """
    user.last_activity_at = datetime.now()
    db.add(user)
    try:
        await db.commit()
        await db.refresh(user)
        return user
    except SQLAlchemyError as e:
        await db.rollback()
        logger.error(f'DB error while setting activity for {user.email}: {e}')
        raise


async def set_user_online(user: User, db: AsyncSession):
    """Mark a user as online and update their last activity timestamp."""
    return await set_user_activity(user, db, is_online=True)


async def set_user_offline(user: User, db: AsyncSession):
    """Mark a user as offline and update their last activity timestamp."""
    return await set_user_activity(user, db, is_online=False)
