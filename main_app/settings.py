import os
from dotenv import load_dotenv

load_dotenv()

SECRET_KEY = os.getenv('SECRET_KEY')
SERVICE_SECRET = os.getenv('SERVICE_SECRET')
ALGORITHM = os.getenv('ALGORITHM', 'HS256')
EMAIL_TOKEN_EXPIRE_MINUTES = os.getenv('EMAIL_TOKEN_EXPIRE_MINUTES', 1440)
SERVICE_EXPIRE_MINUTES = os.getenv('SERVICE_EXPIRE_MINUTES', 5)

DEBUG = False
ADD_MONEY = 1000.00

DB_NAME = os.getenv('MAIN_DB_NAME')
DB_USER = os.getenv('MAIN_DB_USER')
DB_PASS = os.getenv('MAIN_DB_PASS')
DB_HOST = os.getenv('MAIN_DB_HOST')
DB_PORT = os.getenv('MAIN_DB_PORT')

DATABASE_URL = f'postgresql+asyncpg://{DB_USER}:{DB_PASS}@{DB_HOST}:{DB_PORT}/{DB_NAME}'
SYNC_DATABASE_URL = f'postgresql+psycopg://{DB_USER}:{DB_PASS}@{DB_HOST}:{DB_PORT}/{DB_NAME}'
DB_ALEMBIC_URL = f'postgresql+psycopg://{DB_USER}:{DB_PASS}@{DB_HOST}:{DB_PORT}/{DB_NAME}'
TEST_DATABASE_URL = 'sqlite+aiosqlite:///:memory:'

REDIS_URL = os.getenv('MAIN_REDIS_URL')

EMAIL_HOST = os.getenv('EMAIL_HOST')
EMAIL_PORT = os.getenv('EMAIL_PORT')
EMAIL_USE_TLS = os.getenv('EMAIL_USE_TLS')
EMAIL_HOST_USER = os.getenv('EMAIL_HOST_USER')
EMAIL_HOST_PASSWORD = os.getenv('EMAIL_HOST_PASSWORD')

EXTERNAL_AUTH_APP_HOST = os.getenv('EXTERNAL_AUTH_APP_HOST')
INTERNAL_AUTH_APP_HOST = os.getenv('INTERNAL_AUTH_APP_HOST')

EXTERNAL_MAIN_APP_HOST = os.getenv('EXTERNAL_MAIN_APP_HOST')
INTERNAL_MAIN_APP_HOST = os.getenv('INTERNAL_MAIN_APP_HOST')

# local | dev | prod
LOGGING_MODE = 'prod'
