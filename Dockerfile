
# Python runtime
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

# Create a dedicated non-root application user
RUN groupadd --system appuser \
    && useradd --system \
       --gid appuser \
       --home-dir /app \
       --shell /usr/sbin/nologin \
       appuser

# Install system dependencies
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
       build-essential \
       default-libmysqlclient-dev \
       pkg-config \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies
WORKDIR /app

COPY requirements.txt .

RUN python -m pip install --upgrade pip \
    && pip install --no-cache-dir -r requirements.txt

# Prepare application and Celery Beat directories
RUN mkdir -p /var/lib/celery/beat \
    && chown -R appuser:appuser /app /var/lib/celery

# Copy Django project with correct ownership
COPY --chown=appuser:appuser service_hub/ ./service_hub/

WORKDIR /app/service_hub

# Run application processes without root privileges
USER appuser

EXPOSE 8000

CMD ["python", "manage.py", "runserver", "0.0.0.0:8000"]
