import logging

from datetime import datetime, timedelta
from fastapi import HTTPException, Request
from jose import JWTError, jwt

from main_app.settings import ALGORITHM, SERVICE_SECRET, SERVICE_EXPIRE_MINUTES

logger = logging.getLogger()


def create_service_token() -> str:
    """Create a JWT token for internal service communication."""
    try:
        to_encode = {
            'type': 'service',
            'exp': datetime.now() + timedelta(minutes=int(SERVICE_EXPIRE_MINUTES))
        }
        encoded_jwt = jwt.encode(to_encode, SERVICE_SECRET, algorithm=ALGORITHM)
        return encoded_jwt
    except Exception as e:
        logger.critical(f'Failed to create service token: {e}')
        raise HTTPException(status_code=500, detail=f'Token creation failed: {str(e)}')


def get_service_token(request: Request):
    """Validate a service JWT token from the X-Service-Token header."""
    token = request.headers.get('X-Service-Token')
    if not token:
        logger.warning('Missing service token in request')
        raise HTTPException(status_code=401, detail='Missing service token')
    try:
        payload = jwt.decode(token, SERVICE_SECRET, algorithms=[ALGORITHM])
        if payload.get('type') != 'service':
            raise HTTPException(status_code=403, detail='Invalid service token type')
        logger.debug('Service token verified successfully')
        return payload
    except JWTError as e:
        logger.warning(f'Invalid or expired service token: {e}')
        raise HTTPException(status_code=403, detail='Invalid or expired service token')
