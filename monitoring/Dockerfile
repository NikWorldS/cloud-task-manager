FROM python:3.13-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY backend/requirements.txt backend/requirements.txt
RUN python -m pip install --no-cache-dir -r backend/requirements.txt && python -m pip check
COPY backend/ backend/
COPY frontend/ frontend/
USER 10001:10001
CMD ["gunicorn", "--config", "backend/gunicorn_conf.py", "--workers", "2", "--bind", "0.0.0.0:8080", "backend.app:app"]
