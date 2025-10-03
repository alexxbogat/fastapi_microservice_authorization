import aiohttp
import logging

from fastapi import HTTPException
from sqlalchemy import asc, desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from main_app.app.db.models import Profile
from main_app.app.services.security_service import create_service_token
from main_app.settings import INTERNAL_AUTH_APP_HOST

logger = logging.getLogger()


async def get_users(token: str, filters: dict) -> list[dict]:
    """
    Retrieve user data from the authentication service.

    Args:
        token (str): Bearer token for authentication.
        filters (dict): Dictionary of filters to apply on the auth service.
            - 'user_id': list of user IDs to fetch
            - 'is_blocked': optional bool to filter by block status

    Returns:
        list[dict]: List of user dictionaries with authentication info.
    """
    async with aiohttp.ClientSession() as session:
        service_token = create_service_token()
        headers = {'Authorization': f'Bearer {token}',
                   'X-Service-Token': service_token}
        async with session.post(f'{INTERNAL_AUTH_APP_HOST}/service/user/all-users',
                                json=filters,
                                headers=headers) as response:
            if response.status != 200:
                text = await response.text()
                logger.error(f'Auth service returned {response.status}: {text}')
                raise HTTPException(status_code=response.status, detail=text)
            return await response.json()


async def get_profiles(db: AsyncSession, params):
    """
    Fetch user profiles from the database with optional filters and sorting.

    Args:
        db (AsyncSession): Async SQLAlchemy session.
        params (UserSort): Filtering and sorting parameters.

    Returns:
        list: List of Profile objects from the database.
    """
    query = select(Profile)

    if params.user_id is not None:
        query = query.where(Profile.user_id == params.user_id)
    if params.first_name:
        query = query.where(Profile.first_name.ilike(f'%{params.first_name}%'))
    if params.last_name:
        query = query.where(Profile.last_name.ilike(f'%{params.last_name}%'))

    if params.sort_by and params.sort_by != 'last_activity_at':
        try:
            sort_col = getattr(Profile, params.sort_by)
        except AttributeError:
            logger.error(f'Invalid sort_by: {params.sort_by}')
            raise ValueError(f'Invalid sort_by: {params.sort_by}')
        query = query.order_by(asc(sort_col) if params.sort_type == 'asc' else desc(sort_col))

    result = await db.execute(query)
    return result.scalars().all()


def merge_users_profiles(profiles: list, auth_users: list[dict]) -> list[dict]:
    """
    Merge database profiles with authentication service data.

    Args:
        profiles (list): List of Profile objects from the database.
        auth_users (list[dict]): List of user dicts from the auth service.

    Returns:
        list[dict]: List of merged user data dictionaries.
    """
    auth_map = {u['id']: u for u in auth_users['users']}
    merged = []

    for p in profiles:
        auth_data = auth_map.get(p.user_id)
        if not auth_data:
            logger.warning(f'No auth data found for User #{p.user_id}')
            continue
        merged.append(
            {
                'user_id': p.user_id,
                'first_name': p.first_name,
                'last_name': p.last_name,
                'created_at': auth_data['created_at'],
                'updated_at': p.updated_at,
                'last_activity_at': auth_data['last_activity_at'],
                'block': auth_data['is_blocked'],
                'block_at': auth_data.get('block_at'),
                'role': p.role,
                'balance': p.balance,
            }
        )
    logger.info(f'Merged {len(merged)} profiles with Auth Service data')
    return merged


def sort_users_profiles(users: list[dict],
                        sort_by: str | None,
                        sort_type: str = 'asc') -> list[dict]:
    """
    Sort a list of merged user dictionaries by a specified field.

    Args:
        users (list[dict]): List of user dictionaries to sort.
        sort_by (str | None): Field to sort by ('user_id', 'balance', 'last_activity_at').
        sort_type (str): Sort order, 'asc' for ascending or 'desc' for descending.

    Returns:
        list[dict]: Sorted list of user dictionaries.

    Raises:
        ValueError: If `sort_by` is not a valid field.
    """
    if not sort_by:
        return users

    reverse = sort_type == 'desc'

    if sort_by not in {'user_id', 'balance', 'last_activity_at'}:
        logger.error(f'Invalid sort_by field: {sort_by}')
        raise ValueError(f'Invalid sort_by: {sort_by}')

    return sorted(users, key=lambda u: u.get(sort_by), reverse=reverse)
