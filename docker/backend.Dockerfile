FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    ALEMBIC_CONFIG=/app/database/alembic.ini
WORKDIR /app/BackEnd

COPY BackEnd/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

RUN useradd --create-home app && install -d -m 0700 -o app -g app /home/app/uploads
COPY BackEnd/*.py ./
COPY database/ /app/database/
USER app

EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn main:app --host 0.0.0.0 --port 8000"]
