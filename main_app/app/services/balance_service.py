import logging
from decimal import Decimal

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from main_app.app.db.models import Profile
from main_app.settings import ADD_MONEY

logger = logging.getLogger()


def has_names(profile: Profile) -> bool:
    """Check if the profile has both first name and last name."""
    return bool(profile.first_name and profile.last_name)


def get_balance(profile: Profile) -> Decimal:
    """Retrieve the current balance of a profile."""
    if not has_names(profile):
        logger.warning(f'Cannot get balance: missing names for profile with User ID #{profile.user_id}')
        raise ValueError("Profile must provide first name and last name.")
    logger.info(f'Retrieved balance for profile with User ID #{profile.user_id}: {profile.balance}')
    return profile.balance


async def add_balance(profile: Profile,
                      db: AsyncSession,
                      money: Decimal = ADD_MONEY) -> Profile:
    """
    Add a specified amount to the profile's balance if the profile has first and last name.

    Args:
        profile (Profile): The profile instance to update.
        db (AsyncSession): Database session for committing changes.
        money (Decimal, optional): Amount to add. Defaults to ADD_MONEY.

    Returns:
        Profile: Updated profile instance with new balance.
    """
    if not has_names(profile):
        logger.warning(f'Cannot add balance: missing names for profile with User ID #{profile.user_id}')
        return profile
    profile.balance += Decimal(money)
    db.add(profile)
    logger.info(f'Adding {money} to balance of profile with User ID #{profile.user_id}. New balance: {profile.balance}')
    try:
        await db.commit()
        await db.refresh(profile)
        logger.info(f'Balance successfully updated for profile with User ID #{profile.user_id}')
        return profile
    except SQLAlchemyError as e:
        await db.rollback()
        logger.error(f'DB error while adding balance for profile with User ID #{profile.user_id}: {e}')
        raise


async def withdraw_balance(profile: Profile,
                           money: Decimal,
                           db: AsyncSession) -> Profile:
    """
    Withdraw a specified amount from the profile's balance.

    Args:
        profile (Profile): The profile instance to update.
        money (Decimal): Amount to withdraw.
        db (AsyncSession): Database session for committing changes.

    Returns:
        Profile: Updated profile instance with new balance.
    """
    if not has_names(profile):
        logger.warning(f'Cannot withdraw balance: missing names for profile with User ID #{profile.user_id}')
        raise ValueError('Profile must provide first name and last name.')
    if profile.balance - money < 0:
        logger.warning(f'Attempt to withdraw {money} exceeds balance for profile with User ID #{profile.user_id}')
        raise ValueError('Balance cannot be negative')
    profile.balance -= Decimal(money)
    db.add(profile)
    logger.info(f'Withdrawing {money} from profile with User ID #{profile.user_id}. New balance: {profile.balance}')
    try:
        await db.commit()
        await db.refresh(profile)
        logger.info(f'Balance successfully updated for profile with User ID #{profile.user_id}')
        return profile
    except SQLAlchemyError as e:
        await db.rollback()
        logger.error(f'DB error while withdrawing balance for profile with User ID #{profile.user_id}: {e}')
        raise
