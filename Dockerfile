FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# onnxruntime（fastembed 依赖）运行时需要 libgomp1
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY alembic.ini README.md ./
COPY .streamlit ./.streamlit
COPY migrations ./migrations
COPY app ./app
COPY scripts ./scripts
COPY ui ./ui
COPY data ./data

RUN mkdir -p /app/data/uploads /app/data/models /app/data/chroma /app/data/runtime

EXPOSE 8000 8501

CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]
