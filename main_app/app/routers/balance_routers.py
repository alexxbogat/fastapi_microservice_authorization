import logging
from fastapi import Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from main_app.app.routers.user_routers import get_current_user
from main_app.app.schemas import ResponseModel, BalanceWithdrawRequest, ShowProfile
from main_app.app.services.balance_service import get_balance, withdraw_balance
from main_app.app.services.user_service import get_user_profile
from main_app.app.db.session import get_db_session
from main_app.app.routers.user_routers import router

logger = logging.getLogger()


@router.get('/balance',
            response_model=ResponseModel,
            summary='Get profile balance',
            description='Retrieve the balance of the currently authenticated user.')
async def get_profile_balance(current_user=Depends(get_current_user),
                              db: AsyncSession = Depends(get_db_session)):
    """
    Get the balance of the currently logged-in profile.

    Args:
        current_user (User): The authenticated user making the request.
        db (AsyncSession): Database session.

    Raises:
        HTTPException: If balance cannot be retrieved due to validation errors.

    Returns:
        ResponseModel: Success flag, message, and serialized profile with balance.
    """
    profile = await get_user_profile(db, current_user)
    logger.info(f'Profile with User ID #{profile.user_id} requested their balance')
    try:
        balance = get_balance(profile)
    except ValueError as e:
        logger.warning(f'Profile with User ID #{profile.user_id} balance retrieval failed: {e}')
        raise HTTPException(status_code=400, detail=str(e))
    logger.info(f'Profile with User ID #{profile.user_id} balance retrieved: {balance}')
    return ResponseModel(
        success=True,
        message=f'Your profile balance {balance}',
        data=ShowProfile.model_validate(profile).model_dump()
    )


@router.put('/balance',
            response_model=ResponseModel,
            summary='Withdraw money from the profile balance',
            description='Withdraw a specific amount of money from the user’s balance.')
async def put_profile_balance(request: BalanceWithdrawRequest,
                              current_user=Depends(get_current_user),
                              db: AsyncSession = Depends(get_db_session)):
    """
    Withdraw money from the current profile's balance.

    Args:
        request (BalanceWithdrawRequest): Amount of money to withdraw.
        current_user (User): Current authenticated user.
        db (AsyncSession): Database session (injected).

    Raises:
        HTTPException: If profile does not have names or balance goes negative.

    Returns:
        ResponseModel: Success message with updated profile balance.
    """
    profile = await get_user_profile(db, current_user)
    logger.info(f'Profile with User ID #{profile.user_id} requested to withdraw {request.money} dollars')
    try:
        profile = await withdraw_balance(profile, request.money, db)
    except ValueError as e:
        logger.warning(f'Profile with User ID #{profile.user_id} withdrawal failed: {e}')
        raise HTTPException(status_code=400, detail=str(e))
    logger.info(
        f'Profile with User ID #{profile.user_id} successfully withdrew {request.money} dollars. New balance: {profile.balance}')
    return ResponseModel(
        success=True,
        message=f'{request.money} dollars have been withdrawn from your profile',
        data=ShowProfile.model_validate(profile).model_dump()
    )
