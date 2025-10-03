import aiohttp
import logging
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from sqlalchemy.ext.asyncio import AsyncSession

from auth_app.app.db.models import User
from auth_app.app.schemas import CreateUser, ResponseModel, ShowUser, LoginUser
from auth_app.app.services.security_service import (
    create_email_token,
    verify_secret,
    create_access_token,
    create_refresh_token,
    create_service_token
)
from auth_app.app.services.email_service import send_verification_email
from auth_app.app.services.redis_service import get_redis
from auth_app.app.services.auth_service import (
    create_user,
    UserAlreadyExistsError,
    get_user_by_email,
    set_user_online,
    get_current_user,
    set_user_offline,
    oauth2_scheme,
)
from auth_app.app.db.session import get_db_session
from auth_app.settings import INTERNAL_MAIN_APP_HOST

logger = logging.getLogger()

auth_router = APIRouter(prefix='', tags=['Auth'])


@auth_router.post('/register',
                  response_model=ResponseModel,
                  summary='Register new user',
                  description='Create a new user account and send verification email'
                  )
async def register(user_data: CreateUser,
                   background_tasks: BackgroundTasks,
                   redis=Depends(get_redis),
                   db: AsyncSession = Depends(get_db_session)) -> ResponseModel:
    """
    Register a new user.

    Args:
        user_data (CreateUser): User registration data containing email and password.
        background_tasks: (BackgroundTasks): A collection of background tasks.
        redis (Redis): Redis instance.
        db (AsyncSession): Database session (injected)

    Returns:
        ResponseModel: Success message with created user details.
    """
    logger.info(f'Attempting to register user with email: {user_data.email}')
    try:
        user = await create_user(user_data.email, user_data.password.get_secret_value(), db)
        service_token = create_service_token()
        async with aiohttp.ClientSession() as session:
            request = {'user_id': user.id}
            headers = {'X-Service-Token': service_token}
            async with session.post(f'{INTERNAL_MAIN_APP_HOST}/service/profile/create',
                                    json=request, headers=headers) as response:
                if response.status != 200:
                    logger.critical(f'Failed to create profile for User ID {user.id}')
                logger.info(f'Profile created for User ID {user.id}')
        token = await create_email_token(user.id, redis)
        background_tasks.add_task(send_verification_email, user.email, token)
        logger.info(f'User {user.email} registered successfully. Verification email sent.')
        return ResponseModel(
            success=True,
            message='Please check your email to verify your account',
            data=ShowUser.model_validate(user).model_dump()
        )
    except UserAlreadyExistsError:
        logger.warning(f'Registration failed: user {user_data.email} already exists')
        raise HTTPException(status_code=409, detail='User already exists')
    except Exception as e:
        logger.exception(f'Unexpected error during registration for {user_data.email}')
        raise HTTPException(status_code=500, detail=f'Registration failed due to server error: {e}')


@auth_router.get('/verify',
                 response_model=ResponseModel,
                 summary='Verify user account',
                 description='Verify newly registered account using email token'
                 )
async def verify_account(token: str,
                         redis=Depends(get_redis),
                         db: AsyncSession = Depends(get_db_session)) -> ResponseModel:
    """
    Verify a newly registered user account using a one-time token.

    Args:
        token (str): Verification token provided in the URL.
        redis: Redis connection (used to store temporary verification tokens).
        db (AsyncSession): SQLAlchemy async database session.

    Returns:
        ResponseModel: Success message and the verified user data.
    """
    logger.info(f'Attempting to verify account with token: {token}')
    key = f'verification:{token}'
    user_id = await redis.get(key)

    if not user_id:
        logger.warning('Verification failed: Invalid or expired token')
        raise HTTPException(status_code=400, detail='Invalid or expired token')

    try:
        user = await db.get(User, int(user_id))
        user.is_deleted = False
        db.add(user)
        await db.commit()
        await redis.delete(key)
        logger.info(f'User {user.email} verified successfully')
        return ResponseModel(
            success=True,
            message='Account verified successfully!',
            data=ShowUser.model_validate(user).model_dump()
        )
    except HTTPException:
        raise
    except Exception as e:
        await db.rollback()
        logger.exception(f'Error during account verification: {e}')
        raise HTTPException(status_code=500, detail='Verification failed')


@auth_router.post('/login',
                  response_model=ResponseModel,
                  summary='User login',
                  description='Authenticate user and return access, refresh tokens'
                  )
async def login(unauth_user: LoginUser,
                redis=Depends(get_redis),
                db: AsyncSession = Depends(get_db_session)) -> ResponseModel:
    """
    Authenticate a user and issue a JWT token.

    Args:
        unauth_user (LoginUser): User login credentials (email, password).
        redis (Redis): Redis instance to store tokens.
        db (AsyncSession): Database session (injected)

    Returns:
        ResponseModel: Success message with user data and access token.
    """
    logger.info(f'Login attempt for email: {unauth_user.email}')
    user = await get_user_by_email(unauth_user.email, db)

    if not user or user.is_deleted != False:
        logger.warning(f'Login failed: User {unauth_user.email} is not registered')
        raise HTTPException(status_code=401, detail='User is not registered')

    if user.is_blocked:
        if user.blocked_timeout:
            blocked_until = user.block_at + timedelta(days=user.blocked_timeout)
            blocked_until = blocked_until.strftime('%Y-%m-%d %H:%M')
            logger.warning(f'Blocked user {user.email} attempted to log in until {blocked_until}')
            raise HTTPException(status_code=403,
                                detail=f'Your account is temporarily blocked. You can log in again on {blocked_until}.')
        logger.warning(f'Blocked user {user.email} attempted to log in (permanent block)')
        raise HTTPException(status_code=403, detail='Your account is blocked.')

    password_correct = await verify_secret(unauth_user.password.get_secret_value(), user.password)

    if not password_correct:
        logger.warning(f'Login failed: Incorrect password for {unauth_user.email}')
        raise HTTPException(status_code=401, detail='Incorrect password')

    access_token, jti = create_access_token({'sub': str(user.id)})
    refresh_token = await create_refresh_token(user, redis)
    await set_user_online(user, db)

    async with aiohttp.ClientSession() as session:
        service_token = create_service_token()
        headers = {'Authorization': f'Bearer {access_token}',
                   'X-Service-Token': service_token}
        async with session.post(f'{INTERNAL_MAIN_APP_HOST}/service/user/add-balance',
                                headers=headers) as response:
            text = await response.text()
            if response.status != 200:
                logger.critical(f'Auth service returned {response.status}: {text}')
            logger.info(f'Balance successfully updated')
    logger.info(f'User {user.email} logged in successfully')
    return ResponseModel(
        success=True,
        message='User is authorized',
        access_token=access_token,
        refresh_token=refresh_token,
        data=ShowUser.model_validate(user).model_dump()
    )


@auth_router.post('/logout',
                  response_model=ResponseModel,
                  summary='User logout',
                  description='Logout user and invalidate tokens'
                  )
async def logout(token: str = Depends(oauth2_scheme),
                 current_user=Depends(get_current_user),
                 redis=Depends(get_redis),
                 db: AsyncSession = Depends(get_db_session)) -> ResponseModel:
    """
    Logout the currently authenticated user by blacklisting the JWT token.

    Args:
        token (str): OAuth2 Bearer token extracted from the Authorization header.
        current_user (User, dict): Current authenticated user and JWT payload.
        redis (Redis): Redis instance to store blacklisted tokens.
        db (AsyncSession): Database session (injected).

    Returns:
        ResponseModel: Success message confirming logout.
    """
    user, payload = current_user
    logger.info(f'Logout attempt by user: {user.email}')
    jti = payload.get('jti')
    exp = payload.get('exp')
    ttl = max(0, exp - int(datetime.now().timestamp()))
    await redis.setex(f'blacklist:{jti}', ttl, 'true')
    async with aiohttp.ClientSession() as session:
        service_token = create_service_token()
        headers = {'Authorization': f'Bearer {token}',
                   'X-Service-Token': service_token}
        async with session.delete(f'{INTERNAL_MAIN_APP_HOST}/service/redis/delete-token',
                                  headers=headers) as response:
            text = await response.text()
            if response.status != 200:
                logger.critical(f'Failed to delete token in main service {response.status}: {text}')
            logger.info(f'Token deleted from main service Redis successfully')
    try:
        await set_user_offline(user, db)
        await redis.delete(f'refresh:{user.id}')
        logger.info(f'User {user.email} logged out successfully')
        return ResponseModel(
            success=True,
            message='Logged out successfully'
        )
    except Exception as e:
        await db.rollback()
        logger.error(f'Logout failed for user {user.email}: {str(e)}')
        raise HTTPException(status_code=500, detail=f'Logout failed: {str(e)}')
