import aiosmtplib
import logging
from email.mime.text import MIMEText

from main_app.settings import EMAIL_HOST, EMAIL_PORT, EMAIL_USE_TLS, EMAIL_HOST_USER, EMAIL_HOST_PASSWORD

logger = logging.getLogger()


async def send_notification_email(to_email: str, message: str):
    """
    Send a notification email to a user.

    Args:
        to_email (str): Recipient's email address.
        message (str): Message content to include in the email body.
    """
    msg = MIMEText(message)
    msg['From'] = EMAIL_HOST_USER
    msg['To'] = to_email
    msg['Subject'] = 'Changes to your block status'

    try:
        await aiosmtplib.send(
            msg,
            hostname=EMAIL_HOST,
            port=int(EMAIL_PORT),
            start_tls=bool(EMAIL_USE_TLS),
            username=EMAIL_HOST_USER,
            password=EMAIL_HOST_PASSWORD
        )
        logger.info(f'Notification email sent to {to_email}')
    except Exception as e:
        logger.error(f'Failed to send notification email to {to_email}: {e}')
