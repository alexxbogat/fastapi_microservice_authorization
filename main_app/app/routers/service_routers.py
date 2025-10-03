import logging

from datetime import datetime, timedelta

from fastapi import BackgroundTasks, APIRouter, Depends, HTTPException, Security
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from main_app.app.db.models import Profile
from main_app.app.schemas import (
    NotificationProfileRequest,
    ResponseModel,
    ShowProfile,
    CreateProfileRequest
)
from main_app.app.services.notification_service import send_notification_email
from main_app.app.services.balance_service import add_balance
from main_app.app.services.redis_service import get_redis
from main_app.app.services.security_service import get_service_token
from main_app.app.services.user_service import get_user_profile, oauth2_scheme
from main_app.app.db.session import get_db_session
from main_app.app.tasks import unblock_user_task

logger = logging.getLogger()

service_router = APIRouter(prefix='/service', tags=['Service'])


@service_router.post('/user/send-notification')
async def send_notification(request: NotificationProfileRequest,
                            background_tasks: BackgroundTasks,
                            service_token=Security(get_service_token)):
    """Send an email notification to a user in the background."""
    return background_tasks.add_task(send_notification_email, request.user_email, request.msg)


@service_router.post('/user/task-unblock',
                     response_model=ResponseModel,
                     summary='Schedule user unblock')
async def schedule_unblock(data: dict,
                           service_token=Security(get_service_token)) -> ResponseModel:
    """Schedule a task to unblock a user after a blocked period."""
    try:
        block_at = datetime.fromisoformat(data['block_at'])
        blocked_timeout = data['blocked_timeout']
        eta = block_at + timedelta(days=blocked_timeout)
        unblock_user_task.apply_async(args=[data['user_id'], data['block_at']], eta=eta)
        return ResponseModel(success=True, message='Scheduled')
    except Exception as e:
        logger.exception(f'Failed to schedule unblock task: {e}')
        raise HTTPException(status_code=400, detail=f'Invalid request data: {str(e)}')


@service_router.post('/user/add-balance',
                     response_model=ResponseModel,
                     summary='Add balance to user profile')
async def profile_add_balance(profile=Depends(get_user_profile),
                              db: AsyncSession = Depends(get_db_session),
                              service_token=Security(get_service_token)) -> ResponseModel:
    """Add balance to the current user's profile."""
    if profile.role.value == 'user':
        try:
            updated_profile = await add_balance(profile, db)
            logger.info(f'Balance updated for User #{profile.user_id}: {updated_profile.balance}')
            return ResponseModel(
                success=True,
                message='Balance successfully updated',
                data=ShowProfile.model_validate(profile).model_dump()
            )
        except SQLAlchemyError as e:
            logger.exception(f'Database error updating balance for User #{profile.user_id}: {e}')
            raise HTTPException(status_code=500, detail='Failed to update balance')
    logger.info(f'Skipping balance update for admin User #{profile.user_id}')
    return ResponseModel(success=True, message='Balance update skipped for admin')


@service_router.post('/profile/create',
                     response_model=ResponseModel,
                     summary='Create user profile')
async def create_user_profile(request: CreateProfileRequest,
                              db: AsyncSession = Depends(get_db_session),
                              service_token=Security(get_service_token)):
    """
    Create a new profile for a user.

    Args:
        request (CreateProfileRequest): Request body containing the `user_id`.
        db (AsyncSession): Database session.
        service_token (): Decoded service token payload injected by dependency.

    Returns:
        ResponseModel: Success status and message with the created user ID.
    """
    user_id = request.user_id
    logger.info(f'Creating profile with User ID: {user_id}')
    profile = Profile(user_id=user_id)
    db.add(profile)
    try:
        await db.commit()
        await db.refresh(profile)
        logger.info(f'Profile created: User ID #{user_id}')
        return ResponseModel(
            success=True,
            message=f'Profile created successfully {profile.user_id}',
        )
    except SQLAlchemyError as e:
        await db.rollback()
        logger.error(f'DB error while creating profile User ID #{user_id}: {e}')
        raise HTTPException(status_code=500, detail=f'Create failed: {str(e)}')


@service_router.delete('/redis/delete-token',
                       response_model=ResponseModel,
                       summary='Delete token from Redis')
async def delete_access_token(token: str = Depends(oauth2_scheme),
                              redis=Depends(get_redis),
                              service_token=Security(get_service_token)) -> ResponseModel:
    """Delete token from Redis cache when revoked."""
    deleted = await redis.delete(f'token:{token}')
    return ResponseModel(success=bool(deleted), message='Token deleted' if deleted else 'Token not found')
