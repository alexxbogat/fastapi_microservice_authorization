from celery import Celery

from main_app.settings import REDIS_URL

app = Celery('worker',
             broker=REDIS_URL,
             include=['main_app.app.tasks'])

if __name__ == '__main__':
    app.start()
