import aiohttp
import logging

from fastapi import Depends, HTTPException, APIRouter
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from main_app.app.db.models import Profile
from main_app.app.schemas import (
    UserSort,
    ProfileSortResponse,
    ShowProfileSort,
    BlockUser,
    ResponseModel,
    UserSortResponse,
    ShowFilterProfile
)
from main_app.app.services.admin_service import (
    get_users,
    get_profiles,
    merge_users_profiles,
    sort_users_profiles
)
from main_app.app.services.security_service import create_service_token
from main_app.app.services.user_service import require_admin, oauth2_scheme
from main_app.app.db.session import get_db_session
from main_app.settings import INTERNAL_AUTH_APP_HOST

logger = logging.getLogger()
admin_router = APIRouter(prefix='/admin', tags=['Admin'])


@admin_router.get('/all-users',
                  response_model=UserSortResponse,
                  summary='Get all users',
                  description='Get all users with filters and sorting.')
async def get_all_users(current_admin: Profile = Depends(require_admin),
                        params: UserSort = Depends(),
                        db: AsyncSession = Depends(get_db_session),
                        token: str = Depends(oauth2_scheme)) -> UserSortResponse:
    """
    Retrieve all user profiles with optional filters and sorting.

    Args:
        current_admin (Profile): Currently authenticated admin user.
        params (UserSort): Query parameters for filtering and sorting:
            - `user_id` (int | None): filter by specific user ID.
            - `first_name` (str | None): filter by first name.
            - `last_name` (str | None): filter by last name.
            - `is_blocked` (bool | None): filter by block status.
            - `sort_by` (str): column to sort by ('user_id', 'balance', 'last_activity_at').
            - `sort_type` (str): sort order ('asc' or 'desc').
        db (AsyncSession): Async SQLAlchemy session.
        token (str): Bearer token for authentication service access.

    Returns:
        UserSortResponse: Object containing the list of merged and sorted
        user profiles (`profiles` field).
    """
    logger.info(f'Admin {current_admin.user_id} requested all users with params {params}')
    try:
        profiles = await get_profiles(db, params)

        filters = {
            'user_id': [i.user_id for i in profiles],
            'is_blocked': params.is_blocked,
        }
        auth_users = await get_users(token, filters)
        merged = merge_users_profiles(profiles, auth_users)
        merged_sorted = sort_users_profiles(merged, params.sort_by, params.sort_type)
        return UserSortResponse(profiles=[ShowFilterProfile(**u).model_dump() for u in merged_sorted])

    except HTTPException as e:
        logger.warning(f'Error retrieving users: {e}', exc_info=True)
        raise


@admin_router.put('/user/block-status',
                  response_model=ResponseModel,
                  summary='Block or unblock a user',
                  description='Allows admin to block or unblock a user. Cannot block yourself.')
async def update_block_status(request: BlockUser,
                              current_admin: Profile = Depends(require_admin),
                              token: str = Depends(oauth2_scheme)) -> ResponseModel:
    """
    Block or unblock a user by ID.

    Args:
        request (BlockUser): User ID and new block status.
        current_admin (User): Current admin user (validated).
        token (str): OAuth2 Bearer token extracted from the Authorization header.

    Returns:
        ResponseModel: Success message with updated status.
    """
    logger.info(f'Admin {current_admin.user_id} is changing block status: {request.model_dump()}')

    if request.user_id == current_admin.user_id:
        logger.warning(f'Admin with ID #{current_admin.user_id} attempted to block themselves')
        raise HTTPException(status_code=400, detail='You cannot block yourself')

    async with aiohttp.ClientSession() as session:
        service_token = create_service_token()
        headers = {'Authorization': f'Bearer {token}',
                   'X-Service-Token': service_token}
        async with session.put(f'{INTERNAL_AUTH_APP_HOST}/service/user/block-status',
                               json=request.model_dump(),
                               headers=headers) as response:
            text = await response.text()
            if response.status != 200:
                logger.error(f'Auth service returned {response.status}: {text}')
                raise HTTPException(status_code=response.status, detail=f'Auth service error: {text}')
            logger.info(f'User #{request.user_id} block status updated successfully')
            return await response.json()


@admin_router.get('/user/delete-status',
                  response_model=ProfileSortResponse,
                  summary='Get all soft-deleted users',
                  description='Returns a list of users where is_deleted = True.')
async def get_users_del_status(current_admin: Profile = Depends(require_admin),
                               db: AsyncSession = Depends(get_db_session),
                               token: str = Depends(oauth2_scheme)) -> ProfileSortResponse:
    """
    Retrieve all soft-deleted profile is_deleted=True.

    Args:
        current_admin (Profile): Current admin user (validated).
        db (AsyncSession): Database session.
        token (str): OAuth2 Bearer token extracted from the Authorization header.

    Returns:
        ProfileSortResponse: List of soft-deleted profile.
    """
    logger.info(f'Admin #{current_admin.user_id} requested soft-deleted users')
    async with aiohttp.ClientSession() as session:
        service_token = create_service_token()
        headers = {'Authorization': f'Bearer {token}',
                   'X-Service-Token': service_token}
        async with session.get(f'{INTERNAL_AUTH_APP_HOST}/service/user/delete-status', headers=headers) as response:
            text = await response.text()
            if response.status != 200:
                logger.error(f'Auth service error {response.status}: {text}')
                raise HTTPException(status_code=response.status, detail=f'Auth service error: {text}')
            resp_json = await response.json()
            blocked_user_ids = [user_id['id'] for user_id in resp_json['users']]
            try:
                query = select(Profile).where(Profile.user_id.in_(blocked_user_ids))
                result = await db.execute(query)
                profiles = result.scalars().all()
            except SQLAlchemyError as e:
                logger.error(f'Database error while fetching soft-deleted profiles: {e}', exc_info=True)
                raise HTTPException(status_code=500, detail=f'Error: {str(e)}')
            logger.info(f'Found {len(profiles)} soft-deleted profiles')
            return ProfileSortResponse(profiles=[
                ShowProfileSort.model_validate(p).model_dump() for p in profiles
            ])
