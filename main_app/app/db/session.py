import logging

from sqlalchemy import create_engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from sqlalchemy.orm import sessionmaker

from main_app.settings import DATABASE_URL, LOGGING_MODE, SYNC_DATABASE_URL

logger = logging.getLogger()
engine = create_async_engine(DATABASE_URL, echo=(LOGGING_MODE == 'local'))
async_session = async_sessionmaker(engine, expire_on_commit=False)

sync_engine = create_engine(SYNC_DATABASE_URL, echo=(LOGGING_MODE == 'local'))
sync_session = sessionmaker(sync_engine, expire_on_commit=False)


async def get_db_session():
    async with async_session() as session:
        try:
            logger.info('DB session opened')
            yield session
        except SQLAlchemyError as e:
            logger.critical(f'Database session error: {e}', exc_info=True)
            raise
        except Exception as e:
            logger.critical(f'Unexpected error in DB session: {e}', exc_info=True)
            raise
        finally:
            await session.close()
            logger.info('DB session closed')
