FROM python:3.14.11-slim-trixie

# Show log messages immediately.
ENV PYTHONUNBUFFERED=1
# Lets 'python -m app.cli' work from any directory.
ENV PYTHONPATH=/srv

WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir --root-user-action=ignore -r requirements.txt

COPY alembic.ini .
COPY migrations migrations
COPY app app

# The application needs no special rights, and cannot change its own code.
USER 10001:10001

EXPOSE 8000
# SDKs keep a request open, so stopping must not wait for all requests to end.
CMD ["uvicorn", "--factory", "app.main:create_app", "--host", "0.0.0.0", "--port", "8000", "--timeout-graceful-shutdown", "3"]
