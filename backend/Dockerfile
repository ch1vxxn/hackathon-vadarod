FROM python:3.12-slim
WORKDIR /srv/bubi
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY requirements-gemini.txt .
RUN pip install --no-cache-dir -r requirements-gemini.txt
COPY alembic.ini .
COPY migrations migrations
COPY app app
COPY fixtures fixtures
CMD ["sh", "-c", "alembic upgrade head && python -m app.cli seed && exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]
