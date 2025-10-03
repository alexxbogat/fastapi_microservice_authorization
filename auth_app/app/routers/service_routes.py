import logging

import aiohttp
from fastapi import HTTPException, APIRouter, Depends, Request, Security
from jose import JWTError
from sqlalchemy import select

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from auth_app.app.db.models import User
from auth_app.app.schemas import (
    ResponseModel,
    BlockUser,
    UserIDResponse,
    IDResponse,
    UserSort,
    UserSortResponse,
    ShowFilterUsers,
)
from auth_app.app.services.auth_service import get_current_user, get_user_by_id
from auth_app.app.services.redis_service import get_redis
from auth_app.app.services.security_service import (
    verify_secret,
    hash_secret,
    safe_isoformat,
    verify_access_token,
    get_service_token,
    create_service_token
)
from auth_app.app.services.update_service import change_password, change_block_status
from auth_app.app.db.session import get_db_session
from auth_app.app.schemas import UserChangePassword
from auth_app.settings import INTERNAL_MAIN_APP_HOST

logger = logging.getLogger()

service_router = APIRouter(prefix='/service', tags=['Service'])


@service_router.post('/change-password',
                     response_model=ResponseModel,
                     summary='Change password')
async def change_pass(payload: UserChangePassword,
                      current_user=Depends(get_current_user),
                      db: AsyncSession = Depends(get_db_session),
                      service_token=Security(get_service_token)):
    """
    Change the password for the currently authenticated user.

    Args:
        payload (UserChangePassword): Old and new password.
        current_user (User): User extracted from the JWT token.
        db (AsyncSession): Database session (injected).
        service_token (): Decoded service token payload injected by dependency.

    Returns:
        ResponseModel: Success message with updated user data.
    """
    user, _ = current_user
    logger.info('Password change requested', extra={'user_id': user.id, 'email': user.email})

    try:
        password_ok = await verify_secret(payload.old_password.get_secret_value(), user.password)
    except Exception:
        logger.exception('Error while verifying secret', extra={'user_id': user.id})
        raise HTTPException(status_code=500, detail='Password verification error')

    if not password_ok:
        logger.warning('Incorrect old password provided', extra={'user_id': user.id})
        raise HTTPException(status_code=401, detail='Incorrect old password')
    try:
        new_hashed_password = await hash_secret(payload.new_password.get_secret_value())
        await change_password(user.email, new_hashed_password, db)
        logger.info('Password changed', extra={'user_id': user.id})
        return ResponseModel(
            success=True,
            message='Password changed successfully',
        )
    except SQLAlchemyError as e:
        await db.rollback()
        logger.exception('Database error while changing password', extra={'user_id': user.id, 'error': str(e)})
        raise HTTPException(status_code=500, detail='Failed to change password')
    except Exception as e:
        logger.exception('Unexpected error during password change', extra={'user_id': user.id, 'error': str(e)})
        raise HTTPException(status_code=500, detail='Failed to change password')


@service_router.put('/user/delete',
                    response_model=ResponseModel,
                    summary='Delete current user profile')
async def delete_current_user(current_user=Depends(get_current_user),
                              redis=Depends(get_redis),
                              db: AsyncSession = Depends(get_db_session),
                              service_token=Security(get_service_token)):
    """
    Soft-delete the currently authenticated user

    Args:
        current_user: The authenticated user (extracted via dependency).
        redis: Redis connection.
        db (AsyncSession): Active database session.
        service_token (): Decoded service token payload injected by dependency.

    Returns:
        ResponseModel: Success message after soft-delete.
    """
    user, _ = current_user
    logger.info('Delete profile requested', extra={'user_id': user.id})

    try:
        user.is_deleted = True
        await redis.delete(f'refresh:{user.id}')
        logger.info(f'Refresh token for user {user.id} deleted from Redis')
        await db.commit()
        logger.info(f'User {user.id} profile deleted successfully')
        return ResponseModel(
            success=True,
            message='Profile deleted successfully'
        )
    except SQLAlchemyError as e:
        await db.rollback()
        logger.warning(f'Database error while deleting profile for user {user.id}: {str(e)}', exc_info=True)
        raise HTTPException(status_code=500, detail=f'Delete failed: {str(e)}')
    except Exception as e:
        logger.exception('Unexpected error during profile deletion', extra={
            'user_id': user.id,
            'error': str(e)
        })
        raise HTTPException(status_code=500, detail='Delete failed')


@service_router.put('/user/block-status',
                    response_model=ResponseModel,
                    summary='Block or unblock a user',
                    description='Allows admin to block or unblock a user. Cannot block yourself.')
async def update_block_status(request: BlockUser,
                              current_admin=Depends(get_current_user),
                              db: AsyncSession = Depends(get_db_session),
                              service_token=Security(get_service_token)) -> ResponseModel:
    """Change the block status of a user."""
    admin, _ = current_admin
    logger.info(f'Admin {admin.id} is changing block status: {request}')
    try:
        user = await change_block_status(request, admin, db)
        action = 'blocked' if user.is_blocked else 'unblocked'
        if user.is_blocked:
            duration = f'{user.blocked_timeout} days' if request.blocked_timeout else 'permanently'
            msg = f'Your profile has been blocked for {duration}. The reason for blocking is {request.block_reason}.'
        else:
            msg = f'Congratulations! Your profile has been {action}.'
        try:
            async with aiohttp.ClientSession() as session:
                service_token = create_service_token()
                headers = {'X-Service-Token': service_token}
                await session.post(f'{INTERNAL_MAIN_APP_HOST}/service/user/send-notification',
                                   json={
                                       'user_email': user.email,
                                       'msg': msg,
                                   },
                                   headers=headers)
            logger.info('Notification sent', extra={'user_email': user.email})
        except Exception as e:
            logger.exception('Failed to send notification to main app', extra={'error': str(e)})
        logger.info(f'User {user.id} was {action} by admin {admin.id}')
        return ResponseModel(
            success=True,
            message=f'User with id #{user.id} was {action} successfully',
        )
    except HTTPException as e:
        logger.warning(f'Unexpected error in block status update: {e}', exc_info=True)
        raise


@service_router.get('/user/delete-status',
                    response_model=UserIDResponse,
                    summary='Get all soft-deleted users ID',
                    description='Returns a list ID of users where `is_deleted = True`')
async def get_users_del_status(db: AsyncSession = Depends(get_db_session),
                               service_token=Security(get_service_token)) -> UserIDResponse:
    """
    Retrieve all soft-deleted users is_deleted=True.

    Args:
        db (AsyncSession): Database session.
        service_token (): Decoded service token payload injected by dependency.

    Returns:
        UserSortResponse: List of soft-deleted users.
    """
    logger.info(f'Admin requested soft-deleted users')
    query = select(User.id).where(User.is_deleted == True)
    try:
        result = await db.execute(query)
        users = result.scalars().all()
    except SQLAlchemyError as e:
        logger.error(f'Database error while fetching soft-deleted users: {e}', exc_info=True)
        raise HTTPException(status_code=500, detail=f"Error: {str(e)}")
    logger.info('Soft-deleted users retrieved', extra={'count': len(users)})
    return UserIDResponse(users=[IDResponse(id=u).model_dump() for u in users])


@service_router.post('/user/all-users',
                     response_model=UserSortResponse,
                     summary='Get all users',
                     description='Get all users with filters and sorting.')
async def get_all_users(params: UserSort,
                        db: AsyncSession = Depends(get_db_session),
                        service_token=Security(get_service_token)):
    """Retrieve users from the authentication service database with optional filtering."""
    logger.info(f'Admin requested all users with params {params}')
    try:
        search = select(User)
        if params.is_blocked is not None:
            search = search.where(User.is_blocked == params.is_blocked)
        if params.user_id:
            search = search.where(User.id.in_(params.user_id))
        result = await db.execute(search)
        users = result.scalars().all()
        logger.info('Users retrieved', extra={'count': len(users)})
        return UserSortResponse(users=[
            ShowFilterUsers.model_validate(u).model_dump() for u in users
        ])
    except SQLAlchemyError as e:
        logger.exception('DB error fetching users', extra={'error': str(e)})
        raise HTTPException(status_code=500, detail='Failed to fetch users')
    except HTTPException as e:
        logger.warning(f'Error retrieving users: {e}', exc_info=True)
        raise


@service_router.post('/verify-token',
                     summary='Internal token verification')
async def verify_token_internal(request: Request,
                                redis=Depends(get_redis),
                                db: AsyncSession = Depends(get_db_session),
                                service_token=Security(get_service_token)):
    """Internal endpoint used by other services to validate access tokens."""
    try:
        authorization = request.headers.get('Authorization')
        if not authorization or not authorization.startswith('Bearer '):
            raise HTTPException(status_code=401, detail='Invalid authorization header')

        token = authorization.split(' ')[1]
        try:
            payload = await verify_access_token(token, redis)
            user_id = payload.get('sub')
            if not user_id:
                raise HTTPException(status_code=401, detail='Invalid token payload')
            user = await get_user_by_id(user_id, db)
            if not user:
                raise HTTPException(status_code=401, detail='User not found')
            return {
                'user': {
                    'user_id': user.id,
                    'email': user.email,
                    'password': user.password,
                    'created_at': safe_isoformat(user.created_at),
                    'last_activity_at': safe_isoformat(user.last_activity_at),
                    'is_blocked': user.is_blocked,
                    'blocked_timeout': user.blocked_timeout,
                    'block_at': safe_isoformat(user.block_at),
                    'is_deleted': user.is_deleted
                },
                'payload': payload
            }
        except JWTError:
            raise HTTPException(status_code=401, detail='Invalid token')

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f'Token verification error: {e}')
        raise HTTPException(status_code=401, detail='Token verification failed')
