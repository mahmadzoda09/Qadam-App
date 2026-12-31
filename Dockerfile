FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
RUN python manage.py collectstatic --noinput && mkdir -p /data

EXPOSE 8000

CMD if [ -z "$SECRET_KEY" ]; then \
        [ -s /data/secret_key ] || (umask 077; python -c "import secrets; print(secrets.token_urlsafe(50))" > /data/secret_key); \
        export SECRET_KEY="$(cat /data/secret_key)"; \
    fi; \
    python manage.py migrate --noinput && \
    exec gunicorn habitgame.wsgi:application --bind 0.0.0.0:8000 --workers 2
