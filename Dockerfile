# One image for both services: the backend (FastAPI) and the frontend (Streamlit).
# docker-compose.yml starts it twice with different commands.
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HF_HOME=/app/.cache/huggingface

WORKDIR /app

# CPU-only PyTorch first: the default wheel pulls in GPU libraries this app never uses.
RUN pip install torch --index-url https://download.pytorch.org/whl/cpu

COPY requirements.txt .
RUN pip install -r requirements.txt

# Unprivileged user that owns the app, the model cache and the runtime data directory.
RUN useradd --create-home --uid 1000 app \
    && mkdir -p /app/.cache /app/runtime \
    && chown app:app /app /app/.cache /app/runtime
USER app

# Bake the embedding and reranker models into the image so containers start offline.
ARG EMBEDDING_MODEL=sentence-transformers/all-MiniLM-L6-v2
ARG RERANKER_MODEL=cross-encoder/ms-marco-MiniLM-L-6-v2
RUN python -c "from sentence_transformers import SentenceTransformer, CrossEncoder; \
SentenceTransformer('${EMBEDDING_MODEL}'); CrossEncoder('${RERANKER_MODEL}')"

COPY --chown=app:app backend backend
COPY --chown=app:app database database
COPY --chown=app:app document_processing document_processing
COPY --chown=app:app retrieval retrieval
COPY --chown=app:app llm llm
COPY --chown=app:app evaluation evaluation
COPY --chown=app:app frontend frontend
COPY --chown=app:app data/sample_policies data/sample_policies

# Runtime data (vector index, SQLite, uploads) lives in /app/runtime, mounted as a volume.
ENV HF_HUB_OFFLINE=1 \
    CHROMA_DIR=/app/runtime/chroma_db \
    SQLITE_PATH=/app/runtime/app.db \
    UPLOAD_DIR=/app/runtime/uploads

EXPOSE 8000 8501
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000"]
