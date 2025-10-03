import aiohttp
import logging

from fastapi import APIRouter, HTTPException, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from main_app.app.schemas import (
    ResponseModel,
    UserChangePassword,
    UpdateUser,
    ShowUpdateUser,
)
from main_app.app.services.balance_service import has_names
from main_app.app.services.security_service import create_service_token
from main_app.app.services.user_service import (
    get_current_user,
    get_user_profile,
    update_profile,
    oauth2_scheme
)
from main_app.app.db.session import get_db_session
from main_app.settings import INTERNAL_AUTH_APP_HOST

logger = logging.getLogger()
router = APIRouter(prefix='/user', tags=['User'])


@router.put('/update',
            response_model=ShowUpdateUser,
            summary='Update current user profile')
async def update_current_user(request: UpdateUser,
                              current_user: tuple = Depends(get_current_user),
                              db: AsyncSession = Depends(get_db_session)):
    """
    Update the profile details of the currently authenticated user.

    Args:
        request (UpdateUser): New user data (first_name, last_name, email, balance).
        current_user (User): Current authenticated user.
        db (AsyncSession): Database session (injected).

    Returns:
        ShowUpdateUser: Updated user profile.
    """
    profile = await get_user_profile(db, current_user)
    logger.info(f'Profile with User ID #{profile.user_id} attempts to update profile')
    if profile.balance > 0 and request.role == 'admin':
        logger.warning(
            f'Profile with User ID #{profile.user_id} cannot change role to admin with positive balance ({profile.balance})')
        raise HTTPException(status_code=422,
                            detail=f'Cannot change role to admin with positive balance ({profile.balance}). '
                                   f'Please set balance to 0.00 or withdraw funds first.'
                            )
    profile = await update_profile(profile, request, db)
    logger.info(f'Profile with User ID #{profile.user_id} successfully updated profile')
    return profile


@router.put('/delete',
            response_model=ResponseModel,
            summary='Delete current user profile')
async def delete_current_user(token: str = Depends(oauth2_scheme),
                              current_user: tuple = Depends(get_current_user),
                              db: AsyncSession = Depends(get_db_session)):
    """
    Soft-delete the profile of the currently authenticated user.

    Args:
        token (str): OAuth2 Bearer token from the `Authorization` header.
        current_user (User): The authenticated user object obtained via `get_current_user`.
        db (AsyncSession): Database session.

    Returns:
        ResponseModel: Result of the delete operation.
    """
    user, _ = current_user
    profile = await get_user_profile(db, current_user)
    if profile.role.value != 'user':
        logger.warning(f'User {profile.user_id} tried to delete profile without permission')
        raise HTTPException(status_code=403, detail='You do not have permission to delete the profile')
    async with aiohttp.ClientSession() as session:
        service_token = create_service_token()
        headers = {'Authorization': f'Bearer {token}',
                   'X-Service-Token': service_token}
        async with session.put(f'{INTERNAL_AUTH_APP_HOST}/service/user/delete', headers=headers) as response:
            if response.status != 200:
                logger.warning(f'Auth service delete failed: {await response.text()}')
                raise HTTPException(status_code=response.status, detail='Auth service delete failed')
            logger.info(f'Profile {profile.user_id} successfully deleted')
            return await response.json()


@router.get('',
            response_model=ShowUpdateUser,
            summary='Get current user profile')
async def get_current_user_profile(current_user: tuple = Depends(get_current_user),
                                   db: AsyncSession = Depends(get_db_session)):
    """
    Retrieve the profile information of the currently authenticated user.

    Args:
        current_user (User): Current authenticated user.
        db (AsyncSession): Active database session.

    Raises:
        HTTPException: If the profile does not have both first_name and last_name.
    """
    user, _ = current_user
    profile = await get_user_profile(db, current_user)
    logger.info(f'Profile with User ID #{profile.user_id} requests profile info')
    if not has_names(profile):
        logger.warning(f'Profile with User ID #{profile.user_id} does not have full name set')
        raise HTTPException(status_code=400, detail='Profile must provide first name and last name.')
    return profile


@router.post('/change-password',
             summary='Change current user password')
async def change_pass(payload: UserChangePassword,
                      token: str = Depends(oauth2_scheme),
                      current_user: tuple = Depends(get_current_user)):
    """
    Change the password of the currently authenticated user.

    Args:
        payload (UserChangePassword): Object containing old and new passwords.
        token (str): OAuth2 Bearer token extracted from the Authorization header.
        current_user: The authenticated user object obtained via `get_current_user`.

    Raises:
        HTTPException: If the Auth Service responds with a non-200 status code.

    Returns:
        dict: Response JSON from the Auth Service confirming the password change.
    """
    async with aiohttp.ClientSession() as session:
        request = {
            'old_password': payload.old_password.get_secret_value(),
            'new_password': payload.new_password.get_secret_value(),
        }
        service_token = create_service_token()
        headers = {'Authorization': f'Bearer {token}',
                   'X-Service-Token': service_token}
        async with session.post(f'{INTERNAL_AUTH_APP_HOST}/service/change-password',
                                json=request,
                                headers=headers) as response:
            if response.status != 200:
                logger.warning(f'Auth service password change failed: {await response.text()}')
                raise HTTPException(status_code=response.status, detail='Auth service password change failed')
            logger.info(f'Password changed successfully for current user')
            return await response.json()
