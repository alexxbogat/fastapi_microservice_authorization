import logging
from datetime import datetime, timezone

import aiohttp
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from auth_app.app.db.models import User
from auth_app.app.schemas import BlockUser
from auth_app.app.services.security_service import create_service_token
from auth_app.settings import INTERNAL_MAIN_APP_HOST

logger = logging.getLogger()


async def change_password(user_email: str,
                          new_password: str,
                          db: AsyncSession) -> User | None:
    """
    Update a user's password.

    Args:
        user_email (str): The email address of the user.
        new_password (str): The new hashed password to set.
        db (AsyncSession): Database session (injected).

    Returns:
        User | None: The updated user instance if found, otherwise None.
    """
    logger.info(f'Changing password for: {user_email}')
    res = await db.execute(select(User).where(User.email == user_email))
    user = res.scalar_one_or_none()
    if not user:
        logger.warning(f'User not found for password change: {user_email}')
        return None
    user.password = new_password
    db.add(user)
    try:
        await db.commit()
        await db.refresh(user)
        logger.info(f'Password changed for: {user_email}')
        return user
    except SQLAlchemyError as e:
        await db.rollback()
        logger.error(f'DB error while changing password for {user_email}: {e}')
        raise


async def get_user_or_404(user_id: int,
                          db: AsyncSession) -> User:
    """
    Retrieve a user by ID from the database.

    Args:
        user_id (int): ID of the user to retrieve.
        db (AsyncSession): Active SQLAlchemy async database session.

    Returns:
        User: The user instance retrieved from the database.
    """
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        logger.warning(f'User with ID {user_id} not found')
        raise HTTPException(status_code=404, detail='User not found')
    return user


def validate_block_action(user: User,
                          block_status: bool | None):
    """
    Validate whether the current admin can change the block status of a user.

    Args:
        user (User): The target user whose block status is being changed.
        block_status (bool | None): The new block status intended for the user.
    """
    if block_status is not None and user.is_blocked == block_status:
        logger.info(f'Admin attempted to set same block status for user {user.email}')
        raise HTTPException(status_code=400, detail='User already has this block status')


async def change_block_status(data: BlockUser,
                              current_admin: User,
                              db: AsyncSession) -> User:
    """
    Change the block status of a specific user.

    Args:
        data (BlockUser): Pydantic schema with `user_id` and `is_blocked`.
        current_admin (User): The admin performing the action.
        db (AsyncSession): Active database session.

    Returns:
        User: Updated user instance with new block status.
    """
    user = await get_user_or_404(data.user_id, db)
    validate_block_action(user, data.is_blocked)
    if data.is_blocked is not None:
        user.is_blocked = data.is_blocked
    if data.update_blocked_timeout:
        user.blocked_timeout = data.blocked_timeout
    elif data.blocked_timeout and user.blocked_timeout != None:
        days_passed = (datetime.now(timezone.utc) - user.block_at).days
        user.blocked_timeout = user.blocked_timeout - days_passed + data.blocked_timeout
    else:
        user.blocked_timeout = data.blocked_timeout
    user.block_reason = data.block_reason
    user.block_at = datetime.now()
    db.add(user)
    try:
        await db.commit()
        await db.refresh(user)
        if user.is_blocked and data.blocked_timeout != None:
            try:
                async with aiohttp.ClientSession() as session:
                    service_token = create_service_token()
                    headers = {'X-Service-Token': service_token}
                    await session.post(f'{INTERNAL_MAIN_APP_HOST}/service/user/task-unblock',
                                       json={
                                           'user_id': user.id,
                                           'block_at': str(user.block_at),
                                           'blocked_timeout': data.blocked_timeout
                                       },
                                       headers=headers)
                logger.info(f'Scheduled unblock task for user {user.id}')
            except Exception as e:
                logger.error(f'Failed to schedule unblock task for user {user.id}: {e}')
        logger.info(f'Admin {current_admin.email} changed block status for user {user.email} to {user.is_blocked}')
        return user
    except SQLAlchemyError as e:
        await db.rollback()
        logger.error(f'Database error while changing block status for user ID {data.user_id}: {e}')
        raise
