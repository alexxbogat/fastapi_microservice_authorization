import asyncio
import logging

from sqlalchemy import select

from main_app.app.celery import app
from main_app.app.db.models import Profile
from main_app.app.services.notification_service import send_notification_email
from main_app.app.db.session import sync_session

logger = logging.getLogger()


def send_unblock_email(to_email: str, message: str) -> str:
    """
    Send an unblock notification email to the specified user.

    Args:
        to_email (str): Recipient's email address.
        message (str): Message content to include in the email body.

    Returns:
        str: Confirmation message that the email was sent.
    """
    try:
        asyncio.run(send_notification_email(to_email, message))
        return f'Email sent to {to_email}'
    except Exception as e:
        raise Exception(f'Failed to send email to {to_email}: {e}')


@app.task
def unblock_user_task(user_id: int, expected_block_at: str) -> str:
    """
    Celery task to automatically unblock a user after their block period expires.

    Args:
        user_id (int): ID of the user to unblock.
        expected_block_at (str): The time when the user received the block.

    Returns:
        str: Message indicating the result of the task.
    """
    with sync_session() as db:
        result = db.execute(select(Profile).where(Profile.user_id == user_id))
        user = result.scalar_one_or_none()
        if not user:
            logger.warning(f'User {user_id} not found')
            return f'User {user_id} not found'

        if user.is_deleted:
            logger.warning(f'User {user_id} has been deleted and cannot be unblocked')
            return f'User {user_id} has been deleted and cannot be unblocked'

        if not user.is_blocked:
            logger.info(f'User {user.email} already unblocked')
            return f'User {user.email} already unblocked'

        if str(user.block_at) != expected_block_at:
            logger.info(f'Block was extended for {user.email}')
            return f'Block was extended for {user.email}'

        user.is_blocked = False
        db.add(user)
        db.commit()

        message = f'Congratulations! Your profile has been unblocked.'
        send_unblock_email(user.email, message)
        logger.info(f'User {user.email} successfully unblocked')
        return f'User {user.email} unblocked (Automatically)'
