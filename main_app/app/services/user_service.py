import aiohttp
import json
import logging

from datetime import datetime
from fastapi import Depends, HTTPException
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from main_app.app.db.models import Profile
from main_app.app.db.session import get_db_session
from main_app.app.services.redis_service import get_redis
from main_app.app.services.security_service import create_service_token
from main_app.settings import INTERNAL_AUTH_APP_HOST

oauth2_scheme = OAuth2PasswordBearer(tokenUrl='/login')

logger = logging.getLogger()


class UserAlreadyExistsError(Exception):
    """Raised when trying to create a user with an existing email."""


async def get_current_user(token: str = Depends(oauth2_scheme),
                           redis=Depends(get_redis)) -> tuple:
    """Retrieve current user info by validating JWT token with Redis caching."""
    cached = await redis.get(f'token:{token}')
    if cached:
        data = json.loads(cached)
        user = data['user']
        payload = data['payload']
        logger.info('Token retrieved from Redis cache')
        return user, payload

    service_token = create_service_token()
    headers = {'Authorization': f'Bearer {token}',
               'X-Service-Token': service_token}
    async with aiohttp.ClientSession() as session:
        async with session.post(f'{INTERNAL_AUTH_APP_HOST}/service/verify-token', headers=headers) as response:
            if response.status != 200:
                raise HTTPException(status_code=response.status, detail='Auth service rejected the token')
            data = await response.json()
            user = data['user']
            payload = data['payload']

            exp = payload.get('exp')
            ttl = max(0, exp - int(datetime.now().timestamp()))
            cache_data = json.dumps({'user': user, 'payload': payload})
            await redis.set(f'token:{token}', cache_data, ex=ttl)
            logger.info(f'Token cached in Redis for remaining {ttl} sec')
            return user, payload


async def get_user_profile(db: AsyncSession = Depends(get_db_session),
                           user: tuple = Depends(get_current_user)) -> Profile:
    """
    Retrieve Profile object for the current authenticated user.

    Args:
        db (AsyncSession): Database session.
        user: Tuple containing user dict and payload dict.

    Returns:
        Profile: The user's profile.
    """
    user, _ = user
    res = await db.execute(select(Profile).where(Profile.user_id == user['user_id']))
    profile = res.scalar_one_or_none()
    if not profile:
        logger.warning(f'Profile not found')
        raise HTTPException(status_code=404, detail='Profile not found')
    return profile


def require_admin(profile=Depends(get_user_profile)) -> Profile:
    """
    Dependency: Ensure the current profile has the admin role.

    Returns:
        Profile: The authenticated admin.
    """
    if profile.role.value != 'admin':
        logger.warning(f'Access denied for non-admin role {profile.user_id}')
        raise HTTPException(status_code=403, detail='Forbidden')
    return profile


def require_user(profile=Depends(get_user_profile)) -> Profile:
    """
    Dependency: Ensure the current profile has the user role.

    Returns:
        Profile: The authenticated user with role 'user'.
    """
    if profile.role.value != 'user':
        logger.warning(f'Access denied for non-user role {profile.user_id}')
        raise HTTPException(status_code=403, detail='Forbidden')
    return profile


async def update_profile(profile: Profile, data, db: AsyncSession) -> Profile:
    """
    Update profile attributes with provided data.

    Args:
        profile (Profile): The profile instance to update.
        data: Pydantic model or object with `.dict(exclude_unset=True)` method.
        db (AsyncSession): Database session (injected).

    Returns:
        Profile: The updated profile instance.
    """
    logger.info(f'Updating profile with User ID #{profile.user_id}')
    update_data = data.dict(exclude_unset=True)
    for field, value in update_data.items():
        setattr(profile, field, value)
    db.add(profile)
    try:
        await db.commit()
        await db.refresh(profile)
        logger.info(f'Profile updated: User ID #{profile.user_id}')
        return profile
    except SQLAlchemyError as e:
        await db.rollback()
        logger.error(f'DB error while updating profile with User ID #{profile.user_id}: {e}')
        raise HTTPException(status_code=500, detail='Failed to update profile')
