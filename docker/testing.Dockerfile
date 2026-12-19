FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app/BackEnd
COPY BackEnd/requirements.txt BackEnd/requirements-dev.txt ./
RUN pip install --no-cache-dir -r requirements-dev.txt
COPY BackEnd/*.py ./
COPY BackEnd/tests/ ./tests/
COPY database/ /app/database/
CMD ["python", "-m", "pytest", "-ra", "tests", "--junitxml=/reports/postgresql.xml"]
