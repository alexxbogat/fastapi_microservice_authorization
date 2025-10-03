import logging

import aiohttp
from fastapi import Depends, APIRouter, HTTPException

from auth_app.app.schemas import ResponseModel, ShowUser, TokenRequestModel
from auth_app.app.services.security_service import (
    create_access_token,
    create_refresh_token,
    validate_refresh_token,
    create_service_token,
)
from auth_app.app.services.redis_service import get_redis
from auth_app.app.services.auth_service import get_current_user, oauth2_scheme
from auth_app.settings import INTERNAL_MAIN_APP_HOST

logger = logging.getLogger()
token_router = APIRouter(prefix='/token', tags=['Token'])


@token_router.post('/refresh-token',
                   summary='Refresh access and refresh tokens',
                   response_model=ResponseModel)
async def refresh_token(payload: TokenRequestModel,
                        token: str = Depends(oauth2_scheme),
                        redis=Depends(get_redis),
                        current_user=Depends(get_current_user)):
    """
    Refresh the access and refresh tokens for the currently authenticated user.

    Args:
        payload (TokenRequestModel): Contains the current refresh token.
        token (str): OAuth2 Bearer token extracted from the Authorization header.
        redis: Async Redis client dependency for storing and validating refresh tokens.
        current_user: Current authenticated user extracted via dependency.
    """
    user, _ = current_user
    logger.info('Token refresh requested', extra={'user_id': user.id, 'email': user.email})

    try:
        await validate_refresh_token(user, payload.token, redis)
        service_token = create_service_token()
        async with aiohttp.ClientSession() as session:
            headers = {'Authorization': f'Bearer {token}',
                       'X-Service-Token': service_token}
            async with session.delete(f'{INTERNAL_MAIN_APP_HOST}/service/redis/delete-token',
                                      headers=headers) as response:
                text = await response.text()
                if response.status != 200:
                    logger.critical(f'Failed to delete token in main service {response.status}: {text}')
                logger.info(f'Token deleted from main service Redis successfully')

        new_access, _ = create_access_token({'sub': str(user.email)})
        new_refresh = await create_refresh_token(user, redis)

        logger.info('Tokens refreshed successfully', extra={'user_id': user.id})
        return ResponseModel(
            success=True,
            message='Tokens updated',
            access_token=new_access,
            refresh_token=new_refresh,
            data=ShowUser.model_validate(user).model_dump()
        )
    except HTTPException as e:
        logger.warning('HTTPException during token refresh',
                       extra={'user_id': user.id, 'detail': str(e.detail)}, )
        raise
    except Exception as e:
        logger.error(f'Unexpected error during token refresh for user {user.id}: {e}', exc_info=True)
        raise HTTPException(status_code=500, detail='Internal server error')
