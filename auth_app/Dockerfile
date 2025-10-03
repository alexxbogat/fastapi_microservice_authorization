FROM python:3.13-slim

RUN apt-get update && apt-get install -y build-essential libpq-dev

WORKDIR /app
ENV PYTHONPATH=/app

COPY requirements.txt /app/
RUN pip install --upgrade pip
RUN pip install -r /app/requirements.txt

COPY . /app/auth_app

WORKDIR /app/auth_app

CMD ["python", "-m", "auth_app.main"]
